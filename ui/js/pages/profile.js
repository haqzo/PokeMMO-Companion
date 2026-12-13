// Read-only connected profile and existing character runs.
import { h, mount, icon, get, post, saveSettings, extLink, fmtDate, toast, notice, sizedSprite } from '../core.js';
import { t, number } from '../i18n.js';
import { gameTerm } from '../game-locale.js';
import { go } from '../shell.js';
import { profileArt, editProfileArt } from '../profile-appearance.js';
import { animatedIn } from '../sprites.js';
const link = (label,route,cls='btn small') => h('button',{class:cls,onclick:()=>go(route)},label,icon('chev'));
const source=()=>extLink('https://shinyboard.net/','ShinyBoard');
// Public provider destinations; no embedded browser, API keys, scraping or ranking mirror.
function communityLinks(){
  return h('section',{class:'card stack board-community-links'},
    h('h2',null,t('profile.board_community')),
    h('p',{class:'small muted'},t('profile.board_community_help')),
    h('div',{class:'row wrap'},
      extLink('https://shinyboard.net/teams/browse',t('profile.board_teams')),
      extLink('https://shinyboard.net/leaderboards',t('profile.board_leaderboards')),
      extLink('https://www.shinyboard.net/shiny-wars',t('profile.board_wars'))));
}
const section=(board,k)=>board.sections?.[k];
const count=n=>typeof n==='number'?number(n):'—';
export const stateText=b=>b.identity?(b.authorized&&!b.error?t('profile.connected'):b.remembered?t('profile.saved_cached'):t('profile.cached')):t('profile.local');
const error=code=>t('profile.error.'+(code||'unavailable'));
function metrics(b) {
  const hunts=section(b,'hunts')?.data, goals=section(b,'goals')?.data;
  return h('div',{class:'profile-metrics'},[
    [t('profile.shinies'),count(b.identity?.shinies),'#/collection/shinies'],
    [t('profile.active_hunts'),Array.isArray(hunts)?count(hunts.filter(x=>x.status==='active').length):'—','#/collection/hunts'],
    [t('profile.goals'),Array.isArray(goals)?count(goals.filter(x=>x.is_complete===true).length)+' / '+count(goals.length):'—','#/collection/hunts']
  ].map(([label,value,route])=>h('button',{class:'profile-metric',onclick:()=>go(route)},h('strong',null,value),h('span',{class:'small muted'},label))));
}
function freshness(b) {
  return h('div',{class:'small muted'},source(),' · ',stateText(b),b.updated_at?' · '+fmtDate(b.updated_at):'',
    Object.values(b.sections||{}).some(s=>s.error)?' · '+t('profile.partial'):'',b.error?' · '+error(b.error):'',b.credential_error?' · '+error(b.credential_error):'');
}
export async function personalCard(runs, { showConnect = true } = {}) {
  const b=await get('/api/shinyboard').catch(()=>({}));
  const run=runs.runs.find(x=>x.id===runs.active);
  return h('section',{class:'card home-personal'},
    h('div',{class:'card-head'},h('span',{class:'home-profile-avatar'},profileArt('avatar')),h('h2',null,b.identity?.name||run?.character_name||t('profile.overview')),
      h('div',{class:'right'},link(t('nav.profile'),'#/profile','btn ghost small'))),
    b.identity?[metrics(b),freshness(b)]:h('div',{class:'row wrap'},h('div',{class:'grow small muted'},t('profile.optional')),showConnect?link(t('profile.connect'),'#/profile'):null),
    run?h('div',{class:'row wrap small'},h('span',{class:'grow muted'},run.display),link(t('nav.guides'),'#/guides/storyline?jump=1','btn ghost small')):null);
}
function connection(b,redraw,message='') {
  const field=h('input',{class:'input',type:'password',autocomplete:'off',spellcheck:'false',maxlength:1024,'aria-label':t('profile.key')});
  const remember=h('input',{type:'checkbox',class:'check',checked:b.remembered||!b.identity,'aria-label':t('profile.remember')});
  const result=h('div',{class:'small muted',role:'status'},message);
  const actions=h('div',{class:'row wrap'});
  async function perform(action,body) {
    for(const x of actions.querySelectorAll('button'))x.disabled=true;
    field.disabled=true;remember.disabled=true;
    result.textContent=t('common.loading');
    try { await post('/api/shinyboard/'+action,body); await redraw(); }
    catch(e){result.textContent=error(e.message);await redraw(error(e.message));}
    finally{field.value='';field.disabled=false;remember.disabled=false;for(const x of actions.querySelectorAll('button'))x.disabled=false;}
  }
  mount(actions,h('button',{class:'btn primary',onclick:()=>{const key=field.value;field.value='';perform('connect',{key,remember:remember.checked});}},t('profile.connect')),
    (b.authorized||b.remembered)?h('button',{class:'btn',onclick:()=>perform('refresh',{})},icon('refresh'),t('profile.refresh')):null,
    (b.identity||b.wallet_cleanup||b.error==='cache_invalid')?h('button',{class:'btn ghost',onclick:()=>perform('disconnect',{})},t('profile.disconnect')):null);
  return h('section',{class:'card stack profile-connection'},h('h2',null,'ShinyBoard'),
    h('p',{class:'small muted'},t('profile.read_only')),extLink('https://shinyboard.net/profile/api-keys',t('profile.get_key')),
    h('label',{class:'stack tight'},h('span',{class:'small'},t('profile.key')),field),
    h('label',{class:'row wrap small'},remember,t('profile.remember')),h('p',{class:'small muted'},t('profile.vault_help')),actions,result,
    b.wallet_cleanup?notice('warn',t('profile.wallet_cleanup')):null,
    h('p',{class:'small muted'},t(b.remembered?'profile.vault_saved':'profile.session_key')),freshness(b));
}
function characterLinks(b,runs,redraw) {
  const chars=section(b,'characters');
  if(!Array.isArray(chars?.data))return null;
  const saved=b.links||{};
  return h('div',{class:'stack tight board-character-links'},h('h3',null,t('profile.board_characters')),
    h('p',{class:'small muted'},t('profile.link_explain')),
    chars.data.map(c=>{
      const matched=runs.runs.find(r=>r.id===saved[String(c.id)]);
      const select=h('select',{class:'input','aria-label':t('profile.link_character')+' '+c.name},
        h('option',{value:'',selected:!matched},t('profile.unlinked')),
        runs.runs.map(r=>h('option',{value:r.id,selected:r.id===matched?.id},r.display)));
      const save=h('button',{class:'btn small',onclick:async()=>{
        save.disabled=true;
        try{await post('/api/shinyboard/character-link',{account_id:b.identity.id,character_id:c.id,run_id:select.value||null});await redraw();}
        catch(e){toast(error(e.message),{kind:'warn'});}
        finally{save.disabled=false;}
      }},t('common.save'));
      return h('div',{class:'board-character-row'},h('div',{class:'row'},icon('profile'),h('strong',{class:'grow'},c.name),
        matched?h('span',{class:'chip'},t('profile.linked')):null),
        h('div',{class:'row wrap'},select,save),
        h('button',{class:'btn ghost small',onclick:()=>go('#/collection/shinies?character='+encodeURIComponent(c.id))},t('profile.shinies'),icon('chev')),
        matched?h('button',{class:'btn ghost small',onclick:async()=>{
          try{await saveSettings({'guides.active_run':matched.id});go('#/guides/storyline');}
          catch(e){toast(e.message,{kind:'warn'});}
        }},t('profile.open_progress'),icon('chev')):null);
    }));
}
export async function regionalHomeCard(runs) {
  const active=runs.runs.find(r=>r.id===runs.active);
  const header=h('div',{class:'card-head'},h('h2',null,t('profile.badges')),h('div',{class:'right'},link(t('nav.profile'),'#/profile','btn ghost small')));
  const card=h('section',{class:'card home-progression'},header);
  if(!active){card.append(h('p',{class:'small muted'},t('profile.badges_select')));return card;}
  try {
    const data=await get('/api/guides/runs/'+encodeURIComponent(active.id)+'/milestones');
    const regions=data.regions;
    const earned=regions.reduce((sum,r)=>sum+r.badges.filter(b=>b.marked).length,0);
    const total=regions.reduce((sum,r)=>sum+r.badges.length,0);
    card.append(h('div',{class:'row wrap small'},h('strong',{class:'grow'},active.display),h('span',{class:'muted'},number(earned)+' / '+number(total))),
      h('div',{class:'home-region-grid'},regions.map(r=>{
        const count=r.badges.filter(b=>b.marked).length;
        return h('button',{class:'home-region-row',dataset:{homeRegion:r.region,earned:String(count),league:String(!!r.league)},onclick:()=>go('#/guides/storyline?region='+encodeURIComponent(r.region))},
          h('span',{class:'grow'},gameTerm('region',r.region.charAt(0).toUpperCase()+r.region.slice(1))),
          h('span',{class:'profile-region-segments','aria-hidden':'true'},r.badges.map(b=>h('span',{class:b.marked?'earned':''}))),
          h('span',{class:'tiny muted'},number(count)+'/'+number(r.badges.length)),
          h('span',{class:'profile-region-league'+(r.league?' earned':''),title:t('profile.league_complete'),'aria-hidden':'true'},icon(r.league?'check':'star')));
      })),h('div',{class:'tiny muted'},t('profile.badges_manual')));
  }catch(e){card.append(notice('warn',t('profile.error.unavailable')));}
  return card;
}
function characterProgress(active) {
  const panel=h('section',{class:'card stack profile-progression',dataset:{characterProgress:'true'}},
    h('h2',null,t('profile.badges')),h('p',{class:'small muted'},t('profile.badges_manual')));
  if(!active) {panel.append(h('div',{class:'small muted'},t('profile.badges_select')),link(t('nav.guides'),'#/guides/storyline'));return panel;}
  const body=h('div',{class:'stack tight'},h('span',{class:'small muted'},t('common.loading')));
  panel.append(body);
  const endpoint='/api/guides/runs/'+encodeURIComponent(active.id)+'/milestones';
  let selected=active.last_region||'kanto', data=null, busy=false;
  async function mark(region,milestone,marked) {
    if(busy)return;
    busy=true;draw();
    try {data=await post(endpoint,{region,milestone,marked});}
    catch(e){toast(e.message,{kind:'warn'});}
    finally{busy=false;if(panel.isConnected)draw();}
  }
  function draw(){
    const regions=data.regions, total=regions.reduce((n,r)=>n+r.badges.filter(b=>b.marked).length,0);
    const league=regions.filter(r=>r.league).length, all=regions.reduce((n,r)=>n+r.badges.length,0);
    const current=regions.find(r=>r.region===selected)||regions[0];
    const regionName=r=>gameTerm('region',r.charAt(0).toUpperCase()+r.slice(1));
    const regionalProgress=r=>{
      const earned=r.badges.filter(b=>b.marked).length;
      return h('button',{class:'profile-region-progress'+(r.region===current.region?' active':''),
        dataset:{badgeRegion:r.region,regionEarned:String(earned),regionLeague:String(!!r.league)},
        'aria-label':regionName(r.region)+' · '+number(earned)+' / '+number(r.badges.length)+' '+t('profile.badges')+' · '+t('profile.league_complete')+': '+(r.league?'✓':'—'),
        'aria-pressed':String(r.region===current.region),disabled:busy,onclick:()=>{selected=r.region;draw();}},
        h('span',{class:'profile-region-title'},h('strong',null,regionName(r.region)),h('span',{class:'tiny muted'},number(earned)+' / '+number(r.badges.length)),
          h('span',{class:'profile-region-league'+(r.league?' earned':''),title:t('profile.league_complete'),'aria-hidden':'true'},icon(r.league?'check':'star'))),
        h('span',{class:'profile-region-segments','aria-hidden':'true'},r.badges.map(b=>h('span',{class:b.marked?'earned':'',title:b.name}))));
    };
    mount(body,h('div',{class:'row wrap profile-progress-totals'},
      h('div',{class:'profile-progress-number'},h('strong',null,number(total)+' / '+number(all)),h('span',{class:'small muted'},t('profile.badges'))),
      h('div',{class:'profile-progress-number'},h('strong',null,number(league)+' / '+number(regions.length)),h('span',{class:'small muted'},t('profile.leagues')))),
      h('div',{class:'profile-region-tabs profile-region-overview',role:'group','aria-label':t('profile.regions')},regions.map(regionalProgress)),
      h('div',{class:'profile-badge-grid'},
        current.badges.map(b=>h('button',{class:'profile-badge'+(b.marked?' earned':''),dataset:{badgeNumber:String(b.number)},
          'aria-label':b.name+' · '+b.location,'aria-pressed':String(b.marked),disabled:busy,
          onclick:()=>mark(current.region,b.number,!b.marked)},
          h('span',{class:'profile-badge-medal','aria-hidden':'true'},String(b.number)),
          b.marked?h('span',{class:'profile-badge-earned','aria-hidden':'true'},icon('check')):null,
          h('span',{class:'small'},b.name),h('span',{class:'tiny muted'},b.location)))),
      h('button',{class:'btn small profile-league'+(current.league?' on':''),dataset:{leagueComplete:'true'},
        'aria-pressed':String(current.league),disabled:busy,onclick:()=>mark(current.region,9,!current.league)},
        icon(current.league?'check':'star'),t('profile.league_complete')),
      h('div',{class:'row wrap'},link(regionName(current.region)+' · '+t('nav.guides'),'#/guides/storyline?region='+encodeURIComponent(current.region),'btn ghost small'),
        h('span',{class:'grow tiny muted'},t('profile.badges_source'))));
  }
  get(endpoint).then(d=>{if(panel.isConnected){data=d;draw();}}).catch(e=>{if(panel.isConnected)mount(body,notice('warn',e.message));});
  return panel;
}
export async function render(el,route={}) {
  const page=h('div',{class:'page connected-profile'});mount(el,page);
  const redraw=(message='')=>page.isConnected?render(el,{connectionMessage:message}):undefined;
  const [b,runs]=await Promise.all([get('/api/shinyboard'),get('/api/guides/runs')]);
  if(!page.isConnected)return;
  const active=runs.runs.find(x=>x.id===runs.active);
  const chars=section(b,'characters');
  const select=h('select',{class:'input','aria-label':t('profile.characters'),onchange:async e=>{
    try{await saveSettings({'guides.active_run':e.target.value||null});redraw();}catch(e){toast(e.message,{kind:'warn'});}
  }},h('option',{value:'',selected:!active},t('common.none')),runs.runs.map(r=>h('option',{value:r.id,selected:r.id===runs.active},r.display)));
  mount(page,h('div',{class:'page-head'},h('div',null,h('h1',null,t('nav.profile')),h('div',{class:'sub'},t('profile.optional')))),
    h('section',{class:'card profile-hero stack'},
      h('div',{class:'profile-banner-wrap'},profileArt('banner'),h('button',{class:'btn small profile-banner-edit',dataset:{editProfileArt:'banner'},onclick:()=>editProfileArt('banner',redraw)},icon('note'),t('profile.art_banner'))),
      h('div',{class:'profile-identity-row'},h('div',{class:'profile-avatar-wrap'},profileArt('avatar'),h('button',{class:'icon-btn profile-avatar-edit',dataset:{editProfileArt:'avatar'},'aria-label':t('profile.art_avatar'),title:t('profile.art_avatar'),onclick:()=>editProfileArt('avatar',redraw)},icon('note'))),
        h('div',{class:'grow'},h('h2',null,b.identity?.name||active?.character_name||t('nav.profile')),h('div',{class:'small muted'},stateText(b)),active?h('div',{class:'small'},active.display):null),
        b.identity?source():null),
      h('div',{class:'tiny muted'},t('profile.art_local')),metrics(b),b.identity?freshness(b):null),
    characterProgress(active),
    h('div',{class:'profile-columns'},h('div',{class:'stack'},
      h('section',{class:'card stack'},h('h2',null,t('profile.characters')),h('div',{class:'small muted'},t('profile.local_character')),select,
        h('div',{class:'row wrap'},link(t('nav.guides'),'#/guides/storyline'),link(t('collection.mine'),'#/collection')),
        characterLinks(b,runs,redraw),
        chars?.error?notice('info',error(chars.error)):null),
      h('section',{class:'card stack'},h('h2',null,t('nav.collection')),link(t('profile.shinies'),'#/collection/shinies'),link(t('profile.hunts_goals'),'#/collection/hunts'),link(t('collection.showcases'),'#/collection/showcases')),communityLinks()),connection(b,redraw,route.connectionMessage||'')));
}
function tabs(active) {
  return h('div',{class:'tabs collection-tabs',role:'tablist','aria-label':t('collection.title')},
    [['pokemon',t('collection.mine'),'#/collection'],['shinies',t('profile.shinies'),'#/collection/shinies'],['hunts',t('profile.hunts_goals'),'#/collection/hunts'],['showcases',t('collection.showcases'),'#/collection/showcases']].map(([id,label,route])=>h('button',{role:'tab',class:'tab'+(active===id?' active':''),'aria-selected':String(active===id),onclick:()=>go(route)},label)));
}
function sectionState(s) {
  if(!s?.data)return notice('info',error(s?.error));
  if(s.error)return notice('info',error(s.error)+' · '+t('profile.context_cached')+(s.updated_at?' · '+fmtDate(s.updated_at):''));
  return s.updated_at?h('div',{class:'tiny muted'},fmtDate(s.updated_at)):null;
}
async function boardSpecies() {
  const species=new Map(),catalog=await get('/api/dex/species?run=none').catch(()=>({species:[]}));
  for(const sp of catalog.species||[]){
    const name=String(sp.name||'').trim().toLowerCase();
    if(name)species.set(name,species.has(name)?null:sp);
  }
  return species;
}
function providerSpecies(r,species) {
  const base=r.variant==null||(typeof r.variant==='string'&&['','normal','default','base','male'].includes(r.variant.trim().toLowerCase()));
  return base?species.get(String(r.pokemon||'').trim().toLowerCase()):null;
}
function catchCard(r, species, characters) {
  // Provider IDs are not assumed to be National Dex IDs. Use an exact unique
  // name match; never substitute base artwork for a named alternate form.
  const sp = providerSpecies(r,species);
  const still=sp?.still_shiny, url=sp?.icon_shiny||null;
  const ani=animatedIn('dex_grid')?sp?.ani_shiny:null;
  const art=sp&&(still||url||ani)?sizedSprite(sp,96,{still,url,ani,tier:sp.size||'m'}):null;
  return h('article',{class:'card stack tight board-catch'},h('div',{class:'board-catch-art'},art||icon('sparkle')),
    h('div',{class:'row wrap'},h('strong',null,r.pokemon||'—'),h('span',{class:'small muted'},r.variant||'')),
    r.secret_shiny===true||r.is_alpha===true?h('div',{class:'row wrap'},r.secret_shiny===true?h('span',{class:'chip'},t('profile.secret')):null,r.is_alpha===true?h('span',{class:'chip'},'Alpha'):null):null,
    sp?link(t('nav.pokedex'),'#/pokedex/'+sp.id,'btn ghost small'):null,
    r.nickname?h('div',{class:'small'},r.nickname):null,h('div',{class:'small muted'},[r.location,r.date_caught,r.status].filter(Boolean).join(' · ')),
    h('details',null,h('summary',null,t('profile.details')),h('dl',{class:'kv'},[
      ['profile.encounters',r.encounter_count],['profile.method',r.encounter_method],['profile.nature',r.nature],['profile.ivs',r.ivs],['profile.ball',r.pokeball],['profile.characters',characters.get(String(r.character_id))||r.character_id]
    ].filter(([,v])=>v!=null).map(([k,v])=>[h('dt',null,t(k)),h('dd',null,String(v))]))));
}
export async function renderBoardCollection(el,route) {
  const active=route.parts[0],page=h('div',{class:'page'});mount(el,page);
  const b=await get('/api/shinyboard');if(!page.isConnected)return;
  page.append(h('div',{class:'page-head'},h('div',null,h('h1',null,t('collection.title')),tabs(active))),
    h('div',{class:'row wrap'},h('div',{class:'grow'},freshness(b)),link(t('nav.profile'),'#/profile')));
  if(!b.identity){page.append(h('section',{class:'card stack'},h('h2',null,'ShinyBoard'),h('p',{class:'muted'},t('profile.optional')),link(t('profile.connect'),'#/profile','btn primary')));return;}
  if(active==='shinies'){
    const s=section(b,'shinies'),rows=s?.data||[],output=h('div',{class:'board-catches'}),pager=h('div',{class:'row wrap'});
    const species=rows.length?await boardSpecies():new Map();
    if(!page.isConnected)return;
    let index=0;
    const query=h('input',{class:'input',type:'search',placeholder:t('common.search'),'aria-label':t('common.search'),value:route.query.get('species')||route.query.get('q')||'',oninput:()=>{index=0;draw();}});
    const status=h('select',{class:'input','aria-label':t('profile.status'),onchange:()=>{index=0;draw();}},['all','owned','sold','fled','died','bred'].map(v=>h('option',{value:v},v==='all'?t('common.all'):t('profile.status.'+v))));
    const chars=section(b,'characters')?.data||[];
    const characters=new Map(chars.map(c=>[String(c.id),c.name||String(c.id)]));
    const requested=route.query.get('character');
    for(const id of [...rows.map(r=>r.character_id),requested]){
      if(id!=null&&/^-?\d+$/.test(String(id))&&!characters.has(String(id)))characters.set(String(id),t('profile.character_id')+' '+String(id));
    }
    const charFilter=h('select',{class:'input','aria-label':t('profile.characters'),dataset:{boardCharacterFilter:'true'},onchange:()=>{index=0;draw();}},
      h('option',{value:'all'},t('common.all')),[...characters].map(([id,name])=>h('option',{value:id},name)));
    if(requested!==null&&characters.has(requested))charFilter.value=requested;
    else if(requested!==null&&requested!=='all'){charFilter.append(h('option',{value:requested},t('profile.error.invalid_character_link')));charFilter.value=requested;}
    function draw(){
      const q=query.value.trim().toLowerCase(), exact=route.query.get('species');
      const list=rows.filter(r=>(exact && query.value===exact ? String(r.pokemon||'').trim().toLowerCase()===q : !q||[r.pokemon,r.nickname,r.location,r.variant].some(v=>String(v||'').toLowerCase().includes(q)))&&(status.value==='all'||status.value===r.status)&&(charFilter.value==='all'||String(r.character_id)===charFilter.value));
      const size=48,max=Math.max(0,Math.ceil(list.length/size)-1);index=Math.min(max,index);
      mount(output,list.length?list.slice(index*size,(index+1)*size).map(r=>catchCard(r,species,characters)):h('div',{class:'small muted'},s?.data?t('common.empty'):t('profile.error.unavailable')));
      mount(pager,h('span',{class:'grow small muted'},count(list.length)+' · '+count(index+1)+' / '+count(max+1)),
        h('button',{class:'btn small',disabled:index===0,onclick:()=>{index--;draw();}},icon('back')),
        h('button',{class:'btn small',disabled:index===max,onclick:()=>{index++;draw();}},icon('chev')));
    }
    const warning=sectionState(s);if(warning)page.append(warning);
    page.append(h('div',{class:'row wrap board-filters'},query,status,characters.size||requested!==null?charFilter:null),pager,output);draw();
  } else {
    const hunts=section(b,'hunts'),goals=section(b,'goals');
    const species=(hunts?.data?.length||goals?.data?.length)?await boardSpecies():new Map();
    if(!page.isConnected)return;
    const output=h('div',{class:'stack tight board-hunt-list'}),exact=route.query.get('species')||'';
    const huntPager=h('div',{class:'row wrap board-hunt-pager'});
    let huntPage=0,goalPage=0;
    const query=h('input',{class:'input',type:'search',placeholder:t('common.search'),'aria-label':t('common.search'),value:exact,oninput:()=>{huntPage=0;drawHunts();}});
    const statuses=[...new Set((hunts?.data||[]).map(r=>r.status).filter(x=>typeof x==='string'&&x))];
    const status=h('select',{class:'input','aria-label':t('profile.status'),onchange:()=>{huntPage=0;drawHunts();}},h('option',{value:'all'},t('common.all')),statuses.map(s=>h('option',{value:s},s)));
    function pager(el,length,index,size,change){
      const max=Math.max(0,Math.ceil(length/size)-1);
      mount(el,h('span',{class:'grow small muted',role:'status'},count(length)+' · '+count(index+1)+' / '+count(max+1)),
        h('button',{class:'btn small','aria-label':t('ui.previous'),disabled:index===0,onclick:()=>change(index-1)},icon('back')),
        h('button',{class:'btn small','aria-label':t('ui.next'),disabled:index>=max,onclick:()=>change(index+1)},icon('chev')));
    }
    function drawHunts(){
      const q=query.value.trim().toLowerCase();
      const rows=(hunts?.data||[]).filter(r=>(status.value==='all'||r.status===status.value)&&(!q||(exact&&query.value===exact?String(r.pokemon||'').trim().toLowerCase()===q:[r.pokemon,r.variant,r.location,r.method].some(v=>String(v||'').toLowerCase().includes(q)))));
      const size=48;
      huntPage=Math.min(huntPage,Math.max(0,Math.ceil(rows.length/size)-1));
      mount(output,rows.length?rows.slice(huntPage*size,(huntPage+1)*size).map(r=>{
        const sp=providerSpecies(r,species);
        return h('div',{class:'list-row board-hunt-row',dataset:{huntSpecies:r.pokemon||''}},
          sp?.still?h('span',{class:'board-hunt-art'},sizedSprite(sp,40,{still:sp.still,url:sp.icon,tier:sp.size||'m'})):icon('target'),
          h('div',{class:'grow'},h('strong',null,r.pokemon||'—'),h('div',{class:'small muted'},[r.variant,r.method,r.location,r.status].filter(Boolean).join(' · '))),
          h('span',{class:'small nowrap'},count(r.encounters),' ',t('profile.encounters')),
          sp?link(t('nav.pokedex'),'#/pokedex/'+sp.id,'btn ghost small'):null);
      }):h('div',{class:'small muted'},hunts?.data?t('common.empty'):t('profile.error.unavailable')));
      pager(huntPager,rows.length,huntPage,size,n=>{huntPage=n;drawHunts();});
    }
    const goalExact=route.query.get('goalSpecies')||'';
    const goalQuery=h('input',{class:'input',type:'search',placeholder:t('common.search'),'aria-label':t('profile.search_goals'),value:goalExact,oninput:()=>{goalPage=0;drawGoals();}});
    const goalStatus=h('select',{class:'input','aria-label':t('profile.goal_status'),onchange:()=>{goalPage=0;drawGoals();}},
      h('option',{value:'all'},t('common.all')),h('option',{value:'open'},t('profile.goal_open')),h('option',{value:'complete'},t('profile.goal_complete')));
    if(goalExact)goalStatus.value='open';
    const goalOutput=h('div',{class:'stack tight board-goal-list'}),goalPager=h('div',{class:'row wrap board-goal-pager'});
    function drawGoals(){
      const q=goalQuery.value.trim().toLowerCase(),size=24;
      const rows=(goals?.data||[]).filter(r=>(goalStatus.value==='all'||r.is_complete===(goalStatus.value==='complete'))&&
        (!q||(goalExact&&goalQuery.value===goalExact?(r.targets||[]).some(x=>providerSpecies(x,species)&&String(x.pokemon||'').trim().toLowerCase()===q&&(goalStatus.value!=='open'||(x.completed===false&&x.manually_completed!==true))):
          [r.name,...(r.targets||[]).flatMap(x=>[x.pokemon,x.variant])].some(v=>String(v||'').toLowerCase().includes(q)))));
      goalPage=Math.min(goalPage,Math.max(0,Math.ceil(rows.length/size)-1));
      mount(goalOutput,rows.length?rows.slice(goalPage*size,(goalPage+1)*size).map(r=>h('div',{class:'stack tight board-goal-row'},
        h('div',{class:'row wrap'},h('strong',{class:'grow'},r.name||'—'),count(r.completed),' / ',count(r.total)),
        typeof r.percent==='number'&&Number.isFinite(r.percent)&&r.percent>=0&&r.percent<=100?
          h('progress',{max:100,value:r.percent,'aria-label':r.name||t('profile.goals')}):h('div',{class:'small muted'},t('profile.progress_unknown')),
        h('details',{open:!!goalExact},h('summary',null,t('profile.details')),(r.targets||[]).map(x=>{
          const sp=providerSpecies(x,species);
          return h('div',{class:'row wrap small board-goal-target'},x.completed===true||x.manually_completed===true?icon('check'):icon('target'),
            h('span',{class:'grow'},x.pokemon||'—',' ',x.variant||''),sp?link(t('nav.pokedex'),'#/pokedex/'+sp.id,'btn ghost small'):null);
        })))):h('div',{class:'small muted'},goals?.data?t('common.empty'):t('profile.error.unavailable')));
      pager(goalPager,rows.length,goalPage,size,n=>{goalPage=n;drawGoals();});
    }
    page.append(h('section',{class:'card stack'},h('h2',null,t('profile.hunts')),sectionState(hunts),h('div',{class:'row wrap board-hunt-filters'},query,status),huntPager,output),
      h('section',{class:'card stack board-goals'},h('h2',null,t('profile.goals')),sectionState(goals),h('div',{class:'row wrap board-goal-filters'},goalQuery,goalStatus),goalPager,goalOutput));
    drawGoals();
    drawHunts();
  }
}
