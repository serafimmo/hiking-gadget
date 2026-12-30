# Stopwatch: '#' start/stop (on key-down, so timing is exact), '*' lap while running,
# reset while stopped, '*' held: the list of all laps (laps.py). Once there is a lap to list,
# a short '*' acts on its release, but the lap is timed from the press. Laps: the running one and the last finished one below the time.
# Motion: a lap drops the finished lap into the "last" row and slides the new one in under
# the rule; the first lap lifts the digits and raises the lap block; reset rolls the digits
# back to zero and lets the lap block fall away.
from core.buttons import BACK, EV_DOWN, EV_LONG, EV_PRESS, OK
from core.timeutil import fmt_hms
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import RIGHT
from ui.i18n import tr
from ui.screens.base import Screen
from ui.screens.home import TIME_Y as CLOCK_Y
from ui.screens.laps import LapList, lap_str

TIME_Y = T.centre(7, T.BOTTOM, 24)          # 22: centred under the header
SEP_Y = 44                                  # dotted rule above the two lap rows (caps 48.., 56..61)
TIME_Y_LAPS = CLOCK_Y                       # 15: 8 blank rows under the header, like the clock
FRAC_GAP = 2                                # main digits to ".cc": the dot sits 3 px from both
ROW = 8                                     # lap row pitch
INSET = 6                                   # lap text from both sides: room for the marker on the
                                            # left, and the "hold" dots of the rail, level with the
                                            # upper row, do not read as its last characters
DROP = T.H - SEP_Y + 4                      # lap block travel: off screen with margin, so the
                                            # ease-out tail never lingers on the bottom edge


def time_parts(ms):
    """(main, '.cc' or '', x of main, x of the fraction): the time centred as one line."""
    main, frac = fmt_hms(ms)
    wm = T.L.width(main)
    if not frac:
        return main, "", T.CX - (wm >> 1), 0
    frac = "." + frac
    x = T.CX - (wm + FRAC_GAP + T.DM.width(frac)) // 2
    return main, frac, x, x + wm + FRAC_GAP


class StopwatchScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self._lay = None        # (t0, layout position at t0): 0 = time alone, 1000 = with laps
        self._shift = None      # t0 of the lap rows moving down one row
        self._reset = None      # (t0, main, frac, x main, x frac, lap rows) as shown before reset
        self._held = None       # when '*' went down, until it turns out short or long

    def leave(self, now):
        self._held = None

    def on_key(self, kind, key, now):
        sw = self.app.sw
        if key == OK and kind == EV_DOWN:
            if self._held is not None and self.app.buttons.state & BACK:    # both down: lap first
                self._short(self._held, now)
            sw.toggle(now)
        elif key == BACK and kind == EV_DOWN:
            if sw.last_laps(1):
                self._held = now
                return False
            if not self._short(now, now):       # nothing to list: act at once
                return False
        elif key == BACK and self._held is not None and kind == EV_PRESS:
            self._short(self._held, now)
        elif key == BACK and self._held is not None and kind == EV_LONG:
            self._held = None
            self.app.open_overlay(LapList(self.app, now))
            return True
        else:
            return False
        self.app.persist()
        return True

    def _short(self, t, now):
        """A short '*' pressed at t: lap while running, reset while stopped."""
        sw = self.app.sw
        self._held = None
        if sw.running:
            pos = self._layout(now)
            sw.lap(t)
            if sw.laps > 1 and pos == 1000:
                self._shift = now
            else:
                self._lay = (now, pos)
        elif not sw.idle():
            pos = self._layout(now)
            rows = self._rows(now, False) if pos else ()
            self._reset = (now,) + time_parts(sw.elapsed(now)) + (rows,)
            sw.reset()
            self._lay = (now, pos)
            self._shift = None
        else:
            return False
        return True

    def holds(self, now):
        return False, bool(self.app.sw.last_laps(1))

    def interval(self, now):
        if self._busy(now):
            return M.FRAME_MS
        return 47 if self.app.sw.running else 0

    def _busy(self, now):
        return (self._lay and M.active(now, self._lay[0], M.BASE)
                or self._shift is not None and M.active(now, self._shift, M.FAST)
                or self._reset and M.active(now, self._reset[0], M.BASE))

    def hints(self, now):
        sw = self.app.sw
        back = "lap" if sw.running else (None if sw.idle() else "reset")
        return ("pause" if sw.running else "play"), back

    def _layout(self, now):
        """Layout position 0..1000 (eased): 0 = time alone, 1000 = with laps."""
        to = 1000 if self.app.sw.last_laps(1) else 0
        lay = self._lay
        if lay is None:
            return to
        p = M.progress(now, lay[0], M.BASE)
        if p >= 1000:
            self._lay = None
            return to
        return M.lerp(lay[1], to, M.ease_out(p))

    def _rows(self, now, shifting):
        """Lap rows top to bottom: (number, duration, running marker). While the rows shift,
        one more finished lap is listed: it is the one sliding out at the bottom."""
        sw = self.app.sw
        laps = sw.last_laps(2 if shifting else 1)
        if laps:
            return [(sw.laps + 1, sw.current_lap(now), sw.running)] + [(n, d, False) for n, d in laps]
        r = self._reset
        return r[5] if r else ()        # reset: the old rows fall away with the block

    def draw(self, fb, now):
        sw = self.app.sw
        Wg.header(fb, tr("stopwatch"), "st_play" if sw.running else (None if sw.idle() else "st_pause"))
        pos = self._layout(now)
        if pos:
            self._laps(fb, now, M.lerp(DROP, 0, pos))
        self._digits(fb, now, M.lerp(TIME_Y, TIME_Y_LAPS, pos))

    def _laps(self, fb, now, off):
        s = self._shift
        q = M.progress(now, s, M.FAST) if s is not None else 1000
        if q >= 1000:
            self._shift = None
        shift = M.lerp(-ROW, 0, M.ease_out(q))
        base = T.BOTTOM - ROW + off + shift
        for num, dur, live in self._rows(now, q < 1000):
            y = base - T.S_UP
            if live:
                icons.draw(fb, "tri", T.LEFT, y + 1)        # the lap that is running now
            T.S.draw(fb, tr("lap") % num, T.LEFT + INSET, y)
            T.S.draw(fb, lap_str(dur), T.RIGHT - INSET, y, 1, RIGHT)
            base += ROW
        if shift:                   # the new row comes out of the blank gap under the rule
            fb.fill_rect(0, SEP_Y + off - ROW, T.RIGHT, ROW + 3, 0)
        gfx.dots_h(fb, T.LEFT, SEP_Y + off, T.RIGHT - T.LEFT, 2)
        if shift or off:
            fb.fill_rect(0, T.H - 1, T.W, 1, 0)             # row 63 stays dark

    def _digits(self, fb, now, y):
        main, frac, xm, xf = time_parts(self.app.sw.elapsed(now))
        r = self._reset
        e = M.ease_out(M.progress(now, r[0], M.BASE)) if r else 1000
        if e < 1000:
            Wg.roll_text(fb, T.L, r[1], main, r[3], xm, y, e, True)
            Wg.roll_text(fb, T.DM, r[2], frac, r[4] if r[2] else xf, xf, y + 8, e, True)
            return
        self._reset = None
        T.L.draw(fb, main, xm, y)
        if frac:
            T.DM.draw(fb, frac, xf, y + 8)                  # shares the baseline
