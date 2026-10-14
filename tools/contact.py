#!/usr/bin/env python3
"""Build contact-sheet previews for quick viewing."""
import argparse
import glob
import os
import sys

from PIL import Image, ImageDraw

BG = (32, 32, 40)
FG = (230, 230, 230)


def checker(w, h, s=8):
    img = Image.new("RGBA", (w, h), (60, 60, 70, 255))
    d = ImageDraw.Draw(img)
    for y in range(0, h, s):
        for x in range((y // s) % 2 * s, w, 2 * s):
            d.rectangle([x, y, x + s - 1, y + s - 1], fill=(80, 80, 92, 255))
    return img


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
        bgc = checker(t.width, t.height)
        bgc.alpha_composite(t)
        sheet.paste(bgc.convert("RGB"), (x, y))
        d.text((c * cell + 4, top + r * (cell + 14) + cell), os.path.basename(p)[-24:], fill=FG)
    sheet.save(path)
    print(f"wrote {path}")


def compare(names, dirs, path, cell=256, rows_max=10):
    rows = [n for n in names if all(os.path.exists(os.path.join(d, n)) for _, d in dirs)][:rows_max]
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
            # All columns are 4x; show the same top-left region (<=64x64 source px).
            crop = img.crop((0, 0, min(img.width, 256), min(img.height, 256)))
            t = fit(crop, cell - 8)
            bgc = checker(t.width, t.height)
            bgc.alpha_composite(t)
            sheet.paste(bgc.convert("RGB"), (c * cell + 4, top + r * (cell + 14)))
        d.text((4, top + r * (cell + 14) + cell - 4), n[-40:], fill=FG)
    sheet.save(path)
    print(f"wrote {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    o = args.out
    pv = os.path.join(o, "preview")
    os.makedirs(pv, exist_ok=True)

    def g(pattern):
        return sorted(glob.glob(os.path.join(o, pattern)))

    grid(g("raw/mgba/screens/*.png")[:40], os.path.join(pv, "mgba_screens.png"), cell=256, cols=5,
         title="mGBA screenshots (accurate)")
    grid(g("raw/mgba/obj/*.png")[:160], os.path.join(pv, "mgba_obj_sprites.png"), cell=96, cols=16,
         title="OBJ sprites from VRAM+OAM+palette dumps (accurate palettes)")
    grid(g("raw/mgba/bg/*.png")[:24], os.path.join(pv, "mgba_bg_layers.png"), cell=256, cols=4,
         title="BG layers from VRAM dumps")
    grid(g("raw/lz77_4bpp/*.png")[:96], os.path.join(pv, "lz77_4bpp_palette.png"),
         title="LZ77 scan, 4bpp, nearest ROM palette guess")
    grid(g("raw/rom_pages_4bpp/*.png")[:72], os.path.join(pv, "rom_pages.png"), cell=128, cols=12,
         title="Raw ROM 4bpp grayscale pages (256KiB each)")
    pal = os.path.join(o, "raw/palettes.png")
    if os.path.exists(pal):
        Image.open(pal).save(os.path.join(pv, "palette_candidates.png"))

    ai = sorted(os.path.basename(p) for p in g("ai/*.png"))
    names = ai or sorted(os.path.basename(p) for p in g("xbrz/*.png"))
    dirs = [("nearest4x", os.path.join(o, "nearest4x")), ("xbrz / scale2x", os.path.join(o, "xbrz"))]
    if ai:
        dirs.append(("Real-ESRGAN x4 anime", os.path.join(o, "ai")))
    compare(names, dirs, os.path.join(pv, "compare_scalers.png"))
    if ai:
        grid([os.path.join(o, "ai", n) for n in ai], os.path.join(pv, "ai_sample.png"), cell=192, cols=6,
             title="Real-ESRGAN sample")
    return 0


if __name__ == "__main__":
    sys.exit(main())
