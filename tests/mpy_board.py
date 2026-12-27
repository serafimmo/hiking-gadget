"""A fake ESP32-S3 gadget for pytest: stand-ins for MicroPython's machine, esp32, time,
select and network modules, plus models of the SSD1306, SHT45 and QMC5883L on fake I2C
buses. Just enough to import and exercise hal/, drivers/ and main.py on the PC.

The models follow the datasheets, not our drivers: the OLED keeps its own GDDRAM and
cursor, the sensors compute their own CRCs and status bits, light sleep wakes only on
an armed ext1 key.
"""
import calendar
import struct
import time as _time
import types

GPIO = {"up": 4, "down": 5, "ok": 2, "back": 1}
BOARD = None                       # the board the fake modules talk to (set by install)


class DeepSleepCalled(BaseException):   # BaseException: app code must not swallow it
    def __init__(self, ms, armed, held):
        super().__init__("deepsleep %s" % ms)
        self.ms, self.armed, self.held = ms, armed, held


class ResetCalled(BaseException):
    pass


def crc8(data):
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc << 1) ^ 0x31 if crc & 0x80 else crc << 1
            crc &= 0xFF
    return crc


# --- I2C devices -------------------------------------------------------------------------
ARGS = {0x20: 1, 0x21: 2, 0x22: 2, 0x81: 1, 0x8D: 1, 0xA8: 1, 0xD3: 1, 0xD5: 1, 0xD9: 1,
        0xDA: 1, 0xDB: 1}


class FakeOled:
    def __init__(self):
        self.present = True
        self.ram = bytearray(1024)
        self.on = self.pump = False
        self.contrast = None
        self.cols, self.pages, self.col, self.page = (0, 127), (0, 7), 0, 0
        self.data_bytes = 0
        self.lit_frames = []       # GDDRAM snapshot at every "display on"
        self.remap = self.comscan = None
        self.pending = []          # a command still waiting for argument bytes
        self.cmd_writes = 0

    @property
    def lit(self):
        return self.on and self.pump

    def write(self, b):
        if b[0] == 0x00:
            self.cmd_writes += 1
            for c in b[1:]:        # the chip's parser runs across transactions
                self.pending.append(c)
                if len(self.pending) == 1 + ARGS.get(self.pending[0], 0):
                    self._cmd(self.pending[0], self.pending[1:])
                    self.pending = []
        elif b[0] == 0x40:
            assert not self.pending, "data while a command waits for arguments"
            self._data(b[1:])
        else:
            raise AssertionError("bad control byte %02x" % b[0])

    def _cmd(self, c, a):
        if c == 0xAF:
            self.on = True
            self.lit_frames.append(bytes(self.ram))
        elif c == 0xAE:
            self.on = False
        elif c == 0x8D:
            self.pump = a[0] == 0x14
        elif c == 0x81:
            self.contrast = a[0]
        elif c == 0x21:
            self.cols, self.col = (a[0], a[1]), a[0]
        elif c == 0x22:
            self.pages, self.page = (a[0], a[1]), a[0]
        elif c == 0x20:
            assert a[0] == 0x00, "only horizontal addressing is modelled"
        elif c in (0xA0, 0xA1):
            self.remap = c
        elif c in (0xC0, 0xC8):
            self.comscan = c

    def _data(self, d):
        for v in d:
            self.ram[self.page * 128 + self.col] = v
            self.data_bytes += 1
            self.col += 1
            if self.col > self.cols[1]:
                self.col = self.cols[0]
                self.page = self.page + 1 if self.page < self.pages[1] else self.pages[0]


class FakeSht45:
    def __init__(self, t=23.4, rh=48.0):
        self.present = True
        self.t, self.rh = t, rh
        self.out = b""
        self.heats = 0
        self.corrupt = False

    def write(self, b):
        if b[0] in (0xFD, 0x39):
            self.heats += b[0] == 0x39
            w = struct.pack(">H", round((self.t + 45) * 65535 / 175))
            h = struct.pack(">H", round((self.rh + 6) * 65535 / 125))
            self.out = w + bytes([crc8(w) ^ self.corrupt]) + h + bytes([crc8(h)])

    def read(self, n):
        out, self.out = self.out[:n], self.out[n:]
        return out.ljust(n, b"\xff")


class FakeQmc:
    def __init__(self):
        self.present = True
        self.regs = bytearray(14)
        self.regs[0x0D] = 0xFF
        self.ptr = 0
        self.sample = (0, 0, 0)
        self.fresh = False
        self.resets = 0

    def running(self):
        return self.regs[0x09] & 0x03 == 0x01

    def new_sample(self, x, y, z):
        self.sample, self.fresh = (x, y, z), self.running()

    def write(self, b):
        self.ptr = b[0]
        for i, v in enumerate(b[1:]):
            if self.ptr + i == 0x0A and v & 0x80:
                self.resets += 1
                self.regs[0x09] = 0
            else:
                self.regs[self.ptr + i] = v

    def read(self, n):
        data = struct.pack("<hhh", *self.sample)
        out = bytearray()
        for r in range(self.ptr, self.ptr + n):
            out.append(data[r] if r < 6 else (self.fresh if r == 0x06 else self.regs[r]))
        if self.ptr < 6:
            self.fresh = False     # reading the data registers clears DRDY
        return bytes(out)


# --- the board ---------------------------------------------------------------------------
class Board:
    def __init__(self, wall_ms=1796642825000):
        self.t, self.wall = 0, wall_ms
        self.script, self.held = [], set()
        self.pins, self.armed = {}, set()
        self.deep_hold = False
        self.rtc_mem = b""
        self.reset_cause, self.wake_reason = 1, 0
        self.oled, self.sht, self.qmc = FakeOled(), FakeSht45(), FakeQmc()
        self.buses = {0: {0x3C: self.oled}, 1: {0x44: self.sht, 0x0D: self.qmc}}
        self.adc_uv, self.adc_fail = 1960000, False
        self.lightsleeps = []      # (asked ms, slept ms)
        self.stop_at = None        # KeyboardInterrupt once the clock passes this
        self.freq = None
        self.wdt_feeds = 0
        self.stdin, self.stdout = "", []
        self.wifi_ok, self.wifi_active, self.wifi_polls, self.wifi_joined = True, False, 0, None
        self.ap_ok, self.ap_active, self.ap_cfg, self.ap_net, self.stations = True, False, {}, None, []

    def advance(self, ms):
        self.t += ms
        self.wall += ms
        while self.script and self.script[0][0] <= self.t:
            _, g, down = self.script.pop(0)
            (self.held.add if down else self.held.discard)(g)
        if self.stop_at is not None and self.t >= self.stop_at:
            raise KeyboardInterrupt

    def press(self, key, at=None, hold=80):
        at = self.t if at is None else at
        g = GPIO[key]
        self.script += [(at, g, True), (at + hold, g, False)]
        self.script.sort()
        self.advance(0)

    def lightsleep(self, ms=None):
        if self.armed & self.held:
            self.lightsleeps.append((ms, 0))   # an armed key is already down: instant wake
            return
        end = self.t + (3600000 if ms is None else ms)
        for at, g, down in self.script:
            if down and g in self.armed and at < end:
                end = max(self.t, at)
                break
        self.lightsleeps.append((ms, end - self.t))
        for g in self.armed:       # ESP-IDF routes ext1 pads to the RTC while asleep
            self.pins[g].routed = True
        self.advance(end - self.t)


class Pin:
    IN, OUT, PULL_UP, PULL_DOWN = 1, 3, 1, 2

    def __new__(cls, id, *a, **kw):            # one object per GPIO, like the esp32 port
        p = BOARD.pins.get(id)
        if p is None:
            p = object.__new__(cls)
            p.id, p.mode, p.pull, p.hold, p.out, p.routed = id, None, None, False, 0, False
            BOARD.pins[id] = p
        return p

    def __init__(self, id, mode=-1, pull=-1, *, value=None, hold=None):
        if mode != -1 or pull != -1 or value is not None or hold is not None:
            self.init(mode, pull, value=value, hold=hold)

    def init(self, mode=-1, pull=-1, *, value=None, hold=None):
        if hold is False:
            self.hold = False
        if self.hold:
            return                                  # a held pad ignores reconfiguration
        if mode != -1:
            self.mode, self.routed = mode, False
        if pull != -1:
            self.pull = pull
        if value is not None:
            self.out = value
        if hold:
            self.hold = True

    def value(self, v=None):
        if v is not None:
            self.out = v
            return None
        if self.routed:
            raise AssertionError("GPIO%d read while its pad is routed to the RTC" % self.id)
        if self.mode == Pin.OUT:
            return self.out
        if self.id in BOARD.held:
            return 0
        return 1 if self.pull == Pin.PULL_UP else 0


class I2C:
    def __init__(self, id, scl=None, sda=None, freq=400000):
        self.bus, self.freq = BOARD.buses[id], freq

    def _dev(self, addr):
        d = self.bus.get(addr)
        if d is None or not d.present:
            raise OSError(19)
        return d

    def scan(self):
        return sorted(a for a, d in self.bus.items() if d.present)

    def writeto(self, addr, buf, stop=True):
        self._dev(addr).write(bytes(buf))
        return 1

    def writevto(self, addr, vec, stop=True):
        self._dev(addr).write(b"".join(bytes(v) for v in vec))

    def readfrom_into(self, addr, buf):
        buf[:] = self._dev(addr).read(len(buf))

    def readfrom(self, addr, n):
        return self._dev(addr).read(n)

    def writeto_mem(self, addr, reg, buf):
        self._dev(addr).write(bytes([reg]) + bytes(buf))

    def readfrom_mem_into(self, addr, reg, buf):
        d = self._dev(addr)
        d.write(bytes([reg]))
        buf[:] = d.read(len(buf))

    def readfrom_mem(self, addr, reg, n):
        d = self._dev(addr)
        d.write(bytes([reg]))
        return d.read(n)


class ADC:
    ATTN_11DB = 3

    def __init__(self, pin, atten=None):
        self.atten = atten

    def read_uv(self):
        if BOARD.adc_fail:
            raise OSError(5)
        return BOARD.adc_uv


class RTC:
    def memory(self, data=None):
        if data is None:
            return BOARD.rtc_mem
        if len(data) > 2048:
            raise ValueError("data too large")
        BOARD.rtc_mem = bytes(data)
        return None

    def datetime(self, t):
        y, mo, d, _, h, mi, s, us = t
        BOARD.wall = calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) * 1000 + us // 1000


class WDT:
    def __init__(self, timeout=5000):
        self.timeout = timeout

    def feed(self):
        BOARD.wdt_feeds += 1


class WLAN:
    def __init__(self, iface):
        self.ap = iface == 1

    def active(self, on=None):
        if self.ap:
            if on is not None:
                if on and not BOARD.ap_ok:
                    raise OSError("WiFi Out of Memory")
                BOARD.ap_active = on
            return BOARD.ap_active
        if on is not None:
            BOARD.wifi_active = on
        return BOARD.wifi_active

    def config(self, **kw):
        assert self.ap and BOARD.ap_active, "the driver rejects this before active(True)"
        BOARD.ap_cfg = kw

    def ifconfig(self, cfg):
        BOARD.ap_net = cfg

    def status(self, what):
        assert self.ap and what == "stations"
        return list(BOARD.stations)

    def connect(self, ssid, pw):
        BOARD.wifi_joined, BOARD.wifi_polls = (ssid, pw), 0

    def isconnected(self):
        BOARD.wifi_polls += 1
        return BOARD.wifi_ok and BOARD.wifi_polls >= 3

    def disconnect(self):
        pass


class Poll:
    def register(self, obj, mask):
        pass

    def poll(self, timeout=-1):
        return [(None, 1)] if BOARD.stdin else []


class Stdin:
    def read(self, n):
        c, BOARD.stdin = BOARD.stdin[:n], BOARD.stdin[n:]
        return c


class Stdout:
    def write(self, s):
        BOARD.stdout.append(s)


def _deepsleep(ms=None):
    raise DeepSleepCalled(ms, set(BOARD.armed), {g for g, p in BOARD.pins.items() if p.hold})


def _reset():
    raise ResetCalled()


def _wake_on_ext1(pins=None, level=False):
    assert level is False, "the keys are active-low"
    BOARD.armed = set() if pins is None else {p.id for p in pins}


def _freq(hz=None):
    if hz is not None:
        BOARD.freq = hz
    return BOARD.freq or 160000000


def install(board):
    """Point the fake modules at `board`; returns them by module name."""
    global BOARD
    BOARD = board
    m = types.ModuleType("machine")
    m.Pin, m.I2C, m.ADC, m.RTC, m.WDT = Pin, I2C, ADC, RTC, WDT
    m.PWRON_RESET, m.HARD_RESET, m.WDT_RESET, m.DEEPSLEEP_RESET, m.SOFT_RESET = 1, 2, 3, 4, 5
    m.EXT0_WAKE, m.EXT1_WAKE, m.TIMER_WAKE = 2, 3, 4
    m.lightsleep = lambda ms=None: board.lightsleep(ms)
    m.deepsleep, m.reset, m.freq = _deepsleep, _reset, _freq
    m.reset_cause = lambda: board.reset_cause
    m.wake_reason = lambda: board.wake_reason
    e = types.ModuleType("esp32")
    e.WAKEUP_ALL_LOW, e.WAKEUP_ANY_HIGH = False, True
    e.wake_on_ext1 = _wake_on_ext1
    e.gpio_deep_sleep_hold = lambda on: setattr(board, "deep_hold", on)
    t = types.ModuleType("time")
    t.ticks_ms = lambda: board.t % (1 << 30)                 # MicroPython wraps at 2**30
    t.ticks_diff = lambda a, b: (a - b + (1 << 29)) % (1 << 30) - (1 << 29)
    t.ticks_add = lambda a, d: (a + d) % (1 << 30)
    t.sleep_ms = lambda ms: board.advance(max(0, ms))
    t.time_ns = lambda: board.wall * 1000000
    t.gmtime = _time.gmtime
    s = types.ModuleType("select")
    s.POLLIN, s.poll = 1, Poll
    n = types.ModuleType("network")
    n.STA_IF, n.AP_IF, n.AUTH_WPA2_PSK, n.WLAN = 0, 1, 3, WLAN
    return {"machine": m, "esp32": e, "time": t, "select": s, "network": n}
