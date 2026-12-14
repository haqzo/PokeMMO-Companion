"""Connected tools (schema v3): Notes, Item Library, Box, Showcase, custom Guides, media, locations."""
import base64
import json
import sqlite3
import zipfile

import pytest

from companion.services import backup
from companion.services.items import build_catalog, categorize
from companion.services.library import parse_guide_text
from companion.storage import MIGRATIONS, Storage

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg=="


# ------------------------------------------------------------------ notes
def test_notes_crud_tags_search_archive_trash_restore(client):
    code, n = client.call("POST", "/api/notes", {"title": "Route 1 plan", "body": "Hunt **Pikachu** at night", "tags": "hunt, Kanto,hunt",
                                                 "links": [{"kind": "species", "ref": "25", "label": "Pikachu"}]})
    assert code == 200 and n["tags"] == ["hunt", "kanto"] and n["links"][0]["ref"] == "25" and n["state"] == "active"
    _, n2 = client.call("POST", "/api/notes", {"title": "Shopping", "body": "Buy ultra balls", "tags": ["shop"]})
    assert [x["id"] for x in client.call("GET", "/api/notes?q=pikachu%20night")[1]["notes"]] == [n["id"]]
    assert [x["id"] for x in client.call("GET", "/api/notes?tag=shop")[1]["notes"]] == [n2["id"]]
    assert [x["id"] for x in client.call("GET", "/api/notes?kind=species&ref=25")[1]["notes"]] == [n["id"]]
    code, e = client.call("PATCH", f"/api/notes/{n['id']}", {"body": "Edited", "pinned": True})
    assert e["body"] == "Edited" and e["pinned"]
    client.call("POST", f"/api/notes/{n2['id']}/archive")
    assert [x["id"] for x in client.call("GET", "/api/notes")[1]["notes"]] == [n["id"]]
    assert client.call("GET", "/api/notes?state=archived")[1]["notes"][0]["id"] == n2["id"]
    code, _ = client.call("DELETE", f"/api/notes/{n['id']}")
    assert code == 400  # must be in trash first
    client.call("POST", f"/api/notes/{n['id']}/trash")
    code, _ = client.call("PATCH", f"/api/notes/{n['id']}", {"body": "x"})
    assert code == 400
    client.call("POST", f"/api/notes/{n['id']}/restore")
    assert client.call("GET", f"/api/notes/{n['id']}")[1]["state"] == "active"
    client.call("POST", f"/api/notes/{n['id']}/trash")
    assert client.call("DELETE", f"/api/notes/{n['id']}")[0] == 200
    assert client.call("GET", f"/api/notes/{n['id']}")[0] == 404


def test_note_validation_and_links(client):
    assert client.call("POST", "/api/notes", {"title": "x" * 201})[0] == 400
    assert client.call("POST", "/api/notes", {"links": [{"kind": "script", "ref": "1"}]})[0] == 400
    assert client.call("POST", "/api/notes", {"tags": [f"t{i}" for i in range(21)]})[0] == 400
    _, n = client.call("POST", "/api/notes", {"title": "a"})
    _, n = client.call("POST", f"/api/notes/{n['id']}/links", {"kind": "location", "ref": "kanto:12", "label": "Route 1"})
    assert n["links"] == [{"kind": "location", "ref": "kanto:12", "label": "Route 1"}]
    _, n = client.call("DELETE", f"/api/notes/{n['id']}/links/location/kanto%3A12")
    assert n["links"] == []


def test_notes_export_markdown_and_duplicate(client):
    _, n = client.call("POST", "/api/notes", {"title": "Gym list", "body": "1. Brock", "tags": ["gyms"]})
    _, d = client.call("POST", f"/api/notes/{n['id']}/duplicate")
    assert d["title"] == "Gym list (copy)" and d["id"] != n["id"]
    _, ex = client.call("GET", f"/api/notes/export?ids={n['id']}")
    assert ex["markdown"].startswith("# Gym list") and "tags: [gyms]" in ex["markdown"] and len(ex["json"]["notes"]) == 1


def test_note_save_rejects_stale_revision_and_backup_replace_invalidates_editors(client, ctx):
    _, note = client.call("POST", "/api/notes", {"title": "Original", "body": "draft"})
    path = "/api/notes/" + note["id"]
    saved_backup = backup.export_all(ctx.storage)
    code, updated = client.call("PATCH", path, {"body": "First edit", "revision": note["revision"]})
    assert code == 200 and updated["revision"] != note["revision"]
    assert client.call("PATCH", path, {"body": "Stale edit", "revision": note["revision"]})[0] == 409
    assert client.call("GET", path)[1]["body"] == "First edit"

    backup.import_all(ctx.storage, saved_backup, "replace")
    restored = client.call("GET", path)[1]
    assert restored["body"] == "draft"
    assert restored["revision"] not in (note["revision"], updated["revision"])
    assert client.call("PATCH", path, {"body": "Still stale", "revision": updated["revision"]})[0] == 409


def test_conflicting_note_draft_survives_backup_and_is_copied_atomically(client, ctx):
    _, original = client.call("POST", "/api/notes", {"title": "Original", "body": "starting text"})
    base = f"/api/notes/{original['id']}"
    content = {"title": "Original", "body": "unsaved in the second window", "tags": ["plan"]}
    _, newer = client.call("PATCH", base, {"body": "saved in the first window"})
    did = "a" * 32
    assert client.call("PATCH", base, {**content, "revision": original["revision"],
                                      "draft": {"id": did, "content": content}})[0] == 409
    backup.import_all(ctx.storage, backup.export_all(ctx.storage), "replace")

    _, drafts = client.call("GET", base + "/drafts")
    assert len(drafts["drafts"]) == 1 and drafts["drafts"][0]["content"]["body"] == content["body"]
    code, copied = client.call("POST", base + "/drafts/" + did)
    assert code == 200 and copied["id"] != original["id"]
    assert copied["body"] == content["body"] and copied["tags"] == ["plan"]
    assert client.call("POST", base + "/drafts/" + did)[0] == 404
    assert client.call("GET", base)[1]["body"] == newer["body"]


def test_import_notes_creates_independent_copies_or_rolls_back_batch(client, ctx):
    notes = [{"title": "Notes", "body": "Café"}, {"title": "Notes", "body": "路线"}]
    original = ctx.notes.create(notes[0])
    path = "/api/notes/import"
    assert client.call("POST", path, {"documents": [notes[0], {"title": "Too long", "body": "x" * 200001}]})[0] == 400
    assert [n["id"] for n in ctx.notes.list()["notes"]] == [original["id"]]
    code, imported = client.call("POST", path, {"documents": notes})
    assert code == 200 and [n["body"] for n in imported["notes"]] == ["Café", "路线"]
    assert len({n["id"] for n in ctx.notes.list()["notes"]}) == 3


def test_table_preview_quotes_unicode_and_literal_formulas(client, ctx):
    payload = {"text": 'Name;Value\n"路线;Kanto";"A|B"\nPrice;=1+2', "delimiter": ";", "header": True}
    code, table = client.call("POST", "/api/notes/table-preview", payload)
    assert code == 200 and table["headers"] == ["Name", "Value"]
    assert table["sample"] == [["路线;Kanto", "A|B"], ["Price", "=1+2"]]
    assert r"A\|B" in table["body"] and "=1+2" in table["body"]
    assert ctx.notes.list()["notes"] == []
    assert client.call("POST", "/api/notes/table-preview", {**payload, "text": "a;b\nc"})[0] == 400
    assert client.call("POST", "/api/notes/table-preview", {**payload, "text": '"a\nb";c'})[0] == 400
    assert client.call("POST", "/api/notes/table-preview", {**payload, "text": "a;b", "header": False})[1]["headers"] == ["1", "2"]


def test_notes_json_archive_preview_roundtrip_and_atomic_validation(client, ctx):
    first = ctx.notes.create({"title": "Plan", "body": "路线", "tags": ["hunt"], "pinned": True, "colour": "green"})
    second = ctx.notes.create({"title": "Checklist", "body": "- [ ] Train"})
    ctx.notes.add_link(first["id"], {"kind": "note", "ref": second["id"], "label": "Checklist"})
    ctx.notes.add_link(first["id"], {"kind": "species", "ref": "25", "label": "Pikachu"})
    ctx.notes.add_link(first["id"], {"kind": "owned", "ref": "foreign", "label": "Private box entry"})
    ctx.notes.set_state(second["id"], "archive")
    # Force timestamp ties to verify deterministic list/detail ordering.
    ctx.storage.execute("UPDATE note_links SET created_at=? WHERE note_id=?", ("2026-01-01T00:00:00Z", first["id"]))
    original = ctx.notes.list(state="all")["notes"]
    assert all(ctx.notes.get(n["id"]) == n for n in original)
    _, exported = client.call("GET", "/api/notes/export")
    archive = exported["json"]
    preview_path = "/api/notes/archive-preview"
    import_path = "/api/notes/archive-import"
    code, preview = client.call("POST", preview_path, archive)
    assert code == 200 and ctx.notes.list(state="all")["notes"] == original
    plan = next(n for n in preview["notes"] if n["title"] == "Plan")
    assert [l["label"] for l in plan["omitted_links"]] == ["Private box entry"]
    assert client.call("POST", import_path, {**archive, "notes": [archive["notes"][0]] * 2})[0] == 400
    assert client.call("POST", import_path, {**archive, "notes": [archive["notes"][0], {**archive["notes"][1], "colour": "invalid"}]})[0] == 400
    assert client.call("POST", import_path, {**archive, "format": "foreign"})[0] == 400
    assert client.call("POST", import_path, {**archive, "notes": [{**archive["notes"][0], "links": [{"kind": [], "ref": "25"}]}]})[0] == 400
    assert ctx.notes.list(state="all")["notes"] == original
    code, result = client.call("POST", import_path, archive)
    assert code == 200
    copies = {n["title"]: n for n in result["notes"]}
    assert copies["Plan"]["id"] != first["id"] and copies["Checklist"]["id"] != second["id"]
    assert copies["Plan"]["body"] == "路线" and copies["Plan"]["tags"] == ["hunt"]
    assert copies["Plan"]["pinned"] and copies["Plan"]["colour"] == "green"
    assert copies["Checklist"]["state"] == "active"
    assert {(l["kind"], l["ref"]) for l in copies["Plan"]["links"]} == {("note", copies["Checklist"]["id"]), ("species", "25")}
    assert ctx.notes.get(second["id"])["state"] == "archived"
    assert all(ctx.notes.get(n["id"]) == n for n in original)


def test_species_notes_stay_separate(client, ctx):
    client.call("PUT", "/api/dex/species/25/note", {"body": "old per-species note"})
    assert client.call("GET", "/api/notes")[1]["notes"] == []
    sn = client.call("GET", "/api/notes/species")[1]["notes"]
    assert sn[0]["species_id"] == 25 and sn[0]["body"] == "old per-species note"


# ------------------------------------------------------------------ items
ITEMS = [
    {"id": 5083, "name": "Thunderstone", "desc": "A peculiar stone that makes certain species of POKéMON evolve.", "region_id": 2, "icon_id": 5083, "name_string_id": 1, "desc_string_id": 2},
    {"id": 83, "name": "Thunderstone", "desc": "A peculiar stone that makes certain species of POKéMON evolve.", "region_id": 0, "icon_id": 5083, "name_string_id": 1, "desc_string_id": 2},
    {"id": 5155, "name": "Oran Berry", "desc": "Restores HP.", "region_id": 2, "icon_id": 5155, "name_string_id": 3, "desc_string_id": 4},
    {"id": 9, "name": "???", "desc": "", "region_id": 0, "icon_id": -1},
    {"id": 777, "name": "TM - Thunderbolt", "desc": "Teaches Thunderbolt.", "region_id": 2, "icon_id": 4000},
]
SPECIES = {25: {"evolutions": [{"to": 26, "method": "ITEM", "value": 5083}], "held_item_ids": [5155]}, 1: {"evolutions": [], "held_item_ids": []}}


def test_catalog_groups_aliases_without_losing_source_ids():
    cat = build_catalog(ITEMS, SPECIES, {"5083.png", "5155.png"}, {"es": {1: "Piedra Trueno"}})
    stone = [g for g in cat["groups"] if g["name"] == "Thunderstone"][0]
    assert sorted(r["id"] for r in stone["records"]) == [83, 5083] and stone["category"] == "evolution"
    assert stone["names"] == {"es": "Piedra Trueno"} and stone["evolution_uses"][0]["to"] == 26
    berry = [g for g in cat["groups"] if g["name"] == "Oran Berry"][0]
    assert berry["held_by"] == [25] and berry["category"] == "berries"
    tm = [g for g in cat["groups"] if g["name"].startswith("TM")][0]
    assert tm["icon"] is None and tm["move_name"] == "Thunderbolt" and tm["category"] == "tms"
    assert [g for g in cat["groups"] if g["name"] == "???"][0]["category"] == "placeholder"
    assert cat["stats"] == {"records": 5, "with_icon": 3, "missing_icon": 2}


def test_category_rules_explain_themselves():
    assert categorize({"id": 1, "name": "Ultra Ball", "desc": "A Poké Ball"}, set()) == ("balls", "name ends with “Ball”")
    assert categorize({"id": 2, "name": "Leftovers", "desc": "An item to be held by a POKéMON."}, set())[0] == "hold"
    assert categorize({"id": 3, "name": "Goodie Bag (2023)", "desc": "contains an unknown reward"}, set())[0] == "rewards"


def test_item_api_works_on_a_clean_install(client):
    """Built-in item data (names, categories, links, PokeMMO item icons; no description texts) without any import."""
    code, r = client.call("GET", "/api/items")
    assert code == 200 and r["available"] is True and len(r["items"]) > 2000
    with_icon = [i for i in r["items"] if i.get("icon")]
    assert len(with_icon) > 2000 and all(i["icon"].startswith("/assets/item-icons/") for i in with_icon)
    import urllib.request
    with urllib.request.urlopen(client.base + with_icon[0]["icon"]) as resp:
        assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"


def test_item_user_state_and_alias_lookup(client, ctx):
    (ctx.paths.dex_dir).mkdir(parents=True, exist_ok=True)
    (ctx.paths.dex_dir / "items.json").write_text(json.dumps(build_catalog(ITEMS, SPECIES, {"5083.png"}, {})))
    ctx.items.reload()
    code, r = client.call("PUT", "/api/items/83/user", {"favourite": True, "qty": 3})  # alias id resolves to the group
    assert code == 200 and r == {"id": 83, "fav": True, "qty": 3} or r["qty"] == 3
    _, d = client.call("GET", "/api/items/5083")
    assert d["fav"] and d["qty"] == 3 and len(d["records"]) == 2
    assert client.call("PUT", "/api/items/5083/user", {"qty": -1})[0] == 400
    lst = client.call("GET", "/api/items")[1]
    assert lst["available"] and lst["counts"]["evolution"] == 1


@pytest.mark.skipif(not __import__("os").environ.get("POKEMMO_DUMPS_DIR"), reason="needs POKEMMO_DUMPS_DIR")
def test_real_dump_item_library(dump_paths):
    from companion.services.items import ItemService
    from companion.storage import Storage as S
    svc = ItemService(dump_paths, S(dump_paths.db, dump_paths.backups))
    stats = svc.catalog["stats"]
    assert stats["records"] == 3006 and stats["with_icon"] + stats["missing_icon"] == 3006
    names = {g["name"] for g in svc.catalog["groups"]}
    assert {"Master Ball", "Thunderstone", "Destiny Knot", "Leftovers"} <= names
    thunder = svc.by_id[5083]
    assert any(u["to"] == 26 for u in thunder["evolution_uses"])
    # icons were extracted only into the private data folder
    assert (dump_paths.assets_dir / "items" / "5083.png").exists()


# --------------------------------------------------------------- box / showcase
def test_box_validation_and_sync_is_explicit(client, ctx):
    run = ctx.guides.create_run("Ash")
    assert client.call("POST", "/api/box", {"species_id": 25, "ivs": {"hp": 32}})[0] == 400
    assert client.call("POST", "/api/box", {"species_id": 25, "evs": {"hp": 252, "attack": 252, "defense": 252}})[0] == 400
    assert client.call("POST", "/api/box", {"species_id": 25, "moves": ["a", "b", "c", "d", "e"]})[0] == 400
    assert client.call("POST", "/api/box", {"species_id": 25, "nature": "Grumpy"})[0] == 400
    code, e = client.call("POST", "/api/box", {"species_id": 25, "nickname": "Sparky", "shiny": True, "alpha": True, "nature": "Timid",
                                              "ivs": {"hp": 31, "speed": 31}, "run_id": run["id"], "method": "horde", "encounter_count": 4021})
    assert code == 200 and e["iv_total"] == 62 and e["species_name"] == "Pikachu"
    # recording a Box entry does not touch the Pokédex registration
    assert ctx.storage.query("SELECT * FROM dex_progress") == []
    _, res = client.call("POST", f"/api/box/{e['id']}/sync-dex", {"run_id": run["id"], "status": "caught_ot"})
    assert res["previous"] is None and res["now"]["owned_shiny"] == 1 and res["now"]["caught_alpha"] == 1
    client.call("DELETE", f"/api/box/{e['id']}")
    assert client.call("GET", "/api/box")[1]["entries"] == []
    client.call("POST", f"/api/box/{e['id']}/restore")
    assert len(client.call("GET", "/api/box")[1]["entries"]) == 1


def test_showcase_hides_sensitive_fields_by_default(client):
    _, e = client.call("POST", "/api/box", {"species_id": 6, "nickname": "Blaze", "ot": "Secret", "ivs": {"hp": 31}, "encounter_count": 99})
    _, hidden = client.call("POST", "/api/box", {"species_id": 7, "showcase_ok": False})
    code, sc = client.call("POST", "/api/showcases", {"name": "Shinies", "entries": [e["id"], hidden["id"], "missing"]})
    assert code == 200 and len(sc["items"]) == 1
    it = sc["items"][0]
    assert it["nickname"] == "Blaze" and it["ot"] is None and it["ivs"] is None and it["encounter_count"] is None
    _, sc = client.call("PUT", f"/api/showcases/{sc['id']}", {"name": "Shinies", "entries": [e["id"]],
                                                               "options": {"show": {"ot": True, "encounter_count": True}}})
    assert sc["items"][0]["ot"] == "Secret" and sc["items"][0]["encounter_count"] == 99
    assert client.call("POST", "/api/showcases", {"name": "x", "template": "hologram"})[0] == 400


# ------------------------------------------------------------ custom guides
def test_custom_guide_steps_cycles_and_history(client):
    code, g = client.call("POST", "/api/cguides", {"title": "Kanto gym rerun", "scope": "gym_rerun", "region": "kanto", "recurring": True,
                                                   "steps": [{"kind": "heading", "text": "Pewter"}, {"kind": "check", "text": "Brock"},
                                                             {"kind": "check", "text": "Misty"}]})
    assert code == 200 and g["checks"] == 2 and g["done"] == 0
    s1 = g["steps"][1]["id"]
    _, g = client.call("POST", f"/api/cguides/{g['id']}/mark", {"step_id": s1, "done": True})
    assert g["done"] == 1 and g["cycle"]["number"] == 1
    # editing/reordering keeps step ids and marks
    steps = [g["steps"][2], g["steps"][1], {"kind": "check", "text": "Lt. Surge"}]
    _, g = client.call("PUT", f"/api/cguides/{g['id']}/steps", {"steps": steps})
    assert g["steps"][1]["id"] == s1 and g["steps"][1]["done_at"] and g["checks"] == 3
    _, g = client.call("POST", f"/api/cguides/{g['id']}/complete", {"note": "week 47"})
    assert g["cycle"]["number"] == 2 and g["done"] == 0
    assert [h["number"] for h in g["history"]] == [2, 1] and g["history"][1]["done"] == 1
    _, ex = client.call("GET", f"/api/cguides/{g['id']}/export")
    assert "- [ ] Brock" in ex["markdown"]


def test_guide_text_import_preview():
    steps = parse_guide_text("# Pewter City\n- [ ] Beat Brock\n  - buy potions\nPlain text\n1. Numbered")
    assert [s["kind"] for s in steps] == ["heading", "check", "check", "text", "check"] and steps[2]["depth"] == 1


def test_guide_import_rejects_pdf_and_reads_docx(client):
    assert client.call("POST", "/api/cguides/import/preview", {"filename": "a.pdf", "content_b64": base64.b64encode(b"%PDF").decode()})[0] == 400
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Route 1</w:t></w:r></w:p>'
                   '<w:p><w:r><w:t>Catch Rattata</w:t></w:r></w:p></w:body></w:document>')
    code, r = client.call("POST", "/api/cguides/import/preview", {"filename": "g.docx", "content_b64": base64.b64encode(buf.getvalue()).decode()})
    assert code == 200 and [s["kind"] for s in r["steps"]] == ["heading", "check"] and r["title"] == "g"


# ------------------------------------------------------------------ media
def test_media_upload_validates_type_and_serves_locally(client, ctx):
    assert client.call("POST", "/api/media", {"filename": "x.svg", "data_b64": base64.b64encode(b"<svg/>").decode()})[0] == 400
    code, m = client.call("POST", "/api/media", {"filename": "shot.png", "data_b64": PNG})
    assert code == 200 and m["url"].startswith("/media/")
    import urllib.request
    with urllib.request.urlopen(client.base + m["url"]) as r:
        assert r.headers["Content-Type"] == "image/png" and r.read().startswith(b"\x89PNG")
    assert (ctx.paths.media / f"{m['id']}.png").exists()


def test_note_link_capacity_is_consistent_and_duplicates_are_idempotent(client, ctx):
    links = [{"kind": "item", "ref": str(i), "label": str(i)} for i in range(1, 51)]
    note = ctx.notes.create({"title": "Full note", "links": links})
    path = f"/api/notes/{note['id']}"
    status, same = client.call("POST", path + "/links", links[0])
    assert status == 200 and same == note
    assert client.call("POST", path + "/links", {"kind": "item", "ref": "51"})[0] == 400
    assert ctx.notes.get(note["id"]) == note
    assert client.call("DELETE", path + "/links/item/1")[0] == 200
    assert client.call("POST", path + "/links", {"kind": "item", "ref": "51"})[0] == 200
    status, exported = client.call("GET", "/api/notes/export?ids=" + note["id"])
    assert status == 200
    status, copied = client.call("POST", "/api/notes/archive-import", exported["json"])
    assert status == 200 and len(copied["notes"][0]["links"]) == 50


def test_media_failed_metadata_or_registration_leaves_no_orphan(client, ctx, monkeypatch):
    before = set(ctx.paths.media.iterdir())
    before_rows = ctx.storage.query("SELECT * FROM media")
    for field in ("filename", "label"):
        payload = {"filename": "shot.png", "data_b64": PNG, field: "x" * 201}
        assert client.call("POST", "/api/media", payload)[0] == 400
        assert set(ctx.paths.media.iterdir()) == before
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("simulated media registration failure")
    with monkeypatch.context() as patch:
        patch.setattr(ctx.storage, "execute", fail)
        with pytest.raises(sqlite3.OperationalError):
            ctx.media.add("shot.png", PNG)
    assert set(ctx.paths.media.iterdir()) == before
    assert ctx.storage.query("SELECT * FROM media") == before_rows


def test_media_id_collision_cannot_overwrite_existing_image(ctx, monkeypatch):
    from companion.services import library
    first = ctx.media.add("original.png", PNG)
    path, _ = ctx.media.path(first["id"])
    old = path.read_bytes()
    before = ctx.storage.query("SELECT * FROM media")
    monkeypatch.setattr(library, "_id", lambda: first["id"])
    other = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGNkYPjPwMDAxMDAwMDAAAALHwEDmIWXfgAAAABJRU5ErkJggg=="
    with pytest.raises(library.LibraryError, match="identifier already exists"):
        ctx.media.add("other.png", other)
    assert path.read_bytes() == old
    assert ctx.storage.query("SELECT * FROM media") == before


# --------------------------------------------------------------- migration / backup
def test_v2_database_migrates_to_v3_keeping_progress(tmp_path):
    db = tmp_path / "v2.sqlite3"
    con = sqlite3.connect(db)
    for v in (1, 2):
        for stmt in MIGRATIONS[v]:
            con.execute(stmt)
    con.execute("INSERT INTO meta(key, value) VALUES('schema_version', '2')")
    con.execute("INSERT INTO runs(id, character_name, run_label, last_region, created_at, updated_at) VALUES('r1','Old','', 'kanto','t','t')")
    con.execute("INSERT INTO dex_progress(run_id, species_id, status, updated_at) VALUES('r1', 640, 'owned', 't')")
    con.execute("INSERT INTO notes(species_id, body, updated_at) VALUES(25, 'keep me', 't')")
    con.commit(); con.close()
    s = Storage(db, tmp_path / "b")
    assert s.migrated_from == 2 and "pre-migration-v2-to-v" in s.backup_created
    assert s.query_one("SELECT status FROM dex_progress WHERE species_id=640")["status"] == "owned"
    assert s.query_one("SELECT body FROM notes WHERE species_id=25")["body"] == "keep me"
    for t in ("lib_notes", "note_links", "item_user", "owned_pokemon", "showcases", "custom_guides", "custom_guide_steps",
              "guide_cycles", "guide_cycle_marks", "media", "dex_observations"):
        s.query(f"SELECT * FROM {t}")
    s.close()
    s2 = Storage(db, tmp_path / "b")  # idempotent re-open
    assert s2.migrated_from is None
    s2.close()


def test_backup_roundtrip_includes_connected_tools(client, ctx):
    _, n = client.call("POST", "/api/notes", {"title": "keep", "links": [{"kind": "species", "ref": "1"}]})
    _, e = client.call("POST", "/api/box", {"species_id": 1})
    client.call("POST", "/api/cguides", {"title": "g", "steps": [{"kind": "check", "text": "a"}]})
    data = backup.export_all(ctx.storage)
    for t in ("lib_notes", "note_links", "owned_pokemon", "custom_guides", "custom_guide_steps"):
        assert data["tables"][t], t
    ctx.storage.execute("DELETE FROM lib_notes")
    ctx.storage.execute("DELETE FROM note_links")
    backup.import_all(ctx.storage, data, "merge")
    assert client.call("GET", f"/api/notes/{n['id']}")[1]["links"][0]["ref"] == "1"


# ----------------------------------------------------------- species + forms catalog
REQUIRED_FORMS = ["386:attack", "386:defense", "386:speed", "351:sunny", "351:rainy", "351:snowy", "479:heat", "479:wash", "479:frost",
                  "479:fan", "479:mow", "412:sandy", "412:trash", "413:sandy", "413:trash", "422:east", "423:east", "585:summer", "586:winter",
                  "550:blue-striped", "555:zen", "641:therian", "642:therian", "645:therian", "646:black", "646:white", "647:resolute",
                  "648:pirouette", "649:douse", "649:shock", "649:burn", "649:chill", "487:origin", "492:sky", "493:fire", "201:question"]


def test_catalog_has_649_species_plus_named_forms(client):
    _, r = client.call("GET", "/api/dex/species")
    assert len(r["species"]) == 649 and len(r["forms"]) == 82
    keys = {f["entry"] for f in r["forms"]}
    assert set(REQUIRED_FORMS) <= keys and len(keys) == 82


def test_catalog_parity_with_synergy_reference_by_key_not_count(client, ctx):
    _, p = client.call("GET", "/api/dex/catalog/parity")
    assert p["match"] and p["ours_total"] == p["reference_total"] == 731
    assert p["missing_here"] == [] and p["not_in_reference"] == [] and p["unresolved_reference_slugs"] == []
    # dropping one form must be reported as a missing key, not hidden by a matching total
    ctx.dex.forms.pop("479:wash")
    from companion.config import BUNDLED_DATA_DIR
    p2 = ctx.dex.parity(json.loads((BUNDLED_DATA_DIR / "catalog_reference_synergy.json").read_text()))
    assert p2["missing_here"] == ["479:wash"] and not p2["match"]


def test_form_types_stats_and_honest_availability(client):
    _, d = client.call("GET", "/api/dex/species/646?form=black")
    f = d["form"]
    assert f["types"] == ["dragon", "ice"] and f["stats"]["attack"] == 170 and f["types_source"] == "Companion forms manifest"
    assert "flying" not in d["form_matchups"]["groups"]["0"] and len(d["catalog_forms"]) == 3 and d["catalog_forms"][0]["base"]
    _, r = client.call("GET", "/api/dex/species")
    kb = [x for x in r["forms"] if x["entry"] == "646:black"][0]
    assert kb["permanent"] is None and kb["tags"] == ["unverified"]  # a form is never assumed obtainable
    burmy = [x for x in r["forms"] if x["entry"] == "412:sandy"][0]
    assert burmy["tags"] == [s for s in r["species"] if s["id"] == 412][0]["tags"]  # cosmetic variant follows its species
    assert client.call("GET", "/api/dex/species/25?form=nope")[0] == 404


def test_forms_never_inflate_registration_counts(client, ctx):
    run = ctx.guides.create_run("A")
    client.call("PUT", f"/api/dex/progress/{run['id']}/479", {"status": "owned"})
    _, c = client.call("GET", f"/api/dex/progress/{run['id']}/counts")
    assert c["owned"] == 1 and c["scope_size"] == 649


@pytest.mark.skipif(not __import__("os").environ.get("POKEMMO_DUMPS_DIR"), reason="needs POKEMMO_DUMPS_DIR")
def test_manifest_agrees_with_users_client_form_records(dex):
    checked = 0
    for key in dex.forms:
        e = dex.form_entry(key)
        assert e["mismatch"] == [], key
        if e["client_record"]:
            assert e["in_client"] and e["stats_source"] == "PokeMMO game data", key
            checked += 1
    assert checked == 18

def test_profile_appearance_uses_existing_media_and_valid_crop(client, ctx):
    gif="R0lGODlhEAAIAIEAAGQotAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQAHgAAACwAAAAAEAAIAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgAh+QQBHgABACwAAAAAEAAIAIEotHgAAAAAAAAAAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgA7"
    code,m=client.call("POST","/api/media",{"filename":"qa.gif","data_b64":gif,"label":"Profile banner"})
    assert code==200 and m["mime"]=="image/gif"
    crop={"id":m["id"],"mime":m["mime"],"x":25,"y":70,"zoom":175}
    assert client.call("PATCH","/api/settings",{"profile.appearance":{"avatar":None,"banner":crop}})[0]==200
    assert ctx.settings.get("profile.appearance")["banner"]==crop
    assert (ctx.paths.media/(m["id"]+".gif")).read_bytes()==base64.b64decode(gif)
    for invalid in ({**crop,"id":"../secret"},{**crop,"zoom":301},{**crop,"x":False},{**crop,"mime":"image/svg+xml"}):
        assert client.call("PATCH","/api/settings",{"profile.appearance":{"banner":invalid}})[0]==400
    assert ctx.settings.get("profile.appearance")["banner"]==crop


def test_custom_guide_import_limit_is_explicit_and_creation_atomic(client, ctx):
    exact = "\n".join(f"- Step {n}" for n in range(2000))
    code, preview = client.call("POST", "/api/cguides/import/preview", {"text": exact})
    assert code == 200 and preview["count"] == 2000
    code, _ = client.call("POST", "/api/cguides/import/preview", {"text": exact + "\n- Overflow"})
    assert code == 400
    before = {g["id"] for g in ctx.cguides.list(True)}
    code, _ = client.call("POST", "/api/cguides", {"title": "Invalid import", "steps": [
        {"kind": "check", "text": "valid first step"}, {"kind": "bogus", "text": "invalid second step"}]})
    assert code == 400
    assert {g["id"] for g in ctx.cguides.list(True)} == before
    code, _ = client.call("POST", "/api/cguides", {"title": "Over limit", "steps": preview["steps"] + [{"text": "overflow"}]})
    assert code == 400
    assert {g["id"] for g in ctx.cguides.list(True)} == before


def test_custom_guide_invalid_edit_preserves_progress(client, ctx):
    guide = ctx.cguides.create({"title": "Keep checklist", "steps": [{"kind": "check", "text": "Before"}]})
    sid = guide["steps"][0]["id"]
    ctx.cguides.mark(guide["id"], sid, True)
    code, _ = client.call("PUT", f"/api/cguides/{guide['id']}/steps", {"steps": [
        {"id": sid, "kind": "check", "text": "Changed"}, {"id": sid, "kind": "check", "text": "Duplicate"}]})
    assert code == 400
    after = ctx.cguides.get(guide["id"])
    assert len(after["steps"]) == 1 and after["steps"][0]["text"] == "Before"
    assert after["steps"][0]["id"] == sid and after["done"] == 1


def test_guide_metadata_and_steps_share_one_revision_and_transaction(client, ctx):
    g = ctx.cguides.create({"title": "Keep guide", "recurring": True, "steps": [{"text": "Brock"}, {"text": "Misty"}]})
    first, second = g["steps"]
    marked = ctx.cguides.mark(g["id"], first["id"], True)
    path = f"/api/cguides/{g['id']}"
    attempt = {"title": "New title", "revision": g["revision"], "steps": [second, first, first]}
    assert client.call("PATCH", path, attempt)[0] == 400
    assert client.call("GET", path)[1] == marked

    code, saved = client.call("PATCH", path, {**attempt, "steps": [second, first]})
    assert code == 200 and saved["title"] == "New title"
    assert [s["id"] for s in saved["steps"]] == [second["id"], first["id"]]
    assert saved["steps"][1]["done_at"] == marked["steps"][0]["done_at"]
    assert saved["history"] == marked["history"]
    assert client.call("PATCH", path, {"title": "Stale title", "revision": g["revision"]})[0] == 409
    assert client.call("GET", path)[1] == saved


@pytest.mark.parametrize("filename,member", [("g.docx", "word/document.xml"), ("g.odt", "content.xml")])
def test_guide_document_preview_rejects_expansion_duplicate_and_dtd(client, filename, member):
    import io
    from companion.routes_library import MAX_GUIDE_XML_BYTES

    def preview(payload):
        return client.call("POST", "/api/cguides/import/preview", {
            "filename": filename, "content_b64": base64.b64encode(payload).decode()
        })[0]

    def archive(xml, duplicate=False):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(member, xml)
            if duplicate:
                with pytest.warns(UserWarning, match="Duplicate name"):
                    z.writestr(member, xml)
        return buf.getvalue()

    oversized = archive(b"<root>" + b" " * MAX_GUIDE_XML_BYTES + b"</root>")
    assert len(oversized) < 8_000_000  # compressed upload passes the existing upload limit
    assert preview(oversized) == 400
    assert preview(archive(b"<root/>", duplicate=True)) == 400
    assert preview(archive(b'<!DOCTYPE root [<!ENTITY x "expanded">]><root>&x;</root>')) == 400
    assert preview(archive('<!DOCTYPE root><root/>'.encode("utf-16"))) == 400
    assert preview(archive(b"<broken>")) == 400
    assert preview(b"not a zip") == 400


def test_guide_document_preview_reads_valid_odt(client):
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("content.xml", '<root xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<text:h>Route one</text:h><text:p>Catch Rattata</text:p></root>')
    code, r = client.call("POST", "/api/cguides/import/preview", {
        "filename": "g.odt", "content_b64": base64.b64encode(buf.getvalue()).decode()
    })
    assert code == 200 and [s["kind"] for s in r["steps"]] == ["heading", "check"]
    assert r["steps"][1]["text"] == "Catch Rattata"


def test_guide_recovery_drafts_are_isolated_and_survive_backup(client, ctx):
    guide = ctx.cguides.create({"title": "Original", "recurring": True, "steps": [{"text": "Brock"}, {"text": "Misty"}]})
    guide = ctx.cguides.mark(guide["id"], guide["steps"][0]["id"], True)
    base = f"/api/cguides/{guide['id']}"
    a, b = "a" * 32, "b" * 32
    draft = {"title": "", "description": "  路线  ", "location": "", "scope": "custom", "region": "",
             "recurring": True, "revision": guide["revision"],
             "steps": [{"id": guide["steps"][0]["id"], "kind": "check", "text": "Brock", "depth": 0},
                       {"kind": "text", "text": "  new draft  ", "depth": 0}]}
    assert client.call("PUT", base + "/drafts/" + a, draft)[0] == 200
    assert client.call("PUT", base + "/drafts/" + b, {**draft, "title": "Other window"})[0] == 200
    assert ctx.cguides.get(guide["id"]) == guide
    assert client.call("DELETE", base)[0] == 409
    assert client.call("PUT", base + "/drafts/" + a, {**draft, "steps": draft["steps"] + [draft["steps"][0]]})[0] == 400
    assert client.call("PATCH", base, {"title": "New title", "revision": guide["revision"], "draft_id": b})[0] == 200
    assert client.call("PATCH", base, {"title": "Stale", "revision": guide["revision"], "draft_id": a})[0] == 409
    backup.import_all(ctx.storage, backup.export_all(ctx.storage), "replace")
    recovered = ctx.cguides.drafts(guide["id"])
    assert [d["id"] for d in recovered] == [a]
    assert recovered[0]["content"]["description"] == "  路线  "
    assert recovered[0]["content"]["steps"][0]["id"] == guide["steps"][0]["id"]
    saved = ctx.cguides.get(guide["id"])
    code, copied = client.call("POST", base + "/drafts/" + a)
    assert code == 200 and copied["id"] != guide["id"]
    assert copied["steps"][0]["id"] != guide["steps"][0]["id"] and copied["cycle"] is None
    assert copied["steps"][1]["text"] == "new draft"
    assert ctx.cguides.get(guide["id"]) == saved
    assert saved["done"] == 1 and not ctx.cguides.drafts(guide["id"])



def test_guide_recovery_rejects_malformed_kinds_and_preserves_draft_limit(client, ctx):
    guide = ctx.cguides.create({"title": "Original", "steps": [{"text": "Brock"}]})
    base = f"/api/cguides/{guide['id']}"
    draft = {"title": "Recovery", "scope": "custom", "revision": guide["revision"],
             "steps": [{"kind": "check", "text": "Brock"}]}
    first = "a" * 32
    assert client.call("PUT", base + "/drafts/" + first, draft)[0] == 200
    before = ctx.cguides.drafts(guide["id"])
    for kind in ([], {}, 1, None):
        invalid_step = {**draft, "steps": [{"kind": kind, "text": "Brock"}]}
        assert client.call("PUT", base + "/drafts/" + first, invalid_step)[0] == 400
        invalid_link = {**draft, "steps": [{"kind": "check", "text": "Brock",
                        "links": [{"kind": kind, "ref": "1"}]}]}
        assert client.call("PUT", base + "/drafts/" + first, invalid_link)[0] == 400
    assert ctx.cguides.drafts(guide["id"]) == before
    for i in range(9):
        assert client.call("PUT", base + "/drafts/" + format(i, "032x"), draft)[0] == 200
    assert len(ctx.cguides.drafts(guide["id"])) == 10
    extra = "b" * 32
    assert client.call("PUT", base + "/drafts/" + extra, draft)[0] == 409
    assert client.call("PUT", base + "/drafts/" + first, {**draft, "title": "Updated"})[0] == 200
    assert len(ctx.cguides.drafts(guide["id"])) == 10
    assert client.call("DELETE", base + "/drafts/" + first)[0] == 200
    assert client.call("PUT", base + "/drafts/" + extra, draft)[0] == 200
    assert ctx.cguides.get(guide["id"]) == guide


def test_guide_recovery_stale_actions_preserve_newer_draft(client, ctx):
    g = ctx.cguides.create({"title": "Original", "steps": [{"text": "Brock"}]})
    base = f"/api/cguides/{g['id']}/drafts"
    path = base + "/" + "a" * 32
    draft = {"title": "First draft", "scope": "custom", "revision": g["revision"],
             "steps": [{"kind": "check", "text": "Brock"}]}
    assert client.call("PUT", path, draft)[0] == 200
    old = client.call("GET", base)[1]["drafts"][0]["token"]
    assert client.call("PUT", path, {**draft, "title": "Newer draft"})[0] == 200
    newer = client.call("GET", base)[1]["drafts"][0]
    assert old != newer["token"]
    for method in ("DELETE", "POST"):
        assert client.call(method, path + "?expected=" + old)[0] == 409
        assert client.call("GET", base)[1]["drafts"] == [newer]
    assert ctx.cguides.get(g["id"]) == g
    code, copied = client.call("POST", path + "?expected=" + newer["token"])
    assert code == 200 and copied["title"] == "Newer draft" and copied["id"] != g["id"]
    assert client.call("GET", base)[1]["drafts"] == []
    assert client.call("DELETE", path + "?expected=" + newer["token"])[0] == 409
    assert ctx.cguides.get(g["id"]) == g


def test_note_link_changes_invalidate_stale_editors_and_preserve_links(client, ctx):
    note = ctx.notes.create({"title": "Plan", "body": "Original"})
    base = f"/api/notes/{note['id']}"
    link = {"kind": "species", "ref": "25", "label": "Pikachu"}
    code, linked = client.call("POST", base + "/links?expected=" + note["revision"], link)
    assert code == 200 and linked["revision"] != note["revision"] and linked["links"] == [link]
    assert client.call("PATCH", base, {"revision": note["revision"], "links": []})[0] == 409
    assert client.call("DELETE", base + "/links/species/25?expected=" + note["revision"])[0] == 409
    assert ctx.notes.get(note["id"]) == linked
    code, duplicate = client.call("POST", base + "/links", link)
    assert code == 200 and duplicate["revision"] == linked["revision"]
    code, unlinked = client.call("DELETE", base + "/links/species/25?expected=" + linked["revision"])
    assert code == 200 and not unlinked["links"] and unlinked["revision"] != linked["revision"]
    assert client.call("POST", base + "/links?expected=" + linked["revision"], link)[0] == 409
    assert ctx.notes.get(note["id"]) == unlinked


def test_note_recovery_stale_actions_and_purge_preserve_draft(client, ctx):
    note = ctx.notes.create({"title": "Plan", "body": "Original"})
    base = f"/api/notes/{note['id']}"
    path = base + "/drafts/" + "a" * 32
    draft = {"title": "Draft", "body": "First"}
    assert client.call("PUT", path, draft)[0] == 200
    old = client.call("GET", base + "/drafts")[1]["drafts"][0]["token"]
    assert client.call("PUT", path, {**draft, "body": "Newer"})[0] == 200
    newer = client.call("GET", base + "/drafts")[1]["drafts"][0]
    for method in ("DELETE", "POST"):
        assert client.call(method, path + "?expected=" + old)[0] == 409
        assert ctx.notes.drafts(note["id"]) == [newer]
    assert client.call("POST", base + "/trash")[0] == 200
    assert client.call("DELETE", base)[0] == 409
    assert ctx.notes.drafts(note["id"]) == [newer]
    code, copy = client.call("POST", path + "?expected=" + newer["token"])
    assert code == 200 and copy["id"] != note["id"] and copy["body"] == "Newer"
    assert client.call("DELETE", base)[0] == 200
    assert ctx.notes.get(copy["id"])["body"] == "Newer"


def test_legacy_empty_revision_is_not_an_absent_guard(client, ctx):
    note = ctx.notes.create({"title": "Legacy note"})
    guide = ctx.cguides.create({"title": "New guide", "steps": [{"text": "Brock"}]})
    assert len(note["revision"]) == len(guide["revision"]) == 32
    ctx.storage.execute("UPDATE lib_notes SET revision='' WHERE id=?", (note["id"],))
    base = f"/api/notes/{note['id']}"
    link = {"kind": "species", "ref": "25", "label": "Pikachu"}
    code, linked = client.call("POST", base + "/links?expected=", link)
    assert code == 200 and linked["revision"] and linked["links"] == [link]
    assert client.call("DELETE", base + "/links/species/25?expected=")[0] == 409
    assert client.call("POST", base + "/links?expected=", link)[0] == 409
    assert ctx.notes.get(note["id"]) == linked
    did = "a" * 32
    draft_path = base + "/drafts/" + did
    assert client.call("PUT", draft_path, {"title": "Draft", "body": "Keep"})[0] == 200
    assert client.call("DELETE", draft_path + "?expected=")[0] == 409
    assert client.call("POST", draft_path + "?expected=")[0] == 409
    assert ctx.notes.drafts(note["id"])[0]["content"]["body"] == "Keep"


def test_portable_notes_zip_copies_pictures_and_links(client, ctx):
    media = ctx.media.add("shot.png", PNG, "picture")
    old = media["id"]
    body = f"Heading\n\n![A picture](/media/{old})\n\n~~~\n![literal](/media/{old})\n~~~\n\n![Sprite](pokemmo-sprite:479/wash/shiny/static)"
    n1 = ctx.notes.create({"title": "first", "body": body})
    n2 = ctx.notes.create({"title": "second", "body": f"![Shared](/media/{old})", "links": [{"kind": "note", "ref": n1["id"]}]})
    before = len(ctx.storage.query("SELECT * FROM media"))
    code, archive = client.call("GET", "/api/notes/zip-export")
    assert code == 200
    code, preview = client.call("POST", "/api/notes/zip-preview", archive)
    assert code == 200 and preview["media_files"] == 1
    assert len(ctx.storage.query("SELECT * FROM media")) == before
    plain = client.call("GET", "/api/notes/export")[1]["json"]
    assert client.call("POST", "/api/notes/archive-preview", plain)[0] == 400
    assert client.call("POST", "/api/notes/archive-import", plain)[0] == 400
    code, result = client.call("POST", "/api/notes/zip-import", archive)
    assert code == 200
    copied = {n["title"]: n for n in result["notes"]}
    assert copied["first"]["id"] != n1["id"] and copied["second"]["id"] != n2["id"]
    new = next(row["id"] for row in ctx.storage.query("SELECT * FROM media") if row["id"] != old)
    assert copied["first"]["body"] == body.replace(f"/media/{old}", f"/media/{new}", 1)
    assert copied["second"]["body"] == f"![Shared](/media/{new})"
    assert copied["second"]["links"][0]["ref"] == copied["first"]["id"]
    assert ctx.media.path(new)[0].read_bytes() == ctx.media.path(old)[0].read_bytes()
    assert ctx.notes.get(n1["id"])["body"] == body


def test_portable_notes_zip_rejects_tampering_and_rolls_back(client, ctx, monkeypatch):
    import io
    media = ctx.media.add("shot.png", PNG)
    ctx.notes.create({"title": "first", "body": f"![Picture](/media/{media['id']})"})
    code, archive = client.call("GET", "/api/notes/zip-export")
    assert code == 200
    original = base64.b64decode(archive["data_b64"])
    before_files = set(ctx.paths.media.iterdir())
    before_rows = ctx.storage.query("SELECT * FROM media")
    before_notes = ctx.notes.list(state="all")["notes"]
    for change in ("alter", "extra", "duplicate", "missing"):
        dst = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(original)) as src, zipfile.ZipFile(dst, "w") as out:
            for name in src.namelist():
                if change == "missing" and name.startswith("media/"):
                    continue
                out.writestr(name, b"wrong" if change == "alter" and name.startswith("media/") else src.read(name))
            if change == "extra":
                out.writestr("../unexpected", b"x")
            if change == "duplicate":
                with pytest.warns(UserWarning):
                    out.writestr("manifest.json", b"{}")
        invalid = {"data_b64": base64.b64encode(dst.getvalue()).decode()}
        assert client.call("POST", "/api/notes/zip-preview", invalid)[0] == 400
        assert client.call("POST", "/api/notes/zip-import", invalid)[0] == 400
    def fail(*args):
        raise sqlite3.OperationalError("simulated note write failure")
    monkeypatch.setattr(ctx.notes, "_create", fail)
    from companion.services import notes_zip
    with pytest.raises(sqlite3.OperationalError):
        notes_zip.import_zip(ctx.notes, ctx.media, archive["data_b64"])
    assert set(ctx.paths.media.iterdir()) == before_files
    assert ctx.storage.query("SELECT * FROM media") == before_rows
    assert ctx.notes.list(state="all")["notes"] == before_notes
    ctx.media.path(media["id"])[0].unlink()
    assert client.call("GET", "/api/notes/zip-export")[0] == 400


def test_notes_zip_image_grammar_matches_local_reader(client, ctx):
    from companion.services import notes_zip
    mid = "123456abcdef"
    line = f"![Caption](/media/{mid})"
    assert notes_zip.image_ids([{"body": "\ufeff\r\n" + line + "\r\n\u00a0"}]) == {mid}
    assert notes_zip.image_ids([{"body": "\x1c\n" + line}]) == set()
    assert notes_zip.image_ids([{"body": "~~~\n\n" + line + "\n\n~~~"}]) == set()
    assert notes_zip.image_ids([{"body": "![escaped \\[label\\]](/media/" + mid + ")"}]) == {mid}
    assert notes_zip.image_ids([{"body": "![" + "😀" * 201 + "](/media/" + mid + ")"}]) == set()
    before = len(ctx.notes.list(state="all")["notes"])
    assert client.call("POST", "/api/notes/import", {"documents": [{"title": "Foreign", "body": line}]})[0] == 400
    assert len(ctx.notes.list(state="all")["notes"]) == before
    assert client.call("POST", "/api/notes/import", {"documents": [{"title": "Literal", "body": "~~~\n\n" + line + "\n\n~~~"}]})[0] == 200



def test_media_delete_preserves_saved_references_and_recovery(client, ctx):
    media = ctx.media.add("shared.png", PNG)
    mid = media["id"]
    path, _ = ctx.media.path(mid)
    original = path.read_bytes()
    note = ctx.notes.create({"title": "Shared", "body": f"![Image](/media/{mid})"})
    ctx.notes.set_state(note["id"], "archive")
    guide = ctx.cguides.create({"title": "Guide", "steps": [{"kind": "text", "media_id": mid}]})
    did = "a" * 32
    ctx.cguides.save_draft(guide["id"], did, {"revision": guide["revision"], "title": "Draft",
                                           "scope": "custom", "steps": [{"kind": "text", "media_id": mid}]})
    endpoint = f"/api/media/{mid}"
    def blocked():
        assert client.call("DELETE", endpoint)[0] in (400, 409)
        assert path.read_bytes() == original
        assert ctx.media.path(mid) is not None
    blocked()
    ctx.notes.set_state(note["id"], "trash")
    blocked()
    ctx.notes.purge(note["id"])
    blocked()
    ctx.cguides.put_steps(guide["id"], [])
    blocked()
    ctx.cguides.discard_draft(guide["id"], did)
    # A note recovery draft can be the sole remaining owner.
    note = ctx.notes.create({"title": "Recovery"})
    ctx.notes.save_draft(note["id"], {"id": did, "content": {"body": f"![Image](/media/{mid})"}})
    blocked()
    ctx.notes.discard_draft(note["id"], did)
    box = ctx.box.save({"species_id": 25, "media_id": mid})
    blocked()
    ctx.box.save({"species_id": 25, "media_id": None}, box["id"])
    assert client.call("PATCH", "/api/settings", {"profile.appearance": {"avatar": None,
        "banner": {"id": mid, "mime": "image/png", "x": 50, "y": 50, "zoom": 100}}})[0] == 200
    blocked()
    assert client.call("PATCH", "/api/settings", {"profile.appearance": {"avatar": None, "banner": None}})[0] == 200
    assert client.call("DELETE", endpoint) == (200, {"deleted": True})
    assert not path.exists()
    assert client.call("DELETE", endpoint) == (200, {"deleted": False})


def test_media_delete_failed_db_transaction_keeps_bytes(ctx):
    media = ctx.media.add("keep.png", PNG)
    mid = media["id"]
    path, _ = ctx.media.path(mid)
    original = path.read_bytes()
    ctx.storage.execute("CREATE TRIGGER reject_media_delete BEFORE DELETE ON media "
                        "BEGIN SELECT RAISE(ABORT, 'test rejection'); END")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.media.delete(mid)
    assert ctx.media.path(mid) is not None and path.read_bytes() == original


def test_guide_rejects_malformed_and_foreign_picture_references_atomically(client, ctx):
    image = ctx.media.add("guide.png", PNG)
    guide = ctx.cguides.create({"title": "Guide", "steps": [{"kind": "text", "media_id": image["id"]}]})
    endpoint = f"/api/cguides/{guide['id']}"
    for patch in ({"scope": ["custom"]}, {"region": ["kanto"]},
                  {"steps": [{"kind": ["text"]}]},
                  {"steps": [{"kind": "text", "media_id": ["invalid"]}]},
                  {"steps": [{"kind": "text", "media_id": "f" * 12}]}):
        assert client.call("PATCH", endpoint, patch)[0] == 400
        assert ctx.cguides.get(guide["id"]) == guide
    # Simulate an incomplete legacy backup and preserve unrelated edits.
    ctx.storage.execute("DELETE FROM media WHERE id=?", (image["id"],))
    step = {**guide["steps"][0], "text": "Updated"}
    assert client.call("PATCH", endpoint, {"steps": [step]})[0] == 200
    assert ctx.cguides.get(guide["id"])["steps"][0]["media_id"] == image["id"]


def test_legacy_guide_draft_with_missing_picture_can_be_recovered(ctx):
    guide = ctx.cguides.create({"title": "Original"})
    did = "b" * 32
    missing = "e" * 12
    ctx.cguides.save_draft(guide["id"], did, {"revision": guide["revision"],
        "title": "Recovered", "scope": "custom",
        "steps": [{"kind": "text", "text": "Preserve my work", "media_id": missing}]})
    copied = ctx.cguides.copy_draft(guide["id"], did)
    assert copied["id"] != guide["id"]
    assert copied["steps"][0]["media_id"] == missing
    assert copied["steps"][0]["text"] == "Preserve my work"
    assert ctx.cguides.drafts(guide["id"]) == []

def test_library_zip_graph_copy_and_rollback(client, ctx, monkeypatch):
    from companion.services import notes_zip, library_guides
    from companion.services.guide_extras import GuideExtras
    mid = ctx.media.add("route.png", PNG)["id"]
    note = ctx.notes.create({"title": "Plan", "folder": "Hunts / Routes", "body": f"![Route](/media/{mid})"})
    guides = ctx.cguides
    g = guides.create({"title": "Route", "folder": "Hunts/Routes", "recurring": True, "steps": [
        {"text": "Go", "media_id": mid, "links": [{"kind": "note", "ref": note["id"]}]}]})
    gid, sid = g["id"], g["steps"][0]["id"]
    ctx.notes.add_link(note["id"], {"kind": "custom_guide", "ref": gid})
    guides.mark(gid, sid, True)
    guides.complete_cycle(gid, "Round one")
    original = guides.mark(gid, sid, True)
    extras = GuideExtras(ctx.storage)
    extras.put("cg:" + gid, {"step_timers": {sid: [{"id": "coffee", "seconds": 90}]}})
    code, archive = client.call("GET", "/api/notes/library-export")
    assert code == 200
    code, preview = client.call("POST", "/api/notes/zip-preview", archive)
    assert code == 200 and preview["guides"][0]["cycles"] == 2 and preview["media_files"] == 1
    assert not preview["notes"][0]["omitted_links"]
    code, result = client.call("POST", "/api/notes/zip-import", archive)
    assert code == 200
    copied = guides.get(result["guide_ids"][0])
    step = copied["steps"][0]
    new_note = result["notes"][0]
    assert copied["folder"] == new_note["folder"] == "Hunts/Routes"
    assert copied["id"] != gid and step["id"] != sid and copied["cycle"]["id"] != original["cycle"]["id"]
    assert [row["done"] for row in copied["history"]] == [1, 1]
    assert copied["history"][1]["note"] == "Round one"
    assert step["media_id"] != mid and step["media_id"] in new_note["body"]
    assert step["links"][0]["ref"] == new_note["id"]
    assert new_note["links"][0]["ref"] == copied["id"]
    assert extras.get("cg:" + copied["id"])["step_timers"][step["id"]][0]["seconds"] == 90
    assert guides.get(gid) == original
    before = backup.export_all(ctx.storage)["tables"]
    files = set(ctx.paths.media.iterdir())
    copy = library_guides.copy_guides

    def fail(*args):
        copy(*args)
        raise sqlite3.OperationalError("interrupted")

    monkeypatch.setattr(library_guides, "copy_guides", fail)
    with pytest.raises(sqlite3.OperationalError):
        notes_zip.import_zip(ctx.notes, ctx.media, archive["data_b64"], include_guides=True)
    assert before == backup.export_all(ctx.storage)["tables"] and files == set(ctx.paths.media.iterdir())


def test_library_zip_guide_only_and_foreign_marks(client, ctx):
    import io
    g = ctx.cguides.create({"title": "Solo", "steps": [{"text": "Walk"}]})
    ctx.cguides.mark(g["id"], g["steps"][0]["id"], True)
    code, archive = client.call("GET", "/api/notes/library-export")
    assert code == 200
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive["data_b64"]))) as src:
        manifest = json.loads(src.read("manifest.json"))
    manifest["guides"][0]["cycles"][0]["marks"][0]["step_id"] = "0" * 12
    dst = io.BytesIO()
    with zipfile.ZipFile(dst, "w") as out:
        out.writestr("manifest.json", json.dumps(manifest))
    bad = {"data_b64": base64.b64encode(dst.getvalue()).decode()}
    for action in ("preview", "import"):
        assert client.call("POST", "/api/notes/zip-" + action, bad)[0] == 400
    assert len(ctx.cguides.list()) == 1
    ctx.cguides.delete(g["id"])
    code, result = client.call("POST", "/api/notes/zip-import", archive)
    assert code == 200 and result["guide_ids"] == [g["id"]]
    restored = ctx.cguides.get(g["id"])
    assert restored["steps"][0]["id"] == g["steps"][0]["id"] and restored["done"] == 1

def test_library_v12_folder_migration_preserves_execution_and_backup(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    con = sqlite3.connect(path)
    for version in range(1, 13):
        for statement in MIGRATIONS[version]:
            con.execute(statement)
    con.execute("INSERT INTO meta VALUES('schema_version','12')")
    con.execute("INSERT INTO lib_notes(id,body,created_at,updated_at,revision) VALUES('n','**Keep**','t','t','rev')")
    con.execute("INSERT INTO note_drafts VALUES('n','d','{}','t')")
    con.execute("INSERT INTO custom_guides(id,title,created_at,updated_at,revision) VALUES('g','Guide','t','t','old')")
    con.execute("INSERT INTO custom_guide_steps(id,guide_id,position,created_at,updated_at) VALUES('s','g',0,'t','t')")
    con.execute("INSERT INTO guide_cycles(id,guide_id,number,started_at) VALUES('c','g',1,'t')")
    con.execute("INSERT INTO guide_cycle_marks VALUES('c','s','t')")
    con.commit()
    con.close()
    db = Storage(path, tmp_path / "backups")
    try:
        assert db.migrated_from == 12
        assert db.query_one("SELECT folder,body,revision FROM lib_notes") == {"folder": "", "body": "**Keep**", "revision": "rev"}
        assert db.query_one("SELECT folder,revision FROM custom_guides") == {"folder": "", "revision": "old"}
        with sqlite3.connect(db.backup_created) as old:
            assert old.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() == ("12",)
            for table in ("note_drafts", "custom_guide_steps", "guide_cycles", "guide_cycle_marks"):
                assert tuple(db.query_one(f"SELECT * FROM {table}").values()) == old.execute(f"SELECT * FROM {table}").fetchone()
    finally:
        db.close()



def test_library_zip_preserves_detached_timer_provenance_without_rebinding(client, ctx):
    import io
    from companion.services.guide_extras import GuideExtras

    guide = ctx.cguides.create({"title": "Route", "steps": [
        {"text": "Removed"}, {"text": "Keep", "links": [
            {"kind": "owned", "ref": "foreign-box", "label": "Local catch"}]}]})
    gid = guide["id"]
    old, keep = [step["id"] for step in guide["steps"]]
    extras = GuideExtras(ctx.storage)
    extras.put("cg:" + gid, {"step_timers": {
        old: [{"id": "removed", "seconds": 90}],
        keep: [{"id": "keep", "seconds": 30}]}})
    ctx.cguides.put_steps(gid, [guide["steps"][1]])
    original = extras.get("cg:" + gid)
    code, archive = client.call("GET", "/api/notes/library-export")
    assert code == 200
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive["data_b64"]))) as src:
        manifest = json.loads(src.read("manifest.json"))
    record = manifest["guides"][0]
    assert record["detached_step_timers"] == {old: original["step_timers"][old]}
    assert record["step_timers"] == {keep: original["step_timers"][keep]}
    code, preview = client.call("POST", "/api/notes/zip-preview", archive)
    assert code == 200
    assert preview["guides"][0]["detached_timer_count"] == 1
    assert preview["guides"][0]["omitted_link_details"] == [
        {"kind": "owned", "ref": "foreign-box", "label": "Local catch",
         "step_id": keep, "step_text": "Keep"}]
    code, result = client.call("POST", "/api/notes/zip-import", archive)
    assert code == 200
    copied = ctx.cguides.get(result["guide_ids"][0])
    new_step = copied["steps"][0]
    assert new_step["links"] == []
    assert extras.get("cg:" + copied["id"])["step_timers"] == {
        new_step["id"]: original["step_timers"][keep]}
    assert extras.get("cg:" + gid) == original

    # A crafted archive must not designate a live step as detached.
    record["detached_step_timers"] = {keep: record["detached_step_timers"][old]}
    dst = io.BytesIO()
    with zipfile.ZipFile(dst, "w") as out:
        out.writestr("manifest.json", json.dumps(manifest))
    bad = {"data_b64": base64.b64encode(dst.getvalue()).decode()}
    for action in ("preview", "import"):
        assert client.call("POST", "/api/notes/zip-" + action, bad)[0] == 400
    assert len(ctx.cguides.list()) == 2



def test_picture_integrity_is_read_only_and_distinguishes_files(client, ctx):
    valid, missing, altered = [ctx.media.add(name + ".png", PNG)["id"]
                               for name in ("valid", "missing", "altered")]
    (ctx.paths.media / (missing + ".png")).unlink()
    (ctx.paths.media / (altered + ".png")).write_bytes(b"changed")
    orphan = ctx.paths.media / "123456abcdef.png"
    staged = ctx.paths.media / "abcdef123456.png.part"
    orphan.write_bytes(base64.b64decode(PNG))
    staged.write_bytes(b"unfinished")
    before = {p.name: p.read_bytes() for p in ctx.paths.media.iterdir()}
    before_rows = ctx.storage.query("SELECT * FROM media")
    code, report = client.call("GET", "/api/media/integrity")
    assert code == 200
    assert report["registered"] == len(before_rows)
    assert report["examples"]["missing"] == [missing + ".png"]
    assert report["examples"]["altered"] == [altered + ".png"]
    assert report["examples"]["unregistered"] == [orphan.name]
    assert report["examples"]["staged"] == [staged.name]
    assert all(report[k] == 1 for k in ("missing", "altered", "unregistered", "staged"))
    assert {p.name: p.read_bytes() for p in ctx.paths.media.iterdir()} == before
    assert ctx.storage.query("SELECT * FROM media") == before_rows
    assert ctx.media.path(valid) is not None


def test_pending_restore_blocks_picture_mutation_but_not_inventory(client, ctx):
    mid = ctx.media.add("keep.png", PNG)["id"]
    before = ctx.storage.query("SELECT * FROM media")
    files = {p.name: p.read_bytes() for p in ctx.paths.media.iterdir()}
    ctx.storage.execute("INSERT INTO meta(key,value) VALUES('pending_archive_restore','{}')")
    try:
        assert client.call("POST", "/api/media", {"filename": "new.png", "data_b64": PNG})[0] in (400, 409)
        assert client.call("DELETE", "/api/media/" + mid)[0] in (400, 409)
        assert client.call("GET", "/api/media/integrity")[0] == 200
        assert ctx.storage.query("SELECT * FROM media") == before
        assert {p.name: p.read_bytes() for p in ctx.paths.media.iterdir()} == files
    finally:
        ctx.storage.execute("DELETE FROM meta WHERE key='pending_archive_restore'")
    assert ctx.media.delete(mid)


def test_signature_only_upload_rejected_without_writing(client, ctx):
    raw = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    before_files = set(ctx.paths.media.iterdir())
    before_rows = ctx.storage.query("SELECT * FROM media")
    code, _ = client.call("POST", "/api/media", {"filename": "invalid.png", "data_b64": base64.b64encode(raw).decode()})
    assert code == 400
    assert set(ctx.paths.media.iterdir()) == before_files
    assert ctx.storage.query("SELECT * FROM media") == before_rows


def test_notes_zip_rejects_malformed_image_even_with_matching_hash(client, ctx):
    import hashlib
    import io
    import json
    import zipfile
    media = ctx.media.add("shot.png", PNG)
    ctx.notes.create({"title": "first", "body": f"![Picture](/media/{media['id']})"})
    code, archive = client.call("GET", "/api/notes/zip-export")
    assert code == 200
    before_files = set(ctx.paths.media.iterdir())
    before_rows = ctx.storage.query("SELECT * FROM media")
    before_notes = ctx.notes.list(state="all")["notes"]
    bad = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    dst = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive["data_b64"]))) as src, zipfile.ZipFile(dst, "w") as out:
        manifest = json.loads(src.read("manifest.json"))
        row = manifest["media"][0]
        row.update(bytes=len(bad), sha256=hashlib.sha256(bad).hexdigest())
        out.writestr("manifest.json", json.dumps(manifest))
        out.writestr(f"media/{row['id']}.png", bad)
    invalid = {"data_b64": base64.b64encode(dst.getvalue()).decode()}
    for route in ("zip-preview", "zip-import"):
        assert client.call("POST", f"/api/notes/{route}", invalid)[0] == 400
    assert set(ctx.paths.media.iterdir()) == before_files
    assert ctx.storage.query("SELECT * FROM media") == before_rows
    assert ctx.notes.list(state="all")["notes"] == before_notes



def test_portable_zip_export_and_import_share_picture_budget(client, ctx, monkeypatch):
    from companion.services import notes_zip
    first = ctx.media.add("red.png", PNG)
    second = ctx.media.add("blue.png", PNG)
    ctx.notes.create({"title": "first", "body": f"![Picture](/media/{first['id']})"})
    ctx.notes.create({"title": "second", "body": f"![Picture](/media/{second['id']})"})
    before_files = set(ctx.paths.media.iterdir())
    before_notes = ctx.notes.list(state="all")["notes"]
    before_rows = ctx.storage.query("SELECT * FROM media")
    # Each fixture is 2x2. Both fit exactly at eight decoded pixels.
    monkeypatch.setattr(notes_zip, "MAX_ARCHIVE_DECODE_PIXELS", 8)
    code, archive = client.call("GET", "/api/notes/zip-export")
    assert code == 200
    assert client.call("POST", "/api/notes/zip-preview", archive)[0] == 200
    monkeypatch.setattr(notes_zip, "MAX_ARCHIVE_DECODE_PIXELS", 7)
    assert client.call("GET", "/api/notes/zip-export")[0] == 400
    assert client.call("POST", "/api/notes/zip-preview", archive)[0] == 400
    assert client.call("POST", "/api/notes/zip-import", archive)[0] == 400
    assert set(ctx.paths.media.iterdir()) == before_files
    assert ctx.storage.query("SELECT * FROM media") == before_rows
    assert ctx.notes.list(state="all")["notes"] == before_notes


def test_library_skip_conflicts_rechecks_links_and_copies_only_needed_media(client, ctx):
    pic = ctx.media.add("existing.png", PNG)
    original = ctx.notes.create({"title": "Original", "body": f"![Photo](/media/{pic['id']})"})
    linked = ctx.notes.create({"title": "Linked", "links": [{"kind": "note", "ref": original["id"]}]})
    other = ctx.notes.create({"title": "Independent"})
    archive = client.call("GET", "/api/notes/library-export")[1]
    stale = client.call("POST", "/api/notes/zip-preview", archive)[1]["skip_plan"]
    with ctx.storage.tx() as c:
        for doc in (linked, other):
            c.execute("DELETE FROM note_links WHERE note_id=?", (doc["id"],))
            c.execute("DELETE FROM lib_notes WHERE id=?", (doc["id"],))
    assert client.call("POST", "/api/notes/zip-import", {**archive, "skip_plan": stale})[0] == 400
    plan = client.call("POST", "/api/notes/zip-preview", archive)[1]["skip_plan"]
    assert plan == {"note:" + original["id"]: "existing", "note:" + linked["id"]: "dependent"}
    code, copied = client.call("POST", "/api/notes/zip-import", {**archive, "skip_plan": plan})
    assert code == 200 and [n["title"] for n in copied["notes"]] == ["Independent"]
    assert ctx.notes.get(original["id"]) == original
    assert len(ctx.storage.query("SELECT id FROM media")) == 1


def test_html_preview_and_nested_folder_import_are_local_and_atomic(client, ctx):
    text = ('<head><title>Hidden</title></head><h2>Route</h2><script>hidden()</script>'
            '<p>Fish &amp; chips<img src="https://invalid.example/a" alt="Pond"></p>'
            '<iframe>foreign</iframe><ul><li>Walk</li></ul>')
    before = ctx.notes.list()
    code, preview = client.call("POST", "/api/notes/html-preview", {"text": text})
    assert code == 200 and preview["images"] == 1
    assert preview["body"].splitlines()[0] == "## Route"
    assert "Fish & chipsPond" in preview["body"] and "- Walk" in preview["body"]
    assert not any(s in preview["body"] for s in ("hidden", "foreign", "https:", "Hidden"))
    doc = {"title": "Trip", "body": preview["body"], "folder": "Routes/Kanto"}
    assert client.call("POST", "/api/notes/import", {"documents": [doc, {**doc, "folder": "x"*201}]})[0] == 400
    assert ctx.notes.list() == before
    assert client.call("POST", "/api/notes/import", {"documents": [doc]})[0] == 200
    assert ctx.notes.list(q="Kanto fish")["notes"][0]["folder"] == "Routes/Kanto"


def test_html_preview_rejects_empty_oversized_and_invalid_input(client, ctx):
    before = ctx.notes.list()
    for source in (None, {}, "", "<script>secret</script>", "x"*200001, "a\0b"):
        assert client.call("POST", "/api/notes/html-preview", {"text": source})[0] == 400
    assert ctx.notes.list() == before


def test_plain_note_import_blocks_pending_profile_restore(client, ctx):
    before = ctx.notes.list()
    with ctx.storage.tx() as c:
        c.execute("INSERT INTO meta(key,value) VALUES(?,?)", ("pending_archive_restore", "{}"))
    try:
        assert client.call("POST", "/api/notes/import", {"documents": [
            {"title": "Trip", "body": "Walk", "folder": "Routes/Kanto"}]})[0] == 400
        assert ctx.notes.list() == before
    finally:
        with ctx.storage.tx() as c:
            c.execute("DELETE FROM meta WHERE key=?", ("pending_archive_restore",))


def test_note_search_matches_casefold_and_link_reference(ctx):
    note = ctx.notes.create({"title": "Straße", "links": [
        {"kind": "species", "ref": "130", "label": "Gyarados"}]})
    assert note["id"] in [n["id"] for n in ctx.notes.list(q="STRASSE 130")["notes"]]


def test_showcase_provider_references_are_account_scoped_and_recoverable(client, ctx, monkeypatch):
    from companion.services import shinyboard as sb, backup
    from tests.test_shinyboard import provider
    monkeypatch.setattr(sb, "request_json", provider)
    ctx.shinyboard.connect("test-key-not-real")
    try:
        _, local = client.call("POST", "/api/box", {"species_id":25,"nickname":"Local"})
        keys = [local["id"], "sb:8:1", "sb:8:2", "sb:999:1"]
        code, sc = client.call("POST", "/api/showcases", {"name":"Combined","entries":keys})
        assert code == 200 and sc["entries"] == keys
        assert [x["id"] for x in sc["items"]] == keys[:3]
        assert all(x["species_id"] == 25 and x["shiny"] and x["encounter_count"] is None for x in sc["items"][1:])
        assert len(ctx.box.list()) == 1
        data = backup.export_all(ctx.storage)
        backup.import_all(ctx.storage, data, "replace")
        assert ctx.showcases.get(sc["id"])["entries"] == keys
        ctx.shinyboard.disconnect()
        assert [x["id"] for x in ctx.showcases.get(sc["id"])["items"]] == keys[:1]
        ctx.shinyboard.connect("test-key-not-real")
        assert [x["id"] for x in ctx.showcases.get(sc["id"])["items"]] == keys[:3]
    finally:
        ctx.shinyboard.disconnect()


def test_item_partial_edits_from_two_windows_preserve_both_fields(ctx, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    item_id = 1138  # bundled Leppa Berry
    ctx.items.set_user(item_id, False, 37)
    original_user = ctx.items._user
    stale_reads = Barrier(2, timeout=5)

    def synchronized_old_read():
        rows = original_user()
        stale_reads.wait()
        return rows

    # Force the old read-before-write implementation to share the same stale
    # snapshot. The corrected transaction no longer uses this catalog read.
    with monkeypatch.context() as patch:
        patch.setattr(ctx.items, '_user', synchronized_old_read)
        start = Barrier(2, timeout=5)

        def write(**kwargs):
            start.wait()
            return ctx.items.set_user(item_id, **kwargs)

        with ThreadPoolExecutor(max_workers=2) as pool:
            favourite = pool.submit(write, favourite=True)
            quantity = pool.submit(write, qty=88)
            favourite.result(timeout=10)
            quantity.result(timeout=10)
    assert ctx.items.detail(item_id, ctx.dex)['fav'] is True
    assert ctx.items.detail(item_id, ctx.dex)['qty'] == 88
    # Explicitly clearing quantity must still work without touching favourite.
    assert ctx.items.set_user(item_id, qty=None) == {'id': item_id, 'fav': True, 'qty': None}
