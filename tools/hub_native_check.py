"""Real Qt fixture QA for the authorized market integration.

Capture original composited desktops; no external market requests, game,
real profile or credentials. All prices are synthetic test values.
"""
import json,sys,tempfile,time,traceback,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QTimer,Qt
from PySide6.QtWidgets import QApplication,QLabel
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,_settings_set
from companion.services.market import MarketError
from stage4_extended_check import image_quality

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    report={"status":"incomplete","fixture":"synthetic market observations; no production requests","platform":app.platformName(),
            "commit":os.environ.get("GITHUB_SHA","local"),"checks":[]}
    with tempfile.TemporaryDirectory(prefix="hub-native-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        ctx.settings.update({"app.onboarded":True,"app.language":"en","app.last_route":"#/settings/sources",
            "live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,
            "app_updates.auto_check":False,"reference.auto_update":False,"game.watch":False,
            "backup.auto_hours":0,"window.workspace.separate_tools":True})
        clock=[int(time.time())];calls=[];fail=[False]
        def fetch():
            calls.append(1)
            if fail[0]:raise MarketError("network_error")
            return [{"item_id":5154,"tradable":True,"price":1250,"quantity":80,"listings":12,"last_updated":clock[0]-3600},
                    {"item_id":5004,"tradable":True,"price":200,"quantity":10,"listings":5,"last_updated":clock[0]-3600},
                    {"item_id":5002,"tradable":True,"price":1200,"quantity":10,"listings":5,"last_updated":clock[0]-3600},
                    {"item_id":5003,"tradable":True,"price":600,"quantity":10,"listings":5,"last_updated":clock[0]-3600},
                    {"item_id":5215,"tradable":True,"price":3000,"quantity":10,"listings":5,"last_updated":[2024,2,13,0,0]},
                    *[{"item_id":i,"tradable":True,"price":4000,"quantity":30,"listings":5,"last_updated":[2024,2,13,0,0]} for i in range(5289,5295)]]
        history_calls=[]
        def history_fetch(pid,metric):
            history_calls.append((pid,metric))
            now=clock[0]
            return [{"x":now-i*86400,"y":(650+i%27*9+(i//30)*4 if metric=="min" else 42000+i%19*2200)} for i in range(520,0,-1)]+[{"x":now-3600,"y":700 if metric=="min" else 41000},{"x":now-3600,"y":745 if metric=="min" else 46000}]
        ctx.market.history._fetcher=history_fetch
        ctx.market._fetcher=fetch
        ctx.market._clock=lambda:clock[0]
        server=CompanionServer(ctx,0).start()
        shell=QtShell(ctx,server,app)
        shell.main.show()
        area=shell.main.screen().availableGeometry()
        shell.main.resize(min(1280,area.width()-40),min(820,area.height()-65))
        shell.main.move(area.left()+15,area.top()+20)
        view=shell.main.view
        recording=os.environ.get("PMC_AUDIT_VIDEO")=="1"
        caption=None
        if recording:
            caption=QLabel("Hub walkthrough • synthetic test prices")
            caption.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
            caption.setStyleSheet("background:#10141e;color:#eef1f7;padding:8px;font-size:15px;")
            caption.setGeometry(12,950,1570,40);caption.show()
        def js(v,expr):
            result=[];v.page().runJavaScript(expr,result.append)
            end=time.monotonic()+15
            while not result:
                if time.monotonic()>end:raise RuntimeError("JS timeout: "+expr)
                yield 25
            if recording and (".click()" in expr or "dispatchEvent" in expr):yield 600
            return result[0]
        def ready(v,expr,seconds=25):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                if (yield from js(v,"Boolean("+expr+")")):return
                yield 100
            raise RuntimeError("render did not complete: "+expr)
        def capture(win,name):
            win.raise_()
            if win is shell.main:win.activateWindow()
            if caption is not None:
                caption.setText("PokeMMO Companion • Hub fixture walkthrough | "+name.replace("-"," "))
            # Windows desktop compositor can lag the DOM; allow a longer
            # settling window for the actual native screenshot.
            yield 3500 if recording else 1800 if app.platformName()=="windows" else 600
            assert win.screen().grabWindow(0).save(str(out/(name+".png"))),name
            report["checks"].append(name)
        def navigate(route,selector):
            shell.navigate_main(route)
            yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(route)+" && document.querySelector("+json.dumps(selector)+")")
        def click(v,selector):
            target="document.querySelector("+json.dumps(selector)+")"
            yield from ready(v,target+" && !"+target+".disabled")
            yield from js(v,target+".scrollIntoView({block:'center'});"+target+".click();true")
        def workload():
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            if recording:
                yield from navigate("#/pokedex",".dex-card")
                yield from js(view,"(()=>{const e=document.querySelector('.dex-toolbar input[type=search]');if(!e)return false;e.focus();e.value='Pikachu';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                yield from ready(view,"document.querySelectorAll('.dex-card').length===1 && document.querySelector('.dex-card[data-entry=\"25\"]')",30)
                yield from click(view,'.dex-card[data-entry="25"]')
                yield from ready(view,"document.querySelector('.dex-summary[role=dialog] .detail-head h2')?.textContent.includes('Pikachu')",30)
                yield from capture(shell.main,"00-pokemon-summary-reference")
            yield from navigate("#/settings/sources",".hub-connection")
            yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Off'")
            assert not calls and not ctx.market.status()["enabled"]
            yield from js(view,"document.querySelector('.hub-connection').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,"01-connections-off")
            yield from click(view,".hub-connection input[type=checkbox]")
            yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Snapshot available'")
            assert len(calls)==1 and ctx.settings.get("market.hub.enabled")
            yield from capture(shell.main,"02-connections-enabled")
            # Home is opt-in and cache-only, using exactly the local item favourite.
            ctx.items.set_user(1138,favourite=True)
            yield from navigate("#/settings/home",".home-order-row[data-section=market] input")
            yield from click(view,".home-order-row[data-section=market] input")
            yield from ready(view,"document.querySelector('.home-order-row[data-section=market] input')?.checked && !document.querySelector('.home-order-row[data-section=market]').classList.contains('off')")
            yield from navigate("#/home",".home-market")
            yield from ready(view,"document.querySelector('[data-home-market-item=\\\"1138\\\"] .home-market-price')?.textContent==='≈ ¥1,250'")
            yield from js(view,"document.querySelector('.home-market').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,"02a-home-market-watchlist")
            assert len(calls)==1
            yield from navigate("#/tools/market",".hub-dashboard-search")
            yield from ready(view,"document.querySelector('.hub-dashboard-price-count')?.textContent==='11'")
            yield from capture(shell.main,"02b-market-hub-overview")
            yield from js(view,"(()=>{const e=document.querySelector('.hub-dashboard-search');e.value='Leppa';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready(view,"document.querySelector('.hub-dashboard-item[data-id=\"1138\"] .hub-dashboard-price')?.textContent.includes('1,250')")
            yield from click(view,'.hub-dashboard-item[data-id="1138"]')
            yield from ready(view,"document.querySelector('.hub-dashboard-preview .hub-history-price-plot')?.width>100")
            yield from click(view,'[data-market-summary="1138"]')
            yield from ready(view,"document.querySelector('.item-summary-dialog .hub-price')?.textContent.includes('1,250')")
            yield from capture(shell.main,"02c-market-hub-item-summary")
            yield from click(view,".item-summary-history-tab")
            yield from ready(view,"document.querySelector('.hub-history-price-plot')?.width>100 && document.querySelector('.hub-history-readout')?.textContent.includes('2 distinct values')")
            yield from ready(view,"document.querySelector('.hub-history-bounds')?.getBoundingClientRect().bottom<=document.querySelector('.item-summary-dialog')?.getBoundingClientRect().bottom")
            yield from capture(shell.main,"02d-price-supply-history")
            yield from click(view,'[data-history-range="7d"]')
            yield from ready(view,"document.querySelector('[data-history-range=7d]')?.getAttribute('aria-pressed')==='true'" .replace("=7d","=\\\"7d\\\""))
            yield from capture(shell.main,"02e-history-seven-days")
            yield from click(view,".item-summary-overview-tab")
            yield from ready(view,"!document.querySelector('.item-summary-overview-pane').hidden && document.querySelector('.item-summary-history-pane').hidden")
            assert history_calls==[(5154,"min"),(5154,"quantity")]
            yield from click(view,".item-summary-dialog .detail-head button[aria-label=Close]")
            yield from ready(view,"location.hash==='#/tools/market' && document.querySelector('.hub-dashboard-search')?.value==='Leppa'")
            assert len(calls)==1
            yield from ready(view,"document.querySelector('.hub-dashboard-preview .hub-history-price-plot')?.width>100")
            yield from capture(shell.main,"02f-market-history-preview")
            yield from navigate("#/tools/items","#item-search")
            yield from js(view,"(()=>{const e=document.querySelector('#item-search');e.value='Leppa Berry';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready(view,"document.querySelector('.item-tile[data-id=\"1138\"] .it-market')?.textContent.includes('1,250')")
            yield from capture(shell.main,"03-main-list-price")
            yield from click(view,'.item-tile[data-id="1138"]')
            yield from ready(view,"document.querySelector('.item-summary-dialog[role=dialog]') && document.querySelector('.item-library-page').inert && document.querySelector('.hub-price')?.textContent.includes('1,250')")
            yield from capture(shell.main,"03b-item-summary-overview")
            yield from js(view,"(()=>{const e=document.querySelector('.hub-estimate-qty');e.value='3';e.dispatchEvent(new Event('input',{bubbles:true}));e.scrollIntoView({block:'center'});return true;})()")
            yield from ready(view,"document.querySelector('.hub-estimate-total')?.textContent==='¥3,750'")
            assert ctx.items.detail(1138,ctx.dex)["qty"] is None
            yield from ready(view,"document.querySelector('.hub-market a[href=\"https://pokemmohub.com/\"]') && document.querySelector('.hub-observation').textContent.includes('Observed:')")
            yield from capture(shell.main,"04-main-estimate")
            if recording:
                yield from click(view,".item-summary-dialog .detail-head button[aria-label=Close]")
                yield from ready(view,"location.hash==='#/tools/items' && !document.querySelector('.item-summary-dialog') && document.querySelector('#item-search')?.value==='Leppa Berry'")
                yield from capture(shell.main,"04b-return-to-filtered-library")
                yield from navigate("#/tools/items/1132",".hub-price")
                yield from ready(view,"document.querySelector('.hub-price')?.textContent==='No verified market mapping'")
                yield from capture(shell.main,"04c-unverified-item-no-price")
            w=shell.ensure_workspace();w.show()
            for orientation,separate,mode in (("horizontal",False,"standard"),("horizontal",True,"standard"),("vertical",True,"standard"),
                                               ("vertical",True,"compact"),("horizontal",True,"expanded")):
                _settings_set(ctx,{"window.workspace.separate_tools":separate,"window.workspace.orientation":orientation})
                yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation))
                shell.main.showMinimized()
                pane=shell.open_popout("items",mode,"#/item/1138")
                yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]') && document.querySelector('.hub-price')?.textContent.includes('1,250')")
                assert pane.isVisible() and pane.isFloating()==separate,(orientation,separate,mode)
                assert len(calls)==1
                yield from js(pane.view,"document.querySelector('.hub-market').scrollIntoView({block:'start'});true")
                yield from capture(pane,"05-"+orientation+("-independent-" if separate else "-attached-")+mode)
                if orientation=="horizontal" and separate and mode=="standard":
                    yield from click(pane.view,".item-summary-history-tab")
                    yield from ready(pane.view,"document.querySelector('.hub-history-price-plot')?.width>100")
                    yield from capture(pane,"05a-cached-workspace-history")
                    assert history_calls==[(5154,"min"),(5154,"quantity")]
                pane.close();yield 300
            original_toolbar=ctx.settings.get("window.workspace.toolbar")
            for orientation in ("horizontal","vertical"):
                _settings_set(ctx,{"window.workspace.separate_tools":True,"window.workspace.orientation":orientation,"window.workspace.toolbar":["market"]})
                yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation)+" && document.querySelector('[data-tool=market]')")
                shell.main.showMinimized()
                yield from click(w.toolbar,"[data-tool=market]")
                deadline=time.monotonic()+20
                while "market" not in shell.popouts:
                    if time.monotonic()>deadline:raise RuntimeError("Market toolbar did not open a native panel")
                    yield 100
                market_pane=shell.popouts["market"]
                yield from ready(market_pane.view,"document.querySelector('.hub-dashboard-item[data-id=\"1138\"] .hub-dashboard-price')?.textContent.includes('1,250')")
                assert market_pane.isFloating() and shell.main.isMinimized() and len(calls)==1
                yield from capture(market_pane,"05-market-"+orientation+"-toolbar")
                market_pane.close();yield 300
            _settings_set(ctx,{"window.workspace.toolbar":original_toolbar,"window.workspace.orientation":"horizontal"})
            shell.navigate_main("#/tools/breeding?tab=plan&plan=__new")
            yield from ready(view,"document.querySelector('.hub-breeding') && !document.querySelector('.hub-breeding').hidden && document.querySelector('.table input[type=number]')")
            yield from js(view,"(()=>{const e=document.querySelector('.table input[type=number]');e.value='12345';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from click(view,".hub-breeding > summary")
            yield from ready(view,"document.querySelector('.hub-breeding-total')?.textContent.includes('¥') && document.querySelector('.hub-breeding').innerText.includes('2024-02-13')")
            assert (yield from js(view,"document.querySelector('.table input[type=number]').value"))=="12345"
            assert len(calls)==1
            yield from js(view,"document.querySelector('.hub-breeding').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,"05b-breeding-market-comparison")
            yield from navigate("#/tools/catch","input[list]")
            yield from js(view,"(()=>{const e=document.querySelector('input[list]');e.value='Pikachu';e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
            yield from ready(view,"document.querySelector('.hub-gameplay-catch') && !document.querySelector('.hub-gameplay-catch').hidden")
            yield from click(view,".hub-gameplay-catch > summary")
            yield from ready(view,"document.querySelector('[data-market-key=poke] .hub-gameplay-price')?.textContent==='≈ ¥200' && document.querySelector('[data-market-key=poke] .hub-gameplay-90')?.textContent.includes('¥')")
            yield from js(view,"document.querySelector('.hub-gameplay-catch').scrollIntoView({block:'start'});true")
            yield from capture(shell.main,"05c-capture-market-budgets")
            yield from click(view,"[data-market-key=poke] button")
            deadline=time.monotonic()+20
            while "items" not in shell.popouts:
                if time.monotonic()>deadline:raise RuntimeError("Capture item workspace link did not open")
                yield 100
            item_pane=shell.popouts["items"]
            yield from ready(item_pane.view,"document.querySelector('.hub-price')?.textContent.includes('200')")
            yield from capture(item_pane,"05d-capture-item-workspace-link")
            item_pane.close();yield 300
            assert (yield from js(view,"document.querySelector('input[list]')?.value"))=="Pikachu"
            assert len(calls)==1
            yield from navigate("#/tools/ev",".hub-gameplay-training")
            yield from ready(view,"!document.querySelector('.hub-gameplay-training').hidden")
            yield from click(view,".hub-gameplay-training > summary")
            yield from ready(view,"document.querySelector('.hub-gameplay-training .hub-gameplay-price')?.textContent==='≈ ¥3,000' && document.querySelector('.hub-gameplay-training .hub-gameplay-observation')?.textContent.includes('2024-02-13')")
            yield from js(view,"document.querySelector('.hub-gameplay-training').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,"05e-ev-training-market-reference")
            assert len(calls)==1
            # A failed check preserves the prior source observation and price.
        # The remaining sequence is kept separate for clarity of state transitions.
        def run():
            yield from workload()
            clock[0]+=3601
            fail[0]=True
            yield from navigate("#/settings/sources",".hub-connection")
            yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Cached data'")
            yield from click(view,".hub-connection .btn.small")
            yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Cached data' && document.querySelector('.hub-connection-detail')?.textContent.includes('Provider unavailable')")
            assert len(calls)==2
            yield from capture(shell.main,"06-provider-unavailable-cache")
            yield from navigate("#/tools/items/1138",".hub-market")
            yield from ready(view,"document.querySelector('.hub-price')?.textContent.includes('1,250') && document.querySelector('.hub-observation')?.textContent.includes('Cached data')")
            yield from js(view,"document.querySelector('.hub-market').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,"07-cached-item")
            pane=shell.open_popout("items","standard","#/item/1138")
            yield from ready(pane.view,"document.querySelector('.hub-price')?.textContent.includes('1,250')")
            yield from navigate("#/settings/sources",".hub-connection")
            yield from click(view,".hub-connection input[type=checkbox]")
            yield from ready(pane.view,"document.querySelector('.hub-market')?.hidden===true")
            assert not ctx.market.status()["enabled"] and len(calls)==2
            yield from capture(pane,"08-disable-while-widget-open")
            pane.close()
            report["status"]="passed"
        steps=run()
        def advance():
            try:delay=next(steps)
            except StopIteration:pass
            except Exception:
                report["status"]="failed";report["error"]=traceback.format_exc()
                print(report["error"],flush=True)
                shell.main.screen().grabWindow(0).save(str(out/"failure.png"))
            else:QTimer.singleShot(delay,advance);return
            report["market_requests"]=len(calls)
            report["image_quality"]=image_quality(out)
            if report["image_quality"]["invalid"]:report["status"]="failed"
            (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
            print(json.dumps(report),flush=True)
            shell.quit()
        QTimer.singleShot(0,advance)
        app.exec();server.stop();ctx.shutdown()
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
