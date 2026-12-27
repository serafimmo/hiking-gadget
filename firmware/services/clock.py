# Wall clock on top of the ESP32 RTC: validity, sync from PC/NTP, a flash checkpoint for
# power loss, and drift correction learned from consecutive syncs (the S3 sleeps on an
# internal RC oscillator, so the RTC can drift noticeably).
import json

from core import timeutil, zones

CHECKPOINT_MS = 3600000       # save the time to flash hourly
MIN_LEARN_S = 6 * 3600        # a drift estimate needs at least 6 h between syncs
MAX_PPM = 20000               # clamp silly estimates (2 %)


class Clock:
    def __init__(self, hal, path):
        self.hal = hal
        self.path = path
        self.synced = 0           # utc of the last real sync (0 = never)
        self.approx = False       # time restored from a checkpoint, not synced
        self.ppm = 0              # learned drift, + = RTC runs fast
        self.corr_at = None       # wall ms of the last drift correction
        self.saved_mono = None

    # --- persistence -------------------------------------------------------------------
    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self):
        d = {"utc": self.utc(), "synced": self.synced, "ppm": self.ppm}
        try:
            with open(self.path, "w") as f:
                json.dump(d, f)
        except OSError:
            pass

    def boot(self):
        """At power-up: restore drift data, and the time itself if the RTC lost it."""
        d = self._load()
        self.synced = int(d.get("synced", 0) or 0)
        self.ppm = max(-MAX_PPM, min(MAX_PPM, int(d.get("ppm", 0) or 0)))
        if not self.valid():
            last = int(d.get("utc", 0) or 0)
            if timeutil.is_valid(last):
                self.hal.set_wall_ms(last * 1000)
                self.approx = True
        self.corr_at = self.hal.wall_ms()

    # --- reading -----------------------------------------------------------------------
    def utc(self):
        return self.hal.wall_ms() // 1000

    def valid(self):
        return timeutil.is_valid(self.utc())

    def local(self, zone_id):
        return timeutil.local_fields(self.utc(), zones.find(zone_id))

    # --- setting -----------------------------------------------------------------------
    def set_utc_ms(self, true_ms):
        """Sync to a trusted time. Returns the jump in ms (for logging)."""
        local_ms = self.hal.wall_ms()
        if self.synced and not self.approx and timeutil.is_valid(local_ms // 1000):
            span_s = true_ms // 1000 - self.synced
            if span_s >= MIN_LEARN_S:
                ppm = (local_ms - true_ms) * 1000 // span_s     # ms/s*1000 = ppm
                ppm = max(-MAX_PPM, min(MAX_PPM, self.ppm + ppm))
                self.ppm = (self.ppm + ppm) // 2 if self.ppm else ppm
        self.hal.set_wall_ms(true_ms)
        self.synced = true_ms // 1000
        self.approx = False
        self.corr_at = true_ms
        self.save()
        return true_ms - local_ms

    def correct_drift(self):
        """Apply the learned drift since the last correction. Returns ms applied."""
        if not self.ppm or self.corr_at is None or not self.valid():
            return 0
        now = self.hal.wall_ms()
        fix = -(now - self.corr_at) * self.ppm // 1000000
        if fix == 0:
            return 0
        self.hal.set_wall_ms(now + fix)
        self.corr_at = now + fix
        return fix

    def checkpoint(self, mono):
        if self.saved_mono is None or mono - self.saved_mono >= CHECKPOINT_MS:
            self.saved_mono = mono
            if self.valid():
                self.save()
