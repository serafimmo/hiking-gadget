"""Clock, stopwatch and timer motion, driven through the real main loop: animations end on
their resting frame (the same as with motion disabled), on time, with interval() back to the
idle value; keys during an animation act at once; mid-animation frames keep the grid rules
(gutter, rail, row 63) and the timer digits never move."""
import pytest

import render
from core import buttons as B
from core import timeutil
from png import get_pixel
from services import timer as tm
from ui import motion as M
from ui import theme as T
from ui.screens import stopwatch as SW
from ui.screens import timer as TM

RAIL_ROWS = set(range(2, 38)) | set(range(T.HINT_OK_Y, T.HINT_OK_Y + 7)) \
    | set(range(T.HINT_BACK_Y, T.HINT_BACK_Y + 7)) \
    | {T.HINT_OK_Y + T.HOLD_DY, T.HINT_BACK_Y + T.HOLD_DY}


def lit(buf, xs, ys):
    return [(x, y) for x in xs for y in ys if get_pixel(buf, x, y)]


def run(a, ms):
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


def until(a, cond, limit=400):
    """Step the loop until cond() holds (a key is handled on its event, not at press time)."""
    end = a.hal.t + limit
    while not cond():
        assert a.hal.t < end, "condition never met"
        a.step()


def capture(a, ms):
    frames = []
    orig = a.hal.show

    def show(buf):
        orig(buf)
        frames.append((a.mono(), bytes(buf)))
    a.hal.show = show
    run(a, ms)
    a.hal.show = orig
    return frames


def settle(a, idx, setup=None):
    now = a.mono()
    a.screens[a.idx].leave(now)
    a.idx = idx
    a.screens[idx].enter(now)
    if setup:
        setup(a, now)
    a.trans = None
    a.dots_until = 0
    a.redraw = True
    run(a, 300)


def at_rest(a):
    """The frame the app draws now equals the resting (motion disabled) frame."""
    now = a.mono()
    a.render(now)
    live = bytes(a.buf)
    render.resting_render(a, now)
    assert live == bytes(a.buf)


def check_grid(frames):
    for t, buf in frames:
        assert not lit(buf, (0, 120, 121), range(64)), t
        assert not lit(buf, range(128), (63,)), t
        assert not [p for p in lit(buf, range(T.RAIL, 128), range(64)) if p[1] not in RAIL_ROWS], t


def moving(frames, a_buf, b_buf):
    return [buf for _, buf in frames if buf not in (a_buf, b_buf)]


@pytest.fixture()
def app(tmp_path):
    return render.make_app(str(tmp_path))


# --- home --------------------------------------------------------------------------------------
def test_detail_push_and_back(app):
    a = app
    settle(a, 0)
    home = a.screens[0]
    main = bytes(a.buf)
    a.hal.press(B.OK)
    until(a, lambda: home.detail)
    t0 = home._push[0]
    assert home.interval(t0 + M.BASE - 1) == M.FRAME_MS
    frames = capture(a, M.BASE + 40)
    check_grid(frames)
    assert len(moving(frames, main, frames[-1][1])) >= 5
    assert home.interval(a.mono()) == 0               # redrawn only when its data changes
    at_rest(a)
    a.hal.press(B.BACK)                               # '*' brings the clock back
    until(a, lambda: not home.detail)
    frames = capture(a, M.BASE + 40)
    check_grid(frames)
    at_rest(a)


def test_second_press_retargets_from_where_the_push_is(app):
    a = app
    settle(a, 0)
    home = a.screens[0]
    now = a.mono()
    assert home.on_key(B.EV_PRESS, B.OK, now)
    mid = now + M.BASE // 3
    p = home._page(mid)
    assert 0 < p < 1000
    assert home.on_key(B.EV_PRESS, B.BACK, mid) and not home.detail
    assert home._page(mid) == p                       # no jump: it turns back from here
    assert home._page(mid + M.BASE) == 0


def wall_at(h, m, s, ms=0):
    return (timeutil.days_from_civil(2026, 12, 7) * 86400 + (h - 3) * 3600 + m * 60 + s) * 1000 + ms


def test_minute_rolls_only_the_changed_digits(tmp_path):
    a = render.make_app(str(tmp_path), wall=wall_at(14, 27, 59, 300))
    settle(a, 0)
    before = bytes(a.buf)
    frames = capture(a, 1200)
    check_grid(frames)
    after = frames[-1][1]
    mid = moving(frames, before, after)
    assert len(mid) >= 4
    for buf in mid:                                   # "14:" stays put, the date and climate too
        assert lit(buf, range(0, 54), range(64)) == lit(after, range(0, 54), range(64))
    assert a.screens[0].interval(a.mono()) == 60000 - a.hal.wall_ms() % 60000 + 3
    at_rest(a)


def test_roll_only_on_a_watched_tick(app):
    a = app
    settle(a, 0)
    home = a.screens[0]
    fb = a._fb_new
    now = a.mono()
    for hm, dt, rolls in ((None, 0, False),
                          ((14, 30), 200, False),     # clock corrected by a few minutes
                          ((14, 31), 60000, False),   # next minute, but the screen was off
                          ((14, 32), 1000, True)):    # the minute ticks over on screen
        if hm:
            a.hal.set_wall_ms(wall_at(hm[0], hm[1], 0, 100))
        now += dt
        home.draw(fb, now)
        assert (home._roll is not None) == rolls, hm


# --- stopwatch -----------------------------------------------------------------------------------
def test_lap_shifts_the_rows_under_a_fixed_rule(app):
    a = app
    settle(a, 1, render.stopwatch_running)
    sw = a.sw
    a.hal.press(B.BACK)
    until(a, lambda: sw.laps == 4)                    # acts on the release: a hold lists the laps
    scr = a.screens[1]
    assert scr._shift is not None and scr.interval(scr._shift + M.FAST - 1) == M.FRAME_MS
    rule = [(x, SW.SEP_Y) for x in range(T.LEFT, 119, 2)]
    frames = capture(a, M.FAST + 30)
    check_grid(frames)
    for _, buf in frames:
        assert lit(buf, range(T.LEFT, 119), (SW.SEP_Y,)) == rule
        assert not lit(buf, range(0, 120), range(SW.SEP_Y - 5, SW.SEP_Y))   # clipped at the rule
    assert scr.interval(a.mono()) == 47
    at_rest(a)


def test_first_lap_then_reset(app):
    a = app

    def running(a, now):
        a.sw.reset()
        a.sw.running = True
        a.sw.t0 = now - 65230
    settle(a, 1, running)
    sw = a.sw
    a.hal.press(B.BACK)
    until(a, lambda: sw.laps == 1)
    frames = capture(a, M.BASE + 30)
    check_grid(frames)
    at_rest(a)
    a.hal.press(B.OK)
    until(a, lambda: not sw.running)
    run(a, 200)
    shown = bytes(a.buf)
    a.hal.press(B.BACK)
    until(a, lambda: sw.idle())                       # reset acts at once
    scr = a.screens[1]
    assert sw.laps == 0 and scr.interval(a.mono()) == M.FRAME_MS
    frames = capture(a, M.BASE + 30)
    check_grid(frames)
    assert len(moving(frames, shown, frames[-1][1])) >= 4
    assert scr.interval(a.mono()) == 0
    at_rest(a)


def test_reset_from_over_an_hour_rolls_the_whole_line(app):
    a = app
    settle(a, 1, render.stopwatch_hour)
    a.hal.press(B.BACK)
    until(a, lambda: a.sw.idle())
    frames = capture(a, M.BASE + 30)
    check_grid(frames)
    at_rest(a)


def test_start_during_reset_counts_from_zero(app):
    a = app
    settle(a, 1, render.stopwatch_paused)
    scr = a.screens[1]
    now = a.mono()
    scr.on_key(B.EV_DOWN, B.BACK, now)
    scr.on_key(B.EV_PRESS, B.BACK, now)               # there are laps: acts on the release
    scr.on_key(B.EV_DOWN, B.OK, now + 50)             # start again mid-animation
    assert a.sw.running and a.sw.elapsed(now + 50) == 0
    scr.on_key(B.EV_DOWN, B.BACK, now + 60)           # and lap: the block rises from where it is
    assert a.sw.laps == 1 and scr._layout(now + 60) < 1000


# --- timer ---------------------------------------------------------------------------------------
DIGITS = range(8, TM.SLOT_TOP)                        # header gap + the 24 digit rows


def tsetup(idx, run_ms=None, pause=False):
    def f(a, now):
        a.timer.reset()
        a.timer.idx = idx
        if run_ms is not None:
            a.timer.start(now - run_ms)
            if pause:
                a.timer.pause(now)
    return f


def test_pill_glides_digits_stay(app):
    a = app
    settle(a, 2, tsetup(1))
    t = a.timer
    a.hal.press(B.BACK)
    until(a, lambda: t.idx == 2)
    assert a.settings.get("timer_i") == 2
    scr = a.screens[2]
    g = scr._glide
    assert g[2] == M.FAST and scr.interval(g[0] + M.FAST - 1) == M.FRAME_MS
    frames = capture(a, M.FAST + 30)
    check_grid(frames)
    rest = frames[-1][1]
    xs = []
    for _, buf in frames:
        assert lit(buf, range(120), DIGITS) == lit(rest, range(120), DIGITS)
        xs.append(min(x for x, y in lit(buf, range(120), (TM.PILL_Y,))))   # pill top edge
    assert xs == sorted(xs) and xs[0] < xs[-1]
    assert scr.interval(a.mono()) == 0
    at_rest(a)


def test_wrap_glides_back_over_the_row(app):
    a = app
    settle(a, 2, tsetup(tm.OWN))
    a.hal.press(B.BACK)
    until(a, lambda: a.timer.idx == 0)
    assert a.screens[2]._glide[2] == M.BASE
    check_grid(capture(a, M.BASE + 30))
    at_rest(a)


def test_keys_during_the_glide_act_at_once(app):
    a = app
    settle(a, 2, tsetup(0))
    scr = a.screens[2]
    now = a.mono()
    scr.on_key(B.EV_PRESS, B.BACK, now)
    x = scr._pill(now + 40)
    scr.on_key(B.EV_PRESS, B.BACK, now + 40)
    assert a.timer.idx == 2 and scr._pill(now + 40) == x      # retargets from where it is
    scr.on_key(B.EV_PRESS, B.OK, now + 60)
    assert a.timer.state == tm.RUN and a.timer.end == now + 60 + 5 * 60000


@pytest.mark.parametrize("flow", ["start", "reset"])
def test_slot_roll_keeps_digits_and_clips(app, flow):
    a = app
    settle(a, 2, tsetup(2) if flow == "start" else tsetup(2, 47900, True))
    t = a.timer
    scr = a.screens[2]
    if flow == "reset":                               # wait for the digits' visible phase
        until(a, lambda: a.blink(a.mono()), 1200)
    a.hal.press(B.OK if flow == "start" else B.BACK)
    until(a, lambda: t.state == (tm.RUN if flow == "start" else tm.IDLE))
    assert scr.interval(scr._roll[0] + M.BASE - 1) == M.FRAME_MS
    frames = capture(a, M.BASE + 30)
    check_grid(frames)
    rest = frames[-1][1]
    for _, buf in frames:
        assert lit(buf, range(120), DIGITS) == lit(rest, range(120), DIGITS)
        assert not lit(buf, range(120), range(TM.SLOT_TOP, TM.PILL_Y))
    now = a.mono()
    idle = (t.end - now) % 1000 + 1 if flow == "start" else 0
    assert scr.interval(now) == idle
    at_rest(a)


def test_disabled_motion_lands_at_once(app, monkeypatch):
    a = app
    settle(a, 2, tsetup(2))
    monkeypatch.setattr(M, "ENABLED", False)
    scr = a.screens[2]
    now = a.mono()
    scr.on_key(B.EV_PRESS, B.BACK, now)
    scr.on_key(B.EV_PRESS, B.OK, now)
    assert scr.interval(now) == (a.timer.end - now) % 1000 + 1
    home = a.screens[0]
    home.on_key(B.EV_PRESS, B.OK, now)
    assert home.interval(now) == 0 and home._page(now) == 1000
