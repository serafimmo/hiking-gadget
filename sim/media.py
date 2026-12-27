"""Pictures for the README, made by the real firmware on virtual time.

    python -X utf8 -I sim/media.py                 # docs/media/ru and docs/media/en
    python -X utf8 -I sim/media.py OUT_DIR en      # one language into OUT_DIR

hero.png     one frame of each page
tour.gif     a walk through the pages: real key presses, real animations
compass.gif  the card following a turn, with a locked bearing
"""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render  # noqa: E402  (puts firmware/ on the path)
import states_climate  # noqa: E402
from PIL import Image  # noqa: E402
from png import BEZEL, LIT, OFF, PAPER, frame_image, sheet  # noqa: E402

import app as appmod  # noqa: E402
from core import buttons as B  # noqa: E402
from core import timeutil  # noqa: E402

STEP = 40           # ms between GIF frames: about what the panel shows over I2C
SCALE = 4
# A summer evening in the woods, 18:42 in Moscow: the sun is still up, the moon is half full
EVENING = (timeutil.days_from_civil(2026, 8, 19) * 86400 + 15 * 3600 + 41 * 60 + 52) * 1000


class Film:
    """Runs an app and samples what is on the panel every STEP ms."""

    def __init__(self, a):
        self.a = a
        self.shots = []             # [(frame, ms on screen)]
        self.next = a.hal.t

    def run(self, ms, each=None):
        hal = self.a.hal
        end = hal.t + ms
        while hal.t < end:
            if each:
                each(hal.t)
            self.a.step()
            while self.next <= hal.t:
                buf = hal.last
                if self.shots and self.shots[-1][0] == buf:
                    self.shots[-1][1] += STEP
                else:
                    self.shots.append([buf, STEP])
                self.next += STEP

    def press(self, key, then=700, hold=80):
        self.a.hal.press(key, hold=hold)
        self.run(then)

    def save(self, path):
        pal = Image.new("P", (1, 1))
        pal.putpalette(list(OFF + LIT + BEZEL + PAPER) + [0] * (768 - 12))
        frames = []
        for buf, _ in self.shots:
            img = frame_image(buf, SCALE)
            out = Image.new("RGB", (img.width + 24, img.height + 24), BEZEL)
            out.paste(img, (12, 12))
            frames.append(out.quantize(palette=pal, dither=Image.Dither.NONE))
        frames[0].save(path, save_all=True, append_images=frames[1:], loop=0, optimize=False,
                       duration=[d for _, d in self.shots], disposal=1)
        return path


def fresh():
    a = render.make_app(tempfile.mkdtemp(), wall=EVENING)
    a._mbase += states_climate.DAY
    states_climate.fill(a, day)
    a.hal.climate.t_mc, a.hal.climate.rh_m = [v * 100 for v in day(0)]
    render.with_cal(a, a.mono())
    a.settings.set("dev", True)             # stays awake, as on USB power
    a.power.activity(a.mono())              # the mono jump above looked like weeks of idling
    a.hal.advance(50)
    return a


def day(hours_ago):
    return states_climate.weather(hours_ago, 18.7, mean=172, swing=58)


def tour(path):
    a = fresh()
    f = Film(a)
    f.run(1300)
    f.press(B.OK, 900)                      # clock: details, then the last 24 hours
    f.press(B.OK, 1700)
    f.press(B.BACK, 500)
    f.press(B.DOWN, 900)                    # stopwatch
    f.press(B.OK, 1700)
    f.press(B.BACK, 1300)                   # two laps
    f.press(B.BACK, 1000)
    f.press(B.OK, 500)
    f.press(B.DOWN, 900)                    # timer
    f.press(B.BACK, 450)
    f.press(B.BACK, 450)
    f.press(B.OK, 2000)
    f.press(B.DOWN, 600)                    # compass
    t0, h0 = a.hal.t, a.hal.mag.heading
    f.run(3200, lambda t: turn(a, h0, t - t0, 3000, 75))
    f.press(B.DOWN, 1900)                   # sun
    f.press(B.OK, 1700)
    f.press(B.DOWN, 900)                    # settings
    f.press(B.OK, 450)
    for _ in range(4):
        f.press(B.DOWN, 330)
    f.press(B.BACK, 500)
    f.press(B.DOWN, 1000)                   # back at the clock
    return f.save(path)


def turn(a, start, t, dur, by):
    p = max(0.0, min(1.0, t / dur))
    a.hal.mag.heading = (start + by * (1 - math.cos(math.pi * p)) / 2) % 360


def compass(path):
    a = fresh()
    a.hal.mag.heading = 318.0
    render.frame(a, appmod.COMPASS)
    f = Film(a)
    f.run(700)
    f.press(B.OK, 700)                      # lock the bearing
    for by in (118, -118):
        t0, h0 = a.hal.t, a.hal.mag.heading
        f.run(3000, lambda t: turn(a, h0, t - t0, 2600, by))
    f.press(B.OK, 500)
    return f.save(path)


HERO = ("Clock", "Temperature: 24 hours", "Stopwatch: running, laps",
        "Timer: running", "Compass: bearing locked", "Sun: evening",
        "Sun: moon, waning gibbous", "Phone setup: 1, join the network", "Settings: time and place")
CAPTIONS = {
    "ru": ("Часы", "Температура за сутки", "Секундомер", "Таймер", "Компас", "Солнце", "Луна",
           "Настройка с телефона", "Настройки"),
    "en": ("Clock", "Temperature, 24 hours", "Stopwatch", "Timer", "Compass", "Sun", "Moon",
           "Phone setup", "Settings"),
}


def hero(path, names=HERO, cols=3):
    states = dict(render.all_states(tempfile.mkdtemp()) + render.extra_states(tempfile.mkdtemp()))
    return sheet([(CAPTIONS[render.LANG][i], states[n]) for i, n in enumerate(names)], path,
                 cols=cols, scale=3)


def make(out, lang):
    render.LANG = lang
    os.makedirs(out, exist_ok=True)
    for p in (hero(os.path.join(out, "hero.png")), tour(os.path.join(out, "tour.gif")),
              compass(os.path.join(out, "compass.gif"))):
        print(p, os.path.getsize(p) // 1024, "KB")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        make(sys.argv[1], sys.argv[2])
    else:
        for code in ("ru", "en"):
            make(os.path.join(render.ROOT, "docs", "media", code), code)
