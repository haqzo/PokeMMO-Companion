import pytest
from companion.settings import validate,SettingsError

def test_workspace_layout_validation():
    row={"tool":"pokedex","mode":"standard","route":"#/species/25"}
    assert validate("window.workspace.layout",{"tools":[row],"dock":"AAAA","collapsed":False})["tools"]==[row]
    for bad in [{"tools":[row,row]},{"tools":[dict(row,tool="invalid")]},{"tools":[dict(row,route="https://example.com")]},{"dock":"invalid!"}]:
        with pytest.raises(SettingsError):
            validate("window.workspace.layout",bad)
    assert validate("app.workspace_mode","workspace")=="workspace"
    assert validate("window.workspace.window_opacity",10)==40


def test_workspace_toolbar_validation():
    assert validate("window.workspace.toolbar", ["calculator", "pokedex"]) == ["calculator", "pokedex"]
    assert validate("window.workspace.toolbar", []) == []
    for bad in (["pokedex", "pokedex"], ["invalid"], [{}], "pokedex", None):
        with pytest.raises(SettingsError):
            validate("window.workspace.toolbar", bad)


def test_saved_calculation_validation():
    row={"id":"abcdef123456","expression":"2 + 3 =","result":"5"}
    assert validate("calculator.saved",[row])==[row]
    for bad in ([row,row],[dict(row,result="NaN")],[dict(row,expression="<script>")],[dict(row,id="bad")]):
        with pytest.raises(SettingsError):
            validate("calculator.saved",bad)
    assert validate("window.workspace.adaptive_size",False) is False


def test_unified_workspace_and_toast_preferences():
    from companion.settings import DEFAULTS
    assert DEFAULTS["app.workspace_mode"]=="both"
    assert DEFAULTS["window.workspace.window_opacity"]==95
    assert DEFAULTS["notify.toast_screen"]=="workspace"
    assert validate("notify.toast_style","detailed")=="detailed"
    assert validate("notify.toast_art",False) is False
    for key in ("notify.toast_style","notify.toast_screen"):
        with pytest.raises(SettingsError):
            validate(key,"invalid")


def test_live_activity_presentation():
    from companion.settings import DEFAULTS
    assert DEFAULTS["notify.live_presentation"] == "workspace"
    assert validate("notify.live_presentation", "standalone") == "standalone"
    with pytest.raises(SettingsError):
        validate("notify.live_presentation", "invalid")


def test_island_appearance_preferences():
    from companion.settings import DEFAULTS
    assert DEFAULTS["window.workspace.rounded"] is True
    assert DEFAULTS["window.workspace.launcher_width"] == 430
    assert validate("window.workspace.launcher_width", 620) == 620
    assert validate("window.workspace.timer_activity", False) is False
    with pytest.raises(SettingsError):
        validate("window.workspace.launcher_width", 100)
