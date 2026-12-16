"""December 16 reference, importer, profile and provider compatibility gates."""
import copy
import gzip
import io
import json
import zipfile

import pytest

from companion.config import BUNDLED_DATA_DIR, make_paths
from companion.services import importer
from companion.services.dex import load_bundled_items, load_bundled_reference
from companion.services.item_identity_compat import inherit_item_metadata, stabilize_defog
from companion.services.items import build_catalog
from companion.services.market_mapping import (HubIdentityMap, approved_ids, identities,
                                              reviewed_identity_digest, REVIEWED_IDENTITY_SHA256)


def _group(raw=(8424,), name="HM - Defog", key=8424):
    return {"id": key, "name": name, "records": [
        {"id": i, "icon_id": 8424 if i == 8424 else 5367, "has_icon": False} for i in raw],
        "names": {}, "descs": {}}


def _cat(group):
    return {"groups": [group], "langs": [], "stats": {"records": len(group["records"])}}


def test_defog_group_is_stable_without_guessing_external_identity():
    raw = [{"id": 1908, "name": "HM - Defog", "desc": "test", "icon_id": 5367, "region_id": 10},
           {"id": 8424, "name": "HM - Defog", "desc": "test", "icon_id": 8424, "region_id": 3}]
    catalog = build_catalog(raw, {}, {"8424.png", "5367.png"}, {})
    g, = catalog["groups"]
    assert g["id"] == 8424 and g["icon"] == "8424.png" and [r["id"] for r in g["records"]] == [8424, 1908]
    assert g["move_name"] == "Defog"
    assert not {1908, 8424}.intersection(approved_ids())
    raw[0]["desc"] = "different"
    assert len(build_catalog(raw, {}, set(), {})["groups"]) == 2


@pytest.mark.parametrize("ids,name,key", [((1908,), "HM - Defog", 1908),
    ((1908, 8424), "Defog Ocarina", 1908), ((1908, 8424, 9999), "HM - Defog", 1908),
    ((1908, 8424, 8424), "HM - Defog", 1908)])
def test_unreviewed_groups_are_not_renumbered(ids, name, key):
    assert stabilize_defog(_group(ids, name, key))["id"] == key


def test_private_translations_and_art_remain_identity_scoped(tmp_path):
    old = _group()
    old.update(names={"es": "old-es", "zh": "old-zh"}, desc="local", descs={"es": "local-es"})
    (tmp_path / "8424.png").touch()
    (tmp_path / "5367.png").touch()
    new = _group((8424, 1908))
    new.update(names={"es": "fresh-es"}, held_by=[25])
    result = inherit_item_metadata(_cat(new), _cat(old), private_assets=tmp_path)
    assert new["names"] == {"es": "fresh-es", "zh": "old-zh"}
    assert new["descs"] == {"es": "local-es"} and new["icon"] == "8424.png"
    assert [r["has_icon"] for r in new["records"]] == [True, False]
    assert new["held_by"] == [25] and result["stats"]["with_icon"] == 1
    bad = _group((8424, 9999))
    inherit_item_metadata(_cat(bad), _cat(old), private_assets=tmp_path)
    assert not bad["names"] and not bad.get("icon")
    ambiguous = _group((8424, 1908))
    inherit_item_metadata(_cat(ambiguous), {"groups": [old, copy.deepcopy(old)]})
    assert not ambiguous["names"]


def _zip(entries):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, value in entries.items():
            z.writestr(name, value)
    return b.getvalue()


def _mini_pokedex():
    mons = [{"id": 25, "name": "Pikachu", "types": ["Electric"],
             "forms": [{"id": 25, "form_id": 0, "sprite_id": 25, "name": "Pikachu",
                        "is_costume": False, "is_released": True}]}]
    items = [{"id": 8424, "name": "HM - Defog", "desc": "test", "icon_id": 8424},
             {"id": 1908, "name": "HM - Defog", "desc": "test", "icon_id": 5367}]
    return _zip({"info/monsters.json": json.dumps(mons), "info/skills.json": "[]",
                 "info/items.json": json.dumps(items)})


@pytest.mark.parametrize("filename", ["Fresh-DUmp-Dec16th(2).zip", "my private export.zip"])
def test_real_import_path_accepts_selected_combined_archive(tmp_path, filename):
    p = tmp_path / filename
    p.write_bytes(_zip({"dump/PokedexData.zip": _mini_pokedex()}))
    paths = make_paths(tmp_path / "isolated")
    result = importer.import_dumps(paths, folder=str(p))
    assert result["counts"]["species"] == 1 and result["counts"]["item_groups"] == 1
    assert result["sources"]["pokedex"]["sha256"]
    c = json.loads((paths.dex_dir / "items.json").read_text())
    assert c["groups"][0]["id"] == 8424
    sp = json.loads((paths.dex_dir / "species.json").read_text())["25"]
    assert sp["forms"][0]["sprite_id"] == 25 and sp["forms"][0]["record_id"] == 25
    assert importer.sync_existing_import(paths)["state"] == "current"


def test_archive_aliases_and_ambiguity(tmp_path):
    for name in ("PokeDex-Data.zip", "Pokemon-Icons.zip", "Item-Icons.zip", "Battle-Sprites.zip"):
        (tmp_path / name).touch()
    found = importer.detect_sources(tmp_path)
    assert set(found["dumps"]) == {"pokedex", "icons", "items", "battle"}
    (tmp_path / "PokemonIcons.zip").touch()
    with pytest.raises(importer.ImportError_, match="Multiple"):
        importer.detect_sources(tmp_path)


def test_combined_rejects_bad_path_and_duplicate_nested(tmp_path):
    p = tmp_path / "selected.zip"
    p.write_bytes(_zip({"../PokedexData.zip": _mini_pokedex()}))
    with pytest.raises(importer.ImportError_, match="Unsafe"):
        importer.import_dumps(make_paths(tmp_path / "data"), folder=str(p))
    p.write_bytes(_zip({"a/PokedexData.zip": _mini_pokedex(), "b/PokeDex-Data.zip": _mini_pokedex()}))
    with pytest.raises(importer.ImportError_, match="Multiple"):
        importer.import_dumps(make_paths(tmp_path / "data"), folder=str(p))


def test_bundled_reference_and_market_digest():
    ref = load_bundled_reference()
    c = load_bundled_items()
    assert ref["manifest"]["dump_date"] == "2026-12-16"
    assert len(ref["species"]) == 649 and ref["extras"]["items_count"] == 3007
    assert len(ref["extras"]["skills"]) == 559
    assert sum(len(s["locations"]) for s in ref["species"].values()) == 33405
    forms = [f for s in ref["species"].values() for f in s["forms"]]
    assert len(forms) == len({f["sprite_id"] for f in forms}) == 739
    assert [f["sprite_id"] for f in ref["species"][386]["forms"][1:3]] == [682, 683]
    assert all("desc" not in r for r in ref["extras"]["breeding_items"].values())
    assert len(c["groups"]) == 2090 and sum(bool(g.get("names")) for g in c["groups"]) == 1086
    m = HubIdentityMap()
    mapped = m.resolve(c)
    assert len(mapped) == 1789 and m.error is None and 8424 not in mapped and 1908 not in mapped
    assert reviewed_identity_digest(identities(c, approved_ids())) == REVIEWED_IDENTITY_SHA256
    assert REVIEWED_IDENTITY_SHA256 == "38da646483cccc05f0a996c8ebfc3ff15a5b524328bde300b26bb3c6bac6056f"
    pidgey = [l for l in ref["species"][16]["locations"] if l["region"] == "kanto"
              and l["location_id"] == 4867 and l["season"] == "Spring" and l["method"] == "Sweet Scent"
              and l["horde3"] and l["min"] == 2 and l["max"] == 3]
    assert any(l["morning"]["label"] == "30%" for l in pidgey)


def test_older_local_item_profile_keeps_defog_state_and_hub_links(ctx):
    c = copy.deepcopy(load_bundled_items())
    g = next(g for g in c["groups"] if g["id"] == 8424)
    g["records"] = [r for r in g["records"] if r["id"] == 8424]
    g["names"]["es"] = "old-private-label"
    c["dump_date"] = "2026-11-16"
    ctx.paths.dex_dir.mkdir(parents=True, exist_ok=True)
    (ctx.paths.dex_dir / "items.json").write_text(json.dumps(c), encoding="utf-8")
    (ctx.paths.dex_dir / "manifest.json").write_text(json.dumps({"dump_date": "2026-11-16"}))
    icon = ctx.paths.assets_dir / "items" / "8424.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.touch()
    from companion.services.market_personal import mutate, read_records
    for item_id in (8424, 1138):
        mutate(ctx.storage, c, {"action": "watch", "item_id": item_id})
        mutate(ctx.storage, c, {"action": "save", "item_id": item_id, "quantity": 2, "unit_cost": 500})
    before = read_records(ctx.storage, c)
    ctx.items.set_user(8424, favourite=True, qty=7)
    ctx.items.reload()
    assert read_records(ctx.storage, ctx.items.catalog) == before
    assert ctx.items.by_id[1908] is ctx.items.by_id[8424]
    row = next(r for r in ctx.items.listing("es")["items"] if r["id"] == 8424)
    assert row["fav"] and row["qty"] == 7 and row["label"] == "old-private-label"
    assert row["icon"] == "/assets/private/items/8424.png"
    assert ctx.items.set_user(1908, qty=9)["id"] == 8424
    assert len(HubIdentityMap().resolve(ctx.items.catalog)) == 1789


def test_all_verified_front_slots_are_explicit_and_no_art_is_bundled():
    ar = json.loads((BUNDLED_DATA_DIR / "form_art.json").read_text())
    ref = load_bundled_reference()
    checked = [(key, e["client"]) for key, e in ar["forms"].items() if e["client"].get("front_checked") == "2026-12-16"]
    assert len(checked) == 76
    for key, row in checked:
        sid = int(key.split(":")[0])
        assert any(f["form_id"] == row["form_id"] and f["sprite_id"] == row["front_slot"]
                   for f in ref["species"][sid]["forms"])
        assert len(row["front_sha1"]) == len(row["front_shiny_sha1"]) == 12


def test_previous_provider_history_survives_reference_refresh(tmp_path):
    from companion.events import EventBus
    from companion.services.market import HubMarket
    from companion.services.market_mapping import ID_SHA256, SOURCE_REVISION
    now = 1797012000
    catalog = load_bundled_items()
    old = copy.deepcopy(catalog)
    g = next(g for g in old["groups"] if g["id"] == 8424)
    g["records"] = [r for r in g["records"] if r["id"] == 8424]
    first = HubMarket(tmp_path, EventBus(), True, clock=lambda: now)
    try:
        first.history.entries[5154] = {"fetched_at": now - 60,
            "price": [[now - 3600, 100]], "quantity": [[now - 3600, 5]], "listings": []}
        first.history._persist()
        payload = json.loads(first.history.path.read_text())
        assert payload["mapping"] == ID_SHA256 == "548e6f68787bf4cb8b105412bb9cb64e2eed1b38fb7a5583af9a9cec341054be"
        assert payload["source_revision"] == SOURCE_REVISION == "a4020e9c82e625fe2ef5a315df5524b45e089c62"
        assert first.history.read(old, 1138)["price"] == [[now - 3600, 100]]
    finally:
        first.stop()
    second = HubMarket(tmp_path, EventBus(), True, clock=lambda: now)
    try:
        assert second.history.read(catalog, 1138)["price"] == [[now - 3600, 100]]
        assert second.history.read(catalog, 8424)["state"] == "unmapped"
    finally:
        second.stop()


def test_reference_package_reload_preserves_reviewed_mapping(ctx):
    from companion.services.refdata import build_package
    pkg, entry = build_package(BUNDLED_DATA_DIR / "reference", revision=22)
    ctx.refdata.install(entry, package=pkg)
    ctx.reload_reference()
    assert ctx.dex.manifest["dataset_revision"] == 22
    assert len(HubIdentityMap().resolve(ctx.items.catalog)) == 1789
    assert ctx.items.by_id[1908] is ctx.items.by_id[8424]


# Exact factual acceptance checks from the private December export; no raw client prose.
DEC16_ROWS = [
    [10,"kanto",1,"Autumn",3,5,"50%","50%","20%"],
    [10,"kanto",1,"Summer",3,5,"25%","50%","25%"],
    [13,"kanto",1,"Autumn",3,5,"50%","50%","20%"],
    [13,"kanto",1,"Summer",3,5,"25%","50%","25%"],
    [16,"kanto",4867,"Spring",2,3,"30%","50%","--"],
    [19,"kanto",4867,"Spring",2,3,"30%","50%","100%"],
    [19,"kanto",10499,"Winter",2,4,"50%","50%","60%"],
    [19,"unova",152,"Summer",6,7,"40%","40%","60%"],
    [41,"sinnoh",254,"Spring",3,4,"50%","50%","40%"],
    [41,"sinnoh",258,"Autumn",4,5,"50%","50%","40%"],
    [41,"sinnoh",345,"Spring",2,3,"--","--","80%"],
    [54,"sinnoh",254,"Spring",3,4,"50%","50%","60%"],
    [54,"sinnoh",254,"Winter",3,4,"50%","50%","60%"],
    [54,"sinnoh",258,"Autumn",4,5,"50%","50%","60%"],
    [74,"sinnoh",254,"Winter",3,4,"50%","50%","40%"],
    [77,"kanto",10499,"Summer",2,4,"50%","50%","60%"],
    [84,"kanto",10499,"Summer",2,4,"50%","50%","40%"],
    [84,"kanto",10499,"Winter",2,4,"50%","50%","40%"],
    [161,"kanto",4867,"Spring",2,3,"40%","--","--"],
    [163,"kanto",1,"Autumn",3,5,"--","--","60%"],
    [165,"kanto",1,"Summer",3,5,"50%","--","--"],
    [167,"kanto",1,"Summer",3,5,"--","--","50%"],
    [261,"hoenn",2890,"Autumn",4,5,"50%","50%","60%"],
    [261,"hoenn",4402,"Autumn",2,2,"50%","50%","60%"],
    [263,"hoenn",4914,"Winter",2,4,"50%","50%","60%"],
    [265,"hoenn",2890,"Autumn",4,5,"50%","50%","40%"],
    [265,"hoenn",4402,"Autumn",2,2,"50%","50%","40%"],
    [265,"hoenn",4402,"Summer",2,2,"60%","60%","40%"],
    [265,"sinnoh",345,"Autumn",2,3,"50%","50%","20%"],
    [265,"sinnoh",345,"Spring",2,3,"100%","100%","20%"],
    [265,"sinnoh",345,"Summer",2,3,"40%","50%","40%"],
    [270,"hoenn",4402,"Spring",2,2,"40%","40%","60%"],
    [270,"hoenn",4402,"Summer",2,2,"40%","40%","60%"],
    [273,"hoenn",4402,"Spring",2,2,"40%","40%","40%"],
    [280,"hoenn",4402,"Spring",2,2,"20%","20%","--"],
    [363,"hoenn",4914,"Winter",2,4,"50%","50%","40%"],
    [396,"sinnoh",311,"Summer",2,2,"40%","50%","--"],
    [396,"sinnoh",342,"Summer",2,2,"40%","50%","--"],
    [399,"sinnoh",311,"Summer",2,2,"40%","50%","50%"],
    [399,"sinnoh",342,"Summer",2,2,"40%","50%","50%"],
    [399,"sinnoh",345,"Autumn",2,3,"50%","50%","80%"],
    [401,"sinnoh",311,"Summer",2,2,"20%","--","50%"],
    [401,"sinnoh",342,"Summer",2,2,"20%","--","50%"],
    [401,"sinnoh",343,"Autumn",2,2,"20%","--","50%"],
    [401,"sinnoh",345,"Summer",2,3,"20%","--","60%"],
    [403,"sinnoh",343,"Autumn",2,2,"80%","100%","50%"],
    [406,"sinnoh",345,"Summer",2,3,"40%","50%","--"],
    [517,"unova",152,"Summer",6,7,"60%","60%","40%"],
]


def test_all_48_corrected_sweet_scent_rows():
    ref = load_bundled_reference()["species"]
    assert len(DEC16_ROWS) == 48 and len({r[0] for r in DEC16_ROWS}) == 26
    for sid, region, loc, season, lo, hi, morning, day, night in DEC16_ROWS:
        matches = [r for r in ref[sid]["locations"] if r["region"] == region
                   and r["location_id"] == loc and r["season"] == season and r["min"] == lo
                   and r["max"] == hi and r["method"] == "Sweet Scent" and r["horde3"]
                   and not r["horde5"] and r["flags"] == 2560
                   and [r[k].get("raw", r[k]["label"]) for k in ("morning", "day", "night")] == [morning, day, night]]
        assert len(matches) == 1, (sid, region, loc, season)
