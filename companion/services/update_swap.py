"""Internal recoverable package-file swap, not an installer entry point.

Only call under an installation lock and the offline profile lock. The
caller must establish the old and new fingerprints from independently
verified signed releases (not this journal or the installed tree), and
prove the old/new processes are stopped. No launch, profile mutation, or
cleanup of previous/failed packages is performed here. Rollback here is
only for the period BEFORE the new process can touch user data.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..instance import InstanceLock
from .update_transaction import (
    _directory, _regular, _sync_directory, _sync_file, _digest,
    _write_journal, RESERVE_BYTES,
)
from .update_stage import MAX_PACKAGE, MAX_EXPANDED, MAX_MEMBERS

PREFIX = ".companion-swap-"


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def inventory(path: Path, platform: str) -> tuple[str, int]:
    """Bounded exact package identity, including directory names and files.

    A digest produced from an arbitrary installed tree is not trusted proof.
    Compare against a separately verified known package. Never follow links,
    junctions or special files. No directory entries are silently ignored.
    """
    path = Path(path)
    if platform == "linux":
        if not _regular(path) or path.stat().st_size > MAX_PACKAGE:
            raise ValueError("Invalid AppImage inventory")
        return _digest(path), path.stat().st_size
    if platform != "windows" or not _directory(path):
        raise ValueError("Invalid portable installation inventory")
    rows = []
    total = 0
    pending = [path]
    while pending:
        directory = pending.pop()
        for child in directory.iterdir():
            if len(rows) >= MAX_MEMBERS:
                raise ValueError("Installation inventory exceeds file limit")
            relative = child.relative_to(path).as_posix()
            if _directory(child):
                rows.append([relative, "dir"])
                pending.append(child)
            elif _regular(child):
                size = child.stat().st_size
                total += size
                if total > MAX_EXPANDED:
                    raise ValueError("Installation inventory exceeds size limit")
                rows.append([relative, "file", size, _digest(child)])
            else:
                raise ValueError("Installation contains a link or special file")
    rows.sort(key=lambda row: row[0])
    if len({r[0].casefold() for r in rows}) != len(rows):
        raise ValueError("Installation contains ambiguous paths")
    if not _regular(path / "pokemmo-companion.exe") or not _directory(path / "_internal"):
        raise ValueError("Incomplete portable installation")
    return hashlib.sha256(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest(), total


@contextmanager
def installation_lock(install: Path):
    """One cooperative updater per canonical installation across profiles."""
    install = Path(install)
    if not _directory(install.parent):
        raise ValueError("Unsafe installation parent")
    install = install.parent.resolve() / install.name
    identity = hashlib.sha256(os.path.normcase(str(install)).encode("utf-8")).hexdigest()
    root = install.parent / (".companion-install-lock-" + identity)
    root.mkdir(mode=0o700, exist_ok=True)
    if not _directory(root):
        raise ValueError("Unsafe installation lock directory")
    lock = InstanceLock(root)
    if _exists(lock.lock_path) and not _regular(lock.lock_path):
        raise ValueError("Unsafe installation lock file")
    if not lock.acquire():
        raise ValueError("Another update is using this installation")
    try:
        yield install
    finally:
        lock.release_lock_only()


def _copy(path: Path, target: Path, platform: str, expected: str, mode: int = 0o700):
    if _exists(target):
        raise ValueError("Swap destination already exists")
    if inventory(path, platform)[0] != expected:
        raise ValueError("Package identity changed before copying")
    if platform == "linux":
        with path.open("rb") as inp, target.open("xb") as out:
            shutil.copyfileobj(inp, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        target.chmod(mode)
        _sync_file(target)
    else:
        # Preserve unexpected links as links, never follow them; the inventory
        # validation below rejects them. This is a private sibling stage.
        shutil.copytree(path, target, symlinks=True)
        for directory, dirs, files in os.walk(target, followlinks=False):
            for name in files:
                child = Path(directory) / name
                if not _regular(child):
                    raise ValueError("Unsafe copied package file")
                _sync_file(child)
            for name in dirs:
                if not _directory(Path(directory) / name):
                    raise ValueError("Unsafe copied package directory")
        for directory, _, _ in os.walk(target, topdown=False, followlinks=False):
            _sync_directory(Path(directory))
    if inventory(target, platform)[0] != expected:
        raise ValueError("Copied package identity does not match signed package")
    _sync_directory(target.parent)


class PackageSwap:
    """Reconstruct using caller-trusted paths and identities, not journal paths.

    The install-wide and profile locks are external lifetime requirements.
    On a crash, inspect actual filesystem identities before any rename.
    Unknown or modified packages are left untouched for manual recovery.
    """
    def __init__(self, install: Path, work: Path, platform: str, old: str, new: str):
        install, work = Path(install), Path(work)
        if (platform not in ("linux", "windows") or old == new
                or not all(isinstance(d, str) and re.fullmatch(r"[a-f0-9]{64}", d) for d in (old, new))
                or not _directory(install.parent) or not _directory(work)
                or not work.name.startswith(PREFIX)
                or work.parent.resolve() != install.parent.resolve()
                or work.resolve() == install.resolve()
                or work.stat().st_dev != install.parent.stat().st_dev):
            raise ValueError("Invalid same-filesystem swap identity")
        self.install = install.parent.resolve() / install.name
        self.work = work.resolve()
        self.platform, self.old, self.new = platform, old, new
        self.incoming = self.work / "incoming"
        self.previous = self.work / "previous"
        self.failed = self.work / "failed"

    def _identity(self, path: Path) -> str:
        if not _exists(path):
            return "missing"
        try:
            digest, _ = inventory(path, self.platform)
        except (OSError, ValueError):
            return "unknown"
        return "old" if digest == self.old else "new" if digest == self.new else "unknown"

    def state(self) -> str:
        a, b, c, d = (self._identity(p) for p in (self.install, self.incoming, self.previous, self.failed))
        if self.platform == "linux":
            states = {
                ("old", "new", "old", "missing"): "ready",
                ("new", "missing", "old", "missing"): "active_unconfirmed",
                ("new", "missing", "old", "new"): "active_unconfirmed",
                ("old", "missing", "old", "new"): "rolled_back",
            }
        else:
            states = {
                ("old", "new", "missing", "missing"): "ready",
                ("missing", "new", "old", "missing"): "old_moved",
                ("new", "missing", "old", "missing"): "active_unconfirmed",
                ("missing", "missing", "old", "new"): "rollback_gap",
                ("old", "missing", "missing", "new"): "rolled_back",
            }
        return states.get((a, b, c, d), "manual_recovery")

    def _record(self, state: str) -> None:
        _write_journal(self.work, {"format": 1, "kind": "package_swap",
                                  "state": state, "platform": self.platform,
                                  "old": self.old, "new": self.new})

    def _move(self, src: Path, dst: Path, *, replace: bool = False) -> None:
        if not replace and _exists(dst):
            raise ValueError("Refusing to overwrite an existing swap destination")
        if replace:
            os.replace(src, dst)
        else:
            os.rename(src, dst)
        _sync_directory(src.parent)
        if src.parent != dst.parent:
            _sync_directory(dst.parent)

    def activate(self) -> None:
        """Swap only files; no new process may start until health gate exists."""
        if self.state() != "ready":
            raise ValueError("Package swap is not ready")
        self._record("activate_intent")
        if self.platform == "windows":
            self._move(self.install, self.previous)
            self._record("old_moved")
            # An interrupted or locked rename is reconciled from actual files.
            # Do not silently overwrite a new file at the installation path.
            if self.state() != "old_moved":
                raise ValueError("Installation changed during swap")
            self._move(self.incoming, self.install)
        else:
            # Previous AppImage is already copied and verified, so activation
            # is a single atomic replacement at the original executable path.
            self._move(self.incoming, self.install, replace=True)
        if self.state() != "active_unconfirmed":
            raise ValueError("Activation needs manual recovery")
        self._record("active_unconfirmed")

    def rollback_before_startup(self) -> str:
        """Only for stopped processes before any new-version profile writes.

        Retains the rejected package and previous data backup. Never restores
        a database or assumes migration compatibility. A later startup
        coordinator must enforce the pre-startup condition.
        """
        state = self.state()
        if state in ("ready", "rolled_back"):
            return state
        if state not in ("old_moved", "active_unconfirmed", "rollback_gap"):
            raise ValueError("Unknown package state; manual recovery required")
        self._record("rollback_intent")
        if self.platform == "windows":
            if state == "active_unconfirmed":
                self._move(self.install, self.failed)
                if self.state() != "rollback_gap":
                    raise ValueError("Installation changed during rollback")
            self._move(self.previous, self.install)
        else:
            mode = stat.S_IMODE(self.previous.stat().st_mode) & 0o777
            if not _exists(self.failed):
                _copy(self.install, self.failed, self.platform, self.new, mode)
            # Unique temporary name supports a retry after a failed copy.
            with tempfile.TemporaryDirectory(prefix="rollback-", dir=self.work) as tmp:
                restore = Path(tmp) / "old"
                _copy(self.previous, restore, self.platform, self.old, mode)
                self._move(restore, self.install, replace=True)
        result = self.state()
        if result not in ("ready", "rolled_back"):
            raise ValueError("Rollback needs manual recovery")
        self._record(result)
        return result


def prepare_swap(install: Path, payload: Path, *, platform: str, old: str, new: str) -> PackageSwap:
    """Prepare a same-filesystem sibling using trusted signed identities.

    Call under installation_lock and the offline profile lock. Retains the
    exact previous package (copy on Linux, rename on Windows at activation).
    No installation is touched before activate() is explicitly called.
    """
    install, payload = Path(install), Path(payload)
    if not _directory(install.parent):
        raise ValueError("Unsafe installation parent")
    install = install.parent.resolve() / install.name
    if payload.resolve().is_relative_to(install) or install.resolve().is_relative_to(payload.resolve()):
        raise ValueError("Overlapping package and installation")
    existing, old_size = inventory(install, platform)
    incoming, new_size = inventory(payload, platform)
    if existing != old or incoming != new or old == new:
        raise ValueError("Installation or payload does not match approved package identity")
    need = new_size + (old_size if platform == "linux" else 0) + RESERVE_BYTES
    if shutil.disk_usage(install.parent).free < need:
        raise ValueError("Insufficient installation staging space")
    work = Path(tempfile.mkdtemp(prefix=PREFIX, dir=install.parent))
    try:
        swap = PackageSwap(install, work, platform, old, new)
        mode = stat.S_IMODE(install.stat().st_mode) & 0o777 if platform == "linux" else 0o700
        _copy(payload, swap.incoming, platform, new, mode)
        if platform == "linux":
            _copy(install, swap.previous, platform, old, mode)
        if swap.state() != "ready":
            raise ValueError("Installation changed while preparing swap")
        swap._record("ready")
        _sync_directory(work.parent)
        return swap
    except Exception:
        shutil.rmtree(work)
        raise
