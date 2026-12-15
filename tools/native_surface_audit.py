"""Broad native render/interaction inventory. Synthetic profile only.

Visits each documented main route and every floating tool independently.
Records actual completion, not just nonempty shell chrome. Captures failure
states and continues. Never blindly click destructive/external actions.
"""
import json,sys,tempfile,time,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QPoint,QTimer,Qt
from PySide6.QtWidgets import QApplication,QLabel
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,TOOL_TITLES

MAIN_ROUTES=[
"#/home","#/news","#/news/review","#/events","#/profile","#/pokedex","#/pokedex/25",
"#/collection","#/collection/showcases","#/collection/shinies","#/collection/hunts",
"#/tools","#/tools/typechart","#/tools/natures","#/tools/stats","#/tools/damage",
"#/tools/breeding","#/tools/team","#/tools/ev","#/tools/catch","#/tools/calculator",
"#/tools/timers","#/tools/items","#/tools/market","#/tools/locations","#/tools/notes","#/tools/links",
"#/live/reports","#/live/phenomena","#/live/legendaries","#/live/cave",
"#/guides","#/guides/storyline","#/guides/mine",
*["#/settings/"+s for s in ("appearance","layout","sprites","performance","home","language","startup","windows","shortcuts","notifications","sources","guides","updates","backup","data","about")]
]

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    video=os.environ.get('PMC_AUDIT_VIDEO')=='1'
    stage4=os.environ.get('PMC_STAGE4_SCREENSHOTS')=='1'
    capture_smoke=os.environ.get('PMC_STAGE4_CAPTURE_SMOKE')=='1'
    assert not capture_smoke or stage4
    fixed_only=os.environ.get('PMC_FIXED_PANELS_ONLY')=='1'
    full_showcase=os.environ.get('PMC_FULL_SHOWCASE')=='1'
    assert not (fixed_only and full_showcase)
    # Explicit, preliminary focused reproduction; default qualification is unchanged.
    raw_focus = os.environ.get("PMC_AUDIT_FOCUS_ROUTES")
    focus_routes = json.loads(raw_focus) if raw_focus is not None else None
    focus_connected = os.environ.get("PMC_AUDIT_FOCUS_CONNECTED") == "1"
    if focus_routes is not None:
        assert stage4 and full_showcase and not fixed_only
        assert os.environ.get("PMC_STAGE4_WIDGET_ACTIONS") != "1"
        assert isinstance(focus_routes,list) and all(isinstance(r,str) for r in focus_routes)
        assert len(set(focus_routes)) == len(focus_routes) and set(focus_routes) <= set(MAIN_ROUTES)
        assert focus_routes or focus_connected
    else:
        assert not focus_connected
    event_widget_only=os.environ.get('PMC_EVENT_WIDGET_ONLY')=='1'
    assert not event_widget_only or fixed_only
    fixed_phase=fixed_only
    chapter="01 • Main application" if full_showcase else ""
    started=time.monotonic()
    video_offset=max(0,time.time()-float(os.environ.get("PMC_RECORD_EPOCH",time.time())))
    report={"recording_start_offset_seconds":round(video_offset,3),"source_commit":os.environ.get("GITHUB_SHA","local"),"status":"incomplete","fixture":"isolated synthetic profile; no game or external accounts","cases":[]}
    report["qt_platform"]=app.platformName()
    report["desktop"]=[{"width":s.geometry().width(),"height":s.geometry().height(),"device_pixel_ratio":s.devicePixelRatio()} for s in app.screens()]
    report["stage4_screenshot_mode"]=stage4
    report["inventory_scope"]="Active rendered controls; aria-hidden Pokédex background is inventoried on the catalog route, not behind its modal. Inventory is not action coverage."
    report["renderer_terminations"]=[]
    if focus_routes is not None:
        report["focus"]={"routes":focus_routes,"connected_tour":focus_connected,"scope":"focused reproduction only; not full surface qualification"}
    with tempfile.TemporaryDirectory(prefix="surface-audit-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        ctx.settings.update({"window.workspace.separate_tools":fixed_only or full_showcase,"window.workspace.follow_panel_width":True,"app.onboarded":True,"app.language":"en","app.last_route":"#/home",
            "live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,"reference.auto_update":False,
            "app_updates.auto_check":False,"backup.auto_hours":0,"game.watch":False})
        run=ctx.guides.create_run("QA Local","Audit","kanto")
        # Populate independent synthetic content, never owner data.
        note=ctx.notes.create({"title":"QA hunt plan","body":"Route 119 • prepare supplies","tags":["audit","hunt"]})
        owned=ctx.box.save({"species_id":25,"nickname":"QA Pikachu","level":50,"shiny":True,"run_id":run["id"]})
        owned2=ctx.box.save({"species_id":133,"nickname":"QA Eevee","level":25,"run_id":run["id"]})
        showcase=ctx.showcases.save({"name":"QA Showcase","template":"grid","entries":[owned["id"],owned2["id"]],"options":{"show":{"level":False}}})
        guide=ctx.cguides.create({"title":"QA daily checklist","scope":"daily","description":"Synthetic QA guide",
            "steps":[{"kind":"check","text":"Prepare supplies"},{"kind":"check","text":"Review daily route"}]})
        ctx.timers.create(name="QA preparation",seconds=300,sound=False,notify=False)
        server=CompanionServer(ctx,0).start();shell=QtShell(ctx,server,app)
        shell.main.resize(1280,820);shell.main.show()
        if stage4 and app.platformName()=="windows":
            available=shell.main.screen().availableGeometry()
            shell.main.resize(min(1280,available.width()-40),min(820,available.height()-65))
        baseline_main_size=shell.main.size()
        def renderer_terminated(status,exit_code):
            event={"status":str(status),"exit_code":exit_code,"elapsed_seconds":round(time.monotonic()-started,3)}
            report["renderer_terminations"].append(event)
            with (out/"renderer-terminations.jsonl").open("a",encoding="utf-8") as fp:
                fp.write(json.dumps(event)+"\n")
            print("Qt main renderer terminated:",event,flush=True)
        shell.main.view.page().renderProcessTerminated.connect(renderer_terminated)
        if video: shell.main.move(12,40)
        caption=None
        if video:
            caption=QLabel('Native QA tour • synthetic profile')
            caption.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
            caption.setStyleSheet('background:#10141e;color:#eef1f7;padding:8px;font-size:15px;')
            caption.setGeometry(12,950,1570,40);caption.show()
        def stage(label):
            if caption is not None:caption.setText((chapter+"  |  " if full_showcase else 'Fixed panels • main minimized  |  ' if fixed_phase else 'Independent widget action review  |  ' if os.environ.get('PMC_STAGE4_WIDGET_ACTIONS')=='1' else 'Connected compatibility / main app QA  |  ')+label)
            if video:
                report.setdefault("timeline",[]).append({"elapsed_seconds":round(time.monotonic()-started,2),"approx_video_seconds":round(video_offset+time.monotonic()-started,2),"chapter":chapter,"label":label})
        def js(view,expr):
            probe_started=time.monotonic()
            r=[];view.page().runJavaScript(expr,r.append)
            deadline=time.monotonic()+15
            def probe_diagnostic(status):
                timeline=report.get("timeline",[])
                with (out/"probe-diagnostics.jsonl").open("a",encoding="utf-8") as fp:
                    fp.write(json.dumps({"status":status,"expression":expr,
                        "stage":timeline[-1]["label"] if timeline else None,
                        "elapsed_seconds":round(time.monotonic()-started,3),
                        "probe_seconds":round(time.monotonic()-probe_started,3)},
                        ensure_ascii=False)+"\n")
            while not r:
                if time.monotonic()>deadline:
                    probe_diagnostic("timeout")
                    raise RuntimeError("JS probe timeout: "+expr[:500])
                yield 25
            if time.monotonic()-probe_started>=1:probe_diagnostic("slow")
            if any(token in expr for token in ('.click(', 'dispatchEvent(', '.requestSubmit(', 'location.hash=', '.focus(', '.value=', '.checked=')):
                # Probe trace supplements, never substitutes for assertions.
                with (out/"interaction-trace.jsonl").open("a",encoding="utf-8") as log:
                    log.write(json.dumps({"elapsed_seconds":round(time.monotonic()-started,3),
                        "expression":expr,"result":r[0]},ensure_ascii=False,default=str)+"\n")
            if video and ('.click()' in expr or 'dispatchEvent' in expr):yield 350
            return r[0]
        def ready(view,expr,seconds=15):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if (yield from js(view,"Boolean("+expr+")")):return
                yield 100
            raise RuntimeError("render did not complete: "+expr)
        def fit_capture_window(win, right=False):
            area=win.screen().availableGeometry()
            if shell.caps["position"]:
                x=area.right()-win.width()-19 if right else win.x()
                win.move(max(area.left(),min(x,area.right()-win.width()+1)),
                         max(area.top(),min(win.y(),area.bottom()-win.height()+1)))
        def capture(win,name):
            stage(name)
            # Dismiss unrelated prior route toasts only after interaction
            # assertions; do not remove app notifications in normal use.
            if win is shell.main:
                if stage4 and app.platformName()=="windows":
                    win.raise_()
                    win.activateWindow()
                    yield 250
                yield from js(shell.main.view,"document.querySelectorAll('.toast .icon-btn').forEach(b=>b.click());true")
            yield 1800 if video else 250
            if os.environ.get("PMC_FULL_PRODUCT_AUDIT")=="1":
                probe=getattr(win,"view",None)
                if probe is None:probe=getattr(win,"toolbar",None)
                if probe is not None and hasattr(probe,"page"):
                    controls=yield from inventory(probe,"body")
                    route_now=yield from js(probe,"location.hash")
                    with (out/"runtime-controls.jsonl").open("a",encoding="utf-8") as log:
                        log.write(json.dumps({"capture":name+".png","route":route_now,
                            "controls":controls},ensure_ascii=False)+"\n")
            if stage4 and win is not shell.main and hasattr(win,"separate") and not win.separate:
                # The Windows native grab of this translucent attached window
                # is unreliable; preserve the real composited desktop instead.
                fit_capture_window(win,right=True)
                win.raise_()
                yield 350
                assert win.screen().grabWindow(0).save(str(out/(name+".png"))),name
                report.setdefault("composited_attached_captures",[]).append(name+".png")
            else:
                if stage4 and win is shell.main and app.platformName()=="windows":
                    # HWND-based QScreen grabs returned a cached Home image on
                    # the Windows runner. The desktop (window 0) grab is live.
                    # Capture the actual visible window area, never a fake UI.
                    from PySide6.QtCore import QRect,QPoint
                    screen=win.screen()
                    area=screen.availableGeometry()
                    client=QRect(win.mapToGlobal(QPoint(0,0)),win.size())
                    visible=area.contains(client)
                    crop=client.intersected(area)
                    route_now=yield from js(win.view,"location.hash")
                    report.setdefault("main_capture_geometry",[]).append({"file":name+".png","route":route_now,"fully_on_screen":visible,"frame":str(client),"available":str(area),"method":"live desktop crop","active":win.isActiveWindow()})
                    if not visible:report.setdefault("capture_gates",[]).append({"file":name+".png","reason":"requested native client exceeds available desktop","route":route_now})
                    assert not crop.isEmpty(),(name,client,area)
                    origin=screen.geometry().topLeft()
                    pix=screen.grabWindow(0,crop.x()-origin.x(),crop.y()-origin.y(),crop.width(),crop.height())
                    assert not pix.isNull() and pix.save(str(out/(name+".png"))),name
                else:
                    assert win.screen().grabWindow(win.winId()).save(str(out/(name+".png"))),name
        def record(entry):
            entry["elapsed_seconds"]=round(time.monotonic()-started,2)
            report["cases"].append(entry)
            (out/"report.json").write_text(json.dumps(report,indent=2))
            print(entry["name"],entry["status"],entry.get("error",""),flush=True)
        def inventory(view,selector):
            # Snapshot once per state; never rescan the entire catalog for every
            # 100-control transport chunk. The obscured Dex grid is covered by
            # its own route, not every screenshot of the modal above it.
            query=", ".join(selector+" "+x for x in ("button","input","select","textarea","[role=tab]","[role=button]","[role=radio]","[role=checkbox]","[role=switch]","summary","a[href]","[contenteditable=true]"))
            template='(()=>{\n  const query=QUERY;\n  const activeDex=document.querySelector(\'#main .dex-summary-back .dex-summary[aria-modal="true"]\');\n  const coveredBackground=activeDex&&document.querySelector(\'#main .dex-page[aria-hidden="true"]\');\n  const nodes=document.querySelectorAll(query);\n  const controls=[];\n  for(const e of nodes){\n    // The catalog remains mounted for scroll/filter restoration, but it is not\n    // part of the active dialog. Its controls are inventoried on #/pokedex.\n    if(coveredBackground&&coveredBackground.contains(e))continue;\n    if(!e.getClientRects().length)continue;\n    controls.push({tag:e.tagName,label:(e.getAttribute(\'aria-label\')||e.title||e.textContent||e.name||e.type||\'\').trim().slice(0,160),disabled:!!e.disabled||e.getAttribute(\'aria-disabled\')===\'true\',id:e.id||null,role:e.getAttribute(\'role\'),type:e.getAttribute(\'type\'),name:e.getAttribute(\'name\'),checked:e.matches(\'input[type=checkbox],input[type=radio]\')?e.checked:e.getAttribute(\'aria-checked\'),pressed:e.getAttribute(\'aria-pressed\'),min:e.getAttribute(\'min\'),max:e.getAttribute(\'max\'),step:e.getAttribute(\'step\'),options:e.tagName===\'SELECT\'?[...e.options].map(o=>({value:o.value,label:o.textContent,disabled:o.disabled})):null,href:e.tagName===\'A\'?e.getAttribute(\'href\'):null});\n  }\n  // One DOM pass, bounded Qt IPC. No retained DOM nodes or repeated layout scans.\n  const chunks=[];\n  for(let i=0;i<controls.length;i+=100)chunks.push(JSON.stringify(controls.slice(i,i+100)));\n  window.__pmcAuditInventoryChunks=chunks;\n  return JSON.stringify({count:controls.length,chunks:chunks.length,excludedBackground:!!coveredBackground});\n})()'
            meta=json.loads((yield from js(view,template.replace("QUERY",json.dumps(query),1))))
            controls=[]
            for i in range(meta["chunks"]):
                expr="(()=>{const a=window.__pmcAuditInventoryChunks;const value=a["+str(i)+"];if("+str(i+1)+"===a.length)delete window.__pmcAuditInventoryChunks;return value;})()"
                controls.extend(json.loads((yield from js(view,expr))))
                yield 25
            assert len(controls)==meta["count"],meta
            if not meta["chunks"]:yield from js(view,"delete window.__pmcAuditInventoryChunks;true")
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
            if full_showcase:
                stage(entry["name"]+" • tool appearance controls")
                yield 1400
                assert pane.screen().grabWindow(0).save(str(out/(entry["name"]+"-appearance.png")))
            yield from js(view,"document.querySelector('.popout-foot .ts-btn').click();true")
            yield from ready(view,"!document.querySelector('.ts-pop')")
            entry["actions"].append("close tool appearance dialog")
            routes={"storyline":"#/guides?jump=1","pokedex":"#/pokedex","reports":"#/live/reports","phenomena":"#/live/phenomena","typechart":"#/tools/typechart","natures":"#/tools/natures","breeding":"#/tools/breeding","legendaries":"#/live/legendaries","cave":"#/live/cave","notes":"#/tools/notes","items":"#/tools/items","showcase":"#/collection/showcases","customguide":"#/guides/mine","locations":"#/tools/locations","box":"#/collection","calculator":"#/tools/calculator","timers":"#/tools/timers","events":"#/events","market":"#/tools/market"}
            # Check the footer command actually navigates the main application.
            yield from js(shell.main.view,"location.hash='#/home';true")
            yield from ready(shell.main.view,"document.querySelector('#main')?.dataset.renderedRoute==='#/home'")
            yield from js(view,"document.querySelector("+json.dumps('.popout-foot button[aria-label="Open in main"]')+").click();true")
            if stage4 and tool=="breeding":
                # Main retains its selected tab. A workspace Preview does not
                # imply the user wants their existing saved Plan replaced.
                yield from ready(shell.main.view,"document.querySelector('#main')?.dataset.renderStatus==='ready' && location.hash.split('?')[0]==='#/tools/breeding' && (document.querySelector('.offspring-card') || document.querySelector('.hub-breeding') || document.querySelector('.parent-card'))",30)
            else:
                yield from ready(shell.main.view,"document.querySelector('#main')?.dataset.renderStatus==='ready' && location.hash==="+json.dumps(routes[tool]),30)
            entry["actions"].append("Open in main → "+routes[tool])

        def check_opacity(pane, entry):
            if not shell.caps["window_opacity"]:
                return
            tool = pane.tool
            percent = ctx.settings.get(f"window.{tool}.window_opacity")
            glass = ctx.settings.get("window.workspace.glass") and not ctx.settings.get("appearance.high_contrast")
            expected = percent / 100 if glass and tool != "showcase" else 1.0
            actual = pane.windowOpacity()
            entry.update(native_window_opacity=actual, expected_window_opacity=expected,
                         tool_opacity_percent=percent, launcher_opacity=shell.workspace.windowOpacity())
            assert abs(actual - expected) < .02, (tool, "window opacity", actual, expected, percent)

        def exercise_opacity(pane, entry):
            # Keep custom settings out of the default showcase and its recordings.
            if not fixed_only or not shell.caps["window_opacity"]:
                return
            from companion.shell.qt_shell import _settings_set
            key = f"window.{pane.tool}.window_opacity"
            original = ctx.settings.get(key)
            assert original == 100 and entry["native_window_opacity"] == 1.0, entry["name"]
            assert abs(entry["launcher_opacity"] - .88) < .02, entry["name"]
            try:
                for percent in (63, original):
                    _settings_set(ctx, {key: percent})
                    yield 250
                    expected = 1.0 if pane.tool == "showcase" else percent / 100
                    deadline = time.monotonic() + 3
                    while abs(pane.windowOpacity() - expected) >= .02 and time.monotonic() < deadline:
                        yield 100
                    assert ctx.settings.get(key) == percent, (key, percent)
                    sample = entry.setdefault("opacity_changes", {}).setdefault(str(percent), {})
                    check_opacity(pane, sample)
                    assert sample["expected_window_opacity"] == expected, (key, sample)
                    assert sample["launcher_opacity"] == entry["launcher_opacity"], (key, sample)
                    if percent != original:
                        yield from capture(pane, entry["name"] + "-opacity")
            finally:
                if ctx.settings.get(key) != original:
                    _settings_set(ctx, {key: original})

        def workload():
            nonlocal fixed_phase,chapter
            view=shell.main.view
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            if event_widget_only:
                from datetime import datetime, timedelta, timezone
                from companion.shell.qt_shell import _settings_set
                now=datetime.now(timezone.utc)
                fixtures=[e for e in ctx.news.snapshot["events"] if any(r.get("kind")=="pokemon" for p in e.get("prizes",[]) for r in p.get("rewards",[]))]
                assert len(fixtures)>=4
                ctx.news.snapshot["events"]=[{**e,"starts":(now+timedelta(days=i+1)).isoformat(),"ends":(now+timedelta(days=i+1,hours=1)).isoformat(),"confirmed_status":None,"registration_starts":None,"catch_ends":None} for i,e in enumerate(fixtures[:4])]
                # A long event name must shrink alongside the art and chevron.
                ctx.news.snapshot["events"][0]["title"]="QA tournament with a deliberately long event title for the compact viewport"
                w=shell.ensure_workspace();w.show()
                shell.main.showMinimized()
                for orientation in ("horizontal","vertical"):
                    entry={"name":"event-widget-"+orientation,"status":"failed","actions":[]}
                    pane=None
                    try:
                        _settings_set(ctx,{"window.workspace.orientation":orientation,"window.workspace.panel_size":"medium"})
                        yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation))
                        pane=shell.open_popout("events","standard","")
                        yield from ready(pane.view,"document.querySelectorAll('.eventhub-compact-row').length===4 && document.querySelector('[data-event-feed-auto=off]')",30)
                        yield 350
                        assert pane.isFloating() and shell.main.isMinimized()
                        assert pane.width()==430 and pane.height()==420,(pane.width(),pane.height())
                        viewport=json.loads((yield from js(pane.view,"(()=>{const b=document.querySelector('.popout-body');return JSON.stringify({width:b.clientWidth,height:b.clientHeight,contentHeight:b.scrollHeight,contentWidth:b.scrollWidth});})()")))
                        entry["opening_viewport"]=viewport
                        yield from capture(pane,entry["name"])
                        assert viewport["contentHeight"]<=viewport["height"]+2,viewport
                        assert viewport["contentWidth"]<=viewport["width"]+2,viewport
                        entry["actions"].append("Four prize events, disabled automatic updates and source status fit the standard independent widget")
                        _settings_set(ctx,{"window.workspace.panel_size":"small"})
                        yield from ready(pane.view,"innerWidth===380 && document.querySelectorAll('.eventhub-compact-row').length===4")
                        yield from capture(pane,entry["name"]+"-small")
                        assert (pane.width(),pane.height())==(380,300)
                        small=json.loads((yield from js(pane.view,"""(()=>{
                            const body=document.querySelector('.popout-body');
                            const title=body.querySelector('.eventhub-compact-row strong.ellipsis');
                            return JSON.stringify({width:body.clientWidth,contentWidth:body.scrollWidth,
                                truncated:title.scrollWidth>title.clientWidth,fullTitle:title.title===title.textContent});
                        })()""")))
                        entry["small_viewport"]=small
                        assert small["contentWidth"]<=small["width"]+2,small
                        assert small["truncated"] and small["fullTitle"],small
                        entry["actions"].append("Small panel fits horizontally with the full event title available on hover")
                        entry["status"]="passed"
                    except Exception as exc:entry["error"]=repr(exc)
                    record(entry)
                    if pane is not None:pane.close()
                    yield 200
                report["status"]="passed" if len(report["cases"])==2 and all(c["status"]=="passed" for c in report["cases"]) else "failed"
                report["coverage"]={"surfaces":2,"scope":"focused standard and small Events widget geometry with four synthetic prize events and updates disabled"}
                return
            if os.environ.get("PMC_STAGE4_WIDGET_ACTIONS")=="1":
                from stage4_widget_actions import audit_widgets
                orientation=os.environ.get("PMC_AUDIT_WIDGET_ORIENTATION", "both")
                assert orientation in ("both","horizontal","vertical"),orientation
                orientations=("horizontal","vertical") if orientation=="both" else (orientation,)
                yield from audit_widgets(ctx,shell,js,ready,record,inventory,calculator_keys,out,stage=stage,orientations=orientations)
                expected={(o,t) for o in orientations for t in TOOL_TITLES}
                actual=[(c.get("orientation"),c.get("tool")) for c in report["cases"]]
                report["widget_orientations"]=list(orientations)
                report["status"]="passed" if len(actual)==len(expected) and set(actual)==expected and all(c["status"]=="passed" for c in report["cases"]) else "failed"
                report["coverage"]={"surfaces":len(report["cases"]),"controls_inventoried":sum(len(c.get("controls",[])) for c in report["cases"]),"recorded_actions":sum(len(c.get("actions",[])) for c in report["cases"]),"scope":"independent widgets, actual appearance actions and selected functional actions; not exhaustive"}
                return
            if capture_smoke:
                import hashlib
                signatures=[]
                for route,selector,label in (("#/home",".home-v3","home"),("#/tools/natures",".natures-main","natures"),("#/settings/appearance",".theme-grid","appearance")):
                    yield from js(view,"location.hash="+json.dumps(route)+";true")
                    yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(route)+" && document.querySelector("+json.dumps(selector)+")",30)
                    filename="capture-smoke-"+label
                    yield from capture(shell.main,filename)
                    signatures.append(hashlib.sha256((out/(filename+".png")).read_bytes()).hexdigest())
                    record({"name":filename,"status":"passed","route":route,"actions":["real route rendered before live native capture"]})
                assert len(set(signatures))==3,("stale main screenshots",signatures)
                assert not report.get("capture_gates"),report.get("capture_gates")
                report["status"]="passed"
                return
            if full_showcase:
                w=shell.ensure_workspace();w.show()
                if shell.caps["position"]:
                    if stage4:fit_capture_window(w,right=True)
                    else:w.move(1150,5)
                yield from ready(w.toolbar,"document.querySelector('.ws-clock')")
                stage("Default startup • main and independent horizontal toolbar together")
                yield 3500
                if focus_routes is None:
                    from native_event_feed_check import audit_live_event_feed
                    yield from audit_live_event_feed(ctx,shell,w,js,ready,capture,record)
            for i,route in enumerate([] if fixed_only else MAIN_ROUTES,1):
                if focus_routes is not None and route not in focus_routes:continue
                name=f"main-{i:02d}-"+route[2:].replace("/","-")
                entry={"name":name,"route":route,"status":"failed","actions":[]}
                try:
                    stage(name)
                    yield from js(view,"location.hash="+json.dumps(route)+";true")
                    expected="#/tools" if route=="#/tools/damage" else route
                    yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(expected),30)
                    if expected!=route:entry["actions"].append("obsolete damage route redirects to Tools")
                    entry["controls"]=yield from inventory(view,"#main")
                    if route=="#/events":
                        yield from ready(view,"document.querySelector('.eventhub-filters')")
                        yield from js(view,"document.querySelector('[data-event-filter=archive]').click();true")
                        yield from js(view,"(()=>{const q=document.querySelector('.eventhub-filters input');q.focus();q.value='Escavalier';q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.activeElement===document.querySelector('.eventhub-filters input') && document.querySelectorAll('.eventhub-card').length===1 && document.querySelector('.eventhub-card').textContent.includes('Armored Duelist')")
                        yield from js(view,"(()=>{const q=document.querySelector('.eventhub-filters input');q.value='';q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        yield from js(view,"document.querySelector('.eventhub-actions button').click();true")
                        yield from ready(view,"Array.from(document.querySelectorAll('.qa-item')).some(b=>b.title.includes('Event Hub'))")
                        yield from js(view,"document.querySelector('.eventhub-actions button').click();true")
                        yield from ready(view,"!Array.from(document.querySelectorAll('.qa-item')).some(b=>b.title.includes('Event Hub'))")
                        entry["actions"].append("search by reward, retain focus, pin and unpin Event Hub")
                        yield from js(view,"document.querySelector('[data-event-filter=pvp]').click();true")
                        yield from ready(view,"!document.querySelector('[data-event-open=\"forum-event-202147\"]')")
                        yield from js(view,"document.querySelector('[data-event-filter=archive]').click();true")
                        yield from ready(view,"document.querySelector('[data-event-open=forum-event-202147]')")
                        yield from js(view,"document.querySelector('[data-event-open=forum-event-202147]').click();true")
                        yield from ready(view,"document.querySelector('.eventhub-placements')")
                        assert (yield from js(view,"document.querySelectorAll('.eventhub-placement').length"))>=3
                        entry["actions"].append("PvP filter and source-backed multi-placement prizes")
                        yield from capture(shell.main,"eventhub-pvp-detail")
                        yield from js(view,"location.hash='#/events/forum-event-202099';true")
                        yield from ready(view,"document.querySelector('.eventhub-targets') && document.querySelectorAll('.eventhub-target').length===5")
                        yield from ready(view,"document.querySelector('.eventhub-target .eventhub-dex-link')")
                        yield from js(view,"document.querySelector('.eventhub-target .eventhub-dex-link').click();true")
                        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==='#/pokedex/594'",30)
                        entry["actions"].append("event catch target opens exact mapped Pokédex species")
                        yield from js(view,"location.hash='#/events/forum-event-202099';true")
                        yield from ready(view,"document.querySelectorAll('.eventhub-target').length===5")
                        yield from capture(shell.main,"eventhub-catch-detail")
                        yield from js(view,"location.hash='#/events';true")
                        yield from ready(view,"document.querySelector('.eventhub-filters')")
                    if route=="#/profile":
                        yield from js(view,"(()=>{const e=document.querySelector('.connected-profile select');if(!e)return false;e.value="+json.dumps(run["id"])+";e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.querySelectorAll('.profile-badge').length===8 && document.querySelectorAll('.profile-region-segments > span').length===40")
                        yield from js(view,"document.querySelector('[data-badge-number=\"1\"]').click();true")
                        yield from ready(view,"document.querySelector('[data-badge-number=\"1\"]').getAttribute('aria-pressed')==='true'")
                        yield from js(view,"document.querySelector('[data-badge-region=johto]').click();true")
                        yield from ready(view,"document.querySelector('[data-badge-number=\"1\"]').getAttribute('aria-label').includes('Zephyr')")
                        yield from js(view,"document.querySelector('[data-league-complete]').click();true")
                        yield from ready(view,"document.querySelector('[data-league-complete]').getAttribute('aria-pressed')==='true'")
                        assert (yield from js(view,"document.querySelector('[data-badge-region=kanto]').dataset.regionEarned==='1' && document.querySelectorAll('[data-badge-region=kanto] .profile-region-segments .earned').length===1 && document.querySelector('[data-badge-region=johto]').dataset.regionLeague==='true' && document.querySelector('[data-badge-region=kanto]').dataset.regionLeague==='false'"))
                        yield from js(view,"document.querySelector('[data-badge-region=kanto]').click();true")
                        yield from ready(view,"document.querySelector('[data-badge-number]').getAttribute('aria-pressed')==='true' && document.querySelector('[data-league-complete]').getAttribute('aria-pressed')==='false'")
                        yield from js(view,"document.querySelector('[data-badge-region=johto]').click();true")
                        yield from ready(view,"document.querySelector('[data-league-complete]').getAttribute('aria-pressed')==='true'")
                        entry["actions"].append("40 regional progress indicators; mark Kanto badge and Johto league; verify independent state across region switches")
                        original=ctx.settings.get("home.sections")
                        # Exercise the actual settings UI: direct storage writes
                        # do not notify or update the already loaded web view.
                        yield from js(view,"location.hash='#/settings/home';true")
                        yield from ready(view,"document.querySelector('.home-order-row[data-section=progress] input')")
                        for key in ("progress","timers","notes"):
                            selector=".home-order-row[data-section="+key+"] input"
                            yield from ready(view,"document.querySelector("+json.dumps(selector)+") && !document.querySelector("+json.dumps(selector)+").checked")
                            yield from js(view,"document.querySelector("+json.dumps(selector)+").click();true")
                            deadline=time.monotonic()+8
                            while key not in ctx.settings.get("home.sections"):
                                if time.monotonic()>deadline:raise RuntimeError("Home setting did not persist: "+key)
                                yield 100
                            yield from ready(view,"document.querySelector("+json.dumps(selector)+")?.checked && !document.querySelector('.home-order[aria-busy=true]')")
                        # Explicit UI saves use schema 3 to preserve the chosen order across migrations.
                        schema=ctx.settings.get("home.sections_schema")
                        sections=ctx.settings.get("home.sections")
                        entry["home_saved"]={"schema":schema,"sections":sections}
                        assert schema==3, ("Home UI save expected schema 3",entry["home_saved"])
                        expected_sections=[*original,"progress","timers","notes"]
                        assert sections==expected_sections, ("Home module order",expected_sections,sections)
                        yield from js(view,"location.hash='#/home';true")
                        yield from ready(view,"document.querySelectorAll('.home-region-row').length===5 && document.querySelector('.home-timers [data-home-timer]') && document.querySelector('.home-notes [data-home-note]')",30)
                        progress=json.loads((yield from js(view,"JSON.stringify(Array.from(document.querySelectorAll('.home-region-row'),e=>[e.dataset.homeRegion,e.dataset.earned,e.dataset.league]))")))
                        entry["home_progress"]=progress
                        assert ["kanto","1","false"] in progress and ["johto","0","true"] in progress, ("Home regional progress",progress)
                        yield from js(view,"document.querySelector('.home-progression').scrollIntoView({block:'start'});true")
                        yield from capture(shell.main,"home-custom-progression-timers-notes")
                        yield from js(view,"location.hash='#/settings/home';true")
                        yield from ready(view,"document.querySelector('.home-order-row[data-section=progress] input')?.checked")
                        for key in ("progress","timers","notes"):
                            selector=".home-order-row[data-section="+key+"] input"
                            yield from js(view,"document.querySelector("+json.dumps(selector)+").click();true")
                            deadline=time.monotonic()+8
                            while key in ctx.settings.get("home.sections"):
                                if time.monotonic()>deadline:raise RuntimeError("Home setting not removed: "+key)
                                yield 100
                            yield from ready(view,"!document.querySelector("+json.dumps(selector)+")?.checked && !document.querySelector('.home-order[aria-busy=true]')")
                        restored=ctx.settings.get("home.sections")
                        entry["home_restored"]=restored
                        assert restored==original, ("Home order after removing optional modules",original,restored)
                        yield from js(view,"location.hash='#/profile';true")
                        yield from ready(view,"document.querySelectorAll('.profile-badge').length===8")
                        entry["actions"].append("optional Home modules render persisted badge/league, existing timer and note; restore original dashboard")
                    if route.startswith("#/settings"):
                        assert (yield from js(view,"document.querySelectorAll('.settings-nav [data-settings-group]').length"))==6
                    if route=="#/tools/typechart":
                        yield from ready(view,"document.querySelectorAll('.typechart td[data-r]').length===289")
                        yield from js(view,"document.querySelector('.typechart td.x2').click();true")
                        yield from ready(view,"document.querySelector('.typechart td.hl-x') && document.querySelector('.tc-readout button')")
                        if full_showcase:yield from capture(shell.main,"typechart-selected-matchup")
                        yield from js(view,"document.querySelector('.tc-readout button').click();true")
                        yield from ready(view,"!document.querySelector('.tc-readout button')")
                        entry["actions"].append("select real 17-type matrix cell; read multiplier and unlock")
                    if route=="#/tools/natures":
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===25")
                        yield from js(view,"document.querySelectorAll('.natures-main [role=radio]')[1].click();true")
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===8")
                        if full_showcase:yield from capture(shell.main,"natures-filtered")
                        yield from js(view,"document.querySelector('.natures-main [role=radio]').click();true")
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===25")
                        entry["actions"].append("filter by stat, verify eight applicable natures, restore full list")
                    if route=="#/tools/calculator":
                        yield from calculator_keys(view,entry)
                        yield from ready(view,"document.querySelector('.calc-main .calc-library')")
                    if route=="#/tools/notes":
                        yield from js(view,"document.querySelector('.note-row').click();true")
                        yield from ready(view,"document.querySelector('.note-editor')")
                        yield from js(view,"(()=>{const e=document.querySelector('.note-body');e.value='QA edited hunt plan';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        deadline=time.monotonic()+10
                        while ctx.notes.get(note["id"])["body"]!="QA edited hunt plan":
                            if time.monotonic()>deadline:raise RuntimeError("note edit did not persist")
                            yield 150
                        entry["actions"].append("edit seeded note and verify backend persistence")
                    if route=="#/collection":
                        yield from ready(view,"document.querySelector('.box-card')")
                        yield from js(view,"document.querySelector('.box-card').click();true")
                        yield from ready(view,"document.querySelector('.detail-head')")
                        entry["actions"].append("open populated collection entry")
                    if route=="#/collection/showcases":
                        yield from ready(view,"document.querySelectorAll('.sc-preview .sc-item').length===2")
                        assert not (yield from js(view,"document.querySelector('.sc-preview').innerText.includes('Lv 50')"))
                        yield from js(view,"document.querySelector('[data-show-field=level] input').click();true")
                        yield from ready(view,"document.querySelector('.sc-preview').innerText.includes('Lv 50')")
                        assert ctx.showcases.get(showcase["id"])["options"]["show"]["level"]
                        yield from js(view,"document.querySelector('[data-show-field=level] input').click();true")
                        yield from ready(view,"!document.querySelector('.sc-preview').innerText.includes('Lv 50')")
                        assert not ctx.showcases.get(showcase["id"])["options"]["show"]["level"]
                        yield from js(view,"(()=>{const e=document.querySelector('[data-showcase-template]');e.value='featured';e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.querySelector('.sc-preview .sc-featured') && !document.querySelector('.sc-preview-nav').hidden")
                        before=yield from js(view,"document.querySelector('.sc-preview .sc-name').textContent")
                        yield from js(view,"document.querySelector('[data-showcase-next]').click();true")
                        yield from ready(view,"document.querySelector('.sc-preview .sc-name').textContent!=="+json.dumps(before))
                        yield from js(view,"document.querySelector('[data-showcase-previous]').click();true")
                        yield from ready(view,"document.querySelector('.sc-preview .sc-name').textContent==="+json.dumps(before))
                        yield from js(view,"(()=>{const e=document.querySelector('[data-showcase-template]');e.value='grid';e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.querySelectorAll('.sc-preview .sc-item').length===2 && document.querySelector('.sc-preview-nav').hidden")
                        entry["actions"].append("showcase field visibility saved and rendered; switch featured/grid and navigate both directions")
                    if route=="#/guides/mine":
                        yield from ready(view,"document.querySelector('.cg-card')")
                        yield from js(view,"document.querySelector('.cg-card').click();true")
                        yield from ready(view,"document.querySelector('.cg-check input')")
                        yield from js(view,"document.querySelector('.cg-check input').click();true")
                        yield from ready(view,"document.querySelector('.cg-check input')?.checked")
                        deadline=time.monotonic()+10
                        while ctx.cguides.get(guide["id"])["done"]!=1:
                            if time.monotonic()>deadline:raise RuntimeError("guide progress not persisted")
                            yield 100
                        entry["actions"].append("complete a custom guide step and verify persisted progress")
                    if route=="#/tools/timers":
                        yield from ready(view,"document.querySelector('.tm-card[data-state=idle]')")
                        yield from js(view,"document.querySelector('.tm-card .tm-actions button').click();true")
                        yield from ready(view,"document.querySelector('.tm-card[data-state=running]')")
                        yield from js(view,"document.querySelector('.tm-card .tm-actions button').click();true")
                        yield from ready(view,"document.querySelector('.tm-card[data-state=paused]')")
                        yield from js(view,"document.querySelector('.tm-card .tm-actions button:nth-child(2)').click();true")
                        yield from ready(view,"document.querySelector('.tm-card[data-state=idle]')")
                        entry["actions"].append("start, pause and reset a real timer")
                    if stage4:
                        from stage4_extended_check import exercise_main
                        yield from exercise_main(ctx,shell,route,js,ready,capture,entry)
                    if stage4 and route in ("#/settings/sprites","#/settings/performance"):
                        from stage4_settings_check import exercise_settings
                        yield from exercise_settings(ctx,shell,route,js,ready,capture,entry)
                    if route=="#/settings/notifications":
                        for key in (("alpha","phenomena","swarm","other","test","timer") if stage4 else ("alpha","swarm")):
                            selector='.notify-channels[data-notify-key="notify.'+key+'"] input'
                            previous=ctx.settings.get("notify."+key)
                            yield from ready(view,"document.querySelectorAll("+json.dumps(selector)+").length===2")
                            # Gray cycle reaches every combination and returns to the original.
                            # The previous reverse-order cycle missed one combination.
                            states={previous}
                            for index,channel in ((1,"os"),(0,"toast"),(1,"os"),(0,"toast")):
                                current=ctx.settings.get("notify."+key)
                                channels=set(("toast","os")) if current=="both" else set() if current=="off" else {current}
                                channels.symmetric_difference_update({channel})
                                wanted="both" if len(channels)==2 else next(iter(channels),"off")
                                yield from js(view,"document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"].click();true")
                                deadline=time.monotonic()+10
                                while ctx.settings.get("notify."+key)!=wanted:
                                    if time.monotonic()>deadline:raise RuntimeError("notification channel not persisted: "+key+" -> "+wanted)
                                    yield 100
                                built="true" if wanted in ("toast","both") else "false"
                                native="true" if wanted in ("os","both") else "false"
                                yield from ready(view,"(()=>{const a=document.querySelectorAll("+json.dumps(selector)+");return a.length===2&&!a[0].disabled&&!a[1].disabled&&a[0].checked==="+built+"&&a[1].checked==="+native+";})()")
                                states.add(wanted)
                                entry["actions"].append(key+" "+channel+" toggle → "+wanted)
                                if stage4:yield from capture(shell.main,"stage4-notify-"+key+"-"+channel+"-"+wanted)
                            assert states=={"both","toast","os","off"},(key,states)
                            assert ctx.settings.get("notify."+key)==previous
                        entry["actions"].append("Every delivery combination persisted and restored for each tested category")
                    if route=="#/profile":
                        yield from ready(view,"document.querySelector('.profile-progression') && document.querySelector('.profile-columns')")
                        gap=yield from js(view,"document.querySelector('.profile-columns').getBoundingClientRect().top-document.querySelector('.profile-progression').getBoundingClientRect().bottom")
                        assert gap>=6,("profile section gap",gap)
                        entry["actions"].append("profile progression and lower sections have a visible gap")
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
                    if route=="#/settings/layout":
                        selector='[role=radiogroup][aria-label="Sidebar labels"] [role=radio]'
                        yield from ready(view,"document.querySelector("+json.dumps(selector)+")")
                        for index,mode in ((2,"full"),(0,"auto"),(1,"icons")):
                            yield from js(view,"document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"].click();true")
                            deadline=time.monotonic()+8
                            while ctx.settings.get("appearance.sidebar")!=mode:
                                if time.monotonic()>deadline:raise RuntimeError("sidebar setting not persisted: "+mode)
                                yield 100
                            yield from ready(view,"document.querySelector('.app.nav-vertical')?.classList.contains('nav-collapsed')==="+("true" if mode=="icons" else "false"))
                            if mode=="full":
                                yield from ready(view,"[...document.querySelectorAll('.sidebar .nav-item .label')].every(e=>e.getBoundingClientRect().width>0)")
                            if mode=="auto":
                                shell.main.resize(760,720)
                                yield from ready(view,"document.querySelector('.app.nav-vertical.nav-collapsed')")
                                yield from capture(shell.main,"sidebar-auto-narrow")
                                shell.main.resize(1280,820)
                                yield from ready(view,"!document.querySelector('.app.nav-vertical.nav-collapsed')")
                            yield from capture(shell.main,"sidebar-"+mode)
                            entry["actions"].append("actual sidebar setting "+mode+" and responsive layout")
                        for mode,expanded in (("full",True),("icons",False)):
                            yield from js(view,"document.querySelector('.sidebar-label-toggle').click();true")
                            yield from ready(view,"document.querySelector('.sidebar-label-toggle').getAttribute('aria-expanded')==="+json.dumps(str(expanded).lower()))
                            assert ctx.settings.get("appearance.sidebar")==mode
                            yield from capture(shell.main,"sidebar-bottom-arrow-"+mode)
                            entry["actions"].append("bottom arrow switches persistent sidebar labels to "+mode)
                    if route=="#/pokedex":
                        yield from js(view,"(()=>{const e=document.querySelector('#dex-search');e.value='Pikachu';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                        yield from ready(view,"document.querySelectorAll('.dex-card').length===1")
                        entry["actions"].append("search Pikachu")
                        yield from js(view,"(()=>{const e=document.querySelector('#dex-search');e.value='';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                    layout_targets={"#/tools/natures":".natures-main","#/tools/calculator":".calc-main","#/tools/typechart":".tc-layout","#/tools/notes":".notes-layout","#/settings/windows":".settings-grouped","#/news":".news-list-layout","#/tools/timers":".timer-main","#/live/legendaries":".live-reference-main","#/live/cave":".live-reference-main"}
                    if full_showcase and route in layout_targets:
                        selector=layout_targets[route]
                        yield from ready(view,"document.querySelector("+json.dumps(selector)+")")
                        entry["layout_widths"]=[]
                        try:
                            for width in (900,1500):
                                shell.main.resize(width,820)
                                yield 350
                                metrics=json.loads((yield from js(view,"(()=>{const e=document.querySelector("+json.dumps(selector)+"),p=document.querySelector('#main .page');const r=e.getBoundingClientRect();return JSON.stringify({pageWidth:p.clientWidth,width:r.width,contentWidth:e.scrollWidth,clientWidth:e.clientWidth,columns:getComputedStyle(e).gridTemplateColumns,children:[...e.children].map(c=>{const x=c.getBoundingClientRect();return {w:x.width,h:x.height,x:x.x,y:x.y}})});})()")))
                                entry["layout_widths"].append({"window":width,**metrics})
                                assert metrics["width"]>=metrics["pageWidth"]-100,(route,metrics)
                                assert metrics["contentWidth"]<=metrics["clientWidth"]+3,(route,metrics)
                                yield from capture(shell.main,name+"-width-"+str(width))
                        finally:shell.main.resize(baseline_main_size)
                        entry["actions"].append("actual main content bounds at 900 and 1500 logical px")
                    entry["status"]="passed"
                except Exception as exc:entry["error"]=f"{type(exc).__name__}: {exc}"
                yield from capture(shell.main,name)
                if full_showcase:
                    # Walk the principal page scroll area, rather than only its top viewport.
                    offsets=json.loads((yield from js(view,"(()=>{const e=[...document.querySelectorAll('#main,.main,.dex-summary,#main .page')].filter(e=>e.clientHeight>100&&e.scrollHeight>e.clientHeight+30).sort((a,b)=>b.scrollHeight-b.clientHeight-a.scrollHeight+a.clientHeight)[0];if(!e)return '[]';e.dataset.tourScroll='1';const max=e.scrollHeight-e.clientHeight;const n=Math.min(8,Math.ceil(max/(e.clientHeight*.8)));return JSON.stringify(Array.from({length:n},(_,i)=>Math.round(max*(i+1)/n)));})()")))
                    for y in offsets:
                        stage(name+" • scroll "+str(y)+" px")
                        yield from js(view,"document.querySelector('[data-tour-scroll]').scrollTop="+str(y)+";true")
                        yield 1000
                        if stage4:
                            actual=yield from js(view,"document.querySelector('[data-tour-scroll]')?.scrollTop")
                            yield from capture(shell.main,name+"-scroll-"+str(y).zfill(5))
                            matched=isinstance(actual,(int,float)) and abs(actual-y)<=2
                            entry.setdefault("scroll_captures",[]).append({"requested":y,"actual":actual,"matched":matched})
                            if not matched:
                                entry["status"]="failed"
                                entry["error"]="scroll position did not match requested offset"
                    if offsets:yield from js(view,"(()=>{const e=document.querySelector('[data-tour-scroll]');e.scrollTop=0;delete e.dataset.tourScroll;return true;})()")
                if stage4:
                    from stage4_extended_check import capture_nested
                    try:
                        root="#main"
                        if route.startswith("#/pokedex/"):
                            yield from ready(view,"document.querySelector('#main .dex-summary[aria-modal=true]') && document.querySelector('#main .dex-page[aria-hidden=true]')")
                            root="#main .dex-summary"
                            entry["actions"].append("Summary is a modal; nested disclosure and scroll coverage scoped to its active content, catalog separately covered")
                        yield from capture_nested(view,shell.main,name,js,capture,entry,root)
                    except Exception as exc:
                        entry["status"]="failed"
                        entry["error"]=(entry.get("error","")+"; nested capture: "+repr(exc)).strip("; ")
                record(entry)
            if focus_routes is not None:
                if focus_connected:
                    chapter="02 • Focused connected profile and detailed views"
                    from native_owner_tour import connected_views
                    yield from connected_views(ctx,shell,run,js,ready,capture,stage,record)
                main_cases=[c for c in report["cases"] if c.get("name","").startswith("main-")]
                assert [c.get("route") for c in main_cases]==[r for r in MAIN_ROUTES if r in focus_routes]
                if focus_connected:assert sum(c.get("name")=="tour-connected-views" for c in report["cases"])==1
                report["status"]="passed" if report["cases"] and all(c["status"]=="passed" for c in report["cases"]) else "failed"
                report["coverage"]={"surfaces":len(report["cases"]),"scope":"focused reproduction only; no full audit claim"}
                return
            w=shell.ensure_workspace();w.show()
            if full_showcase:
                chapter="02 • Connected profile and detailed main views"
                from native_owner_tour import connected_views
                yield from connected_views(ctx,shell,run,js,ready,capture,stage,record)
                chapter="03 • Optional attached workspace (connected compatibility)"
                shell.navigate_main("#/settings/windows")
                yield from ready(view,"document.querySelector('[data-workspace-section=panels] input[type=checkbox]')?.checked")
                stage("Select attached presentation in Settings • same session and profile")
                yield 1200
                yield from js(view,"document.querySelector('[data-workspace-section=panels] input[type=checkbox]').click();true")
                deadline=time.monotonic()+10
                while w.separate:
                    if time.monotonic()>deadline:raise RuntimeError("attached mode did not activate")
                    yield 100
                yield 1000
            for i,tool in enumerate([] if fixed_only else TOOL_TITLES,1):
                name=f"tool-{i:02d}-{tool}"
                entry={"name":name,"tool":tool,"status":"failed","actions":[]}
                pane=None
                try:
                    stage(name)
                    pane=shell.open_popout(tool,"standard","")
                    if video:
                        if stage4:fit_capture_window(w,right=True)
                        else:w.move(1580-w.width(),80)
                    yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]') && (document.querySelector('.popout-body').innerText.trim().length>0 || document.querySelector('.sc-workspace-strip,.sc-workspace-empty'))",25)
                    assert pane.window()==w and not pane.isFloating()
                    # Wait for the debounced intrinsic-height fit to settle.
                    yield 650
                    natural=(w.width(),w.height())
                    entry["opening_size"]={"w":natural[0],"h":natural[1]}
                    viewport=json.loads((yield from js(pane.view,"(()=>{const b=document.querySelector('.popout-body');return JSON.stringify({width:b.clientWidth,height:b.clientHeight,contentHeight:b.scrollHeight,contentWidth:b.scrollWidth});})()")))
                    entry["opening_viewport"]=viewport
                    entry["opening_scroll"]={"vertical":viewport["contentHeight"]>viewport["height"]+2,"horizontal":viewport["contentWidth"]>viewport["width"]+2}
                    if tool in ("legendaries","cave"):
                        assert not entry["opening_scroll"]["vertical"], (tool,viewport)
                        assert not entry["opening_scroll"]["horizontal"], (tool,viewport)
                        if tool=="legendaries":
                            assert (yield from js(pane.view,"document.querySelectorAll('.ws-roamer-row').length===2"))
                            entry["actions"].append("both current regional roamers visible without vertical scrolling")
                        else:
                            assert (yield from js(pane.view,"document.querySelector('.ws-cave-widget').textContent.includes('Unknown')"))
                            entry["actions"].append("unknown rotation status visible without vertical scrolling")
                    if tool=="showcase":
                        yield from ready(pane.view,"document.querySelectorAll('.sc-workspace-sprite').length===2")
                        assert (yield from js(pane.view,"!document.querySelector('.sc-name,.sc-line,.sc-title')"))
                        assert (yield from js(pane.view,"getComputedStyle(document.documentElement).getPropertyValue('--panel-alpha').trim()==='0.5'"))
                        if video:
                            w.move(shell.main.geometry().center()-w.rect().center());w.raise_()
                            yield 1800
                            w.screen().grabWindow(0).save(str(out/"showcase-composited-50.png"))
                        entry["actions"].append("sprite-only Showcase and independent 50% background")
                    yield from capture(w,name+"-opening")
                    entry["actions"].append(f"natural opening at {natural[0]}×{natural[1]}")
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
                        yield from ready(pane.view,"document.querySelector('.workspace-summary .summary-view-nav')")
                        assert (yield from js(pane.view,"document.querySelectorAll('.summary-view-nav [role=tab]').length"))==3
                        for idx in (1,2,0):
                            yield from js(pane.view,"document.querySelectorAll('.summary-view-nav [role=tab]')["+str(idx)+"].click();true")
                            yield from ready(pane.view,"document.querySelectorAll('.summary-view-nav [role=tab]')["+str(idx)+"].getAttribute('aria-selected')==='true'")
                        entry["actions"].append("search and open Pikachu; verify shared Overview/Moves/Locations")
                    if tool=="notes":
                        yield from ready(pane.view,"document.querySelector('.note-editor .note-body')?.value==='QA edited hunt plan'")
                        entry["actions"].append("main note edit visible in workspace")
                    # All native tools must survive narrow and wide layouts.
                    for width,height in ((360,440),(760,600)):
                        w.resize(width,height)
                        if video:
                            if stage4:fit_capture_window(w,right=True)
                            else:w.move(1580-width,80)
                        yield 350 if video else 150
                        yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')")
                        entry["actions"].append(f"render at {width}×{height}")
                        if video:stage(name+f"  {width}×{height}");yield 900
                        if stage4:yield from capture(w,name+f"-size-{width}x{height}")
                    w.resize(*natural)
                    if video:
                        if stage4:fit_capture_window(w,right=True)
                        else:w.move(1580-w.width(),80)
                    entry["status"]="passed"
                    if stage4:
                        from stage4_extended_check import capture_nested
                        yield from capture_nested(pane.view,w,name,js,capture,entry,".popout-root")
                except Exception as exc:
                    entry["status"]="failed"
                    entry["error"]=f"{type(exc).__name__}: {exc}"
                yield from capture(w,name)
                record(entry)
                if pane is not None:pane.close()
                yield 250
            if full_showcase:
                shell.navigate_main("#/settings/windows")
                yield from ready(view,"document.querySelector('[data-workspace-section=panels] input[type=checkbox]') && !document.querySelector('[data-workspace-section=panels] input[type=checkbox]').checked")
                stage("Return to default independent workspace through Settings")
                yield 1200
                yield from js(view,"document.querySelector('[data-workspace-section=panels] input[type=checkbox]').click();true")
                deadline=time.monotonic()+10
                while not w.separate:
                    if time.monotonic()>deadline:raise RuntimeError("independent mode did not restore")
                    yield 100
                yield 1000
            # The fixed-only recording starts directly in default panel mode.
            # The connected compatibility run never mixes in these panels.
            if fixed_only or full_showcase:
                assert w.separate
                fixed_phase=True
                if full_showcase:chapter="04 • Horizontal independent widgets"
                stage('Main window minimized • independent widgets')
                shell.main.showMinimized()
                if shell.caps["position"]: w.move(30,40)
                w.show();w.raise_()
                yield 800
                assert shell.main.isMinimized(), 'main window must be minimized for fixed panel showcase'
                report['main_minimized_for_fixed_panels']=True
            for i,tool in enumerate(TOOL_TITLES if fixed_only or full_showcase else [],1):
                name=f"panel-{i:02d}-{tool}"
                entry={"name":name,"tool":tool,"status":"failed","actions":[]}
                pane=None
                try:
                    stage(name)
                    pane=shell.open_popout(tool,"standard","")
                    yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')",25)
                    yield 350
                    assert shell.main.isMinimized(), 'main window restored during widget showcase'
                    # Presets are initial footprints, not fixed constraints.
                    assert pane.isFloating() and not w.pref("locked"), tool
                    minimum, maximum, _ = w.panel_bounds(pane)
                    _, expected_size = w.panel_size(pane)
                    assert (pane.width(), pane.height()) == expected_size, (tool, "preset", expected_size, pane.size())
                    assert (pane.minimumWidth(), pane.minimumHeight()) == minimum, (tool, "minimum", minimum, pane.minimumSize())
                    assert (pane.maximumWidth(), pane.maximumHeight()) == maximum, (tool, "maximum", maximum, pane.maximumSize())
                    assert pane.minimumWidth() < pane.maximumWidth() and pane.minimumHeight() < pane.maximumHeight(), (tool, "resize range")
                    assert len(pane.resize_surfaces) == 8 and all(
                        grip.isVisible() and not grip.geometry().isEmpty()
                        for grip in pane.resize_surfaces.values()), (tool, "resize handles")
                    entry["resize_bounds"] = {"minimum": list(minimum), "maximum": list(maximum), "handles": 8}
                    expected_height=round(36*w.toolbar.zoomFactor()*max(1,(ctx.settings.get("appearance.text_scale") or 100)/100)*(w.pref("toolbar_scale") or 100)/100)
                    assert w.toolbar.height()==expected_height and w.height()==expected_height,(tool,w.height(),w.toolbar.height(),expected_height)
                    assert w.width()==pane.width(),(tool,w.width(),pane.width())
                    if tool not in ("timers","events","legendaries","cave") and shell.caps["position"]:
                        deadline=time.monotonic()+3
                        while pane.mask().isEmpty() and time.monotonic()<deadline:yield 100
                        assert not pane.mask().isEmpty(),tool+" rounded panel mask missing"
                        assert not pane.mask().contains(pane.rect().topLeft()),tool+" square corner"
                        assert pane.mask().contains(pane.rect().center()),tool+" center clipped"
                        entry["rounded_native_panel"]=True
                    check_opacity(pane, entry)
                    if tool in ("timers","events","legendaries","cave") and shell.caps["position"]:
                        yield from ready(pane.view,"document.body.classList.contains('workspace-widget-stack')")
                        deadline=time.monotonic()+3
                        while pane.mask().isEmpty() and time.monotonic()<deadline:yield 100
                        assert not pane.mask().isEmpty(),tool+" widget region missing"
                        # Unlocked stacked widgets reserve a narrow resize perimeter.
                        # Check both that the edge can be grabbed and that any
                        # genuine interior gaps between rendered rows stay clear.
                        grip = pane.resize_surfaces["bottom"]
                        assert pane.mask().contains(grip.geometry().center()), (tool, "bottom resize target excluded")
                        gaps=json.loads((yield from js(pane.view,"""(()=> {
                            const b=document.querySelector('.popout-body');
                            if(!b || b.scrollHeight>b.clientHeight+2 || document.querySelector('[role=dialog],.modal'))return '[]';
                            const rows=[...b.querySelectorAll('.tm-card,.tm-quick-actions,.tm-list>.empty,.eventhub-compact-row,.eventhub-widget-meta,.eventhub-widget-empty,.ws-roamer-widget > *, .ws-cave-widget'),document.querySelector('.popout-foot')].filter(Boolean).map(e=>e.getBoundingClientRect()).filter(r=>r.width>0&&r.height>0);
                            if(!rows.length)return '[]';
                            const x=innerWidth/2, ys=[];
                            for(let y=16;y<innerHeight-16;y+=4)
                                if(!rows.some(r=>x>=r.left-3&&x<=r.right+3&&y>=r.top-3&&y<=r.bottom+3))ys.push([x,y]);
                            return JSON.stringify(ys);
                        })()""")))
                        origin=pane.view.mapTo(pane,QPoint(0,0))
                        zoom=pane.view.zoomFactor()
                        interior=pane.rect().adjusted(12,12,-12,-12)
                        samples=[origin+QPoint(round(x*zoom),round(y*zoom)) for x,y in gaps]
                        samples=[point for point in samples if interior.contains(point)]
                        for point in samples:
                            assert not pane.mask().contains(point), (tool, "interior gap intercepted", point)
                        entry["stack_gap_samples"]=len(samples)
                    if tool=="typechart":
                        yield from ready(pane.view,"document.querySelector('.typechart')")
                    viewport=json.loads((yield from js(pane.view,"(()=>{const b=document.querySelector('.popout-body');return JSON.stringify({width:b.clientWidth,height:b.clientHeight,contentHeight:b.scrollHeight,contentWidth:b.scrollWidth});})()")))
                    entry["opening_size"]={"w":pane.width(),"h":pane.height()}
                    entry["opening_viewport"]=viewport
                    entry["opening_scroll"]={"vertical":viewport["contentHeight"]>viewport["height"]+2,"horizontal":viewport["contentWidth"]>viewport["width"]+2}
                    assert not entry["opening_scroll"]["horizontal"],(tool,viewport)
                    if tool in ("timers","events","legendaries","cave","typechart","calculator"):
                        assert not entry["opening_scroll"]["vertical"],(tool,viewport)
                    if tool=="phenomena":
                        yield from ready(pane.view,"document.querySelector('.phenomenon-reference-fold')")
                        assert (yield from js(pane.view,"!document.querySelector('.phenomenon-reference-fold').open"))
                        fixed=pane.size()
                        yield from js(pane.view,"document.querySelector('.phenomenon-reference-fold > summary').click();true")
                        yield from ready(pane.view,"document.querySelector('.phenomenon-reference-fold[open] .phenomenon-grid')")
                        assert pane.size()==fixed
                        yield from js(pane.view,"document.querySelector('.phenomenon-reference-fold > summary').click();true")
                        entry["actions"].append("open full encounter reference inside fixed panel; close without resizing")
                    if tool=="locations":
                        yield from js(pane.view,"location.hash='#/search?region=kanto&species=25';true")
                        yield from ready(pane.view,"document.querySelector('.loc-poke')?.textContent.includes('Pikachu') && document.querySelector('.loc-tabs [data-region=kanto]')?.getAttribute('aria-selected')==='true' && document.querySelector('.loc-card')",30)
                        assert shell.main.isMinimized() and pane.isFloating()
                        entry["actions"].append("open contextual Pikachu encounter directory without restoring main")
                        yield from capture(pane,"locations-contextual-pikachu")
                        yield from js(pane.view,"location.hash='#/';true")
                        yield from ready(pane.view,"document.querySelector('.loc-dir')")
                    if tool=="breeding":
                        yield from ready(pane.view,"document.querySelector('.breed-widget-flow .offspring-card')")
                        assert (yield from js(pane.view,"(()=>{const c=document.querySelector('.breed-widget-flow').children;return c[0].classList.contains('parent-card')&&c[1].classList.contains('parent-card')&&!!c[2].querySelector('.offspring-card')})()"))
                        entry["actions"].append("both parent forms precede offspring result in fixed panel")
                    entry["controls"]=yield from inventory(pane.view,".popout-root")
                    entry["actions"].append("default independent panel preset; resize bounds and eight handles; toolbar width matches; measure viewport")
                    entry['main_minimized']=shell.main.isMinimized()
                    if full_showcase:
                        # Show the existing per-tool footer options without navigating away or changing footprint.
                        yield from js(pane.view,"document.querySelector('.popout-foot .ts-btn').click();true")
                        yield from ready(pane.view,"document.querySelector('.ts-pop[role=dialog]')")
                        stage(name+" • individual widget appearance")
                        yield 1200
                        assert pane.screen().grabWindow(0).save(str(out/(name+"-appearance.png")))
                        yield from js(pane.view,"document.querySelector('.popout-foot .ts-btn').click();true")
                        yield from ready(pane.view,"!document.querySelector('.ts-pop')")
                        entry["actions"].append("show individual appearance options; close without resizing")
                    # Size is chosen by the app; do not resize during this tour.
                    # Record overflow independently of passing render/geometry.
                    stage(f"{tool} • {pane.width()}×{pane.height()} • "+("vertical scroll" if entry["opening_scroll"]["vertical"] else "no vertical scroll"))
                    if video:yield 1800
                    yield from capture(pane,name)
                    if video:
                        w.screen().grabWindow(0).save(str(out/(name+"-composited.png")))
                        yield 900
                    if stage4:
                        from stage4_extended_check import capture_nested
                        yield from capture_nested(pane.view,pane,name,js,capture,entry,".popout-root")
                    yield from exercise_opacity(pane, entry)
                    entry["status"]="passed"
                except Exception as exc:entry["error"]=f"{type(exc).__name__}: {exc}"
                record(entry)
                if pane is not None:pane.close()
                yield 200
            if fixed_only or full_showcase:
                chapter="05 • Vertical independent widgets"
                # A second chapter records every existing independent tool beside
                # the vertical launcher, with exactly the same fixed panel size.
                from companion.shell.qt_shell import _settings_set
                _settings_set(ctx,{"window.workspace.orientation":"vertical"})
                yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==='vertical'")
                if shell.caps["position"]:w.move(30,40)
                yield 400
                vertical_size=w.size()
                for i,tool in enumerate(TOOL_TITLES,1):
                    name=f"vertical-{i:02d}-{tool}"
                    entry={"name":name,"tool":tool,"status":"failed","actions":[]}
                    pane=None
                    try:
                        stage(name)
                        pane=shell.open_popout(tool,"standard","")
                        yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')",25)
                        yield 350
                        assert shell.main.isMinimized() and pane.isFloating() and w.size()==vertical_size
                        check_opacity(pane, entry)
                        horizontal=next(c for c in report["cases"] if c["name"]==f"panel-{i:02d}-{tool}")
                        assert "opening_size" in horizontal,(tool,"horizontal geometry check did not reach opening-size measurement",horizontal.get("error"))
                        assert horizontal["opening_size"]=={"w":pane.width(),"h":pane.height()},(tool,horizontal["opening_size"],pane.width(),pane.height())
                        if shell.caps["position"]:assert not pane.frameGeometry().intersects(w.frameGeometry()),tool
                        viewport=json.loads((yield from js(pane.view,"(()=>{const b=document.querySelector('.popout-body');return JSON.stringify({width:b.clientWidth,height:b.clientHeight,contentHeight:b.scrollHeight,contentWidth:b.scrollWidth});})()")))
                        assert viewport["contentWidth"]<=viewport["width"]+2,(tool,viewport)
                        if tool=="events":assert viewport["contentHeight"]<=viewport["height"]+2,(tool,viewport)
                        entry["opening_viewport"]=viewport
                        entry["opening_size"]={"w":pane.width(),"h":pane.height()}
                        entry["actions"].append("open independent widget next to vertical launcher; unchanged preset size and no horizontal overflow")
                        yield from capture(pane,name)
                        if video:
                            w.screen().grabWindow(0).save(str(out/(name+"-composited.png")))
                            yield 900
                        if stage4:
                            from stage4_extended_check import capture_nested
                            yield from capture_nested(pane.view,pane,name,js,capture,entry,".popout-root")
                        yield from exercise_opacity(pane, entry)
                        entry["status"]="passed"
                    except Exception as exc:entry["error"]=f"{type(exc).__name__}: {exc}"
                    record(entry)
                    if pane is not None:pane.close()
                    yield 200
                _settings_set(ctx,{"window.workspace.orientation":"horizontal"})
                yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==='horizontal'")
            if full_showcase:
                chapter="06 • Workspace controls, pages and layout options"
                from native_owner_tour import workspace_controls
                yield from workspace_controls(ctx,shell,w,js,ready,capture,stage,record,out)
                if os.environ.get("PMC_HUB_SHOWCASE")=="1":
                    chapter="06b • Hub market in independent workspace"
                    from hub_showcase_views import hub_workspace_views
                    yield from hub_workspace_views(ctx,shell,w,js,ready,capture,stage,record)
                chapter="07 • Return to default workspace"
                stage("Normal startup layout restored • horizontal independent toolbar")
                yield 3500
                if os.environ.get("PMC_REAL_ALPHAPEDIA")=="1":
                    chapter="08 • Actual Alphapedia read-only connection (no synthetic reports)"
                    from native_owner_tour import actual_alphapedia
                    # External service availability is recorded separately from deterministic QA.
                    report["alphapedia"]=yield from actual_alphapedia(ctx,shell,w,js,ready,capture,stage,out)
                    (out/"report.json").write_text(json.dumps(report,indent=2))
            if fixed_only or full_showcase:
                panels=[c for c in report["cases"] if c.get("name","").startswith("panel-")]
                report["fixed_panel_summary"]={"vertical_scroll":[c["tool"] for c in panels if c.get("opening_scroll",{}).get("vertical")],
                    "horizontal_scroll":[c["tool"] for c in panels if c.get("opening_scroll",{}).get("horizontal")],
                    "failed":[c["tool"] for c in panels if c["status"]!="passed"]}
                assert len(panels)==len(TOOL_TITLES)
                assert sum(c["name"].startswith("vertical-") for c in report["cases"])==len(TOOL_TITLES)
                assert all(c.get("main_minimized") for c in panels if c["status"]=="passed")
                if full_showcase:
                    assert sum(c["name"].startswith("main-") for c in report["cases"])==len(MAIN_ROUTES)
                    assert sum(c["name"].startswith("tool-") for c in report["cases"])==len(TOOL_TITLES)
                    assert any(c["name"]=="tour-workspace-controls" for c in report["cases"])
            report["status"]="passed" if all(c["status"]=="passed" for c in report["cases"]) else "failed"
            report["coverage"]={"surfaces":len(report["cases"]),"controls_inventoried":sum(len(c.get("controls",[])) for c in report["cases"]),"recorded_actions":sum(len(c.get("actions",[])) for c in report["cases"]),"note":"Inventory is not proof of action execution; conditional, destructive and external actions require separate fixtures."}
        steps=workload()
        def advance():
            try:delay=next(steps)
            except StopIteration:pass
            except Exception as exc:report.update(status="failed",error=str(exc))
            else:QTimer.singleShot(delay,advance);return
            if stage4:
                from stage4_extended_check import image_quality
                report["screenshot_quality"]=image_quality(out)
                import hashlib
                hashes={}
                for c in report["cases"]:
                    name=c.get("name","")
                    # Damage intentionally redirects to Tools. Do not equate
                    # the intentional route alias with a stale capture.
                    if not name.startswith("main-") or c.get("route")=="#/tools/damage":continue
                    p=out/(name+".png")
                    if p.is_file():hashes.setdefault(hashlib.sha256(p.read_bytes()).hexdigest(),[]).append(name)
                duplicates=[names for names in hashes.values() if len(names)>1]
                report["duplicate_main_route_captures"]=duplicates
                if report["screenshot_quality"]["invalid"] or duplicates:
                    report["status"]="failed"
            if report["renderer_terminations"]:
                report["status"]="failed"
                report["renderer_failure"]="Main Qt WebEngine renderer terminated during audit"
            (out/"report.json").write_text(json.dumps(report,indent=2))
            print("Native report finalized:", report["status"], flush=True)
            shell.quit()
        QTimer.singleShot(0,advance)
        qt_exit=app.exec()
        print("Qt event loop returned:", qt_exit, flush=True)
        server.stop()
        print("HTTP server stopped", flush=True)
        ctx.shutdown()
        print("Application context stopped", flush=True)
    print("Temporary profile closed; final audit status:", report["status"], flush=True)
    if report["status"]!="passed":raise SystemExit(1)
if __name__=="__main__":main()
