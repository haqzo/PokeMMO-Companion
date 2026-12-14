// The server supplies a complete ordered schedule, including its terminal state.
// Nothing here guesses durations, extrapolates feed posts or requests the network.
import { t } from './i18n.js';
import { on } from './core.js';
import { hms } from './workspace-time.js';

export function phaseAt(event, now = Date.now()) {
  return event.schedule?.find(p => !p.next_transition_at || Date.parse(p.next_transition_at) > now)
    || event.status || {code:'unknown'};
}

export function currentEvents(events, now = Date.now()) {
  return events.filter(e => phaseAt(e, now).phase).sort((a,b) =>
    Number(phaseAt(b, now).code === 'window_open') - Number(phaseAt(a, now).code === 'window_open')
      || Date.parse(a.starts) - Date.parse(b.starts));
}

export function countdown(event, now = Date.now()) {
  const phase = phaseAt(event, now);
  if (!phase.phase) return t('eventhub.time_' + phase.code);
  const seconds = Math.max(0, Math.ceil((Date.parse(phase.next_transition_at) - now)/1000));
  const key = phase.phase === 'upcoming' && event.schedule?.some(p=>p.phase==='registration')
    ? 'signup' : phase.phase;
  return t('eventhub.time_' + key, {time:hms(seconds)});
}

// One wall clock per document. Rebuild lists only at actual phase changes.
// Keep focus, scroll and running artwork intact on ordinary ticks.
const views = new Map();
const refreshViews = new Map();
function refreshEventViews() {
  for (const [host, refresh] of refreshViews) {
    if (!host.isConnected) refreshViews.delete(host);
    else Promise.resolve().then(refresh).catch(()=>{});
  }
}
on('news', refreshEventViews);
// Refresh after the shared settings acknowledgement, without polling either RSS source.
document.addEventListener('settings-changed', ev => {
  const keys = Object.keys(ev.detail || {});
  if (keys.includes('updates.auto_check') || keys.includes('updates.check_hours')) refreshEventViews();
});
export function watchEventFeed(host, refresh) { refreshViews.set(host, refresh); }
let timer;
function tick() {
  const now = Date.now();
  for (const [host, update] of views) {
    if (!host.isConnected) views.delete(host);
    else update(now);
  }
  for (const host of refreshViews.keys()) if (!host.isConnected) refreshViews.delete(host);
  clearTimeout(timer);
  if (views.size || refreshViews.size) timer = setTimeout(tick, 1000 - Date.now()%1000);
}
document.addEventListener('visibilitychange', tick);
window.addEventListener('pageshow', tick);

export function watchEvents(host, events, draw) {
  let last;
  const update = now => {
    const key = events.map(e => phaseAt(e, now).next_transition_at || phaseAt(e, now).code).join('|');
    if (key !== last) {
      last = key;
      draw(now);
    }
    for (const node of host.querySelectorAll('[data-event-clock]')) {
      const event = events.find(e => e.id === node.dataset.eventClock);
      if (event) node.textContent = countdown(event, now);
    }
  };
  views.set(host, update);
  update(Date.now());
  clearTimeout(timer);
  timer = setTimeout(tick, 1000 - Date.now()%1000);
}
