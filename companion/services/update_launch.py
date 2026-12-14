"""Prepare an independent signed updater while the normal app is running.

The public native action stays gated until real packaged update QA. A
development owner can opt in via COMPANION_UPDATE_INSTALL_TEST=1 on a
packaged test install. Never set this for a public release before QA.
No installation or process launch occurs during preparation.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from threading import Event

from ..release import parse_version, package_names
from .appupdate import MAX_RELEASES_BYTES, platform_assets, APPROVED_DOWNLOAD_PREFIXES
from .install_guard import packaged_location
from .update_stage import signed_digest, _copy_verified, prepare_downloaded_package, MAX_PACKAGE
from .update_swap import inventory
from .update_transaction import _regular, _directory

# Explicit release gate; not a user preference and not implicitly enabled.
ENABLE_INSTALL_UI = False
API = "https://api.github.com/repos/haqzo/PokeMMO-Companion/releases/tags/"


def install_supported() -> bool:
    if not ENABLE_INSTALL_UI and os.environ.get("COMPANION_UPDATE_INSTALL_TEST") != "1":
        return False
    install = packaged_location()
    if install is None or not os.access(install.parent, os.W_OK):
        return False
    if os.name == "nt":
        return _directory(install) and _regular(install / "pokemmo-companion.exe")
    return _regular(install) and os.access(install, os.W_OK | os.X_OK)


def _cancelled(cancel: Event) -> None:
    if cancel.is_set():
        raise ValueError("Update preparation cancelled")


def _current_release(checker, platform: str) -> tuple[dict, str]:
    current = checker.current
    if not parse_version(current) or not checker.public_key:
        raise ValueError("Current release cannot be verified")
    # Companion release tags are v-prefixed. The package can use the
    # supported v-prefixed or plain version filename.
    tag = "v" + current.lstrip("v")
    body = checker._get(API + tag, MAX_RELEASES_BYTES, 20)
    release = json.loads(body)
    if (not isinstance(release, dict) or release.get("draft")
            or release.get("tag_name") != tag or not release.get("published_at")):
        raise ValueError("No matching published current release")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise ValueError("Current release has no assets")
    rows = [{"name": a.get("name"), "url": a.get("browser_download_url"), "bytes": a.get("size")}
            for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str)
            and a.get("state", "uploaded") == "uploaded"]
    if len({a["name"] for a in rows}) != len(rows):
        raise ValueError("Ambiguous current release asset names")
    candidates = platform_assets(rows, platform, current.lstrip("v"))
    if len(candidates) != 1:
        raise ValueError("Current release needs exactly one compatible package")
    name = candidates[0]["name"]
    by_name = {a["name"]: a for a in rows}
    for n in (name, "SHA256SUMS", "SHA256SUMS.sig"):
        expected = APPROVED_DOWNLOAD_PREFIXES[0] + tag + "/" + n
        if by_name.get(n, {}).get("url") != expected:
            raise ValueError("Current release proof is missing or not from the approved location")
    return by_name, name


def _retrieve_current(checker, install: Path, work: Path, platform: str,
                      cancel: Event, progress) -> Path:
    assets, name = _current_release(checker, platform)
    _cancelled(cancel)
    sums = checker._get(assets["SHA256SUMS"]["url"], 1_000_000, 30)
    signature = checker._get(assets["SHA256SUMS.sig"]["url"], 10_000, 30)
    digest = signed_digest(sums, signature, checker.public_key, name)
    dest = work / name
    if platform == "linux":
        # The installed AppImage is already the signed old archive. Avoid
        # downloading it a second time; the signed hash must match exactly.
        _copy_verified(install, dest, digest)
    else:
        import hashlib
        count = 0
        h = hashlib.sha256()
        with checker.opener(assets[name]["url"], 60) as response, dest.open("xb") as out:
            from .appupdate import validate_response_url
            validate_response_url(response)
            while chunk := response.read(1024 * 1024):
                _cancelled(cancel)
                count += len(chunk)
                if count > MAX_PACKAGE:
                    raise ValueError("Current package exceeds download limit")
                out.write(chunk)
                h.update(chunk)
                progress(count, int(assets[name].get("bytes") or 0))
            out.flush()
            os.fsync(out.fileno())
        if h.hexdigest() != digest:
            raise ValueError("Current package checksum does not match signed release")
    dest.with_name(name + ".SHA256SUMS").write_bytes(sums)
    dest.with_name(name + ".SHA256SUMS.sig").write_bytes(signature)
    return dest


def prepare_launch(checker, profile: Path, install: Path, platform: str,
                   cancel: Event, progress=lambda *_: None) -> dict:
    """Return a fixed helper command from the approved release selection.

    No remote/user-supplied command or arbitrary local path is executed.
    Called only after native consent; the helper will independently reverify
    everything after the existing application exits.
    """
    profile, install = Path(profile).resolve(), Path(install).resolve()
    if not checker._download_lock.acquire(blocking=False):
        raise ValueError("Another update download or preparation is active")
    work = None
    try:
        _cancelled(cancel)
        status = checker.status()
        latest = status.get("latest")
        download = status.get("download") or {}
        if (not status.get("available") or not status.get("download_ready")
                or not latest or download.get("state") != "verified"):
            raise ValueError("Download a verified available update first")
        packages = latest["packages"]
        name = download.get("asset")
        if name not in {a["name"] for a in packages}:
            raise ValueError("Verified download does not match the selected release")
        target = latest["version"]
        channel = status["channel"]
        updates = profile / "updates"
        if not _directory(updates):
            raise ValueError("Missing or unsafe update download directory")
        package = updates / name
        if str(package.resolve()) != str(Path(download.get("path", "")).resolve()):
            raise ValueError("Verified update path does not match the download directory")
        helper_root = updates / "helpers"
        helper_root.mkdir(exist_ok=True)
        if not _directory(helper_root):
            raise ValueError("Unsafe update helper directory")
        work = Path(tempfile.mkdtemp(prefix="helper-", dir=helper_root))
        # Check the new original before fetching the old package.
        new = prepare_downloaded_package(package, work / "new-check",
            public_key=checker.public_key, current=checker.current,
            target=target, platform=platform, channel=channel)
        shutil.rmtree(Path(new["stage"]))
        _cancelled(cancel)
        old_package = _retrieve_current(checker, install, work, platform, cancel, progress)
        _cancelled(cancel)
        old = prepare_downloaded_package(old_package, work / "old",
            public_key=checker.public_key, current="0.0.0", target=checker.current,
            platform=platform, channel="prerelease")
        helper = Path(old["payload"])
        if inventory(install, platform)[0] != inventory(helper, platform)[0]:
            raise ValueError("Installed app differs from the signed current release; use manual update")
        _cancelled(cancel)
        # Recheck selection after long preparation. A channel change must not
        # cause installation of the previously selected version.
        current_status = checker.status()
        if (current_status["channel"] != channel or not current_status.get("available")
                or (current_status.get("latest") or {}).get("version") != target):
            raise ValueError("Update selection changed; review the update again")
        exe = helper if platform == "linux" else helper / "pokemmo-companion.exe"
        args = [str(exe), "--internal-update-helper", "--profile", str(profile),
                "--install", str(install), "--old-package", str(old_package),
                "--new-package", str(package), "--target", target, "--channel", channel,
                "--confirm-offline-update", "--wait-for-pid", str(os.getpid()), "--restart"]
        # Recovery information is local only, never executed from a journal automatically.
        recovery = args[:-3] + ["--recover"]
        with (work / "RECOVERY.json").open("x", encoding="utf-8") as stream:
            json.dump({"format": 1, "instructions": "Close Companion. Run the independent verified helper with the listed recovery arguments only if an interrupted update marker exists. Keep all backups.", "argv": recovery}, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        return {"argv": args, "target": target, "work": str(work), "channel": channel}
    except BaseException:
        if work is not None:
            shutil.rmtree(work)
        raise
    finally:
        checker._download_lock.release()



def discard_unstarted_launch(profile: Path, plan: dict) -> bool:
    """Remove only a freshly prepared, never-launched helper directory.

    Call only while native consent is still pending or a spawn failed.
    Never use this for an existing transaction, launched helper, or recovery.
    The verified target download and its signed proof are deliberately kept.
    """
    try:
        profile = Path(profile).resolve()
        root = profile / "updates" / "helpers"
        work = Path(plan["work"])
        if (not _directory(profile / "updates") or not _directory(root)
                or not work.is_absolute() or work.parent != root
                or not work.name.startswith("helper-") or not _directory(work)
                or not _regular(work / "RECOVERY.json")):
            return False
        exe = Path(plan["argv"][0])
        if (not exe.is_absolute() or not exe.resolve().is_relative_to(work / "old")
                or not _regular(exe)):
            return False
        shutil.rmtree(work)
        return True
    except (OSError, KeyError, TypeError, IndexError, ValueError):
        # Cleanup failure is not an authorization to delete other paths.
        return False
