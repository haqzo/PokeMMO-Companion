"""Starting window sizes per popout tool and display mode (logical px).

These are presets, not locks: switching mode resizes once (unless the user turned on
"keep my size"); afterwards the window is freely resizable and the custom size is
remembered per tool and mode (settings key window.<tool>.sizes).
"""
PRESETS: dict[str, dict[str, tuple[int, int]]] = {
    "pokedex":     {"compact": (320, 440), "standard": (460, 600), "expanded": (700, 720)},
    "storyline":   {"compact": (340, 190), "standard": (380, 460), "expanded": (460, 640)},
    "phenomena":   {"compact": (340, 380), "standard": (420, 520), "expanded": (660, 680)},
    "reports":     {"compact": (340, 230), "standard": (400, 480), "expanded": (560, 640)},
    "typechart":   {"compact": (360, 440), "standard": (600, 600), "expanded": (780, 740)},
    "breeding":    {"compact": (380, 440), "standard": (520, 660), "expanded": (920, 700)},
    "legendaries": {"compact": (320, 280), "standard": (420, 440), "expanded": (600, 640)},
    "cave":        {"compact": (320, 260), "standard": (420, 440), "expanded": (600, 660)},
    "natures":     {"compact": (300, 400), "standard": (380, 540), "expanded": (460, 660)},
    # connected tools (accuracy + foundations pass)
    "notes":       {"compact": (300, 320), "standard": (420, 520), "expanded": (780, 620)},
    "items":       {"compact": (320, 440), "standard": (460, 600), "expanded": (760, 680)},
    "market":      {"compact": (340, 380), "standard": (430, 460), "expanded": (620, 620)},
    "showcase":    {"compact": (300, 260), "standard": (520, 420), "expanded": (820, 560)},
    "customguide": {"compact": (320, 240), "standard": (400, 520), "expanded": (520, 700)},
    "locations":   {"compact": (330, 440), "standard": (480, 620), "expanded": (820, 700)},
    "timers":      {"compact": (260, 300), "standard": (360, 480), "expanded": (560, 640)},
    "box":         {"compact": (320, 420), "standard": (480, 600), "expanded": (820, 700)},
    "calculator":  {"compact": (240, 330), "standard": (300, 420), "expanded": (380, 520)},
    "events": {"compact": (380, 220), "standard": (430, 290), "expanded": (600, 440)},
}


def preset(tool: str, mode: str) -> tuple[int, int]:
    return PRESETS.get(tool, PRESETS["natures"]).get(mode, (400, 500))


def target_size(tool: str, mode: str, sizes: dict | None) -> tuple[int, int]:
    """Custom size for this mode if the user resized it before, otherwise the preset."""
    g = (sizes or {}).get(mode)
    if isinstance(g, dict) and "w" in g and "h" in g:
        return int(g["w"]), int(g["h"])
    return preset(tool, mode)


def clamp(w: int, h: int, avail_w: int, avail_h: int, margin: int = 24) -> tuple[int, int]:
    return max(220, min(w, avail_w - margin)), max(160, min(h, avail_h - margin))


# Natural outer dimensions for single-tool workspaces, including launcher.
WORKSPACE_STANDARD = {
    "pokedex": (460, 560), "storyline": (430, 390),
    "phenomena": (430, 440), "reports": (430, 290),
    "typechart": (560, 510), "breeding": (520, 610),
    "legendaries": (430, 330), "cave": (430, 220),
    "natures": (430, 460), "notes": (430, 560),
    "items": (460, 530), "market": (430, 460), "showcase": (380, 180),
    "customguide": (430, 380), "locations": (480, 540),
    "timers": (430, 264), "box": (430, 340),
    "calculator": (390, 568), "events": (430, 420),
}


def workspace_size(tool: str, mode: str, sizes: dict | None = None,
                   timer_count: int = 0, available: tuple[int, int] | None = None) -> tuple[int, int]:
    """Resolve a one-time opening size; explicit user sizes take precedence."""
    mode = mode if mode in ("compact", "standard", "expanded") else "standard"
    custom = (sizes or {}).get(mode)
    if isinstance(custom, dict) and "w" in custom and "h" in custom:
        w, h = target_size(tool, mode, sizes)
    elif tool == "timers" and mode != "expanded":
        w, h = 430, min(520, max(260, 200 + 64 * max(0, timer_count)))
    elif tool == "showcase":
        w, h = {"compact": (380, 180), "standard": (380, 180), "expanded": (500, 220)}[mode]
    elif mode == "standard":
        w, h = WORKSPACE_STANDARD.get(tool, (430, 500))
    else:
        w, h = preset(tool, mode)
    w, h = max(380, w), max(180, h)
    if available:
        w, h = min(w, max(310, available[0])), min(h, max(180, available[1]))
    return w, h


# Independent panel footprints, in native logical pixels, including compact
# panel chrome but NOT the launcher. Each tool has its own deliberately
# selected small/medium/large dimensions. Content mode is independent.
PANEL_SIZES = {
    "pokedex": ((380,460),(440,500),(620,700)),
    "storyline": ((380,280),(390,320),(560,500)),
    "phenomena": ((380,360),(400,430),(560,560)),
    "reports": ((380,250),(390,280),(560,500)),
    "typechart": ((480,480),(560,560),(760,720)),
    "breeding": ((460,500),(500,560),(760,760)),
    "legendaries": ((380,250),(430,290),(520,360)),
    "cave": ((340,180),(430,220),(520,290)),
    "natures": ((380,380),(400,420),(540,600)),
    "notes": ((380,400),(390,420),(640,680)),
    "items": ((380,440),(440,490),(620,700)),
    "market": ((380,360),(430,460),(620,620)),
    "showcase": ((320,140),(380,180),(520,240)),
    "customguide": ((380,300),(390,310),(560,520)),
    "locations": ((400,440),(440,480),(680,700)),
    "timers": ((380,230),(430,300),(520,420)),
    "box": ((380,300),(400,340),(620,620)),
    "calculator": ((340,460),(390,550),(460,640)),
    "events": ((380,300),(430,420),(560,540)),
}


def fixed_panel_size(tool: str, size: str, available: tuple[int,int] | None = None) -> tuple[int,int]:
    """Fixed footprint; clamp only for display constraints, never content ticks."""
    index={"small":0,"medium":1,"large":2}.get(size,1)
    w,h=PANEL_SIZES.get(tool,PANEL_SIZES["notes"])[index]
    if available:
        w=min(w,max(220,available[0]-16))
        h=min(h,max(120,available[1]-16))
    return w,h
