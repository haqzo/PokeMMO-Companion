"""Deterministic actual Item Library/Connections and independent browser view.

No live Hub calls: only the HTTP transport boundary is replaced.
"""
import time
import pytest
from tests.ui.test_ui_flows import Running,browser,page,pw,go
from companion.services import market

pytestmark=pytest.mark.ui

@pytest.fixture
def hub(tmp_path,monkeypatch):
    calls=[]
    def fetch():
        calls.append(1)
        now=int(time.time())
        return [{"item_id":5154,"tradable":True,"price":1250,"listings":12,"quantity":80,"last_updated":now-3600},
                {"item_id":5004,"tradable":True,"price":200,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5229,"tradable":False,"price":0,"listings":0,"quantity":0,"last_updated":now-3600},
                *[{"item_id":i,"tradable":True,"price":4000,"listings":5,"quantity":50,"last_updated":[2024,2,13,0,0]} for i in range(5289,5295)]]
    monkeypatch.setattr(market,"fetch_snapshot",fetch)
    app=Running(tmp_path)
    app.ctx.settings.update({"app.onboarded":True,"app.language":"en","live.ntfy.enabled":False,
        "app_updates.auto_check":False,"updates.auto_check":False,"reference.auto_update":False})
    try:yield app,calls
    finally:app.stop()

def test_hub_item_library_connection_and_shared_views(hub,page,browser):
    app,calls=hub
    go(page,app,"#/tools/items/1138")
    pw.expect(page.locator(".hub-market")).to_be_hidden()
    assert not calls
    assert not app.ctx.settings.get("market.hub.enabled")
    go(page,app,"#/settings/sources")
    page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").check()
    pw.expect(page.locator(".hub-connection-status")).to_have_text("Snapshot available")
    assert app.ctx.settings.get("market.hub.enabled") and len(calls)==1
    assert page.locator('.hub-connection a[href="https://pokemmohub.com/"]').count()==1
    go(page,app,"#/tools/items")
    page.get_by_role("searchbox",name="Search items").fill("Leppa Berry")
    tile=page.locator('.item-tile[data-id="1138"]')
    pw.expect(tile.locator(".it-market")).to_contain_text("1,250")
    tile.click()
    pw.expect(page.get_by_role("dialog",name="Item summary")).to_be_visible()
    pw.expect(page.locator(".item-library-page")).to_have_attribute("inert","")
    card=page.locator(".hub-market")
    pw.expect(card.locator(".hub-price")).to_contain_text("1,250")
    pw.expect(card.locator(".hub-observation")).to_contain_text("Observed:")
    pw.expect(card.locator(".hub-supply")).to_contain_text("80 units listed")
    assert card.locator('a[href="https://pokemmohub.com/"]').count()==1
    estimate=card.get_by_role("spinbutton",name="Estimate quantity")
    estimate.fill("3")
    pw.expect(card.locator(".hub-estimate-total")).to_have_text("¥3,750")
    estimate.fill("0")
    pw.expect(card.locator(".hub-estimate-total")).to_have_text("¥0")
    assert app.ctx.items.detail(1138,app.ctx.dex)["qty"] is None
    page.keyboard.press("Escape")
    pw.expect(page.get_by_role("dialog",name="Item summary")).to_have_count(0)
    pw.expect(page.get_by_role("searchbox",name="Search items")).to_have_value("Leppa Berry")
    pw.expect(tile).to_be_focused()
    tile.click()
    pw.expect(page.get_by_role("dialog",name="Item summary")).to_be_visible()
    pw.expect(page.locator(".hub-price")).to_contain_text("1,250")
    pop=browser.new_page(viewport={"width":390,"height":420})
    try:
        pop.goto(app.srv.url("#/item/1138",popout="items",mode="standard"))
        pw.expect(pop.locator(".hub-price")).to_contain_text("1,250")
        assert len(calls)==1
        go(page,app,"#/tools/items/1132")
        pw.expect(page.locator(".hub-price")).to_have_text("No verified market mapping")
        go(page,app,"#/settings/sources")
        page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").uncheck()
        pw.expect(pop.locator(".hub-market")).to_be_hidden()
        assert len(calls)==1
        page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").check()
        pw.expect(pop.locator(".hub-price")).to_contain_text("1,250")
        assert len(calls)==1
        assert not page.errors
    finally:pop.close()


def test_breeding_material_reference_does_not_change_plan(hub,page):
    app,calls=hub
    app.ctx.settings.update({"market.hub.enabled":True})
    go(page,app,"#/tools/breeding?tab=plan&plan=__new")
    comparison=page.locator(".hub-breeding")
    pw.expect(comparison).to_be_visible()
    assert not calls
    price=page.locator(".table input[type=number]").first
    pw.expect(price).to_be_visible()
    price.fill("12345")
    comparison.locator("summary").click()
    pw.expect(comparison.locator(".hub-breeding-total")).to_contain_text("¥")
    pw.expect(comparison).to_contain_text("2024-02-13")
    pw.expect(comparison).to_contain_text("Some observations are old")
    pw.expect(price).to_have_value("12345")
    assert len(calls)==1
    assert not page.errors


def test_market_hub_search_sort_favourite_and_shared_widget(hub,page,browser):
    app,calls=hub
    go(page,app,"#/tools/market")
    pw.expect(page.locator(".hub-dashboard-status")).to_have_text("Off")
    assert not calls
    go(page,app,"#/settings/sources")
    page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").check()
    pw.expect(page.locator(".hub-connection-status")).to_have_text("Snapshot available")
    go(page,app,"#/tools/market")
    pw.expect(page.locator(".hub-dashboard-price-count")).to_have_text("8")
    page.get_by_role("combobox",name="Sort",exact=True).select_option("high")
    pw.expect(page.locator(".hub-dashboard-item").first.locator(".hub-dashboard-price")).to_contain_text("4,000")
    search=page.get_by_role("searchbox",name="Search market items")
    search.fill("Leppa Berry")
    row=page.locator('.hub-dashboard-item[data-id="1138"]')
    pw.expect(row.locator(".hub-dashboard-price")).to_have_text("≈ ¥1,250")
    pw.expect(page.locator(".hub-dashboard-item")).to_have_count(1)
    row.click()
    pw.expect(page.get_by_role("dialog",name="Item summary")).to_be_visible()
    pw.expect(page.locator(".hub-price")).to_contain_text("1,250")
    page.locator(".item-summary-dialog .fav-btn").click()
    pw.expect(page.locator(".item-summary-dialog .fav-btn")).to_have_attribute("aria-pressed","true")
    page.keyboard.press("Escape")
    pw.expect(search).to_have_value("Leppa Berry")
    page.locator(".hub-dashboard-fav").click()
    pw.expect(row).to_be_visible()
    pop=browser.new_page(viewport={"width":430,"height":460})
    try:
        pop.goto(app.srv.url("#/",popout="market",mode="standard"))
        pop.get_by_role("searchbox",name="Search market items").fill("Leppa")
        pw.expect(pop.locator('.hub-dashboard-item[data-id="1138"] .hub-dashboard-price')).to_have_text("≈ ¥1,250")
        pop.locator('.hub-dashboard-item[data-id="1138"]').click()
        pw.expect(pop.locator(".hub-price")).to_contain_text("1,250")
        assert len(calls)==1
        go(page,app,"#/settings/sources")
        page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").uncheck()
        pw.expect(pop.locator(".hub-market")).to_be_hidden()
        assert len(calls)==1
        assert not page.errors
    finally:pop.close()

