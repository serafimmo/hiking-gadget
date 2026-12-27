# Countdown timer as a background service. It fires on its deadline no matter which
# screen is open or whether the device sleeps: the power manager wakes up for deadline().
PRESETS_MIN = (1, 3, 5, 10, 30, 60)
OWN = 6             # slot after the presets: a duration the user set
SLOTS = 7
MIN_MS = 60000
OWN_MAX = 599       # minutes, own duration and any total with added minutes: h:mm:ss fits

IDLE = 0
RUN = 1
PAUSE = 2
DONE = 3

RING_MS = 60000     # how long the alarm rings before it gives up


class Timer:
    def __init__(self, idx=2, own=15):
        self.idx = idx if 0 <= idx < SLOTS else 2
        self.own = own      # minutes in the own slot
        self.total = 0      # ms of the current run: the chosen duration plus added minutes
        self.state = IDLE
        self.end = 0        # mono ms when it reaches zero (RUN)
        self.left = 0       # ms left (PAUSE)
        self.fired = 0      # mono ms when it went off (DONE)

    def duration(self):
        return self.minutes(self.idx) * MIN_MS

    def minutes(self, i):
        return self.own if i == OWN else PRESETS_MIN[i]

    def set_own(self, minutes):
        """Choose the own slot with this duration (only while idle)."""
        if self.state != IDLE:
            return False
        self.own = max(1, min(OWN_MAX, minutes))
        self.idx = OWN
        return True

    def select_next(self):
        if self.state == IDLE:
            self.idx = (self.idx + 1) % SLOTS
            return True
        return False

    def start(self, now):
        if self.state == IDLE:
            self.total = self.duration()
            self.end = now + self.total
        elif self.state == PAUSE:
            self.end = now + self.left
        else:
            return False
        self.state = RUN
        return True

    def can_add(self):
        return self.state == DONE or self.state == RUN and self.total + MIN_MS <= OWN_MAX * MIN_MS

    def add_minute(self, now):
        """One more minute: on top of what is left, or from now once it has gone off."""
        if not self.can_add():
            return False
        self.end = (now if self.state == DONE else self.end) + MIN_MS
        self.total = min(self.total + MIN_MS, OWN_MAX * MIN_MS)
        self.state = RUN
        return True

    def pause(self, now):
        if self.state != RUN:
            return False
        self.left = max(0, self.end - now)
        self.state = PAUSE
        return True

    def reset(self):
        self.state = IDLE

    def remaining(self, now):
        if self.state == RUN:
            return max(0, self.end - now)
        if self.state == PAUSE:
            return self.left
        if self.state == DONE:
            return 0
        return self.duration()

    def progress_permille(self, now):
        """Elapsed share of the whole run, 0..1000."""
        d = self.duration() if self.state == IDLE else self.total
        return 1000 - self.remaining(now) * 1000 // d

    def tick(self, now):
        """Advance; returns True exactly once, when the countdown reaches zero."""
        if self.state == RUN and now >= self.end:
            self.state = DONE
            self.fired = self.end
            return True
        return False

    def ringing(self, now):
        return self.state == DONE and now - self.fired < RING_MS

    def deadline(self):
        return self.end if self.state == RUN else None

    def dismiss(self):
        if self.state == DONE:
            self.state = IDLE
            return True
        return False

    def dump(self):
        return [self.idx, self.state, self.end, self.left, self.fired, self.own, self.total]

    def load(self, d):
        try:
            idx, st = int(d[0]), int(d[1])
            end, left, fired, own, total = [int(v) for v in d[2:7]]
            if 0 <= idx < SLOTS and st in (IDLE, RUN, PAUSE, DONE) and 1 <= own <= OWN_MAX \
                    and (st == IDLE or 0 < total <= OWN_MAX * MIN_MS):
                # a restart while it was ringing: let it go off again, "ago" still counts
                # from the real end (after RING_MS the app drops it at once)
                self.idx, self.state = idx, RUN if st == DONE else st
                self.end, self.left, self.fired = end, left, fired
                self.own, self.total = own, total
        except (TypeError, ValueError, IndexError):
            self.state = IDLE
