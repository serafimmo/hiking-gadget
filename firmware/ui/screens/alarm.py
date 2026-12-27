# The timer reached zero: the whole panel flashes until a key is pressed. The card says which
# timer it was and how long ago it ended; '*' gives it one more minute.
from core.buttons import BACK, EV_DOWN
from core.timeutil import fmt_hms
from services.timer import MIN_MS
from ui import gfx, icons
from ui import theme as T
from ui.font import CENTER
from ui.i18n import tr
from ui.screens.sheet import Overlay
from ui.screens.timer import dur_str

FLASH_MS = 10000
AGO_Y = 35
PLUS = 9                # plus sign in front of the digits: 9 px arms, 3 px stroke like theirs
PLUS_GAP = 4
HINT_X = 118            # "+1" next to its key, inside the pulsing frame


class Alarm(Overlay):
    """Any key stops it, '*' also adds a minute. Urgent: no slide, it is simply there."""
    slide_in = slide_out = False

    def keep_on(self, now):
        return True

    def interval(self, now):
        return 125

    def on_key(self, kind, key, now):
        if kind == EV_DOWN:
            self.app.buttons.swallow_held()     # its release must not restart the timer
            if key == BACK:
                self.app.timer.add_minute(now)  # counts on; the rest is the same as dismissing
            self.app.dismiss_alarm(now)
        return True

    def draw(self, fb, now):
        dt = now - self.t0
        flash = dt < FLASH_MS and dt // 500 % 2 == 1
        ink = 1
        if flash:
            fb.fill(1)
            ink = 0
        elif dt >= FLASH_MS and dt // 1000 % 2:
            gfx.rrect(fb, 0, 0, 128, 64, 4, 1, fill=False)
        t = self.app.timer
        # bell 9 rows, 6 blank, caps 9, 6 blank, digits 24: 54 rows centred -> 5..58
        icons.draw(fb, "bell", 64 - icons.size("bell")[0] // 2, 5, ink)
        T.B.draw(fb, tr("time_up") % dur_str(t.total // MIN_MS), 64, 20 - 2, ink, CENTER)
        s = fmt_hms(now - t.fired)[0]
        x = 64 - ((PLUS + PLUS_GAP + T.L.width(s)) >> 1)
        fb.fill_rect(x, AGO_Y + 11, PLUS, 3, ink)
        fb.fill_rect(x + 3, AGO_Y + 8, 3, PLUS, ink)
        T.L.draw(fb, s, x + PLUS + PLUS_GAP, AGO_Y, ink)
        # drawn here and not by hints(): it has to follow the ink of the flash
        icons.draw(fb, "plus1", HINT_X, T.HINT_BACK_Y, ink)
