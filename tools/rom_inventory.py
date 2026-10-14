#!/usr/bin/env python3
"""Inventory standard compressed stream candidates, retaining provenance.

Successful decoding alone does NOT establish a game resource. All results
remain candidates until resource tables / runtime loads confirm their use.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import struct
import time

try:
    from .gba_compression import DecodeError, FORMATS, decompress
except ImportError:
    from gba_compression import DecodeError, FORMATS, decompress


def integer(value):
    return int(value, 0)


def pointer_references(rom, targets):
    refs = defaultdict(list)
    for offset in range(0, len(rom) - 3, 4):
        address = struct.unpack_from("<I", rom, offset)[0]
        # GBA has three mirrored ROM windows.
        if 0x08000000 <= address < 0x0E000000:
            target = (address - 0x08000000) % 0x02000000
            if target in targets:
                refs[target].append(f"0x{offset:08X}")
    return refs


def scan(rom, alignment=4, min_size=32, max_size=0x40000, budget=120):
    start = time.monotonic()
    headers, errors = Counter(), Counter()
    blocks = []
    stopped = False
    for offset in range(0, len(rom) - 3, alignment):
        if offset % 0x10000 < alignment and time.monotonic() - start > budget:
            stopped = True
            break
        kind = rom[offset]
        if kind not in FORMATS:
            continue
        size = int.from_bytes(rom[offset + 1:offset + 4], "little")
        if not min_size <= size <= max_size:
            continue
        headers[FORMATS[kind]] += 1
        try:
            block = decompress(rom, offset, max_size)
        except DecodeError as exc:
            errors[f"{FORMATS[kind]}: {exc}"] += 1
            continue
        # Do not skip nested/overlapping candidates or discard low entropy data.
        blocks.append((offset, block))
    return blocks, dict(headers), dict(errors), stopped


def render_previews(blocks, outdir, limit):
    # Optional dependencies are kept out of the binary decoder.
    try:
        from .extract import tiles_4bpp, tiles_8bpp, to_image
    except ImportError:
        from extract import tiles_4bpp, tiles_8bpp, to_image
    directory = outdir / "previews"
    directory.mkdir(exist_ok=True)
    for offset, block in blocks[:limit]:
        for bpp, render in ((4, tiles_4bpp), (8, tiles_8bpp)):
            px = render(block.data)
            if px is not None:
                to_image(px, levels=1 << bpp).save(
                    directory / f"{offset:08X}_{block.format}_{bpp}bpp.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/inventory"))
    parser.add_argument("--alignment", type=int, choices=(1, 2, 4), default=4)
    parser.add_argument("--min-size", type=integer, default=32)
    parser.add_argument("--max-size", type=integer, default=0x40000)
    parser.add_argument("--time-budget", type=int, default=120)
    parser.add_argument("--preview-limit", type=int, default=0)
    args = parser.parse_args()
    if not 0 < args.min_size <= args.max_size <= 0x1000000:
        parser.error("require 0 < min-size <= max-size <= 0x1000000")
    if args.time_budget <= 0 or args.preview_limit < 0:
        parser.error("time-budget must be positive; preview-limit nonnegative")
    rom = args.rom.read_bytes()
    if len(rom) < 0xC0:
        parser.error("ROM is shorter than a GBA header")
    # Avoid silently mixing candidates from different ROMs / scan settings.
    if (args.out / "manifest.json").exists():
        parser.error("output already contains a manifest; choose a new --out")
    args.out.mkdir(parents=True, exist_ok=True)
    binaries = args.out / "blocks"
    binaries.mkdir(exist_ok=True)
    blocks, headers, errors, stopped = scan(
        rom, args.alignment, args.min_size, args.max_size, args.time_budget)
    refs = pointer_references(rom, {offset for offset, _ in blocks})
    records = []
    for offset, block in blocks:
        filename = f"blocks/{offset:08X}_{block.format}.bin"
        (args.out / filename).write_bytes(block.data)
        records.append({
            "rom_offset": f"0x{offset:08X}",
            "gba_address": f"0x{0x08000000 + offset:08X}",
            "format": block.format,
            "compressed_size": block.consumed,
            "decompressed_size": len(block.data),
            "sha256": hashlib.sha256(block.data).hexdigest(),
            "binary": filename,
            "aligned_pointer_references": refs[offset],
            "status": "candidate_unverified",
            "palette": None,
            "resource_type": None,
        })
    report = {
        "schema_version": 1,
        "rom": {
            "size": len(rom), "sha256": hashlib.sha256(rom).hexdigest(),
            "title": rom[0xA0:0xAC].decode("ascii", "replace"),
            "game_code": rom[0xAC:0xB0].decode("ascii", "replace"),
            "header_checksum_valid": ((-sum(rom[0xA0:0xBD]) - 0x19) & 255) == rom[0xBD],
        },
        "scan": {
            "alignment": args.alignment, "min_size": args.min_size,
            "max_size": args.max_size, "time_budget": args.time_budget,
            "stopped_early": stopped, "header_candidates": headers,
            "rejections": errors,
        },
        "blocks": records,
        "limitations": [
            "Decodable candidates can be coincidental data; pointers are also heuristic.",
            "This scan does not detect custom/headerless compression or unpack archives.",
            "Grayscale tile previews do not identify palettes, frames or resource types.",
        ],
    }
    (args.out / "manifest.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.preview_limit:
        render_previews(blocks, args.out, args.preview_limit)
    lines = ["# ROM 解包候选清单", "", f"ROM: `{report['rom']['game_code']}`，{len(rom):,} 字节",
             f"SHA-256: `{report['rom']['sha256']}`", "",
             f"成功解码候选：{len(records)}；扫描提前停止：{stopped}", "",
             "候选不等于已确认素材。调色板、地图、拼图和动画信息仍需要资源表或运行时验证。", "",
             "| 格式 | 合理大小的文件头 | 成功解码候选 |", "| --- | ---: | ---: |"]
    counts = Counter(record["format"] for record in records)
    for fmt in FORMATS.values():
        lines.append(f"| {fmt} | {headers.get(fmt, 0)} | {counts[fmt]} |")
    lines.extend(["", "详细偏移、原始数据路径、校验和、指针引用与拒绝原因见 manifest.json。",
                  "预览使用灰度色板；不自动猜测真实色板。"])
    (args.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"ROM {report['rom']['game_code']}: {len(rom):,} bytes")
    print(f"Headers: {headers}; decodable candidates: {dict(counts)}; stopped: {stopped}")
    print(f"Manifest: {args.out / 'manifest.json'}")
    return 2 if stopped else 0


if __name__ == "__main__":
    raise SystemExit(main())
