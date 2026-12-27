# Dialling in a bearing on the compass page (hold '#'): what the keys do to the number and how
# it moves. The number of the panel sits in an inverted pill under the title "BEARING", like a
# value being edited in the settings: it is the target now, not the heading. The card keeps
# following the sensor, the bearing index travels along the rim.
#
# Motion (ui/motion.py): the pill grows in from the left while the title comes down and the lock
# line sinks; leaving draws it all back. The index glides to every new value from wherever it is.
import framebuf

from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.i18n import tr

PILL_X, PILL_W = 64, 55         # x 64..118, the width of the panel
PILL_PAD = 2                    # rows of light above and below the digits
TITLE_UP = 7                    # the title waits this many rows higher, off the screen
# Holding a key: 5 repeats by 1 degree, then to the next multiple of 5, then of 10. A half turn
# takes about 3.5 s, and letting go on a round number is easy.
FINE, MIDDLE = 5, 12


def step_deg(deg, d, run):
    """Next whole degree in direction d (+1 / -1) on the run-th autorepeat (0 = the press)."""
    s = 1 if run <= FINE else (5 if run <= FINE + MIDDLE else 10)
    return ((deg // s + 1) * s if d > 0 else -(-deg // s + 1) * s) % 360


class Dial:
    def __init__(self):
        self._pbuf = None           # the pill's own small frame, allocated on first use
        self.target10 = 0           # the number in the pill, tenths of a degree
        self.stop()

    def stop(self):
        """Closed and at rest."""
        self.on = False
        self._run = 0
        self._glide = None          # (t0, from): the index on its way, tenths of a degree
        self._wipe = None           # (t0, from w, to w) of the pill

    def open(self, bearing10, now):
        self._wipe = (now, self.width(now), PILL_W)
        self._glide = None
        self._run = 0
        self.on = True
        self.target10 = bearing10

    def close(self, now):
        self._wipe = (now, self.width(now), 0)
        self.on = False

    def turn(self, d, repeat, now):
        self._run = self._run + 1 if repeat else 0
        at = self.shown(now, self.target10)
        self.target10 = step_deg((self.target10 + 5) // 10 % 360, d, self._run) * 10
        self._glide = (now, at)

    def back_to(self, bearing10, now):
        """Cancelled: the index returns to the bearing that was locked before."""
        self._glide = (now, self.shown(now, self.target10))
        self.target10 = bearing10

    def shown(self, now, bearing10):
        """Where the index of `bearing10` is drawn right now: the short way round."""
        g = self._glide
        if g is None or not M.active(now, g[0], M.FAST):
            return bearing10
        d = (bearing10 - g[1] + 1800) % 3600 - 1800
        return (g[1] + M.tween(now, g[0], M.FAST, 0, d)) % 3600

    def width(self, now):
        """Columns of the pill right now, 0 = the heading panel."""
        wp = self._wipe
        if wp is None:
            return PILL_W if self.on else 0
        t0, a, b = wp
        if b:
            return M.tween(now, t0, M.BASE, a, b)
        return M.tween(now, t0, M.FAST, a, b, M.ease_in)

    def moving(self, now):
        wp, g = self._wipe, self._glide
        return (wp is not None and M.active(now, wp[0], M.BASE if wp[2] else M.FAST)) or \
            (g is not None and M.active(now, g[0], M.FAST))

    def draw(self, fb, now, number, num_y):
        """The title and the pill over the panel; number(fb, tenths, x of the panel, y, ink)."""
        w = self.width(now)
        if w <= 0:
            return
        s = tr("bearing")
        T.S.draw(fb, s, PILL_X + (PILL_W - T.S.width(s)) // 2,
                 T.TOP - TITLE_UP + TITLE_UP * w // PILL_W)
        h = T.DM.height + 2 * PILL_PAD
        if self._pbuf is None:
            self._pbuf = bytearray(PILL_W * ((h + 7) >> 3))
        pf = framebuf.FrameBuffer(self._pbuf, w, h, framebuf.MONO_VLSB, PILL_W)
        pf.fill_rect(0, 0, w, h, 0)
        Wg.pill(pf, 0, 0, w, h)
        number(pf, self.target10, 0, PILL_PAD, 0)
        fb.blit(pf, PILL_X, num_y - PILL_PAD)
