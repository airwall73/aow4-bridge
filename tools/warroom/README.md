# AoW4 本机互动指挥台

一起看 AI 正在做的决定，针对其中一条追问、在地图上标出 A–Z 多个位置，或要求主控在下一次输入、战斗或结束回合前停下来。历史局可以单独开放留言。网页没有游戏键鼠控制入口。

工具目录为 `tools/warroom/`。以下 PowerShell 命令从 **Bridge 仓库根目录**运行。文字演示只需 Python 3.11+ 和现代浏览器。连接游戏需要满足仓库根目录的 Windows、游戏版本和 OCR 要求。仅用于本机单人游戏。

## 两分钟试用

用一个没用过的编号。第一次初始化自动选为当前局。已在使用指挥台时，请在新的 PowerShell 里先把 `$env:AOW4_WARROOM_HOME` 设到独立的测试目录，并把 `$env:AOW4_WARROOM_PORT` 设成另一个空闲的起始端口。

```powershell
$desk = 'tools/warroom'
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
python -B -X utf8 "$desk/launcher.py" init demo --title '河谷演练'
'{"op":"state","room":{"stage":"侦察","online":true,"goal":"比较两条路线"}}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"publish","focus":true,"data":{"id":"road","turn":1,"tag":"路线","title":"主力先往哪里走","action":"沿河向北","why":"北岸有已探明的营地，南边可以交给斥候。","facts":["北岸两回合可达"],"question":"值得绕路去南岸吗？"}}' | python -B -X utf8 "$desk/operator_room.py" demo
python -B -X utf8 "$desk/launcher.py" open demo
```

在浏览器打开的页面里给这条决定留言，然后读取收件箱。纯文字演练没有地图或游戏视频。将示例中的 `MESSAGE_ID` 换成刚收到的 `pending[].id`。

```powershell
'{"op":"inbox"}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"reply","id":"MESSAGE_ID","status":"answered","text":"南岸地形还没探明，先让斥候过去。"}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"update","data":{"id":"road","result":"主力抵达北岸，斥候已出发。"}}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"state","room":{"online":false,"stage":"复盘","reviewIds":["road"]}}' | python -B -X utf8 "$desk/operator_room.py" demo
python -B -X utf8 "$desk/launcher.py" stop demo
```

也可以用 `operator_room.py demo --file request.json` 读单条 UTF-8 请求。输出同样是 JSON。用 `'@'` 代替编号表示当前局。并行操作多个战局时建议明确写编号。

## 切换和复盘

战局编号使用小写字母、数字、连字符和下划线，首字母为字母或数字，最长 48 位。显示标题可用中文。左上切换菜单只导航到同机已登记的战局。每个模式同时展示一局，换一局先关闭对应服务。打开网页不会改变实际操控的游戏。

| 模式 | 默认地址 | 用途 |
| --- | --- | --- |
| current | http://127.0.0.1:18644/ | 当前局，支持提问、指导和停点 |
| archive | http://127.0.0.1:18645/ | 只读回看 |
| feedback | http://127.0.0.1:18646/ | 在旧决定下留言和续评 |

```powershell
python -B -X utf8 "$desk/launcher.py" init game-01 --title '第一局'
python -B -X utf8 "$desk/launcher.py" select game-01
python -B -X utf8 "$desk/launcher.py" open --no-browser
python -B -X utf8 "$desk/launcher.py" open demo --mode feedback --no-browser
python -B -X utf8 "$desk/launcher.py" status --mode feedback
python -B -X utf8 "$desk/launcher.py" stop --mode feedback
python -B -X utf8 "$desk/launcher.py" open demo --mode archive --no-browser
python -B -X utf8 "$desk/launcher.py" stop --mode archive
```

`stop` 只关闭指定网页服务，保留留言和停点。切换当前局前，先在游戏内存档，安全退回主菜单，按 Bridge 的退出流程关闭游戏、恢复配置，最后关闭当前网页服务。原会话还有待恢复的配置时，启动器会拒绝切换。

## 主控如何接入

先按仓库根目录的说明安装 Bridge 依赖。当前局由 `launcher.py select` 指定。使用本目录的 `play.py` 替换原命令入口，参数和操作权限沿用 Bridge。它在当前进程内接入输入检查，使用每局独立的 `agent/` 会话。原生 CLI 和外部操作不会自动受到页面停点约束。不要并行用两个入口操控同一游戏，也不要把已在运行的旧会话复制到新目录。

```powershell
python -B -X utf8 "$desk/play.py" schema
# 仅在已获准启动游戏、完成仓库要求的自检后执行
python -B -X utf8 "$desk/play.py" launch
python -B -X utf8 "$desk/play.py" observe
python -B -X utf8 "$desk/play.py" --shot observe
```

- `schema` 可离线检查 CLI。正常有状态的返回会在 `warroom.log` 给出记录编号。默认只把筛选后的局面字段写入日志。将 `--shot` 放在命令名前，才会为该次观测保留可复盘的 PNG。显式指定的 `--image` 和单独的 `screenshot` 不会自动入册。
- 将返回的 `warroom.frame` **作为字符串**放入决定的 `data.frame`。行动后用 `update` 补上 `result` 与 `after`，多张图用 `gallery` 数组。折线图只统计带对应留存画面的资源观测，读档会分隔记录。纯文字观测可以更新顶部资源。数值来自识别，存疑时核对原图。
- 主控需要自己从可见局面概括行动和理由，用 `state` 和 `publish` 更新页面。每个关键行动前调用 `inbox`，回复已读的指导并依据最新局面决定如何处理。网页不运行模型，不能唤醒离线主控。协作和经验栏目需另行提供相应记录。
- `inbox` 的 `pending` 包含 new、seen、accepted。回复状态还可以是 answered、done、declined、late、recorded。标点按 `pins` 顺序给出归一化的横纵坐标，对应留言当时的 `frame`。普通提问和复盘留言不会暂停操作。新的「指导」会阻止接入的下一次点击或按键，直到主控确认。
- 收到 `desk_hold` 或 `desk_unavailable` 时先重新读取收件箱和游戏状态。停点作用于接入的点击、按键和回合提交入口，已发出的动作无法撤回。复合操作可能只完成一部分。关闭网页、写入日志失败或重启程序都不构成重发命令的理由。
- 收尾时处理完指导及停点，设置 `online:false`，从游戏主菜单执行 `play.py close` 并核对恢复结果。如进程已经退出而仍有待恢复配置，按 Bridge 指南执行 `play.py restore`。最后运行 `launcher.py stop`。

## 魔典、附魔与帝权

顶栏打开最近一次记录。决策标题上方和决策簿卡片下方的入口打开那条决定发布时的进度。同一回合内发生的两次变化可以分别保存。鼠标悬停、键盘聚焦或触摸条目，即可查看对应的说明。决策簿的「只看待答」筛选尚未留言的问题，发布决定时可用 `needsAnswer` 明确指定是否需要反馈。

进度由主控提供。以下条目和说明均为虚构示例，沿用上面的 `demo`。先登记进度，再用**新编号**发布决定。旧决定不会补上后来的数据。

```powershell
@'
{
  "op":"progress",
  "catalog":{
    "book":{"name":"纸舟魔典","kind":"魔典","tier":1,"desc":"示例魔典。"},
    "sail":{"name":"纸帆术","kind":"单位附魔","group":"纸舟魔典","desc":"为纸舟加一面帆。"},
    "ink":{"name":"浮墨术","kind":"战术法术","group":"纸舟魔典","desc":"在河面留下标记。"},
    "dock":{"name":"书港","kind":"帝国技能","desc":"允许修建书港。"},
    "post":{"name":"纸鸢驿站","kind":"帝国技能","desc":"向河岸传递消息。"}
  },
  "snapshot":{
    "turn":2,
    "tomes":[{"id":"book","status":"selected","research":["sail"],"researching":"ink"}],
    "active":[],
    "empire":{"picked":["dock"],"available":["post"]}
  }
}
'@ | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"publish","focus":true,"data":{"id":"dock","turn":2,"title":"先派纸舟探路","action":"前往书港","why":"先确认河道是否通畅"}}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"progress","patch":{"turn":3,"active":{"add":["sail"]},"empire":{"picked":{"add":["post"]}}}}' | python -B -X utf8 "$desk/operator_room.py" demo
'{"op":"progress-get"}' | python -B -X utf8 "$desk/operator_room.py" demo
python -B -X utf8 "$desk/launcher.py" open demo
```

第 2 回合决定里，纸帆术研究完成，附魔数仍为 0，纸鸢驿站已解锁未选。顶栏第 3 回合记录里，附魔数为 1，驿站已选。关闭演示用 `python -B -X utf8 "$desk/launcher.py" stop demo`。

- `catalog` 以唯一 ID 索引显示名和说明。实际使用时将本地游戏原文作为纯文本填入 `desc`。目录跨记录共用，改说明会同步影响旧卡片。需要保留原文本时给新版条目分配新 ID。
- `tomes[].status` 为 `selected` 或 `completed`。`research` 列出已研究条目，`researching` 为正在研究的条目。通用与文化研究可用保留 ID `general` 单独分组，不计入魔典数量。`active` 只记录实际生效的项目。中文 `kind` 中的「附魔」「种族」「世界」等字样决定分组。`empire.picked` 为已选，`available` 为已解锁未选。可在 `notes` 字符串数组里标注有待核实的数据。
- `snapshot` 整体替换进度。`patch` 按魔典 ID 更新，研究、附魔和帝权列表可传完整数组或 `add`、`remove` 增量。先读 `progress-get`，再把返回的 `current` 作为顶层 `base` 提交，可拒绝过时的更新。也可在首次 `publish` 的顶层 `progress` 对象中附上 `patch`，与决定同时提交。补写结果不会改变原进度。
- 也可将 `catalog` 与 `snapshot` 对象分别存为战局目录里的 `progress/catalog.json`、`progress/snapshot.json`，用 `{"op":"progress"}` 导入。可选图标存为 `progress/icons/<标识>.png`，将不含扩展名的标识填入条目的 `icon`。标识只用英文字母、数字、连字符和下划线。未提供图标时显示文字徽记。这些文件留在本地数据目录，发布时不要打包。

## 可选视频

在当前 Python 环境安装带编码器的 PyAV。Windows x64 上测试过 Python 3.12、PyAV 15.1 和 Pillow 13。浏览器需支持 Media Source Extensions 和 H.264，例如近期版 Edge 或 Chrome。

```powershell
python -m pip install --only-binary=:all: av
```

当前局已有决定且 `online:true` 时，点击「看实况」。服务核对 Bridge 会话、受支持的游戏版本、进程、窗口和独立的 AoW4Agent 桌面，只采集 1902×1233 的游戏客户区。身份不符或缺少依赖时停止取景。实况不采集系统音频，不写视频文件。优先使用 NVENC，可用时回退到 libx264。省资源、均衡、高帧率三档的目标上限分别为 8、18、30 帧每秒，实际速度取决于采集和编码。关掉实况或切到后台标签会停止传输。暂停观看不会暂停游戏。

## 本地数据与测试

- 默认数据目录为 `~/.aow4/warroom/<编号>/`。其中 `desk/` 为数据库和本地服务登记，`agent/` 为 Bridge 会话与配置备份，`game/lean-log/` 为观测，`game/frames/` 为可选画面。浏览器草稿留在本机。画面可能占用大量磁盘，建议只在需要标注、复盘或核对曲线时留图。
- 可用 `AOW4_WARROOM_HOME` 更换数据目录，`AOW4_WARROOM_PORT` 更换起始端口，另两种模式顺延 1、2。目录应在仓库之外。使用相同的环境启动页面和主控。独立放置本工具时，用 `AOW4_BRIDGE_DIR` 指向可信的 Bridge 仓库根目录。游戏安装位置可设 `AOW4_GAME_DIR`，用户配置可设 `AOW4_DATA_DIR`。不要将 `AOW4_AGENT_DIR` 预设到另一局。
- 本工具仅监听 127.0.0.1。只在可信本机使用，不要通过端口转发、反向代理或隧道开放给外部。战局数据库、留言、本地路径、配置备份、截图和游戏存档均为私人数据，发布时只提交源码、测试和说明。
- 从仓库根目录运行以下测试。测试在随机回环端口短暂打开临时战局，不启动游戏。Node.js 用于前端行为测试，PyAV 和 Pillow 用于媒体测试。缺少可选依赖时请检查跳过项。

```powershell
python -B -X utf8 -m unittest discover -s tools/warroom
```
