# Temperature / humidity from the SHT45: measured while the screen is on, plus one reading per
# history slot while it is off (sample). Optional periodic heater pulse against condensation, dew
# point. Values are fixed-point ints (tenths of degC / %RH) so the UI renders identically on the
# PC and the device.
import math

PERIOD_MS = 5000          # sampling period while the screen is on
SETTLE_MS = 30000         # after a heater pulse the sensor reads warm for a while
STALE_MS = 60000          # older readings are shown as "--"


def dew_point10(t10, rh10):
    """Magnus formula (a=17.62, b=243.12 degC), tenths of degC; None if RH is 0."""
    if rh10 <= 0:
        return None
    t = t10 / 10
    g = math.log(rh10 / 1000) + 17.62 * t / (243.12 + t)
    return int(round(243.12 * g / (17.62 - g) * 10))


class Climate:
    def __init__(self, sensor):
        self.sensor = sensor        # object with read() -> (t_milliC, rh_milli) and heat()
        self.t10 = None             # with the user's offset
        self.raw10 = None           # as measured, for the history
        self.rh10 = None
        self.dew10 = None
        self.t_read = None          # mono ms of the last good reading
        self.next_at = 0
        self.heat_at = None
        self.settle_until = 0
        self.errors = 0

    def poll(self, now, offset10, heat_min):
        """Call often while the screen is on; samples when due. Returns True on new data."""
        if self.sensor is None:
            return False
        if heat_min and self.heat_at is None:
            self.heat_at = now + heat_min * 60000
        if heat_min and now >= self.heat_at and now >= self.next_at:
            self.heat_at = now + heat_min * 60000
            try:
                self.sensor.heat()
                self.settle_until = now + SETTLE_MS
            except OSError:
                self.errors += 1
        if now < self.next_at or now < self.settle_until:
            return False
        return self._read(now, offset10)

    def sample(self, now, offset10):
        """One reading while the screen is off: no heater. Returns True on new data."""
        if self.sensor is None or now < self.settle_until:
            return False
        return self._read(now, offset10)

    def _read(self, now, offset10):
        self.next_at = now + PERIOD_MS
        try:
            t_m, rh_m = self.sensor.read()
        except OSError:
            self.errors += 1
            return False
        self.errors = 0
        self.raw10 = (t_m + 50) // 100
        self.t10 = self.raw10 + offset10
        self.rh10 = max(0, min(1000, (rh_m + 50) // 100))
        self.dew10 = dew_point10(self.t10, self.rh10)
        self.t_read = now
        return True

    def fresh(self, now):
        return self.t_read is not None and now - self.t_read < STALE_MS

    def wake(self, now):
        """Screen came back on: measure right away."""
        self.next_at = min(self.next_at, now)
