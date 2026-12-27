"""Random keys on the whole firmware: every page and card together, with sleep, restarts,
sensors that drop off and both languages. Nothing may crash, the saved state must fit the RTC
memory, and a resting picture keeps row 63 and column 120 dark
(121 belongs to the 7 px wide lock and infinity hints).
The suite runs a short version. A long one, before a release (about a minute):
MONKEY_SEEDS=4 MONKEY_KEYS=700; MONKEY_FIRST=M starts at seed M."""
import os
import random

import pytest

import app as appmod
import render
from core import buttons as B
from fakehal import DeepSleep
from png import get_pixel
from ui.screens import overlays as O
from ui.screens.torch import Torch

SEEDS = int(os.environ.get("MONKEY_SEEDS", "4"))
FIRST = int(os.environ.get("MONKEY_FIRST", "0"))
PRESSES = int(os.environ.get("MONKEY_KEYS", "150"))
KEYS = (B.UP, B.DOWN, B.OK, B.BACK)
RTC_BYTES = 2048


def reboot(a, root, rnd):
    """What main.py does after deep sleep: a new app on the same RTC memory and flash."""
    hal = a.hal
    hal.advance(rnd.choice((5, 60000, 3600000)))
    hal.script, hal.keymask = [], 0
    return appmod.App(hal, root)


def check(a, seen):
    assert len(a.hal.rtc) <= RTC_BYTES
    if not a.hal.disp or isinstance(a.overlay, (O.Alarm, Torch)):
        return                              # off, or meant to light the whole panel
    buf = a.hal.last
    for _ in range(12):                     # let a slide or a card come to rest
        a.step()
        if a.hal.last == buf:
            break
        buf = a.hal.last
    else:
        return                              # something keeps moving: nothing to judge
    if a.trans or isinstance(a.overlay, (O.Alarm, Torch)) or not a.hal.disp:
        return
    seen.append(1)
    where = (a.idx, type(a.overlay).__name__)
    assert not any(get_pixel(buf, x, 63) for x in range(128)), where
    assert not any(get_pixel(buf, 120, y) for y in range(64)), where


@pytest.mark.parametrize("seed", range(FIRST, FIRST + SEEDS))
def test_random_keys(tmp_path, seed):
    rnd = random.Random(seed)
    root = str(tmp_path) + "/"
    render.LANG, was = ("ru", "en")[seed % 2], render.LANG
    try:
        a = render.make_app(str(tmp_path))
    finally:
        render.LANG = was
    pages, cards, seen = set(), set(), []
    for i in range(PRESSES):
        r = rnd.random()
        if r < 0.80:
            a.hal.press(rnd.choice(KEYS), hold=rnd.choice((60, 80, 80, 80, 700, 2500)))
        elif r < 0.83:
            a.hal.mv = rnd.choice((3300, 3500, 3700, 3900, 4150, 5000))
        elif r < 0.86:
            a.hal.mag.fail = rnd.random() < 0.3
            a.hal.mag.heading = rnd.uniform(0, 360)
        elif r < 0.88:
            a.hal.climate.t_mc = rnd.randrange(-39000, 60000)
        end = a.hal.t + rnd.choice((40, 150, 400, 1200, 5000, 40000))
        try:
            while a.hal.t < end:
                a.step()
            check(a, seen)
        except DeepSleep:
            a.hal.mv, a.hal.mag.fail = 3900, False
            a = reboot(a, root, rnd)
        pages.add(a.idx)
        if a.overlay:
            cards.add(type(a.overlay).__name__)
    assert len(pages) >= 4 and cards and len(seen) > PRESSES // 15, (pages, cards, len(seen))
