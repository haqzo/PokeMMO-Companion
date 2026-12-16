"""Real native workspace smoke with synthetic reports; no owner credentials."""
import json,sys,tempfile,time,runpy,os,traceback,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QPoint,QRect,QTimer,Qt
from PySide6.QtWidgets import QApplication,QMenu,QInputDialog
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,_settings_set

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    video=os.environ.get('PMC_AUDIT_VIDEO')=='1'
    result={"status":"incomplete","checks":[]}
    def checkpoint(stage):
        result["stage"]=stage
        print("Workspace QA:",stage,"status:",result["status"],flush=True)
        (out/"report.json").write_text(json.dumps(result,indent=2))

    with tempfile.TemporaryDirectory(prefix="workspace-qa-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        ctx.settings.update({"window.workspace.launcher_width":640,"window.workspace.rail_width":48,"window.workspace.rail_label_width":156,"window.workspace.toolbar_scale":100,"window.workspace.separate_tools":False,"window.workspace.vertical_auto_fit":False,"window.workspace.live_show_events":False,"app.onboarded":True,"app.language":"en","live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,"reference.auto_update":False,"app_updates.auto_check":False,"backup.auto_hours":0,"game.watch":False,"notify.alpha":"off","notify.swarm":"off"})
        fixture=runpy.run_path(str(ROOT/"tests/test_live_provider.py"))["_msg"]
        ctx.live.ingest(fixture("alpha","qa-alpha",ago_s=60))
        # Keep synthetic swarms active throughout the long native tour; their
        # normal 20-minute expiry is independently covered by clock tests.
        ctx.live.ingest(fixture("swarm","qa-swarm",ago_s=60))
        ctx.live.ingest(fixture("swarm","qa-swarm-2",ago_s=120,message="Hoenn\nRoute 119"))
        server=CompanionServer(ctx,0).start();shell=QtShell(ctx,server,app)
        shell.main.show()
        w=shell.ensure_workspace();w.show()
        def js(view,expr):
            r=[];view.page().runJavaScript(expr,r.append)
            deadline=time.monotonic()+5
            while not r:
                if time.monotonic()>deadline:raise RuntimeError("JS probe timeout")
                yield 25
            if video and '.click()' in expr:yield 400
            return r[0]
        def ready(view,expr):
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                if (yield from js(view,"Boolean("+expr+")")):return
                yield 100
            state=yield from js(view,"JSON.stringify({width:innerWidth,height:innerHeight,counts:document.querySelector('.ws-counts')?.outerHTML,glance:!!document.querySelector('.ws-glance'),reports:document.querySelectorAll('.ws-rail-report').length,focused:document.activeElement?.className})")
            raise RuntimeError("not ready: "+expr+"; state="+str(state))
        def capture(name):
            yield 1800 if video else 400
            screen = w.screen()
            if app.platformName() == "windows":
                # Grabbing the transparent HWND can return a cached corner
                # with black pixels in place of current WebEngine content.
                bounds = QRect(w.mapToGlobal(QPoint()), w.size())
                assert screen.geometry().contains(bounds), (name, bounds, screen.geometry())
                origin = screen.geometry().topLeft()
                pixmap = screen.grabWindow(0, bounds.x()-origin.x(), bounds.y()-origin.y(), bounds.width(), bounds.height())
            else:
                pixmap = screen.grabWindow(w.winId())
            assert not pixmap.isNull() and pixmap.save(str(out/(name+".png"))), name
        def menu_number(label,value,accept=True):
            # Use the same native QAction and real modal number dialog as the owner.
            menu=QMenu(w);w.populate_toolbar_size_menu(menu)
            action=next(a for a in menu.actions() if a.text().startswith(shell.tr_ui(label)+' · '))
            seen=[]
            def choose():
                dialog=app.activeModalWidget()
                if isinstance(dialog,QInputDialog):
                    seen.append(True);dialog.setIntValue(value)
                    if accept:dialog.accept()
                    else:dialog.reject()
                elif dialog is not None:dialog.close()
            QTimer.singleShot(400,choose)
            action.trigger();menu.deleteLater()
            assert seen, ('native toolbar sizing dialog missing',label)
        def workload():
            nonlocal w
            yield from ready(w.toolbar,"document.querySelector('.ws-counts[data-alpha=\\'1\\'][data-swarm=\\'2\\']')")
            yield from ready(w.toolbar,"document.querySelector('.ws-art img')?.naturalWidth>0 || document.querySelector('.ws-art svg')")
            assert w.height()<=36,(w.width(),w.height())
            assert w.width()==640
            if shell.caps["position"]:
                from PySide6.QtGui import QGuiApplication
                target=QGuiApplication.screenAt(shell.main.frameGeometry().center()) or shell.main.screen()
                assert w.screen()==target and target.availableGeometry().contains(w.frameGeometry()), (
                    "fresh workspace monitor placement",w.frameGeometry(),target.availableGeometry())
                result["checks"].append("fresh workspace on main-window monitor")
            yield from ready(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].filter(e=>e.getClientRects().length).length===6")
            yield from ready(w.toolbar,"document.querySelector('.ws-clock').getBoundingClientRect().width>0")
            w.update_drag_region()
            deadline=time.monotonic()+5
            while time.monotonic()<deadline and (w._drag_rect.isEmpty() or not w.clock_drag.isVisible()):
                yield 100
            assert not w._drag_rect.isEmpty() and w._drag_rect.width()>60, ("clock drag region",w._drag_rect,w.toolbar.rect(),w.toolbar.zoomFactor())
            assert not hasattr(w,"handle"), "obsolete drag grip still present"
            assert w.clock_drag.isVisible() and w.clock_drag.geometry()==w._drag_rect, ("clock drag surface",w.clock_drag.isVisible(),w.clock_drag.geometry(),w._drag_rect,w.toolbar.rect(),w.pref("locked"))
            # Verify actual rendered bounds, not only the native window size.
            for selector in (".ws-live", ".ws-counts", ".ws-ring", ".ws-clock", ".ws-next", ".ws-bar > .ws-btn:last-child"):
                expr="(()=>{const e=document.querySelector("+json.dumps(selector)+");if(!e)return false;const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1;})()"
                assert (yield from js(w.toolbar,expr)),selector+" clipped"
            assert (yield from js(w.toolbar,"document.querySelector('.ws-name').getBoundingClientRect().width>=35"))
            assert (yield from js(w.toolbar,"document.querySelector('.ws-clock').getBoundingClientRect().left>=document.querySelector('.ws-live').getBoundingClientRect().right"))
            assert not w.mask().isEmpty() and not w.mask().contains(w.rect().topLeft())
            assert w.glass_edge.isVisible() and w.glass_edge.testAttribute(Qt.WA_TransparentForMouseEvents)
            yield from ready(w.toolbar,"document.documentElement.classList.contains('workspace-glass')")
            yield from capture("01-slim-launcher")
            # Full-screen composited comparisons over the actual main app.
            # Window-only grabs cannot establish visible desktop transparency.
            if video and shell.caps["position"] and shell.caps["window_opacity"]:
                old_pos=w.pos()
                old_opacity=ctx.settings.get("window.workspace.window_opacity")
                try:
                    w.move(shell.main.geometry().center()-w.rect().center())
                    w.raise_()
                    for opacity in (100,95,88,82):
                        _settings_set(ctx,{"window.workspace.window_opacity":opacity})
                        yield 1800
                        assert abs(w.windowOpacity()-opacity/100)<0.02, ("opacity property",opacity,w.windowOpacity())
                        w.screen().grabWindow(0).save(str(out/("composited-opacity-"+str(opacity)+".png")))
                finally:
                    _settings_set(ctx,{"window.workspace.window_opacity":old_opacity})
                    w.move(old_pos)
            _settings_set(ctx,{"window.workspace.glass":False})
            yield from ready(w.toolbar,"!document.documentElement.classList.contains('workspace-glass')")
            assert not w.glass_edge.isVisible()
            yield from capture("17-flat-launcher")
            _settings_set(ctx,{"window.workspace.glass":True,"appearance.high_contrast":True})
            yield from ready(w.toolbar,"document.documentElement.classList.contains('high-contrast')")
            assert not w.glass_edge.isVisible()
            _settings_set(ctx,{"appearance.high_contrast":False})
            yield from ready(w.toolbar,"document.documentElement.classList.contains('workspace-glass')")
            assert w.glass_edge.isVisible()
            _settings_set(ctx,{"window.workspace.rounded":False,"window.workspace.launcher_width":660})
            yield 300
            assert w.mask().isEmpty() and w.width()==660
            _settings_set(ctx,{"window.workspace.rounded":True,"window.workspace.launcher_width":430})
            yield 300
            assert not w.mask().isEmpty() and w.width()==430
            _settings_set(ctx,{"window.workspace.toolbar":["calculator","pokedex","typechart"]})
            yield from ready(w.toolbar,"document.querySelector('.ws-tools [data-tool]')?.dataset.tool==='calculator'")
            assert (yield from js(w.toolbar,"document.querySelector('[data-tool=calculator]').getBoundingClientRect().width>0"))
            yield from capture("06-custom-toolbar")
            _settings_set(ctx,{"window.workspace.toolbar":["pokedex","typechart","storyline","notes","timers","calculator"]})
            yield from ready(w.toolbar,"document.querySelector('.ws-tools [data-tool]')?.dataset.tool==='pokedex'")
            yield from js(w.toolbar,"document.querySelector('.ws-callout').click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar')")
            deadline=time.monotonic()+10
            while "reports" not in shell.popouts:
                if time.monotonic()>deadline:raise RuntimeError("ticker did not open report")
                yield 100
            reports=shell.popouts["reports"]
            yield from ready(reports.view,"document.querySelector('.rep-detail-head')")
            yield from capture("05-ticker-report-detail")
            reports.close()
            yield 400
            yield from js(w.toolbar,"document.querySelector('[data-tool=pokedex]').click();true")
            yield from ready(w.toolbar,"document.querySelector('[data-tool=pokedex]').classList.contains('on')")
            dex=shell.popouts["pokedex"]
            yield from ready(dex.view,"document.querySelector('.dex-card')")
            # User-chosen large layout, not automatic resizing of populated docks.
            w.resize(720,520)
            yield from js(w.toolbar,"document.querySelector('[data-tool=typechart]').click();true")
            chart=shell.popouts.get("typechart")
            deadline=time.monotonic()+10
            while chart is None:
                if time.monotonic()>deadline:raise RuntimeError("typechart not opened")
                yield 100
                chart=shell.popouts.get("typechart")
            yield from ready(chart.view,"document.querySelector('.tc-popout .tc-controls [role=radio]')")
            yield from capture("02a-focused-type-matchups")
            yield from js(chart.view,"document.querySelector('.tc-controls [role=radio]').click();true")
            yield from ready(chart.view,"document.querySelector('.typechart')")
            assert (yield from js(chart.view,"!document.querySelector('.tc-extra').open"))
            yield from js(chart.view,"document.querySelector('.tc-axis[data-axis=row][data-index=\"1\"]').click();true")
            yield from ready(chart.view,"document.querySelector('th[data-r=\"1\"].hl-row')")
            yield from js(chart.view,"document.querySelector('.tc-axis[data-axis=col][data-index=\"2\"]').click();true")
            yield from ready(chart.view,"document.querySelector('td[data-r=\"1\"][data-c=\"2\"].hl-x')")
            yield from capture("20-type-chart-axis-selection")
            yield from js(chart.view,"document.querySelector('.typechart td[data-r]').click();true")
            yield from ready(chart.view,"document.querySelector('.typechart .hl-x')")
            assert dex.window()==w and chart.window()==w
            assert not dex.isFloating() and not chart.isFloating()
            yield from capture("02-two-docked-tools")
            shell.main.close()
            assert w.isVisible() and not shell.main.isVisible() and not shell.quitting
            w.collapse()
            yield 500
            assert w.height()<=36 and len(shell.popouts)==2
            yield from capture("03-launcher-only")
            w.expand()
            w.save_layout()
            saved=ctx.settings.get("window.workspace.layout")
            assert len(saved["tools"])==2 and saved["dock"]
            chart.close()
            yield 250
            assert "typechart" not in shell.popouts
            w.resize(360,440)
            yield from capture("04-narrow-panel")
            assert (yield from js(w.toolbar,"document.querySelector('.ws-tools [data-tool=pokedex]').getBoundingClientRect().width>0"))
            assert (yield from js(w.toolbar,"document.querySelector('.ws-name').getBoundingClientRect().width>=35"))
            # Keep the actual narrow-layout invariant: visible first shortcut,
            # readable report, overflow access, clock and controls inside the rail.
            assert (yield from js(w.toolbar,"""(() => {
                const bar=document.querySelector('.ws-bar'), bounds=bar.getBoundingClientRect();
                const required=[document.querySelector('.ws-tools > :last-child'), document.querySelector('.ws-clock'), ...bar.querySelectorAll(':scope > .ws-btn:not([hidden])')];
                return required.every(e=>{const r=e.getBoundingClientRect();return r.width>0 && r.left>=bounds.left-1 && r.right<=bounds.right+1;});
            })()"""))
            # Ensure native chrome follows theme changes, then restore defaults.
            _settings_set(ctx,{"appearance.theme":{"base":"arctic"}})
            deadline=time.monotonic()+10
            while '"arctic"' not in w._chrome_key[0]:
                if time.monotonic()>deadline:raise RuntimeError("native theme did not update")
                yield 100
            yield from capture("07-arctic-workspace")
            _settings_set(ctx,{"appearance.theme":None})
            result["checks"]=["32px collapsed launcher","three synthetic concurrent reports","focused and matrix Type Matchups with cell selection","two real docked tool views","close main preserves workspace","collapse retains tools","layout stored","close individual tool"]
            dex.close()
            yield 400
            ctx.timers.create(name="QA reusable",seconds=300,sound=False,notify=False)
            shell.navigate_main("#/home")
            yield from ready(shell.main.view,"location.hash==='#/home'")
            timer=shell.open_popout("timers","standard","")
            yield from ready(timer.view,"document.querySelector('.tm-slim')")
            yield 700
            assert w.height()<=300,(w.width(),w.height())
            one_height=w.height()
            assert (yield from js(timer.view,"document.querySelector('.popout-body').scrollHeight<=document.querySelector('.popout-body').clientHeight+2")), "one timer has avoidable vertical scrolling"
            yield from capture("18-one-timer-natural")
            second=ctx.timers.create(name="QA second timer",seconds=600,sound=False,notify=False,start=True)
            yield from ready(timer.view,"document.querySelectorAll('.tm-card').length===2")
            deadline=time.monotonic()+8
            while w.height()<=one_height+12:
                if time.monotonic()>deadline:raise RuntimeError("two timers did not grow the workspace")
                yield 100
            assert (yield from js(timer.view,"document.querySelector('.popout-body').scrollHeight<=document.querySelector('.popout-body').clientHeight+2")), "two timers have avoidable vertical scrolling"
            yield from capture("19-two-timers-natural")
            ctx.timers.delete(second["id"])
            yield from ready(timer.view,"document.querySelectorAll('.tm-card').length===1")
            deadline=time.monotonic()+8
            while abs(w.height()-one_height)>12:
                if time.monotonic()>deadline:raise RuntimeError("workspace did not shrink after deleting second timer")
                yield 100
            result["checks"].append("single-tool timer content grows and shrinks without unnecessary scroll")
            assert (yield from js(shell.main.view,"location.hash==='#/home'"))
            yield from js(timer.view,"document.querySelector('.tm-more > summary').click();true")
            yield from js(timer.view,"document.querySelector('.tm-more-actions button').click();true")
            yield from ready(timer.view,"document.querySelector('.tm-upreset')")
            assert any(p["label"]=="QA reusable" for p in ctx.timers.presets())
            yield from js(timer.view,"document.querySelectorAll('.tm-more[open] > summary').forEach(e=>e.click());true")
            assert (yield from js(timer.view,"!document.querySelector('.tm-preset-library').open"))
            yield from js(timer.view,"document.querySelector('.tm-preset-library > summary').click();true")
            yield from ready(timer.view,"document.querySelector('.tm-preset-library[open] .tm-upreset button')?.getBoundingClientRect().height>0")
            existing={t["id"] for t in ctx.timers.list()["timers"]}
            yield from js(timer.view,"document.querySelector('.tm-upreset button').click();true")
            deadline=time.monotonic()+10
            while True:
                reused=[t for t in ctx.timers.list()["timers"] if t["id"] not in existing]
                if reused:break
                if time.monotonic()>deadline:raise RuntimeError("saved timer was not reused")
                yield 100
            assert len(reused)==1 and reused[0]["name"]=="QA reusable" and reused[0]["state"]=="running"
            ctx.timers.delete(reused[0]["id"])
            yield from ready(timer.view,"document.querySelectorAll('.tm-card').length===1")
            yield from js(timer.view,"document.querySelector('.tm-preset-library > summary').click();true")
            result["checks"].append("collapsed preset library and reusable timer launch")
            yield from js(timer.view,"document.querySelector('.tm-card .tm-actions > button').click();true")
            yield from ready(timer.view,"document.querySelector('.tm-card[data-state=running]')")
            shell.navigate_main("#/pokedex")
            yield from ready(shell.main.view,"location.hash==='#/pokedex'")
            assert (yield from js(timer.view,"document.querySelector('.tm-card[data-state=running]')!==null"))
            yield from js(timer.view,"document.querySelectorAll('.tm-more[open] > summary').forEach(e=>e.click());document.querySelectorAll('.toast .icon-btn').forEach(e=>e.click());true")
            yield 200
            assert (yield from js(timer.view,"(()=>{const body=document.querySelector('.popout-body').getBoundingClientRect();return [...document.querySelectorAll('.tm-card .tm-actions > button')].every(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.top>=body.top-1&&r.bottom<=body.bottom+1&&r.right<=body.right+1;});})()")), "timer actions clipped"
            yield from capture("08-adaptive-timer")
            w.resize(510,330)
            yield 200
            fixed_extra=ctx.timers.create(name="QA fixed-size timer",seconds=600,sound=False,notify=False)
            yield from ready(timer.view,"document.querySelectorAll('.tm-card').length===2")
            yield 650
            assert (w.width(),w.height())==(510,330),"manual resize overwritten"
            ctx.timers.delete(fixed_extra["id"])
            yield from ready(timer.view,"document.querySelectorAll('.tm-card').length===1")
            w.remember_single_tool()
            assert ctx.settings.get("window.timers.sizes")["standard"]=={"w":510,"h":330}
            assert w.natural_size("timers","standard")== (510,330)
            w.fit_single_tool()
            yield 500
            assert w.width()==430 and 180<=w.height()<=520
            result["checks"].append("remember and fit single-tool size")
            # Deliberate content fitting, not continuous resizing on ticks.
            base=w.height()
            yield from js(timer.view,"document.querySelector('.tm-new > summary').click();true")
            yield from ready(timer.view,"document.querySelector('.tm-new[open]')")
            w.fit_single_tool()
            yield 500
            assert w.height()>base,(base,w.height())
            yield from capture("16-fit-timer-creation")
            yield from js(timer.view,"document.querySelector('.tm-new > summary').click();true")
            w.fit_single_tool()
            yield 500
            assert abs(w.height()-base)<=12,(base,w.height())
            result["checks"].append("fit intrinsic timer content on demand")
            w.resize(720,w.height())
            yield from ready(w.toolbar,"!document.querySelector('.ws-timer-activity').hidden && document.querySelector('.ws-timer-time').textContent.length>0")
            yield from capture("13-wide-live-timer")
            _settings_set(ctx,{"window.workspace.timer_activity":False})
            yield from ready(w.toolbar,"document.querySelector('.ws-timer-activity').hidden")
            _settings_set(ctx,{"window.workspace.timer_activity":True})
            w.resize(430,w.height())
            yield from ready(w.toolbar,"document.querySelector('.ws-timer-activity').hidden")
            result["checks"].extend(["rounded native silhouette and square opt-out","custom collapsed width","responsive active timer activity"])
            result["checks"].extend(["adaptive timer initial geometry","save existing timer as preset","independent main navigation while workspace timer runs"])
            # Independent native toast does not navigate either surface.
            ctx.settings.update({"notify.test":"toast","notify.toast_style":"compact","notify.toast_screen":"workspace","notify.live_presentation":"standalone"})
            ctx.live.create_test("alpha")
            deadline=time.monotonic()+10
            while not shell.toasts:
                if time.monotonic()>deadline:raise RuntimeError("native toast not created")
                yield 100
            alert=shell.toasts[-1]
            assert alert.width()==320 and not alert.isActiveWindow()
            assert (yield from js(shell.main.view,"location.hash==='#/pokedex'"))
            assert (yield from js(timer.view,"document.querySelector('.tm-card[data-state=running]')!==null"))
            if os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":
                yield 450
                assert alert.screen().grabWindow(0).save(str(out/"09-compact-test-toast.png"))
            else:alert.screen().grabWindow(alert.winId()).save(str(out/"09-compact-test-toast.png"))
            if video:yield 2200
            alert.close()
            result["checks"].append("independent compact native notification")
            # Integrated alerts use the same delivery channel, not a second
            # notification subscription. The main route and open timer survive.
            ctx.settings.update({"notify.live_presentation":"workspace","notify.toast_duration":3})
            w.collapse()
            yield 300
            before=w.height()
            ctx.live.create_test("alpha")
            deadline=time.monotonic()+10
            while w._alert_payload is None:
                if time.monotonic()>deadline:raise RuntimeError("integrated alert not created")
                yield 100
            yield 260
            assert not shell.toasts and w.collapsed and w.height()>before
            assert w.alert_title.text() and w.alert_location.text()
            assert w.alert_title.full_text == "Alpha report"
            assert w._alert_payload["report_kind"]=="alpha" and w._alert_payload["is_test"]
            assert "TEST" in w.alert_kind.text()
            assert (yield from js(shell.main.view,"location.hash==='#/pokedex'"))
            yield from capture("10-integrated-alpha")
            ctx.live.create_test("swarm")
            deadline=time.monotonic()+10
            while not w._alert_payload or w._alert_payload["report_kind"]!="swarm":
                if time.monotonic()>deadline:raise RuntimeError("queued swarm not presented")
                yield 100
            yield from capture("11-integrated-swarm")
            deadline=time.monotonic()+10
            while w._alert_payload is not None:
                if time.monotonic()>deadline:raise RuntimeError("integrated alert did not expire")
                yield 100
            yield 260
            assert w.height()==before and w.collapsed and "timers" in shell.popouts
            # Reduced motion uses immediate geometry changes, not a delayed animation.
            _settings_set(ctx,{"appearance.reduced_motion":True})
            yield 100
            ctx.live.create_test("alpha")
            deadline=time.monotonic()+10
            while w._alert_payload is None:
                if time.monotonic()>deadline:raise RuntimeError("reduced motion alert missing")
                yield 25
            assert w.height()>before and w._alert_animation.state().name=="Stopped"
            w.dismiss_live_alert()
            assert w.height()==before
            _settings_set(ctx,{"appearance.reduced_motion":False})
            yield 100
            w.expand()
            yield 250
            assert (yield from js(timer.view,"document.querySelector('.tm-card[data-state=running]')!==null"))
            ctx.live.create_test("alpha")
            deadline=time.monotonic()+10
            while w._alert_payload is None:
                if time.monotonic()>deadline:raise RuntimeError("expanded workspace alert missing")
                yield 100
            yield from capture("12-integrated-expanded")
            assert w._alert_payload is not None
            w.alert_open.click()
            yield from ready(shell.popouts["reports"].view,"document.querySelector('.rep-detail-head')")
            assert (yield from js(shell.main.view,"location.hash==='#/pokedex'"))
            # Two independent arrangements and shared running timer data.
            w.dismiss_live_alert()
            yield 260
            w.save_layout()
            first=w.pages["active"]
            w.rename_page("Hunting")
            w.add_page()
            second=w.pages["active"]
            assert first!=second and not shell.popouts and w.collapsed
            w.rename_page("Research")
            assert len(ctx.settings.get("window.workspace.pages")["pages"])==2
            yield from ready(w.toolbar,"!document.querySelector('.ws-page-button').hidden && document.querySelector('.ws-page-button').textContent==='2'")
            newdex=shell.open_popout("pokedex","standard","#/species/25")
            # Save before WebEngine has loaded the route, not only after.
            w.save_layout()
            assert ctx.settings.get("window.workspace.layout")["tools"][0]["route"]=="#/species/25"
            yield from ready(newdex.view,"document.querySelector('.detail-head')")
            w.save_layout()
            yield from capture("14-research-page")
            # Reconstruct the native workspace against its persisted settings.
            # This tests the same constructor/restore path as startup without
            # restarting the entire process or resetting the running timer.
            w.collapse()
            w.save_layout()
            saved=ctx.settings.get("window.workspace.pages")
            assert saved["active"]==second and len(saved["pages"])==2
            old=w
            old._restoring=True
            old.unload_page_views()
            old.hide()
            old.deleteLater()
            shell.workspace=None
            yield 250
            w=shell.ensure_workspace()
            w.show()
            yield from ready(w.toolbar,"document.querySelector('.ws-page-button')?.textContent==='2'")
            assert w.collapsed and not shell.popouts
            w.save_layout()
            assert ctx.settings.get("window.workspace.pages")==saved
            w.restore_tools()
            assert w.collapsed and set(shell.popouts)=={"pokedex"}
            w.expand()
            yield from ready(shell.popouts["pokedex"].view,"location.hash==='#/species/25' && document.querySelector('.detail-head')")
            result["checks"].append("reconstruct workspace from stored pages and collapsed route")
            yield from capture("15-restored-research-page")
            w.switch_page(first)
            yield from ready(w.toolbar,"document.querySelector('.ws-page-button').textContent==='1'")
            yield from ready(shell.popouts["timers"].view,"document.querySelector('.tm-card[data-state=running]')")
            assert "reports" in shell.popouts and "pokedex" not in shell.popouts
            w.switch_page(second)
            yield from ready(shell.popouts["pokedex"].view,"document.querySelector('.detail-head')")
            assert "timers" not in shell.popouts
            w.move_page(-1)
            assert w.pages["pages"][0]["id"]==second
            assert ctx.settings.get("window.workspace.pages")["active"]==second
            w.remove_page()
            assert w.pages["active"]==first and len(w.pages["pages"])==1
            yield from ready(w.toolbar,"document.querySelector('.ws-page-button').hidden")
            yield from ready(shell.popouts["timers"].view,"document.querySelector('.tm-card[data-state=running]')")
            result["checks"].extend(["independent workspace page layouts","page rename and reorder","remove page preserves shared timers"])
            # Alternative presentation: stable independent width is the fresh
            # default. Explicitly test it before exercising optional matching.
            _settings_set(ctx,{"window.workspace.separate_tools":True,"window.workspace.launcher_width":640,"window.workspace.follow_panel_width":False})
            yield 600
            assert w.separate and w.height()<=36,(w.separate,w.height())
            assert all(p.isFloating() and p.isVisible() for p in shell.popouts.values())
            assert shell.popouts["timers"].window()!=w
            # Opening another tool must not enlarge the toolbar or re-dock
            # already-open windows. Its actual content must load independently.
            # Settings permits percentages between the widget's quick presets.
            previous_scale=ctx.settings.get("window.calculator.sprite_scale")
            _settings_set(ctx,{"window.calculator.sprite_scale":115})
            independent=shell.open_popout("calculator","standard","#/")
            yield from ready(independent.view,"document.querySelector('.calc')")
            yield from js(independent.view,"document.querySelector('.popout-foot .ts-btn').click();true")
            yield from ready(independent.view,"document.querySelector('.ts-pop[role=dialog]')")
            yield 350
            dialog=json.loads((yield from js(independent.view,"""(()=>{
                const pop=document.querySelector('.ts-pop');
                const sizes=pop.querySelector('select:has(option[value="125"])');
                return JSON.stringify({value:sizes.value,options:[...sizes.options].map(e=>Number(e.value)),
                    width:pop.clientWidth,contentWidth:pop.scrollWidth});
            })()""")))
            assert dialog["value"]=="115" and dialog["options"]==[70,85,100,115,125,150],dialog
            assert dialog["contentWidth"]<=dialog["width"]+2,dialog
            yield from js(independent.view,"document.querySelector('.popout-foot .ts-btn').click();true")
            yield from ready(independent.view,"!document.querySelector('.ts-pop')")
            _settings_set(ctx,{"window.calculator.sprite_scale":previous_scale})
            result["checks"].append("custom sprite size selected and quick text controls fit the widget dialog")
            assert independent.isFloating() and independent.isVisible()
            assert independent.titleBarWidget() is not None
            assert independent.titleBarWidget().height()==30
            assert w.width()==640
            _settings_set(ctx,{"window.workspace.follow_panel_width":True})
            yield 400
            assert w.width()==independent.width()
            deadline=time.monotonic()+5
            while not independent.drag_handle.isVisible() and time.monotonic()<deadline:yield 100
            assert independent.drag_handle.isVisible()
            if shell.caps["position"]:
                from PySide6.QtTest import QTest
                from PySide6.QtCore import QPoint
                anchor=w.pos()
                original=independent.pos()
                fixed=independent.size()
                independent.drag_handle.setFocus()
                QTest.keyClick(independent.drag_handle,Qt.Key_Right)
                assert independent.pos()==original+QPoint(12,0)
                assert w.pos()==anchor and independent.size()==fixed
                w.reanchor_widget(independent)
                assert w.pos()==anchor and independent.size()==fixed
                result["checks"].append("move widget independently and return to toolbar")
                # Actual X11 pointer input, not just keyboard movement or
                # directly invoking the widget's drag handler.
                if QApplication.platformName()=="xcb" and shutil.which("xdotool"):
                    independent.raise_()
                    yield 300
                    start=independent.drag_handle.mapToGlobal(independent.drag_handle.rect().center())
                    original=independent.pos()
                    others={key:p.pos() for key,p in shell.popouts.items() if p is not independent}
                    available=independent.screen().availableGeometry()
                    dx=72 if independent.frameGeometry().right()+72<=available.right() else -72
                    dy=32 if independent.frameGeometry().bottom()+32<=available.bottom() else -32
                    def pointer(*args):
                        subprocess.run(["xdotool",*map(str,args)],check=True,timeout=5)
                    pointer("mousemove",start.x(),start.y())
                    yield 150
                    pointer("mousedown",1)
                    try:
                        yield 150
                        pointer("mousemove",start.x()+dx,start.y()+dy)
                        yield 300
                    finally:
                        pointer("mouseup",1)
                    yield 300
                    assert independent.pos()==original+QPoint(dx,dy), ("pointer drag",original,independent.pos(),dx,dy)
                    assert w.pos()==anchor and independent.size()==fixed
                    assert all(shell.popouts[key].pos()==pos for key,pos in others.items())
                    if video:
                        yield 1800
                        w.screen().grabWindow(0).save(str(out/"22-independent-pointer-drag.png"))
                    w.reanchor_widget(independent)
                    yield 300
                    assert w.pos()==anchor and independent.size()==fixed
                    result["checks"].append("X11 pointer drag moves only the independent widget")
                else:
                    assert not os.environ.get("PMC_REQUIRE_NATIVE_POINTER"), "native pointer test requires xcb and xdotool"
                    result["checks"].append("X11 pointer drag not exercised on this backend")
            menu=w.preview_menu("legendaries")
            labels=[a.text() for a in menu.actions()]
            assert any("Kanto" in x for x in labels) and any("Johto" in x for x in labels)
            assert "legendaries" not in shell.popouts
            menu.deleteLater()
            result["checks"].append("temporary legendary preview does not open a persistent widget")
            # Exercise the actual transient native popup, including its
            # lifecycle, screenshot, dismissal and persistent-widget action.
            from PySide6.QtTest import QTest
            from PySide6.QtWidgets import QMenu
            previous_tools=set(shell.popouts)
            previous_toolbar=ctx.settings.get("window.workspace.toolbar")
            previous_action=ctx.settings.get("window.legendaries.toolbar_action")
            _settings_set(ctx,{"window.workspace.toolbar":["legendaries"],"window.legendaries.toolbar_action":"preview"})
            yield from ready(w.toolbar,"document.querySelector('[data-tool=legendaries]')?.dataset.presentation==='preview'")
            def wait_popup():
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    popup=QApplication.activePopupWidget()
                    if isinstance(popup,QMenu) and popup.isVisible():
                        return popup
                    yield 50
                raise RuntimeError("native toolbar preview did not open")
            yield from js(w.toolbar,"document.querySelector('[data-tool=legendaries]').click();true")
            popup=yield from wait_popup()
            assert set(shell.popouts)==previous_tools
            assert any("Kanto" in a.text() for a in popup.actions())
            assert any("Johto" in a.text() for a in popup.actions())
            assert popup.actions()[-1].isEnabled()
            if shell.caps["position"]:
                assert popup.screen().availableGeometry().contains(popup.frameGeometry())
            if video:
                yield 1800
                w.screen().grabWindow(0).save(str(out/"23-legendary-toolbar-preview.png"))
            QTest.keyClick(popup,Qt.Key_Escape)
            yield 300
            assert QApplication.activePopupWidget() is None and set(shell.popouts)==previous_tools
            yield from js(w.toolbar,"document.querySelector('[data-tool=legendaries]').click();true")
            popup=yield from wait_popup()
            QTest.mouseClick(popup,Qt.LeftButton,pos=popup.actionGeometry(popup.actions()[-1]).center())
            deadline=time.monotonic()+10
            while "legendaries" not in shell.popouts:
                if time.monotonic()>deadline:raise RuntimeError("preview Open widget action failed")
                yield 100
            legend=shell.popouts["legendaries"]
            yield from ready(legend.view,"document.querySelector('.ws-roamer-widget')")
            assert legend.isFloating() and legend.isVisible()
            assert w.width()==legend.width()
            # Main + toolbar + seven tools exceed the old per-origin HTTP/1.1
            # persistent-connection ceiling. Verify real content and event fanout.
            extras=[]
            for key,selector in (("natures",".popout-body[data-render-status=ready]"),("cave",".ws-cave-widget"),("notes",".popout-body[data-render-status=ready]")):
                assert key not in shell.popouts
                pane=shell.open_popout(key,"standard","#/")
                extras.append(pane)
                yield from ready(pane.view,"document.querySelector("+json.dumps(selector)+")")
                assert pane.isFloating() and pane.isVisible()
            assert len(shell.popouts)>=7
            recipients=[shell.main.view,w.toolbar]+[p.view for p in shell.popouts.values()]
            for view in recipients:
                assert (yield from js(view,"window.__companionNativeEventBridge===true && typeof window.__companionReceiveEvents==='function'"))
            _settings_set(ctx,{"appearance.high_contrast":True})
            for view in recipients:
                yield from ready(view,"document.documentElement.classList.contains('high-contrast')")
            _settings_set(ctx,{"appearance.high_contrast":False})
            for view in recipients:
                yield from ready(view,"!document.documentElement.classList.contains('high-contrast')")
            result["checks"].append("seven native tools plus main and toolbar load and receive shared settings without per-view SSE")
            if video:
                yield 1800
                w.screen().grabWindow(0).save(str(out/"25-seven-native-tools.png"))
            for pane in extras:pane.close()
            yield 300
            shell.open_popout("legendaries","standard","")
            yield 300
            if video:
                yield 1800
                w.screen().grabWindow(0).save(str(out/"24-legendary-persistent-widget.png"))
            legend.close()
            yield 300
            assert set(shell.popouts)==previous_tools
            # Restore the calculator as the most recently opened widget for
            # the existing size-preset and toolbar-width regression below.
            shell.open_popout("calculator","standard","#/")
            _settings_set(ctx,{"window.workspace.toolbar":previous_toolbar,"window.legendaries.toolbar_action":previous_action})
            yield 300
            assert w.width()==independent.width()
            result["checks"].append("actual toolbar preview opens, dismisses and opens a persistent widget only on request")
            before_size=independent.size()
            assert independent.minimumWidth()<=before_size.width()<independent.maximumWidth()
            independent.resize(before_size.width()+42,before_size.height()+32)
            yield 600
            assert independent.width()==before_size.width()+42 and independent.height()==before_size.height()+32
            assert w.width()==independent.width()
            assert ctx.settings.get("window.calculator.panel_dimensions")["w"]==independent.width()
            _settings_set(ctx,{"window.calculator.panel_size":"large"})
            yield 400
            assert independent.width()>before_size.width()
            assert w.width()==independent.width()
            assert ctx.settings.get("window.calculator.panel_dimensions")=={}
            _settings_set(ctx,{"window.calculator.panel_size":"inherit"})
            yield 400
            assert independent.size()==before_size
            # Reproduce the reported Storyline bug using real desktop pointer
            # events on both runner platforms, not direct resize() calls.
            from PySide6.QtGui import QCursor
            assert "storyline" not in shell.popouts
            _settings_set(ctx,{"window.workspace.follow_panel_width":False})
            yield 400
            story=shell.open_popout("storyline","standard","#/")
            yield from ready(story.view,"document.querySelector('.popout-body[data-render-status=ready]')")
            area=story.screen().availableGeometry()
            story.move(area.center()-story.rect().center())
            story.raise_()
            story.activateWindow()
            yield 400
            launcher=w.geometry()
            other_geometry={key:p.geometry() for key,p in shell.popouts.items() if p is not story}

            def pointer_move(pos):
                if QApplication.platformName()=="xcb":
                    subprocess.run(["xdotool","mousemove",str(pos.x()),str(pos.y())],check=True,timeout=5)
                elif QApplication.platformName()=="windows":
                    QCursor.setPos(pos)
                else:
                    raise RuntimeError("native pointer resize requires Windows or X11")

            def pointer_button(down):
                if QApplication.platformName()=="xcb":
                    subprocess.run(["xdotool","mousedown" if down else "mouseup","1"],check=True,timeout=5)
                else:
                    import ctypes
                    ctypes.windll.user32.mouse_event(0x0002 if down else 0x0004,0,0,0,0)

            def drag(start,dx,dy):
                pointer_move(start)
                yield 120
                pointer_button(True)
                try:
                    yield 120
                    pointer_move(start+QPoint(dx,dy))
                    yield 220
                finally:
                    pointer_button(False)
                yield 650

            for name,dx,dy in (("bottom",0,28),("right",28,0),("top",0,-18),("left",-18,0),
                               ("top-left",-18,-18),("top-right",18,-18),
                               ("bottom-left",-18,18),("bottom-right",18,18)):
                grip=story.resize_surfaces[name]
                assert grip.isVisible(),name
                old=story.geometry()
                yield from drag(grip.mapToGlobal(grip.rect().center()),dx,dy)
                new=story.geometry()
                assert abs(new.width()-old.width()-abs(dx))<=2,(name,old,new)
                assert abs(new.height()-old.height()-abs(dy))<=2,(name,old,new)
                assert abs((new.right()-old.right()) if dx<0 else (new.left()-old.left()))<=2,(name,old,new)
                assert abs((new.bottom()-old.bottom()) if dy<0 else (new.top()-old.top()))<=2,(name,old,new)
            assert w.geometry()==launcher
            assert all(shell.popouts[key].geometry()==geo for key,geo in other_geometry.items())
            remembered=story.size()
            assert ctx.settings.get("window.storyline.panel_dimensions") == {
                "preset":"medium","w":remembered.width(),"h":remembered.height()}
            if video:
                story.screen().grabWindow(0).save(str(out/"21a-storyline-manual-resize.png"))
            _settings_set(ctx,{"window.workspace.locked":True})
            yield 400
            assert story.minimumSize()==remembered==story.maximumSize()
            assert not any(grip.isVisible() for grip in story.resize_surfaces.values())
            assert (yield from js(w.toolbar,"document.querySelector('.ws-settings-button').dataset.locked"))=="true"
            yield from drag(story.mapToGlobal(QPoint(story.width()-4,story.height()-4)),26,26)
            assert story.size()==remembered
            _settings_set(ctx,{"window.workspace.locked":False})
            yield 400
            assert (yield from js(w.toolbar,"document.querySelector('.ws-settings-button').dataset.locked"))=="false"
            story.close()
            yield 400
            story=shell.open_popout("storyline","standard","#/")
            yield from ready(story.view,"document.querySelector('.popout-body[data-render-status=ready]')")
            assert story.size()==remembered
            _settings_set(ctx,{"window.storyline.panel_size":"inherit"})
            yield 400
            assert ctx.settings.get("window.storyline.panel_dimensions")=={}
            assert story.size()!=remembered
            story.close()
            yield 300
            shell.open_popout("calculator","standard","#/")
            _settings_set(ctx,{"window.workspace.follow_panel_width":True})
            yield 400
            assert independent.size()==before_size and w.width()==independent.width()
            result["checks"].append("actual desktop pointer resizes Storyline on all edges and corners; independent geometry, lock, reopen and preset reset")
            assert w.height()<=36,(w.width(),w.height())
            if video:
                yield 1800
                w.screen().grabWindow(0).save(str(out/"21-separate-tools.png"))
            w.collapse()
            assert all(not p.isVisible() for p in shell.popouts.values())
            w.expand()
            assert all(p.isVisible() for p in shell.popouts.values())
            w.save_layout()
            if shell.caps["position"]:
                assert all("floating" in r for r in ctx.settings.get("window.workspace.layout")["tools"])
            # Switch using the real settings UI; retain already placed panels and active page.
            shell.navigate_main("#/settings/windows")
            yield from ready(shell.main.view,"document.querySelector('[data-toolbar-orientation] [role=radio]')")
            before={t:p.geometry() for t,p in shell.popouts.items()}
            active_page=w.pages["active"]
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-orientation] [role=radio]')[1].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar').getAttribute('aria-orientation')==='vertical'")
            yield 500
            assert ctx.settings.get("window.workspace.orientation")=="vertical"
            assert w.height()>w.width() and w.pages["active"]==active_page
            assert 34<=w.width()<=52,("slim icon rail",w.width())
            assert all(p.geometry()==before[t] for t,p in shell.popouts.items())
            yield from ready(w.toolbar,"document.querySelector('.ws-clock').getBoundingClientRect().height>25 && document.querySelector('.ws-counts').getBoundingClientRect().width>0")
            yield from ready(w.toolbar,"document.querySelector('.ws-timer-activity').hidden===false")
            yield from ready(w.toolbar,"document.querySelectorAll('.ws-rail-report[data-kind=alpha]').length===1 && document.querySelectorAll('.ws-rail-report[data-kind=swarm]').length===2")
            assert (yield from js(w.toolbar,"!document.querySelector('.ws-callout').hidden && [...document.querySelectorAll('.ws-rail-report')].every(e=>e.querySelector('.ws-rail-sprite img,.ws-rail-sprite svg') && !e.textContent.trim() && e.getAttribute('aria-label') && e.style.getPropertyValue('--remaining'))"))
            if shell.caps["position"]:
                geometry=w.geometry()
                yield from js(w.toolbar,"document.querySelector('.ws-rail-report').dispatchEvent(new PointerEvent('pointerenter'));true")
                yield 450
                assert w.hover_label.isVisible() and w.geometry()==geometry
                assert not w.hover_label.frameGeometry().intersects(w.frameGeometry())
                # Check the rendered backing, not just visibility or text.
                backing=w.hover_label.grab().toImage()
                pixel=backing.pixelColor(5,backing.height()//2)
                assert pixel.alpha()>=225, ("hover backing transparent",pixel.getRgb())
                w.screen().grabWindow(0).save(str(out/"26a-live-hover-backing.png"))
                yield from js(w.toolbar,"document.querySelector('.ws-rail-report').dispatchEvent(new PointerEvent('pointerleave'));true")
                yield 200
                assert not w.hover_label.isVisible()
            ids=yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-rail-report')].map(e=>e.dataset.reportId))")
            yield 5200
            assert ids==(yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-rail-report')].map(e=>e.dataset.reportId))"))
            if shell.caps["position"]:
                area=w.screen().availableGeometry()
                w.move(area.left()+10,area.top()+10)
                w.reanchor_widget(independent)
                assert independent.x()>=w.x()+w.width()
                w.move(area.right()-w.width()-10,area.top()+10)
                w.reanchor_widget(independent)
                assert independent.x()+independent.width()<=w.x()
            for selector in (".ws-live",".ws-clock",".ws-timer-activity",".ws-counts",".ws-bar > .ws-btn:last-child"):
                expr="(()=>{const e=document.querySelector("+json.dumps(selector)+");const r=e.getBoundingClientRect();return r.width>0&&r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1;})()"
                assert (yield from js(w.toolbar,expr)),("vertical rail clipped",selector)
            w.update_drag_region()
            yield 150
            assert not w._drag_rect.isEmpty() and w._drag_rect.width()<=52
            yield from capture("26-vertical-toolbar")
            # Exercise the actual native geometry rather than just saved settings.
            original_geometry=w.geometry()
            original_top=yield from js(w.toolbar,"document.querySelector('.ws-live').getBoundingClientRect().top")
            menu_number("Vertical toolbar width",64)
            menu_number("Vertical toolbar height",620)
            menu_number("Live divider position (0 = automatic)",70)
            menu_number("Vertical toolbar width",90,accept=False)
            assert ctx.settings.get("window.workspace.rail_width")==64
            yield 600
            assert w.width()>original_geometry.width() and w.width()==w.vertical_dimensions()[0]
            assert w.height()>original_geometry.height()
            yield from ready(shell.main.view,"document.querySelector('[data-setting-key=\\\"window.workspace.rail_width\\\"]').value==='64'")
            assert (yield from js(w.toolbar,"document.querySelector('.ws-live').getBoundingClientRect().top"))>original_top
            yield from capture("26d-vertical-manual-size")
            _settings_set(ctx,{"window.workspace.live_filter":"alpha"})
            yield from ready(w.toolbar,"document.querySelectorAll('.ws-rail-report').length===1 && document.querySelector('.ws-rail-report[data-kind=alpha]')")
            _settings_set(ctx,{"window.workspace.live_filter":"all","window.workspace.rail_width":48,"window.workspace.launcher_height":430,"window.workspace.live_divider":0,"window.workspace.live_glance":True})
            yield 450
            yield from js(w.toolbar,"document.activeElement?.blur();document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerleave'));true")
            yield from ready(w.toolbar,"document.querySelector('.ws-glance') && [...document.querySelectorAll('.ws-tools [data-tool]')].every(b=>!b.getClientRects().length)")
            glance_geometry=w.geometry()
            assert (yield from js(w.toolbar,"document.querySelector('.ws-tools > :last-child').getClientRects().length>0"))
            yield from capture("26e-vertical-glance")
            yield from js(w.toolbar,"document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerenter'));true")
            yield from ready(w.toolbar,"!document.querySelector('.ws-glance') && [...document.querySelectorAll('.ws-tools [data-tool]')].some(b=>b.getClientRects().length)")
            assert w.geometry()==glance_geometry
            _settings_set(ctx,{"window.workspace.live_glance":False})
            yield 300
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[1].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-vertical.ws-labels') && !document.querySelector('.ws-rail-reports').hidden && !document.querySelector('.ws-callout').hidden")
            yield 400
            assert 130<=w.width()<=180 and all(p.geometry()==before[t] for t,p in shell.popouts.items() if t!=independent.tool)
            assert (yield from js(w.toolbar,"[...document.querySelectorAll('.ws-tool-label')].some(e=>e.getBoundingClientRect().width>0)"))
            yield from capture("26b-vertical-labels")
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[2].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-vertical.ws-hover-labels')")
            yield 400
            assert 34<=w.width()<=52
            if shell.caps["position"]:
                before_hover=w.geometry()
                before_panes={t:p.geometry() for t,p in shell.popouts.items()}
                yield from ready(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].some(b=>b.getClientRects().length)")
                yield from js(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].find(b=>b.getClientRects().length).dispatchEvent(new PointerEvent('pointerenter'));true")
                yield from ready(w.toolbar,"document.querySelector('.ws-reveal-outside')")
                yield 650
                assert w.hover_label.isVisible() and w.hover_label.text(),(w.hover_label.text(),w.hover_label.geometry(),(yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-tools [data-tool]')].map(b=>({id:b.dataset.tool,visible:!!b.getClientRects().length,classes:b.className})))")))
                assert not w.hover_label.frameGeometry().intersects(w.frameGeometry())
                assert w.geometry()==before_hover and all(p.geometry()==before_panes[t] for t,p in shell.popouts.items())
                if video:w.screen().grabWindow(0).save(str(out/"26c-vertical-hover.png"))
                yield from js(w.toolbar,"document.querySelector('.ws-reveal-outside').dispatchEvent(new PointerEvent('pointerleave'));true")
                yield 250
                assert not w.hover_label.isVisible()
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[0].click();true")
            yield from ready(w.toolbar,"!document.querySelector('.ws-bar.ws-labels')")
            yield 400
            assert 34<=w.width()<=52
            if video:w.screen().grabWindow(0).save(str(out/"26-vertical-toolbar-desktop.png"))
            # Open a real transient preview, not a second toolbar or a fixed widget.
            previous=set(shell.popouts)
            w.show_preview("legendaries")
            deadline=time.monotonic()+5
            while app.activePopupWidget() is None:
                if time.monotonic()>deadline:raise RuntimeError("vertical preview missing")
                yield 50
            popup=app.activePopupWidget()
            if shell.caps["position"]:assert not popup.frameGeometry().intersects(w.frameGeometry())
            if video:
                yield 1800
                w.screen().grabWindow(0).save(str(out/"27-vertical-preview.png"))
            popup.close()
            yield 200
            assert set(shell.popouts)==previous
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-orientation] [role=radio]')[0].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar').getAttribute('aria-orientation')==='horizontal'")
            yield 400
            assert w.height()<=36 and w.width()==independent.width()
            assert ctx.settings.get("window.workspace.orientation")=="horizontal"
            menu_number("Horizontal toolbar width",660)
            assert ctx.settings.get("window.workspace.follow_panel_width") is False
            _settings_set(ctx,{"window.workspace.live_glance":True})
            yield 500
            assert w.width()==660
            yield from js(w.toolbar,"document.activeElement?.blur();document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerleave'));true")
            yield from ready(w.toolbar,"document.querySelector('.ws-glance') && document.querySelectorAll('.ws-rail-report').length===3")
            glance_geometry=w.geometry()
            live_before=yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-rail-report')].map(e=>[e.dataset.reportId,Math.round(e.getBoundingClientRect().right)]))")
            yield from capture("27b-horizontal-glance")
            yield from js(w.toolbar,"document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerenter'));true")
            yield from ready(w.toolbar,"!document.querySelector('.ws-glance') && document.querySelectorAll('.ws-rail-report').length===3")
            assert w.geometry()==glance_geometry
            live_after=yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-rail-report')].map(e=>[e.dataset.reportId,Math.round(e.getBoundingClientRect().right)]))")
            assert live_before==live_after,("report targets moved during hover",live_before,live_after)
            # At the regular narrow size, the single report target must also
            # stay in place when information-first mode reveals the shortcuts.
            menu_number("Horizontal toolbar width",430)
            _settings_set(ctx,{"appearance.reduced_motion":True})
            yield 500
            assert w.width()==430
            yield from js(w.toolbar,"document.activeElement?.blur();document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerleave'));true")
            yield from ready(w.toolbar,"document.querySelector('.ws-glance') && !document.querySelector('.ws-callout').hidden")
            callout_bounds="JSON.stringify([...document.querySelectorAll('.ws-callout,.ws-counts,.ws-clock')].map(e=>{const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.right)]}))"
            narrow_before=yield from js(w.toolbar,callout_bounds)
            # Exercise each localized clock phase in the real Qt view without
            # changing the live-report fixture or waiting for the game clock.
            stable_clock = yield from js(w.toolbar,"""(()=>{
                const node=document.querySelector('.ws-next'),saved=node.textContent;
                const bounds=()=>JSON.stringify([...document.querySelectorAll('.ws-callout,.ws-counts,.ws-clock')].map(e=>{
                  const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.right)];
                }));
                const before=bounds(),samples=[...document.querySelectorAll('.ws-next-size')];
                try {return samples.length===3&&samples.every(s=>{
                  node.textContent=s.textContent.replace('88:88:88','00:59:59');
                  return bounds()===before;
                });} finally {node.textContent=saved;}
            })()""")
            assert stable_clock, "live report targets moved when clock phase text changed"
            yield from capture("27c-horizontal-narrow-glance")
            yield from js(w.toolbar,"document.querySelector('.ws-bar').dispatchEvent(new PointerEvent('pointerenter'));true")
            yield from ready(w.toolbar,"!document.querySelector('.ws-glance')")
            narrow_after=yield from js(w.toolbar,callout_bounds)
            assert narrow_before==narrow_after,("narrow report target moved during hover",narrow_before,narrow_after)
            yield from capture("27d-horizontal-narrow-reveal")
            _settings_set(ctx,{"appearance.reduced_motion":False})
            result["checks"].append("native context-menu width/height/divider, cancel, live settings synchronization, stable adaptive report targets at wide and normal sizes")
            _settings_set(ctx,{"window.workspace.live_glance":False,"window.workspace.follow_panel_width":True,"window.workspace.launcher_width":430})
            yield 400
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[1].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-labels:not(.ws-vertical)')")
            yield 400
            assert w.height()<=36 and w.width()>=800
            yield from capture("28-horizontal-labels")
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[2].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar.ws-hover-labels:not(.ws-vertical)')")
            yield 400
            before_hover=w.geometry()
            yield from js(w.toolbar,"document.querySelector('.ws-tools [data-tool]:not([style*=\"none\"])').dispatchEvent(new PointerEvent('pointerenter'));true")
            yield 450
            assert w.geometry()==before_hover
            if shell.caps["position"]:
                assert w.hover_label.isVisible() or (yield from js(w.toolbar,"Boolean(document.querySelector('.ws-reveal-inline'))"))
                if video:w.screen().grabWindow(0).save(str(out/"28b-horizontal-hover.png"))
            yield from js(w.toolbar,"document.querySelector('.ws-tools [data-tool]:not([style*=\"none\"])').dispatchEvent(new PointerEvent('pointerleave'));true")
            yield 250
            assert not w.hover_label.isVisible()
            yield from js(shell.main.view,"document.querySelectorAll('[data-toolbar-labels] [role=radio]')[0].click();true")
            yield from ready(w.toolbar,"!document.querySelector('.ws-bar.ws-labels')")
            yield 400
            assert w.width()==independent.width()
            # Owner's migrated desktop profile used a 430px independent
            # launcher, not the wide follow-panel configuration above.
            _settings_set(ctx,{"window.workspace.follow_panel_width":False,"window.workspace.launcher_width":430,
                "window.workspace.full_labels_auto_fit":False,"window.workspace.launcher_height":490,"window.workspace.rail_width":48,
                "window.workspace.rail_label_width":156,"window.workspace.live_glance":False,
                "window.workspace.live_filter":"swarm"})
            for language in ("en","es","zh"):
                for orientation in ("horizontal","vertical"):
                    for mode in ("icons","full","hover"):
                        _settings_set(ctx,{"app.language":language,"window.workspace.orientation":orientation,
                            "window.workspace.toolbar_labels":mode})
                        vertical=orientation=="vertical"
                        yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation)+
                            " && document.querySelector('.ws-bar').classList.contains('ws-labels')==="+str(mode=="full").lower())
                        yield 450
                        assert ctx.settings.get("window.workspace.toolbar_labels")==mode
                        assert w.width()==(156 if mode=="full" else 48) if vertical else w.width()==430
                        geometry=w.geometry()
                        panel_geometry={t:p.geometry() for t,p in shell.popouts.items()}
                        state=json.loads((yield from js(w.toolbar,"""JSON.stringify((()=> {
                            const bar=document.querySelector('.ws-bar'), bounds=bar.getBoundingClientRect();
                            const nodes=[...bar.querySelectorAll('.ws-tools [data-tool]')].filter(e=>e.getClientRects().length);
                            const required=[...nodes,bar.querySelector('.ws-tools > :last-child'),bar.querySelector('.ws-clock'),...bar.querySelectorAll(':scope > .ws-btn:not([hidden])')];
                            return {count:nodes.length, first:nodes[0]?.dataset.tool, compact:bar.classList.contains('ws-compact-labels'),
                                label:!!nodes[0]?.querySelector('.ws-tool-label')?.getClientRects().length,
                                fit:required.every(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.left>=bounds.left-1&&r.right<=bounds.right+1&&r.top>=bounds.top-1&&r.bottom<=bounds.bottom+1}),
                                name:bar.querySelector('.ws-name').getBoundingClientRect().width};
                        })())""")))
                        assert state["count"]>0 and state["first"]=="pokedex" and state["fit"],(language,orientation,mode,state)
                        if not vertical and mode!="full":
                            assert state["count"]>=3,(language,orientation,mode,state,"430px must show several pins before overflow")
                        if mode=="full":
                            assert state["label"] or (not vertical and state["compact"]),(language,orientation,mode,state)
                        if not vertical:
                            assert state["name"]>=35,(language,orientation,mode,state)
                        if mode=="hover" or state["compact"]:
                            if shell.caps["position"]:
                                before_targets=yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-tools [data-tool],.ws-callout,.ws-counts,.ws-clock')].map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round)}))")
                                yield from js(w.toolbar,"[...document.querySelectorAll('.ws-tools [data-tool]')].find(e=>e.getClientRects().length).dispatchEvent(new PointerEvent('pointerenter'));true")
                                yield 500
                                assert w.hover_label.isVisible() and w.hover_label.text(),(language,orientation,mode)
                                assert not w.hover_label.frameGeometry().intersects(w.frameGeometry()),(language,orientation,mode)
                                after_targets=yield from js(w.toolbar,"JSON.stringify([...document.querySelectorAll('.ws-tools [data-tool],.ws-callout,.ws-counts,.ws-clock')].map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round)}))")
                                assert before_targets==after_targets,(language,orientation,mode,"hover shifted toolbar targets")
                                if video:w.screen().grabWindow(0).save(str(out/("owner-width-"+language+"-"+orientation+"-"+mode+"-hover.png")))
                                yield from js(w.toolbar,"document.querySelector('.ws-reveal-outside').dispatchEvent(new PointerEvent('pointerleave'));true")
                                yield 250
                                assert not w.hover_label.isVisible()
                                yield from js(w.toolbar,"document.querySelector('.ws-settings-button').dispatchEvent(new PointerEvent('pointerenter'));true")
                                yield 500
                                assert w.hover_label.isVisible() and w.hover_label.text()==shell.tr_ui("Settings"),(language,orientation,mode)
                                assert not w.hover_label.frameGeometry().intersects(w.frameGeometry())
                                yield from js(w.toolbar,"document.querySelector('.ws-settings-button').dispatchEvent(new PointerEvent('pointerleave'));true")
                                yield 250
                                assert not w.hover_label.isVisible()
                        assert w.geometry()==geometry and all(p.geometry()==panel_geometry[t] for t,p in shell.popouts.items())
                        yield from capture("owner-width-"+language+"-"+orientation+"-"+mode)
            _settings_set(ctx,{"app.language":"en","window.workspace.orientation":"horizontal","window.workspace.toolbar_labels":"icons",
                "window.workspace.live_filter":"all","window.workspace.follow_panel_width":True})
            yield 450
            result["checks"].append("owner 430px width and 490px rail: all three label modes, both orientations, EN/ES/ZH, stable targets and passive hover")
            result["checks"].append("icons and labels in both orientations; independent panel geometry preserved")
            result["checks"].append("actual orientation settings switch; clock/counts/timer; independent geometry and page preservation; left/right reanchor and transient preview")
            _settings_set(ctx,{"window.workspace.launcher_width":960,"window.workspace.toolbar_scale":115,"window.workspace.follow_panel_width":False,"window.workspace.toolbar_labels":"full"})
            yield 500
            assert w.width()==960 and w.height()>=40,(w.width(),w.height())
            yield from ready(w.toolbar,"[...document.querySelectorAll('.ws-tool-label')].some(e=>e.getBoundingClientRect().width>0)")
            yield from capture("owner-960-full-labels")
            # Reproduce owner review: 620px saved icon width, recommended sizing off.
            _settings_set(ctx,{"window.workspace.launcher_width":620,"window.workspace.follow_panel_width":False,
                "window.workspace.full_labels_auto_fit":True,"window.workspace.toolbar_labels":"full",
                "window.workspace.horizontal_shortcut_target":6})
            yield from ready(w.toolbar,"[...document.querySelectorAll(\'.ws-tools [data-tool]\')].filter(e=>e.getClientRects().length).length===6 && document.querySelector(\'.ws-all-tools .ws-tool-label\').getBoundingClientRect().width>0")
            assert w.width()>620 and ctx.settings.get("window.workspace.launcher_width")==620
            yield from capture("owner-620-expanded-full-labels")
            _settings_set(ctx,{"window.workspace.horizontal_shortcut_target":0})
            yield from ready(w.toolbar,"[...document.querySelectorAll(\'.ws-tools [data-tool]\')].every(e=>!e.getClientRects().length) && document.querySelector(\'.ws-all-tools\').getBoundingClientRect().width>0")
            yield from capture("owner-zero-pins-all-tools")
            _settings_set(ctx,{"window.workspace.horizontal_shortcut_target":6,"window.workspace.toolbar_labels":"icons"})
            yield 500
            assert w.width()==620
            result["checks"].append("saved 620px width restored after expanded full labels, zero pins and persistent All Tools")
            _settings_set(ctx,{"window.workspace.launcher_width":640,"window.workspace.toolbar_scale":100,"window.workspace.toolbar_labels":"icons"})
            # Explicitly disable the sources: truthful idle label, no reports or counts.
            _settings_set(ctx,{"window.workspace.live_show_reports":False,"window.workspace.live_show_events":False,"window.workspace.live_show_market":False})
            yield from ready(w.toolbar,"document.querySelector('.ws-counts').hidden && document.querySelector('.ws-ring').hidden && !document.querySelector('.ws-callout').hidden")
            assert (yield from js(w.toolbar,"document.querySelector('.ws-callout').getAttribute('aria-label').includes('Choose sources')"))
            yield from capture("owner-configurable-live-idle")
            _settings_set(ctx,{"window.workspace.live_show_reports":True})
            yield from ready(w.toolbar,"!document.querySelector('.ws-counts').hidden")
            yield from ready(w.toolbar,"document.querySelectorAll('.ws-rail-report').length===3")
            yield from js(w.toolbar,"document.querySelector('.ws-callout').click();true")
            deadline=time.monotonic()+10
            while 'reports' not in shell.popouts:
                if time.monotonic()>deadline:raise RuntimeError('live overview missing')
                yield 100
            overview=shell.popouts['reports']
            yield from ready(overview.view,"document.querySelector('.ws-live-overview .cur-card') && document.querySelector('.ws-live-overview .eventhub-compact') && document.querySelector('.ws-live-overview .ws-roamer-widget, .ws-live-overview .legend-card')")
            if video:w.screen().grabWindow(0).save(str(out/'owner-live-overview.png'))
            overview.close()
            _settings_set(ctx,{"window.workspace.orientation":"vertical","window.workspace.vertical_auto_fit":True,"window.workspace.launcher_height":620,"window.workspace.live_divider":0})
            yield 800
            yield from ready(w.toolbar,"Number(document.querySelector('.ws-bar').dataset.compactHeight)>0")
            assert w.height()<620 and w.height()<=ctx.settings.get("window.workspace.launcher_width"),(w.height(),'automatic rail has unused height')
            yield from capture('owner-auto-fit-rail')
            _settings_set(ctx,{"window.workspace.orientation":"horizontal","window.workspace.vertical_auto_fit":False})
            yield 400
            result["checks"].append("live source toggle and truthful idle fallback")
            independent.close()
            yield 200
            assert "calculator" not in shell.popouts and "timers" in shell.popouts
            _settings_set(ctx,{"window.workspace.separate_tools":False})
            yield 600
            assert not w.separate and all(not p.isFloating() for p in shell.popouts.values())
            yield from ready(shell.popouts["timers"].view,"document.querySelector('.tm-card[data-state=running]')")
            result["checks"].append("switch separate floating and connected presentation; keep timer and routes")
            w.close()
            ctx.live.create_test("swarm")
            deadline=time.monotonic()+10
            while not shell.toasts:
                if time.monotonic()>deadline:raise RuntimeError("hidden workspace fallback missing")
                yield 100
            shell.toasts[-1].close()
            result["checks"].extend(["reduced motion bypasses animation","integrated Alpha and Swarm activities","temporary expansion and return","preserved timer and main navigation","open report in workspace","hidden workspace standalone fallback"])
            result["status"]="passed"
        steps=workload()
        def advance():
            try: delay=next(steps)
            except StopIteration:pass
            except Exception as exc:
                result["status"]="failed"
                result["error"]=repr(exc)
                result["traceback"]=traceback.format_exc()
                print(result["traceback"],flush=True)
                try:
                    w.screen().grabWindow(w.winId()).save(str(out/"failure-workspace.png"))
                except Exception as capture_error:
                    print("Failure screenshot unavailable:",repr(capture_error),flush=True)
            else:
                QTimer.singleShot(delay,advance);return
            try:
                if os.environ.get("PMC_STAGE4_SCREENSHOTS")=="1":
                    from stage4_extended_check import image_quality
                    result["screenshot_quality"]=image_quality(out)
                    result["source_commit"]=os.environ.get("GITHUB_SHA","local")
                    result["qt_platform"]=app.platformName()
                    if result["screenshot_quality"]["invalid"]:result["status"]="failed"
                # A completed workload is not yet a successful shutdown.
                result["checks_status"]=result["status"]
                if result["status"]=="passed":
                    result["status"]="incomplete"
                checkpoint("requesting shell quit")
                shell.quit()
                checkpoint("shell quit returned")
            except Exception:
                result["status"]="failed"
                result["finalization_error"]=traceback.format_exc()
                print(result["finalization_error"],file=sys.stderr,flush=True)
                app.exit(1)
        QTimer.singleShot(0,advance)
        qt_exit=app.exec()
        result["qt_exit"]=qt_exit
        checkpoint(f"Qt loop returned {qt_exit}, stopping HTTP server")
        try:
            result["server_drained"]=server.stop()
        finally:
            try:
                checkpoint("shutting down application context")
            finally:
                ctx.shutdown()
        checkpoint("removing temporary profile")
    passed=(result.get("checks_status")=="passed" and "finalization_error" not in result
            and qt_exit==0 and result["server_drained"])
    result["status"]="passed" if passed else "failed"
    checkpoint("temporary profile closed")
    if qt_exit:raise SystemExit(qt_exit)
    if not passed:raise SystemExit(1)

if __name__=="__main__":
    import atexit
    atexit.register(print,"Workspace QA: Python atexit reached",flush=True)
    main()
    print("Workspace QA: main returned",flush=True)
