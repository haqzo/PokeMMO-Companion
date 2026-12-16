import { number, uiLabel, t as translateUI } from '../i18n.js';
import { compareLabels, gameTerm, itemCategory, itemEvolutionMethod, itemDescription, itemLabel, matchesTerm, searchText, speciesLabel } from '../game-locale.js';
// Item Library (docs/design/18 §1): every item group from the user's own installed dump.
// Categories are inferred and say so; links come only from item IDs in the same dump.
import { h, mount, clear, icon, get, api, state, setting, saveSettings, on, notice, badge, debounce, toast, pad3, seg, WINDOW_ID } from '../core.js';
import { go, popoutButton, pinButton } from '../shell.js';
import { t, lang } from '../i18n.js';
import { linkedNotes, openRoute } from '../links.js';
import { itemBatchSize } from '../performance.js';
import { marketPriceSlot, marketListHeader, itemMarketCard } from '../market.js';
import { itemHistoryCard } from '../market-history.js';

const SOURCE_KEYS = {"name is a placeholder":"itemui.basis_placeholder","name starts with TM/HM":"itemui.basis_tm","name ends with “Ball”":"itemui.basis_ball","name ends with “Berry”":"itemui.basis_berry","name ends with “Mail”":"itemui.basis_mail","description says cosmetic / dye / particle effect":"itemui.basis_cosmetic","description mentions an unknown reward / dated event item":"itemui.basis_reward","name contains “Fossil”":"itemui.basis_fossil","name/description mentions seeds or planting":"itemui.basis_farming","known breeding item":"itemui.basis_breeding","used by an evolution in the game data":"itemui.basis_evolution","evolution stone description":"itemui.basis_stone","description mentions stats / EVs / nature / level":"itemui.basis_training","description mentions use in battle":"itemui.basis_battle","description mentions use outside battle / lures":"itemui.basis_field","description mentions restoring / healing":"itemui.basis_medicine","description mentions holding":"itemui.basis_hold","name looks like a key item":"itemui.basis_key","no rule matched":"itemui.basis_other","PokeMMO game data. Region codes are the game data's raw values.":"itemui.provenance","Install (or re-install) your PokeMMO data to build the Item Library from your own dump.":"itemui.unavailable"};
const itemSource = (value) => SOURCE_KEYS[value] ? translateUI(SOURCE_KEYS[value]) : uiLabel(value);

let cache = null, unsub = [], marketOff=[], summaryOff=null;
let renderSeq=0, savedScroll=0, focusedItem=null;
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&/^#\/tools\/items\/\d/.test(location.hash)&&document.querySelector('#main .item-summary-back')&&!document.querySelector('.modal-back,.menu')){
    e.preventDefault();go('#/tools/items');
  }
});
on('reference',d=>{if(d?.reloaded)cache=null;});
// The popout and a previously visited library can both hold a cached catalogue.
on('items',()=>{cache=null;});
const F0 = { q: '', cat: 'all', fav: false, held: false, evo: false, placeholders: false, sort: 'name' };
let F = null;
// Explicit History is a single click, never a saved startup route or a replay on reload.
let historyIntent = null;
function takeHistory(id) {
  const requested = historyIntent === id;
  historyIntent = null;
  return requested;
}
let stopBatches = null;
function cancelBatches() { if (stopBatches) stopBatches(); stopBatches = null; }
export function dispose() { renderSeq++; cancelBatches(); unsub.forEach((u) => u()); unsub = []; marketOff.forEach(off=>off());marketOff=[]; summaryOff?.();summaryOff=null; }

// Share incremental rendering between the main library and floating tool.
// Search/filter still runs against the full data set; only the DOM is batched.
export function renderItemBatches(grid, list, tile, root = null, batchSize = 240) {
  cancelBatches();
  clear(grid);
  let shown = 0, observer = null, stopped = false;
  const stop = () => { stopped = true; observer?.disconnect(); observer = null; if (stopBatches === stop) stopBatches = null; };
  stopBatches = stop;
  const more = () => {
    if (stopped) return;
    const frag = document.createDocumentFragment();
    for (const item of list.slice(shown, shown + batchSize)) frag.append(tile(item));
    shown += batchSize;
    grid.append(frag);
    if (shown >= list.length) { stop(); return; }
    const sentinel = h('div', { class: 'more-sentinel', style: { gridColumn: '1/-1', height: '1px' } });
    grid.append(sentinel);
    observer = new IntersectionObserver((entries, obs) => {
      if (stopped || !grid.isConnected) { stop(); return; }
      if (entries.some(e => e.isIntersecting)) { obs.disconnect(); sentinel.remove(); more(); }
    }, { root, rootMargin: '200px 0px' });
    observer.observe(sentinel);
  };
  if (typeof IntersectionObserver !== 'function') {
    const frag = document.createDocumentFragment();
    for (const item of list) frag.append(tile(item));
    grid.append(frag); stop();
  } else if (list.length) more();
  else stop();
  return stop;
}

async function load(force) {
  if (!cache || force || cache.lang !== lang()) cache = { ...(await get('/api/items?lang=' + lang())), lang: lang() };
  return cache;
}
function filters() { if (!F) F = { ...F0, ...(setting('items.filters') || {}), q: '' }; return F; }
// Search is local. Queue discrete filter changes immediately so reset cannot race
// a delayed write from an earlier selection.
const persist = () => saveSettings({ 'items.filters': { ...F, q: '' } }).catch(e => toast(e.message, { kind: 'warn' }));

export function applyItemFilters(items, f) {
  const q = searchText(f.q);
  const out = items.filter((i) => {
    if (!f.placeholders && i.category === 'placeholder') return false;
    if (f.cat !== 'all' && i.category !== f.cat) return false;
    if (f.fav && !i.fav) return false;
    if (f.held && !i.held) return false;
    if (f.evo && !i.evo) return false;
    if (q && !(searchText(i.search).includes(q) || searchText(itemLabel(i)).includes(q) || matchesTerm('item', i.name, q) || String(i.id) === q)) return false;
    return true;
  });
  const by = { name: (a, b) => compareLabels(itemLabel(a), itemLabel(b)), id: (a, b) => a.id - b.id, qty: (a, b) => (b.qty || 0) - (a.qty || 0) || compareLabels(itemLabel(a), itemLabel(b)) };
  return out.sort(by[f.sort] || by.name);
}

function paintFavourite(button, active) {
  button.classList.toggle('on', active);
  button.setAttribute('aria-pressed', String(active));
  button.querySelector('path').setAttribute('fill', active ? 'currentColor' : 'none');
}

function watchGrid(grid, items, draw) {
  unsub.push(on('items', (saved, ev) => {
    if (ev.origin === WINDOW_ID || !grid.isConnected) return;
    const item = items.find(i => i.id === saved.id);
    if (!item) return;
    const regroup = item.qty !== saved.qty || (F.fav && item.fav !== saved.fav);
    item.qty = saved.qty;
    item.fav = saved.fav;
    if (regroup) return draw();
    const button = grid.querySelector(`.item-tile[data-id="${saved.id}"] + .it-fav`);
    if (button) paintFavourite(button, saved.fav);
  }));
}

function favouriteButton(item, className, changed) {
  const label = t('common.favourite') + ' · ' + itemLabel(item);
  const button = h('button', { type: 'button', class: className, title: label, 'aria-label': label,
    onclick: async () => {
      button.disabled = true;
      try {
        const saved = await api('PUT', `/api/items/${item.id}/user`, { favourite: !item.fav });
        cache = null;
        item.fav = saved.fav;
        paintFavourite(button, item.fav);
        if (button.isConnected) changed?.();
      } catch (e) { toast(e.message, { kind: 'warn' }); }
      finally { button.disabled = false; }
    } }, icon('star'));
  paintFavourite(button, item.fav);
  return button;
}

export function itemTile(i, { selected, onOpen, compact, onFavourite } = {}) {
  const label = itemLabel(i);
  const qty = i.qty != null ? h('span', { class: 'it-qty' }, '×' + i.qty) : null;
  const tile = h('button', { class: 'item-tile' + (selected ? ' selected' : '') + (compact ? ' compact' : ''), dataset: { id: i.id }, title: label + (label !== i.name ? ` (${i.name})` : ''),
    'aria-label': label + (i.qty != null ? translateUI('itemui.quantity_suffix', { count: i.qty }) : ''), onclick: () => onOpen(i.id) },
    i.icon ? h('img', { class: 'pixel', src: i.icon, alt: '', width: 32, height: 32, loading: 'lazy' }) : h('span', { class: 'item-noicon', title: translateUI('ui.b272_item_no_icon') }, '?'),
    compact ? h('span',{class:'it-name ellipsis'},label) : h('span',{class:'it-info'},h('span',{class:'it-name ellipsis'},label),
      h('span',{class:'row tight'},marketPriceSlot(i.id),qty)));
  const history = t('market.history_tab') + ' · ' + label;
  // Sibling buttons keep opening the summary and changing favourites independent.
  return h('div', { class: 'item-card', role: 'listitem' }, tile,
    favouriteButton(i, 'it-fav', onFavourite),
    compact ? null : h('button', { type:'button', class:'it-history', title:history, 'aria-label':history,
      onclick:()=>onOpen(i.id, 'history') }, icon('market')));
}

function catOptions(data) {
  return [['all', `${t('common.all')} (${Object.entries(data.counts).filter(([k]) => k !== 'placeholder').reduce((a, [, v]) => a + v, 0)})`],
    ...data.categories.filter(([k]) => data.counts[k] && k !== 'placeholder').map(([k, l]) => [k, `${itemCategory(k, l)} (${number(data.counts[k])})`])];
}

export async function render(el, route) {
  dispose();
  const seq=renderSeq;
  filters();
  const data = await load();
  if(seq!==renderSeq)return;
  const page = h('div', { class: 'page flush item-library-page' });
  mount(el, page);
  const head = h('div', { class: 'page-head', style: { padding: '14px 18px 4px' } },
    h('button', { class: 'btn ghost', onclick: () => go('#/tools') }, icon('back'), t('tools.title')),
    h('div', null, h('h1', null, t('items.title')), h('div', { class: 'sub' }, t('items.desc'))),
    h('div', { class: 'actions' }, pinButton({ kind: 'tool', id: 'items' }), popoutButton('items')));
  page.append(head);
  if (!data.available) {
    page.append(h('div', { style: { padding: '0 18px' } }, notice(data.syncing ? 'info' : 'warn', itemSource(data.reason) || t('items.not_installed'), ' ',
      data.syncing ? null : h('button', { class: 'btn small', onclick: () => go('#/settings/data') }, translateUI('itemui.settings_data')))));
    unsub.push(on('import', async (d) => { if (d.state === 'done') { await load(true); render(el, route); } }));
    if (data.syncing) setTimeout(async () => { if (el.isConnected && location.hash.startsWith('#/tools/items')) { await load(true); render(el, route); } }, 4000);
    return;
  }
  const sel = route.parts[1] ? Number(route.parts[1]) : null;
  const layout = h('div', { class: 'dex-layout items-layout' });
  page.append(layout);
  const left = h('div', { class: 'dex-grid-wrap' });
  layout.append(left);
  const count = h('span', { class: 'small muted nowrap' });
  const grid = h('div', { class: 'item-grid', role: 'list', 'aria-label': t('items.title') });
  const scroll = h('div', { class: 'dex-scroll' }, grid);
  const marketHead=marketListHeader(grid,{connect:()=>go('#/settings/sources'),openMarket:()=>go('#/tools/market')});
  const open = (id, tab) => {
    savedScroll=scroll.scrollTop;
    focusedItem=id;
    historyIntent = tab === 'history' ? id : null;
    go(`#/tools/items/${id}`);
  };
  const clearLabel=translateUI('ui.b272_item_clear_filter');
  const reset = () => {
    F = { ...F0 };
    savedScroll = scroll.scrollTop = 0;
    search.value = F.q;
    category.value = F.cat;
    sort.value = F.sort;
    persist();
    draw();
    search.focus();
  };
  const draw = () => {
    for (const button of chips) {
      const active = !!F[button.dataset.filter];
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    }
    clearFilters.disabled = Object.keys(F0).every(key => F[key] === F0[key]);
    const list = applyItemFilters(data.items, F);
    count.textContent = translateUI('ui.item_counts', { count: number(list.length), total: number(data.items.filter((i) => i.category !== 'placeholder').length) });
    renderItemBatches(grid, list, i => itemTile(i, { selected: i.id === sel, onOpen: open, onFavourite: () => { if (F.fav) draw(); } }), scroll, itemBatchSize());
    if (!list.length) grid.append(h('div', { class: 'empty', style: { gridColumn: '1/-1' } }, h('h3', null, translateUI('ui.item_empty')), h('button', { class: 'btn small', onclick: reset }, clearLabel)));
  };
  const change = () => { savedScroll=scroll.scrollTop=0; persist(); draw(); };
  const chip = (label, key) => h('button', { class: 'chip btnlike', dataset:{filter:key},
    onclick: () => { F[key] = !F[key]; change(); } }, label);
  const chips = [chip('★ ' + t('common.favourite'), 'fav'), chip(t('items.held_by'), 'held'), chip(t('items.evolution'), 'evo')];
  const search = h('input', { class: 'input', type: 'search', id: 'item-search', value:F.q, placeholder: translateUI('ui.item_search_detail'), 'aria-label': translateUI('ui.search_items'),
    oninput: debounce(() => { if (!search.isConnected) return; F.q = search.value; savedScroll=scroll.scrollTop=0; draw(); }, 120) });
  const category = h('select', { class: 'input', style: { width: 'auto' }, 'aria-label': t('items.category'), onchange: () => { F.cat = category.value; change(); } },
    catOptions(data).map(([v, l]) => h('option', { value: v, selected: F.cat === v ? 'selected' : null }, l)));
  const sort = h('select', { class: 'input', style: { width: 'auto' }, 'aria-label': translateUI('ui.sort'), onchange: () => { F.sort = sort.value; change(); } },
    [['name', translateUI('ui.name_az')], ['id', translateUI('ui.item_id')], ['qty', translateUI('ui.item_quantity')]].map(([v, l]) => h('option', { value: v, selected: F.sort === v ? 'selected' : null }, l)));
  const clearFilters = h('button', {class:'icon-btn item-reset', title:clearLabel, 'aria-label':clearLabel, onclick:reset}, icon('undo'));
  left.append(h('div', { class: 'dex-toolbar' },
    h('div', { class: 'search' }, icon('search'), search), category, chips, sort, clearFilters),
  h('div', { class: 'dex-info' }, h('div', { class: 'row wrap grow', style: { gap: '6px 14px' } }, count,
    h('span', { class: 'small muted' }, translateUI('ui.item_records', { records: number(data.stats.records), distinct: number(data.items.length), missing: number(data.stats.missing_icon) })),
    lang() !== 'en' ? h('span', { class: 'small muted' }, translateUI('ui.item_name_source')) : null,
    h('span', { class: 'tiny muted' }, translateUI('ui.item_cat_inferred')))), marketHead.node, scroll);
  draw();
  marketOff.push(marketHead.bind());
  // Reuse the Pokédex summary overlay presentation. Keep the query and
  // restore the reachable scroll position and selected card on return.
  scroll.scrollTop=savedScroll;
  if (sel) {
    const close=()=>go('#/tools/items');
    const pane=h('div',{class:'dex-summary item-summary-dialog',role:'dialog','aria-modal':'true','aria-label':t('market.item_summary'),tabindex:'-1'});
    const backdrop=h('div',{class:'dex-summary-back item-summary-back',onmousedown:e=>{if(e.target===backdrop)close();}},pane);
    page.inert=true;page.setAttribute('aria-hidden','true');
    el.append(backdrop);
    await renderItemDetail(pane,sel,{back:close, history:takeHistory(sel)});
    if(seq!==renderSeq||!pane.isConnected)return;
    pane.focus({preventScroll:true});
  }else if(focusedItem!==null){
    const tile=grid.querySelector(`[data-id="${focusedItem}"]`);
    if(tile)tile.focus({preventScroll:true});
    else document.getElementById('item-search')?.focus({preventScroll:true});
    focusedItem=null;
  }
  if (!sel) watchGrid(grid, data.items, draw);
  unsub.push(on('import', async (d) => { if (d.state === 'done') { await load(true); render(el, route); } }));
}

export async function renderItemDetail(pane, id, { back, popout, mode, history=false } = {}) {
  let d;
  try { d = await get(`/api/items/${id}?lang=${lang()}`); } catch (e) { if(pane.isConnected)mount(pane, h('div', { class: 'detail-body' }, notice('bad', e.message))); return; }
  if(!pane.isConnected)return;
  const description = itemDescription(d);
  const marketCard=itemMarketCard(d,{popout:!!popout,compact:mode==='compact'});
  const historyCard=itemHistoryCard(d.id,{autoLoad:()=>view==='history',onAvailability:available=>{
    historyTabs.hidden=!available;
    if(available && history){history=false;setView('history');}
    if(!available&&view==='history')setView('overview');
  }});
  const qty = h('input', { class: 'input', id: 'qty-'+d.id, type: 'number', min: 0, max: 999999, value: d.qty ?? '', style: { width: '110px' }, 'aria-label': t('items.owned_qty'),
    placeholder: '—', onchange: async (e) => { const v = e.target.value === '' ? null : Number(e.target.value);
      try { await api('PUT', `/api/items/${d.id}/user`, { qty: v }); cache = null; toast(t('common.saved')); } catch (err) { toast(err.message, { kind: 'warn' }); } } });
  const fav = favouriteButton(d, 'fav-btn');
  const go_ = (r) => (popout ? openRoute(r) : go(r));
  const section=(key,label,...children)=>h('section',{class:'card stack tight summary-card',dataset:{summarySection:key}},h('h3',null,label),...children);
  const disclosure=(key,label,...children)=>h('details',{class:'card summary-disclosure',dataset:{summarySection:key}},h('summary',null,label),h('div',{class:'stack tight summary-disclosure-body'},...children));
  const information=section('item-info',t('market.item_information'),
      description.fallback ? h('div', { class: 'small muted' }, translateUI('itemui.desc_english_fallback')) : null,
      h('p', { class: 'item-desc', style: { margin: 0, whiteSpace: 'pre-line' } }, description.text || h('span', { class: 'muted small' }, translateUI(description.raw.length ? 'itemui.desc_unresolved' : 'ui.b272_item_no_desc'))),
      description.english ? h('details', null, h('summary', { class: 'small' }, translateUI('ui.b272_item_en_desc')), h('p', { class: 'small', style: { whiteSpace: 'pre-line' } }, description.english)) : null,
      description.raw.length ? h('details', null, h('summary', { class: 'small' }, translateUI('itemui.desc_original')), description.raw.map(text => h('p', { class: 'small', style: { whiteSpace: 'pre-line' } }, text))) : null);
  const personal=section('item-personal',t('market.item_personal'),
      h('div', { class: 'row wrap' }, h('label', { class: 'label grow', for: 'qty-' + d.id }, t('items.owned_qty')), qty),
      h('span', { class: 'tiny muted' }, translateUI('ui.b272_item_qty_manual')));
  let view='overview';
  const overviewTab=h('button',{class:'active item-summary-overview-tab',type:'button','aria-pressed':'true',onclick:()=>setView('overview')},t('dex.overview'));
  const historyTab=h('button',{class:'item-summary-history-tab',type:'button','aria-pressed':'false',onclick:()=>setView('history')},t('market.history_tab'));
  const historyTabs=h('div',{class:'seg small item-summary-tabs',role:'group','aria-label':t('market.item_summary'),hidden:true},overviewTab,historyTab);
  const historyPane=h('div',{class:'stack tight item-summary-history-pane',hidden:true},historyCard.node);
  function setView(next){
    if(next===view)return;
    view=next;
    const showHistory=view==='history';
    overviewPane.hidden=showHistory;historyPane.hidden=!showHistory;
    if(showHistory)historyCard.activate();
    overviewTab.classList.toggle('active',!showHistory);historyTab.classList.toggle('active',showHistory);
    overviewTab.setAttribute('aria-pressed',String(!showHistory));historyTab.setAttribute('aria-pressed',String(showHistory));
    if(pane.classList.contains('item-summary-dialog'))pane.scrollTop=0;
    else historyTabs.scrollIntoView({block:'nearest'});
  }
  const overviewPane=h('div',{class:'stack item-summary-overview-pane'},
      h('div',{class:'summary-columns item-summary-columns'},
        h('div',{class:'stack summary-column'},information,personal),
        h('div',{class:'stack summary-column item-market-column'},marketCard.node)),
      h('div',{class:'stack item-summary-uses'},
      d.move ? section('item-move',translateUI('itemui.teaches'), h('div', null, h('strong', null, gameTerm('move', d.move.name)), translateUI('itemui.move_stats', { type: gameTerm('type', d.move.type), category: gameTerm('category_move', d.move.category), power: d.move.power || '—', accuracy: d.move.accuracy > 100 ? '—' : d.move.accuracy, pp: d.move.pp }))) : null,
      d.evolution_uses.length ? section('item-evolution',t('items.evolution'),
        h('div', { class: 'row wrap' }, d.evolution_uses.map((e) => h('button', { class: 'mini-mon', onclick: () => go_('#/pokedex/' + e.to), title: `${speciesLabel(e.from, e.from_name)} → ${speciesLabel(e.to, e.to_name)} (${itemEvolutionMethod(e.method)})` },
          e.icon ? h('img', { class: 'pixel', src: e.icon, alt: '', width: 32, height: 32 }) : null, h('span', { class: 'small' }, `${speciesLabel(e.from, e.from_name)} → ${speciesLabel(e.to, e.to_name)}`))))) : null,
      d.held_by.length ? section('item-held',`${t('items.held_by')} (${d.held_by.length})`,
        h('div', { class: 'row wrap' }, d.held_by.map((s) => h('div',{class:'stack tight'},
          h('button', { class: 'mini-mon', onclick: () => go_('#/pokedex/' + s.id), title: speciesLabel(s.id, s.name) },
            s.icon ? h('img', { class: 'pixel', src: s.icon, alt: '', width: 32, height: 32, loading: 'lazy' }) : null, h('span', { class: 'small' }, speciesLabel(s.id, s.name))),
          h('button',{class:'btn ghost small',dataset:{heldLocations:String(s.id)},onclick:()=>go_('#/tools/locations?region=all&species='+s.id)},icon('map'),t('qol.wild_locations'))))),
        h('div', { class: 'tiny muted' }, translateUI('ui.b272_item_held_data'))) : null,
      d.breeding ? section('item-breeding',t('market.item_uses'),h('div',{class:'row wrap'},h('span', { class: 'small grow' }, translateUI('ui.b272_item_breeding')), h('button', { class: 'btn small', onclick: () => go_('#/tools/breeding') }, icon('egg'), translateUI('ui.b272_item_open_breeding')))) : null),
      disclosure('item-records',translateUI('ui.b272_item_records', { count: number(d.records.length) }),
        h('table', { class: 'table compact' }, h('thead', null, h('tr', null, [translateUI('ui.item_id'), translateUI('ui.b272_item_region_code'), translateUI('ui.b272_item_icon_id'), translateUI('ui.b272_item_icon')].map((c) => h('th', null, c)))),
          h('tbody', null, d.records.map((r) => h('tr', null, h('td', null, r.id), h('td', null, r.region_code), h('td', null, r.icon_id), h('td', null, r.has_icon ? '✓' : translateUI('itemui.missing')))))),
        h('div', { class: 'tiny muted' }, itemSource(d.provenance))),
      disclosure('item-notes',t('notes.title'),linkedNotes('item', String(d.id), itemLabel(d))),
      !popout ? h('div', { class: 'row' }, popoutButton('items', `#/item/${d.id}`)) : null);
  mount(pane,
    h('div', { class: 'detail-head item-summary-head' },
      h('div', { class: 'art item-art' }, d.icon ? h('img', { class: 'pixel', src: d.icon, alt: '', width: 64, height: 64 }) : h('span', { class: 'item-noicon big' }, '?')),
      h('div', { class: 'grow', style: { minWidth: 0 } },
        h('div', { class: 'row wrap' }, h('span', { class: 'tiny muted' }, t('market.item_summary')), h('span', { class: 'muted nowrap' }, translateUI('itemui.item_number', { id: d.id })), h('span', { class: 'grow' }), fav,
          back ? h('button', { class: 'icon-btn', title: t('common.close'), 'aria-label': t('common.close'), onclick: back }, icon('close')) : null),
        h('h2', null, itemLabel(d)), itemLabel(d) !== d.name ? h('div', { class: 'small muted' }, d.name) : null,
        h('div', { class: 'row wrap', style: { marginTop: '4px' } }, h('span', { class: 'chip' }, itemCategory(d.category, d.category_label)),
          h('span', { class: 'tiny muted', title: translateUI('ui.b272_item_cat_basis') }, itemSource(d.category_basis)),h('span',{class:'grow'}),historyTabs))),
    h('div', { class: 'detail-body stack summary-overview item-summary' },overviewPane,historyPane));
  if(pane.isConnected){
    summaryOff?.();
    const update=on('items',(saved,ev)=>{
      if(ev.origin===WINDOW_ID || saved.id!==d.id || !pane.isConnected)return;
      d.fav=saved.fav;
      paintFavourite(fav, d.fav);
      if(document.activeElement!==qty)qty.value=saved.qty??'';
    });
    const off=[marketCard.bind(),historyCard.bind(),update];
    summaryOff=()=>off.forEach(fn=>fn());
  }
}

// ------------------------------------------------------------- popout
export async function renderItemsPopout(el, mode) {
  dispose();
  filters();
  const data = await load();
  if (!data.available) { mount(el, notice('info', itemSource(data.reason) || t('items.not_installed'))); return; }
  const m = location.hash.match(/^#\/item\/(\d+)/);
  if (m) {
    const pane = h('div', { class: 'popout-detail' });
    mount(el, h('button', { class: 'btn ghost small', onclick: () => { location.hash = '#/'; } }, icon('back'), t('common.back')), pane);
    await renderItemDetail(pane, Number(m[1]), { popout: true, mode, history: takeHistory(Number(m[1])) });
    return;
  }
  const grid = h('div', { role:'list', class: 'item-grid' + (mode === 'compact' ? ' compact' : '') });
  const countEl = h('span', { class: 'tiny muted' });
  const marketHead=marketListHeader(grid,{compact:mode==='compact',openMarket:()=>openRoute('#/tools/market')});
  const draw = () => {
    const list = applyItemFilters(data.items, F);
    countEl.textContent = translateUI('itemui.count', { count: number(list.length), total: number(data.items.filter((i) => i.category !== 'placeholder').length) });
    renderItemBatches(grid, list, i => itemTile(i, { compact: mode === 'compact', onFavourite: () => { if (F.fav) draw(); }, onOpen: (id, tab) => {
      historyIntent = tab === 'history' ? id : null;
      location.hash = `#/item/${id}`;
    } }), el, itemBatchSize(true));
    if (!list.length) grid.append(h('button', { class: 'btn small item-reset', style: { gridColumn:'1/-1' },
      onclick: () => { F = { ...F0 }; renderItemsPopout(el, mode); } }, translateUI('ui.b272_item_clear_filter')));
  };
  mount(el, h('div', { class: 'row', style: { marginBottom: '6px' } },
    h('input', { class: 'input', type: 'search', placeholder: t('common.search'), 'aria-label': translateUI('ui.search_items'), value: F.q, oninput: debounce((e) => { if (e.target.isConnected) { F.q = e.target.value; draw(); } }, 120) }),
    mode !== 'compact' ? h('select', { class: 'input', style: { width: 'auto' }, 'aria-label': t('items.category'), onchange: (e) => { F.cat = e.target.value; draw(); } },
      catOptions(data).map(([v, l]) => h('option', { value: v, selected: F.cat === v ? 'selected' : null }, l))) : null), countEl, marketHead.node, grid);
  draw();
  watchGrid(grid, data.items, draw);
  marketOff.push(marketHead.bind());
}
