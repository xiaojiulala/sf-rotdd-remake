#!/usr/bin/env python3
"""Best-effort GBA graphics extraction.

- Scans the ROM for GBA BIOS LZ77 (type 0x10) compressed blocks and
  decompresses plausible ones.
- Renders decompressed blocks as 4bpp / 8bpp tile sheets.
- Looks for BGR555 16-colour palettes near each block and applies the
  closest plausible one (grayscale fallback).
- Renders the raw (uncompressed) ROM as 4bpp grayscale pages for spotting
  uncompressed graphics such as fonts.
"""
import argparse
import csv
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

TILES_PER_ROW = 16


def lz77_decompress(rom, off, max_size):
    if rom[off] != 0x10:
        return None
    size = rom[off + 1] | (rom[off + 2] << 8) | (rom[off + 3] << 16)
    if size < 64 or size > max_size:
        return None
    out = bytearray()
    src = off + 4
    end = len(rom)
    while len(out) < size:
        if src >= end:
            return None
        flags = rom[src]
        src += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                if src + 1 >= end:
                    return None
                b0 = rom[src]
                b1 = rom[src + 1]
                src += 2
                length = (b0 >> 4) + 3
                disp = (((b0 & 0xF) << 8) | b1) + 1
                if disp > len(out):
                    return None
                start = len(out) - disp
                for i in range(length):
                    out.append(out[start + i])
            else:
                if src >= end:
                    return None
                out.append(rom[src])
                src += 1
    return bytes(out[:size]), src - off


def plausible(data, consumed):
    if consumed < 16:
        return False
    # Literal-only garbage expands to ~9/8 of the output.
    if consumed > len(data) * 1.02:
        return False
    arr = np.frombuffer(data, dtype=np.uint8)
    if np.count_nonzero(arr) < len(arr) * 0.05:
        return False
    if len(np.unique(arr)) < 3:
        return False
    return True


def tiles_4bpp(data):
    n = len(data) // 32
    if n == 0:
        return None
    arr = np.frombuffer(data[: n * 32], dtype=np.uint8).reshape(n, 8, 4)
    px = np.stack([arr & 0x0F, arr >> 4], axis=-1).reshape(n, 8, 8)
    return arrange(px)


def tiles_8bpp(data):
    n = len(data) // 64
    if n == 0:
        return None
    px = np.frombuffer(data[: n * 64], dtype=np.uint8).reshape(n, 8, 8)
    return arrange(px)


def arrange(px, tpr=TILES_PER_ROW):
    n = px.shape[0]
    cols = min(tpr, n)
    rows = (n + cols - 1) // cols
    pad = rows * cols - n
    if pad:
        px = np.concatenate([px, np.zeros((pad, 8, 8), dtype=px.dtype)])
    return px.reshape(rows, cols, 8, 8).transpose(0, 2, 1, 3).reshape(rows * 8, cols * 8)


def bgr555_to_rgb(vals):
    vals = np.asarray(vals, dtype=np.uint16)
    r = (vals & 0x1F).astype(np.uint32)
    g = ((vals >> 5) & 0x1F).astype(np.uint32)
    b = ((vals >> 10) & 0x1F).astype(np.uint32)
    rgb = np.stack([r, g, b], axis=-1) * 255 // 31
    return rgb.astype(np.uint8)


def find_palette_candidates(rom):
    """Return ROM offsets (4-byte aligned) that look like 16-colour BGR555 palettes."""
    u16 = np.frombuffer(rom[: len(rom) // 2 * 2], dtype="<u2")
    n = len(u16) - 16
    hib = (u16 & 0x8000) != 0
    zero = u16 == 0
    ff = u16 == 0x7FFF
    c_hib = np.concatenate([[0], np.cumsum(hib, dtype=np.int64)])
    c_zero = np.concatenate([[0], np.cumsum(zero, dtype=np.int64)])
    c_ff = np.concatenate([[0], np.cumsum(ff, dtype=np.int64)])
    idx = np.arange(0, n, 2)
    ok = (c_hib[idx + 16] - c_hib[idx] == 0)
    ok &= (c_zero[idx + 16] - c_zero[idx] <= 2)
    ok &= (c_ff[idx + 16] - c_ff[idx] <= 3)
    cand = idx[ok]
    good = []
    for i in cand:
        w = u16[i : i + 16]
        uniq = len(np.unique(w))
        if uniq < 8:
            continue
        # Reject ascending/structured tables (pointers, lookup tables).
        d = np.diff(w.astype(np.int32))
        if np.all(d > 0) or np.all(d < 0):
            continue
        # Real palettes rarely have every high byte equal (that is text/table data).
        if len(np.unique(w >> 8)) < 4:
            continue
        good.append(int(i) * 2)
    return np.array(good, dtype=np.int64)


def nearest_palette(pal_offsets, rom, block_off, window):
    if len(pal_offsets) == 0:
        return None, None
    pos = np.searchsorted(pal_offsets, block_off)
    best = None
    for j in (pos - 1, pos):
        if 0 <= j < len(pal_offsets):
            dist = abs(int(pal_offsets[j]) - block_off)
            if dist <= window and (best is None or dist < best[0]):
                best = (dist, int(pal_offsets[j]))
    if best is None:
        return None, None
    off = best[1]
    vals = np.frombuffer(rom[off : off + 32], dtype="<u2")
    return off, bgr555_to_rgb(vals)


def to_image(px, palette_rgb=None, levels=16):
    img = Image.fromarray(px.astype(np.uint8), mode="P")
    if palette_rgb is None:
        step = 255 // (levels - 1)
        pal = []
        for i in range(256):
            v = min(255, (i % levels) * step)
            pal += [v, v, v]
    else:
        pal = palette_rgb.reshape(-1).tolist()
        pal += [0] * (768 - len(pal))
    img.putpalette(pal)
    return img


def render_palette_sheet(rom, pal_offsets, path, limit=512):
    pal_offsets = pal_offsets[:limit]
    if len(pal_offsets) == 0:
        return
    sw = 12
    rows = len(pal_offsets)
    img = Image.new("RGB", (16 * sw + 90, rows * sw), (40, 40, 40))
    d = ImageDraw.Draw(img)
    for r, off in enumerate(pal_offsets):
        vals = np.frombuffer(rom[off : off + 32], dtype="<u2")
        rgb = bgr555_to_rgb(vals)
        for c in range(16):
            d.rectangle([c * sw, r * sw, c * sw + sw - 1, r * sw + sw - 1], fill=tuple(int(x) for x in rgb[c]))
        d.text((16 * sw + 4, r * sw), f"{off:07X}", fill=(220, 220, 220))
    img.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom")
    ap.add_argument("--out", default="out/raw")
    ap.add_argument("--max-blocks", type=int, default=3000)
    ap.add_argument("--max-size", type=int, default=0x20000)
    ap.add_argument("--min-size", type=int, default=256)
    ap.add_argument("--pal-window", type=int, default=0x40000)
    ap.add_argument("--rom-pages", type=int, default=80)
    ap.add_argument("--time-budget", type=int, default=1800)
    args = ap.parse_args()

    rom = open(args.rom, "rb").read()
    print(f"ROM size: {len(rom)} bytes")
    title = rom[0xA0:0xAC].decode("ascii", "replace")
    code = rom[0xAC:0xB0].decode("ascii", "replace")
    print(f"Header title={title!r} code={code!r}")

    d4 = os.path.join(args.out, "lz77_4bpp")
    d4g = os.path.join(args.out, "lz77_4bpp_gray")
    d8 = os.path.join(args.out, "lz77_8bpp")
    dpages = os.path.join(args.out, "rom_pages_4bpp")
    dbin = os.path.join(args.out, "lz77_bin")
    for d in (d4, d4g, d8, dpages, dbin):
        os.makedirs(d, exist_ok=True)

    t0 = time.time()
    print("Searching palette candidates...")
    pal_offsets = find_palette_candidates(rom)
    print(f"  {len(pal_offsets)} palette candidates ({time.time() - t0:.1f}s)")
    render_palette_sheet(rom, pal_offsets, os.path.join(args.out, "palettes.png"))

    print("Scanning LZ77 blocks...")
    t1 = time.time()
    rows = []
    off = 0
    n = len(rom) - 4
    found = 0
    # Fast pre-filter: 4-byte aligned 0x10 bytes with sane size field.
    arr = np.frombuffer(rom, dtype=np.uint8)
    cand = np.nonzero(arr[: n : 4] == 0x10)[0] * 4
    sizes = arr[cand + 1].astype(np.int64) | (arr[cand + 2].astype(np.int64) << 8) | (arr[cand + 3].astype(np.int64) << 16)
    mask = (sizes >= args.min_size) & (sizes <= args.max_size)
    cand = cand[mask]
    print(f"  {len(cand)} header candidates")
    skip_until = 0
    for off in cand:
        off = int(off)
        if off < skip_until:
            continue
        if time.time() - t1 > args.time_budget:
            print("  time budget reached, stopping scan")
            break
        res = lz77_decompress(rom, off, args.max_size)
        if res is None:
            continue
        data, consumed = res
        if not plausible(data, consumed):
            continue
        skip_until = off + consumed
        found += 1
        name = f"{off:07X}_{len(data):05X}"
        with open(os.path.join(dbin, name + ".bin"), "wb") as f:
            f.write(data)
        px4 = tiles_4bpp(data)
        pal_off, pal = nearest_palette(pal_offsets, rom, off, args.pal_window)
        if px4 is not None:
            to_image(px4, pal).save(os.path.join(d4, name + ".png"))
            to_image(px4, None).save(os.path.join(d4g, name + ".png"))
        if len(data) >= 2048:
            px8 = tiles_8bpp(data)
            if px8 is not None:
                to_image(px8, None, levels=256).save(os.path.join(d8, name + ".png"))
        rows.append([f"0x{off:07X}", len(data), consumed, f"{consumed / len(data):.2f}",
                     f"0x{pal_off:07X}" if pal_off is not None else ""])
        if found >= args.max_blocks:
            print("  max blocks reached")
            break
    print(f"  {found} plausible LZ77 blocks ({time.time() - t1:.1f}s)")

    with open(os.path.join(args.out, "lz77_index.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rom_offset", "decompressed_size", "compressed_size", "ratio", "palette_offset"])
        w.writerows(rows)

    print("Rendering raw ROM pages (4bpp grayscale)...")
    page = 0x40000  # 256 KiB -> 8192 tiles -> 32 tiles per row = 256x2048 px
    for i in range(min(args.rom_pages, (len(rom) + page - 1) // page)):
        chunk = rom[i * page : (i + 1) * page]
        n_t = len(chunk) // 32
        a = np.frombuffer(chunk[: n_t * 32], dtype=np.uint8).reshape(n_t, 8, 4)
        px = np.stack([a & 0x0F, a >> 4], axis=-1).reshape(n_t, 8, 8)
        to_image(arrange(px, 32), None).save(os.path.join(dpages, f"page_{i * page:07X}.png"))

    print(f"Done in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
