// Contextual reference prices use the existing shared market service.
import { h, mount } from './core.js';
import { t, number } from './i18n.js';
import { watchMarket, refreshMarket, marketPriceText, marketObservationText, marketStateText, marketSourceLink } from './market.js';

const STANDARD=new Set(['poke','great','ultra']);
function budget(item,row,count){
  return STANDARD.has(row.key)&&row.confirmed===true&&marketPriceText(item)&&
    Number.isSafeInteger(count)&&count>0?'≈ ¥'+number(BigInt(item.price)*BigInt(count)):'—';
}
export function gameplayMarketPanel({kind,openItem}){
  const capture=kind==='capture';
  let rows=[],data=null,off=null;
  const body=h('div',{class:'stack tight'});
  const node=h('details',{class:'card hub-gameplay '+(capture?'hub-gameplay-catch':'hub-gameplay-training'),hidden:true},
    h('summary',{class:'small'},t(capture?'market.catch_compare':'market.training_compare')),body);
  function paint(next){
    data=next;
    const enabled=!!data?.status?.enabled;
    node.hidden=!enabled||!rows.length;
    if(!enabled){node.open=false;mount(body);return;}
    if(node.hidden||!node.open){mount(body);return;}
    const prices=data[kind]||{};
    const cells=rows.map(row=>{
      const item=prices[row.key],price=marketPriceText(item);
      const label=item?.local_id?h('button',{class:'btn ghost small',type:'button',
        title:t('market.open_reference_item'),onclick:()=>openItem(item.local_id)},row.label):h('span',null,row.label);
      const info=price?marketObservationText(item)+(item.observation_state==='stale'?' · '+t('market.old_observation'):''):
        t('market.item_'+(data.status.checking?'checking':item?.state||'unmapped'));
      return h('tr',{dataset:{marketKey:row.key}},h('td',null,label),
        h('td',null,h('strong',{class:'hub-gameplay-price'},price||'—'),
          h('div',{class:'tiny muted hub-gameplay-observation'},info)),
        capture?h('td',{class:'hub-gameplay-90'},budget(item,row,row.n90)):null,
        capture?h('td',{class:'hub-gameplay-99'},budget(item,row,row.n99)):null);
    });
    const covered=rows.filter(row=>!!marketPriceText(prices[row.key])).length;
    mount(body,h('div',{class:'row wrap small muted'},h('span',{class:'grow'},marketStateText(data.status)),marketSourceLink()),
      h('div',{class:'small muted'},t('market.gameplay_coverage',{covered:number(covered),total:number(rows.length)})),
      h('div',{style:{overflowX:'auto'}},h('table',{class:'table compact'},
        h('thead',null,h('tr',null,[t(capture?'ui.catch_ball':'market.training_item'),t('market.price_label'),
          ...(capture?[t('market.catch_budget_90'),t('market.catch_budget_99')]:[])].map(label=>h('th',{scope:'col'},label)))),
        h('tbody',null,cells))),
      h('div',{class:'tiny muted'},t(capture?'market.catch_budget_note':'market.training_note')),
      h('div',{class:'tiny muted'},t('market.disclaimer')));
  }
  node.addEventListener('toggle',()=>{
    if(node.open&&node.isConnected&&!node.hidden){paint(data);refreshMarket().catch(()=>{});}
    else if(!node.open)mount(body);
  });
  return {node,bind:()=>{off?.();off=watchMarket(node,paint,{fetch:false});return ()=>{off?.();off=null;};},
    setRows:value=>{rows=value||[];paint(data);}};
}
