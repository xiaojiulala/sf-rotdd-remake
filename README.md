# 光明力量 GBA → Windows 重制研究

**素材集中入口：[光明力量素材库](art/library/README.md)**。包含当前高清源图、权威台账、全游戏原始资源技术索引、制作标准与版本交付规则。

当前工作先整理原素材，暂停新增翻新图。[缺口调查](art/library/INVESTIGATION.md)已将 35 个无 FORM 的 CHAR 确认为独立背景，展开并验证 25 个增量入口的 67 个图层，加载与补丁复制机制已验证。[首批人物核对](art/library/SEMANTIC-REVIEW.md)记录六组 Demo 精灵的外观、形态朝向和借用用途，正式姓名未确认。打开 `build/original-library-organized/index.html` 可查看新增背景、全部精灵帧序及场景 001 的三组配对变体。

后续[事件脚本关联](art/library/SCENE-EVENTS.md)已记录 25 个增量入口的主图、槽号和坐标，生成 47 种独立[地图状态预览与接入数据](art/library/SCENE-STATES.md)。全部用真实基础布局执行原补丁函数核对；查看页可切换补丁前后及位置框。每个组合只应用一次补丁，未设为默认地图，剧情条件、累计补丁顺序和属性通行含义仍待验证。

当前 `game/` 是 Godot 4.3 第一章流程试玩：城堡探索、人物对话、键盘战斗与检查点存档。
默认运行 `game/scenes/chapter.tscn`；旧战棋场景仍由 `main.tscn` 承载。
目前默认使用日式 2D 全素材翻新版：城堡背景、八类人物、96 帧行走动画、头像、战斗地形及界面。原作地图作为重绘布局参考；对白、碰撞和战斗数据仍为演示编排，尚未完整还原原作第一章。
试玩路线、键位和构建方法见 [docs/chapter-demo.md](docs/chapter-demo.md)。

素材台账、地图边界协议、离线验收页和跨 AI 交接说明见 [素材制作标准](docs/art-pipeline/README.md)。当前样板登记 14 个源素材条目与两张地图规则；全游戏尚未完成素材清点。

## 已破解的素材格式

已定位并验证游戏自己的 LZSS 解压函数 `0x0800AF84`。
本地 ROM 提取结果：386 个压缩图形块、352 个未压缩图形块、281 个地图布局块、227 个属性块。
894 个压缩块全部与 ROM 原解压函数逐字节一致。
依据同一资源链中的 FORM / PART、ANIM / FRAM 和真实色板，还原了 703 组图形资源的 5903 张形态 PNG。
这里的形态包括动画可引用的图像及静态图，不能把 5903 全部解释为独立角色或完整动画。

```powershell
python -m pip install -r tools/requirements-reverse.txt
python tools/verify_rotdd.py rom/sf_rotdd.gba --out out/rotdd/verification.json
python tools/extract_rotdd.py rom/sf_rotdd.gba --out out/rotdd --render
python tools/assemble_rotdd.py rom/sf_rotdd.gba --out out/rotdd
python tools/verify_rotdd_timing.py rom/sf_rotdd.gba --out out/rotdd/animation-verification.json
python tools/build_rotdd_catalog.py --src out/rotdd
```

无需运行整个游戏或编译模拟器。`out/rotdd/preview/` 是总览图，
`resources/<ROM偏移>_<标签>/forms/` 包含透明 PNG 与统一画布的 `sheet.png`。
每组保存解压前后数据、原始色板及动画索引元数据；总清单在 `manifest.json`。
已按原作选择器的真实资源引用重组 91 个场景入口的背景，包括 BG0 / BG1 图层与 BG10 备选覆盖层。
不包含 NPC、战斗单位、事件、镜头和混合效果；25 个部分更新入口仍依赖前一场景。
动画时长已确认按精灵更新调用次数计数，并用原机器码验证循环、暂停和单次播放；每秒调用频率待核实。
正式资源名称仍待关联游戏数据，资料库中的候选分类会明确标注。
算法、证据和资源格式见 [docs/rotdd-resource-format.md](docs/rotdd-resource-format.md)。

## 素材资料库与日式 2D 样张

双击 `out/rotdd/catalog.html`，无需联网和启动服务器。
可按分类/名称/偏移搜索、查看单张形态及动画组、切换地图图层、修改名称并导出标注 JSON。
本地本轮结果位于 `out/rotdd-final/catalog.html`，含 795 项：703 组原始图形、91 个场景入口背景、1 张高清样张。
候选分类依据外观分组或尺寸，不等同于确认了角色身份。正式名称可在 `art/asset-labels.json` 中持续补齐。

用户选择日式 2D 手绘。第一张透明头像样张保存在 `art/portraits/0057DBF8-v1.png`，原生 1254×1254。
分辨率规范、原始参考和实际图片提示词见 [art/README.md](art/README.md)。
它是风格评审样张，尚未替换 Windows 战棋原型中的角色图形。
浏览器连接在当前环境中失败，因此本轮完成了脚本语法、资源路径和数据检查，未完成浏览器交互测试。

## 先解包，再翻新

1. 固定 ROM 版本与 SHA-256，建立可复现的二进制候选清单。
2. 定位资源加载/解压函数和资源表，确认图块、色板、地图、角色拼图、动画帧。
3. 建立素材清单：资源 ID、来源偏移、尺寸、透明色、帧顺序、锚点、分类。
4. 先在 Windows 原型中用原始素材复现一个可检查的小场景。
5. 用确认后的角色图、头像和场景作为图片生成/编辑的参考，统一风格，逐批替换。

图片生成可以用于重绘和设计。现有 Real-ESRGAN 是放大工具，两者用途不同。
动画重绘还要检查逐帧一致性、动作时序、透明边缘和脚底锚点；生成出的图片不能直接视为完整可用的动画。
ROM 中也可能含未压缩素材，因此不要求所有资源都经过解压。

## 本地建立 ROM 清单

基础扫描与二进制解包仅使用 Python 标准库，默认不渲染图片。

```powershell
python -m unittest discover -s tests -v
python tools/rom_inventory.py rom/sf_rotdd.gba --out out/inventory
```

输出包含：

- `manifest.json`：ROM 指纹、文件头检查、候选偏移、解压长度、SHA-256、对齐指针引用和拒绝原因。
- `blocks/*.bin`：保留所有成功解码结果，不按颜色数量或压缩率丢弃。
- `report.md`：统计与解释。

所有结果均标记为 `candidate_unverified`。可解码和存在指针引用，都不能单独证明这是游戏使用的素材。
只检测 GBA BIOS LZ77 (`0x10`)、RLE (`0x30`)、Huffman 4/8 位 (`0x24/0x28`)，没有破解自定义压缩。
不会猜测调色板，也不会自动把数据认定为图像。

完整逐字节扫描及灰度预览：

```powershell
python -m pip install -r tools/requirements.txt
python tools/rom_inventory.py rom/sf_rotdd.gba --out out/inventory-byte --alignment 1 --time-budget 300 --preview-limit 80
```

默认扫描输出尺寸为 32～262144 字节；`--min-size`、`--max-size` 可调整，支持 `0x` 十六进制。
逐字节模式还包含不满足 BIOS 地址对齐要求的候选，需要额外验证。
达到时间预算会保存部分清单并返回失败码，避免把不完整扫描视为成功。
请为每次扫描选用新的输出目录，工具拒绝覆盖已存在的清单。

原有 `tools/extract.py` 保留为粗略的图块浏览工具。它的邻近调色板是猜测，不能用于确认素材的真实颜色。
`tools/mgba_dump.lua` 和 `tools/vram_render.py` 提供运行时素材观察，自动按键覆盖到的画面不能代表全部资源。

## GitHub Actions

- **rom-inventory**：手动运行，校验解码器后，从现有 `rom` release 获取 `sf_rotdd.gba`，生成二进制清单和预览，下载 `rom-inventory` artifact 即可检查。无需本地编译模拟器。
- **extract-rotdd**：手动运行，解压验证后导出彩色素材，按 ROM 选择器重组场景，验证动画计数并生成离线资料库。下载 `rotdd-previews` 或 `rotdd-assets-and-verification`；后者解压后双击 `catalog.html`。
- **build-game**：准备试玩素材、运行 Godot 键盘流程集成测试，在云端导出 Windows 可执行文件，下载 `sf_tactics_demo_windows`。失败诊断保存在 `windows-build-logs`。
- **extract-assets**：保留现有模拟器采集和放大流程，适合辅助观察。

`rom-inventory` 复用现有提取流程的 release 来源，没有上传本地 ROM。
如果该 release 或同名附件不存在，下载步骤会失败。修改工作流需要先将本地代码提交到 GitHub。
已验证本地自定义解码、ROM 机器码比对与图形重组；未触发远端 Actions，也未验证新的 Windows 导出。

本轮调查记录见 [docs/rom-investigation.md](docs/rom-investigation.md)。
