"""Synthetic signatures and disposable staging only: never launch a package."""
import base64
import hashlib
import stat
import zipfile
from pathlib import Path

import pytest

ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
from cryptography.hazmat.primitives import serialization
from companion.services.update_stage import (prepare_package, signed_digest,
    prepare_downloaded_package, reprepare_staged_package, MAX_SIGNATURE)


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
    if "\\" in name:
        # zipfile.writestr normalizes native separators on Windows. Inject
        # the raw malformed name into both ZIP headers before signing.
        normal = name.replace("\\", "/").encode("ascii")
        windows(p, [(normal.decode("ascii"), b"bad")])
        raw = p.read_bytes()
        assert raw.count(normal) == 2
        p.write_bytes(raw.replace(normal, name.encode("ascii")))
        with zipfile.ZipFile(p) as archive:
            assert any(i.orig_filename == name for i in archive.infolist())
    else:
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


def _selection(p, platform="windows"):
    evidence = proof(p)
    return evidence, dict(public_key=evidence["public_key"], current="0.8.2",
                          target="0.9.0", platform=platform, channel="prerelease")


def test_downloaded_proof_and_fresh_extraction(tmp_path):
    p = tmp_path / "PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p)
    evidence, selection = _selection(p)
    p.with_name(p.name + ".SHA256SUMS").write_bytes(evidence["sums"])
    p.with_name(p.name + ".SHA256SUMS.sig").write_bytes(evidence["signature"])
    first = prepare_downloaded_package(p, tmp_path / "stage", **selection)
    old = Path(first["stage"])
    tampered = Path(first["payload"]) / "pokemmo-companion.exe"
    tampered.write_bytes(b"tampered expanded executable")
    (Path(first["payload"]) / "unexpected.dll").write_bytes(b"extra")
    fresh = reprepare_staged_package(old, tmp_path / "stage", package_name=p.name, **selection)
    assert fresh["stage"] != first["stage"]
    assert (Path(fresh["payload"]) / "pokemmo-companion.exe").read_bytes() == b"fixture, not executable"
    assert not (Path(fresh["payload"]) / "unexpected.dll").exists()
    assert tampered.read_bytes() == b"tampered expanded executable"
    assert fresh["state"] == "prepared_not_installed"


@pytest.mark.parametrize("damage", ["package", "sums", "signature", "missing", "oversized"])
def test_reprepare_refuses_corrupt_original(tmp_path, damage):
    p = tmp_path / "PokeMMO-Companion-0.9.0-x86_64.AppImage"
    p.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02\x00fixture")
    evidence, selection = _selection(p, "linux")
    first = prepare_package(p, tmp_path / "stage", sums=evidence["sums"],
                            signature=evidence["signature"], **selection)
    old = Path(first["stage"])
    if damage == "package":
        (old / p.name).write_bytes(b"tampered")
    elif damage == "sums":
        (old / "SHA256SUMS").write_bytes(b"tampered")
    elif damage == "signature":
        (old / "SHA256SUMS.sig").write_bytes(b"invalid")
    elif damage == "missing":
        (old / "SHA256SUMS.sig").unlink()
    else:
        (old / "SHA256SUMS.sig").write_bytes(b"x" * (MAX_SIGNATURE + 1))
    with pytest.raises(ValueError):
        reprepare_staged_package(old, tmp_path / "fresh", package_name=p.name, **selection)
    assert old.is_dir()
    assert not (tmp_path / "fresh").exists() or not list((tmp_path / "fresh").iterdir())


def test_reprepare_rejects_untrusted_paths_and_wrong_key(tmp_path):
    p = tmp_path / "PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p)
    evidence, selection = _selection(p)
    first = prepare_package(p, tmp_path / "stage", sums=evidence["sums"],
                            signature=evidence["signature"], **selection)
    old = Path(first["stage"])
    with pytest.raises(ValueError, match="platform"):
        reprepare_staged_package(old, tmp_path / "fresh", package_name="../" + p.name, **selection)
    with pytest.raises(ValueError, match="outside"):
        reprepare_staged_package(old, old / "fresh", package_name=p.name, **selection)
    wrong = {**selection, "public_key": proof(p)["public_key"]}
    with pytest.raises(ValueError, match="signature"):
        reprepare_staged_package(old, tmp_path / "fresh", package_name=p.name, **wrong)
    assert not (tmp_path / "fresh").exists()


def test_download_refuses_missing_proof(tmp_path):
    p = tmp_path / "PokeMMO-Companion-0.9.0-windows-x86_64.zip"
    windows(p)
    _, selection = _selection(p)
    with pytest.raises(ValueError, match="proof"):
        prepare_downloaded_package(p, tmp_path / "stage", **selection)
    assert not (tmp_path / "stage").exists()
