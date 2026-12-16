"""Tools › Timers (time keeping across navigation, sleep and restarts; notifications) and the Home news window."""
from datetime import datetime, timedelta, timezone

import unittest

import pytest

from companion.services.news import NewsService, published_within
from companion.services.timers import TimerError, TimerService


class Clock:
    """Separate wall clock and boot clock, so tests can simulate wall-clock changes and suspend."""
    def __init__(self):
        self.wall_t = 1_800_000_000.0
        self.boot_t = 500.0

    def wall(self):
        return self.wall_t

    def boot(self):
        return self.boot_t

    def advance(self, s, sleep=False):
        self.wall_t += s
        self.boot_t += s  # CLOCK_BOOTTIME counts through suspend as well


class Bus:
    def __init__(self):
        self.events = []
        self.subscriber_count = 1

    def publish(self, topic, data):
        self.events.append((topic, data))


class Notifier:
    def __init__(self):
        self.sent = []

    def notify(self, title, body):
        self.sent.append((title, body))
        return {"delivered": True}


@pytest.fixture
def env(ctx):
    clk = Clock()
    bus, notif = Bus(), Notifier()
    svc = TimerService(ctx.storage, ctx.settings, bus, notif, wall=clk.wall, clock=clk.boot)
    return ctx, clk, bus, notif, svc


def done_events(bus):
    return [d for t, d in bus.events if t == "timers.done"]


def test_arithmetic_pause_resume_reset(env):
    ctx, clk, bus, notif, svc = env
    t = svc.create("Berries", 90, start=True)
    clk.advance(30)
    assert svc.view(svc.get(t["id"]))["remaining"] == pytest.approx(60)
    svc.action(t["id"], "pause")
    clk.advance(1000)                                  # paused timers never move
    assert svc.view(svc.get(t["id"]))["remaining"] == pytest.approx(60)
    svc.action(t["id"], "resume")
    clk.advance(59)
    assert svc.tick() == [] and svc.get(t["id"])["state"] == "running"
    clk.advance(1)
    fired = svc.tick()
    assert len(fired) == 1 and svc.get(t["id"])["state"] == "done"
    svc.action(t["id"], "reset")
    assert svc.get(t["id"])["state"] == "idle" and svc.view(svc.get(t["id"]))["remaining"] == 90
    with pytest.raises(TimerError):
        svc.create("x", 0)
    with pytest.raises(TimerError):
        svc.create("x", 100 * 3600)


def test_multiple_concurrent_timers_and_duplicate_delete(env):
    ctx, clk, bus, notif, svc = env
    a = svc.create("A", 10, start=True)
    b = svc.create("B", 20, start=True)
    c = svc.action(a["id"], "duplicate")
    assert c["name"] == "A (copy)" and c["state"] == "idle" and c["duration"] == 10
    clk.advance(10)
    assert [f["timer"] for f in svc.tick()] == [a["id"]]
    clk.advance(10)
    assert [f["timer"] for f in svc.tick()] == [b["id"]]
    svc.delete(c["id"])
    assert len(svc.list()["timers"]) == 2


@pytest.mark.parametrize("system_opt_in", [False, True])
def test_completion_notified_once_and_wall_clock_change_ignored(env, system_opt_in):
    ctx, clk, bus, notif, svc = env
    if system_opt_in:
        ctx.settings.update({"notify.timer": "both"})
    t = svc.create("Egg", 60, start=True)
    clk.wall_t += 3600                         # someone changes the system clock: the boot clock is unaffected
    assert svc.tick() == []
    clk.advance(60)
    svc.tick(); svc.tick(); svc.tick()
    assert len(done_events(bus)) == 1
    toasts = [payload for topic, payload in bus.events if topic == "toast"]
    assert len(toasts) == 1 and "Egg" in toasts[0]["title"] and toasts[0]["corner"] == "top-right"
    assert len(notif.sent) == int(system_opt_in)
    if system_opt_in:
        assert "Egg" in notif.sent[0][0]


def test_sleep_fires_once_late_and_repeat_skips_periods(env):
    ctx, clk, bus, notif, svc = env
    one = svc.create("Once", 300, start=True)
    rep = svc.create("Every 5", 300, repeat=True, start=True)
    clk.advance(3 * 3600, sleep=True)           # laptop slept for three hours
    fired = svc.tick()
    assert sorted(f["timer"] for f in fired) == sorted([one["id"], rep["id"]])
    r = svc.get(rep["id"])
    assert r["state"] == "running" and r["skipped"] == 35 and r["cycles"] == 1
    assert 0 < svc.view(r)["remaining"] <= 300
    assert all(f["late_by"] > 0 for f in fired)
    assert svc.tick() == []


def test_survives_restart_and_reports_finished_while_closed(env):
    ctx, clk, bus, notif, svc = env
    run = svc.create("Running", 600, start=True)
    pau = svc.create("Paused", 600, start=True)
    clk.advance(100)
    svc.action(pau["id"], "pause")
    # app quits; 200 s later it starts again (new process: the boot clock is a different counter)
    clk.advance(200)
    clk.boot_t = 3.0
    svc2 = TimerService(ctx.storage, ctx.settings, bus, notif, wall=clk.wall, clock=clk.boot)
    assert svc2.view(svc2.get(run["id"]))["remaining"] == pytest.approx(300)
    assert svc2.view(svc2.get(pau["id"]))["remaining"] == pytest.approx(500)
    # closed for longer than the remaining time → one late completion at the next start, never twice
    clk.advance(1000)
    svc3 = TimerService(ctx.storage, ctx.settings, bus, notif, wall=clk.wall, clock=clk.boot)
    fired = svc3.tick()
    assert [f["timer"] for f in fired] == [run["id"]] and fired[0]["late_by"] == pytest.approx(700)
    svc4 = TimerService(ctx.storage, ctx.settings, bus, notif, wall=clk.wall, clock=clk.boot)
    assert svc4.tick() == [] and svc4.get(run["id"])["state"] == "done"


def test_quiet_mode_and_routes(env):
    ctx, clk, bus, notif, svc = env
    ctx.settings.update({"notify.quiet": True})
    svc.create("Quiet", 5, start=True)
    clk.advance(5)
    f = svc.tick()[0]
    assert "suppressed" in f and notif.sent == []
    assert done_events(bus)[0]["sound"] is False         # no chime in Do-not-disturb
    ctx.settings.update({"notify.quiet": False, "notify.timer": "toast"})
    svc.create("Toast only", 5, start=True)
    clk.advance(5)
    f = svc.tick()[0]
    assert f["toast"] == "in-window" and notif.sent == []
    toasts = [d for t, d in bus.events if t == "toast"]
    assert toasts[-1]["route"] == "#/tools/timers" and toasts[-1]["kind"] == "timer"


def test_sound_is_claimed_by_one_window_only(env):
    ctx, clk, bus, notif, svc = env
    assert svc.claim_sound("abc:1") is True
    assert svc.claim_sound("abc:1") is False
    assert svc.claim_sound("abc:2") is True


def test_timer_api(client):
    s, t = client.call("POST", "/api/timers", {"name": "  Daycare   egg ", "seconds": 900, "repeat": True})
    assert s == 200 and t["name"] == "Daycare egg" and t["repeat"] and t["state"] == "idle"
    s, t = client.call("POST", f"/api/timers/{t['id']}/start")
    assert t["state"] == "running"
    s, t = client.call("PATCH", f"/api/timers/{t['id']}", {"name": "Egg", "sound": False})
    assert t["name"] == "Egg" and t["sound"] is False
    s, lst = client.call("GET", "/api/timers")
    assert [x["label"] for x in lst["presets"]] == ["5 min", "15 min", "30 min", "1 h"] and len(lst["timers"]) == 1
    s, r = client.call("POST", f"/api/timers/{t['id']}/explode")
    assert s == 400
    s, r = client.call("POST", "/api/timers", {"seconds": -5})
    assert s == 400
    s, r = client.call("DELETE", f"/api/timers/{t['id']}")
    assert s == 200


def test_timer_setting_routes(ctx):
    from companion.settings import SettingsError
    ctx.settings.update({"notify.timer": "os"})
    with pytest.raises(SettingsError):
        ctx.settings.update({"notify.timer": "loud"})
    assert ctx.settings.get("window.timers.mode") == "standard"


# ---------------------------------------------------------------- Home news window
NOW = datetime(2026, 11, 23, 18, 0, tzinfo=timezone.utc)


def test_published_within_uses_publication_not_discovery():
    items = [{"title": "Lunar New Year 2026", "published": "2026-02-10"},       # just discovered, but old
             {"title": "Xmas 2025", "published": "2025-12-20T10:00:00Z"},
             {"title": "Nov changelog", "published": "2026-11-19"},
             {"title": "Edge in", "published": (NOW - timedelta(days=89)).isoformat()},
             {"title": "Edge out", "published": (NOW - timedelta(days=91)).isoformat()},
             {"title": "No date"}]
    got = [x["title"] for x in published_within(items, NOW)]
    assert got == ["Nov changelog", "Edge in"]


def test_news_listing_home_section(ctx, monkeypatch):
    svc = NewsService(ctx.storage)
    ctx.storage.set_settings({"news.feed_cache": {"ok": True, "items": [
        {"title": "Lunar New Year 2026", "link": "https://forums.pokemmo.com/index.php?/topic/990001-lny/", "published": "2026-02-10T00:00:00Z"},
        {"title": "Fresh post", "link": "https://forums.pokemmo.com/index.php?/topic/990002-fresh/", "published": "2026-11-21T00:00:00Z"}]}})
    n = svc.listing(now=NOW)
    assert [p["title"] for p in n["new_posts"]] == ["Fresh post", "Lunar New Year 2026"]       # archive keeps both, newest first
    assert [p["title"] for p in n["home"]["new_posts"]] == ["Fresh post"]
    assert n["home"]["older_new_posts"] == 1
    assert all((NOW - datetime.fromisoformat(a["published"]).replace(tzinfo=timezone.utc)).days <= 90 for a in n["home"]["articles"])
    assert all(e["status"]["code"] in ("upcoming", "window_open") for e in n["home"]["events"])
    # an event that is running right now is listed first
    svc.snapshot["events"] = [
        {"id": "a", "title": "Later", "starts": "2026-12-20T00:00:00Z", "ends": "2027-01-05T00:00:00Z"},
        {"id": "b", "title": "Now", "starts": "2026-11-20T00:00:00Z", "ends": "2026-11-30T00:00:00Z"},
        {"id": "c", "title": "Halloween", "starts": "2026-10-20T00:00:00Z", "ends": "2026-11-05T00:00:00Z"}]
    n = svc.listing(now=NOW)
    assert [e["id"] for e in n["home"]["events"]] == ["b", "a"] and len(n["events"]) == 3


# ---------------------------------------------------------------- merged official news (2026-11-24)
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Updates</title>
<item><title>{t1}</title><link>https://forums.pokemmo.com/index.php?/topic/990100-changelog-december-3rd-2026/</link>
<pubDate>Thu, 03 Dec 2026 18:00:00 +0000</pubDate><description>{d1}</description></item>
<item><title>PTS Changelog - December 1st, 2026</title><link>https://forums.pokemmo.com/index.php?/topic/990099-pts/</link>
<pubDate>Tue, 01 Dec 2026 18:00:00 +0000</pubDate><description>pts</description></item>
<item><title>Changelog — November 19th, 2026</title><link>https://forums.pokemmo.com/index.php?/topic/201822-changelog-november-19th-2026/</link>
<pubDate>Thu, 19 Nov 2026 18:00:00 +0000</pubDate><description>{d2}</description></item>
</channel></rss>"""


class _Resp:
    def __init__(self, body, headers=None):
        self.body, self.headers = body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body


def test_discovered_changelog_becomes_latest_and_pts_never_does(ctx, monkeypatch):
    import urllib.request
    svc = NewsService(ctx.storage)
    # Model the November baseline independently of future bundled snapshots.
    monkeypatch.setitem(svc.snapshot, "articles", [a for a in svc.snapshot["articles"] if a["published"] <= "2026-11-19"])
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(RSS.format(t1="Changelog - December 3rd, 2026", d1="a", d2="b").encode()))
    r = svc.check_feed(manual=False)
    assert r["ok"] and r["count"] == 3
    n = svc.listing(now=datetime(2026, 12, 4, tzinfo=timezone.utc))
    assert n["latest"]["title"] == "Changelog - December 3rd, 2026"
    assert n["latest"]["discovered"] and n["latest"]["summary"] is None            # nothing fabricated
    pts = next(x for x in n["records"] if x["topic_id"] == "990099")
    assert pts["channel"] == "pts"
    # the bundled November article is merged with its feed copy (same topic id), not listed twice
    assert sum(1 for x in n["records"] if x["topic_id"] == "201822") == 1
    assert next(x for x in n["records"] if x["topic_id"] == "201822")["has_summary"]


def test_older_discovered_update_never_replaces_newer_bundled_update(ctx, monkeypatch):
    import urllib.request
    svc = NewsService(ctx.storage)
    latest = next(a for a in svc.snapshot["articles"] if a["id"] == "changelog-2026-12-16")
    monkeypatch.setitem(svc.snapshot, "articles", [latest])
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(RSS.format(t1="Changelog - December 3rd, 2026", d1="a", d2="b").encode()))
    assert svc.check_feed(manual=False)["ok"]
    result = svc.listing(now=datetime(2026, 12, 16, 23, tzinfo=timezone.utc))
    assert result["latest"]["id"] == latest["id"]
    older = next(r for r in result["records"] if r["topic_id"] == "990100")
    assert older["discovered"] and older["summary"] is None


def test_feed_edits_are_detected_by_title_and_content(ctx, monkeypatch):
    import urllib.request
    svc = NewsService(ctx.storage)
    bodies = [RSS.format(t1="Changelog - December 3rd, 2026", d1="a", d2="b"), RSS.format(t1="Changelog - December 3rd, 2026 (updated)", d1="a", d2="b2")]
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(bodies.pop(0).encode()))
    svc.check_feed(manual=False)
    ctx.storage.set_settings({"news.feed_cache": {**ctx.storage.get_setting("news.feed_cache"), "_checked_epoch": 0}})
    svc.check_feed(manual=False)
    recs = {x["topic_id"]: x for x in svc.records()}
    assert recs["990100"]["edited"] and recs["990100"]["title"].endswith("(updated)")
    assert recs["201822"]["edited_upstream"]["content_changed"] is True


def test_failed_check_backs_off_then_keeps_cache(ctx, monkeypatch):
    import time as _t
    import urllib.request
    svc = NewsService(ctx.storage)
    monkeypatch.setitem(svc.snapshot, "articles", [a for a in svc.snapshot["articles"] if a["published"] <= "2026-11-19"])
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: _Resp(RSS.format(t1="Changelog - December 3rd, 2026", d1="a", d2="b").encode()))
    svc.check_feed(manual=False)

    def boom(req, timeout=0):
        raise OSError("offline")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    r = svc.check_feed(manual=False)
    assert not r["ok"] and r["count"] if "count" in r else True
    assert len(r["items"]) == 3                                              # offline: cached posts kept
    assert 4 * 60 < r["_next_due"] - _t.time() <= 5 * 60                     # first retry after 5 min
    r = svc.check_feed(manual=False)
    assert 14 * 60 < r["_next_due"] - _t.time() <= 15 * 60
    n = svc.listing()
    assert n["feed"]["ok"] is False and n["latest"]["title"] == "Changelog - December 3rd, 2026"


def test_stale_flag(ctx):
    svc = NewsService(ctx.storage)
    ctx.storage.set_settings({"news.feed_cache": {"ok": True, "items": [], "last_ok_at": "2026-11-01T00:00:00Z"}})
    assert svc.listing(now=datetime(2026, 11, 24, tzinfo=timezone.utc))["feed"]["stale"] is True
    ctx.storage.set_settings({"news.feed_cache": {"ok": True, "items": [], "last_ok_at": "2026-11-24T00:00:00Z"}})
    assert svc.listing(now=datetime(2026, 11, 24, 1, tzinfo=timezone.utc))["feed"]["stale"] is False


def test_news_order_is_by_publication_not_edit_or_discovery(ctx):
    """2026-11-24 audit: a post found late, or edited later, never outranks more recently published posts;
    published, edited and discovered dates stay separate fields."""
    svc = NewsService(ctx.storage)
    svc.snapshot["articles"] = [
        {"id": "old", "kind": "news", "channel": "live", "title": "Old but edited", "published": "2026-09-01", "updated": "2026-11-22", "source_url": ""},
        {"id": "new", "kind": "news", "channel": "live", "title": "Newer", "published": "2026-11-10", "source_url": ""}]
    ctx.storage.set_settings({"news.feed_cache": {"ok": True, "items": [
        {"title": "Found late, published early", "link": "https://forums.pokemmo.com/index.php?/topic/990300-x/", "published": "2026-08-01T00:00:00Z",
         "first_seen_at": "2026-11-23T00:00:00Z"},
        {"title": "Recent", "link": "https://forums.pokemmo.com/index.php?/topic/990301-y/", "published": "2026-11-20T00:00:00Z", "first_seen_at": "2026-11-20T01:00:00Z"}]}})
    n = svc.listing(now=NOW)
    assert [a["id"] for a in n["articles"]] == ["new", "old"]
    assert n["articles"][1]["updated"] == "2026-11-22" and n["articles"][1]["published"] == "2026-09-01"
    titles = [r["title"] for r in n["records"]]
    assert titles.index("Recent") < titles.index("Newer") < titles.index("Old but edited") < titles.index("Found late, published early")
    late = next(r for r in n["records"] if r["title"] == "Found late, published early")
    assert late["published"].startswith("2026-08-01") and late["first_seen_at"].startswith("2026-11-23")


def test_home_posts_are_one_list_by_publication_with_honest_labels(ctx):
    """Native report 2026-11-24: Home showed a feed-discovered Nov 1 Halloween changelog above the bundled Nov 13,
    Nov 7 and Nov 5 posts, because it listed feed discoveries first and bundled articles after them."""
    svc = NewsService(ctx.storage)
    now = datetime(2026, 11, 24, 18, 0, tzinfo=timezone.utc)
    ctx.storage.set_settings({"news.feed_cache": {"ok": True, "items": [
        {"title": "Changelog - Halloween 2026", "link": "https://forums.pokemmo.com/index.php?/topic/990400-changelog-halloween-2026/",
         "published": "2026-11-01T17:00:00Z", "first_seen_at": "2026-11-24T16:00:00Z"},
        {"title": "Changelog - November 22nd, 2026", "link": "https://forums.pokemmo.com/index.php?/topic/990401-changelog-november-22nd-2026/",
         "published": "2026-11-22T17:00:00Z", "first_seen_at": "2026-11-22T18:00:00Z"},
        # the bundled Nov 13 post, seen in the feed with an edit: merged, not listed twice
        {"title": "Changelog — November 13th, 2026", "link": "https://forums.pokemmo.com/index.php?/topic/201716-changelog-november-13th-2026/",
         "published": "2026-11-13T17:00:00Z", "edited": True, "edited_seen_at": "2026-11-20T10:00:00Z"}]}})
    posts = svc.listing(now=now)["home"]["posts"]
    dates = [p["published"][:10] for p in posts]
    assert dates == sorted(dates, reverse=True), dates
    titles = [p["title"] for p in posts]
    assert titles.index("Changelog — November 13th, 2026") < titles.index("Changelog - Halloween 2026")
    assert sum("November 13th" in t for t in titles) == 1
    by = {p["title"]: p for p in posts}
    hall = by["Changelog - Halloween 2026"]
    assert hall["found_late"] and not hall["is_new"]                       # old post found today: not "new"
    assert by["Changelog - November 22nd, 2026"]["is_new"] and not by["Changelog - November 22nd, 2026"]["found_late"]
    assert by["Changelog — November 13th, 2026"]["is_edited"] and not by["Changelog — November 13th, 2026"]["is_new"]


@pytest.mark.parametrize(("language", "title", "body", "button"), [
    ("en", "Timer finished: My {egg}", "Your timer is up.", "Open Timers"),
    ("es", "Temporizador finalizado: My {egg}", "Tu temporizador ha terminado.", "Abrir temporizadores"),
    ("zh", "计时结束：My {egg}", "你的计时已结束。", "打开计时器"),
])
def test_localized_timer_notification_keeps_custom_name(env, language, title, body, button):
    ctx, clk, bus, notif, svc = env
    ctx.settings.update({"app.language": language, "notify.timer": "both", "notify.quiet": False})
    timer = svc.create("My {egg}", 5, start=True)
    clk.advance(5)
    assert len(svc.tick()) == 1
    payload = done_events(bus)[-1]
    assert (payload["title"], payload["line"], payload["open_label"]) == (title, body, button)
    assert notif.sent[-1] == (title, body)
    assert svc.get(timer["id"])["name"] == "My {egg}"
    assert payload["route"] == "#/tools/timers"
    assert svc.tick() == []


def test_eventhub_structured_snapshot_and_unknown_end(ctx):
    from datetime import datetime, timezone
    svc = NewsService(ctx.storage)
    listing = svc.listing(datetime(2026,12,10,tzinfo=timezone.utc))
    events = {e["id"]:e for e in listing["events"]}
    event = events["forum-event-202147"]
    assert event["kind"] == "tournament" and event["status"]["code"] == "upcoming"
    assert event["prizes"][0]["rewards"][0]["shiny"] is True
    assert event["prizes"][0]["rewards"][1]["amount"] == 1000
    assert event["prizes"][-1]["placement"] == "3rd–4th"
    assert svc.event_status(event,datetime(2026,12,12,tzinfo=timezone.utc))["code"] == "started_unknown"
    assert events["forum-event-202099"]["targets"][0]["species_id"] == 594
    assert events["forum-event-202118"]["targets"][-1]["bonus"] is None
    assert listing["event_snapshot_checked_at"] == "2026-12-10"

def test_event_discovery_from_existing_feed_is_separate_and_unverified(ctx):
    svc=NewsService(ctx.storage)
    base="https://forums.pokemmo.com/index.php?/topic/"
    ctx.storage.set_settings({"news.feed_cache":{"ok":True,"items":[
        {"title":"Synthetic tournament announcement","link":base+"990501-test/","published":"2026-12-10T12:00:00Z"},
        {"title":"Synthetic PTS event","link":base+"990502-test/","published":"2026-12-10T12:00:00Z"},
        {"title":"Synthetic event","link":base+"202099-test/","published":"2026-12-10T12:00:00Z"},
        {"title":"Synthetic changelog","link":base+"990503-test/","published":"2026-12-10T12:00:00Z"},
    ]}})
    listing=svc.listing(datetime(2026,12,10,tzinfo=timezone.utc))
    leads=listing["event_discoveries"]
    assert [r["id"] for r in leads]==["event-discovery-990501"]
    assert leads[0]["published"]=="2026-12-10T12:00:00Z"
    assert leads[0]["status"]["code"]=="unknown"
    assert not any(key in leads[0] for key in ("starts","ends","prizes"))
    assert not any(e["id"]==leads[0]["id"] for e in listing["upcoming"])
    assert svc.event(leads[0]["id"]) is None


CATCH = dict(starts='2026-12-13T17:00:00Z', catch_ends='2026-12-13T18:00:00Z', ends='2026-12-13T18:10:00Z')
PVP = dict(starts='2026-12-11T22:00:00Z', registration_starts='2026-12-11T21:45:00Z', ends=None, kind='tournament')

def at(ev, iso):
    return NewsService(None).event_status(ev, datetime.fromisoformat(iso.replace('Z', '+00:00')))

class TestEventStatus(unittest.TestCase):
    def test_catch_boundaries(self):
        for iso, code, phase in [
            ('16:59:59','upcoming','upcoming'), ('17:00:00','window_open','catching'),
            ('17:59:59','window_open','catching'), ('18:00:00','window_open','submission'),
            ('18:09:59','window_open','submission'), ('18:10:00','window_passed',None),
            ('18:10:01','window_passed',None)]:
            with self.subTest(iso=iso):
                s=at(CATCH,'2026-12-13T'+iso+'Z'); self.assertEqual((s['code'],s.get('phase')),(code,phase))
    def test_deadlines(self):
        self.assertEqual(at(CATCH,'2026-12-13T17:30:00Z')['next_transition_at'],'2026-12-13T18:00:00+00:00')
        self.assertEqual(at(CATCH,'2026-12-13T18:00:00Z')['next_transition_at'],'2026-12-13T18:10:00+00:00')
    def test_registration(self):
        self.assertEqual(at(PVP,'2026-12-11T21:44:59Z')['phase'],'upcoming')
        self.assertEqual(at(PVP,'2026-12-11T21:45:00Z')['phase'],'registration')
        self.assertEqual(at(PVP,'2026-12-11T22:00:00Z')['code'],'started_unknown')
        self.assertNotIn('next_transition_at',at(PVP,'2026-12-13T22:00:00Z'))
    def test_override(self):
        for code in ('cancelled','concluded'):
            self.assertEqual(at(dict(CATCH,confirmed_status=code),'2026-12-13T17:30:00Z')['code'],code)
    def test_invalid_times(self):
        for ev in (dict(CATCH,starts='bad'),dict(CATCH,starts='2026-12-13'),dict(CATCH,ends='bad'),dict(CATCH,ends='2026-12-13T16:00:00Z'),dict(CATCH,starts='2026-12-13T17:00:00')):
            self.assertEqual(at(ev,'2026-12-13T17:30:00Z')['code'],'unknown')
    def test_invalid_phase_uses_known_window(self):
        self.assertEqual(at(dict(CATCH,catch_ends='2026-12-13T19:00:00Z'),'2026-12-13T17:30:00Z')['phase'],'running')
    def test_other_duration(self):
        ev=dict(starts='2026-12-13T17:00:00Z',catch_ends='2026-12-13T19:00:00Z',ends='2026-12-13T19:15:00Z')
        self.assertEqual(at(ev,'2026-12-13T18:30:00Z')['phase'],'catching')
        self.assertEqual(at(ev,'2026-12-13T19:00:00Z')['phase'],'submission')
    def test_offset_equivalence(self):
        self.assertEqual(at(CATCH,'2026-12-13T19:00:00+01:00'),at(CATCH,'2026-12-13T18:00:00Z'))
    def test_regular_event(self):
        self.assertEqual(at(dict(CATCH,catch_ends=None),'2026-12-13T17:30:00Z')['phase'],'running')
    def test_no_assumed_end(self):
        self.assertEqual(at(dict(CATCH,ends=None,catch_ends=None),'2026-12-13T17:30:00Z')['code'],'started_unknown')


# Official Events RSS fixtures: no external traffic from the regression suite.
def event_rss(*rows, channel="Official Events Latest Topics"):
    import xml.etree.ElementTree as ET
    root = ET.Element("rss", version="2.0")
    ch = ET.SubElement(root, "channel")
    ET.SubElement(ch, "title").text = channel
    ET.SubElement(ch, "link").text = "https://forums.pokemmo.com/index.php?/forum/36-official-events/"
    for topic, title, description in rows:
        item = ET.SubElement(ch, "item")
        ET.SubElement(item, "title").text = title
        ET.SubElement(item, "link").text = "https://forums.pokemmo.com/index.php?/topic/" + topic + "-qa/"
        ET.SubElement(item, "pubDate").text = "Sun, 13 Dec 2026 10:00:00 +0000"
        ET.SubElement(item, "description").text = description
    return ET.tostring(root, encoding="utf-8")


EVENT_CATCH_HTML = """
<p><strong>Date</strong><br>Sunday, 20th December 2026</p>
<p><strong>Time</strong><br>18:00 UTC | 19:00 CET</p>
<p><strong>Location</strong><br>QA Location</p>
<p><strong>Duration</strong><br>2 hours for catching<br>another 15 minutes for players to submit entries</p>
<p>Pokémon accepted as valid entries</p>
<table><tr><td>Horsea</td><td>+10</td></tr><tr><td>Krabby</td><td>-3</td></tr></table>
<p>1st Place Prize</p><p>GIFT SHINY Horsea Lv. 1</p><p>1,000 Reward Points</p>
<p>2nd Place Prize</p><p>500 RP</p>
<p>3rd-4th Place Prize</p><p>250 Reward Points</p>
"""
EVENT_PVP_HTML = """
<p>Details</p><p>Automated Tournament | Single Battle | 128 Players | 6v6 OU</p>
<p>Date: Monday, December 21st 2026</p><p>Time: 21:00 UTC | 22:00 CET</p>
<p>Registration</p><p>Registrations will open 30 minutes prior to the tournament.</p>
<p>1st Place Prize</p><p>GIFT SHINY Pikachu Lv.100</p><p>1,300 Reward Points</p>
<p>2nd Place Prize</p><p>700 Reward Points</p>
<p>3rd-4th Place Prize</p><p>250 Reward Points</p><p>5th-8th Place Prize</p><p>125 Reward Points</p>
"""


def test_official_event_feed_structured_phases_prizes_and_unknown_leads():
    from companion.services import event_feed as ef
    checked = "2026-12-13T16:00:00Z"
    rows = ef.parse_feed(event_rss(
        ("990601", "QA catching", EVENT_CATCH_HTML),
        ("990602", "[OU] QA tournament", EVENT_PVP_HTML),
        ("990603", "Unconfirmed QA event", "<p>Watch this space</p>"),
        ("990601", "Duplicate", ""),
        ("990604", "PTS test event", EVENT_CATCH_HTML)),
        checked, {"horsea": 116, "krabby": 98, "pikachu": 25})
    assert [r["topic_id"] for r in rows] == ["990601", "990602", "990603"]
    catch, pvp = (r["event"] for r in rows[:2])
    assert (catch["starts"], catch["catch_ends"], catch["ends"]) == (
        "2026-12-20T18:00:00Z", "2026-12-20T20:00:00Z", "2026-12-20T20:15:00Z")
    assert catch["targets"] == [{"name": "Horsea", "species_id": 116, "bonus": 10},
                                 {"name": "Krabby", "species_id": 98, "bonus": -3}]
    assert catch["prizes"][0]["rewards"] == [
        {"kind": "pokemon", "species_id": 116, "name": "Horsea", "shiny": True, "level": 1},
        {"kind": "rp", "amount": 1000}]
    assert pvp["registration_starts"] == "2026-12-21T20:30:00Z"
    assert pvp["starts"] == "2026-12-21T21:00:00Z" and pvp["ends"] is None
    assert len(pvp["prizes"]) == 4 and pvp["prizes"][-1]["rewards"] == [{"kind": "rp", "amount": 125}]
    assert rows[-1]["event"] is None
    assert all("description" not in row for row in rows)
    assert at(catch, "2026-12-20T20:00:00Z")["phase"] == "submission"
    assert at(catch, "2026-12-20T20:15:00Z")["code"] == "window_passed"
    assert at(pvp, "2026-12-21T20:30:00Z")["phase"] == "registration"
    assert at(pvp, "2026-12-21T21:00:00Z")["code"] == "started_unknown"


def test_official_event_feed_never_guesses_date_duration_or_reward():
    from companion.services import event_feed as ef
    def parse(body, title="QA event"):
        return ef.parse_feed(event_rss(("990601", title, body)), "2026-12-13", {"horsea": 116})[0]["event"]
    assert parse(EVENT_CATCH_HTML.replace("Sunday,", "Monday,")) is None
    assert parse(EVENT_CATCH_HTML.replace("18:00 UTC", "18:00 local")) is None
    assert parse(EVENT_CATCH_HTML.replace("December 2026", "December")) is None
    partial = parse(EVENT_CATCH_HTML.replace("another 15 minutes for players to submit entries", "Submission details to come"))
    assert partial["starts"] and partial["ends"] is None and partial["catch_ends"] is None
    unknown = parse(EVENT_CATCH_HTML.replace("GIFT SHINY Horsea", "GIFT SHINY Unknown form"))
    assert all(r["kind"] != "pokemon" for r in unknown["prizes"][0]["rewards"])
    choice = parse(EVENT_CATCH_HTML.replace("1,000 Reward Points", "or 1,000 Reward Points"))
    assert choice["prizes"][0]["rewards"] == [{"kind": "other", "text": "See official prize choices"}]
    cancelled = parse("", "[Cancelled] QA event")
    assert cancelled["confirmed_status"] == "cancelled"
    postponed = parse(EVENT_CATCH_HTML, "[Postponed] QA event")
    assert postponed["starts"] is None and postponed["source_postponed"] is True


def test_official_event_feed_rejects_untrusted_or_invalid_channel():
    from companion.services import event_feed as ef
    good = event_rss(("990601", "QA event", EVENT_CATCH_HTML))
    for bad in (b"<html>not an RSS feed</html>", b"<!DOCTYPE rss>" + good,
                event_rss(("990601", "QA event", EVENT_CATCH_HTML), channel="Updates"),
                good.replace(b"forums.pokemmo.com", b"untrusted.example"),
                event_rss()):
        with pytest.raises(ValueError):
            ef.parse_feed(bad, "2026-12-13", {})


def test_official_event_feed_cache_conditional_refresh_and_edit(ctx):
    from urllib.error import HTTPError
    from companion.services import event_feed as ef
    svc = NewsService(ctx.storage)
    first = event_rss(("990601", "QA catching", EVENT_CATCH_HTML),
                      ("990603", "QA unconfirmed", "<p>Details later</p>"))
    calls = []
    def initial(req, timeout=0):
        calls.append(req)
        assert req.full_url == ef.EVENT_FEED_URL
        assert "PokeMMO-Companion/" in req.get_header("User-agent")
        return _Resp(first, {"ETag": '"qa-1"'})
    assert svc.check_events_feed(manual=False, opener=initial)["ok"]
    assert svc.check_events_feed(manual=True, opener=initial)["throttled"]
    assert len(calls) == 1
    listing = svc.listing(now=datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert any(e["id"] == "forum-event-990601" for e in listing["home"]["events"])
    assert any(e["id"] == "event-discovery-990603" for e in listing["event_discoveries"])
    assert svc.event("forum-event-990601")["prizes"][0]["rewards"][0]["species_id"] == 116
    assert listing["event_feed"]["ok"] is True
    def due():
        cache = ctx.storage.get_setting("news.event_feed_cache")
        ctx.storage.set_settings({"news.event_feed_cache": {**cache, "_checked_epoch": 0}})
    def not_modified(req, timeout=0):
        assert req.get_header("If-none-match") == '"qa-1"'
        raise HTTPError(req.full_url, 304, "Not modified", {}, None)
    due()
    assert svc.check_events_feed(opener=not_modified)["unchanged"]
    def offline(req, timeout=0):
        raise OSError("QA offline")
    due()
    fail = svc.check_events_feed(opener=offline)
    assert not fail["ok"] and fail["last_ok_at"]
    assert fail["_next_due"] - fail["_checked_epoch"] >= 3600
    assert svc.event("forum-event-990601")["starts"] == "2026-12-20T18:00:00Z"
    due()
    changed = event_rss(("990601", "QA changed announcement", "<p>New schedule pending</p>"))
    assert svc.check_events_feed(opener=lambda req, timeout=0: _Resp(changed))["ok"]
    record = svc.event("forum-event-990601")
    assert record["source_edited"] and record["source_unconfirmed"]
    assert record["status"]["code"] == "unknown" and record["starts"] is None and not record["prizes"]
    assert not any(e["id"] == record["id"] for e in svc.listing()["upcoming"])
    assert NewsService(ctx.storage).event(record["id"])["status"]["code"] == "unknown"


def test_official_feed_postponement_overrides_bundled_schedule(ctx):
    svc = NewsService(ctx.storage)
    body = event_rss(("202184", "[Postponed] QA existing event", EVENT_CATCH_HTML))
    assert svc.check_events_feed(opener=lambda req, timeout=0: _Resp(body))["ok"]
    record = svc.event("forum-event-202184")
    assert record["source_postponed"] and record["starts"] is None
    assert record["status"]["code"] == "unknown"
    assert sum(e["id"] == record["id"] for e in svc.listing()["events"]) == 1


def test_pvp_review_is_not_live_tier_authority(ctx, monkeypatch):
    svc = NewsService(ctx.storage)
    source = {"id": "forum-987654", "topic_id": "987654", "kind": "announcement",
              "channel": "live", "title": "December-2026 Usage Movements",
              "published": "2026-11-28", "source_url": "https://forums.pokemmo.com/index.php?/topic/987654/"}
    monkeypatch.setattr(svc, "records", lambda *a: [source, {**source, "id": "pts", "topic_id": "987655", "channel": "pts"}])
    review = svc.reference_review("2026-12-15")
    candidate = next(r for r in review["records"] if r["id"] == source["id"])
    assert candidate["kind"] == "competitive" and candidate["status"] == "needs_review"
    assert candidate["effective_date"] is None and not candidate.get("candidate_changes")
    seed = next(r for r in review["records"] if r["id"] == "pvp-review-201327")
    assert seed["status"] == "needs_review" and seed["effective_date"] is None
    assert seed["candidate_changes"][0]["species_id"] == 454
    assert all(r["id"] != "pts" for r in review["records"])
    monkeypatch.setattr(svc, "records", lambda *a: [{**source, "topic_id": "201327", "edited": True}])
    records = svc.reference_review(None)["records"]
    assert len(records) == 1 and not records[0].get("candidate_changes")
