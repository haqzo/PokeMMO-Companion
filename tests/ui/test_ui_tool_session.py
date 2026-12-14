"""Navigation, presentation filters and out-of-order local calculations."""
import pytest
from tests.ui.test_ui_flows import browser, page, pw, go  # noqa: F401
from tests.ui.test_ui_market import hub  # noqa: F401
from tests.ui.test_ui_storyline_progress import story, create_hoenn  # noqa: F401

pytestmark = pytest.mark.ui


@pytest.mark.parametrize('floating', [False, True])
@pytest.mark.parametrize('sub', ['main', 'sevii'])
@pytest.mark.parametrize('empty', [False, True])
def test_location_clear(hub, page, floating, sub, empty):
    app, _ = hub
    if floating:
        page.goto(app.srv.url('#/search?region=kanto', popout='locations', mode='standard'))
    else:
        go(page, app, '#/tools/locations?region=kanto')
    page.locator('.loc-card').first.wait_for()
    count = page.locator('.loc-card').count()
    page.locator(f'[data-sub="{sub}"]').click()
    assert 0 < page.locator('.loc-card').count() < count
    if empty:
        page.locator('.loc-search input').fill('zz-no-match')
        page.locator('.loc-cards .empty button').click()
    else:
        clear = page.locator('.loc-filters > button')
        if not clear.is_visible():
            page.locator('.loc-filter-toggle').click()
        clear.click()
    pw.expect(page.locator('[data-sub="all"]')).to_have_attribute('aria-selected', 'true', timeout=1500)
    pw.expect(page.locator('.loc-card')).to_have_count(count)
    pw.expect(page.locator('.loc-search input')).to_have_value('')


def species(page, name='Pikachu'):
    picker = page.locator('input[list]')
    picker.fill(name)
    picker.press('Tab')


@pytest.mark.parametrize('late', ['success', 'error', 'clear'])
def test_stat_order(hub, page, late):
    app, _ = hub
    go(page, app, '#/tools/stats')
    page.evaluate("""() => {
        const original = window.fetch;
        window.fetch = async (...args) => {
            if (String(args[0]).includes('/api/tools/stats') && !window.release) {
                const response = await original(...args);
                return new Promise(resolve => {
                    document.body.dataset.held = 'true';
                    window.release = fail => resolve(fail
                        ? new Response('{"error":"stale"}', {status:400}) : response);
                });
            }
            return original(...args);
        };
    }""")
    species(page)
    page.locator('body[data-held]').wait_for()
    if late == 'clear':
        page.locator('input[list]').fill('')
        pw.expect(page.locator('.grid-2 > .card').last).to_contain_text('Choose a species')
    else:
        page.locator('input[type=number]').first.fill('77')
        page.locator('table tbody tr').first.wait_for()
        assert '77' in page.locator('table tbody tr').first.inner_text()
    result = page.locator('.grid-2 > .card').last
    expected = result.inner_text()
    page.evaluate("""fail => { window.release(fail); return new Promise(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))); }""", late == 'error')
    assert result.inner_text() == expected
    assert not page.errors

def navigate(page, tool):
    page.evaluate("tool => location.hash = '#/tools/' + tool", tool)
    page.locator('.tool-reset').wait_for()


def test_restore_and_reset_independent_drafts(hub, page):
    app, calls = hub
    go(page, app, '#/tools/stats')
    species(page)
    nums = page.locator('input[type=number]')
    nums.first.fill('65')
    page.locator('select').first.select_option(index=2)
    nature = page.locator('select').first.input_value()
    nums.nth(1).fill('16')
    with page.expect_response('**/api/tools/stats*'):
        nums.last.fill('171')
    result = page.locator('.grid-2 > .card').last
    pw.expect(result).to_contain_text('171 / 510')
    stats = result.inner_text()
    navigate(page, 'catch')
    slider = page.locator('input[type=range]')
    slider.wait_for()
    species(page)
    page.locator('.grid-2 table').wait_for()
    presets = page.locator('.catch-presets')
    for percent in [1, 10, 25, 50, 100]:
        with page.expect_response('**/api/tools/catch*') as response:
            presets.get_by_text(f'{percent}%', exact=True).click()
        assert response.value.request.post_data_json['hp_percent'] == percent
        pw.expect(result).to_contain_text(f'HP {percent}%')
        pw.expect(slider).to_have_value(str(percent))
        pw.expect(page.locator('input[type=range] + span')).to_have_text(f'{percent}%')
        pw.expect(presets.locator('[aria-pressed=true]')).to_have_text(f'{percent}%')
    slider.press('ArrowLeft')
    pw.expect(presets.locator('[aria-pressed=true]')).to_have_count(0)
    page.locator('.grid-2 select').first.select_option('sleep')
    page.locator('.grid-2 select').last.select_option('night')
    nums.first.fill('8')
    nums.last.fill('41')
    with page.expect_response('**/api/tools/catch*'):
        page.locator('.grid-2 input[type=checkbox]').first.check()
    pw.expect(result).to_contain_text('99')
    navigate(page, 'ev')
    page.locator('.seg [role=radio]').first.click()
    page.locator('.seg [role=radio]').last.click()
    nums.first.fill('13')
    nums.last.fill('99')
    page.locator('select').first.select_option('hoenn')
    page.locator('.card input[type=checkbox]').first.check()
    table = page.locator('.page table').first
    planner = table.inner_text()
    navigate(page, 'stats')
    pw.expect(page.locator('input[list]')).to_have_value('Pikachu')
    pw.expect(result).to_have_text(stats, use_inner_text=True)
    assert page.locator('select').first.input_value() == nature
    assert [nums.nth(i).input_value() for i in [0, 1, 12]] == ['65', '16', '171']
    page.locator('.tool-reset').click()
    pw.expect(page.locator('input[list]')).to_have_value('')
    assert nums.first.input_value() == '50' and nums.last.input_value() == '0'
    pw.expect(result.locator('table')).to_have_count(0)
    with page.expect_response('**/api/tools/catch*') as restored:
        navigate(page, 'catch')
    values = restored.value.request.post_data_json
    assert (values['hp_percent'], values['turn'], values['level'], values['cave']) == (99, 8, 41, True)
    pw.expect(slider).to_have_value('99')
    pw.expect(page.locator('input[list]')).to_have_value('Pikachu')
    assert page.locator('.grid-2 select').first.input_value() == 'sleep'
    assert page.locator('.grid-2 select').last.input_value() == 'night'
    assert page.locator('.grid-2 input[type=checkbox]').first.is_checked()
    pw.expect(result).to_contain_text('99')
    page.locator('.tool-reset').click()
    pw.expect(slider).to_have_value('100')
    pw.expect(presets.locator('[aria-pressed=true]')).to_have_text('100%')
    pw.expect(result.locator('table')).to_have_count(0)
    navigate(page, 'ev')
    pw.expect(table).to_have_text(planner, use_inner_text=True)
    assert [nums.first.input_value(), nums.last.input_value()] == ['13', '99']
    assert page.locator('select').first.input_value() == 'hoenn'
    assert page.locator('.card input[type=checkbox]').first.is_checked()
    page.locator('.tool-reset').click()
    pw.expect(nums.last).to_have_value('252')
    pw.expect(nums.first).to_have_value('0')
    pw.expect(page.locator('select').first).to_have_value('')
    assert not calls and not page.errors


@pytest.mark.parametrize('floating', [False, True])
def test_copy_only_valid_calculations(hub, page, floating):
    app, _ = hub
    if floating:
        page.goto(app.srv.url('#/', popout='calculator', mode='compact'))
    else:
        go(page, app, '#/tools/calculator')
    page.locator('.calc-key').first.wait_for()
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {configurable:true,
        value:{writeText:async text => {window.copied=text;}}})""")
    result = page.locator('.calc-copy-result')
    expression = page.locator('.calc-copy-expression')
    page.keyboard.type('1234+')
    assert result.is_disabled() and expression.is_disabled()
    page.keyboard.type('5=')
    result.click()
    assert page.evaluate('window.copied') == '1239'
    expression.click()
    assert page.evaluate('window.copied') == '1234 + 5 = 1239'
    page.locator('.calc-save').click()
    if floating:
        page.locator('.calc-saved[open]').wait_for()
    page.locator('.calc-recall').first.click()
    assert expression.is_disabled() and result.is_enabled()
    page.evaluate("() => { navigator.clipboard.writeText = async () => { throw Error('blocked'); }; }")
    result.click()
    page.get_by_text('Couldn’t copy to the clipboard.').wait_for()
    page.keyboard.type('/0=')
    assert result.is_disabled() and expression.is_disabled()
    assert not page.errors


def test_hide_completed_is_view_only_and_follows_progress(story, page):
    run, steps = create_hoenn(story)
    def state():
        return story.ctx.guides.state(run['id'], 'hoenn')

    go(page, story, '#/guides/storyline')
    page.locator('.step.current').wait_for()
    pop = page.context.new_page()
    try:
        pop.goto(story.srv.url('', popout='storyline', mode='standard'))
        pop.locator('.step.current').wait_for()
        before = state()
        counts = page.locator('.chapter-btn .pc').all_inner_texts()
        assert page.locator('.step.done').count() and pop.locator('.step.done').count()
        page.locator('.story-hide-done').check()
        pw.expect(page.locator('.step.done')).to_have_count(0)
        assert page.locator('.chapter-btn .pc').all_inner_texts() == counts
        page.locator('.chapter-btn.complete').first.click()
        pw.expect(page.locator('.story-steps .empty')).to_contain_text('complete')
        page.locator('.story-controls button').first.click()
        pw.expect(page.locator('.step.current')).to_have_attribute('data-step', before['active_step_id'])
        pop.locator('[data-story-control=eye]').click()
        pw.expect(pop.locator('.step.done')).to_have_count(0)
        assert state() == before
        expected = next(s['id'] for s in steps if s['id'] not in before['done'] + [before['active_step_id']])
        pop.locator('.step.current input').check()
        pw.expect(page.locator('.step.current')).to_have_attribute('data-step', expected)
        pw.expect(pop.locator('.story-pop-scroll')).to_have_attribute('data-objective', expected)
        assert state()['active_step_id'] == expected
        for view in (page, pop):
            pw.expect(view.locator('.step.done')).to_have_count(0)
        pop.locator('[data-story-control=eye]').click()
        pw.expect(pop.locator('.step.done')).to_have_count(1)
        assert page.locator('.story-hide-done').is_checked()
    finally:
        pop.close()


@pytest.mark.parametrize('mode', ['compact', 'standard', 'expanded'])
def test_completed_story_keeps_records_and_jump(story, page, mode):
    run, steps = create_hoenn(story)
    guides = story.ctx.guides
    guides.set_steps(run['id'], [s['id'] for s in steps], True)
    before = guides.state(run['id'], 'hoenn')
    page.goto(story.srv.url('', popout='storyline', mode=mode))
    page.locator('.step.current.done').wait_for()
    page.locator('[data-story-control=eye]').click()
    pw.expect(page.locator('.story-complete')).to_contain_text('complete')
    pw.expect(page.locator('.pop-step')).to_have_count(0)
    page.locator('[data-story-control=target]').click()
    pw.expect(page.locator('.step.current.done')).to_be_visible()
    assert guides.state(run['id'], 'hoenn') == before


def test_window_local_calculator_drafts(hub, page):
    app, _ = hub
    go(page, app, '#/tools/catch')
    page.locator('.catch-presets button[value="10"]').click()
    other = page.context.new_page()
    try:
        go(other, app, '#/tools/catch')
        pw.expect(other.locator('input[type=range]')).to_have_value('100')
        other.locator('.catch-presets button[value="50"]').click()
        navigate(page, 'stats')
        page.locator('.iv-grid').first.wait_for()
        navigate(page, 'catch')
        pw.expect(page.locator('input[type=range]')).to_have_value('10')
        page.locator('.tool-reset').click()
        pw.expect(other.locator('input[type=range]')).to_have_value('50')
    finally:
        other.close()
