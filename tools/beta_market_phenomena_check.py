"""Real Qt fixture QA for the authorized market integration.

Capture real Qt windows; no provider requests, game, real profile or credentials.
All prices, reports and pictures are synthetic QA fixtures, not live observations.
"""
import json,sys,tempfile,time,traceback,os
from pathlib import Path
ROOT=Path.cwd();sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QTimer,Qt
from PySide6.QtWidgets import QApplication,QLabel
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS,_settings_set
from companion.services.market import MarketError
from stage4_extended_check import image_quality
from beta_market_phenomena_fixture import market_fixture, picture_fixture

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    app=QApplication([]);app.setQuitOnLastWindowClosed(False);app.setStyleSheet(QSS)
    report={"status":"incomplete","fixture":"synthetic v2 contract responses, simulated relay and labelled synthetic raster; no live provider data","platform":app.platformName(),
            "commit":__import__("subprocess").check_output(["git","rev-parse","HEAD"],text=True).strip(),"checks":[]}
    with tempfile.TemporaryDirectory(prefix="hub-native-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        ctx.settings.update({"app.onboarded":True,"app.language":"en","app.last_route":"#/settings/sources",
            "live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,
            "app_updates.auto_check":False,"reference.auto_update":False,"game.watch":False,
            "backup.auto_hours":0,"window.workspace.separate_tools":True})
        calls=[]
        from companion.services import market,phenomena
        from datetime import datetime,timezone,timedelta
        from companion.phenomenon_protocol import validate_report
        fixture_now = datetime.now(timezone.utc)
        def fetch(url):
            calls.append(url)
            return market_fixture(url, fixture_now)
        market._fetch_json=fetch
        ctx.settings.update({'market.hub.enabled':True,'live.phenomena.enabled':True,'live.phenomena.endpoint':'http://127.0.0.1:8767/v1/phenomena','window.workspace.live_show_events':False})
        ctx.market.configure(True)
        now=datetime.now(timezone.utc)
        service=ctx.live.phenomena
        service._source={'status':'connected','last_success_at':phenomena.timestamp(now.isoformat())}
        mid='1574893888588615792'
        r=validate_report(dict(message_id=mid,reported_at=(now-timedelta(minutes=2)).isoformat(),type='Dust',location='Victory Road',region='unova',description='Possibly found here: Excadrill',possible_pokemon=['Excadrill'],publisher='QA Dust Reporter',required_hms='Strength',notes='6F',image_url='https://i.imgur.com/Fixture.png'))
        service._store([r],phenomena.timestamp((now-timedelta(minutes=3)).isoformat()),phenomena.timestamp(now.isoformat()))
        phenomena.fetch_image=lambda url:('image/png',picture_fixture('dust'))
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
        def ready(v,expr,seconds=30):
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
            assert win.grab().save(str(out/(name+".png"))),name
            report["checks"].append(name)
        def navigate(route,selector):
            shell.navigate_main(route)
            yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(route)+" && document.querySelector("+json.dumps(selector)+")")
        def click(v,selector):
            target="document.querySelector("+json.dumps(selector)+")"
            yield from ready(v,target+" && !"+target+".disabled")
            yield from js(v,target+".scrollIntoView({block:'center'});"+target+".click();true")
        def workload():
            nonlocal mid
            yield from ready(view,"document.querySelector('#main[data-render-status=ready]')",30)
            yield from navigate("#/tools/market",".hub-dashboard-search")
            yield from ready(view,"document.querySelector('.hub-dashboard-preview .hub-history-price-plot')?.width>100")
            assert (yield from js(view,"document.querySelector('.hub-dashboard-preview .hub-history-load').hidden")) is True
            yield from capture(shell.main,'market')
            yield from click(view,'.hub-dashboard-item[data-id="4723"]')
            yield from ready(view,"document.querySelector('.hub-dashboard-preview [data-market-summary]')?.dataset.marketSummary==='4723' && document.querySelectorAll('.hub-dashboard-preview .hub-history-panel').length===4")
            yield from js(view,"document.querySelector('.hub-dashboard-preview').scrollIntoView();true")
            yield from capture(shell.main,'selection')
            yield from click(view,'[data-market-summary="4723"]')
            yield from click(view,'.item-summary-history-tab')
            yield from ready(view,"document.querySelector('.item-summary-dialog .hub-history-price-plot')?.width>100")
            yield from capture(shell.main,'item-history')
            yield from click(view,'.item-summary-dialog .detail-head button[aria-label=Close]')
            yield from ready(view,"document.querySelector('.hub-dashboard-preview [data-market-summary]')?.dataset.marketSummary==='4723'")
            pane=shell.open_popout('market','standard','')
            yield from ready(pane.view,"document.querySelector('.hub-dashboard-item')")
            yield from click(view,'.hub-preview-head button')
            yield from ready(pane.view,"document.querySelector('.hub-dashboard-item[data-id=\"4723\"]')?.textContent.includes('◇')")
            yield from js(view,"(()=>{let e=document.querySelector('.hub-workbench-filtergrid input');e.value='999999999999';e.dispatchEvent(new Event('input'));return true})()")
            yield from ready(view,"!document.querySelector('.hub-dashboard-item')&&document.querySelector('.hub-workbench-advanced').open")
            yield from ready(pane.view,"document.querySelector('.hub-dashboard-item') && document.querySelector('.hub-workbench-advanced').hidden")
            yield from capture(pane,'independent-widget')
            pane.close()
            yield from click(view,'.hub-workbench-advanced button')
            yield from click(view,'[data-view=invest]')
            yield from click(view,'.hub-dashboard-item[data-id="4723"]')
            yield from js(view,"(()=>{let q=document.querySelectorAll('.hub-holding-form input');q[0].value=3;q[1].value=10000;q[0].form.requestSubmit();return true})()")
            yield from ready(view,"document.querySelector('.hub-holding-row')")
            yield from js(view,"document.querySelector('.hub-personal').scrollIntoView();true")
            yield from capture(shell.main,'holding')
            yield from navigate('#/live/phenomena','.phenomenon-report-card')
            yield from ready(view,"document.querySelector('.phenomenon-report-card .ph-photo img')?.naturalWidth>0")
            yield from capture(shell.main,'recent-photo-automatic')
            yield from navigate('#/live/phenomena/'+mid,'.phenomenon-report-card')
            yield from ready(view,"document.querySelector('.ph-photo img')?.naturalWidth>0")
            yield from js(view,"document.querySelector('.phenomenon-report-card').scrollIntoView();true")
            yield from capture(shell.main,'report')
            yield from click(view,'.ph-photo')
            yield from ready(view,"document.querySelector('.ph-viewer[open]')")
            yield from capture(shell.main,'enlarged')
            yield from js(view,"document.querySelector('dialog').close();true")
            yield from navigate('#/tools/locations/unova:255','.ph-area:not([hidden])')
            yield from capture(shell.main,'area')

            yield from navigate('#/home','.home-phenomena')
            yield from ready(view,"document.querySelector('.home-phenomena').textContent.includes('QA Dust Reporter')")
            yield from js(view,"document.querySelector('.home-phenomena').scrollIntoView({block:'center'});true")
            yield from capture(shell.main,'home')
            yield from navigate('#/settings/notifications','[data-notify-key="notify.phenomena"]')
            yield from capture(shell.main,'preferences')
            yield from navigate('#/settings/sources','.hub-connection')
            yield from capture(shell.main,'connections')
            w=shell.ensure_workspace();w.show()
            yield from ready(w.toolbar,"document.querySelector('.ws-callout[data-tool=phenomena]')")
            yield from capture(w,'toolbar')
            yield from js(w.toolbar,"document.querySelector('.ws-callout').dispatchEvent(new Event('pointerenter'));true")
            yield 800
            assert len(w.hover_label.art)>=2,len(w.hover_label.art)
            yield from capture(w.hover_label,'hover')
            yield from js(w.toolbar,"document.querySelector('.ws-callout').dispatchEvent(new PointerEvent('pointerleave'));true")
            ctx.settings.update({'notify.phenomena':'toast','notify.live_presentation':'workspace'})
            from io import BytesIO
            fresh=datetime.now(timezone.utc)
            mid='1574893888588615794'
            grass=validate_report(dict(message_id=mid,reported_at=(fresh-timedelta(seconds=3)).isoformat(),type='Grass',location='Pinwheel Forest (Inner)',description='No Pheno exclusives here',publisher='QA Grass Reporter',required_hms='None required',notes='(Bottom Center)',image_url='https://i.imgur.com/Grass.png'))
            service._endpoint='http://127.0.0.1:8767/v1/phenomena'
            service._baseline=phenomena.timestamp((fresh-timedelta(seconds=12)).isoformat())
            original_fetch=phenomena.fetch_image
            phenomena.fetch_image=lambda url:('image/png',picture_fixture('grass')) if 'Grass' in url else original_fetch(url)
            feed=dict(version=1,source=dict(status='connected',last_success_at=fresh.isoformat()),reports=[grass,r])
            service.poll(service._endpoint,0,fetch=lambda *a,**kw:BytesIO(json.dumps(feed).encode()))
            yield 450
            assert w._alert_payload and not w.alert_art.isHidden()
            yield from capture(w,'notification')
            w.open_live_alert()
            yield 350
            pane=shell.popouts['phenomena']
            yield from ready(pane.view,"document.querySelector('.phenomenon-report-card .ph-photo img')?.naturalWidth>0")
            assert (yield from js(pane.view,"document.querySelector('.phenomenon-report-card').dataset.relay"))==mid
            yield from js(pane.view,"document.querySelector('.phenomenon-report-card').scrollIntoView();true")
            yield from capture(pane,'routed-detail')
            yield from navigate('#/live/phenomena/'+mid,'.phenomenon-report-card')
            yield from ready(view,"document.querySelector('.ph-photo img')?.naturalWidth>0")
            yield from js(view,"document.querySelector('.phenomenon-report-card').scrollIntoView();true")
            yield from capture(shell.main,'grass')
            assert service.report(mid)['location_match']['id']=='unova:155'
            yield from click(view,'.ph-photo')
            yield from click(view,'.ph-viewer button')
            yield from ready(view,"document.querySelector('.ph-viewer .zoom')")
            yield from capture(shell.main,'zoom')
            yield from js(view,"document.querySelector('dialog').close();true")
            yield from navigate('#/tools/locations/unova:155','.ph-area:not([hidden])')
            yield from click(view,'.ph-area .ph-photo')
            yield from ready(view,"document.querySelector('.ph-area .ph-photo img')?.naturalWidth>0")
            yield from capture(shell.main,'area-callout')
            pane.close()
            import runpy
            fixture=runpy.run_path(str(ROOT/'tests/test_live_provider.py'))['_msg']
            ctx.live.ingest(fixture('alpha','test-alpha',ago_s=60))
            ctx.live.ingest(fixture('swarm','test-swarm',ago_s=60))
            yield from navigate('#/settings/windows','[data-toolbar-orientation] [role=radio]')
            yield from js(view,"document.querySelectorAll('[data-toolbar-orientation] [role=radio]')[1].click();true")
            yield from ready(w.toolbar,"document.querySelector('.ws-bar').getAttribute('aria-orientation')==='vertical' && document.querySelectorAll('.ws-rail-report').length===2")
            yield 550
            yield from capture(w,'vertical')
            from PySide6.QtTest import QTest
            from PySide6.QtCore import QPoint
            for kind,species in [('alpha','Ditto'),('swarm','Wailmer')]:
                rect=yield from js(w.toolbar,"(()=>{const b=document.querySelector('.ws-rail-report[data-kind="+kind+"]').getBoundingClientRect();return JSON.stringify([b.x+b.width/2,b.y+b.height/2])})()")
                rect=json.loads(rect)
                geometry=w.geometry()
                target=w.toolbar.focusProxy() or w.toolbar
                point=QPoint(*[round(v*w.toolbar.zoomFactor()) for v in rect])
                from PySide6.QtGui import QMouseEvent
                from PySide6.QtCore import QEvent,QPointF
                app.sendEvent(target,QMouseEvent(QEvent.MouseMove,QPointF(point),QPointF(target.mapToGlobal(point)),Qt.NoButton,Qt.NoButton,Qt.NoModifier))
                yield 850
                assert w.hover_label.isVisible() and species in w.hover_label.text() and w.hover_label.art,(kind,w.hover_label.text(),rect)
                assert w.geometry()==geometry and not w.frameGeometry().intersects(w.hover_label.frameGeometry())
                yield from capture(w.hover_label,kind+'-hover')
            assert len(calls)==2,calls
            assert calls[0].endswith('/items') and '/history?' in calls[1],calls
            report['status']='passed'
        steps=workload()
        def advance():
            try:delay=next(steps)
            except StopIteration:pass
            except Exception:
                report["status"]="failed";report["error"]=traceback.format_exc()
                print(report["error"],flush=True)
                shell.main.grab().save(str(out/"failure.png"))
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
