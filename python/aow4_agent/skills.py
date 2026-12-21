"""Typed, allowlisted single-turn operations. Lessons are data, never executable steps."""
from __future__ import annotations

import time
from types import SimpleNamespace

from . import GameError, batch, field
from .commands import point
from .control import pick
from .ocr import normalized

GOLD = (0, 99999)
SIDES = {"left": "name", "right": "name", "left_units": (1, 18), "right_units": (1, 99),
         "left_power": (1, 99999), "right_power": (1, 99999)}
PRODUCE = {"city": "name", "item": "name", "max_gold": GOLD, "reserve": GOLD}

# One schema supplies documentation, plan validation and execution constraints.
def spec(title, check, args=None, screen="map", effect=False, solo=False):
    return {"title": title, "entry": screen, "parameters": args or {}, "order": effect,
            "standalone": solo, "verify": check}


CATALOG = {
    "survey": spec("回合快照", "资源、研究和两张可见列表都来自同回合，返回地图。"),
    "inspect-city": spec("查看指定城市", "逐字核对城名和两条队列，空值保持未知，返回地图。",
                         {"city": "name"}),
    "inspect-spells": spec("查看已准备的法术", "仅列本页和就绪状态，返回地图。"),
    "reserve": spec("检查经济余量", "金、法力、帝权均达到下限才继续。",
                    {"gold": GOLD, "mana": GOLD, "imperium": GOLD}),
    "review": spec("等待外部判断", "在同回合地图显式确认该步骤及判断依据。",
                   {"question": "text"}),
    "queue-building": spec("让空闲的建筑队列开工", "锁定城名和空闲首项，限价并留足金。回执和同城首项一致才完成。",
                           PRODUCE, effect=True),
    "queue-unit": spec("让空闲的招募队列开工", "只招一队。查验同城首项和支出，不替换在训单位。",
                       PRODUCE, effect=True),
    "pick-research": spec("选定空闲研究", "不切换在研项目，回读已选名称。",
                          {"item": "name"}, effect=True),
    "move-order": spec("给当前部队一个移动指令", "验证战力、移动力和地形提示。收到命令后停下复核落点。",
                       {"strength": (1, 99999), "movement": (1, 999), "x": (0, 16383),
                        "y": (0, 16383), "width": (1, 16384)}, "army", True, True),
    "auto-battle": spec("限定参战双方后自动战斗", "必须读到双方名称、人数和战力。停在战果，不接受结果。",
                        SIDES, "battle", True, True),
    "apply-enchantment": spec("确认当前附魔", "核对法术名和维持费原文，只点一次，识别结果后停下。",
                              {"item": "name", "upkeep": "text"}, "unit_enchant", True, True),
}


def expect(ok, code, message, **details):
    if not ok:
        raise GameError(code, message, **details)


def same(actual, wanted):
    return bool(actual and wanted and normalized(actual) == normalized(wanted))


def validate_args(skill, args):
    params = CATALOG[skill]["parameters"]
    expect(type(args) is dict and set(params) == set(args), "invalid_plan",
           "Provide exactly the documented parameters.", skill=skill, required=list(params))
    for k, rule in params.items():
        v = args[k]
        if isinstance(rule, str):
            valid = (isinstance(v, str) and v == v.strip() and v.isprintable()
                     and 0 < len(v) <= (180 if rule == "text" else 64)
                     and (rule != "name" or not normalized(v).isdecimal()))
        else:
            valid = type(v) is int and rule[0] <= v <= rule[1]
        expect(valid, "invalid_plan", "Invalid argument.", skill=skill, argument=k)


def stock(c, key):
    value = (c.view.hud.get(key) or {}).get("stock")
    expect(type(value) is int and value >= 0, "resource_unknown", "Missing resource.", resource=key)
    return value


def return_to_map(c, turn):
    if c.view.scene in {"construction", "recruitment"}:
        c.back()
    if c.view.scene in {"city", "spells"}:
        c.back()
    c.check(turn=turn, screen="map")


def city(c, name, turn):
    c.require("city", "construction", "recruitment")
    c.check(turn=turn)
    panel = c.view.describe().get("city") or {}
    expect(same(panel.get("name"), name), "wrong_city", "City name missing or different.",
           expected=name, actual=panel.get("name"))
    return panel


def open_city(c, name, turn):
    c.select("cities", name)
    return city(c, name, turn)


def record_city(c, panel, turn):
    field.remember(c.session, {"screen": "city", "turn": turn, "city": panel}, {})


def find_offer(c, args, turn, units, key, idle):
    c.production(units)
    for page in range(4):
        c.require("recruitment" if units else "construction")
        panel = city(c, args["city"], turn)
        expect(same(panel.get(key), idle), "busy_queue", "Queue is no longer verifiably idle.",
               actual=panel.get(key))
        rows = c.view.choices
        if any(same(item.get("name"), args["item"]) for item in rows):
            return pick(rows, args["item"])
        if page == 3 or not rows:
            break
        c._input()
        c.window.wheel(*rows[-1]["at"], -6)
        time.sleep(.65)
        c.park()
    raise GameError("missing_item", "Requested item not found in the inspected rows.", item=args["item"])


def production(c, skill, args, turn, verify_only):
    units = skill == "queue-unit"
    key, idle = ("unit", "生产口粮") if units else ("building", "生产货品")
    panel = open_city(c, args["city"], turn)
    if same(panel.get(key), args["item"]):
        record_city(c, panel, turn)
        return_to_map(c, turn)
        return {"verification": "queue_readback" if verify_only else "already_current", "city": panel}
    expect(not verify_only, "unresolved_order", "The requested item is not visible. No order replayed.",
           actual=panel.get(key))
    expect(same(panel.get(key), idle), "busy_queue", "City queue occupied or unreadable.",
           actual=panel.get(key))
    offer = find_offer(c, args, turn, units, key, idle)
    cost = offer.get("gold")
    before = stock(c, "gold")
    expect(offer.get("dimmed") is False and type(cost) is int and 0 <= cost <= args["max_gold"]
           and before - cost >= args["reserve"], "price_guard", "Row disabled, price unclear or outside budget.",
           gold=before, cost=cost, reserve=args["reserve"], disabled=offer.get("dimmed"))
    receipt_count = len(c.receipts)
    c.production(units, args["item"])
    expect(len(c.receipts) > receipt_count, "unconfirmed", "Missing production receipt.")
    if c.view.scene in {"construction", "recruitment"}:
        c.back()
    after = city(c, args["city"], turn)
    if not same(after.get(key), args["item"]):
        time.sleep(.4)
        c.refresh()
        after = city(c, args["city"], turn)
    remaining = stock(c, "gold")
    expect(same(after.get(key), args["item"]), "unresolved_order", "Queue did not confirm the requested item.",
           actual=after.get(key))
    expect(before - remaining == cost, "price_changed", "Inspect the actual spend before continuing.",
           expected=cost, actual=before - remaining)
    record_city(c, after, turn)
    return_to_map(c, turn)
    return {"verification": "receipt_and_queue", "city": after, "gold_spent": cost, "remaining": remaining}


def check_battle(info, args, preview):
    required = SIDES if preview else ("left", "right", "left_units", "right_units")
    expect(all(same(info.get(k), args[k]) if isinstance(args[k], str) else info.get(k) == args[k]
               for k in required), "battle_mismatch", "Names, troop counts or power changed.",
           observed={k: info.get(k) for k in required})


def execute(c, step, turn, verify_only=False):
    skill = step["skill"]
    args = step.get("args", {})
    if skill == "auto-battle":
        if not verify_only:
            c.require("battle")
            check_battle(c.view.describe()["battle"], args, True)
            c.combat("auto")
        c.require("battle_result")
        report = c.view.describe()["battle"]
        check_battle(report, args, False)
        return {"verification": "battle_result", "battle": field.compact({"battle": report})["battle"],
                "accepted": False}
    if skill == "apply-enchantment":
        if not verify_only:
            c.require("unit_enchant")
            panel = c.view.enchantment or {}
            expect(same(panel.get("spell"), args["item"]) and panel.get("upkeep_text") == args["upkeep"],
                   "spell_mismatch", "Verify the name and upkeep text before casting.")
            label = c.choose_label("附魔")
            c.before_order()
            c.click(label.point, delay=1.05)
            c.wait_for(lambda v: v.scene not in {"unit_enchant", "unknown", "loading"}, timeout=10)
        c.require("unit_enchant_result")
        actual = (c.view.enchantment or {}).get("spell")
        expect(same(actual, args["item"]), "spell_mismatch", "Result spell name does not match.", actual=actual)
        return {"verification": "spell_result", "item": actual, "dismissed": False}
    if skill == "move-order":
        expect(not verify_only, "unresolved_order", "A movement receipt cannot prove arrival.")
        c.check(turn=turn, screen="army")
        army = c.view.army or {}
        expect(all(army.get(k) == args[k] for k in ("strength", "movement")), "selection_mismatch",
               "Selected army strength or movement differs.", selected=army)
        x, y = point(SimpleNamespace(from_width=args["width"], x=args["x"], y=args["y"]), c.window.size)
        c.movement(x, y, expect="move")
        return {"verification": "order_only", "target": [x, y], "arrived": None, "screen": c.view.scene}
    c.check(turn=turn, screen="map")
    if skill == "reserve":
        actual = {k: stock(c, k) for k in args}
        expect(all(actual[k] >= args[k] for k in args), "insufficient", "Resource floor not met.", stock=actual)
        return {"verification": "stocks", "stock": actual}
    if skill == "survey":
        result = batch.brief(c)
        field.remember(c.session, {"screen": "map", "turn": turn}, result)
        return {"verification": "same_turn", "visible_only": True, "research": result["research"],
                "cities": len(result["cities"]), "armies": len(result["armies"]), "resources": c.view.hud}
    if skill == "inspect-city":
        panel = open_city(c, args["city"], turn)
        record_city(c, panel, turn)
        return_to_map(c, turn)
        return {"verification": "named_panel", "city": panel}
    if skill == "inspect-spells":
        c.open_panel("spells")
        c.require("spells")
        prepared = field.compact(c.view.describe()).get("prepared", [])
        names = [i.get("name") for i in c.view.choices][:12]
        return_to_map(c, turn)
        return {"verification": "visible_page", "prepared": prepared, "visible": names}
    if skill in {"queue-unit", "queue-building"}:
        return production(c, skill, args, turn, verify_only)
    if skill == "pick-research":
        result = c.research_info() if verify_only else c.research(args["item"])["research"]
        expect(result.get("active") and same(result.get("name"), args["item"]),
               "unresolved_order", "Active research does not match.", research=result)
        if c.view.scene == "research":
            c.back()
        c.check(turn=turn, screen="map")
        field.remember(c.session, {"screen": "map", "turn": turn}, {"research": result})
        return {"verification": "research_readback", "research": result}
    raise GameError("invalid_plan", "This skill cannot run directly.")
