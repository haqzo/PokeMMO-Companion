"""Official news / changelog / events (docs/design/03).

Bundled snapshot = independently written summaries with source URL and
provenance. The official Updates RSS feed is checked automatically (at start-up when the cache is stale, then
every N hours, with back-off after failures) and on demand. Feed posts and bundled articles are merged into ONE
list keyed by the forum topic id, so a newer official post becomes "Latest official update" immediately — with
only its official title, date and link until a summary is written. The Companion never fabricates article bodies.
Content edits are detected from a hash of the feed's description (the text itself is not stored).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .. import __version__
from ..config import BUNDLED_DATA_DIR
from ..storage import Storage, utcnow
from ..storage import StorageClosedError
from . import event_feed

FEED_URL = "https://forums.pokemmo.com/index.php?/forum/5-updates.xml/"
MANUAL_MIN_INTERVAL = 60          # seconds between manual checks
AUTO_MIN_HOURS = 1                # never poll more often than hourly
RETRY_MINUTES = (5, 15, 60)       # back-off after failed automatic checks (then the normal interval)
log = logging.getLogger("companion.news")
_TOPIC_RX = re.compile(r"topic/(\d+)")
# Competitive notices are review inputs, never a current tier list. The
# directly located official thread is retained even without a verified feed.
_PVP_NOTICE_RX = re.compile(r"\busage movements\b|\btier (?:changes|movements)\b", re.I)
_PVP_REVIEW_SEED = {
    "id": "pvp-review-201327", "topic_id": "201327",
    "title": "November-2026 Usage Movements", "published": "2026-10-28",
    "source_url": "https://forums.pokemmo.com/index.php?%2Ftopic%2F201327-november-2026-usage-movements%2F=&comment=2248559&do=findComment",
    "author": "Munya", "period": "2026-11", "effective_date": None,
    "provenance": "official-thread-search-excerpt", "kind": "competitive",
    "changes": [{"species_id": 454, "species": "Toxicroak", "from": "NU", "to": "UU", "usage_percent": 8.99}],
}



def _parse_dt(value: str) -> datetime:
    v = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(v)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


HOME_WINDOW_DAYS = 90
NEW_DAYS = 7          # a post is labelled “New” only this long after its publication


def topic_id(url: str) -> str | None:
    m = _TOPIC_RX.search(url or "")
    return m.group(1) if m else None


def classify(title: str) -> tuple[str, str]:
    """(kind, channel) of an official post from its title — PTS is never presented as live."""
    t = (title or "").lower()
    channel = "pts" if re.search(r"\bpts\b|public test server|test server", t) else "live"
    if "hotfix" in t:
        kind = "hotfix"
    elif "changelog" in t or "patch" in t or "update" in t:
        kind = "changelog"
    elif re.search(r"\bevent\b|halloween|xmas|christmas|easter|lunar|anniversary|tournament|summer|valentine", t):
        kind = "event"
    else:
        kind = "announcement"
    return kind, channel


def published_within(items: list[dict], now: datetime, days: int = HOME_WINDOW_DAYS) -> list[dict]:
    """Items PUBLISHED in the last `days` days (newest first). Discovery time is irrelevant: a feed post we only
    just noticed but that was published a year ago is history, not news. Items without a readable date are left out."""
    cutoff = now - timedelta(days=days)
    out = []
    for it in items:
        try:
            pub = _parse_dt(it.get("published") or "")
        except (ValueError, TypeError):
            continue
        if cutoff <= pub <= now + timedelta(days=1):
            out.append((pub, it))
    return [it for _, it in sorted(out, key=lambda x: x[0], reverse=True)]


class NewsService:
    def __init__(self, storage: Storage):
        self.db = storage
        self.snapshot = json.loads((BUNDLED_DATA_DIR / "news_snapshot.json").read_text(encoding="utf-8"))
        self._lock = threading.Lock()
        self._event_names = None

    def _topic_ids(self) -> set[str]:
        ids = set()
        for a in self.snapshot["articles"] + self.snapshot["events"]:
            m = _TOPIC_RX.search(a.get("source_url", ""))
            if m:
                ids.add(m.group(1))
        return ids

    @staticmethod
    def event_schedule(ev: dict) -> list[dict]:
        """Ordered half-open phases. The UI can advance offline without polling."""
        def stamp(key):
            value = ev.get(key)
            if not isinstance(value, str) or "T" not in value:
                return None
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
            except (ValueError, OverflowError):
                return None

        def phase(code, label, name, until):
            return {"code": code, "label": label, "phase": name, "next_transition_at": until.isoformat()}

        if ev.get("confirmed_status") == "cancelled":
            return [{"code": "cancelled", "label": "Cancelled"}]
        if ev.get("confirmed_status") == "concluded":
            return [{"code": "concluded", "label": "Ended"}]
        start, end = stamp("starts"), stamp("ends")
        catch_end, signup = stamp("catch_ends"), stamp("registration_starts")
        if not start or (ev.get("ends") and not end) or (end and end <= start):
            return [{"code": "unknown", "label": "Dates unconfirmed"}]
        if not signup or signup >= start:
            signup = None
        phases = [phase("upcoming", "Upcoming", "upcoming", signup or start)]
        if signup:
            phases.append(phase("upcoming", "Upcoming", "registration", start))
        if not end:
            return phases + [{"code": "started_unknown", "label": "Scheduled start passed; end unknown"}]
        if catch_end and start < catch_end < end:
            phases.append(phase("window_open", "Running (by schedule)", "catching", catch_end))
            phases.append(phase("window_open", "Running (by schedule)", "submission", end))
        else:
            phases.append(phase("window_open", "Running (by schedule)", "running", end))
        return phases + [{"code": "window_passed", "label": "Ended (by schedule)"}]

    @staticmethod
    def _phase_at(schedule, now):
        return next(p for p in schedule if "next_transition_at" not in p
                    or now < datetime.fromisoformat(p["next_transition_at"]))

    def event_status(self, ev: dict, now: datetime | None = None) -> dict:
        return self._phase_at(self.event_schedule(ev), now or datetime.now(timezone.utc))

    def scheduled_event(self, event, now):
        schedule = self.event_schedule(event)
        return {**event, "schedule": schedule, "status": self._phase_at(schedule, now)}

    def _event_cache(self):
        return self.db.get_setting("news.event_feed_cache", None) or {}

    def _event_species_names(self):
        if self._event_names is None:
            index = json.loads((BUNDLED_DATA_DIR / "species_index.json").read_text(encoding="utf-8"))
            names = {}
            for row in index["species"]:
                key = event_feed._key(row["name"])
                names[key] = row["id"] if key not in names else None
            self._event_names = names
        return self._event_names

    def event_catalog(self, cache=None):
        """One shared catalog; cached source edits cannot silently leave old timers active."""
        cache = self._event_cache() if cache is None else cache
        bundled = {e["id"]: dict(e) for e in self.snapshot["events"]}
        known = {topic_id(e.get("source_url", "")): e["id"] for e in bundled.values()}
        timing = ("starts", "ends", "registration_starts", "catch_ends", "confirmed_status")
        for row in cache.get("items", []):
            parsed = row.get("event")
            existing_id = known.get(row["topic_id"])
            old = bundled.get(existing_id) if existing_id else None
            if parsed:
                current = dict(parsed)
                if old:
                    # Keep richer reviewed rewards/targets when the explicit
                    # schedule agrees and the source has not changed.
                    same = all(old.get(key) == current.get(key) for key in timing)
                    if same and not row.get("edited"):
                        current = {**current, **old, "timing_checked_on": current["timing_checked_on"]}
                    if old.get("confirmed_status") in ("cancelled", "concluded") and not row.get("edited"):
                        current["confirmed_status"] = old["confirmed_status"]
                    current["id"] = existing_id
                current.update(source_last_seen_at=row.get("last_seen_at"),
                               source_edited=bool(row.get("edited")),
                               source_in_feed=bool(row.get("feed_present")))
                bundled[current["id"]] = current
            elif old and row.get("edited"):
                # The changed source no longer parses: preserve the stable
                # detail route and original link, not an outdated countdown.
                current = {**old, **dict.fromkeys(timing), "title": row["title"],
                           "prizes": [], "targets": [], "details": [],
                           "summary": "The official announcement changed. Open the source to confirm the new schedule and rewards.",
                           "provenance": "official-events-rss", "source_unconfirmed": True,
                           "timing_checked_on": None, "checked_on": row.get("last_seen_at"),
                           "source_edited": True, "source_last_seen_at": row.get("last_seen_at"),
                           "source_in_feed": bool(row.get("feed_present"))}
                bundled[existing_id] = current
        return list(bundled.values())

    def event_discoveries(self, records: list[dict], catalog=None, cache=None) -> list[dict]:
        """Official Updates-feed leads, not verified event schedules.
        No second poller, no inferred start/end/prizes, no PTS promotion.
        Structured source topics always take precedence.
        """
        catalog = self.event_catalog() if catalog is None else catalog
        cache = self._event_cache() if cache is None else cache
        known={topic_id(e.get("source_url", "")) for e in catalog}
        leads = [
            {"id":"event-discovery-"+r["topic_id"],"title":r["title"],
             "source_url":r["source_url"],"published":r.get("published"),
             "edited":bool(r.get("edited") or r.get("edited_upstream")),
             "authority":"official","provenance":r.get("provenance"),
             "status":{"code":"unknown","label":"Dates unconfirmed"}}
            for r in records
            if r.get("discovered") and r.get("kind")=="event" and r.get("channel")=="live"
            and r.get("topic_id") and r["topic_id"] not in known
        ]
        seen = known | {r["id"].removeprefix("event-discovery-") for r in leads}
        for row in cache.get("items", []):
            tid = row["topic_id"]
            if tid not in seen and not row.get("event"):
                leads.append({"id": "event-discovery-" + tid, "title": row["title"],
                              "source_url": row["link"], "published": row.get("published"),
                              "edited": bool(row.get("edited")), "authority": "official",
                              "provenance": "official-events-rss",
                              "status": {"code": "unknown", "label": "Dates unconfirmed"}})
                seen.add(tid)
        return leads

    def reference_review(self, dump_date: str | None) -> dict:
        """Review queue, not automated changes to game facts or formulas."""
        records = []
        competitive_topics = set()
        for record in self.records():
            if record["channel"] != "live":
                continue
            competitive = bool(_PVP_NOTICE_RX.search(record.get("title") or ""))
            if not competitive and record["kind"] not in ("changelog", "hotfix"):
                continue
            published = record.get("published") or ""
            edited = bool(record.get("edited") or record.get("edited_upstream"))
            if not competitive and not edited and dump_date and published[:10] <= dump_date:
                continue
            article = self.article(record["id"])
            impact = [] if competitive else list((article or {}).get("companion_impact") or [])
            row = {"id": record["id"], "title": record["title"], "published": published,
                   "source_url": record["source_url"], "edited": edited,
                   "status": "needs_review" if competitive or edited or not impact else "documented",
                   "impact": impact}
            if competitive:
                tid = record.get("topic_id")
                competitive_topics.add(tid)
                row.update(kind="competitive", effective_date=None)
                if tid == _PVP_REVIEW_SEED["topic_id"] and not edited:
                    row["candidate_changes"] = _PVP_REVIEW_SEED["changes"]
                    row["impact"] = ["Toxicroak: NU → UU (8.99% usage; announcement only)"]
            records.append(row)
        if _PVP_REVIEW_SEED["topic_id"] not in competitive_topics:
            seed = _PVP_REVIEW_SEED
            records.append({**seed, "edited": False, "status": "needs_review",
                            "candidate_changes": seed["changes"],
                            "impact": ["Toxicroak: NU → UU (8.99% usage; announcement only)"]})
        records.sort(key=lambda r: r["published"], reverse=True)
        return {"dump_date": dump_date, "records": records[:50],
                "needs_review": sum(r["status"] == "needs_review" for r in records),
                "total": len(records)}

    def listing(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        # Order by publication date only. An edit (updated) or a late discovery (first_seen_at) is shown as such
        # but never lifts an older post above more recently published ones (2026-11-24 audit).
        articles = sorted(self.snapshot["articles"], key=lambda a: a["published"], reverse=True)
        event_cache = self._event_cache()
        catalog = self.event_catalog(event_cache)
        events = [self.scheduled_event(e, now) for e in catalog]
        upcoming = [e for e in events if e["status"]["code"] in ("upcoming", "window_open")]
        upcoming.sort(key=lambda e: (e["status"]["code"] != "window_open", _parse_dt(e["starts"])))
        feed = self.db.get_setting("news.feed_cache", None)
        records = self.records(feed)
        new_posts = [r for r in records if r.get("discovered")]
        # Latest official update = newest LIVE changelog/hotfix by publication date, bundled or discovered.
        latest_rec = next((r for r in records if r["channel"] == "live" and r["kind"] in ("changelog", "hotfix")), None)
        feed_info = feed and {k: v for k, v in feed.items() if k not in ("items", "etag", "last_modified") and not k.startswith("_")}
        if feed_info is not None:
            feed_info["auto"] = bool(self.db.get_setting("updates.auto_check", True))
            hours = max(AUTO_MIN_HOURS, int(self.db.get_setting("updates.check_hours", 3) or 3))
            last_ok = feed.get("last_ok_at")
            try:
                age_h = (now - _parse_dt(last_ok)).total_seconds() / 3600 if last_ok else None
            except ValueError:
                age_h = None
            feed_info["stale"] = age_h is None or age_h > 2 * hours
            feed_info["next_check_at"] = feed.get("_next_due_iso")
        return {"snapshot_checked_at": self.snapshot["snapshot_checked_at"], "about": self.snapshot["about"],
                "articles": [self._brief(a) for a in articles], "latest": latest_rec,
                "records": records,
                "events": events, "upcoming": upcoming, "feed": feed_info,
                "event_discoveries": self.event_discoveries(records, catalog, event_cache),
                "event_feed": self.event_feed_status(event_cache, now),
                "event_snapshot_checked_at": self.snapshot.get("event_snapshot_checked_at", self.snapshot["snapshot_checked_at"]),
                "auto_check": bool(self.db.get_setting("updates.auto_check", True)),
                "check_hours": self.db.get_setting("updates.check_hours", 3),
                "new_posts": new_posts,
                # Home shows only what was published recently, and only ongoing / upcoming events.
                "home": {"window_days": HOME_WINDOW_DAYS,
                         "new_posts": published_within(new_posts, now),
                         "articles": published_within([self._brief(a) for a in articles], now),
                         "events": upcoming,
                         "older_new_posts": len(new_posts) - len(published_within(new_posts, now)),
                         # ONE merged list (bundled + feed, deduplicated by topic id), newest PUBLICATION first —
                         # what Home renders (2026-11-24 native fix: Home used to put feed discoveries above
                         # bundled articles regardless of their dates).
                         "posts": [self._home_flags(r, now) for r in published_within(records, now)]}}

    @staticmethod
    def _home_flags(r: dict, now: datetime) -> dict:
        """Honest labels: `new` only for posts PUBLISHED in the last NEW_DAYS days; `edited` when an edit was seen;
        `found_late` when the feed noticed a post well after it was published (shown with its real date, never
        as new)."""
        out = dict(r)
        try:
            pub = _parse_dt(r.get("published") or "")
        except (ValueError, TypeError):
            pub = None
        try:
            seen = _parse_dt(r.get("first_seen_at") or "") if r.get("first_seen_at") else None
        except (ValueError, TypeError):
            seen = None
        out["is_new"] = bool(pub and now - pub <= timedelta(days=NEW_DAYS))
        out["is_edited"] = bool(r.get("edited") or r.get("edited_upstream"))
        out["found_late"] = bool(r.get("discovered") and pub and seen and seen - pub > timedelta(days=3))
        return out

    def records(self, feed: dict | None = None) -> list[dict]:
        """Bundled articles + feed posts merged by forum topic id, newest publication first.
        A bundled article keeps its summary; the feed adds edits it sees later. A post only in the feed is
        `discovered` and carries no summary (title, date and link only)."""
        feed = feed if feed is not None else (self.db.get_setting("news.feed_cache", None) or {})
        by_tid: dict[str, dict] = {}
        out: list[dict] = []
        for a in self.snapshot["articles"]:
            rec = {**self._brief(a), "topic_id": topic_id(a.get("source_url", "")), "has_summary": bool(a.get("summary")),
                   "discovered": False}
            out.append(rec)
            if rec["topic_id"]:
                by_tid[rec["topic_id"]] = rec
        for it in (feed or {}).get("items", []):
            tid = topic_id(it.get("link", ""))
            if not tid:
                continue
            if tid in by_tid:
                rec = by_tid[tid]
                if it.get("edited") or it.get("content_changed"):
                    rec["edited_upstream"] = {"title": it.get("title"), "seen_at": it.get("edited_seen_at"),
                                              "content_changed": bool(it.get("content_changed"))}
                continue
            kind, channel = classify(it.get("title", ""))
            rec = {"id": "forum-" + tid, "topic_id": tid, "kind": kind, "channel": channel, "title": it.get("title"),
                   "published": it.get("published"), "updated": it.get("edited_seen_at"), "source_url": it.get("link"),
                   "provenance": "official-direct", "summary": None, "has_summary": False, "discovered": True,
                   "first_seen_at": it.get("first_seen_at"), "edited": bool(it.get("edited") or it.get("content_changed")),
                   "summary_status": "Only the official title, date and link are known — open the post for details."}
            by_tid[tid] = rec
            out.append(rec)

        def key(r):
            try:
                return _parse_dt(r.get("published") or "1970-01-01")
            except ValueError:
                return datetime(1970, 1, 1, tzinfo=timezone.utc)
        return sorted(out, key=key, reverse=True)

    @staticmethod
    def _brief(a: dict) -> dict:
        return {k: a[k] for k in ("id", "kind", "channel", "title", "published", "summary", "provenance",
                                  "source_url") if k in a} | {"updated": a.get("updated")}

    def article(self, aid: str) -> dict | None:
        for a in self.snapshot["articles"]:
            if a["id"] == aid:
                return a
        return None

    def event(self, eid: str) -> dict | None:
        for e in self.event_catalog():
            if e["id"] == eid:
                return self.scheduled_event(e, datetime.now(timezone.utc))
        return None

    def event_feed_status(self, cache=None, now=None):
        cache = self._event_cache() if cache is None else cache
        now = now or datetime.now(timezone.utc)
        try:
            age = (now - _parse_dt(cache.get("last_ok_at") or "")).total_seconds()
        except (ValueError, TypeError):
            age = None
        hours = max(AUTO_MIN_HOURS, int(self.db.get_setting("updates.check_hours", 3) or 3))
        return {"url": event_feed.EVENT_FEED_URL, "ok": cache.get("ok"),
                "checked_at": cache.get("checked_at"), "last_ok_at": cache.get("last_ok_at"),
                "count": cache.get("count", 0), "error": cache.get("error"),
                "stale": age is None or age > 2 * hours * 3600,
                "next_check_at": cache.get("_next_due_iso"),
                "auto": bool(self.db.get_setting("updates.auto_check", True))}

    def check_events_feed(self, timeout=10.0, manual=True, opener=None):
        """Use the existing news scheduler and separate conditional cache.
        Never poll this public RSS channel more than once per hour, including
        manual refresh and failures. No page scraping or alternate hosts.
        """
        with self._lock:
            prev = self._event_cache()
            now = time.time()
            if prev and now - prev.get("_checked_epoch", 0) < 3600:
                return {**prev, "throttled": True}
            checked = utcnow()
            result = {"checked_at": checked, "url": event_feed.EVENT_FEED_URL,
                      "_checked_epoch": now, "trigger": "manual" if manual else "automatic"}
            headers = {"User-Agent": f"PokeMMO-Companion/{__version__} (official event RSS; hourly minimum)",
                       "Accept": "application/rss+xml, application/xml, text/xml"}
            if prev.get("etag"):
                headers["If-None-Match"] = prev["etag"]
            if prev.get("last_modified"):
                headers["If-Modified-Since"] = prev["last_modified"]
            try:
                request = urllib.request.Request(event_feed.EVENT_FEED_URL, headers=headers)
                open_feed = opener or urllib.request.build_opener(event_feed.NoRedirect()).open
                with open_feed(request, timeout=timeout) as response:
                    body = response.read(event_feed.MAX_BYTES + 1)
                    etag, lm = response.headers.get("ETag"), response.headers.get("Last-Modified")
                fresh = event_feed.parse_feed(body, checked, self._event_species_names())
                items = event_feed.merge_items(prev.get("items", []), fresh, checked)
                result.update(ok=True, items=items, count=len(fresh), etag=etag, last_modified=lm,
                              last_ok_at=checked, unchanged=False)
            except urllib.error.HTTPError as exc:
                if exc.code == 304 and prev.get("items"):
                    items = []
                    for row in prev["items"]:
                        current = dict(row)
                        if current.get("feed_present"):
                            current["last_seen_at"] = checked
                            if current.get("event") and current["event"].get("starts") and not current["event"].get("source_unconfirmed"):
                                current["event"] = {**current["event"], "timing_checked_on": checked}
                        items.append(current)
                    result.update(ok=True, unchanged=True, items=items, count=prev.get("count", 0),
                                  etag=prev.get("etag"), last_modified=prev.get("last_modified"), last_ok_at=checked)
                else:
                    result.update(self._failure(prev, f"HTTP {exc.code}"), count=prev.get("count", 0))
            except Exception as exc:
                result.update(self._failure(prev, f"{type(exc).__name__}: {str(exc)[:200]}"),
                              count=prev.get("count", 0))
            hours = max(AUTO_MIN_HOURS, int(self.db.get_setting("updates.check_hours", 3) or 3))
            fails = 0 if result.get("ok") else int(prev.get("_fails", 0)) + 1
            delay = hours * 3600 if not fails else max(3600, min(86400, 3600 * 2 ** min(fails - 1, 5)))
            result.update(_fails=fails, _next_due=now + delay,
                          _next_due_iso=datetime.fromtimestamp(now + delay, timezone.utc).isoformat(timespec="seconds"))
            self.db.set_settings({"news.event_feed_cache": result})
            return result

    # ---------------------------------------------------- refresh (auto + manual)
    def check_feed(self, timeout: float = 10.0, manual: bool = True) -> dict:
        """Fetch the official Updates feed: titles, dates and links only. Conditional request
        (ETag / Last-Modified); never fabricates article bodies; marks edited titles."""
        with self._lock:
            prev = self.db.get_setting("news.feed_cache", None) or {}
            now = time.time()
            last = prev.get("_checked_epoch", 0)
            if manual and now - last < MANUAL_MIN_INTERVAL and prev:
                return {**prev, "throttled": True, "note": "Checked less than a minute ago — showing that result."}
            result: dict = {"checked_at": utcnow(), "url": FEED_URL, "_checked_epoch": now,
                            "trigger": "manual" if manual else "automatic"}
            headers = {"User-Agent": f"PokeMMO-Companion/{__version__} (titles only; checks at most hourly)"}
            if prev.get("etag"):
                headers["If-None-Match"] = prev["etag"]
            if prev.get("last_modified"):
                headers["If-Modified-Since"] = prev["last_modified"]
            try:
                req = urllib.request.Request(FEED_URL, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read(2_000_000)
                    etag, lm = resp.headers.get("ETag"), resp.headers.get("Last-Modified")
                items = self.merge_items(prev.get("items", []), self.parse_feed(body), result["checked_at"])
                result.update({"ok": True, "items": items, "count": len(items), "etag": etag, "last_modified": lm,
                               "last_ok_at": result["checked_at"], "unchanged": False})
            except urllib.error.HTTPError as exc:
                if exc.code == 304:
                    result.update({"ok": True, "unchanged": True, "items": prev.get("items", []),
                                   "count": len(prev.get("items", [])), "etag": prev.get("etag"),
                                   "last_modified": prev.get("last_modified"), "last_ok_at": result["checked_at"]})
                else:
                    result.update(self._failure(prev, f"HTTP {exc.code}"))
            except Exception as exc:  # network / parse — report honestly, keep the old list
                result.update(self._failure(prev, f"{type(exc).__name__}: {str(exc)[:200]}"))
            hours = max(AUTO_MIN_HOURS, int(self.db.get_setting("updates.check_hours", 3) or 3))
            fails = 0 if result.get("ok") else int(prev.get("_fails", 0)) + 1
            delay = hours * 3600 if not fails else min(hours * 3600, RETRY_MINUTES[min(fails, len(RETRY_MINUTES)) - 1] * 60)
            result["_fails"] = fails
            result["_next_due"] = now + delay
            result["_next_due_iso"] = datetime.fromtimestamp(now + delay, timezone.utc).isoformat(timespec="seconds")
            self.db.set_settings({"news.feed_cache": result})
            return result

    @staticmethod
    def _failure(prev: dict, error: str) -> dict:
        return {"ok": False, "error": error, "items": prev.get("items", []), "last_ok_at": prev.get("last_ok_at"),
                "etag": prev.get("etag"), "last_modified": prev.get("last_modified")}

    @staticmethod
    def merge_items(previous: list[dict], fresh: list[dict], now: str) -> list[dict]:
        old = {i["link"]: i for i in previous}
        out = []
        for it in fresh:
            o = old.get(it["link"])
            item = {**it, "first_seen_at": (o or {}).get("first_seen_at", now)}
            if o and o.get("title") and o["title"] != it["title"]:
                item.update(edited=True, previous_title=o["title"], edited_seen_at=now)
            elif o and o.get("edited"):
                item.update(edited=True, previous_title=o.get("previous_title"), edited_seen_at=o.get("edited_seen_at"))
            if o and o.get("desc_hash") and it.get("desc_hash") and o["desc_hash"] != it["desc_hash"]:
                item.update(content_changed=True, edited_seen_at=now)
            elif o and o.get("content_changed"):
                item.update(content_changed=True, edited_seen_at=o.get("edited_seen_at"))
            out.append(item)
        return out[:50]

    def start_auto(self, settings, bus) -> None:
        """Low-impact background check: first after 20 s, then every N hours (min 1 h)."""
        if getattr(self, "_auto_thread", None):
            return
        self._auto_stop = threading.Event()

        def loop() -> None:
            if self._auto_stop.wait(20):
                return
            while not self._auto_stop.is_set():
                try:
                    if settings.get("updates.auto_check"):
                        hours = max(AUTO_MIN_HOURS, int(settings.get("updates.check_hours") or 3))
                        prev = self.db.get_setting("news.feed_cache", None) or {}
                        due = prev.get("_next_due") or (prev.get("_checked_epoch", 0) + hours * 3600)
                        refreshed = False
                        if time.time() >= min(due, prev.get("_checked_epoch", 0) + hours * 3600):
                            res = self.check_feed(manual=False)
                            refreshed = True
                        event_prev = self._event_cache()
                        event_interval = event_prev.get("_checked_epoch", 0) + hours * 3600
                        event_due = event_prev.get("_next_due") or event_interval
                        if event_prev.get("ok"):
                            event_due = min(event_due, event_interval)
                        if not self._auto_stop.is_set() and time.time() >= event_due:
                            self.check_events_feed(manual=False)
                            refreshed = True
                        if refreshed and not self._auto_stop.is_set():
                            bus.publish("news", {"auto": True, "changed": True})
                except StorageClosedError:
                    if self._auto_stop.is_set():      # Companion is closing: stop here, nothing left to save
                        return
                    raise
                except Exception:  # pragma: no cover
                    log.exception("automatic news check failed")
                if self._auto_stop.wait(300):
                    return
        self._auto_thread = threading.Thread(target=loop, name="news-auto", daemon=True)
        self._auto_thread.start()

    def stop_auto(self) -> None:
        if getattr(self, "_auto_stop", None):
            self._auto_stop.set()

    @staticmethod
    def parse_feed(body: bytes) -> list[dict]:
        root = ET.fromstring(body)
        items = []
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()[:200]
            link = (it.findtext("link") or "").strip()
            if not link.startswith("https://forums.pokemmo.com/"):
                continue
            pub = it.findtext("pubDate")
            try:
                published = parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat() if pub else None
            except (TypeError, ValueError):
                published = None
            desc = it.findtext("description") or ""
            items.append({"title": title, "link": link, "published": published,
                          "desc_hash": hashlib.sha256(desc.encode("utf-8")).hexdigest()[:16] if desc else None})
        return items[:50]
