# Calendar math on integer Unix seconds (UTC). No time.localtime(): the MicroPython epoch
# differs between ports and builds, and DST rules are ours. Algorithms: H. Hinnant,
# "chrono-Compatible Low-Level Date Algorithms" (days_from_civil / civil_from_days).

MIN_VALID = 1767225600      # 2026-01-01 00:00 UTC: anything earlier means "clock not set"

# DST rule ids used by core/zones.py
DST_NONE = 0
DST_EU = 1      # last Sunday of March 01:00 UTC .. last Sunday of October 01:00 UTC
DST_US = 2      # second Sunday of March 02:00 local .. first Sunday of November 02:00 local


def days_from_civil(y, m, d):
    if m <= 2:
        y -= 1
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def civil_from_days(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    if m <= 2:
        y += 1
    return y, m, d


def weekday(days):
    """0 = Monday ... 6 = Sunday (1970-01-01 was a Thursday)."""
    return (days + 3) % 7


def nth_sunday(y, m, n):
    """Day number of the n-th Sunday of month m (n = -1: last Sunday)."""
    if n > 0:
        first = days_from_civil(y, m, 1)
        return first + (6 - weekday(first)) % 7 + 7 * (n - 1)
    if m == 12:
        last = days_from_civil(y + 1, 1, 1) - 1
    else:
        last = days_from_civil(y, m + 1, 1) - 1
    return last - (weekday(last) + 1) % 7


def dst_active(utc, std_offset_s, rule):
    if rule == DST_NONE:
        return False
    y = civil_from_days(utc // 86400)[0]
    if rule == DST_EU:
        start = nth_sunday(y, 3, -1) * 86400 + 3600
        end = nth_sunday(y, 10, -1) * 86400 + 3600
        return start <= utc < end
    if rule == DST_US:
        start = nth_sunday(y, 3, 2) * 86400 + 7200 - std_offset_s
        end = nth_sunday(y, 11, 1) * 86400 + 7200 - (std_offset_s + 3600)
        return start <= utc < end
    return False


def utc_offset(utc, zone):
    """Seconds to add to UTC for a zone tuple from core/zones.py."""
    std = zone[3] * 60
    return std + (3600 if dst_active(utc, std, zone[4]) else 0)


def local_fields(utc, zone):
    """(year, month, day, hour, minute, second, weekday) of local time."""
    t = utc + utc_offset(utc, zone)
    days, secs = divmod(t, 86400)
    y, m, d = civil_from_days(days)
    return y, m, d, secs // 3600, secs // 60 % 60, secs % 60, weekday(days)


def is_valid(utc):
    return utc >= MIN_VALID


def fmt_hms(ms, show_hours=False):
    """Stopwatch/timer formatting of a non-negative duration: (main, fraction)."""
    if ms < 0:
        ms = 0
    s = ms // 1000
    cs = ms % 1000 // 10
    h, m, sec = s // 3600, s // 60 % 60, s % 60
    if h or show_hours:
        return "%d:%02d:%02d" % (h, m, sec), ""
    return "%02d:%02d" % (m, sec), "%02d" % cs
