"""Native Qt acceptance for independent Home order and Event Hub reward search.
Uses disposable local profile and synthetic reward fixture; no real user data."""
from __future__ import annotations
from copy import deepcopy
import json
import runpy
import sys
import tempfile
import time
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from companion import APP_NAME,__version__
from companion.app import AppContext
from companion.server import CompanionServer
from companion.shell.qt_shell import QtShell,QSS
from companion.services import shinyboard as sb


def main():
    provider=runpy.run_path(str(ROOT/"tests/test_shinyboard.py"))["provider"]
    out=Path(sys.argv[1]).resolve()
    out.mkdir(parents=True,exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app=QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(QSS)
    app.setQuitOnLastWindowClosed(False)
    report={"fixture":"Synthetic event reward and ShinyBoard, isolated profile","qt_platform":app.platformName(),"status":"incomplete","checks":[]}
    with tempfile.TemporaryDirectory(prefix="gameplay-qa-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        initial=["live","events","roamers","quick","notes"]
        ctx.settings.update({"app.onboarded":False,"app.last_route":"#/home","app.language":"en",
            "appearance.sidebar":"full","home.sections":initial,"home.sections_schema":2,
            "live.ntfy.enabled":False,"live.phenomena.enabled":False,"updates.auto_check":False,
            "reference.auto_update":False,"app_updates.auto_check":False,"backup.auto_hours":0,"game.watch":False})
        event=deepcopy(next(e for e in ctx.news.snapshot["events"] if e["id"]=="forum-event-202099"))
        event.update({"id":"qa-search-event","confirmed_status":"concluded","title":"Synthetic search event",
            "prizes":[{"placement":"2nd","condition":"Choose one reward","rewards":[
                {"kind":"rp","amount":1500},{"kind":"item","name":"Ultra Ball","quantity":3},
                {"kind":"other","text":"Mystery reward source wording","detail":"Conditional bonus"}]}]})
        ctx.news.snapshot["events"]=[event]
        server=CompanionServer(ctx,0).start()
        shell=QtShell(ctx,server,app)
        shell.main.resize(1440,940)
        shell.main.show()
        view=shell.main.view

        def js(expr):
            answers=[]
            view.page().runJavaScript(expr,answers.append)
            deadline=time.monotonic()+5
            while not answers:
                if time.monotonic()>deadline: raise RuntimeError("Qt JS probe timed out")
                yield 25
            return answers[0]

        def ready(expr):
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                if (yield from js("Boolean("+expr+")")) is True:return
                yield 150
            raise RuntimeError("Content not ready: "+expr)

        def capture(name, desktop=False):
            yield 400
            pix=shell.main.screen().grabWindow(0 if desktop else int(shell.main.winId()))
            if pix.isNull() or not pix.save(str(out/(name+".png"))):
                raise RuntimeError("Native capture failed: "+name)
            report["checks"].append(name)
            print("Native capture:",name,flush=True)

        def route(path,selector):
            yield from js("location.hash="+json.dumps(path)+";true")
            yield from ready("location.hash==="+json.dumps(path)+" && document.querySelector("+json.dumps(selector)+")")

        def order(keys):
            expected=json.dumps(keys)
            yield from ready("JSON.stringify([...document.querySelectorAll('.home-v3 > [data-section]')].map(e=>e.dataset.section))==="+json.dumps(expected.replace(", ",",")))
            assert (yield from js("(()=>{const a=[...document.querySelectorAll('.home-v3 > [data-section]')],b=[...a].sort((u,v)=>{const x=u.getBoundingClientRect(),y=v.getBoundingClientRect();return Math.abs(x.top-y.top)>2?x.top-y.top:x.left-y.left;});return a.every((e,i)=>e===b[i])&&document.querySelector('.home-page').scrollWidth<=document.querySelector('.home-page').clientWidth+1;})()"))

        def workload():
            yield from ready("document.querySelector(\'[data-welcome-board=local]\')")
            yield from capture("00a-first-run-local")
            yield from js("document.querySelector(\'[data-welcome-workspace]\').click();true")
            deadline=time.monotonic()+15
            while shell.workspace is None or not shell.workspace.isVisible():
                if time.monotonic()>deadline: raise RuntimeError("Welcome workspace did not open")
                yield 100
            yield 400
            yield from capture("00b-first-run-workspace", desktop=True)
            shell.workspace.hide()
            yield from js("document.querySelector(\'.get-started [data-welcome-board]\').closest(\'.gs-step\').querySelector(\'button\').click();true")
            yield from ready("document.querySelector(\'.profile-connection\')")
            original=sb.request_json
            try:
                sb.request_json=provider
                ctx.shinyboard.connect("test-key-not-real")
            finally:
                sb.request_json=original
            yield from route("#/home","[data-welcome-board=connected]")
            yield from capture("00c-first-run-connected")
            yield from js("document.querySelector(\'.get-started .card-head button\').click();true")
            yield from ready("!document.querySelector(\'.get-started\') && document.querySelector(\'.home-v3\')")
            assert ctx.settings.get("app.onboarded") is True
            assert ctx.settings.get("live.ntfy.enabled") is False
            ctx.shinyboard.disconnect()
            yield from order(initial)
            yield from capture("01-independent-home-wide")
            shell.main.resize(820,840)
            yield 700
            yield from order(initial)
            yield from capture("02-independent-home-narrow")
            shell.main.resize(1440,940)
            yield from route("#/settings/home",".home-order")
            yield from js("document.querySelector('.home-order-row[data-section=quick] button').click();true")
            reordered=["live","events","quick","roamers","notes"]
            yield from ready("[...document.querySelectorAll('.home-order-row:not(.off)')].map(e=>e.dataset.section).join(',')==='live,events,quick,roamers,notes'")
            assert ctx.settings.get("home.sections")==reordered
            yield from capture("03-settings-reordered")
            yield from route("#/home",".home-v3")
            yield from order(reordered)
            yield from capture("04-reordered-home")
            yield from route("#/settings/home",".home-order")
            yield from js("document.querySelector('.home-order-row[data-section=events] input').click();true")
            yield from ready("document.querySelector('.home-order-row[data-section=events]').classList.contains('off')")
            yield from route("#/home",".home-v3")
            yield from order(["live","quick","roamers","notes"])
            yield from capture("05-events-hidden-quick-retained")
            yield from route("#/events",".eventhub-filters input")
            yield from js("document.querySelector('[data-event-filter=archive]').click();true")
            for term in ("1500 RP","3 × Ultra Ball","Mystery reward","Conditional bonus","Choose one reward"):
                yield from js("(()=>{const q=document.querySelector('.eventhub-filters input');q.value="+json.dumps(term)+";q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
                yield from ready("document.querySelectorAll('.eventhub-card').length===1")
            yield from capture("06-reward-condition-search")
            yield from js("document.querySelector('[data-event-open]').click();true")
            yield from ready("document.querySelector('.eventhub-placement')?.innerText.includes('1500 RP')")
            yield from capture("07-structured-rewards")
            note=ctx.notes.create({"title":"Local form search QA","body":"Keep this draft"})
            yield from route("#/tools/notes/"+note["id"],".note-editor .link-row button")
            yield from js("document.querySelector('.note-editor .link-row button').click();true")
            yield from ready("document.querySelector('.pick-list')")
            yield from js("(()=>{const q=document.querySelector('.modal input[type=search]');q.value='chill drive';q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("[...document.querySelectorAll('.pick-list .list-row')].some(e=>e.innerText.includes('Genesect'))")
            yield from js("(()=>{const s=document.querySelector('.modal select');s.value='species';s.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
            yield from ready("document.querySelector('.pick-list .list-row')?.innerText.includes('Genesect')")
            yield from capture("08-local-form-link-search")
            yield from js("document.querySelector('.pick-list .list-row').click();true")
            yield from ready("document.querySelector('.note-editor .link-chip')?.innerText.includes('Genesect')")
            saved=ctx.notes.get(note["id"])
            assert [(l["kind"],l["ref"]) for l in saved["links"]]==[("species","649")]
            assert saved["body"]=="Keep this draft"
            yield from capture("09-local-canonical-note-link")
            report["status"]="passed"

        work=workload()
        def step():
            try: delay=next(work)
            except StopIteration:
                app.quit()
                return
            except Exception as exc:
                report["status"]="failed"
                report["error"]=repr(exc)
                app.quit()
                return
            QTimer.singleShot(delay,step)
        QTimer.singleShot(100,step)
        QTimer.singleShot(180000,app.quit)
        app.exec()
        (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        try: shell.main.hide()
        finally:
            server.stop()
            ctx.shutdown()
    print(json.dumps(report),flush=True)
    return 0 if report["status"]=="passed" else 1


if __name__=="__main__":
    raise SystemExit(main())
