"""Isolated native health and migration probe for verified package updates.

The parent creates a unique job containing only a consistent database copy.
No original profile is accepted. Migrate the copy using Storage alone;
run the real Qt shell with a separate empty profile, no background workers.
Reports contain only a nonce, version, schema and success flags.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .. import __version__
from ..release import parse_version
from .update_transaction import _directory, _regular, _digest, _schema, _sync_file, _sync_directory

REQUEST = "request.json"
REPORT = "report.json"
SNAPSHOT = "snapshot.sqlite3"
LIMIT = 8192


def _read_json(path: Path) -> dict:
    if not _regular(path):
        raise ValueError("Missing or unsafe health record")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Oversized health record")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Invalid health record")
    return value


def _create_json(path: Path, value: dict) -> None:
    raw = json.dumps(value, sort_keys=True).encode()
    if len(raw) > LIMIT:
        raise ValueError("Oversized health record")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(path.parent)


def create_job(work: Path, backup: dict, target: str) -> tuple[Path, dict]:
    source = Path(work) / "profile.sqlite3"
    if (backup.get("file") != source.name or not _regular(source)
            or _digest(source) != backup.get("sha256") or not parse_version(target)):
        raise ValueError("Invalid health database snapshot")
    job = Path(tempfile.mkdtemp(prefix="health-", dir=work))
    shutil.copyfile(source, job / SNAPSHOT)
    _sync_file(job / SNAPSHOT)
    request = {"format": 1, "nonce": secrets.token_hex(32), "target": target,
               "source_schema": backup["schema"], "sha256": backup["sha256"]}
    _create_json(job / REQUEST, request)
    return job, request


def load_request(job: Path, version: str) -> dict:
    if not _directory(job) or not job.name.startswith("health-"):
        raise ValueError("Expected an isolated health job")
    request = _read_json(job / REQUEST)
    if (request.get("format") != 1
            or not isinstance(request.get("nonce"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", request["nonce"])
            or not parse_version(request.get("target"))
            or parse_version(request["target"]) != parse_version(version)
            or type(request.get("source_schema")) is not int or request["source_schema"] < 1
            or not _regular(job / SNAPSHOT) or _digest(job / SNAPSHOT) != request.get("sha256")
            or os.path.lexists(job / REPORT)):
        raise ValueError("Health job does not match this package or snapshot")
    return request


def migrate_copy(job: Path, request: dict) -> int:
    from ..storage import Storage, SCHEMA_VERSION
    with tempfile.TemporaryDirectory(prefix="migration-", dir=job) as temp:
        dest = Path(temp) / "companion.sqlite3"
        shutil.copyfile(job / SNAPSHOT, dest)
        with closing(sqlite3.connect(dest)) as conn:
            if _schema(conn) != request["source_schema"]:
                raise ValueError("Snapshot schema mismatch")
        storage = Storage(dest, Path(temp) / "backups")
        try:
            row = storage.query_one("SELECT value FROM meta WHERE key='schema_version'")
            actual = int(row["value"]) if row else 0
            if actual != SCHEMA_VERSION or actual < request["source_schema"]:
                raise ValueError("Unexpected migrated schema")
            if storage.query("PRAGMA integrity_check") != [{"integrity_check": "ok"}]:
                raise ValueError("Migrated database integrity check failed")
        finally:
            storage.close()
        return actual


def native_smoke(job: Path) -> bool:
    from PySide6.QtCore import QCoreApplication, QTimer, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from ..app import AppContext
    from ..server import CompanionServer
    from ..shell.qt_shell import QSS, QtShell
    from .. import APP_NAME
    from ..__main__ import choose_qt_platform
    import sys

    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    backend = choose_qt_platform("auto", None)
    app = QApplication([sys.argv[0], "-platform", backend] if backend else [sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(QSS)
    app.setQuitOnLastWindowClosed(False)
    profile = Path(tempfile.mkdtemp(prefix="native-", dir=job))
    ctx = AppContext(str(profile))
    server = None
    shell = None
    passed = False
    try:
        from ..settings import DEFAULTS
        settings = {"app.onboarded": True, "app.last_route": "#/home",
                    "app.language": "en", "app.restore_popouts": False,
                    "app.start_minimized": False, "live.ntfy.enabled": False,
                    "live.phenomena.enabled": False, "app_updates.auto_check": False,
                    "reference.auto_update": False, "updates.auto_check": False,
                    "backup.auto_hours": 0, "game.watch": False,
                    "home.sections": ["roamers", "live", "update", "news", "events", "quick"]}
        ctx.settings.update({k: v for k, v in settings.items() if k in DEFAULTS})
        if len(ctx.dex.species) < 649:
            return False
        server = CompanionServer(ctx, 0).start()
        shell = QtShell(ctx, server, app)
        shell.main.show()
        view = shell.main.view
        waiting = False
        finished = False
        timer = QTimer()
        timer.setInterval(250)

        def finish(ok=False):
            nonlocal passed, finished
            if finished:
                return
            finished = True
            passed = bool(ok)
            timer.stop()
            shell.quit()

        def result(ok):
            nonlocal waiting
            waiting = False
            if ok is True and not finished:
                # Reject Qt's offscreen/minimal plugins: not native desktop evidence.
                finish(app.platformName() not in ("offscreen", "minimal")
                       and shell.main.isVisible() and view.page().renderProcessPid() > 0)

        def poll():
            nonlocal waiting
            if not waiting and not finished:
                waiting = True
                view.page().runJavaScript(
                    "Boolean(location.hash === '#/home' && document.querySelector('.home-page')"
                    " && document.querySelector('.home-roamers img')"
                    " && [...document.querySelectorAll('.home-roamers img')].every(i => i.complete && i.naturalWidth > 0))",
                    result)
        view.page().renderProcessTerminated.connect(lambda *_: finish(False))
        timer.timeout.connect(poll)
        timer.start()
        QTimer.singleShot(40000, lambda: finish(False))
        app.exec()
        return passed
    finally:
        if shell is not None and not shell.quitting:
            shell.quit()
        if server is not None:
            server.stop()
        ctx.shutdown()
        # The parent retains the job until transaction disposition is known.


def probe(job: Path) -> int:
    try:
        # Invalid or stale requests are normal probe failures, not unhandled
        # exceptions (which can display a blocking frozen Windows error dialog).
        request = load_request(job, __version__)
        schema = migrate_copy(job, request)
        ok = native_smoke(job)
        if ok:
            _create_json(job / REPORT, {"format": 1, "nonce": request["nonce"], "version": __version__,
                                       "schema": schema, "migration": True, "native": True})
            return 0
    except Exception:
        # No private DB contents or filesystem paths are returned in evidence.
        return 2
    return 2


def confirm_report(job: Path, request: dict) -> dict:
    result = _read_json(job / REPORT)
    if (result.get("format") != 1 or result.get("nonce") != request["nonce"]
            or not parse_version(result.get("version"))
            or parse_version(result["version"]) != parse_version(request["target"])
            or result.get("migration") is not True or result.get("native") is not True
            or type(result.get("schema")) is not int or result["schema"] < request["source_schema"]):
        raise ValueError("Native update health handshake failed")
    return result
