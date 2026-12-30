# What must survive deep sleep, as JSON in RTC memory (2 KB; lost only without power).
# main.py reads "off", "wd" and "cr" from the same record before the app is even imported.
import json


def save(app):
    now = app.mono()
    wall = app.hal.wall_ms()
    dl = app.timer.deadline()
    d = {"m": now, "w": wall, "sw": app.sw.dump(), "tm": app.timer.dump(),
         "lk": app.lock10, "ix": app.idx, "off": app.off, "ca": app.clock.corr_at,
         "wd": None if dl is None else wall + dl - now}     # main.py re-sleeps with this
    try:
        app.hal.rtc_save(json.dumps(d).encode())
    except Exception:
        pass


def load(app, pages):
    """Restore the services; returns the mono time base (ms) or None after a cold start."""
    try:
        raw = app.hal.rtc_load()
        d = json.loads(raw.decode() if raw else "{}")
    except Exception:
        return None
    if not isinstance(d, dict) or "m" not in d:
        return None
    wall = app.hal.wall_ms()
    slept = max(0, wall - int(d.get("w", 0)))
    ca = d.get("ca")
    if isinstance(ca, int) and ca <= wall:      # the drift of the time asleep is still to correct
        app.clock.corr_at = ca
    app.sw.load(d.get("sw", ()))
    app.timer.load(d.get("tm", ()))
    lk = d.get("lk")
    app.lock10 = lk if isinstance(lk, int) else None
    ix = d.get("ix", 0)
    app.idx = ix if isinstance(ix, int) and 0 <= ix < pages else 0
    return int(d["m"]) + slept
