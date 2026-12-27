"""Home, timer and stopwatch: climate row spacing, placeholders, texts and the timer/stopwatch
compositions (digits never move, fixed progress bar, live-lap marker only while running)."""
import pytest

import render
from png import get_pixel
from services import timer as tm
from ui import font as fontmod
from ui import icons
from ui import theme as T
from ui.screens import home as H
from ui.screens import timer as TM


@pytest.fixture()
def app(tmp_path):
    return render.make_app(str(tmp_path))


def ink(buf, xs, ys):
    return [(x, y) for y in ys for x in xs if get_pixel(buf, x, y)]


@pytest.fixture()
def drawn(monkeypatch):
    """Every string passed to Font.draw during a render."""
    seen = []
    orig = fontmod.Font.draw

    def spy(self, fb, s, *a, **k):
        seen.append(s)
        return orig(self, fb, s, *a, **k)

    monkeypatch.setattr(fontmod.Font, "draw", spy)
    return seen


# --- home ------------------------------------------------------------------------------------
def _widths(t10, rh10, dew10):
    vals = (T.fixed1(t10) + "°", "%d%%" % ((rh10 + 5) // 10), T.fixed1(dew10) + "°")
    return [icons.size(n)[0] + H.ICON_GAP + T.M.width(v)
            for n, v in zip(("thermo", "drop", "dew"), vals)]


@pytest.mark.parametrize("t10", (-400, -123, -1, 0, 5, 234, 600))
@pytest.mark.parametrize("rh10", (0, 5, 481, 1000))
@pytest.mark.parametrize("dew10", (-500, -123, 0, 118, 300))
def test_climate_groups_keep_spacing(t10, rh10, dew10):
    w = _widths(t10, rh10, dew10)
    x0, x1, x2 = H.group_xs(w)
    assert x0 == T.LEFT
    assert x2 + w[2] == T.RIGHT                   # ink of the last group ends at x 118
    assert x1 - (x0 + w[0]) >= 6
    assert x2 - (x1 + w[1]) >= 6


def test_climate_row_stays_in_content_area(app):
    for t10, rh, dew in ((-400, 1000, -500), (600, 1000, 300), (-123, 1000, -125), (234, 481, 118)):
        def setup(a, n, v=(t10, rh, dew)):
            a.climate.t10, a.climate.rh10, a.climate.dew10 = v
        buf = render.frame(app, 0, setup=setup)
        assert ink(buf, range(0, 1), range(48, 62)) == []
        assert ink(buf, range(119, 122), range(48, 62)) == []
        assert ink(buf, range(1, 119), range(53, 62))


def test_home_placeholders(app, drawn):
    def setup(a, n):
        a.climate.t_read = None
    render.frame(app, 0, setup=setup)
    assert "--°" in drawn and "--%" in drawn
    assert "--.-°" not in drawn
    assert drawn.count("--°") == 2


def test_detail_values(app, drawn):
    def setup(a, n):
        a.climate.t10, a.climate.rh10, a.climate.dew10 = 234, 481, 118
        a.battery.mv = 3920
        a.screens[0].detail = True
    render.frame(app, 0, setup=setup)
    assert "23,4°" in drawn and "48%" in drawn and "11,8°" in drawn and "3,92 В" in drawn
    assert "48,1%" not in drawn


def test_detail_placeholders(app, drawn):
    def setup(a, n):
        a.climate.t_read = None
        a.screens[0].detail = True
    render.frame(app, 0, setup=setup)
    assert drawn.count("--°") == 2 and "--%" in drawn
    app.screens[0].detail = False


# --- timer -----------------------------------------------------------------------------------
def _timer_idle(idx):
    def f(a, n):
        a.timer.reset()
        a.timer.idx = idx
    return f


def _timer_run(idx, elapsed=0):
    def f(a, n):
        a.timer.reset()
        a.timer.idx = idx
        a.timer.start(n - elapsed)
    return f


def test_timer_label_lowercase(app, drawn):
    render.frame(app, 2, setup=_timer_run(2))
    assert "5 мин" in drawn and "5 МИН" not in drawn


def test_timer_digits_do_not_jump(app):
    for idx in range(5):                    # idx 5 is 1:00:00 idle, wider than a running time
        idle = render.frame(app, 2, setup=_timer_idle(idx))
        run = render.frame(app, 2, setup=_timer_run(idx))
        assert ink(idle, range(0, 120), range(8, 50)) == ink(run, range(0, 120), range(8, 50)), idx


def test_timer_bar_fixed_and_centred_on_label(app):
    left = {}
    for idx in (0, 5):
        buf = render.frame(app, 2, setup=_timer_run(idx, tm.PRESETS_MIN[idx] * 12000))
        rows = [y for y in range(50, 64) if ink(buf, range(TM.BAR_X, 119), (y,))]
        assert rows == [58, 59]
        bar = ink(buf, range(0, 120), (58, 59))
        # nothing of the label reaches rows 58..59 right of its own width
        assert min(x for x, _ in ink(buf, range(TM.BAR_X - 1, 120), (58, 59))) >= TM.BAR_X
        assert max(x for x, _ in bar) == 118
        left[idx] = TM.BAR_X
        assert ink(buf, range(0, 120), range(56, 62))[0][0] <= T.LEFT + 1
    assert left[0] == left[5] == T.LEFT + T.S.width("60 мин") + 7


def test_timer_label_clears_bar(app):
    buf = render.frame(app, 2, setup=_timer_run(5, 1000))
    label_right = max(x for x, _ in ink(buf, range(0, TM.BAR_X), range(56, 62)))
    assert label_right < TM.BAR_X - 4


# --- stopwatch -------------------------------------------------------------------------------
def test_stopwatch_lap_labels(app, drawn):
    render.frame(app, 1, setup=render.stopwatch_running)
    assert "Круг 4" in drawn and "Круг 3" in drawn
    assert not [s for s in drawn if s.startswith("КРУГ")]


def test_stopwatch_marker_only_while_running(app):
    run = render.frame(app, 1, setup=render.stopwatch_running)
    pause = render.frame(app, 1, setup=render.stopwatch_paused)
    # live row caps 48..53: marker in x 1..4 only while running, text identical either way
    assert ink(run, range(0, 5), range(48, 56))
    assert ink(pause, range(0, 6), range(46, 56)) == []
    assert ink(run, range(6, 120), range(46, 62)) == ink(pause, range(6, 120), range(46, 62))


def test_paused_timer_blinks_from_any_phase(app):
    """Redraws land just after each blink edge, so the paused digits alternate on / off
    whatever the phase of the first redraw (a fixed 500 ms period could stick on one side)."""
    a = app
    a.timer.start(a.mono())
    a.timer.pause(a.mono() + 5000)
    s = TM.TimerScreen(a)
    for start in range(0, 1000, 7):
        now, seen = start, []
        for _ in range(6):
            seen.append(a.blink(now))
            now += s.interval(now)
        assert seen == [seen[0], not seen[0]] * 3, (start, seen)
