# 高清日式 2D 试玩素材 v1

使用内置 `image_gen` 生成；角色、头像请求真实透明背景。源图全部保存在此目录，提示词见 [prompts.md](prompts.md)。没有调用付费 CLI 或在运行时请求图片接口。

- `castle-interior.png`、`castle-exterior.png`：根据已提取地图重绘的室内剖面与室外屋顶版本；保持 960×704 的逻辑世界坐标，运行时平滑采样。
- `hero/knight/archer/mentor/guard/enemy/dwarf/dark_knight-sheet.png`：八类人物，每类四朝向、每朝向站立与两帧行走，共 96 帧。骑士、守卫、哥布林、矮人、暗黑骑士分别绘制。
- `portraits.png`：长者、骑士伙伴、守卫的三列头像。主角沿用 `../portraits/0057DBF8-v1.png`；对白按发言者切换。
- `terrain-atlas.png`：三列两行：草地、森林、丘陵、水域、山地、草地变体。战场由 `game/data/maps/south-road-demo.json` 装配，保证地形与规则一致。
- `battle-ground.png`：整幅战场概念稿，仅作画风参考；生成图的地形坐标有偏差，因此没有作为最终可玩战场使用。

`game/tests/prepare_hd_assets.gd` 负责确定性切片、透明边界检测、等比缩放和脚底对齐，生成 256×256 帧，脚底基准 y=244。它不创造动作，只装配生成图中的动作。生成包在 `game/assets/demo/hd/`，不提交 Git；CI 每次由这里的源图重建。

画风为细描线、柔和水粉阴影、日式幻想角色、偏暖石材与草木配色。界面用 Godot 原生控件统一为深青蓝、象牙白和金色描边。

这是全画面翻新的第一版：AI 帧间衣褶与细节仍可能变化，正式制作可继续做人工统一。骑士经过第二次重绘，已改为与主角接近的紧凑头身比例。角色造型是本段试玩的重绘设定，身份映射及对白、碰撞、战斗数值仍为演示编排。

本地准备顺序：先运行 `tools/prepare_demo_assets.py`，再用 Godot 4.3 执行 `--headless --path game --script res://tests/prepare_hd_assets.gd`，然后导入项目。构建和运行无需图片服务或 API Key。

标准化生产与验收入口为 [素材台账](../asset-registry.json) 和 [制作标准](../../docs/art-pipeline/README.md)。技术规格通过不代表地图轮廓或动画细节已人工验收。
