# Temperature and humidity of the last 24 hours: one sample per 10-minute slot. A slot is a
# number of the app's mono time, so setting the clock moves nothing. The gadget wakes for every
# slot, also from deep sleep; one without a reading (switched off, no sensor) stays a gap. Temperatures are kept as measured: the offset setting
# is added when they are shown, so changing it moves the whole day at once.
#
# The ring is also the file image, 3 bytes a sample. It goes to flash only before deep sleep or
# power-off. The RTC memory carries mono time over a sleep and a restart; when that is lost too
# (battery out), nobody knows how old the file is: it is deleted and the day starts empty.
import os

from core.settings import replace_file

SLOT_MS = 600000
SLOTS = 144
TEMP = 0
HUM = 1

HEAD = 7                    # magic 3, last slot 4 (little endian)
MAGIC = b"CH1"
SIZE = HEAD + SLOTS * 3 + 2                 # ... and a 16-bit checksum
T_BIAS = 1000               # tenths of a degree are stored from -100.0 up
NO_T = 0xFFFF


def _sum(b):
    a = c = 0                               # Fletcher: also sees swapped and zeroed bytes
    for i in range(SIZE - 2):
        a = (a + b[i]) % 255
        c = (c + a) % 255
    return a + 1 | c << 8                   # never 0: an all-zero file is not valid


class History:
    def __init__(self, path, now):
        """now = mono ms, or None after a cold start (no time base: the old file is useless)."""
        self.path = path
        self.b = bytearray(SIZE)
        self.last = None                    # newest slot that has been reached
        self.rev = 0                        # grows when the data changes
        self.dirty = False
        self._tried = None
        self._clear(0, SLOTS)
        if now is None:
            try:
                os.remove(path)
            except OSError:
                pass
        else:
            self._load(now)

    # --- file --------------------------------------------------------------------------
    def _load(self, now):
        try:
            with open(self.path, "rb") as f:
                b = bytearray(f.read(SIZE + 1))
        except OSError:
            return
        if len(b) != SIZE or bytes(b[:3]) != MAGIC or b[-2] | b[-1] << 8 != _sum(b):
            return
        last = b[3] | b[4] << 8 | b[5] << 16 | b[6] << 24
        if last > now // SLOT_MS:           # from another time base
            return
        self.b, self.last = b, last
        self.rev += 1

    def save(self):
        """Write if anything changed since the last save. True when written."""
        if not self.dirty:
            return False
        b = self.b
        b[:3] = MAGIC
        for i in range(4):
            b[3 + i] = self.last >> 8 * i & 255
        s = _sum(b)
        b[-2], b[-1] = s & 255, s >> 8
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(b)
            replace_file(tmp, self.path)
        except OSError:                     # flash full: losing the graph must not stop the sleep
            return False
        self.dirty = False
        return True

    # --- writing -----------------------------------------------------------------------
    def _clear(self, slot, n):
        for i in range(min(n, SLOTS)):
            o = HEAD + (slot + i) % SLOTS * 3
            self.b[o] = self.b[o + 1] = self.b[o + 2] = 255

    def due(self, now):
        """True once in a slot that has no sample yet (one try: a dead sensor costs no power)."""
        s = now // SLOT_MS
        if s == self._tried or self.last is not None and s <= self.last:
            return False
        self._tried = s
        return True

    def ms_to_next(self, now):
        """Sleep at most this long: waking on the slot edges leaves no slot out."""
        return SLOT_MS - now % SLOT_MS

    def add(self, now, t10, rh10):
        """A reading; the newest one of a slot stays, so the line ends at the current value."""
        s = now // SLOT_MS
        if self.last is None:
            self.last = s
        elif s > self.last:
            self._clear(self.last + 1, s - self.last)
            self.last = s
        elif s < self.last:
            return
        o = HEAD + s % SLOTS * 3
        t = max(0, min(NO_T - 1, t10 + T_BIAS))
        h = max(0, min(100, (rh10 + 5) // 10))
        b = self.b
        if b[o] | b[o + 1] << 8 != t or b[o + 2] != h:
            b[o], b[o + 1], b[o + 2] = t & 255, t >> 8, h
            self.rev += 1
            self.dirty = True

    # --- reading -----------------------------------------------------------------------
    def get(self, kind, slot):
        """Raw tenths of a degree or whole percent; None = gap."""
        last = self.last
        if last is None or slot > last or slot <= last - SLOTS or slot < 0:
            return None
        o = HEAD + slot % SLOTS * 3
        if kind == HUM:
            v = self.b[o + 2]
            return None if v == 255 else v
        v = self.b[o] | self.b[o + 1] << 8
        return None if v == NO_T else v - T_BIAS

    def span(self, kind, now):
        """(min, its slot, max, its slot, samples) of the 24 h up to now; None if empty.
        Of equal extremes the latest counts."""
        end = now // SLOT_MS
        lo = hi = lo_at = hi_at = None
        n = 0
        for s in range(end - SLOTS + 1, end + 1):
            v = self.get(kind, s)
            if v is None:
                continue
            n += 1
            if lo is None or v <= lo:
                lo, lo_at = v, s
            if hi is None or v >= hi:
                hi, hi_at = v, s
        return None if lo is None else (lo, lo_at, hi, hi_at, n)
