#!/usr/bin/env python3
"""Upscale extracted images: nearest-neighbour 4x and xBRZ 4x (fallback: ImageMagick Scale2x x2)."""
import argparse
import glob
import os
import shutil
import subprocess
import sys

from PIL import Image


def pixel_art_backend():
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

        return "scale2x(EPX) x2 via ImageMagick -magnify", run
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", nargs="+", default=["out/raw/lz77_4bpp"],
                    help="label=dir pairs, in priority order for the AI sample")
    ap.add_argument("--out", default="out")
    ap.add_argument("--limit", type=int, default=400, help="max images per source")
    ap.add_argument("--ai-sample", type=int, default=30)
    args = ap.parse_args()

    files = []
    for spec in args.src:
        label, _, d = spec.partition("=") if "=" in spec else (os.path.basename(spec), "", spec)
        got = sorted(glob.glob(os.path.join(d, "*.png")))[: args.limit]
        print(f"{label}: {len(got)} images from {d}")
        files += [(label, p) for p in got]

    dn = os.path.join(args.out, "nearest4x")
    dx = os.path.join(args.out, "xbrz")
    da = os.path.join(args.out, "ai_input")
    for d in (dn, dx, da):
        os.makedirs(d, exist_ok=True)

    name, fn = pixel_art_backend()
    print(f"pixel-art scaler: {name}")
    with open(os.path.join(dx, "SCALER.txt"), "w") as f:
        f.write(f"{name}\n")

    candidates = []
    for label, p in files:
        img = Image.open(p).convert("RGBA")
        base = f"{label}__{os.path.basename(p)}"
        img.resize((img.width * 4, img.height * 4), Image.NEAREST).save(os.path.join(dn, base))
        if fn is not None:
            try:
                fn(img).save(os.path.join(dx, base))
            except Exception as e:  # noqa: BLE001
                print(f"  pixel-art scaler failed on {base}: {e}")
        if 16 * 16 <= img.width * img.height <= 256 * 256:
            candidates.append((base, img))
    # Spread the AI sample across all frames/sources instead of taking the first N (title-screen logo pieces).
    step = max(1, len(candidates) / max(1, args.ai_sample))
    picked = [candidates[int(i * step)] for i in range(min(args.ai_sample, len(candidates)))]
    for base, img in picked:
        img.save(os.path.join(da, base))
    print(f"AI sample: {len(picked)} of {len(candidates)} candidates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
