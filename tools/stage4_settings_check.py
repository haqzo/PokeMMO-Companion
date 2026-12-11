"""Additional Stage 4 settings checks in the actual native Qt view."""
import json,time

def exercise_settings(ctx,shell,route,js,ready,capture,entry):
    view=shell.main.view
    body=".settings-section-body"
    def wait_setting(key,value,sub=None):
        deadline=time.monotonic()+10
        while True:
            actual=ctx.settings.get(key)
            if sub is not None:actual=(actual or {}).get(sub)
            if actual==value:return
            if time.monotonic()>deadline:raise RuntimeError(f"{key}/{sub}: wanted {value!r}, got {actual!r}")
            yield 100
    def choose(selector,value,index=0):
        target="document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"]"
        yield from ready(view,target+" && [..."+target+".options].some(o=>o.value==="+json.dumps(value)+")")
        yield from js(view,target+".scrollIntoView({block:'center'});"+target+".value="+json.dumps(value)+";"+target+".dispatchEvent(new Event('change',{bubbles:true}));true")
    def radio(selector,index):
        target="document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"]"
        yield from ready(view,target+" && !"+target+".disabled")
        yield from js(view,target+".scrollIntoView({block:'center'});"+target+".click();true")
        yield from ready(view,target+".getAttribute('aria-checked')==='true'")
    def reopen():
        yield from js(view,"location.hash='#/settings/about';true")
        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==='#/settings/about'")
        yield from js(view,"location.hash="+json.dumps(route)+";true")
        yield from ready(view,"document.querySelector('#main')?.dataset.renderedRoute==="+json.dumps(route))
    if route=="#/settings/performance":
        select=body+" select"
        for mode in ("lightweight","quality","custom"):
            yield from choose(select,mode)
            yield from wait_setting("performance.profile",mode)
            yield from ready(view,"document.querySelector("+json.dumps(select)+").value==="+json.dumps(mode)+" && document.querySelectorAll("+json.dumps(select)+").length==="+str(3 if mode=="custom" else 1))
            yield from capture(shell.main,"stage4-performance-"+mode)
            entry["actions"].append("select "+mode+" performance profile, verify stored preference and conditional controls")
        yield from choose(select,"large",1)
        yield from wait_setting("performance.item_batch","large")
        yield from choose(select,"enhanced",2)
        yield from wait_setting("performance.default_motion","enhanced")
        yield from capture(shell.main,"stage4-performance-custom-options")
        yield from reopen()
        yield from ready(view,"[...document.querySelectorAll("+json.dumps(select)+")].map(e=>e.value).join(',')==='custom,large,enhanced'")
        entry["actions"].append("custom item batch and motion persist on route reopen")
        yield from js(view,"document.querySelector('.settings-section-body button.btn.ghost.small').click();true")
        for key,value in (("performance.profile","balanced"),("performance.item_batch","normal"),("performance.default_motion","standard")):
            yield from wait_setting(key,value)
        yield from ready(view,"document.querySelectorAll("+json.dumps(select)+").length===1 && document.querySelector("+json.dumps(select)+").value==='balanced'")
        yield from capture(shell.main,"stage4-performance-reset")
        entry["actions"].append("actual reset restores balanced, normal and standard")
    else:
        radios=body+" [role=radiogroup] [role=radio]"
        for index,mode in ((2,"off"),(1,"on"),(0,"system")):
            yield from radio(radios,index)
            yield from wait_setting("sprites.motion",mode)
            yield from capture(shell.main,"stage4-sprite-motion-"+mode)
            entry["actions"].append("global sprite motion "+mode+" stored and selected")
        for index,mode in ((4,True),(3,False)):
            yield from radio(radios,index)
            yield from wait_setting("pokedex.shiny",mode)
            yield from capture(shell.main,"stage4-default-shiny-"+str(mode).lower())
            entry["actions"].append("default shiny sprite preference "+str(mode))
        ids=("dex_grid","summary","roamers","report_active","report_expired","live_history","locations","team","compare")
        for i,key in enumerate(ids,1):
            selector=f".sprite-prefs .set-row:nth-child({i}) [role=radio]"
            for index,mode in ((0,"static"),(1,"animated")):
                yield from radio(selector,index)
                yield from wait_setting("sprites.animation",mode,key)
                yield from capture(shell.main,"stage4-sprites-"+key+"-"+mode)
                entry["actions"].append(key+" animation preference "+mode+" persisted")
        for i,key in ((2,"summary"),(3,"roamers"),(7,"locations"),(8,"team"),(9,"compare")):
            yield from choose(f".sprite-prefs .set-row:nth-child({i}) select","130")
            yield from wait_setting("sprites.size",130,key)
            yield from capture(shell.main,"stage4-sprite-size-"+key)
            entry["actions"].append(key+" sprite scale 130% persisted")
        yield from reopen()
        yield from ready(view,"document.querySelectorAll('.sprite-prefs .set-row').length===9 && [...document.querySelectorAll('.sprite-prefs select')].every(e=>e.value==='130') && [...document.querySelectorAll('.sprite-prefs .set-row')].every(e=>e.querySelectorAll('[role=radio]')[1].getAttribute('aria-checked')==='true')")
        entry["actions"].append("all changed context animation and size controls survive route reopen")
        yield from js(view,"document.querySelector('.settings-section-body .sprite-prefs + .row button').click();true")
        for key,value in (("sprites.animation",{}),("sprites.size",{}),("sprites.motion","system")):
            yield from wait_setting(key,value)
        yield from ready(view,"document.querySelectorAll('.sprite-prefs select').length===5 && [...document.querySelectorAll('.sprite-prefs select')].every(e=>e.value==='100')")
        yield from capture(shell.main,"stage4-sprites-reset")
        entry["actions"].append("actual sprite reset restores default context sizes and global motion")
