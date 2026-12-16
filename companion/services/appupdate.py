"""Companion application update checks (separate from PokeMMO news and reference data), 2026-11-24.

* Looks only at published GitHub *releases* of the approved repository — never at branches or develop commits.
* Stable channel ignores pre-releases; the pre-release channel includes them. Drafts are never offered.
* Never installs or restarts anything by itself. A download is verified against the release's SHA256SUMS file,
  whose Ed25519 signature (SHA256SUMS.sig) must verify with the pinned maintainer key (APP_UPDATE_PUBLIC_KEY).
  Without a configured key the Companion only links to the release page.
* The player installs the verified file when it suits them; personal data lives in the data folder, separate
  from the installed application, and is never touched by an update.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sys
import threading
import time
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path
from typing import Callable

from .. import __version__
from ..release import parse_version, release_channel
from ..storage import StorageClosedError

log = logging.getLogger("companion.appupdate")
RELEASES_URL = "https://api.github.com/repos/haqzo/PokeMMO-Companion/releases?per_page=20"
APPROVED_DOWNLOAD_PREFIXES = ("https://github.com/haqzo/PokeMMO-Companion/releases/download/",)
APP_UPDATE_PUBLIC_KEY = "q+mdnoWnEGwc8i/o8g4Pg5Lx3QiudlOQdut70y+vecs="  # base64 raw Ed25519 public key
CHECK_HOURS = 24
MAX_RELEASES_BYTES = 2_000_000
MAX_DOWNLOAD_BYTES = 600_000_000


def validate_response_url(response) -> None:
    """Only trusted HTTPS GitHub hosts may serve release metadata or assets."""
    if not hasattr(response, "geturl"):
        return  # injected test response
    url = urlsplit(response.geturl())
    allowed = {"github.com", "api.github.com", "release-assets.githubusercontent.com",
               "objects.githubusercontent.com", "github-releases.githubusercontent.com"}
    if url.scheme != "https" or url.hostname not in allowed or url.username or url.password or url.port not in (None, 443):
        raise ValueError("Release response redirected outside approved HTTPS hosts")


def newer(a: str, b: str) -> bool:
    pa, pb = parse_version(a), parse_version(b)
    return bool(pa and pb and pa > pb)


def platform_assets(assets: list[dict], platform: str, version: str | None = None) -> list[dict]:
    suffix = {"linux": r"-x86_64\.AppImage", "windows": r"-windows-x86_64\.zip"}.get(platform)
    if not suffix:
        return []
    pattern = re.compile(r"PokeMMO-Companion-(v?[0-9A-Za-z.-]+)" + suffix)
    return [asset for asset in assets
            if isinstance(asset.get("name"), str) and (match := pattern.fullmatch(asset["name"]))
            and parse_version(match[1]) and (version is None or match[1].lstrip("v") == version)]


class AppUpdateChecker:
    def __init__(self, storage, settings, bus=None, opener: Callable | None = None, public_key: str | None = None,
                 current: str = __version__):
        self.db, self.settings, self.bus = storage, settings, bus
        self.opener = opener or (lambda url, timeout: urllib.request.urlopen(urllib.request.Request(url, headers={
            "User-Agent": f"PokeMMO-Companion/{__version__}", "Accept": "application/vnd.github+json"}), timeout=timeout))
        self.public_key = APP_UPDATE_PUBLIC_KEY if public_key is None else public_key
        self.current = current
        self._stop = threading.Event()
        self._thread = None
        self.progress: dict = {}
        self._download_lock = threading.Lock()
        self._prompt_lock = threading.Lock()
        self._prompted_versions: set[str] = set()

    def status(self) -> dict:
        st = self.db.get_setting("app_updates.cache", None) or {}
        channel = self.settings.get("app_updates.channel") or "stable"
        if st.get("channel") != channel:
            st = {}
        latest = st.get("latest")
        if latest and channel == "stable" and release_channel(latest["version"], latest["prerelease"]) != "stable":
            latest = None
        if latest:
            platform = "windows" if sys.platform == "win32" else sys.platform
            latest = {**latest, "packages": platform_assets(latest["assets"], platform, latest["version"])}
        names = {a["name"] for a in latest["assets"]} if latest else set()
        ready = bool(self.public_key and latest and latest["packages"] and {"SHA256SUMS", "SHA256SUMS.sig"} <= names)
        available = bool(latest and newer(latest["version"], self.current))
        download = dict(self.progress) if self.progress else None
        # Terminal success is specific to the selected release and channel.
        # Never delete the saved package or its signed proofs when selection changes.
        if download and download.get("state") == "verified" and not (
                available and ready and download.get("channel") == channel
                and download.get("version") == latest["version"]
                and download.get("asset") in {a["name"] for a in latest["packages"]}):
            download = None
        from .update_launch import install_supported
        return {"current": self.current, "channel": channel, "download_ready": ready,
                "install_supported": install_supported(),
                "auto": bool(self.settings.get("app_updates.auto_check")), "verified_downloads": bool(self.public_key),
                **{k: v for k, v in st.items() if not k.startswith("_")},
                "latest": latest, "available": available, "download": download}

    def claim_prompt(self) -> dict | None:
        """One applicable published version per process, shared across native surfaces."""
        with self._prompt_lock:
            st = self.status()
            if not st["auto"] or not st.get("ok") or not st["available"] or not st["latest"]["packages"]:
                return None
            version = st["latest"]["version"]
            if version in self._prompted_versions:
                return None
            self._prompted_versions.add(version)
            return st

    def check(self, timeout: float = 15.0) -> dict:
        channel = self.settings.get("app_updates.channel") or "stable"
        res: dict = {"checked_at": _now(), "channel": channel}
        try:
            with self.opener(RELEASES_URL, timeout) as resp:
                validate_response_url(resp)
                body = resp.read(MAX_RELEASES_BYTES + 1)
            if len(body) > MAX_RELEASES_BYTES:
                raise ValueError("release list too large")
            releases = json.loads(body)
            if not isinstance(releases, list):
                raise ValueError("unexpected response")
        except Exception as exc:
            res.update(ok=False, error=f"{type(exc).__name__}: {str(exc)[:160]}")
            cached = self.db.get_setting("app_updates.cache", None) or {}
            self.db.set_settings({"app_updates.cache": {**(cached if cached.get("channel") == channel else {}), **res}})
            return self.status()
        cands = [r for r in releases if isinstance(r, dict) and not r.get("draft") and parse_version(r.get("tag_name"))
                 and (channel == "prerelease" or release_channel(r["tag_name"], r.get("prerelease")) == "stable")]
        cands.sort(key=lambda r: parse_version(r["tag_name"]), reverse=True)
        latest = cands[0] if cands else None
        res.update(ok=True, releases_seen=len(releases), latest=None)
        if latest:
            version = latest["tag_name"].strip().lstrip("v")
            assets = latest.get("assets")
            if not isinstance(assets, list):
                assets = []
            res["latest"] = {"version": version, "name": latest.get("name") or latest["tag_name"],
                             "prerelease": release_channel(latest["tag_name"], latest.get("prerelease")) != "stable", "published_at": latest.get("published_at"),
                             "url": latest.get("html_url"), "notes": str(latest.get("body") or "")[:20000],
                             "assets": [{"name": a.get("name"), "url": a.get("browser_download_url"), "bytes": a.get("size")}
                                        for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str)
                                        and a.get("state", "uploaded") == "uploaded"]}
        self.db.set_settings({"app_updates.cache": res})
        status = self.status()
        if self.bus and status.get("available"):
            self.bus.publish("app_update", {"version": status["latest"]["version"]})
        return status

    def download(self, asset_name: str, dest_dir: Path, timeout: float = 60.0) -> dict:
        """Single verified download at a time; partial bytes never become packages."""
        if not self._download_lock.acquire(blocking=False):
            raise ValueError("An update download is already running")
        try:
            self.progress = {}
            return self._download(asset_name, dest_dir, timeout)
        except Exception:
            self.progress.update(state="failed")
            if self.bus:
                self.bus.publish("app_update", {"download_state": "failed"})
            raise
        finally:
            self._download_lock.release()

    def _download(self, asset_name: str, dest_dir: Path, timeout: float) -> dict:
        status = self.status()
        latest = status.get("latest")
        if not latest or not status.get("available"):
            raise ValueError("No update available")
        if not self.public_key:
            raise ValueError("Verified downloads are not configured in this build — use the release page")
        a = next((item for item in latest["packages"] if item["name"] == asset_name), None)
        if not a:
            raise ValueError("This package is not available for your platform")
        assets = {item["name"]: item for item in latest["assets"]}
        sums, sig = assets.get("SHA256SUMS"), assets.get("SHA256SUMS.sig")
        if not sums or not sig:
            raise ValueError("This release has no checksum file, so it cannot be verified")
        for x in (a, sums, sig):
            if not str(x["url"]).startswith(APPROVED_DOWNLOAD_PREFIXES):
                raise ValueError("Download is not from the approved release location")
        self.progress = {"asset": asset_name, "channel": status["channel"], "version": latest["version"],
                         "bytes": 0, "total": int(a.get("bytes") or 0), "state": "verifying"}
        if self.bus:
            self.bus.publish("app_update", {"download_state": "verifying"})
        sums_body = self._get(sums["url"], 1_000_000, timeout)
        sig_body = self._get(sig["url"], 10_000, timeout)
        from .update_stage import signed_digest
        expected = signed_digest(sums_body, sig_body, self.public_key, asset_name)
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        part = dest_dir / (asset_name + ".part")
        h = hashlib.sha256()
        total = int(a.get("bytes") or 0)
        got = 0
        self.progress.update(bytes=0, total=total, state="downloading")
        if self.bus:
            self.bus.publish("app_update", {"download_state": "downloading"})
        try:
            with self.opener(a["url"], timeout) as resp, open(part, "wb") as f:
                validate_response_url(resp)
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Download is larger than allowed")
                    h.update(chunk)
                    f.write(chunk)
                    self.progress.update(bytes=got)
                    if self.bus:
                        self.bus.publish("app_update", {"progress": got, "total": total})
            if h.hexdigest() != expected:
                raise ValueError("Downloaded file does not match its checksum — deleted")
            final = dest_dir / asset_name
            part.replace(final)
            # Keep the original signed proof beside each verified download. A
            # later installer must verify it again, not trust cached status.
            for suffix, content in ((".SHA256SUMS", sums_body), (".SHA256SUMS.sig", sig_body)):
                proof = final.with_name(final.name + suffix)
                temp = proof.with_name(proof.name + ".part")
                try:
                    temp.write_bytes(content)
                    temp.replace(proof)
                finally:
                    temp.unlink(missing_ok=True)
        finally:
            part.unlink(missing_ok=True)
        self.progress.update(state="verified", path=str(final))
        if self.bus:
            self.bus.publish("app_update", {"download_state": "verified"})
        return {"path": str(final), "sha256": expected, "verified": True}

    def _get(self, url: str, limit: int, timeout: float) -> bytes:
        with self.opener(url, timeout) as resp:
            validate_response_url(resp)
            body = resp.read(limit + 1)
        if len(body) > limit:
            raise ValueError("download larger than allowed")
        return body

    def start_auto(self) -> None:
        if self._thread:
            return

        def loop():
            if self._stop.wait(10):
                return
            while not self._stop.is_set():
                try:
                    if self.settings.get("app_updates.auto_check"):
                        st = self.db.get_setting("app_updates.cache", None) or {}
                        if time.time() - st.get("_epoch", 0) >= CHECK_HOURS * 3600:
                            self.check()
                            self.db.set_settings({"app_updates.cache": {**(self.db.get_setting("app_updates.cache", None) or {}), "_epoch": time.time()}})
                except StorageClosedError:
                    if self._stop.is_set():      # Companion is closing: stop here, nothing left to save
                        return
                    raise
                except Exception:  # pragma: no cover
                    log.exception("update check failed")
                if self._stop.wait(3600):
                    return
        self._thread = threading.Thread(target=loop, name="app-update-check", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
