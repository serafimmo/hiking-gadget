# Spike 6 helper, copied to the device as /main.py for the deep-sleep test.
# Measures time from boot to main.py and to the first frame. Remove after the spike.
import time
T_START = time.ticks_ms()
import machine
from machine import Pin

CAUSE, WAKE = machine.reset_cause(), machine.wake_reason()
for n in (4, 5, 6, 1):
    Pin(n, Pin.IN, Pin.PULL_UP, hold=False)     # release the sleep hold

import spk
o = spk.Oled(spk.bus_display())
o.lines("AWAKE", "", "main.py %d ms" % T_START)
T_FRAME = time.ticks_ms()

slept = "?"
try:
    t_sleep = int(machine.RTC().memory() or b"0")
    if t_sleep:
        slept = "%d s" % (time.time() - t_sleep)
except Exception:
    pass
spk.log("BOOT reset_cause=%d wake_reason=%d main.py@%dms first_frame@%dms slept=%s"
        % (CAUSE, WAKE, T_START, T_FRAME, slept))
o.lines("AWAKE", "", "main.py %d ms" % T_START, "frame   %d ms" % T_FRAME, "slept %s" % slept)
