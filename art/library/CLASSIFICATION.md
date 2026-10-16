# 原始素材分类 · 第一轮

本轮完成视觉类型与底层结构分类，角色身份、动作含义和章节用途仍待核对。

| 类别 | 条目 | 精灵组 | 形态帧 | 有预览 |
|---|---:|---:|---:|---:|
| 地图人物／生物 | 177 | 177 | 2199 | 177 |
| 战斗人物／生物 | 133 | 133 | 1612 | 133 |
| 人物头像 | 60 | 60 | 181 | 60 |
| 武器独立图形 | 81 | 81 | 984 | 81 |
| 道具／装备图标 | 68 | 68 | 69 | 68 |
| 卡牌插画 | 55 | 55 | 55 | 55 |
| 地图缩略图／示意图 | 28 | 28 | 28 | 28 |
| 战斗地面 | 9 | 9 | 9 | 9 |
| 地图物件／装饰 | 13 | 13 | 59 | 13 |
| 效果／召唤图形 | 55 | 55 | 469 | 55 |
| 界面／标识 | 17 | 17 | 202 | 17 |
| 剧情插画候选 | 1 | 1 | 8 | 1 |
| 其他／特殊图形待确认 | 6 | 6 | 28 | 6 |
| 地图布局数据 | 281 | 0 | 0 | 0 |
| 地图属性数据（含义待确认） | 227 | 0 | 0 | 0 |
| 未解释图形块 | 35 | 0 | 0 | 0 |
| 重建地图背景 | 91 | 0 | 0 | 91 |
| 场景增量更新 | 25 | 0 | 0 | 0 |
| 未加载基础背景的场景入口 | 1 | 0 | 0 | 0 |
| 场景引用图块库 | 36 | 0 | 0 | 0 |
| 场景引用色板 | 83 | 0 | 0 | 0 |

## 怎样使用

- [分类数据](original-classification.json)保留稳定 ID、分类依据、源偏移、帧数和原包位置；[规则](classification-rules.json)可供后续修正。
- `structural`：格式或场景加载关系可确认；不代表 MAPS/ATTS 已解释出通行规则。
- `first_frame_review`：总览中对单个首帧做过类型观察；身份和完整动画未确认。
- `visual_range_review`：基于总览观察的资源区间初分；不能当作每个动作都已验收。
- `unresolved`：保留待确认，避免凭图像尺寸硬判。
- 独立预览包包含 703 组精灵首帧和 91 张重建背景；场景增量更新及数据块没有伪造预览。
- 场景引用图块库、色板另列为依赖条目，不混入原来 1246 个资源块，也不直接换算成重绘任务。

## 待确认条目

以下条目尚未归入明确的视觉用途，后续应优先检查：

- `rom.resource.001F791C.CHAR`：001F791C_CHAR（13 帧；no_reviewed_rule）
- `rom.resource.00321DF4.CHAR`：00321DF4_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0032A2E0.CHAR`：0032A2E0_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0033549C.CHAR`：0033549C_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0033AF74.CHAR`：0033AF74_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0033E8C4.CHAR`：0033E8C4_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00343EB4.CHAR`：00343EB4_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00347780.CHAR`：00347780_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0034CDB4.CHAR`：0034CDB4_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.003533DC.CHAR`：003533DC_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00359A44.CHAR`：00359A44_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0036002C.CHAR`：0036002C_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00365594.CHAR`：00365594_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0036B9B0.CHAR`：0036B9B0_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0036FABC.CHAR`：0036FABC_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0037475C.CHAR`：0037475C_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00376C08.CHAR`：00376C08_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0037C2FC.CHAR`：0037C2FC_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00382234.CHAR`：00382234_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0038792C.CHAR`：0038792C_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0038DF54.CHAR`：0038DF54_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00393BB4.CHAR`：00393BB4_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.00399E14.CHAR`：00399E14_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0039FF98.CHAR`：0039FF98_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.003A65C0.CHAR`：003A65C0_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.003ACC28.CHAR`：003ACC28_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.003B2F80.CHAR`：003B2F80_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.003B8004.CHAR`：003B8004_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.0069C9E8.CHAR`：0069C9E8_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006B6F34.CHAR`：006B6F34_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006BC668.CHAR`：006BC668_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006C26D0.CHAR`：006C26D0_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006C7FD0.CHAR`：006C7FD0_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006CF900.CHAR`：006CF900_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006D36FC.CHAR`：006D36FC_CHAR（0 帧；no_decoded_sprite_forms）
- `rom.resource.006D5050.CHAR`：006D5050_CHAR（0 帧；no_decoded_sprite_forms）

分类不是去重：颜色、职业、动作或共用关系可能跨多个资源组；本轮没有把相似外观擅自合并。
