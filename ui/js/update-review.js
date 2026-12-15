import { h, mount, get, icon, fmtDate, extLink, notice } from './core.js';
import { t } from './i18n.js';
import { speciesLabel } from './game-locale.js';
import { go } from './shell.js';

// Review-only evidence. This view never writes reference facts or competitive tiers.
export async function renderUpdateReview(el) {
  const page = h('div', {class:'page update-review-page'});
  mount(el,page);
  page.append(h('div',{class:'page-head'},h('div',null,h('h1',null,t('search.game_intelligence')),
    h('div',{class:'sub'},t('review.subtitle'))),h('button',{class:'btn ghost',onclick:()=>go('#/news')},icon('back'),t('review.back'))));
  const content=h('div',{class:'stack'},h('p',{class:'muted',role:'status'},t('common.loading')));
  page.append(content);
  try {
    const review=await get('/api/reference/review');
    if(!page.isConnected)return;
    const records=review.records||[];
    const filters=['all','competitive','game'];
    let filter='all';
    function draw(){
      const shown=records.filter(r=>filter==='all'||(filter==='competitive'?r.kind==='competitive':r.kind!=='competitive'));
      mount(content,
        h('div',{class:'row wrap'},h('span',{class:'small muted grow'},t('review.count',{shown:shown.length,total:review.total})),
          filters.map(f=>h('button',{class:'chip btnlike'+(filter===f?' active':''), 'aria-pressed':String(filter===f),dataset:{reviewFilter:f},onclick:()=>{filter=f;draw();}},t('review.'+f)))),
        review.dump_date?h('div',{class:'small muted'},t('review.reference_date',{date:fmtDate(review.dump_date)})):null,
        shown.length?shown.map(r=>h('section',{class:'card stack tight review-record',dataset:{reviewId:r.id}},
          h('div',{class:'row wrap'},h('strong',{class:'grow'},r.title),h('span',{class:'small muted'},fmtDate(r.published)),h('span',{class:'chip'},t(r.status==='documented'?'update.documented':'update.needs_review'))),
          r.kind==='competitive'?h('div',{class:'small muted'},t('review.competitive_notice')):null,
          r.edited?h('div',{class:'small muted'},t('review.edited')):null,
          r.kind==='competitive'&&r.candidate_changes?.length?r.candidate_changes.map(x=>h('div',{class:'row wrap'},
            h('button',{class:'btn small',onclick:()=>go('#/pokedex/'+x.species_id)},speciesLabel(x.species_id,x.species)),
            h('span',null,x.from+' → '+x.to),Number.isFinite(x.usage_percent)?h('span',{class:'small muted'},t('review.usage',{value:x.usage_percent})):null)):r.impact?.length?h('ul',{class:'small'},r.impact.map(x=>h('li',null,x))):null,
          h('div',{class:'row wrap'},extLink(r.source_url,t('review.source')),r.kind==='competitive'&&r.author?h('span',{class:'tiny muted'},r.author):null))):h('p',{class:'muted'},t('common.empty')));
    }
    draw();
  } catch(e){if(page.isConnected)mount(content,notice('warn',e.message));}
}
