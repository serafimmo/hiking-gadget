# Modal overlays drawn over (instead of) the carousel: alarm, calibration, power off,
# low battery, Wi-Fi sync, device info, boot splash. Their motion lives here as well: the
# sheet an overlay slides in on (app.py drives it), the splash intro, the power-off collapse,
# the calibration bars. Every animation is time based and lands on the designed frame.
import framebuf

from core import timeutil, zones
from core.buttons import BACK, EV_DOWN, EV_PRESS, OK
from services.compass import TARGET_SPAN, Calibrator
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.screens.base import Screen

INFO_ROWS = 6

# app.trans kinds besides the page slide (+1 / -1): an overlay sheet coming or going
SHEET_IN = 2
SHEET_OUT = 3
IN_MS = M.BASE          # opening answers a key: ease-out
OUT_MS = M.FAST         # leaving is quicker: ease-in


def volts(mv):
    """Millivolts to '3,92' (decimal comma, truncated to 10 mV)."""
    return "%d,%02d" % (mv // 1000, mv % 1000 // 10)


def drift_text(ppm):
    """Clock rate error as seconds per day (1 ppm = 0.0864 s/day): '+1,7 с/сут', '+17 с/сут'."""
    t = (abs(ppm) * 864 + 500) // 1000           # tenths of a second per day, rounded
    if t == 0:
        return "0,0 с/сут"
    sign = "-" if ppm < 0 else "+"
    if t >= 100:
        return "%s%d с/сут" % (sign, (t + 5) // 10)
    return "%s%d,%d с/сут" % (sign, t // 10, t % 10)


def wifi_sync(app, now):
    """Settings -> time over Wi-Fi: a card while the radio blocks the loop, then the result."""
    app.open_overlay(Message(app, now, "WI-FI", ["Подключение…"], 0, "wifi"))
    app.render(now)
    while app.trans or app.overlay.moving(app.mono()):  # let the card land and its icon draw
        app.hal.nap(M.FRAME_MS, False)
        app.render(app.mono())
    ms = app.hal.wifi_time()
    now = app.mono()
    if ms:
        app.clock.set_utc_ms(ms)
        f = app.local()
        lines = ["Время задано", "%02d:%02d:%02d" % (f[3], f[4], f[5])]
    else:
        lines = ["Не удалось", "проверьте сеть"]            # a failure reads as one at a glance
    app.open_overlay(Message(app, now, "WI-FI", lines, 2500, "wifi" if ms else "warn"))


def info_rows(app, now):
    b = app.battery
    up = (now - app.boot_ms) // 60000
    rows = [("Версия", app.version),
            ("Батарея", ("%s В · %d%%" % (volts(b.mv), b.pct())) if b.mv else "--"),
            ("Работает", "%d ч %d мин" % (up // 60, up % 60)),
            ("Память", "%d КБ" % (app.hal.mem_free() // 1024)),
            ("Ход часов", drift_text(app.clock.ppm))]
    if app.clock.synced:
        f = timeutil.local_fields(app.clock.synced, zones.find(app.settings.get("tz")))
        rows.append(("Сверено", "%02d.%02d %02d:%02d" % (f[2], f[1], f[3], f[4])))
    return rows


# --- the sheet: an overlay slides up over the screen and back down when it closes -----------
def sheet_y(now, tr):
    """Top row of the sliding sheet; tr = (t0, kind, start row). A reversal starts from
    wherever the sheet is, so a key during the slide never makes it jump."""
    t0, kind, y0 = tr
    if kind == SHEET_IN:
        return M.lerp(y0, 0, M.ease_out(M.progress(now, t0, IN_MS)))
    return M.lerp(y0, 64, M.ease_in(M.progress(now, t0, OUT_MS)))


def sheet_done(now, tr):
    return M.progress(now, tr[0], IN_MS if tr[1] == SHEET_IN else OUT_MS) >= 1000


def draw_sheet(fb, under, sheet, y):
    """The screen stays where it is; the overlay is opaque and covers it from row y down.
    Black on black has no edge, so the sheet carries one: a 1 px line with a dark row above
    (across the content, the rail keeps its hints), else the two texts would run together."""
    fb.blit(under, 0, 0)
    fb.blit(sheet, 0, y)
    fb.fill_rect(0, y - 2, 120, 1, 0)
    fb.fill_rect(0, y - 1, 120, 1, 1)


# The app's two scratch frames (the page slide uses them too): _fb_old holds the screen
# under the sheet, _fb_new the overlay on it. These return the new app.trans.
def sheet_open(app, ov, tr, now):
    """ov opens over a screen; tr was the running slide."""
    if app._grab:
        sheet_grab(app, now)
    if tr and tr[1] == SHEET_OUT:               # the last sheet is still leaving: turn back
        y = sheet_y(now, tr)
    else:
        y = 64
        if tr:                                  # mid page slide: the page at rest goes under
            app._compose(app._fb_old, now)
        else:
            app._old[:] = app.buf               # exactly what is on screen
    app.overlay = ov
    app._compose(app._fb_new, now)
    ov.shown = now + IN_MS
    return (now, SHEET_IN, y)


def sheet_close(app, ov, tr, now):
    if not ov.slide_out:
        return None
    if tr and tr[1] == SHEET_IN:                # closed while sliding in: turn back
        return (now, SHEET_OUT, sheet_y(now, tr))
    app._grab = True                            # its last frame is taken at the next render
    return (now, SHEET_OUT, 0)


def sheet_grab(app, now):
    """The overlay that just closed is in buf: it becomes the sheet, the screen goes under."""
    app._grab = False
    app._new[:] = app.buf
    app._compose(app._fb_old, now, now < app.dots_until)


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


class Overlay(Screen):
    fullscreen = True
    slide_in = True         # opens on a sheet sliding up over the screen (app.open_overlay)
    slide_out = True        # and slides back down when it closes

    def __init__(self, app, now):
        super().__init__(app)
        self.t0 = now
        self.shown = now    # when it is fully on screen: the app moves this on a slide-in

    def close(self):
        self.app.close_overlay(self)

    def moving(self, now):
        """True while it animates by itself (the Wi-Fi sync lets it finish first)."""
        return False


class Alarm(Overlay):
    """Timer reached zero: flash, any key stops it. Urgent: no slide, it is simply there."""
    slide_in = slide_out = False

    def keep_on(self, now):
        return True

    def interval(self, now):
        return 125

    def on_key(self, kind, key, now):
        if kind == EV_DOWN:
            self.app.buttons.swallow_held()     # its release must not restart the timer
            self.app.dismiss_alarm(now)
        return True

    def draw(self, fb, now):
        dt = now - self.t0
        flash = dt < 10000 and dt // 500 % 2 == 1
        ink = 1
        if flash:
            fb.fill(1)
            ink = 0
        elif dt >= 10000 and dt // 1000 % 2:
            gfx.rrect(fb, 0, 0, 128, 64, 4, 1, fill=False)
        # bell 9 rows, 6 blank, caps 9, 6 blank, digits 24: 54 rows centred -> 5..58
        icons.draw(fb, "bell", 64 - icons.size("bell")[0] // 2, 5, ink)
        T.B.draw(fb, "Время вышло", 64, 20 - 2, ink, CENTER)
        T.L.draw(fb, "00:00", 64, 35, ink, CENTER)


PUSH = 24               # 'Готово' replaces the instruction by a push inside rows 9..38


class Calibrate(Overlay):
    """Sweep the magnetometer through all orientations; '#' saves, '*' cancels."""

    def __init__(self, app, now):
        super().__init__(app, now)
        self.cal = Calibrator()
        self.bars = [(0, 0, None)] * 3          # per axis: (from, to, t0) in permille
        self.done_t0 = None
        app.compass_active(True, now)

    def keep_on(self, now):
        return True

    def moving(self, now):
        return M.active(now, self.done_t0, M.BASE) or \
            any(M.active(now, t, M.FAST) for _, _, t in self.bars)

    def interval(self, now):
        return M.FRAME_MS if self.moving(now) else 100

    def feed(self, x, y, z, now=None):
        """A magnetometer sample. Live (with now) every bar glides from where it is drawn to
        its new span and 'Готово' arrives once; without now (design sheets) they jump.
        True when something started to move (the app then draws at once)."""
        was = self.cal.progress() >= 100
        self.cal.feed(x, y, z)
        spans = self.cal.spans()
        moved = False
        for i in range(3):
            b = min(1000, spans[i] * 1000 // TARGET_SPAN)
            a0, b0, t0 = self.bars[i]
            if b != b0:
                a = b if now is None else M.tween(now, t0, M.FAST, a0, b0)
                self.bars[i] = (a, b, now)
                moved = True
        if not was and now is not None and self.cal.progress() >= 100:
            self.done_t0 = now
            moved = True
        return moved

    def hints(self, now):
        return ("ok" if self.cal.progress() >= 100 else None), "back"

    def on_key(self, kind, key, now):
        if kind == EV_PRESS and key == OK and self.cal.progress() >= 100:
            self.app.save_calibration(self.cal.result(), now)
            self.close()
        elif kind == EV_PRESS and key == BACK:
            self.close()
        return True

    def draw(self, fb, now):
        p = self.cal.progress()
        u = M.lerp(0, PUSH, M.ease_out(M.progress(now, self.done_t0, M.BASE))) if p >= 100 else 0
        if u < PUSH:                                                    # caps 14..20, 26..32
            T.M.draw(fb, "Вращайте во все", T.CX, 14 - 1 - u, 1, CENTER)
            T.M.draw(fb, "стороны", T.CX, 26 - 1 - u, 1, CENTER)
        if p >= 100:                                    # caps 20..26: centre of 14..32
            T.M.draw(fb, "Готово", T.CX, 20 - 1 + PUSH - u, 1, CENTER)
        if 0 < u < PUSH:                                # clip the push to its band
            fb.fill_rect(0, 0, 120, T.HEADER_H, 0)
            fb.fill_rect(0, 39, 120, 25, 0)
        Wg.header(fb, "КАЛИБРОВКА")
        T.S.draw(fb, "%d%%" % p, T.RIGHT, T.TOP, 1, RIGHT)
        for i, name in enumerate(("X", "Y", "Z")):
            y = T.BOTTOM - T.S_UP - (2 - i) * 8                         # caps 40.., 48.., 56..61
            T.S.draw(fb, name, T.LEFT, y)
            a, b, t0 = self.bars[i]
            gfx.bar(fb, 9, y + 2, 110, 2, M.tween(now, t0, M.FAST, a, b))  # middle cap rows


SUBTITLE = "включить: держать #"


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
        T.B.draw(fb, "Выключить?", T.CX, 28 - 2, 1, CENTER)
        T.S.draw(fb, SUBTITLE, T.CX, 43, 1, CENTER)

    def draw(self, fb, now):
        if self.off_t0 is None:
            self._picture(fb)
            return
        if self.src is None:                    # the picture without hints, drawn once
            self.src = framebuf.FrameBuffer(bytearray(1024), 128, 64, framebuf.MONO_VLSB)
            self._picture(self.src)
        p = M.progress(now, self.off_t0, M.SLOW)
        w = T.S.width(SUBTITLE)                 # the widest line: where the beam line starts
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
        T.B.draw(fb, "Зарядите", 64, 34 - 2, 1, CENTER)
        mv = self.app.battery.mv
        T.S.draw(fb, "%s В" % volts(mv), 64, 50, 1, CENTER)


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
        Wg.header(fb, "ОБ УСТРОЙСТВЕ")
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
        T.S.draw(fb, "HIKE  v2", 64, 49, 1, CENTER)
