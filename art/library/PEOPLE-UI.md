# 人物编号与界面整理

执行原生地图形象与头像选择器，共 1376 个输入用例；捕获 263 个不同图形资源。

地图选择器：`0x08003E40`，编号 0–175，getter 返回值测试 0–5。头像选择器：`0x08019AD4`，编号 0–159，getter 返回值测试 0/1。

这是隔离执行的加载分支证据。getter 测试值不代表已证实的职业或剧情状态，地图与头像编号不能按相同数字直接配成人物。对象 +0xCC 固定为零，其他运行分支尚未覆盖。

| 结果 | 用例数 |
|---|---:|
| no_sprite_load | 202 |
| requires_extra_runtime_state | 8 |
| sprite_load_captured | 1166 |

地图与头像的编号 70 依赖额外运行管理器，暂不假定返回值。no_sprite_load 表示本次输入未选择图形，不能据此删除任何素材。

ROM `0x0007ABF4` 起候选表包含 137 个槽：133 个已知战斗精灵地址、4 个零指针，空槽保持原位置。该地址串不能视为单一人物表；其中部分槽的原生加载规则已继续验证，见 [战斗图形加载核对](BATTLE-GRAPHICS.md)。人物身份仍待核对。

## 界面分组

17 组、202 张形态图。以下细类来自首帧外观核对，全形态缩略表供后续逐帧复核；拼装、九宫格与字体映射均未推定。

| 资源 | 细类 | 外观描述 | 形态数 |
|---|---|---|---:|
| rom.resource.001F8FF4.CHAR | copyright | 版权标识 | 3 |
| rom.resource.001FB2EC.CHAR | panel | 浅蓝圆角面板 | 1 |
| rom.resource.00320028.CHAR | panel | 白紫边框组件 | 3 |
| rom.resource.0059F72C.CHAR | icon_family | 金色方框图标组 | 61 |
| rom.resource.005A7DF8.CHAR | icon_family | 金色符号图标组 A | 48 |
| rom.resource.005AE8A0.CHAR | icon_family | 金色头像符号组 | 6 |
| rom.resource.005AF600.CHAR | icon_family | 金色符号图标组 B | 48 |
| rom.resource.005B8878.CHAR | cursor_family | 白色指向标组 | 12 |
| rom.resource.005B9170.CHAR | color_ramp | 灰阶色带 | 2 |
| rom.resource.005B9568.CHAR | color_ramp | 彩色色带 | 1 |
| rom.resource.00648DB0.CHAS | card_frame | 银色卡框与红蓝装饰 | 2 |
| rom.resource.006D7DD0.CHAS | title_logo | 标题标志 | 2 |
| rom.resource.006E12FC.CHAS | title_logo | 小型标题标志 | 1 |
| rom.resource.006E2C34.CHAS | panel | 金色装饰纸面 | 1 |
| rom.resource.006E39D0.CHAS | prerendered_text | 金色牌面上的预绘文字组 | 9 |
| rom.resource.006E48A4.CHAS | credits | 发行与制作标识 | 1 |
| rom.resource.006E4E44.CHAS | copyright | 版权标识 | 1 |

## 素材覆盖台账

| 范围 | 状态 | 仍需整理 |
|---|---|---|
| 人物形象与头像 | partial | 编号到姓名、职业、战斗形象的身份关联；编号 70 的额外状态；动作语义 |
| 地图 | partial | 累计事件状态、通行与遮挡、出口及镜头边界 |
| 界面 | partial | 全形态用途、拼装规则、窗口伸缩与运行时文字布局 |
| 字体 | unresolved | 定位真实字库、字形规格、编码映射；预绘文字不能算字库 |
| 物品与特效 | partial | 名称、菜单用途、效果组合及触发时序 |
| 文本与音频 | not_inventoried | 对白、控制码、音乐、音效、调用关系 |

本表记录这批选择器核对时的覆盖状态。后续已定位初始化姓名使用的真实字形及原展开函数，见 [姓名原字形](NAME-GLYPHS.md)；完整字库范围和 Unicode 映射仍待清点。早期疑似字库的无效试排不纳入正式资产。

机器数据见 [people-ui.json](people-ui.json)。完整整理包内打开 people-ui/index.html 可按加载编号核对原图，并检查界面全部形态。
