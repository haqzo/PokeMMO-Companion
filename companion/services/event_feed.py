"""Bounded parser for the public Official Events RSS channel.

RSS is a syndication source, not a game API. Parse only explicitly labelled
UTC schedules and unambiguous prize facts; retain a linked announcement for
unsupported wording. Never store or render the HTML description.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler

EVENT_FEED_URL = "https://forums.pokemmo.com/index.php?/forum/36-official-events.xml/"
MAX_BYTES = 2_000_000
MAX_DESCRIPTION = 64_000
MAX_ITEMS = 50
MAX_HISTORY = 100


class NoRedirect(HTTPRedirectHandler):
    """Do not follow an event-feed request to any different resource."""
    def redirect_request(self, *args, **kwargs):
        return None


MONTHS = {name.lower(): i for i, name in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"), 1)}
_MONTH = "|".join(MONTHS)
_DATE = re.compile(
    rf"\b(?:(?P<day1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month1>{_MONTH})|"
    rf"(?P<month2>{_MONTH})\s+(?P<day2>\d{{1,2}})(?:st|nd|rd|th)?)"
    r"\s*,?\s*(?P<year>20\d{2})\b", re.I)
_TIME = re.compile(r"\b(\d{1,2}):([0-5]\d)\s*UTC\b", re.I)
_PLACEMENT = re.compile(r"^(\d+(?:st|nd|rd|th)(?:\s*[-–—]\s*\d+(?:st|nd|rd|th))?)\s+Place\s+Prize(?:s)?\s*:?\s*(.*)$", re.I)
_HEADINGS = {
    "date", "time", "duration", "details", "location", "registration",
    "rules and registration", "clauses", "scoring", "nature bonus", "participating staff",
    "pokemon accepted as valid entries", "pokémon accepted as valid entries",
}
_BLOCKS = {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "blockquote", "hr"}


def _key(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.skip += 1
        if not self.skip and tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template"}:
            self.skip = max(0, self.skip - 1)
        if not self.skip and tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def lines(self):
        return [line for text in "".join(self.parts).splitlines()
                if (line := " ".join(text.split()))]


def _sections(description):
    parser = _Text()
    parser.feed(description)
    parser.close()
    sections = {}
    placements = []
    current = None
    for line in parser.lines():
        prize = _PLACEMENT.fullmatch(line)
        if prize:
            current = []
            placements.append((re.sub(r"\s*[-–—]\s*", "–", prize[1]), current))
            if prize[2]:
                current.append(prize[2])
            continue
        label, sep, rest = line.partition(":")
        k = _key(label.strip())
        if k in _HEADINGS and (sep or _key(line) == k):
            current = sections.setdefault(k, [])
            if sep and rest.strip():
                current.append(rest.strip())
        elif re.fullmatch(r".+ Ban List", line, re.I):
            current = None
        elif current is not None:
            current.append(line)
    return sections, placements


def _start(sections):
    dates = list(_DATE.finditer(" ".join(sections.get("date", []))))
    times = list(_TIME.finditer(" ".join(sections.get("time", []))))
    if len(dates) != 1 or len(times) != 1:
        return None
    d, t = dates[0], times[0]
    try:
        start = datetime(int(d["year"]), MONTHS[(d["month1"] or d["month2"]).lower()],
                         int(d["day1"] or d["day2"]), int(t[1]), int(t[2]), tzinfo=timezone.utc)
    except ValueError:
        return None
    date_text = " ".join(sections.get("date", []))
    weekday = re.search(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", date_text, re.I)
    weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    if weekday and weekdays[start.weekday()] != weekday[1].lower():
        return None
    return start


def _stamp(value):
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


def _minutes(text, pattern, limit):
    matches = list(re.finditer(pattern, text, re.I))
    if len(matches) != 1:
        return None
    m = matches[0]
    n = int(m[1]) * (60 if m[2].lower().startswith("hour") else 1)
    return n if 0 < n <= limit else None


def _exact_species(name, names):
    return names.get(_key(name))


def _prizes(placements, names):
    result = []
    for place, lines in placements[:12]:
        rewards = []
        # An alternative is not an additive reward. Leave the choice to the
        # original announcement rather than display both as guaranteed prizes.
        if any(re.search(r"\b(?:either|or|choose one|one of the following)\b", line, re.I)
               for line in lines if not re.match(r"^Your choice\b", line, re.I)):
            result.append({"placement": place, "rewards": [{"kind": "other", "text": "See official prize choices"}]})
            continue
        unknown = False
        for line in lines:
            if re.fullmatch(r"(?:&|and|\+)", line, re.I):
                continue
            points = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)\s+(?:Reward Points|RP)", line, re.I)
            if points:
                amount = int(points[1].replace(",", ""))
                if 0 < amount <= 1_000_000:
                    rewards.append({"kind": "rp", "amount": amount})
                else:
                    unknown = True
                continue
            money = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)\s+Pok[ée]yen", line, re.I)
            if money:
                amount = int(money[1].replace(",", ""))
                if 0 < amount <= 1_000_000_000:
                    rewards.append({"kind": "money", "amount": amount})
                else:
                    unknown = True
                continue
            gift = re.fullmatch(r"GIFT\s+(?:(SHINY|NON[- ]SHINY)\s+)?(.+?)\s+Lv\.?\s*(\d{1,3})", line, re.I)
            if gift:
                level, name = int(gift[3]), gift[2].strip()
                sid = _exact_species(name, names)
                if sid is not None and 1 <= level <= 100:
                    rewards.append({"kind": "pokemon", "name": name, "species_id": sid,
                                    "shiny": bool(gift[1] and gift[1].upper() == "SHINY"), "level": level})
                else:
                    unknown = True
                continue
            # The structured result does not attempt to parse nature/move/IV
            # choices or copy the announcement's detailed prize text.
            if re.match(r"^(?:Your choice|The prizes will|Prizes will)\b", line, re.I):
                continue
            unknown = True
        if unknown or not rewards:
            rewards.append({"kind": "other", "text": "See official announcement for additional prize details"})
        result.append({"placement": place, "rewards": rewards})
    return result


def _targets(sections, names):
    rows = (sections.get("pokemon accepted as valid entries") or
            sections.get("pokémon accepted as valid entries") or [])
    result = []
    seen = set()
    for i, line in enumerate(rows):
        sid = _exact_species(line, names)
        if sid is None or sid in seen:
            continue
        bonus = None
        if i + 1 < len(rows) and re.fullmatch(r"[+-]?\d{1,3}", rows[i + 1]):
            bonus = int(rows[i + 1])
        result.append({"species_id": sid, "name": line, "bonus": bonus})
        seen.add(sid)
    return result[:40]


def parse_event(title, description, topic, link, checked, names):
    # A title date is not a schedule. Explicit cancellation is different:
    # suppress all timers even if the body contains an old date.
    cancelled = re.search(r"(?:^\s*\[?\s*cancel(?:l)?ed\b|\bcancel(?:l)?ed\s*\]?\s*$)", title, re.I)
    postponed = re.search(r"\bpostponed\b", title, re.I)
    if len(description) > MAX_DESCRIPTION and not (cancelled or postponed):
        return None
    if re.search(r"\b(?:PTS|public test server|test server)\b", title, re.I):
        return None
    sections, placements = _sections(description) if len(description) <= MAX_DESCRIPTION else ({}, [])
    start = _start(sections)
    details = " ".join(sections.get("details", []))
    duration = " ".join(sections.get("duration", []))
    tournament = bool(re.search(r"\btournament\b", details, re.I) or
                      re.match(r"^\[(?:OU|UU|NU|Ubers|Doubles|LC)\]", title, re.I))
    catching = bool(re.search(r"\bcatching\b", duration, re.I))
    kind = "tournament" if tournament else "competition" if catching else "other"
    if postponed:
        start = None
    if not cancelled and not postponed and start is None:
        return None
    catch_end = end = signup = None
    if start and not cancelled:
        if tournament:
            lead = _minutes(" ".join(sections.get("registration", [])),
                            r"\b(\d{1,3})\s+(minutes?|hours?)\s+prior to the tournament\b", 180)
            if lead is not None:
                signup = start - timedelta(minutes=lead)
        elif catching:
            catch = _minutes(duration, r"\b(\d{1,3})\s+(minutes?|hours?)\s+for catching\b", 1440)
            submit = _minutes(duration, r"\b(?:another\s+)?(\d{1,3})\s+(minutes?|hours?)\s+for (?:players to )?submit(?:ting)? entries\b", 180)
            # If submission is not explicit, do not manufacture a complete window.
            if catch is not None and submit is not None:
                catch_end = start + timedelta(minutes=catch)
                end = catch_end + timedelta(minutes=submit)
    event = {"id": "forum-event-" + topic, "title": title, "kind": kind, "authority": "official",
             "provenance": "official-events-rss", "source_url": link, "checked_on": checked,
             "timing_checked_on": checked, "starts": _stamp(start), "ends": _stamp(end),
             "registration_starts": _stamp(signup), "catch_ends": _stamp(catch_end),
             "summary": "Schedule read from the official event feed. Check the original announcement for complete rules and prizes.",
             "prizes": _prizes(placements, names), "targets": _targets(sections, names)}
    if cancelled:
        event["confirmed_status"] = "cancelled"
    if postponed:
        event["source_postponed"] = True
    if details:
        event["format"] = details[:160]
    if sections.get("location"):
        event["location"] = sections["location"][0][:160]
    return event


def parse_feed(body, checked, names):
    """Validate channel identity and return bounded, topic-deduplicated records."""
    if len(body) > MAX_BYTES or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise ValueError("Invalid or oversized event feed")
    root = ET.fromstring(body)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("Not an RSS channel")
    title = channel.findtext("title") or ""
    source = urlsplit(channel.findtext("link") or "")
    if "official events" not in title.lower() or source.scheme != "https" or source.hostname != "forums.pokemmo.com":
        raise ValueError("Unexpected event RSS channel")
    out = []
    seen = set()
    for item in channel.findall("item")[:MAX_ITEMS]:
        title = " ".join((item.findtext("title") or "").split())[:200]
        link = (item.findtext("link") or "").strip()
        url = urlsplit(link)
        if (url.scheme != "https" or url.netloc != "forums.pokemmo.com" or len(link) > 1024
                or not title or re.search(r"\b(?:PTS|public test server|test server)\b", title, re.I)):
            continue
        match = re.search(r"(?:^|/)topic/(\d{1,12})(?:[-/]|$)", url.path + "?" + url.query)
        if not match or match[1] in seen:
            continue
        topic = match[1]
        seen.add(topic)
        published = None
        try:
            dt = parsedate_to_datetime(item.findtext("pubDate") or "")
            if dt.tzinfo is not None:
                published = _stamp(dt.astimezone(timezone.utc))
        except (ValueError, TypeError, OverflowError):
            pass
        description = item.findtext("description") or ""
        try:
            event = parse_event(title, description, topic, link, checked, names)
        except (ValueError, OverflowError, TypeError):
            event = None
        out.append({"topic_id": topic, "title": title, "link": link, "published": published,
                    "desc_hash": hashlib.sha256(description.encode("utf-8")).hexdigest(),
                    "event": event, "last_seen_at": checked, "feed_present": True})
    if not out:
        raise ValueError("Official event feed has no usable topic records")
    return out


def merge_items(previous, fresh, checked):
    old = {row["topic_id"]: row for row in previous}
    out = []
    for row in fresh:
        prior = old.pop(row["topic_id"], {})
        item = {**row, "first_seen_at": prior.get("first_seen_at", checked)}
        changed = bool(prior and (prior.get("title") != row["title"] or prior.get("desc_hash") != row["desc_hash"]))
        item["edited"] = bool(changed or prior.get("edited"))
        if not item.get("event") and prior.get("event"):
            # Keep deep links stable when an edited post no longer has a safe schedule.
            previous_event = prior["event"]
            item["event"] = {**previous_event, "title": row["title"], "source_url": row["link"],
                             "starts": None, "ends": None, "catch_ends": None,
                             "registration_starts": None, "confirmed_status": None,
                             "prizes": [], "targets": [], "details": [], "timing_checked_on": None,
                             "checked_on": checked, "source_unconfirmed": True}
        if changed:
            item["edited_seen_at"] = checked
        elif prior.get("edited_seen_at"):
            item["edited_seen_at"] = prior["edited_seen_at"]
        out.append(item)
    out.extend({**row, "feed_present": False} for row in old.values())
    return out[:MAX_HISTORY]
