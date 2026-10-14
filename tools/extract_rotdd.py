#!/usr/bin/env python3
"""Extract ROTDD tagged graphics and custom LZSS streams from a local ROM."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

try:
    from .rotdd_compression import ResourceError, lzss, rle
except ImportError:
    from rotdd_compression import ResourceError, lzss, rle


COMPRESSED_TAGS = (b"CHAS", b"CHAC", b"MAPS", b"ATTS")
RAW_TAGS = (b"CHAR", b"CHA2")
SIZES = {
    0: [(8, 8), (16, 16), (32, 32), (64, 64)],
    1: [(16, 8), (32, 8), (32, 16), (64, 32)],
    2: [(8, 16), (8, 32), (16, 32), (32, 64)],
}


def u32(data, offset):
    if offset < 0 or offset + 4 > len(data):
        raise ResourceError("truncated integer")
    return struct.unpack_from("<I", data, offset)[0]


def chunk(data, offset):
    length = u32(data, offset + 4)
    end = offset + 8 + length
    if end > len(data) or length > 0x400000:
        raise ResourceError("chunk outside input")
    return data[offset:offset + 4], data[offset + 8:end], end


def occurrences(data, tag):
    pos = 0
    while True:
        pos = data.find(tag, pos)
        if pos < 0:
            return
        yield pos
        pos += 4


def resources(rom):
    """Header checks plus exact decompressed sizes, retaining exceptions explicitly."""
    records, rejected = [], []
    for tag in COMPRESSED_TAGS + RAW_TAGS:
        for offset in occurrences(rom, tag):
            try:
                _, payload, end = chunk(rom, offset)
                record = {"rom_offset": offset, "tag": tag.decode(),
                          "chunk_payload_size": len(payload), "chunk_end": end}
                if tag in RAW_TAGS:
                    if not payload or len(payload) % 32:
                        raise ResourceError("raw tiles not a multiple of 32 bytes")
                    if rom[end:end + 4] not in (b"MEMP", b"FORM", b"PAL ", b"BG0 ", b"BG1 ", b"BG10", b"END ", b"CHA2"):
                        raise ResourceError("raw graphics lack recognized following chunk")
                    data, source, compressed = payload, offset + 8, None
                    record["codec"] = "raw"
                    record["expected_size"] = len(data)
                else:
                    metadata = 8 if tag in (b"CHAS", b"CHAC") else 12
                    if len(payload) < metadata:
                        raise ResourceError("truncated resource metadata")
                    if metadata == 8:
                        expected, count = struct.unpack_from("<II", payload)
                    else:
                        width, height, count = struct.unpack_from("<III", payload)
                        if not (0 < width <= 2048 and 0 < height <= 2048):
                            raise ResourceError("map dimensions outside limits")
                        record.update(width=width, height=height)
                        expected = width * height * 2 if tag == b"MAPS" else ((width + 1) // 2) * height
                    if not (0 < expected <= 0x400000 and 0 < count <= len(payload) - metadata):
                        raise ResourceError("resource sizes outside limits")
                    padding = len(payload) - metadata - count
                    if padding > 3:
                        raise ResourceError("invalid chunk alignment padding")
                    record["padding_hex"] = payload[metadata + count:].hex()
                    compressed = payload[metadata:metadata + count]
                    decoded = (rle if tag == b"CHAC" else lzss)(compressed, max_output=expected)
                    data = decoded.data
                    if len(data) != expected:
                        # The ATTS callers explicitly initialize the last allocated byte
                        # to zero before calling LZSS (e.g. 0x0801FFC6..0x0801FFCC).
                        if tag == b"ATTS" and len(data) == expected - 1:
                            record["implicit_last_zero"] = True
                        else:
                            raise ResourceError(f"decoded size {len(data)} != expected {expected}")
                    source = offset + 8 + metadata
                    record.update(codec="rle" if tag == b"CHAC" else "lzss",
                                  compressed_size=count, expected_size=expected,
                                  literals=decoded.literals, references=decoded.references)
                record.update(source_offset=source, decompressed_size=len(data),
                              sha256=hashlib.sha256(data).hexdigest())
                records.append((record, data, compressed))
            except (ResourceError, struct.error) as exc:
                rejected.append({"rom_offset": offset, "tag": tag.decode(), "reason": str(exc)})
    return sorted(records, key=lambda item: item[0]["rom_offset"]), rejected


def parse_forms(payload):
    declared = u32(payload, 0)
    if declared > 4096:
        raise ResourceError("too many forms")
    forms = []
    pos, rotation = 4, 0
    while pos < len(payload):
        tag, contents, pos = chunk(payload, pos)
        if tag == b"ROT ":
            rotation = u32(contents, 0)
        elif tag == b"PART":
            count = u32(contents, 0)
            if count > 128 or len(contents) != 4 + count * 12:
                raise ResourceError("invalid PART records")
            parts = []
            for index in range(count):
                tiles, a0, a1, a2, reserved = struct.unpack_from("<IHHHH", contents, 4 + 12 * index)
                shape, size = a0 >> 14, a1 >> 14
                if shape not in SIZES:
                    raise ResourceError("invalid OBJ shape")
                width, height = SIZES[shape][size]
                x, y = a1 & 511, a0 & 255
                parts.append({"tile_count": tiles, "attr0": a0, "attr1": a1,
                              "attr2": a2, "reserved": reserved,
                              "x": x - 512 if x >= 256 else x,
                              "y": y - 256 if y >= 128 else y,
                              "width": width, "height": height,
                              "tile_index": a2 & 0x3FF,
                              "palette_bank": a2 >> 12,
                              "affine": bool(a0 & 0x100),
                              "flip_x": bool(a1 & 0x1000), "flip_y": bool(a1 & 0x2000)})
            forms.append({"rotation_raw": rotation, "parts": parts})
        else:
            raise ResourceError(f"unknown FORM subchunk {tag!r}")
    if len(forms) != declared:
        raise ResourceError("FORM count mismatch")
    return forms


def parse_animations(payload, form_count):
    declared = u32(payload, 0)
    animations, xy, pos = [], None, 4
    while pos < len(payload):
        tag, contents, pos = chunk(payload, pos)
        if tag == b"XY  " and len(contents) == 8:
            xy = list(struct.unpack("<ii", contents))
        elif tag == b"FRAM":
            count = u32(contents, 0)
            if len(contents) != 4 + count * 8:
                raise ResourceError("FRAM count mismatch")
            frames = []
            for index in range(count):
                form, duration = struct.unpack_from("<II", contents, 4 + 8 * index)
                if form >= form_count:
                    raise ResourceError("animation references unknown form")
                frames.append({"form": form, "duration_raw": duration})
            animations.append({"xy_raw": xy, "frames": frames})
        else:
            raise ResourceError(f"unknown ANIM subchunk {tag!r}")
    if len(animations) != declared:
        raise ResourceError("ANIM count mismatch")
    return animations


def sprite_metadata(rom, record):
    """Follow actual chunk boundaries, never choose the nearest palette."""
    pos = record["chunk_end"]
    forms = animation_payload = None
    chunks = []
    for _ in range(16):
        tag = rom[pos:pos + 4]
        if tag == b"PAL ":
            # Observed PAL size fields include the preceding ANIM size. The
            # loader reads flag at +8 and 256 BGR555 colors at +12 directly.
            if forms is None or pos + 524 > len(rom):
                raise ResourceError("sprite palette without forms / truncated colors")
            flag = u32(rom, pos + 8)
            if flag not in (0, 1):
                raise ResourceError("unsupported sprite palette flag")
            if rom[pos + 524:pos + 528] != b"END ":
                raise ResourceError("sprite lacks END after palette")
            return {"palette_offset": pos + 12, "palette_chunk_offset": pos,
                    "bpp": 8 if flag else 4, "forms": forms,
                    "animations": parse_animations(animation_payload, len(forms)) if animation_payload else [],
                    "chunks": chunks, "end_offset": pos + 528}
        if tag not in (b"MEMP", b"FORM", b"ANIM"):
            raise ResourceError("not a sprite chunk chain")
        tag, payload, end = chunk(rom, pos)
        chunks.append({"tag": tag.decode(), "offset": pos, "payload_size": len(payload)})
        if tag == b"FORM":
            forms = parse_forms(payload)
        elif tag == b"ANIM":
            animation_payload = payload
        pos = end
    raise ResourceError("sprite chunk chain exceeds limit")


def render_forms(data, palette_bytes, metadata, directory):
    import numpy as np
    from PIL import Image
    vals = np.frombuffer(palette_bytes, dtype="<u2")
    palette = np.stack([(vals & 31) * 255 // 31, ((vals >> 5) & 31) * 255 // 31,
                        ((vals >> 10) & 31) * 255 // 31, np.full(256, 255)], axis=-1).astype(np.uint8)
    pieces = [part for form in metadata["forms"] for part in form["parts"]]
    if not pieces:
        return []
    if any(p["affine"] for p in pieces) or any(f["rotation_raw"] for f in metadata["forms"]):
        raise ResourceError("affine/rotated forms retained as metadata; rendering not implemented")
    left, top = min(p["x"] for p in pieces), min(p["y"] for p in pieces)
    right = max(p["x"] + p["width"] for p in pieces)
    bottom = max(p["y"] + p["height"] for p in pieces)
    width, height = right - left, bottom - top
    if width > 1024 or height > 1024:
        raise ResourceError("form canvas outside limit")
    metadata["canvas"] = {"width": width, "height": height, "origin": [left, top],
                          "anchor": [-left, -top]}
    images = []
    unit = 64 if metadata["bpp"] == 8 else 32
    for form in metadata["forms"]:
        canvas = Image.new("RGBA", (width, height))
        for part in reversed(form["parts"]):
            w, h = part["width"], part["height"]
            first = part["tile_index"] * unit
            size = (w // 8) * (h // 8) * unit
            if first + size > len(data):
                raise ResourceError("part references graphics outside decoded block")
            raw = np.frombuffer(data[first:first + size], dtype=np.uint8)
            if unit == 32:
                pixels = np.stack([raw & 15, raw >> 4], axis=-1).reshape(-1, 8, 8)
            else:
                pixels = raw.reshape(-1, 8, 8)
            pixels = pixels.reshape(h // 8, w // 8, 8, 8).transpose(0, 2, 1, 3).reshape(h, w)
            indices = pixels.astype(np.int32) + (part["palette_bank"] * 16 if unit == 32 else 0)
            rgba = palette[indices].copy()
            rgba[pixels == 0, 3] = 0
            if part["flip_x"]:
                rgba = rgba[:, ::-1]
            if part["flip_y"]:
                rgba = rgba[::-1]
            canvas.alpha_composite(Image.fromarray(rgba), (part["x"] - left, part["y"] - top))
        images.append(canvas)
    directory.mkdir(parents=True, exist_ok=True)
    for index, canvas in enumerate(images):
        canvas.save(directory / f"form_{index:04d}.png")
    # Aligned canvases preserve the same origin in every frame.
    cols = min(8, len(images))
    sheet = Image.new("RGBA", (width * cols, height * ((len(images) + cols - 1) // cols)))
    for index, canvas in enumerate(images):
        sheet.paste(canvas, ((index % cols) * width, (index // cols) * height))
    sheet.save(directory / "sheet.png")
    return images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/rotdd"))
    parser.add_argument("--render", action="store_true", help="reconstruct sprite forms with their own palettes")
    args = parser.parse_args()
    if (args.out / "manifest.json").exists():
        parser.error("output manifest already exists; choose a new --out")
    rom = args.rom.read_bytes()
    if len(rom) < 0xC0:
        parser.error("input is shorter than GBA header")
    args.out.mkdir(parents=True, exist_ok=True)
    records, rejected = resources(rom)
    manifest = {"schema_version": 1, "rom_sha256": hashlib.sha256(rom).hexdigest(),
                "rom_game_code": rom[0xAC:0xB0].decode("ascii", "replace"),
                "resources": [], "rejected_tag_occurrences": rejected,
                "limitations": ["Offsets and codecs recovered from this AF5J Chinese ROM.",
                                "Visual previews do not confirm resource names or game-scene usage.",
                                "Affine/rotated forms are retained but not rendered.",
                                "Animation duration/XY fields are raw; timing units remain unverified.",
                                "Maps and attributes are exported as binary, not assembled scenes."]}
    thumbs = []
    for record, data, compressed in records:
        key = f"{record['rom_offset']:08X}_{record['tag']}"
        directory = args.out / "resources" / key
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "decoded.bin").write_bytes(data)
        (directory / "chunk.bin").write_bytes(rom[record["rom_offset"]:record["chunk_end"]])
        if compressed is not None:
            (directory / "compressed.bin").write_bytes(compressed)
        if record["tag"] in ("CHAR", "CHAS", "CHAC"):
            try:
                metadata = sprite_metadata(rom, record)
                palette = rom[metadata["palette_offset"]:metadata["palette_offset"] + 512]
                (directory / "palette.bin").write_bytes(palette)
                record["sprite"] = metadata
                if args.render:
                    try:
                        images = render_forms(data, palette, metadata, directory / "forms")
                        record["rendered_forms"] = len(images)
                        if images:
                            thumbs.append((key, images[0]))
                    except ResourceError as exc:
                        record["render_warning"] = str(exc)
            except ResourceError as exc:
                record["sprite_metadata_note"] = str(exc)
        record["directory"] = f"resources/{key}"
        (directory / "metadata.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest["resources"].append(record)
    counts = Counter(record["tag"] for record in manifest["resources"])
    manifest["counts"] = dict(counts)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if thumbs:
        from PIL import Image, ImageDraw
        preview = args.out / "preview"
        preview.mkdir(exist_ok=True)
        # Multiple bounded sheets rather than a single enormous image.
        for page in range(0, len(thumbs), 96):
            group = thumbs[page:page + 96]
            sheet = Image.new("RGB", (8 * 160, ((len(group) + 7) // 8) * 158), (35, 35, 42))
            draw = ImageDraw.Draw(sheet)
            for index, (label, source) in enumerate(group):
                factor = min(144 / source.width, 130 / source.height, 4)
                factor = max(1, int(factor)) if factor >= 1 else factor
                scaled = source.resize((max(1, int(source.width * factor)), max(1, int(source.height * factor))), Image.Resampling.NEAREST)
                x, y = (index % 8) * 160, (index // 8) * 158
                sheet.paste(scaled, (x + (160 - scaled.width) // 2, y + (134 - scaled.height) // 2), scaled)
                draw.text((x + 4, y + 138), label, fill=(230, 230, 230))
            sheet.save(preview / f"sprites_{page // 96:02d}.png")
    rendered = sum(record.get("rendered_forms", 0) for record in manifest["resources"])
    print(f"Extracted resources: {dict(counts)}; reconstructed forms: {rendered}")
    print(f"Manifest: {args.out / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
