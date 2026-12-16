"""UI flows for the accuracy + foundations pass: species/forms catalog, Item Library, Notes,
Websites & links, keyboard shortcuts, text-size popover, removed Damage calculator."""
import re

import pytest

from tests.ui.test_ui_flows import DUMPS, app, browser, data_dir, go, page  # noqa: F401  (fixtures)

pytestmark = pytest.mark.ui


def test_pokedex_shows_one_card_per_species_with_forms_inside_details(app, page):
    go(page, app, "#/pokedex")
    page.wait_for_selector(".dex-card")
    info = page.locator(".dex-info").inner_text()
    assert "649 of 649 Pokémon shown" in info
    about = page.locator(".dex-info .src-info").get_attribute("title")      # explanation moved into the ⓘ (badge cleanup)
    assert "82 alternate forms inside each Pokémon’s summary" in about and "not the in-game Pokédex total" in about
    assert page.locator(".dex-grid .gen-head").count() == 5
    assert page.locator(".dex-grid .dex-card").count() == 649
    assert page.locator('.dex-card[data-entry="479"]').count() == 1
    assert page.locator('.dex-card[data-entry="479:wash"]').count() == 0
    assert "unavailable" not in page.locator('.dex-card[data-entry="640"]').get_attribute("aria-label").lower()


def test_form_search_finds_parent_species_only(app, page):
    go(page, app, "#/pokedex")
    for q, sid in (("wash", "479"), ("chill drive", "649"), ("attack forme", "386"), ("black kyurem", "646"), ("sunny", "351")):
        page.fill("#dex-search", q)
        page.wait_for_timeout(350)
        entries = page.locator(".dex-grid .dex-card").evaluate_all("els => els.map(e => e.dataset.entry)")
        assert entries == [sid], (q, entries)
    page.fill("#dex-search", "")


def _summary_box(page):
    return page.locator(".dex-summary").bounding_box()


@pytest.mark.parametrize("size", [(900, 640), (1280, 820), (1920, 1080)])
def test_summary_is_large_in_app_popup_over_the_grid(app, browser, size):  # noqa: F811
    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]})
    page = ctx.new_page()
    go(page, app, "#/pokedex")
    page.wait_for_selector('.dex-card[data-entry="479"]')
    page.locator('.dex-card[data-entry="479"]').click()
    page.wait_for_selector(".dex-summary .detail-head h2")
    assert page.locator(".dex-layout.split").count() == 0 and page.locator(".dex-detail").count() == 0  # no right sidebar
    assert page.locator(".dex-grid .dex-card").count() == 649  # grid still mounted behind it
    assert page.locator(".dex-summary").get_attribute("role") == "dialog"
    box, main = _summary_box(page), page.locator("#main").bounding_box()
    assert box["width"] >= min(main["width"] * 0.85, 1100) and box["height"] >= main["height"] * 0.8, (box, main)
    assert len(page.context.pages) == 1  # not a separate window
    ctx.close()


def test_summary_close_restores_scroll_and_filters(app, page):
    go(page, app, "#/pokedex")
    page.get_by_role("radio", name="IV", exact=True).click()
    page.wait_for_timeout(400)
    try:
        page.locator(".dex-scroll").evaluate("e => e.scrollTop = 900")
        page.wait_for_timeout(200)
        # pick a card that is already on screen, so nothing needs scrolling before the click
        sid = page.evaluate("""() => { const r = document.querySelector('.dex-scroll').getBoundingClientRect();
            const c = [...document.querySelectorAll('.dex-grid .dex-card')].find((e) => { const b = e.getBoundingClientRect();
              return b.top > r.top + 40 && b.bottom < r.bottom - 40; });
            return c.dataset.entry; }""")
        before = page.locator(".dex-scroll").evaluate("e => e.scrollTop")
        assert before > 500
        page.locator(f'.dex-card[data-entry="{sid}"]').click()
        page.wait_for_selector(".dex-summary .detail-head h2")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert page.locator(".dex-summary-back").count() == 0 and page.url.endswith("#/pokedex")
        assert page.locator(".dex-scroll").evaluate("e => e.scrollTop") == before
        assert "107 of 649" in page.locator(".dex-info").inner_text()  # Gen IV filter kept
        page.locator(f'.dex-card[data-entry="{sid}"]').click()
        page.wait_for_selector(".dex-summary")
        page.locator(".dex-summary .detail-head").get_by_role("button", name="Close details").click()
        page.wait_for_timeout(300)
        assert page.locator(".dex-summary-back").count() == 0
        assert page.locator(".dex-scroll").evaluate("e => e.scrollTop") == before
    finally:
        page.get_by_role("radio", name="All", exact=True).click()
        page.wait_for_timeout(1200)  # filters are saved after a short debounce


@pytest.mark.skipif(not DUMPS, reason="needs POKEMMO_DUMPS_DIR (tabs and form data come from your installed dump)")
@pytest.mark.parametrize("sid,form,name,types", [(479, "Wash Rotom", "Wash Rotom", "water"), (386, "Speed Forme", "Deoxys (Speed Forme)", "psychic"),
                                                  (649, "Chill Drive", "Genesect (Chill Drive)", "bug"), (646, "Black Kyurem", "Black Kyurem", "ice")])
def test_forms_selected_inside_summary(app, page, sid, form, name, types):
    run = app.ctx.guides.create_run(f"F{sid}")
    app.ctx.settings.update({"pokedex.progress_run": run["id"]})
    go(page, app, "#/pokedex")
    page.locator(f'.dex-card[data-entry="{sid}"]').click()
    page.wait_for_selector(".dex-summary .form-strip")
    base_stats = page.locator(".dex-summary").inner_text()
    page.locator(".dex-summary .form-strip button", has_text=form).click()
    page.wait_for_timeout(500)
    assert page.locator(".dex-summary .detail-head h2").inner_text() == name
    assert types in page.locator(".dex-summary .detail-head").inner_text().lower()
    assert page.locator(".dex-grid .dex-card").count() == 649  # still one tile per species, popup still over the grid
    page.locator(".dex-summary .detail-tabs").get_by_role("tab", name="Base Stats").click()
    page.wait_for_timeout(300)
    assert page.locator(".dex-summary").inner_text() != base_stats
    # selecting a form never registers anything
    assert app.ctx.storage.query("SELECT * FROM dex_progress WHERE run_id=?", (run["id"],)) == []
    page.keyboard.press("Escape")
    app.ctx.settings.update({"pokedex.progress_run": None})


@pytest.mark.skipif(not DUMPS, reason="needs POKEMMO_DUMPS_DIR (tabs come from your installed dump)")
def test_summary_tabs_and_companion_sections_still_work(app, page):
    go(page, app, "#/pokedex/25")
    page.wait_for_selector(".dex-summary .detail-tabs")
    for tab in ("Moves", "Base Stats", "Wild Locations", "Evolution Tree", "Type Matchups", "Summary"):
        page.locator(".dex-summary .detail-tabs").get_by_role("tab", name=tab).click()
        page.wait_for_timeout(200)
    page.locator(".dex-summary").get_by_role("button", name="Notes & Box").click()
    page.wait_for_selector(".dex-summary textarea")
    page.locator(".dex-summary").get_by_role("button", name="My registration").click()
    page.wait_for_timeout(200)
    assert page.locator(".dex-summary-back").count() == 1


@pytest.mark.parametrize("mode", ["compact", "expanded"])
def test_popout_species_and_form_detail(app, browser, mode):  # noqa: F811
    pop = browser.new_context(viewport={"width": 460, "height": 600}).new_page()
    pop.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=pokedex&mode={mode}&shell=browser")
    pop.wait_for_selector(".dex-card")
    pop.wait_for_timeout(500)
    cards = pop.locator(".popout-body .dex-card")
    assert cards.count() == 649
    last = cards.last
    last.scroll_into_view_if_needed()
    assert last.get_attribute("data-entry") == "649" and last.is_visible()
    last.click()
    pop.wait_for_selector(".form-strip")
    pop.locator(".form-strip button", has_text="Chill Drive").click()
    pop.wait_for_timeout(400)
    assert "Chill Drive" in pop.locator(".detail-head h2").inner_text()
    pop.context.close()


def test_virizion_detail_is_permanent_raid(app, page):
    go(page, app, "#/pokedex/640")
    page.get_by_role("tab", name="Locations").click()
    page.wait_for_selector(".avail-block")
    t = page.locator(".avail-block").inner_text()
    assert "Permanent raid" in t and "Pinwheel Forest" in t and "Lunar New Year 2026" in t


def test_damage_calculator_removed(app, page):
    app.ctx.settings.update({"nav.quick_access": [{"kind": "tool", "id": "typechart"}]})
    go(page, app, "#/tools")
    page.wait_for_selector(".tool-card")
    assert "damage" not in page.locator(".main").inner_text().lower().replace("no damage calculator", "")
    go(page, app, "#/tools/damage")
    page.wait_for_selector(".tool-card")
    assert page.url.endswith("#/tools")
    assert "Damage" not in page.locator(".quick").inner_text()


@pytest.mark.skipif(not DUMPS, reason="needs POKEMMO_DUMPS_DIR")
def test_item_library_search_detail_quantity(app, page):
    go(page, app, "#/tools/items")
    page.wait_for_selector(".item-tile")
    page.fill("#item-search", "thunderstone")
    page.wait_for_timeout(400)
    assert page.locator(".item-tile").count() == 1
    page.locator(".item-tile").first.click()
    page.wait_for_selector(".item-desc")
    assert "Raichu" in page.locator(".dex-detail").inner_text()
    page.fill("input[aria-label='How many I have (manual)']", "4")
    page.keyboard.press("Tab")
    page.wait_for_timeout(500)
    assert app.ctx.storage.query_one("SELECT owned_qty FROM item_user WHERE item_id=5083")["owned_qty"] == 4
    assert page.locator(".item-tile img").first.get_attribute("src").startswith("/assets/private/items/")


def test_notes_create_edit_tag_link_trash_restore(app, page):
    go(page, app, "#/tools/notes")
    page.get_by_role("button", name="New note").first.click()
    page.wait_for_selector(".note-editor")
    page.fill(".note-title", "Shiny hunt plan")
    page.fill(".note-body", "Route 119 at night")
    page.fill("input[aria-label='Tags']", "hunt, hoenn")
    page.keyboard.press("Tab")
    page.wait_for_timeout(900)
    n = app.ctx.storage.query_one("SELECT * FROM lib_notes WHERE title='Shiny hunt plan'")
    assert n and n["body"] == "Route 119 at night" and "hoenn" in n["tags"]
    page.get_by_role("button", name="Link to…").click()
    page.fill("input[aria-label='Search what to link']", "Feebas")
    page.wait_for_timeout(300)
    page.locator(".pick-list .list-row").first.click()
    page.wait_for_timeout(500)
    assert app.ctx.storage.query_one("SELECT ref FROM note_links WHERE note_id=?", (n["id"],))["ref"] == "349"
    page.fill("#notes-search", "night")
    page.wait_for_timeout(600)
    assert page.locator(".note-row").count() == 1
    page.get_by_role("button", name="Delete", exact=True).click()
    page.wait_for_timeout(500)
    assert app.ctx.storage.query_one("SELECT deleted_at FROM lib_notes WHERE id=?", (n["id"],))["deleted_at"]
    page.locator(".toast button", has_text="Restore").click()
    page.wait_for_timeout(400)
    assert app.ctx.storage.query_one("SELECT deleted_at FROM lib_notes WHERE id=?", (n["id"],))["deleted_at"] is None


def test_notes_popout_edits_one_note(app, browser):  # noqa: F811
    n = app.ctx.notes.create({"title": "Popout note", "body": "x"})
    pop = browser.new_context(viewport={"width": 420, "height": 520}).new_page()
    pop.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=notes&mode=standard&shell=browser#/note/{n['id']}")
    pop.wait_for_selector(".note-editor")
    pop.fill(".note-body", "edited from the popout")
    pop.wait_for_timeout(900)
    assert app.ctx.notes.get(n["id"])["body"] == "edited from the popout"
    pop.context.close()


def test_note_conflict_preserves_draft_across_reopen(app, page):
    n = app.ctx.notes.create({"title": "Concurrent note", "body": "original"})
    route = f"#/tools/notes/{n['id']}"
    go(page, app, route)
    editor = page.locator(".note-body")
    editor.wait_for()
    app.ctx.notes.update(n["id"], {"body": "saved elsewhere"})
    editor.fill("keep these edits")
    page.get_by_role("button", name="Keep a copy").wait_for()
    assert editor.input_value() == "keep these edits"
    assert app.ctx.notes.get(n["id"])["body"] == "saved elsewhere"

    assert [d["content"]["body"] for d in app.ctx.notes.drafts(n["id"])] == ["keep these edits"]
    page.reload()
    page.get_by_text("Recovery drafts", exact=True).wait_for()
    assert editor.input_value() == "saved elsewhere"
    page.get_by_role("button", name="Keep a copy").click()
    copied = page.wait_for_selector(f".note-editor:not([data-id='{n['id']}'])")
    copied_id = copied.get_attribute("data-id")
    assert app.ctx.notes.get(copied_id)["body"] == "keep these edits"
    assert copied.query_selector(".note-body").input_value() == "keep these edits"
    assert app.ctx.notes.drafts(n["id"]) == []
    assert app.ctx.notes.get(n["id"])["body"] == "saved elsewhere"


def test_library_text_import_preview_cancel_then_copy_and_focus(app, page):
    before = len(app.ctx.notes.list()["notes"])
    go(page, app, "#/tools/notes")
    preview = page.get_by_role("dialog", name="Review notes to import")
    payload = [{"name": "Route plan.md", "mimeType": "text/markdown", "buffer": b"## Kanto"},
               {"name": "Johto.txt", "mimeType": "text/plain", "buffer": "路线".encode()}]
    for action in ("Cancel", "Import"):
        with page.expect_file_chooser() as chooser:
            page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
        chooser.value.set_files(payload)
        preview.get_by_text("Route plan", exact=True).click()
        assert preview.get_by_text("## Kanto", exact=True).is_visible()
        assert len(app.ctx.notes.list()["notes"]) == before
        preview.get_by_role("button", name=action, exact=True).click()
        preview.wait_for(state="hidden")

    page.wait_for_selector(".note-editor")
    assert len(app.ctx.notes.list()["notes"]) == before + 2
    body = page.locator(".note-body")
    assert body.input_value() == "## Kanto"
    body.evaluate("(el) => el.setSelectionRange(3, 8)")
    page.get_by_role("button", name="Focus editor").click()
    assert not page.locator(".notes-side").is_visible()
    assert body.evaluate("(el) => [el.selectionStart, el.selectionEnd]") == [3, 8]
    page.get_by_role("button", name="Show note list").click()
    assert page.locator(".notes-side").is_visible()
    with page.expect_download() as downloaded:
        page.locator(".page-head").get_by_role("button", name="Export", exact=True).click()
        page.get_by_role("dialog", name="Export").get_by_role("button", name="JSON").click()
    assert downloaded.value.suggested_filename.endswith(".json")
    page.get_by_role("link", name="My guides").click()
    page.get_by_role("link", name="Personal Library").click()
    page.get_by_role("heading", name="Personal Library").wait_for()


def test_formatted_note_tables_and_undo_survive_roundtrip(app, page):
    note = app.ctx.notes.create({"title": "Formatted note", "body": "Route plan"})
    go(page, app, f"#/tools/notes/{note['id']}")
    page.get_by_role("button", name="Formatted editor").click()
    editor = page.get_by_role("textbox", name="Formatted editor")
    editor.wait_for()
    editor.press("Control+a")
    bar = page.get_by_role("toolbar", name="Text formatting")
    bar.get_by_role("button", name="Bold").click()
    assert editor.locator("strong").inner_text() == "Route plan"
    bar.get_by_role("button", name="Undo").click()
    assert editor.locator("strong").count() == 0
    bar.get_by_role("button", name="Redo").click()
    assert editor.locator("strong").inner_text() == "Route plan"
    editor.press("Control+End")
    bar.get_by_role("button", name="Insert table").click()
    editor.locator("th").first.click()
    page.keyboard.insert_text("路线")
    bar.get_by_role("button", name="Add row").click()
    assert editor.locator("tr").count() == 3
    page.get_by_role("button", name="Preview", exact=True).click()
    assert editor.get_attribute("contenteditable") == "false"
    assert not bar.is_visible()
    page.get_by_role("button", name="Edit", exact=True).click()
    assert editor.get_attribute("contenteditable") == "true"
    page.get_by_role("button", name="Markdown editor").click()
    markdown = page.locator(".note-body").input_value()
    assert "**Route plan**" in markdown and "路线" in markdown and "|" in markdown
    from playwright.sync_api import expect
    editor_status = page.locator(".note-editor [aria-live]")
    expect(editor_status).to_have_text("Saved")
    assert app.ctx.notes.get(note["id"])["body"] == markdown
    page.reload()
    page.get_by_role("button", name="Formatted editor").click()
    editor.wait_for()
    assert editor.locator("tr").count() == 3 and editor.locator("th").first.inner_text() == "路线"


def test_note_csv_import_previews_literal_data_and_opens_formatted_table(app, page):
    before = len(app.ctx.notes.list()["notes"])
    go(page, app, "#/tools/notes")
    with page.expect_file_chooser() as chooser:
        page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
    chooser.value.set_files({"name": "Budget.csv", "mimeType": "text/csv", "buffer": b"Item;Price\nGreat Ball;=1+2"})
    options = page.get_by_role("dialog", name="Table import options")
    options.get_by_label("Delimiter").select_option(";")
    options.get_by_role("button", name="Next").click()
    preview = page.get_by_role("dialog", name="Review notes to import")
    preview.get_by_text("Budget", exact=True).click()
    assert preview.get_by_role("cell", name="=1+2").is_visible()
    assert len(app.ctx.notes.list()["notes"]) == before
    preview.get_by_role("button", name="Import").click()
    page.get_by_role("button", name="Preview", exact=True).click()
    reader = page.locator(".note-preview .tiptap")
    reader.get_by_role("cell", name="=1+2").wait_for()
    assert reader.get_attribute("contenteditable") == "false"
    assert reader.get_attribute("aria-readonly") == "true"
    page.get_by_role("button", name="Edit", exact=True).click()
    assert reader.count() == 0
    page.get_by_role("button", name="Formatted editor").click()
    page.get_by_role("textbox", name="Formatted editor").get_by_role("cell", name="=1+2").wait_for()
    assert len(app.ctx.notes.list()["notes"]) == before + 1


def test_library_json_import_preview_cancel_and_remap(app, page):
    import json
    a = app.ctx.notes.create({"title": "Portable plan", "body": "Route 1", "tags": ["hunt"]})
    b = app.ctx.notes.create({"title": "Portable checklist", "body": "Train"})
    app.ctx.notes.add_link(a["id"], {"kind": "note", "ref": b["id"], "label": "Portable checklist"})
    app.ctx.notes.add_link(a["id"], {"kind": "owned", "ref": "foreign", "label": "Private entry"})
    before = len(app.ctx.notes.list()["notes"])
    archive = {"format": "pokemmo-companion-notes", "notes": [app.ctx.notes.get(a["id"]), b]}
    go(page, app, "#/tools/notes")
    preview = page.get_by_role("dialog", name="Review notes to import")
    for action in ("Cancel", "Import"):
        with page.expect_file_chooser() as chooser:
            page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
        chooser.value.set_files({"name": "notes.json", "mimeType": "application/json", "buffer": json.dumps(archive).encode()})
        preview.get_by_text("Portable plan", exact=True).click()
        assert preview.get_by_text("Route 1", exact=True).is_visible()
        assert preview.get_by_text("Local links not included in this import: Private entry", exact=True).is_visible()
        assert len(app.ctx.notes.list()["notes"]) == before
        preview.get_by_role("button", name=action, exact=True).click()
        preview.wait_for(state="hidden")
    page.wait_for_selector(".note-editor")
    copies = {n["title"]: n for n in app.ctx.notes.list()["notes"] if n["id"] not in (a["id"], b["id"])}
    assert len(app.ctx.notes.list()["notes"]) == before + 2
    assert copies["Portable plan"]["tags"] == ["hunt"]
    assert copies["Portable plan"]["links"][0]["ref"] == copies["Portable checklist"]["id"]


def test_websites_add_validate_edit_delete(app, page):
    go(page, app, "#/tools/links")
    page.wait_for_selector(".bm-card")
    assert page.locator(".bm-card").count() >= 5 and "PokeMMO Hub" in page.locator(".main").inner_text()
    page.get_by_role("button", name="Add website").click()
    page.fill("#bm-url", "javascript:alert(1)")
    page.fill("#bm-title", "bad")
    page.get_by_role("button", name="Save").click()
    page.wait_for_timeout(300)
    assert "https" in page.locator(".modal [role=alert]").inner_text()
    page.fill("#bm-url", "pikammo.fr/Pokemmo/en/guide/raids")
    page.fill("#bm-title", "PikaMMO raids")
    page.get_by_role("button", name="Save").click()
    page.wait_for_timeout(500)
    assert "PikaMMO raids" in page.locator(".main").inner_text()
    card = page.locator(".bm-card", has_text="PikaMMO raids")
    card.get_by_role("button", name="Delete").click()
    page.locator(".modal .btn.danger").click()
    page.wait_for_timeout(500)
    assert "PikaMMO raids" not in page.locator(".main").inner_text()


def _guide_state(app, run):
    return app.ctx.guides.state(run["id"], "kanto")


def test_guide_shortcuts_next_toggle_and_typing_suppression(app, page):
    app.ctx.settings.update({"shortcuts.bindings": None, "shortcuts.enabled": True})
    run = app.ctx.guides.create_run("Keys")
    app.ctx.settings.update({"guides.active_run": run["id"]})
    go(page, app, "#/guides?region=kanto")
    page.wait_for_selector(".step")
    first = _guide_state(app, run)["active_step_id"]
    page.locator("body").click(position={"x": 600, "y": 10})
    page.keyboard.press("Control+Shift+ArrowRight")
    page.wait_for_timeout(700)
    second = _guide_state(app, run)["active_step_id"]
    assert second != first
    page.keyboard.press("Control+Shift+Enter")
    page.wait_for_timeout(700)
    st = _guide_state(app, run)
    assert st["done"] == [second] and st["active_step_id"] == second
    page.keyboard.press("Control+Shift+ArrowLeft")
    page.wait_for_timeout(700)
    assert _guide_state(app, run)["active_step_id"] == first
    # typing in a text field never triggers it
    page.evaluate("document.body.append(Object.assign(document.createElement('input'), {id: 'typing'}))")
    page.focus("#typing")
    page.keyboard.press("Control+Shift+Enter")
    page.wait_for_timeout(600)
    assert _guide_state(app, run)["done"] == [second]


def test_shortcut_rebind_in_settings(app, page):
    app.ctx.settings.update({"shortcuts.bindings": None})
    go(page, app, "#/settings/shortcuts")
    row = page.locator(".kb-row", has_text="Show / hide the Storyline popout")
    row.locator(".kb-rec").click()
    page.keyboard.press("Control+Alt+G")
    page.wait_for_timeout(600)
    assert app.ctx.settings.get("shortcuts.bindings")["guide.popout"] == "Ctrl+Alt+G"
    assert "Ctrl + Alt + G" in row.inner_text()


def test_popout_text_size_popover(app, browser):  # noqa: F811
    pop = browser.new_context(viewport={"width": 420, "height": 520}).new_page()
    pop.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=natures&mode=standard&shell=browser")
    pop.wait_for_selector(".ts-btn")
    assert pop.locator("text=A−").count() == 0
    pop.locator(".ts-btn").click()
    pop.wait_for_selector(".ts-pop")
    pop.locator(".ts-pop button", has_text="150%").click()
    pop.wait_for_timeout(500)
    assert app.ctx.settings.get("window.natures.text_scale") == 150
    pop.locator(".ts-pop button", has_text="Reset").click()
    pop.wait_for_timeout(500)
    assert app.ctx.settings.get("window.natures.text_scale") == 100
    pop.context.close()


def test_language_switch_translates_navigation_with_fallback(app, page):
    from playwright.sync_api import expect

    previous = {key: app.ctx.settings.get(key) for key in ("app.language", "appearance.sidebar")}
    app.ctx.settings.update({"appearance.sidebar": "icons"})
    try:
        go(page, app, "#/home")
        page.locator(".lang-btn").first.click()
        page.locator(".lang-menu button", has_text="Español").click()
        expect(page.locator("html")).to_have_attribute("lang", "es")
        nav = page.locator(".sidebar")
        expect(nav.locator('[data-nav="home"]')).to_have_attribute("title", re.compile("Inicio"))
        expect(nav.locator('[data-nav="tools"]')).to_have_attribute("title", re.compile("Todas las herramientas"))
        nav.locator(".sidebar-label-toggle").click()
        expect(nav).to_contain_text("Inicio", use_inner_text=True)
        expect(nav).to_contain_text("Todas las herramientas", use_inner_text=True)
    finally:
        app.ctx.settings.update(previous)


def test_expanded_summary_learnset_is_in_visible_pane(app, page):
    for width, height in [(1440, 940), (900, 720)]:
        page.set_viewport_size({"width": width, "height": height})
        go(page, app, "#/pokedex/25?tab=summary")
        button = page.locator(".summary-expand-moves")
        for _ in range(2):
            assert page.locator(".summary-expanded-moves").count() == 0
            button.click()
            assert button.get_attribute("aria-expanded") == "true"
            page.wait_for_function("""() => {
              const e=document.querySelector('.summary-expanded-moves .moves-table');
              const s=document.querySelector('.summary-expanded-moves .moves-scroll');
              const p=document.querySelector('.dex-summary');
              const h=document.querySelector('.summary-compact-head');
              if(!e||!s||!p||!h)return false;
              const r=e.getBoundingClientRect(), scroll=s.getBoundingClientRect(), pane=p.getBoundingClientRect();
              const top=getComputedStyle(h).position==='sticky'?Math.max(pane.top,h.getBoundingClientRect().bottom):pane.top;
              const visible=Math.min(r.bottom,scroll.bottom,pane.top+p.clientTop+p.clientHeight)-Math.max(r.top,scroll.top,top);
              return r.width>0 && r.height>0 && scroll.width>0 && scroll.height>0 && visible>=Math.min(40,r.height,scroll.height);
            }""")
            assert page.locator(".summary-expanded-moves").count() == 1
            button.click()
            assert button.get_attribute("aria-expanded") == "false"
            assert page.locator(".summary-expanded-moves").count() == 0
    assert not page.errors


def test_library_zip_download_preview_cancel_and_copy(app, page):
    import re
    from playwright.sync_api import expect

    png = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg=="
    media = app.ctx.media.add("shot.png", png, "Picture")
    old = media["id"]
    note = app.ctx.notes.create({"title": "Portable picture", "body": f"![Picture](/media/{old})"})
    before = len(app.ctx.notes.list(state="all")["notes"])
    before_media = len(app.ctx.storage.query("SELECT * FROM media"))
    go(page, app, f"#/tools/notes/{note['id']}")
    with page.expect_download() as downloaded:
        page.locator(".page-head").get_by_role("button", name="Export", exact=True).click()
        page.get_by_role("dialog", name="Export").get_by_role("button", name="ZIP", exact=True).click()
    assert downloaded.value.suggested_filename.endswith(".zip")
    archive = downloaded.value.path().read_bytes()
    preview = page.get_by_role("dialog", name="Review notes to import")
    for action in ("Cancel", "Import"):
        with page.expect_file_chooser() as chooser:
            page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
        chooser.value.set_files({"name": "notes.zip", "mimeType": "application/zip", "buffer": archive})
        expect(preview.get_by_text("Verified pictures to copy: 1", exact=True)).to_be_visible()
        assert len(app.ctx.notes.list(state="all")["notes"]) == before
        assert len(app.ctx.storage.query("SELECT * FROM media")) == before_media
        preview.get_by_role("button", name=action, exact=True).click()
        preview.wait_for(state="hidden")
    expect(page.locator(".note-body")).to_have_value(re.compile(r"^!\[Picture\]\(/media/(?!"+old+r")[a-f0-9]{12}\)$"))
    # The Export button exports the entire Notes library, not just the open
    # note. This module shares a profile with earlier UI tests.
    assert len(app.ctx.notes.list(state="all")["notes"]) == before * 2
    assert len(app.ctx.storage.query("SELECT * FROM media")) == before_media + 1
    assert app.ctx.notes.get(note["id"])["body"] == f"![Picture](/media/{old})"

def test_library_zip_guides_and_folder_copy(app, page):
    from playwright.sync_api import expect
    from companion.services.guide_extras import GuideExtras
    guide = app.ctx.cguides.create({"title": "Linked plan", "folder": "Routes/Kanto", "steps": [
        {"text": "Removed"}, {"text": "Walk"}]})
    GuideExtras(app.ctx.storage).put("cg:" + guide["id"], {"step_timers": {
        guide["steps"][0]["id"]: [{"id": "removed", "seconds": 30}]}})
    app.ctx.cguides.put_steps(guide["id"], [guide["steps"][1]])
    note = app.ctx.notes.create({"title": "Trip", "links": [{"kind": "custom_guide", "ref": guide["id"]}]})
    go(page, app, f"#/tools/notes/{note['id']}")
    page.get_by_role("textbox", name="Folder", exact=True).fill("Routes/Kanto")
    expect(page.locator(".note-editor [aria-live]")).to_have_text("Saved")
    with page.expect_download() as downloaded:
        page.locator(".page-head").get_by_role("button", name="Export", exact=True).click()
        page.get_by_role("dialog").get_by_role("button", name="Library ZIP", exact=True).click()
    with page.expect_file_chooser() as picker:
        page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
    picker.value.set_files({"name": "library.zip", "mimeType": "application/zip", "buffer": downloaded.value.path().read_bytes()})
    dialog = page.get_by_role("dialog", name="Review notes to import")
    expect(dialog.get_by_text("Routes/Kanto / Linked plan", exact=True)).to_be_visible()
    expect(dialog.get_by_text("1 timer recipes from removed steps", exact=False)).to_be_visible()
    dialog.get_by_role("button", name="Import", exact=True).click()
    expect(page.locator(".note-editor")).not_to_have_attribute("data-id", note["id"])
    copies = [n for n in app.ctx.notes.list(q="Trip Routes/Kanto")["notes"] if n["id"] != note["id"]]
    assert len(copies) == 1
    target = copies[0]["links"][0]["ref"]
    assert target != guide["id"] and app.ctx.cguides.get(target)["folder"] == "Routes/Kanto"



def test_backup_picture_inventory_reports_without_deleting(app, page):
    from playwright.sync_api import expect
    orphan = app.ctx.paths.media / "f0e1d2c3b4a5.png"
    assert not orphan.exists()
    orphan.write_bytes(b"unregistered synthetic file")
    try:
        go(page, app, "#/settings/backup")
        page.get_by_role("button", name="Check picture files", exact=True).click()
        expect(page.get_by_text("f0e1d2c3b4a5.png", exact=False)).to_be_visible()
        expect(page.get_by_text("nothing was deleted", exact=False)).to_be_visible()
        assert orphan.read_bytes() == b"unregistered synthetic file"
    finally:
        orphan.unlink(missing_ok=True)


def test_formatted_mixed_table_sprite_and_picture_preserve_source(app, page):
    from tests.test_library import PNG
    from playwright.sync_api import expect
    mid = app.ctx.media.add("route.png", PNG)["id"]
    body = (f"Plan\n\n![Map](/media/{mid})\n\n![Wash](pokemmo-sprite:479/wash/shiny/static)"
            "\n\n| Item | Count |\n| --- | --- |\n| Great Ball | 1 |")
    note = app.ctx.notes.create({"title": "Mixed", "body": body})
    go(page, app, f"#/tools/notes/{note['id']}")
    page.get_by_role("button", name="Formatted editor").click()
    editor = page.get_by_role("textbox", name="Formatted editor")
    expect(editor.locator("td").first).to_have_text("Great Ball", timeout=4000)
    expect(editor.locator(".note-inline-image")).to_have_count(1)
    expect(editor.locator(".note-sprite-figure")).to_have_count(1)
    expect(editor).to_be_focused()
    editor.press("Control+Home")
    # Prove the selection is at the document start before inserting; keep
    # the exact source round-trip assertion (including untouched table).
    assert editor.evaluate("""el => {
        const s = getSelection(), first = el.querySelector('p');
        return s.isCollapsed && first?.contains(s.anchorNode) && s.anchorOffset === 0;
    }""")
    page.keyboard.insert_text("路线 ")
    page.get_by_role("button", name="Markdown editor").click()
    expect(page.locator(".note-body")).to_have_value("路线 " + body)
    expect(page.locator(".note-editor [aria-live]")).to_have_text("Saved")
    assert app.ctx.notes.get(note["id"])["body"] == "路线 " + body


@pytest.fixture
def folder_import_app(tmp_path):
    # The ZIP test populates Routes/Kanto on the shared module profile.
    from tests.ui.test_ui_flows import Running
    isolated = Running(tmp_path / "folder-profile")
    isolated.ctx.settings.update({"app.onboarded": True})
    try:
        yield isolated
    finally:
        isolated.stop()


def test_library_html_folder_import_preview_and_filter(folder_import_app, page, tmp_path):
    app = folder_import_app
    from playwright.sync_api import expect

    root = tmp_path / "Routes"
    nested = root / "Kanto"
    nested.mkdir(parents=True)
    (nested / "Walk.html").write_text(
        '<h2>Route</h2><script>hidden()</script><p>Walk</p>'
        '<img src="https://invalid.example/a" alt="Pond">', encoding="utf-8")
    (root / "Plan.txt").write_text("Local plan", encoding="utf-8")
    before = len(app.ctx.notes.list()["notes"])
    go(page, app, "#/tools/notes")
    preview = page.get_by_role("dialog", name="Review notes to import")
    for action in ("Cancel", "Import"):
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Import folder", exact=True).click()
        chooser.value.set_files(str(root))
        preview.wait_for()
        assert "Routes/Kanto / Walk" in preview.inner_text()
        assert "Routes / Plan" in preview.inner_text()
        assert "Images skipped: 1" in preview.inner_text()
        preview.get_by_role("button", name=action, exact=True).click()
        preview.wait_for(state="hidden")
        if action == "Cancel":
            assert len(app.ctx.notes.list()["notes"]) == before
    page.wait_for_selector(".note-editor")
    imported = app.ctx.notes.list(q="Walk")["notes"]
    assert any(n["folder"] == "Routes/Kanto" and "hidden()" not in n["body"] for n in imported)
    assert len(app.ctx.notes.list()["notes"]) == before + 2
    page.locator(".notes-side").get_by_label("Folder", exact=True).select_option("Routes/Kanto")
    expect(page.locator(".notes-side .note-list .note-row")).to_have_count(1)
    expect(page.locator(".notes-side .note-list .note-row")).to_contain_text("Walk")
    page.locator(".notes-side").get_by_label("Folder", exact=True).select_option("")
    expect(page.locator(".notes-side .note-list .note-row")).to_have_count(before + 2)


def test_universal_search_recent_activity_and_clear(app, page):
    go(page, app, "#/home")
    page.locator('[data-action="universal-search"]').click()
    page.locator('.modal input[type=search]').fill("Pikachu")
    page.locator('.pick-list [data-kind=species][data-ref="25"]').click()
    page.wait_for_selector('#main[data-rendered-route="#/pokedex/25"]')
    page.locator('[data-action="universal-search"]').click()
    page.wait_for_selector('.search-recent [data-recent-query]')
    assert "Pikachu" in page.locator('.search-recent').inner_text()
    assert page.locator('[data-recent-route="#/pokedex/25"]').count() == 1
    page.locator('[data-clear-search-history]').click()
    assert not page.locator('.search-recent').is_visible()
    assert page.locator('.pick-list .list-row').count() > 0


def test_summary_contextual_team_draft_survives_navigation(app, page):
    go(page, app, "#/pokedex/25")
    page.locator(".summary-quick-actions [data-qol-action=team]").click()
    page.wait_for_selector(".team-editor .team-slot")
    page.wait_for_function("""() => [...document.querySelectorAll('.team-slot input[list]')].some(e=>e.value.includes('Pikachu'))""")
    page.locator('.team-editor input[maxlength="60"]').first.fill("QA draft")
    page.evaluate("location.hash='#/home'")
    page.wait_for_selector('#main[data-rendered-route="#/home"]')
    page.evaluate("location.hash='#/tools/team'")
    page.wait_for_selector('#main[data-rendered-route="#/tools/team"]')
    assert page.locator('.team-editor input[maxlength="60"]').first.input_value() == "QA draft"
    page.wait_for_function("""() => [...document.querySelectorAll('.team-slot input[list]')].some(e=>e.value.includes('Pikachu'))""")


def test_held_item_shortcut_opens_species_location_context(app, page):
    go(page, app, "#/tools/items")
    item = page.evaluate("""async()=>{const {get}=await import('/js/core.js');const data=await get('/api/items?lang=en');return data.items.find(x=>x.held>0&&x.category!=='placeholder')?.id||null;}""")
    if item is None:
        pytest.skip("No held-item mapping in isolated reference fixture")
    page.evaluate("(id)=>location.hash='#/tools/items/'+id",item)
    shortcut=page.locator('[data-held-locations]').first
    shortcut.wait_for()
    species=shortcut.get_attribute('data-held-locations')
    shortcut.click()
    page.wait_for_selector('.loc-dir')
    assert page.evaluate("location.hash") == "#/tools/locations?region=all&species="+species
    assert page.locator('.loc-poke').inner_text().strip()



def _redraw_shell_preserving_route(page):
    # Rebuild the native-equivalent UI without initiating another navigation.
    page.evaluate("""async () => {
      const {state}=await import('/js/core.js');
      // Keep this test change session-local; module fixtures share saved settings.
      state.settings['appearance.nav']=state.settings['appearance.nav']==='vertical'?'horizontal':'vertical';
      document.dispatchEvent(new CustomEvent('settings-changed'));
    }""")
    page.wait_for_function("""() => {
      const main=document.querySelector('#main');
      return main?.dataset.renderStatus==='ready' && main.dataset.renderedRoute===location.hash;
    }""")


@pytest.mark.parametrize("tool", ["stats", "catch"])
def test_contextual_calculator_seed_is_once_per_navigation(app, page, tool):
    route = "#/tools/" + tool + "?species=25"
    go(page, app, route)
    picker = page.locator('.main input[list^="species-dl-"]').first
    page.wait_for_function("""() => document.querySelector('.main input[list^="species-dl-"]')?.value.includes('Pikachu')""")
    picker.fill("Bulbasaur")
    picker.dispatch_event("change")
    # The change handler resolves against the datalist; verify the selected ID
    # rather than merely the text typed into the field.
    page.wait_for_function("""() => document.querySelector('.main input[list^="species-dl-"]')?.parentElement.textContent.includes('#001')""")
    _redraw_shell_preserving_route(page)
    page.wait_for_function("""() => document.querySelector('.main input[list^="species-dl-"]')?.value.includes('Bulbasaur')""")
    page.evaluate("location.hash='#/home'")
    page.wait_for_selector('#main[data-rendered-route="#/home"]')
    page.evaluate("(route)=>location.hash=route", route)
    page.wait_for_function("""() => document.querySelector('.main input[list^="species-dl-"]')?.value.includes('Pikachu')""")


def test_contextual_team_removal_survives_shell_redraw(app, page):
    go(page, app, "#/tools/team?species=25")
    picker = page.locator('.team-slot input[list^="species-dl-"]').first
    page.wait_for_function("""() => document.querySelector('.team-slot input[list^="species-dl-"]')?.value.includes('Pikachu')""")
    picker.fill("")
    picker.dispatch_event("change")
    page.wait_for_function("""() => document.querySelector('.team-slot .team-slot-details')===null""")
    _redraw_shell_preserving_route(page)
    assert picker.input_value() == ""
    assert all(not value for value in page.locator('.team-slot input[list^="species-dl-"]').evaluate_all("els=>els.map(e=>e.value)"))
    page.evaluate("location.hash='#/home'")
    page.wait_for_selector('#main[data-rendered-route="#/home"]')
    page.evaluate("location.hash='#/tools/team?species=25'")
    page.wait_for_function("""() => document.querySelector('.team-slot input[list^="species-dl-"]')?.value.includes('Pikachu')""")


def test_contextual_location_filters_survive_shell_redraw(app, page):
    go(page, app, "#/tools/locations?region=all&species=25")
    page.locator('.loc-tabs [data-region="hoenn"]').click()
    page.wait_for_selector('.loc-tabs [data-region="hoenn"][aria-selected="true"]')
    search = page.locator('.loc-search input')
    search.fill("Route")
    page.wait_for_timeout(300)
    _redraw_shell_preserving_route(page)
    page.wait_for_selector('.loc-tabs [data-region="hoenn"][aria-selected="true"]')
    assert search.input_value() == "Route"
    assert "Pikachu" in page.locator('.loc-filters input[list]').input_value()


def test_location_directory_scroll_survives_shell_redraw(app, page):
    page.set_viewport_size({"width": 1800, "height": 1000})
    go(page, app, "#/tools/locations?region=all")
    page.wait_for_function("""() => {
      const e=document.querySelector('.loc-dir:not(.narrow) .loc-listpane');
      return e && e.scrollHeight-e.clientHeight>200;
    }""")
    page.locator('.loc-listpane').evaluate("e=>e.scrollTop=160")
    _redraw_shell_preserving_route(page)
    page.wait_for_function("""() => Math.abs(document.querySelector('.loc-listpane')?.scrollTop-160)<=1""")


def test_multiple_machine_mappings_remain_distinct_and_uncertain(app, page):
    go(page, app, "#/home")
    items = page.evaluate("""async()=>{
      const {get}=await import('/js/core.js');
      return (await get('/api/items?lang=en')).items.filter(x=>x.id>0&&x.category!=='placeholder').slice(0,2).map(x=>({item_id:x.id,name:x.name}));
    }""")
    assert len(items) == 2 and items[0]["item_id"] != items[1]["item_id"]

    def inject_machine_mapping(route):
        response = route.fetch()
        data = response.json()
        assert data["move_rows"]
        data["move_rows"][0] = {**data["move_rows"][0], "name": "QA machine mapping",
            "methods": [{"code": "machine", "label": "TM/HM", "raw": "TM??",
                         "note": "Fixture uncertain machine mapping",
                         "machine_items": [*items, items[0]]}]}
        route.fulfill(response=response, json=data)

    page.route(re.compile(r"/api/dex/species/25(?:\?|$)"), inject_machine_mapping)
    for item in items:
        page.evaluate("location.hash='#/pokedex/25?tab=summary'")
        page.locator('.summary-expand-moves[aria-expanded="false"]').click()
        links = page.locator('.summary-expanded-moves tr[data-move="QA machine mapping"] a.mv-machine')
        links.first.wait_for()
        assert links.count() == 2
        assert links.locator('sup.mv-q').count() == 2
        assert set(links.evaluate_all("els=>els.map(e=>e.getAttribute('href'))")) == {
            "#/tools/items/" + str(x["item_id"]) for x in items}
        destination = "#/tools/items/" + str(item["item_id"])
        page.locator('.summary-expanded-moves tr[data-move="QA machine mapping"] a[href="' + destination + '"]').click()
        page.wait_for_function("(route)=>location.hash===route", arg=destination)
        page.wait_for_function("(route)=>document.querySelector('#main')?.dataset.renderedRoute===route", arg=destination)


def test_update_settings_retry_and_release_selection(app, page):
    def release(version):
        name = f"PokeMMO-Companion-v{version}-x86_64.AppImage"
        return {"version": version, "name": name, "notes": "Synthetic release notes",
                "prerelease": False, "published_at": None,
                "url": "https://github.com/haqzo/PokeMMO-Companion/releases/tag/v" + version,
                "assets": [], "packages": [{"name": name, "bytes": 1048576}]}

    status = {**app.ctx.app_updates.status(), "ok": True, "channel": "stable",
              "current": "1.0.0", "available": True, "download_ready": True,
              "install_supported": False, "latest": release("1.1.0"), "download": None}
    attempts = []

    def download(route):
        name = route.request.post_data_json["asset"]
        attempts.append(name)
        if len(attempts) == 1:
            status["download"] = {"state": "failed", "asset": name}
            route.fulfill(status=400, json={"error": "Synthetic download failure"})
        else:
            status["download"] = {"state": "verified", "asset": name, "path": "/isolated/" + name}
            route.fulfill(json={"verified": True, "path": status["download"]["path"]})

    def check(route):
        status.update(latest=release("1.1.1"), download=None)
        route.fulfill(json=status)

    page.route(re.compile(r"/api/app-update/status$"), lambda route: route.fulfill(json=status))
    page.route(re.compile(r"/api/app-update/download(?:\?|$)"), download)
    page.route(re.compile(r"/api/app-update/check(?:\?|$)"), check)
    go(page, app, "#/settings/updates")
    section = page.locator('[data-update-section="application"]')
    section.locator('[data-update-asset]').click()
    retry = section.get_by_role("button", name=re.compile("Retry verified download"))
    retry.wait_for()
    assert "Download failed" in section.inner_text()
    retry.click()
    section.get_by_text("Verified package saved:", exact=False).wait_for()
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    section.get_by_role("button", name="Check for updates", exact=True).click()
    section.get_by_text("Version 1.1.1 is available", exact=True).wait_for()
    assert section.get_by_text("Verified package saved:", exact=False).count() == 0
    assert "1.1.1" in section.locator('[data-update-asset]').get_attribute("data-update-asset")
