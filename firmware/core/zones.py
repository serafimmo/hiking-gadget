# Cities offered in Settings: each one sets the time zone and the place for sunrise and sunset.
# Russian cities first (no DST since 2014), then a few popular ones. Tuple: (id, city, offset
# label, std offset minutes, DST rule, latitude, longitude), coordinates in 1/100 degree,
# north and east positive. Other languages: ui/lang/<code>.py "cities".
from core.timeutil import DST_EU, DST_NONE, DST_US

ZONES = (
    ("kgd", "Kaliningrad", "UTC+2", 120, DST_NONE, 5471, 2051),
    ("msk", "Moscow", "UTC+3", 180, DST_NONE, 5575, 3762),
    ("led", "Petersburg", "UTC+3", 180, DST_NONE, 5994, 3031),
    ("kzn", "Kazan", "UTC+3", 180, DST_NONE, 5579, 4912),
    ("aer", "Sochi", "UTC+3", 180, DST_NONE, 4360, 3973),
    ("sam", "Samara", "UTC+4", 240, DST_NONE, 5320, 5015),
    ("ekb", "Ekaterinburg", "UTC+5", 300, DST_NONE, 5684, 6061),
    ("oms", "Omsk", "UTC+6", 360, DST_NONE, 5499, 7337),
    ("nsk", "Novosibirsk", "UTC+7", 420, DST_NONE, 5503, 8292),
    ("irk", "Irkutsk", "UTC+8", 480, DST_NONE, 5229, 10430),
    ("yak", "Yakutsk", "UTC+9", 540, DST_NONE, 6203, 12973),
    ("vvo", "Vladivostok", "UTC+10", 600, DST_NONE, 4312, 13189),
    ("mag", "Magadan", "UTC+11", 660, DST_NONE, 5957, 15080),
    ("pkc", "Kamchatka", "UTC+12", 720, DST_NONE, 5302, 15865),
    ("utc", "UTC", "UTC", 0, DST_NONE, 5148, 0),
    ("lon", "London", "UTC+0", 0, DST_EU, 5151, -13),
    ("ber", "Berlin", "UTC+1", 60, DST_EU, 5252, 1340),
    ("ath", "Athens", "UTC+2", 120, DST_EU, 3798, 2373),
    ("ist", "Istanbul", "UTC+3", 180, DST_NONE, 4101, 2898),
    ("dxb", "Dubai", "UTC+4", 240, DST_NONE, 2520, 5527),
    ("tas", "Tashkent", "UTC+5", 300, DST_NONE, 4130, 6924),
    ("ala", "Almaty", "UTC+5", 300, DST_NONE, 4324, 7689),
    ("bkk", "Bangkok", "UTC+7", 420, DST_NONE, 1376, 10050),
    ("pek", "Beijing", "UTC+8", 480, DST_NONE, 3990, 11641),
    ("tyo", "Tokyo", "UTC+9", 540, DST_NONE, 3568, 13969),
    ("nyc", "New York", "UTC-5", -300, DST_US, 4071, -7401),
    ("lax", "Los Angeles", "UTC-8", -480, DST_US, 3405, -11824),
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
