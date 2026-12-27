"""Motion tokens: easing curves hit their ends exactly, never overshoot, never go backwards."""
import pytest

from ui import motion as M


@pytest.mark.parametrize("ease", [M.ease_out, M.ease_in, M.ease_in_out])
def test_ease_ends_and_monotonic(ease):
    vals = [ease(p) for p in range(1001)]
    assert vals[0] == 0 and vals[1000] == 1000
    assert all(0 <= v <= 1000 for v in vals)
    assert all(b >= a for a, b in zip(vals, vals[1:]))


def test_ease_shapes():
    assert M.ease_out(500) > 500 > M.ease_in(500)
    assert M.ease_in_out(500) == 500


def test_pulse_goes_out_and_back():
    assert M.pulse(0) == 0 and M.pulse(500) == 1000 and M.pulse(1000) == 0
    assert all(M.pulse(p) == M.pulse(1000 - p) for p in range(0, 1001, 10))


def test_progress_clamps_and_finishes():
    assert M.progress(90, 100, 180) == 0
    assert M.progress(190, 100, 180) == 500
    assert M.progress(10000, 100, 180) == 1000
    assert M.progress(5, None, 180) == 1000
    assert not M.active(280, 100, 180) and M.active(279, 100, 180)


def test_lerp_lands_exactly():
    for a, b in ((0, 64), (64, 0), (-7, 9), (13, -13)):
        assert M.lerp(a, b, 0) == a and M.lerp(a, b, 1000) == b


def test_frame_iv():
    assert M.frame_iv(150, 100, 180, 0) == M.FRAME_MS
    assert M.frame_iv(300, 100, 180, 0) == 0
    assert M.frame_iv(300, 100, 180, 1000) == 1000


def test_disabled_jumps_to_the_end(monkeypatch):
    monkeypatch.setattr(M, "ENABLED", False)
    assert M.progress(100, 100, 180) == 1000
    assert M.tween(100, 100, 180, 0, 64) == 64
    assert M.frame_iv(100, 100, 180, 0) == 0
