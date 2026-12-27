"""Compass v3: dialling in a bearing by hand, the sun mark on the card, the interference warning
and the honest verdict of a calibration."""
import math

import framebuf
import pytest

import render
from core import buttons as B
from core.buttons import BACK, DOWN, EV_DOWN, EV_LONG, EV_PRESS, EV_REPEAT, OK, UP
from png import get_pixel
from services import compass as S
from services import sun
from states_compass import turned
from ui import i18n
from ui import motion as M
from ui.screens import compass as C
from ui.screens import overlays as O
from ui.screens.bearing import step_deg

CAL6 = [0, 0, 0, 1024, 1024, 1024]
FAKE_FIELD = 4472                   # the fake magnetometer: 2000 LSB level, 4000 LSB down


@pytest.fixture(autouse=True)
def russian(monkeypatch):
    was = i18n.code()
    monkeypatch.setattr(render, "LANG", "ru")
    i18n.use("ru")
    yield
    i18n.use(was)


@pytest.fixture()
def a(tmp_path):
    """Compass page, awake, the fake magnetometer settled at 273 degrees."""
    app = render.make_app(str(tmp_path))
    app.settings.set("cal", CAL6 + [FAKE_FIELD])
    app.settings_changed(flush=False)
    render.frame(app, 3)
    return app


def run(a, ms):
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


def scr(a):
    return a.screens[3]


def hold_ok(a):
    a.hal.press(OK, hold=B.LONG_MS + 300)
    run(a, B.LONG_MS + 600)


def tap(a, key):
    a.hal.press(key, hold=60)
    run(a, 400)


def shot(a, now):
    a.trans, a.dots_until = None, 0
    a.render(now)
    return bytes(a.buf)


def rest(a, now):
    a.trans, a.dots_until = None, 0
    render.resting_render(a, now)
    return bytes(a.buf)


def blank(fill=0):
    buf = bytearray(1024)
    fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
    fb.fill(fill)
    return fb, buf


def ink(buf, lit=1):
    return {(x, y) for y in range(64) for x in range(64) if get_pixel(buf, x, y) == lit}


def grown(px):
    return {(x + i, y + j) for x, y in px for i in (-1, 0, 1) for j in (-1, 0, 1)}


# --- dialling a bearing ----------------------------------------------------------------------
def test_hold_dial_confirm_with_real_keys(a):
    hold_ok(a)
    s = scr(a)
    assert s.dial.on and a.lock10 is None               # the release did not act as a press
    assert s.dial.target10 == 2730 and s.captures_nav
    tap(a, UP)
    tap(a, UP)
    assert s.dial.target10 == 2750 and a.idx == 3       # the arrows no longer turn pages
    tap(a, DOWN)
    assert a.lock10 is None                             # nothing is locked before '#'
    tap(a, OK)
    assert a.lock10 == 2740 and not s.dial.on and not s.captures_nav
    assert b'"lk": 2740' in a.hal.rtc                   # survives deep sleep
    tap(a, DOWN)
    assert a.idx == 4                                   # the carousel is back


def test_cancel_restores_the_old_lock_or_none(a):
    for old in (None, 455):
        a.lock10 = old
        hold_ok(a)
        assert scr(a).dial.target10 == (old or 2730)
        a.hal.press(UP, hold=900)
        run(a, 1200)
        assert scr(a).dial.target10 != (old or 2730)
        tap(a, BACK)
        assert a.lock10 == old and not scr(a).dial.on and a.overlay is None


def test_confirming_an_untouched_lock_keeps_it_exactly(a):
    a.lock10 = 456
    hold_ok(a)
    tap(a, OK)
    assert a.lock10 == 456


def test_steps_accelerate_and_wrap():
    assert step_deg(359, 1, 0) == 0 and step_deg(0, -1, 0) == 359
    assert step_deg(47, 1, 8) == 50 and step_deg(47, -1, 8) == 45
    assert step_deg(50, 1, 30) == 60 and step_deg(55, -1, 30) == 50
    assert step_deg(355, 1, 30) == 0 and step_deg(0, -1, 30) == 350
    for d in (1, -1):
        deg, seen = 7, [7]
        for r in range(60):
            deg = step_deg(deg, d, r)
            assert 0 <= deg < 360
            seen.append(deg)
        jumps = [(q - p) * d % 360 for p, q in zip(seen, seen[1:])]
        assert min(jumps) >= 1 and jumps[:6] == [1] * 6 and jumps[-1] == 10


def test_half_a_turn_is_quick_and_a_new_press_is_fine_again(a):
    hold_ok(a)
    t = a.hal.t
    a.hal.press(DOWN, hold=6000)
    while (2730 - scr(a).dial.target10) % 3600 < 1800:
        a.step()
        assert a.hal.t - t < 4000
    a.hal.script, a.hal.keymask = [], 0
    run(a, 200)
    was = scr(a).dial.target10
    tap(a, UP)
    assert scr(a).dial.target10 == was + 10


def test_number_is_the_target_and_the_card_follows_the_sensor(a):
    hold_ok(a)
    run(a, 500)
    before = rest(a, a.mono())
    a.hal.mag.heading = 200
    run(a, 3000)
    after = rest(a, a.mono())
    assert scr(a).dial.target10 == 2730
    panel = [(x, y) for x in range(64, 128) for y in range(64)]
    assert all(get_pixel(before, x, y) == get_pixel(after, x, y) for x, y in panel)
    assert ink(before) != ink(after)                    # ... while the card turned


def test_editor_survives_the_screen_going_off(a):
    a.lock10 = 100
    hold_ok(a)
    tap(a, UP)
    a.screen_off(a.mono())
    run(a, 3000)
    assert not a.hal.disp and b'"lk": 100,' in a.hal.rtc    # asleep it is still the old lock
    a.hal.press(OK, hold=B.LONG_MS + 200)                # the wake press does nothing at all
    run(a, 1500)
    assert a.hal.disp and scr(a).dial.on and scr(a).dial.target10 == 110
    tap(a, UP)
    tap(a, OK)
    assert a.lock10 == 120


def test_lost_sensor_gives_the_arrows_back(a):
    hold_ok(a)
    a.hal.mag.fail = True
    run(a, 200)
    assert not a.mag_ok and not scr(a).captures_nav
    tap(a, DOWN)
    assert a.idx == 4


def test_no_dialling_without_a_heading(a):
    a.compass.heading10 = None
    assert not scr(a).on_key(EV_LONG, OK, 0) and scr(a).holds(0) == (False, False)


def test_hints_and_hold_dots(a):
    s, now = scr(a), a.mono()
    assert s.holds(now) == (True, False)
    s.on_key(EV_LONG, OK, now)
    assert s.holds(now) == (False, False) and s.hints(now) == ("ok", "back")
    a.mag_ok = False
    assert s.holds(now) == (False, False)


@pytest.mark.parametrize("lock", (None, 450))
@pytest.mark.parametrize("last", ("open", "turn", "ok", "cancel"))
def test_dial_animations_land_on_the_resting_frame(a, lock, last):
    s, now = scr(a), a.mono()
    a.lock10 = lock
    keys = [(EV_LONG, OK), (EV_DOWN, UP)] + [(EV_REPEAT, UP)] * 9
    keys = {"open": keys[:1], "turn": keys, "ok": keys + [(EV_PRESS, OK)],
            "cancel": keys + [(EV_PRESS, BACK)]}[last]
    for kind, k in keys[:-1]:
        s.on_key(kind, k, now)
        now += 400
    s.on_key(keys[-1][0], keys[-1][1], now)
    assert s.interval(now) == M.FRAME_MS
    films = [shot(a, now + t) for t in range(0, M.BASE + 20, 8)]
    end = rest(a, now + M.BASE)
    assert films[-1] == end and films[0] != end and len(set(films)) >= 4
    assert s.interval(now + M.BASE) == 33
    for f in films:
        assert not [y for y in range(64) if get_pixel(f, 120, y)]
        assert not [x for x in range(128) if get_pixel(f, x, 63)]


def test_index_glides_the_short_way_and_never_lags(a):
    d = scr(a).dial
    d.open(3590, 0)
    d.turn(1, False, 1000)
    d.turn(1, False, 1200)
    assert d.target10 == 10 and d.shown(1200, 10) == 0
    d.turn(-1, False, 2000)
    d.turn(-1, False, 2200)
    assert 3590 <= d.shown(2230, d.target10) < 3600 and d.shown(2200 + M.FAST, d.target10) == 3590


# --- the sun on the card ---------------------------------------------------------------------
@pytest.fixture(params=("en", "ru"))
def lang(request, a):
    i18n.use(request.param)
    return request.param


def sun_px(s, h, az):
    fb, buf = blank()
    s._sun_mark(fb, h * 16, az * 16)
    return ink(buf)


def test_sun_is_always_the_same_whole_sign_clear_of_the_rim(a):
    s = scr(a)
    fb, buf = blank()
    s._card(fb, 0, None)
    ring = {p for p in ink(buf) if (p[0] - C.CX) ** 2 + (p[1] - C.CY) ** 2 >= 27.6 ** 2}
    shapes = set()
    for rel in range(0, 360, 2):
        px = sun_px(s, 0, rel)
        x0, y0 = min(x for x, _ in px), min(y for _, y in px)
        shapes.add(frozenset((x - x0, y - y0) for x, y in px))
        assert not px & ring, rel
    assert len(shapes) == 1 and len(next(iter(shapes))) == 17


def test_sun_never_touches_letters_needle_or_graduation(a, lang):
    s = scr(a)
    for h in range(0, 360, 21):
        for az in range(0, 360, 6):
            px = sun_px(s, h, az)
            fb, buf = blank()
            s._needle(fb, h * 16)
            needle = ink(buf)
            fb, buf = blank()
            s._letters(fb, h * 16, az * 16)
            letters = ink(buf)
            assert not px & letters and not needle & letters, (h, az)
            if 40 <= az <= 320:         # north of that only the midnight sun: may come close
                assert not grown(px | needle) & letters, (h, az)
            fb, buf = blank()
            s._ticks(fb, h * 16, None, az * 16)
            assert not grown(px) & ink(buf), (h, az)


def test_letters_stay_put_without_a_sun_nearby(a):
    s = scr(a)
    for az in (None, 45, 135, 225, 315):
        fb, buf = blank()
        s._letters(fb, 0, None if az is None else az * 16)
        if az is None:
            home = ink(buf)
        assert ink(buf) == home, az


def test_sun_and_lock_index_never_mix(a):
    s = scr(a)
    seen = hidden = 0
    for h in range(0, 360, 40):
        for az in range(0, 360, 25):
            for d in (-40, -24, -20, -16, -8, 0, 4, 12, 20, 21, 32):
                lock10 = (az + d) % 360 * 10
                fb, buf = blank(1)
                s._index(fb, h * 16, lock10)
                halo = ink(buf, 0)
                fb, buf = blank()
                s._index(fb, h * 16, lock10)
                solid = ink(buf)
                fb, buf = blank()
                s._card(fb, h * 16, lock10, 0, az * 16)
                assert solid <= ink(buf)
                px = sun_px(s, h, az)
                if abs(d) >= 20:
                    seen += 1
                    assert px <= ink(buf) and not px & (halo | solid) and \
                        not grown(px) & solid, (h, az, d)
                else:
                    hidden += 1
                    fb, alone = blank()
                    s._card(fb, h * 16, lock10)
                    assert ink(buf) == ink(alone)       # the index in front, no remains of it
    assert seen and hidden


def test_sun_only_when_it_is_true(a, monkeypatch):
    s = scr(a)
    calls = []

    def position(utc, lat, lon):
        calls.append((utc, lat, lon))
        return pos
    monkeypatch.setattr(sun, "position", position)
    pos = (1800, 300)
    s._sun = (None, None)
    assert s._sun16() == 2880
    a.settings.set("tz", "kzn")
    s._sun16()
    assert calls[-1][1:] == a.place() and len(calls) == 2
    for pos in ((1800, 0), (1800, -50), None):
        s._sun = (None, None)
        assert s._sun16() is None
    pos = (3599, 10)
    s._sun = (None, None)
    assert s._sun16() == 5758
    a.compass.set_cal(None)
    assert s._sun16() is None
    a.compass.set_cal(CAL6)
    monkeypatch.setattr(a, "clock_known", lambda: False)
    assert s._sun16() is None


def test_sun_is_worked_out_once_a_minute(a, monkeypatch):
    calls = []
    monkeypatch.setattr(sun, "position", lambda *k: calls.append(k) or (1500, 200))
    a.settings.set("screen_s", 120)
    frames = a.hal.frames
    run(a, 60000)
    assert a.hal.frames - frames > 500 and 1 <= len(calls) <= 2


# --- interference ----------------------------------------------------------------------------
def feed(c, field, n):
    """n samples of a level field; the list of c.disturbed after each."""
    out = []
    for _ in range(n):
        c.feed(field, 0, 0, 0)
        out.append(c.disturbed)
    return out


def test_warning_comes_late_goes_later_and_never_flickers():
    c = S.Compass()
    c.set_cal(CAL6 + [6000])
    assert not any(feed(c, 6000, 50))
    on = feed(c, 9000, 40)
    assert S.ON_SAMPLES - 1 <= on.index(True) <= S.ON_SAMPLES + 5 and all(on[on.index(True):])
    assert all(feed(c, 6900, 200))                      # 15 %: between the limits, stays
    off = feed(c, 6000, 60)
    assert off.index(False) >= S.OFF_SAMPLES - 1 and not any(off[off.index(False):])
    assert not any(feed(c, 6900, 200))                  # ... and between them it does not come
    assert not any(feed(c, 9000, 6) + feed(c, 6000, 30))        # a knock is not a warning
    for _ in range(20):                                 # swinging around the limit: one change
        feed(c, 7100, 5)
        feed(c, 7400, 5)
    assert feed(c, 3000, 40)[-1]                        # a weaker field counts as well


def test_no_warning_without_calibration_or_with_an_old_one():
    for cal in (None, CAL6, CAL6 + [0]):
        c = S.Compass()
        c.set_cal(cal)
        assert not any(feed(c, 500, 50) + feed(c, 30000, 50))
        assert c.heading10 == 0
    c.set_cal([1, 2])
    assert c.cal is None


def test_warning_through_the_app(a):
    run(a, 500)
    calm = rest(a, a.mono())
    a.hal.mag.offset = (0, 0, -3000)                    # a magnet under the gadget
    run(a, 400)
    assert not a.compass.disturbed
    run(a, 1000)
    assert a.compass.disturbed
    now = rest(a, a.mono())
    rows = [y for y in range(64) if any(get_pixel(now, x, y) and not get_pixel(calm, x, y)
                                        for x in range(64, 120))]
    assert rows and min(rows) >= 54                     # only the bottom line of the panel
    a.hal.mag.offset = (0, 0, 0)
    run(a, 2500)
    assert rest(a, a.mono()) == calm


def test_a_flag_from_before_the_sleep_is_not_shown_after_it(a):
    a.hal.mag.offset = (0, 0, -3000)
    run(a, 1500)
    assert a.compass.disturbed
    a.compass.reset_motion()
    assert not a.compass.disturbed


# --- calibration -----------------------------------------------------------------------------
def calibrated(samples):
    c = S.Calibrator()
    for v in samples:
        c.feed(*v)
    return c


def test_error_matches_a_direct_computation():
    pts = turned(300, squash=(0.12, 0.03, 0), noise=150)
    c = calibrated(pts)
    r = c.result()
    radius = sum(c.spans()) // 6
    q = [sum(((v[i] - r[i]) * r[3 + i] / 1024) ** 2 for i in range(3)) for v in pts]
    want = 500 * math.sqrt(sum((x / radius ** 2 - 1) ** 2 for x in q) / len(q))
    assert abs(c.error() - want) <= 1.5
    assert abs(r[6] - math.sqrt(sum(q) / len(q))) <= 2


def test_field_is_stored_and_the_saved_calibration_stays_quiet():
    pts = turned(400)
    r = calibrated(pts).result()
    assert len(r) == 7 and abs(r[6] - 6600) < 50
    assert all(abs(r[i] - (500, -300, 200)[i]) < 20 for i in range(3))
    c = S.Compass()
    c.set_cal(r)
    for v in pts:
        c.feed(v[0], v[1], v[2], 0)
        assert not c.disturbed


def test_grades():
    assert calibrated(turned(400)).grade() == S.GOOD
    assert calibrated(turned(400, noise=60)).grade() == S.GOOD
    assert calibrated(turned(400, squash=(0.14, 0, 0))).grade() == S.FAIR
    assert calibrated(turned(400, top=0.5)).grade() == S.POOR      # one axis only half turned
    c = calibrated(turned(400, field=3100, off=(0, 0, 0)))         # weak field, still complete
    assert c.progress() == 100 and c.grade() == S.GOOD


def test_full_bars_alone_are_not_good():
    """At 0.55 G the bars are full after less than half of the sweep: the verdict must say so,
    and turning on must make it good."""
    c = calibrated([v for v in turned(600) if v[0] > -1500 and v[2] < 4000])
    assert c.progress() == 100 and c.grade() == S.POOR
    for v in turned(600):
        c.feed(*v)
    assert c.grade() == S.GOOD


def test_turning_by_hand_gets_better_loop_by_loop():
    """What a person does: turn it over and over while slowly turning around."""
    grades = []
    for loops in (3, 5, 8):
        pts = []
        for k in range(500):
            w, t = math.radians(k * 0.72 * loops), math.radians(k * 0.36)
            x, y, z = math.cos(w), math.sin(w) * math.cos(t), math.sin(w) * math.sin(t)
            pts.append((int(6600 * x) + 900, int(7100 * y) - 700, int(6200 * z)))
        grades.append(calibrated(pts).grade())
    assert grades == [S.POOR, S.FAIR, S.GOOD]


def test_resting_in_one_pose_does_not_count():
    c = calibrated(turned(400))
    e, n = c.error(), c.poses
    for _ in range(5000):
        c.feed(*c.last)
    assert (c.error(), c.poses) == (e, n)
    assert calibrated([(-4000,) * 3, (4000,) * 3] * 200).grade() == S.POOR      # only corners


def test_grade_has_hysteresis():
    c = calibrated(turned(400, squash=(0.14, 0, 0)))
    assert S.GOOD_ERR < c.error() <= S.GOOD_ERR + S.ERR_HYST
    assert c.grade() == S.FAIR and c.grade(S.GOOD) == S.GOOD


def test_calibration_screen_verdict_and_saving(a):
    a.open_calibration(a.mono())
    ov, now = a.overlay, a.mono()
    assert isinstance(ov, O.Calibrate)
    for v in turned(400, top=0.5):
        now += 40
        ov.feed(*v, now)
    assert ov.done_t0 is not None and ov.grade == S.POOR and ov.hints(now)[0] == "ok"
    first = ov.done_t0
    for v in turned(400):
        now += 40
        ov.feed(*v, now)
    assert ov.grade == S.GOOD and ov.done_t0 == first   # better without a second arrival
    ov.on_key(EV_PRESS, OK, now)
    assert len(a.settings.get("cal")) == 7 and a.compass.field == a.settings.get("cal")[6]
    a.settings.load()
    assert a.settings.get("cal")[6] == a.compass.field
