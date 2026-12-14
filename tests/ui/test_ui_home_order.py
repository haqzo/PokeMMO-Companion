"""Focused Home order contract using the actual Settings and Home routes."""
import pytest
from playwright.sync_api import expect
from tests.ui.test_ui_flows import app, browser, data_dir, go, page  # noqa: F401

pytestmark = pytest.mark.ui


def assert_order(page, order):
    cards = page.locator(".home-v3 > [data-section]")
    expect(cards).to_have_count(len(order))
    assert cards.evaluate_all("els => els.map(e=>e.dataset.section)") == order
    assert cards.evaluate_all("""els => els.map(e=>e.dataset.section).join(',') ===
      [...els].sort((a,b)=>{const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();
      return Math.abs(x.top-y.top)>2?x.top-y.top:x.left-y.left;}).map(e=>e.dataset.section).join(',')""")
    assert page.locator(".home-page").evaluate("e => e.scrollWidth <= e.clientWidth+1")


def test_independent_widgets_respect_saved_order_and_settings(app, page):
    initial = ["live", "events", "roamers", "quick", "notes"]
    app.ctx.settings.update({"home.sections": initial, "home.sections_schema": 2})
    go(page, app, "#/home")
    for width in (1600, 1100, 820):
        page.set_viewport_size({"width": width, "height": 900})
        assert_order(page, initial)
    assert page.locator(".home-v3 > .home-events").count() == 1
    assert page.locator(".home-v3 > .home-quick").count() == 1
    go(page, app, "#/settings/home")
    quick = page.locator('.home-order-row[data-section="quick"]')
    quick.locator("button").first.click()
    reordered = ["live", "events", "quick", "roamers", "notes"]
    expect(page.locator(".home-order-row:not(.off)")).to_have_count(len(reordered))
    page.wait_for_function("""() => [...document.querySelectorAll('.home-order-row:not(.off)')]
        .map(e=>e.dataset.section).join(',') === 'live,events,quick,roamers,notes'""")
    assert app.ctx.settings.get("home.sections") == reordered
    go(page, app, "#/home")
    assert_order(page, reordered)
    go(page, app, "#/settings/home")
    page.locator('.home-order-row[data-section="events"] input').uncheck()
    page.wait_for_function("() => document.querySelector('.home-order-row[data-section=events]').classList.contains('off')")
    go(page, app, "#/home")
    assert_order(page, ["live", "quick", "roamers", "notes"])
    assert page.locator(".home-events").count() == 0


def test_pack_rows_does_not_backfill_or_overflow(app, page):
    go(page, app, "#/home")
    result = page.evaluate("""async () => {
      const {packRows}=await import('/js/pages/home.js');
      return packRows([['a','a'],['b','b'],['c','c'],['d','d']], {a:8,b:7,c:4,d:1});
    }""")
    assert result == [["a",12],["b",7],["c",4],["d",1]]

def test_updated_home_default_and_legacy_order(app, page):
    old = ["personal", "live", "roamers", "update", "news", "events", "quick"]
    expected = ["personal", "roamers", "live", "update", "news", "quick", "events"]
    app.ctx.settings.update({"home.sections": old, "home.sections_schema": 2})
    go(page, app, "#/home")
    page.set_viewport_size({"width": 1600, "height": 900})
    assert_order(page, expected)
    widths = page.locator(".home-v3 > [data-section]").evaluate_all(
        "els => Object.fromEntries(els.map(e=>[e.dataset.section,e.getBoundingClientRect().width]))")
    assert abs(widths["live"] - widths["update"]) <= 2
    assert abs(widths["roamers"] - widths["news"]) <= 2
    assert abs(widths["quick"] - widths["news"]) <= 2
    assert abs(widths["events"] - widths["update"]) <= 2
    roamers = page.locator("[data-section=roamers]").bounding_box()
    live = page.locator("[data-section=live]").bounding_box()
    assert roamers["x"] < live["x"] and abs(roamers["y"]-live["y"]) <= 2
    quick = page.locator("[data-section=quick]").bounding_box()
    events = page.locator("[data-section=events]").bounding_box()
    assert quick["x"] < events["x"] and abs(quick["y"]-events["y"]) <= 2



def test_explicit_previous_home_order_is_not_migrated_again(app, page):
    expected = ["personal", "roamers", "live", "update", "news", "quick", "events"]
    custom = ["personal", "live", "roamers", "update", "news", "quick", "events"]
    app.ctx.settings.update({"home.sections": expected, "home.sections_schema": 2})
    go(page, app, "#/settings/home")
    page.locator(".home-order-row[data-section=roamers] button").last.click()
    page.wait_for_function("() => !document.querySelector(\'.home-order[aria-busy=true]\') && [...document.querySelectorAll(\'.home-order-row:not(.off)\')][1]?.dataset.section===\'live\'")
    assert app.ctx.settings.get("home.sections") == custom
    assert app.ctx.settings.get("home.sections_schema") == 3
    go(page, app, "#/home")
    assert_order(page, custom)
    go(page, app, "#/settings/home")
    page.locator(".home-order-row[data-section=roamers] button").first.click()
    page.wait_for_function("() => !document.querySelector(\'.home-order[aria-busy=true]\') && [...document.querySelectorAll(\'.home-order-row:not(.off)\')][1]?.dataset.section===\'roamers\'")
    assert app.ctx.settings.get("home.sections") == expected
