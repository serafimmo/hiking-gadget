# Stopwatch as a background service: counts on the monotonic clock (survives screen
# switches, light and deep sleep), state fits in RTC memory.
MAX_SPLITS = 30     # keep the latest splits; lap numbers keep counting


class Stopwatch:
    def __init__(self):
        self.reset()

    def reset(self):
        self.running = False
        self.t0 = 0         # mono ms of the last start
        self.acc = 0        # ms accumulated before t0
        self.splits = []    # elapsed ms at each lap, oldest first
        self.laps = 0       # total laps taken

    def elapsed(self, now):
        return self.acc + (now - self.t0 if self.running else 0)

    def toggle(self, now):
        if self.running:
            self.acc += now - self.t0
            self.running = False
        else:
            self.t0 = now
            self.running = True

    def lap(self, now):
        if not self.running:
            return False
        self.splits.append(self.elapsed(now))
        if len(self.splits) > MAX_SPLITS:
            self.splits.pop(0)
        self.laps += 1
        return True

    def last_laps(self, n):
        """[(lap number, lap duration ms)], newest first."""
        out = []
        s = self.splits
        num = self.laps
        i = len(s) - 1
        while i >= 0 and len(out) < n:
            prev = s[i - 1] if i > 0 else (0 if num == 1 else None)
            if prev is None:
                break
            out.append((num, s[i] - prev))
            num -= 1
            i -= 1
        return out

    def lap_rows(self):
        """Every lap that is still known, newest first: [(first, last, ms)]. first == last for
        a single lap. When older splits were dropped, the oldest one kept has no predecessor:
        its row covers all laps from 1 up to it, so the rows always add up to the last split."""
        out = [(n, n, ms) for n, ms in self.last_laps(MAX_SPLITS)]
        if len(out) < len(self.splits):
            out.append((1, self.laps - len(out), self.splits[0]))
        return out

    def current_lap(self, now):
        return self.elapsed(now) - (self.splits[-1] if self.splits else 0)

    def idle(self):
        return not self.running and self.acc == 0

    def dump(self):
        return [1 if self.running else 0, self.t0, self.acc, self.splits, self.laps]

    def load(self, d):
        try:
            self.running = bool(d[0])
            self.t0, self.acc = int(d[1]), int(d[2])
            self.splits = [int(v) for v in d[3]][-MAX_SPLITS:]
            self.laps = int(d[4])
        except (TypeError, ValueError, IndexError):
            self.reset()
