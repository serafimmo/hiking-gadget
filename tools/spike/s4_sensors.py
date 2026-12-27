# Spike 4: live sensor readings for ~20 s (turn the gadget around, breathe on the SHT45).
import time
import math
import spk

spk.log("=== s4 sensors live ===")
sbus = spk.bus_sensors()
o = spk.Oled(spk.bus_display())
spk.qmc_init(sbus)
for i in range(20):
    try:
        t, rh = spk.sht45(sbus)
    except Exception as e:
        t, rh = float("nan"), float("nan")
        spk.log("SHT45 error: %r" % e)
    x, y, z = spk.qmc_read(sbus)
    hdg = math.degrees(math.atan2(y, x)) % 360
    v = spk.battery_v()
    spk.log("t=%.2fC rh=%.1f%% | xyz=%d,%d,%d hdg=%03.0f | bat=%.3fV" % (t, rh, x, y, z, hdg, v))
    o.lines("LIVE %2d/20" % (i + 1), "%.1fC  %.0f%%" % (t, rh), "hdg %03.0f" % hdg,
            "x%d y%d" % (x, y), "z%d" % z, "bat %.2fV" % v)
    time.sleep_ms(1000)
spk.qmc_standby(sbus)
