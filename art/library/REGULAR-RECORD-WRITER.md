# 常规战斗角色记录写入结构

找到原单条写入函数 0x080301E0 与成对写入入口 0x0803018C。单条函数完成 4098 次隔离执行，整理 16 个写入字段、16 种写入路径。

## 关键结论

- 记录 +0x00 来自角色接口虚方法 +0x0C；+0x04 来自地图实体对象的字节 +4。来源不同，不能要求两个编号相等。
- 原成对入口按 72 字节步长写入上下文 +0x0C 与 +0xE4 两个区域，本轮尚未完整执行其调用链。
- 记录 +0x31 来自角色状态选择器 0；原状态读取函数和辅助状态函数实际执行，未直接伪造其返回值。
- 角色虚方法 +0x10 返回 3/4/6/5 时，+0x3C 分别写 11/12/13/31；返回 5 还会把 +0x20 清零。其他测试值写零。
- 辅助图形选择值 +0x2D 按状态位 3、4、6、7 的先后次序分别写 2、4、3、5，同时命中时按原优先级保留。
- 写入函数不负责填满全部 72 字节；未写字段沿用原构造器或上一状态，不能将它当作独立零初始化器。

## 字段来源

| 偏移 | 字节数 | 技术字段 | 原来源 |
|---|---:|---|---|
| 0x00 | 4 | interface_id | character interface virtual +0x0C |
| 0x04 | 4 | graphic_id | map entity byte +4 via 0x08027E78 |
| 0x08 | 4 | lookup_b | 0x0802F6B8; written only when entity virtual +0x20 returns zero |
| 0x0C | 4 | lookup_a | 0x0802F658 |
| 0x14 | 4 | interface_value_24 | character interface virtual +0x24 |
| 0x20 | 4 | item_value | 0x08029738 -> 0x08037484; subtype 5 overwrites with zero |
| 0x24 | 2 | stat_selector_3 | character virtual +0x40 with selector 3 |
| 0x26 | 2 | stat_selector_4 | character virtual +0x40 with selector 4 |
| 0x28 | 2 | stat_selector_5 | character virtual +0x40 with selector 5 |
| 0x2A | 2 | stat_selector_6 | character virtual +0x40 with selector 6 |
| 0x2C | 1 | stat_selector_2 | character virtual +0x40 with selector 2 |
| 0x2D | 1 | aux_sprite_selector | status flags 3/4/6/7, priority in 0x08030354; consumed by 0x08065678 |
| 0x31 | 1 | variant_flag | character +0x104 flag selector 0, via native 0x0802C608 |
| 0x36 | 1 | status_category_nonzero | native 0x0802CED0 category result |
| 0x38 | 4 | reset_field_38 | literal zero |
| 0x3C | 4 | subtype_override | character virtual +0x10: subtype 3/4/6/5 -> 11/12/13/31 |

## 验证范围

状态字节全部 256 种、子类型 0–7、实体条件 0/1，共 4096 组；另加两个不同身份/图形编号输入。角色接口、地图坐标和地形查询使用受控替身，使用超出字节/半字范围的数值核对原写入宽度。装备选择和状态解码执行原代码。

这些输入是测试数据，不是存档或真实实战数据。尚未取得常规战斗的真实角色实例，未验证整条常规战斗生成流水线；人物姓名、数值含义与状态名称也未据此猜测。

机器结构见 [regular-record-writer.json](regular-record-writer.json)。完整整理包内打开 regular-record-writer/index.html 可检查原始字节、字段和值的来源。
