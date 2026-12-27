"""Render every screen and state of the firmware UI into PNG contact sheets.

    python sim/render.py OUT_DIR            # all sheets
    python sim/render.py OUT_DIR --raw      # also one .bin frame per state (for pixdiff)

The firmware code runs unchanged on top of sim/framebuf.py and sim/fakehal.py.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "firmware")]

from fakehal import FakeHal  # noqa: E402
from png import sheet  # noqa: E402

import app as appmod  # noqa: E402
from core import timeutil  # noqa: E402
from ui import motion as M  # noqa: E402
from ui.screens import overlays as O  # noqa: E402

# 2026-12-07 11:27:05 UTC = 14:27:05 in Moscow
WALL = (timeutil.days_from_civil(2026, 12, 7) * 86400 + 11 * 3600 + 27 * 60 + 5) * 1000


def make_app(tmp, wall=WALL, **kw):
    hal = FakeHal(wall_ms=wall, **kw)
    a = appmod.App(hal, root=tmp + os.sep)
    a.hal.advance(10)
    now = a.mono()
    a.battery.feed(hal.mv)
    a.climate.poll(now, 0, 0)
    a.overlay = None
    return a


def frame(a, idx=None, overlay=None, setup=None):
    now = a.mono()
    if idx is not None and idx != a.idx:
        a.screens[a.idx].leave(now)
        a.idx = idx
        a.screens[idx].enter(now)
    if setup:
        setup(a, now)
    a.overlay = overlay(a, now) if overlay else None
    if a._mag_on:
        for _ in range(40):
            a._sensors(a.mono())
            a.hal.advance(40)
    now = a.mono()
    a.trans = None
    a.dots_until = 0
    resting_render(a, now)
    return bytes(a.buf)


def resting_render(a, now):
    """The sheets show the designed resting state: any running animation is drawn at its end
    (ui/motion.py jumps to 1000 while disabled). Filmstrips and GIFs step time instead."""
    was = M.ENABLED
    M.ENABLED = False
    try:
        a.render(now)
    finally:
        M.ENABLED = was


def background_services(a, now):
    timer_running(a, now)
    stopwatch_running(a, now)


def stopwatch_running(a, now):
    a.sw.reset()
    a.sw.running = True
    a.sw.t0 = now - 342370
    a.sw.splits = [61230, 122910, 181520]
    a.sw.laps = 3


def stopwatch_paused(a, now):
    stopwatch_running(a, now)
    a.sw.toggle(now)


def stopwatch_hour(a, now):
    a.sw.reset()
    a.sw.acc = 4335000


def timer_running(a, now):
    a.timer.reset()
    a.timer.idx = 2
    a.timer.start(now - 47900)


def timer_paused(a, now):
    timer_running(a, now)
    a.timer.pause(now)


def lock45(a, now):
    a.lock10 = 450


def no_cal(a, now):
    a.compass.cal = None


def with_cal(a, now):
    a.compass.set_cal([0, 0, 0, 1024, 1024, 1024])


def settings_list(a, now, sel=2, mode=1):
    s = a.screens[4]
    s.mode, s.sel, s.first = mode, sel, max(0, sel - 2)
    if mode == 2:
        s.old = a.settings.get(s_items_key(sel))


def s_items_key(i):
    from ui.screens.settings import ITEMS
    return ITEMS[i][1]


def all_states(tmp):
    a = make_app(tmp)
    with_cal(a, a.mono())
    out = []
    add = out.append
    add(("Часы", frame(a, 0)))
    add(("Часы: идут таймер и секундомер", frame(a, 0, setup=background_services)))
    a.timer.reset()
    a.sw.reset()
    add(("Часы: подробно (#)", frame(a, 0, setup=lambda a, n: setattr(a.screens[0], "detail", True))))
    a.screens[0].detail = False
    add(("Секундомер: старт", frame(a, 1, setup=lambda a, n: a.sw.reset())))
    add(("Секундомер: идёт, круги", frame(a, 1, setup=stopwatch_running)))
    add(("Секундомер: пауза", frame(a, 1, setup=stopwatch_paused)))
    add(("Секундомер: больше часа", frame(a, 1, setup=stopwatch_hour)))
    a.sw.reset()
    add(("Таймер: выбор", frame(a, 2, setup=lambda a, n: a.timer.reset())))
    add(("Таймер: идёт", frame(a, 2, setup=timer_running)))
    add(("Таймер: пауза", frame(a, 2, setup=timer_paused)))
    a.timer.reset()
    add(("Будильник", frame(a, 2, overlay=lambda a, n: O.Alarm(a, n - 600))))
    add(("Компас", frame(a, 3)))
    add(("Компас: курс зафиксирован", frame(a, 3, setup=lock45)))
    a.lock10 = None
    add(("Компас: не откалиброван", frame(a, 3, setup=no_cal)))
    with_cal(a, a.mono())
    add(("Настройки: обложка", frame(a, 4)))
    add(("Настройки: список", frame(a, 4, setup=lambda a, n: settings_list(a, n, 2))))
    add(("Настройки: правка пояса", frame(a, 4, setup=lambda a, n: settings_list(a, n, 0, 2))))
    a.screens[4].mode = 0
    add(("Калибровка", frame(a, 3, overlay=calib_overlay)))
    add(("Выключение", frame(a, 0, overlay=lambda a, n: O.PowerOff(a, n))))
    add(("Низкий заряд", frame(a, 0, overlay=lambda a, n: O.LowBattery(a, n - 600))))
    add(("Wi-Fi", frame(a, 0, overlay=lambda a, n: O.Message(a, n, "WI-FI",
                                                             ["Время задано", "14:27:05"], 0, "wifi"))))
    add(("Об устройстве", frame(a, 4, overlay=lambda a, n: O.Info(a, n))))
    add(("Заставка", frame(a, 0, overlay=lambda a, n: O.Splash(a, n))))
    add(("Перелистывание (кадр)", transition_frame(a)))
    add(("После перелистывания: точки", dots_frame(a)))
    b = make_app(tempfile.mkdtemp(), wall=1000)
    add(("Часы не заданы", frame(b, 0)))
    return out


def calib_overlay(a, now):
    ov = O.Calibrate(a, now)
    for x, y, z in ((-3100, -2600, -1900), (2900, 2500, 2100), (0, 0, 0)):
        ov.feed(x, y, z)
    ov.cal.n = 120
    return ov


def transition_frame(a):
    a.overlay = None
    now = a.mono()
    a.idx = 0
    a.render(now)
    a.go(1, now)
    a.hal.advance(45)
    a.render(a.mono())
    a.trans = None
    return bytes(a.buf)


def dots_frame(a):
    a.overlay = None
    now = a.mono()
    a.idx = 0
    a.go(1, now)
    a.hal.advance(400)
    a.trans = None
    a.render(a.mono())
    return bytes(a.buf)


def heading(h, lock=None):
    """Setup: hold the compass still at heading h (degrees), optional locked bearing."""
    def setup(a, now):
        a.compass.heading10 = h * 10
        a.needle16 = h * 16
        a.lock10 = None if lock is None else lock * 10
    return setup


def shot(a):
    """Render the current state as it is (no screen switch, no sensor loop)."""
    a.trans = None
    a.dots_until = 0
    resting_render(a, a.mono())
    return bytes(a.buf)


def edge_states(tmp):
    """Extreme and rare states: long strings, missing sensors, battery, lock positions.
    tests/test_layout.py checks the grid on these too."""
    from core import zones
    from ui import theme as T
    a = make_app(tmp)
    with_cal(a, a.mono())
    out = []
    add = out.append
    frame(a, 0)
    a.battery.mv = 4190
    add(("Часы: зарядка, кадр 1", shot(a)))
    a.hal.advance(1000)
    add(("Часы: зарядка, кадр 2", shot(a)))
    a.battery.mv = 3500
    add(("Часы: мало заряда, значок виден", shot(a)))
    a.hal.advance(1000)
    add(("Часы: мало заряда, значок погас", shot(a)))
    a.battery.mv = 3920
    c = a.climate
    c.t10, c.rh10, c.dew10 = -123, 1000, -205
    add(("Часы: мороз, 100%", shot(a)))
    c.t_read = None
    add(("Часы: нет данных климата", shot(a)))
    a.screens[0].detail = True
    add(("Подробно: нет данных", shot(a)))
    a.screens[0].detail = False
    c.poll(a.mono(), 0, 0)
    c.t_read = a.mono()
    c.t10, c.rh10, c.dew10 = 234, 480, 118
    home = a.screens[0]
    widest = max(("%s %d %s" % (w, d, m) for w in T.WEEKDAYS for d in range(1, 32) for m in T.MONTHS),
                 key=T.S.width)
    orig = home._date_str
    home._date_str = lambda f: widest
    add(("Часы: самая длинная дата, идут таймер и секундомер",
         frame(a, 0, setup=background_services)))
    home._date_str = orig
    a.timer.reset()
    a.sw.reset()

    def sw_long(a, now):
        a.sw.reset()
        a.sw.running = True
        a.sw.t0 = now - 3599990
        a.sw.splits = [3000000 + i * 40000 for i in range(12)]
        a.sw.laps = 12
    add(("Секундомер: 59:59.99, круг 13", frame(a, 1, setup=sw_long)))

    def sw_hour(a, now):
        a.sw.reset()
        a.sw.running = True
        a.sw.t0 = now - 4335000
        a.sw.splits = [3661000]
        a.sw.laps = 1
    add(("Секундомер: больше часа, круги", frame(a, 1, setup=sw_hour)))
    a.sw.reset()

    def t60(a, now, run=False):
        a.timer.reset()
        a.timer.idx = 5
        if run:
            a.timer.start(now - 1000)
    add(("Таймер: выбран 60", frame(a, 2, setup=t60)))
    add(("Таймер: 60 мин идёт", frame(a, 2, setup=lambda a, n: t60(a, n, True))))
    a.timer.reset()
    a.timer.idx = 2
    add(("Будильник: рамка после 10 с", frame(a, 2, overlay=lambda a, n: O.Alarm(a, n - 11000))))

    frame(a, 3)
    for name, setup in (("Компас: на курсе", heading(273, 273)),
                        ("Компас: курс сзади", heading(10, 190)),
                        ("Компас: курс чуть левее", heading(100, 95)),
                        ("Компас: без калибровки, с курсом", heading(128, 300))):
        if "без калибровки" in name:
            a.compass.cal = None
        setup(a, a.mono())
        add((name, shot(a)))
    with_cal(a, a.mono())
    a.lock10 = None
    a.compass.heading10 = None
    add(("Компас: жду данные", shot(a)))
    a.mag_ok = False
    add(("Компас: нет датчика", shot(a)))
    a.mag_ok = True
    heading(273)(a, a.mono())

    s = a.screens[4]
    longest = max(zones.ZONES, key=lambda z: T.M.width(s_fmt_long(z[0])))[0]
    for name, sel, mode, key, val in (("Настройки: низ списка", 12, 1, None, None),
                                      ("Настройки: правка поправки t°", 5, 2, "t_off", -25),
                                      ("Настройки: правка яркости", 2, 2, "bright", 3),
                                      ("Настройки: правка глубокого сна", 3, 2, "deep_min", 0),
                                      ("Настройки: правка, самый длинный пояс", 0, 2, "tz", longest)):
        def setup(a, now, sel=sel, mode=mode, key=key, val=val):
            s.mode, s.sel = mode, sel
            s.first = max(0, min(sel - 1, 13 - 4))
            if key:
                s.old = a.settings.get(key)
                a.settings.set(key, val)
        add((name, frame(a, 4, setup=setup)))
        if key:
            a.settings.set(key, s.old)
    s.mode = 0

    def cal_done(a, now):
        ov = O.Calibrate(a, now)
        for x, y, z in ((-4000, -4000, -4000), (4000, 4000, 4000)):
            ov.feed(x, y, z)
        ov.cal.n = 400
        assert ov.cal.progress() >= 100
        return ov
    add(("Калибровка: готово", frame(a, 3, overlay=cal_done)))
    a.mag_ok = False
    frame(a, 4)
    a.open_calibration(a.mono())
    add(("Калибровка без датчика", shot(a)))
    a.mag_ok = True
    add(("Wi-Fi: подключение", frame(a, 0, overlay=lambda a, n: O.Message(
        a, n, "WI-FI", ["Подключение…"], 0, "wifi"))))
    a.hal.wifi_time = lambda: None
    a.sync_wifi(a.mono())
    add(("Wi-Fi: не удалось", shot(a)))

    def synced(a, now):
        a.clock.synced = WALL // 1000 - 3600
        a.clock.ppm = -150
    add(("Об устройстве: после синхронизации", frame(a, 4, setup=synced,
                                                    overlay=lambda a, n: O.Info(a, n))))
    for idx in (3, 4):
        a.overlay = None
        a.idx = (idx - 1) % 5
        a.go(1, a.mono())
        a.hal.advance(400)
        a.trans = None
        a.render(a.mono())
        add(("Точки страниц на экране %d" % idx, bytes(a.buf)))
    return out


def s_fmt_long(zone):
    from ui.screens.settings import fmt_long
    return fmt_long("tz", zone)


def compass_turns(tmp):
    """The card at a few headings: it turns, the lubber mark and the panel stay."""
    a = make_app(tmp)
    with_cal(a, a.mono())
    a.screens[a.idx].leave(a.mono())
    a.idx = 3
    a.screens[3].enter(a.mono())
    out = []
    for h, lock, label in ((0, None, "на север"), (35, None, "35°: север слева"),
                           (152, None, "152°: север сзади слева"),
                           (273, 45, "273°, зафиксирован 45°")):
        heading(h, lock)(a, a.mono())
        a.render(a.mono())
        out.append((label, bytes(a.buf)))
    a.lock10 = None
    return out


def main():
    out_dir = sys.argv[1]
    raw = "--raw" in sys.argv
    print(sheet(compass_turns(tempfile.mkdtemp()), os.path.join(out_dir, "compass.png"), cols=4,
                scale=3, title="Компас: картушка поворачивается, курс читается под меткой сверху"))
    states = all_states(tempfile.mkdtemp())
    print(sheet(states, os.path.join(out_dir, "screens.png"), cols=4, scale=3,
                title="Hiking Gadget v2: все экраны и состояния (симулятор)"))
    print(sheet(edge_states(tempfile.mkdtemp()), os.path.join(out_dir, "edges.png"), cols=4,
                scale=3, title="Крайние случаи: длинные строки, нет датчиков, батарея, курс"))
    if raw:
        rd = os.path.join(out_dir, "frames")
        os.makedirs(rd, exist_ok=True)
        for i, (name, buf) in enumerate(states):
            with open(os.path.join(rd, "%02d.bin" % i), "wb") as f:
                f.write(buf)


if __name__ == "__main__":
    main()
