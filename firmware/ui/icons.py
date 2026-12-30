# 1-bit icons as ASCII art ('#' = lit). Parsed once into FrameBuffers on first use.
# One set, one rule book (docs/DESIGN.md, "Icons"):
# - every line is 1 px like the S / M fonts (arrows, check, cross, arcs, bars, poles);
# - shapes with area are solid (triangles, lock body, bell, warning sign), details cut 1 px;
# - vessels with a level are a 1 px contour plus a solid fill (battery, hourglass, thermometer,
#   humidity drop); the dew point is the same drop left empty;
# - diagonals are 45 degrees or a steady 1:2, symmetric marks have an odd width;
# - the role sets the height: key hints 7 / 5 / 3 rows, header marks 6, inline marks the cap
#   height of the neighbouring font, a card icon the cap height of the text under it.
import framebuf

ART = {
    # key hints: centred on the axis of the rail (widgets.rail_x) and on the 7-row key slot, so
    # every hint has an odd height. Tall marks 7 rows, flat line marks (back, ok, close, calib) 5.
    "play": ("#...", "##..", "###.", "####", "###.", "##..", "#..."),
    "pause": ("#..#", "#..#", "#..#", "#..#", "#..#", "#..#", "#..#"),   # the box of play
    "reset": ("#....#", "#...##", "#..###", "#.####", "#..###", "#...##", "#....#"),  # to start
    "lap": ("#....", "###..", "#####", "###..", "#....", "#....", "#...."),   # pennant: the
    # checkered flag read as the letter P at real size
    "next": ("#.#...", ".#.#..", "..#.#.", "...#.#", "..#.#.", ".#.#..", "#.#..."),
    "plus1": (".....#", "....##", ".#...#", "###..#", ".#...#", ".....#", ".....#"),  # +1 min
    "ok": (".....#", "....#.", "...#..", "#.#...", ".#...."),
    "back": ("..#...", ".#....", "######", ".#....", "..#..."),
    "enter": (".....#", ".....#", "..#..#", ".#...#", "######", ".#....", "..#..."),
    "close": ("#...#", ".#.#.", "..#..", ".#.#.", "#...#"),   # release the bearing; an open
    # lock at 7x7 read as a letter
    # the two compass hints are 7 wide (theme.py allows it): the infinity needs a middle column
    # for its crossing (at 6 px it read as "oo"), the lock matches it and the 7x7 warn mark
    "lock": ("..###..", ".#...#.", ".#...#.", "#######", "###.###", "###.###", ".#####."),
    "calib": (".#...#.", "#.#.#.#", "#..#..#", "#.#.#.#", ".#...#."),   # figure eight
    "moon": ("..###.", ".###..", "###...", "###...", "###...", ".###..", "..###."),   # crescent
    # value stepping while editing: next to the up / down keys, in the rail
    "up": ("..#..", ".###.", "#####"),
    "down": ("#####", ".###.", "..#.."),
    # list marks: the running lap (solid) and an action row (line)
    "chev": ("#..", ".#.", "..#", ".#.", "#.."),
    "tri": ("#..", "##.", "###", "##.", "#.."),
    # status marks, cap height of the small font (6 rows) so they sit on the header line
    "st_play": ("#..", "##.", "###", "###", "##.", "#.."),
    "st_pause": ("#.#", "#.#", "#.#", "#.#", "#.#", "#.#"),
    "st_timer": ("#####", "#...#", ".#.#.", "..#..", ".###.", "#####"),   # hourglass
    "st_ok": ("......#", ".....#.", "....#..", "#..#...", ".##....", ".#....."),
    # climate row, cap height of the running font (7 rows)
    "thermo": (".###.", ".#.#.", ".#.#.", ".###.", "#####", "#####", ".###."),
    "drop": ("..#..", "..#..", ".#.#.", "#...#", "#####", "#####", ".###."),
    "dew": ("..#..", "..#..", ".#.#.", "#...#", "#...#", "#...#", ".###."),
    # inline next to the small font on the compass panel, and above running text in cards
    "warn": ("...#...", "..###..", "..#.#..", ".##.##.", ".#####.", "###.###", "#######"),
    # the sun on the compass card: a 3x3 disc and eight loose rays, nothing like the lock index
    "card_sun": ("...#...", ".#...#.", "..###..", "#.###.#", "..###..", ".#...#.", "...#..."),
    "wifi": ("..#####..", ".#.....#.", "#.......#", "...###...", "..#...#..", ".........",
             "....#...."),
    # big moments above the bold font: 9 rows like its caps
    "power": ("....#....", "..#.#.#..", ".#..#..#.", "#...#...#", "#.......#", "#.......#",
              "#.......#", ".#.....#.", "..#####.."),
    "bell": ("...###...", "..#####..", ".#######.", ".#######.", ".#######.", ".#######.",
             "#########", ".........", "...###..."),
}

_cache = {}

# palette for inverted icons (ink -> 0, background -> transparent)
_INV = framebuf.FrameBuffer(bytearray(1), 2, 1, framebuf.MONO_HLSB)
_INV.pixel(0, 0, 1)
_INV.pixel(1, 0, 0)


def get(name):
    """(FrameBuffer, width, height) for an icon."""
    ic = _cache.get(name)
    if ic is None:
        rows = ART[name]
        w, h = len(rows[0]), len(rows)
        buf = bytearray(((h + 7) >> 3) * w)
        fb = framebuf.FrameBuffer(buf, w, h, framebuf.MONO_VLSB)
        for y in range(h):
            r = rows[y]
            for x in range(w):
                if r[x] == "#":
                    fb.pixel(x, y, 1)
        ic = (fb, w, h)
        _cache[name] = ic
    return ic


def draw(fb, name, x, y, color=1):
    ic = get(name)
    if color:
        fb.blit(ic[0], x, y, 0)
    else:
        fb.blit(ic[0], x, y, 1, _INV)
    return ic[1]


def size(name):
    rows = ART[name]
    return len(rows[0]), len(rows)
