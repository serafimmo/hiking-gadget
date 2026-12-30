"""The grid from ui/theme.py, checked on every rendered state, so spacing cannot drift
back: content stays out of the gutter and the rail, nothing touches the edges of the glass."""
import grid
import pytest

import render
from ui import i18n
from ui import theme as T
from ui.screens import compass as C

FREE_FORM = ("Alarm", "Light")                      # full-screen flash
WIDE = ("Clock", "Page slide (one frame)")          # no hints: the whole width


@pytest.fixture(scope="module", params=("en", "ru"))
def states(request, tmp_path_factory):
    render.LANG = request.param
    try:
        every = render.all_states(str(tmp_path_factory.mktemp("st"))) \
            + render.edge_states(str(tmp_path_factory.mktemp("edge"))) \
            + render.extra_states(str(tmp_path_factory.mktemp("extra")))
    finally:
        render.LANG = "en"
        i18n.use("en")
    return [s for s in every if not s[0].startswith(FREE_FORM)]


def test_every_state_keeps_the_grid(states):
    for name, buf in states:
        bad = grid.problems(buf, name.startswith(WIDE))
        assert not bad, (name, bad[:5])


def test_the_clock_uses_the_whole_width(states):
    """Its corners sit in the corners of the glass and the digits in the middle."""
    buf = dict(states)["Clock"]
    xs = [x for x, _ in grid.lit(buf, range(128), range(64))]
    assert (min(xs), max(xs)) == (T.LEFT, T.WIDE - 1)
    xs = [x for x, _ in grid.lit(dict(states)["Clock not set"], range(128), range(15, 45))]
    assert abs(min(xs) + max(xs) - 127) <= 1                    # "--:--" is symmetric


def test_hold_dots_and_hints_share_the_axis(states):
    """The dots stand two blank rows above their icon, as wide as the icon at most."""
    buf = dict(states)["Compass: bearing locked"]
    cross = T.HINT_OK_Y + 1
    assert grid.lit(buf, range(119, 128), (cross - 3,)) == [(x, cross - 3) for x in (121, 123, 125)]
    assert not grid.lit(buf, range(119, 128), (cross - 2, cross - 1))
    assert [x for x, _ in grid.lit(buf, range(119, 128), (cross,))] == [121, 125]


def test_card_turns_against_the_heading():
    up, left, right = (C.CX * 16 + 8, C.CY * 16 + 8 - 160), (C.CX * 16 + 8 - 160, C.CY * 16 + 8), \
        (C.CX * 16 + 8 + 160, C.CY * 16 + 8)
    east, north = 90 * 16, 0
    assert C.on_card(east, east, 160) == up          # facing east: E under the lubber mark
    assert C.on_card(east, north, 160) == left       # and north on the left hand
    assert C.on_card(270 * 16, north, 160) == right  # facing west: north on the right
    assert C.on_card(0, 180 * 16, 160)[1] > C.CY * 16 + 8
