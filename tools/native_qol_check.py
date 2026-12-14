"""Focused final QoL qualification in real Qt, with isolated synthetic profiles.

Capture original composited desktops; no external market requests, game,
real profile or credentials. All prices are synthetic test values.
"""
import json,sys,tempfile,time,traceback,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QTimer,Qt
from PySide6.QtWidgets import QApplication
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,_settings_set
from companion.services.market import MarketError
from stage4_extended_check import image_quality

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    mode=sys.argv[2]
    if mode not in ('items', 'tools'):
        raise SystemExit('Specify items or tools')
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    report={"status":"incomplete","fixture":"synthetic market observations; no production requests","platform":app.platformName(),
            "commit":os.environ.get("GITHUB_SHA","local"),"mode":mode,"checks":[]}
    with tempfile.TemporaryDirectory(prefix="qol-native-") as tmp:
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
        # Keep test windows on the real runner desktop, including small Windows modes.
        def place(win,x,y):
            win.move(area.left()+max(0,min(x,area.width()-win.width())),
                     area.top()+max(0,min(y,area.height()-win.height())))
        def js(v,expr):
            result=[];v.page().runJavaScript(expr,result.append)
            end=time.monotonic()+15
            while not result:
                if time.monotonic()>end:raise RuntimeError("JS timeout: "+expr)
                yield 25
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
            # Capture the actual composited desktop, not a WebEngine-only image.
            yield 1800 if app.platformName()=="windows" else 600
            assert win.screen().grabWindow(0).save(str(out/(name+".png"))),name
            report["checks"].append(name)
        def navigate(route,selector):
            shell.navigate_main(route)
            yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(route)+" && document.querySelector("+json.dumps(selector)+")")
        def click(v,selector):
            target="document.querySelector("+json.dumps(selector)+")"
            yield from ready(v,target+" && !"+target+".disabled")
            yield from js(v,target+".scrollIntoView({block:'center'});"+target+".click();true")
        def run_items():
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            yield from navigate("#/tools/items",".item-tile")
            yield from capture(shell.main,'01-initial')
            def inputval(v,sel,val,event='input'):
                yield from js(v,"(()=>{let e=document.querySelector("+json.dumps(sel)+");e.value="+json.dumps(val)+";e.dispatchEvent(new Event('"+event+"',{bubbles:true}));return true;})()")
            yield from inputval(view,'#item-search','zz-no-match')
            yield from ready(view,"document.querySelector('.item-grid .empty')")
            yield from js(view,"(()=>{let e=document.querySelector('.dex-toolbar select');e.selectedIndex=1;e.dispatchEvent(new Event('change',{bubbles:true}));document.querySelectorAll('.dex-toolbar .chip').forEach(e=>e.click());return true;})()")
            yield from inputval(view,'.dex-toolbar select:last-of-type','qty','change')
            yield 900
            report['before_reset']=ctx.settings.get('items.filters')
            yield from capture(shell.main,'02-empty')
            yield from click(view,'.item-grid .empty button')
            yield from ready(view,"document.querySelector('.item-tile')")
            deadline=time.monotonic()+15
            defaults=dict(q='',cat='all',sort='name',fav=False,evo=False,held=False,placeholders=False)
            while ctx.settings.get('items.filters')!=defaults:
                if time.monotonic()>deadline:raise RuntimeError('Filter reset did not persist')
                yield 100
            report['after_reset']=ctx.settings.get('items.filters')
            controls=json.loads((yield from js(view,"JSON.stringify([document.querySelector('#item-search').value,...Array.from(document.querySelectorAll('.dex-toolbar select'),e=>e.value),...Array.from(document.querySelectorAll('.dex-toolbar .chip'),e=>[e.classList.contains('active'),e.getAttribute('aria-pressed')])])")))
            report['visible_after_reset']=controls
            yield from capture(shell.main,'03-reset')
            assert controls==['','all','name',*[ [False,'false'] for _ in range(3)]],controls
            assert report['after_reset']==dict(q='',cat='all',sort='name',fav=False,evo=False,held=False,placeholders=False)
            yield from inputval(view,'#item-search','Leppa Berry')
            yield from ready(view,"document.querySelectorAll('.item-tile').length===1")
            yield from click(view,'.item-tile')
            yield from ready(view,"document.querySelector('#qty-1138')")
            yield from inputval(view,'#qty-1138','37','change')
            yield 500
            assert ctx.items.detail(1138,ctx.dex)['qty']==37
            yield from click(view,'.item-summary-head [aria-label=Close]')
            yield from ready(view,"document.querySelector('.it-qty')?.textContent==='×37'")
            assert not calls and not history_calls
            assert (yield from js(view,"!document.querySelector('.it-history').getClientRects().length"))
            w=shell.ensure_workspace();w.show()
            place(w,895,100)
            pane=shell.open_popout('items','standard','#/')
            yield from ready(pane.view,"document.querySelector('.item-tile')")
            yield from inputval(pane.view,'input[type=search]','Leppa Berry')
            yield from ready(pane.view,"document.querySelectorAll('.item-tile').length===1")
            place(pane,875,180)
            yield from click(view,'.it-fav')
            yield from ready(pane.view,"document.querySelector('.it-fav')?.getAttribute('aria-pressed')==='true'")
            assert ctx.items.detail(1138,ctx.dex)['fav'] and ctx.items.detail(1138,ctx.dex)['qty']==37
            assert (yield from js(view,"!document.querySelector('.item-summary-dialog') && document.querySelector('.it-fav').getAttribute('aria-pressed')==='true'"))
            yield from capture(pane,'04-shared-favourite')
            yield from click(view,'.item-tile')
            yield from ready(view,"document.querySelector('.item-summary-head .fav-btn.on')")
            yield from click(pane.view,'.it-fav')
            yield from ready(view,"document.querySelector('.item-summary-head .fav-btn')?.getAttribute('aria-pressed')==='false'")
            yield from capture(pane,'05-widget-to-summary')
            yield from click(view,'.item-summary-head .fav-btn')
            yield from ready(pane.view,"document.querySelector('.it-fav.on')")
            pane.close();w.hide()
            yield from click(view,'.item-summary-head [aria-label=Close]')
            yield from ready(view,"document.querySelector('.it-fav.on')")
            yield from click(view,'.dex-toolbar [data-filter=fav]')
            yield from click(view,'.it-fav')
            yield from ready(view,"document.querySelector('.item-grid .empty')")
            yield from capture(shell.main,'06-remove-last-favourite')
            yield from click(view,'.item-reset')
            yield from ready(view,"document.querySelectorAll('.item-tile').length>5 && document.querySelector('#item-search').value===''")
            yield from navigate('#/settings/sources','.hub-connection')
            yield from click(view,'.hub-connection input[type=checkbox]')
            yield from ready(view,"document.querySelector('.hub-connection-status')?.textContent==='Snapshot available'")
            yield from navigate('#/tools/items','#item-search')
            yield from inputval(view,'#item-search','Leppa Berry')
            yield from ready(view,"document.querySelectorAll('.item-tile').length===1 && document.querySelector('.it-history')?.getClientRects().length>0")
            assert len(calls)==1 and not history_calls
            yield from capture(shell.main,'07-explicit-history')
            yield from click(view,'.item-tile')
            yield from ready(view,"document.querySelector('.item-summary-overview-pane')?.hidden===false && !document.querySelector('.item-summary-tabs').hidden")
            assert not history_calls
            yield from capture(shell.main,'08-overview-default')
            yield from click(view,'.item-summary-head [aria-label=Close]')
            yield from ready(view,"document.querySelector('.it-history')?.getClientRects().length>0 && !document.querySelector('.item-summary-dialog')")
            yield from click(view,'.it-history')
            yield from ready(view,"document.querySelector('.item-summary-history-pane')?.hidden===false && document.querySelector('.hub-history-price-plot')?.width>100")
            yield from capture(shell.main,'09-history')
            yield from click(view,'.item-summary-head [aria-label=Close]')
            yield from ready(view,"document.querySelector('.item-tile') && !document.querySelector('.item-summary-dialog')")
            yield from click(view,'.item-tile')
            yield from ready(view,"document.querySelector('.item-summary-overview-pane')?.hidden===false && document.querySelector('.item-summary-history-pane')?.hidden")
            assert history_calls==[(5154,'min'),(5154,'quantity')] and len(calls)==1
            yield from navigate('#/settings/home','.home-order-row[data-section=timers] input')
            for key in ('timers','notes'):
                yield from click(view,f'.home-order-row[data-section={key}] input')
                yield from ready(view,f"document.querySelector('.home-order-row[data-section={key}] input')?.checked && !document.querySelector('.home-order[aria-busy=true]')")
            yield from navigate('#/home','.home-timers')
            yield from js(view,"document.querySelector('.home-timers').scrollIntoView();true")
            yield from capture(shell.main,'10-empty-actions')
            timer=ctx.timers.create('QA preparation',600,sound=False)
            for act,label,no in [('start','Pause',11),('pause','Resume',12),('resume','Pause',13)]:
                yield from click(view,'[data-home-timer] button')
                yield from ready(view,"document.querySelector('[data-home-timer] button')?.textContent==="+json.dumps(label))
                assert ctx.timers.get(timer['id'])['state']==('paused' if label=='Resume' else 'running')
                yield from capture(shell.main,str(no)+'-home-'+act)
            preset=ctx.timers.save_preset('Tea',90,repeat=True,sound=False,notify=False)
            yield from navigate('#/tools/timers','.tm-edit')
            yield from click(view,'.tm-edit')
            yield from ready(view,"document.querySelector('.tm-edit-preset input')")
            yield from inputval(view,'.tm-edit-preset input','Coffee')
            yield from inputval(view,'.tm-edit-preset input[aria-label=Minutes]','4')
            yield from capture(shell.main,'14-preset-editor')
            yield from click(view,'.modal .primary')
            yield from ready(view,"document.querySelector('.tm-upreset')?.textContent.includes('Coffee') && !document.querySelector('.modal')")
            assert ctx.timers.presets()==[dict(preset,label='Coffee',seconds=270)]
            assert ctx.timers.get(timer['id'])['state']=='running'
            yield from capture(shell.main,'15-saved-preset')
            assert history_calls==[(5154,'min'),(5154,'quantity')] and len(calls)==1
            report['status']='passed'
        def run_tools():
            from PySide6.QtTest import QTest
            from PySide6.QtCore import QPoint
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            def enter(v,sel,val,event='input'):
                yield from js(v,"(()=>{const e=document.querySelector("+json.dumps(sel)+");e.value="+json.dumps(val)+";e.dispatchEvent(new Event('"+event+"',{bubbles:true}));return true;})()")
            def clipboard(win, v, label):
                win.raise_()
                win.activateWindow()
                v.setFocus()
                yield 400
                assert (yield from js(v,"(()=>{for(const k of 'C1234+5='){[...document.querySelectorAll('.calc-key')].find(e=>e.textContent===k).click();}return document.querySelector('.calc-out').textContent;})()"))=='1 239'
                for cls, expected in [('result','1239'),('expression','1234 + 5 = 1239')]:
                    pos=json.loads((yield from js(v,"(()=>{const e=document.querySelector('.calc-copy-"+cls+"');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2]);})()")))
                    yield 400
                    pt=QPoint(*(round(z*v.zoomFactor()) for z in pos))
                    yield from js(v,"document.addEventListener('click',e=>window.hit=e.target.className,{once:true});true")
                    app.clipboard().clear()
                    if app.platformName()=='xcb':
                        import subprocess
                        g=v.mapToGlobal(pt)
                        subprocess.run(['xdotool','mousemove',str(g.x()),str(g.y()),'click','1'],check=True)
                    else:
                        target=v.focusProxy() or v
                        QTest.mouseClick(target,Qt.LeftButton,Qt.NoModifier,target.mapFromGlobal(v.mapToGlobal(pt)))
                    yield 1000
                    hit=yield from js(v,"String(window.hit||'')")
                    ok=app.clipboard().text()==expected and ('calc-copy-'+cls) in hit
                    report[label+'-'+cls]=ok
                    if not ok:
                        print('clipboard failed',label,cls,(yield from js(v,"JSON.stringify([window.hit,document.hasFocus(),document.querySelector('#toasts')?.textContent,!!navigator.clipboard])")))
                    assert ok,(label,cls)
                yield from capture(win,label)
            yield from navigate('#/tools/calculator','.calc-copy-result')
            yield from clipboard(shell.main,view,'16-main-calculator')
            w=shell.ensure_workspace();w.show();place(w,820,880)
            pane=shell.open_popout('calculator','standard','#/')
            yield from ready(pane.view,"document.querySelector('.calc-copy-result')")
            place(pane,850,210)
            yield from clipboard(pane,pane.view,'17-tool-calculator')
            pane.close()
            yield from navigate('#/tools/stats','input[list]')
            yield from enter(view,'input[list]','Pikachu','change')
            yield from enter(view,'input[type=number]','67')
            yield from ready(view,"document.querySelector('.grid-2 tbody')?.textContent.includes('67')")
            stats=(yield from js(view,"document.querySelector('.grid-2 table').innerText"))
            yield from navigate('#/tools/catch','input[list]')
            yield from enter(view,'input[list]','Pikachu','change')
            for num in (1,10,25,50,100):
                yield from click(view,f'.catch-presets button[value="{num}"]')
                assert (yield from js(view,"document.querySelector('input[type=range]').value"))==str(num)
            yield from enter(view,'input[type=range]','24')
            yield from ready(view,"document.querySelector('.grid-2 table') && !document.querySelector('.catch-presets [aria-pressed=true]')")
            yield from navigate('#/tools/ev','.seg button')
            yield from enter(view,'input[type=number]','41')
            yield from click(view,'.card input[type=checkbox]')
            planner=(yield from js(view,"document.querySelector('.page table').innerText"))
            yield from navigate('#/tools/stats','.grid-2 table')
            yield from ready(view,"document.querySelector('input[list]').value==='Pikachu'")
            assert (yield from js(view,"document.querySelector('.grid-2 table').innerText"))==stats
            yield from capture(shell.main,'18-restored-stats')
            yield from click(view,'.tool-reset')
            yield from ready(view,"document.querySelector('input[list]').value==='' && !document.querySelector('.grid-2 table')")
            yield from navigate('#/tools/catch','.grid-2 table')
            yield from ready(view,"document.querySelector('input[type=range]').value==='24' && document.querySelector('input[type=range]+span').textContent==='24%'")
            yield from capture(shell.main,'19-catch-manual')
            yield from click(view,'.catch-presets button[value="1"]')
            yield from ready(view,"document.querySelector('.catch-presets [aria-pressed=true]')?.textContent==='1%' && document.querySelector('.grid-2').textContent.includes('HP 1%')")
            yield from capture(shell.main,'20-catch-one-percent')
            yield from navigate('#/tools/ev','.page table')
            assert (yield from js(view,"document.querySelector('.page table').innerText"))==planner
            yield from capture(shell.main,'21-restored-planner')
            yield from navigate('#/tools/locations?region=kanto','.loc-card')
            pane=shell.open_popout('locations','standard','#/search?region=kanto')
            yield from ready(pane.view,"document.querySelector('.loc-card')")
            place(pane,840,205)
            for v,win,prefix in [(view,shell.main,'22-main'),(pane.view,pane,'23-workspace')]:
                count=yield from js(v,"document.querySelectorAll('.loc-card').length")
                for sub in ('main','sevii'):
                    for empty in (True,False):
                        yield from click(v,'[data-sub='+sub+']')
                        yield from ready(v,"document.querySelectorAll('.loc-card').length<"+str(count))
                        if empty:
                            yield from enter(v,'.loc-search input','zz-no-match')
                            yield from click(v,'.loc-cards .empty button')
                        else:
                            if not (yield from js(v,"!!document.querySelector('.loc-filters > button').offsetWidth")):
                                yield from click(v,'.loc-filter-toggle')
                            yield from click(v,'.loc-filters > button')
                        yield from ready(v,"document.querySelector('[data-sub=all].active') && document.querySelectorAll('.loc-card').length==="+str(count))
                yield from capture(win,prefix+'-locations')
            pane.close()
            guides=ctx.guides
            run=guides.create_run('QA Hoenn',region='hoenn')
            steps=guides.steps('hoenn','walkthrough')
            guides.set_steps(run['id'],[s['id'] for s in steps if s['chapter_index']<4],True)
            _settings_set(ctx,{'guides.active_run':run['id']})
            yield from navigate('#/guides/storyline','.step.current')
            pane=shell.open_popout('storyline','standard','#/')
            place(pane,865,160)
            yield from ready(pane.view,"document.querySelector('.step.done')")
            before=guides.state(run['id'],'hoenn')
            yield from click(view,'.story-hide-done')
            yield from click(view,'.chapter-btn.complete')
            yield from ready(view,"document.querySelector('.story-steps .empty')")
            yield from capture(shell.main,'24-complete-chapter')
            yield from click(view,'.story-controls button')
            yield from click(pane.view,'[data-story-control=eye]')
            yield from ready(pane.view,"document.querySelector('[data-story-control=eye][aria-pressed=true]') && !document.querySelector('.step.done')")
            assert before==guides.state(run['id'],'hoenn')
            yield from capture(pane,'25-hide-done')
            yield from click(pane.view,'.step.current input')
            yield from ready(view,"document.querySelector('.step.current') && !document.querySelector('.step.done') && document.querySelector('.step.current').dataset.step!=="+json.dumps(before['active_step_id']))
            active=guides.state(run['id'],'hoenn')['active_step_id']
            yield from ready(pane.view,"document.querySelector('.story-pop-scroll').dataset.objective==="+json.dumps(active))
            yield from capture(pane,'26-next-step')
            assert not calls and not history_calls
            report['status']='passed'
        steps=run_items() if mode=='items' else run_tools()
        def checkpoint():
            (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        def advance():
            try:delay=next(steps)
            except StopIteration:pass
            except Exception:
                report["status"]="failed";report["error"]=traceback.format_exc()
                print(report["error"],flush=True)
                shell.main.screen().grabWindow(0).save(str(out/"failure.png"))
            else:QTimer.singleShot(delay,advance);return
            try:
                report["market_requests"]=len(calls)
                report["history_requests"]=history_calls
                report["image_quality"]=image_quality(out)
                expected=15 if mode=='items' else 11
                if report["image_quality"]["invalid"] or len(report["checks"])!=expected or report["image_quality"]["count"]!=expected:
                    report["status"]="failed"
                report["workload_status"]=report["status"]
                report["status"]="incomplete" if report["status"]=="passed" else "failed"
                checkpoint()
                shell.quit()
            except Exception:
                report["status"]="failed";report["finalization_error"]=traceback.format_exc()
                print(report["finalization_error"],flush=True)
                checkpoint();app.exit(1)
        QTimer.singleShot(0,advance)
        qt_exit=app.exec()
        report["qt_exit"]=qt_exit
        try:
            report["server_drained"]=server.stop()
        finally:
            ctx.shutdown()
        checkpoint()
    report["status"]="passed" if report.get("workload_status")=="passed" and qt_exit==0 and report.get("server_drained") and "finalization_error" not in report else "failed"
    checkpoint()
    print(json.dumps(report),flush=True)
    if qt_exit:raise SystemExit(qt_exit)
    if report["status"]!="passed":raise SystemExit(1)

if __name__=="__main__":main()
