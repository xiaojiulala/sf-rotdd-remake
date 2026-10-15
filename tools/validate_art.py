#!/usr/bin/env python3
"""Validate portable art/map contracts and optionally create an offline handoff."""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import zipfile

from PIL import Image


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def integer(value):
    return type(value) is int


def vector(value, length=2):
    return isinstance(value, list) and len(value) == length and all(integer(x) for x in value)


def inside(cell, rectangle):
    x, y, w, h = rectangle
    return x <= cell[0] < x + w and y <= cell[1] < y + h


def validate_spec(spec):
    errors = []
    if spec.get("schema_version") != 1:
        errors.append("unsupported art spec schema")
    s = spec.get("sprite", {})
    if (s.get("atlas_columns"), s.get("atlas_rows")) != (3, 4):
        errors.append("v1 adapters require a 3x4 character atlas")
    if s.get("direction_order") != ["down", "up", "left", "right"] or s.get("pose_order") != ["idle", "step_a", "step_b"]:
        errors.append("unsupported animation order")
    for key in ["frame_size", "anchor", "max_visible_size", "battle_draw_size", "battle_draw_offset"]:
        if not vector(s.get(key)):
            errors.append("invalid sprite vector: " + key)
    if errors:
        return errors
    w, h = s["frame_size"]
    ax, ay = s["anchor"]
    mw, mh = s["max_visible_size"]
    if [w, h] != [256, 256] or not (0 < ax < w and 0 < ay < h and 0 < mw <= 2*min(ax, w-ax) and 0 < mh <= ay):
        errors.append("invalid v1 normalized frame geometry")
    for key in ["frame_seconds", "exploration_world_scale"]:
        if not isinstance(s.get(key), (int, float)) or isinstance(s[key], bool) or not 0 < s[key] <= 1:
            errors.append("invalid positive sprite parameter: " + key)
    if not isinstance(s.get("alpha_threshold"), (int, float)) or not 0 < s["alpha_threshold"] < 1:
        errors.append("invalid alpha threshold")
    return errors


def validate_registry(root, registry, spec):
    errors, records, ids, runtime_keys = [], [], set(), set()
    if registry.get("schema_version") != 1:
        errors.append("unsupported registry schema")
    for asset in registry.get("assets", []):
        asset_id = asset.get("id", "")
        if not asset_id or asset_id in ids:
            errors.append("missing/duplicate asset id: " + asset_id)
        ids.add(asset_id)
        if not integer(asset.get("revision")) or asset["revision"] < 1:
            errors.append("invalid asset revision: " + asset_id)
        if Path(asset.get("source", "")).is_absolute() or "\\" in asset.get("source", ""):
            errors.append("asset source must be portable relative POSIX path: " + asset_id)
        source = (root / asset.get("source", "")).resolve()
        if not source.is_relative_to(root.resolve()) or not source.is_file():
            errors.append("missing or external source: " + asset_id)
            continue
        if source.suffix.lower() != ".png":
            errors.append("source must be PNG: " + asset_id)
            continue
        if hashlib.sha256(source.read_bytes()).hexdigest() != asset.get("sha256"):
            errors.append("source changed without registry update: " + asset_id)
        with Image.open(source) as image:
            if list(image.size) != asset.get("image_size") or image.mode != asset.get("image_mode"):
                errors.append("image metadata mismatch: " + asset_id)
            atlas = asset.get("atlas", [1, 1])
            if not vector(atlas) or min(atlas) <= 0 or image.width % atlas[0] or image.height % atlas[1]:
                errors.append("invalid atlas division: " + asset_id)
            elif asset.get("kind") in ["character", "portrait"]:
                if image.mode != "RGBA" or image.getchannel("A").getextrema() != (0, 255):
                    errors.append("missing usable transparency: " + asset_id)
                elif asset.get("kind") == "character":
                    cw, ch = image.width // atlas[0], image.height // atlas[1]
                    for y in range(atlas[1]):
                        for x in range(atlas[0]):
                            alpha = image.getchannel("A").crop((x*cw, y*ch, (x+1)*cw, (y+1)*ch))
                            if not alpha.getbbox():
                                errors.append(f"empty animation cell: {asset_id} {x},{y}")
            if asset.get("kind") == "character":
                key = asset.get("runtime_key")
                if not key or key in runtime_keys or asset.get("spec_id") != spec.get("id") or atlas != [3, 4]:
                    errors.append("invalid character binding/spec: " + asset_id)
                runtime_keys.add(key)
        review = asset.get("review", {})
        if review.get("integration") == "accepted" and review.get("visual") != "accepted":
            errors.append("integration acceptance requires visual acceptance: " + asset_id)
        records.append({"id": asset_id, "source": asset["source"], "visual": review.get("visual", "pending"), "integration": review.get("integration", "pending")})
    return errors, records


def validate_map(definition, registry):
    errors, notes = [], []
    asset_ids = {a["id"] for a in registry["assets"]}
    assets_by_id = {a["id"]:a for a in registry["assets"]}
    runtime_keys = {a.get("runtime_key") for a in registry["assets"] if a["kind"] == "character"}
    if definition.get("schema_version") != 1:
        return ["unsupported map schema"], {}
    if definition.get("kind") == "exploration":
        size, cell = definition.get("world_size"), definition.get("cell_size")
        if not vector(size) or min(size) <= 0 or cell != 16 or any(n % cell for n in size):
            return ["invalid v1 exploration dimensions"], {}
        cols, rows = (n // cell for n in size)
        all_rects = []
        for key in ["walk_regions", "blocked_regions", "interior_regions"]:
            for rect in definition.get(key, []):
                if not vector(rect, 4) or min(rect[2:]) <= 0 or min(rect[:2]) < 0 or rect[0]+rect[2] > cols or rect[1]+rect[3] > rows:
                    errors.append("invalid/out-of-world rectangle: " + key)
                all_rects.append(rect)
        if errors:
            return errors, {}
        walk = {(x, y) for y in range(rows) for x in range(cols)
                if any(inside((x,y), r) for r in definition["walk_regions"])
                and not any(inside((x,y), r) for r in definition["blocked_regions"])}
        occupied, actor_ids = set(), set()
        for actor in definition.get("actors", []):
            if not vector(actor.get("cell")):
                errors.append("invalid actor position")
                continue
            pos = tuple(actor["cell"])
            if pos not in walk or pos in occupied or actor.get("id") in actor_ids:
                errors.append("blocked/duplicate actor: " + actor.get("id", ""))
            if actor.get("asset_id") not in asset_ids or actor.get("sprite") not in runtime_keys:
                errors.append("unresolved actor asset: " + actor.get("id", ""))
            elif assets_by_id[actor["asset_id"]].get("runtime_key") != actor["sprite"]:
                errors.append("actor asset id does not match sprite binding")
            occupied.add(pos)
            actor_ids.add(actor.get("id"))
        available = walk - occupied
        spawn = definition.get("spawn")
        if not vector(spawn) or tuple(spawn) not in available:
            return errors + ["spawn is blocked/out-of-world"], {}
        reachable, queue = {tuple(spawn)}, deque([tuple(spawn)])
        while queue:
            x, y = queue.popleft()
            for p in [(x+1,y),(x-1,y),(x,y+1),(x,y-1)]:
                if p in available and p not in reachable:
                    reachable.add(p)
                    queue.append(p)
        for actor in definition.get("actors", []):
            if not vector(actor.get("cell")):
                continue
            x, y = actor["cell"]
            if not any(p in reachable for p in [(x+1,y),(x-1,y),(x,y+1),(x,y-1)]):
                errors.append("unreachable dialogue actor: " + actor["id"])
        for exit_data in definition.get("exits", []):
            rect, target = exit_data.get("trigger_rect"), exit_data.get("cell")
            if not vector(rect, 4) or min(rect[2:]) <= 0 or min(rect[:2]) < 0 or rect[0]+rect[2] > cols or rect[1]+rect[3] > rows:
                errors.append("invalid exit trigger")
            elif not vector(target) or tuple(target) not in reachable or not inside(target, rect):
                errors.append("exit is unreachable/outside trigger")
        for mode in ["interior", "exterior"]:
            artwork = assets_by_id.get(definition.get("art", {}).get(mode),{})
            if artwork.get("kind") != "map" or artwork.get("logical_size") != size:
                errors.append("missing map artwork: " + mode)
        for marker in definition.get("landmarks", []):
            r = marker.get("world_rect")
            if not vector(r,4) or min(r[:2]) < 0 or min(r[2:]) <= 0 or r[0]+r[2] > size[0] or r[1]+r[3] > size[1]:
                errors.append("invalid landmark rectangle")
        notes = definition.get("review_notes", [])
        return errors, {"reachable_cells": len(reachable), "walkable_cells": len(available), "review_notes": notes, "visual_alignment": definition.get("provenance",{}).get("visual_alignment","pending")}
    if definition.get("kind") == "battle":
        if definition.get("grid_size") != [12,10] or definition.get("render_cell_size") != 48:
            return ["v1 battle adapter requires 12x10 / 48px"], {}
        cols, rows = definition["grid_size"]
        layout, legend = definition.get("layout", []), definition.get("legend", {})
        if len(layout) != rows or any(not isinstance(row,str) or len(row) != cols or set(row)-legend.keys() for row in layout):
            return ["invalid terrain layout dimensions/symbols"], {}
        for entry in legend.values():
            if not integer(entry.get("atlas_index")) or not 0 <= entry["atlas_index"] < 5 or not integer(entry.get("movement_cost")) or entry["movement_cost"] < 1 or not integer(entry.get("defense")) or entry["defense"] < 0:
                errors.append("invalid terrain legend")
        if errors:
            return errors, {}
        bindings = definition.get("sprite_bindings", {})
        if set(bindings.values()) - runtime_keys or definition.get("art_asset_id") not in asset_ids:
            errors.append("unresolved battle artwork binding")
        occupied, unit_ids = set(), set()
        for unit in definition.get("units", []):
            p = unit.get("cell")
            if not vector(p) or not (0 <= p[0] < cols and 0 <= p[1] < rows):
                errors.append("unit outside battle")
                continue
            if tuple(p) in occupied or unit.get("id") in unit_ids or legend[layout[p[1]][p[0]]]["movement_cost"] >= 99:
                errors.append("unit on blocked/occupied terrain")
            occupied.add(tuple(p)); unit_ids.add(unit.get("id"))
            if unit.get("sprite_key") not in bindings or unit.get("team") not in [0,1]:
                errors.append("invalid unit identity/team")
            for stat in ["hp", "attack", "movement"]:
                if not integer(unit.get(stat)) or unit[stat] <= 0:
                    errors.append("invalid unit stat: " + stat)
            if not integer(unit.get("defense")) or unit["defense"] < 0 or not vector(unit.get("range")) or not 1 <= unit["range"][0] <= unit["range"][1]:
                errors.append("invalid unit defense/range")
        return errors, {"grid_size": [cols,rows], "units": len(occupied), "visual_alignment": "assembled_from_authoritative_layout"}
    return ["unknown map kind"], {}


def validate_generated(root, registry, spec, battle):
    errors = []
    folder = root / "game/assets/demo"
    pack = read_json(folder / "pack.json")
    if pack.get("sprite_spec") != spec["sprite"] or pack.get("terrain_layout") != battle["layout"]:
        errors.append("generated pack differs from art/map contract; rebuild it")
    if pack.get("art_edition") != "hd-painted-v1":
        errors.append("missing HD edition")
    s = spec["sprite"]
    for entry in registry["assets"]:
        if entry["kind"] != "character":
            continue
        name = entry["runtime_key"]
        meta = pack.get("sprites", {}).get(name, {})
        if meta.get("asset_id") != entry["id"] or meta.get("revision") != entry["revision"] or meta.get("source_sha256") != entry["sha256"] or meta.get("canvas",{}).get("anchor") != s["anchor"]:
            errors.append("generated binding/anchor/revision mismatch: " + name)
        if meta.get("form_count") != 12 or meta.get("direction_order") != s["direction_order"] or meta.get("frame_seconds") != s["frame_seconds"]:
            errors.append("generated animation contract mismatch: " + name)
        for index in range(12):
            path = folder / "hd" / name / f"form_{index:04d}.png"
            if not path.is_file():
                errors.append("missing normalized frame: " + str(path.relative_to(root)))
                continue
            with Image.open(path) as image:
                if list(image.size) != s["frame_size"] or image.mode != "RGBA":
                    errors.append("invalid normalized frame: " + name)
                    continue
                alpha = image.getchannel("A").point(lambda x: 255 if x > 255*s["alpha_threshold"] else 0)
                box = alpha.getbbox()
                if not box or abs(box[3]-s["anchor"][1]) > 2 or box[0] == 0 or box[2] == image.width or box[1] == 0:
                    errors.append(f"empty/clipped/misaligned normalized frame: {name} {index}")
    path = folder / "hd/battle-ground.png"
    if not path.is_file():
        errors.append("missing assembled battlefield")
    else:
        with Image.open(path) as image:
            if list(image.size) != [battle["grid_size"][0]*128,battle["grid_size"][1]*128] or image.convert("RGBA").getchannel("A").getextrema() != (255,255):
                errors.append("invalid/empty assembled battlefield")
    return errors


def inspect_project(root, generated=False):
    root = Path(root).resolve()
    registry = read_json(root / "art/asset-registry.json")
    spec = read_json(root / registry["spec"])
    errors = validate_spec(spec)
    registry_errors, assets = validate_registry(root,registry,spec)
    errors.extend(registry_errors)
    maps = [read_json(p) for p in sorted((root/"game/data/maps").glob("*.json"))]
    map_results, map_ids = [], {m["id"] for m in maps}
    for definition in maps:
        failures, metrics = validate_map(definition, registry)
        errors.extend(definition["id"]+": "+f for f in failures)
        for exit_data in definition.get("exits", []):
            if exit_data.get("target") not in map_ids:
                errors.append("unknown exit target: " + str(exit_data.get("target")))
        map_results.append({"id":definition["id"],"technical":"fail" if failures else "pass",**metrics})
    if generated and not errors:
        battle = next(m for m in maps if m["kind"] == "battle")
        errors.extend(validate_generated(root,registry,spec,battle))
    return {"schema_version":1,"scope":registry["scope"],"technical":"fail" if errors else "pass","generated_checked":generated,"accepted":False,"acceptance_note":"Technical checks do not approve artwork or visual collision alignment.","errors":errors,"assets":assets,"maps":map_results}


def render_review(root, report, asset_prefix):
    payload = {"report":report,"castle":read_json(root/"game/data/maps/castle-demo.json"),"registry":read_json(root/"art/asset-registry.json"),"asset_prefix":asset_prefix}
    template = (root/"tools/templates/art-review.html").read_text(encoding="utf-8")
    return template.replace("__ART_REVIEW_DATA__",json.dumps(payload,ensure_ascii=False).replace("<","\\u003c"))


def build_handoff(root, destination, report):
    review = root/"build/art-handoff-review"
    review.mkdir(parents=True,exist_ok=True)
    (review/"index.html").write_text(render_review(root,report,"../../"),encoding="utf-8")
    files = [root/"art/asset-registry.json",root/"tools/validate_art.py",root/"tools/requirements.txt",root/"game/assets/demo/pack.json",root/"game/tests/prepare_hd_assets.gd",root/"game/scripts/data_contract.gd"]
    for folder, suffixes in [("game/data",{".json"}),("art/hd-demo",{".png",".md"}),("art/portraits",{".png"}),("docs/art-pipeline",{".md"}),("game/assets/demo/hd",{".png"})]:
        files.extend(p for p in (root/folder).rglob("*") if p.is_file() and p.suffix in suffixes)
    files.append(root/"tools/templates/art-review.html")
    registry = read_json(root/"art/asset-registry.json")
    manifest = {"schema_version":1,"scope":"current_demo_only","art_spec":"game/data/art-spec.json","registry":"art/asset-registry.json","map_definitions":["game/data/maps/castle-demo.json","game/data/maps/south-road-demo.json"],"characters":[],"backgrounds":{"castle_interior":"game/assets/demo/hd/castle-interior.png","castle_exterior":"game/assets/demo/hd/castle-exterior.png","battle":"game/assets/demo/hd/battle-ground.png"},"acceptance":"visual_and_integration_pending"}
    for entry in registry["assets"]:
        if entry["kind"] == "character":
            manifest["characters"].append({"asset_id":entry["id"],"revision":entry["revision"],"source":entry["source"],"frames":[f"game/assets/demo/hd/{entry['runtime_key']}/form_{i:04d}.png" for i in range(12)]})
    extra = {"handoff-manifest.json":json.dumps(manifest,ensure_ascii=False,indent=2).encode("utf-8"),"review/index.html":render_review(root,report,"../").encode("utf-8"),"review/report.json":json.dumps(report,ensure_ascii=False,indent=2).encode("utf-8")}
    extra["README.md"] = "# 当前 Demo 美术交接包\n\n先解压到普通目录，再打开 `review/index.html` 查看素材与地图边界。\n\n跨 AI 接入从 `handoff-manifest.json` 和 `docs/art-pipeline/HANDOFF.md` 开始。这里只含美术与规则样板，不含 ROM 或完整可运行游戏；人工视觉验收仍待完成。\n".encode("utf-8")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(destination,"w",zipfile.ZIP_DEFLATED) as archive:
        hashes = []
        for path in sorted(set(files)):
            name = path.relative_to(root).as_posix()
            archive.write(path,name)
            hashes.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+name)
        for name,content in extra.items():
            archive.writestr(name,content)
            hashes.append(hashlib.sha256(content).hexdigest()+"  "+name)
        archive.writestr("SHA256SUMS.txt","\n".join(hashes)+"\n")
    return len(set(files))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--require-generated",action="store_true")
    parser.add_argument("--report",type=Path,default=Path("out/art-validation.json"))
    parser.add_argument("--handoff",type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        report = inspect_project(root,args.require_generated or args.handoff is not None)
    except (OSError,ValueError,KeyError,TypeError,StopIteration) as error:
        report = {"technical":"fail","errors":[str(error)],"accepted":False}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if report["errors"]:
        for error in report["errors"]:
            print("FAIL: "+error)
        return 1
    print(f"ART_CONTRACT: PASSED ({len(report['assets'])} sources; {len(report['maps'])} maps; generated={report['generated_checked']})")
    if args.handoff:
        count = build_handoff(root,args.handoff,report)
        print(f"HANDOFF: {args.handoff} ({count} files plus manifest, review and hashes)")
    print("VISUAL_ACCEPTANCE: PENDING; review wall contours, occlusion and frame consistency")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
