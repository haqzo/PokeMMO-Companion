import { gameTerm, searchText, speciesLabel } from '../game-locale.js';
import { lang, t } from '../i18n.js';
import { h, mount, state, setting, extLink, get, fmtDate, relTime, notice, cap } from '../core.js';
import { go } from '../shell.js';
import { communityActions, communityBar, communityEnabled, communityEvidence, communityHistory,
  communitySavedRoute, localFeedback, locationSearchTerms, phenomenonType, reportPhenomenon, spotLabel } from './community.js';

const LOCATION_GUIDE = 'https://forums.pokemmo.com/index.php?/topic/77087-phenomenon-locations-guide/';
const ROOT = '/api/live/phenomena';
const TYPES = ['grass', 'water', 'dust', 'shadow'];
const views = new WeakMap();
const location = (name) => gameTerm('location', name);
const locationRoute = (id) => '#/tools/locations/' + encodeURIComponent(id);

function callouts(showDiscord = true) {
  const discord = showDiscord && state.boot.community?.discord;
  return h('div', { class: 'stack tight' },
    discord ? h('div', { class: 'small' }, t('ui.phenomena_discord', { channel: '#phenomenon-callouts' })) : null,
    h('div', { class: 'row wrap small' }, extLink(state.boot.alphapedia.website, 'Alphapedia'),
      discord ? extLink(discord, 'PokeMMO Companion Discord') : null));
}

export function homePhenomena(open=go) {
  const recent = h('div', { class: 'stack tight' });
  const section = h('section', { class: 'stack tight home-phenomena' },
    h('div', { class: 'row wrap' }, h('strong', { class: 'grow' }, t('ui.phenomena')),
      h('button', { class: 'btn ghost small', onclick: () => open('#/live/phenomena') }, t('ui.reference_encounter'))),
    recent, callouts(setting('home.community_link') !== false));
  let revision = 0;
  async function refresh() {
    const requested = ++revision;
    try {
      const data = await get(ROOT + '?view=home');
      if (requested !== revision) return;
      const r = data.source.enabled && data.recent[0];
      const where = r && (r.location_match.name ? location(r.location_match.name) : r.location);
      mount(recent, r ? h('div', { class: 'row wrap small' },
        h('button', { class: 'btn ghost small', onclick: () => open('#/live/phenomena/' + r.message_id) },
          [r.phenomenon_type ? phenomenonType(r.phenomenon_type) : r.type, where].filter(Boolean).join(' · ') || t('ui.phenomena')),
        h('span', { class: 'tiny muted' }, r.publisher?t('phenomena.published_by',{name:r.publisher})+' · ':'','Alphapedia · ', relTime(r.reported_at), ' · ', t('community.no_phenomenon_timer'))) :
        !data.source.configured?h('div',{class:'small muted'},t('phenomena.status.unconfigured')):null);
    } catch { if(requested===revision)mount(recent); }
  }
  refresh();
  return { section, refresh };
}

async function referencePanel(panel, compact, open, saved, folded=false) {
  try {
    const { entries } = await get(ROOT + '/reference');
    if (!panel.isConnected) return;
    const results = h('div', { class: 'phenomenon-grid' });
    const search = h('input', { class: 'input grow', type: 'search', 'aria-label': t('community.search_location'),
      placeholder: t('community.search_location') });
    const type = h('select', { class: 'input', 'aria-label': t('community.choose_phenomenon') },
      h('option', { value: '' }, t('phenomena.all_types')),
      TYPES.map(value => h('option', { value }, phenomenonType(value))));
    const communityEntries = h('input', { type: 'checkbox' });
    const draw = () => {
      const query = searchText(search.value);
      const matches = entries.filter(({ area, type: kind, spot, evidence, landmark, aliases }) =>
        (evidence !== 'community' || communityEntries.checked || query || type.value) &&
        (!type.value || type.value === kind) &&
        [...locationSearchTerms(area.name), area.name.includes('Wellspring Cave') && '地下水脉',
          ...Object.values(landmark || {}), ...(aliases || []), spot && spotLabel(spot),
          evidence === 'callout' && (kind === 'grass' ? '三草' : '11水')]
          .some(value => value && searchText(value).includes(query)));
      mount(results, matches.length ? matches.map(({ area, type: kind, spot, species, evidence, landmark, encounters, moves, visibility, conflict }) => {
        const here = location(area.name);
        const example = species && t(kind === 'dust' ? 'ui.phenomena_example_dust' : 'ui.phenomena_example_water',
          { pokemon: speciesLabel(species), location: here });
        const reportHere = async () => {
          const report = await reportPhenomenon({ region: area.region, locationId: area.id, type: kind, spot });
          if (report) saved(report);
        };
        return h('article', { class: 'card stack tight phenomenon-card' },
          h('strong', null, here),
          kind ? h('div', { class: 'small' }, phenomenonType(kind)) : null,
          h('div', { class: 'small muted' }, t('phenomena.reference.' + evidence)),
          example ? h('div', { class: 'small' }, example) : null,
          landmark ? h('div', { class: 'small' }, landmark[lang()] || landmark.en) : null,
          encounters?.length ? h('div', { class: 'small' }, t('phenomena.reported_species',
            { names: encounters.map(id => speciesLabel(id)).join(', ') })) : null,
          moves?.length ? h('div', { class: 'small' }, moves.map(move => t('phenomena.move.' + move)).join(' · ')) : null,
          visibility ? h('div', { class: 'small muted' }, t('phenomena.visual_bug')) : null,
          conflict ? h('div', { class: 'small muted' }, t('phenomena.category_conflict')) : null,
          spot ? h('div', { class: 'small' }, spotLabel(spot), ' · ',
            t(kind === 'grass' ? 'ui.phenomena_grass_requirements' : 'ui.phenomena_shadow_requirements')) : null,
          h('div', { class: 'row wrap' },
            area.id ? h('button', { class: 'btn ghost small', onclick: () => open(locationRoute(area.id)) },
              t('phenomena.open_location')) : null,
            area.id && kind && communityEnabled() ? h('button', { class: 'btn ghost small', onclick: reportHere },
              t('phenomena.report_here')) : null));
      }) : h('div', { class: 'small muted' }, t('phenomena.no_matches')));
    };
    search.addEventListener('input', draw);
    type.addEventListener('change', draw);
    communityEntries.addEventListener('change', draw);
    const controls = h('div', { class: 'row wrap' }, search, type,
      h('label', { class: 'row small' }, communityEntries, t('phenomena.show_community')));
    mount(panel, compact || folded
      ? h('details', { open: folded ? null : true, class: 'stack tight phenomenon-reference-fold' }, h('summary', null, t('ui.reference_encounter')), controls, results)
      : [h('h3', { class: 'section-title' }, t('ui.reference_encounter')), controls, results]);
    draw();
  } catch (e) { if (panel.isConnected) mount(panel, notice('bad', e.message)); }
}

function timing(observed, received) {
  return h('div', { class: 'small muted' },
    t('community.observed'), ' ', fmtDate(observed, true), ' · ', relTime(observed), ' · ',
    t('ui.received'), ' ', fmtDate(received, true));
}

function photo(r,auto=false){
  if(!r.image_url||r.withdrawn)return null;
  const label=t('phenomena.photo');
  const button=h('button',{class:'btn ghost small ph-photo','aria-label':label},label);
  const credit=[r.publisher&&t('phenomena.published_by',{name:r.publisher}),'Alphapedia'].filter(Boolean).join(' · ');
  async function load(){
    button.disabled=true;
    button.textContent=label+' …';
    try{
      const {src}=await get(ROOT+'/picture?id='+r.message_id);
      if(!button.isConnected)return;
      mount(button,h('img',{src,alt:label}));
      button.disabled=false;
      button.onclick=()=>{
        const img=h('img',{src,alt:label});
        const dialog=h('dialog',{class:'ph-viewer','aria-label':label},
          h('div',{class:'row wrap'},h('strong',{class:'grow'},credit),
            h('button',{class:'btn small',onclick:()=>img.classList.toggle('zoom')},t('phenomena.fit')),
            h('button',{class:'btn small',onclick:()=>dialog.close()},t('common.close'))),
          h('div',{class:'ph-pan'},img));
        document.body.append(dialog);
        dialog.onclose=()=>dialog.remove();
        dialog.showModal();
      };
    }catch{
      if(button.isConnected){button.disabled=false;button.textContent=t('phenomena.no_photo');button.title=t('phenomena.photo_retry');}
    }
  }
  button.onclick=load;
  if(auto)requestAnimationFrame(()=>{if(button.isConnected&&!button.disabled&&!document.hidden&&button.getClientRects().length)load();});
  return button;
}

export function areaPhenomena(id,open){
  const host=h('div',{class:'stack tight ph-area',hidden:true});
  let revision=0;
  async function draw(){
    const n=++revision;
    const match=r=>r.location_match.status==='verified'&&String(r.location_match.id)===String(id);
    const [ref,data]=await Promise.all([get(ROOT+'/reference'),get(ROOT).catch(()=>null)]);
    if(n!==revision)return;
    const spots=ref.entries.filter(e=>String(e.area.id)===String(id));
    const reports=(data?.recent||[]).filter(match);
    if(!spots.length&&!reports.length){host.hidden=true;return;}
    host.hidden=false;
    mount(host,h('div',{class:'row wrap'},h('strong',null,t('ui.phenomena')),
      h('button',{class:'btn ghost small',onclick:()=>open('#/live/phenomena')},t('ui.reference_encounter'))),
      spots.map(e=>h('div',{class:'small'},[phenomenonType(e.type),e.spot&&spotLabel(e.spot),e.landmark?.[lang()]].filter(Boolean).join(' · '))),
      reports.map(r=>h('div',{class:'stack tight'},
        h('button',{class:'btn ghost small',onclick:()=>open('#/live/phenomena/'+r.message_id)},
          [phenomenonType(r.phenomenon_type)||r.type,r.spot_id?spotLabel(r.spot_id):t('phenomena.area_only'),r.notes,relTime(r.reported_at)].filter(Boolean).join(' · ')),
        h('div',{class:'tiny muted'},[r.publisher,'Alphapedia',t('phenomena.status.'+data.source.status),r.caught_up&&t('phenomena.replay'),t('community.no_phenomenon_timer')].filter(Boolean).join(' · ')),
        photo(r))));
  }
  host.refresh=()=>draw().catch(()=>{host.hidden=true;});
  host.refresh();
  return host;
}

function copySpot(button,r){
  const text=h('textarea',{readonly:true,value:[r.location,r.notes,r.required_hms,r.publisher,'Alphapedia',r.source_url].filter(Boolean).join('\n')});
  button.after(text);text.select();
  if(document.execCommand('copy')){text.remove();button.focus();}
}

function relayCard(r, observations, drawObservation, open, detail, autoPhoto=detail) {
  const match = r.location_match;
  const region = r.resolved_region && gameTerm('region', cap(r.resolved_region));
  const where = match.status === 'verified' ? location(match.name) : r.location;
  const kind = TYPES.includes(r.phenomenon_type) ? r.phenomenon_type : 'unknown';
  const glyph = {grass:'✿',water:'≋',dust:'◇',shadow:'◐',unknown:'·'}[kind];
  return h('article', { class: 'card stack tight phenomenon-report-card', dataset: { relay: r.message_id, kind } },
    h('div', {class:'row'}, h('span',{class:'phenomenon-type-symbol','aria-hidden':'true'},glyph),
      h('strong',{class:'grow'},[r.phenomenon_type ? phenomenonType(r.phenomenon_type) : r.type, region, where].filter(Boolean).join(' · ') || t('ui.phenomena'))),
    h('div', { class: 'small muted' }, 'Alphapedia · ', t('phenomena.relay'),
      r.caught_up ? ' · ' + t('phenomena.replay') : ''),
    timing(r.reported_at, r.received_at),
    r.withdrawn?h('strong',null,t('phenomena.removed')):photo(r,autoPhoto),
    h('div', { class: 'small muted' }, r.spot_id ? spotLabel(r.spot_id) :
      t(match.status === 'ambiguous' ? 'ui.live_location_ambiguous' :
        match.status === 'verified' ? 'phenomena.area_only' : 'ui.live_location_unverified')),
    r.notes ? h('div',{class:'small'},h('strong',null,t('phenomena.source_notes')+': '),r.notes) : null,
    h('div',{class:'small'},h('strong',null,t('phenomena.source_hms')+': '),r.required_hms || t('phenomena.source_unknown')),
    r.description ? h('div',{class:'small'},r.description) : null,
    r.encounter_state === 'unknown' ? h('div',{class:'small muted'},t('phenomena.encounters_unknown')) : null,
    r.encounter_state === 'possible' && r.possible_species?.length ? h('div',{class:'row wrap phenomenon-species'},
      r.possible_species.map(p=>h('span',{class:'row small'},p.icon?h('img',{src:p.icon,alt:'',width:32,height:32,loading:'lazy'}):null,p.id?speciesLabel(p.id):p.name))) : null,
    r.publisher ? h('div',{class:'tiny muted'},t('phenomena.published_by',{name:r.publisher}),' · Alphapedia') : null,
    h('div', { class: 'tiny muted' }, t('community.no_phenomenon_timer')),
    h('div', { class: 'row wrap' },
      !detail?h('button',{class:'btn small',onclick:()=>open('#/live/phenomena/'+r.message_id)},t('community.view_report')):null,
      !r.withdrawn?h('button',{class:'btn ghost small',onclick:e=>copySpot(e.currentTarget,r)},t('phenomena.copy')):null,
      r.source_url ? extLink(r.source_url, t('phenomena.original_report')) : null,
      match.id ? h('button', { class: 'btn ghost small', onclick: () => open(locationRoute(match.id)) },
        t('phenomena.open_location')) : null),
    observations.length ? h('details', { class: 'stack tight' },
      h('summary', null, t('phenomena.linked')), observations.map(drawObservation)) : null);
}

async function refreshReports(view, selectedId, compact, open, saved) {
  const { sourceBox, reportsBox } = view;
  const revision = ++view.revision;
  const relayId = /^\d{17,20}$/.test(selectedId || '') ? selectedId : null;
  try {
    const [data, selected] = await Promise.all([
      get(ROOT + (relayId ? '?id=' + encodeURIComponent(relayId) : '')),
      selectedId && !relayId ? get('/api/live/reports/' + encodeURIComponent(selectedId)).catch(() => null) : null,
    ]);
    if (revision !== view.revision || !reportsBox.isConnected) return;
    const { source, links } = data;
    mount(sourceBox, h('strong', null, t('phenomena.relay')),
      h('div', { class: 'small muted' }, t('phenomena.status.' + (source.configured?source.status:'unconfigured')),
        source.last_success_at ? ' · ' + t('phenomena.last_refresh', { at: fmtDate(source.last_success_at, true) }) : ''),
      !source.configured?h('div',{class:'small muted'},t('phenomena.offline_explanation')):null,
      h('div', { class: 'small muted' }, t('phenomena.coverage')),
      h('div', { class: 'small' }, extLink(state.boot.alphapedia.phenomena_reporting, t('ui.live_report_via_alphapedia'))));
    const drawObservation = r => h('article', { class: 'card stack tight', dataset: { observation: r.id } },
      h('strong', null, phenomenonType(r.community.phenomenon_type)), communityEvidence(r),
      h('div', { class: 'small' }, gameTerm('region', cap(r.region)), ' · ',
        r.community.location_id ? location(r.location) : r.location
          ? r.location + ' · ' + t('ui.live_location_unverified') : t('community.location_unknown')),
      h('div', { class: 'small muted' }, r.community.spot_id ? spotLabel(r.community.spot_id) :
        r.community.location_id ? t('phenomena.area_only') : null),
      timing(r.source_time, r.received_at),
      r.body ? h('div', { class: 'small' }, r.body) : null,
      h('div', { class: 'tiny muted' }, t('community.no_phenomenon_timer')),
      localFeedback(r), communityActions(r, { compact, onSaved: saved }), communityHistory(r),
      r.id !== selectedId ? h('button', { class: 'btn ghost small', onclick: () => open(communitySavedRoute(r)) },
        t('community.view_report')) : null);
    const reports = new Map(data.observations.map(r => [r.id, r]));
    if (selected?.kind === 'phenomena' && selected.community) reports.set(selected.id, selected);
    const filters=view.filters??={q:'',type:'',region:''};
    const query=h('input',{class:'input grow',type:'search',value:filters.q,placeholder:t('phenomena.search_reports'),'aria-label':t('phenomena.search_reports')});
    const options=(values,key,label,format)=>h('select',{class:'input','aria-label':label},
      h('option',{value:''},label),values.map(v=>h('option',{value:v,selected:v===filters[key]},format(v))));
    const type=options(TYPES,'type',t('phenomena.all_types'),phenomenonType);
    const region=options([...new Set(data.history.map(r=>r.resolved_region).filter(Boolean))],'region',t('phenomena.regions'),v=>gameTerm('region',cap(v)));
    const recent=h('div',{class:'stack tight'}),older=h('div',{class:'stack tight'});
    const renderRelay = (r,autoPhoto=false) => relayCard(r, (links[r.message_id] || []).filter(id => id !== selected?.id).map(id => reports.get(id)).filter(Boolean),
      drawObservation, open, r.message_id===relayId, Boolean(source.enabled&&source.configured&&(autoPhoto||r.message_id===relayId)));
    function draw(){
      Object.assign(filters,{q:query.value,type:type.value,region:region.value});
      const match=r=>r.message_id!==relayId&&(!type.value||type.value===r.phenomenon_type)&&(!region.value||region.value===r.resolved_region)&&
        searchText([r.location,r.notes,r.publisher,r.description,r.required_hms,r.location_match.name&&location(r.location_match.name)].filter(Boolean).join(' ')).includes(searchText(query.value));
      const rows=data.recent.filter(match).slice(0,compact?1:6);
      const ids=new Set(rows.map(r=>r.message_id));
      const history=data.history.filter(r=>!ids.has(r.message_id)&&match(r));
      // Preview one recent authorized image; older and filtered reports
      // remain demand-driven. The service bounds and caches bytes.
      const preview=source.enabled&&source.configured&&!relayId&&!query.value&&!type.value&&!region.value&&source.status==='connected'
        ?rows.find(r=>r.image_url&&!r.withdrawn)?.message_id:null;
      mount(recent,rows.length?h('strong',null,t('phenomena.recent',{n:data.recent_minutes})):null,rows.map(r=>renderRelay(r,r.message_id===preview)));
      if(!history.length){
        mount(older,!rows.length&&!data.selected?h('div',{class:'small muted'},t('community.no_phenomena')):null);
        return;
      }
      const list=h('div',{class:'stack tight'});
      const details=h('details',{open:view.historyOpen||(!rows.length&&!!(query.value||type.value||region.value))},
        h('summary',null,t('phenomena.relay_history')+' ('+history.length+')'),list);
      details.ontoggle=()=>{
        if(!details.isConnected)return;
        view.historyOpen=details.open;
        if(details.open&&!list.childElementCount)mount(list,history.map(r=>renderRelay(r)));
      };
      mount(older,details);
    }
    query.oninput=type.onchange=region.onchange=draw;
    if(data.history.length)draw();
    const linked = new Set(Object.values(links).flat());
    const standalone = [...reports.values()].filter(r => !linked.has(r.id) && r.id !== selected?.id);
    const shown = compact ? standalone.slice(0, 1) : standalone;
    mount(reportsBox, h('h2', { class: 'section-title' }, t(data.history.length?'phenomena.reports':'community.phenomena_history')),
      h('p', { class: 'small muted' }, t('phenomena.uncertainty')),
      selected?.community && selected.kind === 'phenomena' ? drawObservation(selected) : null,
      data.selected?renderRelay(data.selected):null,
      data.history.length?h('div',{class:'row wrap ph-filters'},query,type,region):null,
      recent,...shown.map(drawObservation),older,
      !reports.size && !data.history.length ? h('div', { class: 'small muted' }, t('community.no_phenomena')) : null);
  } catch (e) { if (revision === view.revision && reportsBox.isConnected) mount(reportsBox, notice('bad', e.message)); }
}

export function renderPhenomena(el, { variant = 'workspace', selectedId = null, open = go } = {}) {
  const compact = variant === 'compact';
  const saved = (report) => { if (variant === 'workspace' || report.kind !== 'phenomena') open(communitySavedRoute(report)); };
  const folded = variant !== 'expanded' && !!el.closest('body.workspace-fixed-panel');
  const key = [variant, lang(), selectedId, communityEnabled(), folded].join(':');
  let view = views.get(el);
  if (!view || view.key !== key || !el.contains(view.reportsBox)) {
    view = { key, revision: 0, reportsBox: h('section', { class: 'stack tight phenomenon-report-section' }),
      sourceBox: h('section', { class: 'card stack tight phenomenon-source-section' }) };
    views.set(el, view);
    const reference = h('section', { class: 'stack tight' });
    const intro = folded
      ? h('details', { class: 'card stack tight phenomenon-intro-fold' }, h('summary', null, t('ui.phenomena_unova')),
        h('p', { class: 'small muted' }, t('ui.phenomena_intro')), callouts())
      : h('section', { class: 'card stack tight' }, h('h2', { class: 'section-title' }, t('ui.phenomena_unova')),
        h('p', { class: 'small muted' }, t('ui.phenomena_intro')), callouts());
    mount(el, h('div', { class: 'stack phenomenon-view' },
      communityBar('phenomena', saved), view.sourceBox, view.reportsBox, intro,
      reference,
      h('div', { class: 'row wrap small' }, extLink(state.boot.alphapedia.phenomena, t('ui.provider_pheno_list')),
        extLink(LOCATION_GUIDE, t('ui.reference_locations')))));
    referencePanel(reference, compact, open, saved, folded);
  }
  return refreshReports(view, selectedId, compact, open, saved);
}
