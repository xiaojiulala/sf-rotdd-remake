#!/usr/bin/env python3
"""Prepare a small reproducible original-asset pack for the chapter demo."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

try:
    from .extract_rotdd import resources, sprite_metadata, render_forms, chunk
    from .assemble_rotdd import resolve_scenes, load_banks, parse_layout, render_layer
except ImportError:
    from extract_rotdd import resources, sprite_metadata, render_forms, chunk
    from assemble_rotdd import resolve_scenes, load_banks, parse_layout, render_layer


SPRITES = {
    "hero": 0x203B38, "knight": 0x20655C, "archer": 0x2348DC,
    "mentor": 0x2D1C38, "guard": 0x295F4C, "enemy": 0x28EF44,
    "portrait": 0x57DBF8,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("game/assets/demo"))
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    args.out.mkdir(parents=True, exist_ok=True)
    records, _ = resources(rom)
    lookup = {record["rom_offset"]: (record, data) for record, data, encoded in records}
    pack = {"schema_version": 1, "rom_sha256": hashlib.sha256(rom).hexdigest(),
            "identity_note": "Sprite assignments are demo visual stand-ins, not verified original character IDs.",
            "sprites": {}}
    for name, offset in SPRITES.items():
        record, data = lookup[offset]
        metadata = sprite_metadata(rom, record)
        palette = rom[metadata["palette_offset"]:metadata["palette_offset"] + 512]
        directory = args.out / name
        images = render_forms(data, palette, metadata, directory)
        pack["sprites"][name] = {"source_offset": f"0x{offset:08X}", "canvas": metadata["canvas"],
                                  "form_count": len(images), "animations": metadata["animations"]}
    scene = resolve_scenes(rom)[0]
    vram, known, banks = load_banks(rom, scene["banks"])
    _, palette, _ = chunk(rom, scene["palette_offset"])
    layers = parse_layout(rom, scene["layout_offset"])
    for layer in layers:
        image, missing = render_layer(vram, known, palette, layer["data"], layer["width"], layer["height"])
        if missing:
            raise RuntimeError("demo map references missing tiles")
        image.save(args.out / f"castle_{layer['name'].lower()}.png")
        if layer["name"] == "BG0":
            samples = {"grass": (544, 608), "forest": (832, 32), "water": (32, 256),
                       "hill": (32, 64), "mountain": (16, 16)}
            for name, (x, y) in samples.items():
                image.crop((x, y, x + 16, y + 16)).save(args.out / f"terrain_{name}.png")
    pack["scene"] = {"scene_id": 0, "layout_offset": scene["layout_offset"], "banks": banks,
                     "width": layers[0]["width"] * 8, "height": layers[0]["height"] * 8}
    pilot = Path("art/portraits/0057DBF8-v1.png")
    if pilot.exists():
        shutil.copyfile(pilot, args.out / "portrait_hd.png")
        pack["portrait_hd"] = True
    else:
        pack["portrait_hd"] = False
    (args.out / "pack.json").write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Demo asset pack: {len(SPRITES)} sprite groups, castle layers, HD portrait={pack['portrait_hd']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
