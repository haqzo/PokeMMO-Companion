"""Exercise the actual workspace launcher in Chromium with synthetic local API snapshots.
Native widget geometry remains covered by tools/native_workspace_check.py.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect
from tests.ui.test_ui_flows import app, browser, data_dir, page  # noqa: F401

pytestmark = pytest.mark.ui


def test_configurable_live_sources_and_static_strip(app, page):
    now = datetime.now(timezone.utc)
    event = "QA upcoming official event with a sufficiently long name to require scrolling across the horizontal strip"
    starts = (now + timedelta(hours=2)).isoformat()
    app.ctx.settings.update({
        "app.language": "en", "appearance.ui_scale": 100, "appearance.text_scale": 100,
        "appearance.reduced_motion": False, "window.workspace.orientation": "horizontal",
        "window.workspace.separate_tools": True,
        "window.workspace.toolbar_labels": "icons", "window.workspace.live_glance": False,
        "window.workspace.live_show_reports": False, "window.workspace.live_show_events": True,
        "window.workspace.live_show_market": True, "window.workspace.live_scroll_text": True,
    })
    page.set_viewport_size({"width": 430, "height": 32})
    page.route("**/api/live/current", lambda route: route.fulfill(json={
        "current": [], "now": now.isoformat(), "source": {"enabled": True, "status": "connected"},
    }))
    page.route("**/api/news", lambda route: route.fulfill(json={"events": [{
        "id": "qa-live-event", "title": event, "starts": starts,
        "schedule": [{"code": "upcoming", "phase": "upcoming", "next_transition_at": starts}],
    }]}))
    page.route("**/api/items?lang=*", lambda route: route.fulfill(json={
        "available": True, "items": [{"id": 1138, "name": "QA tracked item", "label": "QA tracked item",
                                      "category": "items", "fav": True}],
    }))
    page.route("**/api/market/hub", lambda route: route.fulfill(json={
        "status": {"enabled": True, "state": "ready"}, "items": {
            "1138": {"state": "price", "price": 1250, "observed_at": int(now.timestamp()),
                     "observation_state": "stale"},
        },
    }))
    market_requests = []
    def block_provider_refresh(route):
        market_requests.append(route.request.url)
        route.fulfill(json={})
    page.route("**/api/market/hub/refresh?**", block_provider_refresh)
    commands = []
    def shell_command(route):
        commands.append(route.request.post_data_json)
        route.fulfill(json={})
    page.route("**/api/shell/command?**", shell_command)
    page.goto(app.url("#/workspace-launcher"))
    ticker = page.locator(".ws-callout")
    expect(ticker).to_have_attribute("data-tool", "events")
    expect(ticker).to_contain_text(event)
    expect(page.locator(".ws-name")).not_to_have_class(re.compile("ws-rolling"))
    ticker.hover()
    page.wait_for_function("() => document.querySelector('.ws-callout').classList.contains('ws-reveal-outside')")
    assert event in (ticker.get_attribute("data-hover-text") or "")
    expect(page.locator(".ws-counts")).to_be_hidden()
    # Keyboard selection works without having to hover or wait for animation.
    ticker.focus()
    ticker.press("ArrowRight")
    expect(ticker).to_have_attribute("data-tool", "market")
    expect(ticker).to_contain_text("QA tracked item")
    expect(ticker).to_contain_text("1,250")
    assert "PokeMMO Hub" in (ticker.get_attribute("aria-label") or "")
    ticker.click()
    assert any(c.get("tool") == "reports" and c.get("hash") == "#/overview" and c.get("action") == "open_popout" for c in commands)
    assert market_requests == []
    # Real settings save, same workspace document, no restart.
    patch = {"window.workspace.live_show_market": False, "appearance.reduced_motion": True}
    app.ctx.settings.update(patch)
    app.ctx.bus.publish("settings", patch)
    expect(ticker).to_have_attribute("data-tool", "events")
    expect(page.locator(".ws-name")).not_to_have_class(re.compile("ws-rolling"))
    patch = {"window.workspace.live_show_events": False}
    app.ctx.settings.update(patch)
    app.ctx.bus.publish("settings", patch)
    expect(ticker).to_contain_text("Choose sources in Settings")
    assert "No recent reports" not in ticker.inner_text()

def test_active_reports_stack_and_expire_in_both_orientations(app, page):
    now = datetime.now(timezone.utc)
    end = (now + timedelta(seconds=5)).isoformat()
    later = (now + timedelta(minutes=10)).isoformat()
    reports = [
        {"id": "alpha-qa", "kind": "alpha", "species_name": "Alpha QA", "status": {"state": "recent", "ends_at": later, "duration_min": 75}},
        {"id": "swarm-one", "kind": "swarm", "species_name": "First swarm", "status": {"state": "recent", "ends_at": end, "duration_min": 20}},
        {"id": "swarm-two", "kind": "swarm", "species_name": "Second swarm", "status": {"state": "recent", "ends_at": later, "duration_min": 20}},
    ]
    app.ctx.settings.update({
        "app.language": "en", "appearance.ui_scale": 100, "appearance.text_scale": 100,
        "window.workspace.separate_tools": True, "window.workspace.orientation": "horizontal",
        "window.workspace.toolbar_labels": "icons", "window.workspace.live_glance": False,
        "window.workspace.live_show_reports": True, "window.workspace.live_filter": "all",
        "window.workspace.live_show_events": False, "window.workspace.live_show_market": False,
    })
    page.set_viewport_size({"width": 640, "height": 36})
    page.route("**/api/live/current", lambda route: route.fulfill(json={
        "current": reports, "now": now.isoformat(), "source": {"enabled": True, "status": "connected"},
    }))
    page.route("**/api/shell/command?**", lambda route: route.fulfill(json={}))
    page.goto(app.url("#/workspace-launcher"))
    rings = page.locator(".ws-rail-report")
    expect(rings).to_have_count(3)
    expect(page.locator(".ws-rail-report[data-kind=alpha]")).to_have_count(1)
    expect(page.locator(".ws-rail-report[data-kind=swarm]")).to_have_count(2)
    assert all(rings.evaluate_all("els=>els.map(e=>!!e.style.getPropertyValue('--remaining')&&!!e.dataset.remaining)"))
    expect(page.locator(".ws-callout")).to_be_visible()
    page.set_viewport_size({"width": 156, "height": 430})
    patch = {"window.workspace.orientation": "vertical", "window.workspace.toolbar_labels": "full"}
    app.ctx.settings.update(patch)
    app.ctx.bus.publish("settings", patch)
    expect(page.locator(".ws-bar")).to_have_attribute("aria-orientation", "vertical")
    expect(page.locator(".ws-rail-report[data-report-id=swarm-one]")).to_have_count(0, timeout=10000)
    expect(rings).to_have_count(2)
    expect(page.locator(".ws-callout")).to_be_visible()


def test_workspace_settings_label_follows_full_mode(app, page):
    app.ctx.settings.update({
        "app.language":"en","window.workspace.separate_tools":True,
        "window.workspace.orientation":"vertical","window.workspace.toolbar_labels":"full",
        "window.workspace.live_show_reports":False,"window.workspace.live_show_events":False,
        "window.workspace.live_show_market":False,
    })
    page.set_viewport_size({"width":184,"height":480})
    commands=[]
    def shell_command(route):
        commands.append(route.request.post_data_json)
        route.fulfill(json={})
    page.route("**/api/shell/command?**",shell_command)
    page.goto(app.url("#/workspace-launcher"))
    gear=page.locator(".ws-settings-button")
    expect(gear.locator(".ws-tool-label")).to_have_text("Settings")
    expect(gear.locator(".ws-tool-label")).to_be_visible()
    gear.click()
    assert any(c.get("action")=="workspace_controls" for c in commands)
    for mode in ("icons","hover","full"):
        patch={"window.workspace.toolbar_labels":mode}
        app.ctx.settings.update(patch)
        app.ctx.bus.publish("settings",patch)
        if mode=="full":
            expect(gear.locator(".ws-tool-label")).to_be_visible()
        else:
            expect(gear.locator(".ws-tool-label")).to_be_hidden()


@pytest.mark.parametrize("language", ["en", "es", "zh"])
@pytest.mark.parametrize("scale", [100, 115])
def test_saved_narrow_bar_with_two_swarms(app, page, language, scale):
    now = datetime.now(timezone.utc)
    reports = [{"id": f"swarm-{i}", "kind": "swarm", "species_name": "Pikachu",
                "status": {"state": "recent", "ends_at": (now + timedelta(minutes=18)).isoformat(),
                           "duration_min": 20}} for i in range(2)]
    app.ctx.settings.update({
        "app.language": language, "window.workspace.launcher_width": 430,
        "window.workspace.separate_tools": True, "window.workspace.orientation": "horizontal",
        "window.workspace.live_show_reports": True, "window.workspace.live_filter": "swarm",
        "window.workspace.toolbar_labels": "hover", "window.workspace.toolbar_scale": scale,
        "window.workspace.live_glance": False,
    })
    page.set_viewport_size({"width": 430, "height": 36 if scale == 100 else 41})
    page.route("**/api/live/current", lambda route: route.fulfill(json={
        "current": reports, "now": now.isoformat(), "source": {"enabled": True, "status": "connected"},
    }))
    page.route("**/api/shell/command?**", lambda route: route.fulfill(json={}))
    page.goto(app.url("#/workspace-launcher"))
    expect(page.locator(".ws-rail-report:visible")).to_have_count(2)
    expect(page.locator(".ws-tools [data-tool]:visible").nth(2)).to_be_visible()
    assert page.locator(".ws-name").bounding_box()["width"] >= 42
    assert page.locator(".ws-bar").evaluate("b => b.scrollWidth <= b.clientWidth + 1")
    gear = page.locator(".ws-settings-button")
    gear.hover()
    expect(gear).to_have_class(re.compile("ws-reveal-outside"))
    assert not gear.get_attribute("title")
    page.locator(".ws-clock").hover()
    expect(gear).not_to_have_class(re.compile("ws-reveal-outside"))


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
@pytest.mark.parametrize("mode", ["icons", "full", "hover"])
def test_visible_shortcut_count_and_all_tools(app, page, orientation, mode):
    pins = ["pokedex", "typechart", "storyline", "notes", "timers", "calculator", "events", "reports", "items", "market"]
    app.ctx.settings.update({"app.language": "en", "window.workspace.separate_tools": True,
        "window.workspace.orientation": orientation, "window.workspace.toolbar_labels": mode,
        "window.workspace.toolbar": pins, "window.workspace.horizontal_shortcut_target": 10,
        "window.workspace.live_glance": False, "window.workspace.live_show_reports": False,
        "window.workspace.live_show_events": False, "window.workspace.live_show_market": False})
    page.set_viewport_size({"width": 2200 if orientation == "horizontal" else 260,
                            "height": 42 if orientation == "horizontal" else 1000})
    commands = []
    def command(route):
        commands.append(route.request.post_data_json)
        route.fulfill(json={})
    page.route("**/api/shell/command?**", command)
    page.goto(app.url("#/workspace-launcher"))
    visible = page.locator(".ws-tools [data-tool]:visible")
    menu = page.locator(".ws-all-tools")
    expect(visible).to_have_count(10)
    expect(menu).to_be_visible()
    expect(menu).to_have_attribute("aria-label", "All Tools")
    if mode == "full":
        expect(menu.locator(".ws-tool-label")).to_be_visible()
    else:
        expect(menu.locator(".ws-tool-label")).to_be_hidden()
    for count in (5, 0, 10):
        patch = {"window.workspace.horizontal_shortcut_target": count}
        app.ctx.settings.update(patch)
        app.ctx.bus.publish("settings", patch)
        expect(visible).to_have_count(count)
        assert visible.evaluate_all("(nodes) => nodes.map(n => n.dataset.tool)") == pins[:count]
        expect(menu).to_be_visible()
    menu.click()
    assert any(cmd.get("action") == "workspace_menu" for cmd in commands)
