import { number, plural, t, uiLabel } from '../i18n.js';
import { gameTerm } from '../game-locale.js';
// My guides — user-authored guides with checklists and repeatable cycles (docs/design/18 §5).
// The bundled storyline guides and character runs are untouched; these are separate records.
import { guideExtras } from '../guide-extras.js';
import { workspaceDraftPreview } from '../library-workspace-preview.js';
import { h, mount, icon, get, api, post, setting, saveSettings, on, notice, toast, relTime, fmtDate, cap, confirmDialog, modal, WINDOW_ID } from '../core.js';
import { go, popoutButton, pinButton, openPopout } from '../shell.js';
import { linkChip, pickLink, linkedNotes, fileToBase64, pickFile, downloadText, openRoute } from '../links.js';

export const SCOPES = [['custom', 'Custom'], ['gym_rerun', 'Gym rerun'], ['elite_four', 'Elite Four rerun'], ['money', 'Money-making'], ['farming', 'Farming'],
  ['shiny', 'Shiny hunting'], ['daily', 'Daily routine'], ['item_hunt', 'Item hunt'], ['seasonal', 'Seasonal event'], ['breeding', 'Breeding routine'], ['hunting', 'Hunting plan'], ['storyline', 'Storyline']];
const REGIONS = ['', 'kanto', 'johto', 'hoenn', 'sinnoh', 'unova'];
let unsub = [];
export function dispose() { unsub.forEach((u) => u()); unsub = []; }

function progressBar(done, total) {
  const pct = total ? Math.round(done / total * 100) : 0;
  return h('div', { class: 'progress cg-progress', role: 'progressbar', 'aria-valuenow': pct, 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('span', { style: { width: pct + '%' } }));
}

export async function render(el, route) {
  dispose();
  const id = route.parts[1];
  if (id) return renderGuide(el, id, route);
  const res = await get('/api/cguides?archived=1');
  const page = h('div', { class: 'page' });
  mount(el, page);
  page.append(h('div', { class: 'page-head' },
    h('div', null, h('h1', null, t('personal.guide_title')), h('div', { class: 'sub' }, t('personal.guide_intro'))),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', onclick: () => createDialog() }, icon('plus'), t('cguide.new')),
      h('button', { class: 'btn', onclick: () => importDialog() }, icon('download'), t('common.import')),
      h('a', { class: 'btn ghost', href: '#/tools/notes' }, t('notes.library')),
      pinButton({ kind: 'tool', id: 'cguides' }), popoutButton('customguide'))));
  const cat = route.query.get('cat') || '';
  const used = [...new Set(res.guides.map((g) => g.scope))];
  if (used.length > 1) page.append(h('div', { class: 'row wrap', style: { marginBottom: '10px' }, role: 'tablist', 'aria-label': t('personal.guide_categories') },
    [['', t('ui.all')], ...SCOPES.filter(([k]) => used.includes(k))].map(([k, l]) => h('button', { class: 'chip btnlike' + (cat === k ? ' active' : ''), role: 'tab', 'aria-selected': String(cat === k),
      onclick: () => go('#/guides/mine' + (k ? '?cat=' + k : '')) }, uiLabel(l), h('span', { class: 'count' }, k ? res.guides.filter((g) => g.scope === k && !g.archived_at).length : res.guides.filter((g) => !g.archived_at).length)))));
  const inCat = (g) => !cat || g.scope === cat;
  const active = res.guides.filter((g) => !g.archived_at && inCat(g)), archived = res.guides.filter((g) => g.archived_at && inCat(g));
  const card = (g) => h('button', { class: 'card cg-card', onclick: () => go('#/guides/mine/' + g.id) },
    h('div', { class: 'row' }, h('strong', { class: 'grow' }, g.title), h('span', { class: 'chip' }, uiLabel(g.scope_label)), g.recurring ? h('span', { class: 'chip', title: t('personal.guide_repeatable') }, '↻ ' + g.cycle_number) : null),
    h('div', { class: 'small muted' }, [g.folder, g.region && gameTerm('region', cap(g.region)), g.location].filter(Boolean).join(' · ') || ' '),
    progressBar(g.done, g.checks), h('div', { class: 'tiny muted' }, t('personal.guide_progress_detail', { done: number(g.done), total: number(g.checks), age: relTime(g.updated_at) })
      + (g.cycles_completed ? ' · ' + plural('personal.guide_cycles_completed', g.cycles_completed) : '')));
  page.append(active.length ? h('div', { class: 'cg-grid' }, active.map(card)) :
    h('div', { class: 'empty' }, h('h3', null, t('personal.guide_empty')), h('p', null, t('personal.guide_empty_body')),
      h('button', { class: 'btn primary', onclick: () => createDialog() }, t('cguide.new'))));
  if (archived.length) page.append(h('details', null, h('summary', { class: 'small' }, `${t('notes.archived')} (${archived.length})`), h('div', { class: 'cg-grid' }, archived.map(card))));
  unsub.push(on('cguides', (d, ev) => { if (ev.origin !== WINDOW_ID) render(el, route); }));
  if (route.query.get('new')) { const sc = route.query.get('scope'); history.replaceState(null, '', '#/guides/mine'); createDialog(SCOPES.some(([k]) => k === sc) ? { scope: sc, recurring: sc === 'gym_rerun' } : {}); }
}

async function createDialog(prefill = {}) {
  const v = { title: '', scope: 'custom', region: '', location: '', recurring: false, description: '', ...prefill };
  const body = h('div', { class: 'stack tight' },
    h('label', { class: 'label' }, t('ui.title')), h('input', { class: 'input', value: v.title, 'aria-label': t('ui.title'), maxlength: 120, oninput: (e) => { v.title = e.target.value; } }),
    h('div', { class: 'grid-2' }, h('div', null, h('label', { class: 'label' }, t('personal.guide_type')), h('select', { class: 'input', 'aria-label': t('personal.guide_type'), onchange: (e) => { v.scope = e.target.value; if (e.target.value === 'gym_rerun') { v.recurring = true; rec.checked = true; } } },
      SCOPES.map(([a, b]) => h('option', { value: a, selected: v.scope === a ? 'selected' : null }, uiLabel(b))))),
    h('div', null, h('label', { class: 'label' }, t('ui.region')), h('select', { class: 'input', 'aria-label': t('ui.region'), onchange: (e) => { v.region = e.target.value; } }, REGIONS.map((r) => h('option', { value: r }, r ? gameTerm('region', cap(r)) : '—'))))),
    h('label', { class: 'label' }, t('personal.guide_location_optional')), h('input', { class: 'input', 'aria-label': t('personal.guide_location_optional'), maxlength: 80, oninput: (e) => { v.location = e.target.value; } }));
  const rec = h('input', { type: 'checkbox', class: 'check', checked: v.recurring, onchange: (e) => { v.recurring = e.target.checked; } });
  body.append(h('label', { class: 'row' }, rec, h('span', null, t('personal.guide_repeat_explanation'))));
  const ok = await modal({ title: t('cguide.new'), body, actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
    { label: t('personal.guide_create'), kind: 'primary', value: true, handler: () => (v.title.trim() ? true : (toast(t('personal.guide_title_required')), false)) }] });
  if (!ok) return;
  const g = await post('/api/cguides', v);
  go('#/guides/mine/' + g.id + '?edit=1');
}

async function importDialog() {
  const file = await pickFile('.txt,.md,.markdown,.odt,.docx,.html,.htm');
  if (!file) return;
  try {
    const preview = await post('/api/cguides/import/preview', { filename: file.name, content_b64: await fileToBase64(file) });
    await reviewGuideImport(preview, { source: file.name });
  } catch (e) { toast(uiLabel(e.message), { kind: 'warn' }); }
}

export async function copyNoteToGuide(note) {
  const preview = await post('/api/cguides/import/preview', { text: note.body, note_id: note.id });
  if (preview.steps.length >= 2000) throw new Error(t('personal.note_copy_limit'));
  const title = note.title || preview.title;
  const source = t('personal.guide_source_note');
  const link = { kind: 'note', ref: note.id, label: [...(note.title || t('notes.untitled'))].slice(0, 120).join('') };
  const linked = { kind: 'text', depth: 0, text: source, links: [link] };
  await reviewGuideImport({ ...preview, title, count: preview.count + 1, steps: [linked, ...preview.steps] },
    { source: title, folder: note.folder, copyingNote: true });
}

async function reviewGuideImport(prev, { source, folder = '', copyingNote = false }) {
  const title = h('input', { class: 'input', 'aria-label': t('ui.title'), maxlength: 120, value: [...prev.title].slice(0, 120).join('') });
  const size = 60;
  let pageIndex = 0;
  const pages = Math.max(1, Math.ceil(prev.steps.length / size));
  const preview = h('div', { class: 'cg-preview', tabindex: '0' });
  const status = h('span', { class: 'small muted', role: 'status' });
  const previous = h('button', { type: 'button', class: 'btn small', onclick: () => showPage(pageIndex - 1) }, t('ui.previous'));
  const next = h('button', { type: 'button', class: 'btn small', onclick: () => showPage(pageIndex + 1) }, t('ui.next'));
  function showPage(index) {
    pageIndex = Math.max(0, Math.min(pages - 1, index));
    const start = pageIndex * size, end = Math.min(start + size, prev.steps.length);
    mount(preview, prev.steps.slice(start, end).map((s) => h('div', { class: 'cg-step k-' + s.kind, style: { paddingLeft: (s.depth * 16) + 'px' } }, s.kind === 'check' ? '☐ ' : '', s.text, s.media_id ? h('img', { class: 'cg-img', src: '/media/' + s.media_id, alt: s.text, loading: 'lazy' }) : null, s.links?.length ? ' · ' + s.links.map((link) => link.label).join(', ') : '')));
    preview.scrollTop = 0;
    status.textContent = t('personal.guide_import_range', { first: number(prev.steps.length ? start + 1 : 0), last: number(end), total: number(prev.steps.length) });
    previous.disabled = pageIndex === 0;
    next.disabled = pageIndex === pages - 1;
  }
  showPage(0);
  const ok = await modal({ title: t(copyingNote ? 'personal.note_copy_guide' : 'personal.guide_import'), wide: true, body: h('div', { class: 'stack tight' },
    h('div', { class: 'small' }, plural('personal.guide_import_summary', prev.count, { file: source })),
    prev.warnings.map((w) => notice('info', uiLabel(w))), h('label', { class: 'label' }, t('ui.title')), title,
    preview, h('div', { class: 'row wrap tight cg-preview-pages' }, status, h('span', { class: 'grow' }), pages > 1 ? [previous, next] : null)),
  actions: [{ label: t('common.cancel'), kind: 'ghost', value: false }, { label: t(copyingNote ? 'cguide.new' : 'common.import'), kind: 'primary', value: true }] });
  if (!ok) return;
  const g = await post('/api/cguides', { title: title.value.trim() || [...prev.title].slice(0, 120).join(''), steps: prev.steps, source, folder });
  go('#/guides/mine/' + g.id);
}

async function copyGuideToNote(guide) {
  try {
    const { markdown } = await get(`/api/cguides/${guide.id}/export?pictures=local`);
    if ([...markdown].length > 200_000) {
      toast(t('personal.guide_note_too_long'), { kind: 'warn' });
      return;
    }
    const accepted = await modal({ title: t('personal.guide_copy_note'),
      body: h('div', { class: 'stack tight' }, t('personal.guide_copy_note_hint'),
        h('textarea', { class: 'input note-import-excerpt', readonly: true, rows: 10,
          'aria-label': t('noteui.preview') }, markdown)),
      actions: [{ label: t('common.cancel'), value: false, kind: 'ghost' },
        { label: t('notes.new'), value: true, kind: 'primary' }] });
    if (!accepted) return;
    const note = await post('/api/notes', { title: guide.title, folder: guide.folder, body: markdown,
      links: [{ kind: 'custom_guide', ref: guide.id, label: guide.title }] });
    go('#/tools/notes/' + note.id);
  } catch (e) { toast(e.message, { kind: 'warn' }); }
}

export function stepRow(g, s, { onToggle, compact, readOnly = false } = {}) {
  const links = () => s.links.map((link) => {
    const chip = linkChip(link);
    if (readOnly) chip.querySelector('button').disabled = true;
    return chip;
  });
  const image = () => !compact && s.media_url ? h('img', { src: s.media_url, alt: s.media_label || '',
    class: 'cg-img', loading: 'lazy', onerror: (e) => e.currentTarget.replaceWith(
      h('span', { class: 'small muted cg-img-unavailable' }, t('personal.guide_picture_unavailable'))) }) : null;
  if (s.kind === 'heading' || s.kind === 'text') {
    const heading = s.kind === 'heading';
    const marginLeft = `${s.depth * 18}px`;
    if (compact || (!s.links.length && !s.media_url)) {
      return heading ? h('h3', { class: 'cg-heading' }, s.text)
        : h('p', { class: 'cg-text small', style: { marginLeft } }, s.text);
    }
    return h('div', { style: { marginLeft } },
      heading ? h('h3', { class: 'cg-heading' }, s.text) : h('p', { class: 'cg-text small' }, s.text),
      s.links.length ? h('div', { class: 'row wrap' }, links()) : null, image());
  }
  const box = h('input', { type: 'checkbox', class: 'check', checked: !!s.done_at, disabled: readOnly, 'aria-label': s.text,
    onchange: readOnly || !onToggle ? null : (e) => onToggle(s, e.target.checked) });
  return h('label', { class: 'cg-check' + (s.done_at ? ' done' : ''), dataset: { step: s.id || '' }, style: { marginLeft: (s.depth * 18) + 'px' } }, box,
    h('span', { class: 'grow' }, s.text, !compact && s.links.length ? h('span', { class: 'row wrap', style: { marginTop: '2px' } }, links()) : null, image()),
    !compact && s.done_at ? h('span', { class: 'tiny muted nowrap' }, relTime(s.done_at)) : null);
}

async function renderGuide(el, id, route) {
  let g;
  try { g = await get('/api/cguides/' + id); } catch (e) { mount(el, h('div', { class: 'page' }, notice('bad', t('personal.guide_unavailable')), h('button', { class: 'btn', onclick: () => go('#/guides/mine') }, t('common.back')))); return; }
  const editing = route.query.get('edit') === '1';
  let editPane = null;
  const leave = async (target) => {
    if (editing && editPane?.isSaving()) return;
    if (editing && editPane?.hasUnsavedChanges()) {
      if (!await confirmDialog(t('personal.guide_discard_title'), t('personal.guide_discard_body'), t('personal.guide_discard'), true)) return;
      if (!await editPane.discardRecovery()) return;
    }
    go(target);
  };
  const page = h('div', { class: 'page' });
  mount(el, page);
  const toggle = async (s, done) => { g = await post(`/api/cguides/${g.id}/mark`, { step_id: s.id, done }); draw(); };
  const head = () => h('div', { class: 'page-head' }, h('button', { class: 'btn ghost', onclick: () => leave('#/guides/mine') }, icon('back'), t('cguide.title')),
    h('div', null, h('h1', null, g.title), h('div', { class: 'sub' }, [uiLabel(g.scope_label), g.region && gameTerm('region', cap(g.region)), g.location, g.recurring ? t('personal.guide_cycle', { count: number(g.cycle?.number ?? 1) }) : null].filter(Boolean).join(' · '))),
    h('div', { class: 'actions' }, editing ? h('button', { class: 'btn primary', onclick: () => leave('#/guides/mine/' + g.id) }, t('personal.guide_done_editing')) :
      h('button', { class: 'btn', onclick: () => go('#/guides/mine/' + g.id + '?edit=1') }, icon('edit'), t('common.edit')),
    h('button', { class: 'btn ghost', title: t('personal.guide_floating'), onclick: async () => { await saveSettings({ 'customguide.active': g.id }); openPopout('customguide'); } }, icon('popout'), t('common.popout')),
    editing ? null : h('button', { class: 'btn ghost', onclick: () => copyGuideToNote(g) }, t('personal.guide_copy_note')),
    h('button', { class: 'btn ghost', onclick: async () => { const r = await get(`/api/cguides/${g.id}/export`); downloadText(`${g.title.replace(/[^\w-]+/g, '_')}.md`, r.markdown); } }, icon('download'), 'Markdown')));
  const body = h('div');
  const gx = guideExtras({ key: 'cg:' + g.id, title: g.title, steps: Object.fromEntries(g.steps.map((s) => [s.id, s.text.slice(0, 40)])),
    cycle: async (create) => { if (create && !g.cycle) g.cycle = await post(`/api/cguides/${g.id}/cycle`); return g.cycle ? g.cycle.id : null; } });
  unsub.push(gx.dispose);
  const gxPanel = gx.panel();
  const row = (s) => (s.kind === 'check' ? h('div', { class: 'cg-step-wrap' }, stepRow(g, s, { onToggle: toggle }), h('div', { style: { marginLeft: (s.depth * 18 + 28) + 'px' } }, gx.stepTimers(s.id)))
    : stepRow(g, s, { onToggle: toggle }));
  const draw = () => {
    if (editing) { editPane = editor(g, (ng) => { g = ng; }); mount(body, editPane); return; }
    mount(body, h('div', { class: 'grid-2', style: { gridTemplateColumns: 'minmax(0,1fr) minmax(260px, 370px)', alignItems: 'start' } },
      h('div', { class: 'card stack tight' }, g.description ? h('p', { class: 'small', style: { margin: 0, whiteSpace: 'pre-line' } }, g.description) : null,
        h('div', { class: 'row' }, progressBar(g.done, g.checks), h('span', { class: 'small nowrap' }, `${g.done} / ${g.checks}`)),
        g.steps.length ? g.steps.map(row) : h('div', { class: 'empty' }, t('personal.guide_no_steps'), h('button', { class: 'btn small', onclick: () => go('#/guides/mine/' + g.id + '?edit=1') }, t('common.edit')))),
      h('div', { class: 'stack' },
        h('div', { class: 'card stack tight' }, h('h3', { style: { margin: 0 } }, g.recurring ? t('personal.guide_cycle_title', { count: number(g.cycle?.number ?? 1) }) : t('personal.guide_progress')),
          g.cycle ? h('div', { class: 'small muted' }, t('personal.guide_started', { date: fmtDate(g.cycle.started_at, true) })) : null,
          h('button', { class: 'btn' + (g.done === g.checks && g.checks ? ' primary' : ''), onclick: async () => {
            if (g.done < g.checks && !(await confirmDialog(t('personal.guide_finish_prompt'), plural('personal.guide_remaining', g.checks - g.done), t('personal.guide_finish')))) return;
            g = await post(`/api/cguides/${g.id}/complete`, { note: '' }); toast(g.recurring ? t('personal.guide_cycle_started', { count: number(g.cycle.number) }) : t('personal.guide_complete')); draw(); gx.load(); } },
          g.recurring ? t('personal.guide_next_cycle') : t('personal.guide_mark_complete')),
          g.history.filter((c) => c.completed_at).length ? h('div', { class: 'stack tight' }, h('span', { class: 'label' }, t('ui.history')),
            g.history.filter((c) => c.completed_at).slice(0, 12).map((c) => h('div', { class: 'small' }, `#${c.number} · ${fmtDate(c.completed_at)} · ${c.done}/${g.checks}`, c.note ? ` · ${c.note}` : ''))) : null),
        gxPanel,
        linkedNotes('custom_guide', g.id, g.title),
        h('div', { class: 'row wrap' }, h('button', { class: 'btn ghost small', onclick: async () => { g = await post(`/api/cguides/${g.id}/archive`, { archived: !g.archived_at }); draw(); } },
          icon('archive'), g.archived_at ? t('common.unarchive') : t('common.archive')),
        h('button', { class: 'btn danger ghost small', onclick: async () => { if (await confirmDialog(t('personal.guide_delete_prompt'), t('personal.guide_delete_body'), t('common.delete'), true)) {
          try { await api('DELETE', '/api/cguides/' + g.id); go('#/guides/mine'); }
          catch (e) { toast(uiLabel(e.message), { kind: 'warn' }); } } } }, icon('trash'), t('common.delete'))))));
  };
  page.append(head(), body);
  draw();
  if (!editing) gx.load().catch((e) => console.warn(e));
  unsub.push(on('cguides', async (d, ev) => { if (ev.origin !== WINDOW_ID && d.id === g.id && !editing) { g = await get('/api/cguides/' + g.id); draw(); } }));
}

function editor(g, onSaved) {
  const meta = { folder: g.folder || '', title: g.title, scope: g.scope, region: g.region || '', location: g.location || '', recurring: g.recurring, description: g.description };
  const editableSteps = (guide) => guide.steps.map((s) => ({ id: s.id, kind: s.kind, depth: s.depth, text: s.text, links: s.links.map((link) => ({ ...link })), media_id: s.media_id, media_label: s.media_label || '' }));
  let steps = editableSteps(g);
  let savedGuide = g;
  const status = h('span', { class: 'tiny muted', 'aria-live': 'polite' });
  const list = h('div', { class: 'stack tight cg-edit-list' });
  let revision = g.revision;
  let saving = false;
  const snapshot = () => JSON.stringify({ ...meta, steps });
  let savedSnapshot = snapshot();
  const dirty = () => snapshot() !== savedSnapshot;
  const draftId = crypto.randomUUID().replaceAll('-', '');
  const draftRoute = `/api/cguides/${g.id}/drafts`;
  const ownDraft = draftRoute + '/' + draftId;
  let queued = undefined;
  let writer = null;
  let lastQueued = savedSnapshot;
  const recoveryStatus = h('span', { class: 'tiny muted', 'aria-live': 'polite' });
  const retryRecovery = h('button', { class: 'btn small ghost', hidden: true, onclick: () => flushRecovery() }, t('notes.retry_save'));
  const flushRecovery = () => {
    if (!writer && queued !== undefined) {
      writer = (async () => {
        while (queued !== undefined) {
          const content = queued;
          queued = undefined;
          try {
            if (content === null) await api('DELETE', ownDraft);
            else await api('PUT', ownDraft, content);
            retryRecovery.hidden = true;
            recoveryStatus.textContent = queued !== undefined ? t('common.saving') : content !== null ? t('personal.guide_recovery_saved') : '';
          } catch (e) {
            if (queued === undefined) queued = content;
            retryRecovery.hidden = false;
            recoveryStatus.textContent = t('personal.guide_recovery_failed') + ' · ' + uiLabel(e.message);
            return false;
          }
        }
        return true;
      })().finally(() => { writer = null; });
    }
    return writer || Promise.resolve(true);
  };
  const updateDirty = () => {
    if (saving) return;
    status.textContent = dirty() ? t('personal.guide_unsaved') : t('common.saved');
    const current = snapshot();
    if (current === lastQueued) return;
    lastQueued = current;
    queued = dirty() ? { ...JSON.parse(current), revision } : null;
    recoveryStatus.textContent = t('common.saving');
    flushRecovery();
  };
  const discardRecovery = async () => {
    pane.inert = true;
    try {
      if (writer) await writer;
      queued = null;
      return await flushRecovery();
    } finally { pane.inert = false; }
  };
  const draftSteps = () => steps.filter((s) => s.text.trim() || s.kind === 'heading' || (s.kind === 'text' && (s.media_id || s.links.length)));
  const previewDraft = (workspace = false) => {
    const marks = new Map(savedGuide.steps.map((s) => [s.id, s.done_at]));
    const rows = draftSteps().map((s) => ({ ...s, done_at: s.kind === 'check' ? marks.get(s.id) : null,
      media_url: s.media_id ? '/media/' + encodeURIComponent(s.media_id) : null }));
    const checks = rows.filter((s) => s.kind === 'check');
    const done = checks.filter((s) => s.done_at).length;
    if (workspace) {
      const title = meta.title.trim() || t('notes.untitled');
      const guide = { ...meta, title, steps: rows, done, checks: checks.length };
      return workspaceDraftPreview({ tool: 'customguide', title: t('personal.workspace_preview'),
        hint: t('personal.guide_preview_hint'), render: (area, mode) => {
          const picker = h('select', { class: 'input', disabled: true, 'aria-label': t('personal.guide_picker') },
            h('option', null, title));
          renderGuideWidget(area, guide, mode, { picker,
            row: (step, compact) => stepRow(guide, step, { compact, readOnly: true }) });
        } });
    }
    return modal({ title: t('personal.guide_preview'), wide: true,
      body: h('div', { class: 'stack tight cg-draft-preview' },
        notice('info', t('personal.guide_preview_hint')),
        h('div', { class: 'card stack tight' },
          h('h3', null, meta.title || t('notes.untitled')),
          meta.description ? h('p', { class: 'small', style: { whiteSpace: 'pre-line', margin: 0 } }, meta.description) : null,
          h('div', { class: 'row' }, progressBar(done, checks.length), h('span', { class: 'small nowrap' }, String(done) + ' / ' + String(checks.length))),
          rows.length ? rows.map((s) => stepRow(savedGuide, s, { readOnly: true })) : h('div', { class: 'empty' }, t('personal.guide_no_steps')))),
      actions: [{ label: t('ui.close'), kind: 'primary', value: true }] });
  };
  const save = async () => {
    if (saving) return;
    const data = { ...meta, steps: draftSteps() };
    const submittedMeta = { ...meta };
    const submitted = snapshot();
    saving = true;
    saveButton.disabled = true;
    pane.inert = true;
    status.textContent = t('common.saving');
    try {
      // A successful explicit save atomically clears only this editor's draft.
      await flushRecovery();
      const ng = await api('PATCH', '/api/cguides/' + g.id, { ...data, revision, draft_id: draftId });
      queued = undefined;
      retryRecovery.hidden = true;
      recoveryStatus.textContent = '';
      revision = ng.revision;
      const savedSteps = editableSteps(ng);
      const unchanged = submitted === snapshot();
      if (unchanged) {
        steps = savedSteps;
        savedSnapshot = snapshot();
        drawList();
      } else {
        data.steps.forEach((s, i) => { if (!s.id && savedSteps[i]) s.id = savedSteps[i].id; });
        savedSnapshot = JSON.stringify({ ...submittedMeta, steps: savedSteps });
      }
      savedGuide = ng;
      lastQueued = snapshot();
      onSaved(ng);
      status.textContent = unchanged ? t('common.saved') : t('personal.guide_unsaved');
    } catch (e) {
      status.textContent = e.status === 409 ? t('personal.guide_concurrent_edit') : uiLabel(e.message);
    } finally { saving = false; saveButton.disabled = false; pane.inert = false; }
  };
  const saveButton = h('button', { class: 'btn primary', onclick: save }, t('common.save'));
  const move = (i, d) => { const j = i + d; if (j < 0 || j >= steps.length) return; [steps[i], steps[j]] = [steps[j], steps[i]]; drawList(); };
  const attachPicture = async (step) => {
    const file = await pickFile('image/png,image/jpeg,image/gif,image/webp');
    if (!file) return;
    const label = h('input', { class: 'input', maxlength: 200, value: step.media_label || '' });
    const accepted = await modal({ title: t('personal.guide_picture_attach'),
      body: h('div', { class: 'stack tight' }, h('div', { class: 'small' }, file.name),
        h('label', { class: 'field' }, t('personal.guide_picture_description'), label)),
      actions: [{ label: t('common.cancel'), kind: 'ghost', value: false }, { label: t('common.save'), kind: 'primary', value: true }] });
    if (!accepted) return;
    try {
      const media = await post('/api/media', { filename: file.name, label: label.value, data_b64: await fileToBase64(file) });
      step.media_id = media.id;
      step.media_label = label.value.trim();
      drawList();
    } catch (error) { toast(error.message, { kind: 'warn' }); }
  };
  const drawList = () => { mount(list, steps.map((s, i) => h('div', { class: 'cg-edit-row', style: { marginLeft: (s.depth * 18) + 'px' } },
    h('select', { class: 'input', style: { width: 'auto' }, 'aria-label': t('personal.guide_step_kind'), onchange: (e) => { s.kind = e.target.value; updateDirty(); } },
      [['check', '☐'], ['heading', 'H'], ['text', '¶']].map(([a, b]) => h('option', { value: a, selected: s.kind === a ? 'selected' : null }, b))),
    h('input', { class: 'input grow', value: s.text, maxlength: 4000, 'aria-label': t('personal.guide_step_index', { count: number(i + 1) }), oninput: (e) => { s.text = e.target.value; updateDirty(); },
      onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); steps.splice(i + 1, 0, { kind: s.kind === 'heading' ? 'check' : s.kind, depth: s.depth, text: '', links: [] }); drawList(); list.querySelectorAll('input.grow')[i + 1].focus(); }
        if (e.key === 'Tab') { e.preventDefault(); s.depth = Math.max(0, Math.min(3, s.depth + (e.shiftKey ? -1 : 1))); drawList(); list.querySelectorAll('input.grow')[i].focus(); } } }),
    s.links.map((l, li) => linkChip(l, () => { s.links.splice(li, 1); drawList(); })),
    h('button', { class: 'icon-btn sm', title: t('personal.guide_link_pokemon'), 'aria-label': t('personal.guide_add_link'), onclick: async () => { const l = await pickLink(); if (l) { s.links.push(l); drawList(); } } }, icon('plus')),
    h('button', { class: 'icon-btn sm' + (s.media_id ? ' on' : ''), title: s.media_id ? t('personal.guide_picture_replace') : t('personal.guide_picture_attach'),
      'aria-label': t('personal.guide_picture'), onclick: () => attachPicture(s) }, icon('eye')),
    s.media_id ? h('button', { class: 'icon-btn sm', title: t('personal.guide_picture_remove'),
      'aria-label': t('personal.guide_picture_remove'), onclick: () => { s.media_id = null; s.media_label = ''; drawList(); } }, icon('trash')) : null,
    h('button', { class: 'icon-btn sm', title: t('ui.move_up'), 'aria-label': t('ui.move_up'), onclick: () => move(i, -1) }, '↑'),
    h('button', { class: 'icon-btn sm', title: t('ui.move_down'), 'aria-label': t('ui.move_down'), onclick: () => move(i, 1) }, '↓'),
    h('button', { class: 'icon-btn sm', title: t('common.remove'), 'aria-label': t('common.remove'), onclick: () => { steps.splice(i, 1); drawList(); } }, '✕')))); updateDirty(); };
  drawList();
  const recovery = h('div', { class: 'stack tight', hidden: true });
  const drawRecovery = async () => {
    const { drafts } = await get(draftRoute);
    const others = drafts.filter(d => d.id !== draftId);
    recovery.hidden = !others.length;
    if (!others.length) { mount(recovery); return; }
    mount(recovery, h('strong', { class: 'small' }, t('notes.recovery')), others.map(d => {
      const path = draftRoute + '/' + d.id + '?expected=' + encodeURIComponent(d.token);
      return h('div', { class: 'row wrap' },
        h('span', { class: 'grow small' }, d.content.title || t('notes.untitled'), ' · ', fmtDate(d.updated_at, true),
          ' · ', number(d.content.steps.length)),
        h('button', { class: 'btn small', onclick: async e => {
          const button = e.currentTarget;
          button.disabled = true;
          pane.inert = true;
          try {
            if (!await flushRecovery()) return;
            const copy = await post(path);
            go('#/guides/mine/' + copy.id + '?edit=1');
          } catch (err) {
            toast(err.status === 409 ? t('personal.guide_recovery_changed') : uiLabel(err.message), { kind: 'warn' });
            if (err.status === 409) await drawRecovery().catch(e => console.warn(e));
          }
          finally { button.disabled = false; pane.inert = false; }
        } }, t('notes.keep_copy')),
        h('button', { class: 'btn small ghost', onclick: async () => {
          if (!await confirmDialog(t('notes.discard_draft'), t('personal.guide_recovery_discard'))) return;
          try { await api('DELETE', path); await drawRecovery(); }
          catch (err) {
            toast(err.status === 409 ? t('personal.guide_recovery_changed') : uiLabel(err.message), { kind: 'warn' });
            if (err.status === 409) await drawRecovery().catch(e => console.warn(e));
          }
        } }, t('common.remove')));
    }));
  };
  drawRecovery().catch(e => { recoveryStatus.textContent = uiLabel(e.message); });
  const pane = h('div', { class: 'card stack tight cg-editor' },
    recovery,
    h('div', { class: 'row wrap cg-recovery-status' }, recoveryStatus, retryRecovery),
    h('div', { class: 'grid-2' }, h('div', null, h('label', { class: 'label' }, t('ui.title')), h('input', { class: 'input', value: meta.title, 'aria-label': t('ui.title'), maxlength: 120, oninput: (e) => { meta.title = e.target.value; updateDirty(); } })),
      h('div', null, h('label', { class: 'label' }, t('personal.guide_type')), h('select', { class: 'input', 'aria-label': t('personal.guide_type'), onchange: (e) => { meta.scope = e.target.value; updateDirty(); } }, SCOPES.map(([a, b]) => h('option', { value: a, selected: meta.scope === a ? 'selected' : null }, uiLabel(b)))))),
    h('div', { class: 'grid-3' }, h('div', null, h('label', { class: 'label' }, t('ui.region')), h('select', { class: 'input', 'aria-label': t('ui.region'), onchange: (e) => { meta.region = e.target.value; updateDirty(); } }, REGIONS.map((r) => h('option', { value: r, selected: meta.region === r ? 'selected' : null }, r ? gameTerm('region', cap(r)) : '—')))),
      h('div', null, h('label', { class: 'label' }, t('ui.location')), h('input', { class: 'input', value: meta.location, 'aria-label': t('ui.location'), maxlength: 80, oninput: (e) => { meta.location = e.target.value; updateDirty(); } })),
      h('label', { class: 'row', style: { alignSelf: 'end' } }, h('input', { type: 'checkbox', class: 'check', checked: meta.recurring, onchange: (e) => { meta.recurring = e.target.checked; updateDirty(); } }), t('personal.guide_repeatable'))),
    h('input', { class: 'input', 'aria-label': t('notes.folder'), placeholder: t('notes.folder_hint'), value: meta.folder,
      maxlength: 200, oninput: (e) => { meta.folder = e.target.value; updateDirty(); } }),
    h('label', { class: 'label' }, t('ui.description')), h('textarea', { class: 'input', 'aria-label': t('ui.description'), rows: 2, maxlength: 4000, oninput: (e) => { meta.description = e.target.value; updateDirty(); } }, meta.description),
    h('div', { class: 'tiny muted' }, t('personal.guide_editor_help')),
    list,
    h('div', { class: 'row wrap' }, h('button', { class: 'btn small', onclick: () => { steps.push({ kind: 'check', depth: 0, text: '', links: [] }); drawList(); list.querySelector('.cg-edit-row:last-child input.grow').focus(); } }, icon('plus'), t('personal.guide_step')),
      h('button', { class: 'btn small ghost', onclick: () => { steps.push({ kind: 'heading', depth: 0, text: '', links: [] }); drawList(); } }, icon('plus'), t('personal.guide_heading')),
      h('span', { class: 'grow' }), status,
      h('button', { class: 'btn ghost small', onclick: () => previewDraft() }, t('personal.guide_preview')),
      h('button', { class: 'btn ghost small', onclick: () => previewDraft(true) }, t('personal.workspace_preview')),
      saveButton));
  pane.discardRecovery = discardRecovery;
  pane.hasUnsavedChanges = dirty;
  pane.isSaving = () => saving;
  return pane;
}

// --------------------------------------------------------------- popout
function renderGuideWidget(el, guide, mode, { picker, row, nextCycle, extras }) {
  const progress = h('span', { class: 'small nowrap' }, `${guide.done}/${guide.checks}`);
  const bar = progressBar(guide.done, guide.checks);
  const next = guide.steps.find((step) => step.kind === 'check' && !step.done_at);
  if (mode === 'compact') {
    mount(el, h('div', { class: 'row' }, h('strong', { class: 'grow ellipsis' }, guide.title), progress), bar,
      next ? row(next, true) : h('div', { class: 'small' }, t('personal.guide_all_done'), nextCycle), extras);
    return;
  }
  mount(el, h('div', { class: 'row' }, picker, progress), bar,
    h('div', { class: 'stack tight', style: { marginTop: '6px' } }, guide.steps.map((step) => row(step, mode !== 'expanded'))),
    nextCycle, extras);
  if (next?.id) el.querySelector(`[data-step="${next.id}"]`)?.scrollIntoView({ block: 'nearest' });
}

export async function renderCustomGuidePopout(el, mode) {
  const list = await get('/api/cguides');
  let id = setting('customguide.active');
  if (!list.guides.some((g) => g.id === id)) id = list.guides[0] && list.guides[0].id;
  if (!id) { mount(el, h('div', { class: 'empty' }, t('personal.guide_empty_popout'), h('button', { class: 'btn small', onclick: () => openRoute('#/guides/mine') }, t('cguide.new')))); return; }
  let g = await get('/api/cguides/' + id);
  const { loadPopoutExtras } = await import('../popouts.js');
  const popoutExtras = await loadPopoutExtras();
  const draw = () => {
    const { gx, box: extrasBox } = popoutExtras({ key: 'cg:' + g.id, title: g.title, steps: Object.fromEntries(g.steps.map((s) => [s.id, s.text.slice(0, 40)])),
      cycle: async (create) => { if (create && !g.cycle) g.cycle = await post(`/api/cguides/${g.id}/cycle`); return g.cycle ? g.cycle.id : null; } }, { open: mode === 'expanded' });
    const row = (s, compact) => (s.kind === 'check' ? h('div', null, stepRow(g, s, { onToggle: toggle, compact }), h('div', { style: { marginLeft: (s.depth * 18 + 28) + 'px' } }, gx.stepTimers(s.id)))
      : stepRow(g, s, { onToggle: toggle, compact }));
    const picker = h('select', { class: 'input', 'aria-label': t('personal.guide_picker'), onchange: async (e) => { await saveSettings({ 'customguide.active': e.target.value }); renderCustomGuidePopout(el, mode); } },
      list.guides.map((x) => h('option', { value: x.id, selected: x.id === g.id ? 'selected' : null }, x.title)));
    const toggle = async (s, done) => { g = await post(`/api/cguides/${g.id}/mark`, { step_id: s.id, done }); draw(); };
    const complete = async () => { g = await post(`/api/cguides/${g.id}/complete`, {}); draw(); };
    const nextCycle = g.recurring && g.done === g.checks && (mode === 'compact' || g.checks)
      ? (mode === 'compact'
        ? h('button', { class: 'btn small', style: { marginLeft: '6px' }, onclick: complete }, t('personal.guide_new_cycle'))
        : h('button', { class: 'btn primary small', onclick: complete }, t('personal.guide_next_cycle')))
      : null;
    renderGuideWidget(el, g, mode, { picker, row, nextCycle, extras: extrasBox });
  };
  draw();
  on('cguides', async (d, ev) => { if (ev.origin !== WINDOW_ID && d.id === g.id && el.isConnected) { g = await get('/api/cguides/' + g.id); draw(); } });
}
