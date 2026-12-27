"""CPython stand-in for MicroPython's `framebuf` module (the subset the UI uses).

The firmware draws everything through fill / fill_rect / pixel / blit, so only
those are implemented, bit-for-bit like extmod/modframebuf.c (v1.29):
  * MONO_VLSB: byte = (y >> 3) * stride + x, bit = y & 7
  * MONO_HLSB: byte = (x + y * stride) >> 3, bit = 7 - (x & 7), stride rounded up to 8
  * blit(): the palette is applied BEFORE the key comparison.
Any other method raises, so an accidental dependency on it is caught on the PC.

fill_rect() and blit() work on whole rows of bytes (one big integer per page): pixel by pixel
they took nearly all the time of the tests. blit_slow() is the plain version, used for the
other cases and as the reference in tests/test_gfx_fonts.py.
"""

MONO_VLSB = 0
MONO_HLSB = 3
MONO_HMSB = 4


class FrameBuffer:
    def __init__(self, buffer, width, height, format, stride=None):
        if format not in (MONO_VLSB, MONO_HLSB):
            raise ValueError("format not supported by the simulator")
        if stride is None:
            stride = width
        if format == MONO_HLSB:
            stride = (stride + 7) & ~7
            need = (stride * height + 7) >> 3
        else:
            need = ((height + 7) >> 3) * stride
        mv = memoryview(buffer)
        if mv.readonly:
            raise TypeError("buffer must be writable")
        if len(mv) < need:
            raise ValueError("buffer too small")
        self.buf = mv
        self.width = width
        self.height = height
        self.format = format
        self.stride = stride

    # --- raw pixel access -------------------------------------------------------------
    def _get(self, x, y):
        if self.format == MONO_VLSB:
            return (self.buf[(y >> 3) * self.stride + x] >> (y & 7)) & 1
        i = (x + y * self.stride) >> 3
        return (self.buf[i] >> (7 - (x & 7))) & 1

    def _set(self, x, y, c):
        if self.format == MONO_VLSB:
            i = (y >> 3) * self.stride + x
            m = 1 << (y & 7)
        else:
            i = (x + y * self.stride) >> 3
            m = 1 << (7 - (x & 7))
        if c & 1:
            self.buf[i] |= m
        else:
            self.buf[i] &= ~m & 0xFF

    # --- public API (subset) ---------------------------------------------------------
    def fill(self, c):
        v = 0xFF if c & 1 else 0
        n = len(self.buf)
        self.buf[0:n] = bytes([v]) * n

    def fill_rect(self, x, y, w, h, c):
        if h < 1 or w < 1 or x + w <= 0 or y + h <= 0 or y >= self.height or x >= self.width:
            return
        xend = min(self.width, x + w)
        yend = min(self.height, y + h)
        x = max(x, 0)
        y = max(y, 0)
        if self.format == MONO_VLSB:
            for page, keep in self._pages(xend - x, y, yend):
                self._put(page, x, xend - x, keep if c & 1 else 0, 0 if c & 1 else keep)
            return
        for yy in range(y, yend):
            for xx in range(x, xend):
                self._set(xx, yy, c)

    # --- rows of bytes (MONO_VLSB only) -------------------------------------------------
    @staticmethod
    def _pages(n, y, yend):
        """(page, mask of its rows inside y..yend, repeated for n columns)."""
        ones = int.from_bytes(b"\x01" * n, "little")
        for page in range(y >> 3, ((yend - 1) >> 3) + 1):
            top = page * 8
            yield page, ones * ((1 << min(yend - top, 8)) - (1 << max(y - top, 0)))

    def _put(self, page, x, n, on, off):
        i = page * self.stride + x
        d = int.from_bytes(self.buf[i:i + n], "little")
        self.buf[i:i + n] = ((d | on) & ~off).to_bytes(n, "little")

    def _bits(self, y, x, n):
        """Rows y..y+7 of n columns as one integer; rows outside the buffer read as 0."""
        page, k = y >> 3, y & 7
        ones = int.from_bytes(b"\x01" * n, "little")
        out = 0
        last = (self.height - 1) >> 3
        if 0 <= page <= last:
            i = page * self.stride + x
            out = int.from_bytes(self.buf[i:i + n], "little") >> k & ones * (0xFF >> k)
        if k and 0 <= page + 1 <= last:
            i = (page + 1) * self.stride + x
            out |= int.from_bytes(self.buf[i:i + n], "little") << (8 - k) & ones * (0xFF << (8 - k) & 0xFF)
        return out

    def pixel(self, x, y, c=None):
        if 0 <= x < self.width and 0 <= y < self.height:
            if c is None:
                return self._get(x, y)
            self._set(x, y, c)
        return None

    def hline(self, x, y, w, c):
        self.fill_rect(x, y, w, 1, c)

    def vline(self, x, y, h, c):
        self.fill_rect(x, y, 1, h, c)

    def blit(self, fbuf, x, y, key=-1, palette=None):
        if self.format != MONO_VLSB or fbuf.format != MONO_VLSB or self.buf.obj is fbuf.buf.obj:
            self.blit_slow(fbuf, x, y, key, palette)
            return
        if x >= self.width or y >= self.height or -x >= fbuf.width or -y >= fbuf.height:
            return
        x0 = max(0, x)
        n = min(self.width, x + fbuf.width) - x0
        key &= 0xFFFFFFFF
        ink = [c if palette is None else palette._get(c, 0) for c in (0, 1)]
        for page, mask in self._pages(n, max(0, y), min(self.height, y + fbuf.height)):
            lit = fbuf._bits(page * 8 - y, max(0, -x), n) & mask
            on = off = 0
            for col, px in zip(ink, (lit ^ mask, lit)):
                if col != key:
                    if col:
                        on |= px
                    else:
                        off |= px
            self._put(page, x0, n, on, off)

    def blit_slow(self, fbuf, x, y, key=-1, palette=None):
        if x >= self.width or y >= self.height or -x >= fbuf.width or -y >= fbuf.height:
            return
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = max(0, -x), max(0, -y)
        x0end = min(self.width, x + fbuf.width)
        y0end = min(self.height, y + fbuf.height)
        key &= 0xFFFFFFFF
        while y0 < y0end:
            cx1 = x1
            for cx0 in range(x0, x0end):
                col = fbuf._get(cx1, y1)
                if palette is not None:
                    col = palette._get(col, 0)
                if col != key:
                    self._set(cx0, y0, col)
                cx1 += 1
            y1 += 1
            y0 += 1

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise NotImplementedError("framebuf.%s is not used by the firmware (sim shim)" % name)
