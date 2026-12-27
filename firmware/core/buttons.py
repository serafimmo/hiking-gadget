# Button decoder: raw pressed-mask samples in, events out. Pure logic (no machine.Pin),
# so the exact same code runs in pytest, the simulator and on the device.
#
# Events are (kind, key). Nav keys (UP/DOWN) auto-repeat while held; action keys
# (OK = '#', BACK = '*') report LONG once after LONG_MS and then no PRESS on release.
UP = 1
DOWN = 2
OK = 4
BACK = 8
KEYS = (UP, DOWN, OK, BACK)
NAMES = {UP: "up", DOWN: "down", OK: "ok", BACK: "back"}

EV_DOWN = 0      # key went down (instant, use for timing-critical actions)
EV_UP = 1        # key released
EV_PRESS = 2     # short press, reported on release
EV_LONG = 3      # held for LONG_MS (action keys only)
EV_REPEAT = 4    # auto-repeat while held (nav keys only)

LONG_MS = 600
REPEAT_DELAY_MS = 380
REPEAT_MS = 110
DEBOUNCE_MS = 30
REPEAT_KEYS = UP | DOWN


class Buttons:
    def __init__(self):
        self.state = 0          # debounced pressed mask
        self.t_edge = {}        # key -> time of the last accepted edge
        self.t_down = {}
        self.next_rep = {}
        self.long_done = 0
        self.swallow = 0        # keys ignored until released (screen-wake press)

    def update(self, now, raw):
        events = []
        for k in KEYS:
            pressed = raw & k
            if bool(pressed) != bool(self.state & k):
                if now - self.t_edge.get(k, now - DEBOUNCE_MS) < DEBOUNCE_MS:
                    continue                        # contact bounce
                self.t_edge[k] = now
                if pressed:
                    self.state |= k
                    if not self.swallow & k:
                        self.t_down[k] = now
                        self.next_rep[k] = now + REPEAT_DELAY_MS
                        self.long_done &= ~k
                        events.append((EV_DOWN, k))
                else:
                    self.state &= ~k
                    if self.swallow & k:
                        self.swallow &= ~k
                    else:
                        events.append((EV_UP, k))
                        if not self.long_done & k:
                            events.append((EV_PRESS, k))
            elif pressed and not self.swallow & k:
                if k & REPEAT_KEYS:
                    if now >= self.next_rep.get(k, now + 1):
                        events.append((EV_REPEAT, k))
                        self.next_rep[k] += REPEAT_MS
                elif not self.long_done & k and now - self.t_down.get(k, now) >= LONG_MS:
                    self.long_done |= k
                    events.append((EV_LONG, k))
        return events

    def swallow_held(self):
        """Ignore every key that is down right now until it is released."""
        self.swallow |= self.state

    def ignore(self, mask):
        """Keys already down before the decoder started (the press that woke the board
        from deep sleep): treat them as held and swallowed until released."""
        self.state |= mask
        self.swallow |= mask

    def busy(self):
        """True while a key is held: the loop must keep polling (long/repeat timing)."""
        return self.state & ~self.swallow != 0
