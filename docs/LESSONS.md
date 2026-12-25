# 离线经验库

`aow4_agent.lessons` 只读写文字。它不连接游戏，不打开证据截图，不把建议、复核步骤或反例交给命令执行器。检索命中只表示内容相关。使用前请核对当前局面是否符合 `trigger`，再读 `exceptions`、`counterexamples` 和 `checks`。

初始条目来自困难主局的战略复盘、手战复盘与界面识别回归。第 4 回合铁矿战的自动与手动重试是同一遭遇，正式路线绕开后于第 12 回合清矿。野蛮难度的观察应单独编号，在证据中注明难度、路线和战术轮次，避免混算两局。

## 用当前局面检索

程序随附 21 条原有案例和 62 条跨局 PvE 经验。原案例保留编号、截图名和观测背景。跨局条目的编号以 `pve.` 开头，有适用条件、检查项、文字依据、反例和例外，不依赖旧存档或截图。样本数值和玩家建议只供估算，实际胜率与价格需要在当前版本复核。系统打法可对照 [PvE 手册](PVE_GUIDE.md)。

在仓库根目录运行下列命令。先按场景和关键词找一到两条，按需看完整历史。标签 `pve` 和 `跨局` 等效，`lessons list` 只列索引。

~~~powershell
.\aow4.cmd lessons search --screen map --text "黄金侵扰 回救" --limit 1
.\aow4.cmd lessons search --screen diplomacy --text "争斗 求和 栅墙"
.\aow4.cmd lessons search --screen city --text "切换总督 募役"
.\aow4.cmd lessons search --screen army --text "九本魔典 两路进攻"
.\aow4.cmd lessons search --screen battle_result --text "自动复活 英雄复活"
.\aow4.cmd lessons search --screen forge --text "治疗魔杖 高度警觉"
.\aow4.cmd lessons search --screen city --text "研究站 林场"
.\aow4.cmd lessons search --screen diplomacy --tags 耳语石
.\aow4.cmd lessons search --screen battle --text "自动 人数"
.\aow4.cmd lessons search --screen tactical --text "占尸 行动点 冷却"
.\aow4.cmd lessons history pve.tactical.heal
.\aow4.cmd lessons search --tags pve --limit 50
~~~

`lessons search` 每次最多返回 50 条。要浏览全部 62 条内置 PvE 经验的索引，请运行 `lessons list`，筛选编号以 `pve.` 开头的条目，再用 `lessons history 编号` 查看详情。

需要按主题查看时，可以只传一个标签，例如 `贸易路线`、`高级后勤`、`巨人杀手`、`轻率突袭`、`自动施法`、`被俘`。多个标签采用“匹配任意一个”，同时含多个词请用 `--text`。要限定跨局内容并查具体问题，可用 `--tags pve --text "祭司 临时生命"`。已有回合摘要可配合 `turn --from-json` 与 `--tags` 读取相关编号，旧摘要不能授权新动作。

### 升级时保留自己的记录

本地文件仍使用版本 1。读取和检索不会自动迁移文件。若用户在升级前独立建立了与新增编号同名的记录，本地第 1 版和后续历史优先，目录只显示一条。修订过原有内置条目的用户仍会看到自己的完整修订，不会自动合并新的建议。追加反例前先用 `lessons history` 核对当前编号和版本号。

## 离线调用

从仓库根目录运行 `.\aow4.cmd lessons list` 即可查看内置条目和当前会话目录中的本地修订。`frames` 里的文件名仅用于标识原观察，不需要取得原图。以下 Python 例子可从仓库根目录执行。

只需传入具有 `local` 目录属性的对象。读取不存在的本地库会返回内置条目，无需创建目录。

```python
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path("python").resolve()))
from aow4_agent import lessons

paths = SimpleNamespace(local=Path(".aow4"))
rows = lessons.catalog(paths)
tips = lessons.search(paths, screen="battle", tags=["reinforcement"], text="援军")
review = lessons.history(paths, "reinforce")
```

| 接口 | 返回内容 |
| --- | --- |
| `catalog(paths)` | 每个编号的最新版本，含 `source`、`revision`、`revision_note` |
| `search(paths, screen=None, tags=(), text="", limit=4)` | 匹配的条目，默认最多 4 条，`limit` 为 1 到 50 的整数 |
| `history(paths, lesson_id)` | 该编号从初版到最新版的记录，缺失时为空数组 |
| `learn(paths, file, replace=False)` | `added` 与 `updated` 两组编号、当前条目数 `total`、本地库位置 `path` |

传入的每一类条件都必须满足。`screen` 精确匹配场景，条目中的 `["*"]` 可匹配所有场景。`tags` 可用数组、元组或英文逗号分隔，命中其中一项即可。`text` 按空白分词，所有词都要出现，可以分散在标题、标签、正文、证据、反例和帧名中。匹配文字时忽略大小写和全半角差异，不解释正则表达式。

先排具体场景，再比较命中标签数和编号、标题、标签中的关键词数。条件相同的本地条目优先，其余保持目录顺序。手战可搜 `tactical` 与 `手战`，急需复核的动作可搜 `unconfirmed`、`timeout` 或 `越境`。

## 追加条目

`learn` 读入一个 UTF-8 JSON 对象或 1 到 128 个对象组成的数组，文件上限 1 MiB。下面是演示格式的合成样例。

```json
{
  "id": "example.flank",
  "name": "侧击前确认攻击后的停留位置",
  "screens": ["tactical"],
  "tags": ["手战", "flank"],
  "trigger": "准备让近战单位绕到敌方侧面。",
  "advice": "查看攻击预览中单位的停留格，评估下一轮能否撤回。",
  "checks": ["核对目标名和攻击次数。", "检查预计反击与附近敌军。"],
  "evidence": "合成样例，仅演示格式。实测时填写难度、路线、回合和可核对现象。",
  "exceptions": "目标已移动时需重新预览。",
  "frames": [],
  "counterexamples": []
}
```

将对象保存为 `lesson.json` 后可调用 `lessons.learn(paths, "lesson.json")`。必填字段包括 `id`、`name`、`screens`、`tags`、`trigger`、`advice`、`checks`、`evidence` 和 `exceptions`。

- `id` 最长 64 字符，首字符是小写英文字母或数字，其余也可用 `.`、`-`、`_`。场景名使用小写英文、数字和下划线，以字母开头。
- `screens`、`tags`、`checks` 是非空文字数组。标签可含中文、英文字母、数字、下划线、句点及短横线。复核步骤最多 16 条。
- `frames` 可省略，只保存已命名的 PNG 文件名。目录、网址、`latest.png` 都会被拒绝。`counterexamples` 可省略，最多 32 条。
- 兼容复盘字段 `title`、`when`、`lesson`，依次对应 `name`、`trigger`、`advice`。同一字段的两种写法不可并用。`evidence` 和 `exceptions` 也接受非空文字数组，读入后合为一段。
- 字段文字使用单行纯文本。重复键、额外字段、控制字符、空白必填项和整批重复编号都会导致导入失败。`source` 和 `revision` 由库生成，导入时省略。

## 修订和反例

已有编号需要 `replace=True` 和非空的 `revision_note`。完整改写时仍要提供全部必填字段。可选的 `expected_revision` 会检查当前版本，0 表示该编号尚不存在。下面演示只追加反例，保留原建议和之前的反例。

```json
{
  "id": "example.flank",
  "revision_note": "补记目标移位后的例外",
  "expected_revision": 1,
  "counterexamples": ["合成样例。目标移位后旧路线失效，需重新预览。"]
}
```

将该对象保存为 `revision.json` 后调用 `lessons.learn(paths, "revision.json", replace=True)`。可用 `lessons.history(paths, "example.flank")` 对照改动。内置条目的第一版本随程序提供，修订仅写入本地。`source` 为 `builtin` 或 `local`，表示保存位置，实战来源以 `evidence` 为准。

## 保存和故障处理

本地文件为 `paths.local / "lessons.json"`，包含版本号与本地修订历史，上限 8 MiB。每批导入一起提交。写入时独占同目录的 `lessons.json.pending`，写完并同步后再原子替换。读取过程中始终使用已提交的版本。

| GameError 代码 | 处理 |
| --- | --- |
| `lesson_invalid` | 检查编码、字段、格式和容量 |
| `lesson_exists` | 核对已有编号，选择新编号或明确修订 |
| `lesson_revision` | 重新读取当前版本，核对差异 |
| `lesson_busy` | 检查是否有其他导入正在写入，避免覆盖未提交内容 |
| `lesson_store` | 先保留原文件，检查本地目录权限及库文件结构 |
