// Main Market Hub and independent market widget; same local catalog, identity and market service.
import { h, mount, get, icon, on, toast } from '../core.js';
import { t, lang, number } from '../i18n.js';
import { itemLabel, itemCategory, compareLabels } from '../game-locale.js';
import { go, pinButton, popoutButton } from '../shell.js';
import { openRoute } from '../links.js';
import { applyItemFilters, renderItemDetail, dispose as disposeItems } from './items.js';
import { itemHistoryCard } from '../market-history.js';
import { watchMarket, refreshMarket, marketPriceText, marketObservationText, marketStateText,
  marketSourceLink, marketDate } from '../market.js';

let generation=0, cleanup=[], lastFocus=null, lastHistoryId=null;
const filters={q:'',cat:'all',fav:false,sort:'name',page:0};
const base='#/tools/market';
const validPrice=m=>m?.state==='price'&&Number.isSafeInteger(m.price)&&m.price>0;
const routeFor=(id,popout)=>popout?'#/item/'+id:base+'/'+id;
export function dispose(){
  generation++;cleanup.splice(0).forEach(off=>off());disposeItems();
}
function navigate(id,popout){if(popout)location.hash=id?routeFor(id,true):'#/';else go(id?routeFor(id,false):base);}
function marketSort(a,b,values,sort){
  const aa=values[String(a.id)],bb=values[String(b.id)],ap=validPrice(aa),bp=validPrice(bb);
  if(sort!=='name'&&ap!==bp)return ap?-1:1;
  if(ap&&bp){
    const d=sort==='low'?aa.price-bb.price:sort==='high'?bb.price-aa.price:sort==='listings'?(bb.listings??-1)-(aa.listings??-1):0;
    if(d)return d;
  }
  return compareLabels(itemLabel(a),itemLabel(b))||a.id-b.id;
}
async function drawHub(el,{popout=false,mode='standard',selected=null}={}){
  dispose();
  const seq=generation;
  let catalog=await get('/api/items?lang='+lang());
  if(seq!==generation||!el.isConnected)return;
  const compact=popout&&mode==='compact';
  const page=h('div',{class:popout?'market-hub-page market-hub-widget stack tight':'page market-hub-page stack'});
  const mainAction=(route)=>popout?openRoute(route):go(route);
  const title=h('div',{class:'row wrap'},
    h('div',{class:'grow'},h(popout?'h3':'h1',null,t('market.hub_title')),popout?null:h('div',{class:'sub'},t('market.hub_desc'))),
    marketSourceLink(),popout?null:pinButton({kind:'tool',id:'market'}),popout?null:popoutButton('market'));
  const actions=h('div',{class:'row wrap'},
    h('button',{class:'btn ghost small',onclick:()=>mainAction('#/tools/items')},icon('bag'),t('items.title')),
    h('button',{class:'btn ghost small',onclick:()=>mainAction('#/settings/sources')},icon('gear'),t('market.hub_connection')));
  const status=h('div',{class:'small muted hub-dashboard-status','aria-live':'polite'});
  const refresh=h('button',{class:'btn small',onclick:async()=>{
    refresh.disabled=true;
    try{await refreshMarket(true);}catch{toast(t('market.action_failed'),{kind:'warn'});}
    finally{refresh.disabled=!snapshot.status.can_refresh;}
  }},icon('refresh'),t('market.refresh'));
  const priced=h('strong',{class:'hub-dashboard-price-count'},'—'),old=h('strong',null,'—');
  const metrics=h('div',{class:'hub-stat-grid hub-dashboard-metrics'},
    h('div',{class:'hub-stat'},h('div',{class:'tiny muted'},t('market.hub_priced')),priced),
    h('div',{class:'hub-stat'},h('div',{class:'tiny muted'},t('market.hub_old')),old));
  const summary=h('section',{class:'card stack tight'},h('div',{class:'row wrap'},h('div',{class:'grow'},status),refresh),metrics,
    compact?null:h('div',{class:'tiny muted'},t('market.hub_snapshot_note')));
  const search=h('input',{class:'input hub-dashboard-search',type:'search',value:filters.q,placeholder:t('market.hub_search'),'aria-label':t('market.hub_search')});
  const fav=h('button',{class:'chip btnlike hub-dashboard-fav'+(filters.fav?' active':''),'aria-pressed':String(filters.fav)},'★ '+t('market.hub_favourites'));
  const cat=h('select',{class:'input','aria-label':t('items.category')},h('option',{value:'all'},t('common.all')),
    (catalog.categories||[]).filter(([id])=>id!=='placeholder').map(([id,label])=>h('option',{value:id,selected:filters.cat===id?'selected':null},itemCategory(id,label))));
  if([...cat.options].every(o=>o.value!==filters.cat))filters.cat='all';
  const sort=h('select',{class:'input','aria-label':t('ui.sort')},[['name','ui.name_az'],['low','market.hub_low'],['high','market.hub_high'],['listings','market.hub_listings']].map(([key,label])=>h('option',{value:key,selected:filters.sort===key?'selected':null},t(label))));
  const rows=h('div',{class:'hub-dashboard-list stack tight'});
  const count=h('span',{class:'grow small muted hub-dashboard-range','aria-live':'polite'});
  const prev=h('button',{class:'btn small','aria-label':t('market.hub_previous'),onclick:()=>{filters.page--;drawRows();}},icon('back'));
  const next=h('button',{class:'btn small','aria-label':t('market.hub_next'),onclick:()=>{filters.page++;drawRows();}},icon('chev'));
  const pager=h('div',{class:'row'},count,prev,next);
  const browser=h('section',{class:'card stack tight'},h('div',{class:'row wrap hub-dashboard-filters'},search,cat,sort,fav),rows,pager);
  const history=h('div',{class:'small muted hub-dashboard-history'},t('market.hub_history_open'),' ',marketSourceLink());
  const preview=!popout&&!selected?h('div',{class:'stack tight hub-dashboard-preview',hidden:true}):null;
  let previewId=null,previewOff=null;
  cleanup.push(()=>previewOff?.());
  function selectHistory(item){
    if(!preview)return;
    const id=item?.id??null;
    if(id===previewId)return;
    previewOff?.();previewOff=null;previewId=id;
    preview.hidden=id===null;
    if(id===null){mount(preview);return;}
    const missing=h('div',{class:'small muted',hidden:true},t('market.item_unmapped'));
    const card=itemHistoryCard(id,{onAvailability:available=>{missing.hidden=available;}});
    mount(preview,h('section',{class:'card row wrap hub-preview-head'},
      item.icon?h('img',{class:'pixel',src:item.icon,width:32,height:32,alt:''}):icon('bag'),
      h('strong',{class:'grow'},itemLabel(item)),
      h('button',{class:'btn ghost small',onclick:()=>navigate(id,false)},t('market.item_summary'),icon('chev'))),
      card.node,missing);
    previewOff=card.bind();
  }
  mount(el,page);
  page.append(title,actions,summary,preview?h('div',{class:'hub-market-workbench'},browser,preview):browser,history,h('div',{class:'tiny muted'},t('market.disclaimer')));
  let snapshot={status:{enabled:false,state:'disabled'},items:{}}, loaded=false;
  function drawRows(){
    if(seq!==generation||!page.isConnected)return;
    const enabled=!!snapshot.status.enabled, values=enabled?(snapshot.items||{}):{};
    const list=applyItemFilters(catalog.items||[],{q:filters.q,cat:filters.cat,fav:filters.fav,sort:'name'})
      .filter(i=>filters.fav||validPrice(values[String(i.id)]))
      .sort((a,b)=>marketSort(a,b,values,filters.sort));
    const per=popout?(compact?5:mode==='expanded'?12:8):24;
    filters.page=Math.max(0,Math.min(filters.page,Math.max(0,Math.ceil(list.length/per)-1)));
    const from=filters.page*per,end=Math.min(from+per,list.length);
    if(preview){const candidate=enabled?(list.find(i=>i.id===lastHistoryId)||list.find(i=>i.fav&&validPrice(values[String(i.id)]))||list.find(i=>validPrice(values[String(i.id)]))):null;selectHistory(candidate);}
    mount(rows,list.length?list.slice(from,end).map(i=>{
      const m=values[String(i.id)],has=validPrice(m);
      const price=has?marketPriceText(m):enabled?t('market.item_'+(m?.state||'unmapped')):'—';
      const desc=has?marketObservationText(m)+(m.observation_state==='stale'?' · '+t('market.old_short'):''):'';
      const row=h('button',{class:'list-row hub-dashboard-item',dataset:{id:i.id},onclick:()=>{lastFocus=i.id;if(!popout)lastHistoryId=i.id;navigate(i.id,popout);}},
        i.icon?h('img',{class:'pixel',src:i.icon,alt:'',width:32,height:32,loading:'lazy'}):icon('bag'),
        h('div',{class:'grow hub-dashboard-name'},h('strong',null,itemLabel(i),i.fav?' ★':''),h('div',{class:'tiny muted'},itemCategory(i.category,i.category_label||i.category)),desc?h('div',{class:'tiny muted'},desc):null),
        h('div',{class:'hub-dashboard-value'},h('strong',{class:'hub-dashboard-price'},price),has&&m.listings!=null?h('div',{class:'tiny muted'},t('market.listings',{n:number(m.listings)})):null,has&&!compact&&m.quantity!=null?h('div',{class:'tiny muted'},t('market.units',{n:number(m.quantity)})):null));
      return preview?h('div',{class:'row tight hub-dashboard-row'},row,h('button',{class:'btn ghost small hub-preview-select'+(previewId===i.id?' active':''),dataset:{previewItem:i.id},'aria-label':t('market.history_preview',{item:itemLabel(i)}),'aria-pressed':String(previewId===i.id),onclick:()=>{lastHistoryId=i.id;selectHistory(i);drawRows();rows.querySelector('[data-preview-item="'+i.id+'"]')?.focus();}},t('market.history_tab'))):row;
    }):h('div',{class:'small muted'},!loaded?t('market.item_checking'):!catalog.available?t('market.hub_unavailable'):!enabled&&!filters.fav?t('market.enable_hint'):filters.fav?t('market.hub_fav_none'):t('market.hub_none')));
    count.textContent=t('market.hub_range',{from:number(list.length?from+1:0),to:number(end),total:number(list.length)});
    prev.disabled=filters.page===0;next.disabled=end>=list.length;
  }
  function change(){filters.page=0;drawRows();}
  search.addEventListener('input',()=>{filters.q=search.value;change();});
  cat.addEventListener('change',()=>{filters.cat=cat.value;change();});
  sort.addEventListener('change',()=>{filters.sort=sort.value;change();});
  fav.addEventListener('click',()=>{filters.fav=!filters.fav;fav.classList.toggle('active',filters.fav);fav.setAttribute('aria-pressed',String(filters.fav));change();});
  cleanup.push(watchMarket(page,data=>{
    if(seq!==generation)return;
    snapshot=data;loaded=true;
    const s=data.status;
    status.textContent=marketStateText(s)+(s.enabled&&s.checked_at?' · '+t('market.last_check',{date:marketDate(s.checked_at)}):'');
    refresh.hidden=!s.enabled;refresh.disabled=!s.can_refresh;
    metrics.hidden=!s.enabled;
    const available=Object.values(data.items||{}).filter(validPrice);
    priced.textContent=number(available.length);
    old.textContent=number(available.filter(m=>m.observation_state!=='observed').length);
    drawRows();
  }));
  // While a market surface is visible, the existing service decides if TTL,
  // cooldown and backoff permit a refresh. Never poll with the feature off.
  const tick=()=>{if(page.isConnected&&seq===generation&&!document.hidden&&snapshot.status.enabled)refreshMarket().catch(()=>{});};
  const timer=setInterval(tick,300000);
  document.addEventListener('visibilitychange',tick);
  cleanup.push(()=>{clearInterval(timer);document.removeEventListener('visibilitychange',tick);});
  let reloadSeq=0;
  async function reloadCatalog(){
    const n=++reloadSeq;
    try{const d=await get('/api/items?lang='+lang());if(seq===generation&&n===reloadSeq&&page.isConnected){catalog=d;drawRows();}}catch{}
  }
  cleanup.push(on('items',reloadCatalog),on('reference',reloadCatalog));
  if(selected){
    const close=()=>navigate(null,popout);
    const pane=h('div',{class:popout?'popout-detail':'dex-summary item-summary-dialog',role:'dialog','aria-modal':'true','aria-label':t('market.item_summary'),tabindex:'-1'});
    if(popout){mount(el,h('button',{class:'btn ghost small',onclick:close},icon('back'),t('common.back')),pane);}
    else{
      const backdrop=h('div',{class:'dex-summary-back item-summary-back',onmousedown:e=>{if(e.target===backdrop)close();}},pane);
      page.inert=true;page.setAttribute('aria-hidden','true');el.append(backdrop);
    }
    const key=e=>{if(e.key==='Escape'&&pane.isConnected&&!document.querySelector('.modal-back,.menu')){e.preventDefault();close();}};
    document.addEventListener('keydown',key);cleanup.push(()=>document.removeEventListener('keydown',key));
    await renderItemDetail(pane,selected,{back:close,popout,mode});
    if(seq===generation&&pane.isConnected)pane.focus({preventScroll:true});
  }else if(lastFocus!==null){
    requestAnimationFrame(()=>{if(seq===generation&&page.isConnected){(rows.querySelector('[data-id="'+lastFocus+'"]')||search).focus({preventScroll:true});lastFocus=null;}});
  }
}
export async function render(el,route){const raw=route.parts[1];return drawHub(el,{selected:raw&&/^\d+$/.test(raw)?Number(raw):null});}
export async function renderMarketPopout(el,mode){const m=location.hash.match(/^#\/item\/(\d+)$/);return drawHub(el,{popout:true,mode,selected:m?Number(m[1]):null});}
