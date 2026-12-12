"""Market chapters of the existing continuous native showcase.

All data synthetic and explicitly labeled. Real UI actions and shared cache;
no provider traffic, no account credentials, no game automation.
"""
import json,time,traceback
from companion.services.market import MarketError
from companion.shell.qt_shell import _settings_set

def hub_main_views(ctx,shell,js,ready,capture,stage,record):
    view=shell.main.view
    calls=[]
    now=int(time.time())
    def fetch():
        calls.append(1)
        return [{"item_id":5154,"tradable":True,"price":1250,"listings":12,"quantity":80,"last_updated":now-3600},
                {"item_id":5004,"tradable":True,"price":200,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5002,"tradable":True,"price":1200,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5003,"tradable":True,"price":600,"listings":6,"quantity":30,"last_updated":now-3600},
                {"item_id":5215,"tradable":True,"price":3000,"listings":6,"quantity":30,"last_updated":[2024,2,13,0,0]},
                *[{"item_id":i,"tradable":True,"price":4000,"listings":5,"quantity":50,"last_updated":[2024,2,13,0,0]} for i in range(5289,5295)]]
    history_calls=[]
    def history_fetch(pid,metric):
        history_calls.append((pid,metric))
        return [{"x":now-i*86400,"y":(650+i%27*9+(i//30)*4 if metric=="min" else 42000+i%19*2200)} for i in range(520,0,-1)]+[{"x":now-3600,"y":700 if metric=="min" else 41000},{"x":now-3600,"y":745 if metric=="min" else 46000}]
    ctx.market.history._fetcher=history_fetch
    ctx.market._fetcher=fetch
    entry={"name":"tour-hub-market-main","status":"failed","actions":[],"fixture":"synthetic market prices, real UI and shared local cache"}
    def route(path,selector):
        yield from js(view,"location.hash="+json.dumps(path)+";true")
        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(path)+" && document.querySelector("+json.dumps(selector)+")",30)
    def click(selector):
        e="document.querySelector("+json.dumps(selector)+")"
        yield from ready(view,e+" && !"+e+".disabled")
        yield from js(view,e+".scrollIntoView({block:'center'});"+e+".click();true")
    try:
        assert not ctx.market.status()["enabled"] and not calls
        stage("Hub • optional market connection, synthetic test prices (no real Hub traffic)")
        yield from route("#/settings/sources",".hub-connection")
        yield from js(view,"document.querySelector('.hub-connection').scrollIntoView({block:'center'});true")
        yield from capture(shell.main,"hub-connection-disabled")
        yield from click(".hub-connection input[type=checkbox]")
        yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Snapshot available'")
        assert len(calls)==1
        yield from capture(shell.main,"hub-connection-enabled")
        entry["actions"].append("enable optional connection via actual checkbox; one shared fixture request")
        stage("Hub • optional Home watchlist from existing favourites and cache")
        ctx.items.set_user(1138,favourite=True)
        yield from route("#/settings/home",".home-order-row[data-section=market] input")
        yield from click(".home-order-row[data-section=market] input")
        yield from ready(view,"document.querySelector('.home-order-row[data-section=market] input')?.checked && !document.querySelector('.home-order-row[data-section=market]').classList.contains('off')")
        yield from route("#/home",".home-market")
        yield from ready(view,"document.querySelector('[data-home-market-item=\\\"1138\\\"] .home-market-price')?.textContent==='≈ ¥1,250'")
        yield from js(view,"document.querySelector('.home-market').scrollIntoView({block:'center'});true")
        yield from capture(shell.main,"hub-home-watchlist")
        assert len(calls)==1
        entry["actions"].append("enable optional Home market card; same favourite and cache, no additional provider request")
        stage("Hub • dedicated Market Hub, shared reference snapshot and item summary")
        yield from route("#/tools/market",".hub-dashboard-search")
        yield from ready(view,"document.querySelector('.hub-dashboard-price-count')?.textContent==='11'")
        yield from capture(shell.main,"hub-market-dashboard")
        yield from js(view,"(()=>{const e=document.querySelector('.hub-dashboard-search');e.value='Leppa';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
        yield from ready(view,"document.querySelector('.hub-dashboard-item[data-id=\"1138\"] .hub-dashboard-price')?.textContent.includes('1,250')")
        yield from click('.hub-dashboard-item[data-id="1138"]')
        yield from ready(view,"document.querySelector('.hub-dashboard-preview .hub-history-price-plot')?.width>100")
        yield from click('[data-market-summary="1138"]')
        yield from ready(view,"document.querySelector('.item-summary-dialog .hub-price')?.textContent.includes('1,250')")
        yield from capture(shell.main,"hub-market-dashboard-summary")
        stage("Hub • historical minimum reference price and units listed; synthetic observations")
        yield from click(".item-summary-history-tab")
        yield from ready(view,"document.querySelector('.hub-history-price-plot')?.width>100 && document.querySelector('.hub-history-readout')?.textContent.includes('2 distinct values')")
        yield from ready(view,"document.querySelector('.hub-history-bounds')?.getBoundingClientRect().bottom<=document.querySelector('.item-summary-dialog')?.getBoundingClientRect().bottom")
        yield from capture(shell.main,"hub-price-supply-history")
        for period in ("7d","1m","3m","6m","ytd","1y","all"):
            selector='[data-history-range="'+period+'"]'
            yield from click(selector)
            yield from ready(view,"document.querySelector("+json.dumps(selector)+")?.getAttribute('aria-pressed')==='true'")
            yield from capture(shell.main,"hub-history-period-"+period)
            assert history_calls==[(5154,"min"),(5154,"quantity")]
        yield from js(view,"(()=>{const e=document.querySelector('.hub-history-bounds input[type=range]');e.value=String(Math.round((Number(e.min)+Number(e.max))/2));e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
        yield from ready(view,"![...document.querySelectorAll('[data-history-range]')].some(e=>e.getAttribute('aria-pressed')==='true')")
        yield from capture(shell.main,"hub-history-custom-range")
        yield from js(view,"(()=>{const e=document.querySelector('.hub-history-seek input');e.focus();e.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true}));return true;})()")
        yield from capture(shell.main,"hub-history-keyboard-observation")
        entry["actions"].append("all seven history periods and custom range selected through rendered controls; no additional graph requests")
        yield from click(".item-summary-overview-tab")
        assert history_calls==[(5154,"min"),(5154,"quantity")]
        entry["actions"].append("selection-driven history request, price and supply plots, local date-range switch; two fixture graph calls")
        yield from click(".item-summary-dialog .detail-head button[aria-label=Close]")
        yield from ready(view,"location.hash==='#/tools/market' && document.querySelector('.hub-dashboard-search')?.value==='Leppa'")
        yield from ready(view,"document.querySelector('.hub-dashboard-preview .hub-history-price-plot')?.width>100")
        yield from capture(shell.main,"hub-history-preview")
        entry["actions"].append("dedicated market dashboard, item summary, shared cached history preview and preserved filter")
        yield from route("#/tools/items","#item-search")
        yield from js(view,"(()=>{const e=document.querySelector('#item-search');e.focus();e.value='Leppa Berry';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
        yield from ready(view,"document.querySelector('.item-tile[data-id=\"1138\"] .it-market')?.textContent.includes('1,250')")
        yield from capture(shell.main,"hub-search-leppa")
        yield from click('.item-tile[data-id="1138"]')
        yield from ready(view,"document.querySelector('.item-summary-dialog[role=dialog]') && document.querySelector('.item-library-page').inert && document.querySelector('.hub-price')?.textContent.includes('1,250')")
        stage("Hub • actual Item Summary popup over the grid, matching Pokémon Summary")
        yield 2500
        yield from capture(shell.main,"hub-item-summary-popup")
        yield from js(view,"(()=>{const e=document.querySelector('.hub-estimate-qty');e.focus();e.value='3';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
        yield from ready(view,"document.querySelector('.hub-estimate-total')?.textContent==='¥3,750'")
        assert ctx.items.detail(1138,ctx.dex)["qty"] is None
        yield from capture(shell.main,"hub-quantity-estimate-no-inventory-change")
        yield from click(".item-summary-dialog .detail-head button[aria-label=Close]")
        yield from ready(view,"location.hash==='#/tools/items' && !document.querySelector('.item-summary-dialog') && document.querySelector('#item-search')?.value==='Leppa Berry'")
        yield from capture(shell.main,"hub-return-to-filtered-grid")
        entry["actions"].append("search, open modal, estimate 3 units, preserve owned quantity, close to same search")
        yield from route("#/tools/items/1132",".hub-price")
        yield from ready(view,"document.querySelector('.hub-price')?.textContent==='No verified market mapping'")
        yield from capture(shell.main,"hub-ambiguous-item-no-price")
        shell.navigate_main("#/tools/breeding?tab=plan&plan=__new")
        yield from ready(view,"document.querySelector('.hub-breeding') && !document.querySelector('.hub-breeding').hidden && document.querySelector('.table input[type=number]')",30)
        yield from js(view,"(()=>{const e=document.querySelector('.table input[type=number]');e.value='12345';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
        yield from click(".hub-breeding > summary")
        yield from ready(view,"document.querySelector('.hub-breeding-total')?.textContent.includes('¥') && document.querySelector('.hub-breeding').innerText.includes('2024-02-13')")
        assert (yield from js(view,"document.querySelector('.table input[type=number]').value"))=="12345"
        yield from js(view,"document.querySelector('.hub-breeding').scrollIntoView({block:'center'});true")
        yield from capture(shell.main,"hub-breeding-comparison-keeps-manual-price")
        assert len(calls)==1
        entry["actions"].append("ambiguous ID excluded; material reference uses same cache and retains manual plan price")
        stage("Hub • optional capture budgets and EV item reference, no change to mechanics")
        yield from route("#/tools/catch","input[list]")
        yield from js(view,"(()=>{const e=document.querySelector('input[list]');e.value='Pikachu';e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        yield from ready(view,"document.querySelector('.hub-gameplay-catch') && !document.querySelector('.hub-gameplay-catch').hidden",30)
        yield from click(".hub-gameplay-catch > summary")
        yield from ready(view,"document.querySelector('[data-market-key=poke] .hub-gameplay-price')?.textContent==='≈ ¥200' && document.querySelector('[data-market-key=poke] .hub-gameplay-90')?.textContent.includes('¥')")
        yield from js(view,"document.querySelector('.hub-gameplay-catch').scrollIntoView({block:'start'});true")
        yield from capture(shell.main,"hub-capture-market-budgets")
        yield from route("#/tools/ev",".hub-gameplay-training")
        yield from ready(view,"!document.querySelector('.hub-gameplay-training').hidden")
        yield from click(".hub-gameplay-training > summary")
        yield from ready(view,"document.querySelector('.hub-gameplay-training .hub-gameplay-price')?.textContent==='≈ ¥3,000' && document.querySelector('.hub-gameplay-training .hub-gameplay-observation')?.textContent.includes('2024-02-13')")
        yield from js(view,"document.querySelector('.hub-gameplay-training').scrollIntoView({block:'center'});true")
        yield from capture(shell.main,"hub-ev-training-item-reference")
        assert len(calls)==1
        entry["actions"].append("capture budgets and reusable EV item use one shared fixture snapshot")
        entry["status"]="passed"
    except Exception as exc:
        entry.update(error=repr(exc),traceback=traceback.format_exc())
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
    finally:
        entry["fixture_requests"]=len(calls)
        record(entry)
    # Leave fixture transport installed until the whole temporary session
    # ends, including all independent widgets. Never restore real transport.

def hub_workspace_views(ctx,shell,w,js,ready,capture,stage,record):
    entry={"name":"tour-hub-market-workspace","status":"failed","actions":[],"fixture":"same synthetic snapshot from main chapter"}
    try:
        assert ctx.market.status()["enabled"]
        for orientation in ("horizontal","vertical"):
            _settings_set(ctx,{"window.workspace.separate_tools":True,"window.workspace.orientation":orientation})
            yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation))
            shell.main.showMinimized()
            pane=shell.open_popout("items","standard","#/")
            try:
                yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]') && document.querySelector('.popout-body input[type=search]')",30)
                assert pane.isFloating() and shell.main.isMinimized()
                yield from js(pane.view,"(()=>{const e=document.querySelector('.popout-body input[type=search]');e.focus();e.value='Leppa Berry';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                yield from ready(pane.view,"document.querySelector('.item-tile[data-id=\"1138\"] .it-market')?.textContent.includes('1,250')")
                yield from capture(pane,"hub-"+orientation+"-widget-search")
                yield from js(pane.view,"document.querySelector('.item-tile[data-id=\"1138\"]').click();true")
                yield from ready(pane.view,"document.querySelector('.hub-price')?.textContent.includes('1,250')")
                yield from js(pane.view,"document.querySelector('.hub-market').scrollIntoView({block:'start'});true")
                yield from capture(pane,"hub-"+orientation+"-widget-summary")
                yield from js(pane.view,"document.querySelector('.item-summary-history-tab').scrollIntoView({block:'nearest'});document.querySelector('.item-summary-history-tab').click();true")
                yield from ready(pane.view,"document.querySelector('.hub-history-price-plot')?.getBoundingClientRect().width>100")
                yield from js(pane.view,"document.querySelector('[data-history-range=all]').scrollIntoView({block:'nearest'});document.querySelector('[data-history-range=all]').click();true")
                yield from ready(pane.view,"document.querySelector('[data-history-range=all]')?.getAttribute('aria-pressed')==='true'")
                yield from capture(pane,"hub-"+orientation+"-widget-history-all")
                yield from js(pane.view,"document.querySelector('.hub-history-bounds').scrollIntoView({block:'end'});true")
                yield from capture(pane,"hub-"+orientation+"-widget-history-navigator")
                entry["actions"].append(orientation+" independent widget search, summary and cached history, main minimized")
            finally:pane.close();yield 300
        original_toolbar=ctx.settings.get("window.workspace.toolbar")
        for orientation in ("horizontal","vertical"):
            _settings_set(ctx,{"window.workspace.orientation":orientation,"window.workspace.toolbar":["market"]})
            yield from ready(w.toolbar,"document.querySelector(\'[data-tool=market]\') && document.querySelector(\'.ws-bar\')?.getAttribute(\'aria-orientation\')==="+json.dumps(orientation))
            yield from js(w.toolbar,"document.querySelector(\'[data-tool=market]\').click();true")
            end=time.monotonic()+20
            while "market" not in shell.popouts:
                if time.monotonic()>end:raise RuntimeError("Market toolbar did not open a panel")
                yield 100
            market_pane=shell.popouts["market"]
            try:
                yield from ready(market_pane.view,"document.querySelector(\'.hub-dashboard-item[data-id=\"1138\"] .hub-dashboard-price\')?.textContent.includes(\'1,250\')",30)
                yield from capture(market_pane,"hub-market-"+orientation+"-toolbar")
                entry["actions"].append(orientation+" dedicated Market Hub via toolbar shortcut")
            finally:market_pane.close();yield 300
        _settings_set(ctx,{"window.workspace.toolbar":original_toolbar,"window.workspace.orientation":"horizontal"})
        yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==='horizontal'")
        shell.navigate_main("#/settings/sources")
        yield from ready(shell.main.view,"document.querySelector('.hub-connection input[type=checkbox]')?.checked")
        yield from js(shell.main.view,"document.querySelector('.hub-connection').scrollIntoView({block:'center'});document.querySelector('.hub-connection input[type=checkbox]').click();true")
        yield from ready(shell.main.view,"document.querySelector('.hub-connection-status')?.textContent==='Off'")
        assert not ctx.market.status()["enabled"]
        yield from capture(shell.main,"hub-disconnect-local-data-remains")
        entry["actions"].append("disable connection in existing settings; return to default orientation")
        entry["status"]="passed"
    except Exception as exc:entry.update(error=repr(exc),traceback=traceback.format_exc())
    finally:
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        _settings_set(ctx,{"window.workspace.orientation":"horizontal"})
        record(entry)
