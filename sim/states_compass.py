"""Dialled bearing, sun mark, interference: states for the design sheet, the layout tests and the README."""
import math


def turned(n, field=6600, off=(500, -300, 200), squash=(0, 0, 0), top=1.0, noise=0):
    """n magnetometer samples of a gadget turned in all directions (a spiral over the sphere).
    top < 1 leaves the poles of the z axis out, `squash` adds soft iron the gains cannot
    undo (x-y, y-z, z-x coupling)."""
    out = []
    for k in range(n):
        z = (2 * k / (n - 1) - 1) * top
        r = math.sqrt(1 - z * z)
        a = k * 2.399963                                 # golden angle: even coverage
        x, y = r * math.cos(a), r * math.sin(a)
        e = noise * math.sin(k * 12.9898)
        v = (x + squash[0] * y, y + squash[1] * z, z + squash[2] * x)
        out.append(tuple(int(v[i] * (field + e)) + off[i] for i in range(3)))
    return out


def states(tmp):
    """[(name, 1 KB frame)], made with render.make_app / render.frame (import render inside)."""
    import render
    from core.buttons import DOWN, EV_DOWN, EV_LONG, EV_REPEAT, OK, UP
    from services import sun
    from ui.screens import overlays as O
    a = render.make_app(tmp)
    render.with_cal(a, a.mono())
    render.frame(a, 3)
    s = a.screens[3]
    out = []
    at = [None]                                          # azimuth of the sun, degrees
    real = sun.position
    sun.position = lambda utc, lat, lon: None if at[0] is None else (at[0] * 10, 250)

    def add(name, h, lock=None, az=None):
        render.heading(h, lock)(a, a.mono())
        at[0] = az
        s._sun = (None, None)
        out.append((name, render.shot(a)))

    def dial(h, lock, key, n):
        """Hold '#' at heading h, then hold an arrow key for n steps."""
        render.heading(h, lock)(a, a.mono())
        s._still()
        s.on_key(EV_LONG, OK, a.mono())
        for i in range(n):
            s.on_key(EV_REPEAT if i else EV_DOWN, key, a.mono())
    try:
        dial(273, None, UP, 0)
        add("Compass: hold #, dial a bearing", 273)
        dial(273, None, UP, 14)
        add("Compass: dialling, 40° further", 273)
        dial(30, 95, DOWN, 3)
        add("Compass: dialling from the lock", 30, 95, 200)
        s._still()
        for name, h, lock, az in (("Compass: sun ahead", 152, None, 152),
                                  ("Compass: sun in the south", 30, None, 180),
                                  ("Compass: sun by the west", 273, None, 262),
                                  ("Compass: low sun in the east", 60, None, 95),
                                  ("Compass: sun next to the lock", 140, 185, 160),
                                  ("Compass: walking away from the sun", 350, 350, 170)):
            add(name, h, lock, az)
        a.compass.disturbed = True
        add("Compass: metal nearby", 128)
        add("Compass: metal nearby, bearing locked", 128, 300, 200)
        dial(128, None, UP, 3)
        add("Compass: metal nearby, dialling", 128)
        a.compass.disturbed = False
        s._still()
        a.lock10 = None
    finally:
        sun.position = real

    def cal(**kw):
        def overlay(a, now):
            ov = O.Calibrate(a, now)
            for v in turned(400, **kw):
                ov.feed(*v)
            return ov
        return overlay
    for name, kw in (("good", {}), ("fair", {"squash": (0.14, 0, 0)}), ("poor", {"top": 0.5})):
        out.append(("Calibration: " + name, render.frame(a, 3, overlay=cal(**kw))))
    a.overlay = None
    return out
