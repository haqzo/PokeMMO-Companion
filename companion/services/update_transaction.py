"""Offline application update transaction preparation.

This module is deliberately not exposed via a CLI, API or UI. It never
replaces an installed file, restores a database, or launches a package.
The future independent helper must hold the profile and installation locks
through activation, and implement native startup/migration/rollback gates.
A journal is a recovery record, not authorization to execute a package.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
from contextlib import contextmanager, closing
from pathlib import Path

from ..config import Paths
from ..instance import InstanceLock
from ..release import parse_version
from .update_stage import reprepare_staged_package

JOURNAL_NAME = "transaction.json"
JOURNAL_LIMIT = 64 * 1024
RESERVE_BYTES = 16 * 1024 * 1024


def _regular(path: Path) -> bool:
    try:
        info = path.lstat()
        return stat.S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
    except OSError:
        return False


def _directory(path: Path) -> bool:
    try:
        info = path.lstat()
        return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
    except OSError:
        return False


def _sync_directory(path: Path) -> None:
    # POSIX directory fsync persists renames. Windows does not expose a
    # portable directory-fsync operation through Python's os.open.
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _sync_file(path: Path) -> None:
    with path.open("r+b") as stream:
        os.fsync(stream.fileno())


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_journal(directory: Path, record: dict) -> None:
    raw = json.dumps(record, sort_keys=True, ensure_ascii=True, indent=2).encode("utf-8")
    if len(raw) > JOURNAL_LIMIT:
        raise ValueError("Update journal exceeds size limit")
    fd, filename = tempfile.mkstemp(prefix=".journal-", dir=directory)
    temp = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, directory / JOURNAL_NAME)
        _sync_directory(directory)
    finally:
        temp.unlink(missing_ok=True)


def _schema(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if not row:
        raise ValueError("Missing Companion database schema")
    try:
        version = int(row[0])
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid Companion database schema") from exc
    if version < 1:
        raise ValueError("Invalid Companion database schema")
    return version


def _snapshot_database(db: Path, target: Path) -> dict:
    """Consistent SQLite copy (including committed WAL data); no migrations.

    Caller must hold the profile lock while preparing and until any future
    activation. Never open the original via Storage(), which can migrate it.
    """
    if not _regular(db):
        raise ValueError("Missing or unsafe Companion database")
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = db.with_name(db.name + suffix)
        if os.path.lexists(sidecar) and not _regular(sidecar):
            raise ValueError("Unsafe SQLite sidecar")
    if os.path.lexists(target):
        raise ValueError("Update backup already exists")
    # Read-only SQLite connection may access WAL/SHM to read committed pages.
    # immutable=1 would silently ignore an uncheckpointed WAL and is unsafe.
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as src:
        version = _schema(src)
        pages = src.execute("PRAGMA page_count").fetchone()[0]
        page_size = src.execute("PRAGMA page_size").fetchone()[0]
        if shutil.disk_usage(target.parent).free < pages * page_size + RESERVE_BYTES:
            raise ValueError("Insufficient space for update database backup")
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(str(target), timeout=5)) as dest:
                src.backup(dest)
                # A standalone rollback copy must not depend on WAL sidecars.
                if dest.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower() != "delete":
                    raise ValueError("Unable to finalize update database backup")
                if _schema(dest) != version or dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Update database backup did not pass integrity checks")
            _sync_file(target)
            _sync_directory(target.parent)
        except Exception:
            for suffix in ("", "-wal", "-shm", "-journal"):
                target.with_name(target.name + suffix).unlink(missing_ok=True)
            raise
    return {"file": target.name, "schema": version, "bytes": target.stat().st_size,
            "sha256": _digest(target)}


def _validate_install(install: Path, platform: str) -> Path:
    """Recognize only the actual supported packaged layout, not source trees."""
    if platform == "linux":
        if not _regular(install):
            raise ValueError("Expected the original AppImage file")
        with install.open("rb") as stream:
            header = stream.read(12)
        if header[:4] != b"\x7fELF" or header[8:11] != b"AI\x02":
            raise ValueError("Expected the original Type 2 AppImage")
        if not os.access(install, os.X_OK | os.W_OK):
            raise ValueError("AppImage is not writable and executable")
    elif platform == "windows":
        if (not _directory(install) or not _regular(install / "pokemmo-companion.exe")
                or not _directory(install / "_internal")):
            raise ValueError("Expected a portable Companion installation directory")
    else:
        raise ValueError("Unsupported installation platform")
    if not os.access(install.parent, os.W_OK):
        raise ValueError("Installation parent is not writable")
    if os.name == "posix":
        if install.stat().st_uid != os.geteuid() or install.parent.stat().st_uid != os.geteuid():
            raise ValueError("Installation is not owned by the current user")
    return install.resolve()


def _overlap(a: Path, b: Path) -> bool:
    return a.is_relative_to(b) or b.is_relative_to(a)


def read_prepared(directory: Path) -> dict:
    """Read and validate the shape of the preparation record, not its trust.

    A future helper must reverify the signed package and backup bytes, check
    the exact installation identity, and reconcile actual filesystem state.
    Never accept arbitrary paths/commands from a journal.
    """
    directory = Path(directory)
    path = directory / JOURNAL_NAME
    if not _directory(directory) or not _regular(path):
        raise ValueError("Missing or unsafe update journal")
    with path.open("rb") as stream:
        raw = stream.read(JOURNAL_LIMIT + 1)
    if len(raw) > JOURNAL_LIMIT:
        raise ValueError("Update journal exceeds size limit")
    record = json.loads(raw)
    if (not isinstance(record, dict) or record.get("format") != 1
            or record.get("state") != "prepared_not_installed"
            or record.get("platform") not in ("linux", "windows")
            or record.get("transaction") != directory.name
            or not parse_version(record.get("current"))
            or not parse_version(record.get("target"))
            or parse_version(record["target"]) <= parse_version(record["current"])):
        raise ValueError("Invalid update preparation record")
    return record


@contextmanager
def prepare_offline(*, profile: Path, install: Path, transactions: Path,
                    stage: Path, package_name: str, public_key: str,
                    current: str, target: str, platform: str, channel: str):
    """Prepare a fresh signed package, backup and journal under the profile lock.

    The caller supplies the installed path, profile and approved version/key
    independently of downloaded metadata. The lock stays held across the
    yielded context. A retained prepared directory is diagnostic/recovery
    evidence only: do not activate it after releasing the lock. A new
    preparation and snapshot are required. No installation action is enabled.
    """
    profile, install, transactions, stage = map(Path, (profile, install, transactions, stage))
    if not _directory(profile) or not _regular(Paths(profile).db):
        raise ValueError("Expected an existing Companion profile")
    profile = profile.resolve()
    install = _validate_install(install, platform)
    transactions = transactions.resolve()
    stage_resolved = stage.resolve()
    if (_overlap(profile, install) or _overlap(transactions, install)
            or _overlap(transactions, stage_resolved)
            or profile.is_relative_to(transactions) or _overlap(profile / "private", transactions)
            or _overlap(profile / "media", transactions)):
        raise ValueError("Update preparation paths overlap protected data or installation")
    lock_path = profile / "companion.lock"
    if os.path.lexists(lock_path) and not _regular(lock_path):
        raise ValueError("Unsafe profile lock")
    lock = InstanceLock(profile)
    if not lock.acquire():
        raise ValueError("Close Companion before preparing the offline update")
    work = None
    prepared = False
    try:
        transactions.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="transaction-", dir=transactions))
        package = reprepare_staged_package(stage, work / "packages", package_name=package_name,
                                           public_key=public_key, current=current, target=target,
                                           platform=platform, channel=channel)
        backup = _snapshot_database(Paths(profile).db, work / "profile.sqlite3")
        record = {"format": 1, "state": "prepared_not_installed",
                  "transaction": work.name, "current": current, "target": target,
                  "platform": platform, "channel": channel,
                  "package": str(Path(package["package"]).relative_to(work)),
                  "package_sha256": package["sha256"], "database": backup}
        _write_journal(work, record)
        _sync_directory(transactions)
        prepared = True
        yield work, record
    finally:
        try:
            if work is not None and not prepared:
                shutil.rmtree(work)
        finally:
            # Do not delete another instance's metadata or start another app.
            lock.release_lock_only()
