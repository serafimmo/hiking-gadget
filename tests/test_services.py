import math

import pytest

from fakehal import FakeHal
from services import battery as bat
from services import timer as tm
from services.climate import Climate, dew_point10
from services.clock import Clock
from services.compass import Calibrator, Compass, cardinal, diff16
from services.stopwatch import Stopwatch


# --- stopwatch -----------------------------------------------------------------------------
def test_stopwatch_start_stop_lap():
    sw = Stopwatch()
    sw.toggle(1000)
    assert sw.lap(62230)
    sw.lap(124000)
    sw.toggle(130000)
    assert sw.elapsed(999999) == 129000
    assert sw.last_laps(5) == [(2, 61770), (1, 61230)]
    assert sw.current_lap(999999) == 129000 - 123000


def test_stopwatch_split_cap_keeps_numbering():
    sw = Stopwatch()
    sw.toggle(0)
    for i in range(1, 41):
        sw.lap(i * 1000)
    assert sw.laps == 40 and len(sw.splits) == 30
    assert sw.last_laps(2) == [(40, 1000), (39, 1000)]
    assert len(sw.last_laps(100)) == 29          # the oldest kept split has no predecessor


def test_stopwatch_dump_load():
    sw = Stopwatch()
    sw.toggle(10)
    sw.lap(500)
    sw2 = Stopwatch()
    sw2.load(sw.dump())
    assert sw2.elapsed(2010) == sw.elapsed(2010) == 2000
    sw2.load(["junk"])
    assert sw2.idle()


# --- timer ---------------------------------------------------------------------------------
def test_timer_cycle():
    t = tm.Timer(0)
    assert t.select_next() and t.idx == 1          # 3 min
    assert t.start(1000) and t.deadline() == 1000 + 180000
    assert not t.select_next()                     # locked while running
    assert t.pause(61000) and t.remaining(10 ** 9) == 120000
    assert t.start(100000) and t.end == 220000
    assert not t.tick(219999)
    assert t.tick(220000) and not t.tick(220001)    # fires exactly once
    assert t.ringing(220000 + tm.RING_MS - 1) and not t.ringing(220000 + tm.RING_MS)
    assert t.dismiss() and t.state == tm.IDLE


def test_timer_progress_and_restore():
    t = tm.Timer(2)
    t.start(0)
    assert t.progress_permille(150000) == 500
    t2 = tm.Timer()
    t2.load(t.dump())
    assert t2.state == tm.RUN and t2.end == 300000
    t2.load([99, 1, 0, 0, 0])                       # invalid preset index: ignored
    assert t2.idx == 2


# --- battery -------------------------------------------------------------------------------
def test_battery_curve_monotonic():
    prev = -1
    for mv in range(3300, 4300, 5):
        p = bat.percent(mv)
        assert 0 <= p <= 100 and p >= prev
        prev = p
    assert bat.percent(4200) == 100 and bat.percent(3400) == 0


def test_battery_filter_and_cutoff():
    b = bat.Battery()
    b.feed(3900)
    b.feed(3800)
    assert b.mv == 3875
    for _ in range(bat.CUTOFF_COUNT - 1):
        b.feed(3390)
    assert not b.cutoff()
    b.feed(3390)
    assert b.cutoff()
    b.feed(3700)
    assert not b.cutoff()


def test_battery_missing_or_failed_reading_never_cuts_off():
    b = bat.Battery()
    for mv in (None, 0, 120, bat.NO_BATT_MV - 1) * bat.CUTOFF_COUNT:
        b.feed(mv)
    assert b.mv == 0 and b.pct() is None and not b.cutoff() and not b.low()


# --- climate -------------------------------------------------------------------------------
def test_dew_point_reference_values():
    assert dew_point10(250, 600) == 167         # 25 C, 60 % -> 16.7 C
    assert dew_point10(0, 1000) == 0
    assert dew_point10(200, 0) is None


def test_climate_sampling_offset_and_heater():
    hal = FakeHal()
    c = Climate(hal.climate)
    assert c.poll(0, -15, 0)
    assert c.t10 == 219 and c.rh10 == 480
    assert not c.poll(1000, -15, 0)              # not due yet
    assert c.poll(5000, 0, 5)                    # heater armed for 5000 + 5 min
    assert c.poll(305000, 0, 5) is False and hal.climate.heats == 1   # heated: settling
    assert c.poll(335000, 0, 5)


def test_climate_sensor_error_keeps_last_value():
    hal = FakeHal()
    c = Climate(hal.climate)
    c.poll(0, 0, 0)
    hal.climate.fail = True
    assert not c.poll(5000, 0, 0)
    assert c.t10 == 234 and c.errors == 1
    assert c.fresh(30000) and not c.fresh(70000)


# --- compass -------------------------------------------------------------------------------
@pytest.mark.parametrize("deg", [0, 45, 90, 179, 271, 359])
def test_heading_from_vector(deg):
    c = Compass()
    x, y = 2000 * math.cos(math.radians(deg)), 2000 * math.sin(math.radians(deg))
    c.feed(int(round(x)), int(round(y)), 0, 0)
    assert abs(diff16(c.heading10 * 16 // 10, deg * 16)) <= 16


def test_declination_and_cardinal():
    c = Compass()
    c.feed(2000, 0, 0, 125)
    assert c.heading10 == 125
    assert cardinal(0) == "С" and cardinal(2700) == "З" and cardinal(3500) == "С"
    assert cardinal(1340) == "ЮВ"


def test_calibration_removes_offset():
    cal = Calibrator()
    off = (700, -400, 150)
    for k in range(360):
        a = math.radians(k)
        for zz in (-3000, 3000):
            cal.feed(int(3000 * math.cos(a)) + off[0], int(3000 * math.sin(a)) + off[1], zz + off[2])
    r = cal.result()
    assert all(abs(r[i] - off[i]) <= 2 for i in range(3))
    assert cal.progress() == 100
    c = Compass()
    c.set_cal(r)
    c.feed(off[0], 3000 + off[1], off[2], 0)
    assert abs(c.heading10 - 900) <= 2


def test_needle_moves_smoothly_and_wraps():
    c = Compass()
    c.feed(2000, -100, 0, 0)                        # ~357 deg
    c.animate(40)
    c.vx = c.vy = None
    c.feed(2000, 100, 0, 0)                         # ~3 deg: the short way is through north
    angles = [c.animate(40) for _ in range(60)]
    assert all(a is not None for a in angles)
    assert abs(diff16(angles[-1], c.heading10 * 16 // 10)) < 16
    assert all(abs(diff16(a, 0)) < 16 * 10 for a in angles)   # never swings the long way


# --- clock ---------------------------------------------------------------------------------
def test_clock_restores_checkpoint_after_power_loss(tmp_path):
    hal = FakeHal(wall_ms=1790000000000)
    c = Clock(hal, str(tmp_path / "clock.json"))
    c.boot()
    c.save()
    hal2 = FakeHal(wall_ms=5000)                    # RTC lost: 1970
    c2 = Clock(hal2, str(tmp_path / "clock.json"))
    c2.boot()
    assert c2.valid() and c2.approx and c2.utc() == 1790000000


def test_clock_learns_and_corrects_drift(tmp_path):
    hal = FakeHal(wall_ms=1790000000000)
    c = Clock(hal, str(tmp_path / "clock.json"))
    c.boot()
    c.set_utc_ms(1790000000000)
    span = 24 * 3600 * 1000
    hal.advance(span + 8640)                        # RTC runs 100 ppm fast
    jump = c.set_utc_ms(1790000000000 + span)
    assert jump == -8640 and c.ppm == 100
    hal.advance(span)
    fix = c.correct_drift()
    assert fix == -8640
