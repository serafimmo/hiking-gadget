# SSD1306 128x64 over I2C, sending only what changed: per page, only the column range
# that differs from the last frame. A clock that ticks once a second moves ~2 pages
# instead of 1 KB, which saves bus time and battery.
import micropython


def _init_seq(flip):
    """Commands with their arguments, one I2C write each."""
    return (
        (0xAE,),                       # display off
        (0x20, 0x00),                  # horizontal addressing (matches framebuf MONO_VLSB)
        (0x40,),                       # start line 0
        (0xA0 if flip else 0xA1,),     # segment remap
        (0xA8, 0x3F),                  # multiplex 64
        (0xC0 if flip else 0xC8,),     # COM scan direction
        (0xD3, 0x00),                  # display offset
        (0xDA, 0x12),                  # COM pins
        (0xD5, 0x80),                  # clock divide
        (0xD9, 0xF1),                  # pre-charge (internal charge pump)
        (0xDB, 0x30),                  # VCOMH deselect
        (0x81, 0x7F),                  # contrast
        (0xA4,),                       # follow RAM
        (0xA6,),                       # normal (not inverted)
        (0x2E,),                       # no scrolling
    )


@micropython.viper
def _span(a: ptr8, b: ptr8, off: int) -> int:
    """(first << 8) | last differing column of a page, or -1 when equal."""
    first = -1
    last = -1
    i = 0
    while i < 128:
        if a[off + i] != b[off + i]:
            if first < 0:
                first = i
            last = i
        i += 1
    if first < 0:
        return -1
    return (first << 8) | last


class SSD1306:
    """The panel starts dark: the caller lights it after the first frame is in,
    so a stale picture from before a sleep never flashes up."""

    def __init__(self, i2c, addr=0x3C, flip=False):
        self.i2c = i2c
        self.addr = addr
        self.flip = flip
        self.prev = bytearray(1024)
        self.valid = False
        self.on = False
        self.init()

    def cmd(self, *cs):
        self.i2c.writeto(self.addr, bytes((0,) + cs))

    def init(self):
        for c in _init_seq(self.flip):
            self.cmd(*c)
        self.valid = False
        self.on = False

    def power(self, on):
        if on:
            self.cmd(0x8D, 0x14)       # charge pump on, then panel on
            self.cmd(0xAF)
        else:
            self.cmd(0xAE)             # panel off (RAM kept), then charge pump off
            self.cmd(0x8D, 0x10)
        self.on = on

    def contrast(self, v):
        self.cmd(0x81, max(0, min(255, v)))

    def show(self, buf):
        """Push a 1024-byte MONO_VLSB frame; returns the number of bytes sent."""
        sent = 0
        mv = memoryview(buf)
        pv = memoryview(self.prev)
        for page in range(8):
            off = page * 128
            if self.valid:
                s = _span(buf, self.prev, off)
                if s < 0:
                    continue
                x0, x1 = s >> 8, s & 0xFF
            else:
                x0, x1 = 0, 127
            self.cmd(0x21, x0, x1, 0x22, page, page)
            self.i2c.writevto(self.addr, (b"\x40", mv[off + x0:off + x1 + 1]))
            pv[off + x0:off + x1 + 1] = mv[off + x0:off + x1 + 1]
            sent += x1 - x0 + 1
        self.valid = True
        return sent
