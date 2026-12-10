"""Shared runtime / exclusive installer lock outside a replaceable package.

The lock is cooperative, not a sandbox against another same-user process.
Normal packaged processes (including the watcher and self-check) hold a
shared lock; an updater must hold the exclusive lock. An unresolved
transaction marker prevents a normal startup even after a helper crash.
"""
from __future__ import annotations

import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from .update_transaction import _directory, _regular

PENDING = "transaction.json"


def packaged_location() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    if sys.platform == "win32":
        return Path(sys.executable).absolute().parent
    if sys.platform.startswith("linux") and os.environ.get("APPIMAGE"):
        return Path(os.environ["APPIMAGE"]).absolute()
    return None


def guard_root(install: Path) -> Path:
    install = Path(install)
    canonical = install.parent.resolve() / install.name
    identity = hashlib.sha256(os.path.normcase(str(canonical)).encode("utf-8")).hexdigest()
    return canonical.parent / (".companion-install-lock-" + identity)


def _windows_lock(stream, exclusive):
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                    ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD),
                    ("hEvent", wintypes.HANDLE)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    lock = kernel.LockFileEx
    lock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                     wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(Overlapped)]
    lock.restype = wintypes.BOOL
    unlock = kernel.UnlockFileEx
    unlock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                       wintypes.DWORD, ctypes.POINTER(Overlapped)]
    unlock.restype = wintypes.BOOL
    ov = Overlapped()
    handle = msvcrt.get_osfhandle(stream.fileno())
    # LOCKFILE_FAIL_IMMEDIATELY | optional LOCKFILE_EXCLUSIVE_LOCK.
    if not lock(handle, 1 | (2 if exclusive else 0), 0, 1, 0, ctypes.byref(ov)):
        raise OSError(ctypes.get_last_error(), "Companion installation is in use")
    return lambda: unlock(handle, 0, 1, 0, ctypes.byref(ov))


@contextmanager
def installation_guard(install: Path, *, exclusive: bool):
    root = guard_root(install)
    if not _directory(root.parent):
        raise ValueError("Unsafe installation parent")
    try:
        root.mkdir(mode=0o700, exist_ok=True)
    except PermissionError:
        # Read-only system installations still run normally and retain
        # manual updates. Never bypass an existing guard or pending marker.
        if exclusive or os.path.lexists(root):
            raise
        yield None
        return
    if not _directory(root):
        raise ValueError("Unsafe installation guard directory")
    path = root / "runtime.lock"
    if os.path.lexists(path) and not _regular(path):
        raise ValueError("Unsafe installation guard file")
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                release = _windows_lock(stream, exclusive)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                release = lambda: fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            raise ValueError("Another update or Companion process is using this installation") from exc
        try:
            if not exclusive and os.path.lexists(root / PENDING):
                raise ValueError("An interrupted Companion update requires recovery before startup")
            yield root
        finally:
            release()
