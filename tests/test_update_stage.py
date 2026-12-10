"""Synthetic signatures and disposable staging only: never launch a package."""
import base64
import hashlib
import stat
import zipfile
from pathlib import Path

import pytest

ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
from cryptography.hazmat.primitives import serialization
from companion.services.update_stage import prepare_package, signed_digest


def proof(p):
    key = ed25519.Ed25519PrivateKey.generate()
    sums = (hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n").encode()
    return dict(sums=sums,signature=base64.b64encode(key.sign(sums)),
                public_key=base64.b64encode(key.public_key().public_bytes(
                    serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode())


def prepare(p, tmp, platform, **kw):
    opts = dict(current="0.8.2",target="0.9.0",platform=platform,channel="prerelease")
    opts.update(kw)
    return prepare_package(p,tmp/"stage",**proof(p),**opts)


def windows(p, extra=()):
    with zipfile.ZipFile(p,"w") as z:
        z.writestr("pokemmo-companion/pokemmo-companion.exe",b"fixture, not executable")
        z.writestr("pokemmo-companion/_internal/runtime.dll",b"fixture")
        for name,value in extra:
            z.writestr(name,value)


def test_stage_windows_and_linux(tmp_path):
    p=tmp_path/"PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p)
    out=prepare(p,tmp_path,"windows")
    assert out["state"]=="prepared_not_installed"
    assert (Path(out["payload"])/"pokemmo-companion.exe").read_bytes()==b"fixture, not executable"
    assert Path(out["package"]).read_bytes()==p.read_bytes()
    assert (Path(out["stage"])/"SHA256SUMS.sig").is_file()
    a=tmp_path/"PokeMMO-Companion-0.9.0-x86_64.AppImage"
    a.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00fixture")
    out=prepare(a,tmp_path,"linux")
    assert Path(out["payload"]).read_bytes()==a.read_bytes()
    assert a.is_file() and p.is_file()


@pytest.mark.parametrize("name",["../escape","pokemmo-companion/../../escape",
    "pokemmo-companion\\escape","pokemmo-companion/_internal/CON.txt",
    "pokemmo-companion/_internal/runtime.dll","pokemmo-companion/_INTERNAL/other.dll",
    "pokemmo-companion/evil:stream","pokemmo-companion/_internal/runtime.dll/child"])
def test_refuse_unsafe_archive(tmp_path,name):
    p=tmp_path/"PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p,[(name,b"bad")])
    with pytest.raises(ValueError):
        prepare(p,tmp_path,"windows")
    assert not list((tmp_path/"stage").iterdir())
    assert p.is_file()


def test_refuse_link_and_tampered_copy(tmp_path):
    p=tmp_path/"PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    link=zipfile.ZipInfo("pokemmo-companion/link")
    link.create_system=3
    link.external_attr=(stat.S_IFLNK|0o777)<<16
    windows(p,[(link,b"../outside")])
    with pytest.raises(ValueError,match="link"):
        prepare(p,tmp_path,"windows")
    windows(p)
    original=proof(p)
    p.write_bytes(b"tampered")
    with pytest.raises(ValueError,match="checksum"):
        prepare_package(p,tmp_path/"stage",current="0.8.2",target="0.9.0",platform="windows",channel="prerelease",**original)
    assert not list((tmp_path/"stage").iterdir())


def test_refuse_channel_platform_and_replay(tmp_path):
    p=tmp_path/"PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p)
    with pytest.raises(ValueError,match="channel"):
        prepare(p,tmp_path,"windows",channel="stable")
    with pytest.raises(ValueError,match="non-newer"):
        prepare(p,tmp_path,"windows",current="0.9.0")
    with pytest.raises(ValueError,match="platform"):
        prepare(p,tmp_path,"linux")
    assert not (tmp_path/"stage").exists()
