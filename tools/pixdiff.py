"""Pixel-exact comparison of two 128x64 frames: the gadget's screenshot vs the simulator.

    python tools/pixdiff.py device.bin sim.bin [diff.png]

.bin files are raw 1024-byte MONO_VLSB frames: `bridge.py shot x.png --bin x.bin` on the
gadget side, `sim/render.py OUT --raw` (OUT/frames/NN.bin) on the simulator side.
In diff.png: grey = lit in both, red = only on the gadget, cyan = only in the simulator.
Exit code 0 when identical, 1 when not.
"""
import sys

W, H = 128, 64


def pixels(buf):
    return {(x, y) for y in range(H) for x in range(W) if buf[(y >> 3) * W + x] >> (y & 7) & 1}


def compare(a, b):
    """(only_a, only_b) as sets of (x, y)."""
    pa, pb = pixels(a), pixels(b)
    return pa - pb, pb - pa


def diff_image(a, b, scale=6):
    from PIL import Image, ImageDraw
    only_a, only_b = compare(a, b)
    both = pixels(a) & pixels(b)
    img = Image.new("RGB", (W * scale, H * scale), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for pts, col in ((both, (90, 90, 90)), (only_a, (255, 60, 60)), (only_b, (60, 220, 255))):
        for x, y in pts:
            d.rectangle((x * scale, y * scale, x * scale + scale - 2, y * scale + scale - 2), fill=col)
    return img


def load(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) != W * H // 8:
        raise SystemExit("%s: %d bytes, expected %d" % (path, len(data), W * H // 8))
    return data


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    a, b = load(argv[0]), load(argv[1])
    only_a, only_b = compare(a, b)
    if len(argv) > 2:
        diff_image(a, b).save(argv[2])
    if not only_a and not only_b:
        print("identical")
        return 0
    box = only_a | only_b
    print("%d pixels differ (%d only on the gadget, %d only in the simulator), box x %d-%d y %d-%d"
          % (len(box), len(only_a), len(only_b), min(p[0] for p in box), max(p[0] for p in box),
             min(p[1] for p in box), max(p[1] for p in box)))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
