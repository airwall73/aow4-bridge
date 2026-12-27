# 代理游玩指南

首次使用按 [README](README.md) 安装依赖并配置目录。以下示例使用默认入口 `aow4.cmd` 或 `python -X utf8 python/aow4.py`。如果要使用[本机指挥台](tools/warroom/README.md)，请先按说明初始化并选定战局，将下方示例的命令入口替换为 `python -B -X utf8 tools/warroom/play.py`。仅限单人游戏，一次只运行一条命令。不要调用旧的前台输入脚本。

```powershell
.\aow4.cmd doctor
.\aow4.cmd schema
```

检查通过、已获启动授权且没有其他游戏进程时，运行 `.\aow4.cmd launch`，再用 `.\aow4.cmd observe` 读取状态。已有同一会话时直接观察。默认只传需要的文字字段。若要在本机复核画面，再加 `--shot`。不要把整个 `doctor` 输出发到公开平台，它含有绝对路径。

启动时使用独立的 Windows 桌面、带标题栏的窗口和较低进程优先级。无需用户切桌面、把游戏放到前台或腾出键鼠。仍会占用显卡和内存，读写同一 Steam 账号的战局与选项。正常使用 `close` 退出时恢复六项窗口设置，意外退出后需运行 `restore`。

## 与玩家一起看局面

需要直播或让玩家在决策前留言时，先读[本机指挥台](tools/warroom/README.md)。在启动游戏前选定战局，后续游戏指令统一走该局的 `play.py`。直接用 `aow4.cmd` 或 `python/aow4.py` 会绕过指挥台停点。接入后的命令示例请相应替换入口。

按原图编号核对玩家的标点。镜头、回合或选中单位改变后，先重新观察再定位。留言中的坐标只作提示。遇到 `desk_hold` 先读留言并核对停点，遇到 `desk_unavailable` 先恢复指挥台连接。若一条复合指令已部分执行，先核对动作日志与局面再决定下一步。

## 从观察到保存

1. 运行 `doctor`。检查 `ready`、`ocr`、`tested_build_match` 和 `session.running`。如果已有普通游戏进程，工具会拒绝接管。不要关闭用户手开的游戏。
2. 运行 `launch`。新启动会进入主菜单，重复调用会复用独立桌面中的同一局。桌面不会显示给用户。
3. 运行 `observe` 或 `observe --shot`，读取 `state.screen`、`turn`、`choices`、`suggest` 和 `guard`，并按需读取返回的 `image`。截图默认写到 `.aow4/latest.png`，每次覆盖。要保存单独的一帧，改用 `--image 路径.png`。
4. 从主菜单用 `saves` 选择已有战局，或仅在打算创建单人战局时使用 `new-game --if-screen menu`。新游戏路线选择未知界域和随机派系。需要自定义地图时，逐步 `choose 新游戏`、`observe --full --shot`，再按界面操作。不要选择多人游戏。
5. 一次做一个决策。对有后果的操作附带 `--guard 上一帧的令牌`。新状态通常直接附在返回值中，可以立即做下一次决策。不要用历史截图上的按钮位置推断当前目标。
6. 存档请回到战略地图运行 `save`。确认 `verification` 是 `new_file` 且有存档名。主菜单用 `close`，局内确认可以放弃尚未保存的进度时才用 `close --discard`。若游戏自行退出，执行 `restore`。

## 结果怎么读

每次调用输出一个 `aow4/1` JSON 对象。缺省紧凑输出，`--pretty` 缩进。除 `--help`、`--version` 外，不需要解析自然语言输出。`schema` 由真实解析器生成，包含 `cli.commands`、参数类型、默认值、上下限和 `suggestions`。公共选项放在 `cli.arguments`。启动、诊断、历史、离线解析和纯截图等不读取实时局面条件的命令不接受守卫参数。

- `ok` 为真表示命令完成。对 `advance` 还要检查 `advanced`、`target` 和 `reason`。对输入命令检查 `verification`、`receipts` 与新状态。退出码 0 表示正常返回，1 表示状态、环境或执行失败，2 表示用法错误。
- `state` 含当前窗口大小、页面名、可读回合、可见资源、可见选项和候选操作。数值来自本机 OCR，可能缺失或误读。无数据用空值或省略，不能当作 0。资源中 `stock` 为储量，`income` 为每回合净收入。`special` 的具体名称以界面为准。
- `choices` 的 `index` 从 1 开始，只在当前界面有效。换页、滚动、选中或游戏状态变化后重新观察。名称按 OCR 显示文本匹配，遇到同名或识别偏差时，先核对截图，再用可见序号。
- `guard` 关联会话、命令修订号、回合和当前决策。另一次输入包括悬停会使它失效。它不能锁住正在播放的动画。可再用 `--if-turn 6` 或 `--if-screen army` 限制操作，条件不符时不会发送本次游戏输入。
- `receipts` 列出命令之后本局动作日志中的对应记录。回执确认动作类别，具体目标、成本和结果仍要核对新画面。重新读档后动作编号可能重复。`verification: input_only` 仅表示已向游戏窗口发出输入。`screen_changed` 表示已看到预期页面变化。
- `ok: false` 时检查 `error.code`、`error.input_sent`、`error.receipts` 和 `error.state`。超时、`unconfirmed` 或中途失败时，先 `observe --shot` 和 `history`，绝不直接重试。复合命令可能已完成部分动作。全局会话锁返回 `busy` 时等待前一条命令结束。

## 减少翻页与等待

需要经济、科研、城市和军队概况时，从没有选中军队的地图执行 `brief`。它会把光标移到研究图标，打开两张列表并返回地图。此过程包含界面输入，会使上一个 `guard` 失效。返回的 `turn` 和 `resources` 来自同一回合，`research` 含可读的 `name`、`progress` 和 `remaining`，`cities` 与 `armies` 只含可见行。哨站也可能列在城市页，部队人数是估计值。

```powershell
.\aow4.cmd brief --if-turn 7 --if-screen map
.\aow4.cmd batch --if-turn 7 --if-screen map --step "overview" --step "research" --step "open empire" --step "probe 524 321 --from-width 951 --if-screen empire" --step "back --if-screen empire"
```

第二行是一次只查看信息的实测示例。替换回合数，悬停坐标应来自你自己缩到 951 像素宽的画面。`--step` 接受一个带参数的子命令，不含程序名，不执行 shell。使用 Python 调用时按参数数组传入，如 `["batch", "--step", "cities", "--step", "back --if-screen cities"]`。

- 整批最多 12 步，开始前先解析全部参数并校验坐标。允许的命令见 `schema` 的 `batch` → `--step`。不能嵌套批次、读写存档、提交战略回合或直接发按键和点击。截图及输出格式选项放在批次外层。
- 批次外层的 `--guard`、`--if-turn` 和 `--if-screen` 约束开始状态。步骤可单独加条件。`back` 必须在步骤内指定 `--if-screen`。事件、交战、战果等决策页的非观察操作也需要明确指定页面。建议把未知决策留到下一次调用。已有待结算回合时先用 `wait-turn`。
- 每步返回 `steps[i].result`、页面及耗时，有回执时附 `receipts`。最后的 `state` 含下一次调用可用的 `guard`。失败时查看 `error.step`（从 1 开始）、`error.completed`、`error.receipts` 和当前画面。已完成的动作仍生效，禁止整批重发。仅重读淡入中的画面，不会自动重按按钮。
- `brief` 和 `batch` 默认缩短部分面板等待，常规单条命令保留原等待时间。在较慢的机器上可加 `--normal-speed`。`probe` 若未找到提示会返回 `found: false`，不要据此继续下达依赖该提示的命令。需要判断移动或交战类型时优先单独查看提示，使用 `army move … --expect move` 或 `--expect attack`。

## 选择操作

下表省略入口。大写单词是参数占位符。每行示例单独使用。

| 画面 | 可用命令 | 要核对的内容 |
| --- | --- | --- |
| menu、realms、realm_setup、factions、faction_preview、intro | `new-game`、`continue` | 只在认可当前开局路径时继续，`continue` 仅用于开场卷轴 |
| event | `inspect 1`、`event 1` | 阅读 `story` 和成本，灰色按钮、未确认的奖励不要盲点 |
| notice | `ack` | 只点通知里的“好”或任务结果里的“关闭” |
| contact | `contact leave`、`contact talk`、`contact gift`、`contact threaten` | 决定是否送礼、威胁或交谈 |
| audience、negotiation | `choose 谈判`、`choose 再见` | 根据实际按钮文字操作，核对条约后果 |
| map | `brief`、`overview`、`cities`、`armies`、`next` | 概览只含可见行，`next` 用游戏的下一项待办 |
| map、army、research | `research`、`research list`、`research pick 1` | 先判断现有研究和剩余进度，允许更换才加 `--switch` |
| tome | `tome next`、`tome previous`、`tome select 守卫魔典` | `state.tome` 里有名称和解锁内容，带名称时只确认同名魔典 |
| map、cities | `city open 1` | 通过概览定位城市 |
| city、construction、recruitment | `city info`、`city buildings`、`city build 图书馆`、`city units`、`city recruit 2` | 读取可见队列、价格和预计回合，`dimmed` 表示可能不可用 |
| city、governance | `city govern`、`city govern --annex balanced --production on` | 查看自治，按需设置自动并入和生产。手动恢复用 `--annex manual --production off` |
| map、armies | `army select 1`、`army next`、`army previous` | 列表顺序可能变化，`units_estimate` 是可见头像估算 |
| army | `army info`、`army unit 1`、`army explore on`、`army explore off`、`probe X Y`、`army move X Y --expect move` | 右键可能触发战斗或设置跨回合路线。确认当前军队、剩余移动和目标地形 |
| army | `army guard`、`army wait`、`army confirm` | 快捷键输入，需要检查画面和历史 |
| trespass | `choose 取消 --if-screen trespass` | 立即停止指令串。非法入侵警告盖在军队面板上，查看 `state.trespass` 后再决定。不要继续右键、自动通行或重发先前的移动 |
| empire | `probe X Y`、`empire X Y` | 先看技能名称、成本和互斥条件，再点击并核验解锁 |
| spells | `spell pick 召唤次级风暴之灵`、`spell prepare X Y`、`spell cast 1` | `choices` 对应右页的可选法术，`prepared` 对应左页。准备可能跨回合，`cast` 只选取就绪法术，随后核对 `state.screen` |
| race_transform | `find 转换`、`find 取消` | 核对 `state.transformation` 的法术、目标种族和效果。确定后单独调用 `choose 转换 --if-screen race_transform --guard 令牌`。命令会等动画结束，最长 8 秒。超时先观察，禁止重发 |
| race_transform_result | `choose 关闭 --if-screen race_transform_result` | 核对法术和效果后再关闭。此页未显示目标种族时 `race` 为 `null` |
| unit_enchant | `find 附魔`、`find 取消` | 查看 `state.enchantment` 中的法术、受影响单位、维持费原文和效果。核对后再单独调用 `choose 附魔 --if-screen unit_enchant --guard 令牌`，最多等 8 秒 |
| unit_enchant_result | `choose 继续 --if-screen unit_enchant_result` | 核对法术名字，再单独点击继续。实际维持费还需核对资源净收入 |
| targeting | `hover X Y`、`spell launch X Y`、`spell cancel` | 先检查落点，看到“施放法术”后右键并确认动作 |
| battle | `combat auto`、`combat manual`、`combat retreat` | 看战力和可用按钮，撤退未必可用 |
| battle_result | `combat accept` | 核对伤亡和结果，确认后返回战略地图或后续事件 |
| tactical | `tactical next`、`tactical select X Y`、`tactical move X Y`、`tactical attack X Y` | `state.tactical.round` 为战术轮次，`unit.ap` 为行动点，`hp` 为生命值，红旗坐标只供定位，目标在旗下的地格 |
| tactical、tactical_confirm | `tactical ability 3`、`tactical defend`、`tactical end-turn`、`tactical toggle-auto` | 英雄技能栏随单位变化。结束战术回合会确认让剩余单位防御。切换自动战斗后等待 `battle_result`。战术动作查 `history --tactical` |
| map、army | `save` | 新存档仅用游戏默认槽名，不确认覆盖 |
| menu、map、army、load | `saves`、`saves --campaign 1`、`load 战略回合6 --campaign 名称 --discard` | 先看可见战局、选中状态和存档，再决定是否允许放弃当前进度 |
| unknown | `wait --seconds 2 --shot`、`observe --full --shot` | 动画结束后重读。未知对话框停下检查，不连续发送确认键 |

从地图打开面板用 `open PANEL`，支持 `cities`、`armies`、`city`、`research`、`diplomacy`、`quests`、`heroes`、`materials`、`empire`、`forge`、`spells`、`save`、`load`、`pause`。部分面板采用游戏默认快捷键，界面和版本变化可能使验证失败。`back` 发送一次 Esc，若游戏进入暂停菜单则再观察。

## 在结算页核对战损

单独执行 `combat auto --if-screen battle --shot`，查看返回的 `state.screen`。进入 `battle_result` 后，先核对同一帧的 `state.battle` 和截图，确认后再单独执行 `combat accept --if-screen battle_result --guard 令牌`。用本次返回值替换令牌。若进入其他界面，先处理该界面。

- `stage` 为 `preview` 或 `result`，`left_power`、`right_power` 是当前画面显示的双方战力。`outcome` 在结算时可为 `victory`、`defeat`、`draw`。
- `left_units`、`right_units` 统计当前面板上各侧可见的单位卡，包括阵亡者。核对双方名字和参战勾选框，尤其注意增援、盟军和防守战。
- `left_losses`、`right_losses` 只在结算时给出数字。`left_lost_slots`、`right_lost_slots` 列出各侧阵亡单位的 `[行, 列]`，从 1 开始，只能用于核对该帧。
- `left_partial` 或 `right_partial` 保留可核实的部分证据。无骷髅标记的单位可能已逃离，仍需核对战报。战利品会改变结算按钮的高度，重新读当前页。
- `null` 表示未能核实。单位框与血条识别只在 1902 × 1233 简体中文客户区上校准过。画面遮挡、动画或模组可能导致误读。单独的 `combat auto` 会留在结算页供核对。`advance --auto-combat` 仍会接受战果。

## 先判断目标，再下令

`probe X Y --shot` 只在游戏窗口悬停。它会更新 `guard`，因此后续操作用此次返回的令牌。目标坐标可来自原图，或通过 `--from-width 951` 换算等比缩小的图。不要直接套用别的战局的坐标。

| 返回的 `tooltip.kind` | 如何理解 |
| --- | --- |
| `movement_cost` | `terrain`、`movement_cost` 是当前地格提示，整条路线的耗费可能更高 |
| `attack_preview` | `title`、`forecast` 和可读的 `left_power`、`right_power` 表示即将攻击的对象、预估风险和双方战力 |
| `unit` | `title` 和 `hp` 是单位名及当前、上限生命值 |
| `text` | 查看原始提示行 `lines`，例如帝国技能的成本与互斥效果 |

若 `tooltip.found` 为假，当前目标未能核实。按需核对截图。普通地形用 `army move X Y --expect move`，明确要交战时才用 `army move X Y --expect attack`。工具会重新悬停，比较回合和选中军队。目标不符时返回 `target_mismatch` 和 `order_sent: false`，悬停本身会使 `input_sent` 为真。复杂目标可能无法通过检查。省略 `--expect` 会直接右键，经过的路线也可能遇敌。

## 恢复指定战局

`saves` 会打开读档列表，`campaigns` 是左侧战局，`saves` 是右侧槽位。名字和序号都是页面当前可见的识别结果。优先使用名称，重名时先检查截图，再选序号。切换战局后要重新读取右侧列表。下方名称只作示例，必须替换为当前列表中的战局和存档名，逐条核对后执行。

```powershell
.\aow4.cmd saves --campaign 塔拉内赫帷幕铺设者 --shot
.\aow4.cmd load 战略回合71 --campaign 塔拉内赫帷幕铺设者 --if-screen load --discard --shot
```

确认加载返回 `verification: new_session_and_screen`，并检查 `state.turn`。在另一战局中使用 `--discard` 可能放弃未保存的进度。如需退出读档列表，用 `back`。从地图保存时检查 `verification: new_file` 和 `bytes`。即使代理桌面与用户分离，新战局仍会出现在游戏内。

## 在一个回合内复核任务

以当前 `schema` 列出的顶层命令为准。若程序自行解析 `schema`，请从 `cli.commands.combat.commands` 枚举战前选项。原命令行 `combat auto`、`combat manual`、`combat retreat` 和 `combat accept` 仍可使用。批处理的排除清单新增 `tactical wait`。

`turn` 读取当前状态、已有摘要和相关经验。`turn --refresh` 会在地图上打开研究和概览面板再返回，可能改变悬停和令牌。`turn --from-json 结果.json` 只压缩已有结果，使用前先核对回合和画面。`lessons list` 与 [经验库说明](docs/LESSONS.md) 供离线检索。跨局决策可先看 [PvE 手册](docs/PVE_GUIDE.md)，或用 `lessons search --tags pve --text 占尸` 按条件查。`skills` 列出实际支持的技能和参数。`capacity` 仅对内存余量做估计。

1. 用 `task plan examples\turn-audit.json` 或 `task plan examples\recruit.json` 校验计划。这两份样例带有特定城名和回合，先复制并修改计划的 `id`、回合、参数及预算。`plan` 不连接游戏。
2. 核对新鲜的 `state.guard`、当前页面、回合与预计副作用。只有决定执行时才调用 `task run 计划.json --guard 令牌`。带下令步骤的计划必须提供当前令牌，已使用的任务 ID 不可重用。
3. 中断后读 `task status 任务ID`。先核对游戏动作记录和界面，再按提示用 `task resume 任务ID --guard 最新令牌`。只有 `review` 检查点接受 `--ack 步骤ID --note 复核证据`。没有回执时不可借此跳过检查。`task abandon 任务ID --note 原因` 记录放弃，已经发生的游戏动作会保留。

## 商路和战斗的停点

- 在城市页用 `city routes --city 城市全名` 打开或读取可见商路。只有来源与目的地均已确认、容量充足、募兵队列空闲时才用 `city route 目的地全名 --city 来源全名 --guard 令牌`。看到建造回执却不能核实队列时继续观察，避免再次下令。
- `combat spells on` 或 `combat spells off` 只调整战前自动战斗的施法选项。确认当前状态再选自动或手动。`tactical wait --after-round 6 --timeout 45` 适用于刚提交第 6 轮的情况。连续两次观察到相同的新手动轮才返回 `reason=manual`，出现其他页面、无法识别或超时都停下。单独调用，不能放进 `batch`。
- `tactical_rout` 表示需要决定是否立即结束战斗。先用 `observe --full` 核对提示。确认要选哪个可见按钮后再单独调用 `choose 文字 --if-screen tactical_rout --guard 令牌`。撤退、选法术和指定目标也要逐项确认当前页面。
- 攻击失败返回 `movement_only` 时，已有位移记录，伤害仍未知。先核实目标、选中单位、战斗结果和 `history --tactical`。位移记录本身无法说明应当重发攻击。
- 使用 `army wait` 后原路线仍可能存在。提交回合前复查路线、越境提示和敌军。城市、军队及路线在动画或遮挡时可能只读出部分信息。

## 如何推进回合

`end-turn` 向游戏提交一次 Z，可能放弃本回合未行动的单位或未处理的待办。默认等待更大的回合号或决策画面。加 `--submit-only` 只等提交回执，之后用 `wait-turn`。如果状态有 `pending_turn`，先处理明确的阻塞弹窗，然后 `wait-turn`，不要再提交一次。只有在日志无提交回执、地图稳定显示同一回合且确定仍轮到己方时，才可用 `clear-pending --if-turn N` 清掉未确认标记，该命令不向游戏发送输入。

```powershell
.\aow4.cmd advance --turns 3 --shot
.\aow4.cmd advance --turns 3 --research-first --greet --ack --shot
```

默认遇到未授权的剧情、研究、魔典、外交、战斗或陌生画面就返回。显式策略是简单规则，会影响局势。只在你接受相应决定时开启。

| 开关 | 授权的决定 |
| --- | --- |
| `--research-first` | 空闲时选择第一张可读研究卡，不主动更换已有研究 |
| `--tome-current` | 选择当前高亮的可读魔典 |
| `--event 1` | 每次剧情都选可见第 1 项，可能消耗资源、造成损失，序号不存在或灰色会停 |
| `--greet` | 初见其他领袖时选“再见” |
| `--ack` | 关闭识别出的信息通知或任务结果 |
| `--auto-combat` | 自动战斗并接受战果，可能损失单位或领袖 |

`--turns` 上限为 100，`--timeout` 用于每次回合等待，整个调用可能更久。循环带动作次数上限。它不替代理做经济规划、决定军队目标或主动扩张，建议每隔几个回合重新看概览。遇到需决策的画面，读 `reason` 和 `state`，选择后再继续。

## 观察、定位和诊断

- `observe`、`state`、`actions` 都返回同一份结构化状态。`--full` 附带 `text` 和边框。`screenshot` 只截游戏客户区。`analyze FILE.png` 在离线截图上调试识别，加 `--probe X Y` 可在原图坐标附近读取已显示的提示框。
- `find 文字` 默认精确匹配。`choose 文字 --contains` 允许子串，匹配多个目标时需要 `--nth N`。用 `inspect 1` 查看可见选项提示。`lookup 闪电 --details` 查询本机简中本地化条目。
- 坐标以游戏客户区左上角为原点，单位是原图像素。`click X Y`、`click X Y --right`、`hover X Y`、`scroll X Y -2`、`key enter` 只向独立窗口输入。等比缩成宽 951 的预览可加 `--from-width 951`，裁剪图需先加回裁剪偏移。用 `wait --screen map --timeout 30` 等待指定画面。
- 本机版本采用中文 OCR 和已标定的界面布局。任务列表、视野、弹窗和复杂的法术目标会影响识别。遇到误读，先看截图，优先用可核验的操作。游戏更新后，`launch` 遇到不同的程序哈希会拒绝新启动，人工核对后才用 `--allow-unknown-build`。
- 可用 `AOW4_GAME_DIR` 指定含 `AOW4.exe` 的目录，`AOW4_DATA_DIR` 指定含 `Config`、`Logs` 的游戏文档目录，`AOW4_SAVE_DIR` 指定当前 Steam 用户的 `1669000/remote/Save`，`AOW4_AGENT_DIR` 指定会话和截图目录。会话运行中不要切换路径。
- 不要上传原始游戏日志、用户配置、存档或 `.aow4/`。工具只返回动作名、动作号和筛选后的信号。当前没有无界循环或自动恢复点击。遇到游戏崩溃先用 `doctor` 判断是否仍在运行，进程退出后 `restore`。
