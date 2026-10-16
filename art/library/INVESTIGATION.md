# 原素材缺口调查

原先未解释的 35 个 CHAR 已确认是独立图块背景：2 个 4bpp、33 个 8bpp，均有自己的 PAL 和 BG0/MAPS，没有人物 FORM 是正常结构。

后续事件关联与坐标已整理至 [SCENE-EVENTS.md](SCENE-EVENTS.md)，对应预览和 Windows 接入约定见 [SCENE-STATES.md](SCENE-STATES.md)。下文保留加载机制调查，运行时触发条件仍待验证。
执行原 ROM 的加载函数，逐字节核对布局，并捕获实际图块上传、清零尾块和背景颜色模式；分配器、释放和 DMA 排队接口由隔离桩代替。不是完整硬件或实际游戏画面验证。
预览使用各资源自带 PAL。常规 8bpp 加载器上传前 160 色，4bpp 上传第 10 色板组；光芒背景 0069C9E8 的调用方随后通过 0x080206C0 上传全部 256 色，该调用也已执行核对。计入已确认的后续调用后，仍依赖未上传颜色的背景为 0 个。预览仍不是实际游戏截图。

## 增量入口

25 个入口共 67 个图层的布局和属性已展开，并与原加载器的 RAM 结果逐字节比对。

加载函数把 BG0/BG1 数据放入辅助上下文（主对象 +0xC68）的第一个空闲缓冲槽，每层最多三槽；此时尚未修改主地图（上下文 +0xB48）。槽位记录以空上下文执行为基准，实际槽位受已有状态影响。
后续 0x0801E418 才把选定槽位逐行复制进主地图：r1=槽号，r2/r3=目标图块 X/Y。已对所有 25 个入口的全部槽位进行 45 次隔离执行，在合成 96×96 主地图的 (2,4) 位置，布局和打包属性的整个目标缓冲区与独立矩形模型一致，区域外字节保持不变。这是验证调用参数，不是恢复真实剧情坐标。
属性按两个图块一字节复制，本轮验证偶数 X 与偶数补丁宽度；尚未验证奇数对齐。原复制函数未观察到边界裁切，Windows 接入应先检查坐标、尺寸、槽号和属性对齐，越界不得直接拷贝。
这些入口没有加载新的 CHRB 图块库和色板。真实主地图、事件中的槽号和放置坐标仍须追踪调用方，不能按场景编号相邻来认定。尚未输出猜测的整图。

## 新发现的预览限制

1 个基础场景入口包含重复的 BG0/BG1 缓冲组。旧预览按同名文件保存时只保留最后一组；该组合不能认作已确认的默认状态。本轮逐缓冲槽保存图层，并提供同槽配对预览；运行时如何选择仍待确认。

## 背景清单

| 稳定 ID | 色深 | 图块库/背景表位置 |
|---|---:|---|
| `rom.resource.00321DF4.CHAR` | 4 | 独立调用 |
| `rom.resource.0032A2E0.CHAR` | 8 | 独立调用 |
| `rom.resource.0033549C.CHAR` | 8 | [1] |
| `rom.resource.0033AF74.CHAR` | 8 | [2] |
| `rom.resource.0033E8C4.CHAR` | 8 | [3] |
| `rom.resource.00343EB4.CHAR` | 8 | [4] |
| `rom.resource.00347780.CHAR` | 8 | [5] |
| `rom.resource.0034CDB4.CHAR` | 8 | [6] |
| `rom.resource.003533DC.CHAR` | 8 | [7] |
| `rom.resource.00359A44.CHAR` | 8 | [8] |
| `rom.resource.0036002C.CHAR` | 8 | [9] |
| `rom.resource.00365594.CHAR` | 8 | [10] |
| `rom.resource.0036B9B0.CHAR` | 8 | [11] |
| `rom.resource.0036FABC.CHAR` | 8 | [12] |
| `rom.resource.0037475C.CHAR` | 8 | [13] |
| `rom.resource.00376C08.CHAR` | 8 | [14] |
| `rom.resource.0037C2FC.CHAR` | 8 | [15] |
| `rom.resource.00382234.CHAR` | 8 | [16] |
| `rom.resource.0038792C.CHAR` | 8 | [17] |
| `rom.resource.0038DF54.CHAR` | 8 | [18] |
| `rom.resource.00393BB4.CHAR` | 8 | [19] |
| `rom.resource.00399E14.CHAR` | 8 | [20] |
| `rom.resource.0039FF98.CHAR` | 8 | [21] |
| `rom.resource.003A65C0.CHAR` | 8 | [22] |
| `rom.resource.003ACC28.CHAR` | 8 | [23] |
| `rom.resource.003B2F80.CHAR` | 8 | [24] |
| `rom.resource.003B8004.CHAR` | 8 | [25] |
| `rom.resource.0069C9E8.CHAR` | 8 | 独立调用 |
| `rom.resource.006B6F34.CHAR` | 8 | 独立调用 |
| `rom.resource.006BC668.CHAR` | 8 | 独立调用 |
| `rom.resource.006C26D0.CHAR` | 8 | 独立调用 |
| `rom.resource.006C7FD0.CHAR` | 4 | 独立调用 |
| `rom.resource.006CF900.CHAR` | 8 | 独立调用 |
| `rom.resource.006D36FC.CHAR` | 8 | 独立调用 |
| `rom.resource.006D5050.CHAR` | 8 | 独立调用 |

## 增量清单

| 场景 ID | 图层与尺寸（图块） |
|---|---|
| `rom.scene.002` | BG0[0] 8×8 |
| `rom.scene.010` | BG0[0] 8×12 |
| `rom.scene.013` | BG0[0] 14×14, BG0[1] 14×14, BG0[2] 14×14 |
| `rom.scene.015` | BG0[0] 4×4, BG1[0] 4×4 |
| `rom.scene.019` | BG0[0] 32×32, BG1[0] 32×32 |
| `rom.scene.020` | BG0[0] 12×10, BG1[0] 12×10 |
| `rom.scene.026` | BG0[0] 14×15, BG0[1] 14×15 |
| `rom.scene.029` | BG0[0] 20×16, BG0[1] 20×16, BG0[2] 20×16, BG1[0] 20×16, BG1[1] 20×16, BG1[2] 20×16 |
| `rom.scene.034` | BG0[0] 12×12, BG0[1] 12×12 |
| `rom.scene.045` | BG0[0] 12×6 |
| `rom.scene.048` | BG0[0] 40×48, BG0[1] 40×48, BG0[2] 40×48, BG1[0] 40×48, BG1[1] 40×48, BG1[2] 40×48 |
| `rom.scene.050` | BG0[0] 8×8, BG1[0] 8×8 |
| `rom.scene.054` | BG0[0] 56×56, BG0[1] 56×56, BG0[2] 56×56, BG1[0] 56×56, BG1[1] 56×56, BG1[2] 56×56 |
| `rom.scene.061` | BG0[0] 16×16, BG1[0] 16×16 |
| `rom.scene.066` | BG0[0] 8×8 |
| `rom.scene.068` | BG0[0] 8×8, BG0[1] 8×8 |
| `rom.scene.075` | BG0[0] 16×16, BG0[1] 16×16, BG0[2] 16×16 |
| `rom.scene.078` | BG0[0] 8×8, BG0[1] 8×8, BG0[2] 8×8 |
| `rom.scene.080` | BG0[0] 12×12, BG1[0] 12×12, BG0[1] 12×12, BG1[1] 12×12 |
| `rom.scene.082` | BG0[0] 8×8, BG1[0] 8×8 |
| `rom.scene.083` | BG0[0] 16×16, BG1[0] 16×16, BG0[1] 16×16, BG1[1] 16×16, BG0[2] 16×16, BG1[2] 16×16 |
| `rom.scene.086` | BG0[0] 8×8 |
| `rom.scene.089` | BG0[0] 12×12, BG0[1] 12×12, BG0[2] 12×12 |
| `rom.scene.091` | BG0[0] 32×48, BG1[0] 32×48 |
| `rom.scene.100` | BG0[0] 16×16, BG1[0] 16×16 |

机器可读证据：[original-investigation.json](original-investigation.json)。图片与布局在整理包的 `investigation/` 下。
