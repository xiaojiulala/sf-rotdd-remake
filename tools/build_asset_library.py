#!/usr/bin/env python3
"""Build the GitHub art-library entrance and a compact original-resource index."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def inventory(extracted):
    resource_path = extracted / "manifest.json"
    scene_path = extracted / "scenes/manifest.json"
    resources, scenes = read(resource_path), read(scene_path)
    if resources["rom_sha256"] != scenes["rom_sha256"]:
        raise ValueError("resource and scene inventories refer to different ROMs")
    entries = []
    for record in resources["resources"]:
        entries.append({"id":f"rom.resource.{record['rom_offset']:08X}.{record['tag']}",
                        "rom_offset":record["rom_offset"],"tag":record["tag"],
                        "payload_sha256":record["sha256"],"form_count":record.get("rendered_forms",0),
                        "extraction_relative_path":record["directory"],"identity_status":"unverified"})
    scene_entries = [{"id":f"rom.scene.{scene['scene_id']:03d}","selector_id":scene["scene_id"],
                      "kind":scene["kind"],"reconstruction":scene.get("status","not_rendered"),
                      "extraction_relative_image":scene.get("image"),"identity_status":"unverified"}
                     for scene in scenes["scenes"]]
    return {"schema_version":1,"rom_sha256":resources["rom_sha256"],
            "provenance":{"digest_encoding":"utf8-lf",
                          "resource_manifest_sha256":hashlib.sha256(resource_path.read_text(encoding="utf-8-sig").encode("utf-8")).hexdigest(),
                          "scene_manifest_sha256":hashlib.sha256(scene_path.read_text(encoding="utf-8-sig").encode("utf-8")).hexdigest()},
            "counts":{"resources":len(entries),"sprite_groups":sum(e["form_count"]>0 for e in entries),
                      "forms":sum(e["form_count"] for e in entries),"scene_selector_entries":len(scene_entries),
                      "rendered_scene_entries":sum(e["reconstruction"]=="background_layers_reconstructed" for e in scene_entries)},
            "limitations":["Technical resource counts are not repaint task counts.",
                            "Names, identities, reuse and original-to-HD mappings require review.",
                            "Extraction-relative paths refer to a locally reconstructed pack, not tracked Git files."],
            "resources":entries,"scenes":scene_entries}


def check_index(index):
    if index.get("schema_version") != 1:
        raise ValueError("unsupported original index version")
    entries = index["resources"] + index["scenes"]
    if len({e["id"] for e in entries}) != len(entries):
        raise ValueError("duplicate original-resource ID")
    expected = {"resources":len(index["resources"]),
                "sprite_groups":sum(e["form_count"]>0 for e in index["resources"]),
                "forms":sum(e["form_count"] for e in index["resources"]),
                "scene_selector_entries":len(index["scenes"]),
                "rendered_scene_entries":sum(e["reconstruction"]=="background_layers_reconstructed" for e in index["scenes"])}
    if index["counts"] != expected:
        raise ValueError("original-resource counts are stale")


def library_readme(root, registry, index):
    kinds = {"character":"人物动画","map":"地图背景","terrain":"地形图集","portrait":"头像","concept":"参考稿"}
    lines = []
    total = 0
    for asset in registry["assets"]:
        path = root/asset["source"]
        total += path.stat().st_size
        relative = "../"+Path(asset["source"]).relative_to("art").as_posix()
        review = asset["review"]
        state = "参考用途" if asset["kind"] == "concept" else ("已验收" if review.get("visual")=="accepted" and review.get("integration")=="accepted" else "待视觉／接入验收")
        lines.append(f"| `{asset['id']}` | {kinds[asset['kind']]} | v{asset['revision']} | [源图]({relative}) | {state} |")
    c = index["counts"]
    return f"""# 光明力量 · 集中素材库

这是整个重制项目的素材管理入口。当前与游戏代码共用私有仓库，素材源文件、台账与制作规范集中在这里；其他 AI 或开发者以稳定 ID 和固定提交/版本接入。

## 入口

- [原八方向与边角目标准备](EIGHT-DIRECTION-MOVEMENT.md) · [原分数、目标调用与状态](eight-direction-movement.json)。6,400 个原入口用例，原分数、边角调整与目标辅助；原返回值不等于移动成功。
- [原普通移动准备与十点边界](NORMAL-MOVEMENT.md) · [原属性与对象检索、目标状态](normal-movement.json)。3,396 个原准备用例，十点属性与原对象检索连接执行；未推进连续位置插值。
- [原剧情音乐与音效](AUDIO-EVENTS.md) · [剧情参数、条件与地图候选](audio-events.json)。784 条原脚本指令，75 组原 VM 转发，保留静态地图候选；未渲染声音。
- [原初始化默认音色](AUDIO-DEFAULTS.md) · [两个默认描述用例](audio-defaults.json)。记录无 program 选择时的原 RAM 描述，保留转换差异；未渲染声音。
- [原音色与样本字节](AUDIO-SAMPLES.md) · [候选、拒绝与原始来源](audio-samples.json)。1,152 个原重定向用例，102 个 ROM 样本源；保留未解释候选，未渲染声音。
- [原序列前段与音色描述](AUDIO-SEQUENCES.md) · [逐次命令和来源](audio-sequences.json)。122 个头部的有界原程序前段、103 个 ROM 描述源；通道分配隔离，未渲染声音。
- [原驱动读取音频头部](AUDIO-HEADERS.md) · [轨道容量、优先级与原写入](audio-headers.json)。976 个原生用例，三块完整状态与原辅助函数；未推进序列或渲染声音。
- [原音频索引与选择路由](AUDIO-INDEX.md) · [原表、头部候选与原生调用记录](audio-index.json)。163 个 driver 候选项、122 个不同头部；未解码序列、音色、样本或实际播放。
- [原地图查询路线与动作写入](MAP-QUERY-ROUTES.md) · [六点、相邻、真实串联与动作字段](map-query-routes.json)。1,454 个原生用例；保留服务隔离和最终提交边界，不作完整移动规则。
- [原对象检索与地图素材关联](OBJECT-QUERIES.md) · [完整对象快照、查询与原写入](object-queries.json)。1,248 个用例，六个地图标识；正式名称及完整移动仍待查。
- [原 BG1 / BG10 图块交换](LAYER-EXCHANGE.md) · [源地图、原写入与状态转换](layer-exchange.json)。19 张地图、304 组直接交换，角色遮挡语义仍待查。
- [增量属性与单补丁变化](INCREMENTAL-ATTRIBUTES.md) · [227 个属性资源覆盖台账](incremental-attributes.json)。67 个增量源与 47 个独立单补丁状态；不推定通行或累计事件。
- [原地图属性与读取边界](MAP-ATTRIBUTES.md) · [平面、缓冲区与原返回矩阵证据](map-attributes.json)。91 个基础场景、166 个属性平面；角色通行、动态占用及层交换效果仍待查。

- [职业／类型与受控转职素材](CHARACTER-CLASSES.md) · [原描述、转换条件及前后图形](character-classes.json)。33 个初始化槽、39 个描述候选和 60 次原转换；测试等级注入与 UI 资格分开保存。

- [文本显示分发与行限](TEXT-DISPLAY.md) · [原对象写入和 UI 请求](text-display.json)。760 个原生用例；仅验证一次分发，后续状态与按钮行为待查。

- [文本格式化占位符](TEXT-FORMATTER.md) · [原输入、参数消费与输出](text-formatter.json)。129 个原生用例，含当前姓名读取、整数填充和名称查询；显示控制状态待查。

- [汉化文本池与字形候选](TEXT-POOL.md) · [原令牌、指针与展开证据](text-pool.json)。4,425 个池内字符串和 2,337 个字形候选；区外指针、控制语义及完整字库边界待查。

- [姓名与人物素材检索](CHARACTER-NAMES.md) · [逐槽关联](character-names.json) · [逐字视觉转录审核](name-transcriptions.json)。33 个初始化槽、58 个姓名字形已完成视觉转录；保留逐字原像素，尚未独立人工复核，未恢复完整 Unicode 表。

- [初始化姓名原字形](NAME-GLYPHS.md) · [字形地址、格式与原展开验证](name-glyphs.json)。已还原 33 个槽的姓名图片；完整字库范围与 Unicode 转录待查。

- [ROM 初始化角色与名称编码](INITIAL-CHARACTERS.md) · [33 个初始化槽的原数据与图形关联](initial-characters.json)。名称保留原字形令牌；Unicode 映射、队伍加入状态与成长变体待查。

- [常规战斗角色记录写入结构](REGULAR-RECORD-WRITER.md) · [字段来源与原写入证据](regular-record-writer.json)。身份编号和图形编号独立；已验证原写入函数，33 个初始化槽已进一步取得真实接口取值，运行时状态仍待提取。
- [原事件脚本的战斗演出记录](SCRIPT-BATTLES.md) · [逐指令、图形与动作路由证据](script-battles.json)。16 组演出参数由原构造代码生成；与受控字段组合区分保存，完整剧情执行及常规战斗生成器仍待查。
- [角色记录与动画组边界](BATTLE-RECORDS.md) · [受控记录关联](battle-records.json)。保留受控输入下的图形与动作表关系、无动画和越界情况；真实剧情配置与人物姓名仍待核对。
- [第二战斗入口与动作请求](BATTLE-ACTIONS.md) · [加载用例与动作表证据](battle-actions.json)。两个已查入口覆盖当前分类的 133 组战斗图形；动作含义与角色配对仍未确认。
- [战斗图形加载与编号 70 条件分支](BATTLE-GRAPHICS.md) · [逐用例原生选表证据](battle-graphics.json)。完整包中 `battle-graphics/index.html` 展示已验证的输入分支和原图；人物姓名、动作含义仍待核对。
- [人物编号、界面与素材覆盖台账](PEOPLE-UI.md) · [原生选择器与界面细类数据](people-ui.json)。完整整理包中打开 `people-ui/index.html` 核对加载编号与界面全部形态；姓名与字库映射尚待确认。
- [翻新素材权威台账](../asset-registry.json)：源文件、ID、版本、SHA-256、验收记录；不要再维护第二份翻新状态清单。
- [全游戏原始资源索引](original-index.json)：从现有解包结果导入的技术索引，用于后续分类、去重和身份关联。
- [原始素材分类报告](CLASSIFICATION.md) · [逐项分类数据](original-classification.json) · [可修订分类规则](classification-rules.json)。本地分类预览页为 `build/original-library/index.html`。
- [已提取图形整理审计](AUDIT.md) · [逐帧、动画、重复项与场景依赖](original-audit.json)。完整整理包查看页为 `build/original-library-organized/index.html`；含全部已提取形态与原始文件，不表示全游戏素材齐全。当前先整理原素材，暂停新增翻新图。
- [缺口调查](INVESTIGATION.md) · [原加载器验证证据](original-investigation.json)：35 个无 FORM 块已确认是独立图块背景；25 个增量入口展开为 67 个图层，加载与补丁复制机制已验证。[首批人物核对](SEMANTIC-REVIEW.md)与[标注数据](semantic-reviews.json)保留外观、朝向子集与 Demo 用途，未推定正式姓名。
- [增量地图事件关联](SCENE-EVENTS.md) · [脚本指令与路径](scene-events.json) · [地图状态与 Windows 接入约定](SCENE-STATES.md) · [状态数据](scene-states.json)。已记录脚本中的主图、槽号及坐标，组合预览保留触发条件待核对标记，不设为默认地图。
- [美术规格](../../game/data/art-spec.json) · [地图数据](../../game/data/maps) · [制作与验收标准](../../docs/art-pipeline/README.md) · [跨 AI 接入说明](../../docs/art-pipeline/HANDOFF.md)。
- [源图提示词](../hd-demo/prompts.md)；本地执行 `python tools/validate_art.py --require-generated --handoff build/art-handoff.zip` 生成交接包与离线查看页。

## 当前规模

已登记 {len(registry['assets'])} 个翻新/参考源素材条目，合计 **{total/1024/1024:.1f} MiB**。人物成品为 8 套、96 帧。

原始技术索引包含 **{c['resources']} 个资源块、{c['sprite_groups']} 个已渲染精灵组、{c['forms']} 张形态图**；场景选择器 {c['scene_selector_entries']} 项，其中 {c['rendered_scene_entries']} 项已重建静态背景。这些数量不是重绘任务数量，尚需确认复用、角色身份和使用位置。

当前登记的高清图只覆盖 Demo；全游戏原始图形已完成第一轮视觉类型与结构分类，角色身份、动作用途、复用关系及逐项原始到高清的关联仍待确认。以下表格由权威台账生成，源码位于 `tools/build_asset_library.py`。

| 稳定 ID | 类型 | 版本 | 文件 | 制作状态 |
|---|---|---|---|---|
{chr(10).join(lines)}

## 存放规则

| 内容 | 存放位置 | 版本管理方式 |
|---|---|---|
| 当前采用的高清源图、提示词 | `art/hd-demo/`、`art/portraits/` | 当前规模先用普通 Git，已有历史可追溯 |
| 台账、原始资源索引、规格、地图规则 | `art/`、`game/data/` | JSON 随代码提交并检查 |
| 原始解包图与完整浏览目录 | 本地 `out/rotdd-final/`，按既有工具重建 | 不重复提交几千张参考切片；如需共享，独立打包并固定版本 |
| 标准化切片与成品包 | 本地 `game/assets/demo/hd/`；Actions 构建交接 ZIP | 按源图和规格重建，验收后用 Release 归档长期交付版本 |
| PSD、大型工作稿、大量高清图迭代 | 素材增长后采用 Git LFS 或独立存储 | 配置相应上传和 CI 拉取流程后再启用 |
| 临时生成候选、缓存、用户存档 | 本地 `out/`、`build/` | 不加入权威素材库 |

GitHub Actions 的构建产物用于获取本次结果；长期交付应固定为 Release 和提交号。当前尚未为本素材库创建长期归档 Release，也尚未启用 Git LFS。

GitHub 普通 Git 文件大小限制、LFS 方案与使用量说明见 [大文件文档](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)、[LFS 计费说明](https://docs.github.com/en/billing/concepts/product-billing/git-lfs)。LFS 的存储和下载有配额/计费规则，扩容前先检查账户用量。

## 后续翻新的顺序

1. 在原始资源索引中确认对象身份、用途及共用关系，建立需要制作的资产条目。
2. 选定该批规格与参考，给每个任务固定 ID。以“头像一批”“某章共用地形一批”等明确批次推进。
3. 新图提交到任务分支；采用版本登记到台账，更新 revision 和哈希，保留提示词。
4. 通过自动规格检查，再做人工画面与地图边界验收；未验收的图维持 pending。
5. 验收后发布固定版本素材包。游戏或其他 AI 读取素材 ID、版本和地图 JSON 接入。

现在先保持集中管理；当素材规模、多人权限或发布节奏确实需要独立时，再把 `art/` 与协议迁到专用仓库，并保留 ID。

## 更新这个入口

```text
# 从现有完整解包包刷新技术索引和本页
python tools/build_asset_library.py --extracted out/rotdd-final
# 仅在翻新台账变化后刷新本页
python tools/build_asset_library.py
# CI 检查入口与台账是否同步
python tools/build_asset_library.py --check
# 刷新原始分类与可移植首帧预览包
python tools/investigate_original_gaps.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/classify_original_assets.py --src out/rotdd-final --out build/original-library
# 分类与源索引、规则同步检查
python tools/classify_original_assets.py --check
# 追踪事件指令并重建独立地图状态；完成后再刷新下方审计包
python tools/trace_scene_events.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/build_scene_states.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_people_ui.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_battle_graphics.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_battle_actions.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/link_battle_records.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_script_battles.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_regular_record_writer.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_initial_characters.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_name_glyphs.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/review_character_names.py --src out/rotdd-final
python tools/catalog_text_pool.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_text_formatter.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_text_display.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_character_classes.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_map_attributes.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_incremental_attributes.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_layer_exchange.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_object_queries.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_map_query_routes.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_audio_index.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_audio_headers.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_audio_sequences.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_audio_samples.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_audio_defaults.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/catalog_audio_events.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_normal_movement.py --rom rom/sf_rotdd.gba --src out/rotdd-final
python tools/trace_eight_direction_movement.py --rom rom/sf_rotdd.gba --src out/rotdd-final
# 整理全部已提取图形，保留原始文件并生成逐帧/动画查看包
python tools/audit_original_library.py --src out/rotdd-final --out build/original-library-organized
python tools/audit_original_library.py --check
python tools/investigate_original_gaps.py --check
python tools/trace_scene_events.py --check
python tools/build_scene_states.py --check
python tools/catalog_people_ui.py --check
python tools/trace_battle_graphics.py --check
python tools/trace_battle_actions.py --check
python tools/link_battle_records.py --check
python tools/trace_script_battles.py --check
python tools/trace_regular_record_writer.py --check
python tools/catalog_initial_characters.py --check
python tools/catalog_name_glyphs.py --check
python tools/review_character_names.py --check
python tools/catalog_text_pool.py --check
python tools/trace_text_formatter.py --check
python tools/trace_text_display.py --check
python tools/catalog_character_classes.py --check
python tools/catalog_map_attributes.py --check
python tools/catalog_incremental_attributes.py --check
python tools/catalog_layer_exchange.py --check
python tools/catalog_object_queries.py --check
python tools/trace_map_query_routes.py --check
python tools/catalog_audio_index.py --check
python tools/trace_audio_headers.py --check
python tools/trace_audio_sequences.py --check
python tools/catalog_audio_samples.py --check
python tools/trace_audio_defaults.py --check
python tools/catalog_audio_events.py --check
python tools/trace_normal_movement.py --check
python tools/trace_eight_direction_movement.py --check
```

本地完整原素材查看页：`out/rotdd-final/catalog.html`。索引内 `extraction_relative_*` 路径相对于该解包目录，并非仓库中已提交的图片链接。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--extracted",type=Path)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    directory = root/"art/library"
    directory.mkdir(parents=True,exist_ok=True)
    index_path = directory/"original-index.json"
    try:
        if args.extracted:
            if args.check:
                raise ValueError("--check cannot refresh extraction index")
            data = inventory(args.extracted)
            index_path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        index = read(index_path)
        check_index(index)
        result = library_readme(root,read(root/"art/asset-registry.json"),index)
        readme = directory/"README.md"
        if args.check:
            if readme.read_text(encoding="utf-8") != result:
                raise ValueError("library entrance is stale; run tools/build_asset_library.py")
        else:
            readme.write_text(result,encoding="utf-8")
    except (OSError,ValueError,KeyError) as error:
        print("ASSET_LIBRARY: FAILED: "+str(error))
        return 1
    print("ASSET_LIBRARY: PASSED; original index and HD registry share one entrance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
