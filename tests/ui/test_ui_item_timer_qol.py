"""Item Library and optional Home tools using isolated, synthetic app profiles."""
import pytest
from tests.ui.test_ui_flows import browser, page, pw, go  # noqa: F401
from tests.ui.test_ui_market import hub  # noqa: F401

pytestmark = pytest.mark.ui
TILE = '.item-tile[data-id="1138"]'
STAR = TILE + ' + .it-fav'
HISTORY = TILE + ' ~ .it-history'


def search(view):
    view.locator('.item-library-page input[type=search], .popout-body input[type=search]').first.fill("Leppa Berry")
    pw.expect(view.locator('.item-tile')).to_have_count(1)
    pw.expect(view.locator(TILE)).to_be_visible()


def test_clear_item_filters_resets_controls_storage_and_reload(hub, page):
    app, calls = hub
    go(page, app, '#/tools/items')
    page.locator('#item-search').fill('zz-no-match')
    toolbar = page.locator('.dex-toolbar')
    toolbar.locator('select').first.select_option(index=1)
    toolbar.locator('select').last.select_option('qty')
    for button in toolbar.locator('.chip').all():
        button.click()
    pw.expect(toolbar.locator('.chip.active')).to_have_count(3)
    defaults = dict(q='', cat='all', fav=False, held=False, evo=False, placeholders=False, sort='name')

    def reset(button):
        with page.expect_response(lambda r: r.request.method=='PATCH' and '/api/settings' in r.url
                                  and r.request.post_data_json.get('items.filters') == defaults) as response:
            button.click()
        assert response.value.ok

    def check():
        pw.expect(page.locator('#item-search')).to_have_value('')
        pw.expect(toolbar.locator('select').first).to_have_value('all')
        pw.expect(toolbar.locator('select').last).to_have_value('name')
        pw.expect(toolbar.locator('.chip.active')).to_have_count(0)
        pw.expect(toolbar.locator('.chip[aria-pressed=false]')).to_have_count(3)
        pw.expect(page.locator('.item-tile').first).to_be_visible()
        pw.expect(toolbar.locator('.item-reset')).to_be_disabled()
        assert app.ctx.settings.get('items.filters') == defaults

    reset(page.locator('.item-grid .empty button'))
    check()
    search(page)
    toolbar.locator('select').last.select_option('id')
    reset(toolbar.locator('.item-reset'))
    check()
    page.reload()
    check()
    assert not calls and not page.errors


@pytest.mark.parametrize('mode', ['standard', 'compact'])
def test_favourites_sync_without_navigation_or_quantity_loss(hub, page, browser, mode):
    app, calls = hub
    app.ctx.items.set_user(1138, False, 37)
    go(page, app, '#/tools/items')
    search(page)
    pw.expect(page.locator(HISTORY)).to_be_hidden()
    pop = browser.new_page(viewport={'width': 390, 'height': 420})
    try:
        pop.goto(app.srv.url('#/', popout='items', mode=mode))
        search(pop)
        assert not page.locator('button button').count()
        page.locator(STAR).press('Enter')
        for view in (page, pop):
            pw.expect(view.locator(STAR)).to_have_attribute('aria-pressed', 'true')
            pw.expect(view.locator('.item-summary-head')).to_have_count(0)
        page.locator(TILE).click()
        fav = page.locator('.item-summary-head .fav-btn')
        pw.expect(fav).to_have_attribute('aria-pressed', 'true')
        pop.locator(STAR).click()
        pw.expect(fav).to_have_attribute('aria-pressed', 'false')
        pw.expect(page.locator('#qty-1138')).to_have_value('37')
        fav.click()
        pw.expect(pop.locator(STAR)).to_have_attribute('aria-pressed', 'true')
        page.keyboard.press('Escape')
        page.locator('.dex-toolbar [data-filter=fav]').click()
        pw.expect(page.locator(STAR)).to_have_attribute('aria-pressed', 'true')
        page.locator(STAR).click()
        pw.expect(page.locator('.item-grid .empty')).to_be_visible()
        pw.expect(pop.locator(STAR)).to_have_attribute('aria-pressed', 'false')
        item = app.ctx.items.detail(1138, app.ctx.dex)
        assert item['qty'] == 37 and not item['fav']
        pop.reload()
        pop.locator('.item-grid .item-reset').click()
        pw.expect(pop.locator('.item-tile').first).to_be_visible()
        assert app.ctx.settings.get('items.filters')['fav']
        page.reload()
        pw.expect(page.locator('.item-grid .empty')).to_be_visible()
        assert not calls and not page.errors
    finally:
        pop.close()


def test_history_shortcut_is_explicit_and_lazy(hub, page):
    app, calls = hub
    histories = []
    app.ctx.market.history._fetcher = lambda pid, metric: histories.append((pid, metric)) or []
    app.ctx.settings.update({'market.hub.enabled': True})
    go(page, app, '#/tools/items')
    search(page)
    pw.expect(page.locator(HISTORY)).to_be_visible()
    page.locator(STAR).click()
    pw.expect(page.locator(STAR)).to_have_attribute('aria-pressed', 'true')
    page.locator(TILE).click()
    pw.expect(page.locator('.item-summary-overview-pane')).to_be_visible()
    pw.expect(page.locator('.item-summary-history-tab')).to_be_visible()
    assert not histories
    page.keyboard.press('Escape')
    page.locator(HISTORY).click()
    pw.expect(page.locator('.item-summary-history-pane')).to_be_visible()
    pw.expect(page.locator('.item-summary-history-tab')).to_have_attribute('aria-pressed', 'true')
    pw.expect(page.locator('.hub-history-empty')).to_have_text('No historical observations returned.')
    assert histories == [(5154, 'min'), (5154, 'quantity')]
    page.reload()
    pw.expect(page.locator('.item-summary-overview-pane')).to_be_visible()
    page.keyboard.press('Escape')
    search(page)
    page.locator(TILE).click()
    pw.expect(page.locator('.item-summary-overview-pane')).to_be_visible()
    assert len(calls) == 1 and len(histories) == 2 and not page.errors


def test_optional_home_timer_actions_and_empty_notes(hub, page):
    app, calls = hub
    app.ctx.settings.update({'home.sections': ['timers', 'notes'], 'home.sections_schema': 3})
    go(page, app, '#/home')
    pw.expect(page.locator('.home-timers')).to_contain_text('New timer')
    timer = app.ctx.timers.create('Tea', 900, sound=False)
    button = page.locator('[data-home-timer] button')
    for action, expected in [('Start', 'Pause'), ('Pause', 'Resume'), ('Resume', 'Pause')]:
        pw.expect(button).to_have_text(action)
        button.click()
        pw.expect(button).to_have_text(expected)
        assert app.ctx.timers.get(timer['id'])['state'] == ('paused' if expected == 'Resume' else 'running')
        assert page.url.endswith('#/home')
    page.locator('.home-notes').get_by_role('button', name='New note').click()
    pw.expect(page.locator('.note-title')).to_be_visible()
    assert not calls and not page.errors


def test_edit_saved_timer_preserves_id_flags_and_running_timer(hub, page):
    app, calls = hub
    saved = app.ctx.timers.save_preset('Tea', 90, repeat=True, sound=False, notify=False)
    go(page, app, '#/tools/timers')
    page.locator('.tm-upreset .btn').first.click()
    pw.expect(page.locator('.tm-card')).to_have_count(1)
    page.locator('.tm-edit').click()
    editor = page.locator('.tm-edit-preset')
    editor.locator('input').first.fill('Coffee')
    page.keyboard.press('Escape')
    assert app.ctx.timers.presets() == [saved]
    page.locator('.tm-edit').click()
    editor.locator('input').first.fill('Coffee')
    editor.get_by_label('Minutes').fill('0')
    editor.get_by_label('Seconds').fill('0')
    pw.expect(editor.locator('input').first).to_have_value('Coffee')
    pw.expect(editor.get_by_label('Hours')).to_have_value('0')
    pw.expect(editor.get_by_label('Minutes')).to_have_value('0')
    pw.expect(editor.get_by_label('Seconds')).to_have_value('0')
    page.locator('.modal .primary').click()
    pw.expect(editor.get_by_role('alert')).to_be_visible()
    editor.get_by_label('Minutes').fill('2')
    page.locator('.modal .primary').click()
    pw.expect(page.locator('.tm-upreset')).to_contain_text('Coffee')
    assert app.ctx.timers.presets() == [dict(saved, label='Coffee', seconds=120)]
    running, = app.ctx.timers.list()['timers']
    assert (running['name'], running['duration'], running['state']) == ('Tea', 90, 'running')
    assert not calls and not page.errors


def test_preset_deleted_during_edit_is_not_recreated(hub, page):
    app, _ = hub
    saved = app.ctx.timers.save_preset('Temporary', 90)
    go(page, app, '#/tools/timers')
    page.locator('.tm-edit').click()
    pw.expect(page.locator('.tm-edit-preset')).to_be_visible()
    app.ctx.timers.delete_preset(saved['id'])
    pw.expect(page.locator('.tm-edit')).to_have_count(0)
    page.locator('.modal .primary').click()
    pw.expect(page.locator('.tm-edit-preset [role=alert]')).to_contain_text('changed')
    assert app.ctx.timers.presets() == []


@pytest.mark.parametrize('language', ['en', 'es', 'zh'])
def test_item_actions_and_presets_fit_at_narrow_width(hub, page, language):
    app, calls = hub
    app.ctx.settings.update({'app.language': language, 'market.hub.enabled': True})
    app.ctx.items.set_user(1138, True, 999999)
    app.ctx.timers.save_preset('A' * 60, 3600)
    page.set_viewport_size({'width': 820, 'height': 750})
    go(page, app, '#/tools/items')
    search(page)
    pw.expect(page.locator(HISTORY)).to_be_visible()
    assert page.locator('.item-card').evaluate("""card => {
      const [tile,star,history]=[...card.children];
      const rect=card.getBoundingClientRect();
      const f=star.getBoundingClientRect(),h=history.getBoundingClientRect();
      return tile.scrollWidth<=tile.clientWidth+1 && f.bottom<=h.top+0.5 &&
        [star,history].every(button=>{
          const b=button.getBoundingClientRect();
          return b.right<=rect.right && b.top>=rect.top && b.bottom<=rect.bottom &&
              button.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
        });
    }""")
    go(page, app, '#/tools/timers')
    pw.expect(page.locator('.tm-edit')).to_be_visible()
    assert page.locator('.tm-presets').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    page.locator('.tm-edit').click()
    pw.expect(page.locator('.tm-edit-preset')).to_be_visible()
    assert page.locator('.modal .m-body').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    assert len(calls)==1 and not page.errors
