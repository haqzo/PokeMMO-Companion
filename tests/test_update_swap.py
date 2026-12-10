"""File activation/recovery fixtures only; no actual app process or profile."""
import os
from pathlib import Path

import pytest

from companion.services import update_swap as sw


def payload(path, platform, label):
    if platform == "linux":
        path.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00" + label)
        path.chmod(0o751)
    else:
        path.mkdir()
        (path / "pokemmo-companion.exe").write_bytes(label)
        (path / "_internal").mkdir()
        (path / "_internal" / "runtime.dll").write_bytes(b"runtime-" + label)
    return path


@pytest.fixture(params=["linux", "windows"])
def packages(tmp_path, request):
    platform = request.param
    install = payload(tmp_path / "Companion original", platform, b"old")
    new = payload(tmp_path / "verified payload", platform, b"new")
    return install, new, platform, sw.inventory(install, platform)[0], sw.inventory(new, platform)[0]


def prepare(packages):
    install, new, platform, old_id, new_id = packages
    return sw.prepare_swap(install, new, platform=platform, old=old_id, new=new_id)


def test_activate_and_rollback_preserve_packages(packages):
    install, new, platform, old_id, new_id = packages
    with sw.installation_lock(install):
        swap = prepare(packages)
        assert swap.state() == "ready"
        assert sw.inventory(install, platform)[0] == old_id
        swap.activate()
        assert swap.state() == "active_unconfirmed"
        assert sw.inventory(install, platform)[0] == new_id
        assert sw.inventory(swap.previous, platform)[0] == old_id
        if platform == "linux" and os.name == "posix":
            assert install.stat().st_mode & 0o777 == 0o751
        # Recovery is based on actual files, not journal content.
        (swap.work / "transaction.json").write_text("stale journal")
        resumed = sw.PackageSwap(install, swap.work, platform, old_id, new_id)
        assert resumed.rollback_before_startup() == "rolled_back"
        assert sw.inventory(install, platform)[0] == old_id
        assert sw.inventory(resumed.failed, platform)[0] == new_id
        assert sw.inventory(new, platform)[0] == new_id
        assert resumed.rollback_before_startup() == "rolled_back"


def test_reject_modified_install_and_stage(packages):
    install, new, platform, old_id, new_id = packages
    with sw.installation_lock(install):
        with pytest.raises(ValueError, match="identity"):
            sw.prepare_swap(install, new, platform=platform, old="a"*64, new=new_id)
        swap = prepare(packages)
        target = swap.incoming if platform == "linux" else swap.incoming / "unexpected.txt"
        target.write_bytes(b"modified")
        assert swap.state() == "manual_recovery"
        with pytest.raises(ValueError):
            swap.activate()
        with pytest.raises(ValueError):
            swap.rollback_before_startup()
        assert sw.inventory(install, platform)[0] == old_id
        assert target.read_bytes() == b"modified"


def test_reject_cross_profile_updater(packages):
    install, *_ = packages
    with sw.installation_lock(install):
        with pytest.raises(ValueError, match="Another update"):
            with sw.installation_lock(install):
                pytest.fail("another updater acquired the lock")
    with sw.installation_lock(install):
        pass


def test_windows_interrupted_activation(tmp_path, monkeypatch):
    platform = "windows"
    install = payload(tmp_path / "install", platform, b"old")
    new = payload(tmp_path / "source", platform, b"new")
    old_id, new_id = (sw.inventory(p, platform)[0] for p in (install, new))
    with sw.installation_lock(install):
        swap = sw.prepare_swap(install, new, platform=platform, old=old_id, new=new_id)
        original = swap._move
        def fail_second(src, dst, **kw):
            if src == swap.incoming:
                raise PermissionError("synthetic sharing violation")
            return original(src, dst, **kw)
        monkeypatch.setattr(swap, "_move", fail_second)
        with pytest.raises(PermissionError):
            swap.activate()
        assert swap.state() == "old_moved"
        resumed = sw.PackageSwap(install, swap.work, platform, old_id, new_id)
        assert resumed.rollback_before_startup() == "ready"
        assert sw.inventory(install, platform)[0] == old_id
        assert sw.inventory(resumed.incoming, platform)[0] == new_id


def test_windows_interrupted_rollback(tmp_path, monkeypatch):
    platform = "windows"
    install = payload(tmp_path / "install", platform, b"old")
    new = payload(tmp_path / "source", platform, b"new")
    old_id, new_id = (sw.inventory(p, platform)[0] for p in (install, new))
    with sw.installation_lock(install):
        swap = sw.prepare_swap(install, new, platform=platform, old=old_id, new=new_id)
        swap.activate()
        original = swap._move
        def fail_restore(src, dst, **kw):
            if src == swap.previous:
                raise PermissionError("synthetic sharing violation")
            return original(src, dst, **kw)
        monkeypatch.setattr(swap, "_move", fail_restore)
        with pytest.raises(PermissionError):
            swap.rollback_before_startup()
        assert swap.state() == "rollback_gap"
        resumed = sw.PackageSwap(install, swap.work, platform, old_id, new_id)
        assert resumed.rollback_before_startup() == "rolled_back"
        assert sw.inventory(install, platform)[0] == old_id
        assert sw.inventory(resumed.failed, platform)[0] == new_id


def test_linux_interrupted_rollback(tmp_path, monkeypatch):
    platform = "linux"
    install = payload(tmp_path / "install", platform, b"old")
    new = payload(tmp_path / "source", platform, b"new")
    old_id, new_id = (sw.inventory(p, platform)[0] for p in (install, new))
    with sw.installation_lock(install):
        swap = sw.prepare_swap(install, new, platform=platform, old=old_id, new=new_id)
        swap.activate()
        def fail_restore(*a, **kw):
            raise PermissionError("synthetic replacement failure")
        monkeypatch.setattr(swap, "_move", fail_restore)
        with pytest.raises(PermissionError):
            swap.rollback_before_startup()
        assert swap.state() == "active_unconfirmed"
        resumed = sw.PackageSwap(install, swap.work, platform, old_id, new_id)
        assert resumed.rollback_before_startup() == "rolled_back"
        assert sw.inventory(install, platform)[0] == old_id
        assert sw.inventory(resumed.failed, platform)[0] == new_id
