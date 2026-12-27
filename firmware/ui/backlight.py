# The panel's contrast: ramps from where it is to a new level, one I2C command per change,
# never waiting for or delaying a frame. The light grows with the value, the eye sees about
# its cube root: stepping in cube roots looks even.
from ui import motion as M


def _cbrt(n):
    r = 0
    while (r + 1) * (r + 1) * (r + 1) <= n:
        r += 1
    return r


class Backlight:
    def __init__(self, hal):
        self.hal = hal
        self.v = -1                 # contrast on the panel (-1: unknown, send the next value)
        self._ramp = None

    def dark(self):
        """The panel was switched off: the next ramp starts from 0."""
        self.v, self._ramp = -1, None

    def to(self, now, target, dur, ease):
        a = max(0, self.v)
        self._ramp = (now, dur, ease, a, target, _cbrt(a << 12), _cbrt(target << 12))

    def active(self):
        return self._ramp is not None

    def step(self, now):
        if self._ramp is None:
            return
        t0, dur, ease, a, b, ra, rb = self._ramp
        p = M.progress(now, t0, dur)
        r = M.lerp(ra, rb, ease(p))
        v = b if p >= 1000 else max(min(a, b), min(max(a, b), r * r * r >> 12))
        if v != self.v:
            self.v = v
            self.hal.contrast(v)
        if p >= 1000:
            self._ramp = None
