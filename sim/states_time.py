"""Lap list, own timer, alarm details: states for the design sheet, the layout tests and the README."""


def states(tmp):
    """[(name, 1 KB frame)], made with render.make_app / render.frame (import render inside)."""
    import app as appmod
    import render
    from services import timer as tm
    from ui.screens import overlays as O
    from ui.screens.laps import LapList

    a = render.make_app(tmp)
    out = []

    def add(name, idx, setup=None, overlay=None):
        out.append((name, render.frame(a, idx, overlay=overlay, setup=setup)))

    # --- laps ---
    def laps(durations, since, running=True, first_no=1):
        """Finished laps (ms each), then the current one that has lasted `since` ms."""
        def setup(a, now):
            sw = a.sw
            sw.reset()
            sw.toggle(now - sum(durations) - since)
            at = sw.t0
            for d in durations:
                at += d
                sw.lap(at)
            if not running:
                sw.toggle(now)
        return setup

    def lap_list(first=0):
        def make(a, now):
            ov = LapList(a, now)
            ov.first = first
            return ov
        return make

    few = (61230, 58410, 64080)
    many = [61000 + i * 7919 % 9000 for i in range(41)]
    hours = (3725000, 3541250, 4210990)
    add("Laps: a few, running", 1, laps(few, 21370), lap_list())
    add("Laps: one lap, stopped", 1, laps(few[:1], 21370, False), lap_list())
    add("Laps: 30 kept, top", 1, laps(many, 21370), lap_list())
    add("Laps: 30 kept, scrolled", 1, laps(many, 21370), lap_list(12))
    add("Laps: 30 kept, the end", 1, laps(many, 21370, False), lap_list(26))
    add("Laps: over an hour", 1, laps(hours, 3921370), lap_list())
    add("Laps: numbers over 100, hours", 1, laps([3725000 + i * 1000 for i in range(120)], 3921370), lap_list(1))
    a.sw.reset()

    # --- timer with an own duration ---
    def timer(idx, own=15, ran=None, plus=0, pause=False):
        def setup(a, now):
            t = a.timer
            t.reset()
            t.idx, t.own = idx, own
            if ran is not None:
                t.start(now - ran)
                for _ in range(plus):
                    t.add_minute(now)
                if pause:
                    t.pause(now)
        return setup

    def editor(own):
        def setup(a, now):
            timer(2)(a, now)
            a.screens[appmod.TIMER].edit = own
        return setup

    add("Timer: own 15 chosen", 2, timer(tm.OWN))
    add("Timer: own 7, a preset chosen", 2, timer(0, 7))
    add("Timer: own 90 chosen", 2, timer(tm.OWN, 90))
    add("Timer: own 599 chosen", 2, timer(tm.OWN, 599))
    for m in (1, 15, 90, 599):
        add("Timer: setting %d min" % m, 2, editor(m))
    a.screens[appmod.TIMER].edit = None
    add("Timer: running, +1 min used", 2, timer(2, 15, 47900, 1))
    add("Timer: own 1 h 30 min running", 2, timer(tm.OWN, 90, 1500000))
    add("Timer: own 9 h 59 min running", 2, timer(tm.OWN, 599, 1500000))

    # --- alarm ---
    def alarm(shown, ago, idx=2, own=15, plus=0):
        def make(a, now):
            timer(idx, own, 0)(a, now)
            t = a.timer
            for _ in range(plus):
                t.add_minute(now)
            t.end = now - ago
            t.tick(now)
            return O.Alarm(a, now - shown)
        return make

    add("Alarm: 5 min, dark phase", 2, None, alarm(2100, 2100))
    add("Alarm: 5 min, bright phase", 2, None, alarm(2600, 2600))
    add("Alarm: own 1 h 30 min", 2, None, alarm(8100, 8100, tm.OWN, 90))
    add("Alarm: 9 h 59 min, bright", 2, None, alarm(8600, 8600, tm.OWN, 599))
    add("Alarm: after 10 s, frame", 2, None, alarm(43000, 43000, 0))
    a.timer.reset()
    return out
