# Battery: filtered voltage -> percent, low-battery warning and the hard cutoff.
# The board has no battery protection (TP4054 only), so the firmware must stop at CUTOFF_MV.

# LiPo rest-voltage curve at light load (mV, %), linear in between.
CURVE = ((4180, 100), (4100, 92), (4000, 80), (3920, 68), (3860, 56), (3820, 46),
         (3790, 37), (3760, 28), (3730, 20), (3700, 13), (3660, 7), (3600, 3), (3450, 0))

LOW_MV = 3550        # warn
CUTOFF_MV = 3400     # power down to deep sleep without key wake-up
CHARGE_MV = 4500     # at or above: on USB. The pin reads VBUS there (~5 V), a LiPo stops at 4.2
CUTOFF_COUNT = 3     # consecutive low readings before cutting off (ignore load dips)
# Below this the board could not be running from the cell at all: a failed or floating ADC
# read. Never a reason to cut off, so such readings are ignored.
NO_BATT_MV = 2500


def percent(mv):
    if mv >= CURVE[0][0]:
        return 100
    for i in range(1, len(CURVE)):
        v1, p1 = CURVE[i]
        if mv >= v1:
            v0, p0 = CURVE[i - 1]
            return p1 + (p0 - p1) * (mv - v1) // (v0 - v1)
    return 0


class Battery:
    def __init__(self):
        self.mv = 0          # filtered, 0 = no reading yet
        self.low_count = 0

    def feed(self, mv):
        if mv is None or mv < NO_BATT_MV:
            return
        if self.mv == 0 or abs(mv - self.mv) > 300:
            self.mv = mv                       # first sample or plug/unplug jump
        else:
            self.mv += (mv - self.mv) // 4     # EMA, alpha 1/4
        self.low_count = self.low_count + 1 if mv < CUTOFF_MV else 0

    def pct(self):
        return percent(self.mv) if self.mv else None

    def low(self):
        return 0 < self.mv < LOW_MV

    def cutoff(self):
        return self.low_count >= CUTOFF_COUNT

    def charging(self):
        return self.mv >= CHARGE_MV
