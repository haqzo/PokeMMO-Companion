// Bundle these extensions locally so QtWebEngine can use the editor offline.
import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { TableKit } from '@tiptap/extension-table';
import { TaskItem } from '@tiptap/extension-task-item';
import { TaskList } from '@tiptap/extension-task-list';
import { Markdown } from '@tiptap/markdown';

export function createDocumentEditor({ element, content, label, onUpdate, editable = true }) {
  return new Editor({
    element,
    content,
    contentType: 'markdown',
    editable,
    injectCSS: false,
    extensions: [
      StarterKit.configure({
        link: {
          autolink: false,
          linkOnPaste: false,
          openOnClick: false,
          isAllowedUri: (value) => /^https:\/\//i.test(value),
        },
        underline: false,
      }),
      TableKit.configure({ table: { resizable: false } }),
      TaskList,
      TaskItem.configure({ nested: true }),
      Markdown.configure({ markedOptions: { gfm: true, breaks: false } }),
    ],
    editorProps: { attributes: { role: 'textbox', 'aria-label': label, 'aria-multiline': 'true' } },
    onUpdate,
  });
}
