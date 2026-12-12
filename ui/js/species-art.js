// Shared species artwork; Home and Event Hub do not need to load the Pokédex grid.
import { t as translateUI, uiLabel } from './i18n.js';
import { speciesLabel } from './game-locale.js';
import { animatedIn, motionGlobal } from './sprites.js';
import { h, fitSprite, silhouette } from './core.js';
const observedArt = new Set();
/** Choose the artwork to show for a species or form. Order: animated (your sprite library, if motion is on) →
 *  still battle art (library, then your client) → client box icon → an explicit "no artwork" placeholder.
 *  Base-species or placeholder art is never used for a form (the server already refuses it). */
export function pickArt(a, { shiny = false, isForm = false, animated = null, ctx = 'summary' } = {}) {
  a = a || {};
  const motion = animated === null ? animatedIn(ctx) : !!animated && motionGlobal();
  const shinyAvail = !!(a.ani_shiny || a.static_shiny || a.front_shiny || a.icon_shiny);
  const sh = shiny && shinyAvail;
  const pickS = (n) => (sh ? a[n + '_shiny'] : a[n]);
  const lib = (k) => (a.library || {})[sh ? k + '_shiny' : k];
  const libLabel = (k) => { const p = lib(k); return p ? ({ pokeapi: 'PokéAPI', smogon: 'Smogon', showdown: 'Showdown' }[p.layout] || p.layout) : ''; };
  const hasAni = !!pickS('ani');
  const base = { shinyAvail, hasAni, motion, isForm };
  const key = (n) => (sh ? n + '_shiny' : n);
  base.bounds = a.bounds || {};
  base.tier = (a.size && a.size.tier) || 'm';
  if (motion && hasAni) return { ...base, kind: 'ani', key: key('ani'), url: pickS('ani'), label: translateUI('ui.animated'), detail: lib('ani') && lib('ani').path };
  if (pickS('static')) return { ...base, kind: 'static', key: key('static'), url: pickS('static'), label: translateUI('dex.still'), detail: lib('static') && lib('static').path };
  if (pickS('front')) return { ...base, kind: 'front', key: key('front'), url: pickS('front'), label: translateUI('dex.client_sprite') };
  if (hasAni) return { ...base, kind: 'ani-still', key: key('ani'), url: pickS('ani'), label: translateUI('dex.still_frame') };
  if (pickS('icon')) return { ...base, kind: 'icon', key: key('icon'), url: pickS('icon'), label: translateUI(isForm && a.local_status === 'unverified' ? 'dex.box_icon_unverified' : 'dex.box_icon') };
  return { ...base, kind: 'none', url: null, label: isForm ? translateUI('dex.no_form_art') : translateUI('dex.no_art'), detail: uiLabel(a.local_reason) };
}
/** Summary/popout artwork, sized by the shared rule in core.js (fitSprite): the species' size tier decides how much
 *  of the frame its visible outline takes, so Charmander < Charmeleon < Charizard in every view and every
 *  Legendary/Mythical gets the large tier. Refits when the frame changes size (window resize, popout mode). */
const artObserver = typeof ResizeObserver === 'function' ? new ResizeObserver((entries) => {
  for (const e of entries) { const f = e.target.__fitArt; if (e.target.isConnected && f) f(); }
}) : null;
export function artImage(art, sp) {
  if (!art.url) return h('div', { class: 'art-missing', title: art.detail || art.label, role: 'img', 'aria-label': art.label },
    silhouette(sp, 72), h('span', { class: 'tiny' }, art.isForm ? translateUI('dex.no_form_art_short') : ''));
  const img = h('img', { class: 'pixel art-img', src: art.url, alt: speciesLabel(sp.id, sp.name), decoding: 'async', style: { visibility: 'hidden' } });
  let el = img;
  const fit = () => {
    const box = el.parentElement;
    if (!box || !img.naturalWidth) return;
    const cs = getComputedStyle(box);
    const fw = box.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const fh = box.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    const f = fitSprite(img.naturalWidth, img.naturalHeight, art.bounds[art.key], art.tier, fw, fh);
    Object.assign(el.style, { width: f.width.toFixed(1) + 'px', height: f.height.toFixed(1) + 'px',
      left: (parseFloat(cs.paddingLeft) + f.left).toFixed(1) + 'px', top: (parseFloat(cs.paddingTop) + f.top).toFixed(1) + 'px' });
    el.dataset.scale = f.k.toFixed(3);
    el.dataset.tier = art.tier;
    el.classList.toggle('smooth', f.smooth);
    el.style.visibility = '';
  };
  img.addEventListener('load', () => {
    if (art.kind === 'ani-still') {
      const c = h('canvas', { class: 'pixel art-img', width: img.naturalWidth, height: img.naturalHeight, role: 'img', 'aria-label': speciesLabel(sp.id, sp.name) });
      try { c.getContext('2d').drawImage(img, 0, 0); img.replaceWith(c); el = c; } catch (_) { /* keep the image */ }
    }
    fit();
    const box = el.parentElement;
    if (box?.isConnected && artObserver) { box.__fitArt = fit; observedArt.add(box); artObserver.observe(box); }
  });
  img.addEventListener('error', () => img.replaceWith(h('div', { class: 'art-missing', role: 'img', 'aria-label': translateUI('dex.art_file_missing') }, silhouette(sp, 72))));
  return img;
}


// Drop detached artwork containers, including event reward cards and popouts.
const cleanup = typeof MutationObserver === 'function' ? new MutationObserver(records => {
  if (!observedArt.size || !records.some(r => [...r.removedNodes].some(n => n.nodeType === 1))) return;
  for (const box of observedArt) if (!box.isConnected) {
    artObserver?.unobserve(box); observedArt.delete(box); delete box.__fitArt;
  }
}) : null;
cleanup?.observe(document.documentElement, { childList: true, subtree: true });
