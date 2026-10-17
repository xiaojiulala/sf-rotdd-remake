# ROM 初始化角色与名称编码

执行原角色管理器构造代码，获得 33 个初始化槽。名称、属性、装备、状态与角色接口从 ROM 初始化流程取得，不再使用标记数值替身。

## 已确认来源

- 0x08028B64 构造管理器，循环初始化编号 0–32；0x08028C80 按 0x158 字节步长取得角色。初始化主表位于 ROM 0x001EF9F8，每行 20 字节。
- 原实体绑定 0x080281CC 将实体连接到管理器角色；常规写入函数 0x080301E0 读取其真实接口。在这批初始化槽中身份编号与图形编号相等，这不能推广为所有运行状态的不变量。
- 名称查询 0x080368EC 使用字符串号 0x0FBD + 编号，0x08038588 返回原 16 位字符串；原初始化代码将它复制到角色 +0x128，已逐字节核对。
- 地图与头像选择器使用同一管理器的原类型/状态查询，记录实际选中图形；战斗选择器使用初始常规记录及原条件计算。未推定成长、转职或战斗中途的全部变体。

默认记录的动作状态经原计算返回无效时，实际执行 0x08062A2C–0x08062A4A 的原回退片段，将状态字段改为 1。写入记录与回退后的呈现记录分别保存，不通过手填状态跳过此步骤。

## 名称编码与图形

名称是游戏内部字形令牌，不是 Unicode。以下十六进制值保持原样，待定位字库与编码映射后再确认汉字或日文姓名。不能直接按 UTF-16 解码。

| 槽号 | 原名称令牌 | 地图图形 | 头像 | 初始战斗图形 |
|---:|---|---|---|---|
| 0 | 0132 012A 013F | rom.resource.001FEAC4.CHAR | rom.resource.0057DBF8.CHAS | rom.resource.00406EA4.CHAS |
| 1 | 0133 | rom.resource.00203B38.CHAR | rom.resource.0057ECAC.CHAS | rom.resource.004095F0.CHAS |
| 2 | 013A 011E | rom.resource.0020655C.CHAR | rom.resource.0057F5DC.CHAS | rom.resource.0040C8C8.CHAS |
| 3 | 0129 011D | rom.resource.0020922C.CHAR | rom.resource.0057FEB4.CHAS | rom.resource.0040F8F8.CHAS |
| 4 | 011F 0127 | rom.resource.0020BEFC.CHAR | rom.resource.00580770.CHAS | rom.resource.00412B14.CHAS |
| 5 | 0112 0137 013F 0142 | rom.resource.0020EBCC.CHAR | rom.resource.00581084.CHAS | rom.resource.00415C90.CHAS |
| 6 | 0146 013D | rom.resource.0021189C.CHAR | rom.resource.005819A0.CHAS | rom.resource.00418EA8.CHAS |
| 7 | 0122 0142 | rom.resource.0021456C.CHAR | rom.resource.005822AC.CHAS | rom.resource.0041C000.CHAS |
| 8 | 012B 0124 | rom.resource.0021723C.CHAR | rom.resource.00582CAC.CHAS | rom.resource.0041DE9C.CHAS |
| 9 | 0121 0119 | rom.resource.00219F0C.CHAR | rom.resource.00583590.CHAS | rom.resource.0041FA90.CHAS |
| 10 | 0113 012F | rom.resource.0021E244.CHAR | rom.resource.00583F1C.CHAS | rom.resource.00421BC4.CHAS |
| 11 | 0112 0130 0120 | rom.resource.00220F14.CHAR | rom.resource.005847F0.CHAS | rom.resource.00424BE8.CHAS |
| 12 | 0141 0138 | rom.resource.0022524C.CHAR | rom.resource.00585068.CHAS | rom.resource.00427598.CHAS |
| 13 | 011C 0135 0122 | rom.resource.00227F1C.CHAR | rom.resource.005859BC.CHAS | rom.resource.00429FC8.CHAS |
| 14 | 0131 0144 | rom.resource.00229584.CHAR | rom.resource.00586288.CHAS | rom.resource.0042C1E8.CHAS |
| 15 | 013C 013B | rom.resource.0022D8D4.CHAR | rom.resource.00586AF8.CHAS | rom.resource.0042DF94.CHAS |
| 16 | 0143 012B 0140 | rom.resource.002305A4.CHAR | rom.resource.00587358.CHAS | rom.resource.00430988.CHAS |
| 17 | 0123 | rom.resource.00233274.CHAR | rom.resource.00587C70.CHAS | rom.resource.004327A0.CHAS |
| 18 | 011A 0113 0136 | rom.resource.00235F44.CHAR | rom.resource.0058851C.CHAS | rom.resource.00435630.CHAS |
| 19 | 0125 013F | rom.resource.00238C14.CHAR | rom.resource.00588DBC.CHAS | rom.resource.00437A34.CHAS |
| 20 | 012C 011E | rom.resource.0023B8E4.CHAR | rom.resource.005895B0.CHAS | rom.resource.00439ED4.CHAS |
| 21 | 0112 0134 | rom.resource.0023E5B4.CHAR | rom.resource.00589DE0.CHAS | rom.resource.0043BA18.CHAS |
| 22 | 0114 064E 0114 0131 0148 | rom.resource.00241284.CHAR | rom.resource.0058A6CC.CHAS | rom.resource.0043EBE4.CHAS |
| 23 | 0129 0126 0118 | rom.resource.00243F54.CHAR | rom.resource.0058AF8C.CHAS | rom.resource.00441D00.CHAS |
| 24 | 0114 0661 | rom.resource.00246C24.CHAR | rom.resource.0058B89C.CHAS | rom.resource.00444030.CHAS |
| 25 | 0146 011B | rom.resource.002498F4.CHAR | rom.resource.0058C104.CHAS | rom.resource.004466AC.CHAS |
| 26 | 06D3 0139 | rom.resource.0024C5C4.CHAR | rom.resource.0058C9A4.CHAS | rom.resource.00448B40.CHAS |
| 27 | 0145 0117 | rom.resource.0024F294.CHAR | rom.resource.0058D2C8.CHAS | rom.resource.0044C730.CHAS |
| 28 | 0115 0117 | rom.resource.00251F64.CHAR | rom.resource.0058DC78.CHAS | rom.resource.0044E810.CHAS |
| 29 | 0147 012D 011C | rom.resource.00254C34.CHAR | rom.resource.0058E564.CHAS | rom.resource.004506AC.CHAS |
| 30 | 0136 013E | rom.resource.0025847C.CHAR | rom.resource.0058EC0C.CHAS | rom.resource.004518A0.CHAS |
| 31 | 0140 0148 0127 | rom.resource.0025B200.CHAR | rom.resource.0058F4B8.CHAS | rom.resource.004554B4.CHAS |
| 32 | 0128 0149 0127 003B | rom.resource.0025DED0.CHAR | rom.resource.0058FDFC.CHAS | rom.resource.0045867C.CHAS |

## 边界与后续

33 个初始化槽不代表初始队伍已加入 33 人，也不代表全部敌人与特殊角色。未载入真实存档或完整运行普通战斗；节点到实体的桥接与地图坐标/地形查询仍隔离为中性值。二进制快照含固定测试地址，只供证据核对，不应直接复制进移植游戏内存。

后续已定位这批姓名的原字形地址与展开规则，见 [姓名原字形](NAME-GLYPHS.md)。Unicode 转录、完整字库范围，以及敌方及特殊角色初始化、存档状态、成长变体和动作含义仍待查。

机器数据见 [initial-characters.json](initial-characters.json)。完整包打开 initial-characters/index.html 可并排查看每个槽的三类原图、名称令牌及原始数据快照。
