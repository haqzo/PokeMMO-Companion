"""Explicit offline helper orchestration. Not wired to the public update UI.

An independently running, signed current package is the helper. Normal
packaged launches share the installation lock and refuse a pending marker.
The new package is never launched against a real profile before commitment.
Both original signed archives/proofs must be available locally; no download
or signing key generation is performed by this process.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .. import __version__
from ..instance import InstanceLock
from .appupdate import APP_UPDATE_PUBLIC_KEY
from .install_guard import installation_guard, packaged_location, PENDING
from .update_health import create_job, confirm_report, _read_json
from .update_stage import prepare_downloaded_package
from .update_swap import inventory, prepare_swap, PackageSwap, PREFIX
from .update_transaction import prepare_offline, _write_journal, _sync_directory, _regular, _directory


def child_environment() -> dict:
    env = os.environ.copy()
    for key in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH", "LD_PRELOAD",
                "PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                "QTWEBENGINEPROCESS_PATH", "POKEMMO_COMPANION_DATA", "POKEMMO_DUMPS_DIR",
                "COMPANION_LIVE_HTTPS_REPORT"):
        env.pop(key, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def start_detached(argv: list[str], cwd: Path):
    options = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
    return subprocess.Popen(argv, cwd=cwd, env=child_environment(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)


def wait_for_parent(pid: int, timeout: float = 90.0) -> None:
    if pid <= 1 or pid == os.getpid():
        raise ValueError("Invalid update parent process")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            if ctypes.get_last_error() == 87:  # no such process
                return
            raise ValueError("Could not verify that Companion has exited")
        try:
            if kernel.WaitForSingleObject(handle, int(timeout * 1000)) != 0:
                raise ValueError("Companion did not exit; update was not installed")
        finally:
            kernel.CloseHandle(handle)
    else:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)  # existence check only, never terminate
            except ProcessLookupError:
                return
            time.sleep(0.25)
        raise ValueError("Companion did not exit; update was not installed")


def _probe_installed(install: Path, platform: str, job: Path) -> None:
    exe = install if platform == "linux" else install / "pokemmo-companion.exe"
    env = child_environment()
    env["COMPANION_NO_SPAWN"] = "1"
    run = subprocess.run([str(exe), "--internal-update-health", str(job)], cwd=job, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, timeout=100, check=False)
    if run.returncode != 0:
        raise ValueError("New package did not pass the native startup probe")


def _marker(guard: Path, swap: PackageSwap, profile: Path, current: str, target: str) -> dict:
    return {"format": 1, "kind": "pending_install", "swap": swap.work.name,
            "profile": str(profile), "current": current, "target": target,
            "platform": swap.platform, "old": swap.old, "new": swap.new}


def _clear(guard: Path) -> None:
    (guard / PENDING).unlink()
    _sync_directory(guard)


def run_offline(*, profile: Path, install: Path, helper: Path,
                old_package: Path, new_package: Path, current: str, target: str,
                platform: str, channel: str, public_key: str, recover: bool = False,
                probe_runner=_probe_installed) -> dict:
    profile, install, helper = map(Path, (profile, install, helper))
    if not _directory(profile) or not _regular(profile / "companion.sqlite3"):
        raise ValueError("Expected an existing Companion profile")
    profile = profile.resolve()
    if not _directory(install.parent):
        raise ValueError("Unsafe installation parent")
    install = install.parent.resolve() / install.name
    helper = helper.resolve()
    # The helper and all work must be outside the package being replaced.
    if (helper.is_relative_to(install) or install.is_relative_to(helper)
            or profile.is_relative_to(install) or install.is_relative_to(profile)
            or helper.is_relative_to(profile) and helper == profile):
        raise ValueError("Helper, profile and installation must be separate")
    old_package, new_package = Path(old_package).absolute(), Path(new_package).absolute()
    if any(p.resolve().is_relative_to(install) or p.resolve().is_relative_to(helper)
           for p in (old_package, new_package)):
        raise ValueError("Signed package originals must be outside the installations")
    with installation_guard(install, exclusive=True) as guard:
        pending = guard / PENDING
        if os.path.lexists(pending) != recover:
            raise ValueError("Use explicit recovery for an interrupted update; otherwise no pending update may exist")
        updates = profile / "updates"
        updates.mkdir(exist_ok=True)
        if not _directory(updates):
            raise ValueError("Unsafe profile updates directory")
        with tempfile.TemporaryDirectory(prefix="verify-", dir=updates) as tmp:
            root = Path(tmp)
            # Verify the exact CURRENT release independently, not using the
            # installed tree's digest as an authorization. The 0.0.0 floor
            # is only a staging gate; this package is never offered as an upgrade.
            old = prepare_downloaded_package(old_package, root / "old",
                public_key=public_key, current="0.0.0", target=current, platform=platform, channel="prerelease")
            new = prepare_downloaded_package(new_package, root / "new",
                public_key=public_key, current=current, target=target, platform=platform, channel=channel)
            old_id = inventory(Path(old["payload"]), platform)[0]
            new_id = inventory(Path(new["payload"]), platform)[0]
            if inventory(helper, platform)[0] != old_id:
                raise ValueError("Independent helper does not match the signed current package")
            if recover:
                data = _read_json(pending)
                name = data.get("swap")
                if not isinstance(name, str) or not re.fullmatch(r"\.companion-swap-[A-Za-z0-9_-]+", name):
                    raise ValueError("Invalid recovery marker; preserve files for manual recovery")
                swap = PackageSwap(install, install.parent / name, platform, old_id, new_id)
                if data != _marker(guard, swap, profile, current, target):
                    raise ValueError("Recovery marker does not match signed packages and profile")
                lock = InstanceLock(profile)
                if not lock.acquire():
                    raise ValueError("Close Companion before recovering its update")
                try:
                    state = swap.rollback_before_startup()
                    _clear(guard)
                    return {"state": state, "swap": str(swap.work)}
                finally:
                    lock.release_lock_only()
            with prepare_offline(profile=profile, install=install, transactions=updates / "transactions",
                    stage=Path(new["stage"]), package_name=Path(new["package"]).name,
                    public_key=public_key, current=current, target=target, platform=platform, channel=channel) as (work, record):
                fresh = work / record["package"]
                payload = fresh if platform == "linux" else fresh.parent / "expanded" / "pokemmo-companion"
                if inventory(payload, platform)[0] != new_id:
                    raise ValueError("Fresh staging differs from independently verified payload")
                swap = prepare_swap(install, payload, platform=platform, old=old_id, new=new_id)
                job, request = create_job(work, record["database"], target)
                # Record before touching the installation. Normal packaged
                # startup refuses this marker even after process termination.
                _write_journal(guard, _marker(guard, swap, profile, current, target))
                try:
                    swap.activate()
                    probe_runner(install, platform, job)
                    report = confirm_report(job, request)
                    if swap.state() != "active_unconfirmed":
                        raise ValueError("Installed package changed during health check")
                    _write_journal(work, {**record, "state": "health_confirmed", "health": report})
                except Exception:
                    # No live profile writes have occurred. Rollback retains
                    # the failed package. If rollback cannot be proved, leave
                    # the marker and all artifacts for explicit recovery.
                    swap.rollback_before_startup()
                    _clear(guard)
                    raise
                _clear(guard)
                return {"state": "installed_health_confirmed", "swap": str(swap.work),
                        "transaction": str(work), "health": report}


def helper_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="Companion offline update helper")
    for option in ("profile", "install", "old-package", "new-package", "target"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--channel", choices=("stable", "prerelease"), required=True)
    parser.add_argument("--recover", action="store_true")
    parser.add_argument("--wait-for-pid", type=int)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--confirm-offline-update", action="store_true", required=True)
    args = parser.parse_args(argv)
    helper = packaged_location()
    if helper is None:
        raise ValueError("An independent signed packaged helper is required")
    platform = "windows" if sys.platform == "win32" else "linux"
    if args.wait_for_pid is not None:
        wait_for_parent(args.wait_for_pid)
    result = run_offline(profile=Path(args.profile), install=Path(args.install), helper=helper,
        old_package=Path(args.old_package), new_package=Path(args.new_package),
        current=__version__, target=args.target, platform=platform, channel=args.channel,
        public_key=APP_UPDATE_PUBLIC_KEY, recover=args.recover)
    print(result["state"])
    if args.restart and not args.recover and result["state"] == "installed_health_confirmed":
        install = Path(args.install).resolve()
        exe = install if platform == "linux" else install / "pokemmo-companion.exe"
        start_detached([str(exe), "--data-dir", str(Path(args.profile).resolve())], exe.parent)
    return 0
