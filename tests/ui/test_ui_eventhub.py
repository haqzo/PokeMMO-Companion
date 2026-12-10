"""Event Hub UI regression: source records remain unchanged; item fixtures are synthetic."""
from copy import deepcopy
import pytest
from tests.ui.test_ui_flows import app, browser, data_dir, go, page  # noqa: F401

pytestmark = pytest.mark.ui


def test_event_reward_item_icon_exact_match_and_unknown_fallback(app, page, monkeypatch):
    items = app.ctx.items.listing()["items"]
    named = [i for i in items if i["name"] == "Ultra Ball" and i.get("icon")]
    assert len(named) == 1, "Expected the existing Ultra Ball item artwork"
    item = named[0]
    event = deepcopy(next(e for e in app.ctx.news.snapshot["events"] if e["id"] == "forum-event-202099"))
    event["id"] = "qa-event-item-rewards"
    event["title"] = "Synthetic QA event"
    event["prizes"] = [{"placement": "1st", "condition": "Choose one reward", "rewards": [
        {"kind": "item", "name": item["name"], "item_id": item["id"], "quantity": 3},
        {"kind": "item", "name": "Unmapped QA reward", "quantity": 2},
        {"kind": "item", "name": item["name"], "item_id": -999, "quantity": 1},
        {"kind": "other", "text": "Source wording retained"},
    ]}]
    monkeypatch.setitem(app.ctx.news.snapshot, "events", [event])
    go(page, app, "#/events/qa-event-item-rewards")
    placement = page.locator(".eventhub-placement")
    placement.wait_for()
    rows = placement.locator(".eventhub-reward")
    assert rows.count() == 4
    assert "Choose one reward" in placement.inner_text()
    assert "3 × Ultra Ball" in rows.nth(0).inner_text()
    art = rows.nth(0).locator("img.eventhub-item-icon")
    assert art.get_attribute("src") == item["icon"]
    assert "2 × Unmapped QA reward" in rows.nth(1).inner_text()
    assert rows.nth(1).locator("img").count() == 0
    assert rows.nth(2).locator("img").count() == 0
    assert "Source wording retained" in rows.nth(3).inner_text()
