#!/usr/bin/env python3
"""Build contact-sheet previews for quick viewing."""
import argparse
import glob
import os
import sys

from PIL import Image, ImageDraw

BG = (32, 32, 40)
FG = (230, 230, 230)


def fit(img, box):
    img = img.convert("RGBA")
    s = min(box / img.width, box / img.height)
    if s >= 1:
        s = int(s)
    w, h = max(1, int(img.width * s)), max(1, int(img.height * s))
    return img.resize((w, h), Image.NEAREST if s >= 1 else Image.LANCZOS)


def grid(files, path, cell=160, cols=8, title=""):
    if not files:
        return
    rows = (len(files) + cols - 1) // cols
    top = 24
    sheet = Image.new("RGB", (cols * cell, top + rows * (cell + 14)), BG)
    d = ImageDraw.Draw(sheet)
    d.text((6, 6), title, fill=FG)
    for i, p in enumerate(files):
        r, c = divmod(i, cols)
        t = fit(Image.open(p), cell - 8)
        x = c * cell + (cell - t.width) // 2
        y = top + r * (cell + 14) + (cell - t.height) // 2
        sheet.paste(t, (x, y), t)
        d.text((c * cell + 4, top + r * (cell + 14) + cell), os.path.basename(p)[:22], fill=FG)
    sheet.save(path)
    print(f"wrote {path}")


def compare(names, dirs, path, cell=256):
    rows = []
    for n in names:
        if all(os.path.exists(os.path.join(d, n)) for _, d in dirs):
            rows.append(n)
    rows = rows[:8]
    if not rows:
        return
    top = 24
    sheet = Image.new("RGB", (len(dirs) * cell, top + len(rows) * (cell + 14)), BG)
    d = ImageDraw.Draw(sheet)
    for c, (label, _) in enumerate(dirs):
        d.text((c * cell + 6, 6), label, fill=FG)
    for r, n in enumerate(rows):
        for c, (_, dd) in enumerate(dirs):
            img = Image.open(os.path.join(dd, n)).convert("RGBA")
            # Show a 64x64 source-pixel crop scaled to the cell to compare scalers fairly.
            scale = img.width / Image.open(os.path.join(dirs[0][1], n)).width
            crop = img.crop((0, 0, int(64 * scale), int(64 * scale)))
            t = crop.resize((cell - 8, cell - 8), Image.NEAREST)
            sheet.paste(t, (c * cell + 4, top + r * (cell + 14)), t)
        d.text((4, top + r * (cell + 14) + cell - 4), n, fill=FG)
    sheet.save(path)
    print(f"wrote {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    o = args.out
    pv = os.path.join(o, "preview")
    os.makedirs(pv, exist_ok=True)

    raw = sorted(glob.glob(os.path.join(o, "raw/lz77_4bpp/*.png")))
    grid(raw[:96], os.path.join(pv, "contact_lz77_4bpp_palette.png"), title="LZ77 blocks, 4bpp, nearest ROM palette (first 96)")
    gray = sorted(glob.glob(os.path.join(o, "raw/lz77_4bpp_gray/*.png")))
    grid(gray[:96], os.path.join(pv, "contact_lz77_4bpp_gray.png"), title="LZ77 blocks, 4bpp grayscale (first 96)")
    pages = sorted(glob.glob(os.path.join(o, "raw/rom_pages_4bpp/*.png")))
    grid(pages[:72], os.path.join(pv, "contact_rom_pages.png"), cell=128, cols=12, title="Raw ROM 4bpp pages (256KiB each)")
    pal = os.path.join(o, "raw/palettes.png")
    if os.path.exists(pal):
        Image.open(pal).save(os.path.join(pv, "palettes.png"))

    ai = sorted(os.path.basename(p) for p in glob.glob(os.path.join(o, "ai/*.png")))
    names = ai or sorted(os.path.basename(p) for p in glob.glob(os.path.join(o, "xbrz/*.png")))
    dirs = [("raw (nearest view)", os.path.join(o, "raw/lz77_4bpp")),
            ("nearest4x", os.path.join(o, "nearest4x")),
            ("xbrz / scale2x", os.path.join(o, "xbrz"))]
    if ai:
        dirs.append(("Real-ESRGAN x4 anime", os.path.join(o, "ai")))
    compare(names, dirs, os.path.join(pv, "compare_scalers.png"))
    if ai:
        grid([os.path.join(o, "ai", n) for n in ai], os.path.join(pv, "contact_ai.png"), cell=256, cols=6, title="Real-ESRGAN sample")
    return 0


if __name__ == "__main__":
    sys.exit(main())
