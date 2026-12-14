"""Isolated native independent-widget interactions in both orientations.

Use real rendered controls and the authoritative temporary profile. Test and
restore every exposed per-widget appearance option; never activate live
accounts or destructive controls. Capture real composited desktop evidence.
"""
import json,time,traceback,os
from companion.shell.qt_shell import TOOL_TITLES,_settings_set

def audit_widgets(ctx,shell,js,ready,record,inventory,calculator_keys,out,stage=lambda label:None,orientations=("horizontal","vertical")):
    _settings_set(ctx,{"window.workspace.separate_tools":True,"window.workspace.toolbar_labels":"icons","window.workspace.panel_size":"medium"})
    w=shell.ensure_workspace();w.show()
    main=shell.main.view
    ready_expr="document.querySelector('.popout-body[data-render-status=ready]')"
    assert orientations and len(set(orientations)) == len(orientations) and set(orientations) <= {"horizontal", "vertical"}
    for orientation in orientations:
        _settings_set(ctx,{"window.workspace.orientation":orientation})
        yield from ready(w.toolbar,"document.querySelector('.ws-bar')?.getAttribute('aria-orientation')==="+json.dumps(orientation))
        if shell.caps["position"]:
            area=w.screen().availableGeometry()
            w.move(area.left()+20,area.top()+25)
        for tool in TOOL_TITLES:
            name="widget-actions-"+orientation+"-"+tool
            entry={"name":name,"tool":tool,"orientation":orientation,"status":"failed","actions":[],"failures":[]}
            pane=None
            try:
                stage(orientation+" • "+tool+" • initial widget")
                shell.main.showMinimized()
                pane=shell.open_popout(tool,"standard","#/")
                view=pane.view
                yield from ready(view,ready_expr,30)
                assert pane.isFloating() and pane.isVisible() and shell.main.isMinimized(),tool
                entry["controls"]=yield from inventory(view,".popout-root")
                def target(selector):
                    return "document.querySelector("+json.dumps(selector)+")"
                def click(selector):
                    e=target(selector)
                    yield from ready(view,e+" && !"+e+".disabled")
                    yield from js(view,e+".scrollIntoView({block:'nearest'});"+e+".click();true")
                    yield 160
                def change(selector,value,event="change"):
                    e=target(selector)
                    yield from ready(view,e+" && !"+e+".disabled")
                    yield from js(view,e+".scrollIntoView({block:'nearest'});"+e+".value="+json.dumps(str(value))+";"+e+".dispatchEvent(new Event("+json.dumps(event)+",{bubbles:true}));true")
                    yield 160
                def screenshot(suffix):
                    stage(orientation+" • "+tool+" • "+suffix)
                    pane.raise_()
                    yield 300
                    filename=name+"-"+suffix+".png"
                    assert pane.screen().grabWindow(0).save(str(out/filename)),filename
                    entry.setdefault("screenshots",[]).append(filename)
                    if os.getenv("PMC_FULL_PRODUCT_AUDIT") == "1":
                        controls = yield from inventory(view,"body")
                        route = yield from js(view,"location.hash")
                        with (out/"runtime-controls.jsonl").open("a",encoding="utf-8") as log:
                            log.write(json.dumps({"route":name+":"+str(route),"capture":filename,"controls":controls},ensure_ascii=False)+"\n")
                def wait_setting(key,value):
                    deadline=time.monotonic()+10
                    while ctx.settings.get(key)!=value:
                        if time.monotonic()>deadline:raise RuntimeError(f"{key}: wanted {value!r}, actual {ctx.settings.get(key)!r}")
                        yield 100
                def open_preferences():
                    if not (yield from js(view,"Boolean(document.querySelector('.ts-pop[role=dialog]'))")):
                        yield from click(".popout-foot .ts-btn")
                    yield from ready(view,"document.querySelector('.ts-pop[role=dialog]')")
                def close_preferences():
                    if (yield from js(view,"Boolean(document.querySelector('.ts-pop'))")):
                        yield from click(".popout-foot .ts-btn")
                    yield from ready(view,"!document.querySelector('.ts-pop')")
                def verify_preference(field,selector,value,method="change",suffix=None):
                    key=f"window.{tool}.{field}"
                    yield from open_preferences()
                    if method=="click":yield from click(selector)
                    else:
                        yield from change(selector,value,"input")
                        yield from change(selector,value,"change")
                    yield from wait_setting(key,value)
                    if field=="text_outline":
                        yield from ready(view,"document.documentElement.classList.contains('text-outline')==="+str(value).lower())
                    if field=="bg_opacity":
                        yield from ready(view,"Math.abs(Number(document.documentElement.style.getPropertyValue('--panel-alpha'))-"+str(value/100)+")<0.001")
                    yield from ready(view,ready_expr,25)
                    yield from open_preferences()
                    if method=="click":
                        yield from ready(view,target(selector)+"?.checked==="+str(value).lower())
                    else:
                        yield from ready(view,target(selector)+"?.value==="+json.dumps(str(value)))
                    if suffix is not None:yield from screenshot(suffix)
                    entry["actions"].append(key+" = "+str(value)+" stored via actual control")
                    yield from close_preferences()
                yield from screenshot("initial")
                # Group failures per preference so one bad option cannot hide all
                # later controls. Recovery writes are labeled, not counted as UI tests.
                definitions=[
                    ("text_scale",".ts-pop input[type=range]:first-of-type",(90,120,150,60,200,100),"change"),
                    ("text_outline",".ts-pop input[type=checkbox]",(True,False),"click"),
                    ("bg_opacity",'.ts-pop input[type=range][aria-label="Background opacity"]',(35,80,100),"change"),
                    ("sprite_scale",".ts-pop select:nth-of-type(1)",(70,85,100,125,150),"change"),
                    ("sprite_motion",'.ts-pop select:has(option[value="inherit"])',("static","animated","inherit"),"change")
                ]
                # Two ranges live in different rows; identify text range by label.
                definitions[0]=("text_scale",'.ts-pop input[type=range][aria-label="Text size"]',definitions[0][2],"change")
                definitions[3]=("sprite_scale",'.ts-pop select:has(option[value="125"])',definitions[3][2],"change")
                if tool=="showcase":definitions.append(("sprite_variant",".ts-pop select[data-showcase-variant]",("normal","shiny","recorded"),"change"))
                for field,selector,values,method in definitions:
                    key=f"window.{tool}.{field}"
                    old=ctx.settings.get(key)
                    try:
                        sequence=list(dict.fromkeys(values))
                        if sequence[-1]!=old:sequence.append(old)
                        for value in sequence:
                            if method=="click" and ctx.settings.get(key)==value:continue
                            yield from verify_preference(field,selector,value,method,field+"-"+str(value).lower())
                        assert ctx.settings.get(key)==old,(key,"not restored")
                    except Exception as exc:
                        entry["failures"].append({"control":key,"error":repr(exc),"traceback":traceback.format_exc()})
                        yield from screenshot(field+"-failure")
                        try:yield from close_preferences()
                        except Exception:pass
                        _settings_set(ctx,{key:old})
                        yield 350
                        entry.setdefault("recovery",[]).append(key+" restored via backend after failed UI action")
                # Exercise the actual quick presets and Reset button as well
                # as the slider. They are separate click handlers.
                old=ctx.settings.get(f"window.{tool}.text_scale")
                try:
                    for label,value in (("90%",90),("100%",100),("120%",120),("150%",150),("Reset",100)):
                        yield from open_preferences()
                        expr="(()=>{const b=[...document.querySelectorAll('.ts-pop button')].find(e=>e.innerText.trim()==="+json.dumps(label)+");if(!b||b.disabled)return false;b.scrollIntoView({block:'nearest'});b.click();return true;})()"
                        assert (yield from js(view,expr)) is True,label
                        yield from wait_setting(f"window.{tool}.text_scale",value)
                        yield from open_preferences()
                        yield from ready(view,"document.querySelector('.ts-pop input[type=range][aria-label=\"Text size\"]')?.value==="+json.dumps(str(value)))
                        yield from screenshot("text-preset-"+label.replace("%",""))
                        yield from close_preferences()
                        entry["actions"].append("actual quick text preset "+label+" saved")
                    if old!=100:yield from verify_preference("text_scale",'.ts-pop input[type=range][aria-label="Text size"]',old)
                except Exception as exc:
                    entry["failures"].append({"control":"text presets","error":repr(exc),"traceback":traceback.format_exc()})
                    yield from screenshot("text-preset-failure")
                    try:yield from close_preferences()
                    except Exception:pass
                    _settings_set(ctx,{f"window.{tool}.text_scale":old})
                    yield 350
                # Exercise tool-specific actions beyond the common preferences.
                try:
                    if tool=="calculator":
                        yield from calculator_keys(view,entry)
                    elif tool=="pokedex":
                        yield from change('.popout-body input[type=search]',"Pikachu","input")
                        yield from ready(view,"document.querySelectorAll('.dex-card').length===1")
                        yield from click(".dex-card")
                        yield from ready(view,"location.hash.startsWith('#/species/25') && document.querySelector('.workspace-summary .summary-view-nav')")
                        for i in (1,2,0):
                            yield from js(view,"document.querySelectorAll('.summary-view-nav [role=tab]')["+str(i)+"].click();true")
                            yield from ready(view,"document.querySelectorAll('.summary-view-nav [role=tab]')["+str(i)+"].getAttribute('aria-selected')==='true'")
                            yield from screenshot("summary-tab-"+str(i))
                        entry["actions"].append("search, open exact Pikachu, switch all three summary tabs")
                    elif tool=="typechart":
                        yield from ready(view,"document.querySelectorAll('.typechart td[data-r]').length===289")
                        yield from click(".typechart td.x2")
                        yield from ready(view,"document.querySelector('.typechart td.hl-x') && document.querySelector('.tc-readout button')")
                        yield from screenshot("matchup-selected")
                        yield from click(".tc-readout button")
                        yield from ready(view,"!document.querySelector('.tc-readout button')")
                        entry["actions"].append("select type multiplier, unlock")
                    elif tool=="natures":
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===25")
                        yield from js(view,"document.querySelectorAll('.natures-main [role=radio]')[1].click();true")
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===8")
                        yield from screenshot("nature-filter")
                        yield from click(".natures-main [role=radio]")
                        yield from ready(view,"document.querySelectorAll('.natures-main tbody tr').length===25")
                        entry["actions"].append("filter 25 natures to 8, restore 25")
                    elif tool=="phenomena":
                        yield from ready(view,"document.querySelector('.phenomenon-reference-fold')")
                        if not (yield from js(view,"document.querySelector('.phenomenon-reference-fold').open")):
                            yield from click(".phenomenon-reference-fold > summary")
                        yield from ready(view,"document.querySelector('.phenomenon-reference-fold[open] .phenomenon-grid')")
                        yield from screenshot("encounter-reference")
                        yield from click(".phenomenon-reference-fold > summary")
                        yield from ready(view,"!document.querySelector('.phenomenon-reference-fold').open")
                        entry["actions"].append("open full encounter reference, close")
                    elif tool=="items":
                        yield from change('.popout-body input[type=search]',"Potion","input")
                        yield from ready(view,"document.querySelectorAll('.item-tile').length>0 && [...document.querySelectorAll('.item-tile')].every(e=>e.title.toLowerCase().includes('potion'))")
                        yield from click(".item-tile")
                        yield from ready(view,"location.hash.startsWith('#/item/') && document.querySelector('.item-desc')")
                        yield from screenshot("item-detail")
                        entry["actions"].append("filter and open matching item")
                    elif tool=="market":
                        # Isolated appearance run intentionally has no live market connection.
                        yield from ready(view,"document.querySelector('.hub-dashboard-status')?.textContent==='Off'")
                        yield from change(".hub-dashboard-search","Leppa","input")
                        yield from click(".hub-dashboard-fav")
                        yield from ready(view,"document.querySelector('.hub-dashboard-fav')?.getAttribute('aria-pressed')==='true'")
                        yield from screenshot("market-favourites-filter")
                        yield from click(".hub-dashboard-fav")
                        yield from ready(view,"document.querySelector('.hub-dashboard-fav')?.getAttribute('aria-pressed')==='false'")
                        yield from change(".hub-dashboard-search","","input")
                        for value in ("low","high","listings","name"):
                            yield from change('.hub-dashboard-filters select[aria-label="Sort"]',value)
                            yield from screenshot("market-sort-"+value)
                        entry["actions"].append("local Market Hub search, favourites and sort controls; connection remains off")
                        entry.setdefault("coverage_limits",[]).append("connected history exercised in separate full native tour")
                    elif tool=="storyline":
                        yield from ready(view,"document.querySelector('.story-pop-scroll[data-objective]')")
                        original=yield from js(view,"document.querySelector('.story-pop-scroll').dataset.objective")
                        yield from click('.story-pop-nav [aria-label="Next step"]')
                        yield from ready(view,"document.querySelector('.story-pop-scroll')?.dataset.objective!=="+json.dumps(original)+" && document.querySelector('.story-pop-scroll .step.current')")
                        yield from screenshot("next-objective")
                        yield from click('.story-pop-nav [aria-label="Previous step"]')
                        yield from ready(view,"document.querySelector('.story-pop-scroll')?.dataset.objective==="+json.dumps(original))
                        entry["actions"].append("next and previous objective in actual native widget")
                    elif tool=="notes":
                        selector=".note-editor .note-body"
                        yield from ready(view,target(selector))
                        original=yield from js(view,target(selector)+".value")
                        val="QA "+orientation+" isolated note"
                        yield from change(selector,val,"input")
                        deadline=time.monotonic()+10
                        while not any(n.get("body")==val for n in ctx.notes.list()["notes"]):
                            if time.monotonic()>deadline:raise RuntimeError("note edit not persisted")
                            yield 100
                        yield from screenshot("note-edit")
                        yield from change(selector,original,"input")
                        deadline=time.monotonic()+10
                        while not any(n.get("body")==original for n in ctx.notes.list()["notes"]):
                            if time.monotonic()>deadline:raise RuntimeError("note restore not persisted")
                            yield 100
                        entry["actions"].append("edit isolated note, verify and restore body")
                    else:
                        entry.setdefault("coverage_limits",[]).append("tool-specific business operations require separate scenario; preferences and Open in main verified here")
                except Exception as exc:
                    entry["failures"].append({"control":"tool-specific actions","error":repr(exc),"traceback":traceback.format_exc()})
                    yield from screenshot("tool-action-failure")
                try:
                    yield from close_preferences()
                    # Context-sensitive links are allowed to open item/species details;
                    # check the correct route family and completed main render.
                    shell.navigate_main("#/home")
                    yield from ready(main,"document.querySelector('#main')?.dataset.renderedRoute==='#/home'",30)
                    pane.raise_()
                    yield from click('.popout-foot button[aria-label="Open in main"]')
                    routes={"storyline":"#/guides","pokedex":"#/pokedex","reports":"#/live/reports","phenomena":"#/live/phenomena","typechart":"#/tools/typechart","natures":"#/tools/natures","breeding":"#/tools/breeding","legendaries":"#/live/legendaries","cave":"#/live/cave","notes":"#/tools/notes","items":"#/tools/items","showcase":"#/collection/showcases","customguide":"#/guides/mine","locations":"#/tools/locations","box":"#/collection","calculator":"#/tools/calculator","timers":"#/tools/timers","events":"#/events","market":"#/tools/market"}
                    yield from ready(main,"location.hash.startsWith("+json.dumps(routes[tool])+") && document.querySelector('#main')?.dataset.renderStatus==='ready'",30)
                    entry["actions"].append("Open in main navigates to "+routes[tool])
                except Exception as exc:
                    entry["failures"].append({"control":"Open in main","error":repr(exc)})
                entry["status"]="failed" if entry["failures"] else "passed"
            except Exception as exc:
                entry["failures"].append({"control":"setup","error":repr(exc),"traceback":traceback.format_exc()})
            finally:
                if pane is not None:pane.close()
                if entry["failures"]:entry["error"]="; ".join(x["control"]+": "+x["error"] for x in entry["failures"])
                record(entry)
                yield 200
