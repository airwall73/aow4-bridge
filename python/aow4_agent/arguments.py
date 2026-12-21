"""CLI grammar. The machine-readable schema and help are generated from the same parser."""
from __future__ import annotations

import argparse
import math
from . import GameError, __version__


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise GameError("usage", message, usage=self.format_usage().strip())


def bounded(low, high, convert=int):
    def check(value):
        data = convert(value)
        if not low <= data <= high or not math.isfinite(data):
            raise argparse.ArgumentTypeError(f"expected {low}..{high}")
        return data
    check.schema = {"type": "integer" if convert is int else "number", "minimum": low, "maximum": high}
    return check


def common():
    p = Parser(add_help=False, allow_abbrev=False)
    p.add_argument("--pretty", action="store_true", help="缩进输出 JSON")
    p.add_argument("--json", action="store_true", help="默认输出 JSON")
    p.add_argument("--full", action="store_true", help="包含当前画面全部 OCR 文本和坐标")
    p.add_argument("--shot", action="store_true", help="附带一张当前游戏窗口截图")
    p.add_argument("--image", metavar="FILE.png", help="截图写入指定的 PNG 文件")
    p.add_argument("--guard", metavar="TOKEN", help="对比上一次观察的 guard，防止重复操作")
    p.add_argument("--if-turn", type=bounded(1, 9999), help="仅在这个回合执行")
    p.add_argument("--if-screen", help="仅在这个页面执行")
    return p


def parser():
    p = Parser(prog="aow4", description="AoW4 单人游戏代理 · 独立窗口桌面 · 默认输出一个 UTF-8 JSON 对象",
               parents=[common()], allow_abbrev=False)
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", metavar="COMMAND", required=True)

    def add(name, help_):
        return subs.add_parser(name, help=help_, description=help_, allow_abbrev=False)

    def timeout(cmd, default):
        cmd.add_argument("--timeout", type=bounded(.5, 900, float), default=default, metavar="SEC",
                         help=f"等待上限，默认 {default} 秒")

    def point(cmd):
        cmd.add_argument("x", type=int)
        cmd.add_argument("y", type=int)
        cmd.add_argument("--from-width", type=bounded(1, 16384), help="如观察图等比缩放了，指定缩放后的宽度")

    def target(cmd):
        cmd.add_argument("label", help="可见文字，默认精确匹配")
        cmd.add_argument("--contains", action="store_true", help="允许唯一的子串匹配")
        cmd.add_argument("--nth", type=bounded(1, 999), help="多项匹配时按从上到下、从左到右的顺序选择")

    add("doctor", "核对游戏、配置、桌面、语言包和运行中的会话")
    cmd = add("capacity", "只读采样 Windows 系统内存与 AoW4 工作集，按历史峰值估计再开一份的余量")
    cmd.add_argument("--samples", type=bounded(1, 120), default=1, help="采样数，间隔一秒")
    cmd.add_argument("--reserve", type=bounded(0, 65536), default=2048, help="计算保留的物理和提交余量，单位 MiB")
    cmd = add("lessons", "离线检索、追加或修订有证据的经验，经验文本不会被执行")
    group = cmd.add_subparsers(dest="mode", required=True)
    query = group.add_parser("search", allow_abbrev=False)
    query.add_argument("--screen", help="屏幕名称，例如 tactical")
    query.add_argument("--tags", help="英文逗号分隔，匹配任一标签")
    query.add_argument("--text", default="", help="空格分词，全部出现")
    query.add_argument("--limit", type=bounded(1, 50), default=4)
    group.add_parser("list")
    group.add_parser("history").add_argument("id")
    edit = group.add_parser("learn", allow_abbrev=False)
    edit.add_argument("file", help="UTF-8 JSON 单条或数组，清单应先复核")
    edit.add_argument("--replace", action="store_true", help="允许修订已有条目，需 revision_note")
    cmd = add("skills", "离线列出可执行技能与契约，独立于经验文字")
    cmd.add_argument("name", nargs="?", help="只显示指定技能")
    cmd.add_argument("--screen", help="只列适用于当前屏幕的技能")
    cmd = add("turn", "当前决策、摘要与最近证据，默认不发送游戏输入")
    mode = cmd.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="从 map 打开研究与两张列表，检查同回合并回到地图")
    mode.add_argument("--from-json", help="离线压缩一份先前的 CLI 结果，不沿用其令牌")
    cmd.add_argument("--tags", help="用英文逗号分隔的相关经验标签")
    cmd.add_argument("--task", help="附上指定任务的简明进度")
    cmd = add("task", "校验、执行、检查及恢复同一回合的依赖计划")
    group = cmd.add_subparsers(dest="mode", required=True)
    for name in ("plan", "run"):
        group.add_parser(name, allow_abbrev=False).add_argument("file", help="UTF-8 计划路径")
    group.add_parser("list")
    group.add_parser("status").add_argument("id")
    recover = group.add_parser("resume", allow_abbrev=False)
    recover.add_argument("id")
    recover.add_argument("--ack", help="明确确认 review 所在的节点 ID")
    recover.add_argument("--note", help="写入实际复核证据，不能覆盖未确认动作")
    stop = group.add_parser("abandon", allow_abbrev=False)
    stop.add_argument("id")
    stop.add_argument("--note", required=True, help="保留中止原因，不改动游戏")
    add("schema", "输出机器可读的命令清单、参数和页面建议")
    cmd = add("launch", "以窗口模式启动独立桌面的游戏，已有会话则复用")
    timeout(cmd, 150)
    cmd.add_argument("--allow-unknown-build", action="store_true", help="明确允许未标定的游戏版本")
    cmd = add("new-game", "在单人新游戏流程中选择未知界域、随机派系，停在第一个剧情或地图")
    timeout(cmd, 180)
    add("continue", "只确认当前的开场卷轴")
    add("observe", "读取局面、资源、回合和可选操作，不发送输入")
    add("state", "同 observe")
    add("actions", "读取当前决策、可见选项和下一步命令")
    cmd = add("screenshot", "只截取独立桌面的游戏客户区，无需 OCR")
    cmd.add_argument("file", nargs="?")
    cmd = add("analyze", "离线解析一张本地 AoW4 窗口截图，不连接游戏")
    cmd.add_argument("file")
    cmd.add_argument("--probe", type=int, nargs=2, metavar=("X", "Y"), help="读取截图中靠近原图坐标的悬浮提示")
    point(add("probe", "只悬停，不点击。读取附近的地形、移动消耗、攻击预估或单位提示"))
    cmd = add("history", "读取本局最近的游戏动作和界面信号")
    cmd.add_argument("--limit", type=bounded(1, 250), default=15)
    cmd.add_argument("--tactical", action="store_true", help="读取战术动作")
    cmd = add("lookup", "查本机游戏的简体中文条目和本地化键")
    cmd.add_argument("term")
    cmd.add_argument("--limit", type=bounded(1, 100), default=8)
    cmd.add_argument("--details", action="store_true", help="同时搜索说明")
    cmd = add("wait", "等指定页面出现，或只等待给定秒数再观察")
    cmd.add_argument("--screen")
    cmd.add_argument("--seconds", type=bounded(0, 300, float), default=1)
    timeout(cmd, 45)
    cmd = add("open", "按语义打开游戏面板")
    cmd.add_argument("panel", choices=["cities", "armies", "city", "research", "diplomacy", "quests",
                                      "heroes", "materials", "empire", "forge", "spells", "save", "load", "pause"])
    add("overview", "从未选中军队的地图打开两页概览，再返回地图")
    cmd = add("brief", "一次汇总当前回合的资源、研发、城市和军队，结束时返回地图")
    cmd.add_argument("--normal-speed", action="store_true", help="使用单条命令的常规界面等待时间")
    cmd = add("batch", "在一次连接中执行一组界面查询或游戏指令。遇到意外决策或错误即停。")
    cmd.add_argument("--step", action="append", required=True, metavar="COMMAND",
                     help="一个带参数的子命令。可重复 1 到 12 次，不执行 shell")
    cmd.add_argument("--normal-speed", action="store_true", help="使用单条命令的常规界面等待时间")
    add("cities", "显示并保留城市列表")
    add("armies", "显示并保留军队列表")
    cmd = add("city", "从城市列表选城、读取生产队列、建设或招募")
    group = cmd.add_subparsers(dest="mode", required=True)
    for name in ("info", "buildings", "units"):
        group.add_parser(name)
    listing = group.add_parser("routes", help="从当前城市查看贸易路线、容量和报价")
    listing.add_argument("--city", help="核对来源城市全名")
    route = group.add_parser("route", help="仅空闲募兵队列可建立贸易路线")
    route.add_argument("destination", help="唯一、完整的目的地名称")
    route.add_argument("--city", required=True, help="来源城市全名")
    govern = group.add_parser("govern", help="查看或设置城市自治")
    govern.add_argument("--annex", choices=["manual", "balanced", "value", "food", "production", "draft", "gold"])
    govern.add_argument("--production", choices=["on", "off"])
    for name in ("open", "build", "recruit"):
        group.add_parser(name).add_argument("selector", help="当前可见序号或精确名称")
    cmd = add("army", "选军、查看单位、移动、探索、警戒")
    group = cmd.add_subparsers(dest="mode", required=True)
    for name in ("info", "next", "previous", "guard", "wait", "confirm"):
        group.add_parser(name)
    group.add_parser("select").add_argument("selector", type=bounded(1, 99))
    group.add_parser("unit").add_argument("index", type=bounded(1, 6))
    group.add_parser("explore").add_argument("value", choices=["on", "off"])
    move = group.add_parser("move")
    point(move)
    move.add_argument("--expect", choices=["move", "attack"],
                      help="右键前先悬停核验地形消耗或攻击预估。类型不符或无提示时不点击")
    cmd = add("research", "研究进度、可选研究和选卡")
    cmd.add_argument("mode", nargs="?", choices=["info", "list", "pick"], default="info")
    cmd.add_argument("selector", nargs="?", help="可见序号或名称")
    cmd.add_argument("--switch", action="store_true", help="允许切换当前研究")
    cmd = add("event", "按序号或可见名称选择剧情选项")
    cmd.add_argument("selector")
    add("ack", "只确认通知里的“好”或任务结果中的“关闭”")
    cmd = add("contact", "与新遇到的领袖交谈、送礼、威胁或告别")
    cmd.add_argument("greeting", choices=["leave", "talk", "gift", "threaten"])
    cmd = add("inspect", "悬停检查选项提示，不点击")
    cmd.add_argument("selector")
    cmd = add("tome", "翻看或确认当前魔典，可在选择前核对名称")
    group = cmd.add_subparsers(dest="mode", required=True)
    group.add_parser("next")
    group.add_parser("previous")
    group.add_parser("select").add_argument("name", nargs="?")
    cmd = add("combat", "尝试按战斗界面按钮操作")
    group = cmd.add_subparsers(dest="decision", required=True)
    for name in ("auto", "manual", "retreat", "accept"):
        group.add_parser(name)
    group.add_parser("spells", help="战前设置自动战斗是否允许施法，不开战").add_argument(
        "spell_setting", choices=["on", "off"])
    cmd = add("tactical", "手动战斗中选择单位、移动、攻击、防御或结束战术回合")
    group = cmd.add_subparsers(dest="mode", required=True)
    for name in ("next", "defend", "end-turn", "toggle-auto"):
        group.add_parser(name)
    wait = group.add_parser("wait", help="只读等待对手交回控制，遇到决定、结算或超时立即返回")
    wait.add_argument("--timeout", type=bounded(1, 60), default=45, metavar="SEC")
    wait.add_argument("--after-round", type=bounded(1, 9999), help="刚提交的战术轮次")
    group.add_parser("ability").add_argument("slot", type=bounded(1, 9))
    for name in ("select", "move", "attack"):
        point(group.add_parser(name))
    point(add("empire", "在帝国发展页点击技能并核验解锁动作"))
    cmd = add("spell", "准备或发射法术，以游戏动作日志确认")
    group = cmd.add_subparsers(dest="mode", required=True)
    for name in ("prepare", "launch"):
        point(group.add_parser(name))
    for name in ("pick", "cast"):
        group.add_parser(name).add_argument("selector", help="右页可选法术或左页已准备法术的序号或名字")
    group.add_parser("cancel")
    add("next", "打开游戏的下一项待办（N）")
    cmd = add("end-turn", "提交一次结束回合，默认等到下回合或决策界面")
    timeout(cmd, 90)
    wait_options = cmd.add_mutually_exclusive_group()
    wait_options.add_argument("--wait", action="store_true", help="默认行为")
    wait_options.add_argument("--submit-only", action="store_true", help="拿到提交回执就返回")
    cmd = add("wait-turn", "等待已提交的回合，绝不重复提交")
    timeout(cmd, 90)
    add("clear-pending", "核对 --if-turn 后仅清除未收到执行回执的本地标记，不发送任何输入")
    cmd = add("advance", "有上限地推进回合，遇到未授权决策时停下")
    cmd.add_argument("--turns", type=bounded(1, 100), required=True)
    cmd.add_argument("--research-first", action="store_true", help="无研究时允许选择第一张研究卡")
    cmd.add_argument("--event", type=bounded(1, 20), help="遇到剧情时允许选择指定序号，越界就停止")
    cmd.add_argument("--auto-combat", action="store_true", help="允许自动战斗和接受战果")
    cmd.add_argument("--greet", action="store_true", help="遇到新领袖时允许选择再见")
    cmd.add_argument("--ack", action="store_true", help="允许确认通知里的“好”和“关闭”")
    cmd.add_argument("--tome-current", action="store_true", help="允许选择当前高亮的魔典")
    timeout(cmd, 90)
    cmd = add("save", "只创建新存档，并检查文件")
    timeout(cmd, 15)
    cmd = add("saves", "打开读档面板，列出可见战局和当前战局的存档")
    cmd.add_argument("--campaign", help="选择左栏战局序号或名称")
    cmd = add("load", "加载选中战局的可见存档，须显式允许丢弃当前进度")
    cmd.add_argument("--campaign", help="先选择并核验左栏战局序号或名称")
    cmd.add_argument("selector")
    cmd.add_argument("--discard", action="store_true")
    timeout(cmd, 150)
    add("back", "向游戏发送一次 Esc")
    for name, help_ in [("find", "定位文字，不点击"), ("choose", "点击一处文字")]:
        target(add(name, help_))
    for name, help_ in [("click", "点击客户区像素坐标"), ("hover", "显示悬浮提示"),
                        ("scroll", "滚动列表，正数向上，负数向下")]:
        cmd = add(name, help_)
        point(cmd)
        if name == "click":
            cmd.add_argument("--right", action="store_true")
        elif name == "scroll":
            cmd.add_argument("steps", type=bounded(-24, 24))
    cmd = add("key", "只向游戏窗口发送单键，支持方向键和 F1 到 F12")
    cmd.add_argument("key")
    cmd.add_argument("--hold", type=bounded(.03, 1.5, float), default=.08, metavar="SEC")
    cmd = add("close", "请求关闭本工具启动的游戏，并恢复显示设置")
    cmd.add_argument("--discard", action="store_true", help="明确允许从非主菜单退出，可能丢失当前进度")
    timeout(cmd, 30)
    add("restore", "游戏已退出时恢复启动前的六个显示选项")
    return p


def parse(argv):
    shared, rest = common().parse_known_args(argv)
    args = parser().parse_args(rest or ["observe"])
    vars(args).update(vars(shared))
    if args.command == "batch":
        from .batch import plan
        args.plan = plan(args.step)
        for step in args.plan:
            if args.normal_speed and step.command == "brief":
                step.normal_speed = True
    if args.command == "research" and ((args.mode == "pick") != (args.selector is not None)):
        raise GameError("usage", "Use research info, research list, or research pick INDEX|NAME.")
    if args.command == "scroll" and args.steps == 0:
        raise GameError("usage", "Scroll steps must be non-zero.")
    offline = ((args.command == "task" and args.mode not in ("run", "resume"))
               or (args.command == "turn" and args.from_json is not None))
    if args.command == "task" and args.mode in ("plan", "run"):
        from . import field, tasks
        args.plan = field.read_file(args.file, 64 * 1024)
        tasks.validate(args.plan)
    if offline or args.command in {"launch", "doctor", "capacity", "lessons", "skills", "restore", "history", "schema", "analyze", "lookup", "screenshot"}:
        if any((args.guard is not None, args.if_turn is not None, args.if_screen is not None)):
            raise GameError("usage", "This command has no state preconditions. Use observe first.")
    if args.guard == "" or args.if_screen == "":
        raise GameError("usage", "Empty state preconditions are not allowed.")
    return args


def grammar(p):
    output = {"usage": p.format_usage().strip().removeprefix("usage: "), "arguments": []}
    if p.description:
        output["description"] = p.description
    for option in p._actions:
        if isinstance(option, argparse._SubParsersAction):
            output["commands"] = {name: grammar(sp) for name, sp in option.choices.items()}
        elif option.dest != "help":
            arg = {"name": option.option_strings[0] if option.option_strings else option.dest,
                   "required": option.required, "flag": option.nargs == 0}
            if arg["flag"]:
                arg["type"] = "boolean"
            else:
                arg.update(getattr(option.type, "schema",
                                   {"type": "integer" if option.type is int else "string"}))
            if isinstance(option, argparse._AppendAction):
                arg["repeatable"] = True
                if option.dest == "step":
                    from .batch import ALLOWED, MAX_STEPS
                    arg.update(min_items=1, max_items=MAX_STEPS, commands=sorted(ALLOWED),
                               requires_screen=["back"], excluded=["open save", "open load", "tactical wait"])
            if option.default is not None and option.default != argparse.SUPPRESS:
                arg["default"] = option.default
            if isinstance(option.nargs, int) and option.nargs > 1:
                arg["count"] = option.nargs
            if option.choices:
                arg["choices"] = list(option.choices)
            if option.help:
                arg["help"] = option.help
            output["arguments"].append(arg)
    return output
