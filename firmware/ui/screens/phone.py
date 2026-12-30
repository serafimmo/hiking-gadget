# Phone setup card (Settings -> Phone setup): the lit square on the left is what the phone
# looks at, the column on the right says the same in words. Three steps, the current one in a
# pill: 1 join the network, 2 open the page, 3 fill it in. Then a list of what was stored.
# The network itself lives in services/portal.py; the app polls it while this card is open.
import framebuf

from core.buttons import BACK, EV_PRESS, OK
from services import portal as P
from ui import gfx, icons, qr
from ui import motion as M
from ui import theme as T
from ui import widgets as Wg
from ui.font import CENTER, RIGHT
from ui.i18n import tr
from ui.screens.sheet import IN_MS, Overlay

BOX = 62                    # the square: 25 modules of 2 px with a quiet zone of 6
BOX_X, BOX_Y = 1, 1         # rows 1..62, one dark row above and below
COL = 65                    # text column x 65..116
STEPS = {P.JOIN: 1, P.OPEN: 2, P.FORM: 3}


def picture(rows):
    fb = framebuf.FrameBuffer(bytearray(BOX * ((BOX + 7) >> 3)), BOX, BOX, framebuf.MONO_VLSB)
    qr.draw(fb, rows, 0, 0)
    return fb


def phone_picture():
    """Step 3: a phone with the form on it, the last line being the button to press."""
    fb = framebuf.FrameBuffer(bytearray(BOX * ((BOX + 7) >> 3)), BOX, BOX, framebuf.MONO_VLSB)
    x, w = 14, 34
    gfx.rrect(fb, x, 1, w, 60, 5, 1, fill=False)
    fb.fill_rect(x + 14, 5, 6, 1, 1)                    # speaker
    for y, n in ((13, 12), (24, 9), (35, 14)):          # label, field
        fb.fill_rect(x + 6, y, n, 1, 1)
        gfx.rect(fb, x + 6, y + 3, 22, 5)
    gfx.rrect(fb, x + 6, 48, 22, 7, 2, 1)               # the button
    return fb


def fit(font, s, w):
    """s, cut with an ellipsis if it is wider than w."""
    if font.width(s) <= w:
        return s
    while s and font.width(s + "…") > w:
        s = s[:-1]
    return s + "…"


class PhoneSetup(Overlay):
    def __init__(self, app, now):
        super().__init__(app, now)
        self.changed = None         # when the picture was replaced: it wipes in from the top
        self.pics = {}
        # the radio blocks the loop for a moment: only after the card has landed
        self.portal = P.Portal(app, now, IN_MS + M.FAST, self._on_state)

    def _on_state(self, state):
        if state == P.JOIN and self.portal.password not in self.pics:
            join = "WIFI:T:WPA;S:%s;P:%s;;" % (P.SSID, self.portal.password)
            self.pics = {self.portal.password: True, P.JOIN: picture(qr.encode(join.encode())),
                         P.OPEN: picture(qr.encode(("http://" + self.portal.ip).encode())),
                         P.FORM: phone_picture()}
        self.changed = self.app.mono()

    # --- keys and time -----------------------------------------------------------------------
    def on_key(self, kind, key, now):
        self.portal.seen = now              # somebody is here: the network stays
        if kind == EV_PRESS:
            if key == BACK or (key == OK and self.portal.state == P.SAVED):
                self.close()
            elif key == OK and self.portal.state in (P.IDLE, P.FAILED):
                self.shown = now
                self.portal.restart(now + M.FAST)
        return True

    def hints(self, now):
        return ("enter" if self.portal.state in (P.IDLE, P.FAILED) else None), "back"

    def keep_on(self, now):
        return self.portal.running() and self.portal.state != P.SAVED

    def moving(self, now):
        since = self.changed if self.portal.state in STEPS else self.shown
        return since is not None and M.active(now, since, M.BASE)

    def interval(self, now):
        return M.FRAME_MS if self.moving(now) else 0

    # --- drawing --------------------------------------------------------------------------------
    def draw(self, fb, now):
        st = self.portal.state
        if st in STEPS:
            self._picture(fb, self.pics[st], now)
            self._steps(fb, STEPS[st])
            self._words(fb, st)
        elif st == P.SAVED:
            self._saved(fb)
        elif st == P.START:
            self._note(fb, now, "wifi", tr("ph_start"), None)
        elif st == P.IDLE:
            self._note(fb, now, "wifi", tr("ph_idle"), tr("ph_idle2"))
        else:
            self._note(fb, now, "warn", tr("ph_fail"), tr("ph_fail2"))

    def _picture(self, fb, pic, now):
        fb.blit(pic, BOX_X, BOX_Y)
        h = M.tween(now, self.changed, M.BASE, 0, BOX)
        if h < BOX:
            fb.fill_rect(BOX_X, BOX_Y + h, BOX, BOX - h, 0)

    def _steps(self, fb, cur):
        x = COL
        for i in (1, 2, 3):
            if i == cur:
                gfx.rrect(fb, x, 1, 10, 10, 2, 1)
            T.S.draw(fb, str(i), x + 3, 3, 0 if i == cur else 1)
            x += 14

    def _words(self, fb, st):
        if st == P.JOIN:                                # label and value, twice, for typing it in
            T.S.draw(fb, tr("ph_join"), COL, 14)
            T.S.draw(fb, tr("ph_net"), COL, 27)
            T.M.draw(fb, P.SSID, COL, 35 - 1)
            T.S.draw(fb, tr("p_pw"), COL, 47)
            T.M.draw(fb, self.portal.password, COL, 55 - 1)
            return
        y = 16
        for line in tr("ph_open" if st == P.OPEN else "ph_form"):
            T.S.draw(fb, line, COL, y)
            y += 9
        if st == P.OPEN:
            T.S.draw(fb, tr("ph_or"), COL, 47)
            T.S.draw(fb, self.portal.ip, COL, 56)

    def _note(self, fb, now, icon, a, b):
        """Icon, a line, a smaller line: centred under the header like the message cards."""
        Wg.header(fb, tr("ph_title"))
        w, h = icons.size(icon)
        y = T.centre(7, T.BOTTOM, h + 6 + 7 + (12 if b else 0))
        icons.draw(fb, icon, T.CX - w // 2, y)
        hide = M.tween(now, self.shown, M.FAST, h, 0)
        if hide:
            fb.fill_rect(T.CX - w // 2, y, w, hide, 0)
        T.M.draw(fb, a, T.CX, y + h + 6 - 1, 1, CENTER)
        if b:
            T.S.draw(fb, b, T.CX, y + h + 6 + 7 + 6, 1, CENTER)

    def _saved(self, fb):
        Wg.header(fb, tr("ph_saved"), "st_ok")
        y = 13                      # the rows of the settings list: caps 7, pitch 13
        for label, val in P.summary(self.portal.values):
            x = T.M.draw(fb, label, T.LEFT, y - 1)
            T.M.draw(fb, fit(T.M, val, T.RIGHT - x - 6), T.RIGHT, y - 1, 1, RIGHT)
            y += 13
