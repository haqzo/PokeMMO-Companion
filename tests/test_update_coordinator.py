"""Update coordinator and shared runtime guard, synthetic packages only."""
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from companion import __version__
from companion.release import package_names
from companion.services import install_guard as guard, update_coordinator as co, update_health as health
from companion.services.update_swap import inventory
from companion.storage import Storage, SCHEMA_VERSION


def test_runtime_shared_and_installer_exclusive(tmp_path):
    install = tmp_path / "Companion"
    with guard.installation_guard(install, exclusive=False):
        with guard.installation_guard(install, exclusive=False):
            with pytest.raises(ValueError, match="using"):
                with guard.installation_guard(install, exclusive=True):
                    pytest.fail("exclusive lock acquired")
    with guard.installation_guard(install, exclusive=True) as root:
        with pytest.raises(ValueError, match="using"):
            with guard.installation_guard(install, exclusive=False):
                pytest.fail("shared lock acquired")
        (root / guard.PENDING).write_text("{}")
    with pytest.raises(ValueError, match="recovery"):
        with guard.installation_guard(install, exclusive=False):
            pytest.fail("pending marker ignored")
    with guard.installation_guard(install, exclusive=True) as root:
        (root / guard.PENDING).unlink()
    with guard.installation_guard(install, exclusive=False):
        pass


@pytest.fixture(params=["linux", "windows"])
def update(tmp_path, request):
    platform = request.param
    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    def signed(version, label):
        p = tmp_path / package_names(version)[platform]
        if platform == "linux":
            p.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00" + label)
        else:
            with zipfile.ZipFile(p, "w") as archive:
                archive.writestr("pokemmo-companion/pokemmo-companion.exe", label)
                archive.writestr("pokemmo-companion/_internal/runtime.dll", b"runtime")
        sums = (hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n").encode()
        p.with_name(p.name + ".SHA256SUMS").write_bytes(sums)
        p.with_name(p.name + ".SHA256SUMS.sig").write_bytes(base64.b64encode(key.sign(sums)))
        return p
    old, new = signed("0.8.2", b"old"), signed("0.9.0", b"new")
    install, helper = tmp_path / "install", tmp_path / "helper"
    for dest in (install, helper):
        if platform == "linux":
            shutil.copyfile(old, dest)
            dest.chmod(0o700)
        else:
            dest.mkdir()
            (dest / "pokemmo-companion.exe").write_bytes(b"old")
            (dest / "_internal").mkdir()
            (dest / "_internal" / "runtime.dll").write_bytes(b"runtime")
    profile = tmp_path / "profile"
    profile.mkdir()
    storage = Storage(profile / "companion.sqlite3", profile / "backups")
    storage.set_settings({"test": "preserve"})
    storage.close()
    return dict(profile=profile, install=install, helper=helper, old_package=old, new_package=new,
                current="0.8.2", target="0.9.0", platform=platform, channel="prerelease", public_key=pub)


def test_coordinated_update_and_profile_preservation(update):
    old_id = inventory(update["install"], update["platform"])[0]
    db = update["profile"] / "companion.sqlite3"
    original = db.read_bytes()
    def ok(install, platform, job):
        assert inventory(install, platform)[0] != old_id
        request = health.load_request(job, "0.9.0")
        assert health.migrate_copy(job, request) == SCHEMA_VERSION
        with pytest.raises(ValueError, match="using"):
            with guard.installation_guard(install, exclusive=False):
                pytest.fail("live startup allowed during probe")
        health._create_json(job / health.REPORT, {"format": 1, "nonce": request["nonce"],
            "version": "0.9.0", "schema": SCHEMA_VERSION, "migration": True, "native": True})
    result = co.run_offline(**update, probe_runner=ok)
    assert result["state"] == "installed_health_confirmed"
    assert db.read_bytes() == original
    assert not (guard.guard_root(update["install"]) / guard.PENDING).exists()
    assert inventory(update["install"], update["platform"])[0] != old_id


def test_failed_health_rolls_back_without_live_migration(update):
    old_id = inventory(update["install"], update["platform"])[0]
    db = update["profile"] / "companion.sqlite3"
    before = db.read_bytes()
    def fail(install, platform, job):
        raise ValueError("synthetic native startup failure")
    with pytest.raises(ValueError, match="synthetic"):
        co.run_offline(**update, probe_runner=fail)
    assert inventory(update["install"], update["platform"])[0] == old_id
    assert db.read_bytes() == before
    assert not (guard.guard_root(update["install"]) / guard.PENDING).exists()


def test_crash_marker_requires_explicit_recovery(update):
    old_id = inventory(update["install"], update["platform"])[0]
    # BaseException simulates helper interruption, not the normal failure path.
    def crash(*args):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        co.run_offline(**update, probe_runner=crash)
    assert (guard.guard_root(update["install"]) / guard.PENDING).exists()
    with pytest.raises(ValueError, match="recovery"):
        with guard.installation_guard(update["install"], exclusive=False):
            pytest.fail("live profile could be opened")
    result = co.run_offline(**update, recover=True)
    assert result["state"] == "rolled_back"
    assert inventory(update["install"], update["platform"])[0] == old_id


def test_wrong_signed_helper_refused(update):
    helper = update["helper"]
    if update["platform"] == "windows":
        helper = helper / "pokemmo-companion.exe"
    helper.write_bytes(b"tampered")
    old_id = inventory(update["install"], update["platform"])[0]
    with pytest.raises(ValueError, match="helper"):
        co.run_offline(**update, probe_runner=lambda *_: pytest.fail("probe launched"))
    assert inventory(update["install"], update["platform"])[0] == old_id


def test_health_report_rejects_stale_nonce_and_wrong_version(tmp_path):
    db = tmp_path / "profile.sqlite3"
    storage = Storage(db, tmp_path / "backups")
    storage.close()
    backup = {"file": db.name, "schema": SCHEMA_VERSION, "sha256": hashlib.sha256(db.read_bytes()).hexdigest()}
    job, req = health.create_job(tmp_path, backup, __version__)
    health._create_json(job / health.REPORT, {"format": 1, "nonce": "0"*64,
        "version": __version__, "schema": SCHEMA_VERSION, "migration": True, "native": True})
    with pytest.raises(ValueError, match="handshake"):
        health.confirm_report(job, req)


def test_health_migrates_previous_schema_without_touching_snapshot(tmp_path):
    from companion.storage import MIGRATIONS
    db = tmp_path / "profile.sqlite3"
    old = SCHEMA_VERSION - 1
    with closing(sqlite3.connect(db)) as conn:
        for version in range(1, old + 1):
            for statement in MIGRATIONS[version]:
                conn.execute(statement)
            conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('schema_version',?)", (str(version),))
        conn.commit()
    before = db.read_bytes()
    backup = {"file": db.name, "schema": old, "sha256": hashlib.sha256(before).hexdigest()}
    job, req = health.create_job(tmp_path, backup, __version__)
    assert health.migrate_copy(job, req) == SCHEMA_VERSION
    assert (job / health.SNAPSHOT).read_bytes() == before
    assert db.read_bytes() == before

def test_invalid_health_request_returns_failure_without_native_start(tmp_path, monkeypatch):
    # A frozen windowed executable must exit cleanly rather than display an
    # unhandled Python traceback dialog and hold the installation open.
    def unexpected_native(*args):
        pytest.fail("Native startup attempted for invalid request")
    monkeypatch.setattr(health, "native_smoke", unexpected_native)
    job = tmp_path / "health-invalid"
    job.mkdir()
    assert health.probe(job) == 2
    assert not (job / health.REPORT).exists()
