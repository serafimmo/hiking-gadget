"""Convert BDF bitmap fonts into firmware font modules (firmware/ui/fonts/*.py).

    python tools/fontconv.py SRC.bdf NAME [--prop] [--space N] [--tabular]
                             [--ascent N] [--descent N] [--upper] [--chars STR]
                             [--override FILE]

Module format (read by firmware/ui/font.py, identical on PC and device):
    HEIGHT, ASCENT  line height and baseline (rows from the top)
    SPACING         blank columns added after every glyph
    CHARS           the characters, in storage order
    W               bytes: bitmap width of every glyph
    DATA            MONO_VLSB columns, ceil(HEIGHT/8) bytes per column, glyphs back to back
--prop trims every glyph to its ink and adds 1 px spacing (proportional text);
--tabular then gives all digits one common width so numbers do not jitter.

--override FILE replaces chosen glyphs with hand-drawn ASCII art (see tools/fonts/overrides.txt):
    [f6x10]                 section = module NAME the glyphs belong to
    glyph . @6              character, then the cell row of the first art line
    ##                      art: # = ink, . = blank; the art width becomes the glyph width
    ##
A blank line or the next "glyph" / "[name]" line ends the art; lines starting with ";" are comments.
"""
import argparse
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "firmware", "ui", "fonts")

ASCII = "".join(chr(c) for c in range(32, 127))
CYRILLIC = "".join(chr(c) for c in range(0x410, 0x450)) + "Ёё"
EXTRA = "°·×±…—«»№→←↑↓"
DEFAULT_CHARS = ASCII + CYRILLIC + EXTRA


def parse_bdf(path):
    """Return (ascent, descent, {codepoint: (dwidth, w, h, xoff, yoff, rows)})."""
    with open(path, encoding="latin-1") as f:
        lines = f.read().splitlines()
    ascent = descent = None
    glyphs = {}
    i = 0
    while i < len(lines):
        parts = lines[i].split()
        i += 1
        if not parts:
            continue
        key = parts[0]
        if key == "FONT_ASCENT":
            ascent = int(parts[1])
        elif key == "FONT_DESCENT":
            descent = int(parts[1])
        elif key == "STARTCHAR":
            enc = dw = bbx = None
            rows = []
            while True:
                p = lines[i].split()
                i += 1
                if p[0] == "ENCODING":
                    enc = int(p[1])
                elif p[0] == "DWIDTH":
                    dw = int(p[1])
                elif p[0] == "BBX":
                    bbx = tuple(int(v) for v in p[1:5])
                elif p[0] == "BITMAP":
                    while lines[i].strip() != "ENDCHAR":
                        rows.append(int(lines[i].strip(), 16))
                        i += 1
                    i += 1
                    break
            if enc is not None and enc >= 0 and bbx:
                w, h, xo, yo = bbx
                nbits = ((w + 7) // 8) * 8
                bits = [[(r >> (nbits - 1 - x)) & 1 for x in range(w)] for r in rows]
                glyphs[enc] = (dw, w, h, xo, yo, bits)
    if ascent is None or descent is None:
        raise ValueError("%s: FONT_ASCENT/FONT_DESCENT missing" % path)
    return ascent, descent, glyphs


def render_cell(g, ascent, height):
    """Place a BDF glyph into a (height x advance) grid aligned on the baseline."""
    dw, w, h, xo, yo, bits = g
    width = max(dw, xo + w)
    grid = [[0] * width for _ in range(height)]
    clipped = False
    for r in range(h):
        y = ascent - (yo + h) + r          # BDF rows go top-down from yoff+h above baseline
        for c in range(w):
            if not bits[r][c]:
                continue
            x = xo + c
            if 0 <= y < height and 0 <= x < width:
                grid[y][x] = 1
            else:
                clipped = True
    return grid, dw, clipped


def ink_span(grid):
    cols = [x for x in range(len(grid[0]) if grid else 0) if any(row[x] for row in grid)]
    return (cols[0], cols[-1] + 1) if cols else (0, 0)


def crop(grid, x0, x1):
    return [row[x0:x1] for row in grid]


def pad_center(grid, width):
    cur = len(grid[0]) if grid else 0
    left = (width - cur) // 2
    right = width - cur - left
    return [[0] * left + row + [0] * right for row in grid]


def to_vlsb(grid, height):
    pages = (height + 7) // 8
    width = len(grid[0]) if grid else 0
    out = bytearray(pages * width)
    for y in range(height):
        for x in range(width):
            if grid[y][x]:
                out[(y >> 3) * width + x] |= 1 << (y & 7)
    return bytes(out)


def build(glyphs, chars, ascent, descent, prop, space, tabular):
    height = ascent + descent
    cells = {}
    warnings = []
    for ch in chars:
        g = glyphs.get(ord(ch))
        if g is None:
            warnings.append("missing U+%04X" % ord(ch))
            continue
        grid, adv, clipped = render_cell(g, ascent, height)
        if clipped:
            warnings.append("clipped U+%04X" % ord(ch))
        if prop:
            if ch == " ":
                grid = [[0] * space for _ in range(height)]
            else:
                x0, x1 = ink_span(grid)
                grid = crop(grid, x0, x1) if x1 > x0 else [[0] * max(1, space) for _ in range(height)]
        else:
            grid = [row[:adv] + [0] * max(0, adv - len(row)) for row in grid]
        cells[ch] = grid
    if prop and tabular:
        digits = [c for c in "0123456789" if c in cells]
        tw = max(len(cells[c][0]) for c in digits)
        for c in digits:
            cells[c] = pad_center(cells[c], tw)
    return cells, warnings


def parse_overrides(path, name):
    """Return {char: (top_row, art_rows)} for the [name] section of an override file."""
    out = {}
    section = None
    cur = None
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f.read().splitlines(), 1):
            if line.startswith(";"):
                continue
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                section, cur = s[1:-1], None
            elif line.startswith("glyph "):
                tok = line[6:].split()
                if len(tok) != 2 or len(tok[0]) != 1 or not tok[1].startswith("@"):
                    raise ValueError("%s:%d: expected 'glyph <char> @<row>'" % (path, n))
                cur = (tok[0], int(tok[1][1:]), [])
                if section == name:
                    out[cur[0]] = (cur[1], cur[2])
            elif not s:
                cur = None
            elif cur is not None:
                if set(s) - set("#."):
                    raise ValueError("%s:%d: art rows may only contain '#' and '.'" % (path, n))
                cur[2].append(s)
            else:
                raise ValueError("%s:%d: stray line" % (path, n))
    return out


def apply_overrides(cells, overrides, height):
    """Replace cells[ch] by the art, placed at its top row in a full-height grid."""
    for ch, (top, art) in overrides.items():
        if ch not in cells:
            raise ValueError("override for %r: character is not in the font" % ch)
        if not art:
            raise ValueError("override for %r: no art rows" % ch)
        width = len(art[0])
        if any(len(r) != width for r in art) or top < 0 or top + len(art) > height:
            raise ValueError("override for %r: ragged art or outside the %d-row cell" % (ch, height))
        grid = [[0] * width for _ in range(height)]
        for r, row in enumerate(art):
            grid[top + r] = [1 if c == "#" else 0 for c in row]
        cells[ch] = grid


def py_str(s):
    out = []
    for ch in s:
        if ch in "\\\"":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def py_bytes(b, indent="    "):
    hexs = "".join("\\x%02x" % v for v in b)
    chunks = [hexs[i:i + 96] for i in range(0, len(hexs), 96)] or [""]
    return "(\n" + "\n".join('%sb"%s"' % (indent, c) for c in chunks) + "\n)"


def write_module(name, cells, ascent, height, spacing, note, out_dir=OUT_DIR):
    chars = "".join(cells)
    widths = bytes(len(cells[c][0]) for c in chars)
    data = b"".join(to_vlsb(cells[c], height) for c in chars)
    path = os.path.join(out_dir, name + ".py")
    os.makedirs(out_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Generated by tools/fontconv.py - do not edit.\n# %s\n" % note)
        f.write("HEIGHT = %d\nASCENT = %d\nSPACING = %d\n" % (height, ascent, spacing))
        f.write("CHARS = %s\n" % py_str(chars))
        f.write("W = %s\n" % py_bytes(widths))
        f.write("DATA = %s\n" % py_bytes(data))
    return path, len(chars), len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("name")
    ap.add_argument("--prop", action="store_true", help="trim glyphs, 1 px spacing")
    ap.add_argument("--space", type=int, default=3, help="space width in --prop mode")
    ap.add_argument("--tabular", action="store_true", help="equal-width digits")
    ap.add_argument("--ascent", type=int, help="crop: rows above the baseline")
    ap.add_argument("--descent", type=int, help="crop: rows below the baseline")
    ap.add_argument("--upper", action="store_true", help="only upper case letters")
    ap.add_argument("--chars", help="explicit character set")
    ap.add_argument("--override", help="ASCII-art glyph override file (section [NAME])")
    ap.add_argument("--note", default="", help="license/source note for the header")
    ap.add_argument("--out", default=OUT_DIR, help="output directory")
    a = ap.parse_args()

    asc, desc, glyphs = parse_bdf(a.src)
    asc = a.ascent if a.ascent is not None else asc
    desc = a.descent if a.descent is not None else desc
    chars = a.chars or DEFAULT_CHARS
    if a.upper:
        chars = "".join(c for c in chars if not c.islower())
    cells, warns = build(glyphs, chars, asc, desc, a.prop, a.space, a.tabular)
    if a.override:
        apply_overrides(cells, parse_overrides(a.override, a.name), asc + desc)
    note = "%s from %s%s" % (a.note or "source", os.path.basename(a.src),
                             ", proportional" if a.prop else "")
    path, n, size = write_module(a.name, cells, asc, asc + desc, 1 if a.prop else 0, note, a.out)
    print("%s: %d glyphs, %d bytes of bitmap, height %d" % (path, n, size, asc + desc))
    for w in warns:
        print("  warning:", w)


if __name__ == "__main__":
    main()
