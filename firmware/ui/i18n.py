# UI texts: tr("key") in the current language. Tables live in ui/lang/<code>.py; Russian is
# the default, always loaded and complete, English is an option and falls back to it key by
# key. Screens ask for a text every time they draw, so a language change needs no restart.
from ui.lang import ru

NAMES = (("ru", "Русский"), ("en", "English"))
DEFAULT = "ru"
RU_ZONES = ("kgd", "msk", "led", "kzn", "aer", "sam", "ekb", "oms", "nsk", "irk", "yak", "vvo",
            "mag", "pkc")               # Russians read these zones as an offset from Moscow

_code = DEFAULT
_tab = ru.T


def use(code):
    """Switch the language; an unknown code means the default."""
    global _code, _tab
    if code == "en":
        from ui.lang import en
        _code, _tab = code, en.T
    else:
        _code, _tab = DEFAULT, ru.T


def code():
    return _code


def tr(key):
    v = _tab.get(key)
    return ru.T[key] if v is None else v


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
