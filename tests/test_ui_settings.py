"""Settings screen: text widths fit the rows, edit mode keeps the value inside the pill,
hints follow the mode and the scrollbar gives way to the step marks while editing."""
import framebuf
import pytest

import app as appmod
import render
from core import zones
from core.settings import SPEC
from png import get_pixel
from ui import i18n
from ui import theme as T
from ui import widgets as Wg
from ui.screens import settings as S

GAP = 6                      # min px between label ink and value ink
NUM_VALUES = {"t_off": (-50, -37, -1, 0, 1, 25, 50),
              "decl": (-300, -150, -5, 0, 5, 150, 300)}


@pytest.fixture(scope="module")
def en_app(tmp_path_factory):
    return render.make_app(str(tmp_path_factory.mktemp("set")))


@pytest.fixture(params=("en", "ru"))
def app(en_app, request):
    """Every width check runs in both languages."""
    en_app.settings.set("lang", request.param)
    i18n.use(request.param)
    yield en_app
    en_app.settings.set("lang", "en")
    i18n.use("en")


def blank():
    return framebuf.FrameBuffer(bytearray(128 * 8), 128, 64, framebuf.MONO_VLSB)


def lit_cols(buf, ys, x0=0, x1=T.RIGHT):
    return [x for x in range(x0, x1 + 1) if any(get_pixel(buf, x, y) for y in ys)]


def label_end(text):
    data = bytearray(128 * 8)
    fb = framebuf.FrameBuffer(data, 128, 64, framebuf.MONO_VLSB)
    T.M.draw(fb, text, S.PAD, 0, 1)
    cols = lit_cols(data, range(64))
    return max(cols)


def values_for(key):
    if key == "lang":              # switching the language is what the app fixture does
        return (i18n.code(),)
    if key == "tz":
        return [z[0] for z in zones.ZONES]
    if key in NUM_VALUES:
        return NUM_VALUES[key]
    return S.options(key)


def show(app, sel, mode, first=None, value=None, target=None):
    def setup(a, now):
        s = a.screens[appmod.SETTINGS]
        s.mode, s.sel = mode, sel
        s.first = max(0, sel - 2) if first is None else first
        if value is not None:
            a.settings.set(S.ITEMS[sel if target is None else target][1], value)
        if mode == S.EDIT:
            s.old = a.settings.get(S.ITEMS[sel][1])
    return render.frame(app, appmod.SETTINGS, setup=setup)


def test_spec_extremes_are_covered():
    for key in NUM_VALUES:
        lo, hi = [a for k, _, a in SPEC if k == key][0]
        assert NUM_VALUES[key][0] == lo and NUM_VALUES[key][-1] == hi


def test_list_label_and_value_do_not_collide(app, monkeypatch):
    n = len(S.ITEMS)
    for i, (label, key, kind, _) in enumerate(S.ITEMS):
        end = label_end(S.label(S.ITEMS[i]))
        assert end <= S.VAL_X - GAP, label
        # value-only render: blank the label of this row
        items = list(S.ITEMS)
        items[i] = ("", key, kind, 0)
        with monkeypatch.context() as mp:
            mp.setattr(S, "ITEMS", tuple(items))
            for v in (values_for(key) if kind != "act" else (None,)):
                buf = show(app, (i + 1) % n, S.LIST, first=i, value=v, target=i)
                cols = lit_cols(buf, range(S.TOP, S.TOP + S.ROW_H))
                assert cols, (label, v)
                assert end + GAP <= min(cols), (label, v, end, min(cols))
                assert max(cols) <= S.VAL_X - 1, (label, v)


def test_edit_value_fits_inside_pill_with_padding(app):
    for i, (label, key, kind, _) in enumerate(S.ITEMS):
        if kind == "act":
            continue
        for v in values_for(key):
            buf = show(app, i, S.EDIT, first=i, value=v)
            y = S.TOP
            dark = [x for x in range(S.PILL_W) if any(not get_pixel(buf, S.PILL_X + x, yy)
                                                      for yy in range(y + 2, y + 11))]
            assert dark, (key, v)
            assert min(dark) >= S.PAD, (key, v, min(dark))
            assert max(dark) <= S.PILL_W - 1 - S.PAD, (key, v, max(dark))


def test_all_zone_long_names_fit(app):
    for z in zones.ZONES:
        w = T.M.width(S.fmt_long("tz", z[0]))
        assert w <= S.PILL_W - 2 * S.PAD, z


def test_formats():
    assert S.fmt("deep_min", 0) == "off"
    assert S.fmt("heat_min", 0) == "off"
    assert S.fmt("screen_s", 30) == "30 s"
    assert S.fmt("screen_s", 60) == "1 min"
    assert S.fmt("screen_s", 120) == "2 min"
    assert S.fmt("deep_min", 180) == "3 h"
    assert S.fmt("tz", "kzn") == "Kazan" and S.fmt_long("tz", "kzn") == "Kazan UTC+3"
    assert S.fmt("lang", "ru") == "Русский"


def test_hints_per_mode(app):
    s = app.screens[appmod.SETTINGS]
    s.mode = S.COVER
    assert s.hints(0) == ("enter", None)
    s.mode = S.LIST
    for i in range(len(S.ITEMS)):
        s.sel = i
        assert s.hints(0) == ("enter", "back"), S.ITEMS[i][0]
    s.mode = S.EDIT
    assert s.hints(0) == ("ok", "back")
    s.mode, s.sel = S.COVER, 0


def rail_rows(buf):
    return {(x, y) for x in range(T.RAIL, 128) for y in range(2, 38) if get_pixel(buf, x, y)}


def test_edit_shows_step_marks_and_no_scrollbar(app):
    expect = bytearray(128 * 8)
    Wg.step_hints(framebuf.FrameBuffer(expect, 128, 64, framebuf.MONO_VLSB))
    want = {(x, y) for x in range(T.RAIL, 128) for y in range(2, 38) if get_pixel(expect, x, y)}
    assert want
    for sel in [render.s_index(k) for k in ("tz", "t_off", "decl")]:
        assert rail_rows(show(app, sel, S.EDIT)) == want
    assert rail_rows(show(app, 2, S.LIST)) != want       # the list keeps its scrollbar
    assert rail_rows(show(app, 0, S.COVER)) == set()


def test_edit_has_no_side_arrows(app):
    i = render.s_index("t_off")
    buf = show(app, i, S.EDIT, first=i, value=0)
    # the value "0.0°" is centred; the pill's outer PAD px on both sides stay solid
    for x in list(range(0, S.PAD)) + list(range(S.PILL_W - S.PAD, S.PILL_W)):
        assert all(get_pixel(buf, S.PILL_X + x, y) for y in range(S.TOP + 4, S.TOP + 9)), x
