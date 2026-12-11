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
export function marketPriceSlot(id){
  const item=snapshot.status.enabled?snapshot.items[String(id)]:null;
  return h('span',{class:'it-market tiny muted',dataset:{marketItem:id},title:t('market.reference_hint')},priceText(item));
}
function paintGrid(grid,data){
  grid.classList.toggle('hub-market-enabled',!!data.status.enabled);
  for(const slot of grid.querySelectorAll('[data-market-item]')){
    const item=data.status.enabled?data.items[slot.dataset.marketItem]:null;
    const value=priceText(item);
    if(slot.textContent!==value)slot.textContent=value;
    slot.title=value?t('market.reference_hint')+' · '+(item.observed_at?date(item.observed_at):t('market.unknown_time')):'';
  }
}
export function marketListHeader(grid,{connect,compact=false}={}){
  const node=h('div',{class:'hub-list-status row wrap small muted',hidden:true});
  return {node,bind:()=>watch(node,data=>{
    paintGrid(grid,data);
    node.hidden=!data.status.enabled&&(compact||!connect);
    if(!data.status.enabled){
      mount(node,connect&&!compact?h('button',{class:'btn ghost small',onclick:connect},t('market.enable_hint')):null);
      return;
    }
    mount(node,h('span',null,t('market.title'),' · ',stateText(data.status)),h('span',{class:'grow'}),sourceLink());
  })};
}
export function itemMarketCard(item,{compact=false,popout=false}={}){
  const price=h('strong',{class:'hub-price','aria-live':'polite'});
  const observation=h('div',{class:'tiny muted hub-observation'});
  const supply=h('div',{class:'small muted hub-supply'});
  const qty=h('input',{class:'input hub-estimate-qty',type:'number',min:0,max:999999,step:1,value:item.qty??1,
    'aria-label':t('market.estimate_qty')});
  const total=h('strong',{class:'hub-estimate-total','aria-live':'polite'},'—');
  const estimateBody=h('div',{class:'stack tight'},h('div',{class:'row wrap'},h('span',{class:'small'},t('market.estimate_qty')),qty),
    h('div',{class:'row wrap'},h('span',{class:'grow small muted'},t('market.estimate_total')),total),
    h('div',{class:'tiny muted'},t('market.estimate_note')));
  const estimate=compact?null:popout?h('details',{class:'hub-estimate'},h('summary',{class:'small'},t('market.estimate_total')),estimateBody):
    h('div',{class:'hub-estimate stack tight'},estimateBody);
  const node=h('section',{class:'card inset hub-market stack tight',hidden:true},
    h('div',{class:'row wrap'},h('span',{class:'label grow'},t('market.title')),sourceLink()),
    price,observation,supply,estimate,h('div',{class:'tiny muted'},t('market.disclaimer')));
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
    price.textContent=value||t('market.item_'+(data.status.checking&&!value?'checking':current?.state||'unmapped'));
    const times=[];
    if(value){
      times.push(current.observed_at?t('market.observed',{date:date(current.observed_at)}):t('market.unknown_time'));
      if(current.observation_state==='stale')times.push(t('market.old_observation'));
      if(data.status.cached)times.push(t('market.state_cached'));
    }else if(data.mapping_error)times.push(t('market.mapping_unavailable'));
    observation.textContent=times.join(' · ');
    observation.hidden=!times.length;
    const bits=[];
    if(current&&current.quantity!=null)bits.push(t('market.units',{n:number(current.quantity)}));
    if(current&&current.listings!=null)bits.push(t('market.listings',{n:number(current.listings)}));
    supply.textContent=bits.join(' · ');supply.hidden=!bits.length||compact;
    if(estimate)estimate.hidden=!value;
    calc();
  })};
}
export function marketConnection(){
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
  }},t('market.refresh'));
  const clear=h('button',{class:'btn ghost small',onclick:async()=>{
    try{await post('/api/market/hub/clear');await reload();}catch{toast(t('market.action_failed'),{kind:'warn'});}
  }},t('market.clear'));
  const node=h('div',{class:'set-row hub-connection'},
    h('div',null,h('strong',null,'PokeMMO Hub'),h('div',{class:'desc'},t('market.privacy')),sourceLink()),
    h('div',{class:'stack tight'},toggle,status,detail,h('div',{class:'row wrap'},refresh,clear)));
  let timer=null;
  function paint(data){
    const s=data.status;
    input.checked=!!s.enabled;
    status.textContent=stateText(s);
    const bits=[];
    if(s.enabled&&s.checked_at)bits.push(t('market.last_check',{date:date(s.checked_at)}));
    if(s.enabled&&s.error)bits.push(t(s.error==='rate_limited'?'market.rate_limited':'market.unavailable_hint'));
    if(s.enabled&&s.disk_error)bits.push(t('market.cache_warning'));
    if(s.enabled&&s.next_allowed_at>Date.now()/1000&&!s.can_refresh)bits.push(t('market.next_check',{date:date(s.next_allowed_at)}));
    detail.textContent=bits.join(' · ');
    refresh.hidden=!s.enabled;refresh.disabled=!s.can_refresh;
    clear.hidden=!s.enabled||!s.provider_rows;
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
