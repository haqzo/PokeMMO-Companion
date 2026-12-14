// General-purpose calculator (Tools › Calculator and its popout). Not a Pokémon calculator.
import { h, mount, icon, get, post, api, on, toast, SHELL } from '../core.js';
import { t as translateUI } from '../i18n.js';
import { createCalc, keyFor, plain } from '../calcengine.js';

let keyHandler = null, savedUnsub = null;
export function dispose() { if (keyHandler) document.removeEventListener('keydown', keyHandler); keyHandler = null; savedUnsub?.(); savedUnsub = null; }

const KEYS = [
  ['C', 'clear', 'ui.b272_calc_clear'], ['⌫', 'fn', 'ui.b272_calc_backspace'], ['%', 'fn', 'ui.b272_calc_percent'], ['/', 'op', 'ui.b272_calc_divide'],
  ['7'], ['8'], ['9'], ['*', 'op', 'ui.b272_calc_multiply'],
  ['4'], ['5'], ['6'], ['-', 'op', 'ui.b272_calc_subtract'],
  ['1'], ['2'], ['3'], ['+', 'op', 'ui.b272_calc_add'],
  ['±', 'fn', 'ui.b272_calc_sign'], ['0'], ['.', '', 'ui.b272_calc_decimal'], ['=', 'eq', 'ui.b272_calc_equals'],
];
const SHOW = { '*': '×', '/': '÷', '-': '−' };

export function renderCalculator(el, { compact = false } = {}) {
  dispose();
  const calc = createCalc();
  let lastKey = '', busy = false;
  const savedList = h('div',{class:'calc-saved-list'});
  const savedSummary = h('summary',null,translateUI('calculator.saved'));
  const mainPage=!!el.closest('#main');
  const saved = h('details',{class:'calc-saved',open:mainPage||null},savedSummary,savedList);
  async function refreshSaved(){
    try {const r=await get('/api/calculator/saved');if(box.isConnected)drawSaved(r.saved);} catch(e){if(box.isConnected)toast(e.message,{kind:'warn'});}
  }
  function drawSaved(rows){
    mount(savedSummary,translateUI('calculator.saved'),' · '+rows.length);
    mount(savedList,rows.length?rows.map(row=>h('div',{class:'calc-saved-row'},
      h('button',{class:'btn ghost calc-recall',title:translateUI('calculator.reuse'),onclick:()=>{
        calc.input('C');calc.state.entry=row.result;calc.state.fresh=true;lastKey='';draw();
      }},h('span',{class:'tiny muted'},row.expression||translateUI('calculator.result')),h('strong',null,row.result)),
      h('button',{class:'icon-btn',title:translateUI('calculator.remove'),'aria-label':translateUI('calculator.remove'),onclick:async()=>{
        try{drawSaved((await api('DELETE','/api/calculator/saved/'+row.id)).saved);}catch(e){toast(e.message,{kind:'warn'});}
      }},icon('close')))):h('div',{class:'tiny muted'},translateUI('calculator.empty')));
  }
  const saveButton=h('button',{class:'btn ghost small calc-save',onclick:async()=>{
    if(busy||calc.state.error||calc.state.op)return;
    busy=true;draw();
    try{drawSaved((await post('/api/calculator/saved',{expression:lastKey==='='?calc.state.expr:'',result:calc.display().replace(/ /g,'')})).saved);saved.open=true;}
    catch(e){toast(e.message,{kind:'warn'});}finally{busy=false;draw();}
  }},icon('star'),translateUI('calculator.save'));
  async function copy(calculation) {
    const result = plain(calc.display());
    const expression = calc.state.expr.replace(/(\d) (?=\d)/g, '$1');
    const text = calculation ? expression + ' ' + result : result;
    try {
      if (SHELL !== 'qt' && navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
      else {
        // Qt exposes writeText but can leave its permission request pending.
        const selection = h('textarea', { value: text, readonly: true });
        const focus = document.activeElement;
        box.append(selection);
        try {
          selection.select();
          if (!document.execCommand('copy')) throw new Error();
        } finally {
          selection.remove();
          focus?.focus({ preventScroll: true });
        }
      }
      toast(translateUI('calculator.copied'), { timeout: 950 });
    } catch {
      toast(translateUI('calculator.copy_failed'), { kind: 'warn' });
    }
  }
  const copyResult = h('button', { class: 'btn small ghost calc-copy-result', onclick: () => copy(false) },
    translateUI('calculator.copy_result'));
  const copyExpression = h('button', { class: 'btn small ghost calc-copy-expression', onclick: () => copy(true) },
    translateUI('calculator.copy_expression'));
  const expr = h('div', { class: 'calc-expr', 'aria-hidden': 'true' });
  const out = h('output', { class: 'calc-out', 'aria-live': 'polite', 'aria-label': translateUI('ui.b272_calc_result') }, '0');
  const draw = () => {
    out.textContent = calc.state.error ? translateUI('ui.b272_calc_div0') : calc.display();
    out.classList.toggle('err', !!calc.state.error);
    expr.textContent = calc.state.expr || ' ';
    copyResult.disabled = !!calc.state.error || !!calc.state.op;
    copyExpression.disabled = copyResult.disabled || lastKey !== '=' || !calc.state.expr.endsWith('=');
    saveButton.disabled=busy||!!calc.state.error||!!calc.state.op;
    pad.querySelectorAll('[data-op]').forEach((b) => b.classList.toggle('pending', calc.state.op === b.dataset.op && calc.state.fresh));
  };
  const press = (k) => { calc.input(k); lastKey=k; draw(); };
  const pad = h('div', { class: 'calc-pad', role: 'group', 'aria-label': translateUI('ui.b272_calc_keys') }, KEYS.map(([k, kind = 'num', label]) =>
    h('button', { class: `calc-key ${kind}`, type: 'button', 'aria-label': label ? translateUI(label) : k, title: label ? translateUI(label) : null, dataset: kind === 'op' ? { op: k } : {},
      onclick: () => press(k) }, SHOW[k] || k)));
  const box = h('div', { class: 'calc' + (compact ? ' compact' : '') + (mainPage ? ' calc-main' : ''), tabindex: '-1' },
    h('div', { class: 'calc-screen' }, expr, out), pad,
    h('div',{class:'calc-library'},saveButton,h('div', { class: 'row wrap tight' }, copyResult, copyExpression),saved),
    compact ? null : h('div', { class: 'tiny muted' }, translateUI('ui.b272_calc_help')));
  mount(el, box);
  keyHandler = (e) => {
    if (!box.isConnected) { dispose(); return; }
    const t = e.target;
    if (t && t !== document.body && !box.contains(t) && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (document.querySelector('.modal-back') || (t?.closest('.calc-library') && ['Enter',' ','Escape'].includes(e.key))) return;
    const k = keyFor(e);
    if (!k) return;
    e.preventDefault();
    press(k);
    const btn = pad.querySelector(`[aria-label="${CSS.escape(translateUI(KEYS.find((x) => x[0] === k || (k === 'CE' && x[0] === 'C'))?.[2] || k))}"]`);
    if (btn) { btn.classList.add('hit'); setTimeout(() => btn.classList.remove('hit'), 90); }
  };
  document.addEventListener('keydown', keyHandler);
  savedUnsub=on('settings',data=>{if(data&&Object.hasOwn(data,'calculator.saved'))drawSaved(data['calculator.saved']);});
  refreshSaved();
  draw();
  return box;
}
