"""Compass screen: key/hint rules per sensor state, the lock text, and the lock index on the
card (it must stay clear of the cardinal letters and the needle at every heading)."""
import framebuf
import pytest

import render
from core.buttons import BACK, EV_PRESS, OK
from png import get_pixel
from ui import theme as T
from ui.screens import compass as C
from ui.screens.overlays import Calibrate


@pytest.fixture()
def app(tmp_path):
    a = render.make_app(str(tmp_path))
    render.with_cal(a, a.mono())
    render.frame(a, 3)                       # settle: the fake magnetometer reads 273 degrees
    return a


def screen(a):
    return a.screens[a.idx]


def test_no_sensor_hides_hints_and_ignores_keys(app):
    s = screen(app)
    assert isinstance(s, C.CompassScreen)
    app.mag_ok = False
    assert s.hints(0) == (None, None)
    assert app.lock10 is None
    assert not s.on_key(EV_PRESS, OK, 0) and not s.on_key(EV_PRESS, BACK, 0)
    assert app.lock10 is None and app.overlay is None
    app.redraw = True
    app._button(EV_PRESS, BACK, app.mono())
    assert not isinstance(app.overlay, Calibrate)


def test_waiting_for_data_keeps_only_calibration(app):
    s = screen(app)
    app.compass.heading10 = None
    assert s.hints(0) == (None, "calib")
    assert not s.on_key(EV_PRESS, OK, 0) and app.lock10 is None
    assert s.on_key(EV_PRESS, BACK, 0)
    assert isinstance(app.overlay, Calibrate)


def test_normal_hints_follow_the_lock(app):
    s = screen(app)
    assert s.hints(0) == ("lock", "calib")
    assert s.on_key(EV_PRESS, OK, 0) and app.lock10 == app.compass.heading10
    assert s.hints(0) == ("close", "calib")
    assert s.on_key(EV_PRESS, OK, 0) and app.lock10 is None


@pytest.mark.parametrize("d,text", [
    (0, "on course"), (1, "→1°"), (132, "→132°"), (-5, "←5°"), (-132, "←132°"),
    (179, "→179°"), (-179, "←179°"), (180, "180°"), (-180, "180°")])
def test_turn_text(d, text):
    assert C.turn_text(d) == text


def test_turn_direction_matches_rel16():
    d = (C.rel16(900, 0) + 8) // 16               # lock 90, heading 0: turn right
    assert C.turn_text(d).startswith("→")
    d = (C.rel16(2700, 0) + 8) // 16
    assert C.turn_text(d).startswith("←")
    d = (C.rel16(1800, 0) + 8) // 16
    assert C.turn_text(d) == "180°"


def test_turn_arrows_read_as_arrows():
    """The S font arrows are hand-drawn (tools/fonts/overrides.txt): 5x5 chevron, not a cross."""
    for ch in "→←":
        fb, buf = blank()
        T.S.draw(fb, ch, 0, 0)
        px = ink(buf)
        xs, ys = [p[0] for p in px], [p[1] for p in px]
        assert max(xs) - min(xs) + 1 == 5 and max(ys) - min(ys) + 1 == 5, ch
        assert sum(1 for p in px if p[1] == 3) == 5, ch       # full-width shaft on row 3


def blank(fill=0):
    buf = bytearray(1024)
    fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
    fb.fill(fill)
    return fb, buf


def ink(buf):
    return {(x, y) for y in range(64) for x in range(128) if get_pixel(buf, x, y)}


def index_masks(s, h16, lock10):
    """(solid index pixels, index plus its halo) from drawing it on dark / lit canvases."""
    fb, buf = blank(0)
    s._index(fb, h16, lock10)
    solid = ink(buf)
    fb, buf = blank(1)
    s._index(fb, h16, lock10)
    cleared = {(x, y) for y in range(64) for x in range(128) if not get_pixel(buf, x, y)}
    return solid, solid | cleared


def test_index_never_touches_letters_or_needle(app):
    s = screen(app)
    for h in range(0, 360, 15):
        h16 = h * 16
        fb, buf = blank()
        s._letters(fb, h16)
        s._needle(fb, h16)
        busy = ink(buf)
        for lock in range(0, 360, 15):
            solid, halo = index_masks(s, h16, lock * 10)
            assert len(solid) >= 6, (h, lock)
            assert not halo & busy, (h, lock, sorted(halo & busy)[:4])


def test_letters_and_needle_keep_a_gap(app):
    s = screen(app)
    for h in range(0, 360, 3):
        fb, buf = blank()
        s._letters(fb, h * 16)
        letters = ink(buf)
        fb, buf = blank()
        s._needle(fb, h * 16)
        grown = {(x + i, y + j) for x, y in ink(buf) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        assert not grown & letters, h


def test_index_overlap_check_is_not_vacuous(app):
    """A lock index pushed deep into the card would hit the letters: the check can fail."""
    s = screen(app)
    fb, buf = blank()
    s._letters(fb, 0)
    busy = ink(buf)
    old = (C.IDX_TIP, C.IDX_BASE)
    C.IDX_TIP, C.IDX_BASE = 18 * 16, 14 * 16
    try:
        _, halo = index_masks(s, 0, 0)
    finally:
        C.IDX_TIP, C.IDX_BASE = old
    assert halo & busy


def test_index_on_course_sits_under_the_wedge(app):
    s = screen(app)
    for h in (0, 90, 123, 273):
        fb, buf = blank()
        s._card(fb, h * 16, h * 10)
        px = ink(buf)
        wedge = {p for p in px if p[1] <= 3}
        assert wedge == {(x, y) for y in range(4) for x in range(C.CX - 3 + y, C.CX + 4 - y)}
        assert all((C.CX, y) in px for y in (4,)), h          # the ring line below the wedge
        solid, _ = index_masks(s, h * 16, h * 10)
        assert min(y for _, y in solid) >= 6, h               # clear of the ring rows 4..5
        xs = [x for x, _ in solid]
        assert abs(min(xs) + max(xs) - 2 * C.CX) <= 1, (h, min(xs), max(xs))


def test_index_turns_with_the_card(app):
    s = screen(app)
    a_solid, _ = index_masks(s, 0, 900)
    b_solid, _ = index_masks(s, 0, 2700)
    assert min(x for x, _ in a_solid) > C.CX and max(x for x, _ in b_solid) < C.CX
    c_solid, _ = index_masks(s, 90 * 16, 900)                     # same bearing, card turned
    assert max(y for _, y in c_solid) < C.CY - 20


def test_lock_status_group_is_centred_in_the_panel(app):
    s = screen(app)
    for lock in (None, 450, 1800, 3000, app.compass.heading10):
        app.lock10 = lock
        fb, buf = blank()
        s.draw(fb, 0)
        px = [p for p in ink(buf) if p[1] >= 55 and 64 <= p[0] < 120]
        if lock is not None:
            assert px
            xs = [p[0] for p in px]
            assert abs((min(xs) + max(xs)) / 2 - C.PANEL_CX) <= 2, (lock, min(xs), max(xs))
