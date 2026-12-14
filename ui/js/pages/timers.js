import { t as translateUI } from '../i18n.js';
// Tools › Timers — your own named countdowns. Completion is detected by the backend (the page does not need to
// stay open) and delivered through your notification settings. These are NOT in-game spawn timers and are
// separate from Live's estimates.
import { h, mount, icon, get, post, api, on, toast, confirmDialog, modal } from '../core.js';
import { go, popoutButton, pinButton } from '../shell.js';
import { openRoute } from '../links.js';

let unsub = [];
let frame = null;
export function dispose() { unsub.forEach((u) => u()); unsub = []; if (frame) cancelAnimationFrame(frame); frame = null; }

export function fmt(sec) {
  const s = Math.max(0, Math.ceil(sec - 1e-6));
  const hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60), ss = s % 60;
  return (hh ? hh + ':' + String(mm).padStart(2, '0') : String(mm)) + ':' + String(ss).padStart(2, '0');
}
export const ownerRoute = (o) => {
  const guide = o?.guide || '';
  if (guide.startsWith('cg:')) return '#/guides/mine/' + guide.slice(3);
  const [kind, run, region, ...extra] = guide.split(':');
  if (kind === 'story' && run && ['kanto', 'johto', 'hoenn', 'sinnoh', 'unova'].includes(region) && !extra.length) {
    return '#/guides/storyline?' + new URLSearchParams({ region, run });
  }
  return '#/tools/timers';
};
export function builtinPresetLabel(p) {
  if (p.seconds === 3600 && p.label === '1 h') return translateUI('timerui.preset_hours', { count: 1 });
  if ([300, 900, 1800].includes(p.seconds) && p.label === p.seconds / 60 + ' min') return translateUI('timerui.preset_minutes', { count: p.seconds / 60 });
  return p.label;
}
const STATE_LABEL = { idle: 'ui.b272_timer_state_ready', running: 'ui.b272_timer_state_running', paused: 'ui.b272_timer_state_paused', done: 'ui.b272_timer_state_finished' };
export const timerStateLabel = (state) => translateUI(STATE_LABEL[state] || STATE_LABEL.idle);

export const timerToggle = t => t.state === 'running' ? [translateUI('ui.pause'), 'pause'] : t.state === 'paused' ? [translateUI('ui.resume'), 'resume'] : [translateUI('ui.start'), 'start'];

function ring(progress, size) {
  const r = size / 2 - 4, c = 2 * Math.PI * r;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `0 0 ${size} ${size}`); svg.setAttribute('width', size); svg.setAttribute('height', size);
  svg.setAttribute('class', 'tm-ring'); svg.setAttribute('aria-hidden', 'true'); svg.style.width = size + 'px'; svg.style.height = size + 'px';
  const mk = (cls) => { const e = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    e.setAttribute('cx', size / 2); e.setAttribute('cy', size / 2); e.setAttribute('r', r); e.setAttribute('class', cls); svg.append(e); return e; };
  mk('tm-ring-bg');
  const fg = mk('tm-ring-fg');
  fg.setAttribute('stroke-dasharray', String(c));
  fg.setAttribute('transform', `rotate(-90 ${size / 2} ${size / 2})`);
  svg.set = (p) => fg.setAttribute('stroke-dashoffset', String(c * (1 - Math.max(0, Math.min(1, p)))));
  svg.set(progress);
  return svg;
}

/** Shared timer list. `variant`: 'page' | 'compact' | 'standard' | 'expanded' (popout modes). */
export async function renderTimers(el, { variant = 'page' } = {}) {
  dispose();
  let data = { timers: [], presets: [] };
  let syncedAt = performance.now();
  const listEl = h('div', { class: 'tm-list ' + variant, role: 'list', 'aria-label': translateUI('ui.timers') });
  const live = h('div', { class: 'sr-only', 'aria-live': 'polite' });
  const remainingOf = (t) => (t.state === 'running' ? Math.max(0, t.remaining - (performance.now() - syncedAt) / 1000) : t.remaining);
  const act = async (t, a) => { try { await post(`/api/timers/${t.id}/${a}`); await refresh(); } catch (e) { toast(e.message, { kind: 'warn' }); } };
  const views = new Map();
  const workspace = document.body.classList.contains('workspace-panel');
  const widgetStack=document.body.classList.contains('workspace-widget-stack');
  const openedDetails = new Set();
  const saveTimer = async t => {
    try {await post('/api/timers/presets',{label:t.name,seconds:t.duration,repeat:t.repeat,sound:t.sound,notify:t.notify});toast(translateUI('ui.b272_timer_preset_saved'));await refresh();}
    catch(e){toast(e.message,{kind:'warn'});}
  };

  function card(t) {
    const compact = variant === 'compact';
    const slim = workspace && (variant !== 'expanded'||widgetStack);
    const timeEl = h('div', { class: 'tm-time', role: 'timer', 'aria-label': translateUI('ui.b272_timer_remaining') }, fmt(t.remaining));
    const rg = compact && !slim ? null : ring(t.progress, slim ? 40 : variant === 'expanded' || variant === 'page' ? 92 : 64);
    const toggle = timerToggle(t);
    const name = h('div', { class: 'tm-name' }, t.name);
    const rename = async () => {
      const inp = h('input', { class: 'input', value: t.name, 'aria-label': translateUI('ui.b272_timer_name'), maxlength: '60' });
      name.replaceWith(inp); inp.focus(); inp.select();
      let finished=false;
      const done = async (save) => { if(finished)return;finished=true; if (save && inp.value.trim() !== t.name) await api('PATCH', `/api/timers/${t.id}`, { name: inp.value }); await refresh(); };
      inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') done(true); if (e.key === 'Escape') { e.stopPropagation(); done(false); } });
      inp.addEventListener('blur', () => done(true));
    };
    const bar = compact && !slim ? h('div', { class: 'tm-bar' }, h('span', { style: { width: (t.progress * 100).toFixed(1) + '%' } })) : null;
    const c = h('div', { class: 'tm-card ' + t.state + (slim?' tm-slim':''), role: 'listitem', tabindex: '0', dataset: { id: t.id, state: t.state },
      'aria-label': `${t.name}: ${timerStateLabel(t.state)}`,
      onkeydown: (e) => {
        if (e.target !== c) return;
        if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); act(t, toggle[1]); }
        else if (e.key === 'r' || e.key === 'R') { e.preventDefault(); act(t, 'reset'); }
      } },
    rg ? h('div', { class: 'tm-ringwrap' }, rg, slim?null:timeEl) : null,
    h('div', { class: 'tm-main' },
      h('div', { class: 'row tight' }, name, t.owner && t.owner.label ? h('button', { class: 'chip tiny btnlike tm-owner', title: translateUI('ui.b272_timer_guide'),
        onclick: () => openRoute(ownerRoute(t.owner)) }, icon('guides'), t.owner.label) : null, t.repeat ? h('span', { class: 'chip tiny', title: translateUI('ui.b272_timer_repeat_auto') }, translateUI('ui.b272_timer_repeat_chip')) : null,
        t.pinned ? h('span', { class: 'chip tiny' }, translateUI('ui.b272_timer_quick')) : null),
      slim ? timeEl : compact ? h('div', { class: 'row tight' }, timeEl, bar) : null,
      h('div', { class: 'tiny muted tm-state' }, timerStateLabel(t.state), t.state === 'done' && t.late_by >= 5 ? translateUI('ui.b272_timer_late') : '',
        t.state !== 'done' ? translateUI('ui.b272_timer_of', { duration: fmt(t.duration) }) : ''),
      h('div', { class: 'row tight tm-actions' },
        h('button', { class: 'btn small' + (t.state === 'running' ? '' : ' primary'), onclick: () => act(t, toggle[1]) }, toggle[0]),
        h('button', { class: 'btn small ghost', onclick: () => act(t, 'reset'), title: translateUI('ui.b272_timer_reset_key') }, translateUI('ui.reset')),
        !slim && !compact ? h('button',{class:'btn small ghost',onclick:()=>saveTimer(t)},icon('star'),translateUI('timerui.save_timer')) : null,
        compact ? null : h('button', { class: 'btn small ghost', onclick: () => act(t, 'duplicate') }, translateUI('ui.duplicate')),
        compact ? null : h('button', { class: 'icon-btn', 'aria-label': translateUI('ui.b272_timer_rename', { name: t.name }), title: translateUI('ui.rename'), onclick: rename }, icon('note')),
        compact ? null : h('button', { class: 'icon-btn', 'aria-pressed': String(t.repeat), 'aria-label': translateUI('ui.repeat'), title: t.repeat ? translateUI('ui.b272_timer_repeat_on') : translateUI('ui.b272_timer_repeat_off'),
          onclick: async () => { await api('PATCH', `/api/timers/${t.id}`, { repeat: !t.repeat }); refresh(); } }, icon('refresh')),
        compact || workspace ? null : h('button', { class: 'icon-btn', 'aria-pressed': String(t.sound), 'aria-label': translateUI('ui.sound'), title: t.sound ? translateUI('ui.b272_timer_sound_on') : translateUI('ui.b272_timer_sound_off'),
          onclick: async () => { await api('PATCH', `/api/timers/${t.id}`, { sound: !t.sound }); refresh(); } }, icon('bell')),
        compact ? null : h('button', { class: 'icon-btn', 'aria-label': translateUI('ui.b272_timer_delete_name', { name: t.name }), title: translateUI('ui.delete'),
          onclick: async () => { if (await confirmDialog(translateUI('ui.b272_timer_delete'), translateUI('ui.b272_timer_delete_confirm', { name: t.name }), translateUI('common.delete'), true)) { await api('DELETE', `/api/timers/${t.id}`); refresh(); } } }, icon('trash')))));
    if(slim){
      const actions=c.querySelector('.tm-actions');
      const more=h('details',{class:'tm-more',open:openedDetails.has(t.id),ontoggle:e=>{if(e.currentTarget.open)openedDetails.add(t.id);else openedDetails.delete(t.id);}},h('summary',{'aria-label':translateUI('timerui.more')},icon('dots')));
      const options=h('div',{class:'tm-more-actions'});
      [...actions.children].slice(2).forEach(b=>options.append(b));
      options.prepend(h('button',{class:'btn small ghost',onclick:()=>saveTimer(t)},icon('star'),translateUI('timerui.save_timer')));
      more.append(options);actions.append(more);
    }
    views.set(t.id, { t, timeEl, rg, bar });
    return c;
  }

  function draw() {
    views.clear();
    mount(listEl, data.timers.length ? data.timers.map(card) : h('div', { class: 'empty small' }, translateUI('ui.b272_timer_empty')));
  }
  async function refresh() {
    const keepFocus = document.activeElement && document.activeElement.closest && document.activeElement.closest('.tm-card');
    const fid = keepFocus && keepFocus.dataset.id;
    data = await get('/api/timers');
    syncedAt = performance.now();
    drawPresets(data.user_presets);
    draw();
    if (fid) { const n = listEl.querySelector(`.tm-card[data-id="${fid}"]`); if (n) n.focus(); }
  }
  function loop() {
    for (const { t, timeEl, rg, bar } of views.values()) {
      if (t.state !== 'running') continue;
      const rem = remainingOf(t);
      const txt = fmt(rem);
      if (timeEl.textContent !== txt) timeEl.textContent = txt;
      const p = 1 - rem / t.duration;
      if (rg) rg.set(p);
      if (bar) bar.firstChild.style.width = (p * 100).toFixed(1) + '%';
    }
    frame = el.isConnected ? requestAnimationFrame(loop) : null;
  }

  // ---- new timer form
  const nameIn = h('input', { class: 'input', placeholder: translateUI('ui.b272_timer_placeholder'), 'aria-label': translateUI('ui.b272_timer_new_name'), maxlength: '60' });
  const num = (label, max, val) => h('input', { class: 'input tm-num', type: 'number', min: '0', max: String(max), value: String(val), 'aria-label': label, inputmode: 'numeric' });
  const hh = num(translateUI('ui.b272_timer_hours'), 99, 0), mm = num(translateUI('ui.minutes'), 59, 10), ss = num(translateUI('ui.seconds'), 59, 0);
  const repeat = h('input', { type: 'checkbox', 'aria-label': translateUI('ui.repeat') });
  const sound = h('input', { type: 'checkbox', checked: true, 'aria-label': translateUI('ui.sound') });
  const add = async (start) => {
    const secs = (Number(hh.value) || 0) * 3600 + (Number(mm.value) || 0) * 60 + (Number(ss.value) || 0);
    try { await post('/api/timers', { name: nameIn.value, seconds: secs, repeat: repeat.checked, sound: sound.checked, start }); nameIn.value = ''; await refresh(); }
    catch (e) { toast(e.message, { kind: 'warn' }); }
  };
  const presets = h('div', { class: 'row tight tm-presets', role: 'group', 'aria-label': translateUI('ui.presets') });
  const form = h('form', { class: 'tm-form', onsubmit: (e) => { e.preventDefault(); add(true); } },
    variant === 'compact' && !workspace ? null : nameIn,
    h('div', { class: 'row tight' }, hh, h('span', null, translateUI('timerui.hour')), mm, h('span', null, translateUI('timerui.minute')), ss, h('span', null, translateUI('timerui.second')),
      h('label', { class: 'row tight small' }, repeat, translateUI('ui.repeat')), workspace ? null : h('label', { class: 'row tight small' }, sound, translateUI('ui.sound'))),
    h('div', { class: 'row tight' }, h('button', { class: 'btn primary small', type: 'submit' }, icon('plus'), translateUI('ui.b272_timer_add_start')),
      h('button', { class: 'btn small', type: 'button', onclick: () => add(false) }, translateUI('ui.add')),
      h('button', { class: 'btn small ghost', type: 'button', title: translateUI('ui.b272_timer_preset_help'), onclick: async () => {
        const secs = (Number(hh.value) || 0) * 3600 + (Number(mm.value) || 0) * 60 + (Number(ss.value) || 0);
        try { await post('/api/timers/presets', { label: nameIn.value || fmt(secs), seconds: secs, repeat: repeat.checked, sound: sound.checked }); toast(translateUI('ui.b272_timer_preset_saved')); await refresh(); }
        catch (e) { toast(e.message, { kind: 'warn' }); } } }, translateUI('ui.b272_timer_preset_save'))));

  const showForm = variant !== 'compact' || workspace;
  const quick=workspace&&(variant!=='expanded'||widgetStack);
  const presetCount=h('span',{class:'tm-preset-count tiny muted','aria-hidden':'true'});
  const presetSection=quick?h('details',{class:'tm-preset-library'},
    h('summary',null,icon('star'),translateUI('ui.presets'),presetCount),presets):presets;
  const formSection=quick?h('details',{class:'tm-new'},h('summary',null,icon('plus'),translateUI('timerui.new_timer')),form):form;
  // Keep the active timer list dominant; management remains one click away.
  const top=h('div',{class:'tm-top'+(quick?' tm-quick-actions':'')},
    ...(quick?[showForm?formSection:null,presetSection]:[presetSection,showForm?formSection:null]));
  mount(el, h('div', { class: 'tm-wrap ' + variant + (variant === 'page' && el.closest('#main') ? ' timer-main' : '') },
    quick?listEl:top,quick?top:listEl,live,
    variant === 'page' ? h('details', { class: 'tm-help small muted' }, h('summary', null, translateUI('ui.b272_timer_help')),
      h('p', null, translateUI('ui.b272_timer_help_bg'),
        translateUI('ui.b272_timer_help_sleep')),
      h('p', null, translateUI('ui.b272_timer_help_sound'),
        translateUI('ui.b272_timer_help_manual'))) : null));
  data = await get('/api/timers');
  syncedAt = performance.now();
  // Edit only the saved template. A launched timer is an independent record.
  async function editPreset(p) {
    const name = h('input', { class:'input', value:p.label, maxlength:60, required:true });
    const hours = num(translateUI('ui.b272_timer_hours'),99,Math.floor(p.seconds/3600));
    const minutes = num(translateUI('ui.minutes'),59,Math.floor(p.seconds/60)%60);
    const seconds = num(translateUI('ui.seconds'),59,p.seconds%60);
    const fields = [hours,minutes,seconds];
    const flags = { repeat:'ui.repeat', sound:'ui.sound', notify:'ui.notifications' };
    const options = Object.fromEntries(Object.keys(flags).map(key => [key, h('input', {type:'checkbox', checked:p[key]})]));
    const error = h('div', {class:'small',role:'alert',style:{color:'var(--bad)'}});
    const body = h('div', {class:'stack tm-edit-preset'},
      h('label', {class:'stack tight'}, translateUI('ui.name'), name),
      h('div', {class:'row wrap'}, fields.map(field => h('label', {class:'stack tight'},field.getAttribute('aria-label'),field))),
      h('div', {class:'row wrap'}, Object.entries(flags).map(([key,label]) => h('label',{class:'row tight'},options[key],translateUI(label)))),
      error);
    let saving = false;
    const saved = await modal({title:translateUI('timerui.edit_preset'), body, actions:[
      {label:translateUI('ui.cancel'), kind:'ghost', value:null},
      {label:translateUI('ui.save'), kind:'primary', handler:async () => {
        if (saving || !name.reportValidity() || !fields.every(field => field.reportValidity())) return false;
        const duration = hours.valueAsNumber*3600 + minutes.valueAsNumber*60 + seconds.valueAsNumber;
        if (!name.value.trim() || !Number.isInteger(duration) || duration<1) {
          error.textContent=translateUI('timerui.invalid_preset');
          return false;
        }
        saving = true;
        try {
          const current = data.user_presets?.find(row => row.id===p.id);
          if (!current || Object.keys(p).some(key => current[key]!==p[key])) {
            error.textContent=translateUI('timerui.preset_changed');
            return false;
          }
          return await api('PUT', '/api/timers/presets/'+p.id, {
            label:name.value.trim(), seconds:duration, repeat:options.repeat.checked, sound:options.sound.checked, notify:options.notify.checked, expected:p
          });
        } catch (e) { error.textContent=e.message; return false; }
        finally { saving=false; }
      }}
    ]});
    if (saved) { toast(translateUI('ui.b272_timer_preset_saved')); await refresh(); }
  }

  function drawPresets(list) {
    const up = list || data.user_presets || [];
    presetCount.textContent=String(data.presets.length+up.length);
    mount(presets, data.presets.map((p) => h('button', { class: 'btn small', type: 'button', onclick: async () => {
      await post('/api/timers', { name: builtinPresetLabel(p), seconds: p.seconds, start: true }); refresh(); } }, builtinPresetLabel(p))),
    up.map((p) => h('span', { class: 'tm-upreset' }, h('button', { class: 'btn small', type: 'button', title: translateUI('ui.b272_timer_preset_start', { name: p.label, duration: fmt(p.seconds) }), onclick: async () => {
      await post('/api/timers', { name: p.label, seconds: p.seconds, repeat: p.repeat, sound: p.sound, notify: p.notify, start: true }); refresh(); } }, icon('star'), p.label),
    variant === 'page' ? h('button', { class:'btn ghost small tm-edit', type:'button',
      'aria-label':translateUI('timerui.edit_preset')+' · '+p.label, onclick:()=>editPreset(p) },translateUI('common.edit')) : null,
    variant === 'compact' ? null : h('button', { class: 'icon-btn tiny', 'aria-label': translateUI('ui.b272_timer_preset_delete_name', { name: p.label }), title: translateUI('ui.b272_timer_preset_delete_title'), onclick: async () => {
      if (await confirmDialog(translateUI('ui.b272_timer_preset_delete'), translateUI('ui.b272_timer_preset_delete_confirm', { name: p.label }), translateUI('common.delete'), true)) { await api('DELETE', `/api/timers/presets/${p.id}`); await refresh(); } } }, icon('close')))));
    if (!list) get('/api/timers/presets').then((r) => { data.user_presets = r.presets; drawPresets(r.presets); }).catch(() => {});
  }
  drawPresets(data.user_presets);
  draw();
  unsub.push(on('timers', (p) => { refresh(); }));
  unsub.push(on('timers.done', (p) => { live.textContent = p.title; refresh(); }));
  frame = requestAnimationFrame(loop);
  return { refresh };
}

export async function render(el) {
  const page = h('div', { class: 'page' });
  mount(el, page);
  page.append(h('div', { class: 'page-head' },
    h('button', { class: 'btn ghost', onclick: () => go('#/tools') }, icon('back'), translateUI('tools.title')),
    h('div', null, h('h1', null, translateUI('ui.timers')), h('div', { class: 'sub' }, translateUI('ui.b272_timer_desc'))),
    h('div', { class: 'actions' }, pinButton({ kind: 'tool', id: 'timers' }), popoutButton('timers'))));
  const body = h('div');
  page.append(body);
  await renderTimers(body, { variant: 'page' });
}
