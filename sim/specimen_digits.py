"""Digit audition: every procedural digit style at clock / stopwatch / heading sizes.

    python sim/specimen_digits.py OUT_DIR
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "firmware")]

import framebuf  # noqa: E402
from png import sheet  # noqa: E402
from specimen_fonts import load  # noqa: E402
from ui.font import CENTER, Font  # noqa: E402

# label, style, height, stroke, width
VARIANTS = [
    ("geo, stroke 3", "geo", 32, 3, 18),
    ("geo, stroke 2 (thin)", "geo", 32, 2, 18),
    ("geo, stroke 4 (bold)", "geo", 30, 4, 18),
    ("seg, stroke 3", "seg", 32, 3, 17),
    ("seg, stroke 4", "seg", 30, 4, 17),
    ("geo, stroke 3, narrow", "geo", 32, 3, 16),
]


def gen(out, style, h, t, w, name):
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "digits.py"), style, str(h),
                    str(t), name, "--width", str(w), "--out", out], check=True,
                   stdout=subprocess.DEVNULL)
    return Font(load(os.path.join(out, name + ".py")))


def main():
    out = sys.argv[1]
    mods = os.path.join(out, "digitmods")
    items = []
    for i, (label, style, h, t, w) in enumerate(VARIANTS):
        xl = gen(mods, style, h, t, w, "d%d_xl" % i)
        md = gen(mods, style, 16, max(2, t - 1), 9, "d%d_md" % i)
        buf = bytearray(1024)
        fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
        xl.draw(fb, "14:27", 62, 4, align=CENTER)
        md.draw(fb, "05:42.37", 4, 46)
        md.draw(fb, "273°", 124, 46, align=2)
        items.append(("%d. %s" % (i + 1, label), buf))
        buf2 = bytearray(1024)
        fb2 = framebuf.FrameBuffer(buf2, 128, 64, framebuf.MONO_VLSB)
        xl.draw(fb2, "0123", 2, 0)
        xl.draw(fb2, "4567", 2, 32)
        xl.draw(fb2, "89", 86, 16)
        items.append(("%d. all digits" % (i + 1), buf2))
    print(sheet(items, os.path.join(out, "digits.png"), cols=4, scale=4,
                title="Large digits: styles"))


if __name__ == "__main__":
    main()
