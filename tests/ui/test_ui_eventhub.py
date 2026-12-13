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
    from playwright.sync_api import expect
    link = rows.nth(0).locator(f'[data-reward-item="{item["id"]}"]')
    expect(link).to_be_visible()
    for index in (1, 2, 3):
        expect(rows.nth(index).locator("[data-reward-item]")).to_have_count(0)
    with page.expect_popup() as popup_info:
        link.click()
    popup = popup_info.value
    try:
        expect(popup.locator(".item-summary-head")).to_be_visible()
        assert popup.url.endswith(f'#/item/{item["id"]}')
        assert page.url.endswith("#/events/qa-event-item-rewards")
        assert "Choose one reward" in placement.inner_text()
    finally:
        popup.close()


def test_event_search_includes_displayed_reward_and_source_wording(app, page, monkeypatch):
    from playwright.sync_api import expect
    event = deepcopy(next(e for e in app.ctx.news.snapshot["events"] if e["id"] == "forum-event-202099"))
    event.update({"id": "qa-search-event", "confirmed_status": "concluded", "title": "Synthetic search event",
                  "prizes": [{"placement": "2nd", "condition": "Choose one reward", "rewards": [
                      {"kind": "rp", "amount": 1500},
                      {"kind": "item", "name": "Ultra Ball", "quantity": 3},
                      {"kind": "other", "text": "Mystery reward source wording",
                       "detail": "Conditional bonus"}
                  ]}]})
    monkeypatch.setitem(app.ctx.news.snapshot, "events", [event])
    go(page, app, "#/events")
    query = page.locator(".eventhub-filters input[type=search]")
    cards = page.locator(".eventhub-card")
    expect(cards).to_have_count(0)
    page.locator('[data-event-filter=archive]').click()
    expect(cards).to_have_count(1)
    for term in ("1500 RP", "3 × Ultra Ball", "Mystery reward", "Conditional bonus",
                 "Choose one reward", "2nd"):
        query.fill(term)
        expect(cards).to_have_count(1)
    query.fill("not a real reward term")
    expect(cards).to_have_count(0)
    query.fill("1500 RP")
    expect(cards).to_have_count(1)
    cards.locator("[data-event-open]").click()
    expect(page.locator(".eventhub-placement")).to_contain_text("1500 RP")


def test_clock_moves_to_archive_without_reload(app, page):
    from playwright.sync_api import expect
    page.add_init_script("Date.now=()=>Date.parse('2026-12-13T17:59:59Z')")
    go(page, app, "#/events")
    clock = page.locator('[data-event-clock="forum-event-202118"]')
    expect(clock).to_contain_text("Catching ends in 00:00:01")
    def resume(stamp):
        page.evaluate("""stamp=>{ Date.now=()=>Date.parse(stamp);
            document.dispatchEvent(new Event('visibilitychange')); }""", stamp)
    resume("2026-12-13T18:00:00Z")
    expect(clock).to_contain_text("Submissions close in 00:10:00")
    resume("2026-12-13T18:10:00Z")
    expect(clock).to_have_count(0)
    page.locator('[data-event-filter="archive"]').click()
    expect(clock).to_contain_text("Ended by schedule")
    page.locator('[data-event-open="forum-event-202118"]').click()
    expect(page.locator(".eventhub-targets")).to_be_visible()
    expect(clock).to_contain_text("Ended by schedule")


def test_home_and_compact_expire_together(app, page):
    from playwright.sync_api import expect
    page.add_init_script("Date.now=()=>Date.parse('2026-12-13T18:09:59Z')")
    go(page, app, "#/home")
    selector = '[data-event-clock="forum-event-202118"]'
    expect(page.locator(".home-events " + selector)).to_contain_text("00:00:01")
    page.evaluate("""async () => {
        const {renderCompact} = await import('./js/pages/events.js');
        const host = document.createElement('section');
        document.body.append(host);
        await renderCompact(host);
    }""")
    expect(page.locator(".eventhub-compact " + selector)).to_contain_text("00:00:01")
    page.evaluate("""() => {Date.now=()=>Date.parse('2026-12-13T18:10:00Z');
        document.dispatchEvent(new Event('visibilitychange'));}""")
    expect(page.locator(selector)).to_have_count(0)
    expect(page.locator('[data-event-clock="forum-event-202184"]')).to_have_count(2)


def test_live_event_feed_refresh_preserves_search_and_updates_compact(app, page, monkeypatch):
    from datetime import datetime, timezone
    import time
    from playwright.sync_api import expect
    from companion.services import event_feed as ef
    from tests.test_timers_news import event_rss, EVENT_PVP_HTML

    checked = datetime.now(timezone.utc).isoformat()
    cache = {"ok": True, "last_ok_at": checked, "items": []}
    monkeypatch.setattr(app.ctx.news, "_event_cache", lambda: cache)
    monkeypatch.setitem(app.ctx.news.snapshot, "events", [])
    page.add_init_script("Date.now=()=>Date.parse('2026-12-13T18:00:00Z')")
    go(page, app, "#/events")
    query = page.locator(".eventhub-filters input[type=search]")
    query.fill("QA live")
    expect(page.locator(".eventhub-card")).to_have_count(0)
    page.evaluate("""async () => {
        const {renderCompact} = await import('./js/pages/events.js');
        const host = document.createElement('section');
        document.body.append(host);
        await renderCompact(host);
    }""")
    deadline = time.monotonic() + 5
    while app.ctx.bus.subscriber_count == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert app.ctx.bus.subscriber_count > 0
    fresh = ef.parse_feed(event_rss(("990602", "[OU] QA live", EVENT_PVP_HTML)), checked, {"pikachu": 25})
    cache["items"] = ef.merge_items([], fresh, checked)
    query.focus()
    app.ctx.bus.publish("news", {"auto": True, "changed": True})
    expect(page.locator(".eventhub-card")).to_have_count(1)
    expect(page.locator(".eventhub-card")).to_contain_text("QA live")
    expect(page.locator(".eventhub-compact-row")).to_contain_text("QA live")
    expect(query).to_have_value("QA live")
    expect(query).to_be_focused()
    postponed = ef.parse_feed(event_rss(("990602", "[Postponed] QA live", EVENT_PVP_HTML)), checked, {"pikachu": 25})
    cache["items"] = ef.merge_items(cache["items"], postponed, checked)
    app.ctx.bus.publish("news", {"auto": True, "changed": True})
    expect(page.locator(".eventhub-card")).to_have_count(0)
    expect(page.locator(".eventhub-compact-row")).to_have_count(0)
    page.locator('[data-event-filter=archive]').click()
    expect(page.locator(".eventhub-card")).to_contain_text("Dates unconfirmed")
    page.locator('[data-event-open="forum-event-990602"]').click()
    expect(page.locator(".eventhub")).to_contain_text("Schedule unconfirmed")



def test_event_feed_auto_setting_refreshes_open_views(app, page, monkeypatch):
    from datetime import datetime, timezone
    from playwright.sync_api import expect

    # Only the local API response is varied; no official source is contacted.
    checked = datetime.now(timezone.utc).isoformat()
    state = {"auto": True}
    original = app.ctx.news.event_feed_status

    def status(*args, **kwargs):
        return {**original(*args, **kwargs), **state, "last_ok_at": checked,
                "ok": True, "stale": False}

    monkeypatch.setattr(app.ctx.news, "event_feed_status", status)
    go(page, app, "#/events")
    expect(page.locator(".eventhub-freshness")).to_contain_text("Official event feed checked")
    page.evaluate("""async () => {
        const {renderCompact} = await import('./js/pages/events.js');
        const host = document.createElement('section');
        document.body.append(host);
        await renderCompact(host);
    }""")
    auto = page.locator('[data-event-feed-auto="off"]')
    expect(auto).to_have_count(0)
    state["auto"] = False
    page.evaluate("""() => document.dispatchEvent(new CustomEvent('settings-changed',
        {detail: {'updates.auto_check': false}}))""")
    expect(auto).to_have_count(2)
    expect(auto.first).to_have_text("Automatic official updates are off")
    expect(page.locator(".eventhub-freshness").first).to_contain_text("Official event feed checked")
    state["auto"] = True
    page.evaluate("""() => document.dispatchEvent(new CustomEvent('settings-changed',
        {detail: {'updates.auto_check': true}}))""")
    expect(auto).to_have_count(0)
