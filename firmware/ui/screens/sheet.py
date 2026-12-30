# Base class of the modal overlays and the sheet they slide in on (app.py drives it): up over
# the screen when one opens, back down when it closes. Time based, lands on the design frame.
from ui import motion as M
from ui import theme as T
from ui.screens.base import Screen

# app.trans kinds besides the page slide (+1 / -1): an overlay sheet coming or going
SHEET_IN = 2
SHEET_OUT = 3
IN_MS = M.BASE          # opening answers a key: ease-out
OUT_MS = M.FAST         # leaving is quicker: ease-in


class Overlay(Screen):
    fullscreen = True
    slide_in = True         # opens on a sheet sliding up over the screen (app.open_overlay)
    slide_out = True        # and slides back down when it closes

    def __init__(self, app, now):
        super().__init__(app)
        self.t0 = now
        self.shown = now    # when it is fully on screen: the app moves this on a slide-in

    def close(self):
        self.app.close_overlay(self)

    def moving(self, now):
        """True while it animates by itself (the Wi-Fi sync lets it finish first)."""
        return False


# --- the sheet: an overlay slides up over the screen and back down when it closes -----------
def sheet_y(now, tr):
    """Top row of the sliding sheet; tr = (t0, kind, start row). A reversal starts from
    wherever the sheet is, so a key during the slide never makes it jump."""
    t0, kind, y0 = tr
    if kind == SHEET_IN:
        return M.lerp(y0, 0, M.ease_out(M.progress(now, t0, IN_MS)))
    return M.lerp(y0, 64, M.ease_in(M.progress(now, t0, OUT_MS)))


def sheet_done(now, tr):
    return M.progress(now, tr[0], IN_MS if tr[1] == SHEET_IN else OUT_MS) >= 1000


def draw_sheet(fb, under, sheet, y):
    """The screen stays where it is; the overlay is opaque and covers it from row y down.
    Black on black has no edge, so the sheet carries one: a 1 px line with a dark row above
    across the whole glass, else the two texts would run together."""
    fb.blit(under, 0, 0)
    fb.blit(sheet, 0, y)
    fb.fill_rect(0, y - 2, T.W, 2, 0)
    fb.fill_rect(T.LEFT, y - 1, T.WIDE - T.LEFT, 1, 1)


# The app's two scratch frames (the page slide uses them too): _fb_old holds the screen
# under the sheet, _fb_new the overlay on it. These return the new app.trans.
def sheet_open(app, ov, tr, now):
    """ov opens over a screen; tr was the running slide."""
    if app._grab:
        sheet_grab(app, now)
    if tr and tr[1] == SHEET_OUT:               # the last sheet is still leaving: turn back
        y = sheet_y(now, tr)
    else:
        y = 64
        if tr:                                  # mid page slide: the page at rest goes under
            app._compose(app._fb_old, now)
        else:
            app._old[:] = app.buf               # exactly what is on screen
    app.overlay = ov
    app._compose(app._fb_new, now)
    ov.shown = now + IN_MS
    return (now, SHEET_IN, y)


def sheet_close(app, ov, tr, now):
    if not ov.slide_out:
        return None
    if tr and tr[1] == SHEET_IN:                # closed while sliding in: turn back
        return (now, SHEET_OUT, sheet_y(now, tr))
    app._grab = True                            # its last frame is taken at the next render
    return (now, SHEET_OUT, 0)


def sheet_grab(app, now):
    """The overlay that just closed is in buf: it becomes the sheet, the screen goes under."""
    app._grab = False
    app._new[:] = app.buf
    app._compose(app._fb_old, now, now < app.dots_until)
