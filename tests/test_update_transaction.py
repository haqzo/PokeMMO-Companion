"""Disposable offline update preparation; never modify a real installation."""
import base64
import hashlib
import json
import os
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from companion.instance import InstanceLock
from companion.services import update_transaction as tx
from companion.services.update_stage import prepare_package
from companion.release import package_names
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def proof(p):
    key = Ed25519PrivateKey.generate()
    sums = (hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n").encode()
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return dict(sums=sums, signature=base64.b64encode(key.sign(sums)),
                public_key=base64.b64encode(public).decode())


def windows(p):
    with zipfile.ZipFile(p, "w") as archive:
        archive.writestr("pokemmo-companion/pokemmo-companion.exe", b"fixture, not executable")
        archive.writestr("pokemmo-companion/_internal/runtime.dll", b"fixture")


@pytest.fixture
def prepared_inputs(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    with closing(sqlite3.connect(profile / "companion.sqlite3")) as db:
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO meta VALUES ('schema_version', '3')")
        db.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO settings VALUES ('theme', 'synthetic')")
        db.commit()
    platform = "windows" if os.name == "nt" else "linux"
    install = tmp_path / "install"
    if platform == "windows":
        install.mkdir()
        (install / "pokemmo-companion.exe").write_bytes(b"old synthetic app")
        (install / "_internal").mkdir()
    else:
        install = install.with_suffix(".AppImage")
        install.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00old synthetic app")
        install.chmod(0o700)
    p = tmp_path / package_names("0.9.0")[platform]
    if platform == "windows":
        windows(p)
    else:
        p.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00new synthetic app")
    evidence = proof(p)
    selection = dict(current="0.8.2", target="0.9.0", platform=platform, channel="prerelease",
                     public_key=evidence["public_key"])
    stage = prepare_package(p, tmp_path / "staging", sums=evidence["sums"],
                            signature=evidence["signature"], **selection)
    return dict(profile=profile, install=install, transactions=tmp_path / "transactions",
                stage=Path(stage["stage"]), package_name=p.name, **selection)


def _read_theme(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT value FROM settings WHERE key='theme'").fetchone()[0]


def test_offline_preparation_retains_lock_and_originals(prepared_inputs):
    args = prepared_inputs
    db = args["profile"] / "companion.sqlite3"
    installed = args["install"]
    binary = installed / "pokemmo-companion.exe" if installed.is_dir() else installed
    original = binary.read_bytes()
    with tx.prepare_offline(**args) as (work, record):
        assert record == tx.read_prepared(work)
        assert record["state"] == "prepared_not_installed"
        assert record["database"]["schema"] == 3
        backup = work / record["database"]["file"]
        assert _read_theme(backup) == "synthetic"
        assert record["database"]["sha256"] == hashlib.sha256(backup.read_bytes()).hexdigest()
        assert (work / record["package"]).is_file()
        assert not InstanceLock(args["profile"]).acquire()
        assert binary.read_bytes() == original
    lock = InstanceLock(args["profile"])
    assert lock.acquire()
    lock.release_lock_only()
    assert _read_theme(db) == "synthetic"
    assert work.is_dir()
    assert args["stage"].is_dir()


def test_refuse_running_profile(prepared_inputs):
    lock = InstanceLock(prepared_inputs["profile"])
    assert lock.acquire()
    try:
        with pytest.raises(ValueError, match="Close Companion"):
            with tx.prepare_offline(**prepared_inputs):
                pytest.fail("must not prepare with a running Companion")
    finally:
        lock.release_lock_only()
    assert not prepared_inputs["transactions"].exists()


def test_snapshot_includes_committed_wal(tmp_path):
    db = tmp_path / "source.sqlite3"
    live = sqlite3.connect(db)
    try:
        assert live.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        live.execute("PRAGMA wal_autocheckpoint=0")
        live.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        live.execute("INSERT INTO meta VALUES ('schema_version', '3')")
        live.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        live.execute("INSERT INTO settings VALUES ('theme', 'from-wal')")
        live.commit()
        assert db.with_name(db.name + "-wal").stat().st_size > 0
        backup = tmp_path / "copy.sqlite3"
        info = tx._snapshot_database(db, backup)
        assert info["schema"] == 3
        assert _read_theme(backup) == "from-wal"
        assert not backup.with_name(backup.name + "-wal").exists()
    finally:
        live.close()


@pytest.mark.parametrize("fail_at", ["signature", "backup", "journal"])
def test_failed_preparation_cleans_only_new_work_and_releases_lock(prepared_inputs, monkeypatch, fail_at):
    args = prepared_inputs
    if fail_at == "signature":
        (args["stage"] / "SHA256SUMS.sig").write_bytes(b"invalid")
    else:
        def fail(*a, **kw):
            raise OSError("synthetic disk failure")
        monkeypatch.setattr(tx, "_snapshot_database" if fail_at == "backup" else "_write_journal", fail)
    with pytest.raises((OSError, ValueError)):
        with tx.prepare_offline(**args):
            pytest.fail("failed preparation must not yield")
    assert args["stage"].is_dir()
    assert args["install"].exists()
    assert not list(args["transactions"].iterdir())
    assert _read_theme(args["profile"] / "companion.sqlite3") == "synthetic"
    lock = InstanceLock(args["profile"])
    assert lock.acquire()
    lock.release_lock_only()


def test_refuse_overlapping_and_unsupported_paths(prepared_inputs):
    args = prepared_inputs
    for target in (args["profile"] / "media", args["stage"] / "new", args["install"]):
        with pytest.raises(ValueError, match="overlap"):
            with tx.prepare_offline(**{**args, "transactions": target}):
                pytest.fail("protected path")
    with pytest.raises(ValueError, match="Expected"):
        with tx.prepare_offline(**{**args, "install": args["profile"]}):
            pytest.fail("unsupported installation")


def test_read_prepared_refuses_invalid_or_oversized_record(prepared_inputs):
    with tx.prepare_offline(**prepared_inputs) as (work, record):
        journal = work / tx.JOURNAL_NAME
        journal.write_bytes(b"x" * (tx.JOURNAL_LIMIT + 1))
        with pytest.raises(ValueError, match="size"):
            tx.read_prepared(work)
        journal.write_text(json.dumps({**record, "state": "committed"}), encoding="utf-8")
        with pytest.raises(ValueError, match="record"):
            tx.read_prepared(work)
