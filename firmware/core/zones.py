# Time zones offered in Settings. Russian zones first (no DST since 2014), then a few
# popular world cities. Tuple: (id, city, short label, std offset minutes, DST rule).
from core.timeutil import DST_EU, DST_NONE, DST_US

ZONES = (
    ("kgd", "Калининград", "МСК-1", 120, DST_NONE),
    ("msk", "Москва", "МСК", 180, DST_NONE),
    ("sam", "Самара", "МСК+1", 240, DST_NONE),
    ("ekb", "Екатеринбург", "МСК+2", 300, DST_NONE),
    ("oms", "Омск", "МСК+3", 360, DST_NONE),
    ("nsk", "Новосибирск", "МСК+4", 420, DST_NONE),
    ("irk", "Иркутск", "МСК+5", 480, DST_NONE),
    ("yak", "Якутск", "МСК+6", 540, DST_NONE),
    ("vvo", "Владивосток", "МСК+7", 600, DST_NONE),
    ("mag", "Магадан", "МСК+8", 660, DST_NONE),
    ("pkc", "Камчатка", "МСК+9", 720, DST_NONE),
    ("utc", "UTC", "UTC", 0, DST_NONE),
    ("lon", "Лондон", "UTC+0", 0, DST_EU),
    ("ber", "Берлин", "UTC+1", 60, DST_EU),
    ("ath", "Афины", "UTC+2", 120, DST_EU),
    ("ist", "Стамбул", "UTC+3", 180, DST_NONE),
    ("dxb", "Дубай", "UTC+4", 240, DST_NONE),
    ("tas", "Ташкент", "UTC+5", 300, DST_NONE),
    ("ala", "Алматы", "UTC+5", 300, DST_NONE),
    ("bkk", "Бангкок", "UTC+7", 420, DST_NONE),
    ("pek", "Пекин", "UTC+8", 480, DST_NONE),
    ("tyo", "Токио", "UTC+9", 540, DST_NONE),
    ("nyc", "Нью-Йорк", "UTC-5", -300, DST_US),
    ("lax", "Лос-Анджелес", "UTC-8", -480, DST_US),
)

DEFAULT = "msk"


def find(zone_id):
    for z in ZONES:
        if z[0] == zone_id:
            return z
    for z in ZONES:
        if z[0] == DEFAULT:
            return z
    return ZONES[0]


def index(zone_id):
    for i, z in enumerate(ZONES):
        if z[0] == zone_id:
            return i
    return 1
