# Entry point on the gadget (board root, next to app.py).
#
#   UP + DOWN held at reset   safe mode: the app does not start, the REPL stays free
#   timer wake-up             the app starts dark: a climate sample, or a timer about to end
#   after "Turn off"          a key wake-up boots only while '#' is held, else back to sleep
#   crash                     traceback appended to /crash.txt and the board restarts; after
#                             3 crashes in a row it shows the error and sleeps until a key
#
# The first checks run before the big imports, so a press in a pocket costs ~1 s of boot,
# not a full start of the app.
import json
import time

import machine
from machine import Pin

from hal import board, sleep

CRASH_LOG = "crash.txt"
CRASH_LOG_MAX = 4096
MAX_CRASHES = 3
HOLD_MS = 300


def rtc_state(rtc):
    try:
        d = json.loads(rtc.memory() or b"{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def rtc_put(rtc, d):
    try:
        rtc.memory(json.dumps(d).encode())
    except (OSError, ValueError):
        pass


def down(gpio):
    return Pin(gpio).value() == 0


def held_for(gpio, ms):
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < ms:
        if not down(gpio):
            return False
        time.sleep_ms(10)
    return True


def stay_off_unless_held(rtc):
    """Switched off by the user: only a held '#' turns the gadget on. A running timer
    still wakes it (timer wake-ups pass straight through)."""
    st = rtc_state(rtc)
    if not st.get("off") or machine.reset_cause() != machine.DEEPSLEEP_RESET:
        return
    if machine.wake_reason() == machine.TIMER_WAKE:
        return
    if down(board.PIN_OK) and held_for(board.PIN_OK, HOLD_MS):
        return
    wd = st.get("wd")
    ms = max(1, wd - sleep.wall_ms()) if isinstance(wd, int) else None
    sleep.deep_sleep(ms, (board.PIN_OK,))


def log_crash(path, text):
    try:
        try:
            with open(path) as f:
                old = f.read()
        except OSError:
            old = ""
        stamp = "--- utc %d, up %d ms\n" % (sleep.wall_ms() // 1000, time.ticks_ms())
        with open(path, "w") as f:
            f.write((old + stamp + text)[-CRASH_LOG_MAX:])
    except OSError:
        pass


def show_error(hal, e, n):
    """Plain built-in 8x8 font: the UI code itself may be what crashed."""
    if hal is None:
        return
    try:
        import framebuf
        buf = bytearray(1024)
        fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
        fb.text("ERROR %d/%d" % (n, MAX_CRASHES), 0, 0, 1)
        fb.text(type(e).__name__[:16], 0, 14, 1)
        msg = str(e)
        fb.text(msg[:16], 0, 26, 1)
        fb.text(msg[16:32], 0, 36, 1)
        fb.text("see crash.txt", 0, 54, 1)
        hal.display_on(True)
        hal.show(buf)
    except Exception:                # the error screen must never stop the restart
        pass


def crashed(rtc, hal, e, root):
    import io
    import sys
    out = io.StringIO()
    sys.print_exception(e, out)
    text = out.getvalue()
    print(text)
    log_crash(root + CRASH_LOG, text)
    st = rtc_state(rtc)
    n = st.get("cr", 0) if isinstance(st.get("cr"), int) else 0
    n += 1
    st["cr"] = n                     # app.persist() rewrites the state, clearing the count
    rtc_put(rtc, st)
    show_error(hal, e, n)
    if n < MAX_CRASHES:
        time.sleep_ms(3000)
        machine.reset()
    time.sleep_ms(15000)             # crash loop: stop retrying, keep the battery
    st["cr"] = 0
    rtc_put(rtc, st)
    if hal is not None:
        hal.display_on(False)
    sleep.deep_sleep(None, sleep.ALL_KEYS)


def main(root="/"):
    rtc = machine.RTC()
    sleep.key_pins()
    if down(board.PIN_UP) and down(board.PIN_DOWN):
        print("safe mode: UP+DOWN held at reset, app not started")
        return
    stay_off_unless_held(rtc)
    cold = machine.reset_cause() != machine.DEEPSLEEP_RESET
    if board.CPU_HZ:
        machine.freq(board.CPU_HZ)
    hal = None
    try:
        from hal.device import DeviceHal
        hal = DeviceHal(root)
        if board.USE_WDT:
            hal.wdt = machine.WDT(timeout=board.WDT_MS)
        import app
        a = app.App(hal, root, quiet=not cold and machine.wake_reason() == machine.TIMER_WAKE)
        if cold:
            from ui.screens import overlays
            a.open_overlay(overlays.Splash(a, a.mono()))
        a.run()
    except KeyboardInterrupt:
        print("stopped: REPL")       # Ctrl-C from mpremote / tools/deploy.py
    except Exception as e:
        crashed(rtc, hal, e, root)


if __name__ == "__main__":
    main()
