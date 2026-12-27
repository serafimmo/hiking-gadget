"""The grid from ui/theme.py, checked on every rendered state, so spacing cannot drift
back: content stays out of the gutter and the rail, nothing touches the bottom edge."""
import pytest

import render
from png import get_pixel
from ui import i18n
from ui import theme as T
from ui.screens import compass as C

FREE_FORM = ("Alarm", "Page slide (one frame)", "Light")       # full-screen flash, mid-slide frame
RAIL_ROWS = set(range(2, 38)) | set(range(T.HINT_OK_Y, T.HINT_OK_Y + 7)) \
    | set(range(T.HINT_BACK_Y, T.HINT_BACK_Y + 7)) \
    | {T.HINT_OK_Y + T.HOLD_DY, T.HINT_BACK_Y + T.HOLD_DY}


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


def lit(buf, xs, ys):
    return [(x, y) for x in xs for y in ys if get_pixel(buf, x, y)]


HINT_ROWS = set(range(T.HINT_OK_Y, T.HINT_OK_Y + 7)) | set(range(T.HINT_BACK_Y, T.HINT_BACK_Y + 7))


def test_gutter_between_content_and_rail_is_dark(states):
    for name, buf in states:
        assert not lit(buf, (120,), range(64)), name
        # x 121 only for a 7 px key hint, never for content or the indicators
        assert not lit(buf, (121,), [y for y in range(64) if y not in HINT_ROWS]), name


def test_rail_holds_only_hints_and_indicators(states):
    for name, buf in states:
        stray = [p for p in lit(buf, range(T.RAIL, 128), range(64)) if p[1] not in RAIL_ROWS]
        assert not stray, (name, stray[:5])


def test_bottom_row_stays_dark(states):
    for name, buf in states:
        assert not lit(buf, range(128), (63,)), name


def test_card_turns_against_the_heading():
    up, left, right = (C.CX * 16 + 8, C.CY * 16 + 8 - 160), (C.CX * 16 + 8 - 160, C.CY * 16 + 8), \
        (C.CX * 16 + 8 + 160, C.CY * 16 + 8)
    east, north = 90 * 16, 0
    assert C.on_card(east, east, 160) == up          # facing east: E under the lubber mark
    assert C.on_card(east, north, 160) == left       # and north on the left hand
    assert C.on_card(270 * 16, north, 160) == right  # facing west: north on the right
    assert C.on_card(0, 180 * 16, 160)[1] > C.CY * 16 + 8
