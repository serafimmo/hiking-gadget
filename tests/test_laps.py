"""Lap list: what the service knows, short and long '*' on the stopwatch, scrolling, and the
size of the saved state."""
import json

import pytest

import app as appmod
import render
from core import buttons as B
from core import rtcstate
from png import get_pixel
from services.stopwatch import MAX_SPLITS, Stopwatch
from test_motion_screens import at_rest, capture, check_grid, run, settle
from ui import motion as M
from ui.screens import laps as L

HOLD = B.LONG_MS + 200


@pytest.fixture()
def app(tmp_path):
    return render.make_app(str(tmp_path))


def with_laps(n, lap=60000):
    def setup(a, now):
        a.sw.reset()
        a.sw.toggle(now - n * lap - 5000)
        for i in range(n):
            a.sw.lap(a.sw.t0 + (i + 1) * lap + (i * 37 % 11) * 100)
    return setup


# --- service -----------------------------------------------------------------------------------
def test_rows_cover_everything_when_nothing_was_dropped():
    sw = Stopwatch()
    sw.toggle(0)
    for t in (1000, 3000, 3500):
        sw.lap(t)
    assert sw.lap_rows() == [(3, 3, 500), (2, 2, 2000), (1, 1, 1000)]


@pytest.mark.parametrize("n", (29, 30, 31, 41))
def test_dropped_laps_are_summed_in_one_row(n):
    sw = Stopwatch()
    sw.toggle(0)
    for i in range(1, n + 1):
        sw.lap(i * 1000)
    rows = sw.lap_rows()
    assert len(sw.splits) == min(n, MAX_SPLITS) and rows[0] == (n, n, 1000)
    assert sum(r[2] for r in rows) == n * 1000                  # adds up to the last split
    assert [r[1] for r in rows[1:]] == [r[0] - 1 for r in rows[:-1]] and rows[-1][0] == 1
    assert (rows[-1][1] > 1) == (n > MAX_SPLITS)


def test_extremes_ignore_the_summed_row_and_need_a_contest():
    rows = [(5, 5, 700), (4, 4, 500), (3, 3, 900), (1, 2, 100)]
    assert L.extremes(rows) == (rows[1], rows[2])
    assert L.extremes(rows[:1]) == (None, None) == L.extremes([(2, 2, 5), (1, 1, 5)])


def test_saved_state_with_30_long_splits_fits(app):
    """RTC memory is 2 KB for everything; laps and timer may take only a part of it."""
    a = app
    day = 86400000
    a.sw.toggle(a.mono())
    a.sw.t0 -= 100 * day
    for i in range(MAX_SPLITS + 60):
        a.sw.lap(a.sw.t0 + 99 * day + i * 7654321)
    a.timer.set_own(599)
    a.timer.start(a.mono())
    a._mbase += 1000 * day
    assert len(json.dumps([a.sw.dump(), a.timer.dump()])) < 600
    rtcstate.save(a)
    assert len(a.hal.rtc) < 2048
    b = appmod.App(a.hal, a.settings.path[:-len("settings.json")])
    assert b.sw.splits == a.sw.splits and b.sw.laps == a.sw.laps and b.sw.lap_rows() == a.sw.lap_rows()


# --- short and long '*' ------------------------------------------------------------------------
@pytest.mark.parametrize("running", (True, False))
def test_hold_opens_the_list_and_takes_no_lap_or_reset(app, running):
    a = app
    settle(a, 1, with_laps(3))
    if not running:
        a.sw.toggle(a.mono())
    assert a.screens[1].holds(a.mono()) == (False, True)
    before = a.sw.elapsed(a.mono())
    a.hal.press(B.BACK, hold=HOLD)
    run(a, HOLD + 400)                          # the release is over too
    assert isinstance(a.overlay, L.LapList)
    assert a.sw.laps == 3 and a.sw.running == running and a.sw.elapsed(a.mono()) >= before > 0
    a.hal.press(B.BACK)
    run(a, 500)
    assert a.overlay is None and a.sw.laps == 3 and a.idx == 1


def test_short_press_takes_the_lap_at_the_press_not_the_release(app):
    a = app
    settle(a, 1, with_laps(2))
    scr, now = a.screens[1], a.mono()
    scr.on_key(B.EV_DOWN, B.BACK, now)
    assert a.sw.laps == 2
    scr.on_key(B.EV_PRESS, B.BACK, now + 400)
    assert a.sw.laps == 3 and a.sw.splits[-1] == a.sw.elapsed(now)


def test_without_laps_star_acts_at_once_and_a_hold_opens_nothing(app):
    a = app
    settle(a, 1, with_laps(0))
    assert a.screens[1].holds(a.mono()) == (False, False)
    a.hal.press(B.BACK, hold=HOLD)
    run(a, 60)
    assert a.sw.laps == 1
    run(a, HOLD + 200)
    assert a.sw.laps == 1 and a.overlay is None


def test_stop_while_star_is_down_keeps_the_lap(app):
    a = app
    settle(a, 1, with_laps(2))
    a.hal.press(B.BACK, hold=100)
    run(a, 50)
    a.hal.script = [(a.hal.t, B.BACK | B.OK), (a.hal.t + 60, 0)]
    run(a, 300)
    assert a.sw.laps == 3 and not a.sw.running


# --- the list ----------------------------------------------------------------------------------
def open_list(a, n):
    settle(a, 1, with_laps(n))
    a.hal.press(B.BACK, hold=HOLD)
    run(a, HOLD + 400)
    return a.overlay


def test_scrolls_with_repeat_and_stops_at_both_ends(app):
    a = app
    ov = open_list(a, 40)
    last = len(ov.rows) + 1 - L.ROWS
    a.hal.press(B.DOWN)
    frames = capture(a, M.FAST + 60)
    check_grid(frames)
    assert ov.first == 1
    for _, buf in frames:                       # the gap under the header stays clean mid-scroll
        assert not [1 for x in range(120) for y in range(8, L.TOP) if get_pixel(buf, x, y)]
    at_rest(a)
    a.hal.press(B.DOWN, hold=6000)
    run(a, 6200)
    assert ov.first == last and a.idx == 1
    at_rest(a)
    a.hal.press(B.UP, hold=6000)
    run(a, 6200)
    assert ov.first == 0


def test_hash_starts_and_stops_underneath(app):
    a = app
    ov = open_list(a, 3)
    assert ov.hints(a.mono()) == ("pause", "back") and ov.interval(a.mono()) == 47
    a.hal.press(B.OK)
    run(a, 200)
    assert not a.sw.running and a.overlay is ov and ov.interval(a.mono()) == 0
    assert ov.hints(a.mono()) == ("play", "back")
    at_rest(a)
