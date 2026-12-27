"""The views of the clock page, its redraw economy, and the torch, through the real main loop."""
import pytest

import app as appmod
import render
import states_climate as S
from core import buttons as B
from core import power as P
from png import get_pixel
from services.history import HUM, SLOT_MS, TEMP
from ui import motion as M
from ui.screens import graph as G
from ui.screens import home as H
from ui.screens import overlays as O
from ui.screens import torch as L


def run(a, ms):
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


@pytest.fixture()
def app(tmp_path):
    a = S.climate_app(str(tmp_path), "a")
    S.fill(a, lambda ago: S.weather(ago, 14.45))
    a.hal.climate.t_mc, a.hal.climate.rh_m = a.climate.raw10 * 100, a.climate.rh10 * 100
    a.power.activity(a.mono())
    run(a, 400)
    return a


def press(a, key, hold=80, wait=400):
    a.hal.press(key, hold=hold)
    run(a, wait)


# --- views -------------------------------------------------------------------------------------
def test_ok_goes_round_and_back_returns_to_the_clock(app):
    a, home = app, app.screens[0]
    clock = bytes(a.buf)
    for view in (H.DETAIL, H.TEMP_DAY, H.HUM_DAY, H.CLOCK):
        press(a, B.OK)
        assert home.view == view
        assert home.hints(a.mono()) == ((None, None) if view == H.CLOCK else ("next", "back"))
    assert bytes(a.buf) == clock
    for n in (1, 2, 3):
        for _ in range(n):
            press(a, B.OK)
        press(a, B.BACK)
        assert home.view == H.CLOCK and a.power.state == P.ON and bytes(a.buf) == clock
    press(a, B.BACK, wait=100)
    assert a.power.state == P.OFF


@pytest.mark.parametrize("n", (0, 1, 2, 3))
def test_next_view_comes_from_the_right_and_the_clock_from_the_left(app, n):
    a, home = app, app.screens[0]
    home.show(n)
    t = a.mono()
    home.on_key(B.EV_PRESS, B.OK, t)
    pos = [home._page(t + d) for d in range(0, M.BASE, 10)]
    assert pos == sorted(pos) and pos[0] == n * 1000 and pos[-1] > pos[0]
    assert home._view_at(n) == n and home._view_at(n + 1) == (n + 1) % 4
    home._page(t + M.BASE)
    if home.view != H.CLOCK:
        home.on_key(B.EV_PRESS, B.BACK, t + 500)
        pos = [home._page(t + 500 + d) for d in range(0, M.BASE, 10)]
        assert pos == sorted(pos, reverse=True)
        assert home._view_at(pos[-1] // 1000) == H.CLOCK        # no other page passes by
        assert home._page(t + 500 + M.BASE) == 0


def test_keys_during_a_push(app):
    home, t = app.screens[0], app.mono()
    home.on_key(B.EV_PRESS, B.OK, t)
    p = home._page(t + 60)
    home.on_key(B.EV_PRESS, B.OK, t + 60)
    assert home.view == H.TEMP_DAY and home._page(t + 60) == p
    home.on_key(B.EV_PRESS, B.BACK, t + 120)
    home.on_key(B.EV_PRESS, B.OK, t + 150)              # while the clock slides back
    assert home.view == H.DETAIL and home._page(t + 150 + M.BASE) == 1000


@pytest.mark.parametrize("view", (H.DETAIL, H.TEMP_DAY, H.HUM_DAY))
def test_wakes_on_the_clock(app, view):
    a = app
    a.screens[0].show(view)
    run(a, 30000)
    assert a.power.state == P.OFF
    press(a, B.DOWN)
    assert a.power.state == P.ON and a.screens[0].view == H.CLOCK and a.idx == 0
    live = bytes(a.buf)
    assert a.screens[0].hints(a.mono()) == (None, None)
    render.resting_render(a, a.mono())
    assert bytes(a.buf) == live


# --- graph ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("lo,hi", [(l, l + d) for l in range(-215, 230, 7) for d in (0, 3, 20, 39, 41, 250)])
def test_scale_covers_the_data_and_keeps_a_minimum(lo, hi):
    a, b = G.scale(lo, hi, 10)
    assert a <= lo and hi <= b and b - a >= 40 and a % 10 == b % 10 == 0
    assert b - a <= max(40, hi - lo + 20)


def test_a_flat_day_is_a_flat_line_without_marks(tmp_path):
    a = S.climate_app(str(tmp_path), "f")
    S.fill(a, lambda ago: (213 + int(ago * 6 + .5) * 7 % 5 % 3, 480))        # sensor noise
    a.screens[0].show(H.TEMP_DAY)
    a.render(a.mono())
    cols = [[y for y in range(9, 53) if get_pixel(a.buf, x, y)] for x in range(47, 115)]
    line = [c for c in cols if len(c) < 5]              # the others are the dotted hours
    assert len(line) == 64 and line == [line[0]] * 64 and len(line[0]) == 1


def test_scale_only_widens_while_watched(app):
    a = app
    g = a.screens[0].graphs[H.TEMP_DAY]
    a.screens[0].show(H.TEMP_DAY)
    a.render(a.mono())
    r0 = g._range
    a.history.add(a.mono(), 300, 500)
    a.render(a.mono())
    r1 = g._range
    assert r1[1] == 300 and r1[0] == r0[0]
    a.history.add(a.mono(), 150, 500)
    a.render(a.mono())
    assert g._range == r1
    a.screens[0].show(H.TEMP_DAY)
    a.render(a.mono())
    assert g._range == r0


def test_extremes_and_offset(app, monkeypatch):
    from ui import font
    seen = []
    orig = font.Font.draw
    monkeypatch.setattr(font.Font, "draw", lambda s, fb, t, *k: (seen.append(t), orig(s, fb, t, *k))[1])
    a = app
    lo, _, hi, _, n = a.history.span(TEMP, a.mono())
    assert n == 144
    a.settings.set("t_off", -30)
    a.screens[0].show(H.TEMP_DAY)
    a.render(a.mono())
    assert "%.1f\u00b0" % ((lo - 30) / 10) in seen and "%.1f\u00b0" % ((hi - 30) / 10) in seen


def test_grid_stands_on_the_clock_hours(app):
    a = app                                             # 14:27, columns of 20 minutes
    back, hour = a.screens[0].graphs[H.TEMP_DAY]._grid(a.mono())
    assert hour == 12 and back in (7, 8)


# --- redraw economy ------------------------------------------------------------------------------
def awake(a, ms):
    """Frames drawn in ms while somebody keeps the display on without touching this page."""
    a.power.update = lambda *k, **kw: P.ON
    n = a.hal.frames
    run(a, ms)
    return a.hal.frames - n


def test_idle_clock_draws_once_a_minute(app, monkeypatch):
    monkeypatch.setattr(M, "ENABLED", False)            # the digit roll is a burst of its own
    assert 10 <= awake(app, 600000) <= 11


def test_the_digit_roll_is_the_only_other_cost(app):
    assert 10 <= awake(app, 600000) <= 10 * (M.BASE // M.FRAME_MS + 3)


def test_only_changed_values_cause_frames(app, monkeypatch):
    monkeypatch.setattr(M, "ENABLED", False)
    a = app
    awake(a, 60000 - a.hal.wall_ms() % 60000 + 500)       # just after a minute change
    c = a.hal.climate
    reads = c.reads
    assert awake(a, 20000) == 0 and c.reads - reads == 4
    c.t_mc += 20                                        # below the shown tenth
    c.rh_m += 100
    assert awake(a, 6000) == 0
    c.t_mc += 100
    assert awake(a, 6000) == 1
    a.sw.toggle(a.mono())                               # its mark appears in the header
    assert awake(a, 2000) == 1
    a.hal.mv = 3300 + 400
    a._bat_next = 0
    a.battery.mv = 3700
    assert awake(a, 1500) == 1


def test_dead_sensor_turns_into_dashes(app, monkeypatch):
    monkeypatch.setattr(M, "ENABLED", False)
    a = app
    a.hal.climate.fail = True
    assert awake(a, 70000) in (2, 3) and a.screens[0]._shown[0] is None


def test_clock_correction_shows_at_once(app):
    a = app
    run(a, 1000)
    a.hal.set_wall_ms(a.hal.wall_ms() + 3 * 3600000)
    assert awake(a, 1100) == 1


@pytest.mark.parametrize("mv,moves", ((3500, True), (5000, False)))
def test_battery_icon_still_animates(app, mv, moves):
    a = app
    a.hal.mv = a.battery.mv = mv
    run(a, 1100)
    n = awake(a, 5000)
    assert (4 <= n <= 6) if moves else n <= 1           # full: nothing left to pour


def test_charging_pours(app, monkeypatch):
    a = app
    monkeypatch.setattr(a.battery, "pct", lambda: 40)
    a.hal.mv = a.battery.mv = 5000
    run(a, 1100)
    assert 4 <= awake(a, 5000) <= 6


@pytest.mark.parametrize("view", (H.DETAIL, H.TEMP_DAY, H.HUM_DAY))
def test_other_views_wait_for_data_too(app, view):
    a = app
    a.screens[0].show(view)
    run(a, 100)
    assert awake(a, SLOT_MS) <= 4


# --- torch ------------------------------------------------------------------------------------------
WHITE, BLACK = b"\xff" * 1024, bytes(1024)


def torch(a):
    a.settings.set("bright", 1)
    press(a, B.OK, hold=900, wait=1000)
    assert isinstance(a.overlay, L.Torch)
    return a.overlay


def test_hold_opens_the_torch_and_the_release_does_nothing(app):
    a = app
    t = torch(a)
    assert a.hal.last == WHITE and a.hal.contrast_v == 255
    assert t.sos is None and a.screens[0].view == H.CLOCK
    n = a.hal.frames
    run(a, 60000)
    assert a.hal.frames == n and a.power.state == P.ON and a.hal.contrast_v == 255


@pytest.mark.parametrize("key", (B.UP, B.DOWN, B.BACK))
def test_any_other_key_closes_it_and_does_nothing_else(app, key):
    a = app
    torch(a)
    press(a, key)
    assert a.overlay is None and a.idx == 0 and a.power.state == P.ON
    assert a.hal.contrast_v == appmod.CONTRAST[1] and a.hal.last != WHITE


def test_long_press_on_other_views_is_nothing(app):
    a = app
    press(a, B.OK)
    press(a, B.OK, hold=900, wait=1000)
    assert a.overlay is None and a.screens[0].view == H.DETAIL


def test_sos_is_morse(app):
    a = app
    torch(a)
    edges = []

    def show(buf):
        assert buf in (WHITE, BLACK)
        if not edges or edges[-1][1] != (buf == WHITE):
            edges.append((a.hal.t, buf == WHITE))
    real, a.hal.show = a.hal.show, show
    press(a, B.OK, wait=2 * L.SOS_MS + 1500)
    a.hal.show = real
    first = [e[1] for e in edges].index(True)
    units = []
    for (t0, on), (t1, _) in zip(edges[first:], edges[first + 1:]):
        units.append(("" if on else "-") + str(int((t1 - t0) / L.UNIT_MS + .5)))
    s, o = ["1", "-1", "1", "-1", "1"], ["3", "-1", "3", "-1", "3"]
    word = s + ["-3"] + o + ["-3"] + s + ["-7"]
    assert (word * 3)[:len(units)] == units and len(units) >= len(word) + 5
    press(a, B.OK)
    assert a.overlay.sos is None and a.hal.last == WHITE


def test_it_goes_out_after_five_minutes(app):
    a = app
    torch(a)
    run(a, L.OFF_MS - 3000)
    assert isinstance(a.overlay, L.Torch)
    run(a, 3500)
    assert a.overlay is None and a.hal.contrast_v == appmod.CONTRAST[1] and a.hal.last != WHITE
    run(a, 30000)
    assert a.power.state == P.OFF


def test_the_alarm_wins_and_the_brightness_comes_back(app):
    a = app
    a.timer.idx = 0
    a.timer.start(a.mono())
    torch(a)
    run(a, 60000)
    assert isinstance(a.overlay, O.Alarm)
    press(a, B.BACK)
    assert a.overlay is None and a.hal.contrast_v == appmod.CONTRAST[1]
