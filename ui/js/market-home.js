// Optional Home view of the existing favourites and cached market snapshot.
// No provider demand, polling, extra watchlist storage, or automatic connection.
import { h, mount, get, icon, on } from './core.js';
import { t, lang, number } from './i18n.js';
import { itemLabel, compareLabels } from './game-locale.js';
import { watchMarket, marketPriceText, marketObservationText, marketStateText, marketSourceLink } from './market.js';

export function homeMarketCard({openItem,openMarket,connect}){
  let active=false,seq=0,catalog=null,data=null;
  const rows=h('div',{class:'stack tight home-market-rows'});
  const status=h('div',{class:'small muted home-market-status','aria-live':'polite'});
  const settings=h('button',{class:'btn ghost small',onclick:connect},t('market.hub_connection'));
  const node=h('section',{class:'card home-market stack tight'},
    h('div',{class:'card-head'},h('h2',null,t('ui.market_watchlist')),
      h('div',{class:'right'},h('button',{class:'btn ghost small',onclick:openMarket},t('market.hub_title'),icon('chev')))),
    h('div',{class:'row wrap'},status,h('span',{class:'grow'}),marketSourceLink()),rows,settings,
    h('div',{class:'tiny muted'},t('market.home_cache_note')),
    h('div',{class:'tiny muted'},t('market.disclaimer')));
  function paint(){
    if(!active||!node.isConnected)return;
    const enabled=!!data?.status?.enabled;
    status.textContent=data?marketStateText(data.status):t('market.item_checking');
    settings.hidden=enabled;
    if(!catalog){mount(rows,h('div',{class:'small muted'},t('market.item_checking')));return;}
    if(!catalog.available){mount(rows,h('div',{class:'small muted'},t('market.hub_unavailable')));return;}
    const favs=(catalog.items||[]).filter(i=>i.fav&&i.category!=='placeholder')
      .sort((a,b)=>compareLabels(itemLabel(a),itemLabel(b))||a.id-b.id);
    mount(rows,favs.length?favs.slice(0,5).map(i=>{
      const item=enabled?data.items?.[String(i.id)]:null;
      const price=marketPriceText(item);
      const note=price?marketObservationText(item)+(item.observation_state==='stale'?' · '+t('market.old_short'):''):
        enabled?t('market.item_'+(item?.state||'unmapped')):'';
      return h('button',{class:'home-context-row home-market-item',dataset:{homeMarketItem:i.id},onclick:()=>openItem(i.id)},
        i.icon?h('img',{class:'pixel',src:i.icon,width:28,height:28,alt:'',loading:'lazy'}):icon('bag'),
        h('div',{class:'grow'},h('strong',{class:'small'},itemLabel(i)),note?h('div',{class:'tiny muted'},note):null),
        h('strong',{class:'small home-market-price'},price||'—'));
    }):h('div',{class:'small muted'},t('market.hub_fav_none')),
      favs.length>5?h('div',{class:'tiny muted'},'+'+number(favs.length-5)):null);
  }
  async function reload(){
    const n=++seq;
    try{const next=await get('/api/items?lang='+lang());if(active&&n===seq){catalog=next;paint();}}
    catch{if(active&&n===seq){catalog={available:false};paint();}}
  }
  return {node,bind:()=>{
    active=true;
    const off=[watchMarket(node,next=>{data=next;paint();},{fetch:false}),on('items',reload),on('reference',reload)];
    reload();
    return ()=>{active=false;seq++;off.forEach(fn=>fn());};
  }};
}
