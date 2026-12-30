# Compass as a real one: a card (rose) that turns under a fixed lubber mark at the top,
# so the bearing you face is always read at 12 o'clock. Heading and side of the world in
# the right panel. '#' locks the current bearing (and clears the lock), '*' calibrates.
# Holding '#' dials in a bearing by hand (bearing.py): UP / DOWN turn it, '#' locks it, '*'
# leaves everything as it was. A small sun on the rim shows where the sun is now.
#
# Motion (ui/motion.py): locking raises the bearing index out from under the rim right
# below the lubber mark and the lock line rises into the panel; unlocking sinks both back.
# Turning back onto the locked course after leaving it (by ARM degrees or more) gives one
# calm acknowledgement: the index reaches up to the rim and settles. While the sensor has
# not answered yet the dots of "Waiting for data…" appear one by one (the only loop).
from core.buttons import BACK, DOWN, EV_DOWN, EV_LONG, EV_PRESS, EV_REPEAT, OK, UP
from services import sun
from services.compass import cardinal
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER
from ui.i18n import tr
from ui.screens.base import Screen
from ui.screens.bearing import PILL_W, Dial

CX, CY, R = 30, 33, 29          # card centre and outer radius: ring rows 4..62, x 1..59
PANEL_CX = 89                   # right panel x 62..116
NUM_Y = CY - 15                 # digits 18..33, 5 blank, cardinal caps 39..47, 8 blank to
CARD_Y = NUM_Y + 21             # the lock line: heading + side read as one group
IDX_TIP, IDX_BASE, IDX_HW = 424, 376, 40   # lock index: radii 26.5 / 23.5 px, half base 2.5 px
IDX_IN = 48                     # locking: the index rises 3 px out from under the rim
IDX_POP = 32                    # back on course: the index reaches 2 px up to the rim, settles
HIDE_DOT, HIDE_TICK = 96, 144   # graduation hidden under the index: closer than 6 / 9 degrees
ARM = 3                         # whole degrees off course that re-arm the acknowledgement
LINE_DROP = 7                   # the lock line rises from below the bottom edge (rows)
ICON_GAP = 2                    # icon to text, as in the home screen climate line
PANEL_X = 62
SUN_R = 388                     # the sun: 7x7 on the rim, centre 24.25 px out, clear of the ring
SUN_DOT, SUN_TICK = 192, 208    # graduation hidden under the sun: closer than 12 / 13 degrees
SUN_CLEAR = 20 * 16             # the lock index passes in front: closer than this no sun
YIELD, YIELD_N = 32, 22         # a letter next to the sun is printed 2 px (N: 1.4) further in
YIELD_FULL, YIELD_END = 14 * 16, 24 * 16    # ... entirely within 14 degrees, not at all past 24


def turn_text(d):
    """Which way to turn to face the locked bearing d whole degrees away: "→132°" clockwise,
    "←15°" counter-clockwise, "180°" dead behind (either way), "on course" when facing it."""
    if d == 0:
        return tr("on_course")
    if abs(d) >= 180:
        return "180°"
    return "%s%d°" % ("→" if d > 0 else "←", abs(d))


def rel16(target10, h16):
    """Signed angle from the current heading to a bearing, 1/16 degree."""
    return (target10 * 16 // 10 - h16 + 2880) % 5760 - 2880


def off_course(lock10, h10):
    """Whole degrees to turn, rounded like the lock line shows them."""
    return (rel16(lock10, h10 * 16 // 10) + 8) // 16


def on_card(h16, bearing16, r16):
    """Screen point (1/16 px) of a bearing printed on the card at radius r16 (1/16 px) when
    the heading is h16: the card turns against the heading, so the heading sits at 12."""
    return gfx.polar16(CX * 16 + 8, CY * 16 + 8, r16, bearing16 - h16)


def near(v16, centre16):
    """1/16 px to the nearest pixel; a half-pixel tie goes toward the card centre, so letters
    on opposite sides of the card keep exactly the same distance from it."""
    return (v16 + 7) >> 4 if v16 > centre16 else (v16 + 8) >> 4


class CompassScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.dial = Dial()
        self._old = None            # the lock from before the dial was opened
        self._sun = (None, None)    # (minute and place, azimuth 1/16 degree or None)
        self._still()

    def _still(self):
        self._lk = None             # (t0, bearing10, from, to): index rising in / sinking out
        self._pop = None            # t0 of the on-course acknowledgement
        self._course = None         # [lock10, armed]
        self._wait0 = None          # when "Waiting for data…" started
        self.dial.stop()

    @property
    def captures_nav(self):
        return self.dial.on and self.app.mag_ok

    def enter(self, now):
        self._still()
        self.app.compass_active(True, now)

    def leave(self, now):
        self._still()
        self.app.compass_active(False, now)

    def interval(self, now):
        lk, pop = self._lk, self._pop
        if self.dial.moving(now) or (lk is not None and M.active(now, lk[0], M.FAST)) or \
                (pop is not None and M.active(now, pop, M.SLOW)):
            return M.FRAME_MS
        return 33

    def on_key(self, kind, key, now):
        # Without a sensor both keys are inert: returning False hands the press back to the
        # app, which only reacts to UP / DOWN there, so OK and BACK are dropped harmlessly.
        a = self.app
        if not a.mag_ok:
            return False
        if self.dial.on:
            return self._dial_key(kind, key, now)
        if kind == EV_LONG and key == OK and a.compass.heading10 is not None:
            self._dial_open(now)
            return True
        if kind != EV_PRESS:
            return False
        if key == OK and a.compass.heading10 is not None:
            if a.lock10 is None:
                a.lock10 = a.compass.heading10
                self._course = [a.lock10, False]
                self._lk = (now, a.lock10, self._lift(now, a.lock10, IDX_IN), 0)
            else:
                self._lk = (now, a.lock10, self._lift(now, a.lock10, 0), IDX_IN)
                a.lock10 = None
            self._pop = None
            a.persist()
            return True
        if key == BACK:
            a.open_calibration(now)
            return True
        return False

    # The dialled number stays in the dial until it is confirmed: whatever happens meanwhile
    # (screen off, alarm, deep sleep), app.lock10 is still the old lock.
    def _dial_open(self, now):
        a = self.app
        self._old = old = a.lock10
        if old is None:
            h10 = a.compass.heading10
            self.dial.open((h10 + 5) // 10 % 360 * 10, now)
            self._lk = (now, None, self._lift(now, h10, IDX_IN), 0)
        else:
            self.dial.open(old, now)
            self._lk = None
        self._pop = None

    def _dial_key(self, kind, key, now):
        a, d = self.app, self.dial
        if key in (UP, DOWN):
            if kind in (EV_DOWN, EV_REPEAT):
                d.turn(1 if key == UP else -1, kind == EV_REPEAT, now)
        elif kind in (EV_PRESS, EV_LONG):       # a slow press counts too, it has no other use
            d.close(now)
            if key == OK:
                a.lock10 = d.target10
                self._course = [a.lock10, False]
                a.persist()
            elif self._old is not None:
                d.back_to(self._old, now)
            else:
                self._lk = (now, d.shown(now, d.target10), self._lift(now, None, 0), IDX_IN)
        return True

    def _lift(self, now, bearing10, idle):
        """Radial offset (1/16 px, outwards) of the index at `bearing10` drawn right now:
        a new lock / unlock continues from there instead of jumping."""
        lk = self._lk
        if lk is None or lk[1] != bearing10 or not M.active(now, lk[0], M.FAST):
            return idle
        return self._lk_off(now)

    def _lk_off(self, now):
        t0, _, a, b = self._lk
        return M.tween(now, t0, M.FAST, a, b, M.ease_in if b else M.ease_out)

    def hints(self, now):
        a = self.app
        if not a.mag_ok:
            return None, None
        if self.dial.on:
            return "ok", "back"
        if a.compass.heading10 is None:
            return None, "calib"
        return ("close" if a.lock10 is not None else "lock"), "calib"

    def holds(self, now):
        a = self.app
        return a.mag_ok and not self.dial.on and a.compass.heading10 is not None, False

    def _sun16(self):
        """Azimuth of the sun on the card, 1/16 degree, or None when there is nothing honest to
        show: below the horizon, clock not set, compass not calibrated. Worked out once a minute.
        It is a true azimuth, the card turns by magnetic north + the "Declination" setting: with
        a wrong declination the mark is off by exactly that much, like every bearing here."""
        a = self.app
        if a.compass.cal is None or not a.clock_known():
            return None
        utc = a.clock.utc()
        lat, lon = a.place()
        k = (utc // 60, lat, lon)
        if self._sun[0] != k:
            p = sun.position(utc, lat, lon)
            self._sun = (k, None if p is None or p[1] <= 0 else p[0] * 16 // 10 % 5760)
        return self._sun[1]

    def draw(self, fb, now):
        a = self.app
        h10 = a.compass.heading10
        if not a.mag_ok:
            self._wait0 = None
            Wg.header(fb, tr("compass"))
            # the same card as the calibration message: warning mark, 6 blank, one line
            w, h = icons.size("warn")
            y = T.centre(7, T.BOTTOM, h + 6 + 7)
            icons.draw(fb, "warn", T.WIDE_CX - w // 2, y)      # no hints here
            T.M.draw(fb, tr("no_sensor"), T.WIDE_CX, y + h + 6 - 1, 1, CENTER)
            return
        if h10 is None:
            self._waiting(fb, now)
            return
        self._wait0 = None
        h16 = a.needle16 if a.needle16 is not None else h10 * 16 // 10
        d = self.dial
        lock = d.target10 if d.on else a.lock10
        bearing, off = lock, 0
        if self._lk is not None and M.active(now, self._lk[0], M.FAST):
            off = self._lk_off(now)
            if lock is None:
                bearing = self._lk[1]                # unlocking: the old index sinks away
        # the lock line moves with the index, and gives way to the dial
        line = max(off * LINE_DROP // IDX_IN, d.width(now) * LINE_DROP // PILL_W)
        if a.lock10 is not None and not d.on:
            off += self._course_pop(now, a.lock10, h10)
        # whole pixels only: a 5 px triangle rasterised at sub-pixel steps changes shape
        self._card(fb, h16, None if bearing is None else d.shown(now, bearing),
                   (off + 8) >> 4 << 4, self._sun16())
        warn = "uncal" if a.compass.cal is None else ("magnetic" if a.compass.disturbed else None)
        self._panel(fb, h10, d.target10 if d.on else h10, self._old if d.on else bearing, warn, line)
        d.draw(fb, now, self._number, NUM_Y)
        if d.on:
            Wg.step_hints(fb)

    def _waiting(self, fb, now):
        Wg.header(fb, tr("compass"))
        s = tr("waiting")
        y = T.centre(7, T.BOTTOM, 7) - 1
        T.M.draw(fb, s, T.CX, y, 1, CENTER)
        if self._wait0 is None:
            self._wait0 = now
        if not M.ENABLED:
            return
        n = (now - self._wait0) // M.SLOW % 4        # 0..3 dots, one more every 300 ms
        if n < 3:
            w = T.M.width(s)
            we = T.M.width("…")
            x = T.CX - (w >> 1) + w - we + n * ((we + 1) // 3)
            fb.fill_rect(x, y, T.CX - (w >> 1) + w - x, T.M.height, 0)

    def _course_pop(self, now, lock, h10):
        """Back on the locked course after leaving it: one pulse of the index (1/16 px).
        Armed only by leaving the course by ARM degrees, so sensor noise around 0 never
        retriggers it; fired by the first frame that reads "on course" again."""
        d = off_course(lock, h10)
        c = self._course
        if c is None or c[0] != lock:
            c = self._course = [lock, False]
        elif abs(d) >= ARM:
            c[1] = True
        elif d == 0 and c[1]:
            c[1] = False
            self._pop = now
        p = self._pop
        if p is None or not M.active(now, p, M.SLOW):
            return 0
        return IDX_POP * M.pulse(M.progress(now, p, M.SLOW)) // 1000

    # --- the card ----------------------------------------------------------------------------
    def _card(self, fb, h16, lock10, off=0, sun16=None):
        b16 = None if lock10 is None else lock10 * 16 // 10
        if b16 is not None and sun16 is not None and \
                abs((sun16 - b16 + 2880) % 5760 - 2880) < SUN_CLEAR:
            sun16 = None                             # the index passes in front of the sun
        self._ticks(fb, h16, b16, sun16)
        if lock10 is not None:                       # bearing index, turns with the card
            self._index(fb, h16, lock10, off)
        if sun16 is not None:
            self._sun_mark(fb, h16, sun16)
        self._letters(fb, h16, sun16)
        self._needle(fb, h16)
        gfx.ring(fb, CX, CY, R, R - 1)               # the rim last: the index halo never nicks it
        for i in range(4):                           # fixed lubber wedge over the rim at 12 o'clock
            fb.fill_rect(CX - 3 + i, i, 7 - 2 * i, 1, 1)

    def _ticks(self, fb, h16, hide16=None, sun16=None):
        """Graduation every 10 degrees, none under N; the ones the lock index or the sun would
        crowd give way, so both always sit in a clean gap."""
        for k in range(1, 36):
            b = k * 160
            long = k % 3 == 0                        # every 30 degrees a longer tick
            if hide16 is not None:
                d = (b - hide16 + 2880) % 5760 - 2880
                lim = HIDE_TICK if long else HIDE_DOT
                if -lim < d < lim:
                    continue
            if sun16 is not None:
                d = (b - sun16 + 2880) % 5760 - 2880
                lim = SUN_TICK if long else SUN_DOT
                if -lim < d < lim:
                    continue
            if long:
                x0, y0 = on_card(h16, b, (R - 5) * 16)
                x1, y1 = on_card(h16, b, (R - 3) * 16)
                gfx.line(fb, x0 >> 4, y0 >> 4, x1 >> 4, y1 >> 4)
            else:
                x, y = on_card(h16, b, (R - 3) * 16)
                fb.pixel(x >> 4, y >> 4, 1)

    def _sun_mark(self, fb, h16, sun16):
        """Always upright and always the same pixels, so it stays a sun while the card turns."""
        x, y = on_card(h16, sun16, SUN_R)
        icons.draw(fb, "card_sun", near(x - 56, CX * 16 - 48), near(y - 56, CY * 16 - 48))

    def _letters(self, fb, h16, sun16=None):
        """North bold, the rest small, always upright, each ink box centred on its bearing.
        The one next to the sun is printed a little further in, else the two would touch."""
        c16 = CX * 16 + 8
        for k in range(4):
            bold = k == 0
            ch = tr("rose")[k]
            f = T.B if bold else T.S
            iw, ih, top = f.width(ch), 9 if bold else 6, 2 if bold else 0    # ink box, cap row
            r16 = (R - (12 if bold else 11)) * 16
            if sun16 is not None:
                d = min(YIELD_END, abs((k * 1440 - sun16 + 2880) % 5760 - 2880))
                r16 -= min(YIELD_END - YIELD_FULL, YIELD_END - d) * (YIELD_N if bold else YIELD) \
                    // (YIELD_END - YIELD_FULL)
            x, y = on_card(h16, k * 1440, r16)
            f.draw(fb, ch, near(x - iw * 8, c16 - iw * 8),
                   near(y - ih * 8, CY * 16 + 8 - ih * 8) - top)

    def _index(self, fb, h16, lock10, off=0):
        """Locked bearing: a small solid triangle inside the rim pointing outwards, with a
        1 px dark halo. On course it sits right under the lubber wedge, the ring between.
        `off` pushes it outwards (1/16 px): under the rim it is hidden by the ring."""
        b = lock10 * 16 // 10
        a = b - h16
        sx = gfx.cos16(a)                            # unit vector along the rim (Q14)
        sy = gfx.sin16(a)
        for tip_r, base_r, hw, c in ((IDX_TIP + 16, IDX_BASE - 16, IDX_HW + 16, 0),
                                     (IDX_TIP, IDX_BASE, IDX_HW, 1)):
            tip = on_card(h16, b, tip_r + off)
            bx, by = on_card(h16, b, base_r + off)
            gfx.poly(fb, (tip, (bx + (hw * sx >> 14), by + (hw * sy >> 14)),
                          (bx - (hw * sx >> 14), by - (hw * sy >> 14))), c)

    def _needle(self, fb, h16):
        """Diamond needle printed on the card: north half solid, south half outline."""
        tip = on_card(h16, 0, 10 * 16)                    # clear of the N at any angle
        tail = on_card(h16, 2880, 10 * 16)
        left = on_card(h16, -1440, 56)
        right = on_card(h16, 1440, 56)
        gfx.poly(fb, (tip, right, left))
        for p, q in ((left, tail), (tail, right)):
            gfx.line(fb, p[0] >> 4, p[1] >> 4, q[0] >> 4, q[1] >> 4)
        gfx.disc(fb, CX, CY, 1, 1)

    # --- right panel ---------------------------------------------------------------------------
    def _number(self, fb, v10, x0, y, ink=1):
        """A bearing in large digits on the panel that starts at column x0."""
        num = T.deg3(v10)
        w = T.DM.width(num)
        x = x0 + PANEL_CX - PANEL_X - w // 2
        T.DM.draw(fb, num, x, y, ink)
        T.DM.draw(fb, "°", x + w + 2, y, ink)            # hangs right, the digits stay centred

    def _panel(self, fb, h10, side10, lock10, warn, drop=0):
        """Heading h10, the side of the world of side10 and one bottom line: a warning (text
        key `warn`), else the locked bearing, `drop` rows below its place."""
        self._number(fb, h10, PANEL_X, NUM_Y)
        T.B.draw(fb, tr("cardinals")[cardinal(side10)], PANEL_CX, CARD_Y - 2, 1, CENTER)
        y = T.BOTTOM - T.S_UP
        if warn:
            self._line(fb, "warn", tr(warn), y)
        elif lock10 is not None and drop < LINE_DROP:
            self._line(fb, "lock", turn_text(off_course(lock10, h10)), y + drop)
            if drop:                                 # clean edge: nothing below the last cap row
                fb.fill_rect(PANEL_X, T.BOTTOM + 1, T.RAIL - 2 - PANEL_X, T.H - T.BOTTOM - 1, 0)

    def _line(self, fb, icon, s, y):
        wi = icons.size(icon)[0]
        x = PANEL_CX - (wi + ICON_GAP + T.S.width(s)) // 2
        icons.draw(fb, icon, x, y - 1)
        T.S.draw(fb, s, x + wi + ICON_GAP, y)
