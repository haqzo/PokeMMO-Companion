"""Responsive six-member Team Builder regression."""
import pytest
from tests.ui.test_ui_flows import app, browser, data_dir, go, page  # noqa: F401

pytestmark = pytest.mark.ui

@pytest.mark.parametrize("width,expected", [(1280, [3,3]), (2000, [6])])
def test_team_editor_balanced_rows(app, page, width, expected):
    page.set_viewport_size({"width":width,"height":900})
    go(page,app,"#/tools/team")
    slots=page.locator(".team-slots-balanced > .team-slot")
    slots.first.wait_for()
    assert slots.count()==6
    rows=slots.evaluate_all("""els => { const rows={}; for(const e of els){const y=Math.round(e.getBoundingClientRect().top);rows[y]=(rows[y]||0)+1;}return Object.values(rows); }""")
    assert rows==expected
