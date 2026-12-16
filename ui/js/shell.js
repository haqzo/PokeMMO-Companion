import { speciesLabel } from './game-locale.js';
import { uiLabel } from './i18n.js';
import { t as translateUI } from './i18n.js';
// Main window chrome, navigation and router.
import { installTimerSound } from './timer-sound.js';
import { h, mount, icon, logo, state, setting, saveSettings, on, reportToast, post, SHELL, TOKEN, toast, debounce, get, pad3 } from './core.js';
import { t, LANGS, lang } from './i18n.js';
import { SETTINGS_SECTIONS, SETTINGS_ALIASES } from './settings-sections.js';
import { recordViewedResource } from './entity-search.js';

// Load route modules only when requested, not in every floating tool.
const home = () => import('./pages/home.js');
const PAGES = {
  home, news: home, events: () => import('./pages/events.js'),
  profile: () => import('./pages/profile.js'),
  pokedex: () => import('./pages/pokedex.js'),
  tools: () => import('./pages/tools.js'),
  live: () => import('./pages/live.js'),
  guides: () => import('./pages/guides-hub.js'),
  collection: () => import('./pages/collection.js'),
  settings: () => import('./pages/settings.js'),
};
// Main navigation. Frequently used tools are first-class entries (they open the same tool pages);
// Collection groups My Pokémon (Box) and Showcases. Alt+1…8 follow this order.
export const NAV = [
  { id: 'home', label: 'Home', icon: 'home', page: PAGES.home },
  { id: 'pokedex', label: 'Pokédex', icon: 'dex', page: PAGES.pokedex },
  { id: 'typechart', label: 'Type matchups', icon: 'shield', route: '#/tools/typechart' },
  { id: 'notes', label: 'Notes', icon: 'note', route: '#/tools/notes' },
  { id: 'collection', label: 'Collection', icon: 'box', page: PAGES.collection },
  { id: 'tools', label: 'All Tools', icon: 'tools', page: PAGES.tools },
  { id: 'live', label: 'Live Reports', icon: 'live', page: PAGES.live },
  { id: 'market', label: 'Market Hub', icon: 'market', route: '#/tools/market' },
  { id: 'events', label: 'Event Hub', icon: 'calendar', page: PAGES.events },
];
const navRoute = (n) => n.route || '#/' + n.id;
// Preserve existing shortcut order. Display order is independent.
const primaryNav = ['home','pokedex','collection','live','events','market','tools'].map(id => NAV.find(n => n.id === id));
function profileButton(active) {
  const name = h('span', { class: 'ellipsis' }, t('nav.profile'));
  const detail = h('span', { class: 'tiny muted ellipsis' }, t('profile.local'));
  const btn = h('button', { class: 'nav-item profile-nav' + (active ? ' active' : ''), dataset: { nav:'profile' },
    'aria-label': t('nav.profile'), title: t('nav.profile'), onclick: () => go('#/profile') },
    icon('profile'), h('span', { class:'label profile-nav-copy' }, name, detail));
  let refreshSeq = 0;
  btn.refreshProfile = async () => {
    const seq = ++refreshSeq;
    try {
      const active = setting('guides.active_run');
      const [board, runs] = await Promise.all([get('/api/shinyboard'), active ? get('/api/guides/runs') : Promise.resolve({runs:[],active:null})]);
      if (!btn.isConnected || seq !== refreshSeq) return;
      const run = runs.runs.find(x => x.id === runs.active);
      name.textContent = board.identity?.name || run?.character_name || t('nav.profile');
      detail.textContent = board.identity ? (board.authorized&&!board.error ? 'ShinyBoard' : t(board.remembered?'profile.saved_cached':'profile.cached')) : t('profile.local');
    } catch (_) {}
  };
  return btn;
}
function refreshProfileButtons() { document.querySelectorAll('.profile-nav').forEach(b => b.refreshProfile?.()); }
/** Which main-nav entry a route belongs to (tool pages that have their own entry light that entry). */
export function navIdFor(r) {
  if (r.page === 'news') return 'home';
  if (r.page === 'tools' && r.parts[0] === 'market') return 'market';
  if (r.page === 'tools' && r.parts[0] === 'links') return 'links';
  if (r.page === 'guides') return 'tools';
  if (r.page === 'tools' && ['typechart', 'notes'].includes(r.parts[0])) return 'tools';
  if (r.page === 'tools' && ['box', 'showcase'].includes(r.parts[0])) return 'collection';
  return r.page;
}

let root, mainEl, quickEl, current = { page: null, mod: null };
let routeSequence = 0;
// A navigation visit differs from an appearance/reference redraw of the same view.
let navigationVisit = 0;

export function parseRoute(hash = location.hash) {
  const raw = (hash || '#/home').replace(/^#\/?/, '');
  const [path, qs] = raw.split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  return { page: parts[0] || 'home', parts: parts.slice(1), query: new URLSearchParams(qs || ''), hash: '#/' + raw };
}
export function go(hash) { if (location.hash !== hash) location.hash = hash; else { navigationVisit++; renderRoute(); } }

const saveRoute = debounce((hash) => { saveSettings({ 'app.last_route': hash }).catch(() => {}); }, 600);

export function startApp(el) {
  root = el;
  if (!location.hash || location.hash === '#') {
    const last = setting('app.restore_last_page') ? setting('app.last_route') : '#/home';
    history.replaceState(null, '', location.pathname + location.search + (last || '#/home'));
  }
  // remove token from the visible URL; it stays in sessionStorage for this window
  renderChrome();
  window.addEventListener('hashchange', () => { navigationVisit++; renderRoute(); });
  let lastNav = setting('appearance.nav');
  let lastLanguage = lang(), lastProfileRun = setting('guides.active_run');
  document.addEventListener('settings-changed', () => {
    const active = setting('guides.active_run');
    if (active !== lastProfileRun) { lastProfileRun = active; refreshProfileButtons(); }
    if (lang() !== lastLanguage) { lastLanguage = lang(); renderChrome(); return; }
    if (setting('appearance.nav') !== lastNav) { lastNav = setting('appearance.nav'); renderChrome(); }
    applyNavCollapse();
  });
  // Layout follows the real window: resize, maximise, monitor/DPI moves and text-size changes all fire resize
  // (CSS px already include OS / Qt scaling, so nothing is scaled twice).
  let raf = 0;
  window.addEventListener('resize', () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(applyNavCollapse); });
  on('toast', (p) => reportToast(p, (id, pl) => go(pl && pl.route ? pl.route : `#/live/reports/${id}`)));
  installTimerSound();
  on('shinyboard', d => {
    refreshProfileButtons();
    // Refresh a cached view after the startup restore, but never interrupt
    // someone typing or submitting a personal key.
    if(d?.restored && ((current.page==='profile' && !document.querySelector('.profile-connection input[type=password]')?.value && !document.querySelector('.profile-connection input[type=password]:disabled')) || (current.page==='collection' && /^#\/collection\/(shinies|hunts)/.test(location.hash)))) renderRoute();
  });
  on('guides', refreshProfileButtons);
  on('reference',d=>{
    if(!d?.reloaded)return;
    state.dexCache=null;
    // Do not discard unsaved editor inputs. Reference-only routes may refresh.
    if(current.page==='pokedex'||current.page==='home'||/^#\/tools\/(items|locations)(\/|\?|$)/.test(location.hash)){
      setTimeout(()=>{if(!document.querySelector('.modal-back'))renderRoute();},100);
    }
  });
  on('navigate', (d) => d && d.route && go(d.route));
  on('settings', (d) => { if (d && Object.keys(d).includes('nav.quick_access')) setTimeout(renderQuick, 50); });
  document.addEventListener('keydown', globalKeys);
  // First-run setup now lives in a dismissible "Get started" panel on Home (no blocking modal).
}

/** Sidebar icon mode: preference "icons", or "auto" when the window is too narrow for labels + content. */
export function applyNavCollapse() {
  const app = document.querySelector('.app.nav-vertical');
  if (!app) return;
  const pref = setting('appearance.sidebar') || 'auto';
  const scale = Math.max(1, (Number(setting('appearance.text_scale')) || 100) / 100);
  const collapsed = pref === 'icons' || (pref === 'auto' && window.innerWidth < 900 * scale);
  app.classList.toggle('nav-collapsed', collapsed);
  const button=app.querySelector('.sidebar-label-toggle');
  if(button){
    const label=t(collapsed?'sidebar.expand':'sidebar.collapse');
    button.title=label;button.setAttribute('aria-label',label);
    button.setAttribute('aria-expanded',String(!collapsed));
    button.classList.toggle('expanded',!collapsed);
  }
  const group=document.querySelector('[data-sidebar-labels] [role=radiogroup]');
  if(group)[...group.querySelectorAll('[role=radio]')].forEach((b,i)=>{const active=['auto','icons','full'][i]===pref;b.classList.toggle('active',active);b.setAttribute('aria-checked',String(active));});
}

async function toggleSidebarLabels(button){
  if(button.disabled)return;
  const previous=setting('appearance.sidebar');
  const collapsed=button.getAttribute('aria-expanded')!=='true';
  button.disabled=true;
  try{await saveSettings({'appearance.sidebar':collapsed?'full':'icons'});}
  catch(e){state.settings['appearance.sidebar']=previous;toast(e.message,{kind:'warn'});}
  finally{button.disabled=false;applyNavCollapse();}
}

function globalKeys(e) {
  if (e.altKey && /^[1-9]$/.test(e.key) && NAV[Number(e.key) - 1]) { e.preventDefault(); go(navRoute(NAV[Number(e.key) - 1])); }
  if (e.ctrlKey && e.key === ',') { e.preventDefault(); go('#/settings'); }
}

function navButton(n, active) {
  const label = t('nav.' + n.id);
  return h('button', { class: 'nav-item' + (active ? ' active' : ''), 'aria-current': active ? 'page' : null, dataset: { nav: n.id },
    'aria-label': label, title: translateUI('ui.shell_nav_shortcut', { label, shortcut: NAV.indexOf(n) + 1 }), onclick: () => go(navRoute(n)) },
  icon(n.icon), h('span', { class: 'label' }, label));
}

// Language: toolbar globe button with an accessible menu. Changing language re-renders the
// chrome and the current page; runs, notes, Box and open popouts are untouched.
export function languageButton(compact) {
  const cur = LANGS.find((l) => l.id === lang()) || LANGS[0];
  const btn = h('button', { class: 'icon-btn lang-btn', title: `${t('lang.menu')}: ${cur.native}`, 'aria-label': `${t('lang.menu')}: ${cur.native}`,
    'aria-haspopup': 'menu', onclick: (e) => languageMenu(e.currentTarget) }, icon('globe'), compact ? null : h('span', { class: 'lang-code' }, cur.id.toUpperCase()));
  return btn;
}
function languageMenu(anchor) {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  const r = anchor.getBoundingClientRect();
  const menu = h('div', { class: 'menu lang-menu', role: 'menu', style: { top: r.bottom + 4 + 'px', left: Math.max(8, Math.min(r.left, innerWidth - 280)) + 'px' } },
    LANGS.map((l) => h('button', { role: 'menuitemradio', 'aria-checked': String(l.id === lang()), class: l.id === lang() ? 'on' : null,
      onclick: async () => { menu.remove(); if (l.id === lang()) return; await saveSettings({ 'app.language': l.id }); } },
    h('span', { class: 'grow' }, l.native, l.native !== l.label ? h('span', { class: 'tiny muted' }, ' · ' + l.label) : null),
    l.status === 'beta' ? h('span', { class: 'badge unknown', title: t('lang.beta') }, translateUI('ui.shell_beta')) : null)),
    h('div', { class: 'sep' }), h('div', { class: 'tiny muted', style: { padding: '4px 10px', maxWidth: '260px' } }, t('lang.game_names')),
    h('button', { onclick: () => { menu.remove(); go('#/settings/language'); } }, '⋯ ' + t('nav.settings')));
  document.body.append(menu);
  const close = (ev) => { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener('click', close); } };
  setTimeout(() => document.addEventListener('click', close), 0);
  menu.querySelector('button').focus();
  menu.addEventListener('keydown', (ev) => {
    const items = [...menu.querySelectorAll('button')]; const i = items.indexOf(document.activeElement);
    if (ev.key === 'Escape') { menu.remove(); anchor.focus(); }
    if (ev.key === 'ArrowDown') { ev.preventDefault(); items[(i + 1) % items.length].focus(); }
    if (ev.key === 'ArrowUp') { ev.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  });
}
let searchPending = false;
async function showUniversalSearch() {
  if (searchPending || document.querySelector('.modal')) return;
  searchPending = true;
  const startRoute = location.hash, startSequence = routeSequence;
  const origin = document.querySelector('[data-action="universal-search"]');
  origin?.setAttribute('aria-busy', 'true');
  try {
    const {openUniversalSearch} = await import('./links.js');
    const routes = new Map();
    for (const n of [...Object.values(QA_TOOLS), ...Object.values(QA_PAGES)]) {
      routes.set(n.route, {route:n.route, label:n.label, display:n.i18n ? t(n.i18n) : uiLabel(n.label)});
    }
    for (const n of NAV) {
      if (!routes.has(navRoute(n))) routes.set(navRoute(n), {route:navRoute(n), label:n.label, display:t('nav.'+n.id)});
    }
    routes.set('#/guides', {route:'#/guides', label:'Guides', display:t('nav.guides')});
    routes.set('#/guides/storyline', {route:'#/guides/storyline', label:'Storyline', display:t('ui.storyline'), aliases:['walkthrough','story guide','regional progress']});
    routes.set('#/collection/hunts', {route:'#/collection/hunts', label:'Shiny hunts', display:t('search.shiny_hunts'), aliases:['ShinyBoard','shiny collection']});
    routes.set('#/news/review', {route:'#/news/review', label:'Game Update Intelligence', display:t('search.game_intelligence'), aliases:['PvP tier changes','OU UU NU','usage movements','reference review']});
    routes.set('#/settings', {route:'#/settings', label:'Settings', display:t('nav.settings')});
    for (const [id,label] of SETTINGS_SECTIONS) {
      routes.set('#/settings/'+id, {route:'#/settings/'+id, label, display:uiLabel(label), aliases:['settings '+label, t('nav.settings')+' '+uiLabel(label), ...Object.keys(SETTINGS_ALIASES).filter(k=>SETTINGS_ALIASES[k]===id)]});
    }
    routes.set('#/profile', {route:'#/profile', label:'Profile', display:t('nav.profile')});
    await openUniversalSearch([...routes.values()], () => location.hash === startRoute && routeSequence === startSequence && origin?.isConnected && !document.querySelector('.modal-back'));
  } catch (e) { toast(e.message, {kind:'warn'}); }
  finally { origin?.removeAttribute('aria-busy'); searchPending = false; }
}
function searchButton(vertical) {
  return h('button', {class:vertical?'nav-item':'icon-btn', dataset:{action:'universal-search'}, title:t('common.search'), 'aria-label':t('common.search'), onclick:showUniversalSearch}, icon('search'), vertical?h('span',{class:'label'},t('common.search')):null);
}
function toolbarExtras(compact) {
  const tb = setting('app.toolbar') || ['language'];
  return [tb.includes('notes') ? h('button', { class: 'icon-btn', title: t('notes.new'), 'aria-label': t('notes.new'),
    onclick: () => openPopout('notes', '#/new') }, icon('note')) : null,
  tb.includes('language') ? languageButton(compact) : null];
}

export function renderChrome() {
  const vertical = setting('appearance.nav') !== 'horizontal';
  const r = parseRoute();
  const activeId = navIdFor(r);
  const gear = h('button', { class: 'icon-btn' + (r.page === 'settings' ? ' on' : ''), title: translateUI('ui.shell_settings_shortcut'), 'aria-label': translateUI('ui.settings'), dataset: { action: 'settings' },
    onclick: () => go('#/settings') }, icon('gear'));
  const websites = h('button', {class: vertical ? 'nav-item' + (activeId === 'links' ? ' active' : '') : 'icon-btn' + (activeId === 'links' ? ' on' : ''),dataset: vertical ? {nav:'links'} : {action:'links'},title:t('links.title'),'aria-label':t('links.title'),'aria-current':activeId === 'links' ? 'page' : null,onclick:()=>go('#/tools/links')},icon('external'),vertical?h('span',{class:'label'},t('links.title')):null);
  const brand = h('div', { class: 'brand' }, logo(28), h('div', { class: 'text' },
    h('div', { class: 'name' }, 'PokeMMO Companion')),
  vertical ? h('div', { class: 'brand-tools' }, toolbarExtras(true)) : null);
  if (current.mod?.dispose) current.mod.dispose();
  mainEl = h('main', { class: 'main', id: 'main' });
  let shell;
  quickEl = h('div', { class: vertical ? 'quick' : 'quick-strip', role: 'list', 'aria-label': translateUI('ui.quick_access') });
  if (vertical) {
    shell = h('div', { class: 'app nav-vertical' },
      h('aside', { class: 'sidebar connected-sidebar' }, brand, profileButton(activeId === 'profile'),
        h('div', { class: 'sidebar-middle' },
          searchButton(true),
          h('nav', { 'aria-label': translateUI('ui.shell_main_navigation') }, primaryNav.map(n => navButton(n, n.id === activeId))),
          h('div', { class: 'quick-head' }, h('span', { class: 'label-text' }, t('nav.quick'))),
          quickEl),
        h('div', { class: 'sidebar-footer' },
          websites,
          SHELL === 'qt' ? h('button', {class:'nav-item',dataset:{nav:'workspace'},title:t('workspace.title'),'aria-label':t('workspace.title'),onclick:()=>post('/api/shell/command',{action:'open_workspace'})},icon('layout'),h('span',{class:'label'},t('workspace.title'))) : null,
          h('button', { class: 'nav-item' + (r.page === 'settings' ? ' active' : ''), dataset: { nav: 'settings' }, onclick: () => go('#/settings'), title: translateUI('ui.shell_settings_shortcut'), 'aria-label': t('nav.settings') },
            icon('gear'), h('span', { class: 'label' }, t('nav.settings'))),
          h('div',{class:'sidebar-utility-row'},h('button',{class:'icon-btn sidebar-add-pin',title:translateUI('ui.shell_add_pin_hint'),'aria-label':translateUI('ui.shell_add_pin'),onclick:()=>go('#/tools')},icon('plus')),h('button',{class:'sidebar-label-toggle icon-btn',type:'button','aria-expanded':'false',onclick:e=>toggleSidebarLabels(e.currentTarget)},icon('chev'))))),
      mainEl);
  } else {
    shell = h('div', { class: 'app nav-horizontal' },
      h('header', { class: 'topbar' }, brand, h('nav', { 'aria-label': translateUI('ui.shell_main_navigation') }, [profileButton(activeId === 'profile'), ...primaryNav.map(n => navButton(n, n.id === activeId))]),
        h('span', { class: 'grow' }), quickEl, searchButton(false), toolbarExtras(false), websites, SHELL==='qt'?h('button',{class:'icon-btn',title:t('workspace.title'),'aria-label':t('workspace.title'),onclick:()=>post('/api/shell/command',{action:'open_workspace'})},icon('layout')):null, gear),
      mainEl);
  }
  shell.dataset.nav = vertical ? 'vertical' : 'horizontal';
  mount(root, shell);
  applyNavCollapse();
  current = { page: null, mod: null };
  renderQuick();
  refreshProfileButtons();
  renderRoute();
}

async function renderRoute() {
  // old links keep working: My guides moved from Tools to Guides
  if (/^#\/tools\/cguides(\/|\?|$)/.test(location.hash)) { location.replace(location.hash.replace('#/tools/cguides', '#/guides/mine')); return; }
  const r = parseRoute();
  const load = Object.hasOwn(PAGES, r.page) ? PAGES[r.page] : null;
  if (!load) { go('#/home'); return; }
  const seq = ++routeSequence, host = mainEl;
  host.dataset.renderStatus='loading';
  delete host.dataset.renderedRoute;
  // update active nav without rebuilding chrome
  const activeId = navIdFor(r);
  document.querySelectorAll('.nav-item').forEach((b) => {
    const on_ = b.dataset.nav === activeId;
    b.classList.toggle('active', on_); b.setAttribute('aria-current', on_ ? 'page' : 'false');
  });
  document.querySelectorAll('.topbar .icon-btn[data-action=settings]').forEach((b) => b.classList.toggle('on', r.page === 'settings'));
  document.querySelectorAll('.topbar .icon-btn[data-action=links]').forEach(b=>{b.classList.toggle('on',activeId==='links');b.setAttribute('aria-current',activeId==='links'?'page':'false');});
  try {
    const mod = await load();
    if (seq !== routeSequence || host !== mainEl || !host.isConnected) return;
    if (current.mod && current.mod !== mod && current.mod.dispose) current.mod.dispose();
    const samePage = current.mod === mod && current.page === r.page;
    current = { page: r.page, mod };
    // Start the route render now; retain its existing same-page and async data behavior.
    r.visit = navigationVisit;
    const pending = mod.render(host, r, { samePage });
    Promise.resolve(pending).then(()=>{
      if(seq===routeSequence&&host===mainEl){host.dataset.renderStatus='ready';host.dataset.renderedRoute=r.hash;recordViewedResource(location.hash);}
    }).catch(e => {
      if (seq !== routeSequence || host !== mainEl) return;
      host.dataset.renderStatus='error';
      console.error(e);
      mount(host, h('div', { class: 'page' }, h('div', { class: 'notice bad' }, translateUI('ui.ui_error', { message: e.message }))));
    });
  } catch (e) {
    if (seq !== routeSequence || host !== mainEl) return;
    host.dataset.renderStatus='error';
    console.error(e);
    mount(host, h('div', { class: 'page' }, h('div', { class: 'notice bad' }, translateUI('ui.ui_error', { message: e.message }))));
  }
  const title = NAV.find((n) => n.id === activeId) ? t('nav.' + activeId) : activeId === 'links' ? t('links.title') : r.page === 'settings' ? t('nav.settings') : r.page === 'profile' ? t('nav.profile') : '';
  document.title = `${title} — PokeMMO Companion`;
  saveRoute(r.hash);
}

// --------------------------------------------------------------- popouts
export const POPOUT_TOOLS = {
  storyline: { title: 'Storyline', w: 380, h: 460 }, pokedex: { title: 'Pokédex', i18n: 'nav.pokedex', w: 420, h: 560 },
  reports: { title: 'Alpha & Swarm reports', w: 380, h: 480 }, phenomena: { title: 'Phenomena', w: 420, h: 520 }, typechart: { title: 'Type matchups', w: 420, h: 520 },
  breeding: { title: 'Breeding', w: 460, h: 600 }, legendaries: { title: 'Legendaries', w: 360, h: 380 },
  cave: { title: 'Altering Cave', w: 360, h: 380 }, natures: { title: 'Natures', w: 380, h: 520 },
  notes: { title: 'Notes', w: 420, h: 520, i18n: 'notes.title' }, items: { title: 'Item Library', w: 460, h: 600, i18n: 'items.title' },
  market: { title: 'Market Hub', w: 430, h: 460, i18n: 'market.hub_title' },
  showcase: { title: 'Showcase', w: 520, h: 420, i18n: 'showcase.title' }, customguide: { title: 'Guide steps', w: 400, h: 520, i18n: 'cguide.title' },
  locations: { title: 'Locations', w: 480, h: 620, i18n: 'loc.title' }, box: { title: 'My Box', w: 480, h: 600, i18n: 'box.title' },
  calculator: { title: 'Calculator', w: 300, h: 420, i18n: 'calc.title' },
  timers: { title: 'Timers', w: 360, h: 480 },
  events: { title: 'Event Hub', i18n: 'nav.events', w: 430, h: 290 },
};
export function popoutSize(tool, mode) {
  const custom = (setting(`window.${tool}.sizes`) || {})[mode];
  if (custom && custom.w) return [custom.w, custom.h];
  const p = ((state.boot.window_presets || {})[tool] || {})[mode];
  return p || [POPOUT_TOOLS[tool].w, POPOUT_TOOLS[tool].h];
}
export async function openPopout(tool, extraHash = '') {
  const def = POPOUT_TOOLS[tool];
  const mode = setting(`window.${tool}.mode`) || 'standard';
  if (SHELL === 'qt') {
    const res = await post('/api/shell/command', { action: 'open_popout', tool, mode, hash: extraHash });
    if (res.queued) return;
  }
  const [w, h_] = popoutSize(tool, mode);
  const url = `/?token=${encodeURIComponent(TOKEN)}&popout=${tool}&mode=${mode}&shell=browser${extraHash}`;
  const win = window.open(url, 'pmc-' + tool, `popup=yes,width=${w},height=${h_}`);
  if (!win) toast(translateUI('ui.shell_popup_blocked'), { kind: 'warn' });
  else toast(translateUI('ui.shell_browser_window', { label: def.i18n ? t(def.i18n) : uiLabel(def.title) }), { timeout: 3200 });
}
export function popoutButton(tool, extraHash = '') {
  return h('button', { class: 'btn ghost small', title: translateUI('ui.shell_open_window'), onclick: () => openPopout(tool, extraHash) },
    icon('popout'), SHELL==='qt'?t('workspace.open_tool'):translateUI('ui.popout'));
}

// ---------------------------------------------------------- Quick access
// Ordered, persistent list of pinned tools / pages / Pokémon (settings key nav.quick_access).
export const QA_TOOLS = {
  guides: { label: 'Guides', icon: 'guides', route: '#/guides' },
  typechart: { label: 'Type matchups', icon: 'shield', route: '#/tools/typechart', popout: 'typechart' },
  natures: { label: 'Natures', icon: 'leaf', route: '#/tools/natures', popout: 'natures' },
  breeding: { label: 'Breeding planner', icon: 'egg', route: '#/tools/breeding', popout: 'breeding' },
  team: { label: 'Team builder', icon: 'team', route: '#/tools/team' },
  ev: { label: 'EV & horde planner', icon: 'target', route: '#/tools/ev' },
  stats: { label: 'Stat calculator', icon: 'calc', route: '#/tools/stats' },
  catch: { label: 'Catch calculator', icon: 'target', route: '#/tools/catch' },
  calculator: { label: 'Calculator', i18n: 'calc.title', icon: 'calc', route: '#/tools/calculator', popout: 'calculator' },
  timers: { label: 'Timers', icon: 'clock', route: '#/tools/timers', popout: 'timers' },
  items: { label: 'Item Library', i18n: 'items.title', icon: 'bag', route: '#/tools/items', popout: 'items' },
  market: { label: 'Market Hub', i18n: 'market.hub_title', icon: 'market', route: '#/tools/market', popout: 'market' },
  notes: { label: 'Notes', i18n: 'notes.title', icon: 'note', route: '#/tools/notes', popout: 'notes' },
  box: { label: 'My Pokémon', i18n: 'collection.mine', icon: 'box', route: '#/collection', popout: 'box' },
  showcase: { label: 'Showcase', i18n: 'showcase.title', icon: 'sparkle', route: '#/collection/showcases', popout: 'showcase' },
  cguides: { label: 'My guides', i18n: 'cguide.title', icon: 'list', route: '#/guides/mine', popout: 'customguide' },
  locations: { label: 'Location explorer', i18n: 'loc.title', icon: 'map', route: '#/tools/locations', popout: 'locations' },
  links: { label: 'Websites & links', i18n: 'links.title', icon: 'external', route: '#/tools/links' },
};
const QA_PAGES = {
  pokedex: { label: 'Pokédex', icon: 'dex', route: '#/pokedex', popout: 'pokedex' },
  phenomena: { label: 'Phenomena', icon: 'live', route: '#/live/phenomena', popout: 'phenomena' },
  reports: { label: 'Alpha & Swarm reports', icon: 'live', route: '#/live/reports', popout: 'reports' },
  legendaries: { label: 'Legendaries', icon: 'crown', route: '#/live/legendaries', popout: 'legendaries' },
  cave: { label: 'Altering Cave', icon: 'crystal', route: '#/live/cave', popout: 'cave' },
  news: { label: 'Official updates', icon: 'book', route: '#/news' },
  events: { label: 'Event Hub', i18n: 'nav.events', icon: 'calendar', route: '#/events', popout: 'events' },
};
export function qaInfo(item) {
  if (item.kind === 'tool') { const x = QA_TOOLS[item.id]; return x ? { ...x, label: x.i18n ? t(x.i18n) : uiLabel(x.label) } : null; }
  if (item.kind === 'page') { const x = QA_PAGES[item.id]; return x ? { ...x, label: x.i18n ? t(x.i18n) : uiLabel(x.label) } : null; }
  if (item.kind === 'guide') return { label: t('ui.home_current_guide'), icon: 'guides', route: '#/guides/storyline?jump=1', popout: 'storyline' };
  if (item.kind === 'pokemon') {
    const sp = (state.dexCache || []).find((s) => s.id === Number(item.id));
    return { label: speciesLabel(item.id, sp?.name) || '#' + pad3(item.id), icon: 'dex', route: '#/pokedex/' + item.id, popout: 'pokedex',
      popoutHash: '#/species/' + item.id, sprite: sp && sp.icon };
  }
  return null;
}
const qaKey = (i) => i.kind + ':' + i.id;
export function isPinned(item) { return (setting('nav.quick_access') || []).some((x) => qaKey(x) === qaKey(item)); }
export async function pinToSidebar(item) {
  const list = [...(setting('nav.quick_access') || [])];
  if (list.some((x) => qaKey(x) === qaKey(item))) { toast(translateUI('ui.shell_already_pinned')); return; }
  const info = qaInfo(item);
  if (info && info.disabled) { toast(info.disabled, { kind: 'warn' }); return; }
  list.push({ kind: item.kind, id: item.id });
  await saveSettings({ 'nav.quick_access': list });
  renderQuick();
  toast(translateUI('ui.shell_pinned', { label: info?.label || item.id }));
}
export async function unpin(item) {
  await saveSettings({ 'nav.quick_access': (setting('nav.quick_access') || []).filter((x) => qaKey(x) !== qaKey(item)) });
  renderQuick();
}
async function moveQuick(from, to) {
  const list = [...(setting('nav.quick_access') || [])];
  if (to < 0 || to >= list.length || from === to) return;
  const [it] = list.splice(from, 1);
  list.splice(to, 0, it);
  await saveSettings({ 'nav.quick_access': list });
  renderQuick();
}
export function pinButton(item, small = true) {
  const pinned = isPinned(item);
  return h('button', { class: 'btn ghost' + (small ? ' small' : ''), title: pinned ? translateUI('ui.shell_remove_pin_hint') : translateUI('ui.shell_pin_hint'),
    onclick: async (e) => { const btn = e.currentTarget; if (isPinned(item)) await unpin(item); else await pinToSidebar(item);
      if (btn && btn.isConnected) btn.replaceWith(pinButton(item, small)); } }, icon('pin'), pinned ? translateUI('ui.shell_unpin') : translateUI('ui.shell_pin'));
}

function qaMenu(item, idx, anchor) {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  const info = qaInfo(item) || {};
  const r = anchor.getBoundingClientRect();
  const btn = (label, fn) => h('button', { onclick: () => { menu.remove(); fn(); } }, label);
  const menu = h('div', { class: 'menu', role: 'menu', style: { top: r.bottom + 2 + 'px', left: Math.min(r.left, innerWidth - 220) + 'px' } },
    btn(t('common.open'), () => go(info.route)),
    info.popout ? btn(translateUI('ui.shell_qa_popup'), () => openPopout(info.popout, info.popoutHash || '')) : null,
    h('div', { class: 'sep' }), btn(translateUI('ui.move_up'), () => moveQuick(idx, idx - 1)), btn(translateUI('ui.move_down'), () => moveQuick(idx, idx + 1)),
    h('div', { class: 'sep' }), btn(translateUI('ui.shell_remove_pin'), () => unpin(item)));
  document.body.append(menu);
  const close = (ev) => { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener('click', close); } };
  setTimeout(() => document.addEventListener('click', close), 0);
  menu.querySelector('button').focus();
  menu.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') { menu.remove(); anchor.focus(); } });
}

export function renderQuick() {
  if (!quickEl || !quickEl.isConnected) return;
  const list = setting('nav.quick_access') || [];
  const vertical = quickEl.classList.contains('quick');
  // Settings events can redraw these rows just after pin/reorder persistence.
  // Keep the focused control by stable item identity, not its old list index.
  // Never move focus into Quick Access from another part of the window.
  const active = document.activeElement;
  const focusedRow = quickEl.contains(active) ? active.closest('.qa-row') : null;
  const focusedKey = focusedRow?.dataset.qaKey;
  const focusedControl = ['qa-item', 'qa-pop', 'qa-more'].find(cls => active?.classList.contains(cls));
  const items = list.map((it, idx) => {
    const info = qaInfo(it);
    if (!info) return null;
    const main = h('button', { class: 'qa-item' + (info.disabled ? ' disabled' : ''), title: info.disabled || translateUI('ui.shell_qa_controls', { label: info.label }),
      'aria-disabled': info.disabled ? 'true' : null, draggable: 'true',
      onclick: () => { if (info.disabled) { toast(info.disabled, { kind: 'warn' }); return; } go(info.route); },
      oncontextmenu: (e) => { e.preventDefault(); qaMenu(it, idx, e.currentTarget); },
      onkeydown: (e) => {
        if (e.altKey && e.key === 'ArrowUp') { e.preventDefault(); moveQuick(idx, idx - 1); }
        if (e.altKey && e.key === 'ArrowDown') { e.preventDefault(); moveQuick(idx, idx + 1); }
        if (e.key === 'Delete') { e.preventDefault(); unpin(it); }
        if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) { e.preventDefault(); qaMenu(it, idx, e.currentTarget); }
      } },
    info.sprite ? h('img', { class: 'pixel qa-sprite', src: info.sprite, alt: '' }) : icon(info.icon), vertical ? h('span', { class: 'label ellipsis' }, info.label) : null);
    main.addEventListener('dragstart', (e) => { e.dataTransfer.setData('application/x-pmc-qa', String(idx)); e.dataTransfer.effectAllowed = 'move'; });
    const row = h('div', { class: 'qa-row', role: 'listitem', dataset: { idx, qaKey: qaKey(it) } }, main,
      vertical && info.popout && !info.disabled ? h('button', { class: 'icon-btn sm qa-pop', title: translateUI('ui.shell_open_popout', { label: info.label }), 'aria-label': translateUI('ui.shell_popout_aria', { label: info.label }),
        onclick: () => openPopout(info.popout, info.popoutHash || '') }, icon('popout')) : null,
      vertical ? h('button', { class: 'icon-btn sm qa-more', title: translateUI('ui.shell_options'), 'aria-label': translateUI('ui.shell_options_aria', { label: info.label }), onclick: (e) => qaMenu(it, idx, e.currentTarget) }, icon('dots')) : null);
    return row;
  });
  mount(quickEl, items.length ? items : (vertical ? h('div', { class: 'qa-empty' }, t('nav.quick_empty')) : null));
  if (focusedKey && focusedControl) {
    const row = Array.from(quickEl.querySelectorAll('.qa-row')).find(el => el.dataset.qaKey === focusedKey);
    row?.querySelector('.' + focusedControl)?.focus({ preventScroll: true });
  }
}

function quickDropTarget(e) { return e.target.closest && e.target.closest('.quick, .quick-strip'); }
document.addEventListener('dragover', (e) => {
  if (!quickDropTarget(e)) return;
  const types = [...e.dataTransfer.types];
  if (types.includes('application/x-pmc-qa') || types.includes('application/x-pmc-pin')) { e.preventDefault(); quickDropTarget(e).classList.add('drop'); }
});
document.addEventListener('dragleave', (e) => { const t = quickDropTarget(e); if (t && !t.contains(e.relatedTarget)) t.classList.remove('drop'); });
document.addEventListener('drop', async (e) => {
  const target = quickDropTarget(e);
  if (!target) return;
  e.preventDefault();
  target.classList.remove('drop');
  const rowEl = e.target.closest('.qa-row');
  const toIdx = rowEl ? Number(rowEl.dataset.idx) : (setting('nav.quick_access') || []).length;
  const from = e.dataTransfer.getData('application/x-pmc-qa');
  if (from !== '') { await moveQuick(Number(from), Math.min(toIdx, (setting('nav.quick_access') || []).length - 1)); return; }
  try {
    const item = JSON.parse(e.dataTransfer.getData('application/x-pmc-pin'));
    const list=[...(setting('nav.quick_access')||[])];
    if(list.some(x=>qaKey(x)===qaKey(item)))return;
    const info=qaInfo(item);
    if(!info||info.disabled)return;
    list.splice(Math.max(0,Math.min(toIdx,list.length)),0,{kind:item.kind,id:item.id});
    await saveSettings({'nav.quick_access':list});
    renderQuick();
    toast(translateUI('ui.shell_pinned',{label:info.label}));
  } catch (_) { /* not ours */ }
});
/** Make an element draggable into Quick access. */
export function makePinDraggable(el, item) {
  el.setAttribute('draggable', 'true');
  el.addEventListener('dragstart', (e) => { e.dataTransfer.setData('application/x-pmc-pin', JSON.stringify(item)); e.dataTransfer.effectAllowed = 'copy'; });
  return el;
}
