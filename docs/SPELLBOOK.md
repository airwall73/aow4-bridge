# 从已保存的法术书画面读取两页法术

[spellbook.py](../examples/spellbook.py) 适用于 1902 × 1233 简体中文客户端。它只读指定的本地 PNG 和对应观察 JSON，使用 Pillow 和主 CLI 的 Windows 中文 OCR。无须另外提供箭头截图。脚本没有游戏输入功能。

## 读取方法

每次保存一份 `observe --full --image 文件名.png` 的完整 UTF-8 JSON 和对应 PNG。为各帧选不同的文件名。只对法术书画面运行下方示例，其中三对文件依次来自翻页前、翻页动画结束后和同一后页的第二次观察。

```powershell
python -B -X utf8 examples\spellbook.py --frame first.png first.json --frame later.png later.json --frame check.png check.json
```

一次可以给 1 至 4 对文件。程序核对文件名、观察结果、`screen` 和图片中的标题。请自行确保文件来自同一次观察，文件名相同不足以证明配对正确。不同画面分别列在 `frames` 中，不会合并成可执行计划。

- `book` 为 `spells` 或 `tactical_spells`。前者表示世界地图法术，后者表示战斗法术。
- `prev.candidate`、`next.candidate` 只给出箭头图案清晰时的核对点。`score` 表示亮色区域与几何轮廓的交并比。低于 0.78 时坐标为 `null`。高亮、指针或动画都可能影响识别，`null` 无法说明已经到末页。
- `rows` 中每格包含文字 `name`、文字中心 `label` 和图标悬停点 `hover`。同一个居中中文名字至少在两种 OCR 缩放下出现才保留。OCR 可能连续读错，`rows` 为空也不能证明书中没有法术。
- `left_slots_checked` 表示是否检查了左侧普通法术格。世界首页的左侧有独立的准备区域，此例不会读取该区域。世界后页需先识别到返回箭头才读取左侧。战斗书始终检查左右两侧。
- `automatic_order` 始终为 `false`。程序不会替使用者翻页、准备或释放法术。

## 找到刚研究完成的法术

1. 世界法术书的常规列表可能只覆盖右页。首屏六格全是旧法术时，检查右侧中部约 `(1585,573)` 的箭头。若确有该箭头，可手动翻页，移开指针并等待动画结束。返回箭头约在 `(316,573)`。战斗书也出现过同形右箭头，翻页效果需另行验证。
2. 比较翻页前后的名字和箭头，再核对同一后页的两次读数。例如世界后页左上角 `(574,364)` 在不同时间可能分别出现召唤守望者或钢肤术。每次依据当前格名重新定位。
3. 目标格若被提示卡遮挡，先重新观察。手动悬停 `hover`，核对法术全名、费用和是否可用。世界法术准备后可核对新增的 `TPrimeSpecialOperationAction` 或 `TStrategicStartOperationAction` 回执。该回执只确认开始准备。没有新回执时先重新观察，不要重复提交。
