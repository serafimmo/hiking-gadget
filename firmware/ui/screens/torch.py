# The torch: the whole panel lit at the highest contrast (app.py raises it while this overlay
# is open). '#' switches between steady light and SOS, any other key closes it. It goes out by
# itself 5 minutes after the last key. The timer alarm simply takes its place.
from core.buttons import EV_DOWN, OK
from ui.screens.sheet import Overlay

OFF_MS = 300000
UNIT_MS = 200                   # a Morse dot; a dash is 3, gaps are 1 / 3 / 7 units
# S O S as light, dark, light... in units; the last dark one is the gap between words
SOS = (1, 1, 1, 1, 1, 3, 3, 1, 3, 1, 3, 3, 1, 1, 1, 1, 1, 7)
SOS_MS = sum(SOS) * UNIT_MS
LEAD_MS = 3 * UNIT_MS           # after the steady light: a dark gap, or the first dot is lost


def sos_at(t):
    """(lit, ms until it changes) at t ms from the start of the signal."""
    if t < 0:
        return False, -t
    t %= SOS_MS
    lit = True
    for n in SOS:
        n *= UNIT_MS
        if t < n:
            return lit, n - t
        t -= n
        lit = not lit
    return False, 1


class Torch(Overlay):
    slide_in = slide_out = False        # a lamp is on or off

    def __init__(self, app, now):
        super().__init__(app, now)
        self.off_at = now + OFF_MS
        self.sos = None                 # start of the signal, None = steady light

    def keep_on(self, now):
        return True

    def interval(self, now):
        left = max(1, self.off_at - now)
        if self.sos is None:
            return left
        return min(left, sos_at(now - self.sos)[1])

    def on_key(self, kind, key, now):
        if kind == EV_DOWN:             # the '#' that opened it is still held: no new press
            if key == OK:
                self.sos = now + LEAD_MS if self.sos is None else None
                self.off_at = now + OFF_MS
            else:
                self.app.buttons.swallow_held()     # its release must not reach the clock
                self.close()
        return True

    def draw(self, fb, now):
        if now >= self.off_at:
            self.close()
            return
        fb.fill(1 if self.sos is None or sos_at(now - self.sos)[0] else 0)
