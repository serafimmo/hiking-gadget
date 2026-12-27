# User settings: a validated dict persisted as JSON. Writes go to a temp file first and
# are renamed over the old one, so a reset in the middle of a save never corrupts it.
import json
import os

VERSION = 1

# key, default, allowed: tuple of values | (min, max) range for ints | None = any
SPEC = (
    ("lang", "ru", ("ru", "en")),                    # UI language
    ("tz", "msk", None),                             # city id from core/zones.py
    ("geo", None, None),                             # exact spot [lat, lon] in 1/100 deg, None = city
    ("screen_s", 20, (10, 15, 20, 30, 60, 120)),   # screen-off timeout, s
    ("bright", 2, (0, 1, 2, 3)),                     # contrast level
    ("deep_min", 30, (0, 10, 30, 60, 180)),          # idle minutes before deep sleep, 0 = never
    ("heat_min", 0, (0, 5, 15, 30, 60)),             # SHT45 heater interval, 0 = off
    ("t_off", 0, [-50, 50]),                         # temperature offset, 0.1 degC
    ("decl", 0, [-300, 300]),                        # magnetic declination, 0.1 deg (+ = east)
    ("cal", None, None),                             # compass calibration, see services/compass.py
    ("timer_i", 2, [0, 6]),                          # last timer preset, 6 = own duration
    ("timer_min", 15, [1, 599]),                     # own timer duration, minutes
    ("vibro", 0, (0, 1)),
    ("dev", 0, (0, 1)),                              # developer mode: never sleep, USB stays up
)


def replace_file(src, dst):
    """Move src over dst as atomically as the filesystem allows."""
    if hasattr(os, "replace"):          # CPython (Windows rename does not overwrite)
        os.replace(src, dst)
        return
    try:
        os.rename(src, dst)             # MicroPython/LittleFS overwrites atomically
    except OSError:
        try:
            os.remove(dst)
        except OSError:
            pass
        os.rename(src, dst)


def _valid(value, default, allowed):
    if allowed is None:
        if default is None:
            return value is None or isinstance(value, list)
        return type(value) is type(default)
    if isinstance(allowed, list):
        return type(value) is int and allowed[0] <= value <= allowed[1]
    return value in allowed


class Settings:
    def __init__(self, path):
        self.path = path
        self.data = {}
        self.dirty = False
        for key, default, _ in SPEC:
            self.data[key] = default

    def load(self):
        """Read the file; anything missing or invalid falls back to its default."""
        try:
            with open(self.path) as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return False
        if not isinstance(raw, dict):
            return False
        for key, default, allowed in SPEC:
            if key in raw and _valid(raw[key], default, allowed):
                self.data[key] = raw[key]
        return True

    def get(self, key):
        return self.data[key]

    def set(self, key, value):
        for k, default, allowed in SPEC:
            if k == key:
                if not _valid(value, default, allowed):
                    raise ValueError("bad value for %s" % key)
                if self.data[key] != value:
                    self.data[key] = value
                    self.dirty = True
                return
        raise KeyError(key)

    def flush(self):
        """Write to flash only if something changed. Returns True when written."""
        if not self.dirty:
            return False
        out = dict(self.data)
        out["v"] = VERSION
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(out, f)
        replace_file(tmp, self.path)
        self.dirty = False
        return True
