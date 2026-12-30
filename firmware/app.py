# The application: owns services, screens and the main loop. Hardware is reached only
# through `hal` (hal/device.py on the gadget, sim/fakehal.py on the PC), so this file
# runs unchanged in pytest, the simulator and on the ESP32-S3.
import framebuf

from core import buttons as B
from core import power as P
from core import rtcstate, timeutil, zones
from core.bridge import Bridge
from core.settings import Settings
from services.battery import Battery
from services.climate import Climate
from services.clock import Clock
from services.compass import Compass
from services.history import History
from services.stopwatch import Stopwatch
from services.timer import DONE, RUN, Timer
from ui import i18n
from ui import motion as M
from ui import theme as T
from ui import widgets
from ui.backlight import Backlight
from ui.i18n import tr
from ui.screens import overlays as O
from ui.screens.compass import CompassScreen
from ui.screens.home import Home
from ui.screens.phone import PhoneSetup
from ui.screens.settings import SettingsScreen
from ui.screens.stopwatch import StopwatchScreen
from ui.screens.sun import SunScreen
from ui.screens.timer import TimerScreen
from ui.screens.torch import Torch

VERSION = "3.0"
HOME, STOPWATCH, TIMER, COMPASS, SUN, SETTINGS = range(6)      # carousel order
PAGES = 6
TRANS_MS = M.BASE
DOTS_MS = 1300
BATTERY_MS = 20000
MAG_MS = 40
CONTRAST = (6, 40, 120, 255)
DIM_CONTRAST = 1
REBASE_MS = 3600000


class App:
    def __init__(self, hal, root="/", quiet=False):
        """quiet: woken from deep sleep by its timer, for a climate sample or a timer about to
        end. The screen stays dark; the first step() samples and goes back to sleep."""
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
        i18n.use(self.settings.get("lang"))
        self.clock = Clock(hal, root + "clock.json")
        self.clock.boot()
        self.sw = Stopwatch()
        self.timer = Timer(self.settings.get("timer_i"), self.settings.get("timer_min"))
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
        base = rtcstate.load(self, PAGES)
        if base is not None:
            self._mbase = base
            self.clock.correct_drift()
        self.history = History(root + "climate.bin", base)
        now = self.mono()
        self.power = P.Power(now)
        if quiet:
            self.power.stay_off(now, self.settings.get("screen_s"), self.settings.get("deep_min"))
            self.battery.feed(hal.battery_mv())
        self.screens = [Home(self), StopwatchScreen(self), TimerScreen(self),
                        CompassScreen(self), SunScreen(self), SettingsScreen(self)]
        self.overlay = None
        self.portal = None          # phone setup: the network of the open card, polled here
        self.trans = None           # (t0, kind, start): page slide +1/-1 or O.SHEET_IN/OUT
        self._grab = False          # a closed overlay's last frame is still to become the sheet
        self.dots_until = 0
        self.redraw = True
        self.next_frame = now
        self._lit = None
        self._torch = False
        self.light = Backlight(hal)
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

    def persist(self):
        rtcstate.save(self)

    def place(self):
        """(latitude, longitude) in 1/100 degree: the exact spot if set, else the city."""
        g = self.settings.get("geo")
        if g and len(g) == 2 and abs(g[0]) <= 9000 and abs(g[1]) <= 18000:
            return g[0], g[1]
        z = zones.find(self.settings.get("tz"))
        return z[5], z[6]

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
        if self.portal:
            self.portal.poll(now)
        if self.timer.tick(now):
            self._timer_fired(now)
        if self.timer.state == DONE and not self.timer.ringing(now):
            self.dismiss_alarm(now)
        scr = self.overlay or self.screens[self.idx]
        state = self.power.update(now, self.settings.get("screen_s"), scr.keep_on(now))
        self._apply_power(state, now)
        if state != P.OFF:
            self.light.step(now)
            self._sensors(now)
            if self.battery.cutoff() and not isinstance(self.overlay, O.LowBattery):
                self.open_overlay(O.LowBattery(self, now))
            if self.idx == HOME and not self.overlay and self.screens[HOME].changed(now):
                self.redraw = True
            if self.redraw or now >= self.next_frame or self.trans:
                self.render(now)
        elif self.history.due(now) and self.climate.sample(now, self.settings.get("t_off")):
            self.history.add(now, self.climate.raw10, self.climate.rh10)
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
            scr = ov
        else:
            scr = self.screens[self.idx]
            scr.draw(fb, now)
            dots = dots and not scr.captures_nav    # a list draws its scrollbar there
            if dots:
                widgets.page_dots(fb, self.idx, len(self.screens))
        ok, back = scr.hints(now)                   # "hold" dots would run on from the page dots
        widgets.hints(fb, ok, back, (False, False) if dots and scr is not ov else scr.holds(now))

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
            fb.fill_rect(0, 63, 128, 1, 0)          # mid-slide too: row 63 stays dark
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
        torch = isinstance(self.overlay, Torch)         # it wants all the light there is
        if state == self._lit and torch == self._torch:
            return
        if state == P.OFF:
            self.hal.display_on(False)
            self.compass_active(False, now)
            self.settings.flush()
            self.persist()
            self.light.dark()
            self.screens[HOME].show(0)          # it wakes on the clock
        else:
            if self._lit == P.OFF or self._lit is None:
                self.hal.display_on(True)
                self.redraw = True
                self.compass_active(True, now)
            # Ramp the contrast from where the panel is. Dimming happens on its own: slow and
            # even. Wake, a key or a new brightness: quick; the alarm: at once.
            if state == P.DIM:
                self.light.to(now, DIM_CONTRAST, M.SLOW, M.ease_in_out)
            else:
                self.light.to(now, 255 if torch else CONTRAST[self.settings.get("bright")],
                              0 if torch or isinstance(self.overlay, O.Alarm) else M.BASE, M.ease_out)
        self._lit = state
        self._torch = torch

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
                hal.light_sleep(min(ms, self.history.ms_to_next(now)))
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
        busy = self.trans or self.light.active()    # a slide or a contrast ramp in progress
        if held or busy:
            wait = min(wait, 10)
        # (light sleep would take the phone's network down)
        light = not dev and not held and not busy and not (self.portal and self.portal.running())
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
        """Deep sleep. Timers keep running (RTC memory + timer wake-up). Unless it was switched
        off or the battery is empty it wakes for every slot of the climate history."""
        self.off = manual
        self._use_portal(None)
        self.settings.flush()
        self.clock.save()
        self.history.save()
        self.persist()
        self.compass_active(False, now)
        self.hal.display_on(False)
        self.hal.vibrate(False)
        dl = None if cutoff else self.timer.deadline()
        ms = None if dl is None else max(1, dl - now)
        if self.climate.sensor and not (manual or cutoff or self.battery.low_count):
            slot = self.history.ms_to_next(now) + 1000
            ms = slot if ms is None else min(ms, slot)
        self.hal.deep_sleep(ms, keys=not cutoff, hold_ok=manual)

    # --- sensors -----------------------------------------------------------------------------
    def _sensors(self, now):
        if self.climate.poll(now, self.settings.get("t_off"), self.settings.get("heat_min")):
            self.history.add(now, self.climate.raw10, self.climate.rh10)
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

    def _use_portal(self, portal):
        """Phone setup goes with its card: closed, replaced (alarm) or powered down = radio off."""
        if self.portal:
            self.portal.stop()
        self.portal = portal

    def open_overlay(self, ov):
        """Over a screen it slides up on a sheet (overlays.sheet_open); over one it swaps."""
        tr, self.trans = self.trans, None
        if self.overlay is None and ov.slide_in:
            self.trans = O.sheet_open(self, ov, tr, self.mono())
        self.overlay = ov
        self._use_portal(getattr(ov, "portal", None))
        self.redraw = True

    def close_overlay(self, ov):
        if self.overlay is ov:
            self.overlay = None
            self._use_portal(None)
            now = self.mono()
            self.compass_active(True, now)
            self.redraw = True
            self.trans = O.sheet_close(self, ov, self.trans, now)

    def open_calibration(self, now):
        if not self.mag_ok:
            self.open_overlay(O.Message(self, now, tr("calibration"), [tr("no_sensor")], 2500, "warn"))
            return
        self.open_overlay(O.Calibrate(self, now))

    def save_calibration(self, cal, now):
        self.settings.set("cal", cal)
        self.settings.flush()
        self.compass.set_cal(cal)
        self.compass.reset_motion()

    def settings_changed(self, flush):
        self.compass.set_cal(self.settings.get("cal"))
        i18n.use(self.settings.get("lang"))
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
        elif action == "phone":
            self.open_overlay(PhoneSetup(self, now))

    def sync_wifi(self, now):
        O.wifi_sync(self, now)

    def info_rows(self, now):
        return O.info_rows(self, now)
