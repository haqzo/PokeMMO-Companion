"""Native launch preparation uses signed synthetic releases; no process starts."""
import base64
import hashlib
import io
import json
import os
import shutil
import threading
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from companion.release import package_names
from companion.services import update_launch as launch

class Response(io.BytesIO):
    pass

@pytest.fixture(params=["linux", "windows"])
def ready(tmp_path, request):
    platform = request.param
    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    profile = tmp_path / "profile"
    updates = profile / "updates"
    updates.mkdir(parents=True)
    files = {}
    def signed(version, label):
        package = updates / package_names(version)[platform]
        if platform == "linux":
            package.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00" + label)
        else:
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("pokemmo-companion/pokemmo-companion.exe", label)
                archive.writestr("pokemmo-companion/_internal/runtime.dll", b"runtime")
        sums = (hashlib.sha256(package.read_bytes()).hexdigest() + "  " + package.name + "\n").encode()
        sig = base64.b64encode(key.sign(sums))
        package.with_name(package.name + ".SHA256SUMS").write_bytes(sums)
        package.with_name(package.name + ".SHA256SUMS.sig").write_bytes(sig)
        prefix = "https://github.com/haqzo/PokeMMO-Companion/releases/download/v" + version + "/"
        for name, body in ((package.name, package.read_bytes()), ("SHA256SUMS", sums), ("SHA256SUMS.sig", sig)):
            files[prefix + name] = body
        release = {"tag_name": "v" + version, "published_at": "2026-01-01", "draft": False,
                   "assets": [{"name": name, "browser_download_url": prefix + name,
                               "size": len(files[prefix + name])}
                              for name in (package.name, "SHA256SUMS", "SHA256SUMS.sig")]}
        files[launch.API + "v" + version] = json.dumps(release).encode()
        return package
    old, new = signed("0.8.2", b"old"), signed("0.9.0", b"new")
    install = tmp_path / "install"
    if platform == "linux":
        shutil.copyfile(old, install)
        install.chmod(0o700)
    else:
        install.mkdir()
        (install / "pokemmo-companion.exe").write_bytes(b"old")
        (install / "_internal").mkdir()
        (install / "_internal" / "runtime.dll").write_bytes(b"runtime")
    class Checker:
        current = "0.8.2"
        public_key = pub
        _download_lock = threading.Lock()
        def __init__(self):
            self.state = {"available": True, "download_ready": True, "channel": "prerelease",
                "latest": {"version": "0.9.0", "packages": [{"name": new.name}]},
                "download": {"state": "verified", "asset": new.name, "path": str(new)}}
            self.urls = []
        def status(self):
            return self.state
        def opener(self, url, timeout):
            self.urls.append(url)
            return Response(files[url])
        def _get(self, url, limit, timeout):
            return self.opener(url, timeout).read(limit + 1)
    return Checker(), profile, install, platform

def test_prepare_independent_helper(ready):
    checker, profile, install, platform = ready
    before = launch.inventory(install, platform)[0]
    plan = launch.prepare_launch(checker, profile, install, platform, threading.Event())
    assert plan["target"] == "0.9.0"
    args = plan["argv"]
    assert args[1] == "--internal-update-helper" and "--restart" in args
    assert Path(args[0]).is_file() and not Path(args[0]).is_relative_to(install)
    assert launch.inventory(install, platform)[0] == before
    assert any(url == launch.API + "v0.8.2" for url in checker.urls)
    package_url = "https://github.com/haqzo/PokeMMO-Companion/releases/download/v0.8.2/" + package_names("0.8.2")[platform]
    assert (package_url in checker.urls) == (platform == "windows")

def test_cancel_before_network(ready):
    checker, profile, install, platform = ready
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ValueError, match="cancelled"):
        launch.prepare_launch(checker, profile, install, platform, cancel)
    assert not checker.urls and not checker._download_lock.locked()

def test_refuse_modified_install(ready):
    checker, profile, install, platform = ready
    p = install if platform == "linux" else install / "pokemmo-companion.exe"
    p.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum|differs"):
        launch.prepare_launch(checker, profile, install, platform, threading.Event())
    assert p.read_bytes() == b"tampered"
    assert not list((profile / "updates" / "helpers").iterdir())

def test_source_install_not_offered(monkeypatch):
    monkeypatch.setenv("COMPANION_UPDATE_INSTALL_TEST", "1")
    monkeypatch.setattr(launch, "packaged_location", lambda: None)
    assert not launch.install_supported()



def test_discard_unstarted_launch_preserves_download_and_profile(ready):
    checker, profile, install, platform = ready
    before = launch.inventory(install, platform)[0]
    plan = launch.prepare_launch(checker, profile, install, platform, threading.Event())
    work = Path(plan["work"])
    download = Path(checker.state["download"]["path"])
    assert work.exists()
    assert launch.discard_unstarted_launch(profile, plan)
    assert not work.exists()
    assert download.is_file() and download.with_name(download.name + ".SHA256SUMS.sig").is_file()
    assert launch.inventory(install, platform)[0] == before
    assert not launch.discard_unstarted_launch(profile, plan)


def test_discard_unstarted_launch_refuses_unrelated_paths(ready):
    checker, profile, install, platform = ready
    plan = launch.prepare_launch(checker, profile, install, platform, threading.Event())
    work = Path(plan["work"])
    assert not launch.discard_unstarted_launch(profile, {**plan, "work": str(profile)})
    assert not launch.discard_unstarted_launch(profile, {**plan, "argv": [str(install)]})
    assert work.exists() and profile.exists() and install.exists()
    assert launch.discard_unstarted_launch(profile, plan)



@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_packaged_gui_driver_fixture_injection(newline):
    from tools.packaged_update_qa import ROOT, inject_gui_driver
    shell = (ROOT / "companion/shell/qt_shell.py").read_text(encoding="utf-8")
    driver = (ROOT / "tools/packaged_update_gui_fixture.py").read_text(encoding="utf-8")
    source = inject_gui_driver(shell.replace("\n", newline), driver)
    assert source.count("def _packaged_gui_qa(shell):") == 1
    assert source.count('_packaged_gui_qa(shell)') == 2  # one call, one definition
    assert "COMPANION_PACKAGED_GUI_QA" not in shell
