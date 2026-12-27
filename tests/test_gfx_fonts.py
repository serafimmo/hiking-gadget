"""Drawing primitives, fonts and the framebuf shim (semantics must match MicroPython)."""
import os
import random
import sys

import framebuf
from ui import gfx, icons
from ui import theme as T
from ui.font import CENTER, RIGHT


def new():
    buf = bytearray(1024)
    return buf, framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)


def lit(buf):
    return sum(bin(b).count("1") for b in buf)


def test_vlsb_layout_matches_ssd1306_pages():
    buf, fb = new()
    fb.pixel(3, 9, 1)                    # page 1, bit 1
    assert buf[128 + 3] == 0b10
    assert fb.pixel(3, 9) == 1 and fb.pixel(200, 9) is None


def test_fill_rect_clips():
    buf, fb = new()
    fb.fill_rect(-5, -5, 10, 10, 1)
    assert lit(buf) == 25
    fb.fill_rect(126, 62, 10, 10, 1)
    assert lit(buf) == 29


def test_blit_key_and_palette():
    buf, fb = new()
    sb = bytearray(1)
    src = framebuf.FrameBuffer(sb, 2, 1, framebuf.MONO_HLSB)
    src.pixel(0, 0, 1)                   # src = [1, 0]
    fb.fill(1)
    fb.blit(src, 0, 0, 0)                # key 0: only the lit pixel is copied
    assert fb.pixel(0, 0) == 1 and fb.pixel(1, 0) == 1
    pal = framebuf.FrameBuffer(bytearray(1), 2, 1, framebuf.MONO_HLSB)
    pal.pixel(0, 0, 1)
    pal.pixel(1, 0, 0)
    fb.blit(src, 0, 0, 1, pal)           # inverted ink; key compared AFTER the palette
    assert fb.pixel(0, 0) == 0 and fb.pixel(1, 0) == 1


def test_sin_table_and_polar():
    assert gfx.sin16(0) == 0 and gfx.sin16(1440) == 16384 and gfx.sin16(2880) == 0
    assert gfx.sin16(4320) == -16384 and gfx.cos16(0) == 16384
    assert gfx.sin16(-1440) == -16384
    x, y = gfx.polar16(0, 0, 160, 1440)  # 90 deg = right
    assert (x, y) == (160, 0)


def test_isqrt():
    for n in range(0, 5000):
        r = gfx.isqrt(n)
        assert r * r <= n < (r + 1) * (r + 1)


def test_disc_ring_rrect_are_symmetric():
    buf, fb = new()
    gfx.disc(fb, 30, 30, 6)
    n = lit(buf)
    assert 100 < n < 180
    for dy in range(-6, 7):
        for dx in range(-6, 7):
            assert fb.pixel(30 + dx, 30 + dy) == fb.pixel(30 - dx, 30 + dy) == fb.pixel(30 + dx, 30 - dy)
    buf, fb = new()
    gfx.rrect(fb, 10, 10, 20, 12, 3, 1, fill=False)
    assert fb.pixel(10, 10) == 0 and fb.pixel(20, 10) == 1 and fb.pixel(10, 16) == 1


def test_poly_triangle_area():
    buf, fb = new()
    gfx.poly(fb, ((0, 0), (320, 0), (0, 320)))       # right triangle 20x20 px
    assert 190 <= lit(buf) <= 210


def test_fonts_have_cyrillic_and_measure():
    for f in (T.S, T.M, T.B):
        for ch in "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя°":
            assert f.chars.find(ch) >= 0, ch
    assert T.L.width("00:00") > T.DM.width("00:00")
    assert T.M.width("") == 0


def test_text_alignment():
    buf, fb = new()
    end = T.M.draw(fb, "Тест", 100, 0, 1, RIGHT)
    assert end == 100
    buf2, fb2 = new()
    T.M.draw(fb2, "Тест", 50, 0, 1, CENTER)
    assert lit(buf) == lit(buf2) > 0


def test_icons_fit_the_hint_rail():
    for name in ("play", "pause", "lap", "reset", "next", "ok", "back", "enter", "lock", "close",
                 "calib", "up", "down"):
        w, h = icons.size(name)
        assert w <= (7 if name in ("calib", "lock") else 6) and h <= 7, name   # theme.py grid
        assert h % 2, name                       # odd height: centres exactly on the key slot
        assert any(r[-1] == "#" for r in icons.ART[name]), name   # ink reaches the right edge
    for name, rows in icons.ART.items():
        assert len(set(len(r) for r in rows)) == 1, name


def test_render_all_states_smoke(tmp_path):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "sim"))
    import render
    states = render.all_states(str(tmp_path))
    assert len(states) > 20
    assert all(len(b) == 1024 and any(b) for _, b in states)


def test_fast_blit_and_fill_match_the_plain_ones():
    """sim/framebuf.py: whole rows of bytes against pixel by pixel, clipped on every side."""
    rnd = random.Random(7)
    pal = [None] + [framebuf.FrameBuffer(bytearray([v << 6]), 2, 1, framebuf.MONO_HLSB)
                    for v in range(4)]

    def noise(w, h, extra):
        return bytearray(rnd.randrange(256) for _ in range((w + extra) * ((h + 7) >> 3)))
    for _ in range(3000):
        w, h, sw, sh = (rnd.randrange(1, 40) for _ in range(4))
        e, se = rnd.randrange(4), rnd.randrange(4)
        a, src = noise(w, h, e), noise(sw, sh, se)
        b = bytearray(a)
        fa, fb = (framebuf.FrameBuffer(m, w, h, framebuf.MONO_VLSB, w + e) for m in (a, b))
        fs = framebuf.FrameBuffer(src, sw, sh, framebuf.MONO_VLSB, sw + se)
        x, y, key = rnd.randrange(-45, 45), rnd.randrange(-45, 45), rnd.choice((-1, 0, 1))
        p = rnd.choice(pal)
        fa.blit(fs, x, y, key, p)
        fb.blit_slow(fs, x, y, key, p)
        assert a == b, (w, h, sw, sh, x, y, key)
        rw, rh, c = rnd.randrange(-2, 45), rnd.randrange(-2, 45), rnd.randrange(2)
        fa.fill_rect(x, y, rw, rh, c)
        for yy in range(max(y, 0), min(h, y + rh)):
            for xx in range(max(x, 0), min(w, x + rw)):
                fb.pixel(xx, yy, c)
        assert a == b, (w, h, x, y, rw, rh, c)
