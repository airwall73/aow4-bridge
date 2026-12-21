# 复核战术回合、手动按钮与攻击提示

当战场画面仍在、原观察没有读到轮次或“下一单位”，或准星旁只出现数字时，可用 [tactical_recheck.py](../examples/tactical_recheck.py) 复查已保存的画面。这个独立示例不连接游戏，不发送点击。适用 1902 × 1233 简体中文界面，需要 Pillow 与主 CLI 的 Windows 中文 OCR。

## 如何使用

一组 `--frame` 接受同一次 `observe --full --image 文件名.png` 保存的 PNG 和完整 UTF-8 JSON。各帧要用不同的图片名。可同时读取 1 至 4 组，程序只打开命令行明确给出的本地文件，检查文件名、画面类型、标题区布局和已知的回合数。仅凭文件名无法证明配对正确，请保存原始文件。

```powershell
python -B -X utf8 examples\tactical_recheck.py --frame before.png before.json
python -B -X utf8 examples\tactical_recheck.py --frame aim.png aim.json --frame later.png later.json --point 961 285 --skill 银弹射击
```

`--point` 指设定准星时悬停的客户端像素坐标，需与 `--skill` 一起使用。第二条命令的数字只作示例。可核对的技能名为银弹射击、火绳枪射击和弹射器。若上一张图仍在换人、动画或目标移动中，应独立取得清晰的新观察，再在相同目标下比较。不要把不同轮次、不同单位或不同镜头的结果拼成一次确认。

## 结果如何解释

- `native_round` 保留常规读取结果。该值缺失时才会尝试 `round_retry`，在右下角做局部红色通道、对比度与灰度识别。至少两个不同缩放读出同一个居中“回合 N”，且数字宽度合适、旧读数没有冲突，才填入 `round`。若未知则保持 `null`。算法不从上回合推算。
- `phase` 与 `prompt` 表示控制阶段和原提示文字。`phase_retry` 仅在原提示缺字或为空时核对“下一单位”按钮。两个不同大小的窗口都读出完整且位置正确的文字才可补足。操作权属于对方、自动战斗、战斗法术书、施法目标、撤退、胜利宣告及结算均应另行处理。
- `unit` 来源于常规单元面板读取。姓名、行动点或生命为空时请保留未知。示例无法确定地图上的哪枚军旗属于该名单位。
- `target.status` 为 `paired_text` 时，至少两个缩放分别在点位右上方读到了完整技能名和其下方含非零数字的文字。`target.hits` 最后一项是 OCR 原文，伤害旁的图标可能被当成数字。请勿按该字符串推算伤害。
- `out_of_range` 表示出现距离或无效目标相关文字。`skill_description` 表示可能是技能按钮的说明。`unsafe`、`wrong_weapon`、`conflicting_aim` 和 `no_aim` 分别表示危险或其他干扰词、技能名不符、位置冲突与证据不足。提示词来自不同大小的观察区，其他单位的提示卡或界面数字也可能导致拒报。
- `automatic_order` 始终为 `false`。工具不验敌我归属、红标位置、射手身份、冷却、技能选择、行动点消耗或游戏回执。即使连续两张画面都能读到技能名，也不能由此直接发令。
