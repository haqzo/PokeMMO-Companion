// Global Notes (docs/design/18 §2): create / edit (autosave) / pin / tag / link / archive /
// trash → restore → delete forever, search, Markdown export, floating note windows.
// Per-species Pokédex notes stay a separate feature and are listed read-only here.
import { h, mount, icon, get, api, post, setting, saveSettings, on, notice, debounce, toast, relTime, confirmDialog, modal, WINDOW_ID, POPOUT } from '../core.js';
import { go, popoutButton, pinButton, openPopout } from '../shell.js';
import { t, t as translateUI, lang } from '../i18n.js';
import { speciesLabel, formLabel } from '../game-locale.js';
import { workspaceDraftPreview } from '../library-workspace-preview.js';
import { linkChip, pickLink, downloadText, openRoute, pickFiles, pickFile, fileToBase64 } from '../links.js';
import { noteMediaParts, noteImageMarkdown, insertNoteImage, insertNoteBlock, noteSpriteMarkdown, hasNoteMedia } from '../note-media.js';
import { noteMediaFigure } from '../note-media-view.js';

const COLOURS = ['red', 'orange', 'yellow', 'green', 'blue', 'purple', 'grey'];
let unsub = [];
let st = { q: '', tag: '', folder: '', state: 'active', sel: null };
export function dispose() { unsub.forEach((u) => u()); unsub = []; }

/** Small renderer for note text: **bold**, *italic*, `code`, lists, links. Text is escaped first. */
export function renderNoteText(text) {
  const parts = noteMediaParts(text || '');
  if (parts.some(part => part.kind !== 'text')) {
    return h('div', { class: 'note-render note-media-reader' }, parts.map(part =>
      part.kind !== 'text' ? noteMediaFigure(part) : part.text.trim() ? renderNoteText(part.text) : null));
  }
  const esc = (x) => x.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const inline = (x) => esc(x).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\*(.+?)\*/g, '<em>$1</em>').replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/\bhttps:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);
  const div = document.createElement('div');
  div.className = 'note-render';
  const out = [];
  let list = null;
  for (const line of (text || '').split('\n')) {
    const m = line.match(/^\s*(?:[-*]|\d+\.)\s+(\[( |x)\]\s+)?(.*)$/);
    if (m) { if (!list) { list = []; out.push(list); } list.push((m[1] ? (m[2] === 'x' ? '☑ ' : '☐ ') : '') + inline(m[3])); continue; }
    list = null;
    const hd = line.match(/^(#{1,3})\s+(.*)$/);
    out.push(hd ? `<h${hd[1].length + 2}>${inline(hd[2])}</h${hd[1].length + 2}>` : line.trim() ? `<p>${inline(line)}</p>` : '');
  }
  div.innerHTML = out.map((x) => (Array.isArray(x) ? `<ul>${x.map((i) => `<li>${i}</li>`).join('')}</ul>` : x)).join('');
  return div;
}

async function newNote(extra = {}) {
  const n = await post('/api/notes', { title: '', body: '', ...extra });
  return n;
}

async function tableImportOptions() {
  const delimiter = h('select', { class: 'input' }, [
    ['', 'notes.table_by_extension'], [',', 'notes.table_comma'], ['\t', 'notes.table_tab'], [';', 'notes.table_semicolon'],
  ].map(([value, name]) => h('option', { value }, t(name))));
  const header = h('input', { type: 'checkbox', checked: true });
  const body = h('div', { class: 'stack' },
    h('label', { class: 'field' }, t('notes.table_delimiter'), delimiter),
    h('label', { class: 'row tight' }, header, t('notes.table_header')),
    h('p', { class: 'small muted' }, t('notes.table_import_hint')));
  const accepted = await modal({ title: t('notes.table_import_options'), body,
    actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
      { label: t('ui.next'), kind: 'primary', value: true }] });
  return accepted ? { delimiter: delimiter.value, header: header.checked } : null;
}

function tableSample(table) {
  return h('div', { class: 'note-import-excerpt' }, h('table', { class: 'table compact' },
    h('thead', null, h('tr', null, table.headers.map((value) => h('th', { scope: 'col' }, value)))),
    h('tbody', null, table.sample.map((row) => h('tr', null, row.map((value) => h('td', null, value)))))));
}

async function importNotesArchive(file) {
  const zip = /\.zip$/i.test(file.name);
  if (file.size > (zip ? 12_000_000 : 5_000_000)) throw new Error(t(zip ? 'notes.zip_limit' : 'notes.archive_limit'));
  let archive;
  if (zip) archive = { data_b64: await fileToBase64(file) };
  else {
    try {
      archive = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()));
    } catch (_) {
      throw new Error(t('notes.archive_invalid'));
    }
  }
  const route = zip ? 'zip' : 'archive';
  const { notes, media_files, guides = [], library, skip_plan = {} } = await post('/api/notes/' + route + '-preview', archive);
  const count = Object.keys(skip_plan).length;
  const skip = h('input', { type:'checkbox' });
  const reason = key => skip_plan[key] ? h('span', { class:'small muted' }, ' · ' + t('notes.match_' + skip_plan[key])) : null;
  const review = h('div', { class: 'stack tight' },
    h('p', { class: 'small' }, t('notes.archive_copy_hint')),
    count ? notice('info',t('notes.keep_both')) : null,
    count && count < notes.length + guides.length ? h('label', { class:'row' }, skip, t('notes.skip_matches',{count})) : null,
    zip ? h('p', { class: 'small' }, t('notes.zip_pictures', { count: media_files })) : null,
    library ? notice('info', t('notes.library_copy')) : null,
    guides.map(g => h('div', { class: 'stack tight' }, h('strong', null, [g.folder, g.title].filter(Boolean).join(' / ')),reason('custom_guide:'+g.id),
      h('span', { class: 'small' }, t('notes.guide_counts', g)),
      g.linked_team || g.omitted_links ? notice('warn', t('notes.guide_omissions')) : null,
      g.omitted_links ? h('details', null,
        h('summary', null, t('notes.archive_omitted')),
        (g.omitted_link_details || []).map(link => h('p', { class: 'small muted' },
          link.step_text + ' · ' + (link.label || link.kind + ': ' + link.ref)))) : null,
      g.detached_timer_count ? notice('warn', t('notes.detached_timers', { count: g.detached_timer_count })) : null)),
    notes.map((doc) => h('details', null,
      h('summary', null, h('span',null,[doc.folder, doc.title || t('notes.untitled')].filter(Boolean).join(' / ')),reason('note:'+doc.source_id)),
      h('pre', { class: 'note-import-excerpt' }, doc.body),
      doc.tags.length ? h('p', { class: 'small muted' }, doc.tags.map((tag) => '#' + tag).join(' ')) : null,
      doc.links.length ? h('p', { class: 'small' }, t('common.links') + ': ' + doc.links.map((link) => link.label || link.ref).join(', ')) : null,
      doc.omitted_links.length ? notice('warn', t('notes.archive_omitted') + ': ' + doc.omitted_links.map((link) => link.label || link.ref).join(', ')) : null)));
  if (!await modal({ title: t('notes.import_preview'), body: review,
    actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
      { label: t('common.import'), kind: 'primary', value: true }] })) return;
  if (skip.checked) archive.skip_plan = skip_plan;
  const imported = await post('/api/notes/' + route + '-import', archive);
  Object.assign(st, { state: 'active', folder: '', q: '', tag: '' });
  go(imported.notes.length ? '#/tools/notes/' + imported.notes[0].id : '#/guides/mine/' + imported.guide_ids[0]);
}

async function importNotes(directory = false) {
  const textTypes = '.txt,.md,.markdown,.html,.htm,.csv,.tsv';
  const files = await pickFiles(directory ? textTypes : textTypes + ',.json,.zip', true, directory);
  if (!files.length) return;
  try {
    if (!directory && files.some((file) => /\.(?:json|zip)$/i.test(file.name))) {
      if (files.length !== 1) throw new Error(t('notes.archive_single'));
      await importNotesArchive(files[0]);
      return;
    }
    const acceptedFile = /\.(?:txt|md|markdown|html?|csv|tsv)$/i;
    const tableFile = /\.(?:csv|tsv)$/i;
    if (files.length > 10 || files.some((file) => file.size > 800_000 || !acceptedFile.test(file.name))) {
      throw new Error(t('notes.import_limit'));
    }
    const options = files.some((file) => tableFile.test(file.name)) ? await tableImportOptions() : null;
    if (!options && files.some((file) => tableFile.test(file.name))) return;
    const decoder = new TextDecoder('utf-8', { fatal: true });
    const documents = [];
    for (const file of files) {
      let body;
      try { body = decoder.decode(await file.arrayBuffer()); }
      catch (_) { throw new Error(t('notes.import_encoding', { name: file.name })); }
      if ([...body].length > 200_000 || body.includes('\0')) throw new Error(t('notes.import_limit'));
      const title = [...file.name.replace(acceptedFile, '')].slice(0, 200).join('');
      const folder = directory ? (file.webkitRelativePath || '').split('/').slice(0, -1).join('/') : st.folder;
      if (directory && !folder) throw new Error(t('notes.folder_unavailable'));
      if ([...folder].length > 200) throw new Error(t('notes.folder_too_long'));
      if (/\.html?$/i.test(file.name)) {
        const html = await post('/api/notes/html-preview', { text: body });
        documents.push({ title, folder, body: html.body, html });
      } else if (tableFile.test(file.name)) {
        const delimiter = options.delimiter || (/\.tsv$/i.test(file.name) ? '\t' : ',');
        const table = await post('/api/notes/table-preview', { text: body, delimiter, header: options.header });
        documents.push({ title, folder, body: table.body, table });
      } else documents.push({ title, folder, body });
    }
    if (documents.some(doc => noteMediaParts(doc.body).some(part => part.kind === 'image'))) {
      throw new Error(t('notes.plain_image_import'));
    }
    const htmlDocs = documents.filter(doc => doc.html);
    const list = h('div', { class: 'stack tight' }, t('notes.import_new_copies'),
      htmlDocs.length ? notice('info', t('notes.html_text', { count: htmlDocs.reduce((sum, doc) => sum + doc.html.images, 0) })) : null,
      documents.map((doc) =>
        h('details', null, h('summary', null, [doc.folder, doc.title || t('notes.untitled')].filter(Boolean).join(' / ')),
          doc.table ? tableSample(doc.table) : h('pre', { class: 'note-import-excerpt' }, doc.body.slice(0, 1200)))));
    const confirmed = await modal({ title: t('notes.import_preview'), body: list,
      actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
        { label: t('common.import'), kind: 'primary', value: true }] });
    if (!confirmed) return;
    const { notes } = await post('/api/notes/import', { documents: documents.map(({ title, body, folder }) => ({ title, body, folder })) });
    Object.assign(st, { state: 'active', folder: '', q: '', tag: '' });
    go('#/tools/notes/' + notes[0].id);
  } catch (e) { toast(e.message, { kind: 'warn' }); }
}

async function exportNotes() {
  const format = await modal({ title: t('common.export'), body: h('div', { class: 'stack tight' }, h('p', null, t('notes.export_formats')), notice('info', t('notes.media_export_hint')), h('p', { class: 'small' }, t('notes.library_copy'))),
    actions: [{ label: t('common.cancel'), kind: 'ghost', value: null },
      { label: t('notes.library_zip'), kind: 'ghost', value: 'library' }, { label: 'JSON', kind: 'ghost', value: 'json' }, { label: 'ZIP', kind: 'ghost', value: 'zip' }, { label: 'Markdown', kind: 'primary', value: 'md' }] });
  if (!format) return;
  try {
    if (format === 'zip' || format === 'library') {
      const { data_b64 } = await get('/api/notes/' + format + '-export');
      const bytes = Uint8Array.from(atob(data_b64), char => char.charCodeAt(0));
      const name = (format === 'library' ? 'pokemmo-library-' : 'pokemmo-notes-') + new Date().toISOString().slice(0, 10) + '.zip';
      downloadText(name, bytes, 'application/zip');
      return;
    }
    const data = await get('/api/notes/export');
    const filename = `pokemmo-notes-${new Date().toISOString().slice(0, 10)}.${format}`;
    if (format === 'json') downloadText(filename, JSON.stringify(data.json, null, 2), 'application/json');
    else downloadText(filename, data.markdown);
  } catch (e) { toast(e.message, { kind: 'warn' }); }
}

/** Editor for one note; used by the page, the popout and quick capture. */
export function noteEditor(n, { onChange, compact, popout } = {}) {
  const status = h('span', { class: 'tiny muted', 'aria-live': 'polite' }, `${t('common.saved')} · ${relTime(n.updated_at)}`);
  const trash = n.state === 'trash';
  const draftId = crypto.randomUUID().replaceAll('-', '');
  const draftRoute = `/api/notes/${n.id}/drafts`;
  const content = () => ({ title: title.value, body: body.value, colour: n.colour, pinned: n.pinned,
    folder: folder.value, tags: tags.value, links: n.links });
  const openCopy = (copy) => {
    if (popout) location.hash = '#/note/' + copy.id;
    else onChange?.(copy, 'duplicate');
  };
  let pending = {};
  let saving = null;
  let conflict = false;
  const retry = h('button', { class: 'btn small', hidden: true, onclick: flush }, t('notes.retry_save'));
  const keepCopy = h('button', { class: 'btn small', hidden: true, onclick: async () => {
    keepCopy.disabled = true;
    try {
      await api('PUT', draftRoute + '/' + draftId, content());
      openCopy(await post(draftRoute + '/' + draftId));
    } catch (e) { status.textContent = e.message; }
    finally { keepCopy.disabled = false; }
  } }, t('notes.keep_copy'));
  async function savePending() {
    while (Object.keys(pending).length) {
      const patch = pending;
      pending = {};
      try {
        const saved = await api('PATCH', `/api/notes/${n.id}`, { ...patch, revision: n.revision, draft: { id: draftId, content: content() } });
        Object.assign(n, saved);
        if ('pinned' in pending) n.pinned = pending.pinned;
        if ('colour' in pending) n.colour = pending.colour;
        onChange?.(n, 'edit');
      } catch (e) {
        pending = { ...patch, ...pending };
        conflict = e.status === 409;
        retry.hidden = conflict;
        keepCopy.hidden = !conflict;
        status.textContent = conflict ? t('notes.concurrent_edit') : e.message;
        return false;
      }
    }
    retry.hidden = true;
    status.textContent = t('common.saved');
    return true;
  }
  function flush() {
    if (conflict) return Promise.resolve(false);
    if (!saving && Object.keys(pending).length) saving = savePending().finally(() => { saving = null; });
    return saving || Promise.resolve(true);
  }
  const save = debounce(flush, 450);
  const queue = (patch) => {
    Object.assign(pending, patch);
    if (!conflict) {
      status.textContent = t('common.saving');
      save();
    }
  };
  const title = h('input', { class: 'input note-title', value: n.title, placeholder: t('notes.title_ph'), maxlength: 200, 'aria-label': t('notes.title_ph'),
    disabled: trash ? 'disabled' : null, oninput: (e) => queue({ title: e.target.value }) });
  const folder = h('input', { class: 'input grow', value: n.folder || '', maxlength: 200,
    'aria-label': t('notes.folder'), placeholder: t('notes.folder_hint'), disabled: trash ? 'disabled' : null,
    oninput: () => queue({ folder: folder.value }), onblur: flush });
  const body = h('textarea', { class: 'input note-body', placeholder: t('notes.body_ph'), 'aria-label': translateUI('ui.b272_note_text'), disabled: trash ? 'disabled' : null,
    oninput: (e) => queue({ body: e.target.value }), onblur: flush,
    onkeydown: (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); flush(); } } }, n.body);
  const preview = h('div', { class: 'note-preview', hidden: true });
  let previewing = false;
  let reader = null;
  let readerObserver = null;
  let readerGeneration = 0;
  let formatted = null;
  let openingFormat = false;
  let detachObserver = null;
  const formatToolbar = h('div', { class: 'row wrap tight', role: 'toolbar', 'aria-label': t('notes.formatting'), hidden: true });
  const formatHost = h('div', { class: 'note-format-host input', hidden: true,
    onkeydown: (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); flush(); } } });
  const closeReader = () => {
    readerGeneration++;
    readerObserver?.disconnect();
    readerObserver = null;
    reader?.close();
    reader = null;
  };
  const showReader = async () => {
    const generation = readerGeneration;
    const markdown = body.value;
    // Keep an immediately usable fallback if loading or parsing fails.
    const fallback = renderNoteText(markdown);
    mount(preview, fallback);
    let host = null;
    try {
      const { readOnlyNote } = await import('../library-document.js');
      if (generation !== readerGeneration || !previewing || formatted || !preview.isConnected) return;
      host = h('div', { class: 'note-format-host note-reader-host', hidden: true });
      preview.append(host);
      reader = readOnlyNote({ element: host, markdown, label: translateUI('noteui.preview') });
      fallback.remove();
      host.hidden = false;
      if (reader.normalized) preview.prepend(notice('info', t('notes.preview_normalized')));
      readerObserver = new MutationObserver(() => { if (!host.isConnected) closeReader(); });
      readerObserver.observe(document.body, { childList: true, subtree: true });
    } catch (error) {
      if (generation !== readerGeneration) return;
      closeReader();
      host?.remove();
      if (preview.isConnected && previewing && !formatted) {
        mount(preview, notice('info', t('notes.preview_fallback')), fallback);
      }
    }
  };
  const updatePresentation = () => {
    closeReader();
    preview.hidden = !previewing || !!formatted;
    body.hidden = previewing || !!formatted;
    formatHost.hidden = !formatted;
    formatToolbar.hidden = !formatted || previewing;
    formatBtn.hidden = previewing;
    attachBtn.hidden = previewing;
    spriteBtn.hidden = previewing;
    if (previewing && !formatted) void showReader();
    formatted?.preview(previewing);
    prevBtn.textContent = previewing ? t('common.edit') : translateUI('noteui.preview');
  };
  const prevBtn = h('button', { class: 'btn ghost small', onclick: () => {
    previewing = !previewing;
    updatePresentation();
  } }, translateUI('noteui.preview'));
  const widgetPreview = h('button', { class: 'btn ghost small',
    onmousedown: (e) => e.preventDefault(), onclick: () => previewNoteWidget({ ...n, ...content() }) }, t('notes.workspace_preview'));
  const closeFormatting = () => {
    formatted?.close();
    formatted = null;
    detachObserver?.disconnect();
    detachObserver = null;
  };
  const formatBtn = h('button', { class: 'btn ghost small', onclick: async () => {
    if (formatted) {
      closeFormatting();
      updatePresentation();
      formatBtn.textContent = t('notes.formatted_editor');
      body.focus({ preventScroll: true });
      return;
    }
    if (openingFormat) return;
    openingFormat = true;
    formatBtn.disabled = true;
    try {
      const { formattedNote } = await import('../library-document.js');
      if (!formatBtn.isConnected) return;
      formatted = formattedNote({ element: formatHost, toolbar: formatToolbar, markdown: body.value,
        label: t('notes.formatted_editor'),
        onChange: (value) => {
          if (body.value !== value) {
            body.value = value;
            queue({ body: value });
          }
        },
      });
      if (!formatted) {
        toast(t('notes.formatted_unsupported'), { kind: 'warn' });
        return;
      }
      detachObserver = new MutationObserver(() => { if (!formatHost.isConnected) closeFormatting(); });
      detachObserver.observe(document.body, { childList: true, subtree: true });
      updatePresentation();
      formatBtn.textContent = t('notes.markdown_editor');
      formatted.focus();
    } catch (e) { toast(e.message, { kind: 'warn' }); }
    finally { openingFormat = false; formatBtn.disabled = false; }
  } }, t('notes.formatted_editor'));
  const attachBtn = h('button', { class: 'btn ghost small', onclick: async () => {
    if (attachBtn.disabled || previewing) return;
    const mode = formatted;
    attachBtn.disabled = true;
    try {
      const position = body.selectionEnd;
      const file = await pickFile('image/png,image/jpeg,image/gif,image/webp');
      if (!file || !attachBtn.isConnected) return;
      if (file.size > 5 * 1024 * 1024 || !['image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(file.type)) {
        throw new Error(t('profile.art_file'));
      }
      const data = await fileToBase64(file);
      // Decode locally before saving; the shared backend also checks file signatures.
      const probe = new Image();
      probe.src = 'data:' + file.type + ';base64,' + data;
      await probe.decode().catch(() => { throw new Error(t('profile.art_file')); });
      if (!probe.naturalWidth || !probe.naturalHeight || probe.naturalWidth > 8192 ||
          probe.naturalHeight > 8192 || probe.naturalWidth * probe.naturalHeight > 32000000) {
        throw new Error(t('profile.art_file'));
      }
      if (!attachBtn.isConnected) return;
      const description = h('input', { class: 'input', maxlength: 200, value: file.name.slice(0, 200) });
      const accepted = await modal({ title: t('notes.attach_picture'),
        body: h('div', { class: 'stack tight' }, h('div', { class: 'small' }, file.name),
          h('label', { class: 'field' }, t('notes.image_description'), description),
          notice('info', t('notes.media_export_hint'))),
        actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
          { label: t('common.save'), kind: 'primary', value: true }] });
      if (!accepted || !attachBtn.isConnected || previewing || formatted !== mode) return;
      const label = description.value.trim();
      if (!label) throw new Error(t('notes.image_description'));
      // Check the insertion against the current draft before creating local media.
      const original = body.value;
      const placeholder = insertNoteImage(original, position, '000000000000', label);
      if (!placeholder || placeholder.value.length > 200000) throw new Error(t('notes.image_insert_failed'));
      const media = await post('/api/media', { filename: file.name, label, data_b64: data });
      if (!attachBtn.isConnected) return;
      if (formatted !== mode || previewing || original !== body.value) throw new Error(t('notes.image_insert_failed'));
      if (formatted) {
        if (!formatted.insertMedia(noteImageMarkdown(media.id, label))) throw new Error(t('notes.image_insert_failed'));
        return;
      }
      const insertion = insertNoteImage(body.value, original === body.value ? position : body.selectionEnd, media.id, label);
      if (!insertion || insertion.value.length > 200000) throw new Error(t('notes.image_insert_failed'));
      body.value = insertion.value;
      body.focus({ preventScroll: true });
      body.setSelectionRange(insertion.caret, insertion.caret);
      queue({ body: body.value });
    } catch (error) { toast(error.message, { kind: 'warn' }); }
    finally { attachBtn.disabled = false; }
  } }, icon('plus'), t('notes.attach_picture'));
  const spriteBtn = h('button', { class: 'btn ghost small', onclick: async () => {
    if (spriteBtn.disabled || previewing) return;
    const mode = formatted;
    spriteBtn.disabled = true;
    try {
      const position = body.selectionEnd;
      const chosen = await pickLink(['species']);
      if (!chosen || !spriteBtn.isConnected) return;
      const species = Number(chosen.ref);
      const dex = await get('/api/dex/species/' + species + '?run=none');
      if (!spriteBtn.isConnected || Number(dex.id) !== species) return;
      const forms = dex.catalog_forms || [];
      const form = h('select', { class: 'input' },
        h('option', { value: '' }, speciesLabel(species, dex.name)),
        forms.filter(entry => !entry.base).map(entry => h('option', { value: entry.form_key }, formLabel(species, entry.form_name))));
      const colour = h('select', { class: 'input' }, h('option', { value: 'normal' }, t('ui.normal')), h('option', { value: 'shiny' }, t('ui.shiny')));
      const motion = h('select', { class: 'input' }, h('option', { value: 'static' }, t('ui.static')), h('option', { value: 'animated' }, t('ui.animated')));
      const accepted = await modal({ title: t('notes.insert_sprite'),
        body: h('div', { class: 'stack tight' },
          h('label', { class: 'field' }, t('ui.form'), form),
          h('label', { class: 'field' }, t('dex.colours'), colour),
          h('label', { class: 'field' }, t('dex.motion'), motion),
          notice('info', t('notes.sprite_hint'))),
        actions: [{ label: t('common.cancel'), kind: 'ghost', value: false },
          { label: t('common.save'), kind: 'primary', value: true }] });
      if (!accepted || !spriteBtn.isConnected || formatted !== mode || previewing) return;
      const description = speciesLabel(species, dex.name) + (form.value ? ' · ' + form.options[form.selectedIndex].text : '');
      const block = noteSpriteMarkdown({ species, form: form.value, shiny: colour.value === 'shiny', animated: motion.value === 'animated', description });
      if (formatted) {
        if (body.value.length + block.length + 4 > 200000 || !formatted.insertMedia(block)) throw new Error(t('notes.image_insert_failed'));
        return;
      }
      const insertion = insertNoteBlock(body.value, position, block);
      if (!insertion || insertion.value.length > 200000) throw new Error(t('notes.image_insert_failed'));
      body.value = insertion.value;
      body.focus({ preventScroll: true });
      body.setSelectionRange(insertion.caret, insertion.caret);
      queue({ body: body.value });
    } catch (error) { toast(error.message, { kind: 'warn' }); }
    finally { spriteBtn.disabled = false; }
  } }, icon('plus'), t('notes.insert_sprite'));
  const focusBtn = h('button', { class: 'btn ghost small', 'aria-pressed': 'false', onclick: () => {
    const layout = focusBtn.closest('.notes-layout');
    if (!layout) return;
    const focused = layout.classList.toggle('note-focused');
    layout.querySelector('.notes-side').inert = focused;
    focusBtn.setAttribute('aria-pressed', String(focused));
    focusBtn.textContent = t(focused ? 'notes.exit_focus' : 'notes.focus');
    if (focused && !previewing) {
      if (formatted) formatted.focus();
      else body.focus({ preventScroll: true });
    }
  } }, t('notes.focus'));
  const tags = h('input', { class: 'input', value: n.tags.join(', '), placeholder: translateUI('noteui.tags'), 'aria-label': t('common.tags'), disabled: trash ? 'disabled' : null,
    onchange: (e) => queue({ tags: e.target.value }) });
  const links = h('div', { class: 'row wrap link-row' });
  const updateLinks = (saved) => {
    n.links = saved.links;
    n.revision = saved.revision;
    n.updated_at = saved.updated_at;
    drawLinks();
    onChange?.(n, 'links');
  };
  const mutateLink = async (method, path, value) => {
    editor.inert = true;
    try {
      if (!await flush()) return;
      updateLinks(await api(method, path + '?expected=' + encodeURIComponent(n.revision), value));
    } catch (e) {
      if (e.status === 409) {
        conflict = true;
        retry.hidden = true;
        keepCopy.hidden = false;
        status.textContent = t('notes.concurrent_edit');
      } else status.textContent = e.message;
    } finally { editor.inert = false; }
  };
  const drawLinks = () => mount(links, n.links.map((l) => linkChip(l, trash ? null : async () => {
    await mutateLink('DELETE', `/api/notes/${n.id}/links/${l.kind}/${encodeURIComponent(l.ref)}`);
  })), trash ? null : h('button', { class: 'btn ghost small', onclick: async () => {
    const l = await pickLink(['species', 'item', 'location', 'custom_guide', 'owned', 'note'], { excludeNote: n.id });
    if (l) await mutateLink('POST', `/api/notes/${n.id}/links`, l);
  } }, icon('plus'), t('notes.link_add')));
  drawLinks();
  const act = async (a) => { if (!await flush()) return; const r = await post(`/api/notes/${n.id}/${a}`); onChange && onChange(r, a); return r; };
  const pin = h('button', { class: 'icon-btn' + (n.pinned ? ' on' : ''), title: n.pinned ? translateUI('ui.unpin') : translateUI('ui.b272_note_pin'), 'aria-pressed': String(n.pinned), disabled: trash ? 'disabled' : null,
    onclick: () => { n.pinned = !n.pinned; pin.classList.toggle('on', n.pinned); queue({ pinned: n.pinned }); } }, icon('pin'));
  const colours = h('div', { class: 'row', role: 'radiogroup', 'aria-label': translateUI('noteui.colour') }, [null, ...COLOURS].map((c) => h('button', {
    class: 'swatch' + (n.colour === c ? ' on' : ''), dataset: { c: c || 'none' }, role: 'radio', 'aria-checked': String(n.colour === c), title: c ? translateUI('noteui.' + c) : translateUI('ui.b272_note_no_color'), disabled: trash ? 'disabled' : null,
    onclick: (e) => { n.colour = c; [...colours.children].forEach((b) => { b.classList.remove('on'); b.setAttribute('aria-checked', 'false'); }); e.currentTarget.classList.add('on'); queue({ colour: c }); } })));
  const actions = trash ? [h('button', { class: 'btn', onclick: () => act('restore') }, icon('undo'), t('common.restore')),
    h('button', { class: 'btn danger', onclick: async () => { if (!(await confirmDialog(t('notes.purge'), translateUI('ui.b272_note_delete_forever'), t('notes.purge'), true))) return;
      try { await api('DELETE', `/api/notes/${n.id}`); onChange && onChange(n, 'purge'); }
      catch (e) {
        status.textContent = e.status === 409 ? t('notes.recovery_before_purge') : e.message;
        if (e.status === 409) await drawRecovery().catch(() => {});
      } } }, icon('trash'), t('notes.purge'))] :
    [n.state === 'archived' ? h('button', { class: 'btn ghost small', onclick: () => act('unarchive') }, icon('archive'), t('common.unarchive')) :
      h('button', { class: 'btn ghost small', onclick: () => act('archive') }, icon('archive'), t('common.archive')),
    h('button', { class: 'btn ghost small', onclick: () => act('duplicate') }, t('common.duplicate')),
    popout ? null : h('button', { class: 'btn ghost small', onclick: async () => {
      try {
        if (!await flush()) return;
        const { copyNoteToGuide } = await import('./cguides.js');
        await copyNoteToGuide({ ...n, title: title.value, body: body.value });
      } catch (e) { toast(e.message, { kind: 'warn' }); }
    } }, t('personal.note_copy_guide')),
    h('button', { class: 'btn ghost small', onclick: async () => { if (!await flush()) return; if (hasNoteMedia(body.value) && !await confirmDialog(t('common.export'), t('notes.media_export_hint'), 'Markdown')) return; const r = await get(`/api/notes/export?ids=${n.id}`); downloadText(`${(n.title || 'note').replace(/[^\w-]+/g, '_')}.md`, r.markdown); } }, icon('download'), 'Markdown'),
    !popout ? h('button', { class: 'btn ghost small', title: translateUI('ui.b272_note_float'), onclick: async () => { if (!await flush()) return; await saveSettings({ 'notes.popout_note': n.id }); openPopout('notes', '#/note/' + n.id); } }, icon('popout'), t('common.popout')) : null,
    h('button', { class: 'btn ghost small', onclick: async () => { const r = await act('trash');
      if (!r) return;
      toast(translateUI('ui.b272_note_trash_moved'), { action: { label: t('common.restore'), fn: async () => { await post(`/api/notes/${n.id}/restore`); onChange && onChange(r, 'restore'); } } }); } }, icon('trash'), t('common.delete'))];
  const recovery = h('div', { class: 'stack tight', hidden: true });
  const drawRecovery = async () => {
    const { drafts } = await get(draftRoute);
    const others = drafts.filter((d) => d.id !== draftId);
    recovery.hidden = !others.length;
    mount(recovery, h('strong', { class: 'small' }, t('notes.recovery')), others.map((d) => {
      const path = draftRoute + '/' + d.id + '?expected=' + encodeURIComponent(d.token);
      return h('div', { class: 'row wrap' },
        h('span', { class: 'grow small' }, d.content.title || t('notes.untitled'),
          d.content.body ? ' · ' + d.content.body.replace(/\s+/g, ' ').slice(0, 100) : ''),
        h('button', { class: 'btn small', onclick: async (e) => {
          const button = e.currentTarget;
          button.disabled = true;
          editor.inert = true;
          try { if (await flush()) openCopy(await post(path)); }
          catch (error) {
            status.textContent = error.status === 409 ? t('personal.guide_recovery_changed') : error.message;
            if (error.status === 409) await drawRecovery().catch(() => {});
          }
          finally { button.disabled = false; editor.inert = false; }
        } }, t('notes.keep_copy')),
        h('button', { class: 'btn small ghost', onclick: async () => {
          if (!await confirmDialog(t('notes.discard_draft'), t('notes.discard_draft_prompt'))) return;
          try { await api('DELETE', path); await drawRecovery(); }
          catch (e) {
            status.textContent = e.status === 409 ? t('personal.guide_recovery_changed') : e.message;
            if (e.status === 409) await drawRecovery().catch(() => {});
          }
        } }, t('common.remove')));
    }));
  };
  drawRecovery().catch(() => {});
  const sources = h('div', { class: 'stack tight' });
  const backlinks = h('details', { class: 'note-backlinks', ontoggle: async (e) => {
    if (!e.target.open) return;
    try {
      const { notes } = await get(`/api/notes?state=all&kind=note&ref=${encodeURIComponent(n.id)}`);
      const incoming = notes.filter((source) => source.id !== n.id && source.state !== 'trash');
      mount(sources, incoming.length ? incoming.map((source) => linkChip({ kind: 'note', ref: source.id,
        label: source.title || t('notes.untitled') })) : h('div', { class: 'small muted' }, t('personal.link_no_notes')));
    } catch (e) { mount(sources, notice('warn', e.message)); }
  } }, h('summary', { class: 'small' }, t('notes.backlinks')), sources);
  const editor = h('div', { class: 'note-editor stack tight' + (n.colour ? ' nc-' + n.colour : ''), dataset: { id: n.id } },
    trash ? notice('warn', translateUI('ui.b272_note_trash_edit')) : null,
    recovery,
    h('div', { class: 'row' }, title, pin),
    body, formatToolbar, formatHost, preview,
    compact ? null : h('div', { class: 'row wrap' }, h('span', { class: 'label' }, t('common.tags')), tags, !popout ? folder : null),
    compact ? null : h('div', { class: 'stack tight' }, h('span', { class: 'label' }, t('common.links')), links),
    compact ? null : colours,
    compact || trash ? null : backlinks,
    h('div', { class: 'row wrap' }, status, retry, keepCopy, h('span', { class: 'grow' }), !popout && !trash ? [focusBtn, formatBtn, widgetPreview] : null, !trash && !compact ? [attachBtn, spriteBtn] : null, compact ? null : prevBtn, compact ? null : actions));
  editor.hasUncommittedEdits = () => Boolean(formatted || saving || Object.keys(pending).length);
  if (!popout) queueMicrotask(() => {
    if (!editor.closest('.notes-layout.note-focused')) return;
    focusBtn.setAttribute('aria-pressed', 'true');
    focusBtn.textContent = t('notes.exit_focus');
  });
  return editor;
}

function noteRow(n, sel, onClick) {
  return h('button', { class: 'note-row' + (n.id === sel ? ' selected' : '') + (n.colour ? ' nc-' + n.colour : ''), dataset: { id: n.id }, onclick: onClick, 'aria-current': n.id === sel ? 'true' : null },
    h('div', { class: 'row' }, n.pinned ? h('span', { title: t('notes.pinned') }, '📌') : null, h('strong', { class: 'grow ellipsis' }, n.title || t('notes.untitled')), h('span', { class: 'tiny muted nowrap' }, relTime(n.updated_at))),
    h('div', { class: 'small muted ellipsis' }, (n.body || '').replace(/\s+/g, ' ').slice(0, 120) || '—'),
    n.folder ? h('div', { class: 'tiny muted ellipsis' }, n.folder) : null,
    n.tags.length || n.links.length ? h('div', { class: 'tiny muted ellipsis' }, n.tags.map((x) => '#' + x).join(' '), n.links.length ? ` · 🔗 ${n.links.length}` : '') : null);
}

export async function render(el, route) {
  dispose();
  if (route.parts[1] === 'new') { const n = await newNote(); go('#/tools/notes/' + n.id); return; }
  st.sel = route.parts[1] || st.sel;
  const page = h('div', { class: 'page flush notes-page' });
  mount(el, page);
  page.append(h('div', { class: 'page-head', style: { padding: '14px 18px 4px' } },
    h('button', { class: 'btn ghost', onclick: () => go('#/tools') }, icon('back'), t('tools.title')),
    h('div', null, h('h1', null, t('notes.library')), h('div', { class: 'sub' }, t('notes.title'))),
    h('div', { class: 'actions' },
      h('button', { class: 'btn primary', onclick: async () => { const n = await newNote({ folder: st.folder }); st.state = 'active'; go('#/tools/notes/' + n.id); } }, icon('plus'), t('notes.new')),
      h('a', { class: 'btn ghost', href: '#/guides/mine' }, t('cguide.title')),
      h('button', { class: 'btn ghost', onclick: () => importNotes() }, t('common.import')),
      h('button', { class: 'btn ghost', onclick: exportNotes }, icon('download'), t('common.export')),
      pinButton({ kind: 'tool', id: 'notes' }), popoutButton('notes'))));
  const layout = h('div', { class: 'notes-layout' });
  page.append(layout);
  const side = h('div', { class: 'notes-side' });
  const pane = h('div', { class: 'notes-pane' });
  layout.append(side, pane);
  let drawVersion = 0;
  const draw = async () => {
    const version = ++drawVersion;
    const res = await get(`/api/notes?state=${st.state}&q=${encodeURIComponent(st.q)}&tag=${encodeURIComponent(st.tag)}`);
    if (version !== drawVersion || !page.isConnected) return;
    if (st.sel && !res.notes.some((n) => n.id === st.sel)) {
      try { const n = await get('/api/notes/' + st.sel); if (n.state !== st.state && st.state !== 'all') { st.state = n.state; return draw(); } } catch (_) { st.sel = null; }
    }
    const folders = new Set();
    for (const { folder } of res.notes) {
      let path = '';
      for (const part of (folder || '').split('/').filter(Boolean)) {
        path = path ? path + '/' + part : part;
        folders.add(path);
      }
    }
    if (st.folder) folders.add(st.folder);
    const visible = res.notes.filter(n => !st.folder || n.folder === st.folder || n.folder?.startsWith(st.folder + '/'));
    const list = h('div', { class: 'note-list', role: 'list' }, visible.length ? visible.map((n) => noteRow(n, st.sel, () => go('#/tools/notes/' + n.id))) :
      h('div', { class: 'empty' }, st.q || st.tag ? translateUI('ui.b272_note_no_match') : st.state === 'active' ? h('div', null, h('p', null, t('common.empty')), h('button', { class: 'btn small primary', onclick: async () => { const n = await newNote({ folder: st.folder }); go('#/tools/notes/' + n.id); } }, t('notes.new'))) : t('common.empty')));
    mount(side,
      h('div', { class: 'search' }, icon('search'), h('input', { class: 'input', type: 'search', id: 'notes-search', value: st.q, placeholder: t('common.search'), 'aria-label': translateUI('ui.b272_note_search'),
        oninput: debounce((e) => { st.q = e.target.value; draw().then(() => { const s = document.getElementById('notes-search'); if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }); }, 200) })),
      h('div', { class: 'seg', role: 'tablist' }, [['active', t('notes.active'), res.counts.active], ['archived', t('notes.archived'), res.counts.archived], ['trash', t('notes.trash'), res.counts.trash]].map(([k, l, c]) =>
        h('button', { class: st.state === k ? 'active' : '', role: 'tab', 'aria-selected': String(st.state === k), onclick: () => { st.state = k; draw(); } }, `${l} (${c})`))),
      h('div', { class: 'row wrap' },
        h('select', { class: 'input grow', 'aria-label': t('notes.folder'), onchange: e => { st.folder = e.target.value; draw(); } },
          ['', ...Array.from(folders).sort()].map(path => h('option', { value: path, selected: st.folder === path ? 'selected' : null }, path || t('notes.all_folders')))),
        h('button', { class: 'btn ghost small', onclick: () => importNotes(true) }, t('notes.import_folder'))),
      res.tags.length ? h('div', { class: 'row wrap tag-cloud' }, res.tags.slice(0, 30).map(([tg, c]) => h('button', { class: 'chip btnlike' + (st.tag === tg ? ' active' : ''),
        onclick: () => { st.tag = st.tag === tg ? '' : tg; draw(); } }, `#${tg} ${c}`))) : null,
      list,
      h('details', { class: 'species-notes' }, h('summary', { class: 'small' }, t('notes.species_notes')), h('div', { class: 'stack tight', dataset: { lazy: 'species' } })));
    side.querySelector('details.species-notes').addEventListener('toggle', async (e) => {
      if (!e.target.open) return;
      const box = e.target.querySelector('[data-lazy]');
      const sn = await get('/api/notes/species');
      mount(box, sn.notes.length ? sn.notes.map((x) => h('button', { class: 'note-row', onclick: () => go(`#/pokedex/${x.species_id}?tab=notes`) },
        h('strong', null, speciesLabel(x.species_id, x.name)), h('div', { class: 'small muted ellipsis' }, x.body))) : h('div', { class: 'small muted' }, translateUI('ui.b272_note_species_empty')));
    });
    if (st.sel) {
      const editor = pane.firstElementChild;
      if (editor?.dataset.id === st.sel && editor.hasUncommittedEdits?.()) return;
      try {
        const n = await get('/api/notes/' + st.sel);
        if (version !== drawVersion || !page.isConnected || editor?.hasUncommittedEdits?.()) return;
        if (n.state === 'trash') {
          layout.classList.remove('note-focused');
          side.inert = false;
        }
        mount(pane, noteEditor(n, { onChange: (x, a) => { if (['archive', 'unarchive', 'trash', 'restore', 'purge', 'duplicate', 'links'].includes(a) || a === 'edit') {
          if (a === 'purge') st.sel = null; if (a === 'duplicate') { go('#/tools/notes/' + x.id); return; }
          if (a !== 'edit') draw(); else { const row = side.querySelector(`.note-row[data-id="${x.id}"]`); if (row) row.replaceWith(noteRow(x, st.sel, () => go('#/tools/notes/' + x.id))); } } } }));
      } catch (e) { st.sel = null; mount(pane, notice('bad', e.message)); }
    } else mount(pane, h('div', { class: 'empty' }, h('h3', null, t('notes.title')), h('p', null, translateUI('ui.b272_note_choose'))));
  };
  await draw();
  unsub.push(on('notes', (d, ev) => { if (ev.origin !== WINDOW_ID) draw(); }));
}

// --------------------------------------------------------------- popout
// Compact: one note, editor only. Standard: one note with tags/links. Expanded: list + editor.
function mountNotesWidget(el, mode, top, editor, list) {
  if (mode === 'expanded') {
    mount(el, h('div', { class: 'notes-pop-expanded' }, h('div', { class: 'stack tight' }, top, list), editor));
  } else mount(el, top, editor);
}

async function previewNoteWidget(note) {
  let readOnlyNote;
  try { ({ readOnlyNote } = await import('../library-document.js')); }
  catch { /* The same text fallback as the document preview is usable offline. */ }
  return workspaceDraftPreview({ tool: 'notes', title: t('notes.workspace_preview'), hint: t('notes.workspace_preview_hint'),
    render(area, mode) {
      const top = h('select', { class: 'input', disabled: true, 'aria-label': t('noteui.note') },
        h('option', null, note.title.trim() || t('notes.untitled')));
      const host = h('div', { class: 'note-format-host note-reader-host' });
      const title = h('input', { class: 'input note-title', value: note.title, placeholder: t('notes.title_ph'),
        readonly: true, 'aria-label': t('notes.title_ph') });
      const links = note.links.map((link) => {
        const chip = linkChip(link);
        chip.querySelector('button').disabled = true;
        return chip;
      });
      const editor = h('div', { class: 'note-editor stack tight' + (note.colour ? ' nc-' + note.colour : '') },
        h('div', { class: 'row' }, title, note.pinned ? icon('pin') : null), host,
        mode !== 'compact' && note.tags ? h('div', { class: 'row wrap' }, h('span', { class: 'label' }, t('common.tags')), note.tags) : null,
        mode !== 'compact' && links.length ? h('div', { class: 'row wrap' }, h('span', { class: 'label' }, t('common.links')), links) : null);
      mountNotesWidget(area, mode, top, editor);
      // Keep navigation local to the preview even when the rich reader is unavailable.
      host.addEventListener('click', (event) => { if (event.target.closest('a')) event.preventDefault(); });
      const fallback = () => mount(host, renderNoteText(note.body));
      if (!readOnlyNote) { fallback(); return; }
      try {
        const reader = readOnlyNote({ element: host, markdown: note.body, label: t('noteui.preview') });
        if (reader.normalized) host.prepend(notice('info', t('notes.preview_normalized')));
        return () => reader.close();
      } catch { fallback(); }
    } });
}

export async function renderNotesPopout(el, mode) {
  const m = location.hash.match(/^#\/note\/([0-9a-f]{12})/);
  if (location.hash === '#/new') { const n = await newNote(); await saveSettings({ 'notes.popout_note': n.id }); location.hash = '#/note/' + n.id; return; }
  let id = m ? m[1] : setting('notes.popout_note');
  const res = await get('/api/notes');
  if (!id || (!m && !res.notes.some((n) => n.id === id))) id = res.notes[0] && res.notes[0].id;
  const picker = h('select', { class: 'input', 'aria-label': translateUI('noteui.note'), onchange: async (e) => { if (e.target.value === '__new') { const n = await newNote(); location.hash = '#/note/' + n.id; return; }
    await saveSettings({ 'notes.popout_note': e.target.value }); location.hash = '#/note/' + e.target.value; } },
  res.notes.map((n) => h('option', { value: n.id, selected: n.id === id ? 'selected' : null }, (n.pinned ? '📌 ' : '') + (n.title || t('notes.untitled')))),
  h('option', { value: '__new' }, '+ ' + t('notes.new')));
  const top = h('div', { class: 'row' }, picker, h('button', { class: 'icon-btn', title: t('notes.new'), 'aria-label': t('notes.new'), onclick: async () => { const n = await newNote(); location.hash = '#/note/' + n.id; } }, icon('plus')),
    h('button', { class: 'icon-btn', title: t('common.open_main'), 'aria-label': t('common.open_main'), onclick: () => openRoute('#/tools/notes/' + (id || '')) }, icon('external')));
  if (!id) { mount(el, top, h('div', { class: 'empty' }, t('common.empty'))); return; }
  let n;
  try { n = await get('/api/notes/' + id); } catch (_) { location.hash = '#/'; return; }
  const editor = noteEditor(n, { compact: mode === 'compact', popout: true, onChange: (x, a) => { if (a !== 'edit') renderNotesPopout(el, mode); } });
  const list = mode === 'expanded' ? h('div', { class: 'note-list' },
    res.notes.map((x) => noteRow(x, id, () => { location.hash = '#/note/' + x.id; }))) : null;
  mountNotesWidget(el, mode, top, editor, list);
  const ta = el.querySelector('textarea');
  if (ta && !n.body) ta.focus();
}
export const _test = { renderNoteText, lang };
void POPOUT;
