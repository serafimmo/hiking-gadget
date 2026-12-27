# Integer-only drawing primitives on top of FrameBuffer.fill_rect / pixel. No floats and
# no framebuf.line/ellipse: every pixel is computed here, so the PC simulator and the
# device produce identical images. Angles are in 1/16 degree, sub-pixel coordinates in 1/16 px.

SCREEN_H = 64

# sin(0..90 deg) * 16384
_SIN = (0, 286, 572, 857, 1143, 1428, 1713, 1997, 2280, 2563, 2845, 3126, 3406, 3686, 3964,
        4240, 4516, 4790, 5063, 5334, 5604, 5872, 6138, 6402, 6664, 6924, 7182, 7438, 7692,
        7943, 8192, 8438, 8682, 8923, 9162, 9397, 9630, 9860, 10087, 10311, 10531, 10749,
        10963, 11174, 11381, 11585, 11786, 11982, 12176, 12365, 12551, 12733, 12911, 13085,
        13255, 13421, 13583, 13741, 13894, 14044, 14189, 14330, 14466, 14598, 14726, 14849,
        14968, 15082, 15191, 15296, 15396, 15491, 15582, 15668, 15749, 15826, 15897, 15964,
        16026, 16083, 16135, 16182, 16225, 16262, 16294, 16322, 16344, 16362, 16374, 16382,
        16384, 16384)


def _qsin(r):
    i = r >> 4
    s0 = _SIN[i]
    return s0 + (((_SIN[i + 1] - s0) * (r & 15)) >> 4)


def sin16(a):
    """sin of a (1/16 degree) as Q14."""
    a %= 5760
    if a < 1440:
        return _qsin(a)
    if a < 2880:
        return _qsin(2880 - a)
    if a < 4320:
        return -_qsin(a - 2880)
    return -_qsin(5760 - a)


def cos16(a):
    return sin16(a + 1440)


def polar16(cx16, cy16, r16, a):
    """Point at angle a (0 = up, clockwise, 1/16 deg) and radius r16 around (cx16, cy16)."""
    return cx16 + ((r16 * sin16(a)) >> 14), cy16 - ((r16 * cos16(a)) >> 14)


def isqrt(n):
    if n <= 0:
        return 0
    x = n
    y = (x + 1) >> 1
    while y < x:
        x = y
        y = (x + n // x) >> 1
    return x


def hline(fb, x, y, w, c=1):
    fb.fill_rect(x, y, w, 1, c)


def vline(fb, x, y, h, c=1):
    fb.fill_rect(x, y, 1, h, c)


def rect(fb, x, y, w, h, c=1):
    fb.fill_rect(x, y, w, 1, c)
    fb.fill_rect(x, y + h - 1, w, 1, c)
    fb.fill_rect(x, y + 1, 1, h - 2, c)
    fb.fill_rect(x + w - 1, y + 1, 1, h - 2, c)


def _insets(r):
    return [r - isqrt(r * r - (r - k) * (r - k)) for k in range(r)]


_INSET_CACHE = {}


def insets(r):
    v = _INSET_CACHE.get(r)
    if v is None:
        v = _insets(r)
        _INSET_CACHE[r] = v
    return v


def rrect(fb, x, y, w, h, r, c=1, fill=True):
    """Rounded rectangle; r is clipped to fit."""
    r = min(r, w >> 1, h >> 1)
    if r <= 0:
        if fill:
            fb.fill_rect(x, y, w, h, c)
        else:
            rect(fb, x, y, w, h, c)
        return
    ins = insets(r)
    if fill:
        for k in range(r):
            fb.fill_rect(x + ins[k], y + k, w - 2 * ins[k], 1, c)
            fb.fill_rect(x + ins[k], y + h - 1 - k, w - 2 * ins[k], 1, c)
        fb.fill_rect(x, y + r, w, h - 2 * r, c)
        return
    fb.fill_rect(x + ins[0], y, w - 2 * ins[0], 1, c)
    fb.fill_rect(x + ins[0], y + h - 1, w - 2 * ins[0], 1, c)
    for k in range(1, r):
        a = ins[k]
        run = max(1, ins[k - 1] - a)
        for yy in (y + k, y + h - 1 - k):
            fb.fill_rect(x + a, yy, run, 1, c)
            fb.fill_rect(x + w - a - run, yy, run, 1, c)
    fb.fill_rect(x, y + r, 1, h - 2 * r, c)
    fb.fill_rect(x + w - 1, y + r, 1, h - 2 * r, c)


def line(fb, x0, y0, x1, y1, c=1):
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        fb.pixel(x0, y0, c)
        if x0 == x1 and y0 == y1:
            return
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def disc(fb, cx, cy, r, c=1):
    rr = r * r + r
    for dy in range(-r, r + 1):
        dx = isqrt(rr - dy * dy)
        fb.fill_rect(cx - dx, cy + dy, 2 * dx + 1, 1, c)


def ring(fb, cx, cy, ro, ri, c=1):
    """Filled annulus between radii ri < ro (pixel centred at cx, cy)."""
    oo = ro * ro + ro
    ii = ri * ri + ri
    for dy in range(-ro, ro + 1):
        d2 = dy * dy
        xo = isqrt(oo - d2)
        if ii - d2 >= 0 and ri > 0:
            xi = isqrt(ii - d2)
            fb.fill_rect(cx - xo, cy + dy, xo - xi, 1, c)
            fb.fill_rect(cx + xi + 1, cy + dy, xo - xi, 1, c)
        else:
            fb.fill_rect(cx - xo, cy + dy, 2 * xo + 1, 1, c)


def poly(fb, pts, c=1):
    """Filled polygon, vertices in 1/16 px; a pixel is in when its centre is inside."""
    n = len(pts)
    ymin = pts[0][1]
    ymax = ymin
    for p in pts:
        if p[1] < ymin:
            ymin = p[1]
        if p[1] > ymax:
            ymax = p[1]
    y = max(0, (ymin + 7) >> 4)
    yend = min(SCREEN_H - 1, (ymax - 8) >> 4)
    while y <= yend:
        yc = (y << 4) + 8
        xs = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= yc < y1) or (y1 <= yc < y0):
                xs.append(x0 + (yc - y0) * (x1 - x0) // (y1 - y0))
        xs.sort()
        for j in range(0, len(xs) - 1, 2):
            xa = (xs[j] + 7) >> 4
            xb = (xs[j + 1] + 7) >> 4
            if xb > xa:
                fb.fill_rect(xa, y, xb - xa, 1, c)
        y += 1


def dots_h(fb, x, y, w, step=2, c=1):
    """Dotted horizontal line (a 'dim' separator on a 1-bit panel)."""
    for i in range(0, w, step):
        fb.pixel(x + i, y, c)


def dots_v(fb, x, y, h, step=2, c=1):
    for i in range(0, h, step):
        fb.pixel(x, y + i, c)


def bar(fb, x, y, w, h, permille, c=1):
    """Progress bar: thin track with a solid fill."""
    fill = w * max(0, min(1000, permille)) // 1000
    if fill:
        fb.fill_rect(x, y, fill, h, c)
    if fill < w:
        odd = fill & 1                      # keep the dots on even columns, inside x..x+w-1
        dots_h(fb, x + fill + odd, y + h // 2, w - fill - odd, 2, c)
