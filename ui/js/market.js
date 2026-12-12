// Shared local market snapshot. No direct frontend/provider requests.
import { h, mount, get, post, on, extLink, saveSettings, switchEl, toast } from './core.js';
import { t, number, locale } from './i18n.js';

const SOURCE='https://pokemmohub.com/';
const EMPTY={status:{enabled:false,state:'disabled'},items:{},mapping_count:0};
let snapshot=EMPTY, request=null, dirty=false, demand=null, subscriptions=[];
const listeners=new Set();

function publish(data) {
  snapshot=data;
  for(const entry of [...listeners]){
    if(!entry.host.isConnected){listeners.delete(entry);continue;}
    entry.paint(data);
  }
  if(!listeners.size)unsubscribe();
}
function unsubscribe(){subscriptions.forEach(off=>off());subscriptions=[];}
function reload(){
  if(request){dirty=true;return request;}
  request=get('/api/market/hub').then(data=>{publish(data);return data;})
    .catch(()=>{publish({...EMPTY,status:{enabled:snapshot.status.enabled,state:'unavailable'}});return snapshot;})
    .finally(()=>{request=null;if(dirty&&listeners.size){dirty=false;reload();}});
  return request;
}
function requestMarket(manual=false){
  if(demand)return demand;
  demand=post('/api/market/hub/refresh',{manual}).then(()=>reload()).finally(()=>{demand=null;});
  return demand;
}
function watch(host,paint,{fetch=true}={}){
  const entry={host,paint};
  listeners.add(entry);
  if(!subscriptions.length)subscriptions=[on('market.hub',reload),on('reference',reload)];
  paint(snapshot);
  reload().then(data=>{
    if(listeners.has(entry)&&host.isConnected&&fetch&&data.status.enabled)requestMarket().catch(()=>{});
  });
  return ()=>{listeners.delete(entry);if(!listeners.size)unsubscribe();};
}
const money=n=>'¥'+number(n);
const date=epoch=>epoch?new Intl.DateTimeFormat(locale(),{dateStyle:'medium',timeStyle:'short'}).format(new Date(epoch*1000)):t('market.unknown_time');
const stateText=status=>t('market.state_'+(status.state||'unavailable'));
function sourceLink(){return extLink(SOURCE,'PokeMMO Hub');}
function priceText(item){return item?.state==='price'&&Number.isSafeInteger(item.price)&&item.price>0?'≈ '+money(item.price):'';}
function observationText(item){
  if(!item)return t('market.unknown_time');
  return item.observed_at?t('market.observed',{date:date(item.observed_at)}):
    item.source_time?t('market.source_calendar',{date:item.source_time}):t('market.unknown_time');
}
function datedPriceText(item){
  const price=priceText(item);
  return price&&item.observation_state==='stale'?price+' · '+t('market.old_short'):price;
}
export function marketPriceSlot(id){
  const item=snapshot.status.enabled?snapshot.items[String(id)]:null;
  return h('span',{class:'it-market tiny muted',dataset:{marketItem:id},title:t('market.reference_hint')},datedPriceText(item));
}
function paintGrid(grid,data){
  grid.classList.toggle('hub-market-enabled',!!data.status.enabled);
  for(const slot of grid.querySelectorAll('[data-market-item]')){
    const item=data.status.enabled?data.items[slot.dataset.marketItem]:null;
    const value=datedPriceText(item);
    if(slot.textContent!==value)slot.textContent=value;
    slot.title=value?t('market.reference_hint')+' · '+observationText(item):'';
    const tile=slot.closest('.item-tile');
    if(tile){
      const label=tile.dataset.marketBaseLabel||(tile.dataset.marketBaseLabel=tile.getAttribute('aria-label')||tile.title);
      tile.setAttribute('aria-label',label+(value?' · '+value+' · '+observationText(item):''));
    }
  }
}
export function marketListHeader(grid,{connect,openMarket,compact=false}={}){
  const node=h('div',{class:'hub-list-status row wrap small muted',hidden:true});
  return {node,bind:()=>watch(node,data=>{
    paintGrid(grid,data);
    node.hidden=!data.status.enabled&&(compact||!connect)&&!openMarket;
    if(!data.status.enabled){
      mount(node,connect&&!compact?h('button',{class:'btn ghost small',onclick:connect},t('market.enable_hint')):null,openMarket?h('button',{class:'btn ghost small',onclick:openMarket},t('market.hub_title')):null);
      return;
    }
    mount(node,h('span',null,t('market.title'),' · ',stateText(data.status)),h('span',{class:'grow'}),openMarket?h('button',{class:'btn ghost small',onclick:openMarket},t('market.hub_title')):null,sourceLink());
  })};
}
export function itemMarketCard(item,{compact=false,popout=false}={}){
  const price=h('strong',{class:'hub-price','aria-live':'polite'});
  const observation=h('div',{class:'tiny muted hub-observation'});
  const units=h('strong',{class:'hub-stat-value'},'—'), listings=h('strong',{class:'hub-stat-value'},'—');
  const supply=h('div',{class:'hub-supply hub-stat-grid'},
    h('div',{class:'hub-stat'},h('span',{class:'tiny muted'},t('market.units_label')),units),
    h('div',{class:'hub-stat'},h('span',{class:'tiny muted'},t('market.listings_label')),listings));
  const qty=h('input',{class:'input hub-estimate-qty',type:'number',min:0,max:999999,step:1,value:item.qty??1,
    'aria-label':t('market.estimate_qty')});
  const total=h('strong',{class:'hub-estimate-total','aria-live':'polite'},'—');
  const estimateBody=h('div',{class:'stack tight'},h('div',{class:'row wrap'},h('span',{class:'small'},t('market.estimate_qty')),qty),
    h('div',{class:'row wrap'},h('span',{class:'grow small muted'},t('market.estimate_total')),total),
    h('div',{class:'tiny muted'},t('market.estimate_note')));
  const estimate=compact?null:popout?h('details',{class:'hub-estimate'},h('summary',{class:'small'},t('market.estimate_total')),estimateBody):
    h('div',{class:'hub-estimate stack tight'},estimateBody);
  const node=h('section',{class:'card summary-card hub-market stack tight',hidden:true,dataset:{summarySection:'market'}},
    h('div',{class:'row wrap'},h('h3',{class:'grow'},t('market.title')),sourceLink()),
    h('div',{class:'hub-stat hub-main-price'},h('span',{class:'tiny muted'},t('market.price_label')),price,observation),
    supply,estimate,h('div',{class:'tiny muted'},t('market.disclaimer')));
  let current=null;
  function calc(){
    const n=qty.valueAsNumber;
    total.textContent=current?.state==='price'&&Number.isSafeInteger(current.price)&&Number.isSafeInteger(n)&&n>=0&&n<=999999
      ?money(BigInt(current.price)*BigInt(n)):'—';
  }
  qty.addEventListener('input',calc);
  return {node,bind:()=>watch(node,data=>{
    node.hidden=!data.status.enabled;
    current=data.status.enabled?data.items[String(item.id)]:null;
    const value=priceText(current);
    price.textContent=value||t('market.item_'+(data.status.checking&&!value?'checking':data.status.state==='unavailable'&&!data.status.provider_rows?'not_observed':current?.state||'unmapped'));
    const times=[];
    if(value){
      times.push(observationText(current));
      if(current.observation_state==='stale')times.push(t('market.old_observation'));
      if(data.status.cached)times.push(t('market.state_cached'));
    }else if(data.mapping_error)times.push(t('market.mapping_unavailable'));
    observation.textContent=times.join(' · ');
    observation.hidden=!times.length;
    units.textContent=current?.quantity!=null?t('market.units',{n:number(current.quantity)}):'—';
    listings.textContent=current?.listings!=null?t('market.listings',{n:number(current.listings)}):'—';
    supply.hidden=!current||compact;
    if(estimate)estimate.hidden=!value;
    calc();
  })};
}
export function marketConnection({setup=false,onStatus}={}){
  const status=h('div',{class:'small hub-connection-status','aria-live':'polite'});
  const detail=h('div',{class:'tiny muted hub-connection-detail'});
  const toggle=switchEl(false,async value=>{
    input.disabled=true;
    try{
      await saveSettings({'market.hub.enabled':value});
      if(value)await requestMarket();
      else await reload();
    }catch{toast(t('market.action_failed'),{kind:'warn'});await reload();}
    finally{input.disabled=false;}
  },t('market.enable'));
  const input=toggle.querySelector('input');
  input.setAttribute('aria-label',t('market.enable'));
  const refresh=h('button',{class:'btn small',onclick:async()=>{
    refresh.disabled=true;
    try{await requestMarket(true);}catch{toast(t('market.action_failed'),{kind:'warn'});}
    finally{refresh.disabled=!snapshot.status.can_refresh;}
  }},t('market.refresh'));
  const clear=h('button',{class:'btn ghost small',onclick:async()=>{
    try{await post('/api/market/hub/clear');await reload();}catch{toast(t('market.action_failed'),{kind:'warn'});}
  }},t('market.clear'));
  const controls=h('div',{class:'stack tight'},toggle,status,detail,setup?null:h('div',{class:'row wrap'},refresh,clear));
  const node=setup?h('div',{class:'stack tight hub-connection',dataset:{welcomeHub:'1'}},controls,sourceLink()):
    h('div',{class:'set-row hub-connection'},h('div',null,h('strong',null,'PokeMMO Hub'),h('div',{class:'desc'},t('market.privacy')),sourceLink()),controls);
  let timer=null;
  function paint(data){
    const s=data.status;
    input.checked=!!s.enabled;
    status.textContent=stateText(s);
    onStatus?.(!!s.enabled);
    const bits=[];
    if(s.enabled&&s.checked_at)bits.push(t('market.last_check',{date:date(s.checked_at)}));
    if(s.enabled&&s.error)bits.push(t(s.error==='rate_limited'?'market.rate_limited':'market.unavailable_hint'));
    if(s.enabled&&s.disk_error)bits.push(t('market.cache_warning'));
    if(s.enabled&&s.next_allowed_at>Date.now()/1000&&!s.can_refresh)bits.push(t('market.next_check',{date:date(s.next_allowed_at)}));
    detail.textContent=bits.join(' · ');
    refresh.hidden=!s.enabled;refresh.disabled=!s.can_refresh;
    clear.hidden=!s.enabled;
    clear.disabled=!!s.checking;
    if(timer!==null)clearTimeout(timer);
    timer=null;
    if(s.enabled&&s.next_allowed_at>Date.now()/1000&&!s.can_refresh&&!s.checking){
      const delay=Math.max(500,(s.next_allowed_at*1000)-Date.now()+250);
      timer=setTimeout(()=>{if(node.isConnected)reload();},Math.min(delay,2147480000));
    }
  }
  return {node,bind:()=>{
    const off=watch(node,paint,{fetch:false});
    return ()=>{off();if(timer!==null)clearTimeout(timer);};
  }};
}

/** Optional comparison alongside the existing plan costs. Does not write the
 * plan, override vendor/manual estimates, or request data until expanded. */
export function breedingMarketComparison({itemLabel,openItem}){
  let counts={}, data=snapshot, off=null;
  const body=h('div',{class:'stack tight'});
  const node=h('details',{class:'hub-breeding card inset',hidden:true},
    h('summary',{class:'small'},t('market.breeding_compare')),body);
  function paint(next){
    data=next;
    const entries=Object.entries(counts).filter(([,n])=>Number.isSafeInteger(n)&&n>0);
    node.hidden=!data.status.enabled||!entries.length;
    if(node.hidden||!node.open)return;
    let total=0n,covered=0,uncertain=false;
    const rows=entries.map(([name,count])=>{
      const item=data.materials?.[name], value=priceText(item);
      if(value){total+=BigInt(item.price)*BigInt(count);covered++;}
      if(value&&item.observation_state!=='observed')uncertain=true;
      return h('div',{class:'hub-material-row stack tight'},
        h('div',{class:'row wrap'},
          item?.local_id?h('button',{class:'btn ghost small grow hub-material-name',onclick:()=>openItem(item.local_id)},itemLabel(name)):
            h('span',{class:'grow small'},itemLabel(name)),
          h('span',{class:'small muted'},'×'+number(count)),h('strong',{class:'small'},value?money(BigInt(item.price)*BigInt(count)):'—')),
        h('div',{class:'tiny muted'},value?money(item.price)+' · '+observationText(item)+(item.observation_state==='stale'?' · '+t('market.old_observation'):''):
          t('market.item_'+(item?.state||'unmapped'))));
    });
    mount(body,rows,h('div',{class:'row wrap'},h('span',{class:'grow small muted'},t(covered===entries.length?'market.material_total':'market.material_partial')),
      h('strong',{class:'hub-breeding-total'},covered?money(total):'—')),
      h('div',{class:'tiny muted'},t('market.material_coverage',{covered:number(covered),total:number(entries.length)})),
      uncertain?h('div',{class:'tiny muted'},t('market.material_uncertain')):null,
      data.status.cached?h('div',{class:'tiny muted'},t('market.state_cached')):null,
      h('div',{class:'tiny muted'},t('market.material_note')),
      h('div',{class:'small'},sourceLink(),' · ',t('market.disclaimer')));
  }
  node.addEventListener('toggle',()=>{
    if(node.open&&node.isConnected&&!node.hidden){
      paint(data);
      requestMarket().catch(()=>{});
    }
  });
  return {node,bind:()=>{off?.();off=watch(node,paint,{fetch:false});return ()=>{off?.();off=null;};},
    setCounts:value=>{counts=value||{};paint(data);}};
}

// Dedicated market surfaces reuse this same snapshot, subscription and demand gate.
export { watch as watchMarket, requestMarket as refreshMarket, priceText as marketPriceText,
  observationText as marketObservationText, stateText as marketStateText, sourceLink as marketSourceLink, date as marketDate };
