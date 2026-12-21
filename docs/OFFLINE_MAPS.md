# 离线识图

这些示例只读已有文件，输出 JSON。需要 NumPy 和 Pillow，按 1902 × 1233 简体中文客户区校准。把例子里的路径换成本地文件。坐标以该帧客户区左上角为原点。窗口尺寸、缩放、单位模型、阵营颜色、遮挡和镜头动画都会影响结果。

```powershell
python -X utf8 examples\mapscan.py map.png --no-ocr
python -X utf8 examples\battlemarks.py battle.png
python -X utf8 examples\wargame.py compact battle.png --detail
python -X utf8 examples\map_register.py --frame a.png a.json --frame b.png b.json --point 568 414
```

- `mapscan.py` 标出战略地图上的军旗、城名和候选悬停点。移除 `--no-ocr` 可用本机 OCR。
- `battlemarks.py` 按红色图案区分金纹和白纹。金纹红章有时对应巨人领袖，仍须复核身份。
- `wargame.py` 的 `rows` 各含候选脚下横坐标、纵坐标、推测阵营、近似生命百分比、疑似领袖。`weak` 单列不完整、遮挡和低血量候选。徽章颜色与血量比例无法替代选中面板的确切数值。例子只使用已保存 PNG，无需 OCR。
- `map_register.py` 接受 2 至 4 组战略 PNG 和对应的 CLI 观察结果，按时间排序。用 `observe --image a.png` 返回的完整 UTF-8 JSON 保存为 `a.json`，每帧都用唯一文件名。可重复 `--point X Y` 指定首帧最多 32 个地标。仅支持 `map` 或 `army`。程序检查 PNG 文件名与结果记录一致，仅打开命令行显式传入的本地路径。文件名一致不能证明来自同一局，请自行确认。
- `results[].hover` 是末帧里待核对的位置，`search_px` 是参考搜索半径。若视角变化大、地标稀疏或首尾无法独立复核，置信度下降。重叠不足且参考地标稀疏时直接拒报。连续投影与首尾直配相差超过 48 像素时拒报该点。无有效位置时保留 `null`。对照旧目标周围的地形，重新悬停、核对名字和归属后再决定行动。

示例不调用游戏窗口，不点击，不发送移动或攻击指令。缺少可选依赖时相关测试自动跳过。
