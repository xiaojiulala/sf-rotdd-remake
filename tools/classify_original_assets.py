#!/usr/bin/env python3
"""Classify original resources without assigning unverified character identities."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import zipfile


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    # Tracked JSON is normalized to LF by Git; compare the same text on every OS.
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").encode("utf-8")).hexdigest()


def classify(record, policy):
    tag = record["tag"]
    if tag in ("MAPS", "ATTS"):
        return ("map_layout" if tag == "MAPS" else "map_attributes", "structural", "chunk_tag")
    key = Path(record["directory"]).name
    if key in policy.get("structural_overrides",{}):
        item=policy["structural_overrides"][key]
        return item["category"],"structural",item["evidence"]
    if not record.get("rendered_forms"):
        return "unparsed_graphics", "unresolved", "no_decoded_sprite_forms"
    if key in policy["overrides"]:
        item = policy["overrides"][key]
        return item["category"], "first_frame_review", item["evidence"]
    for rule in policy["ranges"]:
        if int(rule["start"],0) <= record["rom_offset"] < int(rule["end_exclusive"],0):
            return rule["category"], "visual_range_review", rule["evidence"]
    return "unclassified_sprite", "unresolved", "no_reviewed_rule"


def summarize(entries):
    result = defaultdict(lambda: {"entries":0,"sprite_groups":0,"forms":0,"previews":0})
    for entry in entries:
        row = result[entry["category"]]
        row["entries"] += 1
        row["sprite_groups"] += entry["kind"] == "sprite"
        row["forms"] += entry.get("form_count",0)
        row["previews"] += bool(entry.get("preview"))
    return dict(result)


def build(root, extracted):
    policy_path = root/"art/library/classification-rules.json"
    policy = read(policy_path)
    manifest = read(extracted/"manifest.json")
    scenes = read(extracted/"scenes/manifest.json")
    index = read(root/"art/library/original-index.json")
    if len({manifest["rom_sha256"],scenes["rom_sha256"],index["rom_sha256"]}) != 1:
        raise ValueError("mixed-ROM inputs")
    if digest(extracted/"manifest.json") != index["provenance"]["resource_manifest_sha256"] or digest(extracted/"scenes/manifest.json") != index["provenance"]["scene_manifest_sha256"]:
        raise ValueError("extraction differs from original index; refresh library index first")
    known = {Path(r["directory"]).name for r in manifest["resources"]}
    unknown = (set(policy["overrides"])|set(policy.get("structural_overrides",{})))-known
    if unknown:
        raise ValueError("unknown override source IDs: "+str(sorted(unknown)))
    investigation_path=root/"art/library/original-investigation.json"
    backgrounds={b["id"]:b for b in read(investigation_path)["backgrounds"]} if investigation_path.exists() else {}
    entries = []
    for r in manifest["resources"]:
        key = Path(r["directory"]).name
        category, confidence, evidence = classify(r,policy)
        forms = r.get("rendered_forms",0)
        item = {"id":f"rom.resource.{r['rom_offset']:08X}.{r['tag']}","kind":"sprite" if forms else "resource_data",
                "source_key":key,"category":category,"confidence":confidence,"evidence":evidence,
                "label":policy["overrides"].get(key,{}).get("label",key),"identity_status":"unverified",
                "semantic_review":"pending","form_count":forms,"rom_offset":r["rom_offset"],
                "payload_sha256":r["sha256"],"extraction_relative_path":r["directory"]}
        if forms:
            item.update(canvas=r["sprite"]["canvas"],preview=f"previews/{key}.png",
                        extraction_relative_image=r["directory"]+"/forms/form_0000.png")
        elif category=="standalone_background":
            background=backgrounds[item["id"]]
            item.update(preview=f"previews/{key}.png",extraction_relative_image=background["image"],
                        canvas={"width":background["width"],"height":background["height"]},
                        label=policy["structural_overrides"][key]["label"])
        entries.append(item)
    banks, palettes = {}, {}
    for scene in scenes["scenes"]:
        key = f"scene_{scene['scene_id']:03d}"
        image = scene.get("image")
        category = "scene_background" if image else ("scene_partial" if scene["kind"]=="partial_update" else "scene_no_load")
        item = {"id":f"rom.scene.{scene['scene_id']:03d}","kind":"scene","source_key":key,"label":key,
                "category":category,"confidence":"structural","evidence":"ROM_scene_selector",
                "identity_status":"unverified","semantic_review":"pending","form_count":0,
                "reconstruction":scene.get("status","not_rendered")}
        if image:
            item.update(preview=f"previews/{key}.png",extraction_relative_image=image,canvas={"width":scene["width"],"height":scene["height"]})
        entries.append(item)
        for bank in scene.get("bank_metadata",[]):
            key = bank["rom_offset"]
            bank_entry = banks.setdefault(key,{"id":f"rom.bank.{key:08X}","kind":"dependency","category":"map_tile_bank",
                "label":f"CHRB {key:08X}","rom_offset":key,"confidence":"structural","evidence":"scene_loader_bank_reference",
                "identity_status":"unverified","semantic_review":"pending","form_count":0,"payload_sha256":bank["sha256"],"size":bank["size"],"used_by_scenes":[]})
            bank_entry["used_by_scenes"].append(scene["scene_id"])
        if scene.get("palette_offset") is not None:
            key = scene["palette_offset"]
            palette = palettes.setdefault(key,{"id":f"rom.palette.{key:08X}","kind":"dependency","category":"map_palette",
                "label":f"Palette {key:08X}","rom_offset":key,"confidence":"structural","evidence":"scene_loader_palette_reference",
                "identity_status":"unverified","semantic_review":"pending","form_count":0,"used_by_scenes":[]})
            palette["used_by_scenes"].append(scene["scene_id"])
    dependencies = [banks[k] for k in sorted(banks)]+[palettes[k] for k in sorted(palettes)]
    for entry in dependencies:
        entry["used_by_scenes"] = sorted(set(entry["used_by_scenes"]))
    entries += dependencies
    return {"schema_version":1,"digest_encoding":"utf8-lf","rules_sha256":digest(policy_path),"original_index_sha256":digest(root/"art/library/original-index.json"),
            "rom_sha256":manifest["rom_sha256"],"categories":policy["categories"],"summary":summarize(entries),"entries":entries,
            "limitations":["Visual classification is based on first-frame contact sheets, not full animation or gameplay verification.",
                            "Character identities, allies/enemies, chapter associations and action names remain unverified.",
                            "MAPS/ATTS and map dependencies are technical data, not standalone repaint tasks.",
                            "Each sprite preview is only its first frame; 5903 original forms are not all copied to the preview pack."]}


def verify(root, data):
    policy_path = root/"art/library/classification-rules.json"
    index_path = root/"art/library/original-index.json"
    policy, index = read(policy_path), read(index_path)
    if data["rules_sha256"] != digest(policy_path) or data["original_index_sha256"] != digest(index_path):
        raise ValueError("classification is stale; rebuild from extraction")
    if data["rom_sha256"] != index["rom_sha256"] or data["schema_version"] != 1:
        raise ValueError("classification ROM/version mismatch")
    ids = [r["id"] for r in data["entries"]]
    core = {r["id"] for r in data["entries"] if r["kind"] != "dependency"}
    if len(ids) != len(set(ids)) or core != {r["id"] for r in index["resources"]+index["scenes"]}:
        raise ValueError("missing/duplicate original entries")
    categories = {c["id"] for c in policy["categories"]}
    if data["categories"] != policy["categories"] or any(e["category"] not in categories for e in data["entries"]):
        raise ValueError("unknown or stale categories")
    if summarize(data["entries"]) != data["summary"] or sum(e.get("form_count",0) for e in data["entries"]) != index["counts"]["forms"]:
        raise ValueError("classification count mismatch")
    lookup = {entry["id"]:entry for entry in data["entries"]}
    for original in index["resources"]:
        entry = lookup[original["id"]]
        record = {"tag":original["tag"],"rom_offset":original["rom_offset"],"rendered_forms":original["form_count"],"directory":original["extraction_relative_path"]}
        expected = classify(record,policy)
        if (entry["category"],entry["confidence"],entry["evidence"]) != expected or entry["payload_sha256"] != original["payload_sha256"] or entry["form_count"] != original["form_count"]:
            raise ValueError("entry does not match source/rule: "+entry["id"])


def report(data):
    lines = ["# 原始素材分类 · 第一轮", "", "本轮完成视觉类型与底层结构分类，角色身份、动作含义和章节用途仍待核对。", "",
             "| 类别 | 条目 | 精灵组 | 形态帧 | 有预览 |", "|---|---:|---:|---:|---:|"]
    for cat in data["categories"]:
        s = data["summary"].get(cat["id"],{})
        lines.append(f"| {cat['name']} | {s.get('entries',0)} | {s.get('sprite_groups',0)} | {s.get('forms',0)} | {s.get('previews',0)} |")
    unresolved = [e for e in data["entries"] if e["confidence"]=="unresolved"]
    lines += ["", "## 怎样使用", "", "- [分类数据](original-classification.json)保留稳定 ID、分类依据、源偏移、帧数和原包位置；[规则](classification-rules.json)可供后续修正。",
              "- `structural`：格式或场景加载关系可确认；不代表 MAPS/ATTS 已解释出通行规则。",
              "- `first_frame_review`：总览中对单个首帧做过类型观察；身份和完整动画未确认。",
              "- `visual_range_review`：基于总览观察的资源区间初分；不能当作每个动作都已验收。",
              "- `unresolved`：保留待确认，避免凭图像尺寸硬判。",
              "- 独立预览包包含 703 组精灵首帧、91 张场景背景及新查明的 35 个独立图块背景；增量入口未猜测色板或前序。完整帧、布局和场景 001 变体见 organized 整理包。",
              "- 场景引用图块库、色板另列为依赖条目，不混入原来 1246 个资源块，也不直接换算成重绘任务。",
              "", "## 待确认条目", "", "以下条目尚未归入明确的视觉用途，后续应优先检查：", ""]
    lines += [f"- `{e['id']}`：{e['label']}（{e['form_count']} 帧；{e['evidence']}）" for e in unresolved]
    lines += ["", "分类不是去重：颜色、职业、动作或共用关系可能跨多个资源组；本轮没有把相似外观擅自合并。", ""]
    return "\n".join(lines)


def safe_source(extracted, relative):
    source = (extracted/relative).resolve()
    if not source.is_relative_to(extracted.resolve()) or not source.is_file():
        raise ValueError("missing or external preview source: "+relative)
    return source


def package(root, extracted, destination, data):
    destination.mkdir(parents=True,exist_ok=True)
    (destination/"previews").mkdir(exist_ok=True)
    for entry in data["entries"]:
        if entry.get("preview"):
            shutil.copyfile(safe_source(extracted,entry["extraction_relative_image"]),destination/entry["preview"])
    template = (root/"tools/templates/original-classification.html").read_text(encoding="utf-8")
    (destination/"index.html").write_text(template.replace("__CLASSIFICATION_DATA__",json.dumps(data,ensure_ascii=False).replace("<","\\u003c")),encoding="utf-8")
    (destination/"classification.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (destination/"README.txt").write_text("解压后打开 index.html。每个精灵组只提供首帧预览，完整动画仍在原始解包目录。分类依据与待确认状态保存在 classification.json。\n",encoding="utf-8")
    zip_path = destination.with_suffix(".zip")
    with zipfile.ZipFile(zip_path,"w",zipfile.ZIP_DEFLATED) as archive:
        # Only include this build's known files, never stale files in an existing directory.
        files = [destination/"index.html",destination/"classification.json",destination/"README.txt"]
        files += [destination/e["preview"] for e in data["entries"] if e.get("preview")]
        for path in files:
            archive.write(path,path.relative_to(destination).as_posix())
    print("ORIGINAL_PREVIEW_PACK: "+str(zip_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--src",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    target = root/"art/library/original-classification.json"
    try:
        if args.check:
            if args.src or args.out:
                raise ValueError("--check is read-only and does not accept --src/--out")
            data = read(target)
        else:
            if args.src is None:
                raise ValueError("provide --src with original extraction directory")
            data = build(root,args.src)
        verify(root,data)
        text = report(data)
        if args.check:
            if (target.parent/"CLASSIFICATION.md").read_text(encoding="utf-8") != text:
                raise ValueError("classification report is stale")
        else:
            target.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            (target.parent/"CLASSIFICATION.md").write_text(text,encoding="utf-8")
            if args.out:
                package(root,args.src,args.out,data)
    except (OSError,ValueError,KeyError) as error:
        print("ORIGINAL_CLASSIFICATION: FAILED: "+str(error))
        return 1
    print(f"ORIGINAL_CLASSIFICATION: PASSED ({len(data['entries'])} technical/visual entries; {sum(bool(e.get('preview')) for e in data['entries'])} previews)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
