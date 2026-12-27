"""Font audition: render every candidate BDF font with real UI strings on a 128x64 frame.

    python sim/specimen_fonts.py OUT_DIR
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "firmware")]

import framebuf  # noqa: E402  (sim shim)
from png import sheet  # noqa: E402
from ui.font import Font  # noqa: E402

BDF = os.path.join(ROOT, "tools", "fonts", "bdf")
CANDIDATES = [
    ("4x6", "misc-fixed/4x6.bdf", ["--prop", "--tabular", "--space", "2"]),
    ("5x7", "misc-fixed/5x7.bdf", ["--prop", "--tabular", "--space", "2"]),
    ("5x8", "misc-fixed/5x8.bdf", ["--prop", "--tabular", "--space", "2"]),
    ("6x10", "misc-fixed/6x10.bdf", ["--prop", "--tabular"]),
    ("6x12", "misc-fixed/6x12.bdf", ["--prop", "--tabular"]),
    ("6x13", "misc-fixed/6x13.bdf", ["--prop", "--tabular"]),
    ("6x13B", "misc-fixed/6x13B.bdf", ["--prop", "--tabular"]),
    ("7x13B", "misc-fixed/7x13B.bdf", ["--prop", "--tabular"]),
    ("spleen6x12", "spleen/spleen-6x12.bdf", ["--prop", "--tabular"]),
    ("spleen8x16", "spleen/spleen-8x16.bdf", ["--prop", "--tabular"]),
]
LINES = ["ПН 7 ДЕК · СБ 12 ЯНВ", "Часовой пояс  МСК+3", "23.4° 48% 3.91В", "Подогрев 15 мин",
         "Калибровка компаса", "0123456789 СЕВ ЮГ"]


def load(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    out = sys.argv[1]
    mods = os.path.join(out, "fontmods")
    items = []
    for name, rel, opts in CANDIDATES:
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "fontconv.py"),
                        os.path.join(BDF, rel), "f_" + name, "--out", mods] + opts,
                       check=True, stdout=subprocess.DEVNULL)
        font = Font(load(os.path.join(mods, "f_" + name + ".py")))
        buf = bytearray(1024)
        fb = framebuf.FrameBuffer(buf, 128, 64, framebuf.MONO_VLSB)
        y = 0
        for line in LINES:
            if y + font.height > 64:
                break
            font.draw(fb, line, 1, y)
            y += font.height + 1
        items.append(("%s  (h=%d)" % (name, font.height), buf))
    print(sheet(items, os.path.join(out, "fonts.png"), cols=3, scale=4,
                title="Шрифты-кандидаты (пропорциональные, кириллица)"))


if __name__ == "__main__":
    main()
