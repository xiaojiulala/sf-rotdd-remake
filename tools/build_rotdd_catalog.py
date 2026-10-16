#!/usr/bin/env python3
"""Build an offline searchable catalog without a web server or external assets."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
from functools import lru_cache

try:
    from .classify_original_assets import classify
except ImportError:
    from classify_original_assets import classify


@lru_cache(maxsize=1)
def classification_policy():
    path = Path(__file__).resolve().parents[1] / "art/library/classification-rules.json"
    return json.loads(path.read_text(encoding="utf-8"))


def category(record):
    policy = classification_policy()
    category_id, confidence, _ = classify(record,policy)
    names = {entry["id"]:entry["name"] for entry in policy["categories"]}
    return names[category_id], confidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("out/rotdd"))
    parser.add_argument("--labels", type=Path, default=Path("art/asset-labels.json"))
    args = parser.parse_args()
    manifest = json.loads((args.src / "manifest.json").read_text(encoding="utf-8"))
    labels = json.loads(args.labels.read_text(encoding="utf-8")).get("labels", {}) if args.labels.exists() else {}
    entries = []
    for record in manifest["resources"]:
        if not record.get("rendered_forms"):
            continue
        key = Path(record["directory"]).name
        kind, confidence = category(record)
        label = labels.get(key, {})
        sprite = record["sprite"]
        entries.append({"id": key, "name": label.get("name", key), "category": kind,
                        "category_source": confidence,
                        "evidence": label.get("evidence", "候选分类或外观分组，正式名称待核实"),
                        "image": record["directory"] + "/forms/form_0000.png",
                        "directory": record["directory"] + "/forms", "form_count": record["rendered_forms"],
                        "animations": sprite["animations"], "canvas": sprite.get("canvas"),
                        "metadata": record["directory"] + "/metadata.json",
                        "source_offset": f"0x{record['rom_offset']:08X}", "pixel_art": True})
    scene_path = args.src / "scenes/manifest.json"
    if scene_path.exists():
        scene_manifest = json.loads(scene_path.read_text(encoding="utf-8"))
        if scene_manifest["rom_sha256"] != manifest["rom_sha256"]:
            parser.error("sprite and scene manifests belong to different ROMs")
        for scene in scene_manifest["scenes"]:
            if scene.get("status") != "background_layers_reconstructed":
                continue
            key = f"scene_{scene['scene_id']:03d}"
            label = labels.get(key, {})
            entries.append({"id": key, "name": label.get("name", f"场景 {scene['scene_id']:03d}"),
                            "category": "重建地图背景", "category_source": "ROM_selector",
                            "evidence": label.get("evidence", "选择器中的真实图块/色板/布局引用；静态背景"),
                            "image": scene["image"], "pixel_art": True, "form_count": 0,
                            "canvas": {"width": scene["width"], "height": scene["height"]},
                            "variants": [{"label": layer["name"], "image": layer["image"]} for layer in scene["layers"]],
                            "metadata": f"scenes/{key}/metadata.json", "animations": []})
    sample = Path("art/portraits/0057DBF8-v1.png")
    if sample.exists():
        directory = args.src / "samples"
        directory.mkdir(exist_ok=True)
        shutil.copyfile(sample, directory / sample.name)
        entries.append({"id": "portrait_0057DBF8_v1", "name": "绿头带剑士 · 日式 2D 高清样张",
                        "category": "高清样张", "category_source": "imagegen_pilot",
                        "evidence": "以原头像参考重绘；1254×1254 RGBA；供风格评审", "pixel_art": False,
                        "image": "samples/" + sample.name, "form_count": 0, "animations": [],
                        "original_image": "resources/0057DBF8_CHAS/forms/form_0000.png"})
    dataset = {"rom_sha256": manifest["rom_sha256"], "entries": entries,
               "counts": dict(Counter(entry["category"] for entry in entries)),
               "labels": labels, "animation_timing": {
                   "unit": "sprite_update_calls", "preview_rate": 60, "seconds_verified": False,
                   "evidence": "0x08018366..0x08018376 increments a counter once per update call and compares it with frame duration"}}
    encoded = json.dumps(dataset, ensure_ascii=False).replace("<", "\\u003c")
    template = Path(__file__).parent / "templates/rotdd-catalog.html"
    html = template.read_text(encoding="utf-8").replace("__CATALOG_DATA__", encoded)
    (args.src / "catalog.html").write_text(html, encoding="utf-8")
    (args.src / "catalog.json").write_text(json.dumps(dataset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Offline catalog: {args.src / 'catalog.html'}; {len(entries)} entries")
    print(f"Categories: {dataset['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
