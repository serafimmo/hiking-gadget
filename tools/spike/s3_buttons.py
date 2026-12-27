# Spike 3: does the button module have its own pull-ups, and which physical key is on which GPIO.
import time
import spk
from machine import Pin

spk.log("=== s3 buttons ===")

# 1) Internal pulls disabled: a steady HIGH means the module pulls the line up itself.
for name, n in spk.PINS_BTN.items():
    p = Pin(n, Pin.IN, pull=None)
    ones = sum(p.value() for _ in range(200))
    verdict = "external pull-up" if ones == 200 else "floating (no pull-up on module)"
    spk.log("%s GPIO%d, no internal pull: %d/200 high -> %s" % (name, n, ones, verdict))

# 2) Physical mapping: press the keys top to bottom when asked.
pins = {name: Pin(n, Pin.IN, Pin.PULL_UP) for name, n in spk.PINS_BTN.items()}
try:
    o = spk.Oled(spk.bus_display())
except Exception:
    o = None

for label in ("UP (top)", "DOWN", "# (third)", "* (bottom)"):
    msg = "Press %s" % label
    print(">>> " + msg)
    if o:
        o.lines("BUTTON MAP", "", msg)
    t0 = time.ticks_ms()
    hit = None
    while time.ticks_diff(time.ticks_ms(), t0) < 20000:
        low = [nm for nm, p in pins.items() if p.value() == 0]
        if len(low) == 1:
            hit = low[0]
            break
        time.sleep_ms(10)
    spk.log("physical %s -> %s" % (label, "%s (GPIO%d)" % (hit, spk.PINS_BTN[hit]) if hit else "TIMEOUT"))
    while hit and pins[hit].value() == 0:
        time.sleep_ms(10)
    time.sleep_ms(250)

if o:
    o.lines("BUTTON MAP", "", "done")
