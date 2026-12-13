import { h } from './core.js';
import { t } from './i18n.js';
import { createDocumentEditor } from './vendor/library-editor.js';
import { noteMediaParts } from './note-media.js';
import { noteMediaFigure } from './note-media-view.js';

const FORMATS = [
  ['bold', (chain) => chain.toggleBold(), 'bold'],
  ['italic', (chain) => chain.toggleItalic(), 'italic'],
  ['heading', (chain) => chain.toggleHeading({ level: 2 }), 'heading'],
  ['code', (chain) => chain.toggleCode(), 'code'],
  ['bullet_list', (chain) => chain.toggleBulletList(), 'bulletList'],
  ['numbered_list', (chain) => chain.toggleOrderedList(), 'orderedList'],
  ['task_list', (chain) => chain.toggleTaskList(), 'taskList'],
  ['table', (chain) => chain.insertTable({ rows: 2, cols: 2, withHeaderRow: true })],
  ['table_row', (chain) => chain.addRowAfter()],
  ['table_column', (chain) => chain.addColumnAfter()],
  ['undo', (chain) => chain.undo()],
  ['redo', (chain) => chain.redo()],
];

// Tiptap pads GFM cells and surrounds a table with an extra newline.
// Accept only plain rectangular tables where every cell round-trips. Restore
// the exact source for unchanged tables, including after undo. Reject ambiguous
// encodings, escaped pipes and all other changes via the normal source guard.
function tableWriter(editor, source) {
  const initial = editor.getMarkdown();
  if (initial.trimEnd() === source.trimEnd()) return text => text;
  const originals = new Map();
  const blocks = /^\|[^\n]*\|\n\|(?: *-{3,} *\|)+(?:\n\|[^\n]*\|)+$/gm;
  const cells = table => table.trim().split('\n').map((line, i) =>
    line.slice(1, -1).split('|').map(v => i === 1 && /^-+$/.test(v.trim()) ? '---' : v.trim()));
  for (const [raw] of source.matchAll(blocks)) {
    if (raw.includes('\\')) continue;
    const parsed = editor.markdown.parse(raw);
    if (parsed.content?.length !== 1 || parsed.content[0].type !== 'table') continue;
    const padded = editor.markdown.serialize(parsed);
    if (JSON.stringify(cells(raw)) !== JSON.stringify(cells(padded))) continue;
    if (originals.has(padded) && originals.get(padded) !== raw) return text => text;
    originals.set(padded, raw);
  }
  const restore = text => text.replace(/\n\|[^\n]*\|\n\|(?: *-{3,} *\|)+(?:\n\|[^\n]*\|)+\n/g,
    block => originals.get(block) ?? block);
  const suffix = restore(initial).slice(source.length);
  return text => {
    const restored = restore(text);
    return suffix && /^\n+$/.test(suffix) && restored.endsWith(suffix)
      ? restored.slice(0, -suffix.length) : restored;
  };
}

export function formattedNote({ element, toolbar, markdown, label, onChange }) {
  const parts = noteMediaParts(markdown);
  const withMedia = parts.some(part => part.kind !== 'text');
  const media = source => noteMediaFigure(noteMediaParts(source)[0]);
  let write = text => text;
  const editor = createDocumentEditor({
    element, content: withMedia ? '' : markdown, label, media,
    onUpdate: ({ editor: current }) => {
      if (!current.view.composing) onChange(write(current.getMarkdown()));
    },
  });
  if (withMedia) {
    // Split only at recognized blocks. Keep literal examples inside code fences.
    const content = parts.flatMap(part => {
      if (part.kind !== 'text') return [{ type: 'libraryMedia', attrs: { source: part.source } }];
      const text = part.text.replace(/^\n+|\n+$/g, '');
      return text ? editor.markdown.parse(text).content : [];
    });
    editor.chain().setMeta('addToHistory', false).setContent({ type: 'doc', content }, { emitUpdate: false }).run();
  }
  // Leave notes using unsupported Markdown syntax on the original text editor.
  write = tableWriter(editor, markdown);
  if (write(editor.getMarkdown()).trimEnd() !== markdown.trimEnd()) {
    editor.destroy();
    return null;
  }

  const buttons = FORMATS.map(([name, command, mark]) => [mark, h('button', {
    class: 'btn small ghost',
    type: 'button',
    onmousedown: (event) => event.preventDefault(),
    onclick: () => command(editor.chain().focus()).run(),
  }, t('notes.format_' + name))]);
  toolbar.replaceChildren(...buttons.map(([, button]) => button));
  const refresh = () => buttons.forEach(([mark, button], index) => {
    if (mark) {
      const active = editor.isActive(mark);
      button.setAttribute('aria-pressed', String(active));
      button.classList.toggle('on', active);
    }
    const command = FORMATS[index][1];
    button.disabled = !command(editor.can().chain()).run();
  });
  editor.on('transaction', refresh);
  refresh();

  // ProseMirror applies the final composing transaction after the DOM event.
  const compositionEnded = () => queueMicrotask(() => {
    if (!editor.isDestroyed && editor.isEditable) onChange(write(editor.getMarkdown()));
  });
  editor.view.dom.addEventListener('compositionend', compositionEnded);
  return {
    insertMedia(source) {
      const { selection, doc } = editor.state;
      const pos = selection.$from.depth ? selection.$from.after(1) : selection.to;
      return editor.chain().focus().insertContentAt(Math.min(pos, doc.content.size),
        { type: 'libraryMedia', attrs: { source } }).run();
    },
    // Opening the formatted editor is synchronous once its host is visible.
    // setContent may leave a selection in the last table cell; choose the
    // first actual text block before focus. Avoid a queued focus callback
    // that can race the user's first keyboard input.
    focus: () => {
      let first = null;
      editor.state.doc.descendants((node, pos) => {
        if (first === null && node.isTextblock) first = pos + 1;
        return first === null;
      });
      if (first !== null) editor.commands.setTextSelection(first);
      editor.view.focus();
    },
    preview: (previewing) => editor.setEditable(!previewing, false),
    close: () => {
      editor.view.dom.removeEventListener('compositionend', compositionEnded);
      editor.destroy();
      toolbar.replaceChildren();
    },
  };
}


/** A read-only view of the current draft using the same offline document schema.
 * Normalization is reported, not saved back to the source Markdown. */
export function readOnlyNote({ element, markdown, label }) {
  const parts = noteMediaParts(markdown);
  if (!parts.some(part => part.kind !== 'text')) return readOnlyText({ element, markdown, label });
  const host = h('div', { class: 'note-media-reader' });
  const readers = [];
  try {
    for (const part of parts) {
      if (part.kind !== 'text') host.append(noteMediaFigure(part));
      else if (part.text.trim()) {
        const segment = h('div', { class: 'note-media-text' });
        host.append(segment);
        readers.push(readOnlyText({ element: segment, markdown: part.text.replace(/^\n+|\n+$/g, ''), label }));
      }
    }
    element.append(host);
    return { normalized: readers.some(reader => reader.normalized),
      close: () => { readers.forEach(reader => reader.close()); host.remove(); } };
  } catch (error) {
    readers.forEach(reader => reader.close());
    host.remove();
    throw error;
  }
}

function readOnlyText({ element, markdown, label }) {
  const editor = createDocumentEditor({ element, content: markdown, label, editable: false });
  try {
    editor.view.dom.setAttribute('aria-readonly', 'true');
    const normalized = tableWriter(editor, markdown)(editor.getMarkdown()).trimEnd() !== markdown.trimEnd();
    return { normalized, close: () => editor.destroy() };
  } catch (error) {
    editor.destroy();
    throw error;
  }
}
