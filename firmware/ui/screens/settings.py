# Settings: a carousel page that turns into a list on '#'. In the list UP/DOWN move,
# '#' edits (or runs an action), '*' goes back. While editing UP/DOWN change the value,
# '#' keeps it, '*' restores the old one. Changes preview live and are saved on exit.
#
# Motion (ui/motion.py), drawing only: values change at once, keys are never held back.
# - '#' on the cover: the selection pill grows in from the left; '*' draws it back.
# - UP/DOWN in the list: the pill glides to the next row; at the edge the rows glide by one
#   under a resting pill and the scrollbar thumb follows. Autorepeat retargets from where
#   things are, so fast repeats never pile up lag. A wrap-around jumps the list.
# - Editing: a new value rolls in like a drum, in the direction of the key (UP = up the
#   scale: the old value leaves downwards); brightness cells fill or drain instead.
#   '*' rolls the restored value back in.
# - The header names the group of the selected row; a new name rolls in the way the list moves.
# The pill is a lens: a small buffer with the pill and the inverted text, blitted over the
# rows, so whatever passes under it (rows, a rolling value) is clipped to its edges.
import framebuf

from core import zones
from core.buttons import BACK, DOWN, EV_DOWN, EV_PRESS, EV_REPEAT, OK, UP
from core.settings import SPEC
from ui import gfx, i18n, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.base import Screen

# label (key of the text table), settings key or action id, kind ("set" | "num" | "act"), step.
# Listed by group: the header names the group of the selected row.
GROUPS = (
    ("g_place", (
        ("s_phone", "phone", "act", 0),
        ("s_tz", "tz", "set", 0),
        ("s_ntp", "ntp", "act", 0))),
    ("g_screen", (
        ("s_bright", "bright", "set", 0),
        ("s_screen_s", "screen_s", "set", 0),
        ("s_lang", "lang", "set", 0))),
    ("g_sensors", (
        ("s_calibrate", "calibrate", "act", 0),
        ("s_decl", "decl", "num", 5),
        ("s_t_off", "t_off", "num", 1),
        ("s_heat_min", "heat_min", "set", 0))),
    ("g_system", (
        ("s_vibro", "vibro", "set", 0),
        ("s_deep_min", "deep_min", "set", 0),
        ("s_dev", "dev", "set", 0),
        ("s_info", "info", "act", 0),
        ("s_off", "off", "act", 0))),
)
ITEMS = tuple([it for _, items in GROUPS for it in items])
GROUP_OF = tuple([g for g, items in GROUPS for _ in items])      # header key of every row
ROWS = 4
ROW_H = 13
TOP = 10            # rows 10..61: text caps y+3..y+9, 3 blank rows above and below
END = TOP + ROWS * ROW_H    # first row below the list (62)
PILL_X = T.LEFT     # selection bar x 1..116, the width of the content
PILL_W = T.RIGHT - T.LEFT
PAD = 3             # text inset inside the bar, both sides
LAB_X = PILL_X + PAD
VAL_X = PILL_X + PILL_W - PAD
LEV_W = 22          # brightness: four 4x5 cells 2 px apart; ink ends where text ink ends

COVER, LIST, EDIT = 0, 1, 2


def options(key):
    if key == "tz":
        return [z[0] for z in zones.ZONES]
    for k, _, allowed in SPEC:
        if k == key:
            return list(allowed)
    return []


def label(item):
    return tr(item[0]) if item[0] else ""


def fmt(key, v):
    if key == "tz":
        return i18n.city(zones.find(v))
    if key == "lang":
        return i18n.lang_name(v)
    if key == "screen_s":
        return tr("n_s") % v if v < 60 else tr("n_min") % (v // 60)
    if key == "bright":
        return None                    # drawn as level bars
    if key == "deep_min":
        return tr("off") if not v else (tr("n_h") % (v // 60) if v >= 60 else tr("n_min") % v)
    if key == "heat_min":
        return tr("off") if not v else tr("n_min") % v
    if key in ("t_off", "decl"):
        return T.signed1(v) + "°"
    if key in ("vibro", "dev"):
        return tr("on") if v else tr("off")
    return ""


def fmt_long(key, v):
    """Value text while editing (room for the city together with its offset)."""
    if key == "tz":
        z = zones.find(v)
        name, off = i18n.city(z), i18n.zone_label(z)
        return "%s %s" % (name, off) if name != off else name
    return fmt(key, v)


def rank(key, v):
    """Position of a value on its scale (what UP increases)."""
    if key in ("t_off", "decl"):
        return v
    opts = options(key)
    return opts.index(v) if v in opts else 0


class SettingsScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.mode = COVER
        self.sel = 0
        self.first = 0
        self.old = None
        self._pbuf = bytearray(PILL_W * ((ROW_H + 7) >> 3))
        self._pfb = framebuf.FrameBuffer(self._pbuf, PILL_W, ROW_H, framebuf.MONO_VLSB)
        self._still()

    def _still(self):
        self._glide = None      # (t0, from y): the pill moving between rows, screen y
        self._slide = None      # (t0, from px): the rows gliding by one, list offset in px
        self._wipe = None       # (t0, from w, to w): the pill growing in / drawing back
        self._roll = None       # (t0, dir, key, old value): a value rolling in the pill
        self._lev = None        # (t0, old level): brightness cells filling / draining
        self._head = None       # (t0, old key, dir): the header changing its name

    @property
    def captures_nav(self):
        return self.mode != COVER

    def enter(self, now):
        self.mode = COVER
        self.sel = self.first = 0
        self._still()

    def leave(self, now):
        self._close()

    def _close(self):
        if self.mode == EDIT:
            self._set(ITEMS[self.sel][1], self.old)
        self.mode = COVER
        self._still()
        self.app.settings_changed(flush=True)

    def screen_wake(self):
        """Display came back after a timeout: start from the cover again."""
        if self.mode != COVER:
            self._close()

    def _set(self, key, v):
        self.app.settings.set(key, v)
        self.app.settings_changed(flush=False)

    # --- where things are drawn right now ----------------------------------------------
    def _pill_y(self, now):
        to = TOP + (self.sel - self.first) * ROW_H
        g = self._glide
        return to if g is None else M.tween(now, g[0], M.FAST, g[1], to)

    def _offset(self, now):
        to = self.first * ROW_H
        s = self._slide
        return to if s is None else M.tween(now, s[0], M.FAST, s[1], to)

    def _title(self):
        return "settings" if self.mode == COVER else GROUP_OF[self.sel]

    def _pill_w(self, now):
        wp = self._wipe
        if wp is None:
            return 0 if self.mode == COVER else PILL_W
        t0, a, b = wp
        if b:
            return M.tween(now, t0, M.BASE, a, b)
        return M.tween(now, t0, M.FAST, a, b, M.ease_in)

    def interval(self, now):
        for an, dur in ((self._glide, M.FAST), (self._slide, M.FAST), (self._roll, M.FAST),
                        (self._lev, M.FAST), (self._head, M.FAST)):
            if an is not None and M.active(now, an[0], dur):
                return M.FRAME_MS
        wp = self._wipe
        if wp is not None and M.active(now, wp[0], M.BASE if wp[2] else M.FAST):
            return M.FRAME_MS
        return 0

    # --- keys ----------------------------------------------------------------------------
    def on_key(self, kind, key, now):
        if self.mode == COVER:
            if kind == EV_PRESS and key == OK:
                self._wipe = (now, self._pill_w(now), PILL_W)
                self._glide = self._roll = self._lev = None
                self.mode = LIST
                self._head = (now, "settings", 1)
                return True
            return False
        item = ITEMS[self.sel]
        nav = kind in (EV_DOWN, EV_REPEAT) and key in (UP, DOWN)
        if self.mode == LIST:
            if nav:
                self._move(1 if key == DOWN else -1, now)
                return True
            if kind == EV_PRESS and key == OK:
                if item[2] == "act":
                    self.app.settings_action(item[1], now)
                else:
                    self.old = self.app.settings.get(item[1])
                    self.mode = EDIT
                    self._roll = self._lev = None
                return True
            if kind == EV_PRESS and key == BACK:
                w, name = self._pill_w(now), self._title()
                self._close()
                self._wipe = (now, w, 0)
                self._head = (now, name, -1)
                return True
            return True                 # swallow everything else while the list is open
        # EDIT
        if nav:
            self._step(item, 1 if key == UP else -1, now)
            return True
        if kind == EV_PRESS and key == OK:
            self.mode = LIST
            self._roll = self._lev = None
            if item[1] == "tz" and self.app.settings.get("tz") != self.old:
                self._set("geo", None)      # an exact place set by phone was near the old city
            self.app.settings_changed(flush=True)
            return True
        if kind == EV_PRESS and key == BACK:
            k = item[1]
            v = self.app.settings.get(k)
            self._set(k, self.old)
            self.mode = LIST
            self._lev = None
            self._roll = None if v == self.old else \
                (now, 1 if rank(k, self.old) > rank(k, v) else -1, k, v)
            return True
        return True

    def _move(self, d, now):
        y = self._pill_y(now)
        px = self._offset(now)
        first = self.first
        name = self._title()
        self.sel = (self.sel + d) % len(ITEMS)
        if self.sel < self.first:
            self.first = self.sel
        elif self.sel >= self.first + ROWS:
            self.first = self.sel - ROWS + 1
        self._glide = (now, y)
        if self._title() != name:
            self._head = (now, name, d)
        if abs(self.first - first) == 1:
            self._slide = (now, px)
        elif self.first != first:
            self._slide = None          # wrapped around: the list jumps, the pill glides

    def _step(self, item, d, now):
        key = item[1]
        v = self.app.settings.get(key)
        if item[2] == "num":
            lo, hi = [a for k, _, a in SPEC if k == key][0]
            new = max(lo, min(hi, v + d * item[3]))
        else:
            opts = options(key)
            i = opts.index(v) if v in opts else 0
            new = opts[(i + d) % len(opts)]
        if new == v:
            return
        self._set(key, new)
        if key == "bright":
            self._lev = (now, v)
        else:
            self._roll = (now, d, key, v)

    def hints(self, now):
        if self.mode == COVER:
            return "enter", None
        if self.mode == EDIT:
            return "ok", "back"
        return "enter", "back"          # '#' opens the editor or runs the action

    # --- drawing ---------------------------------------------------------------------------
    def draw(self, fb, now):
        px = self._offset(now)
        i = px // ROW_H
        while i < len(ITEMS):
            y = TOP + i * ROW_H - px
            if y >= END:
                break
            self._row(fb, i, y, 1)
            i += 1
        if px % ROW_H:                  # rows part-way: clip the list to rows TOP..END-1
            fb.fill_rect(0, 0, T.RIGHT, TOP, 0)
            fb.fill_rect(0, END, T.RIGHT, T.H - END, 0)
        h = self._head
        e = 1000 if h is None else M.ease_out(M.progress(now, h[0], M.FAST))
        new = tr(self._title())
        Wg.roll_text(fb, T.S, new if h is None else tr(h[1]), new, T.LEFT, T.LEFT, T.TOP, e,
                     h is not None and h[2] < 0)
        self._lens(fb, now, px)
        if self.mode == EDIT:
            Wg.step_hints(fb)
        elif self.mode == LIST:         # in px, so the thumb glides with the rows
            Wg.scrollbar(fb, px, ROWS * ROW_H, len(ITEMS) * ROW_H)

    def _lens(self, fb, now, px):
        """The pill and everything inverted inside it, clipped to its edges. The pill has its
        own small frame: columns in there count from PILL_X."""
        w = self._pill_w(now)
        if w <= 0:
            return
        y = self._pill_y(now)
        pf = self._pfb if w >= PILL_W else \
            framebuf.FrameBuffer(self._pbuf, w, ROW_H, framebuf.MONO_VLSB, PILL_W)
        pf.fill_rect(0, 0, PILL_W, ROW_H, 0)
        Wg.pill(pf, 0, 0, w, ROW_H)
        r = self._roll
        if r is not None and M.active(now, r[0], M.FAST):
            sh = M.tween(now, r[0], M.FAST, 0, ROW_H)
            self._edit(pf, r[2], r[3], r[1] * sh, now, False)          # old value leaves
            self._current(pf, r[1] * (sh - ROW_H), now)                 # new one arrives
        elif self.mode == EDIT:
            self._current(pf, 0, now)
        else:
            i = px // ROW_H
            while i < len(ITEMS):
                ry = TOP + i * ROW_H - px - y
                if ry >= ROW_H:
                    break
                if ry > -ROW_H:
                    self._row(pf, i, ry, 0, PILL_X)
                i += 1
        fb.blit(pf, PILL_X, y)

    def _current(self, fb, y, now):
        key = ITEMS[self.sel][1]
        if self.mode == EDIT:
            self._edit(fb, key, self.app.settings.get(key), y, now, True)
        else:
            self._row(fb, self.sel, y, 0, PILL_X)

    def _row(self, fb, i, y, ink, x0=0):
        """One line of the list; x0 = the screen column of the frame's left edge."""
        _, key, kind, _ = ITEMS[i]
        right = VAL_X - x0
        T.M.draw(fb, label(ITEMS[i]), LAB_X - x0, y + 2, ink)
        if kind == "act":
            w, h = icons.size("chev")
            icons.draw(fb, "chev", right - w, y + 4, ink)
        elif key == "bright":
            self._levels(fb, self.app.settings.get(key), right - LEV_W, y + 4, ink)
        else:
            T.M.draw(fb, fmt(key, self.app.settings.get(key)), right, y + 2, ink, RIGHT)

    def _edit(self, fb, key, v, y, now, live):
        if key == "bright":
            lev = self._lev if live else None
            if lev is not None and not M.active(now, lev[0], M.FAST):
                lev = None
            self._levels(fb, v, (PILL_W - LEV_W) // 2, y + 4, 0, lev, now)
        else:
            T.M.draw(fb, fmt_long(key, v), PILL_W // 2, y + 2, 0, CENTER)

    def _levels(self, fb, v, x0, y, ink, lev=None, now=0):
        """Four cells, lit up to level v. While `lev` (t0, old level) runs, the cells that
        change fill up from the bottom or drain down to it."""
        e = M.ease_out(M.progress(now, lev[0], M.FAST)) if lev else 1000
        for i in range(4):
            x = x0 + i * 6
            on = i <= v
            if lev is not None and (i <= lev[1]) != on:
                h = 5 * e // 1000
                h = h if on else 5 - h
                gfx.rect(fb, x, y, 4, 5, ink)
                if h:
                    fb.fill_rect(x, y + 5 - h, 4, h, ink)
            elif on:
                fb.fill_rect(x, y, 4, 5, ink)
            else:
                gfx.rect(fb, x, y, 4, 5, ink)
