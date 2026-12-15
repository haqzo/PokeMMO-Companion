"""Window placement helpers without Qt, so they can be tested anywhere (2026-11-24)."""
from __future__ import annotations

Rect = tuple[int, int, int, int]   # x, y, width, height (logical pixels)
TITLE_H = 32                       # the strip that must stay grabbable


def _overlap(a: Rect, b: Rect) -> int:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def fit_window(win: Rect, screens: list[Rect], min_visible: int = 120) -> Rect:
    """Keep a window usable: its title bar must lie on a screen with at least `min_visible` px showing, and it may
    not be larger than that screen's available area. A window already fine is returned unchanged."""
    x, y, w, h = win
    if not screens:
        return win
    title = (x, y, w, TITLE_H)
    best = max(screens, key=lambda s: (_overlap(title, s), _overlap(win, s)))
    if _overlap(title, best) == 0:        # title bar on no screen at all: use the primary (first) screen
        best = screens[0]
    sx, sy, sw, sh = best
    w2, h2 = min(w, sw), min(h, sh)
    visible_w = min(x + w2, sx + sw) - max(x, sx)
    ok = sy <= y <= sy + sh - TITLE_H and visible_w >= min(min_visible, w2) and (w2, h2) == (w, h)
    if ok:
        return win
    nx = min(max(x, sx), sx + sw - w2)
    ny = min(max(y, sy), sy + sh - h2)
    return (nx, ny, w2, h2)


def resize_panel_rect(win: Rect, delta: tuple[int, int], edges: tuple[bool, bool, bool, bool],
                      minimum: tuple[int, int], maximum: tuple[int, int]) -> Rect:
    """Resize selected edges while keeping the opposite edge anchored (logical pixels)."""
    x, y, w, h = win
    dx, dy = delta
    left, top, right, bottom = edges
    nw = max(minimum[0], min(maximum[0], w + (dx if right else -dx if left else 0)))
    nh = max(minimum[1], min(maximum[1], h + (dy if bottom else -dy if top else 0)))
    return x + (w - nw if left else 0), y + (h - nh if top else 0), nw, nh


def anchored_tool(anchor: Rect, size: tuple[int, int], screen: Rect,
                  occupied: list[Rect] | None = None, gap: int = 8,
                  orientation: str = "horizontal") -> Rect:
    """Place a new independent tool near its launcher without joining it.
    Horizontal prefers below then above; vertical prefers the roomier side.
    Try adjacent positions to avoid existing tools.
    On a crowded screen prefer a usable window over hiding or clipping content.
    """
    ax, ay, aw, ah = anchor
    sx, sy, sw, sh = screen
    w, h = min(size[0], sw), min(size[1], sh)
    others = occupied or []
    clamp_x = lambda x: min(max(x, sx), sx + sw - w)
    clamp_y = lambda y: min(max(y, sy), sy + sh - h)
    candidates = []
    if orientation == "vertical":
        ys = [ay, ay + ah - h]
        for ox, oy, ow, oh in others:
            ys.extend((oy + oh + gap, oy - h - gap))
        sides = (ax + aw + gap, ax - w - gap)
        if ax - sx > sx + sw - ax - aw:
            sides = sides[::-1]
        # Try the adjacent inward column first, top/bottom alignment, then a
        # neighboring inward column before crossing the toolbar. This keeps a
        # vertical workflow visually grouped when there is room on that side.
        for x in sides:
            rightward=x>=ax+aw
            xs=[x]
            for ox,oy,ow,oh in others:
                if rightward and ox>=ax+aw:
                    xs.append(ox+ow+gap)
                elif not rightward and ox+ow<=ax:
                    xs.append(ox-w-gap)
            for xx in sorted(set(xs),key=lambda xx:abs(xx-x)):
                for y in ys:
                    candidates.append((clamp_x(xx), clamp_y(y), w, h))
    else:
        xs = [ax, ax + aw - w]
        for ox, oy, ow, oh in others:
            xs.extend((ox + ow + gap, ox - w - gap))
        for y in (ay + ah + gap, ay - h - gap):
            for x in xs:
                candidates.append((clamp_x(x), clamp_y(y), w, h))
    return min(candidates, key=lambda r: (
        _overlap(r, anchor), sum(_overlap(r, other) for other in others),
        candidates.index(r)))


def hover_label_rect(button: Rect, toolbar: Rect, size: tuple[int,int], screen: Rect, vertical: bool) -> Rect:
    """One passive button extension; keep the launcher and other windows fixed."""
    bx,by,bw,bh=button
    tx,ty,tw,th=toolbar
    sx,sy,sw,sh=screen
    w,h=min(size[0],sw),min(size[1],sh)
    if vertical:
        right=tx+tw
        left=tx-w
        x=right if right+w<=sx+sw or sx+sw-right>=tx-sx else left
        y=by+(bh-h)//2
    else:
        # Narrow horizontal bars cannot always fit a translated label inline.
        # Attach the fallback directly beneath/above its own button.
        x=bx
        below=ty+th
        above=ty-h
        y=below if below+h<=sy+sh or sy+sh-below>=ty-sy else above
    return (min(max(x,sx),sx+sw-w),min(max(y,sy),sy+sh-h),w,h)
