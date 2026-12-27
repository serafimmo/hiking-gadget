"""Sun and moon page: states for the design sheet, the layout tests and the README."""
import os

NORTH = [6897, 3308]            # Murmansk
SOUTH = [-3387, 15121]          # Sydney


def states(tmp):
    """[(name, 1 KB frame)], made with render.make_app / render.frame (import render inside)."""
    import app as appmod
    import render
    from core import timeutil

    def shot(name, y, mo, d, h, mi, geo=None, moon=False, wall=None):
        """One frame at a UTC time in Moscow, or at an exact spot."""
        root = os.path.join(tmp, "s%d" % len(out))
        os.makedirs(root, exist_ok=True)
        utc = timeutil.days_from_civil(y, mo, d) * 86400 + h * 3600 + mi * 60
        a = render.make_app(root, wall=utc * 1000 if wall is None else wall)
        a.settings.set("geo", geo)
        a.screens[appmod.SUN].moon = moon
        out.append((name, render.frame(a, appmod.SUN)))

    out = []
    shot("Sun: morning", 2026, 12, 7, 6, 40)
    shot("Sun: noon", 2026, 6, 21, 9, 32)
    shot("Sun: evening", 2026, 9, 12, 15, 11)
    shot("Sun: night before sunrise", 2026, 12, 7, 2, 5)
    shot("Sun: night after sunset", 2026, 12, 7, 16, 20)
    shot("Sun: moon, waxing crescent", 2026, 12, 13, 12, 0, moon=True)
    shot("Sun: moon, waning gibbous", 2026, 12, 27, 12, 0, moon=True)
    shot("Sun: moon, first quarter in the south", 2026, 12, 17, 12, 0, geo=SOUTH, moon=True)
    shot("Sun: full moon", 2026, 12, 24, 1, 0, moon=True)
    shot("Sun: new moon", 2026, 8, 12, 17, 0, moon=True)
    shot("Sun: polar day", 2026, 6, 21, 13, 0, geo=NORTH)
    shot("Sun: polar night", 2026, 12, 21, 7, 0, geo=NORTH)
    shot("Sun: clock not set", 0, 1, 1, 0, 0, wall=1000)
    shot("Sun: moon, clock not set", 0, 1, 1, 0, 0, moon=True, wall=1000)
    return out
