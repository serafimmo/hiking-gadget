# Timer: '*' picks the preset, '#' starts / pauses / resumes, '*' resets while paused.
# The countdown lives in services/timer.py and fires even with this screen closed.
# Motion: the preset pill glides to the next preset; on start the preset row rolls up out of
# its slot and the "5 min" label with its bar rolls in (reset: the same roll downwards).
# The big digits never move.
import framebuf

from core.buttons import BACK, EV_PRESS, OK
from services import timer as tm
from ui import gfx
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.base import Screen

PILL_W = 17                                 # fits "60" with 3 px each side, odd = exact centre
STEP = 20                                   # preset centres 10, 30 .. 110: pills span 2..118
PILL_H = 11                                 # 2 blank rows around the 7-row caps
PILL_Y = T.BOTTOM + 1 - PILL_H              # 51..61
TIME_Y = T.centre(7, PILL_Y - 2, 24)        # 16 in every state, the digits never jump
LABEL_Y = T.BOTTOM - T.S_UP                 # preset label caps 56..61 while counting
BAR_Y = LABEL_Y + 2                         # 2-row bar centred on the label caps (58..59)
SLOT_TOP = TIME_Y + 24                      # first row under the digits (40)
ROLL = PILL_H + 3                           # preset row and label row as two rows of one list:
                                            # the outgoing row is gone before the ease-out tail;
                                            # it is clipped above row 51, the digits stay on top

_PILL = None                                # pill scratch (34 bytes), allocated on first glide


def bar_x():
    """Left edge of the progress bar: fixed for a language, so the bar does not jump; an even
    x makes the dotted track end on x 118."""
    return (T.LEFT + T.S.width(tr("n_min") % 60) + 7) & ~1


def mmss(ms):
    s = (ms + 999) // 1000          # count down in whole seconds, reach 00:00 at the end
    if s >= 3600:
        return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)
    return "%02d:%02d" % (s // 60, s % 60)


def pill_x(i):
    return STEP // 2 + i * STEP - PILL_W // 2


class TimerScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self._glide = None      # (t0, pill x at t0, duration): the pill moving to t.idx
        self._roll = None       # (t0, slot position at t0, bar permille to show while leaving)

    def on_key(self, kind, key, now):
        t = self.app.timer
        if kind != EV_PRESS:
            return False
        done = False
        if key == OK:
            if t.state == tm.RUN:
                done = t.pause(now)
            else:
                pos, idle = self._slot(now), t.state == tm.IDLE
                done = t.start(now)
                if done and idle:
                    self._roll = (now, pos, None)
        elif key == BACK:
            if t.state == tm.IDLE:
                x = self._pill_x(now)
                done = t.select_next()
                if done:
                    self.app.settings.set("timer_i", t.idx)
                    far = abs(pill_x(t.idx) - x) > STEP     # the wrap 60 -> 1 crosses the row
                    self._glide = (now, x, M.BASE if far else M.FAST)
            elif t.state == tm.PAUSE:
                pos, bar = self._slot(now), t.progress_permille(now)
                t.reset()
                self._roll = (now, pos, bar)
                done = True
        if done:
            self.app.persist()
        return done

    def interval(self, now):
        if self._glide and M.active(now, self._glide[0], self._glide[2]) \
                or self._roll and M.active(now, self._roll[0], M.BASE):
            return M.FRAME_MS
        t = self.app.timer
        if t.state == tm.RUN:
            return (t.end - now) % 1000 + 1
        return self.app.ms_to_blink_edge(now) if t.state == tm.PAUSE else 0

    def hints(self, now):
        st = self.app.timer.state
        if st == tm.RUN:
            return "pause", None
        if st == tm.PAUSE:
            return "play", "reset"
        return "play", "next"

    def _slot(self, now):
        """Bottom slot position 0..1000 (eased): 0 = preset row, 1000 = label and bar."""
        to = 0 if self.app.timer.state == tm.IDLE else 1000
        r = self._roll
        if r is None:
            return to
        p = M.progress(now, r[0], M.BASE)
        if p >= 1000:
            self._roll = None
            return to
        return M.lerp(r[1], to, M.ease_out(p))

    def _pill_x(self, now):
        to = pill_x(self.app.timer.idx)
        g = self._glide
        if g is None:
            return to
        p = M.progress(now, g[0], g[2])
        if p >= 1000:
            self._glide = None
            return to
        return M.lerp(g[1], to, M.ease_out(p))

    def draw(self, fb, now):
        a = self.app
        t = a.timer
        Wg.header(fb, tr("timer"))
        if t.state == tm.RUN and a.clock_known():
            f = a.local_at(t.end)
            T.S.draw(fb, tr("ends") % (f[3], f[4]), T.RIGHT, T.TOP, 1, RIGHT)
        elif t.state == tm.PAUSE:
            T.S.draw(fb, tr("paused"), T.RIGHT, T.TOP, 1, RIGHT)
        pos = self._slot(now)
        if pos == 0:
            self._presets(fb, t.idx, now)
        elif pos == 1000:
            self._label(fb, now, 0, self._roll[2] if self._roll else None)
        else:                       # rigid roll: the rows move together inside the slot
            d = ROLL * pos // 1000
            self._presets(fb, t.idx, now, -d)
            self._label(fb, now, ROLL - d, self._roll[2])
            fb.fill_rect(0, PILL_Y - ROLL, T.RAIL, ROLL, 0)            # clip: digits drawn after
            fb.fill_rect(0, T.BOTTOM + 1, T.RAIL, T.H - T.BOTTOM - 1, 0)
        if not (t.state == tm.PAUSE and not a.blink(now)):
            T.L.draw(fb, mmss(t.remaining(now)), T.CX, TIME_Y, 1, CENTER)

    def _label(self, fb, now, dy=0, bar=None):
        t = self.app.timer
        T.S.draw(fb, tr("n_min") % tm.PRESETS_MIN[t.idx], T.LEFT, LABEL_Y + dy)
        x = bar_x()
        gfx.bar(fb, x, BAR_Y + dy, T.RIGHT - x, 2, t.progress_permille(now) if bar is None else bar)

    def _presets(self, fb, sel, now, dy=0):
        """Six presets in equal cells across the content width; the chosen one in a pill
        whose bottom sits on the grid line. While the pill glides it is a window: the numbers
        stay put and show inverted where it covers them."""
        y = PILL_Y + dy
        px = self._pill_x(now)
        if px == pill_x(sel):
            for i, m in enumerate(tm.PRESETS_MIN):
                cx = STEP // 2 + i * STEP
                s = "%d" % m
                if i == sel:
                    Wg.text_in_pill(fb, T.M, s, cx - PILL_W // 2, y, PILL_W, PILL_H, 1, 7)
                else:
                    T.M.draw(fb, s, cx, y + 2 - 1, 1, CENTER)
            return
        global _PILL
        if _PILL is None:
            _PILL = bytearray(PILL_W * ((PILL_H + 7) >> 3))
        tb = framebuf.FrameBuffer(_PILL, PILL_W, PILL_H, framebuf.MONO_VLSB)
        tb.fill(0)
        Wg.pill(tb, 0, 0, PILL_W, PILL_H)
        for i, m in enumerate(tm.PRESETS_MIN):
            cx = STEP // 2 + i * STEP
            s = "%d" % m
            T.M.draw(fb, s, cx, y + 1, 1, CENTER)
            T.M.draw(tb, s, cx - px, 1, 0, CENTER)          # tb clips to the pill
        fb.blit(tb, px, y)                                  # opaque: the pill and its numbers
