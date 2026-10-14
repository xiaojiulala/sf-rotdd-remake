#!/usr/bin/env python3
"""Resolve ROTDD scene references by executing its selector, then render layers."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

try:
    from .extract_rotdd import ResourceError, chunk, u32
    from .rotdd_compression import lzss
except ImportError:
    from extract_rotdd import ResourceError, chunk, u32
    from rotdd_compression import lzss


SELECTOR_HASH = "25a0fad26759758475692b477a59d1d48595b6e654dc76b4d91c2cb8657bf2ec"
BANK_BASES = {0: 0, 1: 0xC00, 2: 0x3400, 3: 0x5C00}


def resolve_scenes(rom):
    """Capture real loader arguments, rather than grouping nearby ROM resources."""
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    if hashlib.sha256(rom[0x1CC98:0x1E200]).hexdigest() != SELECTOR_HASH:
        raise ResourceError("scene selector differs from researched ROM")
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x02000000)
    cpu.mem_write(0x08000000, rom)
    cpu.mem_map(0x02000000, 0x40000)
    cpu.mem_map(0x03000000, 0x8000)
    current = {}

    def offset(address):
        if not 0x08000000 <= address < 0x08000000 + len(rom):
            raise ResourceError("selector produced non-ROM reference")
        return address - 0x08000000

    def capture(cpu, address, size, userdata):
        sp = cpu.reg_read(UC_ARM_REG_SP)
        pointers = [cpu.reg_read(reg) for reg in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        pointers.append(int.from_bytes(cpu.mem_read(sp, 4), "little"))
        current.update(kind="base_scene", banks=[offset(ptr) for ptr in pointers],
                       palette_offset=offset(int.from_bytes(cpu.mem_read(sp + 4, 4), "little")),
                       layout_offset=offset(int.from_bytes(cpu.mem_read(sp + 8, 4), "little")),
                       loader_address="0x0801E12C")
        cpu.emu_stop()

    def auxiliary(cpu, address, size, userdata):
        current.setdefault("updates", []).append({"layout_offset": offset(cpu.reg_read(UC_ARM_REG_R1)),
                                                   "loader_address": "0x0801E3F0"})
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, capture, begin=0x0801E12C, end=0x0801E12C)
    cpu.hook_add(UC_HOOK_CODE, auxiliary, begin=0x0801E3F0, end=0x0801E3F0)
    results = []
    for scene_id in range(117):
        current = {"scene_id": scene_id, "selector_entry": "0x0801CC98"}
        cpu.reg_write(UC_ARM_REG_SP, 0x03007000)
        cpu.reg_write(UC_ARM_REG_LR, 0x03000001)
        cpu.reg_write(UC_ARM_REG_R0, 0x02000000)
        cpu.reg_write(UC_ARM_REG_R1, scene_id)
        try:
            cpu.emu_start(0x0801CC99, 0x03000000, timeout=1_000_000, count=100_000)
            if "kind" not in current:
                if cpu.reg_read(UC_ARM_REG_PC) != 0x03000000:
                    raise ResourceError("selector did not return")
                current["kind"] = "partial_update" if current.get("updates") else "no_base_load"
        except (UcError, ResourceError) as exc:
            current.update(kind="unresolved", reason=str(exc))
        results.append(current)
    return results


def load_banks(rom, offsets):
    vram, known, records = bytearray(0x10000), bytearray(0x10000), []
    for offset in offsets:
        tag, payload, end = chunk(rom, offset)
        if tag != b"CHRB" or len(payload) < 4:
            raise ResourceError("background bank is not CHRB")
        bank = u32(payload, 0)
        if bank not in BANK_BASES or (len(payload) - 4) % 32:
            raise ResourceError("invalid background tile bank")
        start, data = BANK_BASES[bank], payload[4:]
        if start + len(data) > len(vram):
            raise ResourceError("background bank exceeds VRAM")
        vram[start:start + len(data)] = data
        known[start:start + len(data)] = b"\x01" * len(data)
        records.append({"rom_offset": offset, "bank": bank, "vram_offset": start,
                        "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return bytes(vram), bytes(known), records


def parse_layout(rom, root):
    layers = []
    pos = root
    for _ in range(24):
        if rom[pos:pos + 4] == b"END ":
            return layers
        tag, payload, end = chunk(rom, pos)
        if tag not in (b"BG0 ", b"BG1 ", b"BG10"):
            raise ResourceError(f"unexpected scene layer tag {tag!r}")
        cursor = 0
        layer = {"name": tag.decode().strip(), "rom_offset": pos, "attributes": []}
        while cursor < len(payload):
            sub_start = cursor
            subtag, contents, cursor = chunk(payload, cursor)
            if subtag in (b"MAPS", b"MAP "):
                width, height = u32(contents, 0), u32(contents, 4)
                if not 0 < width <= 2048 or not 0 < height <= 2048 or width * height > 2_000_000:
                    raise ResourceError("scene dimensions outside limit")
                expected = width * height * 2
                if subtag == b"MAPS":
                    count = u32(contents, 8)
                    if count > len(contents) - 12:
                        raise ResourceError("truncated MAPS")
                    data = lzss(contents[12:12 + count], max_output=expected).data
                else:
                    data = contents[8:8 + expected]
                if len(data) != expected:
                    raise ResourceError("scene map length mismatch")
                layer.update(width=width, height=height, map_offset=pos + 8 + sub_start,
                             map_tag=subtag.decode(), data=data)
            elif subtag in (b"ATTS", b"ATTR"):
                width, height = u32(contents, 0), u32(contents, 4)
                expected = ((width + 1) // 2) * height
                if not 0 < expected <= 0x400000:
                    raise ResourceError("attribute dimensions outside limit")
                if subtag == b"ATTS":
                    count = u32(contents, 8)
                    if count > len(contents) - 12:
                        raise ResourceError("truncated ATTS")
                    data = lzss(contents[12:12 + count], max_output=expected).data
                else:
                    data = contents[8:8 + expected]
                if len(data) not in (expected, expected - 1):
                    raise ResourceError("attribute length mismatch")
                layer["attributes"].append({"rom_offset": pos + 8 + sub_start,
                                             "tag": subtag.decode(), "width": width, "height": height,
                                             "implicit_last_zero": len(data) == expected - 1, "data": data})
            else:
                raise ResourceError(f"unrecognized map subchunk {subtag!r}")
        if "data" not in layer:
            raise ResourceError("layer has no map data")
        layers.append(layer)
        pos = end
    raise ResourceError("layout lacks END within limit")


def render_layer(vram, known, palette_bytes, data, width, height):
    import numpy as np
    from PIL import Image
    entries = np.frombuffer(data, dtype="<u2").reshape(height, width)
    tilebytes = np.frombuffer(vram[:0x8000], dtype=np.uint8).reshape(1024, 32)
    tiles = np.stack([tilebytes & 15, tilebytes >> 4], axis=-1).reshape(1024, 8, 8)
    palette = np.frombuffer(palette_bytes, dtype="<u2")
    colors = np.stack([(palette & 31) * 255 // 31, ((palette >> 5) & 31) * 255 // 31,
                       ((palette >> 10) & 31) * 255 // 31, np.full(256, 255)], axis=-1).astype(np.uint8)
    result = np.zeros((height * 8, width * 8, 4), dtype=np.uint8)
    missing = Counter()
    for y in range(height):
        for x in range(width):
            entry = int(entries[y, x])
            tile_id = entry & 1023
            if not all(known[tile_id * 32:tile_id * 32 + 32]):
                missing[tile_id] += 1
            pixels = tiles[tile_id]
            if entry & 1024:
                pixels = pixels[:, ::-1]
            if entry & 2048:
                pixels = pixels[::-1]
            rgba = colors[(entry >> 12) * 16 + pixels].copy()
            rgba[pixels == 0, 3] = 0
            result[y * 8:y * 8 + 8, x * 8:x * 8 + 8] = rgba
    return Image.fromarray(result), dict(missing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/rotdd"))
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    root = args.out / "scenes"
    if (root / "manifest.json").exists():
        parser.error("scene manifest already exists; choose another output directory")
    root.mkdir(parents=True, exist_ok=True)
    scenes = resolve_scenes(rom)
    from PIL import Image
    previews = []
    for scene in scenes:
        if scene["kind"] != "base_scene":
            continue
        directory = root / f"scene_{scene['scene_id']:03d}"
        directory.mkdir(exist_ok=True)
        try:
            vram, known, banks = load_banks(rom, scene["banks"])
            tag, palette, _ = chunk(rom, scene["palette_offset"])
            if tag != b"PAL " or len(palette) != 512:
                raise ResourceError("scene palette is not a 512-byte PAL chunk")
            layers = parse_layout(rom, scene["layout_offset"])
            scene["bank_metadata"] = banks
            scene["layers"] = []
            images = {}
            (directory / "tiles.bin").write_bytes(vram)
            (directory / "palette.bin").write_bytes(palette)
            for layer in layers:
                data = layer.pop("data")
                name = layer["name"].lower()
                image, missing = render_layer(vram, known, palette, data, layer["width"], layer["height"])
                image.save(directory / f"{name}.png")
                (directory / f"{name}-map.bin").write_bytes(data)
                layer["missing_tile_references"] = missing
                layer["image"] = f"scenes/{directory.name}/{name}.png"
                images[layer["name"]] = image
                for index, attribute in enumerate(layer["attributes"]):
                    encoded = attribute.pop("data")
                    (directory / f"{name}-attributes-{index}.bin").write_bytes(encoded)
                    attribute["sha256"] = hashlib.sha256(encoded).hexdigest()
                scene["layers"].append(layer)
            if "BG0" not in images:
                raise ResourceError("base scene has no BG0")
            bg0 = images["BG0"]
            first = int.from_bytes(palette[:2], "little")
            backdrop = ((first & 31) * 255 // 31, ((first >> 5) & 31) * 255 // 31,
                        ((first >> 10) & 31) * 255 // 31, 255)
            composite = Image.new("RGBA", bg0.size, backdrop)
            composite.alpha_composite(bg0)
            if "BG1" in images:
                if images["BG1"].size != composite.size:
                    raise ResourceError("BG1/BG0 dimensions differ; viewport origin needs investigation")
                composite.alpha_composite(images["BG1"])
            composite.save(directory / "composite.png")
            scene.update(image=f"scenes/{directory.name}/composite.png", width=composite.width, height=composite.height,
                         status="background_layers_reconstructed")
            if "BG10" in images:
                alternative = Image.new("RGBA", bg0.size, backdrop)
                alternative.alpha_composite(bg0)
                alternative.alpha_composite(images["BG10"])
                alternative.save(directory / "alternative-bg10.png")
                scene["alternative_image"] = f"scenes/{directory.name}/alternative-bg10.png"
            previews.append((scene["scene_id"], composite))
        except (ResourceError, ValueError) as exc:
            scene.update(status="needs_review", reason=str(exc))
        (directory / "metadata.json").write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    manifest = {"rom_sha256": hashlib.sha256(rom).hexdigest(), "selector_sha256": SELECTOR_HASH,
                "scenes": scenes, "counts": dict(Counter(scene["kind"] for scene in scenes)),
                "rendered": len(previews),
                "limitations": ["Static background reconstruction; actors, camera, events and blending are not included.",
                                "Partial-update scenes depend on previous scene state and are not guessed.",
                                "BG10 is exported as an alternative overlay; its activation conditions remain unverified.",
                                "Attribute bit meanings and scene names remain unverified."]}
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    preview = args.out / "preview"
    preview.mkdir(exist_ok=True)
    from PIL import ImageDraw
    for start in range(0, len(previews), 24):
        group = previews[start:start + 24]
        sheet = Image.new("RGB", (4 * 320, ((len(group) + 3) // 4) * 256), (30, 32, 40))
        draw = ImageDraw.Draw(sheet)
        for index, (scene_id, image) in enumerate(group):
            thumbnail = image.copy()
            thumbnail.thumbnail((310, 224))
            x, y = (index % 4) * 320, (index // 4) * 256
            sheet.paste(thumbnail.convert("RGB"), (x + (320 - thumbnail.width) // 2, y + (224 - thumbnail.height) // 2))
            draw.text((x + 8, y + 234), f"Scene {scene_id:03d}", fill=(230, 230, 240))
        sheet.save(preview / f"scenes_{start // 24:02d}.png")
    print(f"Scene selector: {manifest['counts']}; reconstructed backgrounds: {len(previews)}")
    print(f"Scene manifest: {root / 'manifest.json'}")
    return 0 if previews else 1


if __name__ == "__main__":
    raise SystemExit(main())
