#!/usr/bin/env python3
"""Audit extracted originals, animation structure, exact duplicates and scene links."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import struct
import zipfile
import shutil

from PIL import Image

try:
    from .classify_original_assets import read, digest, safe_source, verify as verify_classification
except ImportError:
    from classify_original_assets import read, digest, safe_source, verify as verify_classification


def identifier(record):
    return f"rom.resource.{record['rom_offset']:08X}.{record['tag']}"


def signature(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()


def duplicate_sets(groups):
    return [{"sha256":key,"members":members} for key,members in sorted(groups.items()) if len(members)>1]


def animation_check(animations, count):
    referenced = set()
    for animation in animations:
        for frame in animation["frames"]:
            index, duration = frame["form"],frame["duration_raw"]
            if type(index) is not int or not 0 <= index < count:
                raise ValueError("animation references missing form")
            if type(duration) is not int or duration < 0:
                raise ValueError("invalid animation duration")
            referenced.add(index)
    return sorted(set(range(count))-referenced)


def pixel_digest(path):
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
        return hashlib.sha256(struct.pack("<II",*rgba.size)+rgba.tobytes()).hexdigest(),list(rgba.size),rgba.getchannel("A").getbbox() is None


def build(root, src):
    classified_path = root/"art/library/original-classification.json"
    classified = read(classified_path)
    verify_classification(root,classified)
    manifest, scenes = read(src/"manifest.json"),read(src/"scenes/manifest.json")
    original_index = read(root/"art/library/original-index.json")
    if manifest["rom_sha256"] != classified["rom_sha256"] or scenes["rom_sha256"] != classified["rom_sha256"]:
        raise ValueError("mixed-ROM audit")
    for path,key in [(src/"manifest.json","resource_manifest_sha256"),(src/"scenes/manifest.json","scene_manifest_sha256")]:
        if digest(path) != original_index["provenance"][key]:
            raise ValueError("source manifests differ from the registered index")
    payloads, pixels, sequences, backgrounds = defaultdict(list),defaultdict(list),defaultdict(list),defaultdict(list)
    groups, unresolved = [], []
    investigation=read(root/"art/library/original-investigation.json")
    scene_events=read(root/"art/library/scene-events.json")
    scene_states=read(root/"art/library/scene-states.json")
    if digest(src/"investigation/manifest.json")!=digest(root/"art/library/original-investigation.json"):
        raise ValueError("investigation output differs from registered findings")
    backgrounds_resolved={b["id"]:b for b in investigation["backgrounds"]}
    categories = {e["id"]:e["category"] for e in classified["entries"]}
    records = {r["rom_offset"]:r for r in manifest["resources"]}
    reverse = defaultdict(set)
    coverage = []
    decoded_bytes, empty_frames = 0,0
    for record in manifest["resources"]:
        resource_id = identifier(record)
        directory = record["directory"]
        decoded = safe_source(src,directory+"/decoded.bin")
        if hashlib.sha256(decoded.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("decoded bytes changed: "+resource_id)
        decoded_bytes += decoded.stat().st_size
        payloads[(record["tag"],record["sha256"])].append(resource_id)
        count = record.get("rendered_forms",0)
        if not count:
            if record["tag"] in ("CHAR","CHAS","CHAC"):
                if resource_id in backgrounds_resolved:
                    continue
                unresolved.append({"id":resource_id,"status":"decoded_bytes_without_sprite_forms",
                    "reason":record.get("sprite_metadata_note",record.get("render_warning","no_form_metadata")),
                    "decoded_file":directory+"/decoded.bin","metadata_file":directory+"/metadata.json",
                    "size":decoded.stat().st_size,"next_action":"confirm resource format before attempting sprite rendering"})
            continue
        metadata = record["sprite"]
        if count != len(metadata["forms"]):
            raise ValueError("form metadata/render count mismatch: "+resource_id)
        frames = []
        for index in range(count):
            path = f"{directory}/forms/form_{index:04d}.png"
            pixel_hash,size,empty = pixel_digest(safe_source(src,path))
            if size != [metadata["canvas"]["width"],metadata["canvas"]["height"]]:
                raise ValueError("form canvas mismatch: "+path)
            empty_frames += empty
            frame_id = f"{resource_id}.form.{index:04d}"
            frames.append({"index":index,"path":path,"rgba_sha256":pixel_hash,"empty_alpha":empty})
            pixels[pixel_hash].append(frame_id)
        files = list((src/directory/"forms").glob("form_*.png"))
        if len(files) != count:
            raise ValueError("unexpected form files: "+directory)
        animations = []
        for index, animation in enumerate(metadata["animations"]):
            animations.append({"id":f"{resource_id}.anim.{index:03d}","index":index,"action_name":None,"direction":None,
                "xy_raw":animation["xy_raw"],"frames":animation["frames"],
                "duration_raw_total":sum(f["duration_raw"] for f in animation["frames"]),
                "repeat_behavior":"not_assigned","semantic_status":"unverified"})
        unreferenced = animation_check(animations,count)
        group = {"id":resource_id,"source_key":Path(directory).name,"category":categories[resource_id],
            "identity_status":"unverified","scene_usage_status":"not_traced","form_count":count,
            "canvas":metadata["canvas"],"metadata_file":directory+"/metadata.json",
            "frames":frames,"animations":animations,"unreferenced_forms":unreferenced}
        groups.append(group)
        # Exact projection + timing only. Equal signatures do not establish equal roles.
        sequence_hash = signature({"frames":[f["rgba_sha256"] for f in frames],"canvas":metadata["canvas"],"animations":metadata["animations"]})
        sequences[sequence_hash].append(resource_id)
    missing_refs = []
    def resource_ref(offset, scene, role):
        if offset not in records:
            missing_refs.append({"scene":scene,"offset":offset,"role":role})
            return None
        key = identifier(records[offset])
        reverse[key].add(scene)
        return key
    for scene in scenes["scenes"]:
        sid = scene["scene_id"]
        item = {"id":f"rom.scene.{sid:03d}","selector_id":sid,"kind":scene["kind"],"dependencies":[],
            "actor_usage":"not_traced","events":"not_traced","collision_semantics":"not_verified"}
        if scene.get("status") == "background_layers_reconstructed":
            image = scene["image"]
            pixel_hash,size,_ = pixel_digest(safe_source(src,image))
            if size != [scene["width"],scene["height"]]:
                raise ValueError("scene size mismatch")
            backgrounds[pixel_hash].append(item["id"])
            item.update(status="static_background_available",image=image,rgba_sha256=pixel_hash)
        elif scene["kind"] == "partial_update":
            item.update(status="requires_previous_scene_state",predecessor_scene=None)
        else:
            item.update(status="no_base_load_not_proof_of_blank_scene")
        for slot,bank in enumerate(scene.get("banks",[])):
            item["dependencies"].append({"role":"tile_bank","slot":slot,"id":f"rom.bank.{bank:08X}"})
        if scene.get("palette_offset") is not None:
            item["dependencies"].append({"role":"palette","id":f"rom.palette.{scene['palette_offset']:08X}"})
        for layer in scene.get("layers",[]):
            key = resource_ref(layer["map_offset"],sid,"layout")
            item["dependencies"].append({"role":"layout","layer":layer["name"],"id":key})
            for attribute in layer.get("attributes",[]):
                key = resource_ref(attribute["rom_offset"],sid,"attributes")
                item["dependencies"].append({"role":"attributes","layer":layer["name"],"id":key})
        for update in scene.get("updates",[]):
            offset = update["layout_offset"]
            if offset in records:
                key = resource_ref(offset,sid,"incremental_layout")
                item["dependencies"].append({"role":"incremental_layout","id":key})
            else:
                # Loader inputs can point at a BG container, not at the MAPS child.
                item["dependencies"].append({"role":"incremental_layout_container","rom_offset":offset,"id":None,"resolution":"not_expanded"})
        coverage.append(item)
    known_dependencies = {e["id"] for e in classified["entries"]}
    partial_resolved={s["id"]:s for s in investigation["partial_scenes"]}
    for scene in coverage:
        if scene["id"] in partial_resolved:
            details=partial_resolved[scene["id"]]
            scene["buffer_semantics"]=details["buffer_semantics"]
            scene["layout_status"]="native_loader_verified_buffers"
            scene["script_placement_ids"]=sorted({p["id"] for p in scene_events["placements"] for c in p["contexts"] if scene["selector_id"] in c["auxiliary_selector_ids"]})
            scene["script_state_status"]="script_contexts_recorded_runtime_activation_unverified"
            scene["dependencies"]=[d for d in scene["dependencies"] if d["role"]!="incremental_layout_container"]
            for layer in details["layers"]:
                key=resource_ref(layer["map_offset"],scene["selector_id"],"incremental_layout")
                scene["dependencies"].append({"role":"incremental_layout","layer":layer["name"],"id":key})
                for attribute in layer["attributes"]:
                    key=resource_ref(attribute["rom_offset"],scene["selector_id"],"incremental_attributes")
                    scene["dependencies"].append({"role":"incremental_attributes","layer":layer["name"],"id":key})
        for dependency in scene["dependencies"]:
            if dependency["id"] is not None and dependency["id"] not in known_dependencies:
                missing_refs.append({"scene":scene["selector_id"],"id":dependency["id"]})
    if missing_refs:
        raise ValueError("scene dependencies absent from original index: "+str(missing_refs[:4]))
    duplicates = {"decoded_payloads":[{"tag":tag,"sha256":sha,"members":members} for (tag,sha),members in sorted(payloads.items()) if len(members)>1],
        "rgba_frames":duplicate_sets(pixels),"rendered_sequences":duplicate_sets(sequences),"scene_backgrounds":duplicate_sets(backgrounds)}
    summary = {"resources_checked":len(manifest["resources"]),"decoded_bytes_checked":decoded_bytes,
        "sprite_groups":len(groups),"form_files_checked":sum(g["form_count"] for g in groups),
        "animation_groups":sum(len(g["animations"]) for g in groups),"animation_steps":sum(len(a["frames"]) for g in groups for a in g["animations"]),
        "empty_alpha_frames":empty_frames,"unreferenced_forms":sum(len(g["unreferenced_forms"]) for g in groups),
        "unparsed_graphics":len(unresolved),"scenes":len(coverage),
        "resolved_standalone_backgrounds":len(backgrounds_resolved),
        "script_map_state_recipes":len(scene_states["states"]),
        "static_backgrounds":sum(s["status"]=="static_background_available" for s in coverage),
        "partial_updates":sum(s["kind"]=="partial_update" for s in coverage),
        "no_base_load_entries":sum(s["kind"]=="no_base_load" for s in coverage),
        "unique_rgba_frames":len(pixels),"exact_repeated_frame_instances":sum(len(v)-1 for v in pixels.values()),
        "unique_static_background_images":len(backgrounds),
        "exact_sequence_duplicate_sets":len(duplicates["rendered_sequences"])}
    return {"schema_version":1,"rom_sha256":manifest["rom_sha256"],"classification_sha256":digest(classified_path),
        "summary":summary,"sprite_groups":groups,"unparsed_graphics":unresolved,"scene_coverage":coverage,
        "investigation_sha256":digest(root/"art/library/original-investigation.json"),
        "scene_events_sha256":digest(root/"art/library/scene-events.json"),
        "scene_states_sha256":digest(root/"art/library/scene-states.json"),
        "people_ui_sha256":digest(root/"art/library/people-ui.json"),
        "battle_graphics_sha256":digest(root/"art/library/battle-graphics.json"),
        "battle_actions_sha256":digest(root/"art/library/battle-actions.json"),
        "battle_records_sha256":digest(root/"art/library/battle-records.json"),
        "script_battles_sha256":digest(root/"art/library/script-battles.json"),
        "regular_record_writer_sha256":digest(root/"art/library/regular-record-writer.json"),
        "initial_characters_sha256":digest(root/"art/library/initial-characters.json"),
        "name_glyphs_sha256":digest(root/"art/library/name-glyphs.json"),
        "character_names_sha256":digest(root/"art/library/character-names.json"),
        "text_pool_sha256":digest(root/"art/library/text-pool.json"),
        "text_formatter_sha256":digest(root/"art/library/text-formatter.json"),
        "text_display_sha256":digest(root/"art/library/text-display.json"),
        "character_classes_sha256":digest(root/"art/library/character-classes.json"),
        "map_attributes_sha256":digest(root/"art/library/map-attributes.json"),
        "incremental_attributes_sha256":digest(root/"art/library/incremental-attributes.json"),
        "layer_exchange_sha256":digest(root/"art/library/layer-exchange.json"),
        "object_queries_sha256":digest(root/"art/library/object-queries.json"),
        "map_query_routes_sha256":digest(root/"art/library/map-query-routes.json"),
        "audio_index_sha256":digest(root/"art/library/audio-index.json"),
        "audio_headers_sha256":digest(root/"art/library/audio-headers.json"),
        "audio_sequences_sha256":digest(root/"art/library/audio-sequences.json"),
        "audio_samples_sha256":digest(root/"art/library/audio-samples.json"),
        "audio_defaults_sha256":digest(root/"art/library/audio-defaults.json"),
        "audio_events_sha256":digest(root/"art/library/audio-events.json"),
        "normal_movement_sha256":digest(root/"art/library/normal-movement.json"),
        "eight_direction_movement_sha256":digest(root/"art/library/eight-direction-movement.json"),
        "standalone_backgrounds":investigation["backgrounds"],"base_variant_warnings":investigation["base_variant_warnings"],
        "resource_scene_references":[{"id":key,"scene_selector_ids":sorted(value)} for key,value in sorted(reverse.items())],
        "duplicates":duplicates,"timing":{"unit":"raw_update_counter","seconds_verified":False,"preview_loop_is_original_behavior":False},
        "coverage_scope":{"included":"source assets and documented isolated native traces; not full-game runtime verification",
            "partially_audited":["main_event_script_graphics_commands","translated_text_pool","text_formatting","text_display_dispatch","initialized_character_classes","controlled_promotion_graphics","base_map_attribute_readers","incremental_attribute_sources_and_single_patch_readers","bg1_bg10_map_word_exchanges","controlled_object_bounds_search_and_graphic_selector_bridge","controlled_six_point_neighbor_connected_and_action_queries","audio_pointer_index_and_selector_routes","audio_driver_header_reads_and_controlled_track_setup","bounded_audio_sequence_prefix_and_rom_descriptor_resolution","bounded_audio_bank_candidates_and_original_sample_sources","initialized_ram_voice_without_program_selection","main_event_script_audio_references_and_vm_forwarding","ordinary_movement_setup_ten_point_bounds_and_connected_searches","eight_direction_scores_corner_adjustments_and_target_setup"],
            "not_audited":["complete_audio_sequence_instrument_sample_coverage","audio_playback_rendering","complete_text_and_dialogue_coverage","complete_event_script_semantics","complete_runtime_sprite_scene_links","full_text_display_state_machine","full_promotion_ui_rules","role_dependent_movement_rules","dynamic_map_occupancy","complete_bg1_occlusion_and_actor_coordinate_semantics"]},
        "policy":{"automatic_merge":False,"near_duplicate_matching":False,"identity_inference":False}}


def validate(root,data):
    classified = read(root/"art/library/original-classification.json")
    if data["schema_version"] != 1 or data["rom_sha256"] != classified["rom_sha256"] or data["classification_sha256"] != digest(root/"art/library/original-classification.json"):
        raise ValueError("stale or incompatible audit")
    lookup = {e["id"]:e for e in classified["entries"]}
    if data["investigation_sha256"]!=digest(root/"art/library/original-investigation.json"):
        raise ValueError("stale investigation reference")
    if data["scene_events_sha256"]!=digest(root/"art/library/scene-events.json") or data["scene_states_sha256"]!=digest(root/"art/library/scene-states.json"):
        raise ValueError("stale scene script/state reference")
    groups = data["sprite_groups"]
    if data['people_ui_sha256'] != digest(root/'art/library/people-ui.json'):
        raise ValueError('stale people/UI reference')
    if data['battle_graphics_sha256'] != digest(root/'art/library/battle-graphics.json'):
        raise ValueError('stale battle graphics reference')
    if data['battle_actions_sha256'] != digest(root/'art/library/battle-actions.json'):
        raise ValueError('stale battle actions reference')
    if data['battle_records_sha256'] != digest(root/'art/library/battle-records.json'):
        raise ValueError('stale battle records reference')
    if data['script_battles_sha256'] != digest(root/'art/library/script-battles.json'):
        raise ValueError('stale script battles reference')
    if data['regular_record_writer_sha256'] != digest(root/'art/library/regular-record-writer.json'):
        raise ValueError('stale regular record writer reference')
    if data['initial_characters_sha256'] != digest(root/'art/library/initial-characters.json'):
        raise ValueError('stale initial characters reference')
    if data['name_glyphs_sha256'] != digest(root/'art/library/name-glyphs.json'):
        raise ValueError('stale name glyphs reference')
    if data['character_names_sha256'] != digest(root/'art/library/character-names.json'):
        raise ValueError('stale character names reference')
    if data['text_pool_sha256'] != digest(root/'art/library/text-pool.json'):
        raise ValueError('stale text pool reference')
    if data['text_formatter_sha256'] != digest(root/'art/library/text-formatter.json'):
        raise ValueError('stale text formatter reference')
    if data['text_display_sha256'] != digest(root/'art/library/text-display.json'):
        raise ValueError('stale text display reference')
    if data['character_classes_sha256'] != digest(root/'art/library/character-classes.json'):
        raise ValueError('stale character classes reference')
    if data['map_attributes_sha256'] != digest(root/'art/library/map-attributes.json'):
        raise ValueError('stale map attribute reference')
    if data['incremental_attributes_sha256'] != digest(root/'art/library/incremental-attributes.json'):
        raise ValueError('stale incremental attribute reference')
    if data['layer_exchange_sha256'] != digest(root/'art/library/layer-exchange.json'):
        raise ValueError('stale layer exchange reference')
    if data['object_queries_sha256'] != digest(root/'art/library/object-queries.json'):
        raise ValueError('stale object-query reference')
    if data['map_query_routes_sha256'] != digest(root/'art/library/map-query-routes.json'):
        raise ValueError('stale map-query-route reference')
    if data['audio_index_sha256'] != digest(root/'art/library/audio-index.json'):
        raise ValueError('stale audio-index reference')
    if data['audio_headers_sha256'] != digest(root/'art/library/audio-headers.json'):
        raise ValueError('stale audio-header reference')
    if data['audio_sequences_sha256'] != digest(root/'art/library/audio-sequences.json'):
        raise ValueError('stale audio-sequence reference')
    if data['audio_samples_sha256'] != digest(root/'art/library/audio-samples.json'):
        raise ValueError('stale audio-sample reference')
    if data['audio_defaults_sha256'] != digest(root/'art/library/audio-defaults.json'):
        raise ValueError('stale initialized audio reference')
    if data['audio_events_sha256'] != digest(root/'art/library/audio-events.json'):
        raise ValueError('stale initialized audio reference')
    if data['normal_movement_sha256'] != digest(root/'art/library/normal-movement.json'):
        raise ValueError('stale normal movement reference')
    if data['eight_direction_movement_sha256'] != digest(root/'art/library/eight-direction-movement.json'):
        raise ValueError('stale eight-direction movement reference')
    expected = {e["id"] for e in classified["entries"] if e["kind"]=="sprite"}
    if len(groups) != len(expected) or {g["id"] for g in groups} != expected:
        raise ValueError("audit sprite coverage mismatch")
    frame_ids, scene_ids = set(),set()
    for group in groups:
        if group["form_count"] != lookup[group["id"]]["form_count"] or len(group["frames"]) != group["form_count"]:
            raise ValueError("audit frame coverage mismatch")
        if [f["index"] for f in group["frames"]] != list(range(group["form_count"])):
            raise ValueError("audit form index mismatch")
        if animation_check(group["animations"],group["form_count"]) != group["unreferenced_forms"]:
            raise ValueError("audit unreferenced-form mismatch")
        for index, animation in enumerate(group["animations"]):
            if animation["id"] != f"{group['id']}.anim.{index:03d}" or animation["duration_raw_total"] != sum(f["duration_raw"] for f in animation["frames"]):
                raise ValueError("audit animation identity/timing mismatch")
        frame_ids.update(f"{group['id']}.form.{f['index']:04d}" for f in group["frames"])
    for scene in data["scene_coverage"]:
        scene_ids.add(scene["id"])
        if any(d["id"] not in lookup and not (d["id"] is None and d["role"]=="incremental_layout_container" and type(d.get("rom_offset")) is int) for d in scene["dependencies"]):
            raise ValueError("unknown scene reference")
    if len(scene_ids) != len(data["scene_coverage"]) or scene_ids != {e["id"] for e in classified["entries"] if e["kind"]=="scene"}:
        raise ValueError("audit scene coverage mismatch")
    if data["timing"]["seconds_verified"] or data["timing"]["preview_loop_is_original_behavior"] or any(data["policy"].values()):
        raise ValueError("unsupported inference or merge policy")
    for kind,valid in [("rgba_frames",frame_ids),("rendered_sequences",expected),("scene_backgrounds",scene_ids),("decoded_payloads",set(lookup))]:
        for duplicate in data["duplicates"][kind]:
            if len(duplicate["members"]) < 2 or set(duplicate["members"])-valid:
                raise ValueError("invalid exact-duplicate reference")
    s = data["summary"]
    if s["sprite_groups"] != len(groups) or s["form_files_checked"] != len(frame_ids) or s["animation_groups"] != sum(len(g["animations"]) for g in groups):
        raise ValueError("audit counts mismatch")


def report(data):
    s = data["summary"]
    lines = ["# 已提取原始图形 · 整理审计", "", "本报告整理已提取文件，不代表全游戏素材已齐全。此阶段暂停新增翻新素材。", "",
        "## 已核对", "",f"- {s['resources_checked']} 个资源块：decoded.bin 的 SHA-256 与原清单逐个一致。",
        f"- {s['sprite_groups']} 组精灵、{s['form_files_checked']} 张形态 PNG：文件存在、尺寸和动画引用已核对。",
        f"- {s['animation_groups']} 个动画组、{s['animation_steps']} 个帧序项：保留原始帧号、时长计数、XY 字段；未猜测动作名称和方向。",
        f"- {s['static_backgrounds']} 个基础背景条目、{s['partial_updates']} 个增量更新入口、{s['no_base_load_entries']} 个无基础加载入口：分别记录依赖。",
        "", "## 仅按完全一致记录重复", "",
        f"- {s['form_files_checked']} 张形态图中，严格 RGBA 像素与画布尺寸一致的唯一图像为 {s['unique_rgba_frames']} 张；重复实例 {s['exact_repeated_frame_instances']} 张。",
        f"- {s['static_backgrounds']} 个背景条目对应 {s['unique_static_background_images']} 张严格像素不同的静态组合图。",
        f"- 相同成品帧序与原始动画字段的精灵组重复集合：{s['exact_sequence_duplicate_sets']} 组。",
        "- 没有删除、合并或更改任何原始资源；像素相同也不证明身份、逻辑或运行时用途相同。",
        "- decoded_payloads 仅表示同标签解码字节一致；不同色板和 FORM/PART/动画仍可能导致不同图像。",
        "- 所有重复集合保留在 [original-audit.json](original-audit.json)，可逐项追溯。",
        "", "## 待处理与范围边界", "",
        f"1. 原 35 个无 FORM 的 CHAR 已确认是独立背景，本轮未解释图形块余 {s['unparsed_graphics']} 个（仅指此批，不代表全 ROM 覆盖）；详见 [缺口调查](INVESTIGATION.md)。",
        "2. 增量场景的主地图、槽号和坐标已记录脚本路径，见 [事件关联](SCENE-EVENTS.md)与[状态接入约定](SCENE-STATES.md)；触发条件和默认状态未作运行验证。",
        "3. 无基础加载入口不等于空白场景，可能沿用既有画面。",
        "4. 人物正式身份、动作用途和运行时场景关联仍待确认。人物外观与首批朝向核对见 SEMANTIC-REVIEW.md；图形选择器与界面见 PEOPLE-UI.md；战斗选表、回退及编号 70 条件两侧原图见 BATTLE-GRAPHICS.md。地图与头像相同编号不构成人物身份关联。",
        "5. 动画时长保留原始计数；预览速率与循环只是查看方式，不作为原版秒数和播放规则。",
        "6. 音乐、音效与完整事件语义尚未清点；汉化文本池和字形候选已单独建档，控制码、对白归属和完整文本覆盖待核对。",
        f"7. 未被已解析动画组引用的形态图 {s['unreferenced_forms']} 张，透明空帧 {s['empty_alpha_frames']} 张，均保留。",
        "", "## 下一轮工作", "", "35 个背景已查明；增量入口已有脚本坐标与状态预览，继续核实条件、事件执行顺序和未串通的分支。人物编号与界面分组已有独立核对页，继续关联正式姓名、战斗图形与动作用途；字体仍未定位。逐项范围与缺口见 PEOPLE-UI.md 的素材覆盖台账。复用关系只在证据充分时确认。", "",
        "## 未解释图形块", "", "| 资源 | 解码大小 | 已知原因 |", "|---|---:|---|"]
    lines += [f"| `{e['id']}` | {e['size']} | {e['reason']} |" for e in data["unparsed_graphics"]]
    lines += ["", "## 需前序状态的场景", "", ", ".join(f"`{s['id']}`" for s in data["scene_coverage"] if s["kind"]=="partial_update"), ""]
    return "\n".join(lines)


def package(root,src,target,data):
    target.mkdir(parents=True,exist_ok=True)
    files = []
    # Preserve all previously extracted resource and scene files, including raw bytes.
    if digest(src/"scene-states/manifest.json")!=digest(root/"art/library/scene-states.json"):
        raise ValueError("scene-state files differ from registered state data")
    if digest(src/'people-ui/manifest.json') != digest(root/'art/library/people-ui.json'):
        raise ValueError('people/UI files differ from registered data')
    if digest(src/'battle-graphics/manifest.json') != digest(root/'art/library/battle-graphics.json'):
        raise ValueError('battle graphics files differ from registered data')
    if digest(src/'battle-actions/manifest.json') != digest(root/'art/library/battle-actions.json'):
        raise ValueError('battle action files differ from registered data')
    if digest(src/'battle-records/manifest.json') != digest(root/'art/library/battle-records.json'):
        raise ValueError('battle record files differ from registered data')
    if digest(src/'script-battles/manifest.json') != digest(root/'art/library/script-battles.json'):
        raise ValueError('script battle files differ from registered data')
    if digest(src/'regular-record-writer/manifest.json') != digest(root/'art/library/regular-record-writer.json'):
        raise ValueError('regular record writer files differ from registered data')
    if digest(src/'initial-characters/manifest.json') != digest(root/'art/library/initial-characters.json'):
        raise ValueError('initial character files differ from registered data')
    if digest(src/'name-glyphs/manifest.json') != digest(root/'art/library/name-glyphs.json'):
        raise ValueError('name glyph files differ from registered data')
    if digest(src/'character-names/manifest.json') != digest(root/'art/library/character-names.json'):
        raise ValueError('character name files differ from registered data')
    if digest(src/'text-pool/manifest.json') != digest(root/'art/library/text-pool.json'):
        raise ValueError('text pool files differ from registered data')
    if digest(src/'text-formatter/manifest.json') != digest(root/'art/library/text-formatter.json'):
        raise ValueError('text formatter files differ from registered data')
    if digest(src/'text-display/manifest.json') != digest(root/'art/library/text-display.json'):
        raise ValueError('text display files differ from registered data')
    if digest(src/'character-classes/manifest.json') != digest(root/'art/library/character-classes.json'):
        raise ValueError('class/promotion files differ from registered data')
    if digest(src/'map-attributes/manifest.json') != digest(root/'art/library/map-attributes.json'):
        raise ValueError('map attribute files differ from registered data')
    if digest(src/'incremental-attributes/manifest.json') != digest(root/'art/library/incremental-attributes.json'):
        raise ValueError('stale incremental attribute source manifest')
    if digest(src/'layer-exchange/manifest.json') != digest(root/'art/library/layer-exchange.json'):
        raise ValueError('stale layer exchange source manifest')
    if digest(src/'object-queries/manifest.json') != digest(root/'art/library/object-queries.json'):
        raise ValueError('stale object-query source manifest')
    if digest(src/'map-query-routes/manifest.json') != digest(root/'art/library/map-query-routes.json'):
        raise ValueError('stale map-query-route source manifest')
    if digest(src/'audio-index/manifest.json') != digest(root/'art/library/audio-index.json'):
        raise ValueError('stale audio-index source manifest')
    if digest(src/'audio-headers/manifest.json') != digest(root/'art/library/audio-headers.json'):
        raise ValueError('stale audio-header source manifest')
    if digest(src/'audio-sequences/manifest.json') != digest(root/'art/library/audio-sequences.json'):
        raise ValueError('stale audio-sequence source manifest')
    if digest(src/'audio-samples/manifest.json') != digest(root/'art/library/audio-samples.json'):
        raise ValueError('stale audio-sample source manifest')
    if digest(src/'audio-defaults/manifest.json') != digest(root/'art/library/audio-defaults.json'):
        raise ValueError('stale initialized audio source manifest')
    if digest(src/'audio-events/manifest.json') != digest(root/'art/library/audio-events.json'):
        raise ValueError('stale initialized audio source manifest')
    if digest(src/'normal-movement/manifest.json') != digest(root/'art/library/normal-movement.json'):
        raise ValueError('stale normal movement source manifest')
    if digest(src/'eight-direction-movement/manifest.json') != digest(root/'art/library/eight-direction-movement.json'):
        raise ValueError('stale eight-direction movement source manifest')
    for folder in ("resources","scenes","investigation","scene-states","people-ui","battle-graphics","battle-actions","battle-records","script-battles","regular-record-writer","initial-characters","name-glyphs","character-names","text-pool","text-formatter","text-display","character-classes","map-attributes","incremental-attributes","layer-exchange","object-queries","map-query-routes","audio-index","audio-headers","audio-sequences","audio-samples","audio-defaults","audio-events","normal-movement","eight-direction-movement"):
        for path in sorted((src/folder).rglob("*")):
            if path.is_file():
                relative = path.relative_to(src)
                safe_source(src,relative.as_posix())
                destination = target/relative
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(path,destination)
                files.append(destination)
    shutil.copyfile(src/"manifest.json",target/"manifest.json")
    files.append(target/"manifest.json")
    classified = read(root/"art/library/original-classification.json")
    groups = {g["id"]:g for g in data["sprite_groups"]}
    variants={v["id"]:v for v in data["base_variant_warnings"]}
    semantic=read(root/"art/library/semantic-reviews.json")
    reviews={r["id"]:r for r in semantic["entries"]}
    people_ui=read(root/'art/library/people-ui.json')
    ui={r['resource_id']:r for r in people_ui['ui']}
    selector_refs=defaultdict(list)
    for r in people_ui['selectors']:
        if 'resource_id' in r:
            selector_refs[r['resource_id']].append({k:r[k] for k in ('kind','selector_id','getter_return')})
    battle_refs=defaultdict(list)
    battle_data=read(root/'art/library/battle-graphics.json')
    for r in battle_data['battle_cases']:
        battle_refs[r['resource_id']].append({k:r[k] for k in ('selector_id','arg3_flag','arg5','predicate_71668','object_cf0')})
    action_data=read(root/'art/library/battle-actions.json')
    second_refs={r['resource_id']:[] for r in action_data['second_loader_cases'] if 'resource_id' in r}
    for r in action_data['second_loader_cases']:
        if 'resource_id' in r:second_refs[r['resource_id']].append(r['selector_id'])
    for entry in classified["entries"]:
        if entry['id'] in second_refs:
            entry['second_battle_loader_selector_ids']=second_refs[entry['id']]
        if entry['id'] in battle_refs:
            entry['native_battle_selector_cases']=battle_refs[entry['id']]
        if entry['id'] in ui:
            entry['ui_review']=ui[entry['id']]
        if entry['id'] in selector_refs:
            entry['native_graphic_selector_cases']=selector_refs[entry['id']]
        if entry.get("extraction_relative_image"):
            entry["preview"] = entry["extraction_relative_image"]
        if entry["id"] in groups:
            group = groups[entry["id"]]
            entry.update(animations=group["animations"],frame_files=[f["path"] for f in group["frames"]],frame_flags=[f["empty_alpha"] for f in group["frames"]],
                unreferenced_forms=group["unreferenced_forms"])
        if entry["id"] in variants:
            entry.update(frame_files=variants[entry["id"]]["paired_preview_images"],variant_warning=variants[entry["id"]]["warning"])
        if entry["id"] in reviews:
            entry["semantic_review_details"]=reviews[entry["id"]]
            entry["label"]=reviews[entry["id"]]["display_label"]+" / "+entry["source_key"]
    name_data=read(root/'art/library/character-names.json')
    initial_name_refs=defaultdict(list)
    for name in name_data['entries']:
        for key in ('map_resource_id','portrait_resource_id','battle_resource_id'):
            initial_name_refs[name[key]].append({k:name[k] for k in ('slot_id','display_transcription','unicode_transcription','transcription_status','name_image')})
    for entry in classified['entries']:
        if entry['id'] in initial_name_refs:
            entry['initial_character_name_refs']=initial_name_refs[entry['id']]
            entry['label']+=' / 初始化槽视觉转录：'+'、'.join(f"{n['slot_id']}·{n['display_transcription']}" for n in initial_name_refs[entry['id']])
    classified['character_name_summary']=name_data['summary']
    class_data=read(root/'art/library/character-classes.json')
    promotion_refs=defaultdict(list)
    name_by_slot={n['slot_id']:n for n in name_data['entries']}
    for case in class_data['promotion_cases']:
        if case['mode']!='initial_level':continue
        for phase,class_key in [('before','class_before'),('after','class_after')]:
            graph=case['graphics_'+phase]
            for key in ('map_resource_id','portrait_resource_id','battle_resource_id'):
                promotion_refs[graph[key]].append(dict(slot_id=case['slot_id'],phase=phase,class_id=case[class_key],
                    display_transcription=name_by_slot[case['slot_id']]['display_transcription'],level_predicate=case['predicates_before']['level'],
                    case_id=case['id'],scope='controlled original conversion; full UI eligibility unverified'))
    for entry in classified['entries']:
        refs=promotion_refs.get(entry['id'])
        if refs:
            entry['controlled_promotion_refs']=refs
            if 'initial_character_name_refs' not in entry:
                after=[r for r in refs if r['phase']=='after']
                if after:entry['label']+=' / 受控转换：'+'、'.join(f"{r['slot_id']}·{r['display_transcription']}" for r in after)
    classified['controlled_class_summary']=class_data['summary']
    classified["organized"] = True
    state_data=read(root/"art/library/scene-states.json")
    classified["categories"].append({"id":"script_map_state","name":"脚本地图状态预览（触发条件未验证）"})
    for state in state_data["states"]:
        x,y=state["destination_tile_xy"]
        classified["entries"].append({"id":state["id"],"kind":"derived_map_state","category":"script_map_state",
            "label":f"主图 {state['base_selector_id']:03d} + 增量 {state['auxiliary_selector_id']:03d} / 槽 {state['source_slot']} @({x},{y})",
            "source_key":state["id"],"confidence":"structural","evidence":"script literals and native full-destination comparison; activation unverified",
            "identity_status":"not_a_character","form_count":0,"preview":state["image"],
            "frame_files":[state["image"],state["before_image"],state["location_image"]],
            "frame_labels":["补丁后（触发条件未验证）","基础图（比较用）","补丁位置"],"scene_state":state})
    try:
        from .classify_original_assets import summarize
    except ImportError:
        from classify_original_assets import summarize
    classified["summary"]=summarize(classified["entries"])
    classified["audit_summary"] = data["summary"]
    text = (root/"tools/templates/original-classification.html").read_text(encoding="utf-8")
    text=text.replace('<div id="summary"', '<p><a href="people-ui/index.html">人物加载编号与界面全形态核对</a> · <a href="battle-graphics/index.html">战斗图形与条件分支核对</a> · <a href="battle-actions/index.html">第二战斗入口与动作请求</a> · <a href="battle-records/index.html">记录与动画边界检查</a> · <a href="script-battles/index.html">原脚本演出记录</a> · <a href="map-attributes/index.html">原地图属性与边界</a> · <a href="incremental-attributes/index.html">增量属性与补丁变化</a> · <a href="layer-exchange/index.html">BG1/BG10 原图层交换</a> · <a href="object-queries/index.html">原对象检索与素材用途证据</a> · <a href="map-query-routes/index.html">六点边界与查询副作用</a> · <a href="audio-index/index.html">原音频索引与路由</a> · <a href="audio-headers/index.html">原驱动读取头部</a> · <a href="audio-sequences/index.html">原序列前段与音色描述</a> · <a href="audio-samples/index.html">原音色与样本字节</a> · <a href="audio-defaults/index.html">原初始化默认音色</a> · <a href="audio-events/index.html">原剧情音乐与音效</a> · <a href="normal-movement/index.html">原普通移动准备与十点边界</a> · <a href="eight-direction-movement/index.html">原八方向与边角目标准备</a> · <a href="character-classes/index.html">职业与转职素材</a> · <a href="text-display/index.html">显示分发与行限</a> · <a href="text-formatter/index.html">文本格式化占位符</a> · <a href="text-pool/index.html">汉化文本与字形候选</a> · <a href="character-names/index.html">姓名与人物素材检索</a> · <a href="name-glyphs/index.html">姓名原字形</a> · <a href="initial-characters/index.html">ROM 初始化角色与名称编码</a> · <a href="regular-record-writer/index.html">常规记录字段结构</a> · <a href="PEOPLE-UI.md">素材覆盖台账</a></p><div id="summary"')
    (target/"index.html").write_text(text.replace("__CLASSIFICATION_DATA__",json.dumps(classified,ensure_ascii=False).replace("<","\\u003c")),encoding="utf-8")
    (target/"audit.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (target/"AUDIT.md").write_text(report(data),encoding="utf-8")
    (target/"README.txt").write_text("这是已提取图形资源整理包，不等于全游戏素材齐全。\n打开 index.html 浏览分类、全部形态与原始动画帧序。\n原 35 个无 FORM 图形块已确认为背景，图片保存在 investigation/backgrounds。25 个增量入口已有脚本主图、槽号与坐标关联，47 个单补丁状态提供前后和位置框对比；条件与累计事件顺序未验证。\n场景 001 的三组同槽配对图仅供预览，不代表已确认默认状态。动画秒数尚待确认。\n音乐、音效与完整事件语义尚未清点；汉化文本池及字形候选已建档，控制码和完整文本覆盖待核对。\n",encoding="utf-8")
    for source,name in [(root/"art/library/INVESTIGATION.md","INVESTIGATION.md"),(root/"art/library/semantic-reviews.json","semantic-reviews.json"),(root/"art/library/SEMANTIC-REVIEW.md","SEMANTIC-REVIEW.md")]:
        shutil.copyfile(source,target/name);files.append(target/name)
    for name in ("scene-events.json","SCENE-EVENTS.md","scene-states.json","SCENE-STATES.md","people-ui.json","PEOPLE-UI.md","battle-graphics.json","BATTLE-GRAPHICS.md","battle-actions.json","BATTLE-ACTIONS.md","battle-records.json","BATTLE-RECORDS.md","script-battles.json","SCRIPT-BATTLES.md","regular-record-writer.json","REGULAR-RECORD-WRITER.md","initial-characters.json","INITIAL-CHARACTERS.md","name-glyphs.json","NAME-GLYPHS.md","name-transcriptions.json","character-names.json","CHARACTER-NAMES.md","text-pool.json","TEXT-POOL.md","text-formatter.json","TEXT-FORMATTER.md","text-display.json","TEXT-DISPLAY.md","character-classes.json","CHARACTER-CLASSES.md","map-attributes.json","MAP-ATTRIBUTES.md","incremental-attributes.json","INCREMENTAL-ATTRIBUTES.md","layer-exchange.json","LAYER-EXCHANGE.md","object-queries.json","OBJECT-QUERIES.md","map-query-routes.json","MAP-QUERY-ROUTES.md","audio-index.json","AUDIO-INDEX.md","audio-headers.json","AUDIO-HEADERS.md","audio-sequences.json","AUDIO-SEQUENCES.md","audio-samples.json","AUDIO-SAMPLES.md","audio-defaults.json","AUDIO-DEFAULTS.md","audio-events.json","AUDIO-EVENTS.md","normal-movement.json","NORMAL-MOVEMENT.md","eight-direction-movement.json","EIGHT-DIRECTION-MOVEMENT.md"):
        shutil.copyfile(root/"art/library"/name,target/name);files.append(target/name)
    files += [target/name for name in ("index.html","audit.json","AUDIT.md","README.txt")]
    checksums = [hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.relative_to(target).as_posix() for p in files]
    (target/"SHA256SUMS.txt").write_text("\n".join(checksums)+"\n",encoding="utf-8")
    files.append(target/"SHA256SUMS.txt")
    zip_path = target.with_suffix(".zip")
    with zipfile.ZipFile(zip_path,"w",zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path,path.relative_to(target).as_posix())
    print(f"ORIGINAL_ORGANIZED_PACK: {zip_path} ({len(files)} files)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--src",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    path = root/"art/library/original-audit.json"
    try:
        if args.check:
            if args.src or args.out:
                raise ValueError("--check does not accept source/output")
            data = read(path)
        else:
            if args.src is None:
                raise ValueError("--src is required")
            data = build(root,args.src)
        validate(root,data)
        text = report(data)
        if args.check:
            if (path.parent/"AUDIT.md").read_text(encoding="utf-8") != text:
                raise ValueError("audit report is stale")
        else:
            path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            (path.parent/"AUDIT.md").write_text(text,encoding="utf-8")
            if args.out:
                package(root,args.src,args.out,data)
    except (OSError,ValueError,KeyError) as error:
        print("ORIGINAL_AUDIT: FAILED: "+str(error))
        return 1
    print("ORIGINAL_AUDIT: PASSED "+json.dumps(data["summary"],sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
