"""Unified Guides (All / Storyline / My Guides), old routes, guide timers and a linked team (2026-11-24)."""
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from tests.ui.test_ui_flows import app, browser, data_dir, go, page  # noqa: F401  (fixtures)

pytestmark = pytest.mark.ui


def _until(page, js, timeout=8000):
    """Poll an expression (the app's CSP forbids wait_for_function with a string)."""
    for _ in range(timeout // 100):
        if page.evaluate(js):
            return
        page.wait_for_timeout(100)
    raise AssertionError("condition not met: " + js)


def test_one_guides_destination_and_old_routes(app, page):  # noqa: F811
    g = app.ctx.cguides.create({"title": "Old bookmark guide", "scope": "money"})
    go(page, app, "#/home")
    page.wait_for_selector(".nav-item")
    assert page.locator(".nav-item[data-nav=guides]").count() == 0
    assert page.locator(".nav-item[data-nav=market]").count() == 1
    go(page, app, "#/tools")
    page.wait_for_selector(".page-head")
    assert "My guides" not in page.locator("#main").inner_text()       # no duplicate entry in Tools
    guides = page.locator(".tool-main").filter(has_text="Guides")
    guides.wait_for()
    assert guides.count() == 1
    guides.click()
    _until(page, "location.hash === '#/guides'")
    page.wait_for_selector(".guides-all")
    assert page.locator(".nav-item[data-nav=tools]").get_attribute("aria-current") == "page"
    # old My guides links (bookmarks, notes, Quick access) redirect
    go(page, app, f"#/tools/cguides/{g['id']}")
    _until(page, f"location.hash === '#/guides/mine/{g['id']}'")
    page.wait_for_selector("h1:has-text('Old bookmark guide')")
    assert page.locator(".guides-tabs .tab.active").inner_text() == "My Guides"
    go(page, app, "#/tools/cguides")
    _until(page, "location.hash === '#/guides/mine'")
    # old storyline links open Storyline
    go(page, app, "#/guides?region=johto")
    page.wait_for_selector(".guides-tabs .tab.active")
    assert page.locator(".guides-tabs .tab.active").inner_text() == "Storyline"
    go(page, app, "#/guides")
    page.wait_for_selector(".guides-all")
    assert "Old bookmark guide" in page.locator(".guides-all").inner_text()
    assert not [e for e in page.errors if "favicon" not in e]


def test_personal_guide_without_run_with_timer_and_team(app, page):  # noqa: F811
    app.ctx.settings.update({"guides.active_run": None})
    g = app.ctx.cguides.create({"title": "Elite Four reruns", "scope": "elite_four", "recurring": True})
    app.ctx.cguides.put_steps(g["id"], [{"kind": "check", "depth": 0, "text": "Beat Lorelei", "links": []}])
    go(page, app, f"#/guides/mine/{g['id']}")
    page.wait_for_selector(".gx-timers")
    # add a guide timer (2 s) — nothing starts by itself
    page.locator(".gx-timers").get_by_role("button", name="Add timer").click()
    page.locator(".modal input[aria-label='Timer name']").fill("Quick test")
    page.locator(".modal input[aria-label=Minutes]").fill("0")
    page.locator(".modal input[aria-label=Seconds]").fill("4")
    page.locator(".modal .btn.primary").click()
    page.wait_for_selector(".gx-timer[data-tpl]")
    assert not app.ctx.timers.list(f"cg:{g['id']}")["timers"]
    page.locator(".gx-timer[data-tpl]").get_by_role("button", name="Start").click()
    _until(page, "/Running|Finished/.test(document.querySelector('.gx-timer[data-tpl]').textContent)")
    owned = app.ctx.timers.list(f"cg:{g['id']}")["timers"]
    assert len(owned) == 1 and owned[0]["owner"]["template"] and owned[0]["owner"]["cycle"]
    # it is the same timer in Tools › Timers, labelled with its guide; leaving the page does not stop it
    go(page, app, "#/tools/timers")
    page.wait_for_selector(".tm-card .tm-owner")
    assert "Elite Four reruns" in page.locator(".tm-card .tm-owner").first.inner_text()
    page.wait_for_timeout(4200)
    app.ctx.timers.tick()
    assert app.ctx.timers.get(owned[0]["id"])["state"] == "done"
    detail = app.ctx.cguides.get(g["id"])
    assert detail["done"] == 0                                      # finishing a timer never ticks a step
    # create and link a team from the guide; it is the same saved team in Team builder
    go(page, app, f"#/guides/mine/{g['id']}")
    page.wait_for_selector(".gx-team")
    page.locator(".gx-team").get_by_role("button", name="Create team").click()
    page.wait_for_selector(".modal .team-editor")
    slot = page.locator(".modal input[aria-label='Slot 1']")
    original_picker = slot.element_handle()
    slot.fill("130")
    slot.dispatch_event("change")
    # The change must not remove the focused input and synchronously trigger
    # another blur/change while an ancestor is being cleared.
    assert original_picker.evaluate("(el) => el.isConnected")
    expect(slot).to_be_focused()
    expect(slot).to_have_value("Gyarados")
    expect(page.locator(".modal .team-slot-details")).to_have_count(1)
    # Hold the acknowledged save until after dismissal to reproduce slow
    # responses without relying on runner speed or a fixed sleep.
    pending = []
    page.route("**/api/docs/team?*", lambda route: pending.append(route))
    with page.expect_request(lambda request: request.method == "POST" and urlsplit(request.url).path == "/api/docs/team"):
        page.locator(".modal").get_by_role("button", name="Save team").click()
    page.locator(".modal").get_by_role("button", name="Close").last.click()
    assert len(pending) == 1
    pending.pop().continue_()
    page.wait_for_selector(".gx-team .team-strip")
    ex = app.ctx.guide_extras.get(f"cg:{g['id']}")
    assert ex["team"] and ex["team"]["data"]["version"] == 2
    assert ex["team"]["data"]["slots"][0]["species"] == 130
    page.reload()
    page.wait_for_selector(".gx-team .team-strip-slot:not(.vacant)")
    page.locator(".gx-team").get_by_role("button", name="Open in Team builder").click()
    _until(page, f"location.hash === '#/tools/team?team={ex['team_id']}'")
    page.wait_for_selector(".team-editor")
    assert "Used in 1 guide" in page.locator("#main").inner_text()
    assert not [e for e in page.errors if "favicon" not in e]


def test_storyline_region_timer_and_step_timer(app, page):  # noqa: F811
    run = app.ctx.guides.create_run("Timer")
    app.ctx.settings.update({"guides.active_run": run["id"]})
    go(page, app, "#/guides/storyline?region=kanto")
    page.wait_for_selector(".step.current")
    page.locator(".step.current .gx-add-step").click()
    page.locator(".modal input[aria-label='Timer name']").fill("Heal")
    page.locator(".modal .btn.primary").click()
    page.wait_for_selector(".step.current .gx-step-timer")
    page.locator(".step.current .gx-step-timer").get_by_role("button", name="Start").click()
    _until(page, "document.querySelector('.step.current .gx-step-timer').textContent.includes('Running')")
    t = app.ctx.timers.list(f"story:{run['id']}:kanto")["timers"]
    assert len(t) == 1 and t[0]["owner"]["run"] == run["id"] and t[0]["owner"]["step"]
    # another run never shares this timer
    run2 = app.ctx.guides.create_run("Other")
    app.ctx.settings.update({"guides.active_run": run2["id"]})
    go(page, app, "#/guides/storyline?region=kanto")
    page.reload()
    page.locator(".gx-story > summary").click()
    page.wait_for_selector(".gx-timers")
    _until(page, "document.querySelector('.run-pill').textContent.includes('Other')")
    assert page.locator(".gx-step-timer").count() == 0
    app.ctx.timers.delete(t[0]["id"])
    assert not [e for e in page.errors if "favicon" not in e]


def test_guide_popouts_have_timers_and_team(app, browser):  # noqa: F811
    g = app.ctx.cguides.create({"title": "Popout reruns", "scope": "gym_rerun", "recurring": True})
    app.ctx.cguides.put_steps(g["id"], [{"kind": "check", "depth": 0, "text": "Brock", "links": []}])
    sid = app.ctx.cguides.get(g["id"])["steps"][0]["id"]
    team = app.ctx.storage.put_document("team", "tpop", "Pop team", {"version": 2, "slots": [{"species": 25}, None, None, None, None, None]})
    app.ctx.guide_extras.put("cg:" + g["id"], {"timers": [{"name": "Cooldown", "seconds": 600}],
                                              "step_timers": {sid: [{"name": "Heal", "seconds": 90}]}, "team_id": "tpop"})
    app.ctx.settings.update({"customguide.active": g["id"]})
    for mode in ("compact", "standard", "expanded"):
        p = browser.new_context(viewport={"width": 420 if mode != "expanded" else 640, "height": 620}).new_page()
        errs = []
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=customguide&mode={mode}&shell=browser#/")
        p.wait_for_selector(".gx-pop")
        if mode != "expanded":
            p.locator(".gx-pop > summary").click()
        p.wait_for_selector(".gx-pop .gx-timer[data-tpl]")
        assert "Pop team" in p.locator(".gx-pop .gx-team").inner_text()
        assert p.locator(".gx-step-timer").count() >= 1
        if mode == "standard":
            p.locator(".gx-pop .gx-timer[data-tpl]").get_by_role("button", name="Start").click()
            _until(p, "/Running/.test(document.querySelector('.gx-pop .gx-timer[data-tpl]').textContent)")
            p.locator(".gx-pop .gx-timer[data-tpl]").get_by_role("button", name="Pause").click()
            _until(p, "/Paused/.test(document.querySelector('.gx-pop .gx-timer[data-tpl]').textContent)")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert not errs
        p.context.close()
    owned = app.ctx.timers.list("cg:" + g["id"])["timers"]
    assert len(owned) == 1 and owned[0]["state"] == "paused"          # same TimerService timer, no copy
    app.ctx.timers.delete(owned[0]["id"])


def test_import_preview_all_pages_and_cancel(app, page):
    before = {g["id"] for g in app.ctx.cguides.list(True)}
    go(page, app, "#/guides/mine")
    content = "\n".join(f"- [ ] QA step {i:03d}" for i in range(1, 126)).encode()
    def choose():
        with page.expect_file_chooser() as chooser:
            page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
        chooser.value.set_files({"name": "qa-long-guide.md", "mimeType": "text/markdown", "buffer": content})
        page.wait_for_selector(".modal .cg-preview")
    # Qt/Chromium emits cancel on the transient file input; it must not remain in the DOM.
    with page.expect_file_chooser() as canceled:
        page.locator(".page-head").get_by_role("button", name="Import", exact=True).click()
    canceled.value.element.dispatch_event("cancel")
    assert page.locator("input[type=file]").count() == 0
    choose()
    dialog = page.locator(".modal")
    rows = dialog.locator(".cg-preview .cg-step")
    prev = dialog.get_by_role("button", name="Previous", exact=True)
    nxt = dialog.get_by_role("button", name="Next", exact=True)
    assert rows.count() == 60 and "QA step 001" in rows.first.inner_text()
    assert prev.is_disabled()
    dialog.locator("input[aria-label='Title']").fill("QA reviewed guide")
    nxt.click()
    assert rows.count() == 60 and "QA step 061" in rows.first.inner_text()
    nxt.click()
    assert rows.count() == 5 and "QA step 125" in rows.last.inner_text() and nxt.is_disabled()
    prev.click()
    assert "QA step 061" in rows.first.inner_text()
    assert dialog.locator("input[aria-label='Title']").input_value() == "QA reviewed guide"
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    assert {g["id"] for g in app.ctx.cguides.list(True)} == before
    choose()
    dialog.locator("input[aria-label='Title']").fill("QA reviewed guide")
    dialog.get_by_role("button", name="Import", exact=True).click()
    page.wait_for_selector("h1:has-text('QA reviewed guide')")
    created = [g for g in app.ctx.cguides.list(True) if g["id"] not in before]
    assert len(created) == 1
    guide = app.ctx.cguides.get(created[0]["id"])
    assert len(guide["steps"]) == 125 and guide["steps"][-1]["text"] == "QA step 125"
    assert guide["done"] == 0
    assert not [e for e in page.errors if "favicon" not in e]


def test_copy_guide_to_note_previews_and_keeps_source_progress(app, page):
    import base64
    from tests.test_backup_v2 import PNG
    mid = app.ctx.media.add("gym.png", base64.b64encode(PNG).decode(), "Gym [1]")["id"]
    guide = app.ctx.cguides.create({"title": "Weekly rerun", "recurring": True, "steps": [{"text": "Brock", "media_id": mid}]})
    sid = guide["steps"][0]["id"]
    saved = app.ctx.cguides.mark(guide["id"], sid, True)
    before = len(app.ctx.notes.list()["notes"])
    go(page, app, f"#/guides/mine/{guide['id']}")
    preview = page.get_by_role("dialog", name="Copy to note")
    for action in ("Cancel", "New note"):
        page.get_by_role("button", name="Copy to note").click()
        assert "- [x] Brock" in preview.get_by_role("textbox", name="Preview").input_value()
        assert len(app.ctx.notes.list()["notes"]) == before
        preview.get_by_role("button", name=action).click()
        preview.wait_for(state="hidden")

    editor = page.locator(".note-editor")
    editor.wait_for()
    copy = app.ctx.notes.get(editor.get_attribute("data-id"))
    assert rf"![Gym \[1\]](/media/{mid})" in copy["body"]
    assert copy["title"] == "Weekly rerun" and "- [x] Brock" in copy["body"]
    assert copy["links"] == [{"kind": "custom_guide", "ref": guide["id"], "label": "Weekly rerun"}]
    assert app.ctx.cguides.get(guide["id"]) == saved


def test_copy_note_to_guide_previews_steps_and_links_back(app, page):
    import base64
    from tests.test_backup_v2 import PNG
    mid = app.ctx.media.add("gym.png", base64.b64encode(PNG).decode())["id"]
    note = app.ctx.notes.create({"title": "Gym notes", "body": f"## Kanto\n- [x] Brock\n\n![Leader](/media/{mid})"})
    before = len(app.ctx.cguides.list())
    go(page, app, f"#/tools/notes/{note['id']}")
    preview = page.get_by_role("dialog", name="Copy to guide")
    for action in ("Cancel", "New guide"):
        page.get_by_role("button", name="Copy to guide").click()
        assert "Source note" in preview.locator(".cg-preview").inner_text()
        assert "Brock" in preview.locator(".cg-preview").inner_text()
        assert len(app.ctx.cguides.list()) == before
        preview.get_by_role("button", name=action).click()
        preview.wait_for(state="hidden")

    page.wait_for_selector("h1:has-text('Gym notes')")
    page.get_by_role("button", name="Gym notes", exact=True).wait_for()
    guide_id = page.url.split("#/guides/mine/")[-1]
    result = app.ctx.cguides.get(guide_id)
    assert result["steps"][-1]["media_id"] == mid and result["steps"][-1]["text"] == "Leader"
    assert result["checks"] == 1 and result["done"] == 0
    assert result["steps"][0]["links"] == [{"kind": "note", "ref": note["id"], "label": "Gym notes"}]
    assert app.ctx.notes.get(note["id"]) == note


def test_story_timer_opens_own_character_and_missing_is_read_only(app, page):
    previous = app.ctx.settings.get("guides.active_run")
    first = app.ctx.guides.create_run("QA timer owner", "A", "kanto")
    other = app.ctx.guides.create_run("QA timer other", "B", "hoenn")
    timer = app.ctx.timers.create("QA character timer", 600, owner={
        "kind": "guide", "guide": f"story:{first['id']}:johto", "run": first["id"], "label": "QA owner link"})
    try:
        app.ctx.settings.update({"guides.active_run": other["id"]})
        go(page, app, "#/tools/timers")
        page.get_by_role("button", name="QA owner link", exact=True).click()
        _until(page, f"document.querySelector('.story-page')?.dataset.scope?.startsWith('{first['id']}:johto:')")
        assert app.ctx.settings.get("guides.active_run") == first["id"]
        assert app.ctx.guides.get_run(other["id"])["last_region"] == "hoenn"
        app.ctx.guides.delete_run(first["id"])
        app.ctx.settings.update({"guides.active_run": other["id"]})
        go(page, app, "#/tools/timers")
        page.get_by_role("button", name="QA owner link", exact=True).click()
        _until(page, "location.hash.includes('browse=1&region=johto')")
        assert app.ctx.settings.get("guides.active_run") == other["id"]
        assert app.ctx.guides.get_run(other["id"])["last_region"] == "hoenn"
    finally:
        app.ctx.timers.delete(timer["id"])
        app.ctx.settings.update({"guides.active_run": previous})


def test_existing_note_link_picker_form_alias_keyboard_and_canonical_ref(app, page):
    """Existing local picker, not a new global search or form-specific note link."""
    note = app.ctx.notes.create({"title": "Local form search QA", "body": "Keep this draft"})
    go(page, app, f"#/tools/notes/{note['id']}")
    page.wait_for_selector(".note-editor")
    page.get_by_role("button", name="Link to…").click()
    search = page.locator("input[aria-label='Search what to link']")
    search.fill("chill drive")
    page.wait_for_selector(".pick-list .list-row:has-text('Genesect')")
    page.locator(".modal select").select_option("species")
    search.press("ArrowDown")
    first = page.locator(".pick-list .list-row").first
    assert "Genesect" in first.inner_text()
    assert first.evaluate("el => el === document.activeElement")
    first.press("ArrowUp")
    assert search.evaluate("el => el === document.activeElement")
    search.press("ArrowDown")
    first.press("Enter")
    page.wait_for_selector(".link-chip")
    saved = app.ctx.notes.get(note["id"])
    assert [(l["kind"], l["ref"]) for l in saved["links"]] == [("species", "649")]
    assert saved["body"] == "Keep this draft"
    assert page.locator(".note-body").input_value() == "Keep this draft"
    page.get_by_role("button", name="Link to…").click()
    search.fill("wash")
    page.wait_for_selector(".pick-list .list-row:has-text('Rotom')")
    search.press("Escape")
    assert not page.locator(".modal-back").count()
    assert len(app.ctx.notes.get(note["id"])["links"]) == 1


def test_guide_draft_preview_and_leave_without_mutation(app, page):
    guide = app.ctx.cguides.create({"title": "Saved guide", "recurring": True, "steps": [
        {"text": "Brock"}, {"text": "Misty"}]})
    sid = guide["steps"][0]["id"]
    saved = app.ctx.cguides.mark(guide["id"], sid, True)
    go(page, app, f"#/guides/mine/{guide['id']}?edit=1")
    page.get_by_role("textbox", name="Title", exact=True).fill("Draft guide")
    page.locator(".cg-edit-row input.grow").nth(1).fill("Draft route")
    page.get_by_role("button", name="Preview draft").click()
    preview = page.get_by_role("dialog", name="Preview draft")
    assert preview.get_by_role("heading", name="Draft guide").is_visible()
    assert preview.get_by_role("progressbar").bounding_box()["width"] > 40
    assert preview.get_by_role("checkbox", name="Brock").is_checked()
    assert preview.get_by_role("checkbox", name="Brock").is_disabled()
    assert preview.get_by_role("checkbox", name="Draft route").is_disabled()
    assert app.ctx.cguides.get(guide["id"]) == saved
    assert not app.ctx.timers.list("cg:" + guide["id"])["timers"]
    preview.locator(".m-foot").get_by_role("button", name="Close").click()
    assert page.get_by_role("textbox", name="Title", exact=True).input_value() == "Draft guide"
    modes_before = app.ctx.settings.get("window.customguide.mode")
    page.get_by_role("button", name="Preview Guide widget").click()
    widget = page.get_by_role("dialog", name="Preview Guide widget")
    modes = widget.get_by_role("combobox", name="Mode", exact=True)
    modes.select_option("compact")
    expect(widget.get_by_text("Draft guide", exact=True)).to_be_visible()
    expect(widget.get_by_role("checkbox", name="Brock")).to_have_count(0)
    expect(widget.get_by_role("checkbox", name="Draft route")).to_be_disabled()
    for mode in ("standard", "expanded"):
        modes.select_option(mode)
        expect(widget.get_by_role("checkbox", name="Brock")).to_be_checked()
        expect(widget.get_by_role("checkbox", name="Brock")).to_be_disabled()
    widget.locator(".m-foot").get_by_role("button", name="Close").click()
    assert app.ctx.settings.get("window.customguide.mode") == modes_before
    assert app.ctx.cguides.get(guide["id"]) == saved
    assert not app.ctx.timers.list("cg:" + guide["id"])["timers"]
    assert page.get_by_role("textbox", name="Title", exact=True).input_value() == "Draft guide"
    page.get_by_role("button", name="Done editing").click()
    discard = page.get_by_role("dialog", name="Leave without saving?")
    discard.get_by_role("button", name="Cancel").click()
    assert page.get_by_role("textbox", name="Title", exact=True).input_value() == "Draft guide"
    page.get_by_role("button", name="Done editing").click()
    discard.get_by_role("button", name="Discard changes").click()
    page.wait_for_selector("h1:has-text('Saved guide')")
    assert app.ctx.cguides.get(guide["id"]) == saved


def test_guide_recovery_survives_reload_as_copy(app, page):
    guide = app.ctx.cguides.create({"title": "Saved guide", "steps": [{"text": "Brock"}]})
    path = f"#/guides/mine/{guide['id']}?edit=1"
    go(page, app, path)
    assert page.get_by_role("button", name="Retry save").is_hidden()
    assert page.get_by_text("Recovery drafts", exact=True).is_hidden()
    page.get_by_role("textbox", name="Title", exact=True).fill("Recovery copy")
    page.get_by_text("Recovery draft saved locally", exact=True).wait_for()
    page.reload()
    page.get_by_text("Recovery drafts", exact=True).wait_for()
    page.get_by_role("button", name="Keep a copy", exact=True).click()
    expect(page.get_by_role("textbox", name="Title", exact=True)).to_have_value("Recovery copy")
    assert app.ctx.cguides.get(guide["id"]) == guide
    assert not app.ctx.cguides.drafts(guide["id"])


def test_guide_recovery_refreshes_stale_entry_without_consuming_it(app, page):
    g = app.ctx.cguides.create({"title": "Saved guide", "steps": [{"text": "Brock"}]})
    did = "a" * 32
    draft = {"title": "First recovery", "scope": "custom", "revision": g["revision"],
             "steps": [{"kind": "check", "text": "Brock"}]}
    app.ctx.cguides.save_draft(g["id"], did, draft)
    go(page, app, f"#/guides/mine/{g['id']}?edit=1")
    page.get_by_text("First recovery", exact=False).wait_for()
    app.ctx.cguides.save_draft(g["id"], did, {**draft, "title": "New recovery"})
    page.get_by_role("button", name="Keep a copy", exact=True).click()
    page.get_by_text("New recovery", exact=False).wait_for()
    expect(page.get_by_role("textbox", name="Title", exact=True)).to_have_value("Saved guide")
    assert app.ctx.cguides.drafts(g["id"])[0]["content"]["title"] == "New recovery"
    page.get_by_role("button", name="Keep a copy", exact=True).click()
    expect(page.get_by_role("textbox", name="Title", exact=True)).to_have_value("New recovery")
    assert app.ctx.cguides.get(g["id"]) == g
    assert not app.ctx.cguides.drafts(g["id"])


def test_note_recovery_refreshes_stale_row_without_consuming_it(app, page):
    n = app.ctx.notes.create({"title": "Saved note", "body": "original"})
    did = "a" * 32
    app.ctx.notes.save_draft(n["id"], {"id": did, "content": {"title": "First recovery", "body": "First"}})
    go(page, app, f"#/tools/notes/{n['id']}")
    page.get_by_text("First recovery", exact=False).wait_for()
    app.ctx.notes.save_draft(n["id"], {"id": did, "content": {"title": "New recovery", "body": "New"}})
    page.get_by_role("button", name="Keep a copy", exact=True).click()
    page.get_by_text("New recovery", exact=False).wait_for()
    expect(page.locator(".note-title")).to_have_value("Saved note")
    assert app.ctx.notes.drafts(n["id"])[0]["content"]["title"] == "New recovery"
    page.get_by_role("button", name="Keep a copy", exact=True).click()
    expect(page.locator(".note-title")).to_have_value("New recovery")
    assert app.ctx.notes.get(n["id"]) == n
    assert not app.ctx.notes.drafts(n["id"])


def test_guide_text_step_picture_appears_in_preview_and_after_reload(app, page):
    from tests.test_backup_v2 import PNG

    guide = app.ctx.cguides.create({'title': 'Route pictures', 'steps': [{'kind': 'text', 'text': 'Look for the entrance'}]})
    path = f"#/guides/mine/{guide['id']}"
    go(page, app, path + '?edit=1')
    with page.expect_file_chooser() as picker:
        page.get_by_role('button', name='Attach picture', exact=True).click()
    picker.value.set_files({'name': 'entrance.png', 'mimeType': 'image/png', 'buffer': PNG})
    attachment = page.get_by_role('dialog', name='Attach a picture')
    attachment.get_by_role('textbox', name='Image description (optional)').fill('Entrance beside the bridge')
    attachment.get_by_role('button', name='Save', exact=True).click()
    expect(page.get_by_role('button', name='Remove picture from step')).to_be_visible()
    page.get_by_role('button', name='Preview Guide widget').click()
    widget = page.get_by_role('dialog', name='Preview Guide widget')
    widget.get_by_role('combobox', name='Mode', exact=True).select_option('expanded')
    picture = widget.get_by_role('img', name='Entrance beside the bridge')
    expect(picture).to_be_visible()
    assert picture.evaluate('(image) => image.decode().then(() => image.naturalWidth)') == 1
    widget.locator('.m-foot').get_by_role('button', name='Close').click()
    assert app.ctx.cguides.get(guide['id'])['steps'][0]['media_id'] is None
    page.get_by_role('button', name='Save', exact=True).click()
    expect(page.get_by_text('Saved', exact=True).last).to_be_visible()
    go(page, app, path)
    expect(page.get_by_role('img', name='Entrance beside the bridge')).to_be_visible()
    step = app.ctx.cguides.get(guide['id'])['steps'][0]
    assert step['id'] == guide['steps'][0]['id']
    assert step['media_label'] == 'Entrance beside the bridge'


def test_note_link_picker_exposes_backlink_on_destination(app, page):
    origin = app.ctx.notes.create({'title': 'Hunt preparation'})
    target = app.ctx.notes.create({'title': 'Hunt route reference'})
    go(page, app, f"#/tools/notes/{origin['id']}")
    page.get_by_role('button', name='Link to…').click()
    picker = page.get_by_role('dialog', name='Link to…')
    picker.get_by_role('combobox').select_option('note')
    expect(picker.get_by_role('option', name='Hunt preparation')).to_have_count(0)
    picker.get_by_role('option', name='Hunt route reference').click()
    destination = page.locator('.note-editor').get_by_role('button', name='Hunt route reference', exact=True)
    destination.click()
    expect(page.locator('.note-title')).to_have_value('Hunt route reference')
    page.get_by_text('Linked from other notes', exact=True).click()
    page.locator('.note-backlinks').get_by_role('button', name='Hunt preparation').click()
    expect(page.locator('.note-title')).to_have_value('Hunt preparation')
    assert app.ctx.notes.get(origin['id'])['links'] == [{'kind': 'note', 'ref': target['id'], 'label': 'Hunt route reference'}]
    assert not app.ctx.notes.get(target['id'])['links']


def test_notes_widget_preview_reads_conflicted_draft_without_a_write(app, page):
    app.ctx.settings.update({'window.notes.mode': 'standard', 'window.workspace.separate_tools': True,
                             'window.notes.panel_size': 'small'})
    note = app.ctx.notes.create({'title': 'Supply list', 'body': 'Saved text', 'tags': ['test']})
    go(page, app, f"#/tools/notes/{note['id']}")
    field = page.locator('.note-body')
    expect(field).to_have_value('Saved text')
    app.ctx.notes.update(note['id'], {'body': 'Saved from the other window'})
    field.fill('**Draft supply list**')
    page.get_by_role('button', name='Keep a copy', exact=True).wait_for()
    writes = []
    page.on('request', lambda request: writes.append(request.method) if request.method != 'GET' else None)
    page.get_by_role('button', name='Preview Notes widget').click()
    preview = page.get_by_role('dialog', name='Preview Notes widget')
    area = preview.locator('.library-workspace-draft')
    modes = preview.get_by_role('combobox', name='Mode', exact=True)
    expect(modes).to_have_value('standard')
    assert area.bounding_box()['width'] == 380
    expect(area.locator('.tiptap[contenteditable=false] strong')).to_have_text('Draft supply list')
    expect(area.get_by_text('Tags', exact=True)).to_be_visible()
    modes.select_option('compact')
    expect(area.get_by_text('Tags', exact=True)).to_have_count(0)
    modes.select_option('expanded')
    expect(area.locator('.notes-pop-expanded')).to_be_visible()
    preview.locator('.m-foot').get_by_role('button', name='Close').click()
    expect(field).to_have_value('**Draft supply list**')
    assert not writes
    assert app.ctx.notes.get(note['id'])['body'] == 'Saved from the other window'
    assert app.ctx.settings.get('window.notes.mode') == 'standard'


def test_notes_local_picture_insert_preview_and_reopen(app, page):
    from tests.test_backup_v2 import PNG

    note = app.ctx.notes.create({'title': 'Hunt pictures', 'body': '**Bridge**\n\n| Item | Count |\n| --- | --- |\n| Ball | 1 |'})
    path = f"#/tools/notes/{note['id']}"
    go(page, app, path)
    field = page.locator('.note-body')
    field.evaluate('(input) => input.setSelectionRange(0, 0)')
    with page.expect_file_chooser() as picker:
        page.get_by_role('button', name='Insert picture', exact=True).click()
    picker.value.set_files({'name': 'bridge.png', 'mimeType': 'image/png', 'buffer': PNG})
    dialog = page.get_by_role('dialog', name='Insert picture')
    dialog.get_by_role('textbox', name='Image description and caption').fill('Bridge [entrance]')
    dialog.get_by_role('button', name='Save', exact=True).click()
    import re
    expect(field).to_have_value(re.compile(r'[\s\S]*\(/media/[a-f0-9]{12}\)[\s\S]*'))
    expect(page.locator('.note-editor').get_by_text('Saved', exact=True)).to_be_visible()
    saved = app.ctx.notes.get(note['id'])['body']
    assert '**Bridge**' in saved and '| Ball | 1 |' in saved
    assert r'![Bridge \[entrance\]](/media/' in saved
    go(page, app, path)
    expect(field).to_have_value(saved)
    page.get_by_role('button', name='Preview', exact=True).click()
    picture = page.locator('.note-preview').get_by_role('img', name='Bridge [entrance]')
    expect(picture).to_be_visible()
    assert picture.evaluate('(image) => image.decode().then(() => image.naturalWidth)') == 1
    expect(page.locator('.note-preview').get_by_role('cell', name='Ball', exact=True)).to_be_visible()
    page.get_by_role('button', name='Preview Notes widget').click()
    widget = page.get_by_role('dialog', name='Preview Notes widget')
    for mode in ('compact', 'standard', 'expanded'):
        widget.get_by_role('combobox', name='Mode', exact=True).select_option(mode)
        expect(widget.get_by_role('img', name='Bridge [entrance]')).to_be_visible()
    widget.locator('.m-foot').get_by_role('button', name='Close').click()
    assert app.ctx.notes.get(note['id'])['body'] == saved


def test_notes_picture_preview_rejects_nonlocal_and_fenced_images(app, page):
    body = '![Remote](https://example.invalid/a.gif)\n\n' + \
        '~~~markdown\n\n![Literal](/media/abcdef123456)\n\n~~~\n\n' + \
        '![Missing](/media/000000000001)'
    note = app.ctx.notes.create({'title': 'Picture boundaries', 'body': body})
    go(page, app, f"#/tools/notes/{note['id']}")
    requests = []
    page.on('request', lambda request: requests.append(request.url))
    page.get_by_role('button', name='Preview', exact=True).click()
    expect(page.locator('.note-preview').get_by_text('Picture unavailable', exact=True)).to_be_visible()
    assert not any('example.invalid' in url or '/media/abcdef123456' in url for url in requests)
    assert app.ctx.notes.get(note['id'])['body'] == body

def test_formatted_media_paste_insert_undo_and_reopen(app, page):
    from tests.test_backup_v2 import PNG
    body = '**Bridge**\n\n![Wash](pokemmo-sprite:479/wash/shiny/animated)\n\nEnd'
    note = app.ctx.notes.create({'title': 'Rich pictures', 'body': body})
    go(page, app, f"#/tools/notes/{note['id']}")
    page.get_by_role('button', name='Formatted editor').click()
    editor = page.get_by_role('textbox', name='Formatted editor')
    expect(editor.locator('.note-sprite-figure img')).to_be_visible()
    editor.press('Control+Home')
    editor.press('Control+z')
    expect(editor.locator('strong')).to_have_text('Bridge')
    editor.evaluate("""el => {
        const data = new DataTransfer();
        data.setData('text/html', '<img src="https://invalid.invalid/p.png">');
        data.setData('text/plain', '路线');
        el.dispatchEvent(new ClipboardEvent('paste', {clipboardData:data, bubbles:true, cancelable:true}));
    }""")
    expect(editor).to_contain_text('路线')
    expect(editor.locator('img[src^=http]')).to_have_count(0)
    with page.expect_file_chooser() as picker:
        page.get_by_role('button', name='Insert picture', exact=True).click()
    picker.value.set_files({'name': 'bridge.png', 'mimeType': 'image/png', 'buffer': PNG})
    page.get_by_role('dialog', name='Insert picture').get_by_role('button', name='Save', exact=True).click()
    image = editor.locator('.note-inline-image')
    expect(image).to_be_visible()
    editor.press('Control+z')
    expect(image).to_have_count(0)
    editor.press('Control+y')
    expect(image).to_be_visible()
    expect(page.locator('.note-editor [aria-live]')).to_have_text('Saved')
    saved = app.ctx.notes.get(note['id'])['body']
    assert '路线' in saved and '![bridge.png](/media/' in saved and body.split('\n\n')[1] in saved
    page.reload()
    page.get_by_role('button', name='Formatted editor').click()
    expect(image).to_be_visible()
    assert image.evaluate('img => img.decode().then(() => img.naturalWidth)') == 1
    expect(editor.locator('.note-sprite-figure img')).to_be_visible()
