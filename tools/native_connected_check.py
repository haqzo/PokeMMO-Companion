"""Native Qt interaction and screenshots with synthetic provider data only.

No actual account, credentials, game or external service. No app fixture mode.
The test substitutes the network boundary inside this isolated test process.
"""
from __future__ import annotations
import json
import runpy
import sys
import tempfile
import time
import traceback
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
from companion.services import shinyboard
from native_capture_evidence import capture_distinct

def main():
    out=Path(sys.argv[1]).resolve()
    out.mkdir(parents=True,exist_ok=True)
    fixture=runpy.run_path(str(ROOT/"tests/test_shinyboard.py"))
    def provider(key, suffix):
        data=fixture["provider"](key,suffix)
        if suffix=="/goals":
            data["data"][0]["targets"]=[{"pokemon":"Eevee","completed":False}]
        return data
    shinyboard.request_json=provider
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts,True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app=QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(QSS)
    app.setQuitOnLastWindowClosed(False)
    result={"fixture":"Synthetic QA Trainer, mocked provider, no real account","checks":[],"status":"incomplete","qt_platform":app.platformName()}
    with tempfile.TemporaryDirectory(prefix="connected-qa-") as tmp:
        ctx=AppContext(tmp)
        ctx.settings.update({"market.hub.enabled":False})
        ctx.market.configure(False)
        # Synthetic wallet boundary; real OS store is separately tested in CI.
        ctx.shinyboard.vault=fixture["MemoryVault"]()
        ctx.settings.update({"app.onboarded":True,"app.last_route":"#/home","app.language":"en",
            "appearance.sidebar":"full","appearance.nav":"vertical","live.ntfy.enabled":False,"live.phenomena.enabled":False,
            "updates.auto_check":False,"reference.auto_update":False,"app_updates.auto_check":False,
            "backup.auto_hours":0,"game.watch":False})
        run=ctx.guides.create_run("QA Local", "", "kanto")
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
            route_now=yield from js("location.hash")
            yield from capture_distinct(shell.main,out,name,result,route_now,desktop=desktop)
            result["checks"].append(name)
            print("Native capture:",name,flush=True)

        def route(path,selector):
            yield from js("location.hash="+json.dumps(path)+";true")
            yield from ready("location.hash==="+json.dumps(path)+" && document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(path)+" && document.querySelector("+json.dumps(selector)+")")

        def workload():
            yield from ready("document.querySelector('.home-personal') && document.querySelector('.home-roamers img')")
            yield from capture("01-home-local")
            # Reopen the real optional setup without changing the existing profile.
            ctx.live.apply_settings = lambda: None
            ctx.market.refresh = lambda manual=False: ctx.market.status()
            yield from route("#/settings/startup",".settings-section-body")
            yield from ready("Array.from(document.querySelectorAll('#main button')).some(b=>b.textContent==='Open setup guide')")
            yield from js("Array.from(document.querySelectorAll('#main button')).find(b=>b.textContent==='Open setup guide').click();true")
            yield from ready("location.hash==='#/home?setup=1' && document.querySelector('[data-welcome-hub] input')")
            assert ctx.settings.get("app.onboarded")
            order=yield from js("Array.from(document.querySelectorAll('.sidebar-middle nav .nav-item')).map(b=>b.dataset.nav).join(',')")
            assert order=="home,pokedex,collection,live,events,market,tools", repr(order)
            yield from capture("01a-setup-local")
            yield from js("document.querySelector('[data-welcome-feed]').click();true")
            yield from ready("document.querySelector('.modal-back:not(.home-setup-back) .m-foot .btn.ghost')")
            yield from capture("01b-setup-alphapedia-consent")
            yield from js("document.querySelector('.modal-back:not(.home-setup-back) .m-foot .btn.ghost').click();true")
            yield from ready("document.querySelector('.home-setup-back .get-started') && !document.querySelector('.modal-back:not(.home-setup-back)')")
            assert not ctx.settings.get("live.ntfy.consented")
            yield from js("document.querySelector('[data-welcome-feed]').click();true")
            yield from ready("document.querySelector('.modal-back:not(.home-setup-back) .m-foot .btn.primary')")
            yield from js("document.querySelector('.modal-back:not(.home-setup-back) .m-foot .btn.primary').click();true")
            yield from ready("document.querySelector('.get-started')?.innerText.includes('Read-only community reports are enabled.')")
            assert ctx.settings.get("live.ntfy.enabled") and ctx.settings.get("live.ntfy.consented")
            yield from ready("document.querySelector('[data-welcome-hub] input') && !document.querySelector('[data-welcome-hub] input').checked")
            yield from js("document.querySelector('[data-welcome-hub] input').click();true")
            yield from ready("document.querySelector('[data-welcome-hub] input')?.checked && !document.querySelector('[data-welcome-hub] input').disabled")
            assert ctx.settings.get("market.hub.enabled")
            yield from capture("01c-setup-provider-preferences")
            yield from js("document.querySelector('[data-welcome-hub] input').click();true")
            yield from ready("document.querySelector('[data-welcome-hub] input') && !document.querySelector('[data-welcome-hub] input').checked && !document.querySelector('[data-welcome-hub] input').disabled")
            assert not ctx.settings.get("market.hub.enabled")
            yield from js("Array.from(document.querySelectorAll('.get-started button')).find(b=>b.textContent==='Done — hide setup').click();true")
            yield from ready("location.hash==='#/home' && !document.querySelector('.get-started')")
            ctx.settings.update({"live.ntfy.enabled":False,"live.ntfy.consented":False})
            result["checks"].append("Optional setup reopen, no automatic progress, provider consent cancellation/acceptance, Hub opt-in/out, primary navigation; provider transport stubbed")
            yield from js("document.querySelector('.profile-nav').click();true")
            yield from ready("location.hash==='#/profile' && document.querySelector('.profile-connection input')")
            assert (yield from js("document.querySelectorAll('.board-community-links a[target=_blank]').length"))==3
            yield from capture("02-profile-local")
            # Two-frame generated QA GIF; use the actual picker and crop editor.
            yield from js("document.querySelector('[data-edit-profile-art=banner]').click();true")
            yield from ready("document.querySelector('[data-profile-art-file=banner]')")
            gif="R0lGODlhEAAIAIEAAGQotAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQAHgAAACwAAAAAEAAIAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgAh+QQBHgABACwAAAAAEAAIAIEotHgAAAAAAAAAAAAIFQABCBxIsKDBgwgTKlzIsKHDhwgDAgA7"
            yield from js("(()=>{const dt=new DataTransfer();dt.items.add(new File([Uint8Array.from(atob("+json.dumps(gif)+"),c=>c.charCodeAt(0))],'qa.gif',{type:'image/gif'}));const e=document.querySelector('[data-profile-art-file=banner]');e.files=dt.files;e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
            yield from ready("document.querySelector('.profile-crop-preview img')?.naturalWidth===16")
            yield from js("(()=>{const e=document.querySelector('[data-crop-control=zoom]');e.value='175';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from capture("02a-profile-crop-preview")
            yield from js("document.querySelector('.modal-back .m-foot .btn.primary').click();true")
            yield from ready("!document.querySelector('.modal-back') && document.querySelector('.profile-banner-wrap img')?.naturalWidth===16")
            assert ctx.settings.get("profile.appearance")["banner"]["zoom"]==175
            yield from capture("02b-profile-custom-banner")
            # Exercise the actual connection UI; only the network boundary is mocked.
            yield from js("document.querySelector('.profile-connection input').value='test-key-not-real';document.querySelector('.profile-connection .btn.primary').click();true")
            yield from ready("document.querySelector('.profile-hero')?.innerText.includes('QA Trainer') && document.querySelector('.profile-connection')?.innerText.includes('Disconnect')")
            assert ctx.shinyboard.snapshot()["authorized"]
            assert ctx.shinyboard.snapshot()["remembered"]
            assert ctx.shinyboard.vault.value==(8,"test-key-not-real")
            yield from js("(()=>{const s=document.querySelector('.board-character-row select');s.selectedIndex=1;document.querySelector('.board-character-row button').click();return true;})()")
            yield from ready("document.querySelector('.board-character-row .chip')?.innerText==='Linked'")
            assert ctx.shinyboard.snapshot()["links"]=={"5":run["id"]}
            yield from capture("03-profile-connected-fixture")
            reopened=shinyboard.ShinyBoard(ctx.paths.root,vault=ctx.shinyboard.vault)
            assert not reopened.snapshot()["authorized"]
            assert reopened.restore()["authorized"]
            ctx.shinyboard=reopened
            yield from route("#/home",".home-personal .profile-metrics")
            yield from capture("04-home-connected-fixture")
            yield from route("#/collection/shinies",".board-catch")
            assert (yield from js("document.querySelectorAll('.board-catch').length"))==2
            assert (yield from js("!Array.from(document.querySelector('.main .page').childNodes).some(n=>n.nodeType===3 && n.textContent.trim()==='null')"))
            yield from capture("05-collection-shinies-fixture")
            yield from js("(()=>{const f=document.querySelector('.dex-toolbar input[type=search]');f.value='no match';f.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("document.querySelectorAll('.board-catch').length===0")
            yield from js("(()=>{const f=document.querySelector('.dex-toolbar input[type=search]');f.value='Pikachu';f.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("document.querySelectorAll('.board-catch').length===2")
            yield from route("#/collection/hunts","progress")
            yield from ready("document.querySelector('.board-hunt-filters input') && document.querySelector('.board-hunt-row')")
            yield from js("(()=>{const q=document.querySelector('.board-hunt-filters input');q.value='__no_matching_hunt__';q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("!document.querySelector('.board-hunt-row')")
            yield from js("(()=>{const q=document.querySelector('.board-hunt-filters input');q.value='';q.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("document.querySelector('.board-hunt-row')")
            assert (yield from js("document.body.innerText.includes('Eevee') && document.querySelector('progress').value===50"))
            yield from capture("06-hunts-goals-fixture")
            yield from route("#/pokedex/133?tab=summary",".board-summary")
            yield from ready("Array.from(document.querySelectorAll('.board-summary button')).some(b=>b.innerText.trim()==='Goals')")
            yield from js("Array.from(document.querySelectorAll('.board-summary button')).find(b=>b.innerText.trim()==='Goals').click();true")
            yield from ready("location.hash.includes('goalSpecies=Eevee') && document.querySelector('.board-goal-target button')")
            yield from capture("06a-goal-species-context")
            yield from route("#/collection/shinies?character=99999","[data-board-character-filter]")
            yield from ready("document.querySelector('[data-board-character-filter]').value==='99999' && !document.querySelector('.board-catch')")
            yield from capture("06b-missing-character-filter")
            yield from route("#/pokedex",".dex-card .board-context-mark")
            yield from capture("10-dex-context")
            yield from route("#/pokedex/25?tab=summary",".board-summary")
            yield from ready("document.querySelector('.summary-columns .stats-big') && document.querySelector('.summary-columns .evo') && document.querySelector('.summary-move-row')")
            assert (yield from js("document.querySelectorAll('.summary-view-nav [role=tab]').length"))==3
            yield from capture("11-summary-context")
            yield from js("document.querySelector('.summary-expand-moves').click();true")
            yield from ready("document.querySelector('.summary-expanded-moves .moves-table tbody tr')")
            try:
                yield from ready("(()=>{const e=document.querySelector('.summary-expanded-moves .moves-table'),p=document.querySelector('.dex-summary'),h=document.querySelector('.summary-compact-head');if(!e||!p||!h)return false;const r=e.getBoundingClientRect();return r.top<p.getBoundingClientRect().bottom-40 && r.bottom>h.getBoundingClientRect().bottom+40;})()")
            finally:
                try:
                    geometry=yield from js("(()=>{const sels=['.dex-summary','.summary-compact-head','.summary-expanded-moves','.summary-expanded-moves .moves-scroll','.summary-expanded-moves .moves-table'];const elements=sels.map(s=>{const e=document.querySelector(s);if(!e)return {selector:s,missing:true};const r=e.getBoundingClientRect(),c=getComputedStyle(e);return {selector:s,rect:{top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width,height:r.height},scrollTop:e.scrollTop,scrollHeight:e.scrollHeight,clientHeight:e.clientHeight,position:c.position,overflowY:c.overflowY,scrollPaddingTop:c.scrollPaddingTop,scrollBehavior:c.scrollBehavior};});return JSON.stringify({elements,viewport:{width:innerWidth,height:innerHeight,dpr:devicePixelRatio},active:document.activeElement?.outerHTML.slice(0,200),visibility:document.visibilityState});})()")
                    result["summary_expand_geometry"]=json.loads(geometry)
                except Exception as diagnostic_error:
                    result["summary_expand_geometry_error"]=repr(diagnostic_error)
            yield from capture("13-summary-expanded-moves")
            # Verify actual move-method filtering in expanded inline table.
            yield from js("document.querySelectorAll('.summary-expanded-moves .moves-tools .chip')[1].click();true")
            yield from ready("document.querySelector('.summary-expanded-moves .moves-tools .chip:nth-child(2).active')")
            yield from js("document.querySelector('.summary-expand-moves').click();true")
            yield from ready("document.querySelector('.summary-move-preview .summary-move-row') && !document.querySelector('.summary-expanded-moves table')")
            yield from js("document.querySelector('.summary-view-nav [role=tab]:nth-child(2)').click();true")
            yield from ready("document.querySelector('.summary-view > .stack .moves-table')")
            yield from capture("14-summary-full-moves")
            yield from js("document.querySelector('.summary-view-nav [role=tab]:nth-child(3)').click();true")
            yield from ready("document.querySelector('.summary-view .loc-group')")
            yield from capture("15-summary-locations")
            yield from route("#/pokedex/25?tab=stats",".summary-columns .stats-big")
            yield from route("#/pokedex/25?tab=evolution",".summary-columns .evo")
            yield from route("#/pokedex/25?tab=matchups","[data-summary-section=matchups]")
            yield from route("#/pokedex/25?tab=notes","[data-summary-section=notes][open] textarea")
            yield from route("#/pokedex/25?tab=registration","[data-summary-section=registration][open]")
            yield from route("#/pokedex/25?tab=breeding","[data-summary-section=breeding][open]")
            yield from route("#/pokedex/25?tab=summary",".summary-overview")
            shell.main.resize(860,740)
            yield from ready("document.querySelector('.dex-summary').clientWidth < 800")
            yield from js("document.querySelector('.dex-summary').scrollTop=0;true")
            yield from ready("document.querySelector('.summary-view-nav').getBoundingClientRect().top>=document.querySelector('.summary-compact-head').getBoundingClientRect().bottom-2")
            yield from capture("16-summary-narrow")
            assert (yield from js("(()=>{const e=document.querySelector('.dex-summary');return e.scrollWidth<=e.clientWidth+2;})()"))
            shell.main.resize(1440,940)
            yield from route("#/pokedex/133?tab=summary",".summary-columns .evo")
            yield from ready("document.querySelectorAll('.evo-branch-grid [data-evolution-id]').length===7")
            assert (yield from js("Array.from(document.querySelectorAll('.evo-branch-grid .evo-branch-node')).every(e=>e.querySelector('.evo-branch-method')?.textContent.trim())"))
            yield from capture("17-summary-branching-evolution")
            yield from route("#/pokedex/25?tab=summary",".summary-overview")
            result["checks"].append("Summary three tabs, inline full learnset, filters, legacy deep links, narrow layout, branching evolution")
            from urllib.parse import quote
            location = next(x for x in ctx.dex.locations() if 25 in x["species"])
            yield from route("#/tools/locations/"+quote(location["id"],safe=""),".loc-enc .board-context-mark")
            yield from capture("12-location-context")
            yield from route("#/collection",".collection-tabs")
            yield from ready("Array.from(document.querySelectorAll('.collection-tabs [role=tab]'),e=>e.innerText.trim()).join('|')==='My Pokémon|Hunts & goals|Showcases'")
            yield from capture("07-local-collection")
            yield from route("#/tools",".tools-layout")
            yield from capture("08-tools")
            yield from js("document.querySelector('.profile-nav').click();true")
            yield from ready("document.querySelector('.profile-connection')?.innerText.includes('Disconnect')")
            yield from js("Array.from(document.querySelectorAll('.profile-connection button')).find(b=>b.innerText.includes('Disconnect')).click();true")
            yield from ready("document.querySelector('.profile-hero')?.innerText.includes('Local profile')")
            assert not ctx.shinyboard.snapshot().get("identity")
            assert not ctx.shinyboard.path.exists()
            assert ctx.shinyboard.vault.value is None
            yield from route("#/settings/layout","[role=radiogroup]")
            yield from ready("Array.from(document.querySelectorAll('button[role=radio]')).some(b=>b.innerText.trim()==='Icons only')")
            yield from js("Array.from(document.querySelectorAll('button[role=radio]')).find(b=>b.innerText.trim()==='Icons only').click();true")
            yield from ready("document.querySelector('.nav-collapsed')")
            assert ctx.settings.get("appearance.sidebar")=="icons"
            shell.main.resize(1050,760)
            yield from route("#/home",".home-personal")
            yield from capture("09-home-icons")
            result["checks"].append("disconnect, local collection preserved, filter, footer, icons preference")
            # Native update prompt using cached synthetic published release only.
            from companion.services.appupdate import platform_assets
            version="99.0.0"
            names=["PokeMMO-Companion-"+version+suffix for suffix in ("-x86_64.AppImage","-windows-x86_64.zip")]
            assets=[{"name":name,"url":"https://github.com/haqzo/PokeMMO-Companion/releases/download/v"+version+"/"+name,"bytes":1024} for name in names]
            for platform, name in zip(("linux","windows"),names):
                assert [a["name"] for a in platform_assets(assets,platform,version)]==[name], (platform,names)
            ctx.settings.update({"app_updates.auto_check":True,"app_updates.channel":"prerelease"})
            ctx.storage.set_settings({"app_updates.cache":{"channel":"prerelease","ok":True,"latest":{"version":version,"name":"Synthetic QA release","prerelease":False,"url":"https://github.com/haqzo/PokeMMO-Companion/releases/tag/v"+version,"assets":assets,"notes":"Synthetic test only"}}})
            shell.offer_app_update()
            assert shell.update_dialog is not None and shell.update_dialog.isVisible()
            yield from capture("18-native-update-prompt",desktop=True)
            shell.update_dialog.reject()
            yield 100
            shell.offer_app_update()
            assert shell.update_dialog is None
            yield from route("#/settings/updates",".reference-review")
            yield from ready("document.querySelector('.update-downloads')?.innerText.includes('No compatible signed package')")
            yield from capture("19-update-settings-unsigned")
            result["checks"].append("Native once-per-session update prompt and unsigned-package fallback; reference review")
            ctx.settings.update({"app_updates.auto_check":False})

            # Native user-facing proof of the approved contextual QoL flows.
            # Browser regressions independently cover the state/retry edge cases.
            shell.main.resize(1440,940)
            yield from route("#/home","[data-action=universal-search]")
            yield from js("document.querySelector('[data-action=universal-search]').click();true")
            yield from ready("document.querySelector('.modal input[type=search]') && document.querySelector('.pick-list')")
            yield from js("(()=>{const e=document.querySelector('.modal input[type=search]');e.value='Pikachu';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()")
            yield from ready("document.querySelector('.pick-list [data-kind=species][data-ref=\\'25\\']')")
            yield from js("document.querySelector('.pick-list [data-kind=species][data-ref=\\'25\\']').click();true")
            yield from ready("location.hash==='#/pokedex/25' && document.querySelector('.summary-quick-actions')")
            yield from ready("document.querySelector('#main')?.dataset.renderedRoute==='#/pokedex/25'")
            yield from js("document.querySelector('[data-action=universal-search]').click();true")
            yield from ready("document.querySelector('.search-recent [data-recent-query]') && document.querySelector('.search-recent [data-recent-route=\\'#/pokedex/25\\']')")
            yield from capture("20-recent-search-and-viewed")
            yield from js("document.querySelector('[data-recent-route=\\'#/pokedex/25\\']').click();true")
            yield from ready("!document.querySelector('.modal-back') && document.querySelector('.summary-quick-actions')")

            for tool,label in (("stats","21-contextual-stats"),("catch","22-contextual-catch"),("team","23-contextual-team")):
                yield from js("document.querySelector('.summary-quick-actions [data-qol-action="+tool+"]').click();true")
                target="#/tools/"+tool+"?species=25"
                yield from ready("location.hash==="+json.dumps(target)+" && document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(target))
                yield from ready("[...document.querySelectorAll('#main input[list^=species-dl-]')].some(e=>e.value.includes('Pikachu'))")
                yield from capture(label)
                if tool!="team":
                    yield from route("#/pokedex/25?tab=summary",".summary-quick-actions")
            yield from route("#/tools/locations?region=all&species=25",".loc-poke")
            yield from ready("document.querySelector('.loc-filters input[list]')?.value.includes('Pikachu')")
            yield from capture("24-contextual-location-directory")
            result["checks"].append("Native recent search and contextual stat/catch/team/location handoffs")
            result["status"]="passed"

        steps=workload()
        def advance():
            try: delay=next(steps)
            except StopIteration: pass
            except Exception as exc:
                result["status"]="failed"; result["error"]=str(exc)
                result["traceback"]=traceback.format_exc()
                print(result["traceback"],flush=True)
            else:
                QTimer.singleShot(delay,advance)
                return
            (out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
            shell.quit()
        QTimer.singleShot(0,advance)
        app.exec()
        server.stop()
        ctx.shutdown()
    if result["status"]!="passed":raise SystemExit(1)

if __name__=="__main__":main()
