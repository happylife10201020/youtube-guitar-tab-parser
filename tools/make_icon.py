"""Draws the app icon: a tab sheet with a play button -- video in, tab out.

Run from the repo root to regenerate everything in assets/icon/:

    python tools/make_icon.py

Writes app.icns (macOS bundle), app.ico (Windows exe), window.png (Tk window
icon) and app.png (1024px preview). iconutil, used for the .icns, ships with
macOS; elsewhere the .icns step is skipped.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icon")
SS = 4                      # supersampling factor for smooth edges

BG_TOP, BG_BOTTOM = (36, 92, 108), (16, 46, 56)
PAPER = (251, 251, 247)
STRING = (140, 152, 158)
INK = (28, 40, 46)
PLAY = (229, 72, 61)

FONTS = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "C:/Windows/Fonts/arialbd.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _font(size):
    for path in FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render(size, margin):
    """The icon at `size` px; `margin` is the empty border as a share of size.

    macOS icons sit inside a ~10% margin (Apple's grid); Windows icons use
    almost the whole square.
    """
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    m = int(n * margin)
    body = n - 2 * m

    def bx(f):              # a share of the body -> canvas pixels
        return m + int(body * f)

    # Rounded-square background with a vertical gradient.
    grad = Image.new("RGBA", (n, n))
    gd = ImageDraw.Draw(grad)
    for y in range(n):
        t = y / (n - 1)
        gd.line([(0, y), (n, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle([m, m, n - m, n - m], radius=int(body * 0.225), fill=255)
    img.paste(grad, (0, 0), mask)

    # The tab sheet, with a soft shadow.
    sheet = [bx(0.16), bx(0.13), bx(0.80), bx(0.87)]
    shadow = Image.new("L", (n, n), 0)
    off = int(body * 0.02)
    ImageDraw.Draw(shadow).rounded_rectangle([sheet[0] + off, sheet[1] + off * 2, sheet[2] + off, sheet[3] + off * 2],
                                             radius=int(body * 0.04), fill=110)
    shadow = shadow.filter(ImageFilter.GaussianBlur(body * 0.025))
    img.paste((0, 0, 0, 255), (0, 0), shadow)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(sheet, radius=int(body * 0.04), fill=PAPER)

    # Six strings, opened by a bar line on the left.
    left, right = bx(0.24), bx(0.72)
    top, bottom = bx(0.27), bx(0.66)
    strings = [top + (bottom - top) * k / 5 for k in range(6)]
    w = max(1, int(body * 0.013))
    for y in strings:
        d.line([(left, y), (right, y)], fill=STRING, width=w)
    d.line([(left, top), (left, bottom)], fill=STRING, width=w)

    # Fret numbers sitting on the strings, knocked out of the line behind them.
    font = _font(int(body * 0.105))
    for digit, string, fx in (("3", 4, 0.34), ("5", 2, 0.47), ("7", 1, 0.60)):
        cx, cy = bx(fx), strings[string]
        l, t, r, b = d.textbbox((0, 0), digit, font=font)
        tw, th = r - l, b - t
        pad = int(body * 0.008)
        d.rectangle([cx - tw / 2 - pad, cy - th / 2 - pad, cx + tw / 2 + pad, cy + th / 2 + pad], fill=PAPER)
        d.text((cx - tw / 2 - l, cy - th / 2 - t), digit, font=font, fill=INK)

    # Play button over the sheet's corner: the video the tab comes from.
    cx, cy, r = bx(0.775), bx(0.775), int(body * 0.16)
    ring = int(body * 0.028)
    d.ellipse([cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring], fill=PAPER)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=PLAY)
    s = r * 0.52
    d.polygon([(cx - s * 0.55, cy - s), (cx - s * 0.55, cy + s), (cx + s * 1.0, cy)], fill=PAPER)

    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    mac = render(1024, margin=0.098)
    mac.save(os.path.join(OUT, "app.png"))
    render(256, margin=0.04).save(os.path.join(OUT, "window.png"))

    full = render(256, margin=0.02)
    full.save(os.path.join(OUT, "app.ico"),
              sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    if shutil.which("iconutil"):
        work = tempfile.mkdtemp()
        iconset = os.path.join(work, "app.iconset")
        os.makedirs(iconset)
        for px in (16, 32, 128, 256, 512):
            render(px, 0.098).save(os.path.join(iconset, f"icon_{px}x{px}.png"))
            render(px * 2, 0.098).save(os.path.join(iconset, f"icon_{px}x{px}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(OUT, "app.icns")], check=True)
        shutil.rmtree(work)
    else:
        print("iconutil not found (not macOS): app.icns left as it was", file=sys.stderr)
    print("Icons written to", os.path.abspath(OUT))


if __name__ == "__main__":
    main()
