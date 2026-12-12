"""UI: Tools › Timers and the Home news/alignment fixes. (Built-in maps: tests/ui/test_ui_builtin_maps.py.)"""
import json
import sys
import time
from pathlib import Path

import pytest

from tests.ui.test_ui_flows import DUMPS, app, browser, data_dir, go, page  # noqa: F401  (fixtures)


pytestmark = pytest.mark.ui
needs_dumps = pytest.mark.skipif(not DUMPS, reason="needs POKEMMO_DUMPS_DIR")


def _until(page, js, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if page.evaluate(js):
            return True
        page.wait_for_timeout(100)
    raise AssertionError("condition not met: " + js)


# ---------------------------------------------------------------- timers
def test_timers_page_start_pause_and_completion_sound_once(app, browser):  # noqa: F811
    ctx1 = browser.new_context(viewport={"width": 1280, "height": 800})
    a = ctx1.new_page()
    a.goto(app.url("#/tools/timers"))
    a.wait_for_selector(".tm-presets button")
    b = ctx1.new_page()                      # a second window (e.g. the Timers popout)
    b.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=timers&mode=compact&shell=browser#/")
    b.wait_for_selector(".tm-wrap")
    for pg in (a, b):
        pg.mouse.click(5, 5)                 # browsers allow audio only after a click in the window
    a.locator("input[aria-label='New timer name']").fill("Test egg")
    a.locator("input[aria-label=Minutes]").fill("0")
    a.locator("input[aria-label=Seconds]").fill("2")
    a.get_by_role("button", name="Add & start").click()
    card = a.locator(".tm-card", has_text="Test egg")
    card.wait_for()
    assert card.get_attribute("data-state") == "running"
    b.locator(".tm-card", has_text="Test egg").wait_for()        # the popout follows
    # completion is detected by the backend (no page needs to stay open); tick it like the background thread does
    t0 = time.time()
    while time.time() - t0 < 6 and not any(t["state"] == "done" for t in app.ctx.timers.list()["timers"]):
        app.ctx.timers.tick()
        time.sleep(0.1)
    _until(a, "document.querySelector('.tm-card[data-state=done]') !== null")
    a.wait_for_selector(".toast", timeout=5000)
    assert "Timer finished: Test egg" in a.locator(".toast").first.inner_text()
    a.wait_for_timeout(600)
    chimes = a.evaluate("window.__timerChimes || 0") + b.evaluate("window.__timerChimes || 0")
    assert chimes == 1                                        # one window plays, never both
    # keyboard: Space toggles, R resets
    c = a.locator(".tm-card", has_text="Test egg")
    c.focus()
    a.keyboard.press("r")
    _until(a, "document.querySelector('.tm-card[data-state=idle]') !== null")
    a.locator(".tm-card[data-state=idle]").focus()
    a.keyboard.press(" ")
    _until(a, "document.querySelector('.tm-card[data-state=running]') !== null")
    a.locator(".tm-card[data-state=running]").get_by_role("button", name="Pause").click()
    _until(a, "document.querySelector('.tm-card[data-state=paused]') !== null")
    # leaving the page and coming back keeps the state (it lives in the backend)
    a.goto(app.url("#/home")); a.goto(app.url("#/tools/timers"))
    a.wait_for_selector(".tm-card[data-state=paused]")
    for t in app.ctx.timers.list()["timers"]:
        app.ctx.timers.delete(t["id"])
    ctx1.close()


def test_timers_in_tools_and_quick_access(app, page):
    go(page, app, "#/tools")
    page.get_by_text("Timers", exact=True).first.click()
    page.wait_for_selector(".tm-wrap")
    page.get_by_role("button", name="Pin to sidebar").click()
    _until(page, "[...document.querySelectorAll('.quick a, .quick button, nav *')].some(e => e.textContent.trim() === 'Timers')")
    assert any(q.get("id") == "timers" for q in app.ctx.settings.get("nav.quick_access"))


# ---------------------------------------------------------------- Home
def test_home_news_window_and_responsive_widgets(app, page):
    previous = {key: app.ctx.settings.get(key) for key in ("home.sections", "home.sections_schema")}
    app.ctx.settings.update({"home.sections": ["update", "news", "events"], "home.sections_schema": 2})
    page.set_viewport_size({"width": 1500, "height": 1000})
    try:
        go(page, app, "#/home")
        news = page.locator(".home-news")
        news.wait_for()
        assert "published in the last 90 days" in news.inner_text()
        assert "Black 2 / White 2 expansion" not in news.inner_text()
        events = page.locator(".home-events").inner_text()
        assert "Halloween 2026" not in events and "Concluded" not in events
        update = page.locator(".home-update")
        left, right = update.bounding_box(), news.bounding_box()
        assert abs(left["y"] - right["y"]) <= 2 and left["x"] + left["width"] <= right["x"]
        foot = update.locator(".update-foot").bounding_box()
        assert (left["y"] + left["height"]) - (foot["y"] + foot["height"]) < 30
        page.set_viewport_size({"width": 900, "height": 1000})
        left, right = update.bounding_box(), news.bounding_box()
        assert right["y"] >= left["y"] + left["height"] - 1
        assert not page.errors
    finally:
        app.ctx.settings.update(previous)


def test_saved_calculations_shared_and_reused(app, browser):
    ctx = browser.new_context()
    a, b = ctx.new_page(), ctx.new_page()
    try:
        a.goto(app.url("#/tools/calculator"))
        b.goto(app.srv.base_url + f"?token={app.ctx.token}&popout=calculator&mode=standard&shell=browser#/")
        b.wait_for_selector(".calc-save")
        for key in ["C","2","+","3","="]:
            a.locator(".calc-key").filter(has_text=__import__("re").compile("^"+__import__("re").escape(key)+"$")).click()
        a.locator(".calc-save").click()
        a.locator(".calc-saved[open] .calc-recall",has_text="2 + 3 =").wait_for()
        b.locator(".calc-saved summary").click()
        saved=b.locator(".calc-recall",has_text="2 + 3 =")
        saved.wait_for(); saved.click()
        assert b.locator(".calc-out").inner_text()=="5"
        a.locator(".calc-saved-row",has_text="2 + 3 =").locator("button").last.click()
        b.locator(".calc-recall",has_text="2 + 3 =").wait_for(state="detached")
    finally:
        ctx.close()
