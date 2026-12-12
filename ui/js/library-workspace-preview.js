import { h, mount, modal, notice, setting, state } from './core.js';
import { t } from './i18n.js';
import { popoutSize } from './shell.js';

const MODES = ['compact', 'standard', 'expanded'];
const PANEL_SIZES = ['small', 'medium', 'large'];

export function workspaceDraftPreview({ tool, title, hint, render }) {
  const fixed = !!setting('window.workspace.separate_tools');
  const personalSize = setting(`window.${tool}.panel_size`);
  const panelSize = PANEL_SIZES.includes(personalSize) ? personalSize : setting('window.workspace.panel_size');
  const fixedSize = state.boot.fixed_panel_presets?.[tool]?.[PANEL_SIZES.indexOf(panelSize)];
  const panel = h('div', { class: 'library-workspace-draft', style: {
    '--panel-alpha': String((setting(`window.${tool}.bg_opacity`) ?? 92) / 100),
  }});
  let dispose;
  const draw = (mode) => {
    dispose?.();
    const [width, height] = (fixed && fixedSize) || popoutSize(tool, mode);
    panel.className = `library-workspace-draft mode-${mode}`;
    panel.style.width = `${width}px`;
    panel.style.maxHeight = `min(${height}px, 50vh)`;
    const area = h('div', { class: 'popout-body readable', tabindex: '0' });
    mount(panel, area);
    dispose = render(area, mode);
  };
  const display = h('select', { class: 'input', 'aria-label': t('settings.mode'), onchange: (e) => draw(e.target.value) },
    MODES.map((mode) => h('option', { value: mode }, t('ui.' + mode))));
  const currentMode = setting(`window.${tool}.mode`);
  display.value = MODES.includes(currentMode) ? currentMode : 'standard';
  const result = modal({ title, wide: true, onClose: () => dispose?.(),
    body: h('div', { class: 'stack tight' }, notice('info', hint), display, panel),
    actions: [{ label: t('ui.close'), kind: 'primary', value: true }] });
  draw(display.value);
  return result;
}
