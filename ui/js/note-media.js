// Standalone local Markdown image blocks. Never resolve arbitrary image URLs.
// The Markdown body remains authoritative; full-profile ZIP backups carry the bytes.
const localImage = /^!\[((?:\\[\\[\]]|[^\]\\\r\n]){1,400})\]\(\/media\/([a-f0-9]{12})\)$/;
const fence = /^( {0,3})(\x60{3,}|~{3,})(.*)$/;

export function noteMediaParts(markdown) {
  const lines = markdown.split('\n');
  const parts = [];
  let text = [];
  let openFence = null;
  const flush = () => {
    if (text.length) parts.push({ kind: 'text', text: text.join('\n') });
    text = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].replace(/\r$/, '');
    const marker = line.match(fence);
    if (marker) {
      const run = marker[2], suffix = marker[3];
      if (openFence) {
        if (run[0] === openFence[0] && run.length >= openFence.length && !suffix.trim()) openFence = null;
      } else if (run[0] !== '\x60' || !suffix.includes('\x60')) {
        openFence = run;
      }
      text.push(lines[i]);
      continue;
    }
    const match = !openFence && (i === 0 || !lines[i - 1].trim()) &&
      (i === lines.length - 1 || !lines[i + 1].trim()) && line.match(localImage);
    if (!match) { text.push(lines[i]); continue; }
    flush();
    parts.push({ kind: 'image', id: match[2], description: match[1].replace(/\\([\\[\]])/g, '$1') });
  }
  flush();
  return parts;
}

export function noteImageMarkdown(id, description) {
  if (!/^[a-f0-9]{12}$/.test(id)) throw new Error('Invalid local image identifier');
  const label = description.trim();
  if (!label || label.length > 200 || /[\r\n]/.test(label)) throw new Error('Invalid image description');
  return '![' + label.replace(/[\\[\]]/g, '\\$&') + '](/media/' + id + ')';
}

export function hasNoteMedia(markdown) {
  return noteMediaParts(markdown).some(part => part.kind === 'image');
}

// Insert after the current line rather than replacing selected user text.
// A blank line on either side keeps the image a standalone document block.
export function insertNoteImage(markdown, position, id, description) {
  const nextLine = markdown.indexOf('\n', position);
  const end = nextLine < 0 ? markdown.length : nextLine;
  const inserted = noteImageMarkdown(id, description);
  const before = markdown.slice(0, end);
  const after = markdown.slice(end);
  const value = before + (before ? '\n\n' : '') + inserted + (after ? '\n' : '') + after;
  if (!noteMediaParts(value).some(part => part.kind === 'image' && part.id === id)) return null;
  return { value, caret: before.length + (before ? 2 : 0) + inserted.length };
}
