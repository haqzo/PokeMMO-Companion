import { h } from './core.js';
import { t } from './i18n.js';
import { createDocumentEditor } from './vendor/library-editor.js';
import { hasNoteMedia, noteMediaParts } from './note-media.js';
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

export function formattedNote({ element, toolbar, markdown, label, onChange }) {
  if (hasNoteMedia(markdown)) return null;
  const editor = createDocumentEditor({
    element, content: markdown, label,
    onUpdate: ({ editor: current }) => {
      if (!current.view.composing) onChange(current.getMarkdown());
    },
  });
  // Leave notes using unsupported Markdown syntax on the original text editor.
  if (editor.getMarkdown().trimEnd() !== markdown.trimEnd()) {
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
    if (!editor.isDestroyed && editor.isEditable) onChange(editor.getMarkdown());
  });
  editor.view.dom.addEventListener('compositionend', compositionEnded);
  return {
    focus: () => editor.commands.focus(),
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
    const normalized = editor.getMarkdown().trimEnd() !== markdown.trimEnd();
    return { normalized, close: () => editor.destroy() };
  } catch (error) {
    editor.destroy();
    throw error;
  }
}
