# Home: date and battery on top, the clock in the middle, climate along the bottom.
# '#' pushes the next view in from the right: details, temperature of the day, humidity of the
# day, the clock again. '*' goes straight back to the clock; on the clock it turns the screen
# off. Holding '#' on the clock is the torch.
# When the minute ticks over on screen, the digits that change roll up in their own cells.
# Nothing is redrawn until something shown changes: see changed().
from core.buttons import BACK, EV_LONG, EV_PRESS, OK
from services.history import HUM, TEMP
from ui import icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.base import Screen
from ui.screens.graph import Graph
from ui.screens.torch import Torch

TIME_Y = T.centre(7, T.BOTTOM - 7, 32)      # 15: 8 blank rows above and below the digits
ICON_GAP = 2
PUSH = T.W + 8                              # the next view sits a screen to the right, 8 columns
                                            # further: in motion the two texts never touch
BATT_X = T.WIDE - 12
ROW_PITCH = 13                              # detail baselines 22, 35, 48, 61
CLOCK, DETAIL, TEMP_DAY, HUM_DAY = range(4)  # the views, in the order of '#'
VIEWS = 4
TICK_GAP = 2000                             # a minute change counts as a tick only if the
                                            # previous minute was on screen just before


def group_xs(widths):
    """x of three groups: first flush left, last flush right, the middle one centred between."""
    x0 = T.LEFT
    x2 = T.WIDE - widths[2]
    return x0, (x0 + widths[0] + x2 - widths[1]) // 2, x2


def battery_moves(b):
    """True while the battery icon animates: it blinks when low, fills up while charging."""
    return b.low() or b.charging() and Wg.battery_fill(b.pct()) < Wg.BATT_FILL


class Home(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.view = CLOCK
        self._to = 0            # position of the view on the strip clock, details, ..., clock
        self._back = None       # strip position '*' put the clock at, while it slides back
        self._push = None       # (t0, strip position at t0 in permille of a view)
        self._carry = False     # this push involves the clock, which has no hints and owns the
                                # whole width: the other view brings its hints along
        self.graphs = {TEMP_DAY: Graph(app, TEMP), HUM_DAY: Graph(app, HUM)}
        self._roll = None       # (t0, time string before the tick)
        self._min = None        # last minute of day drawn on the clock page, its text
        self._min_s = None
        self._min_at = 0        # when the clock was last being watched
        self._shown = None      # what the last drawn frame showed

    @property
    def detail(self):
        return self.view == DETAIL

    @detail.setter
    def detail(self, on):
        self.show(DETAIL if on else CLOCK)

    def show(self, view):
        """Jump to a view, no animation (the screen went dark: it wakes on the clock)."""
        self.view = self._to = view
        self._push = self._back = None
        if view in self.graphs:
            self.graphs[view].open()

    def interval(self, now):
        if self._push and M.active(now, self._push[0], M.BASE) \
                or self._roll and M.active(now, self._roll[0], M.BASE):
            return M.FRAME_MS
        if self.view != CLOCK:
            return 0
        if battery_moves(self.app.battery):
            return self.app.ms_to_next_second()
        return 60000 - self.app.hal.wall_ms() % 60000 + 3

    def changed(self, now):
        """True when the frame on the panel is out of date. The app asks on every pass of the
        main loop while this page is in front, so nothing here needs a redraw period."""
        if self.view == CLOCK and now - self._min_at <= TICK_GAP:
            self._min_at = now          # still watched: the next minute change is a tick
        return self._state(now) != self._shown

    def _state(self, now):
        g = self.graphs.get(self.view)
        if g:
            return g.shown(now)
        a = self.app
        b = a.battery
        c = self._climate()
        c = c and (c.t10, (c.rh10 + 5) // 10, c.dew10)
        if self.view == DETAIL:
            return c, b.mv // 10
        return (c, a.hal.wall_ms() // 60000 if a.clock_known() else None, a.timer_running(),
                a.sw.running, Wg.battery_fill(b.pct()), b.charging(), b.low())

    def on_key(self, kind, key, now):
        if kind == EV_LONG and key == OK and self.view == CLOCK:
            self.show(CLOCK)
            self.app.open_overlay(Torch(self.app, now))
            return True
        if kind != EV_PRESS or key not in (OK, BACK):
            return False
        if key == BACK and self.view == CLOCK:
            self.app.screen_off(now)
            return True
        if self._back is not None:      # the clock is still sliding back: it lands at once
            self.show(CLOCK)
        p = self._page(now)             # retargets from wherever the push is
        if key == OK:
            self._to += 1
            self.view = self._to % VIEWS
            if self.view in self.graphs:
                self.graphs[self.view].open()
        else:                           # the clock comes in from the left
            left = p // 1000
            self._to = left if left % VIEWS == CLOCK else left - 1
            self._back = self._to
            self.view = CLOCK
        self._push = (now, p)
        self.app.dots_until = now       # the views pass where the page dots are
        return True

    def hints(self, now):
        return (None, None) if self.view == CLOCK or self._carry else ("next", "back")

    def _page(self, now):
        """Position on the strip of views, 1000 a view (eased): where the push is right now."""
        p = self._push
        if p is not None:
            q = M.progress(now, p[0], M.BASE)
            if q < 1000:
                return M.lerp(p[1], self._to * 1000, M.ease_out(q))
            self._push = self._back = None
        self._to = self.view
        return self._to * 1000

    def _view_at(self, i):
        return CLOCK if self._back is not None and i <= self._back else i % VIEWS

    # --- data helpers ----------------------------------------------------------------------
    def _time_str(self):
        a = self.app
        if not a.clock_known():
            return "--:--", None
        f = a.local()
        return "%02d:%02d" % (f[3], f[4]), f

    def _date_str(self, f):
        if f is None:
            return tr("no_time")
        return T.date_str(f)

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
        i, part = pos // 1000, pos % 1000
        ox = -(PUSH * part // 1000)
        a, b = self._view_at(i), self._view_at(i + 1)
        self._carry = part > 0 and CLOCK in (a, b)
        self._draw_view(fb, a, now, ox)
        if part:
            self._draw_view(fb, b, now, ox + PUSH)
            if not self._carry:                 # the same hints on both: they stay, drawn after
                fb.fill_rect(T.RIGHT, 0, T.W - T.RIGHT, T.H, 0)
        self._shown = self._state(now)

    def _draw_view(self, fb, view, now, ox):
        if view == CLOCK:
            self._draw_main(fb, now, ox)
            return
        if view == DETAIL:
            self._draw_detail(fb, ox)
        else:
            self.graphs[view].draw(fb, now, ox)
        if self._carry:
            Wg.hints(fb, "next", "back", ox=ox)

    def _draw_main(self, fb, now, ox=0):
        a = self.app
        s, f = self._time_str()
        self._tick(s, f, now)
        T.S.draw(fb, self._date_str(f), T.LEFT + ox, T.TOP)
        b = a.battery
        Wg.battery(fb, BATT_X + ox, T.TOP, b.pct(), b.charging(), b.low(), a.hal.wall_ms() // 1000)
        Wg.status_icons(fb, BATT_X + ox, a.timer_running(), a.sw.running)
        r = self._roll
        e = M.ease_in_out(M.progress(now, r[0], M.BASE)) if r else 1000
        if e < 1000:
            xl = T.XL
            Wg.roll_text(fb, xl, r[1], s, T.WIDE_CX + ox - (xl.width(r[1]) >> 1),
                         T.WIDE_CX + ox - (xl.width(s) >> 1), TIME_Y, e)
        else:
            self._roll = None
            T.XL.draw(fb, s, T.WIDE_CX + ox, TIME_Y, 1, CENTER)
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
        Wg.header(fb, tr("detail"), x=T.LEFT + ox)
        c = self._climate()
        b = a.battery
        rows = (
            (tr("temperature"), (T.fixed1(c.t10) + "°") if c else "--°"),
            (tr("humidity"), ("%d%%" % ((c.rh10 + 5) // 10)) if c else "--%"),
            (tr("dew"), (T.fixed1(c.dew10) + "°") if c and c.dew10 is not None else "--°"),
            (tr("battery"), T.volts(b.mv) if b.mv else "--"),
        )
        base = T.BOTTOM - ROW_PITCH * (len(rows) - 1)
        for label, val in rows:
            T.S.draw(fb, label, T.LEFT + ox, base - T.S_UP)
            T.M.draw(fb, val, T.RIGHT + ox, base - T.M_UP, 1, RIGHT)
            base += ROW_PITCH
