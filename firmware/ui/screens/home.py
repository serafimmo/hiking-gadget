# Home: date and battery on top, the clock in the middle, climate along the bottom.
# '#' pushes a detail table in from the right (and back), '*' turns the screen off.
# When the minute ticks over on screen, the digits that change roll up in their own cells.
from core.buttons import BACK, EV_PRESS, OK
from ui import icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.screens.base import Screen

TIME_Y = T.centre(7, T.BOTTOM - 7, 32)      # 15: 8 blank rows above and below the digits
ICON_GAP = 2
PUSH = 120                                  # detail sits one content width to the right
ROW_PITCH = 13                              # detail baselines 22, 35, 48, 61
TICK_GAP = 2000                             # a minute change counts as a tick only if the
                                            # previous minute was on screen just before


def group_xs(widths):
    """x of three groups: first flush left, last flush right, the middle one centred between."""
    x0 = T.LEFT
    x2 = T.RIGHT - widths[2]
    return x0, (x0 + widths[0] + x2 - widths[1]) // 2, x2


class Home(Screen):
    title = "ЧАСЫ"

    def __init__(self, app):
        super().__init__(app)
        self.detail = False
        self._push = None       # (t0, page position at t0): 0 = clock, 1000 = detail
        self._roll = None       # (t0, time string before the tick)
        self._min = None        # last minute of day drawn on the clock page, its text and time
        self._min_s = None
        self._min_at = 0

    def interval(self, now):
        if self._push and M.active(now, self._push[0], M.BASE) \
                or self._roll and M.active(now, self._roll[0], M.BASE):
            return M.FRAME_MS
        return self.app.ms_to_next_second()

    def on_key(self, kind, key, now):
        if kind == EV_PRESS and key == OK:
            self._push = (now, self._page(now))     # retargets from wherever the push is
            self.detail = not self.detail
            return True
        if kind == EV_PRESS and key == BACK:
            self.app.screen_off(now)
            return True
        return False

    def hints(self, now):
        return None, None

    def _page(self, now):
        """Page position 0..1000 (eased): where the '#' push is right now."""
        to = 1000 if self.detail else 0
        p = self._push
        if p is None:
            return to
        q = M.progress(now, p[0], M.BASE)
        if q >= 1000:
            self._push = None
            return to
        return M.lerp(p[1], to, M.ease_out(q))

    # --- data helpers ----------------------------------------------------------------------
    def _time_str(self):
        a = self.app
        if not a.clock_known():
            return "--:--", None
        f = a.local()
        return "%02d:%02d" % (f[3], f[4]), f

    def _date_str(self, f):
        if f is None:
            return "ВРЕМЯ НЕ ЗАДАНО"
        return "%s %d %s" % (T.WEEKDAYS[f[6]], f[2], T.MONTHS[f[1] - 1])

    def _climate(self):
        c = self.app.climate
        if c.t10 is None or not c.fresh(self.app.mono()):
            return None
        return c

    def _tick(self, s, f, now):
        """Start the digit roll when the minute ticks over while the clock is being watched
        (not on wake-up, page entry or a clock correction)."""
        m = f[3] * 60 + f[4] if f else None
        if m is not None and self._min is not None and m == (self._min + 1) % 1440 \
                and now - self._min_at <= TICK_GAP:
            self._roll = (now, self._min_s)
        self._min, self._min_s, self._min_at = m, s, now

    # --- drawing ---------------------------------------------------------------------------
    def draw(self, fb, now):
        pos = self._page(now)
        if pos == 0:
            self._draw_main(fb, now)
        elif pos == 1000:
            self._draw_detail(fb)
        else:
            ox = -(PUSH * pos // 1000)
            self._draw_main(fb, now, ox)
            self._draw_detail(fb, ox + PUSH)
            fb.fill_rect(0, 0, T.LEFT, T.H, 0)                  # clip to the content area
            fb.fill_rect(T.RIGHT, 0, T.W - T.RIGHT, T.H, 0)     # (the rail is drawn after)

    def _draw_main(self, fb, now, ox=0):
        a = self.app
        s, f = self._time_str()
        self._tick(s, f, now)
        T.S.draw(fb, self._date_str(f), T.LEFT + ox, T.TOP)
        b = a.battery
        Wg.battery(fb, 107 + ox, T.TOP, b.pct(), b.charging(), b.low(), a.hal.wall_ms() // 1000)
        Wg.status_icons(fb, 107 + ox, a.timer_running(), a.sw.running)
        r = self._roll
        e = M.ease_in_out(M.progress(now, r[0], M.BASE)) if r else 1000
        if e < 1000:
            xl = T.XL
            Wg.roll_text(fb, xl, r[1], s, T.CX + ox - (xl.width(r[1]) >> 1),
                      T.CX + ox - (xl.width(s) >> 1), TIME_Y, e)
        else:
            self._roll = None
            T.XL.draw(fb, s, T.CX + ox, TIME_Y, 1, CENTER)
        self._climate_row(fb, ox)

    def _climate_row(self, fb, ox=0):
        """Three icon+value groups: flush left, flush right, the middle one centred between."""
        c = self._climate()
        groups = (
            ("thermo", (T.fixed1(c.t10) + "°") if c else "--°"),
            ("drop", ("%d%%" % ((c.rh10 + 5) // 10)) if c else "--%"),
            ("dew", (T.fixed1(c.dew10) + "°") if c and c.dew10 is not None else "--°"),
        )
        widths = [icons.size(n)[0] + ICON_GAP + T.M.width(v) for n, v in groups]
        x0, x1, x2 = group_xs(widths)
        y = T.BOTTOM - T.M_UP
        for (name, v), x in zip(groups, (x0 + ox, x1 + ox, x2 + ox)):
            w, h = icons.size(name)
            icons.draw(fb, name, x, T.BOTTOM + 1 - h)       # icons stand on the baseline
            T.M.draw(fb, v, x + w + ICON_GAP, y)

    def _draw_detail(self, fb, ox=0):
        """'#' on home: everything the sensors know, as a calm table. The first row starts
        8 blank rows under the header caps, like the clock digits."""
        a = self.app
        Wg.header(fb, "ПОДРОБНО", x=T.LEFT + ox)
        c = self._climate()
        b = a.battery
        rows = (
            ("Температура", (T.fixed1(c.t10) + "°") if c else "--°"),
            ("Влажность", ("%d%%" % ((c.rh10 + 5) // 10)) if c else "--%"),
            ("Точка росы", (T.fixed1(c.dew10) + "°") if c and c.dew10 is not None else "--°"),
            ("Батарея", ("%d,%02d В" % (b.mv // 1000, b.mv % 1000 // 10)) if b.mv else "--"),
        )
        base = T.BOTTOM - ROW_PITCH * (len(rows) - 1)
        for label, val in rows:
            T.S.draw(fb, label, T.LEFT + ox, base - T.S_UP)
            T.M.draw(fb, val, T.RIGHT + ox, base - T.M_UP, 1, RIGHT)
            base += ROW_PITCH
