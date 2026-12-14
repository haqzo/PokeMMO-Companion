"""Safe targeted Stage 4 native view actions and screenshot coverage.
Inventory is not functional verification. No external actions or owner data.
"""
import json,time
from PySide6.QtGui import QImage
from PySide6.QtCore import Qt

def image_quality(out):
    files=sorted(out.glob("*.png"))
    invalid=[]
    for path in files:
        img=QImage(str(path))
        if img.isNull():
            invalid.append({"file":path.name,"reason":"unreadable"})
            continue
        small=img.scaled(64,64,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
        first=small.pixel(0,0)
        if all(small.pixel(x,y)==first for y in range(small.height()) for x in range(small.width())):
            invalid.append({"file":path.name,"reason":"uniform color"})
    return {"count":len(files),"invalid":invalid}

def capture_nested(view,win,name,js,capture,entry,root):
    # Capture actual disclosure contents and nested scrolling regions. Preserve
    # their original state. Do not treat screenshots as feature assertions.
    expr="(()=>{const r=document.querySelector("+json.dumps(root)+");if(!r)return '[]';const nodes=[...r.querySelectorAll('details')].filter(e=>e.getClientRects().length&&e.querySelector(':scope > summary'));nodes.forEach((e,i)=>e.dataset.stage4Disclosure=String(i));return JSON.stringify(nodes.map((e,i)=>({i,open:e.open,label:e.querySelector('summary').innerText.slice(0,100)})));})()"
    details=json.loads((yield from js(view,expr)))
    for d in details:
        selector="[data-stage4-disclosure='"+str(d["i"])+"']"
        target="document.querySelector("+json.dumps(selector)+")"
        if not (yield from js(view,"Boolean("+target+")")):continue
        yield from js(view,target+".scrollIntoView({block:'start'});true")
        if not d["open"]:
            yield from js(view,target+".querySelector(':scope > summary').click();true")
            yield 200
        assert (yield from js(view,target+"?.open")) is True, d
        yield from capture(win,name+"-disclosure-"+str(d["i"]).zfill(2))
        if not d["open"]:yield from js(view,target+".querySelector(':scope > summary').click();true")
        entry.setdefault("disclosure_captures",[]).append(d)
    expr="(()=>{const r=document.querySelector("+json.dumps(root)+");if(!r)return '[]';const nodes=[r,...r.querySelectorAll('*')].filter(e=>e.clientHeight>=80&&e.clientWidth>=100&&e.scrollHeight>e.clientHeight+30&&/auto|scroll/.test(getComputedStyle(e).overflowY)&&e.getClientRects().length);nodes.forEach((e,i)=>e.dataset.stage4Scroller=String(i));return JSON.stringify(nodes.map((e,i)=>({i,old:e.scrollTop,max:e.scrollHeight-e.clientHeight,view:e.clientHeight,label:e.className?.toString().slice(0,100)})));})()"
    scrollers=json.loads((yield from js(view,expr)))
    for sc in scrollers:
        target="document.querySelector('[data-stage4-scroller="+json.dumps(str(sc["i"]))+"]')"
        # Capture up to four positions per nested region. Long data catalogs
        # are sampled, never represented as exhaustive row-by-row screenshots.
        n=min(4,max(1,(sc["max"]+sc["view"]-1)//sc["view"]))
        try:
            for j in range(1,n+1):
                fraction=j/n
                yield from js(view,target+".scrollIntoView({block:'nearest'});true")
                # Lazy sprite/image batches and virtual lists change scrollHeight
                # after the first scroll. Re-measure and seek the same fraction
                # of the live extent, rather than asserting against stale pixels.
                samples=[]
                # Item grids deliberately append more rows when their
                # IntersectionObserver sentinel approaches the viewport. A
                # six-attempt cap cannot reach the end of 2,090 bundled items.
                # For the final viewport, require both real bottom geometry
                # AND exhaustion of that explicit incremental-render sentinel.
                probe="(()=>{const e="+target+";return JSON.stringify(e?{max:e.scrollHeight-e.clientHeight,view:e.clientHeight,offset:e.scrollTop,pending:!!e.querySelector('.item-grid .more-sentinel'),items:e.querySelectorAll('.item-grid .item-tile').length}:null);})()"
                first=json.loads((yield from js(view,probe)))
                assert first is not None,(name,sc,"scroll region disappeared")
                incremental=fraction==1 and first["pending"]
                deadline=time.monotonic()+(60 if incremental else 10)
                stable=0
                for attempt in range(64 if incremental else 8):
                    live=json.loads((yield from js(view,probe)))
                    assert live is not None,(name,sc,"scroll region disappeared")
                    wanted=round(live["max"]*fraction)
                    yield from js(view,target+".scrollTop="+str(wanted)+";true")
                    yield 450
                    actual=json.loads((yield from js(view,probe)))
                    assert actual is not None,(name,sc,"scroll region disappeared")
                    samples.append({"requested":wanted,**actual})
                    matched=abs(actual["offset"]-round(actual["max"]*fraction))<=3
                    if matched and (fraction!=1 or not actual["pending"]):
                        stable=stable+1 if actual["max"]==live["max"] else 0
                        if stable>=2 or fraction!=1:break
                    else:stable=0
                    if time.monotonic()>deadline:raise AssertionError((name,sc,"scroll deadline",fraction,samples))
                else:raise AssertionError((name,sc,"did not reach live scroll fraction",fraction,samples))
                if incremental:
                    assert actual["items"]>=first["items"] and not actual["pending"],(name,first,actual)
                    entry["actions"].append("incremental Item Library reached final bottom; "+str(actual["items"])+" rendered entries; no remaining batch sentinel")
                yield from capture(win,name+"-nested-"+str(sc["i"]).zfill(2)+"-"+str(j))
                entry.setdefault("nested_captures",[]).append({"region":sc["label"],"fraction":fraction,"offset":actual["offset"],"max":actual["max"],"attempts":samples})
        finally:
            yield from js(view,"(()=>{const e="+target+";if(e)e.scrollTop="+str(sc["old"])+";return true;})()")
    yield from js(view,"document.querySelectorAll('[data-stage4-disclosure],[data-stage4-scroller]').forEach(e=>{delete e.dataset.stage4Disclosure;delete e.dataset.stage4Scroller;});true")

def exercise_main(ctx,shell,route,js,ready,capture,entry):
    view=shell.main.view
    root=".settings-section-body"
    async_note="verified UI preference persisted; not a full restart check"
    def persisted(key,value):
        deadline=time.monotonic()+10
        while ctx.settings.get(key)!=value:
            if time.monotonic()>deadline:raise RuntimeError(f"{key}: expected {value!r}, got {ctx.settings.get(key)!r}")
            yield 100
    def select_target(selector,index=0):
        return "document.querySelectorAll("+json.dumps(selector)+")["+str(index)+"]"
    def fill(selector,value,event="input",index=0):
        t=select_target(selector,index)
        yield from ready(view,t)
        yield from js(view,t+".scrollIntoView({block:'center'});"+t+".value="+json.dumps(str(value))+";"+t+".dispatchEvent(new Event("+json.dumps(event)+",{bubbles:true}));true")
    def click(selector,index=0):
        t=select_target(selector,index)
        yield from ready(view,t+" && !"+t+".disabled")
        yield from js(view,t+".scrollIntoView({block:'center'});"+t+".click();true")
    def toggle(key,selector,index=0):
        old=ctx.settings.get(key)
        for val in (not old,bool(old)):
            yield from click(selector,index)
            yield from persisted(key,val)
            yield from ready(view,select_target(selector,index)+".checked==="+str(val).lower())
            yield from capture(shell.main,"stage4-"+key.replace(".","-")+"-"+str(val).lower())
            entry["actions"].append(key+" "+str(val)+" — "+async_note)
    if route=="#/settings/appearance":
        ids=json.loads((yield from js(view,"JSON.stringify([...document.querySelectorAll('.theme-card[data-theme]')].map(e=>e.dataset.theme))")))
        original=ctx.settings.get("appearance.theme_id") or "companion"
        assert len(ids)>=6,ids
        for id in [i for i in ids if i!=original]+[original]:
            selector=".theme-card[data-theme="+json.dumps(id)+"]"
            yield from click(selector)
            yield from persisted("appearance.theme_id",id)
            yield from ready(view,select_target(selector)+".getAttribute('aria-pressed')==='true'")
            yield from capture(shell.main,"stage4-theme-"+id)
            entry["actions"].append("select actual theme "+id+" and verify persisted theme ID")
    elif route=="#/settings/home":
        original=list(ctx.settings.get("home.sections"))
        ids=json.loads((yield from js(view,"JSON.stringify([...document.querySelectorAll('.home-order-row')].map(e=>e.dataset.section))")))
        for key in ids:
            selector=".home-order-row[data-section="+json.dumps(key)+"] input"
            before=list(ctx.settings.get("home.sections"))
            # Restore exact ordering via the native Move up/down controls
            # after toggling an enabled card off and back on.
            for val in (key not in before,key in before):
                yield from ready(view,select_target(selector)+" && !"+select_target(selector)+".disabled")
                yield from click(selector)
                expected=list(ctx.settings.get("home.sections"))
                deadline=time.monotonic()+10
                while (key in ctx.settings.get("home.sections"))!=val:
                    if time.monotonic()>deadline:raise RuntimeError("Home toggle not saved: "+key)
                    yield 100
                yield from ready(view,select_target(selector)+".checked==="+str(val).lower()+" && !document.querySelector('.home-order[aria-busy=true]')")
                yield from capture(shell.main,"stage4-home-"+key+"-"+str(val).lower())
                entry["actions"].append("Home module "+key+" "+str(val)+" persisted")
            if key in before:
                while ctx.settings.get("home.sections").index(key)>before.index(key):
                    old_index=ctx.settings.get("home.sections").index(key)
                    yield from click(".home-order-row[data-section="+json.dumps(key)+"] button",0)
                    deadline=time.monotonic()+10
                    while ctx.settings.get("home.sections").index(key)!=old_index-1:
                        if time.monotonic()>deadline:raise RuntimeError("Home reorder failed: "+key)
                        yield 100
                    yield from ready(view,"!document.querySelector('.home-order[aria-busy=true]')")
                assert ctx.settings.get("home.sections")==before
        assert ctx.settings.get("home.sections")==original
        entry["actions"].append("every Home module toggled both states and original order restored via controls")
    elif route=="#/settings/startup":
        yield from toggle("app.restore_last_page",root+" input[type=checkbox]",1)
        yield from toggle("app.start_minimized",root+" input[type=checkbox]",3)
        original=ctx.settings.get("game.on_exit")
        for val in ("keep","minimize","quit",original):
            yield from fill(root+" select",val,"change")
            yield from persisted("game.on_exit",val)
            yield from capture(shell.main,"stage4-game-exit-"+val)
            entry["actions"].append("game exit preference "+val+" persisted without launching game")
        entry["gated"]=["OS autostart, watcher, launcher installation and actual game process"]
    elif route=="#/settings/shortcuts":
        yield from toggle("shortcuts.enabled",root+" input[type=checkbox]",0)
        yield from fill('input[aria-label="Search shortcuts"]',"Storyline")
        yield from ready(view,"document.querySelectorAll('.kb-row').length>0 && [...document.querySelectorAll('.kb-row')].every(e=>e.innerText.includes('Storyline'))")
        yield from capture(shell.main,"stage4-shortcuts-filtered")
        yield from fill('input[aria-label="Search shortcuts"]',"")
        entry["actions"].append("shortcut search narrows to Storyline actions")
        entry["gated"]=["Unsupported global shortcut toggle and OS shortcut registration"]
    elif route=="#/settings/sources":
        yield from toggle("live.current_include_catchup",root+" input[type=checkbox]",0)
        old=ctx.settings.get("live.swarm_estimate_minutes")
        for val in (25,old):
            yield from fill('input[aria-label="Swarm duration estimate in minutes"]',val,"change")
            yield from persisted("live.swarm_estimate_minutes",val)
            yield from capture(shell.main,"stage4-swarm-estimate-"+str(val))
        entry["actions"].append("Swarm duration setting changed and restored")
        entry["gated"]=["Live connection and automatic polling require explicit provider fixture"]
    elif route=="#/settings/backup":
        old=ctx.settings.get("backup.auto_hours")
        for val in (6,12,24,72,168,0,old):
            yield from fill('select[aria-label="Automatic backups"]',val,"change")
            yield from persisted("backup.auto_hours",val)
            yield from capture(shell.main,"stage4-backup-hours-"+str(val))
        entry["actions"].append("all automatic backup frequency settings persisted and restored")
    elif route=="#/settings/notifications":
        # Select by semantic setting key, not by stale numeric position.
        # Include the five Phenomena type switches introduced before quiet mode.
        keys = ["notify.phenomena." + kind for kind in ("grass", "water", "dust", "shadow", "unknown")]
        for key in (*keys, "notify.quiet", "notify.toast_art"):
            selector = root + " .switch[data-notify-key=" + json.dumps(key) + "] input[type=checkbox]"
            yield from ready(view, "document.querySelectorAll(" + json.dumps(selector) + ").length===1")
            yield from toggle(key, selector)
    elif route=="#/tools/stats":
        yield from fill('input[aria-label="Species"]',"Pikachu","change")
        yield from ready(view,"document.querySelector('#main table tbody tr td')")
        # Level 50 Pikachu with 31 HP IV and no EV has 110 HP.
        first="#main table tbody tr:first-child td:first-of-type"
        yield from ready(view,"document.querySelector("+json.dumps(first)+")?.textContent.trim()==='110'")
        yield from fill('input[aria-label="HP EVs"]',252)
        yield from ready(view,"document.querySelector("+json.dumps(first)+")?.textContent.trim()==='142'")
        yield from capture(shell.main,"stage4-stats-pikachu-252hp")
        yield from fill('input[aria-label="HP EVs"]',0)
        yield from ready(view,"document.querySelector("+json.dumps(first)+")?.textContent.trim()==='110'")
        entry["actions"].append("Pikachu level 50 HP changes 110 → 142 → 110 for 0/252/0 EV")
    elif route=="#/tools/ev":
        yield from ready(view,"document.querySelector('#main table tbody tr td:nth-child(3)')")
        exp="Number(document.querySelector('#main table tbody tr td:nth-child(3)').textContent)"
        before=yield from js(view,exp)
        yield from click("#main input[type=checkbox]")
        assert (yield from js(view,exp))==before*2
        yield from capture(shell.main,"stage4-ev-macho-on")
        yield from click("#main input[type=checkbox]")
        assert (yield from js(view,exp))==before
        entry["actions"].append("Macho Brace doubles EVs per battle and restores original yield")
    elif route=="#/tools/catch":
        yield from fill('input[aria-label="Species"]',"Pikachu","change")
        yield from ready(view,"document.querySelector('#main table tbody tr td:nth-child(3)')")
        # Rows are sorted by capture probability; the first row can be
        # guaranteed both before and after the edit. Follow the same named ball.
        exp="([...document.querySelectorAll('#main table tbody tr')].find(r=>r.cells[0].textContent.trim()==='Poké Ball')?.cells[2].textContent.trim())"
        yield from ready(view,exp)
        before=yield from js(view,exp)
        yield from fill('input[aria-label="HP remaining"]',10)
        yield from ready(view,exp+" && "+exp+"!=="+json.dumps(before))
        after=yield from js(view,exp)
        assert float(after.split("%")[0])>float(before.split("%")[0]),(before,after)
        yield from capture(shell.main,"stage4-catch-low-hp")
        yield from fill("#main select","sleep","change")
        yield from ready(view,"document.querySelector('#main table') && document.querySelector('#main select').value==='sleep' && /sleep/i.test(document.querySelector('#main .grid-2 > .card:last-child').innerText)")
        yield from capture(shell.main,"stage4-catch-sleep")
        entry["actions"].append("low HP changes capture result; sleep status selected")
    elif route=="#/tools/breeding":
        yield from js(view,"location.hash='#/tools/breeding?tab=plan&plan=__new';true")
        yield from ready(view,"document.querySelector('input[aria-label=\"Target species\"]')")
        yield from fill('input[aria-label="Target species"]',"Pikachu","change")
        yield from ready(view,"document.querySelector('.tree-node .lbl')")
        yield from fill('#breeding-plan-name',"QA Pikachu breeding")
        yield from fill('select[aria-label="Nature"]',"Timid","change")
        yield from ready(view,"document.querySelector('.tree-node .lbl')?.innerText.includes('Timid')")
        yield from capture(shell.main,"stage4-breeding-plan-timid")
        yield from js(view,"[...document.querySelectorAll('#main button')].find(e=>e.innerText.trim()==='Save plan').click();true")
        deadline=time.monotonic()+10
        while not any(x["name"]=="QA Pikachu breeding" and x["data"]["species"]==25 and x["data"]["nature"]=="Timid" for x in ctx.storage.list_documents("breeding_plan")):
            if time.monotonic()>deadline:raise RuntimeError("breeding plan not saved")
            yield 100
        entry["actions"].append("create, calculate and save isolated Pikachu Timid breeding plan")
        yield from js(view,"location.hash='#/tools/breeding?tab=preview';true")
        yield from ready(view,"document.querySelectorAll('.parent-card').length===2 && document.querySelector('.offspring-card')")
    elif route=="#/tools/items":
        yield from fill('input[aria-label="Search items"]',"Potion")
        yield from ready(view,"document.querySelectorAll('.item-tile').length>0 && [...document.querySelectorAll('.item-tile')].every(e=>e.title.toLowerCase().includes('potion'))")
        yield from click(".item-tile")
        yield from ready(view,"document.querySelector('.item-desc')")
        yield from capture(shell.main,"stage4-item-search-detail")
        entry["actions"].append("filter item library and open matching detail")
    elif route=="#/tools/locations":
        yield from fill('input[aria-label="Search locations"]',"Pallet")
        yield from ready(view,"document.querySelectorAll('.loc-card').length===1 && document.querySelector('.loc-card-name').innerText.includes('Pallet')")
        yield from click(".loc-card")
        yield from ready(view,"document.querySelector('.loc-detail')")
        yield from capture(shell.main,"stage4-location-pallet")
        entry["actions"].append("search Pallet Town and open matching location")
