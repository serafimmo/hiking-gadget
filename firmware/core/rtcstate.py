# What must survive deep sleep, as JSON in RTC memory (2 KB; lost only without power).
# main.py reads "off", "wd" and "cr" from the same record before the app is even imported.
import json


def save(app):
    now = app.mono()
    wall = app.hal.wall_ms()
    dl = app.timer.deadline()
    d = {"m": now, "w": wall, "sw": app.sw.dump(), "tm": app.timer.dump(),
         "lk": app.lock10, "ix": app.idx, "off": app.off,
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
    slept = max(0, app.hal.wall_ms() - int(d.get("w", 0)))
    app.sw.load(d.get("sw", ()))
    app.timer.load(d.get("tm", ()))
    lk = d.get("lk")
    app.lock10 = lk if isinstance(lk, int) else None
    ix = d.get("ix", 0)
    app.idx = ix if isinstance(ix, int) and 0 <= ix < pages else 0
    return int(d["m"]) + slept
