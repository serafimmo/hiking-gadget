# Compass: calibration (hard + soft iron, axis-scale approximation), heading with
# declination, smoothing, and a spring-damped needle angle for the UI.
# No accelerometer on board: the heading is only right while the gadget is held level.
import math

TARGET_SPAN = 6000     # LSB at the 2 G range (~12000 LSB/G); Earth field ~0.5 G
MIN_SAMPLES = 150
ALPHA = 0.3            # vector low-pass per sample (~20 Hz)


def wrap3600(v):
    return v % 3600


def diff16(a, b):
    """Shortest signed difference a-b for angles in 1/16 degree (range -2880..2879)."""
    return (a - b + 2880) % 5760 - 2880


class Calibrator:
    def __init__(self):
        self.lo = [32767, 32767, 32767]
        self.hi = [-32768, -32768, -32768]
        self.n = 0

    def feed(self, x, y, z):
        v = (x, y, z)
        for i in range(3):
            if v[i] < self.lo[i]:
                self.lo[i] = v[i]
            if v[i] > self.hi[i]:
                self.hi[i] = v[i]
        self.n += 1

    def spans(self):
        return [max(0, self.hi[i] - self.lo[i]) for i in range(3)]

    def progress(self):
        """0..100: how well all three axes have been swept."""
        if self.n == 0:
            return 0
        p = min(self.spans()) * 100 // TARGET_SPAN
        if self.n < MIN_SAMPLES:
            p = min(p, self.n * 100 // MIN_SAMPLES)
        return min(100, p)

    def result(self):
        """[ox, oy, oz, gx, gy, gz]: offsets in LSB, gains in 1/1024."""
        s = self.spans()
        avg = (s[0] + s[1] + s[2]) // 3
        off = [(self.hi[i] + self.lo[i]) // 2 for i in range(3)]
        gains = [avg * 1024 // s[i] if s[i] else 1024 for i in range(3)]
        return off + gains


class Compass:
    def __init__(self, mount=(0, 1, 1, 1)):
        self.mount = mount          # (forward axis, sign, left axis, sign), axes 0=x 1=y 2=z
        self.cal = None
        self.vx = None
        self.vy = None
        self.heading10 = None       # true heading, tenths of degree
        self.disp16 = None          # animated angle, 1/16 degree
        self.vel = 0.0

    def set_cal(self, cal):
        self.cal = cal if cal and len(cal) == 6 else None

    def feed(self, x, y, z, decl10):
        v = [x, y, z]
        if self.cal:
            c = self.cal
            for i in range(3):
                v[i] = (v[i] - c[i]) * c[3 + i] / 1024
        fa, fs, la, ls = self.mount
        hx, hy = v[fa] * fs, v[la] * ls
        if self.vx is None:
            self.vx, self.vy = hx, hy
        else:
            self.vx += (hx - self.vx) * ALPHA
            self.vy += (hy - self.vy) * ALPHA
        if self.vx == 0 and self.vy == 0:
            return
        deg = math.degrees(math.atan2(self.vy, self.vx))
        self.heading10 = wrap3600(int(deg * 10 + 0.5) + decl10)

    def animate(self, dt_ms):
        """Advance the needle toward the heading; returns the angle in 1/16 degree."""
        if self.heading10 is None:
            return None
        target = self.heading10 * 16 // 10
        if self.disp16 is None:
            self.disp16 = target
            return target
        dt = min(dt_ms, 100) / 1000
        k = 60.0                                   # stiffness; damping is critical (2*sqrt(k))
        err = diff16(target, int(self.disp16))
        acc = k * err - 2 * math.sqrt(k) * self.vel
        self.vel += acc * dt
        self.disp16 = (self.disp16 + self.vel * dt) % 5760
        return int(self.disp16) % 5760

    def reset_motion(self):
        self.disp16 = None
        self.vel = 0.0


def cardinal(heading10):
    """Index of the side of the world: 0 = N, 1 = NE ... 7 = NW (names: tr("cardinals"))."""
    return (heading10 + 225) // 450 % 8
