# All laps of the stopwatch: a list that slides up over it ('*' held on the stopwatch).
# UP/DOWN scroll, '#' starts and stops the stopwatch as on the page below, '*' goes back.
# The running lap is the live first row; no lap can be taken here, so the finished ones are
# worked out once. When old splits were dropped, one last row covers the laps they held.
from core.buttons import BACK, DOWN, EV_DOWN, EV_PRESS, EV_REPEAT, OK, UP
from core.timeutil import fmt_hms
from ui import icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import RIGHT
from ui.i18n import tr
from ui.screens.sheet import Overlay

ROWS = 5
ROW_H = 10
TOP = T.BOTTOM + 1 - ROWS * ROW_H   # rows 12..61: caps 15..21 .. 55..61, 8 blank under the header
CAP = 3                             # first cap row inside a row
MARK_X = T.LEFT + 21                # marks: clear of a three-digit lap number (17 px)


def lap_str(ms):
    main, frac = fmt_hms(ms)
    return main + ("." + frac if frac else "")


def extremes(rows):
    """(fastest, slowest) row of the finished single laps; None while there is no contest."""
    best = worst = None
    for r in rows:
        if r[0] == r[1]:
            if best is None or r[2] < best[2]:
                best = r
            if worst is None or r[2] > worst[2]:
                worst = r
    if best is None or best[2] == worst[2]:
        return None, None
    return best, worst


class LapList(Overlay):
    def __init__(self, app, now):
        super().__init__(app, now)
        self.rows = app.sw.lap_rows()
        self.best, self.worst = extremes(self.rows)
        self.first = 0
        self._slide = None              # (t0, from px): the rows gliding to self.first

    def on_key(self, kind, key, now):
        if key == OK:
            if kind == EV_DOWN:         # on the press, like on the stopwatch itself
                self.app.sw.toggle(now)
                self.app.persist()
        elif key == BACK:
            if kind == EV_PRESS:
                self.close()
        elif kind in (EV_DOWN, EV_REPEAT):
            self._scroll(1 if key == DOWN else -1, now)
        return True

    def _scroll(self, d, now):
        to = max(0, min(self.first + d, len(self.rows) + 1 - ROWS))
        if to != self.first:
            self._slide = (now, self._offset(now))
            self.first = to

    def _offset(self, now):
        to = self.first * ROW_H
        s = self._slide
        return to if s is None else M.tween(now, s[0], M.FAST, s[1], to)

    def interval(self, now):
        if self._slide and M.active(now, self._slide[0], M.FAST):
            return M.FRAME_MS
        return 47 if self.app.sw.running else 0

    def hints(self, now):
        return ("pause" if self.app.sw.running else "play"), "back"

    def draw(self, fb, now):
        px = self._offset(now)
        i = px // ROW_H
        y = TOP - px % ROW_H
        while i <= len(self.rows) and y <= T.BOTTOM:
            self._row(fb, i, y, now)
            i += 1
            y += ROW_H
        if px % ROW_H:                  # rows part-way: clip the list to rows TOP..BOTTOM
            fb.fill_rect(0, 0, T.RAIL, TOP, 0)
            fb.fill_rect(0, T.BOTTOM + 1, T.RAIL, T.H - T.BOTTOM - 1, 0)
        Wg.header(fb, tr("laps"))
        T.S.draw(fb, tr("total") % lap_str(self.app.sw.elapsed(now)), T.RIGHT, T.TOP, 1, RIGHT)
        Wg.scrollbar(fb, px, ROWS * ROW_H, (len(self.rows) + 1) * ROW_H)

    def _row(self, fb, i, y, now):
        sw = self.app.sw
        ty = y + CAP - 1
        if i == 0:
            T.M.draw(fb, "%d" % (sw.laps + 1), T.LEFT, ty)
            if sw.running:
                icons.draw(fb, "tri", MARK_X, y + CAP + 1)
            T.M.draw(fb, lap_str(sw.current_lap(now)), T.RIGHT, ty, 1, RIGHT)
            return
        r = self.rows[i - 1]
        T.M.draw(fb, "%d" % r[0] if r[0] == r[1] else "%d-%d" % (r[0], r[1]), T.LEFT, ty)
        if r is self.best or r is self.worst:
            T.S.draw(fb, tr("fastest" if r is self.best else "slowest"), MARK_X, y + CAP + 1)
        T.M.draw(fb, lap_str(r[2]), T.RIGHT, ty, 1, RIGHT)
