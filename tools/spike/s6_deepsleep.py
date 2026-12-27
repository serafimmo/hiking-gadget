# Spike 6: deep sleep, wake on ANY of the 4 keys (ext1). Install s6_main.py as /main.py
# first: it records how long the wake-up takes and shows it on the screen.
import time
import machine
import esp32
import spk
from machine import Pin

spk.log("=== s6 deep sleep ===")
pins = tuple(Pin(n, Pin.IN, Pin.PULL_UP, hold=True) for n in spk.PINS_BTN.values())
try:
    esp32.gpio_deep_sleep_hold(True)       # keep pull-ups latched while asleep
except Exception as e:
    spk.log("gpio_deep_sleep_hold: %r" % e)
esp32.wake_on_ext1(pins=pins, level=esp32.WAKEUP_ALL_LOW)   # = ANY_LOW on ESP32-S3
machine.RTC().memory(str(time.time()).encode())

o = spk.Oled(spk.bus_display())
o.lines("DEEP SLEEP", "", "screen goes off", "press any key", "to wake")
spk.log("entering deep sleep (display off)")
time.sleep_ms(2500)
o.power(False)
machine.deepsleep()
