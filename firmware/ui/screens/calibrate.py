# Compass calibration: turn the gadget in all directions until the three axis bars are full.
# Then it says how good the result is; turning on makes it better, the verdict follows.
from core.buttons import BACK, EV_PRESS, OK
from services.compass import FAIR, GOOD, TARGET_SPAN, Calibrator
from ui import gfx
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.sheet import Overlay

PUSH = 24               # the verdict replaces the instruction by a push inside rows 9..38
GRADE_MS = 400          # how often it is worked out again


class Calibrate(Overlay):
    """Sweep the magnetometer through all orientations; '#' saves, '*' cancels."""

    def __init__(self, app, now):
        super().__init__(app, now)
        self.cal = Calibrator()
        self.bars = [(0, 0, None)] * 3          # per axis: (from, to, t0) in permille
        self.done_t0 = None
        self.grade = None
        self._grade_next = 0
        app.compass_active(True, now)

    def keep_on(self, now):
        return True

    def moving(self, now):
        return M.active(now, self.done_t0, M.BASE) or \
            any(M.active(now, t, M.FAST) for _, _, t in self.bars)

    def interval(self, now):
        return M.FRAME_MS if self.moving(now) else 100

    def feed(self, x, y, z, now=None):
        """A magnetometer sample. Live (with now) every bar glides from where it is drawn to
        its new span and the verdict arrives once; without now (design sheets) they jump.
        True when something started to move (the app then draws at once)."""
        was = self.cal.progress() >= 100
        self.cal.feed(x, y, z)
        spans = self.cal.spans()
        moved = False
        for i in range(3):
            b = min(1000, spans[i] * 1000 // TARGET_SPAN)
            a0, b0, t0 = self.bars[i]
            if b != b0:
                a = b if now is None else M.tween(now, t0, M.FAST, a0, b0)
                self.bars[i] = (a, b, now)
                moved = True
        if self.cal.progress() >= 100 and (now is None or not was or now >= self._grade_next):
            g = self.cal.grade(self.grade)
            moved = moved or g != self.grade
            self.grade = g
            self._grade_next = (now or 0) + GRADE_MS
            if not was and now is not None:
                self.done_t0 = now
        return moved

    def hints(self, now):
        return ("ok" if self.cal.progress() >= 100 else None), "back"

    def on_key(self, kind, key, now):
        if kind == EV_PRESS and key == OK and self.cal.progress() >= 100:
            self.app.save_calibration(self.cal.result(), now)
            self.close()
        elif kind == EV_PRESS and key == BACK:
            self.close()
        return True

    def draw(self, fb, now):
        p = self.cal.progress()
        u = M.lerp(0, PUSH, M.ease_out(M.progress(now, self.done_t0, M.BASE))) if p >= 100 else 0
        if u < PUSH:                                                    # caps 14..20, 26..32
            T.M.draw(fb, tr("rotate1"), T.CX, 14 - 1 - u, 1, CENTER)
            T.M.draw(fb, tr("rotate2"), T.CX, 26 - 1 - u, 1, CENTER)
        if p >= 100:                                    # the same two lines
            if self.grade is None:                      # (a design sheet set the count by hand)
                self.grade = self.cal.grade()
            g = self.grade
            T.M.draw(fb, tr("cal_good" if g == GOOD else ("cal_fair" if g == FAIR else "cal_poor")),
                     T.CX, 14 - 1 + PUSH - u, 1, CENTER)
            # no accelerometer: a tilted compass lies, and now is the moment to say so
            T.M.draw(fb, tr("cal_level" if g == GOOD else "cal_more"),
                     T.CX, 26 - 1 + PUSH - u, 1, CENTER)
        if 0 < u < PUSH:                                # clip the push to its band
            fb.fill_rect(0, 0, T.RIGHT, T.HEADER_H, 0)
            fb.fill_rect(0, 39, T.RIGHT, 25, 0)
        Wg.header(fb, tr("calibration"))
        T.S.draw(fb, "%d%%" % p, T.RIGHT, T.TOP, 1, RIGHT)
        for i, name in enumerate(("X", "Y", "Z")):
            y = T.BOTTOM - T.S_UP - (2 - i) * 8                         # caps 40.., 48.., 56..61
            T.S.draw(fb, name, T.LEFT, y)
            a, b, t0 = self.bars[i]
            gfx.bar(fb, 9, y + 2, T.RIGHT - 9, 2, M.tween(now, t0, M.FAST, a, b))  # middle cap rows
