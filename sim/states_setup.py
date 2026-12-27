"""Settings groups, phone setup: states for the design sheet, the layout tests and the README."""
from core import timeutil


def states(tmp):
    """[(name, 1 KB frame)], made with render.make_app / render.frame (import render inside)."""
    import app as appmod
    import render
    from services import portal as P
    from ui.screens import settings as S
    from ui.screens.phone import PhoneSetup

    a = render.make_app(tmp)
    out = []
    for group, items in S.GROUPS:
        sel = render.s_index(items[0][1])
        out.append(("Settings: " + {"g_place": "time and place", "g_screen": "screen",
                                    "g_sensors": "sensors", "g_system": "system"}[group],
                    render.frame(a, appmod.SETTINGS,
                                 setup=lambda a, n, i=sel: render.settings_list(a, n, i))))
    a.screens[appmod.SETTINGS].mode = S.COVER

    def card(state, values=None):
        def make(a, now):
            ov = PhoneSetup(a, now)
            if state in (P.JOIN, P.OPEN, P.FORM):
                ov.portal._start()
            ov.portal.values = values
            ov.portal._set(state)
            return ov
        return render.frame(a, appmod.SETTINGS, overlay=make)

    at = timeutil.local_fields(render.WALL // 1000 + 10800, (0, 0, 0, 0, 0))
    saved = {"ms": render.WALL, "at": at, "tz": "kzn", "geo": None, "net": None, "lang": "en",
             "new_lang": False}
    long = dict(saved, geo=[-5579, -14912], net=("Keenetic-4821 Dacha 2.4 GHz", ""), new_lang=True)
    for name, state, v in (("starting", P.START, None), ("1, join the network", P.JOIN, None),
                           ("2, open the page", P.OPEN, None), ("3, fill it in", P.FORM, None),
                           ("saved", P.SAVED, saved), ("saved, everything", P.SAVED, long),
                           ("nobody used it", P.IDLE, None), ("no network", P.FAILED, None)):
        out.append(("Phone setup: " + name, card(state, v)))
    a.hal.ap_stop()
    return out
