# The application: owns services, screens and the main loop. Hardware is reached only
# through `hal` (hal/device.py on the gadget, sim/fakehal.py on the PC), so this file
# runs unchanged in pytest, the simulator and on the ESP32-S3.
import json

import framebuf

from core import buttons as B
from core import power as P
from core import timeutil, zones
from core.bridge import Bridge
from core.settings import Settings
from services.battery import Battery
from services.climate import Climate
from services.clock import Clock
from services.compass import Compass
from services.stopwatch import Stopwatch
from services.timer import DONE, RUN, Timer
from ui import motion as M
from ui import theme as T
from ui import widgets
from ui.screens import overlays as O
from ui.screens.compass import CompassScreen
from ui.screens.home import Home
from ui.screens.settings import SettingsScreen
from ui.screens.stopwatch import StopwatchScreen
from ui.screens.timer import TimerScreen

VERSION = "2.0-dev"
TRANS_MS = M.BASE
DOTS_MS = 1300
BATTERY_MS = 20000
MAG_MS = 40
CONTRAST = (6, 40, 120, 255)
DIM_CONTRAST = 1
REBASE_MS = 3600000


def _cbrt(n):
    r = 0
    while (r + 1) * (r + 1) * (r + 1) <= n:
        r += 1
    return r


class App:
    def __init__(self, hal, root="/"):
        self.hal = hal
        self.version = VERSION
        self.buf = bytearray(1024)
        self.fb = framebuf.FrameBuffer(self.buf, 128, 64, framebuf.MONO_VLSB)
        self._old = bytearray(1024)
        self._new = bytearray(1024)
        self._fb_old = framebuf.FrameBuffer(self._old, 128, 64, framebuf.MONO_VLSB)
        self._fb_new = framebuf.FrameBuffer(self._new, 128, 64, framebuf.MONO_VLSB)
        self.settings = Settings(root + "settings.json")
        self.settings.load()
        self.clock = Clock(hal, root + "clock.json")
        self.clock.boot()
        self.sw = Stopwatch()
        self.timer = Timer(self.settings.get("timer_i"))
        self.compass = Compass(hal.mount)
        self.compass.set_cal(self.settings.get("cal"))
        self.climate = Climate(hal.climate)
        self.battery = Battery()
        self.buttons = B.Buttons()
        held = hal.keys()
        if held:                    # the press that woke us from deep sleep is not an input
            self.buttons.ignore(held)
        self.bridge = Bridge(self)
        self.lock10 = None
        self.needle16 = None
        self.mag_ok = hal.mag is not None
        self._mag_on = False
        self._mag_next = 0
        self._tbase = hal.ticks_ms()
        self._mbase = 0
        self.idx = 0
        self.off = False            # set by "power off": main.py then wakes only on '#' held
        self._restore()
        now = self.mono()
        self.power = P.Power(now)
        self.screens = [Home(self), StopwatchScreen(self), TimerScreen(self),
                        CompassScreen(self), SettingsScreen(self)]
        self.overlay = None
        self.trans = None           # (t0, kind, start): page slide +1/-1 or O.SHEET_IN/OUT
        self._grab = False          # a closed overlay's last frame is still to become the sheet
        self.dots_until = 0
        self.redraw = True
        self.next_frame = now
        self._lit = None
        self._cv = -1               # contrast on the panel (-1: unknown, send the next value)
        self._fd = None             # contrast ramp in progress
        self._bat_next = now
        self._vib = False
        self.injected = 0           # key mask injected over the bridge
        self.boot_ms = now
        self.screens[self.idx].enter(now)

    # --- time ----------------------------------------------------------------------------
    def mono(self):
        """Monotonic ms: survives light and deep sleep, ignores clock syncs."""
        t = self.hal.ticks_ms()
        d = self.hal.ticks_diff(t, self._tbase)
        if d >= REBASE_MS:
            self._mbase += d
            self._tbase = t
            d = 0
        return self._mbase + d

    def clock_known(self):
        return self.clock.valid()

    def local(self):
        return self.clock.local(self.settings.get("tz"))

    def local_at(self, mono_t):
        utc = self.clock.utc() + (mono_t - self.mono()) // 1000
        return timeutil.local_fields(utc, zones.find(self.settings.get("tz")))

    def ms_to_next_second(self):
        return 1000 - self.hal.wall_ms() % 1000 + 3

    def blink(self, now, period=1000):
        return now % period < period * 6 // 10

    def ms_to_blink_edge(self, now, period=1000):
        """Redraw just after the next on/off edge of blink(): with a fixed redraw period the
        phase could stay on one side of the edge and the item would never blink."""
        p = now % period
        on = period * 6 // 10
        return (on - p if p < on else period - p) + 1

    # --- persistence (RTC memory survives deep sleep, not power loss) ------------------------
    def persist(self):
        now = self.mono()
        wall = self.hal.wall_ms()
        dl = self.timer.deadline()
        d = {"m": now, "w": wall, "sw": self.sw.dump(), "tm": self.timer.dump(),
             "lk": self.lock10, "ix": self.idx, "off": self.off,
             "wd": None if dl is None else wall + dl - now}   # main.py re-sleeps with this
        try:
            self.hal.rtc_save(json.dumps(d).encode())
        except Exception:
            pass

    def _restore(self):
        try:
            raw = self.hal.rtc_load()
            d = json.loads(raw.decode() if raw else "{}")
        except Exception:
            return
        if not isinstance(d, dict) or "m" not in d:
            return
        slept = max(0, self.hal.wall_ms() - int(d.get("w", 0)))
        self._mbase = int(d["m"]) + slept
        self.sw.load(d.get("sw", ()))
        self.timer.load(d.get("tm", ()))
        lk = d.get("lk")
        self.lock10 = lk if isinstance(lk, int) else None
        ix = d.get("ix", 0)
        self.idx = ix if isinstance(ix, int) and 0 <= ix < 5 else 0

    # --- main loop -------------------------------------------------------------------------
    def run(self):
        while True:
            self.step()

    def step(self):
        now = self.mono()
        raw = self.hal.keys() | self.injected
        for kind, key in self.buttons.update(now, raw):
            if self._button(kind, key, now):
                break
        self.bridge.poll(now)
        if self.timer.tick(now):
            self._timer_fired(now)
        if self.timer.state == DONE and not self.timer.ringing(now):
            self.dismiss_alarm(now)
        scr = self.overlay or self.screens[self.idx]
        state = self.power.update(now, self.settings.get("screen_s"), scr.keep_on(now))
        self._apply_power(state, now)
        if state != P.OFF:
            self._fade_step(now)
            self._sensors(now)
            if self.battery.cutoff() and not isinstance(self.overlay, O.LowBattery):
                self.open_overlay(O.LowBattery(self, now))
            if self.redraw or now >= self.next_frame or self.trans:
                self.render(now)
        self._vibro(now)
        self._sleep(now, state)

    def _button(self, kind, key, now):
        """Returns True when the rest of this batch must be dropped (wake press)."""
        if kind == B.EV_DOWN and self.power.activity(now):
            self.buttons.swallow_held()
            self._woke(now)
            return True
        self.power.activity(now)
        tr = self.trans             # a key acts at once: a slide it did not change jumps to its end
        if self.overlay:            # (overlays act on the press: a close turns the sheet back)
            self.overlay.on_key(kind, key, now)
            if self.trans is tr and kind not in (B.EV_DOWN, B.EV_UP):
                self.trans = None
            self.redraw = True
            return False
        scr = self.screens[self.idx]
        if scr.on_key(kind, key, now):
            if self.trans is tr:
                self.trans = None
            self.redraw = True
            return False
        if kind == B.EV_DOWN and key in (B.UP, B.DOWN) and not scr.captures_nav:
            self.go(1 if key == B.DOWN else -1, now)
        return False

    def _woke(self, now):
        self.climate.wake(now)
        s = self.screens[-1]
        if hasattr(s, "screen_wake"):
            s.screen_wake()
        self.redraw = True

    # --- navigation and rendering --------------------------------------------------------
    def go(self, delta, now):
        if self.overlay:
            return
        self._old[:] = self.buf
        self.screens[self.idx].leave(now)
        self.idx = (self.idx + delta) % len(self.screens)
        self.screens[self.idx].enter(now)
        self._compose(self._fb_new, now, dots=True)
        self.trans = (now, delta, 0)
        self.dots_until = now + TRANS_MS + DOTS_MS
        self.redraw = True

    def _compose(self, fb, now, dots=False):
        fb.fill(0)
        ov = self.overlay
        if ov and ov.fullscreen:
            ov.draw(fb, now)                # may close itself (splash, message timed out)
            ok, back = ov.hints(now)
        else:
            scr = self.screens[self.idx]
            scr.draw(fb, now)
            ok, back = scr.hints(now)
            if dots and not scr.captures_nav:       # a list draws its scrollbar there
                widgets.page_dots(fb, self.idx, len(self.screens))
        widgets.hints(fb, ok, back)

    def render(self, now):
        if self._grab:
            O.sheet_grab(self, now)
        tr = self.trans
        if tr and (O.sheet_done(now, tr) if tr[1] > 1 else not M.active(now, tr[0], TRANS_MS)):
            self.trans = tr = None                  # landed: from here on the live frame
        if tr:
            fb = self.fb
            if tr[1] > 1:
                O.draw_sheet(fb, self._fb_old, self._fb_new, O.sheet_y(now, tr))
            else:
                off = M.tween(now, tr[0], TRANS_MS, 0, 64) * tr[1]
                fb.blit(self._fb_old, 0, -off)
                fb.blit(self._fb_new, 0, 64 * tr[1] - off)
            fb.fill_rect(120, 0, 2, 64, 0)          # mid-slide too: gutter and row 63 stay dark
            fb.fill_rect(0, 63, 128, 1, 0)
            self.next_frame = now + M.FRAME_MS
        else:
            ov = self.overlay
            dots = now < self.dots_until
            self._compose(self.fb, now, dots)
            if ov is not None and self.overlay is not ov:     # it closed itself while drawing
                if self._grab:
                    O.sheet_grab(self, now)         # buf holds its last frame: slide from here
                else:
                    self._compose(self.fb, now, dots)
            scr = self.overlay or self.screens[self.idx]
            iv = scr.interval(now)
            if now < self.dots_until:
                iv = min(iv or 999999, self.dots_until - now)
            self.next_frame = now + iv if iv else now + 3600000
            self.redraw = False
        self.hal.show(self.buf)

    # --- power -----------------------------------------------------------------------------
    def _apply_power(self, state, now):
        if state == self._lit:
            return
        if state == P.OFF:
            self.hal.display_on(False)
            self.compass_active(False, now)
            self.settings.flush()
            self.persist()
            self._cv, self._fd = -1, None       # dark: the next wake ramps up from 0
        else:
            if self._lit == P.OFF or self._lit is None:
                self.hal.display_on(True)
                self.redraw = True
                self.compass_active(True, now)
            # Ramp the contrast from where the panel is. Dimming happens on its own: slow and
            # even. Wake, a key or a new brightness: quick; the alarm: at once. The light grows
            # with the value, the eye sees about its cube root: stepping in cube roots looks even.
            if state == P.DIM:
                b, dur, ease = DIM_CONTRAST, M.SLOW, M.ease_in_out
            else:
                b, ease = CONTRAST[self.settings.get("bright")], M.ease_out
                dur = 0 if isinstance(self.overlay, O.Alarm) else M.BASE
            a = max(0, self._cv)
            self._fd = (now, dur, ease, a, b, _cbrt(a << 12), _cbrt(b << 12))
        self._lit = state

    def _fade_step(self, now):
        """One I2C command when the value changes; it never waits for or delays a frame."""
        if self._fd is None:
            return
        t0, dur, ease, a, b, ra, rb = self._fd
        p = M.progress(now, t0, dur)
        r = M.lerp(ra, rb, ease(p))
        v = b if p >= 1000 else max(min(a, b), min(max(a, b), r * r * r >> 12))
        if v != self._cv:
            self._cv = v
            self.hal.contrast(v)
        if p >= 1000:
            self._fd = None

    def _sleep(self, now, state):
        hal = self.hal
        # On USB power (charging) there is no battery to save: behave like developer mode,
        # so the USB link never drops while the gadget is plugged in.
        dev = self.settings.get("dev") or self.battery.charging()
        if state == P.OFF:
            cut = self.battery.cutoff()
            kind, ms = self.power.plan(now, self.timer.deadline(), dev, self.settings.get("deep_min"), cut)
            if kind == P.SLEEP_DEEP:
                self.power_down(now, cutoff=cut)
                return
            if self.battery.low_count:
                ms = min(ms, 1000)          # below cutoff once: confirm quickly
            if kind == P.SLEEP_LIGHT:
                self.persist()
                hal.light_sleep(ms)
                self._after_sleep()
            else:
                hal.nap(ms, False)
            return
        wait = max(0, self.next_frame - now)
        dl = self.timer.deadline()
        if dl is not None:
            wait = min(wait, max(0, dl - now))
        if self._mag_on:                            # samples at MAG_MS even between frames
            wait = min(wait, max(0, self._mag_next - now))
        held = self.buttons.busy() or self.injected
        busy = self.trans or self._fd               # a slide or a contrast ramp in progress
        if held or busy:
            wait = min(wait, 10)
        light = not dev and not held and not busy
        hal.nap(min(wait, 1000 if light else 20), light)

    def _after_sleep(self):
        now = self.mono()
        self.battery.feed(self.hal.battery_mv())
        self._bat_next = now + BATTERY_MS
        fix = self.clock.correct_drift()
        if fix:
            self.redraw = True

    def screen_off(self, now):
        self.power.last_input = now - self.settings.get("screen_s") * 1000

    def power_down(self, now, manual=False, cutoff=False):
        """Deep sleep. Timers keep running (RTC memory + timer wake-up)."""
        self.off = manual
        self.settings.flush()
        self.clock.save()
        self.persist()
        self.compass_active(False, now)
        self.hal.display_on(False)
        self.hal.vibrate(False)
        dl = None if cutoff else self.timer.deadline()
        ms = None if dl is None else max(1, dl - now)
        self.hal.deep_sleep(ms, keys=not cutoff, hold_ok=manual)

    # --- sensors -----------------------------------------------------------------------------
    def _sensors(self, now):
        self.climate.poll(now, self.settings.get("t_off"), self.settings.get("heat_min"))
        if now >= self._bat_next:
            self.battery.feed(self.hal.battery_mv())
            self._bat_next = now + (1000 if self.battery.low_count else BATTERY_MS)
        self.clock.checkpoint(now)
        if self._mag_on and now >= self._mag_next:
            self._mag_next = now + MAG_MS
            try:
                xyz = self.hal.mag.read()
            except OSError:                 # sensor fell off the bus: show "no sensor"
                xyz = None
                self.mag_ok = False
                self._mag_on = False
                self.redraw = True
            if xyz is not None:
                if isinstance(self.overlay, O.Calibrate) and \
                        self.overlay.feed(xyz[0], xyz[1], xyz[2], now):
                    self.redraw = True              # a bar starts gliding: from this frame on
                self.compass.feed(xyz[0], xyz[1], xyz[2], self.settings.get("decl"))
            self.needle16 = self.compass.animate(MAG_MS)

    def compass_active(self, on, now):
        if not self.mag_ok:
            return
        on = on and (isinstance(self.screens[self.idx], CompassScreen)
                     or isinstance(self.overlay, O.Calibrate))
        if on == self._mag_on:
            return
        self._mag_on = on
        try:
            if on:
                self.hal.mag.start()
                self.compass.reset_motion()
                self._mag_next = now
            else:
                self.hal.mag.stop()
        except OSError:
            self.mag_ok = False

    # --- services glue ------------------------------------------------------------------------
    def timer_running(self):
        return self.timer.state == RUN

    def _timer_fired(self, now):
        self.persist()
        self.power.activity(now)
        self.open_overlay(O.Alarm(self, now))

    def dismiss_alarm(self, now):
        self.timer.dismiss()
        self.hal.vibrate(False)
        self._vib = False
        if isinstance(self.overlay, O.Alarm):
            self.close_overlay(self.overlay)
        self.persist()

    def _vibro(self, now):
        want = (self.timer.ringing(now) and self.settings.get("vibro")
                and (now - self.timer.fired) % 1000 < 350)
        if want != self._vib:
            self._vib = want
            self.hal.vibrate(want)

    def open_overlay(self, ov):
        """Over a screen it slides up on a sheet (overlays.sheet_open); over one it swaps."""
        tr, self.trans = self.trans, None
        if self.overlay is None and ov.slide_in:
            self.trans = O.sheet_open(self, ov, tr, self.mono())
        self.overlay = ov
        self.redraw = True

    def close_overlay(self, ov):
        if self.overlay is ov:
            self.overlay = None
            now = self.mono()
            self.compass_active(True, now)
            self.redraw = True
            self.trans = O.sheet_close(self, ov, self.trans, now)

    def open_calibration(self, now):
        if not self.mag_ok:
            self.open_overlay(O.Message(self, now, "КАЛИБРОВКА", ["Нет датчика"], 2500, "warn"))
            return
        self.open_overlay(O.Calibrate(self, now))

    def save_calibration(self, cal, now):
        self.settings.set("cal", cal)
        self.settings.flush()
        self.compass.set_cal(cal)
        self.compass.reset_motion()

    def settings_changed(self, flush):
        self.compass.set_cal(self.settings.get("cal"))
        self._lit = None                 # re-apply contrast
        if flush:
            self.settings.flush()

    def settings_action(self, action, now):
        if action == "calibrate":
            self.open_calibration(now)
        elif action == "info":
            self.open_overlay(O.Info(self, now))
        elif action == "off":
            self.open_overlay(O.PowerOff(self, now))
        elif action == "ntp":
            self.sync_wifi(now)

    def sync_wifi(self, now):
        O.wifi_sync(self, now)

    def info_rows(self, now):
        return O.info_rows(self, now)
