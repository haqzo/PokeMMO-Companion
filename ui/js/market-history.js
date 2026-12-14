// Provider observations, drawn locally in the active theme. No remote chart
// library, fabricated points, bulk history requests or inferred sales.
import { h, mount, get, post, on } from './core.js';
import { t, number, locale } from './i18n.js';
import { watchMarket, marketSourceLink, marketDate } from './market.js';
import { intervalChange } from './market-workbench.mjs';

const DAY=86400, ranges=['7d','1m','3m','6m','ytd','1y','all'];
const fmtDay=x=>new Intl.DateTimeFormat(locale(),{dateStyle:'medium',timeZone:'UTC'}).format(new Date(x*1000));
const fmtTime=x=>new Intl.DateTimeFormat(locale(),{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'}).format(new Date(x*1000))+' UTC';
function groups(rows,price=false){
  const out=[];
  for(const [x,y] of rows){
    if(price&&y===0)continue;
    const prev=out.at(-1);
    if(prev?.x===x)prev.ys.push(y);else out.push({x,ys:[y]});
  }
  return out;
}
function nearest(rows,x){
  if(!rows.length)return null;
  let lo=0,hi=rows.length-1;
  while(lo<hi){const m=(lo+hi)>>1;if(rows[m].x<x)lo=m+1;else hi=m;}
  return lo&&Math.abs(rows[lo-1].x-x)<=Math.abs(rows[lo].x-x)?rows[lo-1]:rows[lo];
}
function cutoff(key,end){
  if(key==='7d')return end-7*DAY;
  const d=new Date(end*1000);
  if(key==='ytd')return Date.UTC(d.getUTCFullYear(),0,1)/1000;
  const months={'1m':1,'3m':3,'6m':6,'1y':12}[key];
  if(!months)return 0;
  const date=d.getUTCDate();d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()-months);
  const last=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate();
  d.setUTCDate(Math.min(date,last));return Math.floor(d.getTime()/1000);
}
export function historyGraph(data){
  const price=groups(data.price||[],true),quantity=groups(data.quantity||[]),listings=groups(data.listings||[]);
  const all=[...price,...quantity,...listings];
  if(!all.length)return {node:h('div',{class:'small muted hub-history-empty'},t('market.history_empty')),dispose:()=>{}};
  const first=all.reduce((a,p)=>Math.min(a,p.x),Infinity),last=all.reduce((a,p)=>Math.max(a,p.x),0);
  const end=Math.max(first+1,last,data.now||last),start=Math.min(first,end-1);
  let from=Math.max(start,cutoff('6m',end)),to=end,selected='6m',cursor=to;
  if(from>=to)from=start;
  const buttons=h('div',{class:'row wrap hub-history-ranges',role:'group','aria-label':t('market.history_period')});
  const dates=h('div',{class:'small muted hub-history-dates'});
  const readout=h('div',{class:'hub-history-readout small'});
  const deltas=h('div',{class:'row wrap small hub-history-deltas'});
  const canvases=[h('canvas',{class:'hub-history-price-plot','aria-label':t('market.history_price'),role:'img'}),h('canvas',{class:'hub-history-quantity-plot','aria-label':t('market.history_supply'),role:'img'})];
  if(listings.length)canvases.push(h('canvas',{class:'hub-history-quantity-plot','aria-label':t('market.history_listings'),role:'img'}));
  const overview=h('canvas',{class:'hub-history-overview',role:'img','aria-label':t('market.history_navigator')});
  const control=(name,lo,hi,value,step)=>h('input',{type:'range',min:lo,max:hi,value,step,'aria-label':name});
  const left=control(t('market.history_start'),start,end,from,1),right=control(t('market.history_end'),start,end,to,1);
  const seek=control(t('market.history_cursor'),from,to,to,1);
  const node=h('div',{class:'stack tight hub-history-graph'},h('div',{class:'row wrap hub-history-controls'},buttons,h('span',{class:'grow'}),dates),
    h('div',{class:'hub-history-panel'},h('div',{class:'small hub-history-price-label'},t('market.history_price')),canvases[0]),
    h('div',{class:'hub-history-panel'},h('div',{class:'small hub-history-quantity-label'},t('market.history_supply')),canvases[1]),
    listings.length?h('div',{class:'hub-history-panel'},h('div',{class:'small'},t('market.history_listings')),canvases[2]):null,
    h('div',{class:'hub-history-panel'},h('div',{class:'tiny muted'},t('market.history_navigator')),overview,
      h('div',{class:'hub-history-bounds'},h('label',{class:'row tiny muted'},h('span',null,t('market.history_start')),left),
      h('label',{class:'row tiny muted'},h('span',null,t('market.history_end')),right))),
    deltas,readout,h('label',{class:'row tiny muted hub-history-seek'},h('span',null,t('market.history_cursor')),seek),
    h('p',{class:'tiny muted',style:{margin:0}},t('market.history_note')));
  const labels={'7d':'market.history_7d','1m':'market.history_1m','3m':'market.history_3m','6m':'market.history_6m','ytd':'market.history_ytd','1y':'market.history_1y','all':'common.all'};
  for(const key of ranges)buttons.append(h('button',{class:'btn ghost small',dataset:{historyRange:key},'aria-pressed':String(key===selected),onclick:()=>{
    selected=key;to=end;from=key==='all'?start:Math.max(start,cutoff(key,end));if(from>=to)from=start;cursor=to;sync();
  }},t(labels[key])));
  function visible(rows){return rows.filter(p=>p.x>=from&&p.x<=to);}
  function plot(canvas,rows,lo,hi,kind,mini=false){
    const w=canvas.clientWidth,H=canvas.clientHeight;if(!w||!H)return;
    const dpr=Math.min(2,window.devicePixelRatio||1),width=Math.round(w*dpr),height=Math.round(H*dpr);
    if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
    const c=canvas.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,H);
    const style=getComputedStyle(node),color=style.getPropertyValue(kind==='price'?'--good':'--link').trim(),muted=style.getPropertyValue('--text-muted').trim();
    const l=mini?2:Math.min(76,Math.max(50,w*.17)),r=8,top=6,b=mini?5:21;
    const W=Math.max(1,w-l-r),Y=Math.max(1,H-top-b);
    const x=p=>l+(p-lo)/Math.max(1,hi-lo)*W;
    const values=rows.filter(p=>p.x>=lo&&p.x<=hi);
    if(!values.length){c.fillStyle=muted;c.font='11px sans-serif';c.fillText(t('market.history_empty_period'),8,H/2,Math.max(1,w-16));return;}
    let low=Infinity,high=-Infinity;
    for(const p of values)for(const y of p.ys){low=Math.min(low,y);high=Math.max(high,y);}
    if(low===high){low=Math.max(0,low-Math.max(1,low*.05));high+=Math.max(1,high*.05);}
    const y=v=>top+(high-v)/(high-low)*Y;
    c.font='10px sans-serif';c.lineWidth=1;c.strokeStyle=style.getPropertyValue('--border-strong').trim();c.fillStyle=muted;
    if(!mini)for(let i=0;i<3;i++){const pos=top+i*Y/2;c.beginPath();c.moveTo(l,pos);c.lineTo(w-r,pos);c.stroke();c.fillText((kind==='price'?'¥':'')+number(Math.round(high-(high-low)*i/2)),2,Math.min(top+Y,Math.max(top+9,pos+3)),l-5);}
    c.save();c.beginPath();c.rect(l,top,W,Y+1);c.clip();c.strokeStyle=color;c.fillStyle=color;c.lineWidth=1.5;
    c.beginPath();let prev=null;
    for(const p of values){
      if(p.ys.length!==1){prev=null;continue;}
      if(!prev||p.x-prev.x>14*DAY)c.moveTo(x(p.x),y(p.ys[0]));else c.lineTo(x(p.x),y(p.ys[0]));
      prev=p;
    }c.stroke();
    // Display all observed values, including isolated and contradictory samples.
    c.beginPath();
    for(const p of values)for(const v of p.ys){const xx=x(p.x),yy=y(v),radius=p.ys.length>1?2.3:values.length>1500?.75:1.35;c.moveTo(xx+radius,yy);c.arc(xx,yy,radius,0,Math.PI*2);}
    c.fill();
    if(mini){c.fillStyle=style.getPropertyValue('--accent-soft').trim();c.fillRect(x(from),top,Math.max(1,x(to)-x(from)),Y);}
    else if(cursor>=lo&&cursor<=hi){c.strokeStyle=muted;c.setLineDash([3,3]);c.beginPath();c.moveTo(x(cursor),top);c.lineTo(x(cursor),top+Y);c.stroke();}
    c.restore();c.setLineDash([]);c.fillStyle=muted;
    if(!mini){const label=x=>new Intl.DateTimeFormat(locale(),{month:'short',day:'numeric',timeZone:'UTC'}).format(new Date(x*1000));const ticks=w>500?5:w>290?3:2;for(let i=0;i<ticks;i++){const stamp=lo+(hi-lo)*i/(ticks-1),text=label(stamp);c.fillText(text,Math.max(l,Math.min(w-r-c.measureText(text).width,x(stamp)-c.measureText(text).width/2)),H-3);}}
  }
  let frame=0,disposed=false;
  function draw(){
    if(disposed||!node.isConnected)return;
    const a=visible(price),b=visible(quantity),c=visible(listings);
    if(listings.length)plot(canvases[2],c,from,to,'listings');
    plot(canvases[0],a,from,to,'price');plot(canvases[1],b,from,to,'quantity');plot(overview,price,start,end,'price',true);
    const detail=(rows,label,prefix)=>{const p=nearest(rows,cursor);if(!p)return h('span',{class:'muted'},label+' —');const shown=p.ys.slice(0,6).map(v=>prefix+number(v)).join(' / ');return h('div',null,h('strong',null,label+' '+shown+(p.ys.length>6?' …':'')),h('div',{class:'tiny muted'},fmtTime(p.x)+(p.ys.length>1?' · '+t('market.history_multiple',{n:number(p.ys.length)}):'')));};
    mount(readout,detail(a,t('market.history_price'),'¥'),detail(b,t('market.history_supply'),''),listings.length?detail(c,t('market.history_listings'),''):null);
    const delta=(rows,label,positive)=>{
      const d=intervalChange(rows,from,to,{positive});
      const value=d?(d.change>0?'+':'')+number(d.change)+(d.percent===null?'':' ('+(d.percent>0?'+':'')+number(d.percent,{maximumFractionDigits:2})+'%)'):'—';
      return h('span',{class:d?.direction==='up'?'hub-trend-up':d?.direction==='down'?'hub-trend-down':'muted',title:d?fmtTime(d.from)+' → '+fmtTime(d.to):''},label+': '+value);
    };
    mount(deltas,h('span',{class:'muted'},t('market.workbench_observed_change')),delta(data.price||[],t('market.history_price'),true),delta(data.quantity||[],t('market.history_supply'),false),listings.length?delta(data.listings,t('market.history_listings'),false):null);
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw();});}
  function sync(){
    dates.textContent=fmtDay(from)+' – '+fmtDay(to)+' · UTC';
    left.value=from;right.value=to;seek.min=from;seek.max=to;seek.value=cursor;
    left.setAttribute('aria-valuetext',fmtDay(from));right.setAttribute('aria-valuetext',fmtDay(to));seek.setAttribute('aria-valuetext',fmtTime(cursor));
    for(const b of buttons.children){b.setAttribute('aria-pressed',String(b.dataset.historyRange===selected));b.classList.toggle('active',b.dataset.historyRange===selected);}
    schedule();
  }
  left.addEventListener('input',()=>{selected='custom';from=Math.min(+left.value,to-1);cursor=Math.max(from,Math.min(cursor,to));sync();});
  right.addEventListener('input',()=>{selected='custom';to=Math.max(+right.value,from+1);cursor=Math.max(from,Math.min(cursor,to));sync();});
  seek.addEventListener('input',()=>{cursor=+seek.value;seek.setAttribute('aria-valuetext',fmtTime(cursor));schedule();});
  const timestamps=[...new Set(all.map(p=>p.x))].sort((a,b)=>a-b);
  seek.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(e.key))return;e.preventDefault();const step=['ArrowLeft','ArrowDown'].includes(e.key)?-1:1;const stamps=timestamps.filter(x=>x>=from&&x<=to);const next=step<0?stamps.findLast(x=>x<cursor):stamps.find(x=>x>cursor);if(next!=null){cursor=next;seek.value=next;seek.setAttribute('aria-valuetext',fmtTime(cursor));schedule();}});
  for(const canvas of canvases)canvas.addEventListener('pointermove',e=>{const box=canvas.getBoundingClientRect(),l=Math.min(76,Math.max(50,box.width*.17));cursor=Math.round(from+Math.max(0,Math.min(1,(e.clientX-box.left-l)/Math.max(1,box.width-l-8)))*(to-from));seek.value=cursor;seek.setAttribute('aria-valuetext',fmtTime(cursor));schedule();});
  const observer=new ResizeObserver(schedule);for(const canvas of [...canvases,overview])observer.observe(canvas);
  sync();
  return {node,dispose:()=>{disposed=true;observer.disconnect();cancelAnimationFrame(frame);}};
}

export function itemHistoryCard(id,{onAvailability=()=>{},visible=()=>[],autoLoad=()=>true}={}){
  const status=h('div',{class:'small muted hub-history-status','aria-live':'polite'});
  const content=h('div',{class:'stack tight hub-history-content'});
  const path='/api/market/hub/history/'+id;
  let active=false,enabled=false,seq=0,graph=null,key=null,timer=null,autoTimer=null,pending=false,readError=false,requestError=false;
  const eligible=()=>active&&enabled&&node.isConnected&&!document.hidden&&autoLoad()&&node.getClientRects().length&&!node.closest('[inert]');
  function clearTimers(){
    if(timer!==null)clearTimeout(timer);timer=null;
    if(autoTimer!==null)clearTimeout(autoTimer);autoTimer=null;
  }
  async function requestHistory(){
    if(!eligible()||pending)return;
    pending=true;seq++;load.hidden=true;load.disabled=true;
    status.textContent=t('market.history_loading');
    try{
      const data=await post(path,{visible:visible()});
      // Another window winning the shared gate is not a completed attempt.
      requestError=!!data?.can_load&&data.state==='idle';
    }catch{requestError=true;}
    finally{
      pending=false;
      if(active&&enabled)await read();
    }
  }
  async function retry(){
    if(!eligible()||pending)return;
    if(readError){readError=false;await read();return;}
    requestError=false;
    await requestHistory();
  }
  const load=h('button',{class:'btn small hub-history-load',hidden:true,disabled:true,onclick:retry},t('market.history_retry'));
  const node=h('section',{class:'card stack tight hub-history',hidden:true,dataset:{summarySection:'history'}},
    h('div',{class:'row wrap'},h('h3',{class:'grow'},t('market.history_title')),marketSourceLink()),status,load,content);
  function reset(){graph?.dispose();graph=null;key=null;mount(content);}
  function paint(data){
    if(!active||!enabled||!node.isConnected)return;
    const state=data.state;
    node.hidden=['disabled','unmapped','not_tradable'].includes(state);
    node.dataset.historyState=state;
    onAvailability(!node.hidden);
    if(node.hidden){clearTimers();reset();return;}
    if(state==='ready'||state==='loading')requestError=false;
    const failed=requestError||state==='unavailable';
    load.hidden=!failed;
    load.disabled=pending||!data.can_load;
    const waiting=state==='idle'&&!data.can_load;
    const message=requestError?'market.history_unavailable':pending?'market.history_loading':waiting?'market.history_waiting':'market.history_'+state;
    const now=Number.isFinite(data.now)?data.now:Date.now()/1000;
    status.textContent=t(message)+(data.fetched_at?' · '+t('market.last_check',{date:marketDate(data.fetched_at)}):'')+
      (!data.can_load&&data.retry_at>now&&state!=='loading'&&state!=='ready'?' · '+t('market.next_check',{date:marketDate(data.retry_at)}):'');
    const next=data.fetched_at||null;
    if(next!==key){reset();if(next){graph=historyGraph(data);mount(content,graph.node);key=next;}}
    if(timer!==null)clearTimeout(timer);timer=null;
    // Service clock and server-side cache/cooldown are authoritative.
    if(state==='loading'&&eligible())timer=setTimeout(read,1500);
    else if(!data.can_load&&data.retry_at>now)timer=setTimeout(read,Math.min(2147480000,Math.max(500,(data.retry_at-now)*1000+250)));
    else if(!data.can_load&&['idle','cached','unavailable'].includes(state)&&eligible())timer=setTimeout(read,1500);
    if(data.can_load&&!failed&&!pending&&eligible()){
      if(autoTimer===null)autoTimer=setTimeout(()=>{autoTimer=null;requestHistory();},150);
    }else if(autoTimer!==null){clearTimeout(autoTimer);autoTimer=null;}
  }
  async function read(){
    if(!active||!enabled||!node.isConnected)return;
    const request=++seq;
    try{
      const data=await get(path);
      if(request===seq){readError=false;paint(data);}
    }catch{
      if(request===seq&&active&&enabled){
        readError=true;clearTimers();node.hidden=false;onAvailability(true);
        status.textContent=t('market.state_unavailable');
        load.hidden=false;load.disabled=pending;
      }
    }
  }
  return {node,activate:read,bind:()=>{
    active=true;
    const off=watchMarket(node,data=>{
      enabled=!!data.status.enabled;
      if(!enabled){seq++;node.hidden=true;onAvailability(false);clearTimers();reset();readError=false;requestError=false;load.hidden=true;}
      else read();
    },{fetch:false});
    const event=on('market.hub.history',read);
    document.addEventListener('visibilitychange',read);
    return ()=>{active=false;seq++;off();event();document.removeEventListener('visibilitychange',read);reset();clearTimers();};
  }};
}
