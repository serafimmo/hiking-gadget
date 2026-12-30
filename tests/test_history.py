"""24-hour climate history: slots, gaps, the file, and sampling by the sleeping gadget."""
import os

import pytest

import app as appmod
from core import buttons as B
from core import power as P
from fakehal import DeepSleep, FakeHal
from services import history as H
from services.history import HUM, SLOT_MS, SLOTS, TEMP, History

WALL = 1796642825000


def path(tmp_path):
    return str(tmp_path / "climate.bin")


def make(tmp_path, hal=None, **kw):
    hal = hal or FakeHal(wall_ms=WALL, **kw)
    return appmod.App(hal, root=str(tmp_path) + "/"), hal


def run(a, ms):
    end = a.hal.t + ms
    while a.hal.t < end:
        a.step()


def series(h, now, kind=TEMP):
    end = now // SLOT_MS
    return [h.get(kind, s) for s in range(end - SLOTS + 1, end + 1)]


# --- the ring --------------------------------------------------------------------------------
def test_newest_reading_of_a_slot_stays_and_gaps_are_gaps(tmp_path):
    h = History(path(tmp_path), 0)
    h.add(1000, 200, 455)
    h.add(6000, -123, 1000)
    h.add(3 * SLOT_MS, 210, 444)
    assert [h.get(TEMP, s) for s in range(5)] == [-123, None, None, 210, None]
    assert [h.get(HUM, s) for s in range(5)] == [100, None, None, 44, None]
    assert h.span(TEMP, 3 * SLOT_MS) == (-123, 0, 210, 3, 2)


def test_samples_leave_after_24_hours(tmp_path):
    h = History(path(tmp_path), 0)
    for i in range(300):
        h.add(i * SLOT_MS, i, 500)
    assert series(h, 299 * SLOT_MS) == list(range(156, 300))
    h.add(400 * SLOT_MS, 7, 500)
    assert series(h, 400 * SLOT_MS) == list(range(257, 300)) + [None] * 100 + [7]
    h.add(100000 * SLOT_MS, 8, 500)
    assert series(h, 100000 * SLOT_MS) == [None] * 143 + [8]
    assert h.span(TEMP, 200000 * SLOT_MS) is None


def test_same_value_is_not_a_change(tmp_path):
    h = History(path(tmp_path), 0)
    h.add(0, 200, 500)
    rev = h.rev
    h.add(5000, 200, 504)               # still 50 %
    assert h.rev == rev
    h.add(9000, 201, 504)
    assert h.rev == rev + 1


# --- the file --------------------------------------------------------------------------------
def saved(tmp_path):
    h = History(path(tmp_path), 0)
    for i in range(10):
        h.add(i * SLOT_MS, -50 + i, 500 + 10 * i)
    assert h.save() and not h.save()                    # only when something changed
    assert os.listdir(str(tmp_path)) == ["climate.bin"]
    return h


def test_file_round_trip_with_the_sleep_as_a_gap(tmp_path):
    h = saved(tmp_path)
    now = 30 * SLOT_MS
    g = History(path(tmp_path), now)
    assert series(g, now) == series(h, now)
    g.add(now, 5, 500)
    assert g.get(TEMP, 9) == -41 and g.get(TEMP, 10) is None and g.get(TEMP, 30) == 5


def test_cold_start_deletes_the_old_day(tmp_path):
    saved(tmp_path)
    assert History(path(tmp_path), None).last is None
    assert not os.path.exists(path(tmp_path))           # a later restart must not find it


@pytest.mark.parametrize("damage", ("missing", "empty", "short", "long", "zeros", "ones", "bit", "swap",
                                    "future"))
def test_damaged_file_means_an_empty_history(tmp_path, damage):
    saved(tmp_path)
    p = path(tmp_path)
    b = bytearray(open(p, "rb").read())
    now = 20 * SLOT_MS
    if damage == "missing":
        os.remove(p)
    elif damage == "future":
        now = 5 * SLOT_MS                               # the file is ahead of the clock
    else:
        if damage == "bit":
            b[40] ^= 4
        if damage == "swap":
            b[7], b[8] = b[8], b[7]
        b = {"empty": b"", "short": b[:-1], "long": b + b"x", "zeros": bytes(len(b)),
             "ones": b"\xff" * len(b)}.get(damage, b)
        open(p, "wb").write(b)
    h = History(p, now)
    assert h.last is None and h.span(TEMP, now) is None
    h.add(now, 1, 1)
    assert h.save()


def test_a_full_flash_does_not_stop_the_sleep(tmp_path):
    h = History(str(tmp_path / "no" / "dir.bin"), 0)
    h.add(0, 1, 1)
    assert h.save() is False


# --- in the app --------------------------------------------------------------------------------
def test_sleeping_gadget_samples_every_slot_in_the_dark(tmp_path):
    a, hal = make(tmp_path)
    a.settings.set("deep_min", 0)
    a.settings.set("heat_min", 5)
    run(a, 25000)
    assert a.power.state == P.OFF
    reads, frames, heats = hal.climate.reads, hal.frames, hal.climate.heats
    for i in range(1, 13):
        hal.climate.t_mc = 20000 + 100 * i
        run(a, SLOT_MS)
    assert hal.climate.reads - reads == 12              # one reading a slot, no more
    assert hal.frames == frames and hal.climate.heats == heats and not hal.disp
    assert len(hal.light_sleeps) <= 14                  # and no extra wake-ups for it
    got = [a.history.get(TEMP, s) for s in range(a.history.last + 1)]
    assert None not in got and len(got) == 13 and got[-1] == 212


def test_a_day_asleep_has_no_holes(tmp_path):
    a, hal = make(tmp_path)
    a.settings.set("deep_min", 0)
    real = hal.light_sleep
    hal.light_sleep = lambda ms: (real(ms), hal.advance(37))        # waking takes a moment
    run(a, 24 * 3600000)
    assert None not in series(a.history, a.mono() - SLOT_MS)[1:]


def test_usb_power_samples_too_and_a_dead_sensor_is_asked_once(tmp_path):
    a, hal = make(tmp_path)
    hal.mv = 5000
    run(a, 30000)
    assert a.power.state == P.OFF
    n = hal.climate.reads
    run(a, 3 * SLOT_MS)
    assert hal.climate.reads - n == 3 and not hal.light_sleeps
    hal.climate.fail = True
    calls = []
    real = hal.climate.read
    hal.climate.read = lambda: (calls.append(1), real())
    run(a, 2 * SLOT_MS)
    assert len(calls) == 2


def test_clock_sync_moves_nothing(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    a.history.add(a.mono(), 100, 500)
    before = series(a.history, a.mono())
    a.clock.set_utc_ms(WALL + 5 * 3600000)
    assert series(a.history, a.mono()) == before


def test_offset_moves_the_whole_day_not_the_record(tmp_path):
    a, hal = make(tmp_path)
    a.settings.set("t_off", -15)
    run(a, 1000)
    assert a.climate.t10 == 219 and a.history.get(TEMP, 0) == 234


def test_deep_sleep_restart_and_cold_start(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    assert not os.path.exists(path(tmp_path))
    with pytest.raises(DeepSleep):
        run(a, 60 * 60000)
    last = a.history.last
    assert os.path.exists(path(tmp_path)) and len(hal.rtc) < 1000
    hal.advance(5 * 3600000)
    b, _ = make(tmp_path, hal)                          # woken: same RTC memory
    run(b, 1000)
    now = b.mono() // SLOT_MS
    assert now - last >= 29
    assert b.history.get(TEMP, last) == 234 and b.history.get(TEMP, now) == 234
    assert all(b.history.get(TEMP, s) is None for s in range(last + 1, now))
    hal.rtc = b""                                       # the battery was out
    c, _ = make(tmp_path, hal)
    assert c.history.last is None and not os.path.exists(path(tmp_path))


def test_turning_off_saves(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    with pytest.raises(DeepSleep):
        a.power_down(a.mono(), manual=True)
    assert History(path(tmp_path), a.mono()).get(TEMP, 0) == 234
    assert H.SIZE == os.path.getsize(path(tmp_path))


# --- deep sleep: a wake-up for every slot -----------------------------------------------------------
def nap(a, limit=60 * 60000):
    """Run until the app goes into deep sleep; how it wants to be woken."""
    with pytest.raises(DeepSleep) as e:
        run(a, limit)
    return e.value


def quiet_boot(tmp_path, hal):
    """main.py after a timer wake-up."""
    return appmod.App(hal, root=str(tmp_path) + "/", quiet=True)


def test_deep_sleep_wakes_in_the_dark_for_every_slot(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    e = nap(a)
    first, frames = a.history.last, hal.frames
    for i in range(12):
        assert e.keys and 0 < e.ms <= SLOT_MS + 1000
        hal.advance(e.ms)
        hal.climate.t_mc = 20000 + 100 * i
        reads, t = hal.climate.reads, hal.t
        a = quiet_boot(tmp_path, hal)
        e = nap(a)
        assert hal.t - t <= 1000 and hal.climate.reads == reads + 1     # one reading, asleep at once
    assert hal.frames == frames and not hal.disp and not a.mag_ok * a._mag_on
    b, _ = make(tmp_path, hal)                                          # a key: the graph is whole
    run(b, 1000)
    got = [b.history.get(TEMP, s) for s in range(first, b.history.last + 1)]
    assert None not in got and len(got) >= 13


@pytest.mark.parametrize("case", ("off", "low", "no sensor"))
def test_no_wake_ups_when_there_is_nothing_to_gain(tmp_path, case):
    a, hal = make(tmp_path)
    run(a, 1000)
    if case == "no sensor":
        a.climate.sensor = None
    elif case == "low":
        a.battery.low_count = 1                 # an empty battery is kept for the user
    with pytest.raises(DeepSleep) as e:
        a.power_down(a.mono(), manual=case == "off")
    assert e.value.ms is None and e.value.keys


def test_quiet_wake_stops_at_a_low_battery(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    hal.advance(nap(a).ms)
    hal.mv = 3300
    e = nap(quiet_boot(tmp_path, hal))
    assert e.ms is None and e.keys


def test_timer_rings_after_quiet_wakes(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    a.timer.idx = 5                             # 60 min, deep sleep comes after 30
    a.timer.start(a.mono())
    end = a.timer.deadline()
    for _ in range(10):
        try:
            run(a, end - a.mono() + 500)
            break
        except DeepSleep as e:
            hal.advance(e.ms)
            a = quiet_boot(tmp_path, hal)
    assert a.timer.ringing(a.mono()) and hal.disp and abs(a.mono() - end - 500) <= 60


def test_key_during_a_quiet_wake_lights_the_screen(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    hal.advance(nap(a).ms)
    a = quiet_boot(tmp_path, hal)
    hal.press(B.OK)
    run(a, 500)
    assert hal.disp and a.power.state == P.ON and a.screens[0].view == 0


def test_learned_drift_is_applied_over_deep_sleep(tmp_path):
    a, hal = make(tmp_path)
    run(a, 1000)
    a.clock.ppm = 1000                          # the RTC runs fast by 3.6 s an hour
    nap(a)
    w = hal.wall
    hal.advance(10 * 3600000)
    b, _ = make(tmp_path, hal)
    run(b, 1000)
    assert abs(w + 10 * 3600000 - hal.wall - 36000) <= 1500
