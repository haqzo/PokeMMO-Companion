"""Read-only connected account interactions through real browser-mode UI; provider boundary is synthetic."""
import pytest
from tests.ui.test_ui_flows import app, browser, data_dir, go, page  # noqa: F401
from companion.services import shinyboard as sb
from tests.test_shinyboard import provider
pytestmark = pytest.mark.ui


def test_connected_character_and_goal_context(app, page, monkeypatch):
    def fixture(key, suffix):
        data = provider(key, suffix)
        if suffix.startswith("/shinies?"):
            data["data"][0]["variant"] = "male"
        if suffix == "/goals":
            data["data"][0]["targets"] = [{"pokemon": "Eevee", "completed": False}]
            data["data"].append({"id": 7, "name": "Unknown progress", "targets": []})
        if suffix == "/hunts":
            data["data"] += [{"id": n, "pokemon": "Pikachu", "status": "active", "encounters": n} for n in range(10, 70)]
        return data
    monkeypatch.setattr(sb, "request_json", fixture)
    app.ctx.shinyboard.connect("test-key-not-real")
    try:
        go(page, app, "#/collection/shinies?character=99999")
        select = page.locator("[data-board-character-filter]")
        select.wait_for()
        assert select.input_value() == "99999"
        assert page.locator(".board-catch").count() == 0
        select.select_option("5")
        assert page.locator(".board-catch").count() == 2
        assert page.locator(".board-catch").get_by_role("button", name="Pokédex").count() == 2
        go(page, app, "#/collection/hunts")
        rows = page.locator(".board-hunt-row")
        rows.first.wait_for()
        assert rows.count() == 48
        page.locator(".board-hunt-pager").get_by_role("button", name="Next").click()
        assert rows.count() == 13
        page.locator(".board-hunt-filters input").fill("Eevee")
        assert rows.count() == 1
        assert page.locator(".board-goal-row").count() == 2
        assert page.get_by_text("Progress unavailable", exact=True).count() == 1
        go(page, app, "#/pokedex/133?tab=summary")
        page.locator(".board-summary").get_by_role("button", name="Goals").click()
        page.locator(".board-goal-target").wait_for()
        assert "goalSpecies=Eevee" in page.url
        assert page.locator(".board-goal-row").count() == 1
        page.locator(".board-goal-target").get_by_role("button", name="Pokédex").click()
        page.wait_for_selector(".board-summary")
        assert "#/pokedex/133" in page.url
    finally:
        app.ctx.shinyboard.disconnect()


def test_failed_refresh_redraws_connected_state(app, page, monkeypatch):
    monkeypatch.setattr(sb, "request_json", provider)
    app.ctx.shinyboard.connect("test-key-not-real")
    try:
        go(page, app, "#/profile")
        page.locator(".profile-connection").get_by_role("button", name="Refresh", exact=True).wait_for()
        def revoked(*args):
            raise sb.BoardError("invalid_key")
        monkeypatch.setattr(sb, "request_json", revoked)
        page.locator(".profile-connection").get_by_role("button", name="Refresh", exact=True).click()
        page.locator(".profile-connection").get_by_text("Invalid or expired API key.", exact=False).first.wait_for()
        assert not app.ctx.shinyboard.snapshot()["authorized"]
        assert "Cached" in page.locator(".profile-hero").inner_text()
        assert page.locator(".profile-connection").get_by_role("button", name="Refresh", exact=True).count() == 0
    finally:
        app.ctx.shinyboard.disconnect()



def test_provider_community_links_use_original_public_services(app, page):
    go(page, app, "#/profile")
    card = page.locator(".board-community-links")
    card.wait_for()
    expected = {"https://shinyboard.net/teams/browse", "https://shinyboard.net/leaderboards",
                "https://www.shinyboard.net/shiny-wars"}
    assert set(card.locator("a").evaluate_all("(links) => links.map(a => a.href)")) == expected
    assert card.locator("a[target=_blank][rel='noopener noreferrer']").count() == 3


def test_first_run_uses_canonical_connections_and_persists_dismissal(app, page, monkeypatch):
    from playwright.sync_api import expect
    monkeypatch.setattr(sb, "request_json", provider)
    app.ctx.shinyboard.disconnect()
    app.ctx.settings.update({"app.onboarded": False, "live.ntfy.enabled": False})
    try:
        go(page, app, "#/home")
        welcome = page.locator(".get-started")
        expect(welcome.locator("[data-welcome-board]")).to_have_attribute("data-welcome-board", "local")
        expect(welcome.get_by_text("Alphapedia · Alpha & Swarm alerts", exact=True)).to_be_visible()
        welcome.get_by_role("button", name="Connect ShinyBoard").click()
        expect(page.locator(".profile-connection")).to_be_visible()
        app.ctx.shinyboard.connect("test-key-not-real")
        go(page, app, "#/home")
        expect(welcome.locator("[data-welcome-board]")).to_have_attribute("data-welcome-board", "connected")
        expect(welcome.locator("[data-welcome-board]")).to_contain_text("QA Trainer")
        def revoked(*args):
            raise sb.BoardError("invalid_key")
        monkeypatch.setattr(sb, "request_json", revoked)
        welcome.locator("[data-welcome-board]").locator("xpath=ancestor::div[contains(concat(' ',normalize-space(@class),' '),' gs-step ')][1]").get_by_role("button").click()
        connection = page.locator(".profile-connection")
        connection.get_by_role("button", name="Refresh", exact=True).click()
        connection.get_by_text("Invalid or expired API key.", exact=False).first.wait_for()
        assert not app.ctx.shinyboard.snapshot()["authorized"]
        go(page, app, "#/home")
        expect(welcome.locator("[data-welcome-board]")).to_have_attribute("data-welcome-board", "cached")
        welcome.get_by_role("button", name="Done — hide setup").click()
        expect(welcome).to_have_count(0)
        assert app.ctx.settings.get("app.onboarded") is True
        page.reload()
        expect(page.locator(".home-v3")).to_be_visible()
        expect(welcome).to_have_count(0)
        assert app.ctx.settings.get("live.ntfy.enabled") is False
    finally:
        app.ctx.shinyboard.disconnect()
        app.ctx.settings.update({"app.onboarded": True})


def test_my_pokemon_unified_read_only_sources(app, page, monkeypatch):
    monkeypatch.setattr(sb, "request_json", provider)
    app.ctx.shinyboard.connect("test-key-not-real")
    try:
        go(page, app, "#/collection")
        cards=page.locator(".box-grid .board-catch")
        cards.first.wait_for()
        assert cards.count()==2
        assert len(set(cards.evaluate_all("(nodes)=>nodes.map(n=>n.dataset.collectionKey)")))==2
        assert page.get_by_role("tab",name="Shinies",exact=True).count()==0
        page.locator("[data-collection-source-filter]").select_option("local")
        assert cards.count()==0
        page.locator("[data-collection-source-filter]").select_option("board")
        assert cards.count()==2
        go(page, app, "#/collection/shinies?character=5&species=Pikachu&status=owned")
        cards.first.wait_for()
        assert cards.count()==2
    finally:
        app.ctx.shinyboard.disconnect()


def test_showcase_picker_selects_provider_without_local_import(app, page, monkeypatch):
    monkeypatch.setattr(sb, "request_json", provider)
    app.ctx.shinyboard.connect("test-key-not-real")
    before=len(app.ctx.box.list())
    try:
        go(page, app, "#/collection/showcases")
        page.locator(".collection-head").get_by_role("button", name="New").click()
        picker=page.locator(".showcase-picker")
        choice=picker.locator('[data-showcase-board="sb:8:1"]')
        choice.wait_for()
        choice.check()
        page.locator(".sc-preview .sc-item").first.wait_for()
        page.reload()
        choice.wait_for()
        assert choice.is_checked()
        assert len(app.ctx.box.list())==before
        picker.get_by_role("button", name="Close",exact=True).click()
        assert not picker.is_visible()
        page.locator('[aria-controls="showcase-collection-picker"]').click()
        assert picker.is_visible()
    finally:
        app.ctx.shinyboard.disconnect()


@pytest.mark.parametrize("language", ["en", "es", "zh"])
def test_existing_showcase_picker_hit_targets(app, page, monkeypatch, language):
    from playwright.sync_api import expect

    monkeypatch.setattr(sb, "request_json", provider)
    app.ctx.shinyboard.connect("test-key-not-real")
    original = app.ctx.settings.all()
    sc = app.ctx.showcases.save({"name": "Picker QA", "entries": ["sb:8:1"]})
    prefs = ("app.language", "appearance.sidebar", "appearance.text_scale")
    try:
        for sidebar, scale in (("icons", 100), ("full", 125)):
            app.ctx.settings.update(dict(zip(prefs, (language, sidebar, scale))))
            page.goto(app.url("#/collection/showcases/" + sc["id"]))
            page.reload()
            picker = page.locator(".showcase-picker")
            search = picker.get_by_role("searchbox")
            chosen = picker.locator('[data-showcase-board="sb:8:1"]')
            expect(chosen).to_be_checked()
            for width in (760, 780, 781, 800, 860, 900, 980, 1100, 1280):
                page.set_viewport_size({"width": width, "height": 740})
                search.click(timeout=3000)
                expect(search).to_be_focused()
                search.fill("Pika")
                chosen.click(trial=True, timeout=3000)
                assert picker.evaluate("""p => {
                    const a = p.getBoundingClientRect(), b = p.nextElementSibling.getBoundingClientRect();
                    return a.width >= 180 && (a.right <= b.left || a.bottom <= b.top);
                }"""), (language, sidebar, width)
            page.set_viewport_size({"width": 800, "height": 740})
            toggle = page.locator('[aria-controls="showcase-collection-picker"]')
            toggle.click()
            expect(picker).to_be_hidden()
            toggle.click()
            chosen.uncheck()
            expect(page.locator(".sc-preview .sc-item")).to_have_count(0)
            chosen.check()
            expect(page.locator(".sc-preview .sc-item")).to_have_count(1)
    finally:
        app.ctx.settings.update({key: original[key] for key in prefs})
        app.ctx.shinyboard.disconnect()
