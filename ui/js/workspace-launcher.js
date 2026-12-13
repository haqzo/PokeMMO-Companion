// Single slim native toolbar. No separate provider or game process access.
import {h,mount,icon,get,post,on,setting} from './core.js';
import {t,uiLabel} from './i18n.js';
import {POPOUT_TOOLS} from './shell.js';
import {gameClock,pad,hms,activeReports,timeLeft,shouldRotateReports} from './workspace-time.js';
import {animatedIn} from './sprites.js';

import {newsText} from './news-copy.js';
import {currentEvents,countdown} from './event-clock.js';
const defaultPinned=['pokedex','typechart','storyline','notes','timers','calculator'];
const toolIcons={events:'calendar',pokedex:'dex',typechart:'shield',storyline:'guides',notes:'note',timers:'clock',calculator:'calc',reports:'live',phenomena:'live',breeding:'egg',legendaries:'crown',cave:'crystal',natures:'leaf',items:'bag',market:'market',showcase:'sparkle',customguide:'guides',locations:'map',box:'box'};
const command=(action,extra={})=>post('/api/shell/command',{action,...extra}).catch(()=>{});
const previewTools=new Set(['timers','events','legendaries','cave','reports']);
export function startWorkspace(root){
  document.body.classList.add('workspace-launcher-body');
  let snapshot=null,offset=0,selected=null,lastRotation=0,hover=false,activeTools=[],collapsed=true,failed=false,refreshing=false;
  const controls=h('div',{class:'ws-tools'});
  const vertical=()=>setting("window.workspace.separate_tools")!==false&&setting("window.workspace.orientation")==="vertical";
  const labels=()=>setting("window.workspace.toolbar_labels")==="full";
  let compactLabels=false;
  const hoverLabels=()=>setting("window.workspace.toolbar_labels")==="hover"||(vertical()&&!labels())||compactLabels;
  function toolReveal(button){
    const label=button.querySelector('.ws-tool-label');
    return hoverLabels()||(labels()&&label&&label.clientWidth>0&&label.scrollWidth>label.clientWidth+1);
  }
  let hoverDelay=0,hoverTarget=null,hoverSent=false,hoverQueue=Promise.resolve(),hoverRevision=0,hoverBounds='';
  const boundsKey=button=>{const r=button.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round).join(',');};
  function sendHover(extra={}){
    const revision=++hoverRevision;
    // Do not send obsolete hover requests after a quick pointer or mode change.
    hoverQueue=hoverQueue.then(()=>revision===hoverRevision?command('workspace_hover_label',extra):undefined);
  }
  function clearHover(){
    clearTimeout(hoverDelay);
    if(hoverTarget)hoverTarget.classList.remove('ws-reveal-outside');
    hoverTarget=null;hoverBounds='';
    if(hoverSent){hoverSent=false;sendHover();}
  }
  function revealHover(button){
    const live=button.dataset.liveHover==='true';
    if(!live&&!toolReveal(button))return;
    if(hoverTarget===button)return;
    clearHover();hoverTarget=button;
    hoverDelay=setTimeout(()=>{
      if((!live&&!toolReveal(button))||hoverTarget!==button||!button.isConnected||!button.getClientRects().length)return;
      const r=button.getBoundingClientRect();hoverBounds=boundsKey(button);
      if(live){
        if(!button.dataset.hoverText)return;
        button.classList.add('ws-reveal-outside');hoverSent=true;
        sendHover({tool:button.dataset.tool==='events'?'events':'reports',report_label:button.dataset.hoverText,rect:[r.x,r.y,r.width,r.height]});return;
      }
      // A passive label is anchored to the button instead of expanding a flex
      // item. That keeps neighbouring shortcuts and the live/clock targets
      // stationary even when a report or layout refresh runs during hover.
      button.classList.add('ws-reveal-outside');hoverSent=true;
      sendHover({tool:button.dataset.tool,rect:[r.x,r.y,r.width,r.height]});
    },130);
  }
  function bindHover(button){
    button.addEventListener('pointerenter',()=>revealHover(button));
    button.addEventListener('pointermove',()=>{if(hoverTarget!==button)revealHover(button);});
    button.addEventListener('pointerleave',()=>{if(hoverTarget===button)clearHover();});
    button.addEventListener('focus',()=>{if(button.matches(':focus-visible'))revealHover(button);});
    button.addEventListener('blur',()=>{if(hoverTarget===button)clearHover();});
    button.addEventListener('click',clearHover);
  }
  function liveLabel(button,label){button.dataset.hoverText=label;button.setAttribute('aria-label',label);}
  const ticker=h('button',{class:'ws-callout',type:'button',dataset:{liveHover:'true'},onclick:()=>{
    if(selected)command('open_popout',{tool:'reports',mode:'standard',hash:'#/report/'+selected});
    else command('workspace_active');
  }});
  const art=h('span',{class:'ws-art'}),name=h('span',{class:'ws-name ellipsis'}),ring=h('span',{class:'ws-ring'},h('span'));
  const location=h('span',{class:'ws-location ellipsis'});
  const copy=h('span',{class:'ws-report-copy'},name,location);
  mount(ticker,art,copy,ring);bindHover(ticker);
  const alphaCount=h('span',{class:'ws-alpha-count'}),swarmCount=h('span',{class:'ws-swarm-count'});
  const counts=h('button',{class:'ws-counts',type:'button',dataset:{liveHover:'true'},onclick:()=>command('workspace_active')},alphaCount,swarmCount);
  bindHover(counts);
  const railReports=h('div',{class:'ws-rail-reports',hidden:true,role:'group','aria-label':t('ui.alpha_swarm_reports')});
  const railNodes=new Map();
  let pointerInside=false,glanceInfo=false;
  function syncGlance(){
    const enabled=!!setting('window.workspace.live_glance');
    bar.classList.toggle('ws-adaptive',enabled);
    bar.classList.toggle('ws-auto-divider',!Number(setting('window.workspace.live_divider')));
    const active=enabled&&!pointerInside&&!bar.contains(document.activeElement)&&glanceInfo;
    if(bar.classList.contains('ws-glance')!==active){bar.classList.toggle('ws-glance',active);fitTools();}
  }
  function reportArt(r){
    const still=r.species_icon||r.species_front||r.species_still?.url||null;
    return (!setting('appearance.reduced_motion')&&animatedIn('report_active')&&r.species_ani)||still;
  }
  function drawReportArt(container,r){
    const url=reportArt(r),fallback=r.species_icon||r.species_front||null;
    if(container.dataset.art===(url||''))return;
    container.dataset.art=url||'';
    if(!url){mount(container,icon('live'));return;}
    const img=h('img',{src:url,class:'pixel',alt:'',decoding:'async'});
    img.addEventListener('error',()=>{if(!img.isConnected)return;if(fallback&&img.getAttribute('src')!==fallback)img.src=fallback;else mount(container,icon('live'));});
    mount(container,img);
  }
  const status=h('div',{class:'ws-live',onmouseenter:()=>hover=true,onmouseleave:()=>hover=false},ticker,railReports,counts);
  function reportTitle(r,left,healthy,info){
    return (r.kind==='alpha'?t('ui.live_alpha'):t('ui.live_swarm'))+' · '+(r.species_name||r.title)+' · '+[r.region,r.location].filter(Boolean).join(' · ')+' · ~'+hms(left.seconds)+' · '+t('workspace.reported_only')+(healthy?'':' · '+info);
  }
  function updateRail(rows,now,healthy,info){
    const visible=rows.length>0&&((vertical()&&!labels())||(!vertical()&&setting('window.workspace.live_glance')&&root.clientWidth>=600));
    const wasHidden=railReports.hidden;
    railReports.hidden=!visible;
    ticker.hidden=visible;
    if(!visible){if(railNodes.size){if(hoverTarget&&railReports.contains(hoverTarget))clearHover();railNodes.clear();mount(railReports);}return wasHidden!==railReports.hidden;}
    let changed=wasHidden;
    const ids=new Set(rows.map(r=>r.id));
    for(const [id,b] of railNodes)if(!ids.has(id)){if(hoverTarget===b)clearHover();b.remove();railNodes.delete(id);changed=true;}
    // One stable, individually selectable sprite per active report. No carousel in icon rail.
    for(let i=0;i<rows.length;i++){
      const r=rows[i],left=timeLeft(r,now);
      let b=railNodes.get(r.id);
      if(!b){
        const sprite=h('span',{class:'ws-rail-sprite'});
        drawReportArt(sprite,r);
        b=h('button',{class:'ws-rail-report',type:'button',dataset:{reportId:r.id,kind:r.kind,liveHover:'true'},onclick:()=>command('open_popout',{tool:'reports',mode:'standard',hash:'#/report/'+r.id})},sprite);
        bindHover(b);railNodes.set(r.id,b);changed=true;
      }
      if(railReports.children[i]!==b){railReports.insertBefore(b,railReports.children[i]||null);changed=true;}
      drawReportArt(b.firstElementChild,r);
      b.dataset.kind=r.kind;
      b.style.setProperty('--remaining',String(left.fraction*360)+'deg');
      liveLabel(b,reportTitle(r,left,healthy,info));
    }
    return changed;
  }
  const phase=h('span',{class:'ws-phase'}),clock=h('strong',{class:'ws-time'}),season=h('span',{class:'ws-season'}),next=h('span',{class:'ws-next'});
  // Reserve the widest localized phase countdown, not the current second.
  // Hidden measurement text occupies the same grid cell, never a second row.
  const nextSizes=['morning','day','night'].map(key=>h('span',{class:'ws-next-size','aria-hidden':'true',dataset:{phase:key}}));
  const nextLine=h('div',{class:'ws-next-line'},next,...nextSizes);
  const clockBox=h('div',{class:'ws-clock'},h('div',{class:'ws-clock-line'},phase,clock,season),nextLine);
  const btn=(ico,label,action,extra={})=>h('button',{class:'ws-btn',type:'button',title:label,'aria-label':label,onclick:()=>command(action,extra)},icon(ico));
  let timers=[],timerSynced=performance.now(),timerPending=false;
  const timerName=h("span",{class:"ws-timer-name"}),timerTime=h("strong",{class:"ws-timer-time"});
  const timerActivity=h("button",{class:"ws-timer-activity",type:"button",hidden:true,onclick:()=>command(setting('window.workspace.separate_tools')?'workspace_preview':'open_popout',{tool:'timers'})},icon("clock"),h("span",{class:"ws-timer-copy"},timerName,timerTime));
  function updateTimer(){
    const running=timers.filter(t=>t.state==="running").map(t=>({...t,left:Math.max(0,t.remaining-(performance.now()-timerSynced)/1000)})).filter(t=>t.left>0).sort((a,b)=>a.left-b.left);
    const timer=running[0];
    const visible=!!timer&&(vertical()||root.clientWidth>=630)&&setting("window.workspace.timer_activity")!==false;
    if(timerActivity.hidden===visible){timerActivity.hidden=!visible;fitTools();}
    if(!timer)return;
    const sec=Math.ceil(timer.left), value=sec>=3600?hms(sec):Math.floor(sec/60)+":"+pad(sec%60);
    timerName.textContent=timer.name+(running.length>1?" +"+(running.length-1):"");
    timerTime.textContent=vertical()&&!labels()&&sec>=3600?Math.floor(sec/3600)+'h':value;
    timerActivity.title=t("workspace.running_timer",{name:timer.name,time:value});
    timerActivity.setAttribute("aria-label",timerActivity.title);
  }
  async function refreshTimers(){
    if(timerPending)return;
    timerPending=true;
    try{const data=await get("/api/timers");timers=data.timers||[];timerSynced=performance.now();}
    catch(_){timers=[];}finally{timerPending=false;updateTimer();}
  }
  const collapse=btn('down',t('workspace.collapse'),'workspace_collapse');
  // Initial state must be available even when native publish predates SSE.
  const storedPages=setting('window.workspace.pages')||{};
  let pages=storedPages.pages||[],activePage=storedPages.active||null;
  const pageButton=h('button',{class:'ws-btn ws-page-button',type:'button',hidden:true,onclick:()=>command('workspace_pages')});

  function drawPages(){
    const index=pages.findIndex(p=>p.id===activePage);
    pageButton.hidden=pages.length<2;
    pageButton.textContent=String(Math.max(0,index)+1);
    pageButton.title=t('workspace.pages')+(pages[index]?.name?' · '+pages[index].name:'');
    pageButton.setAttribute('aria-label',pageButton.title);

  }
  let lastClockRect='',layoutFrame=0;
  function syncDrag(){
    cancelAnimationFrame(layoutFrame);
    layoutFrame=requestAnimationFrame(()=>{
      const r=clockBox.getBoundingClientRect(), key=[r.x,r.y,r.width,r.height].map(Math.round).join(',');
      if(key!==lastClockRect){lastClockRect=key;command('workspace_toolbar_layout');}
    });
  }
  function fitTools(){
    // Measure the normal horizontal layout even when idle CSS hides shortcuts.
    // Restore the idle class synchronously, before paint. This also keeps full
    // translated label measurements meaningful while information-first is active.
    const idleHorizontal=!vertical()&&bar.classList.contains('ws-glance');
    if(idleHorizontal)bar.classList.remove('ws-glance');
    status.style.removeProperty('margin-top');
    const width=bar.clientWidth;
    const wasCompact=compactLabels;
    compactLabels=false;bar.classList.remove('ws-compact-labels');
    let count=0;
    const shortcuts=[...controls.querySelectorAll('[data-tool]')];
    if(vertical()){
      const siblings=[...bar.children].filter(e=>e!==controls&&!e.hidden);
      const gap=parseFloat(getComputedStyle(bar).rowGap)||2;
      const style=getComputedStyle(bar);
      const reserve=siblings.reduce((n,e)=>n+e.getBoundingClientRect().height,0)+gap*(siblings.length+1)+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
      const rowHeight=(controls.lastElementChild?.getBoundingClientRect().height||24)+2;
      const desired=Number(setting('window.workspace.live_divider'))||0;
      const before=[pageButton,timerActivity].filter(e=>!e.hidden).reduce((n,e)=>n+e.getBoundingClientRect().height+gap,0)+parseFloat(style.paddingTop)+gap;
      const available=Math.max(0,root.clientHeight-reserve);
      const budget=desired?Math.min(available,Math.max(rowHeight,root.clientHeight*desired/100-before)):available;
      count=Math.max(0,Math.floor(budget/rowHeight)-1);
    }else{
      // Use the real rendered widths instead of a fixed 320px guess. Reserve
      // the live strip at its normal maximum to avoid jumps on countdown ticks.
      const style=getComputedStyle(bar),gap=parseFloat(style.columnGap)||0;
      const siblings=[...bar.children].filter(e=>e!==controls&&!e.hidden);
      const reserve=siblings.reduce((n,e)=>{
        const max=e===status?parseFloat(getComputedStyle(e).maxWidth):NaN;
        return n+(Number.isFinite(max)?max:e.getBoundingClientRect().width);
      },0)+gap*siblings.length+parseFloat(style.paddingLeft)+parseFloat(style.paddingRight);
      const shortcutGap=parseFloat(getComputedStyle(controls).columnGap)||0;
      const overflow=controls.lastElementChild?.getBoundingClientRect().width||24;
      function fitHorizontal(withLabels){
        let left=width-reserve-overflow,n=0;
        const display=withLabels?'flex':'grid';
        shortcuts.forEach(b=>b.style.display=display);
        for(const b of shortcuts){
          left-=b.getBoundingClientRect().width+shortcutGap;
          if(left<0)break;
          n++;
        }
        // The preferred live-strip width is conservative. If it would leave
        // no pinned shortcut, try one in the actual layout (including labels).
        // Never clip the clock, timer, report name or overflow to force it.
        if(n===0&&shortcuts.length&&width>=335){
          shortcuts.forEach((b,i)=>{b.style.display=i===0?display:'none';});
          const bounds=bar.getBoundingClientRect();
          const required=[controls.lastElementChild,...siblings].filter(e=>e&&e.getClientRects().length);
          const fits=bar.scrollWidth<=bar.clientWidth+1&&required.every(e=>{
            const r=e.getBoundingClientRect();return r.width>0&&r.left>=bounds.left-1&&r.right<=bounds.right+1;
          });
          const readable=ticker.hidden||name.getBoundingClientRect().width>=35;
          if(readable&&fits)n=1;
        }
        return n;
      }
      count=fitHorizontal(labels());
      // Saved 380/430px launchers often cannot fit a translated full label.
      // Keep the user's mode and width, but show usable icons with passive
      // labels until there is room for at least one full labelled shortcut.
      if(labels()&&count===0&&shortcuts.length){
        compactLabels=true;bar.classList.add('ws-compact-labels');
        count=fitHorizontal(false);
      }
    }
    shortcuts.forEach((b,i)=>{b.style.display=i<count?(labels()&&!compactLabels?'flex':'grid'):'none';});
    // Native labels and browser tooltips must not compete with one another.
    for(const b of shortcuts){
      if(toolReveal(b))b.removeAttribute('title');
      else b.title=b.getAttribute('aria-label')||'';
    }
    if(vertical()){
      const desired=Number(setting('window.workspace.live_divider'))||0;
      if(desired){
        const style=getComputedStyle(bar),gap=parseFloat(style.rowGap)||2;
        const nodes=[...bar.children].filter(e=>!e.hidden);
        const used=nodes.reduce((n,e)=>n+e.getBoundingClientRect().height,0)+gap*(nodes.length-1)+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
        const current=status.getBoundingClientRect().top-bar.getBoundingClientRect().top+bar.scrollTop;
        status.style.marginTop=Math.max(0,Math.min(root.clientHeight-used,root.clientHeight*desired/100-current))+'px';
      }
    }
    if(idleHorizontal){
      status.style.setProperty('--ws-normal-live-width',status.getBoundingClientRect().width+'px');
      bar.classList.add('ws-glance');
    }
    if(hoverTarget&&(wasCompact!==compactLabels||!hoverTarget.getClientRects().length||
        (hoverBounds&&hoverBounds!==boundsKey(hoverTarget))))clearHover();
    syncDrag();
  }
  let toolbarRenderKey=null;
  let events=null,eventRefresh=0;
  async function refreshEvents(){
    const pinned=setting('window.workspace.toolbar')??defaultPinned;
    if(!pinned.includes('events'))return;
    const request=++eventRefresh;
    try{const n=await get('/api/news');if(request===eventRefresh){events=n.events||[];tick();}}catch(_){}
  }
  function drawTools(){
    const pinned=(setting('window.workspace.toolbar')??defaultPinned).filter(tool=>Object.hasOwn(POPOUT_TOOLS,tool));
    // Geometry/layout autosaves and bus events must not destroy the button
    // under the mouse, discard keyboard focus or cancel an active label.
    const key=JSON.stringify([pinned,vertical(),setting('window.workspace.toolbar_labels'),setting('app.language'),setting('window.workspace.separate_tools'),...pinned.map(tool=>setting('window.'+tool+'.toolbar_action'))]);
    if(key!==toolbarRenderKey){
      if(!pinned.includes('events')){events=null;eventRefresh++;}
      clearHover();toolbarRenderKey=key;
      mount(controls,pinned.map(tool=>{
      if(tool==='events' && !events){
        events=[];
        refreshEvents();
      }
      const def=POPOUT_TOOLS[tool];
      const label=def.i18n?t(def.i18n):uiLabel(def.title);
      const preview=setting('window.workspace.separate_tools')&&previewTools.has(tool)&&setting('window.'+tool+'.toolbar_action')==='preview';
      const b=btn(toolIcons[tool]||'tools',label+(preview?' · '+t('workspace.preview'):''),
        preview?'workspace_preview':'open_popout',{tool});
      if(previewTools.has(tool))b.addEventListener('contextmenu',e=>{e.preventDefault();command(preview?'open_popout':'workspace_preview',{tool});});
      b.append(h('span',{class:'ws-tool-label'},label));
      b.dataset.tool=tool;b.dataset.presentation=preview?'preview':'widget';b.classList.toggle('on',activeTools.includes(tool));
      if(hoverLabels())b.removeAttribute('title');
      bindHover(b);return b;
      }),btn('dots',t('workspace.all_tools'),'workspace_menu'));
    }
    controls.querySelectorAll('[data-tool]').forEach(b=>b.classList.toggle('on',activeTools.includes(b.dataset.tool)));
    collapse.setAttribute('aria-label',t(collapsed?'workspace.expand':'workspace.collapse'));
    collapse.title=collapse.getAttribute('aria-label');
    collapse.classList.toggle('expanded',!collapsed);
    fitTools();
  }
  const bar=h('div',{class:'ws-bar',role:'toolbar','aria-label':t('workspace.title')},controls,pageButton,timerActivity,status,clockBox,btn('gear',t('workspace.controls'),'workspace_controls'),collapse);
  function updateOrientation(){bar.classList.toggle("ws-vertical",vertical());bar.classList.toggle("ws-labels",labels());bar.classList.toggle("ws-hover-labels",hoverLabels());bar.setAttribute("aria-orientation",vertical()?"vertical":"horizontal");}
  mount(root,bar);
  bar.addEventListener('pointerenter',()=>{pointerInside=true;syncGlance();tick();});
  bar.addEventListener('pointerleave',()=>{pointerInside=false;syncGlance();tick();});
  bar.addEventListener('focusin',()=>{syncGlance();tick();});
  bar.addEventListener('focusout',()=>queueMicrotask(()=>{syncGlance();tick();}));
  updateOrientation();drawPages();drawTools();
  new ResizeObserver(()=>{drawPages();updateTimer();fitTools();}).observe(root);
  const geometryObserver=new ResizeObserver(()=>syncDrag());
  for(const node of bar.children)geometryObserver.observe(node);
  bar.addEventListener('scroll',()=>{clearHover();syncDrag();},{passive:true});
  bar.addEventListener('contextmenu',e=>{if(e.defaultPrevented)return;e.preventDefault();command('workspace_controls');});
  window.addEventListener('blur',()=>{clearHover();pointerInside=false;syncGlance();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)clearHover();});
  on('workspace.changed',d=>{activeTools=d?.tools||[];collapsed=d?.collapsed!==false;pages=d?.pages||[];activePage=d?.active_page;drawPages();drawTools();});
  async function refresh(){
    if(refreshing)return;
    refreshing=true;
    try{const data=await get('/api/live/current');snapshot=data;offset=Date.parse(data.now)-Date.now();failed=false;}
    catch(_){failed=true;}finally{refreshing=false;tick();}
  }
  let shown=null;
  function tick(){
    updateTimer();
    const now=Date.now(),g=gameClock(now),allRows=activeReports(snapshot,now+offset);
    const button=events&&controls.querySelector('[data-tool="events"]');
    if(button){
      const event=currentEvents(events,now)[0];
      const label=[t('nav.events'),event&&newsText(event.title),event&&countdown(event,now)].filter(Boolean).join(' · ');
      liveLabel(button,label);
      button.dataset.liveHover=String(!!event&&toolReveal(button));
      if(toolReveal(button))button.removeAttribute('title');
      else button.title=label;
    }
    const filter=setting('window.workspace.live_filter')||'all';
    const rows=filter==='all'?allRows:allRows.filter(r=>r.kind===filter);
    glanceInfo=rows.length>0||!timerActivity.hidden;syncGlance();
    clock.textContent=pad(g.hour)+':'+pad(g.minute);
    phase.textContent=g.phase==='night'?'☾':'☀';
    phase.dataset.phase=g.phase;
    season.textContent=({winter:'❄',spring:'✿',summer:'☀',autumn:'🍂'})[g.season];
    season.title=t('workspace.season_estimate',{season:t('workspace.'+g.season)});
    next.textContent=t('workspace.next_phase',{phase:t('workspace.'+g.next),time:hms(g.left)});
    for(const node of nextSizes){
      const sizeText=t('workspace.next_phase',{phase:t('workspace.'+node.dataset.phase),time:'88:88:88'});
      if(node.textContent!==sizeText)node.textContent=sizeText;
    }
    clockBox.title=clock.textContent+' · '+t('workspace.'+g.season)+' · '+next.textContent+' · '+t('workspace.clock_basis')+' · '+t('workspace.drag_clock');
    if(!rows.some(r=>r.id===selected)){selected=rows[0]?.id||null;lastRotation=now;}
    const individual=(vertical()&&!labels())||(!vertical()&&setting('window.workspace.live_glance')&&root.clientWidth>=600);
    const reduceMotion=!!setting('appearance.reduced_motion')||(typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches);
    if(shouldRotateReports({individual,hover,focused:status.contains(document.activeElement),reduceMotion,count:rows.length,elapsed:now-lastRotation})){
      selected=rows[(rows.findIndex(r=>r.id===selected)+1)%rows.length].id;lastRotation=now;
    }
    const r=rows.find(x=>x.id===selected);
    const alpha=allRows.filter(x=>x.kind==='alpha').length,swarm=allRows.length-alpha;
    const healthy=snapshot?.source?.enabled&&snapshot?.source?.status==='connected'&&!failed;
    const info=failed?t('workspace.feed_unavailable'):!snapshot?.source?.enabled?t('workspace.feed_off'):healthy?(filter==='all'?t('workspace.no_reports'):t('workspace.no_filtered_reports')):t('workspace.feed_unavailable');
    const rail=vertical()&&!labels();
    alphaCount.title=t('workspace.alpha_count',{count:alpha});
    swarmCount.title=t('workspace.swarm_count',{count:swarm});
    alphaCount.textContent=rail?'α'+alpha:alphaCount.title;
    swarmCount.textContent=rail?'S'+swarm:swarmCount.title;
    counts.dataset.alpha=String(alpha);counts.dataset.swarm=String(swarm);
    liveLabel(counts,t('workspace.counts',{alpha,swarm})+' · '+t('workspace.reported_only')+(healthy?'':' · '+info));
    status.classList.toggle('stale',!healthy);
    const railChanged=updateRail(rows,now+offset,healthy,info);
    if(!r){
      if(shown!==null||!art.firstElementChild){mount(art,icon('live'));shown=null;delete art.dataset.art;}
      const hadRing=!ring.hidden;
      name.textContent=info;name.removeAttribute('data-kind');location.textContent='';location.hidden=true;ring.hidden=true;liveLabel(ticker,info);
      if(hadRing||railChanged)fitTools();return;
    }
    shown=r.id;
    drawReportArt(art,r);
    name.textContent=r.species_name||r.title||'?';
    name.dataset.kind=r.kind;
    // Keep the species first; the secondary line is a compact location hint.
    location.textContent=r.location||r.region||'';
    location.hidden=!location.textContent;
    const left=timeLeft(r,now+offset);
    const showRing=ring.hidden;
    ring.hidden=false;
    ring.style.setProperty('--remaining',String(left.fraction*360)+'deg');
    ring.dataset.urgency=left.urgency;
    ring.firstElementChild.textContent=left.seconds>=60?Math.ceil(left.seconds/60)+'m':'<1m';
    ring.title='~'+hms(left.seconds);
    liveLabel(ticker,reportTitle(r,left,healthy,info));
    if(showRing||railChanged)fitTools();
  }
  for(const event of ['live.report','live.source','live.community'])on(event,refresh);
  on('news',refreshEvents);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();refreshEvents();}});
  document.addEventListener('settings-changed',()=>{updateOrientation();drawTools();tick();fitTools();});
  on("timers",refreshTimers);on("timers.done",refreshTimers);
  setInterval(tick,1000);setInterval(refresh,30000);setInterval(refreshTimers,30000);refreshTimers();refresh();tick();
}
