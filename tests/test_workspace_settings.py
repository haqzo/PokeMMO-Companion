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
    assert DEFAULTS["window.workspace.window_opacity"]==88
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
    assert DEFAULTS["window.workspace.launcher_width"] == 960
    assert validate("window.workspace.launcher_width", 620) == 620
    assert validate("window.workspace.timer_activity", False) is False
    assert validate("window.workspace.launcher_width", 100) == 380
    assert validate("window.workspace.launcher_width", 1000) == 1000
    assert validate("window.workspace.launcher_width", 1600) == 1400
    assert validate("window.workspace.toolbar_scale", 200) == 150



def test_natural_workspace_sizes():
    from companion.data.window_presets import PRESETS, WORKSPACE_STANDARD, workspace_size
    assert set(WORKSPACE_STANDARD) == set(PRESETS)
    assert workspace_size("timers","standard",timer_count=1) == (430,264)
    assert workspace_size("timers","standard",timer_count=20) == (430,520)
    assert workspace_size("timers","expanded") == PRESETS["timers"]["expanded"]
    assert workspace_size("calculator","standard") == (390,568)
    assert workspace_size("cave","standard") == (430,220)
    assert workspace_size("showcase","standard") == (380,180)
    assert workspace_size("notes","standard",{"standard":{"w":510,"h":400}}) == (510,400)
    assert workspace_size("breeding","expanded",available=(800,600)) == (800,600)
    for tool in PRESETS:
        for mode in ("compact","standard","expanded"):
            w,h=workspace_size(tool,mode)
            assert w>=380 and h>=180



def test_workspace_pages_validation():
    p={"id":"abcdef123456","name":"Hunting","size":{"w":430,"h":264},"layout":{"tools":[],"collapsed":True}}
    value={"active":p["id"],"pages":[p]}
    assert validate("window.workspace.pages",value)["pages"][0]["name"]=="Hunting"
    for bad in ({"active":"missing","pages":[p]}, {"active":p["id"],"pages":[p,p]}, {"active":p["id"],"pages":[]},
                {"active":p["id"],"pages":[dict(p,size={"w":"bad","h":300})]}):
        with pytest.raises(SettingsError):
            validate("window.workspace.pages",bad)


def test_workspace_glass_preference():
    from companion.settings import DEFAULTS
    assert DEFAULTS['window.workspace.glass'] is True
    assert validate('window.workspace.glass',False) is False


def test_workspace_showcase_appearance():
    from companion.settings import DEFAULTS
    from companion.data.window_presets import workspace_size
    assert DEFAULTS["window.showcase.bg_opacity"] == 50
    assert DEFAULTS["window.showcase.sprite_variant"] == "recorded"
    assert validate("window.showcase.sprite_variant","shiny") == "shiny"
    with pytest.raises(SettingsError):
        validate("window.showcase.sprite_variant","invalid")
    assert workspace_size("showcase","standard") == (380,180)


def test_separate_presentation_and_geometry():
    from companion.settings import DEFAULTS
    assert DEFAULTS["window.workspace.separate_tools"] is True
    assert validate("window.workspace.separate_tools", True) is True
    row={"tool":"timers","mode":"standard","route":"#/","floating":{"x":-250,"y":12,"w":430,"h":224}}
    assert validate("window.workspace.layout",{"tools":[row]})["tools"]==[row]
    with pytest.raises(SettingsError):
        validate("window.workspace.layout",{"tools":[dict(row,floating={"x":"bad"})]})


def test_separate_window_placement():
    from companion.shell.geometry import anchored_tool
    screen=(0,0,1920,1080)
    assert anchored_tool((100,100,430,34),(430,250),screen)==(100,142,430,250)
    assert anchored_tool((100,1000,430,34),(430,250),screen)==(100,742,430,250)
    a=anchored_tool((100,100,430,34),(430,250),screen,[(100,142,430,250)])
    assert a!=(100,142,430,250)
    assert 0<=a[0]<=1490 and 0<=a[1]<=830
    assert anchored_tool((-1600,100,430,34),(430,250),(-1920,0,1920,1080))==(-1600,142,430,250)


def test_fixed_panel_size_presets():
    from companion.data.window_presets import PANEL_SIZES, PRESETS, fixed_panel_size
    from companion.settings import DEFAULTS
    assert set(PANEL_SIZES)==set(PRESETS)
    assert DEFAULTS["window.workspace.panel_size"]=="medium"
    for tool in PRESETS:
        assert DEFAULTS[f"window.{tool}.panel_size"]=="inherit"
        sizes=[fixed_panel_size(tool,x) for x in ("small","medium","large")]
        assert sizes[0][0]<=sizes[1][0]<=sizes[2][0]
        assert sizes[0][1]<=sizes[1][1]<=sizes[2][1]
    assert validate("window.calculator.panel_size","large")=="large"
    with pytest.raises(SettingsError):
        validate("window.workspace.panel_size","inherit")
    assert fixed_panel_size("typechart","large",(640,480))==(624,464)
    assert fixed_panel_size("typechart","medium")==(560,560)


def test_toolbar_preview_preferences():
    from companion.settings import DEFAULTS
    for tool in ("legendaries","cave"):
        assert DEFAULTS[f"window.{tool}.toolbar_action"]=="preview"
    for tool in ("timers","events","reports"):
        assert DEFAULTS[f"window.{tool}.toolbar_action"]=="widget"
    assert validate("window.legendaries.toolbar_action","widget")=="widget"
    with pytest.raises(SettingsError):
        validate("window.legendaries.toolbar_action","other")


def test_toolbar_orientation_and_side_placement():
    from companion.settings import DEFAULTS
    from companion.shell.geometry import anchored_tool, _overlap
    assert DEFAULTS["window.workspace.orientation"] == "horizontal"
    assert DEFAULTS["window.workspace.toolbar_labels"] == "icons"
    assert validate("window.workspace.toolbar_labels","full") == "full"
    assert validate("window.workspace.toolbar_labels","hover") == "hover"
    with pytest.raises(ValueError):
        validate("window.workspace.toolbar_labels","unexpected")
    assert validate("window.workspace.orientation","vertical") == "vertical"
    with pytest.raises(SettingsError):
        validate("window.workspace.orientation","diagonal")
    assert validate("window.workspace.launcher_height",100) == 280
    assert validate("window.workspace.launcher_height",900) == 760
    screen=(0,0,1600,1000)
    left=(10,20,176,430)
    right=(1414,20,176,430)
    assert anchored_tool(left,(400,300),screen,orientation="vertical") == (194,20,400,300)
    assert anchored_tool(right,(400,300),screen,orientation="vertical") == (1006,20,400,300)
    first=anchored_tool(left,(400,300),screen,orientation="vertical")
    second=anchored_tool(left,(400,300),screen,[first],orientation="vertical")
    # A full-height tool may form another inward column before crossing sides.
    anchor=(100,20,44,430)
    one=anchored_tool(anchor,(400,900),screen,orientation="vertical")
    two=anchored_tool(anchor,(400,900),screen,[one],orientation="vertical")
    assert one[0]==152 and two[0]==560 and not _overlap(one,two)
    assert _overlap(first,second)==_overlap(left,second)==0
    assert anchored_tool((-1500,650,176,430),(400,300),(-1600,0,1600,900),orientation="vertical") == (-1316,600,400,300)
    crowded=anchored_tool((0,0,176,280),(400,300),(0,0,300,250),orientation="vertical")
    assert crowded==(0,0,300,250)


def test_hover_label_geometry_keeps_launcher_clear():
    from companion.shell.geometry import hover_label_rect, _overlap
    screen=(0,0,1600,1000)
    for toolbar,button,vertical in (((10,20,44,430),(15,40,30,24),True),((1546,20,44,430),(1551,40,30,24),True),((10,20,430,34),(15,25,24,24),False),((10,960,430,34),(15,965,24,24),False)):
        label=hover_label_rect(button,toolbar,(114,26),screen,vertical)
        assert _overlap(label,toolbar)==0
        assert _overlap(label,screen)==label[2]*label[3]


def test_stage5_adaptive_toolbar_preferences():
    from companion.settings import DEFAULTS
    assert DEFAULTS["window.workspace.follow_panel_width"] is False
    assert DEFAULTS["window.workspace.rail_width"] == 58
    assert validate("window.workspace.rail_width", 200) == 96
    assert validate("window.workspace.rail_width", 1) == 44
    assert validate("window.workspace.rail_label_width", 400) == 260
    assert validate("window.workspace.live_divider", 90) == 85
    assert validate("window.workspace.live_divider", -5) == 0
    assert validate("window.workspace.live_filter", "alpha") == "alpha"
    with pytest.raises(SettingsError):
        validate("window.workspace.live_filter", "invalid")


def test_adaptive_glance_is_opt_in():
    from companion.settings import DEFAULTS
    assert DEFAULTS["window.workspace.live_glance"] is False
    assert validate("window.workspace.live_glance", True) is True
    assert validate("window.workspace.live_glance", False) is False



def test_saved_launcher_width_and_matching_survive_new_defaults(ctx):
    from companion.settings import Settings
    assert ctx.settings.get("window.workspace.launcher_width") == 960
    assert ctx.settings.get("window.workspace.follow_panel_width") is False
    ctx.settings.update({"window.workspace.launcher_width": 430,
                         "window.workspace.follow_panel_width": True})
    reopened = Settings(ctx.settings.storage)
    assert reopened.get("window.workspace.launcher_width") == 430
    assert reopened.get("window.workspace.follow_panel_width") is True
    assert reopened.all()["window.workspace.launcher_width"] == 430
    assert reopened.all()["window.workspace.follow_panel_width"] is True


def test_recommended_width_preserves_legacy_manual_values(ctx):
    from companion.settings import Settings
    settings = Settings(ctx.storage)
    prefix = "window.workspace."
    settings.reset(prefix)
    assert settings.get(prefix + "horizontal_auto_width") is True
    ctx.storage.set_settings({prefix + "launcher_width": 430, prefix + "rail_width": 64})
    assert settings.get(prefix + "horizontal_auto_width") is False
    assert settings.all()[prefix + "vertical_auto_width"] is False
    settings.update({prefix + "horizontal_auto_width": True, prefix + "vertical_auto_width": True})
    assert settings.get(prefix + "launcher_width") == 430
    assert settings.get(prefix + "rail_width") == 64
    settings.update({prefix + "launcher_width": 620})
    assert settings.get(prefix + "horizontal_auto_width") is False
    assert settings.get(prefix + "vertical_auto_width") is True
    settings.update({prefix + "follow_panel_width": True})
    assert settings.get(prefix + "horizontal_auto_width") is False
    settings.update({prefix + "horizontal_auto_width": True})
    assert settings.get(prefix + "follow_panel_width") is False


def test_independent_panel_resize_keeps_opposite_edges_and_bounds():
    from companion.shell.geometry import resize_panel_rect
    rect = (-500, 60, 400, 320)
    minimum, maximum = (380, 280), (700, 600)
    assert resize_panel_rect(rect, (0, 60), (False, False, False, True), minimum, maximum) == (-500, 60, 400, 380)
    assert resize_panel_rect(rect, (-60, 0), (True, False, False, False), minimum, maximum) == (-560, 60, 460, 320)
    assert resize_panel_rect(rect, (0, -50), (False, True, False, False), minimum, maximum) == (-500, 10, 400, 370)
    assert resize_panel_rect(rect, (60, 0), (False, False, True, False), minimum, maximum) == (-500, 60, 460, 320)
    assert resize_panel_rect(rect, (999, 999), (True, True, False, False), minimum, maximum) == (-480, 100, 380, 280)
    assert resize_panel_rect(rect, (999, 999), (False, False, True, True), minimum, maximum) == (-500, 60, 700, 600)


def test_independent_panel_dimensions_validation_and_reset(ctx):
    from companion.settings import DEFAULTS, Settings
    key = "window.storyline.panel_dimensions"
    value = {"preset": "medium", "w": 510, "h": 520}
    assert DEFAULTS[key] == {}
    assert validate(key, value) == value
    assert validate(key, {}) == {}
    for bad in (None, [], {"preset": "medium", "w": True, "h": 520},
                dict(value, w=0), dict(value, h=99999), dict(value, preset="inherit"),
                dict(value, unknown=1)):
        with pytest.raises(SettingsError):
            validate(key, bad)
    ctx.settings.update({key: value})
    assert Settings(ctx.storage).get(key) == value
    ctx.settings.update({"window.workspace.panel_size": "large"})
    assert ctx.settings.get(key) == {}
    ctx.settings.update({"window.storyline.panel_size": "medium", key: value})
    ctx.settings.update({"window.workspace.panel_size": "small"})
    assert ctx.settings.get(key) == value
    ctx.settings.update({"window.storyline.panel_size": "medium"})
    assert ctx.settings.get(key) == {}
