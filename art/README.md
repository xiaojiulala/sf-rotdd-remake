# PC 日式 2D 素材方向

用户选择：保留日式 2D，提升素材分辨率。当前先用头像验证重绘风格。
`portraits/0057DBF8-v1.png` 是使用内置 imagegen 图片工具生成的样张，原生 1254×1254，RGBA 透明背景。
参考来自 ROM `0x0057DBF8` 的第一张头像形态；这是风格样张，尚未替换全部角色素材。

## 分辨率基准

先以 1920×1080 窗口作为设计基准，并允许窗口缩放。画布分辨率与每张图片分辨率分开管理。

| 类型 | 1080p 中预计显示尺寸 | 建议生产母版 | 约束 |
| --- | --- | --- | --- |
| 对话头像 | 高约 240～320 px | 高约 1024 px，保留透明安全边距 | 保留角色特征、表情和朝向 |
| 地图角色 | 高约 72～128 px | 每帧高约 256 px | 每组共用画布、脚底锚点、原帧序 |
| 战斗角色 | 高约 250～500 px | 每帧高约 1024 px，按角色调整 | 保持动作轮廓与命中时机 |
| 地图图块 | 原 8 px 图块可映射为 32 px | 以最终拼接网格确定 | 所有同类图块统一倍率、边缘连续 |
| UI 图标 | 32～64 px | 128～256 px | 优先可读性和清晰轮廓 |

这些是制作起点，需结合实际 UI 和地图镜头检查。不能把一张完整地图强行拉伸到 1080p，
也不能把不同角色的每一帧独立裁边或采用不同倍率。
保存原始像素素材用于参考，重绘输出单独存放，避免覆盖来源。
运行时纹理可按显示尺寸导出较小版本；大母版用于后续调整，不要求全部以母版尺寸驻留显存。

## 本次实际提示词

内置图片工具；参考图是 `out/rotdd-final/resources/0057DBF8_CHAS/forms/form_0000.png`。

```text
Use case: style-transfer. Asset type: a high-resolution Japanese 2D hand-painted RPG dialogue portrait for the Windows remake of Shining Force Resurrection of the Dark Dragon. The supplied image is the exact original portrait reference / edit target. Redraw this ONE character in crisp fine-lined Japanese fantasy RPG illustration with subtle cel shading and painted gradients, at high resolution, suitable for a portrait displayed about 240-320 pixels tall on a 1920x1080 game UI. Preserve character identity, the same three-quarter facing direction, youthful determined face, brown spiky hair, green forehead band, blue scarf / cape and visible clothing colors, the original head-and-shoulders composition and recognizable silhouette. Keep the entire head and shoulder portrait within the canvas with a small transparent safety margin. Preserve the original fantasy design, no extra armor, weapons, jewelry, characters or scenery. Clean detailed eyes, natural anatomy, coherent clean ink outlines. Single finished game asset, genuine transparent alpha background, no text, no watermark, no comparison grid, no decorative frame. This is a style and resolution pilot, not an animation sheet. Aim for approximately 1024x1024 source canvas with transparent space around the portrait; do not merely blur or enlarge the pixels.
```

工具实际输出的尺寸为 1254×1254，以文件检查结果为准。后续最终版需检查画布安全边距，
并将表情、线条粗细、色彩和所有角色的头像显示比例统一。
