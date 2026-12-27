# Spike 5: light sleep with wake-up on any key. USB usually drops while asleep,
# so results also go to /spike.log for reading afterwards.
import time
import machine
import spk
from machine import Pin

spk.log("=== s5 light sleep ===")
pins = [Pin(n, Pin.IN, Pin.PULL_UP) for n in spk.PINS_BTN.values()]
mode = "Pin.irq(WAKE_LOW, wake=SLEEP)"
try:
    for p in pins:
        p.irq(trigger=Pin.WAKE_LOW, wake=machine.SLEEP)
except Exception as e:
    import esp32
    spk.log("Pin.irq wake failed: %r -> fallback to ext1" % e)
    esp32.wake_on_ext1(pins=tuple(pins), level=esp32.WAKEUP_ALL_LOW)
    mode = "esp32.wake_on_ext1"
spk.log("wake source: " + mode)

o = spk.Oled(spk.bus_display())
for i in range(3):
    o.lines("LIGHT SLEEP %d/3" % (i + 1), "", "press any key", "or wait 10 s")
    time.sleep_ms(300)
    t0 = time.ticks_ms()
    machine.lightsleep(10000)
    dt = time.ticks_diff(time.ticks_ms(), t0)
    spk.log("cycle %d: slept %d ms, wake_reason=%d, keys=%s"
            % (i + 1, dt, machine.wake_reason(), [p.value() for p in pins]))
    time.sleep_ms(600)   # give the key time to be released
o.lines("LIGHT SLEEP", "", "done")
