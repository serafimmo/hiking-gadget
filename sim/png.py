"""Turn 128x64 MONO_VLSB frame buffers into PNG previews and labelled contact sheets."""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 128, 64
LIT = (236, 244, 255)      # white SSD1306 pixel, slightly cold
OFF = (0, 0, 0)
BEZEL = (28, 30, 34)
PAPER = (16, 17, 20)
INK = (200, 204, 212)
DIM = (120, 124, 132)

_FONT_CANDIDATES = ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def caption_font(size):
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def get_pixel(buf, x, y):
    return (buf[(y >> 3) * W + x] >> (y & 7)) & 1


def frame_image(buf, scale=5, gap=1):
    """Render one frame; gap > 0 leaves a dark seam between pixels like a real panel."""
    img = Image.new("RGB", (W * scale, H * scale), OFF)
    d = ImageDraw.Draw(img)
    s = scale - gap
    for y in range(H):
        for x in range(W):
            if get_pixel(buf, x, y):
                d.rectangle((x * scale, y * scale, x * scale + s - 1, y * scale + s - 1), fill=LIT)
    return img


def sheet(items, path, cols=3, scale=5, title=None, note=None):
    """items: list of (caption, buf). Writes a contact sheet PNG and returns its path."""
    pad, cap_h, bez = 28, 34, 10
    fw, fh = W * scale + 2 * bez, H * scale + 2 * bez
    rows = (len(items) + cols - 1) // cols
    top = 70 if title else 20
    bottom = 40 if note else 10
    img = Image.new("RGB", (pad + cols * (fw + pad), top + rows * (fh + cap_h + pad) + bottom), PAPER)
    d = ImageDraw.Draw(img)
    if title:
        d.text((pad, 18), title, font=caption_font(30), fill=INK)
    fcap = caption_font(20)
    for i, (cap, buf) in enumerate(items):
        cx = pad + (i % cols) * (fw + pad)
        cy = top + (i // cols) * (fh + cap_h + pad)
        d.text((cx, cy), cap, font=fcap, fill=INK)
        d.rounded_rectangle((cx, cy + cap_h, cx + fw - 1, cy + cap_h + fh - 1), radius=8, fill=BEZEL)
        img.paste(frame_image(buf, scale), (cx + bez, cy + cap_h + bez))
    if note:
        d.text((pad, img.height - 34), note, font=caption_font(18), fill=DIM)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    return path


ACCENT = (120, 200, 255)


def choice_sheet(rows, path, scale=4, title=None, note=None):
    """rows: [(question, [(label, buf, recommended)])], one question per row."""
    pad, q_h, cap_h, bez = 28, 46, 40, 10
    fw, fh = W * scale + 2 * bez, H * scale + 2 * bez
    cols = max(len(opts) for _, opts in rows)
    top = 80 if title else 20
    row_h = q_h + cap_h + fh + pad
    bottom = 60 if note else 10
    img = Image.new("RGB", (pad + cols * (fw + pad), top + len(rows) * row_h + bottom), PAPER)
    d = ImageDraw.Draw(img)
    if title:
        d.text((pad, 20), title, font=caption_font(32), fill=INK)
    fq, fl, fs = caption_font(26), caption_font(24), caption_font(18)
    for r, (question, opts) in enumerate(rows):
        y = top + r * row_h
        d.text((pad, y), question, font=fq, fill=INK)
        for i, (label, buf, rec) in enumerate(opts):
            cx = pad + i * (fw + pad)
            cy = y + q_h
            d.text((cx, cy), label, font=fl, fill=ACCENT if rec else INK)
            if rec:
                lw = d.textlength(label, font=fl)
                d.text((cx + lw + 14, cy + 5), "recommended", font=fs, fill=ACCENT)
            box = (cx, cy + cap_h, cx + fw - 1, cy + cap_h + fh - 1)
            d.rounded_rectangle(box, radius=8, fill=BEZEL,
                                outline=ACCENT if rec else None, width=3 if rec else 0)
            img.paste(frame_image(buf, scale), (cx + bez, cy + cap_h + bez))
    if note:
        d.text((pad, img.height - 48), note, font=caption_font(24), fill=ACCENT)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    return path
