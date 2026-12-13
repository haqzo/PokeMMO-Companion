// Bundle these extensions locally so QtWebEngine can use the editor offline.
import { Editor, Node } from '@tiptap/core';
import { Fragment, Slice } from '@tiptap/pm/model';
import StarterKit from '@tiptap/starter-kit';
import { TableKit } from '@tiptap/extension-table';
import { TaskItem } from '@tiptap/extension-task-item';
import { TaskList } from '@tiptap/extension-task-list';
import { Markdown } from '@tiptap/markdown';

// Markdown is the portable representation. Only the application's standalone
// grammar can supply these atoms, never a pasted HTML element or arbitrary URL.
function mediaBlock(render) {
  return Node.create({
    name: 'libraryMedia',
    group: 'block',
    atom: true,
    addAttributes: () => ({ source: { default: '' } }),
    renderHTML: ({ node }) => ['p', {}, node.attrs.source],
    renderText: ({ node }) => node.attrs.source,
    renderMarkdown: node => node.attrs.source,
    addNodeView: () => ({ node }) => ({
      dom: render(node.attrs.source),
      ignoreMutation: () => true,
    }),
  });
}

export function createDocumentEditor({ element, content, label, onUpdate, editable = true, media }) {
  return new Editor({
    element,
    content,
    contentType: 'markdown',
    editable,
    injectCSS: false,
    extensions: [
      ...(media ? [mediaBlock(media)] : []),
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
    editorProps: {
      // Paste text through ProseMirror. Do not mount foreign markup, file URLs
      // or tracking images, even transiently, in QtWebEngine.
      handlePaste(view, event) {
        const text = event.clipboardData?.getData('text/plain');
        if (text && editable && view.editable) {
          const lines = text.replace(/\r\n?/g, '\n').split('\n');
          if (lines.length === 1) view.dispatch(view.state.tr.insertText(text));
          else {
            const { schema, tr } = view.state;
            const blocks = lines.map(line => schema.nodes.paragraph.create(null, line ? schema.text(line) : null));
            view.dispatch(tr.replaceSelection(new Slice(Fragment.fromArray(blocks), 1, 1)));
          }
        }
        return true;
      },
      attributes: { role: 'textbox', 'aria-label': label, 'aria-multiline': 'true' } },
    onUpdate,
  });
}
