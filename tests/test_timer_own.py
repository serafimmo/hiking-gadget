"""Own timer duration, one more minute, the alarm card: service, keys, saved state, deep sleep."""
import pytest

import app as appmod
import render
from core import buttons as B
from fakehal import DeepSleep
from png import get_pixel
from services import timer as tm
from test_motion_screens import DIGITS, at_rest, capture, check_grid, lit, run, settle
from ui import font as fontmod
from ui import icons
from ui import motion as M
from ui import theme as T
from ui.screens import alarm as A
from ui.screens import timer as TM

MIN = tm.MIN_MS


@pytest.fixture()
def app(tmp_path):
    return render.make_app(str(tmp_path))


def idle(idx=2, own=15):
    def setup(a, now):
        a.timer.reset()
        a.timer.idx, a.timer.own = idx, own
    return setup


def tap(a, key, ms=250):
    a.hal.press(key, hold=60)
    run(a, ms)


def open_editor(a):
    a.hal.press(B.BACK, hold=B.LONG_MS + 100)
    run(a, B.LONG_MS + 400)
    assert a.screens[2].edit is not None


def reboot(a):
    return appmod.App(a.hal, a.settings.path[:-len("settings.json")])


# --- service -----------------------------------------------------------------------------------
def test_own_slot_cycles_and_clamps():
    t = tm.Timer(5, 90)
    assert t.select_next() and t.idx == tm.OWN and t.duration() == 90 * MIN
    assert t.select_next() and t.idx == 0
    assert t.set_own(9999) and t.own == tm.OWN_MAX and t.set_own(0) and t.own == 1
    t.start(0)
    assert not t.set_own(5)


def test_added_minute_moves_end_total_and_progress():
    t = tm.Timer(0)
    assert not t.add_minute(0)                          # nothing to add to while idle
    t.start(0)
    assert t.add_minute(30000) and t.end == 2 * MIN and t.progress_permille(MIN) == 500
    t.pause(MIN)
    assert not t.add_minute(MIN) and t.progress_permille(MIN) == 500
    t2 = tm.Timer()
    t2.load(t.dump())
    assert t2.dump() == t.dump() and t2.total == 2 * MIN
    t2.reset()
    t2.start(0)
    assert t2.end == MIN                                # the preset itself is untouched


def test_total_has_a_limit():
    t = tm.Timer(tm.OWN, tm.OWN_MAX - 1)
    t.start(0)
    assert t.add_minute(0) and not t.can_add() and not t.add_minute(0)
    assert t.end == t.total == tm.OWN_MAX * MIN
    t.tick(t.end)
    assert t.add_minute(t.end + 5) and t.total == tm.OWN_MAX * MIN      # after the alarm: always


@pytest.mark.parametrize("bad", ([6, 1, 0, 0, 0], [6, 1, 9, 0, 0, 0, 60000], [2, 1, 9, 0, 0, 15, 0],
                                 [2, 2, 9, 0, 0, 15, "x"], [7, 0, 0, 0, 0, 15, 0], None))
def test_damaged_state_is_ignored(bad):
    t = tm.Timer(1, 20)
    t.load(bad)
    assert (t.idx, t.own, t.state) == (1, 20, tm.IDLE) and t.progress_permille(0) == 0


# --- editor --------------------------------------------------------------------------------------
def test_steps_grow_land_on_round_values_and_hold_at_the_ends():
    m, seen = 7, []
    for rep in range(60):
        m = TM.step_to(m, 1, rep)
        seen.append(m)
    assert seen[:9] == list(range(8, 17)) and seen[9:12] == [20, 25, 30]
    assert seen[18:20] == [75, 90] and seen[-1] == tm.OWN_MAX
    down = tm.OWN_MAX
    for rep in range(60):
        down = TM.step_to(down, -1, rep)
    assert down == 1 and TM.step_to(tm.OWN_MAX, -1, 30) == 585


def test_hold_star_edit_and_start(app):
    a = app
    settle(a, 2, idle())
    scr = a.screens[2]
    assert scr.holds(a.mono()) == (False, True)
    open_editor(a)
    assert a.timer.idx == 2 and scr.edit == 15 and scr.captures_nav     # the release did nothing
    assert scr.holds(a.mono()) == (False, False)
    tap(a, B.UP)
    tap(a, B.UP)
    tap(a, B.DOWN)
    assert scr.edit == 16 and a.idx == 2
    at_rest(a)
    a.hal.press(B.OK, hold=60)
    frames = capture(a, 400)
    check_grid(frames)
    rest = lit(frames[0][1], range(120), DIGITS)
    assert all(lit(b, range(120), DIGITS) == rest for _, b in frames)   # started on the same digits
    t = a.timer
    assert t.state == tm.RUN and t.total == 16 * MIN and t.idx == tm.OWN and not scr.captures_nav
    assert a.settings.get("timer_min") == 16 and a.settings.get("timer_i") == tm.OWN
    a.settings.flush()
    a.hal.rtc = b""                                     # power lost: the choice is on flash
    b = reboot(a)
    assert b.timer.idx == tm.OWN and b.timer.duration() == 16 * MIN


def test_star_cancels_the_editor(app):
    a = app
    settle(a, 2, idle(1))
    shown = bytes(a.buf)
    open_editor(a)
    tap(a, B.UP)
    a.hal.press(B.BACK, hold=60)
    check_grid(capture(a, 400))
    t = a.timer
    assert a.screens[2].edit is None and (t.idx, t.own, t.state) == (1, 15, tm.IDLE)
    assert a.settings.get("timer_min") == 15 and bytes(a.buf) == shown
    assert a.screens[2].interval(a.mono()) == 0


def test_held_arrow_reaches_the_far_end_in_seconds(app):
    a = app
    settle(a, 2, idle(own=1))
    open_editor(a)
    a.hal.press(B.UP, hold=9000)
    check_grid(capture(a, 9200))
    assert a.screens[2].edit == tm.OWN_MAX and a.idx == 2
    at_rest(a)


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_row_and_label_fit_any_own_value(app, lang):
    from ui import i18n
    i18n.use(lang)
    try:
        assert TM.BOXES[-1][0] + TM.BOXES[-1][1] == T.RIGHT
        assert all(x + w <= x2 for (x, w), (x2, _) in zip(TM.BOXES, TM.BOXES[1:]))     # no overlap
        assert TM.BOXES[-2][0] + TM.BOXES[-2][1] + 4 <= TM.RULE_X <= TM.OWN_X - 5
        for m in range(1, tm.OWN_MAX + 1):
            assert T.M.width("%d" % m) <= TM.OWN_W - 2 * TM.PAD
            assert T.LEFT + T.S.width(TM.dur_str(m)) + 4 < TM.bar_x(m) < 80
        assert TM.mmss(tm.OWN_MAX * MIN) == "9:59:00"
    finally:
        i18n.use("en")


# --- one more minute while running -----------------------------------------------------------------
def test_star_adds_a_minute_and_only_changed_digits_roll(app):
    a = app
    settle(a, 2, lambda a, n: (idle()(a, n), a.timer.start(n - 47900)))
    scr, t = a.screens[2], a.timer
    assert scr.hints(a.mono()) == ("pause", "plus1")
    end = t.end
    a.hal.press(B.BACK, hold=60)
    while t.end == end:
        a.step()
    assert t.end == end + MIN
    t0 = scr._num[0]
    assert scr.interval(t0 + M.FAST - 1) == M.FRAME_MS
    frames = capture(a, M.FAST + 40)
    check_grid(frames)
    assert len({b for _, b in frames}) >= 4
    assert scr.interval(a.mono()) == (t.end - a.mono()) % 1000 + 1
    at_rest(a)
    assert max(icons.size("plus1")) <= 7 and icons.size("plus1")[0] <= 6


def test_added_minute_survives_deep_sleep(app):
    a = app
    settle(a, 2, lambda a, n: (idle(tm.OWN, 90)(a, n), a.timer.start(n)))
    tap(a, B.BACK)
    end = a.timer.end
    with pytest.raises(DeepSleep) as e:
        run(a, 60 * MIN)
    assert 0 < e.value.ms <= end - a.mono()             # (it wakes for climate samples before)
    a.hal.advance(end - a.mono())
    b = reboot(a)
    assert b.timer.total == 91 * MIN and b.timer.end == end
    b.step()
    assert isinstance(b.overlay, A.Alarm) and b.timer.fired == end


# --- alarm card ----------------------------------------------------------------------------------
def fire(a, idx=0):
    settle(a, 2, lambda a, n: (idle(idx)(a, n), a.timer.start(n)))
    run(a, a.timer.end - a.mono() + 40)
    assert isinstance(a.overlay, A.Alarm)


def texts(a, monkeypatch):
    seen = []
    orig = fontmod.Font.draw
    monkeypatch.setattr(fontmod.Font, "draw",
                        lambda self, fb, s, *k: (seen.append(s), orig(self, fb, s, *k))[1])
    a.render(a.mono())
    monkeypatch.setattr(fontmod.Font, "draw", orig)
    return seen


def test_card_names_the_timer_and_counts_up(app, monkeypatch):
    a = app
    fire(a)
    assert {"1 min timer", "00:00"} <= set(texts(a, monkeypatch))
    run(a, 42000)
    assert {"1 min timer", "00:42"} <= set(texts(a, monkeypatch))


def test_star_on_the_alarm_counts_on(app):
    a = app
    a.settings.set("vibro", 1)
    fire(a)
    run(a, 5000)
    pressed = a.mono()
    a.hal.press(B.BACK, hold=60)
    run(a, 300)
    t = a.timer
    assert a.overlay is None and t.state == tm.RUN and t.total == 2 * MIN and not a.hal.vib
    assert 0 <= t.end - MIN - pressed <= 30             # a minute from the press, added only once
    run(a, MIN)
    assert isinstance(a.overlay, A.Alarm) and t.total == 2 * MIN


@pytest.mark.parametrize("key", (B.UP, B.DOWN, B.OK))
def test_other_keys_only_dismiss(app, key):
    a = app
    fire(a)
    tap(a, key)
    assert a.overlay is None and a.timer.state == tm.IDLE and a.idx == 2


def test_hint_shows_in_both_phases_and_in_the_frame(app):
    a = app
    fire(a)
    w, h = icons.size("plus1")
    for shown, ink in ((100, 1), (600, 0), (11000, 1)):
        now = a.overlay.t0 + shown
        a._compose(a.fb, now)
        got = [[get_pixel(a.buf, A.HINT_X + x, T.HINT_BACK_Y + y) == ink for x in range(w)]
               for y in range(h)]
        assert got == [[c == "#" for c in row] for row in icons.ART["plus1"]], shown


def test_restart_while_ringing_rings_again_from_the_real_end(app, monkeypatch):
    a = app
    fire(a)
    a.persist()
    a.hal.advance(20000)
    b = reboot(a)
    b.step()
    assert isinstance(b.overlay, A.Alarm) and "00:20" in texts(b, monkeypatch)
