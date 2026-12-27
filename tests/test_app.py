"""The whole app on the fake HAL: wake rules, background services through sleep, bridge."""
import json

import pytest

import app as appmod
from core import buttons as B
from core import power as P
from fakehal import DeepSleep, FakeHal
from services import timer as tm
from ui.screens import overlays as O

WALL = 1796642825000          # 2026-12-07 11:27:05 UTC


def make(tmp_path, **kw):
    hal = FakeHal(wall_ms=WALL, **kw)
    return appmod.App(hal, root=str(tmp_path) + "/"), hal


def run(a, ms):
    """Run the main loop until `ms` of virtual time has passed."""
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


def test_boots_to_home_and_renders(tmp_path):
    a, hal = make(tmp_path)
    run(a, 100)
    assert a.idx == 0 and hal.frames >= 1 and hal.disp
    assert any(hal.last)


def test_navigation_wraps_both_ways(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    hal.press(B.DOWN)
    run(a, 400)
    assert a.idx == 1
    hal.press(B.UP)
    run(a, 400)
    hal.press(B.UP)
    run(a, 400)
    assert a.idx == appmod.SETTINGS


def test_screen_turns_off_and_first_press_only_wakes(tmp_path):
    a, hal = make(tmp_path)
    run(a, 21000)
    assert a.power.state == P.OFF and not hal.disp
    assert hal.light_sleeps                      # really slept, did not spin
    hal.press(B.DOWN)
    run(a, 300)
    assert a.power.state == P.ON and hal.disp
    assert a.idx == 0                            # the wake press did not navigate
    hal.press(B.DOWN)
    run(a, 300)
    assert a.idx == 1


def test_dim_before_off(tmp_path):
    a, hal = make(tmp_path)
    run(a, 16000)
    assert a.power.state == P.DIM and hal.contrast_v == appmod.DIM_CONTRAST


def test_stopwatch_runs_through_light_sleep(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    hal.press(B.DOWN)
    run(a, 300)
    hal.press(B.OK)                              # start
    run(a, 100)
    t_start = a.sw.t0
    run(a, 10 * 60000)                           # screen off, light sleep
    assert a.power.state == P.OFF and a.sw.running
    assert a.sw.elapsed(a.mono()) == a.mono() - t_start


def test_timer_fires_on_another_screen_with_display_off(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.go(2, a.mono())                            # timer page
    run(a, 400)
    hal.press(B.OK)                              # start 5 min
    run(a, 200)
    assert a.timer.state == tm.RUN
    a.go(-2, a.mono())                           # back to home
    run(a, 60000)
    assert a.power.state == P.OFF
    run(a, a.timer.end - a.mono() + 50)          # just past the deadline
    assert isinstance(a.overlay, O.Alarm) and a.power.state == P.ON and hal.disp
    fired = a.timer.fired
    assert abs(fired - a.timer.end) == 0
    hal.press(B.OK)                              # any key but '*' just stops the alarm
    run(a, 200)
    assert a.overlay is None and a.timer.state == tm.IDLE


def test_alarm_gives_up_after_a_minute(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.timer.idx = 0
    a.timer.start(a.mono())
    run(a, 60000 + tm.RING_MS + 1000)
    assert a.timer.state == tm.IDLE and a.overlay is None


def test_deep_sleep_keeps_services(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.sw.toggle(a.mono())
    a.timer.idx = 5                              # 60 min
    a.timer.start(a.mono())
    a.persist()
    with pytest.raises(DeepSleep) as e:
        run(a, 40 * 60000)
    assert e.value.keys and 0 < e.value.ms <= 60 * 60000
    elapsed_before = a.sw.elapsed(a.mono())
    # "reboot": same RTC memory, wall clock moved on while asleep
    hal.advance(5 * 60000)
    b = appmod.App(hal, root=str(tmp_path) + "/")
    assert b.sw.running and b.timer.state == tm.RUN
    assert b.sw.elapsed(b.mono()) == elapsed_before + 5 * 60000
    assert b.timer.deadline() == a.timer.deadline()


def test_low_battery_cuts_off_without_key_wake(tmp_path):
    a, hal = make(tmp_path)
    hal.mv = 3300
    with pytest.raises(DeepSleep) as e:
        run(a, 120000)
    assert e.value.keys is False and e.value.ms is None


def test_dev_mode_never_light_sleeps(tmp_path):
    a, hal = make(tmp_path)
    a.settings.set("dev", 1)
    run(a, 60000)
    assert a.power.state == P.OFF and not hal.light_sleeps
    assert all(not light for _, light in hal.naps)


def test_bridge_commands(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    hal.inq = "T1800000000\n!ping\n!tel\n!shot\n!bogus\n"
    run(a, 50)
    out = "".join(hal.out)
    assert a.clock.utc() // 10 == 180000000
    assert "!pong " + appmod.VERSION in out and "!err unknown" in out
    tel = [l for l in out.splitlines() if l.startswith("!tel ")][0]
    assert json.loads(tel[5:])["scr"] == 0
    shot = [l for l in out.splitlines() if l.startswith("!shot ")][0]
    assert len(shot) == 6 + 2048


def test_bridge_key_injection(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    hal.inq = "!key down 60\n"
    run(a, 400)
    assert a.idx == 1


def test_settings_list_edit_and_cancel(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.go(-1, a.mono())                           # settings page
    run(a, 400)
    for k in (B.OK,) + (B.DOWN,) * 4 + (B.OK, B.UP, B.OK):   # open, "screen off", edit, +1, keep
        hal.press(k)
        run(a, 300)
    assert a.settings.get("screen_s") == 30
    for k in (B.OK, B.UP, B.BACK):               # edit, +1, cancel
        hal.press(k)
        run(a, 300)
    assert a.settings.get("screen_s") == 30
    hal.press(B.BACK)
    run(a, 300)
    assert a.screens[appmod.SETTINGS].mode == 0
    assert json.load(open(str(tmp_path / "settings.json")))["screen_s"] == 30


def test_splash_and_messages_close_themselves(tmp_path):
    a, hal = make(tmp_path)
    a.open_overlay(O.Splash(a, a.mono()))
    run(a, 1500)
    assert a.overlay is None
    a.open_overlay(O.Message(a, a.mono(), "WI-FI", ["ok"], 500))
    run(a, 1500)
    assert a.overlay is None


def test_key_held_through_boot_does_not_act(tmp_path):
    hal = FakeHal(wall_ms=WALL)
    hal.keymask = B.DOWN                         # the press that woke it from deep sleep
    a = appmod.App(hal, root=str(tmp_path) + "/")
    run(a, 1500)
    assert a.idx == 0
    hal.keymask = 0
    run(a, 100)
    hal.press(B.DOWN)
    run(a, 400)
    assert a.idx == 1


def test_on_usb_power_it_never_light_sleeps(tmp_path):
    a, hal = make(tmp_path)
    hal.mv = 5150                                # on USB the pin reads VBUS: must stay up
    run(a, 60000)
    assert a.power.state == P.OFF and not hal.light_sleeps
    assert all(not light for _, light in hal.naps)


def test_no_battery_reading_never_cuts_off(tmp_path):
    a, hal = make(tmp_path)
    hal.mv = None                                # ADC failed / USB only, no cell
    run(a, 120000)
    assert not a.battery.cutoff() and a.overlay is None


def test_magnetometer_falling_off_shows_no_sensor(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.go(3, a.mono())                            # compass page
    run(a, 1000)
    assert a.compass.heading10 is not None
    hal.mag.fail = True
    run(a, 500)
    assert not a.mag_ok and hal.frames > 0


def test_persist_stores_the_wake_deadline(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    a.timer.idx = 1                              # 3 min
    a.timer.start(a.mono())
    a.persist()
    d = json.loads(hal.rtc.decode())
    assert abs(d["wd"] - (hal.wall + 3 * 60000)) <= 1 and d["off"] is False


def test_bridge_wifi_takes_json(tmp_path):
    a, hal = make(tmp_path)
    run(a, 50)
    hal.inq = '!wifi {"ssid": "My Home", "pw": "p w"}\n!wifi nope\n'
    run(a, 50)
    out = "".join(hal.out)
    assert hal.wifi == ("My Home", "p w")
    assert "!ok wifi" in out and out.count("!err") == 1


def test_missing_sensors_do_not_crash(tmp_path):
    a, hal = make(tmp_path, climate=False, mag=False)
    run(a, 50)
    for _ in range(appmod.PAGES):
        hal.press(B.DOWN)
        run(a, 400)
    assert a.idx == 0 and hal.frames > 5
