# Design system: fonts, grid, Russian labels, number formatting. One place for all of it.
from ui.font import Font
from ui.fonts import dl, dm, dxl, f5x7, f6x10, f6x13b

W = 128
H = 64

# Grid. Content lives in x 1..118 (x 0 and 119..121 stay dark as a gutter), the rail
# x 122..127 holds the key hints and the page indicator. The two compass hints are 7 px wide
# (the calibration infinity needs a middle column for its crossing, the lock matches it):
# only they reach x 121, the gutter there is still 2 px (119..120). Vertically the first cap row is
# y 1 and the last one y 61: headers sit on TOP, bottom rows end on BOTTOM, and big
# numbers are centred in what is left between them.
LEFT = 1            # left edge of text and icons
RIGHT = 119         # x for right-aligned text (ink ends at 118)
CX = 60             # centre of the content area
TOP = 1             # first cap row (header text drawn at y = TOP)
BOTTOM = 61         # last cap row of a bottom line
RAIL = 122
HEADER_H = 9        # header band: caps 1..6, descenders to 7, one blank row

# Key hint icons sit next to the physical keys (# and * are the lower two on the module)
HINT_OK_Y = 41
HINT_BACK_Y = 55
HINT_X = 122

S = Font(f5x7)        # small caps labels: caps rows y..y+5
M = Font(f6x10)       # running text: caps rows y+1..y+7
B = Font(f6x13b)      # emphasised values: caps rows y+2..y+10
XL = Font(dxl)        # clock digits, 32 px
L = Font(dl)          # stopwatch / timer digits, 24 px
DM = Font(dm)         # medium digits, 16 px

# draw y that puts the last cap row of a font on row `b`
S_UP = 5
M_UP = 7
B_UP = 10

WEEKDAYS = ("ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС")
MONTHS = ("ЯНВ", "ФЕВ", "МАР", "АПР", "МАЙ", "ИЮН", "ИЮЛ", "АВГ", "СЕН", "ОКТ", "НОЯ", "ДЕК")


def centre(top, bottom, h):
    """y that centres a block of height h between rows top..bottom (inclusive)."""
    return top + (bottom - top + 1 - h) // 2


def fixed1(v10):
    """Tenths to text with the Russian decimal comma: 234 -> '23,4', -52 -> '-5,2'.
    Only for the S / M / B fonts: the digit fonts have no comma (times keep their '.')."""
    sign = "-" if v10 < 0 else ""
    v = -v10 if v10 < 0 else v10
    return "%s%d,%d" % (sign, v // 10, v % 10)


def signed1(v10):
    return ("+" if v10 > 0 else "") + fixed1(v10) if v10 else "0,0"


def deg3(h10):
    """Heading tenths -> '007'."""
    return "%03d" % ((h10 + 5) // 10 % 360)
