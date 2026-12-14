// Resolve semantic references through the existing offline dex artwork service.
import { h, get, setting, on } from './core.js';
import { t } from './i18n.js';
import { speciesLabel, formLabel } from './game-locale.js';
import { motionGlobal } from './sprites.js';

const localArt = url => typeof url === 'string' && /^\/assets\/(?:library|private)\//.test(url);
export function exactNoteArt(art, { shiny, animated, form }) {
  const suffix = shiny ? '_shiny' : '';
  const variants = animated ? ['ani', 'static', 'front', 'icon'] : ['static', 'front', 'icon'];
  for (const kind of variants) {
    if (form && art.local_status !== 'verified' && (kind === 'front' || kind === 'icon')) continue;
    const key = kind + suffix;
    if (localArt(art[key])) return { key, kind, url: art[key], source: art.library?.[key] };
  }
  return null;
}

export function noteSpriteFigure(part) {
  const caption = h('figcaption', { class: 'small' }, part.description);
  const host = h('div', { class: 'note-sprite-image', role: 'status' }, t('common.loading'));
  const source = h('div', { class: 'tiny muted' });
  const figure = h('figure', { class: 'note-media-figure note-sprite-figure' }, host, caption, source);
  const missing = () => { host.replaceChildren(h('span', { class: 'small muted note-sprite-unavailable' }, t('notes.sprite_unavailable'))); source.textContent = ''; };
  get('/api/dex/species/' + part.species + '?run=none').then(dex => {
    if (!figure.isConnected) return;
    if (Number(dex.id) !== part.species) { missing(); return; }
    const form = part.form && dex.catalog_forms?.find(entry => !entry.base && entry.form_key === part.form);
    if (part.form && !form) { missing(); return; }
    const art = form ? form.art : dex.art;
    if (!art) { missing(); return; }
    const name = speciesLabel(dex.id, dex.name) + (form ? ' · ' + formLabel(dex.id, form.form_name) : '') +
      (part.shiny ? ' · ' + t('ui.shiny') : '');
    caption.textContent = name;
    let visible = typeof IntersectionObserver !== 'function', previous;
    const failed = new Set();
    const reduce = matchMedia('(prefers-reduced-motion: reduce)');
    const draw = () => {
      if (!figure.isConnected) return;
      const animate = part.animated && visible && !document.hidden && !reduce.matches &&
        !setting('appearance.reduced_motion') && motionGlobal();
      const available = { ...art };
      for (const key of failed) delete available[key];
      const resolved = exactNoteArt(available, { ...part, animated: animate });
      const url = resolved?.url || null;
      if (url === previous) return;
      previous = url;
      if (!resolved) {
        // An animation-only exact form isn't missing while waiting for visibility.
        if (part.animated && (!visible || document.hidden) && exactNoteArt(available, part)) {
          host.replaceChildren(t('common.loading'));
          source.textContent = '';
        } else missing();
        return;
      }
      const img = h('img', { class: 'pixel note-inline-sprite', alt: name, loading: 'lazy',
        onerror: event => { if (event.currentTarget.isConnected && previous === url) {
          failed.add(resolved.key);
          previous = undefined;
          draw();
        } } });
      host.replaceChildren(img);
      img.src = url;
      const layout = resolved.source?.layout;
      const origin = layout ? ({ pokeapi: 'PokéAPI', smogon: 'Smogon', showdown: 'Showdown' }[layout] || layout) : t('dex.client_sprite');
      source.textContent = origin + ' · ' + t(resolved.kind === 'ani' ? 'ui.animated' : 'ui.static');
    };
    draw();
    if (!part.animated || typeof IntersectionObserver !== 'function') return;
    const intersection = new IntersectionObserver(entries => {
      visible = entries[entries.length - 1].isIntersecting;
      draw();
    });
    intersection.observe(figure);
    const off = on('settings', () => queueMicrotask(draw));
    reduce.addEventListener('change', draw);
    document.addEventListener('visibilitychange', draw);
    const detach = new MutationObserver(() => {
      if (figure.isConnected) return;
      detach.disconnect(); intersection.disconnect(); off();
      reduce.removeEventListener('change', draw);
      document.removeEventListener('visibilitychange', draw);
    });
    detach.observe(document.body, { childList: true, subtree: true });
  }).catch(() => { if (figure.isConnected) missing(); });
  return figure;
}
