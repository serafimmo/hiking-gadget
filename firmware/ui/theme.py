# Design system: fonts, grid, number formatting. One place for all of it (texts: ui/lang).
from ui.font import Font
from ui.fonts import dl, dm, dxl, f5x7, f6x10, f6x13b
from ui.i18n import tr

W = 128
H = 64

# Grid. One dark column at both edges of the glass (x 0 and 127). Content lives in x 1..116,
# x 117..120 is the gutter (less, and a value reads together with the hint next to it), the rail
# x 121..126 holds the key hints and the page indicator, all on one axis, x 123. The two compass
# hints are 7 px wide (the calibration infinity needs a middle column for its crossing, the lock
# matches it): only they reach x 120.
# A picture without hints (the clock, splash, message cards) owns the whole width, x 1..126,
# and is centred on the glass. Vertically the first cap row is y 1 and the last one y 61:
# headers sit on TOP, bottom rows end on BOTTOM, big numbers are centred in between.
LEFT = 1            # left edge of text and icons
RIGHT = 117         # x for right-aligned text (ink ends at 116)
CX = 59             # centre of the content area
WIDE = 127          # the same two for a picture without hints: ink ends at 126
WIDE_CX = 64
TOP = 1             # first cap row (header text drawn at y = TOP)
BOTTOM = 61         # last cap row of a bottom line
RAIL = 121          # first column of the rail
RAIL_CX = 123       # its axis
HEADER_H = 9        # header band: caps 1..6, descenders to 7, one blank row

# Key hint icons sit next to the physical keys (# and * are the lower two on the module)
HINT_OK_Y = 41
HINT_BACK_Y = 55
HOLD_DY = -3        # "hold for more": three dots, two blank rows above the icon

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


def centre(top, bottom, h):
    """y that centres a block of height h between rows top..bottom (inclusive)."""
    return top + (bottom - top + 1 - h) // 2


def fixed1(v10):
    """Tenths to text with the decimal mark of the language: 234 -> '23,4' (en '23.4').
    Only for the S / M / B fonts: the digit fonts have no comma (times keep their '.')."""
    sign = "-" if v10 < 0 else ""
    v = -v10 if v10 < 0 else v10
    return "%s%d%s%d" % (sign, v // 10, tr("dec"), v % 10)


def signed1(v10):
    return ("+" if v10 > 0 else "") + fixed1(v10)


def deg3(h10):
    """Heading tenths -> '007'."""
    return "%03d" % ((h10 + 5) // 10 % 360)


def volts(mv):
    """Millivolts to '3.92 V' (truncated to 10 mV)."""
    return tr("volts") % ("%d%s%02d" % (mv // 1000, tr("dec"), mv % 1000 // 10))


def date_str(f):
    """'MON 7 DEC' from timeutil.local_fields."""
    return "%s %d %s" % (tr("weekdays")[f[6]], f[2], tr("months")[f[1] - 1])
