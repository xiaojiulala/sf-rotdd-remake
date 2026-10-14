#!/usr/bin/env python3
"""Upscale extracted sheets: nearest-neighbour 4x and xBRZ 4x (fallbacks: ImageMagick Scale2x)."""
import argparse
import glob
import os
import shutil
import subprocess
import sys

from PIL import Image


def xbrz_backend():
    try:
        import xbrz  # type: ignore  # pip install xbrz.py

        return "xbrz", lambda img: xbrz.scale_pillow(img.convert("RGBA"), 4)
    except Exception as e:  # noqa: BLE001
        print(f"xbrz.py unavailable ({e}); trying ImageMagick -magnify (Scale2x)")
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        def run(img, _m=magick):
            tmp_in = "/tmp/_up_in.png"
            tmp_out = "/tmp/_up_out.png"
            img.convert("RGBA").save(tmp_in)
            subprocess.run([_m, tmp_in, "-magnify", "-magnify", tmp_out], check=True)
            return Image.open(tmp_out).copy()

        return "scale2x", run
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="out/raw/lz77_4bpp")
    ap.add_argument("--out", default="out")
    ap.add_argument("--limit", type=int, default=600)
    ap.add_argument("--ai-sample", type=int, default=30)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.src, "*.png")))[: args.limit]
    print(f"{len(files)} images to upscale")
    dn = os.path.join(args.out, "nearest4x")
    dx = os.path.join(args.out, "xbrz")
    da = os.path.join(args.out, "ai_input")
    for d in (dn, dx, da):
        os.makedirs(d, exist_ok=True)

    name, fn = xbrz_backend()
    print(f"pixel-art scaler: {name}")
    with open(os.path.join(dx, "SCALER.txt"), "w") as f:
        f.write(f"{name}\n")

    # Small sheets are preferred for the AI sample to keep CPU/lavapipe runtime sane.
    small = []
    for p in files:
        img = Image.open(p)
        base = os.path.basename(p)
        img.convert("RGBA").resize((img.width * 4, img.height * 4), Image.NEAREST).save(os.path.join(dn, base))
        if fn is not None:
            try:
                fn(img).save(os.path.join(dx, base))
            except Exception as e:  # noqa: BLE001
                print(f"  xbrz failed on {base}: {e}")
        if img.width * img.height <= 128 * 128:
            small.append(p)

    sample = (small + [f for f in files if f not in small])[: args.ai_sample]
    for p in sample:
        Image.open(p).convert("RGB").save(os.path.join(da, os.path.basename(p)))
    print(f"AI sample: {len(sample)} images")
    return 0


if __name__ == "__main__":
    sys.exit(main())
