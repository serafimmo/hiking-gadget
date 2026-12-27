import datetime as dt

import pytest

from core import timeutil as tu
from core import zones


def utc(y, m, d, hh=0, mm=0, ss=0):
    return int(dt.datetime(y, m, d, hh, mm, ss, tzinfo=dt.timezone.utc).timestamp())


def test_civil_roundtrip_against_datetime():
    day = dt.date(1969, 12, 1)
    for _ in range(0, 40000, 7):
        z = (day - dt.date(1970, 1, 1)).days
        assert tu.days_from_civil(day.year, day.month, day.day) == z
        assert tu.civil_from_days(z) == (day.year, day.month, day.day)
        assert tu.weekday(z) == day.weekday()
        day += dt.timedelta(days=7)


def test_leap_days():
    assert tu.civil_from_days(tu.days_from_civil(2028, 2, 29)) == (2028, 2, 29)
    assert tu.days_from_civil(2100, 3, 1) - tu.days_from_civil(2100, 2, 28) == 1


def test_moscow_local_time():
    z = zones.find("msk")
    f = tu.local_fields(utc(2026, 12, 7, 11, 27, 5), z)
    assert f == (2026, 12, 7, 14, 27, 5, 0)     # Monday


def test_date_rollover_in_far_east():
    z = zones.find("pkc")                        # UTC+12
    f = tu.local_fields(utc(2026, 12, 31, 13, 0), z)
    assert f[:4] == (2027, 1, 1, 1)


@pytest.mark.parametrize("t,expected", [
    (utc(2026, 3, 29, 0, 59, 59), 60),           # Berlin, before EU switch (01:00 UTC)
    (utc(2026, 3, 29, 1, 0, 0), 120),
    (utc(2026, 10, 25, 0, 59, 59), 120),
    (utc(2026, 10, 25, 1, 0, 0), 60),
])
def test_eu_dst(t, expected):
    assert tu.utc_offset(t, zones.find("ber")) == expected * 60


@pytest.mark.parametrize("t,expected", [
    (utc(2026, 3, 8, 6, 59, 59), -300),          # New York: 2nd Sunday of March 02:00 EST
    (utc(2026, 3, 8, 7, 0, 0), -240),
    (utc(2026, 11, 1, 5, 59, 59), -240),         # 1st Sunday of November 02:00 EDT
    (utc(2026, 11, 1, 6, 0, 0), -300),
])
def test_us_dst(t, expected):
    assert tu.utc_offset(t, zones.find("nyc")) == expected * 60


def test_russian_zones_have_no_dst():
    for z in zones.ZONES[:zones.index("utc")]:
        assert z[4] == tu.DST_NONE
    assert tu.utc_offset(utc(2026, 7, 1), zones.find("msk")) == 3 * 3600


def test_unknown_zone_falls_back_to_moscow():
    assert zones.find("nope")[0] == "msk"


def test_fmt_hms():
    assert tu.fmt_hms(342370) == ("05:42", "37")
    assert tu.fmt_hms(4335000) == ("1:12:15", "")
    assert tu.fmt_hms(-5) == ("00:00", "00")


def test_validity():
    assert not tu.is_valid(0)
    assert tu.is_valid(utc(2026, 6, 1))
