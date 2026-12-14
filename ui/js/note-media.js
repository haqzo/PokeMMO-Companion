// Standalone local Markdown image blocks. Never resolve arbitrary image URLs.
// The Markdown body remains authoritative; full-profile ZIP backups carry the bytes.
const localImage = /^!\[((?:\\[\\[\]]|[^\]\\\r\n]){1,400})\]\(\/media\/([a-f0-9]{12})\)$/;
const localSprite = /^!\[((?:\\[\\[\]]|[^\]\\\r\n]){1,400})\]\(pokemmo-sprite:([1-9][0-9]{0,5})\/([a-z0-9_-]{1,60})\/(normal|shiny)\/(static|animated)\)$/;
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
    const standalone = !openFence && (i === 0 || !lines[i - 1].trim()) &&
      (i === lines.length - 1 || !lines[i + 1].trim());
    const image = standalone && line.match(localImage);
    const sprite = standalone && !image && line.match(localSprite);
    const match = image || sprite;
    if (!match) { text.push(lines[i]); continue; }
    flush();
    const description = match[1].replace(/\\([\\[\]])/g, '$1');
    parts.push(image ? { kind: 'image', source: line, id: match[2], description } :
      { kind: 'sprite', source: line, species: Number(match[2]), form: match[3] === '-' ? '' : match[3],
        shiny: match[4] === 'shiny', animated: match[5] === 'animated', description });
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

export function noteSpriteMarkdown({ species, form, shiny, animated, description }) {
  if (!Number.isSafeInteger(species) || species < 1 || species > 999999 ||
      (form && !/^[a-z0-9_-]{1,60}$/.test(form))) throw new Error('Invalid Pokémon sprite identity');
  const label = description.trim();
  if (!label || label.length > 200 || /[\r\n]/.test(label)) throw new Error('Invalid sprite description');
  return '![' + label.replace(/[\\[\]]/g, '\\$&') + '](pokemmo-sprite:' + species + '/' + (form || '-') +
    '/' + (shiny ? 'shiny' : 'normal') + '/' + (animated ? 'animated' : 'static') + ')';
}

export function hasNoteMedia(markdown) {
  return noteMediaParts(markdown).some(part => part.kind !== 'text');
}

// Insert after the current contiguous block, preserving tables/lists and selected text.
export function insertNoteBlock(markdown, position, inserted) {
  if (noteMediaParts(inserted).length !== 1 || !hasNoteMedia(inserted)) return null;
  let end = markdown.indexOf('\n', Math.max(0, Math.min(markdown.length, position)));
  if (end < 0) end = markdown.length;
  while (end < markdown.length) {
    const next = markdown.indexOf('\n', end + 1);
    const limit = next < 0 ? markdown.length : next;
    if (!markdown.slice(end + 1, limit).trim()) break;
    end = limit;
  }
  const before = markdown.slice(0, end);
  const after = markdown.slice(end);
  const value = before + (before ? '\n\n' : '') + inserted + (after ? '\n' : '') + after;
  const blocks = text => noteMediaParts(text).filter(part => part.kind !== 'text').length;
  if (blocks(value) !== blocks(markdown) + 1) return null;
  return { value, caret: before.length + (before ? 2 : 0) + inserted.length };
}

export function insertNoteImage(markdown, position, id, description) {
  return insertNoteBlock(markdown, position, noteImageMarkdown(id, description));
}
