import {h} from './core.js';
import {t,number} from './i18n.js';
const ns='http://www.w3.org/2000/svg';
export function trendView(record){
  const trend=record?.trend;
  const text=trend?`${trend.change>0?'↑ ':trend.change<0?'↓ ':''}${trend.percent>0?'+':''}${number(trend.percent,{maximumFractionDigits:2})}% · ${trend.change>0?'+':''}${number(trend.change)} ¥`:'—';
  const cls=trend?.direction==='up'?'hub-trend-up':trend?.direction==='down'?'hub-trend-down':'muted';
  const wrap=h('div',{class:'hub-workbench-trend '+cls},text,record?.cached?' · '+t('market.old_short'):'');
  if(trend)wrap.title=new Date(trend.from_at*1000).toISOString()+' → '+new Date(trend.to_at*1000).toISOString();
  const series=record?.spark||[],points=series.flat();
  if(points.length<2)return wrap;
  const minX=Math.min(...points.map(p=>p[0])),maxX=Math.max(...points.map(p=>p[0])),minY=Math.min(...points.map(p=>p[1])),maxY=Math.max(...points.map(p=>p[1]));
  const x=p=>2+(p[0]-minX)/Math.max(1,maxX-minX)*68,y=p=>maxY===minY?11:20-(p[1]-minY)/(maxY-minY)*18;
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 72 22');svg.setAttribute('width','72');svg.setAttribute('height','22');svg.setAttribute('aria-hidden','true');
  for(const s of series){if(s.length===1){const c=document.createElementNS(ns,'circle');c.setAttribute('cx',x(s[0]));c.setAttribute('cy',y(s[0]));c.setAttribute('r','1.5');c.setAttribute('fill','currentColor');svg.append(c);}else{const p=document.createElementNS(ns,'polyline');p.setAttribute('points',s.map(v=>`${x(v)},${y(v)}`).join(' '));p.setAttribute('fill','none');p.setAttribute('stroke','currentColor');p.setAttribute('stroke-width','1.3');svg.append(p);}}
  wrap.append(svg);return wrap;
}
