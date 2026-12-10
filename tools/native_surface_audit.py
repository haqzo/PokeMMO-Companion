"""Broad native render/interaction inventory. Synthetic profile only.

Visits each documented main route and every floating tool independently.
Records actual completion, not just nonempty shell chrome. Captures failure
states and continues. Never blindly click destructive/external actions.
"""
import json,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QTimer,Qt
from PySide6.QtWidgets import QApplication
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,TOOL_TITLES

MAIN_ROUTES=[
"#/home","#/news","#/events","#/profile","#/pokedex","#/pokedex/25",
"#/collection","#/collection/showcases","#/collection/shinies","#/collection/hunts",
"#/tools","#/tools/typechart","#/tools/natures","#/tools/stats","#/tools/damage",
"#/tools/breeding","#/tools/team","#/tools/ev","#/tools/catch","#/tools/calculator",
"#/tools/timers","#/tools/items","#/tools/locations","#/tools/notes","#/tools/links",
"#/live/reports","#/live/phenomena","#/live/legendaries","#/live/cave",
"#/guides","#/guides/storyline","#/guides/mine",
*["#/settings/"+s for s in ("appearance","layout","sprites","performance","home","language","startup","windows","shortcuts","notifications","sources","guides","updates","backup","data","about")]
]

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    report={"status":"incomplete","fixture":"isolated synthetic profile; no game or external accounts","cases":[]}
    with tempfile.TemporaryDirectory(prefix="surface-audit-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"app.onboarded":True,"app.language":"en","app.last_route":"#/home",
            "live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,"reference.auto_update":False,
            "app_updates.auto_check":False,"backup.auto_hours":0,"game.watch":False})
        ctx.guides.create_run("QA Local","Audit","kanto")
        server=CompanionServer(ctx,0).start();shell=QtShell(ctx,server,app)
        shell.main.resize(1280,820);shell.main.show()
        def js(view,expr):
            r=[];view.page().runJavaScript(expr,r.append)
            deadline=time.monotonic()+15
            while not r:
                if time.monotonic()>deadline:raise RuntimeError("JS probe timeout")
                yield 25
            return r[0]
        def ready(view,expr,seconds=15):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if (yield from js(view,"Boolean("+expr+")")):return
                yield 100
            raise RuntimeError("render did not complete")
        def capture(win,name):
            yield 250
            win.screen().grabWindow(win.winId()).save(str(out/(name+".png")))
        def record(entry):
            report["cases"].append(entry)
            (out/"report.json").write_text(json.dumps(report,indent=2))
            print(entry["name"],entry["status"],entry.get("error",""),flush=True)
        def inventory(view,selector):
            # Bound each Qt IPC response; avoid innerText forcing repeated layout
            # over hundreds of Pokédex entries.
            query=", ".join(selector+" "+x for x in ("button","input","select","textarea","[role=tab]","summary"))
            n=int((yield from js(view,"String(document.querySelectorAll("+json.dumps(query)+").length)")))
            # QWebEngine transports JavaScript numbers as QVariant doubles; never
            # feed the raw numeric result into Python range().
            controls=[]
            for start in range(0,n,100):
                expr="JSON.stringify(Array.from(document.querySelectorAll("+json.dumps(query)+")).slice("+str(start)+","+str(start+100)+").filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,label:(e.getAttribute('aria-label')||e.title||e.textContent||e.name||e.type||'').trim().slice(0,160),disabled:!!e.disabled})))"
                controls.extend(json.loads((yield from js(view,expr))))
                yield 25
            return controls
        def calculator_keys(view,entry):
            # Every key is exercised in a deterministic arithmetic scenario.
            cases=[(["C","7","8","9","⌫"],"78"),(["C","4","5","6"],"456"),
                   (["C","1","2","3"],"123"),(["C","8","÷","2","="],"4"),
                   (["C","6","×","7","="],"42"),(["C","9","−","3","="],"6"),
                   (["C","2","+","3","="],"5"),(["C","5","±"],"-5"),
                   (["C","0",".","5"],"0.5"),(["C","5","0","%"],"0.5"),
                   (["C"],"0")]
            for keys,expected in cases:
                expr="(()=>{const buttons=[...document.querySelectorAll('.calc-key')];for(const k of "+json.dumps(keys)+"){const b=buttons.find(b=>b.textContent.trim()===k);if(!b)throw Error('Missing calculator key '+k);b.click();}return document.querySelector('.calc-out')?.textContent;})()"
                actual=yield from js(view,expr)
                # Renderer may use a Unicode minus.
                assert str(actual).replace("−","-")==expected,(keys,actual,expected)
                entry["actions"].append("calculator "+" ".join(keys)+" → "+expected)

        def common_tool_controls(pane,tool,entry):
            view=pane.view
            yield from js(view,"document.querySelector('.popout-foot .ts-btn').click();true")
            yield from ready(view,"document.querySelector('.ts-pop[role=dialog]')")
            entry["actions"].append("open tool appearance dialog")
            yield from js(view,"document.querySelector('.popout-foot .ts-btn').click();true")
            yield from ready(view,"!document.querySelector('.ts-pop')")
            entry["actions"].append("close tool appearance dialog")
            routes={"storyline":"#/guides?jump=1","pokedex":"#/pokedex","reports":"#/live/reports","phenomena":"#/live/phenomena","typechart":"#/tools/typechart","natures":"#/tools/natures","breeding":"#/tools/breeding","legendaries":"#/live/legendaries","cave":"#/live/cave","notes":"#/tools/notes","items":"#/tools/items","showcase":"#/collection/showcases","customguide":"#/guides/mine","locations":"#/tools/locations","box":"#/collection","calculator":"#/tools/calculator","timers":"#/tools/timers"}
            # Check the footer command actually navigates the main application.
            yield from js(shell.main.view,"location.hash='#/home';true")
            yield from ready(shell.main.view,"document.querySelector('#main')?.dataset.renderedRoute==='#/home'")
            yield from js(view,"document.querySelector("+json.dumps('.popout-foot button[aria-label="Open in main"]')+").click();true")
            yield from ready(shell.main.view,"document.querySelector('#main')?.dataset.renderStatus==='ready' && location.hash==="+json.dumps(routes[tool]),30)
            entry["actions"].append("Open in main → "+routes[tool])

        def workload():
            view=shell.main.view
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            for i,route in enumerate(MAIN_ROUTES,1):
                name=f"main-{i:02d}-"+route[2:].replace("/","-")
                entry={"name":name,"route":route,"status":"failed","actions":[]}
                try:
                    yield from js(view,"location.hash="+json.dumps(route)+";true")
                    expected="#/tools" if route=="#/tools/damage" else route
                    yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(expected),30)
                    if expected!=route:entry["actions"].append("obsolete damage route redirects to Tools")
                    entry["controls"]=yield from inventory(view,"#main")
                    if route.startswith("#/settings"):
                        assert (yield from js(view,"document.querySelectorAll('.settings-nav [data-settings-group]').length"))==6
                    if route=="#/tools/calculator":
                        yield from calculator_keys(view,entry)
                    if route=="#/settings/windows":
                        yield from js(view,"document.querySelector('.workspace-overrides > summary').click();true")
                        yield from ready(view,"document.querySelector('.workspace-overrides[open] select')")
                        entry["actions"].append("expand individual tool settings")
                        yield from js(view,"document.querySelector('.workspace-toolbar-customization > summary').click();true")
                        yield from ready(view,"document.querySelector('.workspace-toolbar-customization[open] [data-toolbar-tool=typechart]')")
                        yield from js(view,"document.querySelector('[data-toolbar-tool=typechart] button').click();true")
                        yield from ready(view,"document.querySelector('.workspace-toolbar-prefs [data-toolbar-tool]')?.dataset.toolbarTool==='typechart'")
                        yield from js(view,"(()=>{const e=document.querySelector('.workspace-toolbar-prefs select');e.value='reports';e.nextElementSibling.click();return true;})()")
                        yield from ready(view,"document.querySelector('[data-toolbar-tool=reports]')")
                        yield from js(view,"document.querySelector('[data-toolbar-tool=reports] button:last-child').click();true")
                        yield from ready(view,"!document.querySelector('[data-toolbar-tool=reports]')")
                        yield from js(view,"document.querySelector('.workspace-toolbar-prefs > button:last-child').click();true")
                        yield from ready(view,"document.querySelector('.workspace-toolbar-prefs [data-toolbar-tool]')?.dataset.toolbarTool==='pokedex'")
                        assert ctx.settings.get("window.workspace.toolbar")==["pokedex","typechart","storyline","notes","timers","calculator"]
                        entry["actions"].append("reorder, add, remove and reset toolbar shortcuts")
                    if route=="#/settings/about":
                        yield from js(view,"document.querySelector('[data-settings-group=appearance]').click();true")
                        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==='#/settings/appearance'")
                        yield from js(view,"document.querySelector('.settings-subsections [data-section=layout]').click();true")
                        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==='#/settings/layout'")
                        yield from js(view,"location.hash='#/settings/about';true")
                        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==='#/settings/about'")
                        entry["actions"].append("navigate group and subsection then return to About")
                    if route=="#/pokedex":
                        yield from js(view,"(()=>{const e=document.querySelector('#dex-search');e.value='Pikachu';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.querySelectorAll('.dex-card').length===1")
                        entry["actions"].append("search Pikachu")
                        yield from js(view,"(()=>{const e=document.querySelector('#dex-search');e.value='';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                    entry["status"]="passed"
                except Exception as exc:entry["error"]=f"{type(exc).__name__}: {exc}"
                yield from capture(shell.main,name)
                record(entry)
            w=shell.ensure_workspace();w.show()
            for i,tool in enumerate(TOOL_TITLES,1):
                name=f"tool-{i:02d}-{tool}"
                entry={"name":name,"tool":tool,"status":"failed","actions":[]}
                pane=None
                try:
                    pane=shell.open_popout(tool,"standard","")
                    w.resize(470,600)
                    yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]') && document.querySelector('.popout-body').innerText.trim().length>0",25)
                    assert pane.window()==w and not pane.isFloating()
                    entry["controls"]=yield from inventory(pane.view,".popout-root")
                    yield from common_tool_controls(pane,tool,entry)
                    if tool=="calculator":
                        yield from calculator_keys(pane.view,entry)
                    if tool=="typechart":
                        yield from js(pane.view,"document.querySelector('.tc-controls [role=radio]').click();true")
                        yield from ready(pane.view,"document.querySelector('.typechart')")
                        entry["actions"].append("switch focused view to matrix")
                    if tool=="pokedex":
                        yield from js(pane.view,"(()=>{const e=document.querySelector('.popout-body input[type=search]');e.value='Pikachu';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        yield from ready(pane.view,"document.querySelectorAll('.dex-card').length===1")
                        yield from js(pane.view,"document.querySelector('.dex-card').click();true")
                        yield from ready(pane.view,"document.querySelector('.detail-head')")
                        entry["actions"].append("search and open Pikachu")
                    entry["status"]="passed"
                except Exception as exc:entry["error"]=f"{type(exc).__name__}: {exc}"
                yield from capture(w,name)
                record(entry)
                if pane is not None:pane.close()
                yield 250
            report["status"]="passed" if all(c["status"]=="passed" for c in report["cases"]) else "failed"
            report["coverage"]={"surfaces":len(report["cases"]),"controls_inventoried":sum(len(c.get("controls",[])) for c in report["cases"]),"recorded_actions":sum(len(c.get("actions",[])) for c in report["cases"]),"note":"Inventory is not proof of action execution; conditional, destructive and external actions require separate fixtures."}
        steps=workload()
        def advance():
            try:delay=next(steps)
            except StopIteration:pass
            except Exception as exc:report.update(status="failed",error=str(exc))
            else:QTimer.singleShot(delay,advance);return
            (out/"report.json").write_text(json.dumps(report,indent=2))
            shell.quit()
        QTimer.singleShot(0,advance)
        app.exec();server.stop();ctx.shutdown()
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
