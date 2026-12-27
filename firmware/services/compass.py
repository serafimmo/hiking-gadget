# Compass: calibration (hard + soft iron, axis-scale approximation), heading with
# declination, smoothing, and a spring-damped needle angle for the UI.
# No accelerometer on board: the heading is only right while the gadget is held level.
import math

TARGET_SPAN = 6000     # LSB at the 2 G range (~12000 LSB/G); Earth field ~0.5 G
MIN_SAMPLES = 150
ALPHA = 0.3            # vector low-pass per sample (~20 Hz)

# How good a calibration is. The corrected field must have the same strength whichever way the
# gadget points, so the error is the rms deviation from a sphere, in 1/1000 of the field. At
# 55 degrees north only a third of the field is horizontal: 1 % of error is up to 2 degrees of
# heading at worst. A well turned QMC5883L with offsets and gains only should end at 1..3 %.
GOOD_ERR = 30          # up to this: good
FAIR_ERR = 80          # up to this: fair, above: poor
ERR_HYST = 10          # a verdict once given is lost only past its limit plus this
GOOD_SPAN = 75         # %, narrowest axis to widest: less means one axis was not turned over
SPAN_HYST = 5
STEP_LSB = 150         # samples closer than this (about 1.5 degrees) to the last one do not
MIN_POSES = 40         # count for the error: resting in one pose must not outweigh the rest
GOOD, FAIR, POOR = 2, 1, 0

# Metal or a magnet nearby: the field differs from the calibrated one. The sensor noise is under
# 1 %, a fair calibration wanders by up to ~15 %, a trip across the country changes the field by
# ~10 %; a phone or a knife at a hand's width easily makes 20 % and more.
WARN_ON = 200          # 1/1000 of the calibrated field
WARN_OFF = 120
ON_SAMPLES = 15        # in a row, 40 ms each: 0.6 s to appear, 1 s to go
OFF_SAMPLES = 25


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
        self.last = None            # last pose that counted for the error
        self.poses = 0
        # Running sums of f[i] * f[j], i <= j, over f = (x2, y2, z2, x, y, z, 1): enough to get
        # the error for any offsets and gains later without keeping the samples. Exact ints.
        self.sums = [0] * 28

    def feed(self, x, y, z):
        v = (x, y, z)
        for i in range(3):
            if v[i] < self.lo[i]:
                self.lo[i] = v[i]
            if v[i] > self.hi[i]:
                self.hi[i] = v[i]
        self.n += 1
        p = self.last
        if p is None or abs(x - p[0]) + abs(y - p[1]) + abs(z - p[2]) >= STEP_LSB:
            self.last = v
            self.poses += 1
            f = (x * x, y * y, z * z, x, y, z, 1)
            m = self.sums
            k = 0
            for i in range(7):
                for j in range(i, 7):
                    m[k] += f[i] * f[j]
                    k += 1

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
        """[ox, oy, oz, gx, gy, gz, field]: offsets in LSB, gains in 1/1024, strength of the
        corrected field in LSB (calibrations saved before v3 have no field)."""
        s = self.spans()
        avg = (s[0] + s[1] + s[2]) // 3
        off = [(self.hi[i] + self.lo[i]) // 2 for i in range(3)]
        gains = [avg * 1024 // s[i] if s[i] else 1024 for i in range(3)]
        w = self._weights(off, gains)
        r2 = 0
        for i in range(7):                      # sums of f[i] * 1 are the last of each row
            r2 += w[i] * self.sums[i * (13 - i) // 2 + 6]
        field = int(math.sqrt(r2 // max(1, self.poses) >> 20))
        return off + gains + [field]

    def _weights(self, off, gains):
        """w: the squared strength of a corrected sample is sum(w * f), in 2 ** -20 LSB2."""
        g = [a * a for a in gains]
        return g + [-2 * g[i] * off[i] for i in range(3)] + \
            [sum([g[i] * off[i] * off[i] for i in range(3)])]

    def error(self):
        """Rms deviation of the corrected samples from a sphere, 1/1000 of its radius."""
        s = self.spans()
        radius = (s[0] + s[1] + s[2]) // 6      # the gains stretch every axis to this
        if not self.poses or not radius:
            return 1000
        c = self.result()
        w = self._weights(c[:3], c[3:6])
        q0 = radius * radius << 20
        q1 = q2 = k = 0                         # sums of q and q * q over the samples
        for i in range(7):
            for j in range(i, 7):
                q2 += w[i] * w[j] * self.sums[k] * (1 if i == j else 2)
                if j == 6:
                    q1 += w[i] * self.sums[k]
                k += 1
        # mean of (q / q0 - 1) ** 2 in millionths; the radius deviates half as much as its square
        ppm = (q2 - 2 * q0 * q1 + self.poses * q0 * q0) * 1000000 // (self.poses * q0 * q0)
        return min(1000, int(math.sqrt(max(0, ppm))) // 2)

    def grade(self, was=None):
        """GOOD, FAIR or POOR; `was` is the last verdict, it does not flip on a small change."""
        s = self.spans()
        e = self.error()
        keep = was == GOOD
        if self.poses >= MIN_POSES and e <= GOOD_ERR + keep * ERR_HYST and \
                min(s) * 100 >= max(s) * (GOOD_SPAN - keep * SPAN_HYST):
            return GOOD
        return FAIR if e <= FAIR_ERR + (was is not None and was >= FAIR) * ERR_HYST else POOR


class Compass:
    def __init__(self, mount=(0, 1, 1, 1)):
        self.mount = mount          # (forward axis, sign, left axis, sign), axes 0=x 1=y 2=z
        self.cal = None
        self.field = None           # calibrated field strength, None = unknown
        self.strength = None        # measured one, smoothed
        self.disturbed = False      # metal or a magnet nearby
        self._count = 0             # samples in a row that speak against `disturbed`
        self.vx = None
        self.vy = None
        self.heading10 = None       # true heading, tenths of degree
        self.disp16 = None          # animated angle, 1/16 degree
        self.vel = 0.0

    def set_cal(self, cal):
        self.cal = cal if cal and len(cal) in (6, 7) else None
        field = cal[6] if self.cal and len(cal) == 7 and cal[6] > 0 else None
        if field != self.field:
            self.field = field
            self._watch_reset()

    def _watch_reset(self):
        self.strength = None
        self.disturbed = False
        self._count = 0

    def _watch(self, v):
        """Compare the strength of the corrected sample with the calibrated one."""
        m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if self.strength is None:
            self.strength = m
        self.strength += (m - self.strength) * ALPHA
        dev = abs(self.strength - self.field) * 1000 / self.field
        against = dev < WARN_OFF if self.disturbed else dev > WARN_ON
        self._count = self._count + 1 if against else 0
        if self._count >= (OFF_SAMPLES if self.disturbed else ON_SAMPLES):
            self.disturbed = not self.disturbed
            self._count = 0

    def feed(self, x, y, z, decl10):
        v = [x, y, z]
        if self.cal:
            c = self.cal
            for i in range(3):
                v[i] = (v[i] - c[i]) * c[3 + i] / 1024
            if self.field:
                self._watch(v)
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
        self._watch_reset()


def cardinal(heading10):
    """Index of the side of the world: 0 = N, 1 = NE ... 7 = NW (names: tr("cardinals"))."""
    return (heading10 + 225) // 450 % 8
