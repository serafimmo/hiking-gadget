# Countdown timer as a background service. It fires on its deadline no matter which
# screen is open or whether the device sleeps: the power manager wakes up for deadline().
PRESETS_MIN = (1, 3, 5, 10, 30, 60)

IDLE = 0
RUN = 1
PAUSE = 2
DONE = 3

RING_MS = 60000     # how long the alarm rings before it gives up


class Timer:
    def __init__(self, idx=2):
        self.idx = idx if 0 <= idx < len(PRESETS_MIN) else 2
        self.state = IDLE
        self.end = 0        # mono ms when it reaches zero (RUN)
        self.left = 0       # ms left (PAUSE)
        self.fired = 0      # mono ms when it went off (DONE)

    def duration(self):
        return PRESETS_MIN[self.idx] * 60000

    def select_next(self):
        if self.state == IDLE:
            self.idx = (self.idx + 1) % len(PRESETS_MIN)
            return True
        return False

    def start(self, now):
        if self.state == IDLE:
            self.end = now + self.duration()
        elif self.state == PAUSE:
            self.end = now + self.left
        else:
            return False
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
        """Elapsed share of the preset, 0..1000."""
        d = self.duration()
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
        return [self.idx, self.state, self.end, self.left, self.fired]

    def load(self, d):
        try:
            idx, st = int(d[0]), int(d[1])
            if 0 <= idx < len(PRESETS_MIN) and st in (IDLE, RUN, PAUSE, DONE):
                self.idx, self.state = idx, st
                self.end, self.left, self.fired = int(d[2]), int(d[3]), int(d[4])
        except (TypeError, ValueError, IndexError):
            self.state = IDLE
