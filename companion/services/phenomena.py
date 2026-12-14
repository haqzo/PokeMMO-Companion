"""Poll the owner-configured relay and keep Phenomenon history in Live storage."""
from __future__ import annotations

import io
import time
import http.client
import ipaddress
import json
import socket
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request

from .. import config
from ..phenomenon_protocol import (
    IMAGE_HOST, MAX_REPORTS, endpoint_url, image_url, merge_report, opener, read_json, timestamp, validate_report,
    encounter_state,
)
from ..phenomenon_reference import reference, relay_location
from ..storage import utcnow

POLL_SECONDS = 60
RECENT_MINUTES = 60  # Display age only, never used as an activity or despawn estimate.
STALE_SECONDS = 180
MATCH_SECONDS = 120  # Evidence window for linking reports, independent of spawn duration.
VALID_SOURCE = {"starting", "connected", "offline", "invalid_response", "access_denied", "rate_limited"}
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def cutoff(now, minutes):
    return timestamp((now - timedelta(minutes=minutes)).isoformat())


def parse_feed(raw):
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise ValueError("Unsupported feed version")
    source, reports = raw.get("source"), raw.get("reports")
    if (not isinstance(source, dict) or not isinstance(source.get("status"), str)
            or source["status"] not in VALID_SOURCE or not isinstance(reports, list) or len(reports) > MAX_REPORTS):
        raise ValueError("Malformed feed")
    last_success = timestamp(source.get("last_success_at"))
    if source["status"] == "connected" and not last_success:
        raise ValueError("Missing refresh time")
    normalized = {}
    for raw_report in reports:
        report = validate_report(raw_report)
        if report is None:
            raise ValueError("Malformed report")
        mid = report["message_id"]
        normalized[mid] = merge_report(normalized.get(mid), report)
    return {"status": source["status"], "last_success_at": last_success}, normalized.values()


class Phenomena:
    def __init__(self, live):
        self.live = live
        self.db = live.db
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._endpoint = ""
        self._pictures = {}
        self._picture_lock = threading.Lock()
        self._generation = 0
        self._source = {"status": "disabled", "last_success_at": None}
        self._baseline = None

    def _preferences(self):
        settings = self.live.settings.all()
        try:
            override = endpoint_url(settings["live.phenomena.endpoint"])
        except ValueError:  # A settings backup may predate validation.
            override = ""
        try:
            default = endpoint_url(config.PHENOMENA_RELAY_URL)
        except ValueError:
            default = ""
        if not default.startswith("https://"):
            default = ""
        enabled = settings["live.phenomena.enabled"]
        return (bool(override) if enabled is None else enabled is True), override or default

    def source_status(self):
        with self._lock:
            enabled, endpoint = self._preferences()
            info = {**self._source, "enabled": enabled, "configured": bool(endpoint)}
            if info["status"] == "connected" and (info["last_success_at"] or "") < cutoff(datetime.now(timezone.utc), STALE_SECONDS/60):
                info["status"] = "stale"
            return info

    def resume(self):
        # A legacy override alone must never initiate network traffic.
        if self.live.settings.get("live.phenomena.resume") is True and self.live.settings.get("live.phenomena.enabled") is True:
            self.apply_settings()
        elif self._endpoint:
            self.apply_settings(disconnect=True)

    def apply_settings(self, *, disconnect=False):
        with self._lock:
            enabled, configured_endpoint = self._preferences()
            enabled = enabled and not disconnect
            endpoint = configured_endpoint if enabled else ""
            status = "starting" if endpoint else "unconfigured" if enabled else "disabled"
            if self._stop.is_set():
                return
            if endpoint == self._endpoint and (endpoint or self._source["status"] == status):
                return
            self._endpoint = endpoint
            self._generation += 1
            self._baseline = None
            self._source = {"status": status, "last_success_at": None}
            if endpoint and self._thread is None:
                self._thread = threading.Thread(target=self._run, name="phenomena", daemon=True)
                self._thread.start()
            self._wake.set()
        self.live.bus.publish("live.phenomena")

    def stop(self):
        with self._lock:
            self._stop.set()
            self._wake.set()

    def _run(self):
        while not self._stop.is_set():
            with self._lock:
                self._wake.clear()
                endpoint, generation = self._endpoint, self._generation
            if endpoint:
                self.poll(endpoint, generation)
            self._wake.wait(POLL_SECONDS if endpoint else None)

    def poll(self, endpoint, generation, fetch=opener.open):
        try:
            with fetch(Request(endpoint, headers={"Accept": "application/json"}), timeout=3) as response:
                source, reports = parse_feed(read_json(response))
        except HTTPError as exc:
            exc.close()
            source, reports = None, ()
        except (OSError, ValueError, RecursionError, http.client.HTTPException):
            source, reports = None, ()
        now = datetime.now(timezone.utc)
        now_iso = timestamp(now.isoformat())
        with self._lock:
            if self._stop.is_set() or generation != self._generation:
                return
            if source is None:
                self._source = {**self._source, "status": "offline"}
            else:
                self._source = source
            last = self._source["last_success_at"]
            if self._source["status"] == "connected" and not (
                cutoff(now, STALE_SECONDS / 60) <= last <= timestamp((now + timedelta(minutes=2)).isoformat())
            ):
                self._source["status"] = "stale"
            healthy = self._source["status"] == "connected"
            lower = self._baseline if healthy else None
            if lower and (lower < cutoff(now, STALE_SECONDS/60) or last <= lower):
                lower = None
            if healthy:
                # Use the relay's previous refresh time. Replays after downtime establish a new baseline.
                self._baseline = max(last, self._baseline or last)
            else:
                self._baseline = None
            pending = self._store(reports, lower, now_iso) if reports else []
        self.live.bus.publish("live.phenomena")
        thumbnail = None
        for rid, route, quiet, payload in pending:
            if self._stop.is_set() or generation != self._generation:
                return
            result = self.live.dispatch_notification(route, quiet, payload)
            if (not thumbnail and not quiet and payload.get("art") and route in ("toast","both")
                    and self._endpoint and result.get("toast",{}).get("delivered")):
                thumbnail = rid.removeprefix("phenomena-")
            with self._lock:
                if not self._stop.is_set():
                    self.db.execute("UPDATE reports SET delivery=? WHERE id=?", (json.dumps(result), rid))

        # Dispatch text first. Warm at most one thumbnail per poll, off the UI thread.
        if thumbnail and generation == self._generation and self.picture(thumbnail):
            self.live.bus.publish("live.phenomena.thumbnail", {"mid":thumbnail})

    def _store(self, reports, lower, now):
        pending = []
        route = self.live.settings.get("notify.phenomena")
        quiet = bool(self.live.settings.get("notify.quiet"))
        with self.db.tx() as conn:
            for incoming in reports:
                mid = incoming["message_id"]
                rid = "phenomena-" + mid
                row = conn.execute("SELECT phenomenon FROM reports WHERE id=?", (rid,)).fetchone()
                previous = json.loads(row[0]) if row else None
                report = merge_report(previous, incoming)
                if report == previous:
                    continue
                title = " at ".join(t for t in (report["type"], report["location"]) if t) or "Phenomenon report"
                fields = (title, report["description"], report["reported_at"], report["region"], report["location"],
                          report["source_url"], json.dumps(report))
                if previous:
                    conn.execute("UPDATE reports SET title=?, body=?, source_time=?, region=?, location=?, source_url=?, "
                                 "phenomenon=? WHERE id=?", (*fields, rid))
                    continue
                fresh = bool(lower and lower < report["reported_at"] <= now
                             and not report.get("withdrawn") and not report.get("edited_at"))
                conn.execute("INSERT INTO reports(id, provider, message_id, kind, kind_basis, title, body, source_time, "
                             "region, location, source_url, phenomenon, received_at, is_replay) "
                             "VALUES(?, 'discord-relay', ?, 'phenomena', 'provider', ?,?,?,?,?,?,?,?,?)",
                             (rid, mid, *fields, utcnow(), int(not fresh)))
                if not fresh or route == "off":
                    continue
                kind = relay_location(self.live.dex, report)["phenomenon_type"] or "unknown"
                if self.live.settings.get("notify.phenomena."+kind):
                    credit = " · ".join(filter(None, (report.get("publisher"),"Alphapedia")))
                    line = " · ".join(filter(None, (credit, report["notes"] or report["description"], report["required_hms"])))
                    species = self._report_row({"phenomenon": fields[-1], "received_at":now, "is_replay":False})["possible_species"]
                    payload = self.live.toast_payload({"id": rid, "kind": "phenomena", "is_test": False,
                        "title": title, "body": line, "species_icon": next((p["icon"] for p in species if p["icon"]),None),
                        "source_time": report["reported_at"]})
                    pending.append((rid, route, quiet, {**payload, "route": "#/live/phenomena/" + mid}))
        return pending

    def picture(self, mid, *, cached_only=False):
        """Resolve by stored message only. Keep at most two originals in memory."""
        from PIL import Image
        from ..phenomenon_protocol import snowflake
        if not snowflake(mid):
            return None
        source = self.source_status()
        if not source["enabled"] or not source["configured"] or source["status"] in ("disabled","unconfigured"):
            return None
        report = self.report(mid)
        if not report or report.get("withdrawn") or not image_url(report.get("image_url")):
            return None
        key = (mid, report["image_url"], report.get("edited_at"), self._generation)
        generation = self._generation
        if not self._picture_lock.acquire(timeout=0 if cached_only else 4):
            return None
        try:
            if generation != self._generation or self._stop.is_set():
                return None
            now = time.monotonic()
            expiry, value = self._pictures.get(key, (0, None))
            if expiry > now or cached_only:
                return value if expiry > now else None
            if len(self._pictures) >= 2:
                self._pictures.pop(next(iter(self._pictures)))
            self._pictures[key] = (now+60, None)
            try:
                mime, raw = fetch_image(key[1])
                with Image.open(io.BytesIO(raw), formats=("JPEG","PNG","WEBP")) as img:
                    if (max(img.size)>6000 or img.width*img.height>12000000
                            or getattr(img,"is_animated",False) or Image.MIME.get(img.format)!=mime):
                        return None
                    img.load()
                    img.thumbnail((128,96))
                    thumb = io.BytesIO()
                    img.save(thumb, format="PNG")
            except (OSError,ValueError,Image.DecompressionBombError,http.client.HTTPException):
                return None
            latest = self.report(mid)
            if (generation != self._generation or self._stop.is_set() or not latest or latest.get("withdrawn")
                    or latest.get("image_url") != key[1] or latest.get("edited_at") != key[2]):
                return None
            value = (mime,raw,thumb.getvalue())
            self._pictures[key] = (now+600,value)
            return value
        finally:
            self._picture_lock.release()

    def reference(self):
        return {"entries": reference(self.live.dex)}

    def _report_row(self, row):
        report = json.loads(row["phenomenon"])
        dex = self.live.dex
        state = encounter_state(report.get("description"), report.get("possible_pokemon"))
        species = []
        if state == "possible":
            for name in report.get("possible_pokemon") or []:
                sid = dex.find_by_name(name)
                species.append({"name": name, "id": sid,
                                "icon": dex.sprite_url(sid) if sid is not None else None})
        return {**report, **relay_location(dex, report), "received_at": row["received_at"],
                "encounter_state": state, "possible_species": species,
                "caught_up": bool(row["is_replay"])}

    def history(self, mid=None, now=None, *, home=False):
        now = now or datetime.now(timezone.utc)
        source = self.source_status()
        earliest, latest = cutoff(now, RECENT_MINUTES), timestamp(now.isoformat())
        if home and (not source["enabled"] or source["status"]!="connected"
                     or (source["last_success_at"] or "") < cutoff(now, STALE_SECONDS/60)):
            return {"source":source,"recent":[],"recent_minutes":RECENT_MINUTES}
        rows = self.db.query("SELECT phenomenon, is_replay, received_at FROM reports "
                             "WHERE kind='phenomena' AND provider='discord-relay' "
                             "ORDER BY source_time DESC, message_id DESC LIMIT 300")
        reports = [self._report_row(row) for row in rows]
        recent = [r for r in reports if not r.get("withdrawn") and earliest <= r["reported_at"] <= latest]
        if home:
            return {"source": source, "recent": [r for r in recent if not r["caught_up"]][:12], "recent_minutes": RECENT_MINUTES}
        selected = next((r for r in reports if r["message_id"] == mid), None)
        if mid and selected is None:
            selected = self.report(mid)
        observations = self.live.community.phenomena()
        relay_candidates = defaultdict(list)
        for report in reports:
            if report["spot_id"] and not report.get("withdrawn"):
                relay_candidates[report["spot_id"]].append(report)
        links = defaultdict(list)
        for observation in observations:
            spot = observation["community"].get("spot_id")
            if not spot or observation["withdrawn_at"]:
                continue
            at = datetime.fromisoformat(observation["source_time"].replace("Z", "+00:00"))
            matches = [r for r in relay_candidates[spot]
                       if abs((datetime.fromisoformat(r["reported_at"].replace("Z", "+00:00")) - at)
                              .total_seconds()) <= MATCH_SECONDS]
            if len(matches) == 1:
                links[matches[0]["message_id"]].append(observation["id"])
        return {"source": source, "recent": recent, "history": reports, "selected": selected,
                "recent_minutes": RECENT_MINUTES, "observations": observations, "links": links}

    def report(self, mid):
        row = self.db.query_one("SELECT phenomenon, is_replay, received_at FROM reports "
                                "WHERE kind='phenomena' AND provider='discord-relay' AND message_id=?", (mid,))
        return self._report_row(row) if row else None


class PublicImageConnection(http.client.HTTPSConnection):
    def connect(self):
        # Connect directly to a checked address while still verifying TLS for the approved hostname.
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for family, socktype, proto, _, sockaddr in addresses:
            ip = ipaddress.ip_address(sockaddr[0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "is_site_local", False):
                continue
            with socket.socket(family, socktype, proto) as raw:
                raw.settimeout(self.timeout)
                try:
                    raw.connect(sockaddr)
                except OSError:
                    continue
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
        raise OSError("Approved image host unavailable")


def fetch_image(url):
    """Read original raster bytes from the approved host. Redirects and proxies are excluded."""
    if not image_url(url):
        raise ValueError("Unsupported image URL")
    ext = url.rsplit(".", 1)[1].lower()
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[ext]
    conn = PublicImageConnection(IMAGE_HOST, timeout=3)
    try:
        conn.request("GET", "/" + url.rsplit("/", 1)[1], headers={"Accept": mime})
        with conn.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() != mime:
                raise ValueError("Unsupported image response")
            data = response.read(MAX_IMAGE_BYTES + 1)
        signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "image/webp": b"RIFF"}
        if (len(data) > MAX_IMAGE_BYTES or not data.startswith(signatures[mime])
                or (mime == "image/webp" and data[8:12] != b"WEBP")):
            raise ValueError("Invalid image")
        return mime, data
    finally:
        conn.close()
