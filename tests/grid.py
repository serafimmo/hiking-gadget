"""The grid of ui/theme.py as a check on a finished frame, shared by the tests."""
from png import get_pixel
from ui import theme as T

HINT_ROWS = set(range(T.HINT_OK_Y, T.HINT_OK_Y + 7)) | set(range(T.HINT_BACK_Y, T.HINT_BACK_Y + 7))
HOLD_ROWS = {y + T.HOLD_DY + d for y in (T.HINT_OK_Y, T.HINT_BACK_Y) for d in (0, 1)}   # 7, 5 rows
RAIL_ROWS = set(range(2, 38)) | HINT_ROWS | HOLD_ROWS


def lit(buf, xs, ys):
    return [(x, y) for x in xs for y in ys if get_pixel(buf, x, y)]


def problems(buf, wide=False):
    """Lit pixels off the grid. Both edge columns and row 63 stay dark. With hints: so does the
    gutter (x 120 only for a 7 px hint), and the rail holds nothing but hints and indicators.
    wide: a picture without hints, it owns the whole width."""
    bad = lit(buf, (0, 127), range(64)) + lit(buf, range(128), (63,))
    if not wide:
        bad += lit(buf, range(T.RIGHT, 120), range(64))
        bad += [p for p in lit(buf, (120,), range(64)) if p[1] not in HINT_ROWS]
        bad += [p for p in lit(buf, range(T.RAIL, 127), range(64)) if p[1] not in RAIL_ROWS]
    return bad
