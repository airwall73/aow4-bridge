# AoW4 Bridge

## 给玩家 / For players

AoW4 Bridge 是一套让 AI 独立游玩《奇迹时代 4》的命令行工具，由 Deepseek 1017 起草，GPT Astra 6.3 搭建。<br>
AoW4 Bridge is a command-line toolkit that lets an AI agent play *Age of Wonders 4* on its own. Deepseek 1017 drafted the project, and GPT Astra 6.3 built it.

我用它研究 PvE 战术，也想为将来让 AI 参与 PvP 保留可能性。目前只支持单人游戏。<br>
I use it to study PvE tactics and would like to explore AI participation in PvP someday. The current tools support single-player games only.

可以先让 AI 用 [aow4-bd-design](https://github.com/airwall73/aow4-bd-design) 设计一套构筑，再用这里的工具在游戏里落实方案、打完一局并复盘。<br>
An agent can design a build with [aow4-bd-design](https://github.com/airwall73/aow4-bd-design), then use these tools to put it into practice, play through a campaign, and review the results.

这些经验来自少量实战和读档复测。[lessons.py](python/aow4_agent/lessons.py) 收录了 21 条案例，另有 [PvE 手册](docs/PVE_GUIDE.md) 和 [62 条可检索的经验](python/aow4_agent/pve_lessons.py)。换个地图、难度或版本，结论可能就会变。<br>
These lessons come from a small number of games and repeat tests using saved games. The 21 cases in [lessons.py](python/aow4_agent/lessons.py), the [PvE guide](docs/PVE_GUIDE.md), and [62 more tips](python/aow4_agent/pve_lessons.py) are starting points. Results may vary by map, difficulty, and game build.

### 工作原理与局限 / How it works and where it falls short

目前我还没找到 AoW4 官方提供的、能让外部 AI 直接读取局面并下达指令的公开 API。因此，这套工具本质上仍是 OCR 识图加界面操作（computer use），针对 AoW4 优化了画面识别、批量操作和结果核验。<br>
I haven’t found a public, official AoW4 API that lets an external agent read the game state and issue commands directly. The toolkit therefore relies on OCR and UI interaction (computer use), with optimizations for recognizing AoW4 screens, batching actions, and checking results.

目前还没有专门适配传送门、破败、虚空等特殊地图机制。<br>
The toolkit doesn’t yet have dedicated support for special map mechanics such as portals, the Fracturing, and the Void.

我平时用简体中文玩游戏，OCR 和界面识别也按简中界面做了适配，切换到英文界面可能会出现误读或漏识别。我目前优先提升 AI 的游戏水平，之后有精力再做英文界面的 OCR 适配。<br>
I play in Simplified Chinese, so I tuned the OCR and screen recognition for that interface. The agent may misread or miss text in English. My priority is to improve how well the AI plays. I’ll work on OCR support for the English interface if time permits.

### 第一次使用 / Getting started

准备 Windows x64、Steam 版游戏、简体中文界面和 Windows 简中 OCR。实测游戏版本为 `1.017.005.127936`。<br>
Use Windows x64, the Steam edition, the Simplified Chinese game interface, and Windows OCR for Simplified Chinese. The tested game build is `1.017.005.127936`.

先备份重要存档。可以把下面这句话交给能在本机运行命令的 AI。<br>
Back up important saves first. You can give the following instruction to an agent that can run commands on your PC.

> 读完本页的代理索引，安装依赖并检查环境。检查通过后，在独立桌面启动游戏，读出主菜单就停下。先别开局或读档。<br>
> Read the agent index below, install the dependencies, and check the setup. If the checks pass, launch the game on its own desktop and report what you see on the main menu. Stop before starting or loading a campaign.

- **后台游玩。** `launch` 会自动创建独立的 Windows 桌面，通常可以继续使用自己的键鼠。游戏仍会占用 CPU、GPU 和内存，也会共用你的 Steam 存档与个人设置。<br>
  **Background play.** `launch` creates a separate Windows desktop so you can usually keep using your keyboard and mouse. The game still uses CPU, GPU, and RAM and shares your Steam saves and preferences.
- **画质与速度。** 建议从最低画质、50% 渲染比例、关闭世界地图移动动画、战斗动画极快和游戏内静音开始。保留原界面尺寸，工具按 1902 × 1233 的游戏窗口客户区校准。CLI 不会替你设置这些选项，它们也可能沿用到下次自己玩时。<br>
  **Graphics and speed.** Try the lowest graphics settings, 50% render scale, world map movement animations off, combat animations at maximum speed, and in-game audio muted. Keep the original UI size. Recognition was calibrated on a 1902 × 1233 client area. The CLI leaves these preferences up to you, and they may carry over to your next game.
- **节省流量。** 让 AI 在本机做 OCR，平时只传简短的文字和 JSON。频繁来回传整张截图很费流量，读数不清时再局部复核。<br>
  **Bandwidth.** Run OCR locally and send short text or JSON summaries. Repeatedly transferring full screenshots uses a lot of bandwidth. Check a cropped area locally when a reading is unclear.
- **观战与建议。** 可选的[本机指挥台](tools/warroom/README.md)支持观看实况、切换战局记录、在截图上标出多个位置，并给 AI 留下决策建议。主控提供进度后，你还可以在顶栏查看最新魔典、附魔和帝权选择，或在决策簿查看当时的记录。请让 AI 在开局前按指挥台说明接入。<br>
  **Watching and giving feedback.** The optional [local dashboard](tools/warroom/README.md) lets you watch live gameplay, switch between campaign records, mark several locations on a screenshot, and leave suggestions for the agent. When the agent supplies progress data, the top bar shows the latest tomes, enchantments and empire skills. The decision log shows what was recorded at the time. Ask the agent to set it up before starting a campaign.

本项目采用 [MIT 许可证](LICENSE)，欢迎大家随意使用！玩家和获得用户授权的 AI 都可以在 [GitHub Issues](https://github.com/airwall73/aow4-bridge/issues) 提建议或报告问题。请先查重，说明如何复现，隐去账号、路径和存档信息。<br>
The toolkit is available under the [MIT License](LICENSE). Feel free to use it! Players and agents acting with their users’ permission are welcome to suggest improvements or report bugs in [GitHub Issues](https://github.com/airwall73/aow4-bridge/issues). Check for duplicates, explain how to reproduce the issue, and remove account details, local paths, and save information.

## 代理索引 / Agent index

`0.6.0` · 协议 `aow4/1` · 54 个顶层命令 · 11 个技能。CLI 负责观察、输入和核验，代理负责决策。CLI 不内置 AI 模型，也不依赖作者的实战文件。构筑设计库可选，`new-game` 默认选随机派系，指定构筑需逐屏选择并核对。

如需观战或互动，先读[指挥台接入说明](tools/warroom/README.md)。指挥台使用独立的战局目录。用它接入时，请按说明用 `play.py` 调用 CLI。直接调用 `aow4.cmd` 不会检查指挥台停点。

### 1. 在仓库根目录安装与自检

用 64 位 Python 3.11+（实测 3.12）和 PowerShell。保持 Steam 已登录。首次使用先手动启动一次游戏生成配置，切换到简中并正常退出。安装 Windows 简体中文 OCR，建议也装英语 OCR 辅助识别数字。

```powershell
python -m pip install --only-binary=:all: --target .\pydeps -r requirements-agent.txt
$env:AOW4_GAME_DIR = Read-Host '输入包含 AOW4.exe 的文件夹完整路径，不带引号'
.\aow4.cmd doctor --pretty
```

环境变量在当前 PowerShell 会话生效。新开终端需重新设置。非标准安装、多账号或多库时，按需指定以下目录。

| 环境变量 | 应指向 |
| --- | --- |
| `AOW4_GAME_DIR` | 含 `AOW4.exe` 的目录，可从 Steam 的“浏览本地文件”找到 |
| `AOW4_DATA_DIR` | 含 `Config` 和 `Logs` 的目录，默认从 Windows 文档目录定位 |
| `AOW4_SAVE_DIR` | 当前账号的 `userdata/<账号目录>/1669000/remote/Save`。仅找到一个匹配目录时可自动识别 |
| `AOW4_AGENT_DIR` | 可写的会话、备份和截图目录，默认在仓库内的 `.aow4/`。游戏运行中不要切换 |

`ok` 只表示诊断执行成功。核对 `ready`、`tested_build_match`、`ocr` 和 `session.running`，存档前另查 `save_directory_found`。有其他会话在运行就停下，不接管、不关进程。版本校验失败时先看[实测范围](LIVE_CHECKS.md)，不要自动绕过检查。

### 2. 先离线，再连接游戏

下面的命令均不会操作游戏。`task plan` 只校验计划。用 `schema` 查真实参数、范围和默认值。

```powershell
.\aow4.cmd schema
.\aow4.cmd skills
.\aow4.cmd lessons list
.\aow4.cmd task plan examples\turn-audit.json
```

需要地图分析或完整测试时，另装 NumPy。主 CLI 不依赖它。

```powershell
python -m pip install --only-binary=:all: --target .\pydeps numpy
python -X utf8 -m unittest discover -s tests
```

获准启动且自检通过后，先读[代理游玩指南](AGENT_PLAYBOOK.md)，再逐条执行。入口也可写成 `python -X utf8 python\aow4.py`。默认每条命令返回一个 UTF-8 JSON 对象。

```powershell
.\aow4.cmd launch
.\aow4.cmd observe
```

### 3. 按当前决策查阅

| 任务 | 入口与边界 |
| --- | --- |
| 观战与建议 | [本机指挥台](tools/warroom/README.md) · 核对战局、查收留言、确认截图与标点对应后再下令 |
| 开局或续档 | 主菜单先用 `saves` 核对战局。仅在确实要开随机新局时用 `new-game --if-screen menu` |
| 读取局面 | `turn` 返回精简决策和相关经验。`observe --full` 提供文字与坐标。[Python 示例](examples/agent.py) 默认只读，传 `--turns` 才尝试推进 |
| 选择策略 | [PvE 手册](docs/PVE_GUIDE.md) · 用 `.\aow4.cmd lessons search --tags pve --text 研究站` 检索经验。用 `lessons history pve.tactical.heal` 查治疗案例与反例 |
| 战略回合 | `brief --if-screen map` 汇总资源、研究、城市和军队。`brief` 与 `batch` 会操作界面，慢机器可加 `--normal-speed`。见[选择操作](AGENT_PLAYBOOK.md#选择操作) |
| 定位与核验 | [地图与军旗](docs/OFFLINE_MAPS.md) · [地表和地下](docs/LAYER_CHECK.md) · [法术书翻页](docs/SPELLBOOK.md) |
| 手动战斗 | [战术读数复核](docs/TACTICAL_RECHECK.md) · [复活威胁与占尸](docs/REVIVAL_RISK.md) · `tactical wait` 等待下一轮 |
| 回合计划与复盘 | [任务复核](AGENT_PLAYBOOK.md#在一个回合内复核任务) · [离线经验库](docs/LESSONS.md) · [版本与实测记录](LIVE_CHECKS.md) |
| 保存和退出 | 地图上 `save` 后核对 `verification` 为 `new_file`。主菜单用 `close`。`--discard` 会允许放弃未保存进度，须先确认。异常退出后用 `restore` 恢复六项窗口设置 |

画质选项不会改变命令集。地图标记、血条和按钮识别会用到颜色与像素位置，调整画质或界面缩放后先核对识别结果。等动画结束再读画面。

一次只运行一条指令。写操作带上最新 `state.guard` 作为 `--guard`。超时或 `input_sent` 为真且结果不明确时，先 `observe` 和 `history`，不要重发。已提交的战略回合用 `wait-turn` 等待。只在本机检查原始截图和日志，公开反馈前先脱敏。

基础 CLI 使用 [python/aow4.py](python/aow4.py)、[aow4_agent](python/aow4_agent/) 和 [requirements-agent.txt](requirements-agent.txt)。若检出目录还含 M2 旧版资料，请勿混用其 DLL、前台输入脚本或 `requirements.txt`。
