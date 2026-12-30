# Sun page: how much daylight is left. The day is an arc from sunrise to sunset with the sun
# at its real place on it; at night the sun travels back under the horizon and the number
# counts down to sunrise. '#' pushes the moon in from the right (and back).
# services/sun.py does the astronomy, once a minute.
from core import zones
from core.buttons import EV_PRESS, OK
from services import sun as A
from ui import gfx, icons
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.gfx import isqrt
from ui.i18n import tr
from ui.screens.base import Screen

PUSH = 128                  # the moon sits a screen to the right: the headers never touch
HY = 51                     # horizon row
RX, RY = 52, 39             # half axes of the day arc: its top is row 12, its feet keep the low
                            # sun 6 px clear of the moon hint in the rail
FOOT = T.CX - 1 - RX        # first column of the arc
MIRROR = T.LEFT + T.RIGHT - 1       # x of the mirrored column: the content has an even width
SUN_R = 3
NIGHT_Y = 57                # the sun under the horizon, between the two times
NIGHT_X = 27                # its travel to each side of the centre
VALUE_Y = 25                # 24 px digits: rows 25..48, 2 blank rows above the horizon
POLAR_HY = 58               # polar day: horizon, and the path that never reaches it
POLAR_Y, POLAR_DY = 17, 5
TICK_MS = 2000              # a minute change is a tick only if the page was waiting for it

MOON_X, MOON_Y, MOON_R = 25, 37, 24     # x 1..49, rows 13..61: down to the text baseline
LIMB_DOTS = 24              # along the dark half of the limb, about 3 px apart
NEW_COS = 16025             # cos(12 degrees) * 16384: a new moon, see services/sun.py
COL_X = 55                  # text column next to the moon

DAY, NIGHT, POLAR_DAY, POLAR_NIGHT = range(4)


class View:
    """What the page shows for one minute."""

    def __init__(self, utc, zone, lat, lon):
        now = utc // 60 * 60
        noon = A.noon(utc, lon)
        d = A.daylight(noon, lat, lon)
        start = end = None
        if d[0] == A.NORMAL:
            if now < d[1]:                              # after midnight: before this sunrise
                p = A.daylight(A.noon(noon - A.DAY_S, lon), lat, lon)
                start, end = p[3] or noon - A.DAY_S // 2, d[1]
            elif now < d[3]:
                start, end = d[1], d[3]
            else:                                       # evening: show the coming day
                start = d[3]
                d = A.daylight(A.noon(noon + A.DAY_S, lon), lat, lon)
                end = d[1]
        self.left = 0
        if d[0] == A.NORMAL:
            self.mode = DAY if end == d[3] else NIGHT
            self.left = (end - now) // 60
            self.day_len = (d[3] - d[1]) // 60
        else:                       # one turn from solar midnight to solar midnight
            self.mode = POLAR_DAY if d[0] == A.POLAR_DAY else POLAR_NIGHT
            start, end = noon - A.DAY_S // 2, noon + A.DAY_S // 2
            self.day_len = 1440 if d[0] == A.POLAR_DAY else 0
        self.at = max(0, min(1000, (now - start) * 1000 // (end - start)))
        self.rise, self.noon, self.set = [A.minute_of_day(t, zone) for t in d[1:]]
        self.moon = A.moon(utc)
        self.south = lat < 0


def clock(m):
    return "%02d:%02d" % (m // 60, m % 60)


def span(m):
    s = "%d%s" % (m // 60, tr("u_h"))
    return s + " %d%s" % (m % 60, tr("u_m")) if m % 60 else s


def arc_points():
    """The day arc as pixels from sunrise to sunset (x, y, x, y...), one pixel thick."""
    half = []
    for i in range(361):
        a = i * 4                               # 1/16 degree
        p = (FOOT + ((RX * (16384 - gfx.cos16(a)) + 8192) >> 14),
             HY - ((RY * gfx.sin16(a) + 8192) >> 14))
        if half and half[-1] == p:
            continue
        if len(half) > 1 and abs(p[0] - half[-2][0]) < 2 and abs(p[1] - half[-2][1]) < 2:
            half.pop()                          # no stair corners
        half.append(p)
    out = bytearray()
    for p in half:
        out.extend(bytes(p))
    for p in reversed(half):
        out.extend(bytes((MIRROR - p[0], p[1])))
    return out


def moon_disc(fb, cx, cy, r, e10, south):
    """Lit part of the moon for an elongation e10 (tenths of a degree east of the sun), the
    dark limb as dots. South of the equator the picture is mirrored."""
    right = (e10 < 1800) != south
    c = gfx.cos16(e10 * 16 // 10)
    rr = r * r + r
    for dy in range(-r, r + 1):
        w = isqrt(rr - dy * dy)
        t = (w * c + 8192) >> 14                # terminator, + towards the lit limb
        if t > 0:
            t += 1                              # a crescent and a gibbous are exact negatives
        if t <= w:
            fb.fill_rect(cx + t if right else cx - w, cy + dy, w - t + 1, 1, 1)
    for i in range(LIMB_DOTS + 1):
        a = i * 2880 // LIMB_DOTS
        x, y = gfx.polar16(cx * 16 + 8, cy * 16 + 8, r * 16, -a if right else a)
        fb.pixel(x >> 4, y >> 4, 1)
        if c > NEW_COS:                         # nothing is lit: the whole circle in dots
            fb.pixel(2 * cx - (x >> 4), y >> 4, 1)


class SunScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.moon = False
        self._push = None           # (t0, page position at t0): 0 = sun, 1000 = moon
        self._ride = None           # t0 of the sun travelling to its place
        self._roll = None           # (t0, minutes left before the tick)
        self._key = None            # what the view was computed for
        self._view = None
        self._due = None            # when the next minute was expected on screen
        self._arc = None

    # --- protocol ----------------------------------------------------------------------------
    def enter(self, now):
        self._ride = now + M.BASE   # starts when the page has slid in
        self._due = None

    def interval(self, now):
        if self._push and M.active(now, self._push[0], M.BASE) \
                or self._ride is not None and M.active(now, self._ride, M.SLOW) \
                or self._roll and M.active(now, self._roll[0], M.BASE):
            return M.FRAME_MS
        return self._next_minute() if self._view else 0

    def on_key(self, kind, key, now):
        if kind == EV_PRESS and key == OK:
            self._push = (now, self._page(now))     # retargets from wherever the push is
            self.moon = not self.moon
            return True
        return False

    def hints(self, now):
        return "back" if self.moon else "moon", None

    def _next_minute(self):
        return 60000 - self.app.hal.wall_ms() % 60000 + 3

    def _page(self, now):
        to = 1000 if self.moon else 0
        p = self._push
        if p is None:
            return to
        q = M.progress(now, p[0], M.BASE)
        if q >= 1000:
            self._push = None
            return to
        return M.lerp(p[1], to, M.ease_out(q))

    def _update(self, now):
        """The view of this minute; None while the clock is not set."""
        a = self.app
        if not a.clock_known():
            self._key = self._view = self._due = None
            return None
        utc = a.clock.utc()
        lat, lon = a.place()
        tz = a.settings.get("tz")
        key = (utc // 60, tz, lat, lon)
        if key != self._key:
            old = self._view
            v = self._view = View(utc, zones.find(tz), lat, lon)
            self._key = key
            if old and self._due is not None and abs(now - self._due) < TICK_MS \
                    and v.mode == old.mode and v.left == old.left - 1:
                self._roll = (now, old.left)
            self._due = now + self._next_minute()
        return self._view

    # --- drawing -----------------------------------------------------------------------------
    def draw(self, fb, now):
        v = self._update(now)
        pos = self._page(now)
        if pos == 0:
            self._draw_sun(fb, now, v)
        elif pos == 1000:
            self._draw_moon(fb, v)
        else:
            ox = -(PUSH * pos // 1000)
            self._draw_sun(fb, now, v, ox)
            self._draw_moon(fb, v, ox + PUSH)
            fb.fill_rect(0, 0, T.LEFT, T.H, 0)                  # clip to the content area
            fb.fill_rect(T.RIGHT, 0, T.W - T.RIGHT, T.H, 0)     # (the rail is drawn after)

    def _draw_sun(self, fb, now, v, ox=0):
        Wg.header(fb, tr("sun"), x=T.LEFT + ox)
        cx = T.CX + ox
        if v is None:
            self._draw_arc(fb, ox, None)
            gfx.hline(fb, T.LEFT + ox, HY, T.RIGHT - T.LEFT)
            T.L.draw(fb, "--:--", cx, VALUE_Y, 1, CENTER)
            T.S.draw(fb, tr("no_time"), cx, T.BOTTOM - T.S_UP, 1, CENTER)
            return
        at = v.at
        if self._ride is not None:
            q = M.progress(now, self._ride, M.SLOW)
            at = M.lerp(0, at, M.ease_out(q))
            if q >= 1000:
                self._ride = None
        if v.mode >= POLAR_DAY:
            self._draw_polar(fb, v, at, ox)
            return
        T.S.draw(fb, tr("to_sunset" if v.mode == DAY else "to_sunrise"), T.RIGHT + ox, T.TOP,
                 1, RIGHT)
        self._draw_arc(fb, ox, at if v.mode == DAY else None)
        gfx.hline(fb, T.LEFT + ox, HY, T.RIGHT - T.LEFT)
        fb.fill_rect(T.LEFT + ox, HY + 1, T.RIGHT - T.LEFT, SUN_R, 0)   # it rises from behind
        if v.mode == NIGHT:
            gfx.ring(fb, cx + NIGHT_X - 2 * NIGHT_X * at // 1000, NIGHT_Y, SUN_R, SUN_R - 1)
        self._draw_value(fb, now, v.left, cx)
        y = T.BOTTOM - T.M_UP
        T.M.draw(fb, clock(v.rise), T.LEFT + ox, y)
        T.M.draw(fb, clock(v.set), T.RIGHT + ox, y, 1, RIGHT)

    def _draw_arc(self, fb, ox, at):
        """The passed part solid, the coming one dotted, the sun in a gap between them."""
        if self._arc is None:
            self._arc = arc_points()
        pts = self._arc
        n = len(pts) // 2
        sx = sy = -1
        if at is not None:
            a = 2880 * at // 1000
            c = RX * gfx.cos16(a) + 8192 >> 14
            sx = FOOT + RX - c + (1 if c < 0 else 0)        # the arc has two middle columns
            sy = HY - ((RY * gfx.sin16(a) + 8192) >> 14)
        rising = sx < T.CX
        for i in range(n):
            x, y = pts[2 * i], pts[2 * i + 1]
            if x < sx or x == sx and (y > sy if rising else y < sy) \
                    or min(i, n - 1 - i) % 3 == 0:
                fb.pixel(x + ox, y, 1)
        if at is not None:
            gfx.disc(fb, sx + ox, sy, SUN_R + 2, 0)
            gfx.disc(fb, sx + ox, sy, SUN_R)

    def _draw_value(self, fb, now, left, cx):
        """'3h 12m' (or '45 min') in large digits with small units, centred."""
        h, m = left // 60, left % 60
        uh, um = tr("u_h"), tr("u_m" if h else "u_min")
        parts = []
        if h:
            parts.append(("%d" % h, uh))
        if m or not h:
            parts.append(("%d" % m, um))
        r = self._roll
        e = M.ease_in_out(M.progress(now, r[0], M.BASE)) if r else 1000
        if e >= 1000:
            self._roll = None
        gap, wide = 1, 5
        w = sum([T.L.width(d) + gap + T.M.width(u) for d, u in parts]) + wide * (len(parts) - 1)
        x = cx - (w >> 1)
        for d, u in parts:
            old = d
            if e < 1000:
                old = "%d" % (r[1] // 60 if u == uh else r[1] % 60)
                if len(old) != len(d):
                    old = d
            Wg.roll_text(fb, T.L, old, d, x, x, VALUE_Y, e, True)
            x += T.L.width(d) + gap
            T.M.draw(fb, u, x, VALUE_Y + 23 - T.M_UP)
            x += T.M.width(u) + wide

    def _draw_polar(self, fb, v, at, ox):
        cx = T.CX + ox
        day = v.mode == POLAR_DAY
        top = 30 if day else 20                 # first cap row of the name
        T.B.draw(fb, tr("polar_day" if day else "polar_night"), cx, top - 2, 1, CENTER)
        T.S.draw(fb, tr("no_sunset" if day else "no_sunrise"), cx, top + 15, 1, CENTER)
        gfx.hline(fb, T.LEFT + ox, POLAR_HY if day else HY, T.RIGHT - T.LEFT)
        sx = T.LEFT + SUN_R + (T.RIGHT - T.LEFT - 1 - 2 * SUN_R) * at // 1000
        if not day:
            gfx.ring(fb, sx + ox, NIGHT_Y, SUN_R, SUN_R - 1)
            return
        sy = 0
        for x in range(T.LEFT, T.RIGHT):        # midnight, noon, midnight: up and down once
            y = POLAR_Y + ((POLAR_DY * gfx.cos16((x - T.LEFT) * 5760 // (T.RIGHT - T.LEFT - 1)) + 8192) >> 14)
            if x <= sx or x % 3 == 0:
                fb.pixel(x + ox, y, 1)
            if x == sx:
                sy = y
        gfx.disc(fb, sx + ox, sy, SUN_R + 2, 0)
        gfx.disc(fb, sx + ox, sy, SUN_R)

    def _draw_moon(self, fb, v, ox=0):
        if v is None:
            Wg.header(fb, tr("moon"), x=T.LEFT + ox)
            T.L.draw(fb, "--:--", T.CX + ox, VALUE_Y, 1, CENTER)
            T.S.draw(fb, tr("no_time"), T.CX + ox, T.BOTTOM - T.S_UP, 1, CENTER)
            return
        phase, pct, _, _, e10 = v.moon
        Wg.header(fb, tr("phases")[phase], x=T.LEFT + ox)
        moon_disc(fb, MOON_X + ox, MOON_Y, MOON_R, e10, v.south)
        x = COL_X + ox
        e = T.DM.draw(fb, "%d" % pct, x, 13)
        T.M.draw(fb, "%", e + 2, 13 + 15 - T.M_UP)
        for i, (label, val) in enumerate(((tr("day_len"), span(v.day_len)), (tr("noon"), clock(v.noon)))):
            base = 47 + 14 * i
            T.S.draw(fb, label, x, base - T.S_UP)
            T.M.draw(fb, val, T.RIGHT + ox, base - T.M_UP, 1, RIGHT)
