# 一次行动内的复活威胁

用已经核实的格数、行动点和技能条件离线比较是否有必要占尸。脚本只读 JSON，完全不需要游戏窗口或 OCR。

```powershell
python -X utf8 examples\threat_grid.py examples\threat_example.json --full
```

[样例](../examples/threat_example.json) 的三具尸体分别对应可复活且有安全消耗方式、本次行动内无法复活、仍缺施法线路证据。所有数值都是演示用的假设。每个目标独立计算，多个目标同时可达时仍需另算施法次数。

- 用轴坐标 `[q,r]` 表示六角格。`origin` 是施法者起点，`hex` 是目标格。直线格距只给出下界，障碍和实际花费需要另查。
- `ap`、`cost`、`cd` 用预计施法时的可用行动点、消耗和剩余冷却。`range` 给出最小和最大格距。`steps` 是分别花费 0、1、2、3 行动点可达到的最大位移上界，须包括所有实际可用的移动方式。没有可信上界时省略。
- `after` 列出已核实可达的施法位置，每项为 `[移动后剩余行动点,[q,r]]`。`checks` 按目标分别填写目标资格、原地施法线路、各个 `after` 对应的线路。未知条件填 `null`。只有列全所有施法位置时才能声明 `complete:true`。只有核齐全部施法者才填 `all_sources:true`。
- `body` 表示尸体是否仍存在，`denied` 表示复活是否已被阻止。`options` 的 `legal`、`safe`、`worth` 分别表示能否执行、存活安全性和机会成本是否值得。占尸还需要 `holds` 确认能守到敌人行动。`cost` 在选项里表示相对机会成本，只有确实顺路且无额外代价时才填 0。
- `reachable` 需有明确施法位置及全部必要条件。`excluded` 表示按所给假设已排除本次机会。`unknown` 保留待核实项，避免为未知威胁牺牲关键单位。

只比较一个目标时，可用 `python -X utf8 examples\threat.py --file 场景.json`。其输入为单个 `target`、`body`、`sources` 等字段，施法者用 `d` 表示起始距离或轴坐标，另附 `eligible`、`clear` 和 `after`。每条 `after` 为 `[剩余行动点,距离或坐标,线路是否可用]`。
