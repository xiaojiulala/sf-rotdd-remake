# 已提取原始图形 · 整理审计

本报告整理已提取文件，不代表全游戏素材已齐全。此阶段暂停新增翻新素材。

## 已核对

- 1246 个资源块：decoded.bin 的 SHA-256 与原清单逐个一致。
- 703 组精灵、5903 张形态 PNG：文件存在、尺寸和动画引用已核对。
- 2021 个动画组、7272 个帧序项：保留原始帧号、时长计数、XY 字段；未猜测动作名称和方向。
- 91 个基础背景条目、25 个增量更新入口、1 个无基础加载入口：分别记录依赖。

## 仅按完全一致记录重复

- 5903 张形态图中，严格 RGBA 像素与画布尺寸一致的唯一图像为 5666 张；重复实例 237 张。
- 91 个背景条目对应 85 张严格像素不同的静态组合图。
- 相同成品帧序与原始动画字段的精灵组重复集合：0 组。
- 没有删除、合并或更改任何原始资源；像素相同也不证明身份、逻辑或运行时用途相同。
- decoded_payloads 仅表示同标签解码字节一致；不同色板和 FORM/PART/动画仍可能导致不同图像。
- 所有重复集合保留在 [original-audit.json](original-audit.json)，可逐项追溯。

## 待处理与范围边界

1. 35 个图形块已有解码字节，但缺少可解析的精灵形态元数据；先确认类型，不能称为全部解压失败。
2. 增量更新场景需追踪前序状态；本轮不猜测其对应的完整地图或前驱。
3. 无基础加载入口不等于空白场景，可能沿用既有画面。
4. 人物身份、动作用途、朝向、运行时场景关联均未确认。已记录的地图依赖仅来自场景加载器。
5. 动画时长保留原始计数；预览速率与循环只是查看方式，不作为原版秒数和播放规则。
6. 音乐、音效、文本、对白与事件脚本未在这次图形审计中清点。
7. 未被已解析动画组引用的形态图 140 张，透明空帧 113 张，均保留。

## 下一轮工作

优先确认无 FORM 图形块的实际类型；追踪增量场景前序；对人物及动作分批做名称／用途核对。复用关系只在证据充分时确认。

## 未解释图形块

| 资源 | 解码大小 | 已知原因 |
|---|---:|---|
| `rom.resource.00321DF4.CHAR` | 32704 | sprite palette without forms / truncated colors |
| `rom.resource.0032A2E0.CHAR` | 13440 | sprite palette without forms / truncated colors |
| `rom.resource.0033549C.CHAR` | 21760 | sprite palette without forms / truncated colors |
| `rom.resource.0033AF74.CHAR` | 13440 | sprite palette without forms / truncated colors |
| `rom.resource.0033E8C4.CHAR` | 20544 | sprite palette without forms / truncated colors |
| `rom.resource.00343EB4.CHAR` | 13312 | sprite palette without forms / truncated colors |
| `rom.resource.00347780.CHAR` | 20608 | sprite palette without forms / truncated colors |
| `rom.resource.0034CDB4.CHAR` | 24576 | sprite palette without forms / truncated colors |
| `rom.resource.003533DC.CHAR` | 24640 | sprite palette without forms / truncated colors |
| `rom.resource.00359A44.CHAR` | 24512 | sprite palette without forms / truncated colors |
| `rom.resource.0036002C.CHAR` | 20416 | sprite palette without forms / truncated colors |
| `rom.resource.00365594.CHAR` | 24064 | sprite palette without forms / truncated colors |
| `rom.resource.0036B9B0.CHAR` | 15360 | sprite palette without forms / truncated colors |
| `rom.resource.0036FABC.CHAR` | 18240 | sprite palette without forms / truncated colors |
| `rom.resource.0037475C.CHAR` | 8320 | sprite palette without forms / truncated colors |
| `rom.resource.00376C08.CHAR` | 20800 | sprite palette without forms / truncated colors |
| `rom.resource.0037C2FC.CHAR` | 22848 | sprite palette without forms / truncated colors |
| `rom.resource.00382234.CHAR` | 20800 | sprite palette without forms / truncated colors |
| `rom.resource.0038792C.CHAR` | 24576 | sprite palette without forms / truncated colors |
| `rom.resource.0038DF54.CHAR` | 22144 | sprite palette without forms / truncated colors |
| `rom.resource.00393BB4.CHAR` | 23616 | sprite palette without forms / truncated colors |
| `rom.resource.00399E14.CHAR` | 23424 | sprite palette without forms / truncated colors |
| `rom.resource.0039FF98.CHAR` | 24576 | sprite palette without forms / truncated colors |
| `rom.resource.003A65C0.CHAR` | 24640 | sprite palette without forms / truncated colors |
| `rom.resource.003ACC28.CHAR` | 23872 | sprite palette without forms / truncated colors |
| `rom.resource.003B2F80.CHAR` | 19200 | sprite palette without forms / truncated colors |
| `rom.resource.003B8004.CHAR` | 21120 | sprite palette without forms / truncated colors |
| `rom.resource.0069C9E8.CHAR` | 29312 | sprite palette without forms / truncated colors |
| `rom.resource.006B6F34.CHAR` | 20864 | sprite palette without forms / truncated colors |
| `rom.resource.006BC668.CHAR` | 23168 | sprite palette without forms / truncated colors |
| `rom.resource.006C26D0.CHAR` | 21312 | sprite palette without forms / truncated colors |
| `rom.resource.006C7FD0.CHAR` | 29888 | sprite palette without forms / truncated colors |
| `rom.resource.006CF900.CHAR` | 14592 | sprite palette without forms / truncated colors |
| `rom.resource.006D36FC.CHAR` | 5504 | sprite palette without forms / truncated colors |
| `rom.resource.006D5050.CHAR` | 10496 | sprite palette without forms / truncated colors |

## 需前序状态的场景

`rom.scene.002`, `rom.scene.010`, `rom.scene.013`, `rom.scene.015`, `rom.scene.019`, `rom.scene.020`, `rom.scene.026`, `rom.scene.029`, `rom.scene.034`, `rom.scene.045`, `rom.scene.048`, `rom.scene.050`, `rom.scene.054`, `rom.scene.061`, `rom.scene.066`, `rom.scene.068`, `rom.scene.075`, `rom.scene.078`, `rom.scene.080`, `rom.scene.082`, `rom.scene.083`, `rom.scene.086`, `rom.scene.089`, `rom.scene.091`, `rom.scene.100`
