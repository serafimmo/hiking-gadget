# Deep-sleep entry and the wall clock, shared by DeviceHal and main.py (which must be able
# to go back to sleep before the big app modules are even imported).
import time

import esp32
import machine
from machine import Pin

from hal import board

EPOCH_S = 946684800 if time.gmtime(0)[0] == 2000 else 0   # this port's epoch -> 1970
ALL_KEYS = tuple(g for g, _ in board.KEYS)


def wall_ms():
    return time.time_ns() // 1000000 + EPOCH_S * 1000


def key_pins():
    """Key inputs with pull-ups, releasing the hold left over from deep sleep."""
    pins = []
    for g, _ in board.KEYS:
        try:
            pins.append(Pin(g, Pin.IN, Pin.PULL_UP, hold=False))
        except TypeError:
            pins.append(Pin(g, Pin.IN, Pin.PULL_UP))
    return pins


def arm_keys(gpios):
    """Wake on any of these GPIOs going low (empty = no key wake-up).
    On the S3 "ALL_LOW" is the ESP-IDF alias of ANY_LOW. VERIFY in spike s5/s6."""
    pins = tuple(Pin(g) for g in gpios)
    esp32.wake_on_ext1(pins=pins if pins else None, level=esp32.WAKEUP_ALL_LOW)


def deep_sleep(ms, gpios):
    """Never returns: the board reboots into main.py on wake-up (key or timer)."""
    for g in gpios:
        try:
            Pin(g, Pin.IN, Pin.PULL_UP, hold=True)    # keep the pull-up while asleep
        except TypeError:
            pass
    if gpios:
        try:
            esp32.gpio_deep_sleep_hold(True)
        except (AttributeError, OSError):
            pass
    arm_keys(gpios)
    if ms is None:
        machine.deepsleep()
    else:
        machine.deepsleep(max(1, ms))
