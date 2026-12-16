"""Reference-data packages and application update checks — controlled fixtures only, no real endpoint
(none is approved yet). Covers signed index, checksum, invalid/interrupted packages, rollback, coverage guard,
precedence over an older private import, version comparison and channels."""
import base64
import gzip
import hashlib
import io
import json
import zipfile

import pytest

from companion.config import BUNDLED_DATA_DIR
from companion.services import refdata
from companion.services.appupdate import AppUpdateChecker, newer, parse_version, platform_assets
from companion.services.refdata import ReferenceUpdater, RefDataError, build_package

ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
from cryptography.hazmat.primitives import serialization  # noqa: E402

INDEX_URL = "https://data.example.invalid/reference/index.json"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _keys():
    k = ed25519.Ed25519PrivateKey.generate()
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return k, base64.b64encode(pub).decode()


def _bundled_dir(tmp_path, mutate=None):
    d = tmp_path / "src"
    d.mkdir(parents=True)
    for n in ("manifest.json", "species.json.gz", "extras.json.gz", "items.json.gz"):
        (d / n).write_bytes((BUNDLED_DATA_DIR / "reference" / n).read_bytes())
    if mutate:
        mutate(d)
    return d


def _index(key, entries):
    body = json.dumps({"format": "pokemmo-companion-reference-index", "datasets": entries}).encode()
    return json.dumps({"index": base64.b64encode(body).decode(), "signature": base64.b64encode(key.sign(body)).decode()}).encode()


def _updater(tmp_path, files, pub):
    return ReferenceUpdater(tmp_path / "data" / "reference", opener=lambda url, timeout: _Resp(files[url]), index_url=INDEX_URL, public_key=pub)


def test_signed_package_installs_atomically_and_rolls_back(tmp_path):
    key, pub = _keys()
    pkg, entry = build_package(_bundled_dir(tmp_path), revision=2)
    entry["url"] = "https://data.example.invalid/reference/r2.zip"
    u = _updater(tmp_path, {INDEX_URL: _index(key, [entry]), entry["url"]: pkg}, pub)
    res = u.check()
    assert res["ok"] and res["available"]["dataset_revision"] == 2
    out = u.install(res["available"])
    assert out["installed"] and u.status()["using"] == "downloaded"
    assert u.load_current()["manifest"]["dataset_revision"] == 2
    assert not u.staging.exists()
    # a second, newer package → the first becomes the previous known-good dataset
    pkg3, e3 = build_package(_bundled_dir(tmp_path / "b"), revision=3)
    e3["url"] = "https://data.example.invalid/reference/r3.zip"
    u.opener = lambda url, timeout: _Resp({INDEX_URL: _index(key, [entry, e3]), e3["url"]: pkg3}[url])
    u.install(u.check()["available"])
    assert u.installed_manifest()["dataset_revision"] == 3 and u.status()["previous_available"]
    u.rollback()
    assert u.installed_manifest()["dataset_revision"] == 2
    assert u.check()["available"]["dataset_revision"] == 3          # offered again, never forced
    u.remove_download()
    assert u.load_current() is None and u.status()["using"] == "built-in"


def test_interrupted_activation_is_recovered_on_next_start(tmp_path):
    """Power loss between the two activation renames leaves no active dataset: the next start restores the
    previous known-good one; unfinished staging is discarded, never activated."""
    key, pub = _keys()
    pkg, entry = build_package(_bundled_dir(tmp_path), revision=2)
    entry["url"] = "https://data.example.invalid/reference/r2.zip"
    u = _updater(tmp_path, {INDEX_URL: _index(key, [entry]), entry["url"]: pkg}, pub)
    u.install(u.check()["available"])
    # simulate: active → previous done, staging written, crash before staging → active
    u.active.replace(u.previous)
    u.staging.mkdir()
    (u.staging / "manifest.json").write_text("{}")
    u2 = _updater(tmp_path, {}, pub)
    assert not u2.staging.exists() and u2.installed_manifest()["dataset_revision"] == 2
    assert u2.load_current()["manifest"]["dataset_revision"] == 2
    # interrupted rollback (active moved aside, previous not yet moved): restored from the aside copy
    u2.active.replace(u2.root / "rolled-back")
    u3 = _updater(tmp_path, {}, pub)
    assert u3.installed_manifest()["dataset_revision"] == 2 and not (u3.root / "rolled-back").exists()
    # nothing valid anywhere: the built-in dataset is used, nothing crashes
    import shutil
    shutil.rmtree(u3.active)
    assert _updater(tmp_path, {}, pub).load_current() is None


def test_bad_signature_wrong_checksum_and_bad_contents_are_refused(tmp_path):
    key, pub = _keys()
    other, _ = _keys()
    pkg, entry = build_package(_bundled_dir(tmp_path), revision=2)
    entry["url"] = "https://data.example.invalid/r2.zip"
    u = _updater(tmp_path, {INDEX_URL: _index(other, [entry]), entry["url"]: pkg}, pub)
    r = u.check()
    assert not r["ok"] and "signature" in r["error"]
    with pytest.raises(RefDataError, match="checksum"):
        u.install({**entry, "sha256": "0" * 64}, package=pkg)
    # a package with an extra file (e.g. code) is refused before anything is activated
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(pkg)) as src, zipfile.ZipFile(buf, "w") as dst:
        for i in src.infolist():
            dst.writestr(i, src.read(i))
        dst.writestr("run_me.py", "print('no')")
    evil = buf.getvalue()
    with pytest.raises(RefDataError, match="unexpected"):
        u.install({**entry, "sha256": hashlib.sha256(evil).hexdigest(), "bytes": len(evil)}, package=evil)
    # a truncated (interrupted) download is refused; nothing half-installed remains
    cut = pkg[: len(pkg) // 2]
    with pytest.raises(RefDataError):
        u.install({**entry, "sha256": hashlib.sha256(cut).hexdigest()}, package=cut)
    assert not u.active.exists() and not u.staging.exists()
    # non-https sources are never contacted
    with pytest.raises(RefDataError):
        u._get("http://data.example.invalid/x", 10)


def test_package_with_less_data_is_refused(tmp_path):
    key, pub = _keys()

    def shrink(d):
        sp = json.loads(gzip.decompress((d / "species.json.gz").read_bytes()))
        sp.pop(next(iter(sp)))
        (d / "species.json.gz").write_bytes(gzip.compress(json.dumps(sp).encode()))
    first, e1 = build_package(_bundled_dir(tmp_path), revision=2)
    e1["url"] = "https://data.example.invalid/r2.zip"
    u = _updater(tmp_path, {}, pub)
    u.install(e1, package=first)
    pkg, entry = build_package(_bundled_dir(tmp_path / "s", shrink), revision=3)
    with pytest.raises(RefDataError, match="less data"):
        u.install({**entry, "url": "https://x.invalid/r3.zip"}, package=pkg)
    assert u.installed_manifest()["dataset_revision"] == 2


def test_unconfigured_updater_never_downloads(tmp_path):
    u = ReferenceUpdater(tmp_path / "ref", opener=lambda *a: pytest.fail("network used"), index_url="", public_key="")
    assert not u.configured
    assert u.check()["ok"] is False and "No approved data source" in u.check()["error"]


def test_older_private_import_does_not_override_newer_reference(ctx, tmp_path, monkeypatch):
    # simulate a downloaded dataset newer than an (older) personal import
    from companion.services import dex as dexmod
    real = dexmod.load_reference

    def newer_ref(paths):
        b = real(paths)
        return {**b, "manifest": {**b["manifest"], "dump_date": "2099-01-01", "source_kind": "downloaded"}}
    monkeypatch.setattr(dexmod, "load_reference", newer_ref)
    d = ctx.paths.dex_dir
    (d / "manifest.json").write_text(json.dumps({"dump_date": "2026-01-01", "source_kind": "private"}))
    (d / "species.json").write_text(json.dumps({"1": {"name": "Bulbasaur", "locations": []}}))
    (d / "extras.json").write_text("{}")
    (d / "sprites.json").write_text(json.dumps({"1": {"front": "x.png"}}))
    ctx.dex.reload()
    assert ctx.dex.manifest["dump_date"] == "2099-01-01" and len(ctx.dex.species) == 649
    assert ctx.dex.private_superseded == {"private_date": "2026-01-01", "reference_date": "2099-01-01"}
    assert ctx.dex.sprites == {1: {"front": "x.png"}}                        # your sprites are still used
    for n in ("manifest.json", "species.json", "extras.json", "sprites.json"):
        (d / n).unlink()
    ctx.dex.reload()


# ---------------------------------------------------------------- application updates
def test_version_comparison():
    assert newer("0.1.1", "0.1.0") and newer("0.2.0", "0.1.9") and newer("1.0.0", "1.0.0-rc.3")
    assert newer("1.0.0-rc.10", "1.0.0-rc.9") and not newer("0.1.0", "0.1.0") and not newer("develop", "0.1.0")
    assert parse_version("v0.1.0") == parse_version("0.1.0")


def _releases(*rels):
    return json.dumps([{"tag_name": t, "name": t, "prerelease": pre, "draft": draft, "html_url": f"https://github.com/haqzo/PokeMMO-Companion/releases/tag/{t}",
                        "body": "notes", "published_at": "2026-12-01T00:00:00Z",
                        "assets": [{"name": f"PokeMMO-Companion-{t}-x86_64.AppImage", "browser_download_url": "https://github.com/haqzo/PokeMMO-Companion/releases/download/x/a", "size": 3}]}
                       for t, pre, draft in rels]).encode()


def test_update_check_channels_and_no_release(ctx):
    calls = []

    def opener(body):
        return lambda url, timeout: calls.append(url) or _Resp(body)
    ctx.settings.update({"app_updates.channel": "stable"})
    c = AppUpdateChecker(ctx.storage, ctx.settings, opener=opener(b"[]"), current="0.1.0", public_key="")
    st = c.check()
    assert st["ok"] and st["latest"] is None and st["available"] is False            # no release published yet
    c.opener = opener(_releases(("v0.2.0-beta.1", True, False), ("v0.1.1", False, False), ("v9.9.9", False, True)))
    st = c.check()
    assert st["latest"]["version"] == "0.1.1" and st["available"]                     # stable: no pre-release, no draft
    ctx.settings.update({"app_updates.channel": "prerelease"})
    assert c.check()["latest"]["version"] == "0.2.0-beta.1"
    ctx.settings.update({"app_updates.channel": "stable"})
    assert all(u.startswith("https://api.github.com/repos/haqzo/PokeMMO-Companion/releases") for u in calls)
    assert not c.status().get("available")
    assert c.check()["latest"]["version"] == "0.1.1"
    with pytest.raises(ValueError, match="not configured"):
        c.download("PokeMMO-Companion-v0.1.1-x86_64.AppImage", ctx.paths.root / "updates")
    assert [a["name"] for a in platform_assets(st["latest"]["assets"], "linux")]


@pytest.mark.parametrize(("system", "suffix"), [
    ("linux", "x86_64.AppImage"),
    ("win32", "windows-x86_64.zip"),
])
def test_verified_download_and_checksum_mismatch(ctx, tmp_path, monkeypatch, system, suffix):
    from companion.services import appupdate

    monkeypatch.setattr(appupdate.sys, "platform", system)
    key, pub = _keys()
    payload = b"PACKAGE"
    name = f"PokeMMO-Companion-v0.1.1-{suffix}"
    sums = f"{hashlib.sha256(payload).hexdigest()}  {name}\n".encode()
    base = "https://github.com/haqzo/PokeMMO-Companion/releases/download/v0.1.1/"
    rel = json.dumps([{"tag_name": "v0.1.1", "prerelease": False, "draft": False, "assets": [
        {"name": name, "browser_download_url": base + name, "size": len(payload)},
        {"name": "SHA256SUMS", "browser_download_url": base + "SHA256SUMS", "size": len(sums)},
        {"name": "SHA256SUMS.sig", "browser_download_url": base + "SHA256SUMS.sig", "size": 88}]}]).encode()
    files = {"releases": rel, base + name: payload, base + "SHA256SUMS": sums, base + "SHA256SUMS.sig": base64.b64encode(key.sign(sums))}
    c = AppUpdateChecker(ctx.storage, ctx.settings, current="0.1.0", public_key=pub,
                         opener=lambda url, timeout: _Resp(files["releases"] if "api.github.com" in url else files[url]))
    c.check()
    out = c.download(name, tmp_path / "updates")
    assert out["verified"] and (tmp_path / "updates" / name).read_bytes() == payload
    assert c.status()["download"]["state"] == "verified"
    original_release = files["releases"]
    files["releases"] = original_release.replace(b"0.1.1", b"0.1.2")
    newer_release = c.check()
    assert newer_release["available"] and newer_release["latest"]["version"] == "0.1.2"
    assert newer_release["download"] is None
    # Changing release selection must not erase the already verified file or proof.
    assert (tmp_path / "updates" / name).read_bytes() == payload
    assert (tmp_path / "updates" / (name + ".SHA256SUMS.sig")).is_file()
    files["releases"] = original_release
    assert c.check()["download"]["state"] == "verified"
    files[base + name] = b"TAMPERED"
    with pytest.raises(ValueError, match="checksum"):
        c.download(name, tmp_path / "updates2")
    assert not (tmp_path / "updates2" / name).exists()
    files[base + "SHA256SUMS"] = sums.replace(b"  ", b" *")
    del files[base + name]
    with pytest.raises(ValueError, match="signature"):
        c.download(name, tmp_path / "updates3")
    assert not (tmp_path / "updates3").exists()
    files[base + "SHA256SUMS"] = sums
    files[base + "SHA256SUMS.sig"] = base64.b64encode(bytes(64))
    with pytest.raises(ValueError, match="signature"):
        c.download(name, tmp_path / "updates4")
    assert not (tmp_path / "updates4").exists()


@pytest.mark.parametrize(("current", "target"), [
    ("0.8.0", "0.8.1"), ("0.8.1", "0.9.0"), ("0.9.0", "1.0.0"),
    ("0.8.0", "1.0.0"), ("0.8.1", "1.0.0"), ("0.8.2", "1.0.0"),
    ("0.8.1", "0.8.12"), ("0.8.12", "0.9.0"),
    ("0.9.0", "0.9.11"), ("0.9.11", "1.0.0"), ("1.0.0", "1.0.1"), ("1.0.0", "1.1.0"),
])
def test_release_series_progression(ctx, current, target):
    checker = AppUpdateChecker(ctx.storage, ctx.settings, current=current, public_key="",
                               opener=lambda *_: _Resp(_releases((f"v{target}", False, False),
                                                                  ("v8.0.0", False, True))))
    ctx.settings.update({"app_updates.channel": "stable"})
    stable = checker.check()
    assert stable["available"] == target.startswith("1.")
    ctx.settings.update({"app_updates.channel": "prerelease"})
    prerelease = checker.check()
    assert prerelease["available"] and prerelease["latest"]["version"] == target
    assert prerelease["latest"]["prerelease"] == target.startswith("0.")
    installed = AppUpdateChecker(ctx.storage, ctx.settings, current=target, public_key="")
    assert not installed.status()["available"]
    ctx.settings.update({"app_updates.channel": "stable"})
    assert not checker.status().get("available")

    def offline(*_):
        raise TimeoutError("offline")

    checker.opener = offline
    failed = checker.check()
    assert not failed["ok"] and not failed.get("available") and not failed.get("latest")


@pytest.mark.parametrize(("system", "selected"), [("win32", "windows"), ("linux", "linux"), ("darwin", None)])
def test_platform_specific_release_packages(ctx, monkeypatch, system, selected):
    from companion.services import appupdate

    monkeypatch.setattr(appupdate.sys, "platform", system)
    names = {"linux": "PokeMMO-Companion-0.8.0-x86_64.AppImage",
             "windows": "PokeMMO-Companion-0.8.0-windows-x86_64.zip"}
    ctx.settings.update({"app_updates.channel": "prerelease"})
    release = json.loads(_releases(("v0.8.0", True, False)))[0]
    release["assets"] = [{"name": name} for name in [
        *names.values(), "PokeMMO-Companion-0.8.0-arm64.AppImage",
        "PokeMMO-Companion-0.8.11-windows-x86_64.zip", "SHA256SUMS",
    ]]
    checker = AppUpdateChecker(ctx.storage, ctx.settings, current="0.1.0", public_key="example",
                               opener=lambda *_: _Resp(json.dumps([release]).encode()))
    assert [p["name"] for p in checker.check()["latest"]["packages"]] == ([names[selected]] if selected else [])
    wrong = names["linux" if selected == "windows" else "windows"]
    with pytest.raises(ValueError, match="not available for your platform"):
        checker.download(wrong, ctx.paths.root / "updates")


def test_stable_channel_default_preserves_explicit_preference(ctx):
    from companion.settings import Settings
    from companion import __version__
    from companion.release import release_channel

    assert __version__ == "1.1.0"
    assert release_channel(__version__) == "stable"
    assert ctx.settings.get("app_updates.channel") == "stable"
    assert ctx.settings.all()["app_updates.channel"] == "stable"
    ctx.settings.update({"app_updates.channel": "prerelease"})
    reloaded = Settings(ctx.storage)
    assert reloaded.get("app_updates.channel") == "prerelease"
    assert reloaded.all()["app_updates.channel"] == "prerelease"


def test_signed_seasonal_data_install_reopen_and_reject_new_schema(tmp_path):
    from test_seasonal import fixture
    key, pub = _keys()
    document = fixture()
    make = lambda directory, data: (directory / "seasonal.json").write_text(json.dumps(data), encoding="utf-8")
    p2, e2 = build_package(_bundled_dir(tmp_path / "valid", lambda d: make(d, document)), revision=2)
    p3, e3 = build_package(_bundled_dir(tmp_path / "bad", lambda d: make(d, {**document, "schema": 2})), revision=3)
    e2["url"], e3["url"] = "https://data.example.invalid/s2.zip", "https://data.example.invalid/s3.zip"
    files = {INDEX_URL: _index(key, [e2]), e2["url"]: p2, e3["url"]: p3}
    updater = _updater(tmp_path, files, pub)
    assert updater.seasonal_catalog()["events"] == []
    updater.install(updater.check()["available"])
    assert _updater(tmp_path, files, pub).seasonal_catalog() == document
    files[INDEX_URL] = _index(key, [e3])
    with pytest.raises(RefDataError, match="Unsupported seasonal schema"):
        updater.install(updater.check()["available"])
    assert updater.seasonal_catalog() == document

def test_startup_prompt_is_once_per_compatible_version_and_honors_opt_out(ctx, monkeypatch):
    from companion.services import appupdate
    monkeypatch.setattr(appupdate.sys, "platform", "linux")
    ctx.settings.update({"app_updates.channel":"prerelease","app_updates.auto_check":False})
    checker=AppUpdateChecker(ctx.storage,ctx.settings,current="0.8.2",opener=lambda *_:_Resp(_releases(("v0.9.0",True,False))))
    checker.check()
    assert checker.claim_prompt() is None
    ctx.settings.update({"app_updates.auto_check":True})
    assert checker.claim_prompt()["latest"]["version"]=="0.9.0"
    assert checker.claim_prompt() is None
    checker.opener=lambda *_:_Resp(_releases(("v0.9.1",True,False)))
    checker.check()
    assert checker.claim_prompt()["latest"]["version"]=="0.9.1"
    assert checker.claim_prompt() is None

def test_reference_review_distinguishes_documented_and_unreviewed(ctx):
    cutoff = "2026-11-16"
    review = ctx.news.reference_review(cutoff)
    records = review["records"]
    game = [r for r in records if r.get("kind") != "competitive"]
    competitive = [r for r in records if r.get("kind") == "competitive"]
    # The reference dump cutoff applies to ordinary game changes, not
    # competitive announcements, whose tier changes always require review.
    assert all(r["published"][:10] > cutoff or r["edited"] for r in game)
    assert any(r["published"][:10] <= cutoff and not r["edited"] for r in competitive)
    assert all(r["status"] == "needs_review" for r in competitive)
    assert all(r["status"] == "needs_review" for r in records if r["edited"] or not r["impact"])
    assert review["needs_review"] <= review["total"]

def test_reference_reader_does_not_destroy_writer_staging(tmp_path):
    root=tmp_path/"ref"
    writer=ReferenceUpdater(root)
    writer.staging.mkdir()
    (writer.staging/"marker").write_text("unfinished")
    reader=ReferenceUpdater(root,recover=False)
    assert reader._lock is writer._lock
    assert reader.load_current() is None
    assert (writer.staging/"marker").read_text()=="unfinished"
    ReferenceUpdater(root)
    assert not writer.staging.exists()

def test_reference_reload_updates_shared_service_and_notifies(ctx, tmp_path):
    source=_bundled_dir(tmp_path)
    pkg,entry=build_package(source,revision=20)
    sub,events=ctx.bus.subscribe()
    try:
        ctx.refdata.install(entry,package=pkg)
        ctx.reload_reference()
        assert ctx.dex.manifest["dataset_revision"]==20
        assert ctx.items.available
        assert any(e.get("topic")=="reference" and e.get("data",{}).get("reloaded") for e in list(events.queue))
        with pytest.raises(RefDataError,match="not newer"):
            ctx.refdata.install(entry,package=pkg)
    finally:
        ctx.bus.unsubscribe(sub)

def test_reference_signer_refuses_changed_package(tmp_path):
    import runpy
    from pathlib import Path
    validator=runpy.run_path(str(Path(__file__).resolve().parents[1]/"tools/reference_package.py"))["validated_entry"]
    pkg,entry=build_package(_bundled_dir(tmp_path),revision=2)
    name="reference-"+entry["dump_date"]+"-r2.zip"
    p=tmp_path/name
    p.write_bytes(pkg)
    e=tmp_path/(name+".json")
    e.write_text(json.dumps({**entry,"file":name}))
    assert validator(e)["sha256"]==entry["sha256"]
    p.write_bytes(b"tampered")
    with pytest.raises(ValueError,match="does not match"):
        validator(e)

def test_bundled_seasonal_coverage_and_downloaded_manifest(ctx):
    ds=refdata.read_dataset(BUNDLED_DATA_DIR/"reference")
    assert ds["seasonal"] and len(ds["species"])==649
    assert ds["manifest"].get("bundled") is True
    assert refdata.coverage(ds)["location_rows"]>=33405


@pytest.mark.parametrize("entries", [None, {}, [None], [{"schema": "bad"}],
    [{"schema": 1, "dump_date": "invalid", "dataset_revision": 2, "url": "https://data.example.invalid/r2.zip"}]])
def test_signed_malformed_reference_index_fails_closed(tmp_path, entries):
    key, pub = _keys()
    u = _updater(tmp_path, {INDEX_URL: _index(key, entries)}, pub)
    result = u.check()
    assert result["ok"] is False
    assert "wrong format" in result["error"]
    assert u.status()["last_error"]
    assert not u.active.exists()


def test_reference_index_rejects_duplicate_and_invalid_package_metadata(tmp_path):
    key, pub = _keys()
    pkg, entry = build_package(_bundled_dir(tmp_path), revision=2)
    entry["url"] = "https://data.example.invalid/r2.zip"
    files = {INDEX_URL: _index(key, [entry, entry])}
    u = _updater(tmp_path, files, pub)
    assert not u.check()["ok"]
    for patch in ({"bytes": 0}, {"sha256": "z" * 64}, {"dataset_revision": True}):
        files[INDEX_URL] = _index(key, [{**entry, **patch}])
        assert not u.check()["ok"]
    files[INDEX_URL] = _index(key, [entry])
    assert u.check()["available"] == entry


def test_signed_changed_record_reloads_and_rolls_back(ctx, client, tmp_path):
    """Synthetic changes in disposable fixtures only; no actual game facts are asserted."""
    key, pub = _keys()
    original = ctx.dex.species[1]["catch_rate"]
    changed = 1 if original != 1 else 2
    source = _bundled_dir(tmp_path)
    (source / "seasonal.json").write_bytes((BUNDLED_DATA_DIR / "reference" / "seasonal.json").read_bytes())
    p2, e2 = build_package(source, revision=20)
    species_path = source / "species.json.gz"
    species = json.loads(gzip.decompress(species_path.read_bytes()))
    species["1"]["catch_rate"] = changed
    species_path.write_bytes(gzip.compress(json.dumps(species).encode()))
    p3, e3 = build_package(source, revision=21)
    e2["url"], e3["url"] = "https://data.example.invalid/r20.zip", "https://data.example.invalid/r21.zip"
    files = {INDEX_URL: _index(key, [e2]), e2["url"]: p2, e3["url"]: p3}
    ctx.refdata.index_url, ctx.refdata.public_key = INDEX_URL, pub
    ctx.refdata.opener = lambda url, timeout: _Resp(files[url])
    assert client.call("POST", "/api/reference/install")[0] == 200
    assert ctx.dex.species[1]["catch_rate"] == original
    files[INDEX_URL] = _index(key, [e3])
    assert client.call("POST", "/api/reference/install")[0] == 200
    assert ctx.dex.species[1]["catch_rate"] == changed
    assert ctx.dex.manifest["dataset_revision"] == 21
    assert ctx.items.available
    files[INDEX_URL] = b"invalid"
    assert client.call("POST", "/api/reference/install")[0] == 400
    assert ctx.dex.species[1]["catch_rate"] == changed
    assert ReferenceUpdater(ctx.refdata.root, recover=False).load_current()["species"][1]["catch_rate"] == changed
    assert client.call("POST", "/api/reference/rollback")[0] == 200
    assert ctx.dex.species[1]["catch_rate"] == original
    assert ctx.dex.manifest["dataset_revision"] == 20


@pytest.mark.parametrize("url", [
    "http://data.example.invalid/reference.zip",
    "https://user@data.example.invalid/reference.zip",
    "https://data.example.invalid:444/reference.zip",
    "https://data.example.invalid/reference.zip#fragment",
])
def test_reference_refuses_unsafe_url_before_transport(tmp_path, url):
    u = ReferenceUpdater(tmp_path / "ref", opener=lambda *a: pytest.fail("network used"))
    with pytest.raises(RefDataError, match="HTTPS"):
        u._get(url, 100)


def test_reference_redirect_policy_before_follow_and_after_response(tmp_path):
    import urllib.request
    req = urllib.request.Request(INDEX_URL)
    handler = refdata._ReferenceRedirect()
    for target in ("https://other.example.invalid/index.json", "http://data.example.invalid/index.json"):
        with pytest.raises(RefDataError):
            handler.redirect_request(req, None, 302, "Found", {}, target)
    allowed = handler.redirect_request(req, None, 302, "Found", {},
                                       "https://data.example.invalid/index-new.json")
    assert allowed.full_url == "https://data.example.invalid/index-new.json"

    class Redirected(_Resp):
        def geturl(self):
            return "https://other.example.invalid/index.json"

        def read(self, *args):
            pytest.fail("unapproved response body was read")

    u = ReferenceUpdater(tmp_path / "ref", opener=lambda *a: Redirected(b"{}"))
    with pytest.raises(RefDataError, match="redirected"):
        u._get(INDEX_URL, 100)


def test_signed_reference_length_mismatch_refused(tmp_path):
    key, pub = _keys()
    pkg, entry = build_package(_bundled_dir(tmp_path), revision=2)
    entry.update(url="https://data.example.invalid/r2.zip", bytes=len(pkg) + 1)
    u = _updater(tmp_path, {INDEX_URL: _index(key, [entry]), entry["url"]: pkg}, pub)
    assert u.check()["available"] == entry
    with pytest.raises(RefDataError, match="length"):
        u.install(entry)
    assert not u.active.exists() and not u.staging.exists()


def test_reference_failed_activation_restores_current(tmp_path, monkeypatch):
    from pathlib import Path
    _, pub = _keys()
    source = _bundled_dir(tmp_path)
    p2, e2 = build_package(source, revision=2)
    p3, e3 = build_package(source, revision=3)
    u = _updater(tmp_path, {}, pub)
    u.install(e2, package=p2)
    original_replace = Path.replace

    def fail_staging_replace(self, target):
        if self == u.staging and target == u.active:
            raise OSError("simulated activation failure")
        return original_replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_staging_replace)
    with pytest.raises(RefDataError, match="activation failed"):
        u.install(e3, package=p3)
    assert u.load_current()["manifest"]["dataset_revision"] == 2
    assert not u.staging.exists()
