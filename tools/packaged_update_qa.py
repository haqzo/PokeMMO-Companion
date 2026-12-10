"""Develop-only native signed update fixture QA. No packages are published."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OLD, NEW, WRONG = "0.8.2", "0.9.0", "0.9.1"
PLATFORM = "windows" if sys.platform == "win32" else "linux"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package_name(version):
    suffix = "windows-x86_64.zip" if PLATFORM == "windows" else "x86_64.AppImage"
    return f"PokeMMO-Companion-{version}-{suffix}"


def run(argv, *, cwd=ROOT, timeout=600, env=None):
    subprocess.run([str(x) for x in argv], cwd=cwd, env=env, timeout=timeout, check=True)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def runner_only(work):
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REF") == "refs/heads/develop",
            "Only the isolated develop QA runner may build fixture packages")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(sha == os.environ.get("GITHUB_SHA"), "Unexpected source revision")
    temp = Path(os.environ["RUNNER_TEMP"]).resolve()
    require(work.is_relative_to(temp) and work != temp and
            not work.is_relative_to(ROOT), "QA work must be runner-local and outside the checkout")
    return sha


def sign(package, key):
    sums = f"{digest(package)}  {package.name}\n".encode("ascii")
    package.with_name(package.name + ".SHA256SUMS").write_bytes(sums)
    package.with_name(package.name + ".SHA256SUMS.sig").write_bytes(base64.b64encode(key.sign(sums)))


def build(work, sha):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    work.mkdir()
    packages = work / "packages"
    packages.mkdir()
    dist, build_dir = ROOT / "dist", ROOT / "build"
    require(not dist.exists() and not build_dir.exists(), "Use a fresh disposable checkout")
    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
    key_file = ROOT / "companion/services/appupdate.py"
    version_file = ROOT / "companion/__init__.py"
    original = {p: p.read_bytes() for p in (key_file, version_file)}
    try:
        updated, count = re.subn(r'^APP_UPDATE_PUBLIC_KEY = "[^"]+"', f'APP_UPDATE_PUBLIC_KEY = "{pub}"',
                                 original[key_file].decode("utf-8"), flags=re.M)
        require(count == 1, "Expected exactly one compiled application key")
        key_file.write_text(updated, encoding="utf-8")
        env = dict(os.environ, COMPANION_BUILD_PYTHON=sys.executable)
        for version in (OLD, NEW):
            updated, count = re.subn(r'^__version__ = "[^"]+"', f'__version__ = "{version}"',
                                     original[version_file].decode("utf-8"), flags=re.M)
            require(count == 1, "Expected one runtime version")
            version_file.write_text(updated, encoding="utf-8")
            if PLATFORM == "windows":
                run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                     "packaging/windows/build.ps1", "-PythonExecutable", sys.executable],
                    timeout=1800, env=env)
            else:
                run(["bash", "packaging/linux/build-appimage.sh"], timeout=1800, env=env)
            name = package_name(version)
            package = packages / name
            shutil.move(str(dist / name), package)
            require((dist / "SHA256SUMS").read_text(encoding="ascii").strip() ==
                    f"{digest(package)}  {name}", "Build checksum mismatch")
            sign(package, key)
            shutil.rmtree(dist)
            shutil.rmtree(build_dir)
        wrong = packages / package_name(WRONG)
        # A signed package with a deliberately incorrect version label must
        # fail its real frozen health handshake. No synthetic health receipt.
        try:
            os.link(packages / package_name(NEW), wrong)
        except OSError:
            shutil.copyfile(packages / package_name(NEW), wrong)
        sign(wrong, key)
    finally:
        for path, body in original.items():
            path.write_bytes(body)
    require(not subprocess.check_output(["git", "diff", "--name-only"], cwd=ROOT, text=True).strip(),
            "Fixture build left tracked source changes")
    write_json(work / "fixture.json", {"source": sha, "platform": PLATFORM, "public_key": pub,
                "packages": {v: {"sha256": digest(packages / package_name(v)),
                                 "bytes": (packages / package_name(v)).stat().st_size}
                             for v in (OLD, NEW, WRONG)}})


def exercise(work, sha, evidence):
    from companion.services import update_coordinator as co, install_guard as guard
    from companion.services.appupdate import APP_UPDATE_PUBLIC_KEY
    from companion.services.update_stage import prepare_downloaded_package
    from companion.services.update_swap import inventory, prepare_swap
    from companion.services.update_transaction import JOURNAL_NAME, _write_journal
    from companion.instance import InstanceLock
    from companion.storage import Storage

    fixture = json.loads((work / "fixture.json").read_text(encoding="utf-8"))
    require(fixture["source"] == sha and fixture["platform"] == PLATFORM, "Fixture source mismatch")
    pub = fixture["public_key"]
    require(pub != APP_UPDATE_PUBLIC_KEY, "Production signing key is not a QA key")
    packages = work / "packages"
    old, new, wrong = (packages / package_name(v) for v in (OLD, NEW, WRONG))
    report = {"source": sha, "platform": PLATFORM, "fixture_versions": [OLD, NEW],
              "fixture_key_only": True, "packages": fixture["packages"],
              "published": False, "checks": {}}
    evidence.mkdir(parents=True, exist_ok=True)
    env = co.child_environment()
    env["COMPANION_NO_SPAWN"] = "1"
    if PLATFORM == "linux":
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    os.environ.update({k: env[k] for k in ("COMPANION_NO_SPAWN", "APPIMAGE_EXTRACT_AND_RUN") if k in env})

    def verified(package, target, floor, root):
        return Path(prepare_downloaded_package(package, root, public_key=pub, current=floor,
                     target=target, platform=PLATFORM, channel="prerelease")["payload"])

    def executable(path):
        return path if PLATFORM == "linux" else path / "pokemmo-companion.exe"

    def profile_check(install, profile, version):
        run([executable(install), "--check", "--data-dir", profile], cwd=work, env=env, timeout=180)
        log = (profile / "logs/companion.log").read_text(encoding="utf-8")
        require(f"PokeMMO Companion {version} — data dir " in log, "Expected frozen version did not start")

    def read_sentinel(profile):
        storage = Storage(profile / "companion.sqlite3", profile / "backups")
        try:
            require(storage.all_settings().get("qa.packaged_update") == "preserve", "Profile setting lost")
            require(storage.query("PRAGMA integrity_check") == [{"integrity_check": "ok"}], "Profile integrity failed")
        finally:
            storage.close()
        require((profile / "qa-personal.txt").read_text(encoding="utf-8") == "preserve", "Profile file lost")

    def helper_args(helper, install, profile, package=new, target=NEW):
        return [str(executable(helper)), "--internal-update-helper", "--profile", str(profile),
                "--install", str(install), "--old-package", str(old), "--new-package", str(package),
                "--target", target, "--channel", "prerelease", "--confirm-offline-update"]

    def setup_case(root, old_payload):
        install = root / ("Companion installation.AppImage" if PLATFORM == "linux" else "Companion installation")
        profile = root / "synthetic profile"
        if PLATFORM == "linux":
            shutil.copy2(old_payload, install)
            install.chmod(0o700)
        else:
            shutil.copytree(old_payload, install)
        profile_check(install, profile, OLD)
        storage = Storage(profile / "companion.sqlite3", profile / "backups")
        try:
            storage.set_settings({"qa.packaged_update": "preserve"})
        finally:
            storage.close()
        (profile / "qa-personal.txt").write_text("preserve", encoding="utf-8")
        return install, profile

    try:
        old_payload = verified(old, OLD, "0.0.0", work / "verified-old")
        new_payload = verified(new, NEW, OLD, work / "verified-new")
        old_id = inventory(old_payload, PLATFORM)[0]
        new_id = inventory(new_payload, PLATFORM)[0]
        require(old_id != new_id, "Expected distinct signed package identities")

        with tempfile.TemporaryDirectory(prefix="success-", dir=work) as folder:
            install, profile = setup_case(Path(folder), old_payload)
            parent = subprocess.Popen([str(executable(install)), "--check", "--data-dir", str(profile)],
                                      cwd=work, env=env)
            child = None
            try:
                child = subprocess.Popen(helper_args(old_payload, install, profile) +
                                         ["--wait-for-pid", str(parent.pid)], cwd=work, env=env)
                require(parent.wait(timeout=180) == 0, "Old packaged parent failed")
                require(child.wait(timeout=600) == 0, "Independent packaged helper failed")
            finally:
                # Bounded CI only; never used on a user's application.
                for proc in (child, parent):
                    if proc is not None and proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=30)
            require(inventory(install, PLATFORM)[0] == new_id, "New signed identity not installed")
            require(not (guard.guard_root(install) / guard.PENDING).exists(), "Pending marker not cleared")
            transactions = list((profile / "updates/transactions").glob("transaction-*"))
            require(len(transactions) == 1, "Missing unique update transaction")
            record = json.loads((transactions[0] / JOURNAL_NAME).read_text(encoding="utf-8"))
            health = record["health"]
            require(record["state"] == "health_confirmed" and health["native"] is True and
                    health["migration"] is True and health["version"] == NEW, "Missing genuine native receipt")
            require(digest(transactions[0] / "profile.sqlite3") == record["database"]["sha256"],
                    "Backup digest mismatch")
            swaps = list(install.parent.glob(".companion-swap-*"))
            require(len(swaps) == 1 and inventory(swaps[0] / "previous", PLATFORM)[0] == old_id,
                    "Previous signed package not retained")
            profile_check(install, profile, NEW)
            read_sentinel(profile)
            report["checks"]["frozen_helper_transition"] = "pass"
            report["checks"]["parent_wait_and_native_health"] = "pass"
            report["checks"]["profile_reopened_and_backup_retained"] = "pass"
            report["native_receipt"] = {k: health[k] for k in ("version", "schema", "native", "migration")}

        with tempfile.TemporaryDirectory(prefix="recovery-", dir=work) as folder:
            install, profile = setup_case(Path(folder), old_payload)
            before = digest(profile / "companion.sqlite3")
            # Seed a durable interrupted state using real signed package bytes.
            # This is not a physical power-loss test.
            with guard.installation_guard(install, exclusive=True) as lock_root:
                lock = InstanceLock(profile)
                require(lock.acquire(), "Could not acquire isolated profile")
                try:
                    swap = prepare_swap(install, new_payload, platform=PLATFORM, old=old_id, new=new_id)
                    _write_journal(lock_root, co._marker(lock_root, swap, profile, OLD, NEW))
                    swap.activate()
                finally:
                    lock.release_lock_only()
            run(helper_args(old_payload, install, profile) + ["--recover"], cwd=work, env=env)
            require(inventory(install, PLATFORM)[0] == old_id and
                    inventory(swap.failed, PLATFORM)[0] == new_id, "Recovery did not preserve both identities")
            require(not (guard.guard_root(install) / guard.PENDING).exists(), "Recovery marker retained")
            require(digest(profile / "companion.sqlite3") == before, "Recovery changed live profile")
            profile_check(install, profile, OLD)
            read_sentinel(profile)
            report["checks"]["frozen_helper_explicit_recovery_seeded_interruption"] = "pass"

        with tempfile.TemporaryDirectory(prefix="health-failure-", dir=work) as folder:
            install, profile = setup_case(Path(folder), old_payload)
            before = digest(profile / "companion.sqlite3")
            # Source coordinator launches the REAL frozen target subprocess.
            # This avoids blocking unattended CI on a modal warning dialog.
            try:
                co.run_offline(profile=profile, install=install, helper=old_payload,
                               old_package=old, new_package=wrong, current=OLD, target=WRONG,
                               platform=PLATFORM, channel="prerelease", public_key=pub)
            except ValueError as exc:
                require("native startup probe" in str(exc), f"Unexpected failure: {exc}")
            else:
                raise RuntimeError("Incorrect frozen version passed health gate")
            require(inventory(install, PLATFORM)[0] == old_id, "Failed probe did not roll back")
            require(digest(profile / "companion.sqlite3") == before, "Failed probe changed live profile")
            require(not (guard.guard_root(install) / guard.PENDING).exists(), "Rollback marker retained")
            report["checks"]["source_coordinator_real_frozen_health_failure_rollback"] = "pass"
        report["result"] = "pass"
    finally:
        report.setdefault("result", "incomplete_or_failed")
        write_json(evidence / "packaged-update-report.json", report)
        print(json.dumps(report, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "exercise"))
    parser.add_argument("work", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    sha = runner_only(work)
    if args.mode == "build":
        build(work, sha)
    else:
        require(args.evidence is not None, "Evidence destination required")
        evidence = args.evidence.resolve()
        require(evidence.is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve()) and
                not evidence.is_relative_to(work), "Separate runner-local evidence required")
        exercise(work, sha, evidence)


if __name__ == "__main__":
    main()
