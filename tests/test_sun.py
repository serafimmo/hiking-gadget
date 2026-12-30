"""Sun and moon: the astronomy against an independent double-precision reference (also with
every float cut to 32 bit, as on the gadget), and the Sun page on virtual time."""
import ast
import math
import os
import struct
import types

import pytest

import app as appmod
import render
from core import buttons as B
from core import timeutil, zones
from png import get_pixel
from services import sun as A
from ui import i18n
from ui import motion as M
from ui import theme as T
from ui.screens import sun as S

DAY = 86400
MSK = zones.find("msk")


def utc(y, mo, d, h=0, mi=0):
    return timeutil.days_from_civil(y, mo, d) * DAY + h * 3600 + mi * 60


@pytest.fixture(autouse=True)
def back_to_english():
    yield
    i18n.use("en")


# --- the module as the gadget runs it: every float operation rounded to 32 bit ---------------
def f32(v):
    return struct.unpack("f", struct.pack("f", v))[0] if isinstance(v, float) else v


BIN = {"Add": lambda a, b: a + b, "Sub": lambda a, b: a - b, "Mult": lambda a, b: a * b,
       "Div": lambda a, b: a / b, "FloorDiv": lambda a, b: a // b, "Mod": lambda a, b: a % b}


def binop(name, a, b):
    if name == "Div" or isinstance(a, float) or isinstance(b, float):
        a, b = f32(float(a)), f32(float(b))             # MicroPython converts the int first
    return f32(BIN[name](a, b))


class Cut(ast.NodeTransformer):
    ops = 0

    def wrap(self, node, fn, args):
        Cut.ops += 1
        return ast.copy_location(ast.Call(ast.Name(fn, ast.Load()), args, []), node)

    def visit_BinOp(self, node):
        self.generic_visit(node)
        return self.wrap(node, "_binop", [ast.Constant(type(node.op).__name__), node.left, node.right])

    def visit_AugAssign(self, node):
        load = ast.Name(node.target.id, ast.Load())
        v = self.visit(ast.copy_location(ast.BinOp(load, node.op, node.value), node))
        return ast.copy_location(ast.Assign([node.target], v), node)

    def visit_Constant(self, node):
        return self.wrap(node, "_f32", [node]) if isinstance(node.value, float) else node


def load32():
    with open(A.__file__, encoding="utf-8") as f:
        tree = ast.fix_missing_locations(Cut().visit(ast.parse(f.read())))
    mod = types.ModuleType("sun32")
    mod.__dict__.update(_f32=f32, _binop=binop)
    exec(compile(tree, "sun32", "exec"), mod.__dict__)

    def cut(fn):
        return lambda *a: f32(fn(*[f32(float(x)) for x in a]))
    m = types.SimpleNamespace(**{n: cut(getattr(math, n)) for n in ("sin", "cos", "atan2", "acos", "sqrt")})
    m.floor = math.floor
    mod.math = m
    return mod


A32 = load32()


def test_the_32_bit_build_really_is_32_bit():
    assert Cut.ops > 100
    assert A32.RAD == f32(0.017453293) != 0.017453293
    assert A32._binop("Add", 1.0, 1e-9) == 1.0
    assert abs(A32._binop("Add", 1796000000, 0.0) - 1796000000) <= 64      # a float cannot hold
    assert f32(1796000001.0) != 1796000001.0                               # a Unix time


# --- reference: Meeus ch. 22, 25 (sun), 47 (moon), doubles, no code shared --------------------
def sind(x):
    return math.sin(math.radians(x))


def cosd(x):
    return math.cos(math.radians(x))


def ref_sun_lon(t_s):
    T_ = (t_s / 86400.0 + 2440587.5 - 2451545.0 + 70 / 86400.0) / 36525.0       # with delta T
    L0 = 280.46646 + 36000.76983 * T_ + 0.0003032 * T_ * T_
    m = 357.52911 + 35999.05029 * T_ - 0.0001537 * T_ * T_
    c = (1.914602 - 0.004817 * T_) * sind(m) + (0.019993 - 0.000101 * T_) * sind(2 * m) \
        + 0.000289 * sind(3 * m)
    return L0 + c - 0.00569 - 0.00478 * sind(125.04 - 1934.136 * T_), T_


def ref_position(t_s, lat, lon):
    lam, T_ = ref_sun_lon(t_s)
    eps = 23.4392911 - 0.0130042 * T_ + 0.00256 * cosd(125.04 - 1934.136 * T_)
    ra = math.degrees(math.atan2(cosd(eps) * sind(lam), cosd(lam)))
    dec = math.degrees(math.asin(sind(eps) * sind(lam)))
    gmst = 280.46061837 + 360.98564736629 * (t_s / 86400.0 + 2440587.5 - 2451545.0)
    h = gmst + lon - ra
    el = math.degrees(math.asin(sind(lat) * sind(dec) + cosd(lat) * cosd(dec) * cosd(h)))
    az = math.degrees(math.atan2(sind(h), cosd(h) * sind(lat) - math.tan(math.radians(dec)) * cosd(lat)))
    return (az + 180) % 360, el


def ref_day(noon_s, lat, lon):
    """Sunrise and sunset by walking out from noon and bisecting the elevation."""
    out = []
    for side in (-1, 1):
        a = noon_s
        while ref_position(a, lat, lon)[1] > -0.833:
            a += side * 600
            if abs(a - noon_s) > 43200:
                return None
        if a == noon_s:
            return None
        lo, hi = a - side * 600, a
        while abs(hi - lo) > 1:
            mid = (lo + hi) / 2.0
            if ref_position(mid, lat, lon)[1] > -0.833:
                lo = mid
            else:
                hi = mid
        out.append(hi)
    return out


MOON_L = ((0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314), (0, 0, 2, 0, 213618),
          (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332), (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066),
          (2, 0, 1, 0, 53322), (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
          (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327))
MOON_B = ((0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693), (2, 0, 0, -1, 173237),
          (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271))


def ref_moon(t_s):
    """(illuminated percent, elongation in longitude 0..360)."""
    lam, T_ = ref_sun_lon(t_s)
    lp = 218.3164477 + 481267.88123421 * T_
    args = (297.8501921 + 445267.1114034 * T_, 357.5291092 + 35999.0502909 * T_,
            134.9633964 + 477198.8675055 * T_, 93.2720950 + 483202.0175233 * T_)

    def series(tab):
        return sum(k * sind(sum(n * a for n, a in zip(row, args))) for *row, k in tab) / 1e6
    lon, lat = lp + series(MOON_L), series(MOON_B)
    psi = math.degrees(math.acos(cosd(lat) * cosd(lon - lam)))
    i = math.degrees(math.atan2(149.6e6 * sind(psi), 384400 - 149.6e6 * cosd(psi)))
    return 50 * (1 + cosd(i)), (lon - lam) % 360


def apart(a, b, turn=360.0):
    return abs((a - b + turn / 2) % turn - turn / 2)


# --- accuracy --------------------------------------------------------------------------------
def test_reference_against_known_events():
    """Published moments (UTC), so that the reference itself is not taken on trust."""
    assert apart(ref_sun_lon(utc(2026, 3, 20, 14, 46))[0] % 360, 0) < 0.01       # equinox
    assert apart(ref_sun_lon(utc(2026, 12, 21, 20, 50))[0] % 360, 270) < 0.01    # solstice
    assert apart(ref_moon(utc(2026, 8, 12, 17, 37))[1], 0) < 0.1                 # solar eclipse
    assert apart(ref_moon(utc(2026, 8, 28, 4, 18))[1], 180) < 0.1                # lunar eclipse


@pytest.mark.parametrize("mod", (A, A32), ids=("double", "float32"))
def test_sunrise_and_sunset_within_two_minutes(mod):
    worst = 0
    for lat in (-65, -45, -20, 0, 30, 45, 55.79, 60, 65):
        for lon in (-122.42, 0, 49.12, 158.65):
            for k in range(0, 366, 5):
                near = utc(2026, 1, 1, 12) + k * DAY - int(lon * 240)
                n = mod.noon(near, int(round(lon * 100)))
                assert abs(n - near) < 1200
                kind, rise, _, sset = mod.daylight(n, int(round(lat * 100)), int(round(lon * 100)))
                ref = ref_day(n, lat, lon)
                assert kind == A.NORMAL and ref, (lat, lon, k)
                worst = max(worst, abs(rise - ref[0]), abs(sset - ref[1]))
                assert apart(ref_position(n, lat, lon)[0] % 180, 0, 180) < 0.2 or abs(lat) < 25
    print("sunrise / sunset: worst %d s" % worst)
    assert worst <= 120


@pytest.mark.parametrize("mod", (A, A32), ids=("double", "float32"))
def test_position_within_half_a_degree(mod):
    waz = wel = 0
    for lat in (-65, -30, 0, 43, 55.79, 65, 80):
        for k in range(1500):
            t = utc(2026, 1, 1) + k * 21011
            lon = -180 + k * 37 % 360
            az, el = mod.position(t, int(round(lat * 100)), lon * 100)
            raz, rel = ref_position(t, lat, lon)
            assert isinstance(az, int) and isinstance(el, int) and 0 <= az < 3600
            wel = max(wel, abs(el / 10.0 - rel))
            waz = max(waz, apart(az / 10.0, raz) * cosd(rel))     # on the sky: azimuth has no
    print("position: azimuth %.3f, elevation %.3f deg" % (waz, wel))    # meaning at the zenith
    assert waz < 0.5 and wel < 0.5


@pytest.mark.parametrize("mod", (A, A32), ids=("double", "float32"))
def test_moon_within_four_points(mod):
    worst = wel = 0
    for k in range(0, 5 * 365 * 4):
        t = utc(2026, 1, 1) + k * 21600
        phase, pct, waxing, age10, e10 = mod.moon(t)
        lit, e = ref_moon(t)
        worst = max(worst, abs(pct - lit))
        wel = max(wel, apart(e10 / 10.0, e))
        if 3 < e < 177 or 183 < e < 357:
            assert waxing == (e < 180)
        assert 0 <= phase <= 7 and 0 <= age10 <= 295
    print("moon: lit %.2f points, elongation %.2f deg" % (worst, wel))
    assert worst < 4 and wel < 2


def test_pole_and_date_line_do_not_break():
    for mod in (A, A32):
        for lat in (-9000, 9000):
            for lon in (-18000, 18000):
                for k in range(0, 366, 7):
                    t = utc(2026, 1, 1) + k * DAY + 12345
                    mod.position(t, lat, lon)
                    mod.daylight(mod.noon(t, lon), lat, lon)


def test_phases_by_name():
    for when, phase, waxing in (
            ((2026, 8, 12, 17), 0, None), ((2026, 12, 13, 12), 1, True), ((2026, 12, 17, 6), 2, True),
            ((2026, 12, 20, 12), 3, True), ((2026, 8, 28, 4), 4, None), ((2026, 12, 27, 12), 5, False),
            ((2026, 12, 30, 19), 6, False), ((2027, 1, 3, 12), 7, False)):
        m = A.moon(utc(*when))
        assert m[0] == phase and waxing in (None, m[2]), (when, m)


def test_day_times_are_local_minutes():
    days = timeutil.days_from_civil(2026, 12, 7)
    k, r, n, s = A.day_times(days, MSK, 5575, 3762)
    assert k == A.NORMAL and abs(r - (8 * 60 + 44)) <= 2 and abs(s - (15 * 60 + 58)) <= 2 and r < n < s
    kzn = A.day_times(days, zones.find("kzn"), 5579, 4912)
    assert r - kzn[1] == pytest.approx(46, abs=1)               # same zone, 46 minutes earlier
    # daylight saving: London, the day before and the day of the change
    d = timeutil.days_from_civil(2026, 3, 28)
    a, b = [A.day_times(d + i, zones.find("lon"), 5151, -13)[2] for i in (0, 1)]
    assert 59 <= b - a <= 60
    june, dec = timeutil.days_from_civil(2026, 6, 21), timeutil.days_from_civil(2026, 12, 21)
    assert A.day_times(june, MSK, 6897, 3308)[0] == A.POLAR_DAY
    assert A.day_times(dec, MSK, 6897, 3308)[0] == A.POLAR_NIGHT
    assert A.day_times(dec, MSK, 6897, 3308)[1] is None


# --- the view of a minute --------------------------------------------------------------------
def test_countdown_is_continuous():
    """Minute by minute over days, also where the sun sets after local midnight: it only ever
    counts down by one, and reaches the time shown."""
    for lat, lon, day in ((5575, 3762, (2026, 12, 6)), (6500, 3762, (2026, 6, 20)),
                          (-3387, 15121, (2026, 3, 1)), (5575, 17900, (2026, 9, 1))):
        prev = None
        for k in range(2 * 1440):
            v = S.View(utc(*day) + k * 60 + 7, MSK, lat, lon)
            assert v.mode in (S.DAY, S.NIGHT) and v.left > 0
            now = (utc(*day) // 60 + k + 180) % 1440
            assert (now + v.left) % 1440 == (v.set if v.mode == S.DAY else v.rise)
            if prev and prev.mode == v.mode:
                assert v.left == prev.left - 1 and v.at >= prev.at
            elif prev:
                assert prev.left == 1 and v.at == 0
            prev = v


def test_into_and_out_of_the_polar_seasons():
    seen = []
    for k in range(366 * 8):
        v = S.View(utc(2026, 1, 1) + k * 10800, MSK, 6897, 3308)
        assert 0 <= v.at <= 1000 and (v.mode >= S.POLAR_DAY or 0 < v.left <= 1440)
        name = v.mode if v.mode >= S.POLAR_DAY else "normal"
        if not seen or seen[-1] != name:
            seen.append(name)
    assert seen == [S.POLAR_NIGHT, "normal", S.POLAR_DAY, "normal", S.POLAR_NIGHT]


# --- the page --------------------------------------------------------------------------------
def page(tmp_path, when=(2026, 12, 7, 11, 27), lang="en", geo=None, wall=None):
    render.LANG = lang
    try:
        a = render.make_app(str(tmp_path), wall=utc(*when) * 1000 + 5000 if wall is None else wall)
    finally:
        render.LANG = "en"
    a.settings.set("geo", geo)
    render.frame(a, appmod.SUN)
    return a, a.screens[appmod.SUN]


def pixels(buf):
    return {(x, y) for x in range(128) for y in range(64) if get_pixel(buf, x, y)}


def layer(a, draw):
    a.fb.fill(0)
    draw(a.fb)
    return pixels(a.buf)


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_digits_never_touch_the_arc_the_sun_or_the_times(tmp_path, monkeypatch, lang):
    monkeypatch.setattr(M, "ENABLED", False)
    a, s = page(tmp_path, lang=lang)
    for day, lat in (((2026, 6, 21), 6500), ((2026, 6, 21), 5575), ((2026, 12, 21), 6500),
                     ((2026, 3, 20), 0)):
        for k in range(0, 1440, 11):
            v = S.View(utc(*day) + k * 60, MSK, lat, 3762)
            s._view = v
            value = layer(a, lambda fb: s._draw_value(fb, 0, v.left, T.CX))
            every = layer(a, lambda fb: s._draw_sun(fb, 0, v))
            rest = every - value
            near = [p for p in rest for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                    if (p[0] + dx, p[1] + dy) in value]
            assert value <= every and not near, (lang, day, lat, k, near[:3])
            assert v.mode != S.DAY or not [p for p in every if S.HY < p[1] < T.BOTTOM - 6]
            assert all(T.LEFT <= x < T.RIGHT and y <= 62 for x, y in every), (day, lat, k)


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_texts_fit(tmp_path, lang):
    page(tmp_path, lang=lang)
    tr, width = i18n.tr, T.RIGHT - T.LEFT
    assert all(T.S.width(p) <= width for p in tr("phases"))
    assert T.S.width(tr("sun")) + 6 + max(T.S.width(tr(k)) for k in ("to_sunset", "to_sunrise")) <= width
    col = T.RIGHT - S.COL_X
    assert T.S.width(tr("day_len")) + 3 + T.M.width(S.span(23 * 60 + 59)) <= col
    assert T.S.width(tr("noon")) + 3 + T.M.width("00:00") <= col


def test_passed_part_is_solid_and_the_arc_is_symmetric(tmp_path):
    a, s = page(tmp_path)
    pts = S.arc_points()
    pts = list(zip(pts[::2], pts[1::2]))
    assert {(S.MIRROR - x, y) for x, y in pts} == set(pts) and len(set(pts)) == len(pts)
    assert all(max(abs(p[0] - q[0]), abs(p[1] - q[1])) == 1 for p, q in zip(pts, pts[1:]))
    for at in (0, 1, 250, 499, 500, 501, 750, 1000):
        lit = layer(a, lambda fb: s._draw_arc(fb, 0, at))
        i = min(range(len(pts)), key=lambda k: abs(k - at * (len(pts) - 1) / 1000.0))
        before = [p for p in pts[:max(0, i - 12)]]
        after = [p for p in pts[i + 12:]]
        assert all(p in lit for p in before), at
        assert len(after) < 6 or sum(p in lit for p in after) < len(after) * 0.45, at
        mirrored = {(S.MIRROR - x, y) for x, y in layer(a, lambda fb: s._draw_arc(fb, 0, None))}
        assert mirrored == layer(a, lambda fb: s._draw_arc(fb, 0, None))


def test_moon_disc_matches_the_phase(tmp_path):
    a, _ = page(tmp_path)
    r = 24
    full = len(layer(a, lambda fb: S.moon_disc(fb, 60, 32, r, 1800, False)))
    for e10 in range(0, 3600, 50):
        n = layer(a, lambda fb: S.moon_disc(fb, 60, 32, r, e10, False))
        south = layer(a, lambda fb: S.moon_disc(fb, 60, 32, r, e10, True))
        want = 50 * (1 - cosd(e10 / 10.0))
        assert abs(len(n) * 100.0 / full - want) < 5, e10
        if 200 < e10 < 1600 or 2000 < e10 < 3400:
            right = sum(x > 60 for x, _ in n) > sum(x < 60 for x, _ in n)
            assert right == (e10 < 1800), e10
            assert sum(x > 60 for x, _ in south) == sum(x < 60 for x, _ in n), e10


def spy(monkeypatch):
    made = []
    real = S.View

    def view(*args):
        made.append(args)
        return real(*args)
    monkeypatch.setattr(S, "View", view)
    return made


def test_astronomy_once_a_minute_and_after_every_change(tmp_path, monkeypatch):
    a, s = page(tmp_path)
    made = spy(monkeypatch)
    a.settings.set("screen_s", 120)
    a.power.activity(a.mono())
    a.redraw = True
    a.step()
    frames = a.hal.frames
    t = a.mono()
    while a.mono() < t + 120000:
        a.step()
    assert len(made) == 2                                   # 11:27:05 + 120 s: two new minutes
    assert a.hal.frames - frames < 40                       # a short roll per minute, then idle
    assert s.interval(a.mono()) > 1000
    n = len(made)
    a.settings.set("tz", "vvo")
    s.draw(a.fb, a.mono())
    a.settings.set("geo", [6010, 3020])
    s.draw(a.fb, a.mono())
    a.clock.set_utc_ms(utc(2027, 6, 1, 3) * 1000)
    s.draw(a.fb, a.mono())
    s.draw(a.fb, a.mono())
    assert len(made) == n + 3 and s._view.mode == S.DAY


def test_right_after_midnight(tmp_path):
    a, s = page(tmp_path, when=(2026, 12, 7, 20, 59))       # 23:59 in Moscow
    left, times = s._view.left, (s._view.rise, s._view.set)
    a.hal.advance(60000)
    render.frame(a, appmod.SUN)
    assert a.local()[:5] == (2026, 12, 8, 0, 0)
    assert s._view.left == left - 1 and (s._view.rise, s._view.set) == times


def test_minute_tick_rolls_only_when_watched(tmp_path):
    a, s = page(tmp_path)
    s._ride = None
    a.hal.advance(s.interval(a.mono()))
    s.draw(a.fb, a.mono())
    assert s._roll and s.interval(a.mono()) == M.FRAME_MS
    a.hal.advance(M.BASE + 1)
    s.draw(a.fb, a.mono())
    assert s._roll is None
    a.hal.advance(180000)                                   # the screen was off meanwhile
    s.draw(a.fb, a.mono())
    assert s._roll is None


def test_sun_travels_in_once_and_lands_on_the_resting_frame(tmp_path):
    a, s = page(tmp_path)
    rest = render.frame(a, appmod.SUN)
    a.idx = appmod.COMPASS
    a.go(1, a.mono())
    seen = []
    for _ in range(60):
        a.trans = None
        a.dots_until = 0
        a.render(a.mono())
        seen.append(bytes(a.buf))
        a.hal.advance(M.FRAME_MS)
    assert len(set(seen)) > 6 and seen[-1] == rest
    assert s._ride is None and s.interval(a.mono()) > 1000


def test_keys(tmp_path):
    a, s = page(tmp_path)
    now = a.mono()
    s._ride = None
    assert s.hints(now) == ("moon", None)
    assert not s.on_key(B.EV_PRESS, B.BACK, now)
    sun = render.frame(a, appmod.SUN)
    assert s.on_key(B.EV_PRESS, B.OK, now) and s.moon and s.interval(now) == M.FRAME_MS
    assert s.hints(now) == ("back", None)
    a.hal.advance(60)
    a.render(a.mono())
    mid = bytes(a.buf)
    assert not any(get_pixel(mid, x, y) for x in (0, 117, 118, 119, 120, 127) for y in range(41))
    a.hal.advance(M.BASE)
    moon = render.frame(a, appmod.SUN)
    assert len({sun, mid, moon}) == 3
    assert s.on_key(B.EV_PRESS, B.OK, a.mono())
    a.hal.advance(M.BASE + 1)
    assert render.frame(a, appmod.SUN) == sun


def test_clock_not_set_then_set(tmp_path):
    a, s = page(tmp_path, wall=1000)
    assert s._view is None and s.interval(a.mono() + 1000) == 0
    a.clock.set_utc_ms(utc(2026, 12, 7, 12) * 1000)
    render.frame(a, appmod.SUN)
    assert s._view.mode == S.DAY


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_every_state_is_drawn(tmp_path, monkeypatch, lang):
    import states_sun
    monkeypatch.setattr(render, "LANG", lang)
    got = states_sun.states(str(tmp_path))
    assert len(got) >= 10 and len({f for _, f in got}) == len(got)
    assert all(n.startswith("Sun") and len(f) == 1024 for n, f in got)
    assert os.listdir(str(tmp_path))
