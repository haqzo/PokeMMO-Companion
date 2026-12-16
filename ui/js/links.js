import { lang, t, uiLabel } from './i18n.js';
import { formLabel, gameTerm, itemCategory, itemLabel, speciesLabel } from './game-locale.js';
import { createEntityIndex, recentSearchHistory, recordSearchQuery, clearSearchHistory } from './entity-search.js';
// Shared entity links between the connected tools (Notes ↔ Pokédex, Items, Locations, Box, Guides).
import { h, mount, icon, get, api, post, modal, toast, debounce, relTime, pad3, spriteOrFallback, POPOUT, SHELL } from './core.js';

export const LINK_META = {
  species: { label: 'Pokémon', icon: 'dex', route: (r) => '#/pokedex/' + r },
  item: { label: 'Item', icon: 'bag', route: (r) => '#/tools/items/' + r },
  location: { label: 'Location', icon: 'map', route: (r) => '#/tools/locations/' + encodeURIComponent(r) },
  custom_guide: { label: 'My guide', icon: 'list', route: (r) => '#/guides/mine/' + r },
  owned: { label: 'Box entry', icon: 'box', route: (r) => '#/collection/pokemon/' + r },
  note: { label: 'Note', icon: 'note', route: (r) => '#/tools/notes/' + r },
  breeding_plan: { label: 'Breeding plan', icon: 'egg', route: (r) => `#/tools/breeding?tab=plan&plan=${r}` },
  guide: { label: 'Storyline guide', icon: 'guides', route: () => '#/guides/storyline' },
  guide_step: { label: 'Guide step', icon: 'guides', route: () => '#/guides?jump=1' },
};

export function openRoute(route) {
  if (!POPOUT) { location.hash = route; return; }
  if (SHELL === 'qt') { post('/api/shell/command', { action: 'navigate_main', route }); return; }
  if (window.opener && !window.opener.closed) { window.opener.location.hash = route; window.opener.focus(); }
  else toast(t('personal.link_main_required'), { kind: 'warn' });
}

/** Open the canonical item detail through the existing workspace, retaining
 * the caller's page, inputs and focus context. No new window system. */
export async function openItemSummary(id){
  if(!Number.isSafeInteger(id)||id<1)return;
  try{const {openPopout}=await import('./shell.js');await openPopout('items','#/item/'+id);}
  catch{toast(t('market.action_failed'),{kind:'warn'});}
}

export function linkChip(l, onRemove) {
  const m = LINK_META[l.kind] || { label: l.kind, icon: 'dots', route: () => '#/home' };
  return h('span', { class: 'link-chip' },
    h('button', { class: 'lc-main', title: t('personal.link_chip_title', { kind: uiLabel(m.label), label: l.label || l.ref }), onclick: () => openRoute(m.route(l.ref)) }, icon(m.icon), h('span', { class: 'ellipsis' }, l.label || `${uiLabel(m.label)} ${l.ref}`)),
    onRemove ? h('button', { class: 'lc-x', title: t('common.remove'), 'aria-label': t('personal.link_remove', { label: l.label || l.ref }), onclick: onRemove }, '✕') : null);
}

/** Search-and-pick dialog for any linkable entity. Resolves {kind, ref, label} or null. */
export async function pickLink(kinds = ['species', 'item', 'location', 'custom_guide', 'owned'], { excludeNote, destinations = null, canOpen = null } = {}) {
  const universal = Array.isArray(destinations);
  const meta = universal ? { ...LINK_META, destination: { label: 'All Tools', icon: 'tools' } } : LINK_META;
  const unavailable = new Set();
  const optional = (promise, kind, fallback = [], always = false) => (universal || always)
    ? promise.catch(error => { if (!universal) return fallback; unavailable.add(kind); return fallback; }) : promise;
  const array = (value) => { if (!Array.isArray(value)) throw Error('Invalid local search response'); return value; };
  const [dex, items, locs, guides, box, notes] = await Promise.all([
    kinds.includes('species') ? optional(get('/api/dex/species?run=none').then(r=>({...r,species:array(r.species)})), 'species', {species: [], forms: []}) : { species: [], forms: [] },
    kinds.includes('item') ? optional(get('/api/items?lang=' + lang()).then(r=>array(r.items)), 'item', [], true) : [],
    kinds.includes('location') ? optional(get('/api/locations').then(r=>array(r.locations)), 'location', [], true) : [],
    kinds.includes('custom_guide') ? optional(get('/api/cguides').then(r=>array(r.guides)), 'custom_guide') : [],
    kinds.includes('owned') ? optional(get('/api/box').then(r=>array(r.entries)), 'owned') : [],
    kinds.includes('note') ? optional(get('/api/notes').then(r=>array(r.notes)), 'note') : []]);
  if (canOpen && !canOpen()) return null;
  // Match alternate form terms to the same parent species link as the Pokédex.
  // Notes store species IDs, not form-specific routes or acquisition claims.
  const formAliases = new Map();
  for (const f of dex.forms || []) {
    const aliases = formAliases.get(f.id) || [];
    aliases.push(f.name, f.form_name, formLabel(f.id, f.form_name));
    formAliases.set(f.id, aliases);
  }
  const pool = [
    ...(destinations || []).map(d => ({kind: 'destination', ref: d.route, label: d.label, display: d.display, aliases: d.aliases || []})),
    ...dex.species.map((s) => ({ kind: 'species', ref: String(s.id), label: s.name, display: speciesLabel(s.id, s.name), sub: '#' + pad3(s.id), aliases: formAliases.get(s.id) || [], icon: s.icon })),
    ...items.filter((i) => i.category !== 'placeholder').map((i) => ({ kind: 'item', ref: String(i.id), label: i.name, display: itemLabel(i), sub: itemCategory(i.category, i.category_label || i.category), canonicalSub: i.category, aliases:[i.search], icon: i.icon })),
    ...locs.map((l) => ({ kind: 'location', ref: l.id, label: l.name, display: gameTerm('location', l.name), sub: gameTerm('region', l.region), canonicalSub: l.region })),
    ...guides.map((g) => ({ kind: 'custom_guide', ref: g.id, label: g.title, sub: uiLabel(g.scope_label), canonicalSub: g.scope_label })),
    ...notes.filter((n) => n.id !== excludeNote).map((n) => ({ kind: 'note', ref: n.id,
      label: n.title || t('notes.untitled'), sub: n.tags.map((tag) => '#' + tag).join(' ') })),
    ...box.map((b) => ({ kind: 'owned', ref: b.id, label: b.nickname ? `${b.nickname} (${b.species_name})` : b.species_name, display: b.nickname ? `${b.nickname} (${speciesLabel(b.species_id, b.species_name)})` : speciesLabel(b.species_id, b.species_name),
      sub: b.shiny ? t('personal.link_shiny') : '', canonicalSub: b.shiny ? 'shiny' : '', icon: b.icon }))];
  const index=createEntityIndex(pool);
  let chosen = null;
  const list = h('div', { class: 'list-rows pick-list', role: 'listbox', 'aria-label': t('ui.results') });
  let kindF = 'all';
  const input = h('input', { class: 'input', type: 'search', placeholder: t(universal ? 'common.search' : 'personal.link_search'), 'aria-label': t(universal ? 'common.search' : 'personal.link_search_aria') });
  const recent=h('div',{class:'stack tight search-recent',hidden:true});
  const routeOf=p=>p.kind==='destination'?p.ref:LINK_META[p.kind]?.route(p.ref);
  const recentIndex=new Map(pool.map(p=>[routeOf(p),p]));
  const choose=p=>{chosen=p;list.closest('.modal')?.querySelector('.m-foot .btn.primary')?.click();};
  function drawRecent(){
    if(!universal)return;
    const history=recentSearchHistory();
    const viewed=history.routes.map(r=>recentIndex.get(r)).filter(Boolean);
    recent.hidden=!!input.value.trim()||(!viewed.length&&!history.queries.length);
    if(recent.hidden){mount(recent);return;}
    mount(recent,
      h('div',{class:'row wrap'},h('strong',{class:'small grow'},t('search.recent')),
        h('button',{class:'btn ghost small',dataset:{clearSearchHistory:'1'},onclick:()=>{clearSearchHistory();drawRecent();input.focus();}},t('search.clear_history'))),
      history.queries.length?h('div',{class:'row wrap'},h('span',{class:'tiny muted'},t('search.recent_queries')),
        history.queries.map(q=>h('button',{class:'chip btnlike',dataset:{recentQuery:'1'},onclick:()=>{input.value=q;draw();input.focus();}},q))):null,
      viewed.length?h('div',{class:'row wrap'},h('span',{class:'tiny muted'},t('search.recent_views')),
        viewed.slice(0,8).map(p=>h('button',{class:'chip btnlike',dataset:{recentRoute:routeOf(p)},onclick:()=>choose(p)},p.display||p.label))):null);
  }
  let drawnQuery, drawnKind;
  const draw = () => {
    if (drawnQuery === input.value && drawnKind === kindF) return;
    drawnQuery = input.value; drawnKind = kindF;
    chosen = null;
    const res = index.search(input.value,{kind:kindF,limit:80});
    mount(list, res.length ? res.map((p) => h('button', { class: 'list-row', role: 'option', dataset: { kind: p.kind, ref: p.ref }, onclick: () => {
      if (drawnQuery !== input.value || drawnKind !== kindF) { draw(); return; }
      choose(p);
    } },
      p.icon ? h('img', { class: 'pixel', src: p.icon, width: 28, height: 28, alt: '', loading: 'lazy' }) : icon(meta[p.kind].icon),
      h('span', { class: 'grow' }, p.display || p.label, h('span', { class: 'tiny muted' }, ` · ${kindLabel(p.kind)}${p.sub ? ' · ' + p.sub : ''}`)))) :
      h('div', { class: 'small muted', style: { padding: '8px' } }, pool.length ? t('personal.link_none') : t('personal.link_nothing')));
    drawRecent();
  };
  // Universal results are bounded and indexed locally. Render on input so
  // no previously visible result can consume a click during a debounce window.
  input.addEventListener('input', universal ? draw : debounce(draw, 100));
  input.addEventListener('keydown', (e) => {
    if (e.isComposing || (e.key !== 'ArrowDown' && !(universal && e.key === 'Enter'))) return;
    draw();
    const first = list.querySelector('.list-row');
    if (first) { e.preventDefault(); e.stopPropagation(); if (e.key === 'Enter') first.click(); else first.focus(); }
  });
  list.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const row = e.target.closest('.list-row');
    if (!row) return;
    e.preventDefault();
    const next = e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling || input;
    next?.focus();
  });
  const kindLabel = k => universal && k === 'destination' ? t('search.pages') : uiLabel(meta[k].label);
  const kindSel = h('select', { class: 'input', style: { width: 'auto' }, 'aria-label': t('personal.link_kind'), onchange: (e) => { kindF = e.target.value; draw(); } },
    h('option', { value: 'all' }, t('common.all')), kinds.map((k) => h('option', { value: k }, kindLabel(k))));
  draw();
  const ok = await modal({ title: t(universal ? 'common.search' : 'notes.link_add'), body: h('div', { class: 'stack tight' }, h('div', { class: 'row' }, input, kindSel),
    unavailable.size ? h('div', {class:'small muted',role:'status',dataset:{searchPartial:'1'}}, t('search.partial') + ' ' + kinds.filter(k=>unavailable.has(k)).map(kindLabel).join(', ')) : null, universal?recent:null, list),
    actions: [{ label: t('common.cancel'), kind: 'ghost', value: false }, { label: t(universal ? 'common.open' : 'personal.link_link'), kind: 'primary', value: true, handler: () => !!chosen || (toast(t('personal.link_choose')), false) }] });
  if(ok&&chosen&&universal)recordSearchQuery(input.value);
  return ok && chosen ? { kind: chosen.kind, ref: chosen.ref, label: chosen.label } : null;
}

/** Local search uses the same identities as entity linking; never writes links or calls providers. */
export async function openUniversalSearch(destinations, canOpen) {
  const hit = await pickLink(['destination', 'species', 'item', 'location', 'custom_guide', 'owned', 'note'], { destinations, canOpen });
  if (!hit) return;
  if (hit.kind === 'destination') {
    if (destinations.some(d => d.route === hit.ref)) openRoute(hit.ref);
  } else if (LINK_META[hit.kind]) openRoute(LINK_META[hit.kind].route(hit.ref));
}

/** "Notes linked to this" block for entity pages, with quick create and link-existing. */
export function linkedNotes(kind, ref, label) {
  const box = h('div', { class: 'stack tight linked-notes' });
  const draw = async () => {
    const res = await get(`/api/notes?kind=${kind}&ref=${encodeURIComponent(ref)}`);
    mount(box, h('div', { class: 'row' }, h('span', { class: 'label' }, t('notes.title')), h('span', { class: 'grow' }),
      h('button', { class: 'btn small', onclick: async () => {
        const n = await post('/api/notes', { title: label, body: '', links: [{ kind, ref, label }] });
        openRoute('#/tools/notes/' + n.id); } }, icon('plus'), t('notes.new')),
      h('button', { class: 'btn ghost small', title: t('personal.link_existing_title'), onclick: async () => {
        const all = (await get('/api/notes')).notes.filter((n) => !n.links.some((l) => l.kind === kind && l.ref === String(ref)));
        if (!all.length) { toast(t('personal.link_no_other_notes')); return; }
        const sel = h('select', { class: 'input', 'aria-label': t('personal.link_note') }, all.map((n) => h('option', { value: n.id }, n.title || t('notes.untitled'))));
        if (await modal({ title: t('personal.link_existing_title'), body: sel, actions: [{ label: t('common.cancel'), kind: 'ghost', value: false }, { label: t('personal.link_link'), kind: 'primary', value: true }] })) {
          await post(`/api/notes/${sel.value}/links`, { kind, ref: String(ref), label }); draw(); }
      } }, t('personal.link_existing'))),
    res.notes.length ? res.notes.map((n) => h('button', { class: 'note-mini', onclick: () => openRoute('#/tools/notes/' + n.id) },
      h('div', { class: 'nm-title' }, n.pinned ? '📌 ' : '', n.title || t('notes.untitled')),
      h('div', { class: 'nm-body small muted' }, (n.body || '').slice(0, 160) || '—'),
      h('div', { class: 'tiny muted' }, n.tags.map((x) => '#' + x).join(' '), ' · ', relTime(n.updated_at)))) :
      h('div', { class: 'small muted' }, t('personal.link_no_notes')));
  };
  draw().catch((e) => mount(box, h('div', { class: 'small muted' }, e.message)));
  return box;
}

export function fileToBase64(file) {
  return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] || ''); r.onerror = rej; r.readAsDataURL(file); });
}
export function pickFiles(accept, multiple = true, directory = false) {
  return new Promise((res) => { const i = h('input', { type: 'file', accept, multiple, style: { display: 'none' } });
    if (directory) i.webkitdirectory = true;
    const finish = (files) => { i.remove(); res(files); };
    i.addEventListener('change', () => finish([...i.files]), { once: true });
    i.addEventListener('cancel', () => finish([]), { once: true });
    document.body.append(i); i.click(); });
}
export async function pickFile(accept) {
  return (await pickFiles(accept, false))[0] || null;
}
export function downloadText(name, text, mime = 'text/markdown') {
  const a = h('a', { href: URL.createObjectURL(new Blob([text], { type: mime + ';charset=utf-8' })), download: name });
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}
export { spriteOrFallback };
