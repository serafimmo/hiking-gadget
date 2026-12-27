"""Regenerate every firmware font module (firmware/ui/fonts/) from its source.

    python tools/fonts/fetch_fonts.py      # once: download the BDF sources
    python tools/build_fonts.py
"""
import os
import subprocess
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
BDF = os.path.join(TOOLS, "fonts", "bdf", "misc-fixed")
PD = "misc-fixed (public domain)"
OVERRIDES = os.path.join(TOOLS, "fonts", "overrides.txt")   # hand-drawn punctuation, see fontconv.py

TEXT = [
    # module, source, options
    ("f5x7", "5x7.bdf", ["--prop", "--tabular", "--space", "2"]),
    ("f6x10", "6x10.bdf", ["--prop", "--tabular", "--space", "3"]),
    ("f6x13b", "6x13B.bdf", ["--prop", "--tabular", "--space", "3"]),
]
DIGITS = [
    # module, style, height, stroke, width
    ("dxl", "geo", 32, 3, 18),        # home clock (stroke 3 chosen over 2 and 4, 2026-12-08)
    ("dl", "geo", 24, 3, 14),         # stopwatch / timer
    ("dm", "geo", 16, 2, 9),          # compass heading, secondary numbers
]


def run(args):
    r = subprocess.run([sys.executable, "-I"] + args, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode:
        sys.stderr.write(r.stderr)
        sys.exit(r.returncode)


def main():
    for name, src, opts in TEXT:
        run([os.path.join(TOOLS, "fontconv.py"), os.path.join(BDF, src), name, "--note", PD,
             "--override", OVERRIDES] + opts)
    for name, style, h, t, w in DIGITS:
        run([os.path.join(TOOLS, "digits.py"), style, str(h), str(t), name, "--width", str(w)])
    init = os.path.join(os.path.dirname(TOOLS), "firmware", "ui", "fonts", "__init__.py")
    if not os.path.exists(init):
        open(init, "w").close()


if __name__ == "__main__":
    main()
