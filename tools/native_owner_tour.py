"""Owner-facing additional chapters for the SAME native recording/session.

Only synthetic fixtures; real Qt menus, settings controls and existing workspace.
"""
import json
import runpy
import time
import os,traceback
from pathlib import Path
from PySide6.QtCore import QTimer, Qt, QPoint
from PySide6.QtWidgets import QApplication, QMenu, QInputDialog, QMessageBox
from PySide6.QtTest import QTest
from companion.shell.qt_shell import _settings_set, TOOL_TITLES
ROOT=Path(__file__).resolve().parents[1]

def connected_views(ctx,shell,run,js,ready,capture,stage,record):
    from companion.services import shinyboard
    view=shell.main.view
    fixture=runpy.run_path(str(ROOT/"tests/test_shinyboard.py"))
    original=shinyboard.request_json
    def provider(key,suffix):
        data=fixture["provider"](key,suffix)
        if suffix=="/goals":
            data["data"][0]["targets"]=[{"pokemon":"Eevee","completed":False}]
        return data
    shinyboard.request_json=provider
    ctx.shinyboard.vault=fixture["MemoryVault"]()
    entry={"name":"tour-connected-views","status":"failed","actions":[]}
    def route(path,selector):
        yield from js(view,"location.hash="+json.dumps(path)+";true")
        yield from ready(view,"location.hash==="+json.dumps(path)+" && document.querySelector("+json.dumps(selector)+")",30)
    try:
        yield from route("#/profile",".profile-connection input")
        stage("Local profile • connect synthetic ShinyBoard fixture (no real account)")
        yield 1500
        yield from js(view,"document.querySelector('.profile-connection input').value='test-key-not-real';document.querySelector('.profile-connection .btn.primary').click();true")
        yield from ready(view,"document.querySelector('.profile-hero')?.innerText.includes('QA Trainer') && document.querySelector('.profile-connection')?.innerText.includes('Disconnect')",30)
        assert ctx.shinyboard.snapshot()["authorized"]
        yield from js(view,"(()=>{const s=document.querySelector('.board-character-row select');s.selectedIndex=1;document.querySelector('.board-character-row button').click();return true;})()")
        yield from ready(view,"document.querySelector('.board-character-row .chip')?.innerText==='Linked'")
        yield from capture(shell.main,"connected-profile-synthetic")
        entry["actions"].append("actual connection UI and local character link")
        for path,selector,name in (
            ("#/home",".home-personal .profile-metrics","connected-home"),
            ("#/collection/shinies",".board-catch","connected-shinies"),
            ("#/collection/hunts",".board-hunt-row","connected-hunts"),
            ("#/pokedex",".dex-card .board-context-mark","connected-dex"),
            ("#/pokedex/25?tab=summary",".summary-overview","connected-summary")):
            yield from route(path,selector)
            yield from capture(shell.main,name)
            entry["actions"].append(name)
        for index,name,selector in ((1,"summary-moves",".summary-view .moves-table"),(2,"summary-locations",".summary-view .loc-group"),(0,"summary-overview",".summary-overview")):
            yield from js(view,"document.querySelectorAll('.summary-view-nav [role=tab]')["+str(index)+"].click();true")
            yield from ready(view,"document.querySelector("+json.dumps(selector)+")")
            yield from capture(shell.main,name)
            entry["actions"].append(name)
        if os.environ.get("PMC_HUB_SHOWCASE")=="1":
            from hub_showcase_views import hub_main_views
            stage("Connected ShinyBoard remains active • Hub market references, separate authorized source")
            yield from hub_main_views(ctx,shell,js,ready,capture,stage,record)
        yield from route("#/profile",".profile-connection")
        yield from js(view,"Array.from(document.querySelectorAll('.profile-connection button')).find(b=>b.innerText.includes('Disconnect')).click();true")
        yield from ready(view,"document.querySelector('.profile-hero')?.innerText.includes('Local profile')")
        assert not ctx.shinyboard.snapshot().get("identity")
        yield from capture(shell.main,"disconnected-local-profile")
        entry["actions"].append("disconnect; local profile retained")
        entry["status"]="passed"
    except Exception as exc:
        entry["error"]=repr(exc)
    finally:
        if ctx.shinyboard.snapshot().get("identity"):
            ctx.shinyboard.disconnect()
        shinyboard.request_json=original
    record(entry)

def workspace_controls(ctx,shell,w,js,ready,capture,stage,record,out):
    view=shell.main.view
    entry={"name":"tour-workspace-controls","status":"failed","actions":[]}
    app=QApplication.instance()
    def step(name):
        stage(name)
        yield 2000
        assert w.screen().grabWindow(0).save(str(out/("tour-"+str(len(entry["actions"])+1).zfill(3)+".png")))
        entry["actions"].append(name)
    def ui(selector,index=None):
        target="document.querySelector("+json.dumps(selector)+")" if index is None else "document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"]"
        yield from ready(view,target)
        yield from js(view,target+".scrollIntoView({block:'center'});true")
        yield 500
        yield from js(view,target+".click();true")
        yield 300
    def setting(key,value,selector,index=None):
        yield from ui(selector,index)
        deadline=time.monotonic()+8
        while ctx.settings.get(key)!=value:
            if time.monotonic()>deadline:raise RuntimeError("setting did not persist: "+key)
            yield 100
    def number(key,value,selector):
        yield from ready(view,"document.querySelector("+json.dumps(selector)+")")
        yield from js(view,"(()=>{const e=document.querySelector("+json.dumps(selector)+");e.scrollIntoView({block:'center'});e.value="+json.dumps(str(value))+";e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        deadline=time.monotonic()+8
        while ctx.settings.get(key)!=value:
            if time.monotonic()>deadline:raise RuntimeError("number did not persist: "+key)
            yield 100
    # Native QMenu.exec uses a nested event loop. Drive the real native action
    # with a Qt pointer click after a visible dwell, not an imaginary menu.
    def native_menu(open_menu,label=None,dialog=None):
        seen=[]; errors=[]
        def handle_dialog():
            try:
                d=app.activeModalWidget()
                if dialog=="rename" and isinstance(d,QInputDialog):
                    d.setTextValue("Research")
                    d.accept()
                elif dialog=="remove" and isinstance(d,QMessageBox):
                    d.button(QMessageBox.Yes).click()
                else:
                    if d is not None:d.reject()
                    errors.append("expected dialog not visible")
            except Exception as exc:errors.append(repr(exc))
        def select():
            try:
                menu=app.activePopupWidget()
                if not isinstance(menu,QMenu):
                    errors.append("native menu missing")
                    return
                seen.append([a.text() for a in menu.actions() if not a.isSeparator()])
                w.screen().grabWindow(0).save(str(out/("menu-"+str(len(entry["actions"])+1).zfill(3)+".png")))
                if label is None:
                    QTest.keyClick(menu,Qt.Key_Escape)
                else:
                    action=next(a for a in menu.actions() if a.text()==label and a.isEnabled())
                    if dialog:QTimer.singleShot(1000,handle_dialog)
                    QTest.mouseClick(menu,Qt.LeftButton,pos=menu.actionGeometry(action).center())
            except Exception as exc:
                errors.append(repr(exc))
                menu=app.activePopupWidget()
                if menu is not None:menu.close()
        QTimer.singleShot(1600,select)
        open_menu()
        assert seen and not errors,(label,errors)
        return seen[0]
    def preview(tool):
        w.show_preview(tool)
        deadline=time.monotonic()+5
        while not isinstance(app.activePopupWidget(),QMenu):
            if time.monotonic()>deadline:raise RuntimeError("preview missing: "+tool)
            yield 50
        popup=app.activePopupWidget()
        yield 1600
        assert w.screen().grabWindow(0).save(str(out/("preview-"+tool+"-"+ctx.settings.get("window.workspace.orientation")+".png")))
        QTest.keyClick(popup,Qt.Key_Escape)
        yield 250
    try:
        shell.navigate_main("#/settings/windows")
        yield from ready(view,"document.querySelector('[data-toolbar-orientation]')")
        if shell.caps["position"]:
            if os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":
                a=w.screen().availableGeometry()
                w.move(a.left()+30,max(a.top(),a.bottom()-w.height()-15))
            else:w.move(30,880)
        yield from step("Default toolbar settings • horizontal, independent")
        # Show all settings groups and disclosures, using actual controls.
        for group in ("toolbar","panels","appearance","tools","behavior"):
            yield from js(view,"document.querySelector('[data-workspace-section="+group+"]').scrollIntoView({block:'start'});true")
            yield from step("Workspace settings • "+group)
        for selector,name in ((".workspace-toolbar-customization","Pinned shortcuts"),(".workspace-overrides","Individual widget options"),(".workspace-connected-options","Compatibility options"),(".workspace-platform-options","Platform options")):
            yield from ready(view,"document.querySelector("+json.dumps(selector)+")")
            yield from js(view,"(()=>{const e=document.querySelector("+json.dumps(selector)+");e.scrollIntoView({block:'center'});if(!e.open)e.querySelector('summary').click();return true;})()")
            yield from step(name)
        # Main navigation orientation and scaling, then return to baseline.
        shell.navigate_main("#/settings/layout")
        yield from ready(view,"document.querySelector('[aria-label=\"Sidebar labels\"]')")
        yield from js(view,"(()=>{const b=[...document.querySelectorAll('[role=radio]')].find(e=>e.textContent.trim()==='Horizontal' && e.parentElement.textContent.includes('Vertical'));if(!b)return false;b.scrollIntoView({block:'center'});b.click();return true;})()")
        yield from ready(view,"document.querySelector('.app.nav-horizontal')")
        yield from step("Main navigation • horizontal (separate from toolbar orientation)")
        yield from js(view,"(()=>{const b=[...document.querySelectorAll('[role=radio]')].find(e=>e.textContent.trim()==='Vertical' && e.parentElement.textContent.includes('Horizontal'));if(!b)return false;b.click();return true;})()")
        yield from ready(view,"document.querySelector('.app.nav-vertical')")
        yield from step("Main navigation • vertical restored")
        for idx,name in ((0,"compact"),(2,"comfortable"),(1,"standard")):
            yield from ui('[role=radiogroup][aria-label="Density"] [role=radio]',idx)
            yield from step("Main spacing density • "+name)
        for value in (125,100):
            yield from number("appearance.ui_scale",value,'input[aria-label="Interface scale"]')
            yield from step("Interface scale "+str(value)+"%")
        for value in (120,100):
            yield from number("appearance.text_scale",value,'input[aria-label="Text size"]')
            yield from step("Text scale "+str(value)+"%")
        # Show theme choices without implying they are separate builds.
        shell.navigate_main("#/settings/appearance")
        yield from ready(view,"document.querySelector('.theme-grid')")
        yield from step("Theme choices • same application and profile")
        # Same profile and actual settings, not switching to another app.
        shell.navigate_main("#/settings/windows")
        yield from ready(view,"document.querySelector('[data-toolbar-orientation]')")
        toolbar="[data-workspace-section=toolbar]"
        panels="[data-workspace-section=panels]"
        appearance="[data-workspace-section=appearance]"
        behavior="[data-workspace-section=behavior]"
        # Numeric inputs have fixed order in this actual section (height, width).
        # Use the actual number controls by their order rather than translated labels.
        for idx,key,value in ((1,"window.workspace.launcher_width",660),(0,"window.workspace.launcher_height",600)):
            yield from js(view,"(()=>{const e=document.querySelectorAll("+json.dumps(toolbar+" input[type=number]")+")["+str(idx)+"];e.scrollIntoView({block:'center'});e.value='"+str(value)+"';e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
            deadline=time.monotonic()+8
            while ctx.settings.get(key)!=value:
                if time.monotonic()>deadline:raise RuntimeError("toolbar size not saved: "+key)
                yield 100
            yield from step("Toolbar size • "+key.rsplit(".",1)[-1]+" "+str(value))
        # One running timer and concurrent live reports in the same profile.
        ctx.timers.create(name="QA toolbar timer",seconds=1800,sound=False,notify=False,start=True)
        _settings_set(ctx,{"notify.alpha":"off","notify.swarm":"off"})
        msg=runpy.run_path(str(ROOT/"tests/test_live_provider.py"))["_msg"]
        ctx.live.ingest(msg("alpha","tour-alpha",ago_s=60))
        ctx.live.ingest(msg("swarm","tour-swarm",ago_s=180))
        ctx.live.ingest(msg("swarm","tour-swarm-2",ago_s=240,message="Hoenn\nRoute 119"))
        yield from ready(w.toolbar,"document.querySelector('.ws-counts[data-alpha=\"1\"][data-swarm=\"2\"]')",35)
        yield from ready(w.toolbar,"!document.querySelector('.ws-timer-activity').hidden",35)
        stage("Actual clock, timer, three synthetic live reports • ticker rotation")
        yield 11000
        entry["actions"].append("shared live data, clock, active timer and rotating reports")
        yield from setting("window.workspace.timer_activity",False,'[data-setting-key="window.workspace.timer_activity"]')
        yield from ready(w.toolbar,"document.querySelector('.ws-timer-activity').hidden")
        yield from step("Timer activity disabled")
        yield from setting("window.workspace.timer_activity",True,'[data-setting-key="window.workspace.timer_activity"]')
        yield from ready(w.toolbar,"!document.querySelector('.ws-timer-activity').hidden")
        yield from step("Timer activity enabled")
        yield from setting("window.workspace.follow_panel_width",True,'[data-setting-key="window.workspace.follow_panel_width"]')
        yield from step("Follow widget width enabled")
        yield from setting("window.workspace.follow_panel_width",False,'[data-setting-key="window.workspace.follow_panel_width"]')
        yield from step("Independent horizontal width restored")
        yield from setting("window.workspace.live_glance",True,'[data-setting-key="window.workspace.live_glance"]')
        yield from js(w.toolbar,"document.activeElement?.blur();document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerleave'));true")
        yield from ready(w.toolbar,"document.querySelector('.ws-glance')")
        yield from step("Information-first idle mode")
        yield from js(w.toolbar,"document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerenter'));true")
        yield from ready(w.toolbar,"!document.querySelector('.ws-glance')")
        yield from step("Hover restores shortcuts with live targets retained")
        yield from setting("window.workspace.live_glance",False,'[data-setting-key="window.workspace.live_glance"]')
        yield from js(view,"(()=>{const e=document.querySelector('.workspace-toolbar-customization');if(!e.open)e.querySelector('summary').click();return true;})()")
        yield from ui('[data-toolbar-tool=typechart] button')
        yield from ready(view,"document.querySelector('.workspace-toolbar-prefs [data-toolbar-tool]')?.dataset.toolbarTool==='typechart'")
        yield from step("Reordered pinned tools")
        yield from js(view,"(()=>{const e=document.querySelector('.workspace-toolbar-prefs select');e.value='reports';e.nextElementSibling.click();return true;})()")
        yield from ready(view,"document.querySelector('[data-toolbar-tool=reports]')")
        yield from step("Add Reports shortcut")
        yield from ui('[data-toolbar-tool=reports] button:last-child')
        yield from ready(view,"!document.querySelector('[data-toolbar-tool=reports]')")
        yield from step("Remove Reports shortcut")
        yield from ui('.workspace-toolbar-prefs > button:last-child')
        yield from ready(view,"document.querySelector('.workspace-toolbar-prefs [data-toolbar-tool]')?.dataset.toolbarTool==='pokedex'")
        yield from step("Reset default pinned shortcuts")
        yield from setting("window.workspace.orientation","vertical","[data-toolbar-orientation] [role=radio]",1)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar').getAttribute('aria-orientation')==='vertical'")
        if shell.caps["position"]:
            if os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":
                a=w.screen().availableGeometry()
                w.move(a.right()-w.width()-25,a.top()+30)
            else:w.move(1400,30)
        yield from ready(w.toolbar,"document.querySelectorAll('.ws-rail-report[data-kind=alpha]').length===1 && document.querySelectorAll('.ws-rail-report[data-kind=swarm]').length===2")
        stage("Vertical icon rail • separate red Alpha and green Swarm sprite countdowns, no rotation")
        yield 6500
        yield from step("Vertical toolbar • slim icons, same clock and timer")
        # Open each distinct report through its actual sprite button.
        report_ids=json.loads((yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-rail-report')].map(e=>e.dataset.reportId))")))
        for rid in report_ids:
            selector=".ws-rail-report[data-report-id="+json.dumps(rid)+"]"
            yield from js(w.toolbar,"document.querySelector("+json.dumps(selector)+").click();true")
            deadline=time.monotonic()+8
            while "reports" not in shell.popouts:
                if time.monotonic()>deadline:raise RuntimeError("sprite report did not open")
                yield 100
            pane=shell.popouts["reports"]
            yield from ready(pane.view,"location.hash==="+json.dumps("#/report/"+rid)+" && document.querySelector('.popout-body[data-render-status=ready]')",25)
            yield from step("Individual vertical sprite opens its own report")
            pane.close()
            yield 350
        # Show a real multiple-window vertical layout, not just solitary widgets.
        shell.main.showMinimized()
        for tool in ("pokedex","typechart","notes"):
            pane=shell.open_popout(tool,"standard","#/")
            yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')",25)
        try:
            assert all(p.isFloating() for p in shell.popouts.values()),"expected three separate native windows"
            if shell.caps["position"]:
                panels_geometry=[p.frameGeometry() for p in shell.popouts.values()]
                entry["multi_widget_geometry"]={"available":str(w.screen().availableGeometry()),"toolbar":str(w.frameGeometry()),"panels":[str(x) for x in panels_geometry]}
                assert all(not x.intersects(w.frameGeometry()) for x in panels_geometry),("toolbar overlap",entry["multi_widget_geometry"])
                overlaps=[(i,j) for i,x in enumerate(panels_geometry) for j,y in enumerate(panels_geometry) if i<j and x.intersects(y)]
                if overlaps and os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":
                    area=w.screen().availableGeometry()
                    # If every pair is too tall to stack, all three must fit side
                    # by side to avoid overlap. This is a geometric impossibility
                    # on 1024x720 with the standard sizes, not a green placement test.
                    impossible=all(x.height()+y.height()>area.height() for i,x in enumerate(panels_geometry) for y in panels_geometry[i+1:]) and sum(x.width() for x in panels_geometry)>area.width()
                    if impossible:
                        entry.setdefault("conditional_gates",[]).append({"name":"three standard independent widgets nonoverlap","status":"not_applicable_at_available_geometry","details":entry["multi_widget_geometry"],"overlaps":overlaps})
                        assert all(area.contains(x) for x in panels_geometry),("offscreen constrained panel",entry["multi_widget_geometry"])
                        # Verify every native panel can be brought forward and remains
                        # independently visible in this crowded-screen fallback.
                        for tool,p in shell.popouts.items():
                            p.raise_()
                            yield 350
                            assert p.isVisible() and p.isFloating(),tool
                            assert w.screen().grabWindow(0).save(str(out/("constrained-raise-"+tool+".png")))
                        entry["actions"].append("crowded desktop: each standard panel stays on-screen and can be raised independently")
                    else:raise AssertionError(("panel overlap with no proven geometric constraint",entry["multi_widget_geometry"]))
                else:assert not overlaps,("panel overlap",entry["multi_widget_geometry"])
            yield from step("Three simultaneous independent vertical widgets • Pokédex, Type Matchups and Notes")
        except AssertionError as exc:
            if os.environ.get("PMC_STAGE4_SCREENSHOTS")!="1":raise
            entry.setdefault("failures",[]).append(str(exc))
            stage("Three-widget geometry failure — captured before continuing")
            yield 500
            assert w.screen().grabWindow(0).save(str(out/"multi-widget-geometry-failure.png"))
        for pane in list(shell.popouts.values()):pane.close()
        yield 250
        shell.navigate_main("#/settings/windows")
        yield from ready(view,"document.querySelector('[data-toolbar-labels]')")
        yield from setting("window.workspace.toolbar_labels","full","[data-toolbar-labels] [role=radio]",1)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-vertical.ws-labels')")
        yield from step("Vertical toolbar • icons and text")
        yield from setting("window.workspace.toolbar_labels","hover","[data-toolbar-labels] [role=radio]",2)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-vertical.ws-hover-labels')")
        yield 400
        if shell.caps["position"]:w.move(30,40)
        original_geometry=w.geometry()
        yield from ready(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].some(b=>b.getClientRects().length)")
        yield from js(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].find(b=>b.getClientRects().length).dispatchEvent(new PointerEvent('pointerenter'));true")
        yield from ready(w.toolbar,"document.querySelector('.ws-reveal-outside')")
        yield 650
        assert w.geometry()==original_geometry
        if shell.caps["position"]:assert w.hover_label.isVisible()
        yield from step("Hover one vertical shortcut • only its text extends")
        yield from js(w.toolbar,"document.querySelector('.ws-reveal-outside').dispatchEvent(new PointerEvent('pointerleave'));true")
        yield 250
        assert not w.hover_label.isVisible()
        yield from setting("window.workspace.toolbar_labels","icons","[data-toolbar-labels] [role=radio]",0)
        yield from ready(w.toolbar,"!document.querySelector('.ws-bar.ws-labels')")
        for value in (64,48):
            yield from number("window.workspace.rail_width",value,'input[aria-label="Vertical icon toolbar width"]')
            yield from step("Vertical icon width "+str(value)+" px")
        for value in (70,0):
            yield from number("window.workspace.live_divider",value,'input[aria-label="Vertical live divider position"]')
            yield from step("Vertical live divider "+str(value)+"%")
        # Demonstrate the short-height behavior and overflow using the actual size field.
        for value in (280,600):
            yield from number("window.workspace.launcher_height",value,'input[aria-label="Vertical launcher height"]')
            yield from step("Vertical launcher height "+str(value))
        for tool in ("legendaries","cave","reports","events","timers"):
            stage("Vertical transient preview • "+tool)
            yield from preview(tool)
            entry["actions"].append("vertical transient preview "+tool)
        yield from setting("window.workspace.orientation","horizontal","[data-toolbar-orientation] [role=radio]",0)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar').getAttribute('aria-orientation')==='horizontal'")
        if shell.caps["position"]:w.move(30,40)
        yield from setting("window.workspace.toolbar_labels","full","[data-toolbar-labels] [role=radio]",1)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-labels:not(.ws-vertical)')")
        yield from step("Horizontal toolbar • icons and text")
        yield from setting("window.workspace.toolbar_labels","hover","[data-toolbar-labels] [role=radio]",2)
        yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-hover-labels:not(.ws-vertical)')")
        yield 400
        original_geometry=w.geometry()
        yield from js(w.toolbar,"document.querySelector('.ws-tools [data-tool]:not([style*=\"none\"])').dispatchEvent(new PointerEvent('pointerenter'));true")
        yield 500
        assert w.geometry()==original_geometry
        yield from step("Hover one horizontal shortcut • toolbar remains the same size")
        yield from js(w.toolbar,"document.querySelector('.ws-tools [data-tool]:not([style*=\"none\"])').dispatchEvent(new PointerEvent('pointerleave'));true")
        yield 250
        assert not w.hover_label.isVisible()
        yield from setting("window.workspace.toolbar_labels","icons","[data-toolbar-labels] [role=radio]",0)
        yield from ready(w.toolbar,"!document.querySelector('.ws-bar.ws-labels')")
        for tool in ("legendaries","cave","reports","events","timers"):
            stage("Horizontal transient preview • "+tool)
            yield from preview(tool)
            entry["actions"].append("horizontal transient preview "+tool)
        stage("All tools • native overflow menu")
        labels=native_menu(w.menu)
        assert len(labels)==len(TOOL_TITLES)
        entry["actions"].append("overflow contains every tool")
        stage("Toolbar controls menu")
        native_menu(lambda:w.menu(controls=True))
        entry["actions"].append("controls menu")
        # Multiple independent windows, real keyboard move, collapse, reanchor.
        shell.main.showMinimized()
        p=shell.open_popout("calculator","standard","#/")
        q=shell.open_popout("notes","standard","#/")
        yield from ready(p.view,"document.querySelector('.popout-body[data-render-status=ready]')")
        yield from ready(q.view,"document.querySelector('.popout-body[data-render-status=ready]')")
        yield from step("Two independent widgets • one toolbar")
        if shell.caps["position"]:
            start=p.pos();anchor=w.pos()
            p.drag_handle.setFocus()
            QTest.keyClick(p.drag_handle,Qt.Key_Right)
            assert p.pos()==start+QPoint(12,0) and w.pos()==anchor
            yield from step("Move calculator independently")
            w.reanchor_widget(p)
            yield from step("Return calculator to toolbar")
        yield from js(w.toolbar,"document.querySelector('.ws-bar > .ws-btn:last-child').click();true")
        deadline=time.monotonic()+5
        while not w.collapsed:
            if time.monotonic()>deadline:raise RuntimeError("toolbar collapse command not processed")
            yield 50
        assert all(not x.isVisible() for x in shell.popouts.values())
        yield from step("Collapse to toolbar only")
        yield from js(w.toolbar,"document.querySelector('.ws-bar > .ws-btn:last-child').click();true")
        deadline=time.monotonic()+5
        while w.collapsed:
            if time.monotonic()>deadline:raise RuntimeError("toolbar expand command not processed")
            yield 50
        yield from step("Restore open widgets")
        # Native page menu actions, names, reorder and limit.
        first=w.pages["active"]
        stage("Add workspace page")
        native_menu(w.pages_menu,shell.tr_ui("Add workspace page"))
        assert len(w.pages["pages"])==2
        second=w.pages["active"]
        stage("Rename workspace page • Research")
        native_menu(w.pages_menu,shell.tr_ui("Rename workspace page"),"rename")
        assert w.active_page()["name"]=="Research"
        shell.open_popout("pokedex","standard","#/")
        yield from ready(shell.popouts["pokedex"].view,"document.querySelector('.popout-body[data-render-status=ready]')")
        yield from step("Research page has its own widget layout")
        stage("Switch to page 1 • original widgets")
        native_menu(w.pages_menu,"1")
        assert w.pages["active"]==first and set(shell.popouts)=={"calculator","notes"}
        yield from step("Page 1 restored")
        stage("Switch to Research page")
        native_menu(w.pages_menu,"2 · Research")
        assert w.pages["active"]==second
        stage("Move Research page left")
        native_menu(w.pages_menu,shell.tr_ui("Move page left"))
        assert w.pages["pages"][0]["id"]==second
        stage("Move Research page right")
        native_menu(w.pages_menu,shell.tr_ui("Move page right"))
        assert w.pages["pages"][1]["id"]==second
        for i in range(3,7):
            stage("Add workspace page "+str(i))
            native_menu(w.pages_menu,shell.tr_ui("Add workspace page"))
        assert len(w.pages["pages"])==6
        stage("Six workspace pages • limit visible")
        native_menu(w.pages_menu)
        entry["actions"].append("add, rename, switch, restore, reorder and six-page limit")
        for i in range(6,1,-1):
            stage("Remove synthetic workspace layout "+str(i))
            native_menu(w.pages_menu,shell.tr_ui("Remove workspace page"),"remove")
        assert len(w.pages["pages"])==1
        entry["actions"].append("remove synthetic layouts; original retained")
        shell.navigate_main("#/settings/windows")
        yield from ready(view,"document.querySelector('[data-toolbar-orientation]')")
        # Actual switches for appearance, behavior and panel sizes.
        for idx,key in ((0,"window.workspace.glass"),(1,"window.workspace.rounded")):
            old=ctx.settings.get(key)
            yield from setting(key,not old,appearance+" input[type=checkbox]",idx)
            yield from step(key.rsplit(".",1)[-1]+" "+str(not old))
            yield from setting(key,old,appearance+" input[type=checkbox]",idx)
            if os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":yield from step(key.rsplit(".",1)[-1]+" "+str(old))
        for value in (65,88):
            yield from number("window.workspace.window_opacity",value,appearance+" input[type=range]")
            yield from step("Workspace opacity "+str(value)+"%")
        for idx,key in ((0,"app.restore_popouts"),(1,"window.workspace.pinned"),(2,"window.workspace.locked")):
            if idx==1 and not shell.caps["pin"]:continue
            old=ctx.settings.get(key)
            yield from setting(key,not old,behavior+" input[type=checkbox]",idx)
            yield from step(key.rsplit(".",1)[-1]+" "+str(not old))
            yield from setting(key,old,behavior+" input[type=checkbox]",idx)
        for idx,value in ((0,"small"),(2,"large"),(1,"medium")):
            yield from setting("window.workspace.panel_size",value,panels+" [role=radio]",idx)
            yield from step("Independent widget size • "+value)
        # Individual widget settings, including preview vs fixed-widget action.
        yield from js(view,"(()=>{const e=document.querySelector('.workspace-overrides');if(!e.open)e.querySelector('summary').click();const s=e.querySelector('select');s.value='legendaries';s.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        overrides=".workspace-overrides"
        yield from ready(view,"document.querySelector('.workspace-overrides[open] [role=radio]')")
        yield from step("Individual widget overrides • Legendary rotation")
        for idx,value in ((0,"widget"),(1,"preview")):
            yield from setting("window.legendaries.toolbar_action",value,overrides+" [role=radio]",idx)
            yield from step("Legendary toolbar action • "+value)
        yield from js(view,"(()=>{const s=document.querySelector('.workspace-overrides select');s.value='calculator';s.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        yield from ready(view,"document.querySelector('.workspace-overrides select').value==='calculator'")
        for idx,value in ((1,"small"),(3,"large"),(0,"inherit")):
            yield from setting("window.calculator.panel_size",value,overrides+" [role=radio]",idx)
            yield from step("Calculator size override • "+value)
        for idx,value in ((4,"compact"),(6,"expanded"),(5,"standard")):
            yield from setting("window.calculator.mode",value,overrides+" [role=radio]",idx)
            yield from step("Calculator content mode • "+value)
        for key,label,value,restore in (("text_scale","Text size",120,100),("bg_opacity","Background",70,92),("sprite_scale","Sprite size",120,100)):
            old=ctx.settings.get("window.calculator."+key)
            selector=overrides+' input[aria-label='+json.dumps(label)+']'
            if (yield from js(view,"Boolean(document.querySelector("+json.dumps(selector)+"))")):
                yield from number("window.calculator."+key,value,selector)
                yield from step("Individual calculator "+label+" "+str(value))
                yield from number("window.calculator."+key,old,selector)
        yield from js(view,"(()=>{const e=document.querySelector('.workspace-connected-options');if(!e.open)e.querySelector('summary').click();return true;})()")
        old=ctx.settings.get("window.workspace.adaptive_size")
        yield from setting("window.workspace.adaptive_size",not old,".workspace-connected-options input[type=checkbox]")
        yield from step("Connected adaptive size "+str(not old))
        yield from setting("window.workspace.adaptive_size",old,".workspace-connected-options input[type=checkbox]")
        # Optional compatibility mode is visibly selected and explicitly labeled.
        yield from setting("window.workspace.separate_tools",False,panels+" input[type=checkbox]",0)
        yield 600
        assert not w.separate
        shell.main.showMinimized()
        stage("OPTIONAL connected compatibility • not default independent workspace")
        w.resize(820,600)
        if shell.caps["position"]:w.move(30,40)
        if len(shell.popouts)<2:
            shell.open_popout("calculator","standard","#/")
            shell.open_popout("notes","standard","#/")
        yield from step("Optional connected layout")
        for direction in ("horizontally","vertically"):
            stage("Connected compatibility • tile tools "+direction)
            native_menu(lambda:w.menu(controls=True),shell.tr_ui("Tile tools "+direction))
            yield from step("Connected compatibility • "+direction)
        # Return through the real setting, not a different executable.
        shell.navigate_main("#/settings/windows")
        yield from ready(view,"document.querySelector('[data-toolbar-orientation]')")
        yield from setting("window.workspace.separate_tools",True,panels+" input[type=checkbox]",0)
        yield 600
        assert w.separate
        yield from step("Default independent layout restored")
        for pane in list(shell.popouts.values()):pane.close()
        _settings_set(ctx,{"window.workspace.launcher_width":430,"window.workspace.launcher_height":430,"window.workspace.follow_panel_width":True,"window.workspace.live_glance":False})
        shell.navigate_main("#/home")
        yield from ready(view,"document.querySelector('#main[data-render-status=ready]')")
        entry["status"]="failed" if entry.get("failures") else "passed"
        if entry.get("failures"):entry["error"]="; ".join(entry["failures"])
    except Exception as exc:
        entry["error"]=repr(exc)
        entry["traceback"]=traceback.format_exc()
        stage("Workspace tour stopped • verification failed; see report")
        yield 2500
    record(entry)


def actual_alphapedia(ctx,shell,w,js,ready,capture,stage,out):
    """Explicit owner-requested real provider QA, isolated temporary profile only.

    Never merge synthetic and real reports. No publication or credentials.
    Distinguish provider availability from UI test results and zero active reports.
    """
    result={"status":"not_verified","actions":[],"provider":"Alphapedia public ntfy", "real_network":True}
    view=shell.main.view
    try:
        assert not ctx.settings.get("live.ntfy.enabled"),"synthetic fixture unexpectedly connected"
        assert not ctx.shinyboard.snapshot().get("identity"),"must not use a ShinyBoard account"
        for pane in list(shell.popouts.values()):pane.close()
        # Only the isolated showcase DB contains these synthetic rows. No owner's data is present.
        result["synthetic_rows_cleared"]=ctx.live.clear()
        _settings_set(ctx,{"notify.alpha":"off","notify.swarm":"off","window.workspace.orientation":"horizontal","window.workspace.toolbar_labels":"icons","window.workspace.launcher_width":660,"live.ntfy.server":"https://ntfy.pokemmotools.org","live.ntfy.topic":"alphapings,swarmpings"})
        shell.navigate_main("#/live/reports")
        yield from ready(view,"document.querySelector('.source-bar .btn.primary')",25)
        stage("Real Alphapedia connection • synthetic reports removed; no real ShinyBoard account")
        yield 1800
        yield from js(view,"document.querySelector('.source-bar .btn.primary').click();true")
        yield from ready(view,"document.querySelector('.modal-back .m-foot .btn.primary')")
        yield from capture(shell.main,"alphapedia-read-only-consent")
        yield from js(view,"document.querySelector('.modal-back .m-foot .btn.primary').click();true")
        yield from ready(view,"!document.querySelector('.modal-back')")
        deadline=time.monotonic()+35
        while time.monotonic()<deadline:
            status=ctx.live.source_status()
            if status["enabled"] and status["status"]=="connected" and status.get("last_success_at"):break
            yield 250
        # Allow cached notifications to arrive through the real application service.
        yield 2500
        status=ctx.live.source_status()
        current=ctx.live.current()["current"]
        history=ctx.live.list(include_tests=False,limit=300)
        real=[r for r in current if r.get("provider")=="ntfy" and r["status"]["state"]=="recent" and not r.get("is_test")]
        result.update(source=status,history_reports=len(history),current_alpha=sum(r["kind"]=="alpha" for r in real),current_swarm=sum(r["kind"]=="swarm" for r in real),status="connected" if status["status"]=="connected" and status.get("last_success_at") else "unavailable")
        stage("Actual provider • "+result["status"]+" • history "+str(len(history))+" • current Alpha "+str(result["current_alpha"])+" / Swarm "+str(result["current_swarm"]))
        yield from capture(shell.main,"alphapedia-actual-main")
        result["actions"].append("actual public subscription consent and native source status")
        shell.navigate_main("#/home")
        yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",25)
        yield from capture(shell.main,"alphapedia-actual-home")
        shell.main.showMinimized()
        if shell.caps["position"]:w.move(30,40)
        w.show();w.raise_()
        pane=shell.open_popout("reports","standard","#/")
        yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')",25)
        stage("Actual provider • horizontal independent Reports widget")
        yield 3000
        w.screen().grabWindow(0).save(str(out/"alphapedia-actual-horizontal.png"))
        pane.close()
        _settings_set(ctx,{"window.workspace.orientation":"vertical","window.workspace.launcher_height":600})
        yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-vertical')")
        yield 1000
        pane=shell.open_popout("reports","standard","#/")
        yield from ready(pane.view,"document.querySelector('.popout-body[data-render-status=ready]')",25)
        stage("Actual provider • vertical report rail and independent Reports widget")
        yield 3500
        w.screen().grabWindow(0).save(str(out/"alphapedia-actual-vertical.png"))
        result["actions"].append("actual feed on main Home, Reports and both native orientations")
        pane.close()
    except Exception as exc:
        result["status"]="verification_error";result["error"]=repr(exc)
        stage("Actual Alphapedia verification did not complete; see report")
        yield 2000
    finally:
        _settings_set(ctx,{"live.ntfy.enabled":False,"window.workspace.orientation":"horizontal","window.workspace.launcher_width":430,"window.workspace.launcher_height":430})
        ctx.live.apply_settings()
    return result
