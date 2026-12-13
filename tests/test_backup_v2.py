"""Complete backups (2026-11-24): images inside the archive, checksums, preview, relationship remapping on merge,
replace with confirmation, interrupted restore recovery, automatic backups and retention."""
import base64
import json
import time
import zipfile

import pytest

from companion.app import AppContext
from companion.services import backup

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _seed(ctx):
    """A realistic profile: a run with storyline progress, a custom guide with a cycle, a team linked to both a
    custom guide and the storyline, owned timers, a preset, an image and settings incl. window geometry."""
    run = ctx.guides.create_run("Ash")
    g = ctx.cguides.create({"title": "Gym reruns", "scope": "gym_rerun", "recurring": True})
    ctx.cguides.put_steps(g["id"], [{"kind": "check", "depth": 0, "text": "Brock", "links": []}])
    cyc = ctx.cguides.active_cycle(g["id"], create=True)
    ctx.storage.put_document("team", "team1", "Rerun team", {"version": 2, "purpose": "gym_rerun", "slots": [{"species": 130}, None, None, None, None, None]})
    ctx.guide_extras.put("cg:" + g["id"], {"timers": [{"name": "Cooldown", "seconds": 600}], "team_id": "team1"})
    ctx.guide_extras.put(f"story:{run['id']}:kanto", {"timers": [{"name": "Heal", "seconds": 60}], "team_id": "team1"})
    t1 = ctx.timers.create("Cooldown", 600, start=True, owner={"kind": "guide", "guide": "cg:" + g["id"], "cycle": cyc["id"], "template": "x"})
    t2 = ctx.timers.create("Heal", 60, owner={"kind": "guide", "guide": f"story:{run['id']}:kanto", "run": run["id"], "template": "y"})
    ctx.timers.save_preset("Daily", 86400)
    m = ctx.media.add("pic.png", base64.b64encode(PNG).decode(), "step picture")
    ctx.settings.update({"window.locations.geometry": {"x": 10, "y": 20, "w": 800, "h": 600}, "guides.active_run": run["id"]})
    ctx.storage.put_document("map_layout", "kanto", "kanto map layout", {"version": 1, "region": "kanto", "marks": [{"id": "m1"}], "updated_at": "2026-11-01T00:00:00Z"})
    return run, g, cyc, t1, t2, m


@pytest.fixture
def two(tmp_path):
    a = AppContext(str(tmp_path / "a"))
    b = AppContext(str(tmp_path / "b"))
    yield a, b
    a.shutdown()
    b.shutdown()


def test_archive_contains_images_and_checksums(two):
    a, _ = two
    *_, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        assert {"backup.json", "manifest.json", f"media/{m['id']}.png"} <= names
        assert not any(n.startswith("private/") for n in names)
    payload, media = backup.read_archive(p)
    assert media[f"{m['id']}.png"] == PNG and payload["format_version"] == 2
    # a damaged archive is refused
    bad = p.with_name("companion-bad.zip")
    with zipfile.ZipFile(p) as src, zipfile.ZipFile(bad, "w") as dst:
        for i in src.infolist():
            data = src.read(i)
            dst.writestr(i, PNG[:10] if i.filename.startswith("media/") else data)
    with pytest.raises(ValueError, match="damaged"):
        backup.read_archive(bad)


def test_restore_into_fresh_profile_keeps_every_relationship(two):
    a, b = two
    run, g, cyc, t1, t2, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    pv = backup.preview(b.storage, backup.read_archive(p)[0])
    assert pv["counts"]["runs"] == 1 and pv["media_files"] == 1 and pv["documents_conflicting"] == 0
    st = backup.restore_archive(b.storage, b.paths.media, p, "replace", b.restore_marker)
    b.timers.load()
    assert st["media_files"] == 1 and (b.paths.media / f"{m['id']}.png").read_bytes() == PNG
    assert not b.restore_marker.exists()
    ex = b.guide_extras.get("cg:" + g["id"])
    assert ex["team"]["name"] == "Rerun team"
    assert b.guide_extras.get(f"story:{run['id']}:kanto")["team_id"] == "team1"
    assert {t["id"] for t in b.timers.list("cg:" + g["id"])["timers"]} == {t1["id"]}
    assert b.timers.list(f"story:{run['id']}:kanto")["timers"][0]["owner"]["run"] == run["id"]
    assert [p_["label"] for p_ in b.timers.presets()] == ["Daily"]
    assert b.settings.get("window.locations.geometry")["w"] == 800 and b.settings.get("guides.active_run") == run["id"]
    assert b.cguides.get(g["id"])["cycle"]["id"] == cyc["id"]
    assert b.region_maps.layout("kanto")["marks"][0]["id"] == "m1"


def test_merge_with_conflicting_ids_remaps_links(two):
    a, b = two
    run, g, cyc, t1, t2, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    # b already restored this once and then changed its own copy of the team and the storyline extras
    backup.restore_archive(b.storage, b.paths.media, p, "replace", b.restore_marker)
    b.storage.put_document("team", "team1", "My edited team", {"version": 2, "purpose": "pvp", "slots": [{"species": 6}, None, None, None, None, None]})
    st = backup.restore_archive(b.storage, b.paths.media, p, "merge", b.restore_marker)
    b.timers.load()
    assert st["runs_renamed"] == 1                                     # same run id → imported as a copy
    new_run = [r for r in b.storage.query("SELECT id FROM runs") if r["id"] != run["id"]][0]["id"]
    # the copied run brings its storyline extras and timers along, re-keyed to the new run id
    ex = b.guide_extras.get(f"story:{new_run}:kanto")
    assert ex["timers"][0]["name"] == "Heal"
    # the conflicting team was copied with a new id, and the imported extras point to THAT copy
    copy_id = ex["team_id"]
    assert copy_id != "team1" and b.storage.get_document("team", copy_id)["data"]["purpose"] == "gym_rerun"
    assert b.storage.get_document("team", "team1")["name"] == "My edited team"     # the local edit survives
    owned = b.timers.list(f"story:{new_run}:kanto")["timers"]
    assert owned and owned[0]["owner"]["run"] == new_run
    # the newer local map layout is kept (natural-key document), unchanged documents are not duplicated
    assert st.get("documents_unchanged", 0) >= 1
    assert len([d for d in b.storage.list_documents("timer_preset")]) == 1


def test_replace_needs_confirmation_over_http(client, tmp_path):
    s, r = client.call("POST", "/api/backup/archive")
    assert s == 200 and r["name"].endswith("-manual.zip")
    s, pv = client.call("POST", "/api/backup/preview", {"name": r["name"]})
    assert s == 200 and pv["name"] == r["name"]
    s, err = client.call("POST", "/api/backup/restore", {"name": r["name"], "mode": "replace"})
    assert s == 400
    s, ok = client.call("POST", "/api/backup/restore", {"name": r["name"], "mode": "replace", "confirm": True})
    assert s == 200 and ok["safety_backup"]
    s, err = client.call("POST", "/api/backup/restore", {"name": "../../etc/passwd", "mode": "merge"})
    assert s == 400
    s, lst = client.call("GET", "/api/backup/list")
    assert any(x["name"] == r["name"] for x in lst["backups"])


def test_json_import_refreshes_live_timers_and_connected_topics(ctx, client):
    timer = ctx.timers.create("Restore me", 600)
    payload = backup.export_all(ctx.storage)
    ctx.timers.delete(timer["id"])
    assert timer["id"] not in {t["id"] for t in ctx.timers.list()["timers"]}
    sub, events = ctx.bus.subscribe()
    try:
        status, _ = client.call("POST", "/api/backup/import", {"payload": payload, "mode": "merge"})
        assert status == 200
        assert timer["id"] in {t["id"] for t in ctx.timers.list()["timers"]}
        topics = set()
        while not events.empty():
            topics.add(events.get_nowait()["topic"])
        assert {"guides", "cguides", "documents", "timers", "favourites", "settings"} <= topics
    finally:
        ctx.bus.unsubscribe(sub)


def test_interrupted_media_stage_is_finished_on_next_start(two, tmp_path):
    a, b = two
    *_, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    backup.import_all(b.storage, backup.read_archive(p)[0], "replace")          # database part committed …
    b.restore_marker.write_text(json.dumps({"archive": str(p), "stage": "media"}))  # … then the app died
    res = backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)
    assert res["recovered"] and res["media_files"] == 1 and not b.restore_marker.exists()
    assert (b.paths.media / f"{m['id']}.png").is_file()


def test_auto_backup_interval_and_retention(two):
    a, _ = two
    ab = backup.AutoBackup(a.storage, a.paths.media, a.paths.backups, a.settings)
    a.settings.update({"backup.auto_hours": 24})
    assert ab.run_once() is not None
    assert ab.run_once() is None                       # not due again yet
    for i in range(12):
        p = a.paths.backups / f"companion-backup-2020010{i % 10}-00000{i}-auto.zip"
        p.write_bytes(b"x")
        t = time.time() - 86400 * (i + 2)
        import os
        os.utime(p, (t, t))
    backup.prune(a.paths.backups)
    assert len(list(a.paths.backups.glob("*-auto.zip"))) == backup.KEEP_AUTO
    a.settings.update({"backup.auto_hours": 0})
    assert not ab.due()


@pytest.mark.parametrize("member", ["backup.json", "manifest.json", "media"])
def test_archive_rejects_duplicate_members(two, member):
    a, _ = two
    *_, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    duplicate = f"media/{m['id']}.png" if member == "media" else member
    bad = p.with_name("duplicate.zip")
    with zipfile.ZipFile(p) as src, zipfile.ZipFile(bad, "w") as dst:
        for entry in src.infolist():
            dst.writestr(entry, src.read(entry))
        with pytest.warns(UserWarning, match="Duplicate name"):
            dst.writestr(duplicate, src.read(duplicate))
    with pytest.raises(ValueError, match="duplicate file names"):
        backup.read_archive(bad)


@pytest.mark.parametrize("local_bytes", [b"x" * len(PNG), b"local media"])
def test_merge_media_collision_preserves_profile_and_replace_restores_bytes(two, local_bytes):
    a, b = two
    *_, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    backup.restore_archive(b.storage, b.paths.media, p, "replace", b.restore_marker)
    # Simulate different local bytes for the same persisted media ID, including equal length.
    dst = b.paths.media / f"{m['id']}.png"
    dst.write_bytes(local_bytes)
    before = b.storage.query("SELECT * FROM runs")
    media_before = b.storage.query("SELECT * FROM media")
    with pytest.raises(ValueError, match="Backup media conflicts"):
        backup.restore_archive(b.storage, b.paths.media, p, "merge", b.restore_marker)
    assert b.storage.query("SELECT * FROM runs") == before
    assert b.storage.query("SELECT * FROM media") == media_before
    assert dst.read_bytes() == local_bytes and not b.restore_marker.exists()
    st = backup.restore_archive(b.storage, b.paths.media, p, "replace", b.restore_marker)
    assert st["media_files"] == 1 and dst.read_bytes() == PNG
    assert backup.restore_archive(b.storage, b.paths.media, p, "merge", b.restore_marker)["media_files"] == 0


@pytest.mark.parametrize("mode, should_restore", [("merge", False), ("replace", True), (None, False)])
def test_interrupted_media_restore_respects_mode(two, mode, should_restore):
    a, b = two
    *_, m = _seed(a)
    p = backup.write_archive(a.storage, a.paths.media, a.paths.backups, "manual")
    backup.import_all(b.storage, backup.read_archive(p)[0], "replace")
    dst = b.paths.media / f"{m['id']}.png"
    dst.parent.mkdir(parents=True, exist_ok=True)
    local = b"x" * len(PNG)
    dst.write_bytes(local)
    marker = {"archive": str(p), "stage": "media"}
    if mode is not None:
        marker["mode"] = mode
    b.restore_marker.write_text(json.dumps(marker))
    result = backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)
    assert result["recovered"] is should_restore
    assert dst.read_bytes() == (PNG if should_restore else local)


def test_merge_rejects_same_media_id_with_different_metadata(two):
    a, b = two
    *_, media = _seed(a)
    archive = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    mid = media['id']
    local = b'GIF89a local picture'
    (b.paths.media / f'{mid}.gif').write_bytes(local)
    b.storage.execute('INSERT INTO media SELECT ?, ?, ?, ?, ?, ?, ?',
                      (mid, 'local.gif', 'image/gif', len(local), 'local digest', '', '2026-12-12'))
    before = backup.export_all(b.storage)['tables']
    with pytest.raises(ValueError, match='media conflicts'):
        backup.restore_archive(b.storage, b.paths.media, archive, 'merge', b.restore_marker)
    assert backup.export_all(b.storage)['tables'] == before
    assert (b.paths.media / f'{mid}.gif').read_bytes() == local
    assert not (b.paths.media / f'{mid}.png').exists()


def test_interrupted_restore_reports_missing_archive(two, tmp_path):
    _, b = two
    b.restore_marker.write_text(json.dumps({'archive': str(tmp_path / 'missing.zip'), 'stage': 'media', 'mode': 'replace'}))
    result = backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)
    assert not result['recovered']
    assert 'missing' in result['reason']


def test_interruption_after_database_commit_retries_media(two, monkeypatch):
    a, b = two
    _, guide, _, _, _, media = _seed(a)
    archive = backup.write_archive(a.storage, a.paths.media, a.paths.backups)

    def interrupted(*args, **kwargs):
        raise OSError('simulated stop before media stage')

    with monkeypatch.context() as patch:
        patch.setattr(backup, '_write_media', interrupted)
        with pytest.raises(OSError, match='simulated stop'):
            backup.restore_archive(b.storage, b.paths.media, archive, 'replace', b.restore_marker)
    assert b.cguides.get(guide['id'])['title'] == guide['title']
    assert not b.restore_marker.exists()
    assert b.media.path(media['id']) is None
    archive.rename(archive.with_suffix('.hold'))
    assert not backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)['recovered']
    archive.with_suffix('.hold').rename(archive)
    assert backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)['recovered']
    assert b.media.path(media['id'])[0].read_bytes() == PNG
    assert backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker) is None


def test_archive_rejects_missing_image_listed_in_manifest(two):
    a, _ = two
    _seed(a)
    source = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    incomplete = source.with_name('incomplete.zip')
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(incomplete, 'w') as dst:
        for name in ('backup.json', 'manifest.json'):
            dst.writestr(name, src.read(name))
    with pytest.raises(ValueError, match='missing a listed image file'):
        backup.read_archive(incomplete)


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_complete_backup_refuses_missing_or_corrupt_registered_media(two, damage):
    a, _ = two
    *_, media = _seed(a)
    good = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    original = good.read_bytes()
    path, _ = a.media.path(media["id"])
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(PNG[:-1] + bytes([PNG[-1] ^ 1]))
    with pytest.raises(ValueError, match="missing registered image|does not match registered media"):
        backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    assert list(a.paths.backups.glob("*.zip")) == [good]
    assert not list(a.paths.backups.glob("*.zip.part"))
    assert good.read_bytes() == original
    assert backup.read_archive(good)[1][path.name] == PNG


def test_archive_cross_checks_database_media_and_preserves_legacy_recovery(two):
    import hashlib
    a, _ = two
    *_, media = _seed(a)
    source = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    name = f"media/{media['id']}.png"
    with zipfile.ZipFile(source) as src:
        body = src.read("backup.json")
        manifest = json.loads(src.read("manifest.json"))
        assert manifest["media_complete"] is True

    # The archive's manifest alone is insufficient if it disagrees with the
    # database media record. A recomputed manifest must not hide that mismatch.
    altered = PNG[:-1] + bytes([PNG[-1] ^ 1])
    bad = source.with_name("altered.zip")
    manifest["files"][name] = hashlib.sha256(altered).hexdigest()
    with zipfile.ZipFile(bad, "w") as dst:
        dst.writestr("backup.json", body)
        dst.writestr(name, altered)
        dst.writestr("manifest.json", json.dumps(manifest))
    with pytest.raises(ValueError, match="does not match registered media"):
        backup.read_archive(bad)

    manifest["files"].pop(name)
    incomplete = source.with_name("new-incomplete.zip")
    with zipfile.ZipFile(incomplete, "w") as dst:
        dst.writestr("backup.json", body)
        dst.writestr("manifest.json", json.dumps(manifest))
    with pytest.raises(ValueError, match="missing a registered image"):
        backup.read_archive(incomplete)

    # Legacy archives can still recover their text and other personal data.
    manifest.pop("media_complete")
    legacy = source.with_name("legacy-incomplete.zip")
    with zipfile.ZipFile(legacy, "w") as dst:
        dst.writestr("backup.json", body)
        dst.writestr("manifest.json", json.dumps(manifest))
    payload, images = backup.read_archive(legacy)
    assert not images and payload["_missing_media"] == [name.removeprefix("media/")]
    assert backup.preview(a.storage, payload)["media_missing"] == 1
    assert backup.preview(a.storage, backup.read_archive(source)[0])["media_missing"] == 0


def test_manual_archives_created_in_same_second_are_distinct(two, monkeypatch):
    a, _ = two
    original = time.strftime
    monkeypatch.setattr(backup.time, "strftime",
                        lambda fmt, *args: "20261213-010000" if fmt == "%Y%m%d-%H%M%S" else original(fmt, *args))
    first = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    first_bytes = first.read_bytes()
    a.guides.create_run("Second backup")
    second = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    assert first != second and first.name.endswith("-manual.zip") and second.name.endswith("-manual.zip")
    assert first.read_bytes() == first_bytes
    assert backup.read_archive(first)[0]["tables"]["runs"] == []
    assert len(backup.read_archive(second)[0]["tables"]["runs"]) == 1


def test_uploaded_archive_previews_in_same_second_are_distinct(client, monkeypatch):
    original = time.strftime
    monkeypatch.setattr(backup.time, "strftime",
                        lambda fmt, *args: "20261213-010000" if fmt == "%Y%m%d-%H%M%S" else original(fmt, *args))
    import hashlib
    import io
    body = json.dumps({"format": backup.FORMAT, "format_version": backup.FORMAT_VERSION, "tables": {}}).encode()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("backup.json", body)
        archive.writestr("manifest.json", json.dumps({
            "format": backup.FORMAT, "files": {"backup.json": hashlib.sha256(body).hexdigest()}
        }))
    payload = {"data_b64": base64.b64encode(stream.getvalue()).decode()}
    s1, first = client.call("POST", "/api/backup/preview", payload)
    s2, second = client.call("POST", "/api/backup/preview", payload)
    assert s1 == s2 == 200 and first["name"] != second["name"]
    for result in (first, second):
        status, preview = client.call("POST", "/api/backup/preview", {"name": result["name"]})
        assert status == 200 and preview["name"] == result["name"]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_pending_restore_cannot_be_discarded_by_another_import(two, monkeypatch, mode):
    a, b = two
    *_, media = _seed(a)
    original = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    a.guides.create_run("Another run")
    second = backup.write_archive(a.storage, a.paths.media, a.paths.backups)

    def interrupted(*args, **kwargs):
        raise OSError("simulated media write interruption")

    with monkeypatch.context() as patch:
        patch.setattr(backup, "_write_media", interrupted)
        with pytest.raises(OSError, match="simulated media write interruption"):
            backup.restore_archive(b.storage, b.paths.media, original, "replace", b.restore_marker)

    before = backup.export_all(b.storage)["tables"]
    record = b.storage.query_one("SELECT value FROM meta WHERE key=?", (backup._RESTORE_META,))
    assert record is not None
    with pytest.raises(ValueError, match="previous backup restore is unfinished"):
        backup.restore_archive(b.storage, b.paths.media, second, mode, b.restore_marker)
    with pytest.raises(ValueError, match="previous backup restore is unfinished"):
        backup.import_all(b.storage, backup.read_archive(second)[0], mode)
    assert b.storage.query_one("SELECT value FROM meta WHERE key=?", (backup._RESTORE_META,)) == record
    assert backup.export_all(b.storage)["tables"] == before
    assert backup.finish_interrupted(b.storage, b.paths.media, b.restore_marker)["recovered"]
    assert b.media.path(media["id"])[0].read_bytes() == PNG
    assert backup.restore_archive(b.storage, b.paths.media, second, mode, b.restore_marker)["media_files"] == 0


def test_pending_restore_retry_api_verifies_replacement_archive_and_preserves_retention(ctx, client, monkeypatch):
    empty = backup.write_archive(ctx.storage, ctx.paths.media, ctx.paths.backups)
    *_, media = _seed(ctx)
    source = backup.write_archive(ctx.storage, ctx.paths.media, ctx.paths.backups)
    original_bytes = source.read_bytes()

    def interrupted(*args, **kwargs):
        raise OSError("simulated media write interruption")

    with monkeypatch.context() as patch:
        patch.setattr(backup, "_write_media", interrupted)
        with pytest.raises(OSError, match="simulated media write interruption"):
            backup.restore_archive(ctx.storage, ctx.paths.media, source, "replace", ctx.restore_marker)
    # Force the missing-source case without changing the saved database.
    source.unlink()
    record = ctx.storage.query_one("SELECT value FROM meta WHERE key=?", (backup._RESTORE_META,))
    before = backup.export_all(ctx.storage)["tables"]
    status, state = client.call("GET", "/api/backup/list")
    assert status == 200 and state["pending_restore"] is True
    status, missing = client.call("POST", "/api/backup/retry", {})
    assert status == 200 and not missing["recovered"] and "missing" in missing["reason"]
    status, wrong = client.call("POST", "/api/backup/retry", {"name": empty.name})
    assert status == 200 and not wrong["recovered"] and "changed" in wrong["reason"]
    assert ctx.storage.query_one("SELECT value FROM meta WHERE key=?", (backup._RESTORE_META,)) == record
    assert backup.export_all(ctx.storage)["tables"] == before
    status, _ = client.call("POST", "/api/backup/archive", {})
    assert status == 400
    assert backup.prune(ctx.paths.backups, ctx.storage) == 0
    assert backup.AutoBackup(ctx.storage, ctx.paths.media, ctx.paths.backups, ctx.settings).run_once() is None

    status, result = client.call("POST", "/api/backup/retry", {"data_b64": base64.b64encode(original_bytes).decode()})
    assert status == 200 and result["recovered"]
    assert ctx.media.path(media["id"])[0].read_bytes() == PNG
    assert backup.export_all(ctx.storage)["tables"] == before
    status, state = client.call("GET", "/api/backup/list")
    assert status == 200 and state["pending_restore"] is False
    assert client.call("POST", "/api/backup/retry", {})[0] == 400
    assert client.call("POST", "/api/backup/archive", {})[0] == 200

@pytest.mark.parametrize("limit,value,message", [
    ("MAX_ARCHIVE_ENTRIES", 2, "Backup archive is too large"),
    ("MAX_ARCHIVE_UNCOMPRESSED", 1, "Backup archive is too large"),
    ("MAX_JSON_BYTES", 1, "Backup data is too large"),
])
def test_archive_writer_enforces_restore_limits_without_replacing_backup(two, monkeypatch, limit, value, message):
    a, _ = two
    _seed(a)
    original = backup.write_archive(a.storage, a.paths.media, a.paths.backups)
    original_bytes = original.read_bytes()
    before = set(a.paths.backups.iterdir())
    with monkeypatch.context() as patch:
        patch.setattr(backup, limit, value)
        with pytest.raises(ValueError, match=message):
            backup.write_archive(a.storage, a.paths.media, a.paths.backups)
        with pytest.raises(ValueError, match=message):
            backup.read_archive(original)
    assert set(a.paths.backups.iterdir()) == before
    assert original.read_bytes() == original_bytes
    assert backup.read_archive(original)[1]


@pytest.mark.parametrize("oversized_member", ["backup.json", "manifest.json"])
def test_archive_reader_rejects_oversized_json_before_decompression(two, monkeypatch, oversized_member):
    a, _ = two
    a.paths.backups.mkdir(parents=True, exist_ok=True)
    source = a.paths.backups / "oversized.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ("backup.json", "manifest.json"):
            archive.writestr(name, b" " * (65 if name == oversized_member else 2))
    monkeypatch.setattr(backup, "MAX_JSON_BYTES", 64)
    def unexpected_read(*args, **kwargs):
        pytest.fail("Oversized metadata must be rejected before decompression")
    monkeypatch.setattr(zipfile.ZipFile, "read", unexpected_read)
    with pytest.raises(ValueError, match="Backup data is too large"):
        backup.read_archive(source)

def test_auto_failure_survives_restart_without_disclosing_paths(client, ctx, monkeypatch):
    ctx.settings.update({"backup.auto_hours": 24})
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("private-path.png")
        patch.setattr(backup, "write_archive", fail)
        with pytest.raises(OSError):
            ctx.auto_backup.run_once()
    state = client.call("GET", "/api/backup/list")[1]
    assert state["auto_failed_at"] and "private-path" not in state["auto_failed_at"]
    restarted = backup.AutoBackup(ctx.storage, ctx.paths.media, ctx.paths.backups, ctx.settings)
    assert restarted.failure == state["auto_failed_at"]
    assert restarted.run_once() and restarted.failure is None
    assert backup.AutoBackup(ctx.storage, ctx.paths.media, ctx.paths.backups, ctx.settings).failure is None



def test_backup_serializes_picture_deletion_until_archive_is_complete(ctx, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    mid = ctx.media.add("snapshot.png", base64.b64encode(PNG).decode())["id"]
    entered, release, started, deleted = Event(), Event(), Event(), Event()
    original = backup._write_archive

    def blocked(*args):
        entered.set()
        if not release.wait(10):
            raise RuntimeError("Backup test barrier timed out")
        return original(*args)

    def delete():
        started.set()
        try:
            return ctx.media.delete(mid)
        finally:
            deleted.set()

    monkeypatch.setattr(backup, "_write_archive", blocked)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(backup.write_archive, ctx.storage, ctx.paths.media, ctx.paths.backups)
        try:
            assert entered.wait(5)
            deletion = pool.submit(delete)
            assert started.wait(5)
            assert not deleted.wait(0.1)
        finally:
            release.set()
        archive = pending.result(timeout=15)
        assert deletion.result(timeout=15)
    payload, pictures = backup.read_archive(archive)
    assert any(row["id"] == mid for row in payload["tables"]["media"])
    assert pictures[mid + ".png"] == PNG
    assert ctx.media.path(mid) is None
