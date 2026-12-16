// Local-only, deterministic entity search foundation shared with the link picker.
// Canonical identities are never merged by label, alias, or search relevance.
import { searchText } from './game-locale.js';
const norm=value=>searchText(value).replace(/\s+/gu,' ');
export function createEntityIndex(pool){
  const entries=[],seen=new Set();
  for(const entry of pool){
    const key=entry.kind+'\u0000'+entry.ref;
    if(seen.has(key))continue;
    seen.add(key);
    const names=[norm(entry.display),norm(entry.label)].filter(Boolean);
    const aliases=[entry.ref,entry.sub,entry.canonicalSub,...(entry.aliases||[])].map(norm).filter(Boolean);
    entries.push({entry,names,aliases,all:[...names,...aliases].join(' ')});
  }
  return {search(query,{kind='all',limit=80}={}){
    const q=norm(String(query??'').slice(0,120)),tokens=q.split(' ').filter(Boolean);
    const exactId=/^#?\d+$/.test(q)?Number(q.replace('#','')):null;
    const hits=[];
    entries.forEach((row,order)=>{
      const p=row.entry;
      if(kind!=='all'&&p.kind!==kind)return;
      let rank=0;
      if(q){
        if(row.names.includes(q)||((p.kind==='species'||p.kind==='item')&&exactId!==null&&Number(p.ref)===exactId))rank=0;
        else if(row.aliases.includes(q))rank=1;
        else if(row.names.some(n=>n.startsWith(q)))rank=2;
        else if(row.aliases.some(n=>n.startsWith(q)))rank=3;
        else if(row.names.some(n=>n.includes(q)))rank=4;
        else if(tokens.every(token=>row.all.includes(token)))rank=5;
        else return;
      }
      hits.push({p,rank,order});
    });
    hits.sort((a,b)=>a.rank-b.rank||a.order-b.order);
    return hits.slice(0,Math.max(0,Math.min(100,Number.isInteger(limit)?limit:80))).map(x=>x.p);
  }};
}

// Session-local history, bounded and never sent to providers or written to disk.
const recentRoutes=[], recentQueries=[];
function remember(list,value,limit){
  const at=list.indexOf(value);if(at!==-1)list.splice(at,1);
  list.unshift(value);list.splice(limit);
}
export function recordViewedResource(route){
  if(typeof route!=='string')return;
  const path=route.split('?')[0];
  if(path.startsWith('#/')&&path.length<=512)remember(recentRoutes,path,12);
}
export function recordSearchQuery(query){
  const value=typeof query==='string'?query.trim().slice(0,120):'';
  if(value)remember(recentQueries,value,8);
}
export function recentSearchHistory(){return {routes:[...recentRoutes],queries:[...recentQueries]};}
export function clearSearchHistory(){recentRoutes.length=0;recentQueries.length=0;}
