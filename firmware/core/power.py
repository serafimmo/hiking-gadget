# Power policy: one place decides screen state and how to sleep. Pure logic; the app
# feeds it time and facts, the HAL carries out the decision.
#
#   ON  --(idle > timeout-5s)--> DIM --(idle > timeout)--> OFF (light sleep until event)
#   OFF --(idle > deep_min)--> DEEP (reboot on wake; timer wakes it too)
#   any key -> ON (that first press only wakes the screen)
ON = 0
DIM = 1
OFF = 2

SLEEP_NONE = 0      # stay awake, just wait for the next frame / poll
SLEEP_IDLE = 1      # screen off but dev mode: plain sleep_ms, USB stays alive
SLEEP_LIGHT = 2
SLEEP_DEEP = 3

DIM_LEAD_MS = 5000          # dim this long before switching off
PERIODIC_MS = 600000        # wake at least every 10 min (battery check, RTC recalibration)
DEEP_MIN_LEAD_MS = 900000   # never deep-sleep if a timer ends within 15 min (boot lag)


class Power:
    def __init__(self, now):
        self.state = ON
        self.last_input = now
        self.off_since = None

    def stay_off(self, now, timeout_s, deep_min):
        """Woken from deep sleep only for a moment: dark, and due for deep sleep again."""
        self.state = OFF
        self.last_input = now - timeout_s * 1000
        self.off_since = now - deep_min * 60000

    def activity(self, now):
        """A key or event that should light the screen. Returns True if it was dark."""
        self.last_input = now
        was_off = self.state == OFF
        self.state = ON
        self.off_since = None
        return was_off

    def update(self, now, timeout_s, keep_on=False):
        if keep_on:
            self.last_input = now
        idle = now - self.last_input
        off_ms = timeout_s * 1000
        if idle >= off_ms:
            if self.state != OFF:
                self.off_since = now
            self.state = OFF
        elif idle >= off_ms - DIM_LEAD_MS:
            self.state = DIM
        else:
            self.state = ON
        return self.state

    def plan(self, now, wake_at, dev, deep_min, cutoff=False):
        """Decide how to sleep while the screen is off: (kind, duration_ms or None)."""
        if cutoff:
            return SLEEP_DEEP, None
        if self.state != OFF:
            return SLEEP_NONE, 0
        wait = PERIODIC_MS if wake_at is None else max(0, min(wake_at - now, PERIODIC_MS))
        if dev:
            return SLEEP_IDLE, min(wait, 100)
        if deep_min:
            deep_at = (self.off_since or now) + deep_min * 60000
            timer_far = wake_at is None or wake_at - now > DEEP_MIN_LEAD_MS
            if now >= deep_at and timer_far:
                return SLEEP_DEEP, None if wake_at is None else wake_at - now
            if now < deep_at:
                wait = min(wait, deep_at - now)
        return SLEEP_LIGHT, wait
