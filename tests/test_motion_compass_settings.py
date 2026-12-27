"""Motion on the compass and settings screens: every animation lands exactly on the designed
resting frame, frames run only while something moves, keys (and autorepeat) act at once,
mid-animation frames keep the grid, and the on-course acknowledgement fires once per arrival."""
import framebuf
import pytest

import app as appmod
import render
from core import buttons as B
from core.buttons import BACK, DOWN, EV_DOWN, EV_PRESS, EV_REPEAT, OK, UP
from png import get_pixel
from ui import motion as M
from ui import theme as T
from ui.screens import compass as C
from ui.screens import settings as S

HINT_ROWS = set(range(T.HINT_OK_Y, T.HINT_OK_Y + 7)) | set(range(T.HINT_BACK_Y, T.HINT_BACK_Y + 7))
RAIL_ROWS = set(range(2, 38)) | HINT_ROWS | {T.HINT_OK_Y + T.HOLD_DY, T.HINT_BACK_Y + T.HOLD_DY}


# --- helpers ---------------------------------------------------------------------------------
def shot(a, now):
    a.trans = None
    a.dots_until = 0
    a.render(now)
    return bytes(a.buf)


def resting(a, now):
    a.trans = None
    a.dots_until = 0
    render.resting_render(a, now)
    return bytes(a.buf)


def grid_problems(buf):
    bad = [(x, y) for x in (120, 121) for y in range(64) if get_pixel(buf, x, y)
           and not (x == 121 and y in HINT_ROWS)]          # the 7 px calibration hint
    bad += [(x, 63) for x in range(128) if get_pixel(buf, x, 63)]
    bad += [(x, y) for x in range(T.RAIL, 128) for y in range(64)
            if get_pixel(buf, x, y) and y not in RAIL_ROWS]
    return bad


def film(a, t0, dur, step=8):
    """Frames from t0 to just past the end of an animation, every `step` ms."""
    return [(t, shot(a, t)) for t in range(t0, t0 + dur + 2 * step, step)]


def run(a, ms):
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


@pytest.fixture()
def sa(tmp_path):
    """Settings page on the cover."""
    a = render.make_app(str(tmp_path))
    render.with_cal(a, a.mono())
    render.frame(a, appmod.SETTINGS)
    return a


@pytest.fixture()
def ca(tmp_path):
    """Compass page, the fake magnetometer settled at 273 degrees."""
    a = render.make_app(str(tmp_path))
    render.with_cal(a, a.mono())
    render.frame(a, 3)
    a.settings.set("cal", [0, 0, 0, 1024, 1024, 1024])
    render.with_cal(a, a.mono())
    return a


def scr(a):
    return a.screens[a.idx]


def key(a, kind, k, now):
    assert scr(a).on_key(kind, k, now)


# --- settings ------------------------------------------------------------------------------
SETTINGS_FLOWS = (
    ("open", [(EV_PRESS, OK)], M.BASE),
    ("move", [(EV_PRESS, OK), (EV_DOWN, DOWN)], M.FAST),
    ("scroll", [(EV_PRESS, OK)] + [(EV_DOWN, DOWN)] * 4, M.FAST),
    ("wrap", [(EV_PRESS, OK), (EV_DOWN, UP)], M.FAST),
    ("drum", [(EV_PRESS, OK), (EV_DOWN, DOWN), (EV_PRESS, OK), (EV_DOWN, UP)], M.FAST),
    ("bright", [(EV_PRESS, OK), (EV_DOWN, DOWN), (EV_DOWN, DOWN), (EV_DOWN, DOWN),
                (EV_PRESS, OK), (EV_DOWN, UP)], M.FAST),
    ("cancel", [(EV_PRESS, OK), (EV_DOWN, DOWN), (EV_PRESS, OK), (EV_DOWN, UP),
                (EV_PRESS, BACK)], M.FAST),
    ("close", [(EV_PRESS, OK), (EV_PRESS, BACK)], M.FAST),
)


@pytest.mark.parametrize("name,keys,dur", SETTINGS_FLOWS, ids=[f[0] for f in SETTINGS_FLOWS])
def test_settings_animations_land_on_the_resting_frame(sa, name, keys, dur):
    now = sa.mono()
    for kind, k in keys[:-1]:                    # set the stage, all settled
        key(sa, kind, k, now)
        now += 1000
    kind, k = keys[-1]
    key(sa, kind, k, now)
    s = scr(sa)
    assert s.interval(now) == M.FRAME_MS, name
    frames = film(sa, now, dur)
    end = resting(sa, now + dur)
    assert frames[-1][1] == end, name                       # exact landing
    assert any(f != end for _, f in frames[:3]), name      # and it really moved
    for t, f in frames:
        assert not grid_problems(f), (name, t - now, grid_problems(f)[:4])
    assert s.interval(now + dur) == 0, name


def test_settings_disabled_motion_is_the_resting_design(sa, monkeypatch):
    monkeypatch.setattr(M, "ENABLED", False)
    now = sa.mono()
    for kind, k in ((EV_PRESS, OK), (EV_DOWN, DOWN), (EV_PRESS, OK), (EV_DOWN, UP)):
        key(sa, kind, k, now)
        assert scr(sa).interval(now) == 0         # no frames at all without motion


def test_pill_glide_retargets_from_where_it_is(sa):
    now = sa.mono()
    key(sa, EV_PRESS, OK, now)
    now += 500
    s = scr(sa)
    key(sa, EV_DOWN, DOWN, now)
    mid = s._pill_y(now + 40)
    assert S.TOP < mid < S.TOP + S.ROW_H
    key(sa, EV_DOWN, DOWN, now + 40)              # second press mid-glide
    assert s.sel == 2                             # acted at once
    assert s._pill_y(now + 40) == mid             # no jump: continues from there
    assert s._pill_y(now + 40 + M.FAST) == S.TOP + 2 * S.ROW_H


def test_list_scroll_glides_one_row_and_wrap_jumps(sa):
    now = sa.mono()
    key(sa, EV_PRESS, OK, now)
    s = scr(sa)
    for _ in range(4):
        now += 500
        key(sa, EV_DOWN, DOWN, now)
    assert (s.sel, s.first) == (4, 1)
    assert 0 < s._offset(now + 40) < S.ROW_H                    # gliding by one row
    assert s._pill_y(now + 40) == S.TOP + 3 * S.ROW_H           # the pill rests at the edge
    now += 500
    s.sel, s.first = len(S.ITEMS) - 1, len(S.ITEMS) - S.ROWS
    key(sa, EV_DOWN, DOWN, now)                                 # wrap to the top
    assert (s.sel, s.first) == (0, 0)
    assert s._offset(now) == 0                                  # the list jumps...
    assert s._pill_y(now + 20) > S.TOP                          # ...the pill glides up


def test_autorepeat_in_the_list_never_lags(sa):
    hal = sa.hal
    run(sa, 50)
    hal.press(OK, hold=40)
    run(sa, 300)
    s = scr(sa)
    assert s.mode == S.LIST
    hal.press(DOWN, hold=1100)                   # 1 press + autorepeat every 110 ms
    events = 1 + (1100 - B.REPEAT_DELAY_MS) // B.REPEAT_MS
    worst = 0
    end = hal.t + 1100
    while hal.t < end:
        sa.step()
        now = sa.mono()
        target = S.TOP + (s.sel - s.first) * S.ROW_H
        worst = max(worst, abs(s._pill_y(now) - target), abs(s._offset(now) - s.first * S.ROW_H))
    run(sa, 300)
    assert abs(s.sel - events) <= 1, (s.sel, events)
    assert worst <= S.ROW_H                      # never more than one row behind
    now = sa.mono()
    assert s._pill_y(now) == S.TOP + (s.sel - s.first) * S.ROW_H
    assert s.interval(now) == 0


def test_autorepeat_in_the_editor_changes_values_at_once(sa):
    now = sa.mono()
    s = scr(sa)
    key(sa, EV_PRESS, OK, now)
    s.sel, s.first = render.s_index("t_off"), 6     # "Temp. offset", step 0.1
    sa.settings.set("t_off", 0)
    key(sa, EV_PRESS, OK, now + 300)
    t = now + 600
    for i in range(1, 8):                          # repeats every 30 ms: faster than FAST
        key(sa, EV_REPEAT if i > 1 else EV_DOWN, UP, t)
        assert sa.settings.get("t_off") == i       # the value changed immediately
        assert s.interval(t) == M.FRAME_MS
        t += 30
    assert resting(sa, t + M.FAST) == shot(sa, t + M.FAST)
    key(sa, EV_PRESS, BACK, t)                     # cancel mid-roll: restored at once
    assert sa.settings.get("t_off") == 0 and s.mode == S.LIST


def test_value_at_its_limit_does_not_roll(sa):
    now = sa.mono()
    s = scr(sa)
    key(sa, EV_PRESS, OK, now)
    s.sel, s.first = render.s_index("t_off"), 6
    lo, hi = [a for k, _, a in S.SPEC if k == "t_off"][0]
    sa.settings.set("t_off", hi)
    key(sa, EV_PRESS, OK, now + 300)
    key(sa, EV_DOWN, UP, now + 600)
    assert sa.settings.get("t_off") == hi and s.interval(now + 600) == 0


def test_brightness_cells_fill_from_the_bottom(sa):
    now = sa.mono()
    s = scr(sa)
    sa.settings.set("bright", 1)
    key(sa, EV_PRESS, OK, now)
    s.sel, s.first = render.s_index("bright"), 1
    key(sa, EV_PRESS, OK, now + 300)
    key(sa, EV_DOWN, UP, now + 600)
    assert sa.settings.get("bright") == 2
    buf = shot(sa, now + 600 + 20)               # a sixth in: two rows filled
    x0 = (S.PILL_W - S.LEV_W) // 2 + 2 * 6        # the third cell, drawn dark in the pill
    y = S.TOP + 2 * S.ROW_H + 4
    col = [not get_pixel(buf, x0 + 1, y + r) for r in range(5)]
    assert col[-1] and not col[1], col            # bottom filled, top still open


def test_screen_wake_and_leave_drop_running_animations(sa):
    now = sa.mono()
    s = scr(sa)
    key(sa, EV_PRESS, OK, now)
    key(sa, EV_DOWN, DOWN, now + 10)
    s.screen_wake()
    assert s.mode == S.COVER and s.interval(now + 20) == 0


# --- compass -------------------------------------------------------------------------------
def test_lock_and_unlock_land_on_the_resting_frames(ca):
    s = scr(ca)
    now = ca.mono()
    key(ca, EV_PRESS, OK, now)
    assert ca.lock10 == ca.compass.heading10      # locked at once
    assert s.interval(now) == M.FRAME_MS
    frames = film(ca, now, M.FAST)
    assert frames[-1][1] == resting(ca, now + M.FAST)
    assert frames[0][1] != frames[-1][1]
    assert s.interval(now + M.FAST) == 33
    for t, f in frames:
        assert not grid_problems(f), (t - now, grid_problems(f)[:4])
    now += 1000
    key(ca, EV_PRESS, OK, now)
    assert ca.lock10 is None                      # unlocked at once
    frames = film(ca, now, M.FAST)
    assert frames[-1][1] == resting(ca, now + M.FAST)
    assert frames[0][1] != frames[-1][1]
    for t, f in frames:
        assert not grid_problems(f), (t - now, grid_problems(f)[:4])
    assert s.interval(now + M.FAST) == 33


def test_unlock_mid_rise_continues_from_where_the_index_is(ca):
    s = scr(ca)
    now = ca.mono()
    key(ca, EV_PRESS, OK, now)
    off = s._lk_off(now + 30)
    assert 0 < off < C.IDX_IN
    key(ca, EV_PRESS, OK, now + 30)
    assert s._lk[2] == off and s._lk[3] == C.IDX_IN


def test_lock_line_never_leaves_its_clip(ca):
    """Rising into place, the line never shows below its resting rows (descenders on 62)."""
    now = ca.mono()
    key(ca, EV_PRESS, OK, now)
    end = resting(ca, now + M.FAST)

    def low(buf):
        return {(x, y) for x in range(C.PANEL_X, 120) for y in (62, 63) if get_pixel(buf, x, y)}
    for t in range(now, now + M.FAST + 8, 4):
        assert low(shot(ca, t)) <= low(end), t - now


def test_index_hides_the_graduation_it_would_crowd(ca):
    s = scr(ca)
    for lock in (0, 20, 28, 30, 32, 175, 180, 300):
        fb = framebuf.FrameBuffer(bytearray(1024), 128, 64, framebuf.MONO_VLSB)
        s._ticks(fb, 0, lock * 16)
        _, halo = index_px(s, lock)
        ticks = {(x, y) for x in range(64) for y in range(64) if fb.pixel(x, y)}
        assert not ticks & halo, lock
        grown = {(x + i, y + j) for x, y in halo for i in (-1, 0, 1) for j in (-1, 0, 1)}
        assert not ticks & grown, (lock, sorted(ticks & grown))   # not even touching


def index_px(s, lock):
    bufs = []
    for bg in (0, 1):
        buf = bytearray(1024)
        fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
        fb.fill(bg)
        s._index(fb, 0, lock * 10)
        bufs.append(buf)
    solid = {(x, y) for x in range(64) for y in range(64) if get_pixel(bufs[0], x, y)}
    cleared = {(x, y) for x in range(64) for y in range(64) if not get_pixel(bufs[1], x, y)}
    return solid, solid | cleared


def test_letters_sit_symmetrically_on_the_card(ca):
    s = scr(ca)
    for h in (0, 90, 180, 270):
        fb = framebuf.FrameBuffer(bytearray(1024), 128, 64, framebuf.MONO_VLSB)
        s._letters(fb, h * 16)
        px = [(x, y) for x in range(64) for y in range(64) if fb.pixel(x, y)]
        left = [p for p in px if p[0] < C.CX - 8]
        right = [p for p in px if p[0] > C.CX + 8]
        top = [p for p in px if p[1] < C.CY - 8]
        bottom = [p for p in px if p[1] > C.CY + 8]
        if h in (0, 180):                         # the two small letters left and right
            assert C.CX - max(x for x, _ in left) == min(x for x, _ in right) - C.CX, h
        else:                                     # ... top and bottom
            assert C.CY - max(y for _, y in top) == min(y for _, y in bottom) - C.CY, h


def course_draw(s, a, h10, now):
    a.compass.heading10 = h10
    a.needle16 = h10 * 16 // 10
    fb = framebuf.FrameBuffer(bytearray(1024), 128, 64, framebuf.MONO_VLSB)
    s.draw(fb, now)
    return s._pop


def test_on_course_acknowledgement_fires_once_per_arrival(ca):
    s = scr(ca)
    now = ca.mono()
    key(ca, EV_PRESS, OK, now)
    lock = ca.lock10
    pops = set()
    t = now + 500
    # lock line reads on course already: no acknowledgement for the lock itself
    for d10 in (0, 5, 10, 0, -10, 0, 15, 0, -15, 0, 20, 25, 0, -25):    # noise below ARM
        pops.add(course_draw(s, ca, (lock + d10) % 3600, t))
        t += 40
    assert pops == {None}
    p = course_draw(s, ca, (lock + 200) % 3600, t)                      # leave by 20 degrees
    for d10 in (150, 100, 50, 30, 10):
        t += 40
        assert course_draw(s, ca, (lock + d10) % 3600, t) is None
    t += 40
    p = course_draw(s, ca, lock, t)                                     # back: fires
    assert p == t and s.interval(t) == M.FRAME_MS
    first = p
    for d10 in (10, 0, -10, 0, 20, 0, -20, 0):                          # noise: no retrigger
        t += 40
        assert course_draw(s, ca, (lock + d10) % 3600, t) == first
    assert s.interval(t + M.SLOW) == 33                                 # one pulse, then idle
    t += M.SLOW
    course_draw(s, ca, (lock + 30) % 3600, t)                           # exactly ARM away
    t += 40
    assert course_draw(s, ca, lock, t) == t                             # fires again


def test_acknowledgement_lands_on_the_resting_frame(ca):
    s = scr(ca)
    now = ca.mono()
    key(ca, EV_PRESS, OK, now)
    lock = ca.lock10
    t = now + 500
    course_draw(s, ca, (lock + 100) % 3600, t)
    t += 40
    course_draw(s, ca, (lock + 100) % 3600, t)
    t += 40
    assert course_draw(s, ca, lock, t) == t
    ca.compass.heading10 = lock
    ca.needle16 = lock * 16 // 10
    mids = [shot(ca, t + d) for d in range(0, M.SLOW, 25)]
    end = resting(ca, t + M.SLOW)
    assert shot(ca, t + M.SLOW) == end
    assert any(m != end for m in mids)
    assert all(not grid_problems(m) for m in mids)


def test_acknowledgement_through_the_real_sensor_loop(ca):
    """The fake magnetometer turns away and back: exactly one acknowledgement."""
    hal = ca.hal
    run(ca, 100)
    hal.press(OK, hold=40)
    run(ca, 400)
    s = scr(ca)
    assert ca.lock10 is not None
    seen = []
    for h in [273.4 + i for i in range(0, 16, 2)] + [287.4 - i for i in range(0, 15, 2)] \
            + [273.4] * 10 + [274.4, 272.4] * 6:
        hal.mag.heading = h
        run(ca, 60)
        if s._pop is not None and s._pop not in seen:
            seen.append(s._pop)
    assert len(seen) == 1, seen


def test_waiting_dots_appear_one_by_one(ca, monkeypatch):
    s = scr(ca)
    ca.compass.heading10 = None
    ca.needle16 = None
    monkeypatch.setattr(ca.hal.mag, "read", lambda: None)
    t = ca.mono()
    counts = []
    for k in range(5):
        buf = shot(ca, t + k * M.SLOW + 10)
        y = T.centre(7, T.BOTTOM, 7) - 1 + 7          # the dots sit on the baseline row
        counts.append(sum(1 for x in range(128) if get_pixel(buf, x, y)))
        assert s.interval(t) == 33
    full = resting(ca, t)
    lit = sum(1 for x in range(128) if get_pixel(full, x, T.centre(7, T.BOTTOM, 7) + 6))
    dots = [lit - c for c in counts]
    assert dots == [3, 2, 1, 0, 3], dots             # 1 px per dot on that row: 0,1,2,3,0


def test_no_sensor_uses_the_warning_card(ca):
    ca.mag_ok = False
    buf = resting(ca, ca.mono())
    rows = [y for y in range(10, 63) if any(get_pixel(buf, x, y) for x in range(120))]
    assert rows[0] == T.centre(7, T.BOTTOM, 20)       # icon on top, as the calibration message
