# A small QR encoder: byte mode, error level L, versions 1 to 4 (up to 78 bytes), which is
# all a Wi-Fi string or a short address needs. ISO/IEC 18004; one error-correction block, so
# there is no interleaving. encode() returns the modules, draw() puts them on a lit card.
from ui import gfx

# version -> (data codewords, error-correction codewords), level L
CAPACITY = ((19, 7), (34, 10), (55, 15), (80, 20))
QUIET = 3           # light modules around the code (the panel has no room for the usual 4)


def _mul(a, b):
    """Product in GF(256) with the QR polynomial 0x11D."""
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        if a & 0x100:
            a ^= 0x11D
        b >>= 1
    return r


def _ecc(data, n):
    """n Reed-Solomon check bytes for data."""
    gen = [1]                               # product of (x - 2^i), highest power first
    root = 1
    for _ in range(n):
        gen.append(0)
        for j in range(len(gen) - 1, 0, -1):
            gen[j] ^= _mul(gen[j - 1], root)
        root = _mul(root, 2)
    rem = [0] * n
    for b in data:
        f = b ^ rem[0]
        rem = rem[1:] + [0]
        if f:
            for j in range(n):
                rem[j] ^= _mul(gen[j + 1], f)
    return rem


def _codewords(data):
    """(version, data and check bytes) of the smallest code that holds data."""
    n = len(data)
    for i in range(len(CAPACITY)):
        cap, ec = CAPACITY[i]
        if n + 2 <= cap:                    # 4 bits mode, 8 bits length, 4 bits terminator
            break
    else:
        raise ValueError("too long for a small QR code")
    out = [0x40 | n >> 4]                   # everything after the mode is shifted by a nibble
    prev = n & 15
    for b in data:
        out.append(prev << 4 | b >> 4)
        prev = b & 15
    out.append(prev << 4)
    pad = 0xEC
    while len(out) < cap:
        out.append(pad)
        pad ^= 0xEC ^ 0x11
    return i + 1, out + _ecc(out, ec)


def _masked(m, x, y):
    if m == 0:
        return (x + y) % 2 == 0
    if m == 1:
        return y % 2 == 0
    if m == 2:
        return x % 3 == 0
    if m == 3:
        return (x + y) % 3 == 0
    if m == 4:
        return (x // 3 + y // 2) % 2 == 0
    if m == 5:
        return x * y % 2 + x * y % 3 == 0
    if m == 6:
        return (x * y % 2 + x * y % 3) % 2 == 0
    return ((x + y) % 2 + x * y % 3) % 2 == 0


def _function_patterns(size, version):
    """Rows with the fixed patterns set; 2 = free for data."""
    g = [bytearray(b"\x02" * size) for _ in range(size)]
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):       # finders with their separators
        for y in range(max(0, cy - 4), min(size, cy + 5)):
            for x in range(max(0, cx - 4), min(size, cx + 5)):
                d = max(abs(x - cx), abs(y - cy))
                g[y][x] = 1 if d in (0, 1, 3) else 0
    for i in range(8, size - 8):                                # timing
        g[6][i] = g[i][6] = 1 - i % 2
    if version > 1:                                             # one alignment mark
        c = size - 7
        for y in range(c - 2, c + 3):
            for x in range(c - 2, c + 3):
                g[y][x] = 0 if max(abs(x - c), abs(y - c)) == 1 else 1
    _format(g, size, 0)                                         # reserves its place
    return g


def _format(g, size, mask):
    """Both copies of the 15 format bits (level L = 01, then the mask) and the dark module."""
    d = 8 | mask
    r = d
    for _ in range(10):
        r = r << 1 ^ (0x537 if r & 0x200 else 0)
    bits = (d << 10 | r) ^ 0x5412
    for i in range(15):
        b = bits >> i & 1
        # around the top-left finder, skipping the timing lines
        if i < 8:
            g[i if i < 6 else i + 1][8] = b
            g[8][size - 1 - i] = b
        else:
            g[8][7 if i == 8 else 14 - i] = b
            g[size - 15 + i][8] = b
    g[size - 8][8] = 1


def _fill(g, size, words):
    """Data bits in the zigzag from the bottom-right corner. Returns the data modules (x, y)."""
    cells = []
    x = size - 1
    up = True
    while x > 0:
        if x == 6:
            x -= 1
        for i in range(size):
            y = size - 1 - i if up else i
            for xx in (x, x - 1):
                if g[y][xx] == 2:
                    n = len(cells)
                    g[y][xx] = words[n >> 3] >> (7 - (n & 7)) & 1 if n >> 3 < len(words) else 0
                    cells.append((xx, y))
        up = not up
        x -= 2
    return cells


def _penalty(g, size):
    """The four rules of the standard: lower reads more reliably."""
    score = 0
    dark = 0
    prev = None
    for k in range(size):
        row = g[k]
        for line in (row, bytes([g[i][k] for i in range(size)])):
            run = 0
            last = 2
            hist = 0                        # last 11 modules as bits
            for i in range(size):
                v = line[i]
                if v == last:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    last = v
                    run = 1
                hist = (hist << 1 | v) & 0x7FF
                if i >= 10 and hist in (0x5D0, 0x05D):          # looks like a finder
                    score += 40
        dark += sum(row)
        if prev:
            for i in range(size - 1):
                if row[i] == row[i + 1] == prev[i] == prev[i + 1]:
                    score += 3
        prev = row
    n = size * size
    return score + abs(dark * 20 - n * 10) // n * 10


def encode(data, mask=None):
    """Bytes -> list of rows (bytearrays of 0 / 1, 1 = dark). mask None picks the best one."""
    version, words = _codewords(data)
    size = 17 + 4 * version
    base = _function_patterns(size, version)
    cells = _fill(base, size, words)
    best = None
    for m in range(8) if mask is None else (mask,):
        g = [bytearray(r) for r in base]
        for x, y in cells:
            if _masked(m, x, y):
                g[y][x] ^= 1
        _format(g, size, m)
        p = _penalty(g, size) if mask is None else 0
        if best is None or p < best[0]:
            best = (p, g)
    return best[1]


def side(rows, scale=2):
    """Edge of the lit card in px."""
    return (len(rows) + 2 * QUIET) * scale


def draw(fb, rows, x, y, scale=2):
    """Lit card with dark modules: phones read dark on light, not the inverse."""
    s = side(rows, scale)
    gfx.rrect(fb, x, y, s, s, 2)
    y += QUIET * scale
    for row in rows:
        xx = x + QUIET * scale
        for v in row:
            if v:
                fb.fill_rect(xx, y, scale, scale, 0)
            xx += scale
        y += scale
