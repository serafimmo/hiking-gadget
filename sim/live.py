"""Interactive simulator: the real firmware app in a window, on the real clock.

    python sim/live.py [--scale 5] [--root DIR]

Keys: Up / Down = arrows, Enter = '#', Esc or Backspace = '*',
      [ and ] = battery -/+ 50 mV, Q = quit.
Settings and the clock checkpoint go to --root (default: a temp folder).
"""
import argparse
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "firmware"))

import app as appmod  # noqa: E402
from core import buttons as B  # noqa: E402
from fakehal import DeepSleep, FakeHal  # noqa: E402

KEYMAP = {"Up": B.UP, "Down": B.DOWN, "Return": B.OK, "KP_Enter": B.OK,
          "Escape": B.BACK, "BackSpace": B.BACK}


class LiveHal(FakeHal):
    """FakeHal on a real clock: a nap only records when to wake; the runner steps the app
    when that moment comes or a key changes."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        super().__init__(wall_ms=int(wall() * 1000))
        self._clock = clock
        self._start = clock()
        self.wake_at = 0

    def sync(self):
        now = int((self._clock() - self._start) * 1000)
        if now > self.t:
            self.wall += now - self.t
            self.t = now

    def nap(self, ms, light):
        self.wake_at = self.t + max(1, ms)

    def light_sleep(self, ms):
        self.wake_at = self.t + (3600000 if ms is None else max(1, ms))


class Runner:
    """Everything the window needs, without the window (so pytest can drive it)."""

    def __init__(self, root, clock=time.monotonic, wall=time.time):
        self.root = root
        self.hal = LiveHal(clock, wall)
        self.app = appmod.App(self.hal, root)
        self.asleep = None             # DeepSleep while "powered down"
        self._mask = 0
        self._frames = -1

    def set_keys(self, mask):
        self.hal.keymask = mask

    def tick(self):
        """Advance to the real time; returns True when there is a new picture."""
        hal = self.hal
        hal.sync()
        if self.asleep is not None:
            wake_timer = self.asleep.ms is not None and hal.t >= self._slept_at + self.asleep.ms
            if (hal.keymask and self.asleep.keys) or wake_timer:
                quiet = wake_timer and not hal.keymask
                self.app = appmod.App(hal, self.root, quiet)     # reboot from RTC memory
                self.asleep = None
                hal.disp = not quiet
            return False
        if hal.t >= hal.wake_at or hal.keymask != self._mask or hal.inq:
            self._mask = hal.keymask
            try:
                self.app.step()
            except DeepSleep as e:
                self.asleep = e
                self._slept_at = hal.t
                hal.disp = False
                return True
        if hal.frames != self._frames:
            self._frames = hal.frames
            return True
        return False

    def status(self):
        a, hal = self.app, self.hal
        if self.asleep is not None:
            return "deep sleep: any key wakes" if self.asleep.keys else "cut off: charge it"
        return "%s | battery %d mV | %s" % (("ON", "DIM", "OFF")[a.power.state], hal.mv,
                                            "dev" if a.settings.get("dev") else "battery mode")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scale", type=int, default=5)
    ap.add_argument("--root")
    o = ap.parse_args()
    import tkinter as tk
    from PIL import ImageEnhance, ImageTk
    from png import frame_image

    root_dir = o.root or tempfile.mkdtemp(prefix="hike_live_")
    run = Runner(os.path.join(root_dir, ""))
    win = tk.Tk()
    win.title("Hike v2 - live simulator")
    win.configure(bg="#101114")
    screen = tk.Label(win, bg="#1c1e22", bd=0, padx=10, pady=10)
    screen.pack(padx=16, pady=(16, 6))
    status = tk.Label(win, fg="#c8ccd4", bg="#101114", font=("Segoe UI", 10))
    status.pack(pady=(0, 4))
    tk.Label(win, text="arrows | Enter = #  | Esc = *  | [ ] battery | Q quit",
             fg="#787c84", bg="#101114", font=("Segoe UI", 9)).pack(pady=(0, 12))
    held = set()
    photo = [None]

    def key(e, down):
        if e.keysym in ("q", "Q") and down:
            win.destroy()
            return
        if e.keysym in ("bracketleft", "bracketright") and down:
            run.hal.mv += 50 if e.keysym == "bracketright" else -50
        bit = KEYMAP.get(e.keysym)
        if bit:
            (held.add if down else held.discard)(bit)
            m = 0
            for b in held:
                m |= b
            run.set_keys(m)

    def loop():
        if run.tick():
            hal = run.hal
            img = frame_image(hal.last if hal.disp else bytes(1024), o.scale)
            if hal.disp and hal.contrast_v is not None:
                img = ImageEnhance.Brightness(img).enhance(0.35 + 0.65 * hal.contrast_v / 255)
            photo[0] = ImageTk.PhotoImage(img)
            screen.configure(image=photo[0])
        status.configure(text=run.status())
        win.after(8, loop)

    win.bind("<KeyPress>", lambda e: key(e, True))
    win.bind("<KeyRelease>", lambda e: key(e, False))
    loop()
    win.mainloop()


if __name__ == "__main__":
    main()
