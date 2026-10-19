# 音频提取工具交叉核对

本次独立核对使用 [Thysbelon/gba-mus-ripper](https://github.com/Thysbelon/gba-mus-ripper)，固定 v1.4.3 / commit `bf9cd06be09bd530baf17c60e7cbd0a35e3ee8e4`。本地已保存 MIT 许可、源代码与官方 Windows release，来源和 SHA256 在 `out/audio-external/tool-provenance.json`。

- Windows ZIP SHA256：`55afc1356a5e2cc7d5cd85141c0ea7442d071fe0f8f150133678f14488b84a3e`。
- 源 ZIP SHA256：`c9329b936123b95660527768baa248b307becbe383fa94dbd5a3c01e278b9d0e`。
- mp2ktool 独立检出 song table pointer 726D8、song table 7C478、player table 7C448，与原程序路由证据一致；其余未检出的入口不作已识别声明。

## 本地试转换结果

已按 121 个非零轨道原头部生成 121 个 MIDI，总计 329,840 字节；两个 bank 7B380/7B980 合成一个 8,078,862 字节 SF2。一个零轨道 dummy 头部保留在原索引，未伪造曲目。

MIDI 使用原 program 编号、显式 bank 0/1、`-gs`，未启用速度平方根变换或通道重排。`song_ripper` 成功时返回 bank ROM 偏移，不是返回零；已对照固定源代码核对，不能用通用零退出码规则误报失败。命令、返回值、源用途、文件 SHA 与日志见 `out/audio-external/converted-bf9cd06/conversion-manifest.json`。

独立 mido 1.3.3 读取全部 121 个 SMF，均为 type 0 / PPQ 24。对原程序八次主入口调用所覆盖的内部步数窗口，以多重集比较 `(内部步数,轨道,原键值+有符号 track+0A,力度)`，416 个音符全部匹配，无缺失或额外音符。同一步和弦的输出顺序允许不同；窗口外事件没有宣称原生验证。

这里的 track+0A 是原 71F30 命令写入位置；此前诊断曾误读取 +08，已据原反汇编修正并重新执行全部原生用例。不可将该错误字段用于后续比较。

## 样本核对初步结果

独立遍历 SF2 RIFF 的 shdr/smpl，观察到 213 个样本，全部已核对来源与转换后数据：

- 94 个 `Sample @0x...` 对应 ROM signed 8-bit PCM，将 ROM 原字节按有符号值乘 256 转成 little-endian 16-bit 后，逐样本与 SF2 数据完全一致。
- 32 个 GB3 样本由 8 份原 ROM 的 16 字节短波形按工具查表与重复规则展开；逐值与 SF2 一致。这个展开规则不是原硬件模拟已验证声明。
- 15 个方波样本直接取工具 `psg_data.raw` 的 signed 16-bit 区间，72 个噪声样本由同文件 unsigned 8-bit 区间转换；均逐字节核对，不能归为原 ROM 波形。

原样本目录独立按候选描述与原重定向得到 102 个 ROM 源，与 SF2 对应原来源集合完全一致；保留 94 份 PCM 的原头部与有效载荷，以及 8 份短波形，共 905,741 字节。两个结果一致仍不足以断言全游戏音频覆盖。

SF2 转换还会使用工具自带 `psg_data.raw` 等数据模拟部分音源。MIDI/SF2 是带来源记录的派生格式，不能称为原游戏录音、精确混音或完整音频还原。未进行听感比较。本批正式素材包先纳入原序列前段与描述证据；试转换文件留在本地研究目录，待样本来源分类与可复现流程完善后再纳入正式入口。

## 下一步

继续处理未解释候选，验证完整序列覆盖、循环、控制事件、通道分配及实际音频渲染。原始字节和派生试听文件应分开管理。
