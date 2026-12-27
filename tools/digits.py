"""Procedural big digits: vector skeletons rasterised into firmware font modules.

    python tools/digits.py STYLE HEIGHT STROKE NAME [--width W] [--gap G] [--out DIR]

STYLE: geo  - geometric, round bowls (pill 0, curved 6/9)
       seg  - continuous segments with rounded corners (calm "digital" look)
Every glyph is a set of centre-line strokes; a pixel is ink when its centre lies within
STROKE/2 of a stroke, so stroke weight is identical everywhere. Straight strokes are
snapped to the pixel grid, which keeps verticals and horizontals crisp.
"""
import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fontconv import OUT_DIR, write_module  # noqa: E402

CHARS = "0123456789:.-° "


# ----- primitives: ("seg", x0, y0, x1, y1) | ("arc", cx, cy, rx, ry, a0, a1) | ("dot", cx, cy, r)
#       | ("box", x0, y0, x1, y1): whole pixels x0..x1, y0..y1 inclusive (exact punctuation)
def box(x0, y0, x1, y1):
    return ("box", x0, y0, x1, y1)


def seg(x0, y0, x1, y1):
    return ("seg", x0, y0, x1, y1)


def arc(cx, cy, rx, ry, a0, a1):
    """Elliptic arc, angles in degrees, clockwise on screen (y down), a0 < a1."""
    return ("arc", cx, cy, rx, ry, a0, a1)


def dot(cx, cy, r):
    return ("dot", cx, cy, r)


def arc_pt(cx, cy, rx, ry, a):
    t = math.radians(a)
    return cx + rx * math.cos(t), cy + ry * math.sin(t)


def flatten(prim):
    """Arcs become short segments; returns list of segments and dots."""
    if prim[0] != "arc":
        return [prim]
    _, cx, cy, rx, ry, a0, a1 = prim
    n = max(8, int(abs(a1 - a0) / 3))
    pts = [arc_pt(cx, cy, rx, ry, a0 + (a1 - a0) * i / n) for i in range(n + 1)]
    return [seg(*pts[i], *pts[i + 1]) for i in range(n)]


def dist_seg(px, py, x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L2))
    qx, qy = x0 + t * dx, y0 + t * dy
    return math.hypot(px - qx, py - qy)


def rasterize(prims, W, H, t):
    flat = [s for p in prims for s in flatten(p)]
    lim = t / 2 + 0.02
    grid = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            px, py = x + 0.5, y + 0.5
            for p in flat:
                if p[0] == "seg":
                    d = dist_seg(px, py, *p[1:])
                    if d <= lim:
                        grid[y][x] = 1
                        break
                elif p[0] == "box":
                    if p[1] <= x <= p[3] and p[2] <= y <= p[4]:
                        grid[y][x] = 1
                        break
                else:  # dot: filled disc of radius r
                    if math.hypot(px - p[1], py - p[2]) <= p[3] + 0.02:
                        grid[y][x] = 1
                        break
    return grid


def rot180(prims, W, H):
    out = []
    for p in prims:
        if p[0] == "seg":
            out.append(seg(W - p[1], H - p[2], W - p[3], H - p[4]))
        elif p[0] == "arc":
            out.append(arc(W - p[1], H - p[2], p[3], p[4], p[5] + 180, p[6] + 180))
        else:
            out.append(dot(W - p[1], H - p[2], p[3]))
    return out


def snap(v, t):
    """Snap a stroke centre so the stroke covers whole pixels."""
    off = (t % 2) * 0.5
    return math.floor(v - off + 0.5) + off


# ----- style: geometric ---------------------------------------------------------------
def style_geo(W, H, t):
    h2 = t / 2
    L, R, Tp, B = h2, W - h2, h2, H - h2
    w, h = R - L, B - Tp
    cx, rx = (L + R) / 2, w / 2
    my = snap((Tp + B) / 2, t)
    g = {}
    g["0"] = [arc(cx, Tp + rx, rx, rx, 180, 360), seg(L, Tp + rx, L, B - rx),
              seg(R, Tp + rx, R, B - rx), arc(cx, B - rx, rx, rx, 0, 180)]
    x1 = snap(cx + w * 0.12, t)
    g["1"] = [seg(x1, Tp, x1, B), seg(x1, Tp, x1 - w * 0.45, Tp + h * 0.22)]
    end = arc_pt(cx, Tp + rx, rx, rx, 392)
    g["2"] = [arc(cx, Tp + rx, rx, rx, 192, 392), seg(end[0], end[1], L, B), seg(L, B, R, B)]
    ru = (my - Tp) / 2
    rl = (B - my) / 2
    g["3"] = [arc(cx, Tp + ru, rx * 0.9, ru, 205, 450), arc(cx, B - rl, rx, rl, 270, 520)]
    x4 = snap(L + w * 0.74, t)
    y4 = snap(Tp + h * 0.68, t)
    g["4"] = [seg(x4, Tp, x4, B), seg(x4, Tp, L, y4), seg(L, y4, R, y4)]
    r5 = h * 0.31
    c5 = B - r5
    p5 = arc_pt(cx, c5, rx, r5, 208)
    xl5 = snap(L + w * 0.06, t)
    g["5"] = [seg(R, Tp, xl5, Tp), seg(xl5, Tp, p5[0], p5[1]), arc(cx, c5, rx, r5, 208, 518)]
    r6 = h * 0.31
    c6 = B - r6
    g["6"] = [arc(cx, c6, rx, r6, 0, 360), arc(R, c6, w, c6 - Tp, 180, 254)]
    g["7"] = [seg(L, Tp, R, Tp), seg(R, Tp, L + w * 0.28, B)]
    ru8 = h * 0.235
    rl8 = h / 2 - ru8
    g["8"] = [arc(cx, Tp + ru8, rx * 0.86, ru8, 0, 360), arc(cx, B - rl8, rx, rl8, 0, 360)]
    g["9"] = rot180(g["6"], W, H)
    return g


# ----- style: rounded segments ------------------------------------------------------------
def rpath(points, rc):
    """Axis-aligned polyline with every inner corner rounded by radius rc."""
    prims = []
    cur = points[0]
    for i in range(1, len(points) - 1):
        p, n = points[i], points[i + 1]
        d0 = (sign(p[0] - cur[0]), sign(p[1] - cur[1]))
        d1 = (sign(n[0] - p[0]), sign(n[1] - p[1]))
        a = (p[0] - d0[0] * rc, p[1] - d0[1] * rc)
        b = (p[0] + d1[0] * rc, p[1] + d1[1] * rc)
        prims.append(seg(cur[0], cur[1], a[0], a[1]))
        cx, cy = a[0] + d1[0] * rc, a[1] + d1[1] * rc     # fillet centre
        a0 = math.degrees(math.atan2(a[1] - cy, a[0] - cx))
        a1 = math.degrees(math.atan2(b[1] - cy, b[0] - cx))
        if (a1 - a0) % 360 > 180:
            a0, a1 = a1, a0
        a1 = a0 + (a1 - a0) % 360
        prims.append(arc(cx, cy, rc, rc, a0, a1))
        cur = b
    prims.append(seg(cur[0], cur[1], points[-1][0], points[-1][1]))
    return prims


def sign(v):
    return (v > 0) - (v < 0)


def style_seg(W, H, t):
    h2 = t / 2
    L, R, Tp, B = h2, W - h2, h2, H - h2
    M = snap((Tp + B) / 2, t)
    rc = max(1.0, t * 0.9)
    g = {}
    g["0"] = rpath([(L, M), (L, Tp), (R, Tp), (R, B), (L, B), (L, M)], rc)
    g["1"] = [seg(R, Tp, R, B)]
    g["2"] = rpath([(L, Tp), (R, Tp), (R, M), (L, M), (L, B), (R, B)], rc)
    g["3"] = rpath([(L, Tp), (R, Tp), (R, B), (L, B)], rc) + [seg(L + t, M, R, M)]
    g["4"] = rpath([(L, Tp), (L, M), (R, M)], rc) + [seg(R, Tp, R, B)]
    g["5"] = rpath([(R, Tp), (L, Tp), (L, M), (R, M), (R, B), (L, B)], rc)
    g["6"] = rpath([(R, Tp), (L, Tp), (L, B), (R, B), (R, M), (L, M)], rc)
    g["7"] = rpath([(L, Tp), (R, Tp), (R, B)], rc)
    g["8"] = rpath([(L, M), (L, Tp), (R, Tp), (R, B), (L, B), (L, M)], rc) + [seg(L, M, R, M)]
    g["9"] = rpath([(R, M), (L, M), (L, Tp), (R, Tp), (R, B), (L, B)], rc)
    return g


STYLES = {"geo": style_geo, "seg": style_seg}


def punctuation(H, t, W):
    """Colon, dot, minus, degree and space, shared by all styles.
    The colon and the dot are exact squares as wide as the stroke: rasterised discs with
    fractional centres came out lopsided (a 1 px nub, the lower colon dot 1.5 px low)."""
    d = max(2, int(round(t)))                   # dot side = stroke weight
    cw = d + 2                                  # 1 px air either side
    g = 2 * ((H + 4) // 8)                      # gap between the colon dots: a quarter of the
    top = (H - 2 * d - g) // 2                  # height, even so the pair centres exactly
    return {
        ":": (cw, [box(1, top, d, top + d - 1), box(1, top + d + g, d, top + 2 * d + g - 1)]),
        ".": (cw, [box(1, H - d, d, H - 1)]),   # sits on the baseline like the digits
        # centred on the colon pair; an odd stroke rounds up (optical centre sits high)
        "-": (max(4, W * 2 // 3), [box(0, (H - d) // 2, max(4, W * 2 // 3) - 1, (H - d) // 2 + d - 1)]),
        "°": (int(H * 0.3) + 1, [arc(H * 0.15 + 0.5, H * 0.15 + 0.5, H * 0.15 - t / 4,
                                     H * 0.15 - t / 4, 0, 360)]),
        " ": (max(3, W // 3), []),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("style", choices=sorted(STYLES))
    ap.add_argument("height", type=int)
    ap.add_argument("stroke", type=float)
    ap.add_argument("name")
    ap.add_argument("--width", type=int, help="digit cell width (default 0.56*height)")
    ap.add_argument("--gap", type=int, default=0, help="spacing between glyphs")
    ap.add_argument("--out", default=OUT_DIR)
    a = ap.parse_args()
    H, t = a.height, a.stroke
    W = a.width or int(round(H * 0.56))
    shapes = STYLES[a.style](W, H, t)
    cells = {}
    for ch in CHARS:
        if ch in shapes:
            cells[ch] = rasterize(shapes[ch], W, H, t)
        else:
            w, prims = punctuation(H, t, W)[ch]
            cells[ch] = rasterize(prims, w, H, t) if prims else [[0] * w for _ in range(H)]
    note = "procedural digits: style=%s height=%d stroke=%g width=%d" % (a.style, H, t, W)
    gap = a.gap if a.gap else max(1, int(round(H / 10)))
    path, n, size = write_module(a.name, cells, H, H, gap, note, a.out)
    print("%s: %d glyphs, %d bytes" % (path, n, size))


if __name__ == "__main__":
    main()
