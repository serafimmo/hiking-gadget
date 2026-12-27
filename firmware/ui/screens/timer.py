# Timer: '*' picks the slot, '#' starts / pauses / resumes, '*' adds a minute while running and
# resets while paused. The seventh slot is the user's own duration: '*' held opens its editor
# (UP/DOWN change the minutes, faster while held, '#' starts right away, '*' cancels).
# The countdown lives in services/timer.py and fires even with this screen closed.
# Motion: the pill glides to the next slot. The bottom line is one of three rows (presets, the
# editor's scale, label and bar); a change rolls the old one out of the line and the new one in.
# The big digits never move: only the ones that change roll, for +1 min and in the editor.
import framebuf

from core.buttons import BACK, DOWN, EV_DOWN, EV_LONG, EV_PRESS, EV_REPEAT, OK, UP
from services import timer as tm
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.base import Screen

# Slots: six presets, a dotted rule, the own duration. The numbers stand in equal gaps, not in
# equal cells: seven cells would leave no room for three digits.
PAD = 3                                     # pill edge to number, both sides
GAP = 7                                     # between two preset numbers
OWN_W = 23                                  # own slot: fits "599" with PAD each side
OWN_X = T.RIGHT - OWN_W                     # 96..118
RULE_X = OWN_X - 4                          # 2-3 blank columns to the pills on both sides
PILL_H = 11                                 # 2 blank rows around the 7-row caps
PILL_Y = T.BOTTOM + 1 - PILL_H              # 51..61
TIME_Y = T.centre(7, PILL_Y - 2, 24)        # 16 in every state, the digits never jump
LABEL_Y = T.BOTTOM - T.S_UP                 # preset label caps 56..61 while counting
BAR_Y = LABEL_Y + 2                         # 2-row bar centred on the label caps (58..59)
SLOT_TOP = TIME_Y + 24                      # first row under the digits (40)
ROLL = PILL_H + 3                           # two bottom rows as two rows of one list:
                                            # the outgoing row is gone before the ease-out tail;
                                            # it is clipped above row 51, the digits stay on top
TICK = 4                                    # scale of the editor: px per minute

SLOTS, SCALE, LABEL = 0, 1, 2               # what the bottom line shows

# (step in minutes, for how many repeats): the longer the key is held, the faster
STEPS = ((1, 8), (5, 9), (15, 9999))

_PILL = None                                # pill scratch (46 bytes), allocated on first glide


def dur_str(m):
    """Minutes as text: '5 min', '2 h', '1 h 30 min'."""
    if m <= 60:
        return tr("n_min") % m
    return tr("h_min") % (m // 60, m % 60) if m % 60 else tr("n_h") % (m // 60)


def bar_x(m=60):
    """Left edge of the progress bar: the same for every label up to "60 min", so the bar does
    not jump; an even x makes the dotted track end on x 118."""
    w = max(T.S.width(tr("n_min") % 60), T.S.width(dur_str(m)))
    return (T.LEFT + w + 7) & ~1


def mmss(ms):
    s = (ms + 999) // 1000          # count down in whole seconds, reach 00:00 at the end
    if s >= 3600:
        return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)
    return "%02d:%02d" % (s // 60, s % 60)


def _slot_boxes():
    out = []
    x = T.LEFT
    for m in tm.PRESETS_MIN:
        w = T.M.width("%d" % m)
        out.append((x, w + 2 * PAD))
        x += w + GAP
    out.append((OWN_X, OWN_W))
    return out


BOXES = _slot_boxes()                       # (pill x, pill width) of every slot


def pill_x(i):
    return BOXES[i][0]


def step_to(m, d, rep):
    """Next value of the editor: d = +1 / -1, rep = repeats since the key went down (0 = the
    press itself). Big steps land on round values; the ends hold."""
    for step, n in STEPS:
        if rep <= n:
            break
        rep -= n
    m = (m // step + 1) * step if d > 0 else (m - 1) // step * step
    return max(1, min(tm.OWN_MAX, m))


class TimerScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self._glide = None      # (t0, pill x at t0, duration, pill width at t0): moving to t.idx
        self._roll = None       # (t0, position at t0, target, upper row, lower row, bar)
        self._num = None        # (t0, old digits or None = one minute less, down): digits rolling
        self._tape = None       # (t0, from px): the scale gliding to the new value
        self._add = None        # (t0, bar permille before the added minute)
        self.edit = None        # minutes in the editor, None = closed
        self._rep = 0

    @property
    def captures_nav(self):
        return self.edit is not None

    def leave(self, now):
        self.edit = self._roll = self._num = None

    # --- keys ----------------------------------------------------------------------------
    def on_key(self, kind, key, now):
        if self.edit is not None:
            return self._edit_key(kind, key, now)
        t = self.app.timer
        if kind == EV_LONG and key == BACK and t.state == tm.IDLE:
            self._change(now, SLOTS, SCALE, 1000)
            self._digits(now, mmss(t.duration()), mmss(t.own * tm.MIN_MS), False)
            self.edit = t.own
            self._tape = None
            return True
        if kind != EV_PRESS:
            return False
        done = False
        if key == OK:
            if t.state == tm.RUN:
                done = t.pause(now)
            else:
                idle = t.state == tm.IDLE
                done = t.start(now)
                if done and idle:
                    self._change(now, SLOTS, LABEL, 1000)
        elif key == BACK:
            if t.state == tm.IDLE:
                x, w = self._pill(now)
                done = t.select_next()
                if done:
                    self.app.settings.set("timer_i", t.idx)
                    # the wrap to the first slot crosses the whole row
                    self._glide = (now, x, M.FAST if t.idx else M.BASE, w)
            elif t.state == tm.RUN:
                bar = t.progress_permille(now)
                done = t.add_minute(now)
                if done:
                    self._num = (now, None, False)
                    self._add = (now, bar)
            elif t.state == tm.PAUSE:
                self._change(now, SLOTS, LABEL, 0, t.progress_permille(now))
                t.reset()
                done = True
        if done:
            self.app.persist()
        return done

    def _edit_key(self, kind, key, now):
        t = self.app.timer
        if key in (UP, DOWN):
            if kind in (EV_DOWN, EV_REPEAT):
                self._rep = self._rep + 1 if kind == EV_REPEAT else 0
                old = self.edit
                new = step_to(old, 1 if key == UP else -1, self._rep)
                if new != old:
                    self._tape = (now, self._tape_px(now))
                    self._digits(now, mmss(old * tm.MIN_MS), mmss(new * tm.MIN_MS), key == UP)
                    self.edit = new
        elif kind == EV_PRESS and key == OK:
            t.set_own(self.edit)
            self.app.settings.set("timer_min", t.own)
            self.app.settings.set("timer_i", t.idx)
            t.start(now)
            self._change(now, SCALE, LABEL, 1000)
            self._glide = None
            self.edit = None
            self.app.persist()
        elif kind == EV_PRESS and key == BACK:
            self._change(now, SLOTS, SCALE, 0)
            self._digits(now, mmss(self.edit * tm.MIN_MS), mmss(t.duration()), True)
            self.edit = None
        return True

    # --- motion --------------------------------------------------------------------------
    def _change(self, now, upper, lower, to, bar=None):
        """The bottom line goes from one row to another; turning back starts where it is."""
        r = self._roll
        pos = 1000 - to
        if r and (r[3], r[4]) == (upper, lower):
            pos = self._pos(now)
        self._roll = (now, pos, to, upper, lower, bar)

    def _pos(self, now):
        r = self._roll
        return M.tween(now, r[0], M.BASE, r[1], r[2])

    def _digits(self, now, old, new, down):
        self._num = (now, old, down) if old != new else None

    def _tape_px(self, now):
        to = self.edit * TICK
        g = self._tape
        return to if g is None else M.tween(now, g[0], M.FAST, g[1], to)

    def _pill(self, now):
        """(x, width) of the pill right now."""
        x, w = BOXES[self.app.timer.idx]
        g = self._glide
        if g is None:
            return x, w
        p = M.progress(now, g[0], g[2])
        if p >= 1000:
            self._glide = None
            return x, w
        e = M.ease_out(p)
        return M.lerp(g[1], x, e), M.lerp(g[3], w, e)

    def interval(self, now):
        for an, dur in ((self._glide, self._glide and self._glide[2]), (self._roll, M.BASE),
                        (self._num, M.FAST), (self._tape, M.FAST), (self._add, M.FAST)):
            if an and M.active(now, an[0], dur):
                return M.FRAME_MS
        a = self.app
        if self.edit is not None:               # "ends" follows the clock
            return 60003 - a.hal.wall_ms() % 60000 if a.clock_known() else 0
        t = a.timer
        if t.state == tm.RUN:
            return (t.end - now) % 1000 + 1
        return a.ms_to_blink_edge(now) if t.state == tm.PAUSE else 0

    def hints(self, now):
        if self.edit is not None:
            return "play", "back"
        t = self.app.timer
        if t.state == tm.RUN:
            return "pause", ("plus1" if t.can_add() else None)
        if t.state == tm.PAUSE:
            return "play", "reset"
        return "play", "next"

    def holds(self, now):
        return False, self.edit is None and self.app.timer.state == tm.IDLE

    # --- drawing -------------------------------------------------------------------------
    def draw(self, fb, now):
        a = self.app
        t = a.timer
        Wg.header(fb, tr("timer"))
        end = t.end if t.state == tm.RUN else None
        if self.edit is not None:
            end = now + self.edit * tm.MIN_MS
            Wg.step_hints(fb)
        if end is not None and a.clock_known():
            f = a.local_at(end)
            T.S.draw(fb, tr("ends") % (f[3], f[4]), T.RIGHT, T.TOP, 1, RIGHT)
        elif t.state == tm.PAUSE:
            T.S.draw(fb, tr("paused"), T.RIGHT, T.TOP, 1, RIGHT)
        self._bottom(fb, now)
        if not (t.state == tm.PAUSE and not a.blink(now)):
            self._time(fb, now)

    def _time(self, fb, now):
        t = self.app.timer
        ms = t.remaining(now) if self.edit is None else self.edit * tm.MIN_MS
        new = mmss(ms)
        x = T.CX - (T.L.width(new) >> 1)
        n = self._num
        e = M.ease_out(M.progress(now, n[0], M.FAST)) if n else 1000
        if e >= 1000:
            self._num = None
            T.L.draw(fb, new, x, TIME_Y)
            return
        old = mmss(max(0, ms - tm.MIN_MS)) if n[1] is None else n[1]
        Wg.roll_text(fb, T.L, old, new, T.CX - (T.L.width(old) >> 1), x, TIME_Y, e, n[2])

    def _bottom(self, fb, now):
        r = self._roll
        if r is not None:
            if M.active(now, r[0], M.BASE):     # rigid roll: both rows move together
                d = ROLL * self._pos(now) // 1000
                self._line(fb, now, r[3], -d, r[5])
                self._line(fb, now, r[4], ROLL - d, r[5])
                fb.fill_rect(0, PILL_Y - ROLL, T.RAIL, ROLL, 0)        # clip: digits drawn after
                fb.fill_rect(0, T.BOTTOM + 1, T.RAIL, T.H - T.BOTTOM - 1, 0)
                return
            self._roll = None
        self._line(fb, now, SCALE if self.edit is not None else
                   SLOTS if self.app.timer.state == tm.IDLE else LABEL, 0, None)

    def _line(self, fb, now, what, dy, bar):
        if what == SLOTS:
            self._presets(fb, self.app.timer.idx, now, dy)
        elif what == SCALE:
            self._scale(fb, now, dy)
        else:
            self._label(fb, now, dy, bar)

    def _label(self, fb, now, dy=0, bar=None):
        t = self.app.timer
        m = t.total // tm.MIN_MS
        T.S.draw(fb, dur_str(m), T.LEFT, LABEL_Y + dy)
        x = bar_x(m)
        if bar is None:
            bar = t.progress_permille(now)
            g = self._add
            if g:                               # the added minute draws the bar back
                bar = M.tween(now, g[0], M.FAST, g[1], bar)
        gfx.bar(fb, x, BAR_Y + dy, T.RIGHT - x, 2, bar)

    def _scale(self, fb, now, dy=0):
        """The editor's minutes as a scale sliding under a fixed mark: 1 px a minute mark,
        taller every 5 and 15. It ends where the range ends."""
        m = self.edit if self.edit is not None else self.app.timer.own
        px = self._tape_px(now) if self.edit is not None else m * TICK
        y = T.BOTTOM + dy
        k = max(1, (px - (T.CX - T.LEFT) + TICK - 1) // TICK)
        while k <= tm.OWN_MAX:
            x = T.CX + k * TICK - px
            if x >= T.RIGHT:
                break
            h = 2 if k % 5 else (6 if k % 15 == 0 else 4)
            gfx.vline(fb, x, y + 1 - h, h)
            k += 1
        icons.draw(fb, "down", T.CX - 2, PILL_Y + dy)

    def _presets(self, fb, sel, now, dy=0):
        """The seven slots; the chosen one in a pill whose bottom sits on the grid line. While
        the pill glides it is a window: the numbers stay put and show inverted where it covers
        them."""
        y = PILL_Y + dy
        t = self.app.timer
        px, pw = self._pill(now)
        for i, (x, w) in enumerate(BOXES):
            if i != sel or (px, pw) != BOXES[sel]:
                T.M.draw(fb, "%d" % t.minutes(i), x + (w >> 1), y + 1, 1, CENTER)
        gfx.dots_v(fb, RULE_X, y + 1, PILL_H - 2, 2)
        if (px, pw) == BOXES[sel]:
            Wg.text_in_pill(fb, T.M, "%d" % t.minutes(sel), px, y, pw, PILL_H, 1, 7)
            return
        global _PILL
        if _PILL is None:
            _PILL = bytearray(OWN_W * ((PILL_H + 7) >> 3))
        tb = framebuf.FrameBuffer(_PILL, pw, PILL_H, framebuf.MONO_VLSB)
        tb.fill(0)
        Wg.pill(tb, 0, 0, pw, PILL_H)
        for i, (x, w) in enumerate(BOXES):
            T.M.draw(tb, "%d" % t.minutes(i), x + (w >> 1) - px, 1, 0, CENTER)     # clipped to it
        fb.blit(tb, px, y)                                  # opaque: the pill and its numbers
