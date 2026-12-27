"""Language tables: same keys and shapes, every character drawable, live switching."""
import re

import pytest

import app as appmod
import render
from core import zones
from ui import i18n
from ui import theme as T
from ui.lang import en, ru


def flat(v):
    if isinstance(v, str):
        return [v]
    return [s for x in (v.values() if isinstance(v, dict) else v) for s in flat(x)]


def test_same_keys_shapes_and_placeholders():
    assert set(en.T) == set(ru.T)
    for k, v in en.T.items():
        assert type(v) is type(ru.T[k]), k
        if isinstance(v, str):
            assert re.findall(r"%[0-9]*[ds]", v) == re.findall(r"%[0-9]*[ds]", ru.T[k]), k
        elif isinstance(v, tuple):
            assert len(v) == len(ru.T[k]), k


@pytest.mark.parametrize("tab", (en.T, ru.T), ids=("en", "ru"))
def test_every_character_has_a_glyph(tab):
    for k, v in tab.items():
        for s in flat(v):
            for f in (T.S, T.M, T.B):
                assert not [c for c in s if c not in f.chars], (k, s)


def test_switching_and_fallback(monkeypatch):
    i18n.use("ru")
    assert i18n.tr("timer") == "ТАЙМЕР" and T.fixed1(-52) == "-5,2" and T.volts(3921) == "3,92 В"
    assert i18n.zone_label(zones.find("ekb")) == "МСК+2" and i18n.zone_label(zones.find("msk")) == "МСК"
    assert i18n.zone_label(zones.find("ber")) == "UTC+1" and i18n.city(zones.find("kzn")) == "Казань"
    i18n.use("en")
    assert i18n.code() == "en" and T.fixed1(234) == "23.4" and i18n.tr("timer") == "TIMER"
    monkeypatch.delitem(en.T, "timer")
    assert i18n.tr("timer") == "ТАЙМЕР"
    assert i18n.city(zones.find("kzn")) == "Kazan" and i18n.zone_label(zones.find("kzn")) == "UTC+3"


def test_a_new_gadget_speaks_russian(tmp_path):
    a = appmod.App(render.FakeHal(), str(tmp_path) + "/")
    assert a.settings.get("lang") == "ru" and i18n.code() == "ru" and i18n.NAMES[0][0] == "ru"
    i18n.use("xx")
    assert i18n.code() == "ru"


def test_language_setting_applies_at_once_and_after_a_restart(tmp_path):
    a = render.make_app(str(tmp_path))
    before = render.frame(a, appmod.TIMER)
    a.settings.set("lang", "ru")
    a.settings_changed(flush=True)
    assert render.frame(a, appmod.TIMER) != before
    i18n.use("en")
    appmod.App(a.hal, str(tmp_path) + "/")
    assert i18n.code() == "ru"


def test_place_is_the_city_or_the_exact_spot(tmp_path):
    a = render.make_app(str(tmp_path))
    a.settings.set("tz", "kzn")
    assert a.place() == (5579, 4912)
    a.settings.set("geo", [6010, 3020])
    assert a.place() == (6010, 3020)
    a.settings.set("geo", [99999, 0])                  # nonsense from a bridge command
    assert a.place() == (5579, 4912)
    assert all(-9000 <= z[5] <= 9000 and -18000 <= z[6] <= 18000 for z in zones.ZONES)


def test_every_state_has_a_russian_caption(tmp_path):
    """The Russian contact sheets are labelled in Russian, and no caption is left over."""
    import captions
    names = []
    for i, make in enumerate((render.all_states, render.edge_states, render.extra_states,
                              render.compass_turns)):
        (tmp_path / str(i)).mkdir()
        names += [n for n, _ in make(str(tmp_path / str(i)))]
    assert [n for n in names if n not in captions.RU] == []
    titles = [k for k in captions.RU if k not in names]
    assert len(titles) == 4, titles             # the titles of the four sheets
