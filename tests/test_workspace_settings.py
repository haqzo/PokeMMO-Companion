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
