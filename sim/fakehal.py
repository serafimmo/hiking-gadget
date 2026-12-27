"""Fake hardware for the simulator and pytest: virtual time, scripted keys, fake sensors.

Time only moves when the app sleeps (nap / light_sleep) or a test calls advance(),
so every run is deterministic. Key presses are scheduled on that virtual clock and
wake the app from sleep exactly like the GPIO wake-up does on the device.
"""
import math


class DeepSleep(Exception):
    def __init__(self, ms, keys, hold_ok):
        super().__init__("deep sleep %s ms" % ms)
        self.ms, self.keys, self.hold_ok = ms, keys, hold_ok


class FakeClimate:
    def __init__(self, t_mc=23400, rh_m=48000):
        self.t_mc, self.rh_m = t_mc, rh_m
        self.fail = False
        self.reads = 0
        self.heats = 0

    def read(self):
        if self.fail:
            raise OSError(19)
        self.reads += 1
        return self.t_mc, self.rh_m

    def heat(self):
        self.heats += 1


class FakeMag:
    """Horizontal field of 2000 LSB pointing at magnetic north for a given heading."""

    def __init__(self, heading=273.0):
        self.heading = heading
        self.on = False
        self.offset = (0, 0, 0)
        self.fail = False

    def start(self):
        self.on = True

    def stop(self):
        self.on = False

    def read(self):
        if self.fail:
            raise OSError(19)
        if not self.on:
            return None
        h = math.radians(self.heading)
        x, y = 2000 * math.cos(h), 2000 * math.sin(h)
        return (int(x) + self.offset[0], int(y) + self.offset[1], -4000 + self.offset[2])


class FakeHal:
    mount = (0, 1, 1, 1)

    def __init__(self, wall_ms=1765106825000, climate=True, mag=True):
        self.t = 0
        self.wall = wall_ms
        self.keymask = 0
        self.script = []            # [(time, mask)], sorted
        self.frames = 0
        self.last = bytes(1024)
        self.disp = True
        self.contrast_v = None
        self.mv = 3920
        self.climate = FakeClimate() if climate else None
        self.mag = FakeMag() if mag else None
        self.rtc = b""
        self.inq = ""
        self.out = []
        self.naps = []
        self.light_sleeps = []
        self.vib = False
        self.ntp_ms = None
        self.wifi = None
        self.ap_bind = None         # no sockets on the PC; tests set ("127.0.0.1", 0, 0)
        self.ap = None              # name of the network while it is up
        self.ap_ok = True
        self.ap_joined = 0
        self.ap_starts = 0

    # --- time ----------------------------------------------------------------------------
    def ticks_ms(self):
        return self.t

    def ticks_diff(self, a, b):
        return a - b

    def wall_ms(self):
        return self.wall

    def set_wall_ms(self, ms):
        self.wall = ms

    def advance(self, ms):
        self.t += ms
        self.wall += ms
        self._apply_script()

    def _apply_script(self):
        while self.script and self.script[0][0] <= self.t:
            self.keymask = self.script.pop(0)[1]

    def _sleep_until(self, ms, wake_on_key):
        end = self.t + ms
        if wake_on_key and self.script and self.script[0][0] < end:
            end = max(self.t, self.script[0][0])
        self.advance(max(1, end - self.t))

    # --- keys ----------------------------------------------------------------------------
    def press(self, mask, at=None, hold=80):
        """Schedule a press of `mask` at virtual time `at` (default: now)."""
        at = self.t if at is None else at
        self.script.append((at, mask))
        self.script.append((at + hold, 0))
        self.script.sort(key=lambda e: e[0])
        self._apply_script()

    def keys(self):
        return self.keymask

    # --- display -------------------------------------------------------------------------
    def show(self, buf):
        self.last = bytes(buf)
        self.frames += 1

    def display_on(self, on):
        self.disp = on

    def contrast(self, v):
        self.contrast_v = v

    # --- power ---------------------------------------------------------------------------
    def nap(self, ms, light):
        self.naps.append((ms, light))
        self._sleep_until(ms, True)

    def light_sleep(self, ms):
        self.light_sleeps.append(ms)
        self._sleep_until(ms if ms is not None else 3600000, True)

    def deep_sleep(self, ms, keys=True, hold_ok=False):
        raise DeepSleep(ms, keys, hold_ok)

    def battery_mv(self):
        return self.mv

    def vibrate(self, on):
        self.vib = on

    # --- misc ----------------------------------------------------------------------------
    def rtc_load(self):
        return self.rtc

    def rtc_save(self, b):
        self.rtc = bytes(b)

    def read_input(self):
        s, self.inq = self.inq, ""
        return s

    def write(self, s):
        self.out.append(s)

    def mem_free(self):
        return 1843200

    def wifi_time(self):
        return self.ntp_ms

    def save_wifi(self, ssid, pw):
        self.wifi = (ssid, pw)

    def wifi_name(self):
        return self.wifi[0] if self.wifi else ""

    def ap_start(self, ssid):
        if not self.ap_ok:
            return None
        self.ap = ssid
        self.ap_starts += 1
        return "192.168.4.1", "%08d" % (48151622 + self.ap_starts)

    def ap_clients(self):
        return self.ap_joined if self.ap else 0

    def ap_stop(self):
        self.ap = None
        self.ap_joined = 0
