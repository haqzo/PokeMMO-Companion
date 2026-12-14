// Main Market Hub and independent market widget; same local catalog, identity and market service.
import { h, mount, get, icon, on, toast } from '../core.js';
import { t, lang, number } from '../i18n.js';
import { itemLabel, itemCategory, compareLabels } from '../game-locale.js';
import { go, pinButton, popoutButton } from '../shell.js';
import { openRoute } from '../links.js';
import { applyItemFilters, renderItemDetail, dispose as disposeItems } from './items.js';
import { itemHistoryCard } from '../market-history.js';
import { matchesMarket, compareMarket } from '../market-workbench.mjs';
import { trendView } from '../market-workbench-ui.js';
import { marketPersonal } from '../market-personal.js';
import { watchMarket, refreshMarket, marketPriceText, marketObservationText, marketStateText,
  marketSourceLink, marketDate } from '../market.js';

let generation=0, cleanup=[], lastFocus=null, lastHistoryId=null;
const defaults={q:'',cat:'all',fav:false,sort:'listings',page:0,view:'popular',days:7,minPrice:null,maxPrice:null,minListings:null,maxListings:null,minUnits:null,maxUnits:null,direction:'all'};
const mainFilters={...defaults},widgetFilters={...defaults};
const base='#/tools/market';
const validPrice=m=>m?.state==='price'&&Number.isSafeInteger(m.price)&&m.price>0;
const routeFor=(id,popout)=>popout?'#/item/'+id:base+'/'+id;
export function dispose(){
  generation++;cleanup.splice(0).forEach(off=>off());disposeItems();
}
function navigate(id,popout){if(popout)location.hash=id?routeFor(id,true):'#/';else go(id?routeFor(id,false):base);}
function marketSort(a,b,values,sort,trends={}){
  const aa=values[String(a.id)],bb=values[String(b.id)];
  const d=compareMarket(aa,bb,trends[String(a.id)]?.trend,trends[String(b.id)]?.trend,sort);
  if(d)return d;
  return compareLabels(itemLabel(a),itemLabel(b))||a.id-b.id;
}
async function drawHub(el,{popout=false,mode='standard',selected=null}={}){
  dispose();
  const filters=popout?widgetFilters:mainFilters;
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
  const sort=h('select',{class:'input','aria-label':t('ui.sort')},[['name','ui.name_az'],['low','market.hub_low'],['high','market.hub_high'],['listings','market.hub_listings'],['units','market.workbench_units'],['lowSupply','market.workbench_low_supply'],['rising','market.workbench_rising'],['falling','market.workbench_falling'],['biggest','market.workbench_biggest']].map(([key,label])=>h('option',{value:key,selected:filters.sort===key?'selected':null},t(label))));
  const rows=h('div',{class:'hub-dashboard-list stack tight'});
  const count=h('span',{class:'grow small muted hub-dashboard-range','aria-live':'polite'});
  const prev=h('button',{class:'btn small','aria-label':t('market.hub_previous'),onclick:()=>{filters.page--;rows.scrollTop=0;drawRows();}},icon('back'));
  const next=h('button',{class:'btn small','aria-label':t('market.hub_next'),onclick:()=>{filters.page++;rows.scrollTop=0;drawRows();}},icon('chev'));
  const pager=h('div',{class:'row'},count,prev,next);
  const viewButtons=h('div',{class:'row wrap',role:'group','aria-label':t('market.hub_title')});
  const viewNames={popular:'market.workbench_popular',all:'market.workbench_all',watch:'market.workbench_watchlist',invest:'market.workbench_investments'};
  for(const [key,label] of Object.entries(viewNames))viewButtons.append(h('button',{class:'btn ghost small',dataset:{view:key},onclick:()=>{filters.view=key;if(key==='popular'){filters.sort='listings';sort.value='listings';}change();}},t(label)));
  const ranking=h('div',{class:'tiny muted'},t('market.workbench_popular_basis'));
  const days=h('select',{class:'input','aria-label':t('market.workbench_period')},[1,7,30].map(n=>h('option',{value:n,selected:n===filters.days},t('market.workbench_days',{n}))));
  const direction=h('select',{class:'input','aria-label':t('market.workbench_direction')},['all','up','down','flat'].map(v=>h('option',{value:v,selected:v===filters.direction},t(v==='all'?'common.all':'market.workbench_'+v))));
  const inputs={};
  for(const [key,label] of Object.entries({minPrice:'market.workbench_min_price',maxPrice:'market.workbench_max_price',minListings:'market.workbench_min_listings',maxListings:'market.workbench_max_listings',minUnits:'market.workbench_min_units',maxUnits:'market.workbench_max_units'})){
    const input=h('input',{class:'input',type:'number',min:0,max:10**12,step:1,value:filters[key]??'',placeholder:t(label),'aria-label':t(label)});
    input.addEventListener('input',()=>{const v=input.value===''?null:Number(input.value);if(v!==null&&(!Number.isSafeInteger(v)||v<0||v>10**12))return;filters[key]=v;change();});inputs[key]=input;
  }
  const advanced=h('details',{class:'hub-workbench-advanced'},h('summary',null,t('market.workbench_filters')),h('div',{class:'hub-workbench-filtergrid'},Object.entries(inputs).map(([key,input])=>h('label',{class:'stack tight tiny muted'},input.getAttribute('aria-label'),input)),h('label',{class:'stack tight tiny muted'},t('market.workbench_direction'),direction)),h('button',{class:'btn ghost small',onclick:()=>{for(const [key,input] of Object.entries(inputs)){filters[key]=null;input.value='';}filters.direction='all';direction.value='all';filters.q='';search.value='';filters.cat='all';cat.value='all';filters.fav=false;fav.classList.remove('active');fav.setAttribute('aria-pressed','false');change();}},t('common.reset')));
  const trendNote=h('div',{class:'tiny muted'},t('market.workbench_cached_note'));
  const browser=h('section',{class:'card stack tight'},viewButtons,ranking,h('div',{class:'row wrap hub-dashboard-filters'},search,cat,sort,fav,days),advanced,trendNote,rows,pager);
  let trends={},trendSeq=0;
  async function loadTrends(){const n=++trendSeq;try{const data=await get('/api/market/hub/overview?days='+filters.days);if(n===trendSeq&&seq===generation&&page.isConnected&&snapshot.status.enabled){trends=data.items||{};drawRows();}}catch{if(n===trendSeq&&seq===generation){trends={};drawRows();}}}
  const personal=marketPersonal(()=>catalog.items||[],()=>drawRows());
  cleanup.push(()=>personal.dispose(),on('market.hub.history',loadTrends));
  const latest=h('span',{class:'small hub-preview-latest'});
  let previewWatch=null,visibleIds=[];
  const history=h('div',{class:'small muted hub-dashboard-history'},t('market.hub_history_open'),' ',marketSourceLink());
  const preview=!popout&&!selected?h('div',{class:'stack tight hub-dashboard-preview',hidden:true},h('section',{class:'card small muted'},t('market.hub_history_open'))):null;
  let previewId=null,previewOff=null;
  cleanup.push(()=>previewOff?.());
  function selectHistory(item){
    if(!preview)return;
    const id=item?.id??null;
    preview.hidden=id===null;
    const value=snapshot.status.enabled&&snapshot.items?.[String(id)];
    latest.textContent=validPrice(value)?marketPriceText(value)+(value.observation_state!=='observed'?' · '+t('market.old_short'):''):'—';
    latest.title=validPrice(value)?marketObservationText(value):'';
    if(id===previewId){if(previewWatch&&item){previewWatch.textContent=t(personal.isWatched(id)?'market.workbench_unwatch':'market.workbench_watch');previewWatch.disabled=!personal.canMutate();}return;}
    personal.select(item);
    previewOff?.();previewOff=null;previewId=id;
    previewWatch=null;
    if(id===null){mount(preview,h('section',{class:'card small muted'},t('market.hub_history_open')));return;}
    const missing=h('div',{class:'small muted',hidden:true},t('market.item_unmapped'));
    const card=itemHistoryCard(id,{visible:()=>visibleIds,autoLoad:()=>true,onAvailability:available=>{missing.hidden=available;}});
    previewWatch=h('button',{class:'btn ghost small',disabled:!personal.canMutate(),onclick:()=>personal.toggleWatch(item)},t(personal.isWatched(id)?'market.workbench_unwatch':'market.workbench_watch'));
    mount(preview,h('section',{class:'card row wrap hub-preview-head'},
      item.icon?h('img',{class:'pixel',src:item.icon,width:32,height:32,alt:''}):icon('bag'),
      h('strong',{class:'grow'},itemLabel(item)),latest,previewWatch,
      h('button',{class:'btn ghost small',dataset:{marketSummary:id},onclick:()=>{lastFocus=id;navigate(id,false);}},t('market.item_summary'),icon('chev'))),
      card.node,missing);
    previewOff=card.bind();
  }
  mount(el,page);
  page.append(title,actions,summary,preview?h('div',{class:'hub-market-workbench'},browser,preview):browser);
  if(!preview)page.append(history);
  if(!popout)browser.insertBefore(personal.node,rows);
  personal.node.hidden=true;
  if(popout){viewButtons.hidden=true;ranking.hidden=true;advanced.hidden=true;days.hidden=true;trendNote.hidden=true;}
  page.append(h('div',{class:'tiny muted'},t('market.disclaimer')));
  let snapshot={status:{enabled:false,state:'disabled'},items:{}}, loaded=false;
  function drawRows(){
    if(seq!==generation||!page.isConnected)return;
    const enabled=!!snapshot.status.enabled, values=enabled?(snapshot.items||{}):{};
    for(const b of viewButtons.children){const active=b.dataset.view===filters.view;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));}
    ranking.hidden=popout||filters.view!=='popular'||filters.sort!=='listings';
    const filtered=filters.direction!=='all'||Object.keys(inputs).some(k=>filters[k]!==null);
    advanced.querySelector('summary').textContent=t('market.workbench_filters')+(filtered?' •':'');

    personal.node.hidden=popout||filters.view!=='invest';
    personal.update(values,!!snapshot.status.cached);
    const watched=new Set(personal.watchIds());
    const list=applyItemFilters(catalog.items||[],{q:filters.q,cat:filters.cat,fav:filters.fav,sort:'name'})
      .filter(i=>!popout&&filters.view==='watch'?watched.has(i.id):(!popout&&filters.view==='invest')||filters.fav||(!popout&&filters.view==='all')||validPrice(values[String(i.id)]))
      .filter(i=>popout||matchesMarket(values[String(i.id)],trends[String(i.id)]?.trend,filters))
      .sort((a,b)=>marketSort(a,b,values,filters.sort,trends));
    if(!popout&&filtered&&!list.length)advanced.open=true;
    const per=popout?(compact?5:mode==='expanded'?12:8):24;
    filters.page=Math.max(0,Math.min(filters.page,Math.max(0,Math.ceil(list.length/per)-1)));
    const from=filters.page*per,end=Math.min(from+per,list.length);
    const visible=list.slice(from,end);
    visibleIds=visible.slice(0,4).map(i=>i.id);
    if(preview&&loaded){
      const candidate=visible.find(i=>i.id===lastHistoryId)||visible[0]||null;
      if(candidate&&!lastHistoryId)lastHistoryId=candidate.id;
      selectHistory(candidate);
    }
    mount(rows,list.length?visible.map(i=>{
      const m=values[String(i.id)],has=validPrice(m);
      const price=has?marketPriceText(m):enabled?t('market.item_'+(m?.state||'unmapped')):'—';
      const desc=has?marketObservationText(m)+(m.observation_state==='stale'?' · '+t('market.old_short'):''):'';
      const row=h('button',{class:'list-row hub-dashboard-item'+(previewId===i.id?' selected':''),dataset:preview?{id:i.id,previewItem:i.id}:{id:i.id},'aria-pressed':preview?String(previewId===i.id):null,onclick:()=>{lastFocus=i.id;if(preview){lastHistoryId=i.id;personal.select(i);selectHistory(i);drawRows();rows.querySelector('[data-id="'+i.id+'"]')?.focus();}else navigate(i.id,popout);}},
        i.icon?h('img',{class:'pixel',src:i.icon,alt:'',width:32,height:32,loading:'lazy'}):icon('bag'),
        h('div',{class:'grow hub-dashboard-name'},h('strong',null,itemLabel(i),i.fav?' ★':'',personal.isWatched(i.id)?' ◇':''),h('div',{class:'tiny muted'},itemCategory(i.category,i.category_label||i.category)),desc?h('div',{class:'tiny muted'},desc):null),
        h('div',{class:'hub-dashboard-value'},h('strong',{class:'hub-dashboard-price'},price),!compact?trendView(trends[String(i.id)]):null,m?.listings!=null?h('div',{class:'tiny muted'},t('market.listings',{n:number(m.listings)})):null,!compact&&m?.quantity!=null?h('div',{class:'tiny muted'},t('market.units',{n:number(m.quantity)})):null));
      return row;
    }):h('div',{class:'small muted'},!loaded?t('market.item_checking'):!catalog.available?t('market.hub_unavailable'):!enabled&&!filters.fav?t('market.enable_hint'):filters.fav?t('market.hub_fav_none'):t('market.hub_none')));
    count.textContent=t('market.hub_range',{from:number(list.length?from+1:0),to:number(end),total:number(list.length)});
    prev.disabled=filters.page===0;next.disabled=end>=list.length;
  }
  function change(){filters.page=0;rows.scrollTop=0;drawRows();}
  days.addEventListener('change',()=>{filters.days=Number(days.value);trends={};change();loadTrends();});
  direction.addEventListener('change',()=>{filters.direction=direction.value;change();});
  search.addEventListener('input',()=>{filters.q=search.value;change();});
  cat.addEventListener('change',()=>{filters.cat=cat.value;change();});
  sort.addEventListener('change',()=>{filters.sort=sort.value;change();});
  fav.addEventListener('click',()=>{filters.fav=!filters.fav;fav.classList.toggle('active',filters.fav);fav.setAttribute('aria-pressed',String(filters.fav));change();});
  cleanup.push(watchMarket(page,data=>{
    if(seq!==generation)return;
    snapshot=data;loaded=true;
    if(!data.status.enabled){trendSeq++;trends={};}else loadTrends();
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
