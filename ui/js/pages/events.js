// Main event discovery and a read-only compact dock share the NewsService snapshot.
import { h,mount,icon,get,fmtDate,extLink,notice } from '../core.js';
import { t,uiLabel,lang } from '../i18n.js';
import { go,popoutButton,pinButton } from '../shell.js';
import { openRoute,openItemSummary } from '../links.js';
import { pickArt,artImage } from '../species-art.js';
import { animatedIn } from '../sprites.js';
import { newsText } from '../news-copy.js';
const kind=e=>e.kind==='tournament'?'pvp':e.kind==='competition'&&e.targets?'catch':'other';
import { phaseAt,currentEvents,countdown,watchEvents,watchEventFeed } from '../event-clock.js';
const clock=e=>h('div',{class:'small event-clock',dataset:{eventClock:e.id}},countdown(e));
const authority=e=>e.authority||'official';
const mainReward=e=>e.prizes?.flatMap(p=>p.rewards||[]).find(r=>r.kind==='pokemon');
const newest=(a,b)=>(Date.parse(b.starts)||0)-(Date.parse(a.starts)||0);
const when=iso=>typeof iso==='string'&&iso?fmtDate(iso,iso.length>10):'—';
const scheduled=iso=>typeof iso==='string'&&iso.length>10&&Number.isFinite(Date.parse(iso))?when(iso)+' ('+new Date(iso).toISOString().slice(0,16).replace('T',' ')+' UTC)':when(iso);
const signed=n=>n==null?'—':(n>0?'+':'')+String(n);
let version=0;
export function dispose(){version++;}
async function loadArt(events,detail=false){
  const ids=new Set();
  for(const e of events){
    const primary=mainReward(e);
    if(primary?.species_id)ids.add(primary.species_id);
    if(!detail)continue;
    for(const x of e.targets||[])if(x.species_id)ids.add(x.species_id);
    for(const p of e.prizes||[])for(const r of p.rewards||[])if(r.kind==='pokemon'&&r.species_id)ids.add(r.species_id);
  }
  const rows=await Promise.all([...ids].slice(0,100).map(async id=>[id,await get('/api/dex/species/'+id+'?run=none').catch(()=>null)]));
  return new Map(rows);
}
// Item rewards reuse the existing catalog. Only a unique exact name or an
// explicitly mapped ID with matching source name may select an icon.
const itemName=value=>String(value??'').trim().normalize('NFC').toLowerCase();
async function loadItems(event){
  if(!event?.prizes?.some(p=>p.rewards?.some(r=>r.kind==='item')))return [];
  const data=await get('/api/items?lang='+lang()).catch(()=>null);
  return data?.items||[];
}
function rewardItem(r,items){
  const name=itemName(r.name);
  if(!name)return null;
  // Resolve the original source wording, not a localized/fuzzy alias.
  // An explicitly supplied ID must match; unsafe catalog identities fail closed.
  const matches=items.filter(i=>itemName(i.name)===name&&(r.item_id==null||String(i.id)===String(r.item_id)));
  if(matches.length!==1)return null;
  const item=matches[0];
  return item.canonical_linkable===true&&Number.isSafeInteger(item.id)&&item.id>0?item:null;
}
function artwork(r,arts,small=false){
  const sp=arts.get(r?.species_id),a=sp?.art;
  // Do not display a normal sprite as a shiny reward or the wrong form.
  const available=a&&typeof r.shiny==='boolean'&&(r.shiny===true?(a.ani_shiny||a.static_shiny||a.front_shiny||a.icon_shiny):(a.ani||a.static||a.front||a.icon));
  const art=available&&!r.form?pickArt(a,{shiny:r.shiny===true,animated:animatedIn('summary')}):null;
  return h('div',{class:'eventhub-art'+(small?' small-art':'')},art?.url?artImage(art,{id:sp.id,name:sp.name}):icon(r?.kind==='pokemon'?'sparkle':'calendar'));
}
function speciesAction(r,arts){
  const sp=arts.get(r.species_id);
  return sp&&!r.form?h('button',{class:'btn ghost small eventhub-dex-link','aria-label':t('nav.pokedex')+' · '+r.name,onclick:()=>go('#/pokedex/'+sp.id)},icon('book'),icon('chev')):null;
}
const prizeText=r=>r.text==='See official prize choices'?t('eventhub.prize_choices'):
  r.text==='See official announcement for additional prize details'?t('eventhub.prize_details'):r.text;
const eventSummary=e=>e.provenance==='official-events-rss'?
  t(e.source_unconfirmed||e.source_postponed?'eventhub.auto_changed':'eventhub.auto_summary'):newsText(e.summary||'');
const rewardLabel=r=>r.kind==='rp'&&r.amount!=null?String(r.amount)+' RP':r.kind==='money'&&r.amount!=null?String(r.amount)+' Pokéyen':(r.quantity!=null?String(r.quantity)+' × ':'')+(r.name||prizeText(r)||'—');
const normalizeSearch=value=>String(value??'').normalize('NFC').toLowerCase();
function eventSearchText(e){
  return normalizeSearch([e.title,newsText(e.title),e.location,e.format,e.organizer,e.summary,newsText(e.summary),
    ...(e.targets||[]).map(r=>r.name),
    ...(e.details||[]).flatMap(d=>[d.label,d.value,newsText(d.label),newsText(d.value)]),
    ...(e.prizes||[]).flatMap(p=>[p.placement,p.condition,...(p.rewards||[]).flatMap(r=>[
      rewardLabel(r),r.name,r.text,r.detail,r.shiny===true?t('eventhub.shiny')+' '+r.name:null
    ])])].filter(Boolean).join(' '));
}
function reward(r,arts,items){
  if(r.kind==='pokemon')return h('div',{class:'eventhub-reward'},artwork(r,arts,true),h('div',{class:'grow'},h('strong',null,(r.shiny===true?t('eventhub.shiny')+' ':'')+r.name),r.level?h('div',{class:'tiny muted'},'Lv '+r.level):null,r.detail?h('div',{class:'tiny muted'},r.detail):null),speciesAction(r,arts));
  const label=rewardLabel(r);
  const item=r.kind==='item'?rewardItem(r,items):null;
  const src=item?.icon;
  const marker=src?h('img',{class:'pixel eventhub-item-icon',src,alt:'',width:32,height:32,onerror:ev=>ev.currentTarget.replaceWith(icon('bag'))}):icon(r.kind==='item'?'bag':'star');
  return h('div',{class:'eventhub-reward'},marker,h('div',{class:'grow'},label,r.detail?h('div',{class:'tiny muted'},r.detail):null),
    item?h('button',{class:'btn ghost small',type:'button',dataset:{rewardItem:item.id},
      title:t('market.open_reference_item'),'aria-label':t('market.open_reference_item')+' · '+(item.label||item.name),
      onclick:()=>openItemSummary(item.id)},icon('bag'),icon('chev')):null);
}
function summary(e,arts,compact=false){
  const r=mainReward(e);
  const title=h('div',{class:'grow'},h('strong',{class:compact?'ellipsis':'',title:compact?newsText(e.title):undefined},newsText(e.title)),h('div',{class:'tiny muted'},when(e.starts),' · ',t('eventhub.'+kind(e))),clock(e),r?h('div',{class:'small'},(r.shiny?t('eventhub.shiny')+' ':'')+r.name):null);
  if(compact)return h('button',{class:'eventhub-compact-row',onclick:()=>openRoute('#/events/'+e.id)},artwork(r,arts,true),title,icon('chev'));
  return h('article',{class:'card eventhub-card'},h('div',{class:'eventhub-head'},artwork(r,arts),title),
    h('div',{class:'small muted'},e.location||e.format||eventSummary(e)),
    h('div',{class:'row wrap small'},h('span',{class:'muted'},t('eventhub.'+authority(e))),e.source_edited?h('span',{class:'muted'},t('eventhub.source_edited')):null),
    h('button',{class:'btn small',dataset:{eventOpen:e.id},onclick:()=>go('#/events/'+e.id)},t('common.open'),icon('chev')));
}
export async function homeEventRows(events,empty){
  // Fetch only the primary reward of a displayed event. Keep completed and
  // in-flight requests for this Home view so clock transitions reuse artwork.
  const arts=new Map(),pending=new Map(),host=h('div',{class:'list-rows'});
  const start=()=>watchEvents(host,events,now=>{
    const rows=currentEvents(events,now).slice(0,3);
    mount(host,rows.length?rows.map(e=>{
      const row=summary(e,arts,true);
      row.classList.add('list-row','home-event-row');
      row.dataset.eventId=e.id;
      const reward=mainReward(e),id=reward?.species_id;
      if(id&&!arts.has(id)){
        if(!pending.has(id)){
          pending.set(id,loadArt([e]).then(loaded=>{
            arts.set(id,loaded.get(id)||null);
            pending.delete(id);
          }));
        }
        pending.get(id).then(()=>{
          // Do not replace the row (or steal focus) when the image arrives,
          // nor update a detached row after navigation or a clock transition.
          if(row.isConnected&&host.contains(row)){
            row.querySelector('.eventhub-art')?.replaceWith(artwork(reward,arts,true));
          }
        });
      }
      return row;
    }):empty);
  });
  return {host,start};
}
function freshness(n,event=null,compact=false){
  const f=n.event_feed;
  const status=f?.last_ok_at?t(f.ok&&!f.stale?'eventhub.feed_current':'eventhub.feed_cached',{date:when(f.last_ok_at)}):
    t('eventhub.feed_pending');
  const record=event?(event.source_unconfirmed||event.source_postponed?t('eventhub.record_unconfirmed'):
    t('eventhub.record_checked',{date:when(event.timing_checked_on||event.checked_on)})):
    t('eventhub.snapshot',{date:n.event_snapshot_checked_at||n.snapshot_checked_at});
  return h('div',{class:'eventhub-freshness'},compact?null:h('p',{class:'tiny muted'},record),
    h('p',{class:'tiny muted'},status),f?.auto===false?h('p',{class:'tiny muted',dataset:{eventFeedAuto:'off'}},t('eventhub.feed_auto_off')):null,event?.source_edited?h('p',{class:'tiny muted'},t('eventhub.source_edited')):null);
}
export async function render(el,route){
  const seq=++version,page=h('div',{class:'page eventhub'});mount(el,page);
  let n=await get('/api/news');if(seq!==version||!page.isConnected)return;
  let events=n.events||[];const selected=route.parts[0];
  let [arts,items]=await Promise.all([loadArt(selected?events.filter(e=>e.id===selected):events,!!selected),loadItems(events.find(e=>e.id===selected))]);
  if(seq!==version||!page.isConnected)return;
  if(selected){
    const e=events.find(x=>x.id===selected);
    page.append(h('button',{class:'btn ghost small',onclick:()=>go('#/events')},icon('back'),t('nav.events')));
    if(!e){page.append(notice('warn',t('eventhub.empty')));return;}
    page.append(h('section',{class:'card stack'},h('div',{class:'eventhub-head'},artwork(mainReward(e),arts),h('div',{class:'grow'},h('h1',null,newsText(e.title)),h('div',{class:'small muted'},t('eventhub.'+kind(e))+' · '+t('eventhub.'+authority(e))))),
      clock(e),
      e.registration_starts?h('div',null,t('eventhub.registration')+' · '+scheduled(e.registration_starts)):null,
      e.catch_ends?h('div',null,t('eventhub.catch_until')+' · '+scheduled(e.catch_ends)):null,
      h('div',{class:'row wrap'},h('span',null,t('eventhub.starts')+': '+scheduled(e.starts)),h('span',{class:'muted'},e.ends?t('eventhub.ends')+': '+scheduled(e.ends):t('eventhub.unknown_end'))),
      h('div',{class:'small muted'},[e.location,e.format,e.organizer].filter(Boolean).join(' · ')),h('p',null,eventSummary(e)),extLink(e.source_url,t('eventhub.source')),freshness(n,e)));
    if(e.targets?.length)page.append(h('section',{class:'card stack'},h('h2',null,t('eventhub.targets')),h('div',{class:'eventhub-targets'},e.targets.map(x=>h('div',{class:'eventhub-target'},artwork({...x,shiny:false},arts,true),h('div',{class:'grow'},x.name,h('div',{class:'tiny muted'},signed(x.bonus))),speciesAction(x,arts))))));
    page.append(h('section',{class:'card stack'},h('h2',null,t('eventhub.rewards')),e.prizes?.length?h('div',{class:'eventhub-placements'},e.prizes.map(p=>h('div',{class:'eventhub-placement'},h('strong',null,p.placement),p.condition?h('span',{class:'tiny muted'},p.condition):null,(p.rewards||[]).map(r=>reward(r,arts,items))))):h('p',{class:'small muted'},t('eventhub.no_prizes'))));
    if(e.details?.length)page.append(h('section',{class:'card stack'},e.details.map(d=>h('div',null,h('strong',null,newsText(d.label)),h('p',{class:'small muted'},newsText(d.value))))));
    watchEvents(page,[e],()=>{});
    watchEventFeed(page,async()=>{
      const next=await get('/api/news');if(seq!==version||!page.isConnected)return;
      const updated=(next.events||[]).find(x=>x.id===selected);
      if(JSON.stringify({...updated,status:null})!==JSON.stringify({...e,status:null}))return render(el,route);
      page.querySelector('.eventhub-freshness')?.replaceWith(freshness(next,e));
    });
    return;
  }
  let filter='all',source='all';const output=h('div',{class:'eventhub-grid'}),filters=h('div',{class:'eventhub-filters'}),query=h('input',{class:'input',type:'search',placeholder:t('common.search'),'aria-label':t('common.search'),oninput:draw});
  const sources=h('select',{class:'input','aria-label':t('eventhub.source'),onchange:e=>{source=e.target.value;draw();}},['all','official','community'].map(x=>h('option',{value:x},x==='all'?t('common.all'):t('eventhub.'+x))));
  function draw(){
    const now=Date.now(),focus=document.activeElement?.dataset.eventOpen;
    const pool=filter==='archive'?events.filter(e=>!phaseAt(e,now).phase).sort(newest):currentEvents(events,now);
    const q=normalizeSearch(query.value.trim()),rows=pool.filter(e=>(filter==='archive'||filter==='all'||(filter==='upcoming'?phaseAt(e,now).code==='upcoming':kind(e)===filter))&&(source==='all'||authority(e)===source)&&(!q||eventSearchText(e).includes(q)));
    const buttons=['all','upcoming','catch','pvp','other','archive'].map(x=>h('button',{class:'btn small'+(filter===x?' on':''),dataset:{eventFilter:x},'aria-pressed':String(filter===x),onclick:()=>{filter=x;draw();}},x==='all'?t('common.all'):t('eventhub.'+x)));
    if(!query.isConnected)mount(filters,buttons,sources,query);
    else {filters.querySelectorAll('[data-event-filter]').forEach((btn,i)=>{btn.className=buttons[i].className;btn.setAttribute('aria-pressed',buttons[i].getAttribute('aria-pressed'));});}
    mount(output,rows.length?rows.map(e=>summary(e,arts)):h('div',{class:'card small muted'},t('eventhub.empty')));
    if(focus)([...output.querySelectorAll('[data-event-open]')].find(b=>b.dataset.eventOpen===focus)||query).focus({preventScroll:true});
    drawDiscoveries();
  }
  const discoveries=h('section',{class:'card stack eventhub-discoveries',hidden:true});
  function drawDiscoveries(){
    const q=normalizeSearch(query.value.trim());
    const rows=(n.event_discoveries||[]).filter(e=>!q||normalizeSearch(e.title).includes(q));
    discoveries.hidden=!rows.length||source==='community'||!['all','other'].includes(filter);
    if(discoveries.hidden)return;
    mount(discoveries,h('h2',null,uiLabel('Official event announcements')),h('p',{class:'small muted'},t('eventhub.feed_unconfirmed')),
      rows.map(e=>h('div',{class:'row wrap eventhub-discovery',dataset:{eventDiscovery:e.id}},
        h('div',{class:'grow'},h('strong',null,e.title),h('div',{class:'tiny muted'},uiLabel('Published')+': '+when(e.published)+' · '+uiLabel(e.status.label))),
        extLink(e.source_url,t('eventhub.source')))));
  }
  page.append(h('div',{class:'page-head'},h('h1',null,t('nav.events')),h('div',{class:'row eventhub-actions'},pinButton({kind:'page',id:'events'}),popoutButton('events'))),freshness(n),filters,output,discoveries);watchEvents(page,events,draw);
  let refreshSeq=0;
  watchEventFeed(page,async()=>{
    const request=++refreshSeq,next=await get('/api/news');
    const nextEvents=next.events||[],nextArts=await loadArt(nextEvents);
    if(seq!==version||request!==refreshSeq||!page.isConnected)return;
    n=next;events=nextEvents;arts=nextArts;
    page.querySelector('.eventhub-freshness')?.replaceWith(freshness(n));watchEvents(page,events,draw);
  });
}
export async function renderCompact(el){
  const host=h('div');mount(el,host);
  let n=await get('/api/news'),events=n.events||[],arts=await loadArt(events);
  if(!host.isConnected)return;
  const draw=now=>{
    const rows=currentEvents(events,now).slice(0,4);
    mount(host,h('div',{class:'eventhub-compact'},rows.length?rows.map(e=>summary(e,arts,true)):h('div',{class:'small muted eventhub-widget-empty'},t('eventhub.empty')),h('div',{class:'eventhub-widget-meta'},h('button',{class:'btn ghost small',onclick:()=>openRoute('#/events')},t('eventhub.more')),freshness(n,null,true))));
  };
  watchEvents(host,events,draw);
  let refreshSeq=0;
  watchEventFeed(host,async()=>{
    const request=++refreshSeq,next=await get('/api/news'),nextEvents=next.events||[],nextArts=await loadArt(nextEvents);
    if(request!==refreshSeq||!host.isConnected)return;
    n=next;events=nextEvents;arts=nextArts;watchEvents(host,events,draw);
  });
}
