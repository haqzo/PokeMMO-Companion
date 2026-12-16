// Single slim native toolbar. No separate provider or game process access.
import {phenomenonType} from './pages/community.js';
import {h,mount,icon,get,post,on,setting,relTime} from './core.js';
import {t,uiLabel} from './i18n.js';
import {POPOUT_TOOLS} from './shell.js';
import {gameClock,pad,hms,activeReports,timeLeft,shouldRotateReports} from './workspace-time.js';
import {animatedIn} from './sprites.js';

import {newsText} from './news-copy.js';
import {currentEvents,countdown} from './event-clock.js';
import {watchMarket,marketPriceText,marketObservationText} from './market.js';
import {itemLabel} from './game-locale.js';
import {lang} from './i18n.js';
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
  const independent=()=>setting('window.workspace.separate_tools')!==false;
  const openOverview=()=>command('open_popout',{tool:'reports',mode:'standard',hash:'#/overview'});
  let compactLabels=false;
  const hoverLabels=()=>setting("window.workspace.toolbar_labels")==="hover"||compactLabels;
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
        const payload={tool:['events','market','phenomena'].includes(button.dataset.tool)?button.dataset.tool:'reports',report_label:button.dataset.hoverText,report_art:JSON.parse(button.dataset.hoverArt||'[]'),rect:[r.x,r.y,r.width,r.height]};
        sendHover(payload);
        const mid=button.dataset.message;
        if(mid&&button.dataset.photo==='true'){
          get('/api/live/phenomena/picture?thumb=1&id='+mid).then(()=>{
            if(hoverTarget===button&&hoverSent&&button.dataset.message===mid&&hoverBounds===boundsKey(button))sendHover({...payload,photo_id:mid});
          }).catch(()=>{});
        }
        return;
      }
      // A passive label is anchored to the button instead of expanding a flex
      // item. That keeps neighbouring shortcuts and the live/clock targets
      // stationary even when a report or layout refresh runs during hover.
      button.classList.add('ws-reveal-outside');hoverSent=true;
      sendHover({tool:button===settingsButton?'settings':button.classList.contains('ws-all-tools')?'all_tools':button.dataset.tool,rect:[r.x,r.y,r.width,r.height]});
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
  function liveLabel(button,label,images=[]){
    const artKey=JSON.stringify(images.filter(Boolean).slice(0,6));
    const changed=button.dataset.hoverArt!==artKey||button.dataset.hoverMessage!==button.dataset.message;
    if(button.dataset.message!=null)button.dataset.hoverMessage=button.dataset.message;
    button.dataset.hoverArt=artKey;
    button.dataset.hoverText=label;button.setAttribute('aria-label',label);
    if(changed&&hoverTarget===button&&hoverSent){clearHover();revealHover(button);}
  }
  const hoverStill=r=>r.species_icon||r.species_front||r.species_still?.url||null;
  let feedTool='reports',feedKey=null,feedRotated=0,feedDwell=5000,cycleFeed=0;
  const ticker=h('button',{class:'ws-callout',type:'button',dataset:{liveHover:'true'},onclick:()=>{
    if(feedTool==='phenomena')command('open_popout',{tool:'phenomena',mode:'standard',hash:'#/report/'+ticker.dataset.message});
    else if(independent())openOverview();
    else if(feedTool!=='reports')command('open_popout',{tool:feedTool});
    else if(selected)command('open_popout',{tool:'reports',mode:'standard',hash:'#/report/'+selected});
    else command('workspace_active');
  }});
  const art=h('span',{class:'ws-art'}),name=h('span',{class:'ws-name ellipsis'}),ring=h('span',{class:'ws-ring'},h('span'));
  const location=h('span',{class:'ws-location ellipsis'});
  const copy=h('span',{class:'ws-report-copy'},name,location);
  // The strip is a steady, elided label. Scrolling belongs to the passive
  // native hover reveal, never to the narrow toolbar or its geometry.
  function rollingText(node,value){
    if(node.textContent!==value)node.textContent=value;
    node.classList.remove('ws-rolling');
    return 5000;
  }
  mount(ticker,art,copy,ring);bindHover(ticker);
  ticker.addEventListener('keydown',e=>{
    if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();cycleFeed=e.key==='ArrowRight'?1:-1;tick();
  });
  const alphaCount=h('span',{class:'ws-alpha-count'}),swarmCount=h('span',{class:'ws-swarm-count'});
  const counts=h('button',{class:'ws-counts',type:'button',dataset:{liveHover:'true'},onclick:()=>independent()?openOverview():command('workspace_active')},alphaCount,swarmCount);
  bindHover(counts);
  const railReports=h('div',{class:'ws-rail-reports',hidden:true,role:'group','aria-label':t('ui.alpha_swarm_reports')});
  const railNodes=new Map();
  railReports.addEventListener('wheel',e=>{
    if(vertical()||railReports.scrollWidth<=railReports.clientWidth||Math.abs(e.deltaX)>=Math.abs(e.deltaY))return;
    railReports.scrollLeft+=e.deltaY;e.preventDefault();
  },{passive:false});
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
  function updateRail(rows,now,healthy,info,showExtra=false){
    const visible=rows.length>0&&(independent()||(vertical()&&!labels())||(!vertical()&&setting('window.workspace.live_glance')&&root.clientWidth>=600));
    const wasHidden=railReports.hidden;
    railReports.hidden=!visible;
    ticker.hidden=!independent()&&visible&&!showExtra;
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
      b.dataset.remaining=left.seconds>=60?Math.ceil(left.seconds/60)+'m':'<1m';
      liveLabel(b,reportTitle(r,left,healthy,info),[hoverStill(r)]);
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
    const visible=!!timer&&(vertical()||root.clientWidth>=630||setting("window.workspace.horizontal_auto_width"))&&setting("window.workspace.timer_activity")!==false;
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
      const r=clockBox.getBoundingClientRect(), key=[r.x,r.y,r.width,r.height].map(Math.round).join(',')+'|'+(bar.dataset.compactHeight||'')+'|'+(bar.dataset.recommendedWidth||'')+'|'+(bar.dataset.recommendedMode||'');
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
    const preferredPins=Math.min(shortcuts.length,Math.max(0,Math.min(10,Number(setting('window.workspace.horizontal_shortcut_target')??6))));
    // Measure unconstrained localized text rather than the clipped current label.
    const measure=(node)=>{
      if(!node)return 0;
      const style=getComputedStyle(node),probe=h('span',{style:{position:'absolute',visibility:'hidden',whiteSpace:'nowrap',font:style.font,width:'max-content'}},node.textContent);
      document.body.append(probe);
      const width=probe.getBoundingClientRect().width;probe.remove();return width;
    };
    const mode=setting('window.workspace.toolbar_labels')||'icons';
    const barStyle=getComputedStyle(bar),gap=parseFloat(barStyle.columnGap)||2;
    const inset=(parseFloat(barStyle.paddingLeft)||0)+(parseFloat(barStyle.paddingRight)||0);
    const buttonSize=Math.max(24,controls.lastElementChild?.getBoundingClientRect().height||24);
    const buttonWidth=node=>labels()&&node.querySelector('.ws-tool-label')?buttonSize+measure(node.querySelector('.ws-tool-label'))+12:buttonSize;
    const pins=shortcuts.slice(0,preferredPins);
    const others=[...bar.children].filter(e=>e!==controls&&e!==status&&!e.hidden);
    let recommended;
    if(vertical()){
      recommended=Math.max(44,buttonSize+inset+14);
      if(labels())recommended=Math.max(120,recommended,...shortcuts.map(buttonWidth),buttonWidth(controls.lastElementChild),...others.filter(e=>e.querySelector('.ws-tool-label')).map(buttonWidth),measure(next)+inset+16);
    }else{
      const live=Number(setting('window.workspace.horizontal_live_width')||260)+(!railReports.hidden&&independent()?railReports.getBoundingClientRect().width+4:0);
      recommended=Math.max(380,inset+pins.reduce((n,node)=>n+buttonWidth(node)+gap,0)+buttonWidth(controls.lastElementChild)+
        others.reduce((n,node)=>n+(node.querySelector('.ws-tool-label')?buttonWidth(node):Math.max(buttonSize,node.getBoundingClientRect().width,node.scrollWidth))+gap,0)+live+gap*4);
    }
    bar.dataset.recommendedWidth=String(Math.ceil(recommended));
    bar.dataset.recommendedMode=(vertical()?'vertical':'horizontal')+':'+mode;
    if(vertical()){
      const siblings=[...bar.children].filter(e=>e!==controls&&!e.hidden);
      const gap=parseFloat(getComputedStyle(bar).rowGap)||2;
      const style=getComputedStyle(bar);
      const reserve=siblings.reduce((n,e)=>n+e.getBoundingClientRect().height,0)+gap*(siblings.length+1)+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
      const rowHeight=(controls.lastElementChild?.getBoundingClientRect().height||24)+(parseFloat(getComputedStyle(controls).rowGap)||2);
      const desired=Number(setting('window.workspace.live_divider'))||0;
      const before=[pageButton,timerActivity].filter(e=>!e.hidden).reduce((n,e)=>n+e.getBoundingClientRect().height+gap,0)+parseFloat(style.paddingTop)+gap;
      const available=Math.max(0,root.clientHeight-reserve);
      const budget=desired?Math.min(available,Math.max(rowHeight,root.clientHeight*desired/100-before)):available;
      count=Math.min(preferredPins,Math.max(0,Math.floor(budget/rowHeight)-1));
    }else{
      // Measure real candidates, allowing the flexible live strip to shrink.
      // Keep several useful pins instead of reserving its maximum width first.
      bar.style.setProperty('--ws-live-preferred',Number(setting('window.workspace.horizontal_live_width')||170)+'px');
      bar.style.setProperty('--ws-report-space',independent()&&!railReports.hidden?Math.ceil(railReports.getBoundingClientRect().width+4)+'px':'0px');
      const siblings=[...bar.children].filter(e=>e!==controls&&!e.hidden);
      const required=[controls.lastElementChild,...siblings].filter(Boolean);
      const target=preferredPins;
      const preferred=Number(setting('window.workspace.horizontal_live_width')||170)+(!railReports.hidden&&independent()?railReports.getBoundingClientRect().width+4:0);
      function fitHorizontal(withLabels){
        const display=withLabels?'flex':'grid';
        let fallback=null;
        for(let n=preferredPins;n>=0;n--){
          shortcuts.forEach((b,i)=>b.style.display=i<n?display:'none');
          const bounds=bar.getBoundingClientRect();
          const fits=bar.scrollWidth<=bar.clientWidth+1&&[...shortcuts.slice(0,n),...required].every(e=>{
            const r=e.getBoundingClientRect();return r.width>0&&r.left>=bounds.left-1&&r.right<=bounds.right+1;
          });
          // Reserve the countdown ring even on an idle ticker so active reports
          // do not unexpectedly displace the pinned shortcuts.
          const readable=ticker.hidden||name.getBoundingClientRect().width>=(independent()? (root.clientWidth>=430?42:30):35+(ring.hidden?22:0));
          if(fits&&readable){
            if(fallback===null)fallback=n;
            // At least the preferred number of pins before allocating spare
            // width to the ticker; every remaining pixel is used by the strip.
            if(!independent()||n<=target||status.getBoundingClientRect().width>=preferred)return n;
          }
        }
        // The narrowest scaled display may not fit every persistent control.
        // Leave the overflow reachable, rather than forcing clipped buttons.
        return fallback??-1;
      }
      count=fitHorizontal(labels());
      if(labels()&&(count<0||(count===0&&target>0))){
        compactLabels=true;bar.classList.add('ws-compact-labels');
        count=fitHorizontal(false);
      }
      count=Math.max(0,count);
    }
    shortcuts.forEach((b,i)=>{b.style.display=i<count?(labels()&&!compactLabels?'flex':'grid'):'none';});
    // Native labels and browser tooltips must not compete with one another.
    for(const b of [...shortcuts,controls.lastElementChild,settingsButton]){
      if(toolReveal(b))b.removeAttribute('title');
      else b.title=b.getAttribute('aria-label')||'';
    }
    if(vertical()){
      const desired=Number(setting('window.workspace.live_divider'))||0;
      // Natural length uses all pinned rows, even when the previous viewport
      // hid some. It does not depend on hover, flex auto-margins or current height.
      const auto=setting('window.workspace.vertical_auto_fit')!==false&&!desired;
      if(auto){
        const style=getComputedStyle(bar),gap=parseFloat(style.rowGap)||2;
        const row=controls.lastElementChild?.getBoundingClientRect().height||24;
        const other=[...bar.children].filter(e=>e!==controls&&!e.hidden);
        const natural=(preferredPins+1)*row+preferredPins*(parseFloat(getComputedStyle(controls).rowGap)||2)+other.reduce((n,e)=>n+e.getBoundingClientRect().height,0)+gap*other.length+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
        bar.dataset.compactHeight=String(Math.ceil(natural));
      }else delete bar.dataset.compactHeight;
      if(desired){
        const style=getComputedStyle(bar),gap=parseFloat(style.rowGap)||2;
        const nodes=[...bar.children].filter(e=>!e.hidden);
        const used=nodes.reduce((n,e)=>n+e.getBoundingClientRect().height,0)+gap*(nodes.length-1)+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom);
        const current=status.getBoundingClientRect().top-bar.getBoundingClientRect().top+bar.scrollTop;
        status.style.marginTop=Math.max(0,Math.min(root.clientHeight-used,root.clientHeight*desired/100-current))+'px';
      }
    }
    if(!vertical())delete bar.dataset.compactHeight;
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
  let marketData=null,marketCatalog=[],marketOff=null,catalogRequest=0;
  const eventsEnabled=()=>setting('window.workspace.live_show_events')!==false;
  const marketEnabled=()=>setting('window.workspace.live_show_market')===true;
  async function refreshMarketCatalog(){
    if(!marketEnabled())return;
    const request=++catalogRequest;
    try{const data=await get('/api/items?lang='+lang());if(request===catalogRequest&&marketEnabled()){marketCatalog=(data.items||[]).filter(i=>i.fav&&i.category!=='placeholder');tick();}}catch(_){}
  }
  let phenomena=[],phRequest=0,phDeadline=0;
  async function refreshPhenomena(){
    const n=++phRequest;
    if(setting('window.workspace.live_show_phenomena')===false){phenomena=[];return;}
    try{
      const data=await get('/api/live/phenomena?view=home');
      if(n!==phRequest)return;
      phenomena=data.recent;
      phDeadline=Date.parse(data.source.last_success_at)+180000;
    }catch{if(n===phRequest)phenomena=[];}
    tick();
  }
  function syncSources(){
    refreshPhenomena();
    if(eventsEnabled()&&events===null){events=[];refreshEvents();}
    if(marketEnabled()&&!marketOff){marketOff=watchMarket(status,data=>{marketData=data;},{fetch:false});refreshMarketCatalog();}
    else if(!marketEnabled()&&marketOff){marketOff();marketOff=null;marketData=null;marketCatalog=[];catalogRequest++;}
  }
  function secondaryEntries(now){
    const entries=[];
    if(now<phDeadline)for(const r of phenomena){
      if(now-Date.parse(r.reported_at)>=3600000)continue;
      entries.push({key:'ph:'+r.message_id,tool:'phenomena',icon:'live',message:r.message_id,photo:!!r.image_url,
        name:[phenomenonType(r.phenomenon_type)||r.type,r.location].filter(Boolean).join(' · '),
        detail:relTime(r.reported_at)+' · Alphapedia',
        description:[r.notes,r.required_hms&&t('phenomena.source_hms')+': '+r.required_hms,r.description,r.publisher&&t('phenomena.published_by',{name:r.publisher}),t('community.no_phenomenon_timer')].filter(Boolean).join(' · '),
        sprites:r.possible_species?.map(p=>p.icon)||[]});
    }
    if(eventsEnabled())for(const e of currentEvents(events||[],now))entries.push({key:'event:'+e.id,tool:'events',icon:'calendar',name:newsText(e.title),detail:countdown(e,now)});
    if(marketEnabled()&&marketData?.status?.enabled)for(const i of marketCatalog){
      const p=marketData.items?.[String(i.id)],price=marketPriceText(p);
      if(price)entries.push({key:'market:'+i.id,tool:'market',icon:'market',name:itemLabel(i),detail:price+(p.observation_state==='stale'?' · '+t('market.old_short'):''),description:marketObservationText(p)+' · PokeMMO Hub',art:i.icon});
    }
    return entries;
  }
  async function refreshEvents(){
    const pinned=setting('window.workspace.toolbar')??defaultPinned;
    if(!pinned.includes('events')&&!eventsEnabled())return;
    const request=++eventRefresh;
    try{const n=await get('/api/news');if(request===eventRefresh){events=n.events||[];tick();}}catch(_){}
  }
  function drawTools(){
    const pinned=(setting('window.workspace.toolbar')??defaultPinned).filter(tool=>Object.hasOwn(POPOUT_TOOLS,tool));
    // Geometry/layout autosaves and bus events must not destroy the button
    // under the mouse, discard keyboard focus or cancel an active label.
    const key=JSON.stringify([pinned,vertical(),setting('window.workspace.toolbar_labels'),setting('app.language'),setting('window.workspace.separate_tools'),...pinned.map(tool=>setting('window.'+tool+'.toolbar_action'))]);
    if(key!==toolbarRenderKey){
      if(!pinned.includes('events')&&!eventsEnabled()){events=null;eventRefresh++;}
      clearHover();toolbarRenderKey=key;
      const allTools=btn('dots',t('workspace.all_tools'),'workspace_menu');
      allTools.classList.add('ws-all-tools');
      allTools.append(h('span',{class:'ws-tool-label'},t('workspace.all_tools')));
      bindHover(allTools);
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
      }),allTools);
    }
    controls.querySelectorAll('[data-tool]').forEach(b=>b.classList.toggle('on',activeTools.includes(b.dataset.tool)));
    collapse.setAttribute('aria-label',t(collapsed?'workspace.expand':'workspace.collapse'));
    collapse.title=collapse.getAttribute('aria-label');
    collapse.classList.toggle('expanded',!collapsed);
    fitTools();
  }
  const settingsButton=btn('gear',t('workspace.controls'),'workspace_controls');
  settingsButton.classList.add('ws-settings-button');
  const settingsLabel=h('span',{class:'ws-tool-label'},t('nav.settings'));
  settingsButton.append(settingsLabel);
  bindHover(settingsButton);
  const bar=h('div',{class:'ws-bar',role:'toolbar','aria-label':t('workspace.title')},controls,pageButton,timerActivity,status,clockBox,settingsButton,collapse);
  function updateOrientation(){settingsLabel.textContent=t('nav.settings');settingsButton.setAttribute('aria-label',t('workspace.controls'));const locked=!!setting('window.workspace.locked');settingsButton.dataset.locked=String(locked);settingsButton.title=t('workspace.controls')+' · '+t(locked?'qol.workspace_locked':'qol.workspace_unlocked');settingsButton.setAttribute('aria-description',t(locked?'qol.workspace_locked':'qol.workspace_unlocked'));bar.style.setProperty("--ws-size",String((Number(setting("window.workspace.toolbar_scale"))||115)/100));bar.classList.toggle('ws-unified-live',independent());bar.classList.toggle('ws-fit-vertical',vertical()&&setting('window.workspace.vertical_auto_fit')!==false&&!Number(setting('window.workspace.live_divider')));bar.classList.toggle("ws-vertical",vertical());bar.classList.toggle("ws-labels",labels());bar.classList.toggle("ws-hover-labels",hoverLabels());bar.setAttribute("aria-orientation",vertical()?"vertical":"horizontal");}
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
    const reportsEnabled=setting('window.workspace.live_show_reports')!==false;
    const rows=!reportsEnabled?[]:filter==='all'?allRows:allRows.filter(r=>r.kind===filter);
    const extras=secondaryEntries(now);
    glanceInfo=rows.length>0||extras.length>0||!timerActivity.hidden;syncGlance();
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
    const individual=independent()||(vertical()&&!labels())||(!vertical()&&setting('window.workspace.live_glance')&&root.clientWidth>=600);
    const reduceMotion=!!setting('appearance.reduced_motion')||(typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches);
    if(now-lastRotation>=feedDwell&&shouldRotateReports({individual,hover,focused:status.contains(document.activeElement),reduceMotion,count:rows.length,elapsed:now-lastRotation})){
      selected=rows[(rows.findIndex(r=>r.id===selected)+1)%rows.length].id;lastRotation=now;
    }
    const r=rows.find(x=>x.id===selected);
    const alpha=allRows.filter(x=>x.kind==='alpha').length,swarm=allRows.length-alpha;
    const healthy=snapshot?.source?.enabled&&snapshot?.source?.status==='connected'&&!failed;
    const info=!reportsEnabled?t('workspace.live_waiting'):failed?t('workspace.feed_unavailable'):!snapshot?.source?.enabled?t('workspace.feed_off'):healthy?t('workspace.live_monitoring'):t('workspace.feed_unavailable');
    const rail=vertical()&&!labels();
    alphaCount.title=t('workspace.alpha_count',{count:alpha});
    swarmCount.title=t('workspace.swarm_count',{count:swarm});
    const shortCounts=rail||(!vertical()&&root.clientWidth<=500);
    const countModeChanged=counts.dataset.short!==String(shortCounts);
    counts.dataset.short=String(shortCounts);
    alphaCount.textContent=shortCounts?'α'+alpha:alphaCount.title;
    swarmCount.textContent=shortCounts?'S'+swarm:swarmCount.title;
    const showCounts=reportsEnabled&&(!independent()||rows.length>0);
    const countsChanged=counts.hidden===showCounts||countModeChanged;
    counts.hidden=!showCounts;
    counts.dataset.alpha=String(alpha);counts.dataset.swarm=String(swarm);
    liveLabel(counts,t('workspace.counts',{alpha,swarm})+' · '+t('workspace.reported_only')+(healthy?'':' · '+info),allRows.map(hoverStill));
    status.classList.toggle('stale',!healthy);
    const showExtraInRail=rows.length>0&&extras.length>0&&(rail||extras.some(e=>e.tool==='phenomena'));
    const railChanged=updateRail(rows,now+offset,healthy,info,showExtraInRail);
    // Preserve simultaneous individual sprites and show a secondary feed icon in
    // the vertical rail. The wide optional horizontal glance keeps report priority.
    const choices=independent()?extras:individual&&rows.length?(showExtraInRail?extras:[{key:'reports'}]):[...(r?[{key:'reports'}]:[]),...extras];
    if(!choices.some(e=>e.key===feedKey)){feedKey=choices[0]?.key||null;feedRotated=now;}
    const rotate=now-feedRotated>=feedDwell&&shouldRotateReports({individual:false,hover,focused:status.contains(document.activeElement),reduceMotion,count:choices.length,elapsed:now-feedRotated});
    if((cycleFeed||rotate)&&choices.length>1){
      feedKey=choices[(choices.findIndex(e=>e.key===feedKey)+(cycleFeed||1)+choices.length)%choices.length].key;feedRotated=now;
    }
    cycleFeed=0;
    const extra=choices.find(e=>e.key===feedKey&&e.tool);
    ticker.dataset.message=extra?.message||'';
    ticker.dataset.photo=String(!!extra?.photo);
    feedTool=extra?.tool||'reports';ticker.dataset.tool=feedTool;
    if(independent()||!r||extra){
      const key=extra?.key||null;
      if(shown!==key||!art.firstElementChild){mount(art,extra?.art?h('img',{src:extra.art,class:'pixel',alt:''}):icon(extra?.icon||'live'));shown=key;delete art.dataset.art;}
      const hadRing=!ring.hidden;ring.hidden=true;
      const title=extra?.name||t(independent()?'workspace.live_overview':'workspace.live_sources');
      const detail=extra?.detail||(!reportsEnabled&&!eventsEnabled()&&!marketEnabled()?t('workspace.live_choose_sources'):info);
      const nameDwell=rollingText(name,title);name.removeAttribute('data-kind');location.hidden=false;
      feedDwell=Math.max(nameDwell,rollingText(location,detail));
      const activeSummary=independent()&&feedTool!=='phenomena'&&rows.length?rows.map(r=>(r.kind==='alpha'?'α ':'S ')+(r.species_name||r.title)+' ~'+hms(timeLeft(r,now+offset).seconds)).join(' · '):null;
      liveLabel(ticker,[title,detail,extra?.description,activeSummary,feedTool==='phenomena'?t('community.view_report'):independent()?t('workspace.live_overview_hint'):null,choices.length>1?t('workspace.live_cycle_keys'):null].filter(Boolean).join(' · '),extra?.sprites||(extra?.art?[extra.art]:activeSummary?rows.map(hoverStill):[]));
      if(hadRing||railChanged||countsChanged)fitTools();return;
    }
    shown=r.id;
    drawReportArt(art,r);
    const nameDwell=rollingText(name,r.species_name||r.title||'?');
    name.dataset.kind=r.kind;
    // Keep the species first; the secondary line is a compact location hint.
    location.hidden=!(r.location||r.region);feedDwell=Math.max(nameDwell,rollingText(location,r.location||r.region||''));
    const left=timeLeft(r,now+offset);
    const showRing=ring.hidden;
    ring.hidden=false;
    ring.style.setProperty('--remaining',String(left.fraction*360)+'deg');
    ring.dataset.urgency=left.urgency;
    ring.firstElementChild.textContent=left.seconds>=60?Math.ceil(left.seconds/60)+'m':'<1m';
    ring.title='~'+hms(left.seconds);
    liveLabel(ticker,reportTitle(r,left,healthy,info)+(choices.length>1?' · '+t('workspace.live_cycle_keys'):''),[hoverStill(r)]);
    if(showRing||railChanged||countsChanged)fitTools();
  }
  for(const event of ['live.report','live.source','live.community'])on(event,refresh);
  on('live.phenomena',refreshPhenomena);
  on('news',refreshEvents);
  on('items',refreshMarketCatalog);on('reference',refreshMarketCatalog);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();refreshEvents();}});
  document.addEventListener('settings-changed',e=>{updateOrientation();syncSources();if(Object.hasOwn(e.detail||{},'app.language'))refreshMarketCatalog();drawTools();tick();fitTools();});
  on("timers",refreshTimers);on("timers.done",refreshTimers);
  setInterval(tick,1000);setInterval(refresh,30000);setInterval(refreshTimers,30000);refreshTimers();syncSources();refresh();tick();
}
