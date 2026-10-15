# 给后续开发者／AI 的接入说明

你接手的是当前城堡探索和南侧道路战斗的美术/地图样板，不是完整游戏工程还原成果。源图已制作，视觉验收和部分地图边界尚未完成；不要把技术通过改写成全项目完成。

完整工程在 [codex/art-contracts-demo-20261015 分支](https://github.com/xiaojiulala/sf-rotdd-remake/tree/codex/art-contracts-demo-20261015)，不要只检出尚未合并这些工作的旧 main 分支。

## 先读取的文件

1. `game/data/art-spec.json`：坐标语义、人物图集、锚点、帧时长和显示规格。
2. `art/asset-registry.json`：稳定 ID、版本、源文件、哈希、视觉/接入记录。
3. `game/data/maps/castle-demo.json`：世界大小、通行、显式阻挡、NPC、室内范围、入口事件和待核对的门口参考框。
4. `game/data/maps/south-road-demo.json`：战场格子、地形规则、人物绑定、单位开局参数。
5. `handoff-manifest.json`：交接包的成品入口。它列出角色的 12 个标准帧、地图背景和逻辑数据路径。

## 如何使用美术

成品图片位于 `game/assets/demo/hd/`。按 `down/up/left/right` 四行、每行三帧读取；站立用该方向第一帧，走动按 0.12 秒循环。探索人物绘制位置公式：`脚底世界位置 - 锚点 × exploration_world_scale`。源图与成品都保留，后续可按同一标准再导入其他引擎。

地图图像映射到 `world_size`，不要用图片实际宽高取代世界坐标。碰撞以 JSON 为准；NPC 占格额外阻挡。画面上有门不等于有触发器，触发器也不等于传送落点。当前入口触发是进入南侧试玩战斗；当前适配器只处理这段 Demo 的事件类型。

当前人物身份是试玩重绘设定，尚未确认 ROM 的角色 ID；不要把临时绑定扩展成原版角色数据库。原有探索流程和对白仍在完整项目代码内，美术交接包不包含完整可运行游戏或 ROM。

## 保持兼容

- 修改通行规则、NPC 或战场时编辑 JSON，不再在角色控制代码中另写一份地图。
- 不改稳定 ID；换素材增加 revision、更新 SHA-256 并重建成品。
- 遵守矩形右下边界不包含的约定，避免多算一格。
- 仅显示缩放不能解决画风和锚点问题。不要各自拉伸不同动画帧。
- `game/assets/demo/pack.json` 是 Godot 内部生成缓存，带有旧资源信息；跨引擎接入优先读取 `handoff-manifest.json` 与两个地图 JSON。
- 不要直接采用 `art/hd-demo/battle-ground.png` 概念稿。最终战场为 `game/assets/demo/hd/battle-ground.png`，由权威地形数据重新装配。

## 验证与尚未完成项

解压到普通目录后打开 `review/index.html`，可切换城堡内外、显示规则和网格、查看源图与验收状态。无需服务端、联网或图片 API。

安装 Pillow 后可运行 `python tools/validate_art.py --require-generated` 检查交接文件。`SHA256SUMS.txt` 记录打包内容的哈希；若你修改了源图，应更新台账并重新交付，不能沿用旧哈希。

待做：核对城堡墙体与通道轮廓；补逐物件前景遮挡；人工检查动画的体型、衣褶与装备连续性；确认原版资源身份；清点全游戏其他章节。若迁移引擎，再验证触发、寻路、存档位置与脚底排序。**现有检查证明规格和关键路线可达，不证明人物绝不会穿过绘画中的墙。**
