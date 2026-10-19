# 姓名文字与人物素材关联

33 个初始化槽中，33 个已有完整视觉转录，0 个保留部分转录。逐字转录 58 个字形，另有 0 个待核对。

转录直接观察原 ROM 的 12×12 字形，由 Codex 进行视觉核对；尚未经独立人工复核，也未恢复游戏的 Unicode 编码表。它们是可追溯的视觉转录，不是按官方角色表反填的姓名。

每项保留名称字符串号、原令牌、姓名原图以及同一初始化槽的地图人物、头像、初始战斗图形。待核对字形显示为 □，候选只留在审核记录中，不作为已确认文字检索。

| 槽号 | 视觉转录 | 状态 | 待核对令牌 |
|---:|---|---|---|
| 0 | 马克斯 | complete_visual_transcription | — |
| 1 | 梅 | complete_visual_transcription | — |
| 2 | 佩尔 | complete_visual_transcription | — |
| 3 | 科恩 | complete_visual_transcription | — |
| 4 | 凡卡 | complete_visual_transcription | — |
| 5 | 阿内斯特 | complete_visual_transcription | — |
| 6 | 亚瑟 | complete_visual_transcription | — |
| 7 | 戈特 | complete_visual_transcription | — |
| 8 | 拉古 | complete_visual_transcription | — |
| 9 | 冈茨 | complete_visual_transcription | — |
| 10 | 安莉 | complete_visual_transcription | — |
| 11 | 阿列夫 | complete_visual_transcription | — |
| 12 | 塔欧 | complete_visual_transcription | — |
| 13 | 多明戈 | complete_visual_transcription | — |
| 14 | 洛乌 | complete_visual_transcription | — |
| 15 | 琪溥 | complete_visual_transcription | — |
| 16 | 托拉苏 | complete_visual_transcription | — |
| 17 | 贡 | complete_visual_transcription | — |
| 18 | 黛安娜 | complete_visual_transcription | — |
| 19 | 汉斯 | complete_visual_transcription | — |
| 20 | 莱尔 | complete_visual_transcription | — |
| 21 | 阿蒙 | complete_visual_transcription | — |
| 22 | 巴鲁巴洛依 | complete_visual_transcription | — |
| 23 | 科基赤 | complete_visual_transcription | — |
| 24 | 巴龙 | complete_visual_transcription | — |
| 25 | 亚当 | complete_visual_transcription | — |
| 26 | 扎帕 | complete_visual_transcription | — |
| 27 | 武藏 | complete_visual_transcription | — |
| 28 | 半藏 | complete_visual_transcription | — |
| 29 | 养乐多 | complete_visual_transcription | — |
| 30 | 娜莎 | complete_visual_transcription | — |
| 31 | 苏依卡 | complete_visual_transcription | — |
| 32 | 柯约卡Q | complete_visual_transcription | — |

## 使用范围

关联只覆盖 ROM 初始化状态。相同资源可能在运行时被复用；不据此推定全部成长、转职、敌人或特殊角色。素材库中的 Demo 外观标签保留原用途记录，不自动改成这些姓名，也不修改游戏中的角色分配。

完整整理包 character-names/index.html 支持按已转录文字、槽号、令牌、资源编号和状态筛选，并排显示姓名原图与三类人物原图。主素材查看页也可搜索转录文字。

审核输入见 [name-transcriptions.json](name-transcriptions.json)，生成关联见 [character-names.json](character-names.json)。修订单字转录后重新生成即可同步全部引用该字形的姓名。逐字复核页保留全部原像素和注释；复核修订记录在审核输入的 review_history 中，包含旧状态、旧读法与原字节 SHA，不把修订当成编码表恢复。
