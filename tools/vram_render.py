#!/usr/bin/env python3
"""Render mGBA VRAM/palette/OAM/IO dumps into accurate sprites (OBJ) and BG layers."""
import argparse
import glob
import hashlib
import os
import sys

import numpy as np
from PIL import Image

OBJ_SIZES = {
    0: [(8, 8), (16, 16), (32, 32), (64, 64)],
    1: [(16, 8), (32, 8), (32, 16), (64, 32)],
    2: [(8, 16), (8, 32), (16, 32), (32, 64)],
}
BG_SIZES = [(256, 256), (512, 256), (256, 512), (512, 512)]


def palette_rgba(pal_bytes):
    v = np.frombuffer(pal_bytes, dtype="<u2")
    r = (v & 0x1F) * 255 // 31
    g = ((v >> 5) & 0x1F) * 255 // 31
    b = ((v >> 10) & 0x1F) * 255 // 31
    return np.stack([r, g, b, np.full_like(r, 255)], axis=-1).astype(np.uint8)


def tile_pixels(vram, addr, bpp8):
    if bpp8:
        raw = np.frombuffer(vram[addr : addr + 64].ljust(64, b"\0"), dtype=np.uint8)
        return raw.reshape(8, 8).astype(np.int32)
    raw = np.frombuffer(vram[addr : addr + 32].ljust(32, b"\0"), dtype=np.uint8).reshape(8, 4)
    return np.stack([raw & 0xF, raw >> 4], axis=-1).reshape(8, 8).astype(np.int32)


def render_obj(vram, pal, oam, dispcnt):
    one_d = bool(dispcnt & 0x40)
    out = []
    for i in range(128):
        a0, a1, a2 = (int(v) for v in np.frombuffer(oam[i * 8 : i * 8 + 6], dtype="<u2"))
        affine = bool(a0 & 0x100)
        if not affine and (a0 & 0x200):
            continue
        shape = (a0 >> 14) & 3
        if shape == 3:
            continue
        w, h = OBJ_SIZES[shape][(a1 >> 14) & 3]
        bpp8 = bool(a0 & 0x2000)
        tile = a2 & 0x3FF
        bank = (a2 >> 12) & 0xF
        tw, th = w // 8, h // 8
        img = np.zeros((h, w, 4), dtype=np.uint8)
        for ty in range(th):
            for tx in range(tw):
                if one_d:
                    t = tile + (ty * tw + tx) * (2 if bpp8 else 1)
                else:
                    t = tile + ty * 32 + tx * (2 if bpp8 else 1)
                addr = 0x10000 + (t & 0x3FF) * 32
                px = tile_pixels(vram, addr, bpp8)
                if bpp8:
                    rgba = pal[256 + px]
                else:
                    rgba = pal[256 + bank * 16 + px]
                rgba = rgba.copy()
                rgba[px == 0, 3] = 0
                img[ty * 8 : ty * 8 + 8, tx * 8 : tx * 8 + 8] = rgba
        if img[..., 3].any():
            y = a0 & 0xFF
            x = a1 & 0x1FF
            out.append(((x, y), Image.fromarray(img, "RGBA")))
    return out


def render_bg(vram, pal, io, n):
    cnt = int(np.frombuffer(io[0x08 + 2 * n : 0x0A + 2 * n], dtype="<u2")[0])
    char_base = ((cnt >> 2) & 3) * 0x4000
    bpp8 = bool(cnt & 0x80)
    screen_base = ((cnt >> 8) & 0x1F) * 0x800
    w, h = BG_SIZES[(cnt >> 14) & 3]
    img = np.zeros((h, w, 4), dtype=np.uint8)
    for my in range(h // 8):
        for mx in range(w // 8):
            block = (mx // 32) + (my // 32) * (w // 256)
            off = screen_base + block * 0x800 + ((my % 32) * 32 + (mx % 32)) * 2
            if off + 2 > len(vram):
                continue
            e = vram[off] | (vram[off + 1] << 8)
            t = e & 0x3FF
            addr = char_base + t * (64 if bpp8 else 32)
            if addr >= 0x10000:
                continue
            px = tile_pixels(vram, addr, bpp8)
            if e & 0x400:
                px = px[:, ::-1]
            if e & 0x800:
                px = px[::-1, :]
            rgba = (pal[px] if bpp8 else pal[((e >> 12) & 0xF) * 16 + px]).copy()
            rgba[px == 0, 3] = 0
            img[my * 8 : my * 8 + 8, mx * 8 : mx * 8 + 8] = rgba
    return Image.fromarray(img, "RGBA")


def render_bitmap(vram, pal, dispcnt, mode):
    if mode == 3:
        v = np.frombuffer(vram[: 240 * 160 * 2], dtype="<u2").reshape(160, 240)
        p = palette_rgba(v.tobytes()).reshape(160, 240, 4)
        return Image.fromarray(p, "RGBA")
    if mode == 4:
        base = 0xA000 if dispcnt & 0x10 else 0
        idx = np.frombuffer(vram[base : base + 240 * 160], dtype=np.uint8).reshape(160, 240)
        return Image.fromarray(pal[idx], "RGBA")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="out/mgba_dump")
    ap.add_argument("--out", default="out/raw/mgba")
    args = ap.parse_args()
    dobj = os.path.join(args.out, "obj")
    dbg = os.path.join(args.out, "bg")
    dshot = os.path.join(args.out, "screens")
    for d in (dobj, dbg, dshot):
        os.makedirs(d, exist_ok=True)
    seen = set()
    n_obj = n_bg = 0
    for vpath in sorted(glob.glob(os.path.join(args.src, "vram_*.bin"))):
        tag = os.path.basename(vpath)[5:-4]
        try:
            vram = open(vpath, "rb").read()
            pal = palette_rgba(open(os.path.join(args.src, f"pal_{tag}.bin"), "rb").read())
            oam = open(os.path.join(args.src, f"oam_{tag}.bin"), "rb").read()
            io = open(os.path.join(args.src, f"io_{tag}.bin"), "rb").read()
        except OSError as e:
            print(f"skip {tag}: {e}")
            continue
        shot = os.path.join(args.src, f"shot_{tag}.png")
        if os.path.exists(shot):
            Image.open(shot).save(os.path.join(dshot, f"shot_{tag}.png"))
        dispcnt = int(np.frombuffer(io[:2], dtype="<u2")[0])
        mode = dispcnt & 7
        for (x, y), img in render_obj(vram, pal, oam, dispcnt):
            h = hashlib.md5(img.tobytes()).hexdigest()[:10]
            if h in seen:
                continue
            seen.add(h)
            img.save(os.path.join(dobj, f"obj_{tag}_{h}.png"))
            n_obj += 1
        if mode in (3, 4):
            img = render_bitmap(vram, pal, dispcnt, mode)
            if img:
                img.save(os.path.join(dbg, f"bitmap_{tag}.png"))
                n_bg += 1
        else:
            for n in range(4 if mode == 0 else 3):
                if not dispcnt & (0x100 << n):
                    continue
                img = render_bg(vram, pal, io, n)
                h = hashlib.md5(img.tobytes()).hexdigest()[:10]
                if h in seen or not img.getchannel("A").getbbox():
                    continue
                seen.add(h)
                img.save(os.path.join(dbg, f"bg{n}_{tag}.png"))
                n_bg += 1
    print(f"OBJ sprites: {n_obj}, BG layers: {n_bg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
