"""Motion at the system level: overlay sheets, the contrast ramp, splash, power off, the
calibration bars. Every animation lands exactly on its designed (motion-disabled) frame,
ends on time, hands the loop back to its idle pace, and never holds up a key."""
import pytest

import app as appmod
import render
from core import buttons as B
from core import power as P
from fakehal import DeepSleep
from services import timer as tm
from ui import motion as M
from ui.i18n import tr
from ui.screens import overlays as O
from ui.screens import settings as S

LONGEST = M.SLOW + 2 * M.FRAME_MS


def make(tmp_path):
    a = render.make_app(str(tmp_path))
    a.hal.contrasts = []
    set_c = a.hal.contrast

    def rec(v):
        a.hal.contrasts.append(v)
        set_c(v)
    a.hal.contrast = rec
    return a


def run(a, ms, frames=None):
    """Main loop for ms of virtual time; optionally collect every frame shown."""
    end = a.hal.t + ms
    while a.hal.t < end:
        n, t = a.hal.frames, a.hal.t                # a step draws first, then sleeps
        a.step()
        if frames is not None and a.hal.frames != n:
            frames.append((t, a.hal.last))


def lit(buf, x, y):
    return (buf[(y >> 3) * 128 + x] >> (y & 7)) & 1


def at_rest(a):
    """What the design sheets draw for the current state (every animation at its end)."""
    a.trans = None
    a._grab = False
    render.resting_render(a, a.mono())
    return bytes(a.buf)


def settings_item(a, name):
    now = a.mono()
    a.screens[a.idx].leave(now)
    a.idx = appmod.SETTINGS
    s = a.screens[appmod.SETTINGS]
    s.enter(now)
    s.mode = S.LIST
    s.sel = [i for i, it in enumerate(S.ITEMS) if it[1] == name][0]
    s.first = max(0, min(s.sel - 1, len(S.ITEMS) - S.ROWS))
    a.redraw = True
    run(a, 50)
    return s


def open_from_settings(a, name):
    s = settings_item(a, name)
    a.hal.press(B.OK, hold=40)
    run(a, 40 + M.FRAME_MS)
    return s


def assert_gutter_dark(frames, what):
    for t, buf in frames:
        assert not any(lit(buf, x, y) for x in (120, 121) for y in range(64)), (what, t)
        assert not any(lit(buf, x, 63) for x in range(128)), (what, t)


# --- overlay sheets --------------------------------------------------------------------------
@pytest.mark.parametrize("name, kind", [("info", O.Info), ("off", O.PowerOff),
                                        ("calibrate", O.Calibrate), ("ntp", O.Message)])
def test_sheet_lands_on_the_resting_frame_and_goes_idle(tmp_path, name, kind):
    a = make(tmp_path)
    if name == "ntp":
        a.hal.ntp_ms = None                      # Wi-Fi fails at once: the result card stays
    open_from_settings(a, name)
    assert isinstance(a.overlay, kind)
    run(a, O.IN_MS + 2 * M.FRAME_MS + (M.FAST if name == "ntp" else 0))
    assert a.trans is None
    a.render(a.mono())
    live = bytes(a.buf)
    assert live == at_rest(a)
    if kind in (O.Info, O.PowerOff):             # nothing moves: back to sleeping until a key
        a.render(a.mono())
        assert a.next_frame - a.mono() == 3600000
        run(a, 300)
        assert a.hal.naps[-1][1] is True         # light sleep again


def test_sheet_slides_up_over_the_screen_and_back_down(tmp_path):
    a = make(tmp_path)
    settings_item(a, "info")
    under = bytes(a.hal.last)
    frames = []
    a.hal.press(B.OK, hold=40)
    run(a, 40 + O.IN_MS + 3 * M.FRAME_MS, frames)
    mid = [b for t, b in frames if b != under and b != frames[-1][1]]
    assert len(mid) >= 4                         # really moved, frame by frame
    assert all(b[:128] == under[:128] for b in mid[:2])   # the screen stays put under the sheet
    assert_gutter_dark(frames, "in")
    sheet = frames[-1][1]
    frames = []
    a.hal.press(B.BACK, hold=40)
    run(a, 40 + O.OUT_MS + 3 * M.FRAME_MS, frames)
    assert a.overlay is None and a.trans is None
    assert frames[-1][1] == at_rest(a) and frames[-1][1] != sheet
    assert len(frames) >= 4
    assert_gutter_dark(frames, "out")


def test_close_during_slide_in_turns_the_sheet_back_from_where_it_is(tmp_path):
    a = make(tmp_path)
    open_from_settings(a, "off")
    a.hal.press(B.BACK, hold=40)
    run(a, 40 + 1)
    assert a.overlay is None                     # the key acted at once
    t0, kind, y0 = a.trans
    assert kind == O.SHEET_OUT and 0 < y0 < 64   # down from where it was, not from the top
    assert O.sheet_y(t0 + O.OUT_MS // 2, a.trans) > y0   # and it goes down from there
    run(a, O.OUT_MS + 2 * M.FRAME_MS)
    assert a.trans is None


def test_confirm_during_slide_in_lands_the_sheet_and_acts(tmp_path):
    a = make(tmp_path)
    open_from_settings(a, "off")
    a.hal.press(B.OK, hold=40)
    run(a, 40 + 1)
    assert a.trans is None and a.overlay.off_t0 is not None


def test_key_during_slide_out_acts_on_the_screen_at_once(tmp_path):
    a = make(tmp_path)
    s = open_from_settings(a, "info")
    run(a, O.IN_MS + 50)
    sel = s.sel
    a.hal.press(B.BACK, hold=40)
    run(a, 40 + 1)
    assert a.trans and a.trans[1] == O.SHEET_OUT
    a.hal.press(B.DOWN, hold=40)
    run(a, 2)
    assert s.sel == (sel + 1) % len(S.ITEMS) and a.trans is None
    run(a, M.SLOW + 2 * M.FRAME_MS)
    assert a.hal.last == at_rest(a)              # the moved selection, no sheet left over


def test_alarm_and_low_battery_appear_at_once(tmp_path):
    a = make(tmp_path)
    run(a, 50)
    a.open_overlay(O.Alarm(a, a.mono()))
    assert a.trans is None
    a.dismiss_alarm(a.mono())
    assert a.trans is None and a.overlay is None
    a.open_overlay(O.LowBattery(a, a.mono()))
    assert a.trans is None


def test_motion_disabled_shows_the_overlay_at_once(tmp_path, monkeypatch):
    a = make(tmp_path)
    settings_item(a, "info")
    monkeypatch.setattr(M, "ENABLED", False)
    a.open_overlay(O.Info(a, a.mono()))
    a.render(a.mono())
    assert a.trans is None and bytes(a.buf) == at_rest(a)


def test_page_slide_frames_keep_the_gutter_dark(tmp_path):
    a = make(tmp_path)
    run(a, 50)
    frames = []
    a.hal.press(B.DOWN, hold=40)
    run(a, appmod.TRANS_MS + 3 * M.FRAME_MS, frames)
    assert a.trans is None and len(frames) >= 5
    assert_gutter_dark(frames, "page slide")


# --- contrast ------------------------------------------------------------------------------
def test_wake_ramps_contrast_up_evenly_without_delaying_the_frame(tmp_path):
    a = make(tmp_path)
    run(a, 21000)
    assert a.power.state == P.OFF
    a.hal.contrasts.clear()
    frames = a.hal.frames
    a.hal.press(B.DOWN)
    a.step()                                     # the wake press itself
    assert a.hal.frames == frames + 1 and a.hal.disp     # first frame at once
    run(a, M.BASE + 50)
    c = a.hal.contrasts
    level = appmod.CONTRAST[a.settings.get("bright")]
    assert c[0] == 0 and c[-1] == level and len(c) >= 5
    assert all(y >= x for x, y in zip(c, c[1:]))
    assert not a.light.active()


def test_dim_ramps_down_slowly_and_ends_at_the_dim_level(tmp_path):
    a = make(tmp_path)
    run(a, 14900)
    a.hal.contrasts.clear()
    run(a, 100 + M.SLOW + 50)
    c = a.hal.contrasts
    assert a.power.state == P.DIM and c[-1] == appmod.DIM_CONTRAST and len(c) >= 5
    assert all(y <= x for x, y in zip(c, c[1:]))
    run(a, 1000)
    assert a.hal.naps[-1][1] is True             # light sleep is back after the ramp


def test_new_brightness_ramps_from_the_current_level(tmp_path):
    a = make(tmp_path)
    run(a, 300)
    a.hal.contrasts.clear()
    a.settings.set("bright", 3)
    a.settings_changed(False)
    run(a, M.BASE + 50)
    c = a.hal.contrasts
    assert c[0] >= appmod.CONTRAST[2] and c[-1] == appmod.CONTRAST[3]
    assert all(y >= x for x, y in zip(c, c[1:]))


def test_alarm_wakes_the_panel_at_full_contrast_at_once(tmp_path):
    a = make(tmp_path)
    a.timer.idx = 0
    a.timer.start(a.mono())
    run(a, 30000)
    assert a.power.state == P.OFF
    a.hal.contrasts.clear()
    run(a, a.timer.end - a.mono() + 30)
    assert isinstance(a.overlay, O.Alarm)
    assert a.hal.contrasts == [appmod.CONTRAST[a.settings.get("bright")]]


# --- keys that close an overlay on the press must not leak to the screen below -----------------
def test_dismissing_the_alarm_with_hash_does_not_restart_the_timer(tmp_path):
    a = make(tmp_path)
    run(a, 50)
    a.go(2, a.mono())                            # timer page: '#' there starts the timer
    run(a, 400)
    a.timer.idx = 0
    a.timer.start(a.mono())
    run(a, a.timer.end - a.mono() + 50)
    assert isinstance(a.overlay, O.Alarm)
    a.hal.press(B.OK)
    run(a, 300)
    assert a.overlay is None and a.timer.state == tm.IDLE


def test_a_key_during_the_splash_only_skips_it(tmp_path):
    a = make(tmp_path)
    a.open_overlay(O.Splash(a, a.mono()))
    run(a, 200)
    a.hal.press(B.BACK)                          # on the clock '*' would switch the screen off
    run(a, 300)
    assert a.overlay is None and a.power.state == P.ON and a.hal.disp


# --- splash ----------------------------------------------------------------------------------
def test_splash_intro_rises_and_lands_on_the_designed_picture(tmp_path):
    a = make(tmp_path)
    t0 = a.mono()
    a.open_overlay(O.Splash(a, t0))
    frames = []
    while a.next_frame < t0 + O.Splash.MS and a.hal.t < t0 + O.Splash.MS:
        n, t = a.hal.frames, a.hal.t
        a.step()
        if a.hal.frames != n:
            frames.append((t, a.hal.last))
    assert a.next_frame >= t0 + O.Splash.MS      # resting: no frames until it leaves
    assert frames[-1][0] <= t0 + O.SUN_AT + M.BASE + M.FRAME_MS
    tops = [min([y for y in range(48) if any(lit(b, x, y) for x in range(128))] or [99])
            for _, b in frames]
    assert tops[0] > 30                          # starts below its base line
    assert all(y >= z for y, z in zip(tops, tops[1:]))   # the picture only rises
    assert len(set(b for _, b in frames)) >= 8
    assert frames[-1][1] == at_rest(a)
    assert_gutter_dark(frames, "splash")
    run(a, O.Splash.MS)
    assert a.overlay is None


# --- power off -------------------------------------------------------------------------------
def test_power_off_collapses_then_powers_down(tmp_path):
    a = make(tmp_path)
    open_from_settings(a, "off")
    run(a, O.IN_MS + 50)
    frames = []
    a.hal.press(B.OK, hold=20)
    t_press = a.hal.t + 20
    with pytest.raises(DeepSleep) as e:
        run(a, 2000, frames)
    assert e.value.hold_ok and a.off                     # switched off: only '#' wakes it
    took = a.hal.t - t_press
    assert M.SLOW <= took <= M.SLOW + 3 * M.FRAME_MS     # played the collapse, then slept
    ink = [sum(bin(v).count("1") for v in b) for t, b in frames if t >= t_press]
    assert len(ink) >= 6 and ink[-1] <= 1
    assert_gutter_dark(frames, "power off")


def test_power_off_cancel_and_impatient_key(tmp_path):
    a = make(tmp_path)
    open_from_settings(a, "off")
    run(a, O.IN_MS + 50)
    a.hal.press(B.BACK, hold=20)
    run(a, 400)
    assert a.overlay is None                     # cancelled, no sleep
    open_from_settings(a, "off")
    run(a, O.IN_MS + 50)
    a.hal.press(B.OK, hold=20)
    run(a, 60)
    a.hal.press(B.UP, hold=20)                   # any key during the collapse: off at once
    with pytest.raises(DeepSleep):
        run(a, 5)


# --- calibration and messages ----------------------------------------------------------------
def test_calibration_bars_glide_to_new_spans(tmp_path):
    a = make(tmp_path)
    ov = O.Calibrate(a, a.mono())
    a.overlay = ov
    now = a.mono()
    assert not ov.feed(-3000, 0, 0, now)         # one sample: no span yet, nothing moves
    assert ov.feed(3000, 0, 0, now)              # x span 6000: the bar heads for full
    a0, b, t0 = ov.bars[0]
    assert b == 1000 and t0 == now
    assert ov.interval(now) == M.FRAME_MS
    mid = M.tween(now + M.FAST // 2, t0, M.FAST, a0, b)
    assert a0 < mid < b
    assert M.tween(now + M.FAST, t0, M.FAST, a0, b) == b
    assert ov.interval(now + M.FAST) == 100      # settled: back to the idle pace
    assert not ov.feed(0, 0, 0, now + M.FAST)    # nothing new: nothing moves


def test_calibration_done_arrives_once_and_lands_on_the_resting_frame(tmp_path):
    a = make(tmp_path)
    run(a, 50)
    a.go(3, a.mono())
    run(a, 400)
    a.open_calibration(a.mono())
    t0 = a.hal.t
    vals = {}

    def sweep(t):
        k = (t - t0) // 40 % 4
        return [(-4000, -4000, -4000), (4000, 4000, 4000), (0, 0, 0), (0, 0, 0)][k]
    while a.hal.t - t0 < 8000 and a.overlay.done_t0 is None:
        v = sweep(a.hal.t)
        a.hal.mag.read = lambda v=v: v
        a.step()
    ov = a.overlay
    assert ov.done_t0 is not None
    vals["done"] = ov.done_t0
    frames = []
    run(a, M.BASE + 3 * M.FRAME_MS, frames)
    assert ov.done_t0 == vals["done"]
    assert len(set(b for _, b in frames)) >= 4   # the push really moves
    a.render(a.mono())
    assert bytes(a.buf) == at_rest(a)
    assert_gutter_dark(frames, "calibration")


def test_message_icon_draws_itself_after_the_card_lands(tmp_path):
    a = make(tmp_path)
    a.mag_ok = False
    settings_item(a, "calibrate")
    a.hal.press(B.OK, hold=40)
    run(a, 41)
    ov = a.overlay
    assert isinstance(ov, O.Message) and ov.shown == ov.t0 + O.IN_MS
    run(a, O.IN_MS + M.FAST + 2 * M.FRAME_MS)
    assert not ov.moving(a.mono()) and ov.interval(a.mono()) == 200
    a.render(a.mono())
    assert bytes(a.buf) == at_rest(a)


def test_wifi_sync_lets_the_card_land_before_the_radio_blocks(tmp_path):
    a = make(tmp_path)
    settings_item(a, "ntp")
    seen = {}

    def wifi_time():
        seen["frame"] = a.hal.last
        seen["overlay"] = a.overlay
        return None
    a.hal.wifi_time = wifi_time
    a.hal.press(B.OK, hold=40)
    run(a, 41)
    ov = seen["overlay"]
    assert ov.lines == [tr("connecting")]
    a.overlay = ov
    assert seen["frame"] == at_rest(a)           # card in place, icon drawn
