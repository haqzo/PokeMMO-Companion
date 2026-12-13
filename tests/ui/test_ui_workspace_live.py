"""Exercise the actual workspace launcher in Chromium with synthetic local API snapshots.
Native widget geometry remains covered by tools/native_workspace_check.py.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect
from tests.ui.test_ui_flows import app, browser, data_dir, page  # noqa: F401

pytestmark = pytest.mark.ui


def test_configurable_live_sources_and_rolling_text(app, page):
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
    expect(page.locator(".ws-name")).to_have_class(re.compile("ws-rolling"))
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
