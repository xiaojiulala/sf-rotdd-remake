# 地图增量布局的事件脚本关联

从 ROM 0x003BD820 的 FileSize/LabelNum 明文事件文件提取：300676 字节、1613 个标签。发现 45 条辅助布局加载指令和 73 条补丁放置指令。

25 个增量入口找到了主地图与坐标的脚本路径上下文。原 VM 分派及参数转发完成 163 组隔离核对；仍有 3 条放置指令的完整上下文未串通。

33=异步更换主地图，36=装入辅助布局，37=按槽号和图块坐标应用，38=清理辅助布局。原始数值、字节偏移、标签、条件和路径证据全部保留。
脚本路径关联不等于实际游戏运行验证：条件可满足性尚未求解；注册回调上下文仅是候选，不能直接自动用作默认状态。下表为单个辅助资源可解释的组合，非默认地图列表。

| 主地图 | 增量入口 | 槽号 | X,Y（图块） | 证据 | 脚本行 |
|---:|---:|---:|---|---|---:|
| 99 | 100 | 0 | 14, 28 | script_control_flow_witness | 1287 |
| 8 | 10 | 0 | 66, 78 | registration_context_candidate | 5966 |
| 9 | 10 | 0 | 66, 78 | registration_context_candidate | 5966 |
| 9 | 10 | 0 | 66, 78 | registration_context_candidate | 6154 |
| 25 | 26 | 0 | 74, 74 | script_control_flow_witness | 6696 |
| 44 | 45 | 0 | 104, 26 | script_control_flow_witness | 8351 |
| 47 | 48 | 2 | 12, 72 | script_control_flow_witness | 8661 |
| 53 | 54 | 1 | 28, 28 | script_control_flow_witness | 9324 |
| 53 | 54 | 2 | 28, 28 | script_control_flow_witness | 9326 |
| 65 | 66 | 0 | 32, 88 | script_control_flow_witness | 10053 |
| 77 | 78 | 2 | 72, 42 | script_control_flow_witness | 10890 |
| 77 | 78 | 0 | 42, 86 | script_control_flow_witness | 10891 |
| 88 | 89 | 0 | 44, 4 | script_control_flow_witness | 11416 |
| 88 | 89 | 0 | 44, 4 | registration_context_candidate | 11416 |
| 88 | 89 | 1 | 44, 4 | script_control_flow_witness | 11418 |
| 88 | 89 | 1 | 44, 4 | registration_context_candidate | 11418 |
| 88 | 89 | 2 | 44, 4 | script_control_flow_witness | 11420 |
| 88 | 89 | 2 | 44, 4 | registration_context_candidate | 11420 |
| 92 | 91 | 0 | 30, 6 | script_control_flow_witness | 11634 |
| 92 | 91 | 0 | 30, 6 | script_control_flow_witness | 11859 |
| 8 | 10 | 0 | 66, 78 | script_control_flow_witness | 16215 |
| 9 | 10 | 0 | 66, 78 | script_control_flow_witness | 16224 |
| 12 | 13 | 2 | 24, 44 | script_control_flow_witness | 17705 |
| 14 | 15 | 0 | 70, 66 | registration_context_candidate | 17995 |
| 12 | 13 | 0 | 70, 66 | registration_context_candidate | 17995 |
| 14 | 15 | 0 | 70, 66 | script_control_flow_witness | 18490 |
| 18 | 19 | 0 | 58, 95 | script_control_flow_witness | 18982 |
| 18 | 20 | 0 | 96, 90 | script_control_flow_witness | 19865 |
| 25 | 26 | 0 | 74, 74 | script_control_flow_witness | 20236 |
| 25 | 26 | 1 | 74, 74 | script_control_flow_witness | 20241 |
| 28 | 29 | 2 | 20, 26 | script_control_flow_witness | 20965 |
| 28 | 29 | 0 | 20, 26 | registration_context_candidate | 21146 |
| 28 | 29 | 1 | 20, 26 | registration_context_candidate | 21148 |
| 28 | 29 | 2 | 20, 26 | registration_context_candidate | 21150 |
| 33 | 34 | 0 | 30, 44 | registration_context_candidate | 22460 |
| 33 | 34 | 1 | 30, 44 | registration_context_candidate | 22463 |
| 47 | 48 | 0 | 12, 72 | script_control_flow_witness | 25400 |
| 47 | 48 | 1 | 12, 72 | script_control_flow_witness | 25402 |
| 47 | 48 | 2 | 12, 72 | script_control_flow_witness | 25404 |
| 47 | 48 | 2 | 12, 72 | script_control_flow_witness | 25493 |
| 49 | 50 | 0 | 56, 37 | script_control_flow_witness | 25613 |
| 49 | 50 | 0 | 56, 37 | registration_context_candidate | 25674 |
| 53 | 54 | 2 | 28, 28 | script_control_flow_witness | 25926 |
| 53 | 54 | 2 | 28, 28 | script_control_flow_witness | 27058 |
| 53 | 54 | 1 | 28, 28 | registration_context_candidate | 27158 |
| 53 | 54 | 0 | 28, 28 | registration_context_candidate | 27160 |
| 60 | 61 | 0 | 120, 35 | script_control_flow_witness | 27524 |
| 64 | 66 | 0 | 32, 88 | script_control_flow_witness | 28861 |
| 67 | 68 | 1 | 80, 46 | script_control_flow_witness | 28962 |
| 67 | 68 | 0 | 80, 46 | registration_context_candidate | 29286 |
| 67 | 68 | 1 | 80, 46 | registration_context_candidate | 29289 |
| 74 | 75 | 2 | 26, 31 | script_control_flow_witness | 31328 |
| 74 | 75 | 0 | 26, 31 | registration_context_candidate | 31392 |
| 74 | 75 | 1 | 26, 31 | registration_context_candidate | 31395 |
| 74 | 75 | 2 | 26, 31 | registration_context_candidate | 31398 |
| 81 | 82 | 0 | 26, 106 | script_control_flow_witness | 31609 |
| 81 | 83 | 0 | 32, 41 | script_control_flow_witness | 31738 |
| 81 | 83 | 1 | 32, 41 | script_control_flow_witness | 31740 |
| 81 | 83 | 2 | 32, 41 | script_control_flow_witness | 31742 |
| 76 | 78 | 2 | 72, 44 | script_control_flow_witness | 31907 |
| 79 | 80 | 0 | 40, 4 | script_control_flow_witness | 32276 |
| 79 | 80 | 1 | 40, 4 | script_control_flow_witness | 32278 |
| 76 | 78 | 1 | 72, 44 | script_control_flow_witness | 32405 |
| 76 | 78 | 2 | 72, 44 | script_control_flow_witness | 32407 |
| 85 | 86 | 0 | 8, 16 | script_control_flow_witness | 33256 |
| 99 | 100 | 0 | 14, 28 | script_control_flow_witness | 33427 |
| 3 | 2 | 0 | 20, 0 | script_control_flow_witness | 33523 |
| 88 | 89 | 2 | 44, 4 | script_control_flow_witness | 33625 |

[机器可读路径与指令](scene-events.json)。`script_control_flow_witness` 表示找到加载/调用/跳转组成的静态路径；`registration_context_candidate` 还依赖事件触发时状态。
分析在指令 51 处保守停止，未模拟其后与引擎对象交互的继续执行。当前未串通的放置点逐项留在 placements；不以最近出现的加载指令补齐。
