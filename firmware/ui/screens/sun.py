# Sun page (services/sun.py does the astronomy).
from ui import theme as T
from ui import widgets as Wg
from ui.i18n import tr
from ui.screens.base import Screen


class SunScreen(Screen):
    def draw(self, fb, now):
        Wg.header(fb, tr("sun"))
        T.M.draw(fb, "--:--", T.LEFT, T.BOTTOM - T.M_UP)
