import {h,mount,get,post,on,toast} from './core.js';
import {t,number} from './i18n.js';
import {itemLabel} from './game-locale.js';
import {holdingEstimate} from './market-workbench.mjs';
const endpoint='/api/market/personal';
export function marketPersonal(catalog,changed){
  let records={watch:[],holdings:[]}, selected=null, editing=null, closed=false, seq=0, busy=false, ready=false, values={}, sourceCached=false;
  const node=h('section',{class:'card stack tight hub-personal'});
  const status=h('div',{class:'small muted','aria-live':'polite'});
  const watch=h('button',{class:'btn ghost small',disabled:true,onclick:()=>{if(selected)mutate({action:isWatched(selected.id)?'unwatch':'watch',item_id:selected.id});}});
  const selection=h('strong',null,t('market.workbench_select'));
  const quantity=h('input',{class:'input',type:'number',min:1,max:10**12,step:1,required:true});
  const cost=h('input',{class:'input',type:'number',min:1,max:10**12,step:1,required:true});
  const save=h('button',{class:'btn small',type:'submit'},t('common.save'));
  const cancel=h('button',{class:'btn ghost small',type:'button',onclick:()=>resetEditor()},t('common.cancel'));
  const form=h('form',{class:'row wrap hub-holding-form',onsubmit:e=>{e.preventDefault();if(!selected||busy)return;const q=Number(quantity.value),p=Number(cost.value);try{holdingEstimate(q,p,null);}catch{status.textContent=t('market.workbench_invalid');return;}mutate({action:'save',...(editing?{id:editing}:{}),item_id:selected.id,quantity:q,unit_cost:p},true);}},h('label',{class:'stack tight'},t('market.workbench_quantity'),quantity),h('label',{class:'stack tight'},t('market.workbench_cost_unit'),cost),save,cancel);
  const list=h('div',{class:'stack tight'}), totals=h('div',{class:'small'});
  mount(node,h('h3',null,t('market.workbench_investments')),h('div',{class:'tiny muted'},t('market.workbench_investment_note')),h('div',{class:'row wrap'},selection,watch),form,status,totals,list);
  function isWatched(id){return records.watch.some(x=>x.item_id===id&&x.identity_matches);}
  function resetEditor(){editing=null;quantity.value='';cost.value='';updateEditor();}
  function updateEditor(){selection.textContent=selected?itemLabel(selected):t('market.workbench_select');watch.textContent=t(selected&&isWatched(selected.id)?'market.workbench_unwatch':'market.workbench_watch');watch.disabled=!selected||busy||!ready;quantity.disabled=cost.disabled=save.disabled=!selected||busy||!ready;cancel.hidden=!editing;}
  function currency(n){return n===null?'—':'¥'+number(n);}
  function signed(n){return n===null?'—':(n>0?'+':n<0?'−':'')+currency(Math.abs(n));}
  function percent(n){return Number.isFinite(n)?' ('+(n>0?'+':'')+number(n,{maximumFractionDigits:2})+'%)':'';}
  function draw(){
    if(closed)return;updateEditor();let costTotal=0,valueTotal=0,complete=true,stale=sourceCached;
    const rows=records.holdings.map(row=>{
      const item=row.identity_matches?catalog().find(i=>i.id===row.item_id):null;
      let estimate;try{estimate=holdingEstimate(row.quantity,row.unit_cost,item?values[String(row.item_id)]:null);}catch{estimate={cost:row.quantity*row.unit_cost,estimatedValue:null,change:null,percent:null,stale:null};}
      costTotal+=estimate.cost;if(estimate.estimatedValue===null)complete=false;else valueTotal+=estimate.estimatedValue;stale=stale||!!estimate.stale;
      const edit=h('button',{class:'btn ghost small',disabled:!item||busy,onclick:()=>{selected=item;editing=row.id;quantity.value=row.quantity;cost.value=row.unit_cost;updateEditor();quantity.focus();}},t('common.edit'));
      const del=h('button',{class:'btn ghost small',disabled:busy,onclick:()=>{if(confirm(t('market.workbench_delete')))mutate({action:'remove',id:row.id});}},t('common.delete'));
      return h('div',{class:'card row wrap hub-holding-row'},item?.icon?h('img',{src:item.icon,width:28,height:28,class:'pixel',alt:''}):null,h('div',{class:'grow'},h('strong',null,item?itemLabel(item):row.item_name),h('div',{class:'tiny muted'},number(row.quantity)+' × '+currency(row.unit_cost)),!item?h('div',{class:'tiny muted'},t('market.workbench_identity')):null),h('div',null,h('div',null,currency(estimate.estimatedValue)),h('div',{class:estimate.change>0?'hub-trend-up':estimate.change<0?'hub-trend-down':'muted'},signed(estimate.change)+percent(estimate.percent)+((estimate.stale||sourceCached)&&estimate.estimatedValue!==null?' · '+t('market.old_short'):''))),edit,del);
    });
    if(!Number.isSafeInteger(costTotal)||!Number.isSafeInteger(valueTotal))complete=false;
    totals.textContent=t('market.workbench_total_cost')+': '+(Number.isSafeInteger(costTotal)?currency(costTotal):'—')+' · '+t('market.workbench_total_value')+': '+(complete?currency(valueTotal):'—')+' · '+t('market.workbench_change')+': '+(complete?signed(valueTotal-costTotal)+percent(costTotal>0?(valueTotal-costTotal)/costTotal*100:null):'—')+(stale?' · '+t('market.old_short'):'');
    mount(list,rows.length?rows:h('div',{class:'small muted'},t('common.empty')));
  }
  async function reload(){const n=++seq;try{const data=await get(endpoint);if(!closed&&n===seq){records=data;ready=true;if(editing&&!records.holdings.some(r=>r.id===editing))resetEditor();draw();changed();}}catch{if(!closed&&n===seq)status.textContent=t('market.action_failed');}}
  async function mutate(body,reset=false){if(busy||closed||!ready)return;busy=true;draw();status.textContent='';try{await post(endpoint,body);if(!closed&&reset)resetEditor();}catch{if(!closed)status.textContent=t('market.action_failed');}finally{busy=false;if(!closed){draw();await reload();}}}
  const off=on('documents',d=>{if(!d?.kind||d.kind==='market_personal')reload();});reload();
  return {node,isWatched,canMutate:()=>ready&&!busy,toggleWatch:item=>mutate({action:isWatched(item.id)?'unwatch':'watch',item_id:item.id}),watchIds:()=>records.watch.filter(x=>x.identity_matches).map(x=>x.item_id),select:item=>{if(item?.id!==selected?.id){selected=item;resetEditor();}else updateEditor();},update:(data,cached=false)=>{values=data;sourceCached=cached;draw();},dispose:()=>{closed=true;seq++;off();}};
}
