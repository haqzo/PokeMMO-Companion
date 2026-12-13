// Shared local media rendering for Notes main, workspace and fallback previews.
import { h } from './core.js';
import { noteSpriteFigure } from './note-sprite-view.js';
import { t } from './i18n.js';

export function noteMediaFigure(part) {
  if (part.kind === 'sprite') return noteSpriteFigure(part);
  const caption = h('figcaption', { class: 'small muted' }, part.description);
  const unavailable = () => h('span', { class: 'small muted note-image-unavailable', role: 'status' },
    t('personal.guide_picture_unavailable'));
  const picture = h('img', { alt: part.description, loading: 'lazy', class: 'note-inline-image',
    onerror: (event) => event.currentTarget.replaceWith(unavailable()) });
  const figure = h('figure', { class: 'note-media-figure' }, picture, caption);
  picture.src = '/media/' + part.id;
  return figure;
}
