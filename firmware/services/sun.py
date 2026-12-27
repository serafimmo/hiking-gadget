# Sun and moon for the Sun page and the compass.
# Floats are 32 bit on the gadget: a Unix time or a Julian date would lose minutes in one. So
# every angle that grows with time is reduced to one turn in integers (1e-7 degree) and only
# then becomes a float. Sources: Astronomical Almanac low-precision sun (0.01 degree until
# 2050), J. Meeus "Astronomical Algorithms" ch. 48 for the elongation of the moon.
import math

from core import timeutil

NORMAL = 0
POLAR_DAY = 1           # the sun does not set
POLAR_NIGHT = 2         # the sun does not rise

J2000 = 946728000       # 2000-01-01 12:00 UTC
DAY_S = 86400
TURN = 3600000000       # 360 degrees in 1e-7 degree
RAD = 0.017453293
E7_RAD = 1.7453293e-9   # 1e-7 degree in radians
SIN_ECL, COS_ECL = 0.39772, 0.91751     # obliquity 23.436, moves 0.01 degree in 80 years
SIN_H0 = -0.014538      # sin(-0.833): refraction and the radius of the sun at rise and set
MAX_LAT = 8990          # at the pole itself the azimuth and the hour angle do not exist
SYNODIC10 = 295         # tenths of a day from new moon to new moon


def _angle(s, a0, rate):
    """a0 + rate * days since J2000 as 0..TURN, both in 1e-7 degree, s in seconds."""
    return (a0 + rate * s // DAY_S) % TURN


def _signed(a):
    return (a + TURN // 2) % TURN - TURN // 2


def _sun(utc_s, lon100):
    """(sine and cosine of the declination, hour angle -TURN/2..TURN/2) at a longitude."""
    s = utc_s - J2000
    mean = _angle(s, 2804600000, 9856474)
    g = _angle(s, 3575280000, 9856003) * E7_RAD
    lam = mean * E7_RAD + (1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) * RAD
    sl = math.sin(lam)
    ra = int(math.atan2(COS_ECL * sl, math.cos(lam)) / E7_RAD)
    sd = SIN_ECL * sl
    # sidereal angle = mean longitude + time since noon as an angle (s counts from a noon)
    turn = (s % DAY_S) * TURN // DAY_S
    return sd, math.sqrt(1.0 - sd * sd), _signed(mean + turn + lon100 * 100000 - ra)


def _lat(lat100):
    a = max(-MAX_LAT, min(MAX_LAT, lat100)) * RAD / 100
    return math.sin(a), math.cos(a)


def position(utc_s, lat100, lon100):
    """(azimuth x10 clockwise from true north, elevation x10) of the centre of the sun.
    Geometric: refraction is not included (it lifts the sun 0.5 degree at the horizon, less
    than 0.1 above 10 degrees). lat / lon in 1/100 degree, north and east positive."""
    sd, cd, h = _sun(utc_s, lon100)
    sp, cp = _lat(lat100)
    h *= E7_RAD
    ch = math.cos(h)
    north = sd * cp - cd * ch * sp
    east = -cd * math.sin(h)
    up = sd * sp + cd * ch * cp
    az = math.atan2(east, north) / RAD
    el = math.atan2(up, math.sqrt(north * north + east * east)) / RAD
    return int(math.floor(az * 10 + 0.5)) % 3600, int(math.floor(el * 10 + 0.5))


def _seconds(h):
    """An hour angle (1e-7 degree) as seconds of time."""
    return h * DAY_S // TURN


def _minute(utc_s):
    return (utc_s + 30) // 60 * 60


def noon(near_s, lon100):
    """UTC seconds of the solar noon closest to a moment."""
    t = near_s
    for _ in range(3):
        t -= _seconds(_sun(t, lon100)[2])
    return t


def daylight(noon_s, lat100, lon100):
    """(kind, sunrise, noon, sunset) around a solar noon: UTC seconds on whole minutes,
    sunrise and sunset are None unless kind is NORMAL."""
    sp, cp = _lat(lat100)
    ends = []
    for side in (-1, 1):
        t = noon_s
        for i in range(4):
            sd, cd, h = _sun(t, lon100)
            c = (SIN_H0 - sp * sd) / (cp * cd)
            if i == 0 and not -1.0 < c < 1.0:
                return POLAR_DAY if c <= -1.0 else POLAR_NIGHT, None, _minute(noon_s), None
            half = int(math.acos(max(-1.0, min(1.0, c))) / E7_RAD)
            t += _seconds(_signed(side * half - h))
        ends.append(_minute(t))
    return NORMAL, ends[0], _minute(noon_s), ends[1]


def day_times(days, zone, lat100, lon100):
    """(kind, sunrise, noon, sunset) of a local date as minutes of the local day. days =
    timeutil.days_from_civil of the date, zone = a tuple from core/zones.py."""
    mid = days * DAY_S + DAY_S // 2
    k, r, n, s = daylight(noon(mid - timeutil.utc_offset(mid, zone), lon100), lat100, lon100)
    return k, minute_of_day(r, zone), minute_of_day(n, zone), minute_of_day(s, zone)


def minute_of_day(utc_s, zone):
    if utc_s is None:
        return None
    return (utc_s + timeutil.utc_offset(utc_s, zone)) % DAY_S // 60


def moon(utc_s):
    """(phase 0..7, lit percent, waxing, age in tenths of a day, elongation x10 from the sun).
    Phases: 0 new, 1 waxing crescent, 2 first quarter, 3 waxing gibbous, 4 full, 5 waning
    gibbous, 6 last quarter, 7 waning crescent. New, full and the quarters last about two
    days: a day before and after the exact moment."""
    s = utc_s - J2000
    d7 = _angle(s, 2978501921, 121907491)
    d = d7 * E7_RAD
    m = _angle(s, 3575291092, 9856003) * E7_RAD
    a = _angle(s, 1349633964, 130649930) * E7_RAD
    corr = 6.289 * math.sin(a) - 2.100 * math.sin(m) + 1.274 * math.sin(2 * d - a) \
        + 0.658 * math.sin(2 * d) + 0.214 * math.sin(2 * a) + 0.110 * math.sin(d)
    e10 = (d7 // 1000000 + int(corr * 10)) % 3600
    pct = int(50.0 * (1.0 - math.cos(e10 * RAD / 10)) + 0.5)
    q, r = divmod(e10 + 120, 900)               # 12 degrees = a day of the moon's motion
    phase = 2 * q if r <= 240 else 2 * q + 1
    return phase % 8, pct, e10 < 1800, e10 * SYNODIC10 // 3600, e10
