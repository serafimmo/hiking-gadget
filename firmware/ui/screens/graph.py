# One climate graph of the clock page: the last 24 hours of temperature or humidity.
#   header        the name and "24 hours"
#   left column   current value, highest (up) and lowest (down) of the day
#   right         the line, 72 columns of 20 minutes, ending at now with a small square;
#                 the same two triangles sit where the extremes were; dotted lines at 0, 6, 12
#                 and 18 o'clock (without a set clock: 6, 12 and 18 hours ago, no numbers)
# The plot is drawn once into its own small frame and reused until the data or the time moves.
import framebuf

from services.history import HUM, SLOT_MS, SLOTS, TEMP
from ui import gfx, icons
from ui import theme as T
from ui.font import RIGHT
from ui.i18n import tr

VALUE_Y = 11
HIGH_Y = 47                                 # S text: caps rows 47..52 and 56..61
LOW_Y = T.BOTTOM - T.S_UP
COLS = SLOTS // 2
COL_MS = SLOT_MS * 2
X1 = T.RIGHT - 1                            # column of "now"
PLOT_Y, PLOT_H = 14, 35                     # rows of the line; the triangles need 4 more
GRID_H = 6 * 3600000
MARK_ROWS = 4                               # extremes closer than this get no marks: a flat day
FEW = 6                                     # samples; below: "collecting"
CALM = 8                                    # 1/8 px: a step below one pixel is sensor noise
# the cached frame: page aligned rows 8..63, columns 40..116
BX, BY, BW, BH = 40, 8, 77, 56
STEP = {TEMP: 10, HUM: 5}                   # the scale ends on whole degrees / 5 %


def scale(lo, hi, step):
    """(bottom, top) of the vertical scale: whole steps, at least 4 of them (4 degrees, 20 %),
    so a calm day stays a calm line."""
    a = lo // step * step
    b = -(-hi // step) * step
    if b - a < 4 * step:
        a = ((a + b) // 2 - 2 * step) // step * step
        b = a + 4 * step
    return a, b


def big(fb, s, unit, x, y):
    """The main number: whole part in the 16 px digits, tenths and the unit in bold text on the
    same baseline. "-38.8" stays clear of the plot, and that font has the comma."""
    i = s.find(tr("dec"))
    if i >= 0:
        s, unit = s[:i], s[i:] + unit
    if s[0] == "-" and s != "--":           # a short minus
        fb.fill_rect(x, y + 7, 4, 2, 1)
        x, s = x + 5, s[1:]
    x = T.DM.draw(fb, s, x, y)
    if unit == "%":                         # the bold one reads as a z
        T.S.draw(fb, unit, x + 3, y + 15 - T.S_UP)
    else:
        T.B.draw(fb, unit, x + 1, y + 15 - T.B_UP)


class Graph:
    def __init__(self, app, kind):
        self.app = app
        self.kind = kind
        self._fb = None                     # cached plot, allocated on first use
        self._buf = None
        self._key = None
        self._span = None
        self._range = None

    def open(self):
        """The view is being entered: fit the scale anew. While it is watched it only widens."""
        self._range = self._key = None

    # --- texts ---------------------------------------------------------------------------
    def _offset(self):
        return self.app.settings.get("t_off") if self.kind == TEMP else 0

    def _text(self, v):
        return T.fixed1(v) if self.kind == TEMP else "%d" % v

    def _now_text(self):
        c = self.app.climate
        if c.t10 is None or not c.fresh(self.app.mono()):
            return "--"
        return self._text(c.t10 if self.kind == TEMP else (c.rh10 + 5) // 10)

    def _grid(self, now):
        """(column distance of the newest dotted line from "now", its hour or None)."""
        a = self.app
        if not a.clock_known():
            return GRID_H // COL_MS, None
        f = a.local()
        ago = ((f[3] % 6 * 60 + f[4]) * 60 + f[5]) * 1000
        return now // COL_MS - (now - ago) // COL_MS, f[3] // 6 * 6

    def shown(self, now):
        """Everything the picture depends on: the clock page redraws when this changes."""
        return (self._now_text(), self.app.history.rev, now // SLOT_MS, self._grid(now),
                self._offset())

    # --- drawing -------------------------------------------------------------------------
    def draw(self, fb, now, ox=0):
        key = self.shown(now)[1:] + (tr("g_few"),)      # the language may change
        if key != self._key:
            self._key = key
            self._plot(now, key[2])
        unit = "°" if self.kind == TEMP else "%"
        T.S.draw(fb, tr("g_temp" if self.kind == TEMP else "g_hum"), T.LEFT + ox, T.TOP)
        T.S.draw(fb, tr("g_day"), T.RIGHT + ox, T.TOP, 1, RIGHT)
        big(fb, self._now_text(), unit, T.LEFT + ox, VALUE_Y)
        if self._span:
            off = self._offset()
            for name, v, y in (("up", self._span[2], HIGH_Y), ("down", self._span[0], LOW_Y)):
                icons.draw(fb, name, T.LEFT + ox, y + 2)
                T.S.draw(fb, self._text(v + off) + unit, T.LEFT + 8 + ox, y)
        fb.blit(self._fb, BX + ox, BY, 0)

    def _plot(self, now, grid):
        """Redraw the cached frame (its own coordinates: screen minus BX, BY)."""
        if self._fb is None:
            self._buf = bytearray(BW * BH // 8)
            self._fb = framebuf.FrameBuffer(self._buf, BW, BH, framebuf.MONO_VLSB)
        fb = self._fb
        fb.fill(0)
        x1, y0 = X1 - BX, PLOT_Y - BY
        h = self.app.history
        sp = self._span = h.span(self.kind, now)
        few = sp is None or sp[4] < FEW
        back, hour = grid
        while back < COLS:
            if not few:
                gfx.dots_v(fb, x1 - back, y0, PLOT_H, 4)
            if hour is not None:
                s = "%02d" % hour
                x = x1 - back - T.S.width(s) // 2
                if x + T.S.width(s) <= BW:
                    T.S.draw(fb, s, x, LOW_Y - BY)
                hour = (hour - 6) % 24
            back += GRID_H // COL_MS
        if few:
            s = tr("no_sensor" if self.app.climate.sensor is None else
                   "g_empty" if sp is None else "g_few")
            T.S.draw(fb, s, x1 - (COLS + T.S.width(s)) // 2, y0 + (14 if sp is None else 26))
        if sp is None:
            return
        # the scale works on what is shown (with the offset), the line on the raw samples
        off = self._offset()
        a, b = scale(sp[0] + off, sp[2] + off, STEP[self.kind])
        r = self._range
        if r:
            a, b = min(a, r[0]), max(b, r[1])
        if self.kind == HUM:
            if a < 0:
                a, b = 0, max(b, 20)
            if b > 100:
                a, b = min(a, 80), 100
        self._range = a, b
        low, d = a - off, b - a
        bottom = y0 + PLOT_H - 1
        end = now // COL_MS
        first = end - COLS + 1
        prev = None
        hi_y = lo_y = 0
        hi_c, lo_c = max(first, sp[3] // 2), max(first, sp[1] // 2)
        for c in range(first, end + 1):
            two = self._column(c)
            if two is None:
                prev = None
                continue
            up8 = (two - 2 * low) * (PLOT_H - 1) * 4 // d       # 1/8 px above the bottom
            y = bottom - (up8 + 4 >> 3)
            near = prev
            if near is None:                    # a line starts: level with its first hour
                n = t = 0
                while n < 4 and self._column(c + n) is not None:
                    t += self._column(c + n) - 2 * low
                    n += 1
                near = bottom - (t * (PLOT_H - 1) * 4 // (d * n) + 4 >> 3)
            if abs(up8 - 8 * (bottom - near)) <= CALM:
                y = near
            x = x1 - (end - c)
            if prev is None:
                fb.pixel(x, y, 1)
            else:
                gfx.line(fb, x - 1, prev, x, y)
            prev = y
            if c == hi_c:
                hi_y = y
            if c == lo_c:
                lo_y = y
        if prev is not None:
            fb.fill_rect(x1 - 2, prev - 1, 3, 3, 1)
        if lo_y - hi_y >= MARK_ROWS:
            self._mark(fb, "up", x1 - (end - hi_c), hi_y - 5)
            self._mark(fb, "down", x1 - (end - lo_c), lo_y + 3)

    def _column(self, c):
        """Twice the mean of the two samples in a column; None = gap."""
        h = self.app.history
        v, w = h.get(self.kind, 2 * c), h.get(self.kind, 2 * c + 1)
        if v is None:
            v = w
        return None if v is None else v + (v if w is None else w)

    def _mark(self, fb, name, x, y):
        icons.draw(fb, name, min(BW - 5, x - 2), y)
