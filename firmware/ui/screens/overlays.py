# Modal overlays drawn over (instead of) the carousel: power off, low battery, messages,
# Wi-Fi sync, device info, boot splash. The base class and the sheet they slide in on are in
# sheet.py, the alarm and the calibration in their own files; all of it is reachable from here.
# Every animation is time based and lands on the designed frame.
import framebuf

from core import timeutil, zones
from core.buttons import BACK, EV_DOWN, EV_PRESS, OK
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.alarm import Alarm  # noqa: F401
from ui.screens.calibrate import Calibrate  # noqa: F401
from ui.screens.sheet import (IN_MS, OUT_MS, SHEET_IN, SHEET_OUT, Overlay, draw_sheet,  # noqa: F401
                              sheet_close, sheet_done, sheet_grab, sheet_open, sheet_y)

INFO_ROWS = 6


def drift_text(ppm):
    """Clock rate error as seconds per day (1 ppm = 0.0864 s/day): '+1.7 s/day', '+17 s/day'."""
    t = (abs(ppm) * 864 + 500) // 1000           # tenths of a second per day, rounded
    if t >= 100:
        return tr("s_day") % ("%s%d" % ("-" if ppm < 0 else "+", (t + 5) // 10))
    return tr("s_day") % T.signed1(-t if ppm < 0 else t)


def wifi_sync(app, now):
    """Settings -> time over Wi-Fi: a card while the radio blocks the loop, then the result."""
    app.open_overlay(Message(app, now, tr("wifi"), [tr("connecting")], 0, "wifi"))
    app.render(now)
    while app.trans or app.overlay.moving(app.mono()):  # let the card land and its icon draw
        app.hal.nap(M.FRAME_MS, False)
        app.render(app.mono())
    ms = app.hal.wifi_time()
    now = app.mono()
    if ms:
        app.clock.set_utc_ms(ms)
        f = app.local()
        lines = [tr("time_set"), "%02d:%02d:%02d" % (f[3], f[4], f[5])]
    else:
        lines = [tr("failed"), tr("check_net")]              # a failure reads as one at a glance
    app.open_overlay(Message(app, now, tr("wifi"), lines, 2500, "wifi" if ms else "warn"))


def info_rows(app, now):
    b = app.battery
    up = (now - app.boot_ms) // 60000
    rows = [(tr("version"), app.version),
            (tr("battery"), ("%s · %d%%" % (T.volts(b.mv), b.pct())) if b.mv else "--"),
            (tr("uptime"), tr("h_min") % (up // 60, up % 60)),
            (tr("memory"), tr("kb") % (app.hal.mem_free() // 1024)),
            (tr("drift"), drift_text(app.clock.ppm))]
    if app.clock.synced:
        f = timeutil.local_fields(app.clock.synced, zones.find(app.settings.get("tz")))
        rows.append((tr("last_sync"), "%d %s %02d:%02d" % (f[2], tr("months")[f[1] - 1], f[3], f[4])))
    return rows


_row = None


def _row_fb():
    """One-row scratch for copying a single row (MONO_VLSB rows are bits, not bytes)."""
    global _row
    if _row is None:
        _row = framebuf.FrameBuffer(bytearray(128), 128, 1, framebuf.MONO_VLSB)
    return _row


SQUEEZE = 450           # power off: share of the time the picture squeezes into a line
PULL = 850              # ... until here the line pulls in, then the last dot


def crt_off(fb, src, p, box):
    """Old-TV switch-off at progress p (0..1000) into an empty fb; box = (x0, y0, x1, y1)
    of the picture. Its rows squeeze into the line at its middle row and are OR-ed together,
    so it gets denser as it shrinks, like the beam. The line pulls in to a dot at its centre,
    and the dot goes out."""
    x0, y0, x1, y1 = box
    n = y1 - y0 + 1
    mid = (y0 + y1) // 2
    if p < SQUEEZE:
        h = M.lerp(n, 1, M.ease_in_out(p * 1000 // SQUEEZE))
        top = mid - (h - 1) // 2
        row = _row_fb()
        for ys in range(y0, y1 + 1):
            row.blit(src, 0, -ys)
            fb.blit(row, 0, top + (ys - y0) * h // n, 0)
    elif p < PULL:
        e = M.ease_in((p - SQUEEZE) * 1000 // (PULL - SQUEEZE))
        left = M.lerp(x0, T.CX, e)
        fb.fill_rect(left, mid, M.lerp(x1, T.CX, e) - left + 1, 1, 1)
    elif p < 1000:
        fb.pixel(T.CX, mid, 1)


class PowerOff(Overlay):
    """Confirm with '#': the picture switches off like an old TV, then the gadget sleeps."""

    def __init__(self, app, now):
        super().__init__(app, now)
        self.off_t0 = None
        self.src = None

    def keep_on(self, now):
        return self.off_t0 is not None

    def interval(self, now):
        return M.FRAME_MS if self.off_t0 is not None else 0

    def hints(self, now):
        return (None, None) if self.off_t0 is not None else ("ok", "back")

    def on_key(self, kind, key, now):
        if self.off_t0 is not None:
            if kind == EV_DOWN:                 # impatient: skip the rest of the collapse
                self.app.power_down(now, manual=True)
        elif kind == EV_PRESS and key == OK:
            self.off_t0 = now
        elif kind == EV_PRESS and key == BACK:
            self.close()
        return True

    def _picture(self, fb):
        # power mark 9 (like the alarm bell), 6 blank, caps 9, 7 blank, subtitle: 13..49, centred
        icons.draw(fb, "power", T.CX - icons.size("power")[0] // 2, 13)
        T.B.draw(fb, tr("off_ask"), T.CX, 28 - 2, 1, CENTER)
        T.S.draw(fb, tr("off_hint"), T.CX, 43, 1, CENTER)

    def draw(self, fb, now):
        if self.off_t0 is None:
            self._picture(fb)
            return
        if self.src is None:                    # the picture without hints, drawn once
            self.src = framebuf.FrameBuffer(bytearray(1024), 128, 64, framebuf.MONO_VLSB)
            self._picture(self.src)
        p = M.progress(now, self.off_t0, M.SLOW)
        w = T.S.width(tr("off_hint"))                 # the widest line: where the beam line starts
        crt_off(fb, self.src, p, (T.CX - w // 2, 14, T.CX - w // 2 + w - 1, 48))
        if p >= 1000:
            self.app.power_down(now, manual=True)


class LowBattery(Overlay):
    SHOW_MS = 3000
    slide_in = slide_out = False

    def keep_on(self, now):
        return True

    def interval(self, now):
        return 250

    def on_key(self, kind, key, now):
        return True

    def draw(self, fb, now):
        if now - self.t0 >= self.SHOW_MS:
            self.app.power_down(now, cutoff=True)
            return
        # battery 18 rows, 8 blank, caps 9, 7 blank, caps 6: 48 rows centred -> 8..55
        x, y = 45, 8                    # body 45..80 + nub 81..83: centred on x 64
        gfx.rrect(fb, x, y, 36, 18, 3, 1, fill=False)
        fb.fill_rect(x + 36, y + 5, 3, 8, 1)
        if (now - self.t0) // 500 % 2:
            fb.fill_rect(x + 3, y + 3, 4, 12, 1)
        T.B.draw(fb, tr("charge"), 64, 34 - 2, 1, CENTER)
        T.S.draw(fb, T.volts(self.app.battery.mv), 64, 50, 1, CENTER)


class Message(Overlay):
    """Short status card (Wi-Fi sync result, errors). Closes after ms or on any key. Its
    icon draws itself bottom-up once the card is in place (Wi-Fi: the arcs rise from the dot)."""

    def __init__(self, app, now, title, lines, ms=2500, icon=None):
        super().__init__(app, now)
        self.title, self.lines, self.ms, self.icon = title, lines, ms, icon

    def moving(self, now):
        return self.icon is not None and M.active(now, self.shown, M.FAST)

    def interval(self, now):
        if self.moving(now):
            return M.FRAME_MS
        return 200 if self.ms else 0

    def keep_on(self, now):
        return True

    def on_key(self, kind, key, now):
        if kind == EV_PRESS:
            self.close()
        return True

    def draw(self, fb, now):
        if self.ms and now - self.t0 >= self.ms:
            self.close()
        Wg.header(fb, self.title)
        # icon, 6 blank, then text lines (caps 7, pitch 12), centred under the header
        n = len(self.lines)
        ih = icons.size(self.icon)[1] + 6 if self.icon else 0
        y = T.centre(7, T.BOTTOM, ih + 7 + 12 * (n - 1))
        if self.icon:
            w, h = icons.size(self.icon)
            x = 64 - w // 2
            icons.draw(fb, self.icon, x, y)
            hide = M.lerp(h, 0, M.ease_out(M.progress(now, self.shown, M.FAST)))
            if hide:
                fb.fill_rect(x, y, w, hide, 0)
            y += ih
        for line in self.lines:
            T.M.draw(fb, line, 64, y - 1, 1, CENTER)
            y += 12


class Info(Overlay):
    def hints(self, now):
        return None, "back"

    def on_key(self, kind, key, now):
        if kind == EV_PRESS and key in (OK, BACK):
            self.close()
        return True

    def draw(self, fb, now):
        Wg.header(fb, tr("about"))
        rows = self.app.info_rows(now)
        assert len(rows) <= INFO_ROWS, "info rows would be cut off"
        y = 11                                   # caps 11.., pitch 9: six rows end on 61
        for label, val in rows:
            T.S.draw(fb, label, T.LEFT, y)
            T.S.draw(fb, val, T.RIGHT, y, 1, RIGHT)
            y += 9


# splash: the picture rests on the base line, row 40; the ridge starts that far below it
RIDGE = ((26, 41), (50, 11), (64, 29), (74, 19), (102, 41))
SNOW = ((44, 19), (47, 22), (50, 19), (53, 22), (56, 19))         # snow line, 1 px dark
BASE_ROW = 40
RISE = 31
SUN_AT = M.SLOW * 2 // 3        # the sun comes up while the ridge settles


class Splash(Overlay):
    """Boot picture: the ridge rises from its base line, then the sun comes up; it holds
    and then slides away like any overlay. A key skips it (and only skips it)."""
    MS = 700
    slide_in = False

    def interval(self, now):
        if M.active(now, self.t0 + SUN_AT, M.BASE):             # the whole intro
            return M.FRAME_MS
        return max(1, self.MS - (now - self.t0))

    def on_key(self, kind, key, now):
        if kind == EV_DOWN:
            self.app.buttons.swallow_held()     # the release must not act on the clock
            self.close()
        return True

    def draw(self, fb, now):
        if now - self.t0 >= self.MS:
            self.close()
        d = M.tween(now, self.t0, M.SLOW, RISE, 0, M.ease_in_out)
        gfx.poly(fb, [(x * 16, (y + d) * 16) for x, y in RIDGE])
        for i in range(4):
            gfx.line(fb, SNOW[i][0], SNOW[i][1] + d, SNOW[i + 1][0], SNOW[i + 1][1] + d, 0)
        if d:
            fb.fill_rect(0, BASE_ROW + 1, 128, RISE, 0)              # still below the ground
        s = M.progress(now, self.t0 + SUN_AT, M.BASE)
        if s > 0:
            e = M.ease_out(s)
            gfx.disc(fb, 92, M.lerp(17, 13, e), M.lerp(0, 3, e))
        T.S.draw(fb, "HIKE", 64, 49, 1, CENTER)
