# The real gadget behind the same interface as sim/fakehal.py. Only hal/, drivers/ and
# main.py may touch machine/esp32; everything else is shared with the PC simulator.
# Lines marked VERIFY depend on behaviour the stage-1 hardware spike must confirm.
import gc
import json
import os
import select
import socket
import struct
import sys
import time

import machine
from machine import ADC, I2C, Pin

from core import timeutil
from core.settings import replace_file
from drivers.qmc5883l import QMC5883L
from drivers.sht45 import SHT45
from hal import board, sleep
from hal.sleep import EPOCH_S
from hal.ssd1306 import SSD1306

NTP_HOSTS = ("pool.ntp.org", "time.google.com")
NTP_1900 = 2208988800
WIFI_TIMEOUT_MS = 15000
OLED_RETRY_MS = 5000
MAX_INPUT = 512
AP_IP = "192.168.4.1"


def random_digits(n):
    """n decimal digits from the hardware random source, every digit equally likely."""
    out = ""
    while len(out) < n:
        b = os.urandom(1)[0]
        if b < 250:
            out += str(b % 10)
    return out


def sntp_ms(host, timeout_s=3):
    """One SNTP query -> Unix time in ms (half the round trip added), or None."""
    q = bytearray(48)
    q[0] = 0x1B                                    # v3, client
    addr = socket.getaddrinfo(host, 123)[0][-1]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(timeout_s)
        t0 = time.ticks_ms()
        s.sendto(q, addr)
        r = s.recv(48)
        rtt = time.ticks_diff(time.ticks_ms(), t0)
    finally:
        s.close()
    if len(r) < 48 or r[1] == 0 or (r[0] & 0x07) not in (4, 5):
        return None                                # not a server reply / kiss-of-death
    secs, frac = struct.unpack("!II", r[40:48])
    if secs < 0x80000000:
        secs += 0x100000000                        # NTP era 1 (after 2036)
    ms = (secs - NTP_1900) * 1000 + (frac * 1000 >> 32) + rtt // 2
    return ms if timeutil.is_valid(ms // 1000) else None


class DeviceHal:
    mount = board.MOUNT

    def __init__(self, root="/"):
        self.wifi_file = root + "wifi.json"
        self.ticks_ms = time.ticks_ms
        self.ticks_diff = time.ticks_diff
        self.rtc = machine.RTC()
        self.wdt = None
        self._keys = tuple(zip(sleep.key_pins(), [bit for _, bit in board.KEYS]))
        self.oled = None
        self._oled_retry = 0
        self._lit = True
        d = board.I2C_DISPLAY
        self.i2c_d = I2C(d[0], scl=Pin(d[1]), sda=Pin(d[2]), freq=d[3])
        self._oled_init()
        s = board.I2C_SENSORS
        self.i2c_s = I2C(s[0], scl=Pin(s[1]), sda=Pin(s[2]), freq=s[3])
        self.climate, self.mag = self._find_sensors()
        self.adc = ADC(Pin(board.PIN_BAT), atten=ADC.ATTN_11DB)
        self.vib = None
        if board.PIN_VIBRO is not None:
            self.vib = Pin(board.PIN_VIBRO, Pin.OUT, value=0)
        self._poll = select.poll()
        self._poll.register(sys.stdin, select.POLLIN)

    # --- time ------------------------------------------------------------------------------
    def wall_ms(self):
        return sleep.wall_ms()

    def set_wall_ms(self, ms):
        t = time.gmtime(ms // 1000 - EPOCH_S)
        # (year, month, day, weekday, hour, minute, second, microsecond)
        self.rtc.datetime((t[0], t[1], t[2], t[6], t[3], t[4], t[5], ms % 1000 * 1000))

    # --- keys ------------------------------------------------------------------------------
    def keys(self):
        m = 0
        for p, bit in self._keys:
            if not p.value():
                m |= bit
        return m

    # --- display -----------------------------------------------------------------------------
    def _oled_init(self):
        try:
            self.oled = SSD1306(self.i2c_d, board.OLED_ADDR, board.OLED_FLIP)
        except OSError:
            self.oled = None
            self._oled_retry = time.ticks_add(time.ticks_ms(), OLED_RETRY_MS)

    def _oled_lost(self):
        self.oled = None                 # loose wire or brown-out: re-init on a later frame
        self._oled_retry = time.ticks_add(time.ticks_ms(), OLED_RETRY_MS)

    def show(self, buf):
        if self.oled is None:
            if time.ticks_diff(time.ticks_ms(), self._oled_retry) < 0:
                return
            self._oled_init()
            if self.oled is None:
                return
        try:
            self.oled.show(buf)
            if self._lit and not self.oled.on:
                self.oled.power(True)    # light up only once the new frame is in
        except OSError:
            self._oled_lost()

    def display_on(self, on):
        self._lit = on
        if not on and self.oled is not None and self.oled.on:
            try:
                self.oled.power(False)
            except OSError:
                self._oled_lost()

    def contrast(self, v):
        if self.oled is not None:
            try:
                self.oled.contrast(v)
            except OSError:
                self._oled_lost()

    # --- sensors -----------------------------------------------------------------------------
    def _find_sensors(self):
        try:
            found = self.i2c_s.scan()
        except OSError:
            found = ()
        climate = SHT45(self.i2c_s, board.SHT45_ADDR) if board.SHT45_ADDR in found else None
        mag = None
        if board.QMC_ADDR in found:
            try:
                mag = QMC5883L(self.i2c_s, board.QMC_ADDR)
            except OSError:
                mag = None
        return climate, mag

    def battery_mv(self):
        try:
            s = 0
            for _ in range(board.BAT_SAMPLES):
                s += self.adc.read_uv()
        except (OSError, ValueError):
            return None
        mv = s // board.BAT_SAMPLES * board.BAT_DIVIDER_NUM // board.BAT_DIVIDER_DEN // 1000
        return mv + board.BAT_DIODE_MV

    def vibrate(self, on):
        if self.vib is not None:
            self.vib.value(1 if on else 0)

    # --- power -------------------------------------------------------------------------------
    def feed(self):
        if self.wdt is not None:
            self.wdt.feed()

    def _light(self, ms):
        # A key that is already down would wake us at once and spin the loop (stuck key in a
        # pocket): leave it out of the wake mask until it is released.
        held = self.keys()
        sleep.arm_keys([g for g, bit in board.KEYS if not held & bit])
        if ms is None:
            machine.lightsleep()
        else:
            machine.lightsleep(max(1, ms))
        for p, _ in self._keys:          # ext1 routes the pads to the RTC: take them back
            p.init(Pin.IN, Pin.PULL_UP)

    def nap(self, ms, light):
        self.feed()
        if ms <= 0:
            return
        if light:
            self._light(ms)
        else:
            time.sleep_ms(ms)

    def light_sleep(self, ms):
        self.feed()
        self._light(ms)
        self.feed()

    def deep_sleep(self, ms, keys=True, hold_ok=False):
        """Never returns: the board reboots into main.py on wake-up. After a manual power
        off only '#' can wake it (main.py then checks that '#' is held)."""
        self.display_on(False)
        self.vibrate(False)
        gpios = ()
        if keys:
            gpios = (board.PIN_OK,) if hold_ok else sleep.ALL_KEYS
        sleep.deep_sleep(ms, gpios)

    # --- persistence and USB ------------------------------------------------------------------
    def rtc_load(self):
        return self.rtc.memory()

    def rtc_save(self, b):
        self.rtc.memory(b)

    def read_input(self):
        out = []
        while len(out) < MAX_INPUT and self._poll.poll(0):
            c = sys.stdin.read(1)
            if not c:
                break
            out.append(c)
        return "".join(out)

    def write(self, s):
        sys.stdout.write(s)

    def mem_free(self):
        return gc.mem_free()

    # --- Wi-Fi time ----------------------------------------------------------------------------
    def save_wifi(self, ssid, pw):
        tmp = self.wifi_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"ssid": ssid, "pw": pw}, f)
        replace_file(tmp, self.wifi_file)

    def wifi_time(self):
        """Join the stored network, ask NTP, switch the radio off again. UTC ms or None."""
        try:
            with open(self.wifi_file) as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(cfg, dict):
            return None
        import network
        w = network.WLAN(network.STA_IF)
        try:
            w.active(True)
            w.connect(cfg.get("ssid", ""), cfg.get("pw", ""))
            t0 = time.ticks_ms()
            while not w.isconnected():
                if time.ticks_diff(time.ticks_ms(), t0) > WIFI_TIMEOUT_MS:
                    return None
                self.feed()
                time.sleep_ms(100)
            for host in NTP_HOSTS:
                try:
                    ms = sntp_ms(host)
                except OSError:
                    ms = None
                if ms:
                    return ms
            return None
        except OSError:
            return None
        finally:
            try:
                w.disconnect()
            except OSError:
                pass
            w.active(False)

    def wifi_name(self):
        """Name of the stored network, "" if there is none. The password stays in the file."""
        try:
            with open(self.wifi_file) as f:
                cfg = json.load(f)
            return str(cfg.get("ssid") or "")
        except (OSError, ValueError, AttributeError):
            return ""

    # --- own Wi-Fi network (phone setup) ---------------------------------------------------------
    ap_bind = ("0.0.0.0", 80, 53)               # where services/portal.py listens: http, dns

    def ap_start(self, ssid):
        """Open a WPA2 network with a fresh 8-digit password -> (address, password), or None.
        VERIFY on the real board, together with the phone's captive-portal page."""
        try:
            import network
            self.feed()
            w = network.WLAN(network.AP_IF)
            w.active(True)
            pw = random_digits(8)               # the radio is on: the generator is truly random
            w.config(ssid=ssid, security=network.AUTH_WPA2_PSK, key=pw, max_clients=2)
            # the last address is the DNS server the phone is told to use: this gadget
            w.ifconfig((AP_IP, "255.255.255.0", AP_IP, AP_IP))
            self.feed()
            return AP_IP, pw
        except (OSError, RuntimeError, ValueError):
            self.ap_stop()
            return None

    def ap_clients(self):
        """How many phones have joined."""
        try:
            import network
            return len(network.WLAN(network.AP_IF).status("stations"))
        except (OSError, RuntimeError, ValueError):
            return 0

    def ap_stop(self):
        try:
            import network
            network.WLAN(network.AP_IF).active(False)
        except (OSError, RuntimeError):
            pass
