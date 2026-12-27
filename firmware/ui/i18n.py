# UI texts: tr("key") in the current language. Tables live in ui/lang/<code>.py; English is
# always loaded and complete, another language falls back to it key by key. Screens ask for
# a text every time they draw, so a language change needs no restart.
from ui.lang import en

NAMES = (("en", "English"), ("ru", "Русский"))
RU_ZONES = ("kgd", "msk", "led", "kzn", "aer", "sam", "ekb", "oms", "nsk", "irk", "yak", "vvo",
            "mag", "pkc")               # Russians read these zones as an offset from Moscow

_code = "en"
_tab = en.T


def use(code):
    """Switch the language; an unknown code means English."""
    global _code, _tab
    if code == "ru":
        from ui.lang import ru
        _code, _tab = code, ru.T
    else:
        _code, _tab = "en", en.T


def code():
    return _code


def tr(key):
    v = _tab.get(key)
    return en.T[key] if v is None else v


def lang_name(c):
    for k, name in NAMES:
        if k == c:
            return name
    return c


def city(zone):
    """City name of a zone tuple from core/zones.py."""
    return tr("cities").get(zone[0], zone[1])


def zone_label(zone):
    """Short offset label: 'UTC+3', in Russian 'МСК+2' for the Russian zones."""
    if _code == "ru" and zone[0] in RU_ZONES:
        d = (zone[3] - 180) // 60
        return "МСК%+d" % d if d else "МСК"
    return zone[2]
