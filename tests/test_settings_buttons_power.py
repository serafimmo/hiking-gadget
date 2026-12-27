import json

import pytest

from core import buttons as B
from core import power as P
from core.settings import Settings


# --- settings ------------------------------------------------------------------------------
def test_settings_defaults_and_roundtrip(tmp_path):
    p = str(tmp_path / "s.json")
    s = Settings(p)
    assert s.get("tz") == "msk" and s.get("screen_s") == 20
    assert s.flush() is False                    # nothing changed, nothing written
    s.set("screen_s", 60)
    s.set("decl", 125)
    assert s.flush() is True
    s2 = Settings(p)
    assert s2.load()
    assert s2.get("screen_s") == 60 and s2.get("decl") == 125


def test_settings_reject_bad_values():
    s = Settings("unused")
    with pytest.raises(ValueError):
        s.set("screen_s", 7)
    with pytest.raises(ValueError):
        s.set("decl", 999)
    with pytest.raises(KeyError):
        s.set("nope", 1)


def test_settings_survive_garbage(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"screen_s": "x", "bright": 9, "tz": None, "decl": -15, "junk": 1}))
    s = Settings(str(p))
    s.load()
    assert s.get("screen_s") == 20 and s.get("bright") == 2 and s.get("tz") == "msk"
    assert s.get("decl") == -15
    p.write_text("{broken")
    assert Settings(str(p)).load() is False


def test_settings_atomic_write_leaves_no_temp(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(str(p))
    s.set("bright", 3)
    s.flush()
    assert p.exists() and not (tmp_path / "s.json.tmp").exists()


# --- buttons -------------------------------------------------------------------------------
def feed(b, seq):
    out = []
    for t, mask in seq:
        out += [(t, e) for e in b.update(t, mask)]
    return out


def test_short_press():
    b = B.Buttons()
    ev = feed(b, [(0, B.OK), (10, B.OK), (100, 0)])
    assert [e for _, e in ev] == [(B.EV_DOWN, B.OK), (B.EV_UP, B.OK), (B.EV_PRESS, B.OK)]


def test_long_press_suppresses_press():
    b = B.Buttons()
    ev = feed(b, [(0, B.BACK)] + [(t, B.BACK) for t in range(10, 800, 10)] + [(810, 0)])
    kinds = [e[0] for _, e in ev]
    assert kinds == [B.EV_DOWN, B.EV_LONG, B.EV_UP]
    assert [t for t, e in ev if e[0] == B.EV_LONG] == [600]


def test_nav_repeat():
    b = B.Buttons()
    ev = feed(b, [(0, B.DOWN)] + [(t, B.DOWN) for t in range(10, 700, 10)] + [(700, 0)])
    reps = [t for t, e in ev if e[0] == B.EV_REPEAT]
    assert reps[0] == B.REPEAT_DELAY_MS and len(reps) >= 2
    assert not [e for _, e in ev if e[0] == B.EV_LONG]


def test_bounce_is_ignored():
    b = B.Buttons()
    ev = feed(b, [(0, B.UP), (5, 0), (8, B.UP), (12, 0), (15, B.UP), (200, 0)])
    assert [e[0] for _, e in ev].count(B.EV_DOWN) == 1


def test_swallow_until_release():
    b = B.Buttons()
    b.update(0, B.OK)
    b.swallow_held()
    ev = feed(b, [(t, B.OK) for t in range(10, 900, 10)] + [(900, 0), (1000, B.OK), (1100, 0)])
    assert [e for _, e in ev] == [(B.EV_DOWN, B.OK), (B.EV_UP, B.OK), (B.EV_PRESS, B.OK)]


def test_key_held_at_boot_is_ignored_until_released():
    b = B.Buttons()
    b.ignore(B.DOWN)
    ev = feed(b, [(t, B.DOWN) for t in range(0, 900, 10)] + [(900, 0), (1000, B.DOWN), (1100, 0)])
    assert [e for _, e in ev] == [(B.EV_DOWN, B.DOWN), (B.EV_UP, B.DOWN), (B.EV_PRESS, B.DOWN)]
    assert [t for t, _ in ev][0] == 1000
    assert not b.busy()


# --- power ---------------------------------------------------------------------------------
def test_dim_then_off():
    p = P.Power(0)
    assert p.update(14000, 20) == P.ON
    assert p.update(15000, 20) == P.DIM
    assert p.update(20000, 20) == P.OFF
    assert p.off_since == 20000
    assert p.activity(21000) is True and p.state == P.ON


def test_keep_on():
    p = P.Power(0)
    assert p.update(100000, 20, keep_on=True) == P.ON


def test_plan_light_until_timer():
    p = P.Power(0)
    p.update(20000, 20)
    kind, ms = p.plan(21000, wake_at=50000, dev=False, deep_min=30)
    assert kind == P.SLEEP_LIGHT and ms == 29000


def test_plan_deep_after_idle_and_not_before_close_timer():
    p = P.Power(0)
    p.update(20000, 20)
    t = 20000 + 30 * 60000
    assert p.plan(t, None, False, 30) == (P.SLEEP_DEEP, None)
    kind, _ = p.plan(t, t + 5 * 60000, False, 30)          # timer ends in 5 min: stay light
    assert kind == P.SLEEP_LIGHT
    kind, ms = p.plan(t, t + 60 * 60000, False, 30)        # far timer: deep with wake-up
    assert kind == P.SLEEP_DEEP and ms == 60 * 60000


def test_plan_dev_mode_never_sleeps():
    p = P.Power(0)
    p.update(20000, 20)
    kind, ms = p.plan(10 ** 7, None, True, 30)
    assert kind == P.SLEEP_IDLE and ms <= 100


def test_plan_periodic_wake_and_cutoff():
    p = P.Power(0)
    p.update(20000, 20)
    assert p.plan(21000, None, False, 0) == (P.SLEEP_LIGHT, P.PERIODIC_MS)
    assert p.plan(21000, None, False, 0, cutoff=True) == (P.SLEEP_DEEP, None)
