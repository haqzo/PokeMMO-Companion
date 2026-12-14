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
                {"item_id":5002,"tradable":True,"price":1200,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5003,"tradable":True,"price":600,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5215,"tradable":True,"price":3000,"listings":6,"quantity":30,"last_updated":[2024,2,13,0,0]},
                {"item_id":5229,"tradable":False,"price":0,"listings":0,"quantity":0,"last_updated":now-3600},
                *[{"item_id":i,"tradable":True,"price":4000,"listings":5,"quantity":50,"last_updated":[2024,2,13,0,0]} for i in range(5289,5295)]]
    monkeypatch.setattr(market,"fetch_snapshot",fetch)
    app=Running(tmp_path)
    app.ctx.market.history._fetcher=lambda pid,metric: []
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
    assert not page.locator(".page").evaluate("e => [...e.childNodes].some(n => n.nodeType===3 && n.textContent.trim()==='null')")
    assert not calls
    go(page,app,"#/settings/sources")
    page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").check()
    pw.expect(page.locator(".hub-connection-status")).to_have_text("Snapshot available")
    go(page,app,"#/tools/market")
    pw.expect(page.locator(".hub-dashboard-price-count")).to_have_text("11")
    page.get_by_role("combobox",name="Sort",exact=True).select_option("high")
    pw.expect(page.locator(".hub-dashboard-item").first.locator(".hub-dashboard-price")).to_contain_text("4,000")
    search=page.get_by_role("searchbox",name="Search market items")
    search.fill("Leppa Berry")
    row=page.locator('.hub-dashboard-item[data-id="1138"]')
    pw.expect(row.locator(".hub-dashboard-price")).to_have_text("≈ ¥1,250")
    pw.expect(page.locator(".hub-dashboard-item")).to_have_count(1)
    row.click()
    pw.expect(page.locator(".hub-dashboard-preview .hub-history")).to_be_visible()
    page.locator('[data-market-summary="1138"]').click()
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



def test_gameplay_market_references_are_lazy_and_preserve_calculator(hub,page):
    import re
    app,calls=hub
    app.ctx.settings.update({"market.hub.enabled":True})
    go(page,app,"#/tools/catch")
    comparison=page.locator(".hub-gameplay-catch")
    pw.expect(comparison).to_be_hidden()
    picker=page.locator("input[list]")
    picker.fill("Pikachu")
    picker.press("Tab")
    pw.expect(comparison).to_be_visible()
    assert not calls
    comparison.locator("summary").click()
    poke=comparison.locator('[data-market-key="poke"]')
    pw.expect(poke.locator(".hub-gameplay-price")).to_have_text("≈ ¥200")
    calcrow=page.locator("table").first.locator("tbody tr").filter(has=page.get_by_text("Poké Ball",exact=True))
    for index,key in [(3,"90"),(4,"99")]:
        count=int(re.search(r"[0-9][0-9,]*",calcrow.locator("td").nth(index).inner_text()).group().replace(",",""))
        pw.expect(poke.locator(".hub-gameplay-"+key)).to_have_text(f"≈ ¥{count*200:,}")
    pw.expect(comparison.locator('[data-market-key="master"] .hub-gameplay-observation')).to_have_text("No verified market mapping")
    pw.expect(comparison.locator('[data-market-key="net"] .hub-gameplay-90')).to_have_text("—")
    with page.expect_popup() as popup_info:
        poke.get_by_role("button",name="Poké Ball",exact=True).click()
    popup=popup_info.value
    try:
        pw.expect(popup.locator(".hub-price")).to_contain_text("200")
    finally:
        popup.close()
    pw.expect(picker).to_have_value("Pikachu")
    assert len(calls)==1
    go(page,app,"#/tools/ev")
    training=page.locator(".hub-gameplay-training")
    pw.expect(training).to_be_visible()
    checkbox=page.locator('.main .page input[type="checkbox"]').first
    checkbox.check()
    training.locator("summary").click()
    pw.expect(training.locator(".hub-gameplay-price")).to_have_text("≈ ¥3,000")
    pw.expect(training.locator(".hub-gameplay-observation")).to_contain_text("2024-02-13")
    pw.expect(checkbox).to_be_checked()
    assert len(calls)==1
    # Exercise the real settings PATCH and cross-window event, rather than
    # mutating storage directly (which intentionally emits no runtime event).
    settings=page.context.new_page()
    try:
        go(settings,app,"#/settings/sources")
        settings.get_by_role("checkbox",name="Enable PokeMMO Hub market references").uncheck()
        pw.expect(training).to_be_hidden()
        pw.expect(checkbox).to_be_checked()
        assert len(calls)==1
        assert not page.errors
    finally:
        settings.close()


def test_home_watchlist_is_optional_shared_and_cache_only(hub,page):
    app,calls=hub
    app.ctx.items.set_user(1138,favourite=True)
    go(page,app,"#/home")
    pw.expect(page.locator(".home-market")).to_have_count(0)
    assert not calls
    go(page,app,"#/settings/home")
    option=page.locator('.home-order-row[data-section="market"] input')
    option.check()
    pw.expect(page.locator('.home-order-row[data-section="market"]')).not_to_have_class("home-order-row off")
    go(page,app,"#/home")
    card=page.locator(".home-market")
    row=card.locator('[data-home-market-item="1138"]')
    pw.expect(row).to_contain_text("Leppa Berry")
    pw.expect(card.locator(".home-market-status")).to_have_text("Off")
    assert not calls
    settings=page.context.new_page()
    try:
        go(settings,app,"#/settings/sources")
        enable=settings.get_by_role("checkbox",name="Enable PokeMMO Hub market references")
        enable.check()
        pw.expect(row.locator(".home-market-price")).to_have_text("≈ ¥1,250")
        assert len(calls)==1
        with page.expect_popup() as popup_info:
            row.click()
        popup=popup_info.value
        try:
            pw.expect(popup.locator(".hub-price")).to_contain_text("1,250")
            pw.expect(card).to_be_visible()
            popup.locator(".fav-btn").click()
            pw.expect(row).to_have_count(0)
            popup.locator(".fav-btn").click()
            pw.expect(row.locator(".home-market-price")).to_have_text("≈ ¥1,250")
        finally:
            popup.close()
        enable.uncheck()
        pw.expect(card.locator(".home-market-status")).to_have_text("Off")
        pw.expect(row.locator(".home-market-price")).to_have_text("—")
        assert len(calls)==1
    finally:
        settings.close()
    assert "market" in app.ctx.settings.get("home.sections")
    assert not page.errors


def test_local_entity_index_exact_alias_region_and_unicode(hub,page):
    app,calls=hub
    go(page,app,"#/home")
    result=page.evaluate("""async () => {
      const {createEntityIndex}=await import('/js/entity-search.js');
      const index=createEntityIndex([
        {kind:'item',ref:'11',label:'Leppa Berry',display:'Baya Zanama',aliases:['苹野果']},
        {kind:'item',ref:'12',label:'Leppa Berry'},
        {kind:'species',ref:'25',label:'Pikachu',display:'皮卡丘'},
        {kind:'location',ref:'kanto:1',label:'Route 12',sub:'Kanto'},
        {kind:'location',ref:'unova:1',label:'Route 12',sub:'Unova'},
        {kind:'item',ref:'11',label:'duplicate row'}]);
      return ['Leppa Berry','báya zanama','苹野','＃025','Route 12 Unova','route 12','duplicate row']
        .map(q=>index.search(q).map(x=>x.kind+':'+x.ref));
    }""")
    assert result==[["item:11","item:12"],["item:11"],["item:11"],["species:25"],["location:unova:1"],
                    ["location:kanto:1","location:unova:1"],[]]
    assert not calls


def test_dex_held_item_reference_opens_shared_summary(hub,page):
    app,calls=hub
    match=None
    for sid,sp in app.ctx.dex.species.items():
        refs=app.ctx.items.held_item_references(sid,sp.get("held_item_ids"),sp.get("held_items"))
        if refs:
            match=(sid,refs[0]["id"])
            break
    assert match is not None, "bundled local item links must actually resolve"
    sid,iid=match
    go(page,app,f"#/pokedex/{sid}")
    page.locator('details[data-summary-section="info"] > summary').click()
    link=page.locator(f'[data-held-item="{iid}"]')
    pw.expect(link).to_be_visible()
    with page.expect_popup() as popup_info:
        link.click()
    popup=popup_info.value
    try:
        pw.expect(popup.locator(".item-summary-head")).to_be_visible()
        assert popup.url.endswith(f"#/item/{iid}")
        assert page.url.endswith(f"#/pokedex/{sid}")
        assert not calls
    finally:
        popup.close()


def test_history_shared_ranges_conflicts_and_disable(hub,page):
    app,calls=hub
    history_calls=[]
    now=int(time.time())
    def fetch(pid,metric):
        history_calls.append((pid,metric))
        return [{"x":now-i*86400,"y":(600+i%31*10 if metric=="min" else 30000+i%17*1000)} for i in range(400,0,-1)]+[
            {"x":now-3600,"y":700 if metric=="min" else 34000},
            {"x":now-3600,"y":750 if metric=="min" else 38000}]
    app.ctx.market.history._fetcher=fetch
    app.ctx.settings.update({"market.hub.enabled":True})
    go(page,app,"#/tools/market/1138")
    assert not history_calls
    page.locator(".item-summary-history-tab").click()
    card=page.locator(".hub-history")
    pw.expect(card.locator(".hub-history-price-plot")).to_be_visible()
    pw.expect(card.locator(".hub-history-quantity-plot")).to_be_visible()
    pw.expect(card.locator(".hub-history-readout")).to_contain_text("2 distinct values")
    pw.expect(card.locator('[data-history-range="6m"]')).to_have_attribute("aria-pressed","true")
    card.locator('[data-history-range="7d"]').click()
    date=card.locator(".hub-history-dates").inner_text()
    card.locator('[data-history-range="all"]').click()
    assert card.locator(".hub-history-dates").inner_text()!=date
    assert history_calls==[(5154,"min"),(5154,"quantity")]
    page.locator(".item-summary-overview-tab").click()
    pw.expect(page.locator(".hub-price")).to_be_visible()
    page.locator(".item-summary-history-tab").click()
    pw.expect(card.locator('[data-history-range="all"]')).to_have_attribute("aria-pressed","true")
    go(page,app,"#/tools/market")
    page.locator('[data-preview-item="1138"]').click()
    pw.expect(page.locator(".hub-dashboard-preview .hub-history-price-plot")).to_be_visible()
    assert len(history_calls)==2
    pop=page.context.new_page()
    try:
        pop.set_viewport_size({"width":390,"height":420})
        pop.goto(app.srv.url("#/item/1138",popout="items",mode="standard"))
        pop.locator(".item-summary-history-tab").click()
        pw.expect(pop.locator(".hub-history-price-plot")).to_be_visible()
        assert pop.locator(".hub-history").evaluate("e=>e.scrollWidth<=e.clientWidth+2")
        assert len(history_calls)==2
        go(page,app,"#/settings/sources")
        page.get_by_role("checkbox",name="Enable PokeMMO Hub market references").uncheck()
        pw.expect(pop.locator(".hub-history")).to_be_hidden()
        assert len(history_calls)==2 and len(calls)==1
        assert not page.errors
    finally:
        pop.close()


def test_dex_evolution_item_reference_opens_shared_summary(hub, page):
    app, calls = hub
    match = None
    for sid in app.ctx.dex.species:
        chain = app.ctx.dex.evolution_chain(sid)
        refs = app.ctx.items.evolution_item_references(chain)
        if refs:
            match = (sid, next(iter(refs.values())))
            break
    assert match is not None, "bundled exact evolution item links must actually resolve"
    sid, iid = match
    go(page, app, f"#/pokedex/{sid}")
    link = page.locator(f'[data-evolution-item="{iid}"]').first
    pw.expect(link).to_be_visible()
    with page.expect_popup() as popup_info:
        link.click()
    popup = popup_info.value
    try:
        pw.expect(popup.locator(".item-summary-head")).to_be_visible()
        assert popup.url.endswith(f"#/item/{iid}")
        assert page.url.endswith(f"#/pokedex/{sid}")
        assert not calls
    finally:
        popup.close()


def test_stage5_market_enabled_by_default():
    from companion.settings import DEFAULTS
    assert DEFAULTS["market.hub.enabled"] is True


def test_market_rows_fit_actual_content_column(hub, page):
    app, calls = hub
    app.ctx.settings.update({"market.hub.enabled": True})
    go(page, app, "#/tools/market")
    page.get_by_role("searchbox", name="Search market items").fill("Leppa Berry")
    row = page.locator('.hub-dashboard-item[data-id="1138"]')
    pw.expect(row.locator(".hub-dashboard-price")).to_have_text("≈ ¥1,250")

    def contained():
        return row.evaluate("""e => {
          const box=e.getBoundingClientRect();
          return [e,...e.querySelectorAll('.hub-dashboard-name,.hub-dashboard-name > *, .hub-dashboard-value,.hub-dashboard-value > *')].every(node=>{
            const b=node.getBoundingClientRect();
            return b.left>=box.left-1 && b.right<=box.right+1 && node.scrollWidth<=node.clientWidth+2;
          });
        }""")

    for width in (760, 1100, 1440, 1600, 2560):
        page.set_viewport_size({"width":width,"height":900})
        assert contained(), ("unselected",width)
    row.click()
    pw.expect(page.locator(".hub-dashboard-preview .hub-history")).to_be_visible()
    for width in (2560, 1600, 1440, 1100, 760):
        page.set_viewport_size({"width":width,"height":900})
        assert contained(), ("selected",width)
        assert page.locator(".hub-dashboard-preview").evaluate("e => e.scrollWidth <= e.clientWidth+2"), width
    # Long localized labels/large observations cannot escape the actual row.
    row.locator(".hub-dashboard-name strong").evaluate("e => e.textContent='Extraordinarily long localized item name with multiple words'")
    row.locator(".hub-dashboard-price").evaluate("e => e.textContent='≈ ¥123,456,789,012,345'")
    assert contained(), "long labels"
    assert len(calls)==1


def test_widget_filters_and_profile_records(hub, page, browser):
    app, calls = hub
    app.ctx.settings.update({"market.hub.enabled": True})
    app.ctx.market.configure(True)
    go(page, app, "#/tools/market")
    pop = browser.new_page(viewport={"width": 390, "height": 520})
    try:
        pop.goto(app.srv.url("#/", popout="market", mode="compact"))
        widget = pop.locator('.hub-dashboard-item[data-id="1138"]')
        pw.expect(widget).to_be_visible()
        pw.expect(pop.locator(".hub-workbench-advanced")).to_be_hidden()
        page.locator(".hub-workbench-advanced summary").click()
        page.locator(".hub-workbench-filtergrid input").first.fill("900000")
        pw.expect(page.locator(".hub-dashboard-item")).to_have_count(0)
        pw.expect(page.locator(".hub-dashboard-preview")).to_be_hidden()
        pw.expect(widget).to_be_visible()
        page.locator(".hub-workbench-advanced button").click()
        page.locator(".hub-dashboard-search").fill("Leppa")
        pw.expect(page.locator('[data-market-summary="1138"]')).to_be_visible()
        page.locator(".hub-preview-head button").first.click()
        pw.expect(widget).to_contain_text("◇")
        page.locator('[data-view="invest"]').click()
        form = page.locator(".hub-holding-form")
        form.locator("input").first.fill("2")
        form.locator("input").last.fill("900")
        form.locator("button[type=submit]").click()
        pw.expect(page.locator(".hub-holding-row")).to_contain_text("+¥700")
        page.reload()
        page.locator('[data-view="invest"]').click()
        pw.expect(page.locator(".hub-holding-row")).to_contain_text("+¥700")
        assert len(calls) == 1
        assert not page.errors
    finally:
        pop.close()


def test_workbench_theme_and_language_widths(hub, page):
    from companion.services.themes import catalog
    app,calls=hub
    themes=catalog()
    for i, key in enumerate(themes["order"]):
        locale=("en","es","zh")[i%3]
        app.ctx.settings.update({"market.hub.enabled":True,"app.language":locale,
                                 "appearance.theme":{"base":key},"appearance.text_scale":115})
        page.set_viewport_size({"width":(760,1140,1440)[i%3],"height":900})
        page.goto(app.url("#/tools/market"))
        pw.expect(page.locator(".hub-dashboard-item").first).to_be_visible()
        page.locator(".hub-workbench-advanced summary").click()
        assert page.locator(".hub-market-workbench").evaluate(
            "el=>[el,...el.children].every(e=>e.scrollWidth<=e.clientWidth+2)"), (locale,key)
    assert len(calls)==1 and not page.errors


def test_history_retries_shared_demand_race_automatically(hub, page, monkeypatch):
    app, _ = hub
    history = app.ctx.market.history
    observed = []
    attempts = []
    def fetch(pid, metric):
        observed.append((pid, metric))
        now = int(time.time())
        return [{"x": now-86400, "y": 1200}, {"x": now-60, "y": 1250}]
    history._fetcher = fetch
    original = history.request
    def race(catalog, local_id, visible=()):
        attempts.append(local_id)
        if len(attempts) == 1:
            with app.ctx.market._lock:
                history.next_allowed = int(time.time()) + 2
        return original(catalog, local_id, visible)
    monkeypatch.setattr(history, "request", race)
    app.ctx.settings.update({"market.hub.enabled": True})
    go(page, app, "#/tools/market/1138")
    page.locator(".item-summary-history-tab").click()
    card = page.locator(".hub-history")
    pw.expect(card.locator(".hub-history-load")).to_be_hidden()
    pw.expect(card.locator(".hub-history-price-plot")).to_be_visible(timeout=20000)
    assert attempts == [1138, 1138], attempts
    assert observed == [(5154, "min"), (5154, "quantity")]
    pw.expect(card.locator(".hub-history-load")).to_be_hidden()
    card.locator('[data-history-range="7d"]').click()
    card.locator('[data-history-range="all"]').click()
    assert len(observed) == 2
    assert not page.errors
