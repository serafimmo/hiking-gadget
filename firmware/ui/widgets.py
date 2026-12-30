# Reusable UI pieces: header, battery, status marks, key hints, rail indicators, pills,
# rolling text.
import framebuf

from ui import gfx, icons
from ui import theme as T
from ui.font import CENTER

RAIL_X = T.RAIL_CX
RAIL_TOP = 2
RAIL_H = 36             # the scrollbar: rows 2..37, the hints start at 41
DOTS_TOP = 10           # the page dots start under the battery of the clock page


def header(fb, title, status=None, x=T.LEFT):
    """Small caps title at the top-left, an optional 6 px status icon flush right.
    x moves the title only (a page pushing in sideways). Returns the first row below."""
    T.S.draw(fb, title, x, T.TOP)
    if status:
        w, _ = icons.size(status)
        icons.draw(fb, status, T.RIGHT - w, T.TOP)
    return T.HEADER_H


def status_icons(fb, x_end, timer_on, sw_on, gap=3):
    """Marks of services running in the background, packed leftwards from x_end with a
    `gap` px space before each. Returns the left edge."""
    x = x_end
    for name, on in (("st_timer", timer_on), ("st_play", sw_on)):
        if on:
            w, _ = icons.size(name)
            x -= w + gap
            icons.draw(fb, name, x, T.TOP)
    return x


BATT_FILL = 7               # inner fill columns of the battery icon


def battery_fill(pct):
    """Fill columns 0..7 for a charge percentage (at least 1 while above zero)."""
    if pct is None:
        return 0
    fill = (pct * BATT_FILL + 50) // 100
    return 1 if pct > 0 and fill == 0 else fill


def battery(fb, x, y, pct, charging=False, low=False, step=0):
    """11x6 battery with a 1 px nub; x, y = top-left. Width 12 including the nub.
    `step` is a counter that ticks once per redraw second (wall seconds), it drives:
    - charging: the fill pours from the real level up to full, one column per step;
    - low: the whole icon blinks (shown on even steps), a 1 px fill alone is invisible."""
    if low and not charging and step & 1:
        return 12
    gfx.rrect(fb, x, y, 11, 6, 1, 1, fill=False)
    fb.fill_rect(x + 11, y + 2, 1, 2, 1)
    fill = battery_fill(pct)
    if charging and fill < BATT_FILL:
        base = max(1, fill)
        fill = base + step % (BATT_FILL - base + 1)
    if fill:
        fb.fill_rect(x + 2, y + 2, fill, 2, 1)
    return 12


def step_hints(fb):
    """While a value is being edited: up / down marks in the rail next to the arrow keys
    (the key column continues the 14 px pitch of the '#' and '*' hints upwards)."""
    for name, cy in (("up", T.HINT_OK_Y + 3 - 28), ("down", T.HINT_OK_Y + 3 - 14)):
        w, h = icons.size(name)
        icons.draw(fb, name, rail_x(w), cy - h // 2)


def rail_x(w):
    """Left column of a mark w px wide on the rail's axis (an even one leans to the edge)."""
    return RAIL_X - (w - 1) // 2


def hints(fb, ok=None, back=None, holds=(False, False), ox=0):
    """Icons next to the '#' and '*' keys (right edge, lower half). Three dots over an icon
    mean "hold the key for more". ox: a page pushing in sideways brings its hints along."""
    for name, y, more in ((ok, T.HINT_OK_Y, holds[0]), (back, T.HINT_BACK_Y, holds[1])):
        if name:
            w, h = icons.size(name)
            y += (7 - h) // 2
            icons.draw(fb, name, rail_x(w) + ox, y)
        if more:
            gfx.dots_h(fb, RAIL_X - 2 + ox, y + T.HOLD_DY, 5, 2)


def page_dots(fb, idx, n, y0=DOTS_TOP):
    """Vertical page indicator in the right rail: dots, current one as a 3x5 pill,
    3 blank rows between all marks (also above and below the pill)."""
    y = y0
    for i in range(n):
        if i == idx:
            gfx.rrect(fb, RAIL_X - 1, y, 3, 5, 1, 1)
            y += 8
        else:
            fb.pixel(RAIL_X, y, 1)
            y += 4


def scrollbar(fb, first, visible, total):
    """List position in the rail, styled like the page dots: dotted track, 3 px thumb.
    first / visible / total may be in any unit: rows jump, pixels make the thumb glide."""
    if total <= visible:
        return
    gfx.dots_v(fb, RAIL_X, RAIL_TOP, RAIL_H, 2)
    th = max(5, RAIL_H * visible // total)
    ty = RAIL_TOP + (RAIL_H - th) * first // max(1, total - visible)
    fb.fill_rect(RAIL_X - 1, ty, 3, th, 0)
    gfx.rrect(fb, RAIL_X - 1, ty, 3, th, 1, 1)


def pill(fb, x, y, w, h, inverted=True):
    """Selection highlight: a filled rounded bar (radius 2)."""
    gfx.rrect(fb, x, y, w, h, 2, 1 if inverted else 0)


def text_in_pill(fb, font, s, x, y, w, h, cap_top, cap_h):
    """Inverted text centred in a pill; cap_top/cap_h are the font's cap rows."""
    pill(fb, x, y, w, h)
    font.draw(fb, s, x + w // 2, y + (h - cap_h) // 2 - cap_top, 0, CENTER)


_ROLL = None                                # scratch for roll_text, allocated on first use
_ROLL_BYTES = 480                           # 4 pages x 120 px: any digit string fits


def _scratch(w, h):
    global _ROLL
    if w * ((h + 7) >> 3) > _ROLL_BYTES:
        return None
    if _ROLL is None:
        _ROLL = bytearray(_ROLL_BYTES)
    tb = framebuf.FrameBuffer(_ROLL, w, h, framebuf.MONO_VLSB)
    tb.fill(0)
    return tb


def roll_text(fb, font, old, new, x_old, x_new, y, e, down=False):
    """Draw `new` (top-left x_new, y) as it replaces `old` (drawn at x_old): what differs rolls
    vertically inside its own slot, so nothing spills over the neighbours. e is eased permille,
    0 shows old, 1000 new. Rolling up means forward (counting on), down means back (reset).
    Equal layouts roll glyph by glyph (only the changed digits move); otherwise both strings
    roll as a whole inside the span they cover."""
    h = font.height
    if e >= 1000 or (old == new and x_old == x_new):
        font.draw(fb, new, x_new, y)
        return
    travel = h + h // 4                     # a short blank gap between the outgoing and the new
    d = travel * e // 1000
    oy, ny = (d, d - travel) if down else (-d, travel - d)
    same = x_old == x_new and len(old) == len(new)
    if same:
        for a, b in zip(old, new):
            if font.width(a) != font.width(b):
                same = False
                break
    if same:
        x = x_new
        for a, b in zip(old, new):
            w = font.width(b)
            tb = None if a == b else _scratch(w, h)
            if tb is None:
                font.draw(fb, b, x, y)
            else:
                font.draw(tb, a, 0, oy)
                font.draw(tb, b, 0, ny)
                fb.blit(tb, x, y, 0)
            x += w + font.spacing
        return
    x0 = min(x_old, x_new)
    tb = _scratch(max(x_old + font.width(old), x_new + font.width(new)) - x0, h)
    if tb is None:
        font.draw(fb, new, x_new, y)
        return
    font.draw(tb, old, x_old - x0, oy)
    font.draw(tb, new, x_new - x0, ny)
    fb.blit(tb, x0, y, 0)
