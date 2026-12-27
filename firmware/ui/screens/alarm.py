# The timer reached zero: the whole panel flashes until a key is pressed.
from core.buttons import EV_DOWN
from ui import gfx, icons
from ui import theme as T
from ui.font import CENTER
from ui.i18n import tr
from ui.screens.sheet import Overlay


class Alarm(Overlay):
    """Timer reached zero: flash, any key stops it. Urgent: no slide, it is simply there."""
    slide_in = slide_out = False

    def keep_on(self, now):
        return True

    def interval(self, now):
        return 125

    def on_key(self, kind, key, now):
        if kind == EV_DOWN:
            self.app.buttons.swallow_held()     # its release must not restart the timer
            self.app.dismiss_alarm(now)
        return True

    def draw(self, fb, now):
        dt = now - self.t0
        flash = dt < 10000 and dt // 500 % 2 == 1
        ink = 1
        if flash:
            fb.fill(1)
            ink = 0
        elif dt >= 10000 and dt // 1000 % 2:
            gfx.rrect(fb, 0, 0, 128, 64, 4, 1, fill=False)
        # bell 9 rows, 6 blank, caps 9, 6 blank, digits 24: 54 rows centred -> 5..58
        icons.draw(fb, "bell", 64 - icons.size("bell")[0] // 2, 5, ink)
        T.B.draw(fb, tr("time_up"), 64, 20 - 2, ink, CENTER)
        T.L.draw(fb, "00:00", 64, 35, ink, CENTER)
