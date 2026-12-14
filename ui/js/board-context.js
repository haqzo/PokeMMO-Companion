// Read-only account-wide context, separate from manual registration.
import { h, get, icon, fmtDate } from './core.js';
import { t, number } from './i18n.js';
export async function loadBoardContext() {
  try { return await get('/api/shinyboard/context'); }
  catch (_) { return {species:{}}; }
}
export function boardEntry(context,name) {
  const key=String(name||'').trim().toLowerCase();
  return Object.hasOwn(context?.species||{},key)?context.species[key]:null;
}
export function boardText(context, entry) {
  if(!entry)return '';
  const parts=[];
  for(const [field,kind,label] of [['owned','shinies','profile.context_owned'],['hunts','hunts','profile.context_hunts'],['goals','goals','profile.context_goals']]){
    if(!entry[field])continue;
    const s=context.sections?.[kind];
    const state=!context.authorized||context.error||s?.error?t('profile.context_cached'):'';
    parts.push(t(label,{count:number(entry[field])})+(state?' · '+state:'')+(s?.updated_at?' · '+fmtDate(s.updated_at):''));
  }
  return parts.join(' | ');
}
export function boardMark(context, name) {
  const entry=boardEntry(context,name);
  if(!entry)return null;
  const title=boardText(context,entry);
  return h('span',{class:'board-context-mark',title,'aria-label':title},
    entry.owned?icon('sparkle'):icon('target'),entry.owned?number(entry.owned):number(entry.hunts||entry.goals));
}
export function boardSummary(context,name,open) {
  const entry=boardEntry(context,name);
  if(!entry)return null;
  return h('div',{class:'card stack tight board-summary'},
    h('div',{class:'row'},icon('sparkle'),h('strong',{class:'grow'},'ShinyBoard'),h('span',{class:'tiny muted'},t('profile.account_wide'))),
    h('div',{class:'small'},boardText(context,entry)),
    h('div',{class:'row wrap'},entry.owned?h('button',{class:'btn ghost small',onclick:()=>open('#/collection/shinies?species='+encodeURIComponent(name))},t('profile.shinies'),icon('chev')):null,
      entry.hunts?h('button',{class:'btn ghost small',onclick:()=>open('#/collection/hunts?species='+encodeURIComponent(name))},t('profile.hunts'),icon('chev')):null,
      entry.goals?h('button',{class:'btn ghost small',onclick:()=>open('#/collection/hunts?goalSpecies='+encodeURIComponent(name))},t('profile.goals'),icon('chev')):null));
}
