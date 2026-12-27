"""Climate history, torch: states for the design sheet, the layout tests and the README."""
import math

from services.history import SLOT_MS, SLOTS

DAY = 40 * 24 * 3600000                 # mono time of these scenes: weeks after the first start


def weather(hours_ago, clock_h, mean=135, swing=62):
    """(raw tenths of a degree, tenths of %) of a plausible day: coldest before dawn, warmest
    mid-afternoon, humidity the other way round, a small slow wobble on top."""
    h = (clock_h - hours_ago) % 24
    x = math.sin((h - 9.3) / 24 * 2 * math.pi) + 0.22 * math.sin((h - 6) / 12 * 2 * math.pi)
    wob = 2.2 * math.sin(hours_ago * 2.9) + 1.6 * math.sin(hours_ago * 7.3)
    return int(round(mean + swing * x + wob)), int(round(640 - 210 * x - 3 * wob))


def fill(a, value, slots=SLOTS, skip=()):
    """The last `slots` samples: value(hours ago) -> (t10, rh10); the newest is also "now"."""
    now = a.mono()
    for i in range(slots - 1, -1, -1):
        if i not in skip:
            a.history.add(now - i * SLOT_MS, *value(i / 6))
    c = a.climate
    c.raw10, c.rh10 = value(0)
    c.t10, c.t_read = c.raw10, now


def climate_app(tmp, name, **kw):
    import os
    import render
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    a = render.make_app(d, **kw)
    a._mbase += DAY
    return a


def states(tmp):
    """[(name, 1 KB frame)], made with render.make_app / render.frame (import render inside)."""
    import render
    from ui.screens.home import HUM_DAY, TEMP_DAY
    from ui.screens.torch import Torch
    out = []

    def add(name, view, value=None, wall=None, **kw):
        a = climate_app(tmp, "c%d" % len(out), **({"wall": wall} if wall else {}))
        if value:
            fill(a, value, **kw)
        else:
            a.climate.t_read = None
        out.append((name, render.frame(a, 0, setup=lambda a, n: a.screens[0].show(view))))
        return a

    def day(ago):
        return weather(ago, 14.45)

    def frost(ago):
        t, h = weather(ago, 14.45, -190, 55)
        return t, h + 200

    def flat(ago):
        k = int(ago * 6) * 7 % 5 % 3
        return 213 + k, 450 + 4 * k
    asleep = range(38, 84)
    add("Temperature: 24 hours", TEMP_DAY, day)
    add("Humidity: 24 hours", HUM_DAY, day)
    add("Temperature: a gap (deep sleep)", TEMP_DAY, day, skip=asleep)
    add("Humidity: a gap (deep sleep)", HUM_DAY, day, skip=asleep)
    add("Temperature: a flat day", TEMP_DAY, flat)
    add("Humidity: a flat day", HUM_DAY, flat)
    add("Temperature: frost", TEMP_DAY, frost)
    add("Humidity: up to 100%", HUM_DAY, lambda ago: (50, min(1000, weather(ago, 14.45)[1] + 260)))
    add("Temperature: widest numbers", TEMP_DAY, lambda ago: (-388 + int(9 * math.sin(ago)), 1000))
    add("Humidity: 100% all day", HUM_DAY, lambda ago: (50, 1000))
    add("Temperature: first minutes", TEMP_DAY, day, slots=2)
    add("Temperature: first three hours", TEMP_DAY, day, slots=18)
    add("Temperature: no data yet", TEMP_DAY)
    add("Humidity: no data yet", HUM_DAY)
    add("Temperature: clock not set", TEMP_DAY, day, wall=1000)
    a = climate_app(tmp, "torch")
    out.append(("Light", render.frame(a, 0, overlay=Torch)))

    def sos(a, now):
        t = Torch(a, now)
        t.sos = now - 300               # between the first two dots
        return t
    out.append(("Light: SOS, dark phase", render.frame(a, 0, overlay=sos)))
    return out
