"""Tactical mode uses its own player numbering and rounds."""
from __future__ import annotations

import re
import time

from . import GameError
from .health_text import plain_health
from .ocr import normalized, read
from .vision import TACTICAL_STOPS, fraction, text_of

LOCAL_SIDE = 0


def is_tactical(f, *, arrows_only=False):
    # Two lit arrows and dark gaps identify the playback panel without text.
    # Only the ordinary path may fall back to a bright toggle plus a label.
    gaps = (1640, 1695, 1720, 1762, 1821)
    if sum(max(f.pixel(x, 62, "rt")) < 26 for x in gaps) < 4:
        return False
    return sum(max(f.pixel(x, 62, "rt")) > 75 for x in (1667, 1732, 1794)) >= 2 or (
        not arrows_only and max(f.pixel(1856, 62, "rt")) > 100
        and f.has("下一单位", "结束回合", "切换自动战斗"))


def confirmation_scene(f):
    if not f.has("是否确定", "防御模式", "可以行动的单位", "撤退区域", "离开战场", "撤退最后",
                 "宣布胜利", "逃离战场"):
        # A shaded world behind the modal can defeat full-frame OCR.
        for x in (505, 675, 1110):
            r, g, b = f.pixel(x, 260, "cc")
            if min(g, b) - r < 14:
                return None
    message = text_of(f.crop(403, 233, 1503, 560, "cc"))
    # The withdrawal warning shades the playback arrows. It must never be
    # treated as the end-round prompt, whose affirmative button is automatic.
    warning = message + " " + text_of(f.in_box(403, 233, 1503, 560, "cc"))
    if (("撤退区域" in warning and "离开战场" in warning) or
            ("撤退最后" in warning and "输掉战斗" in warning)):
        return "tactical_retreat"
    # A rout's affirmative button can occupy the same position as "end round".
    # Never let a mixed OCR reading automatically settle the battle.
    if "宣布胜利" in warning or "敌人正在逃离战场" in warning:
        return "tactical_rout"
    if all(part in message for part in ("结束回合", "可以行动的单位", "防御模式")):
        return "tactical_confirm"


def confirm_defense(f):
    return confirmation_scene(f) == "tactical_confirm"


def rout_labels(f):
    """Verify the two one-character labels only for an explicit choose command."""
    from PIL import Image, ImageChops
    from .ocr import Line

    if f.image.size != (1902, 1233) or f.image.mode != "RGB":
        return []
    dialog = f.crop(403, 233, 1503, 560, "cc")
    message = text_of(dialog)
    if not ("宣布胜利" in message and "敌人正在逃离战场" in message):
        return []
    labels = [s for s in dialog if s.text in {"是", "否"} and 461 <= s.y <= 515]
    if labels:
        return labels if (len(labels) == 2 and
                          all(line.text == word and abs(line.x-x) < 12
                              for line, word, x in zip(sorted(labels, key=lambda s: s.x),
                                                       "是否", [769, 1132]))) else []
    # Full-window OCR can miss both lone characters. Read both real button
    # crops together, then in reverse to guard against a guessed phrase.
    strips, result = [], []
    for x, word in ((769, "是"), (1132, "否")):
        tile = f.image.crop((x-10, 474, x+10, 502))
        r, _, b = tile.split()
        box = ImageChops.darker(r, b).point(lambda v: 255 if v >= 148 else 0).getbbox()
        if not box or not (13 <= box[2]-box[0] <= 19 and 13 <= box[3]-box[1] <= 19):
            return []
        strips.append(tile.convert("L"))
        result.append(Line(word, x-10+box[0], 474+box[1], x-10+box[2], 474+box[3]))
    for order, expected, zoom in ((strips, "是否", 2.5), (strips[::-1], "否是", 3.5)):
        sheet = Image.new("L", (192, 39))
        for i, tile in enumerate(order*4):
            sheet.paste(tile, (8+i*22, 5))
        if "".join(line.text for line in f.reader(sheet, None, zoom)) != expected*4:
            return []
    return result


def _targeting_card(f):
    """Stable, bottom-centred evidence when the text over terrain flickers."""
    def centered(rows, y):
        cx, cy = f.at(951, y, "cb")
        hits = [s for s in rows if abs(s.y-cy) <= 7*f.s]
        if len(hits) == 1 and abs(hits[0].x-cx) <= 12*f.s:
            return normalized(hits[0].text)
        return ""

    if centered(f.crop(788, 1140, 1124, 1227, "cb"), 1191) != "取消":
        return None
    # A short card gives an explicit target. A taller summon card instead
    # repeats the summon in its body and duration. A spell name, Cancel
    # alone or a missing round number is not evidence of a decision.
    card = f.crop(670, 1005, 1230, 1156, "cb", zoom=1.75)
    title, body, last = (centered(card, y) for y in (1035, 1084, 1131))
    if not title and last.startswith("指定") and any(w in last for w in ("单位", "框格", "目标")):
        title, body = body, ""
    elif not ("召唤" in body and "召唤" in last and "持续" in last and "回合" in last):
        return None
    if re.fullmatch(r"[\u4e00-\u9fff]{2,14}", title):
        return " ".join(filter(None, (title, body, last)))


def tactical_scene(f):
    # Playback arrows stay visible in both spell overlays. Full-frame OCR can
    # be completely empty while the local targeting and cancel labels are sharp.
    control = text_of(f.crop(788, 1140, 1124, 1227, "cb"))
    if "关闭" in control and "战斗法术" in text_of(f.crop(811, 78, 1100, 140, "ct")):
        return "tactical_spells"
    if "取消" in control:
        prompt = text_of(f.crop(799, 780, 1095, 894, "cb"))
        if any(s in prompt for s in ("指定", "目标", "施放法术")) or _targeting_card(f):
            return "tactical_targeting"
    return "tactical"


def heart_offsets(f):
    # A heart spans about 25 px at the reference resolution. Its centre can
    # shift when the hero gains more abilities. Bridge tiny gaps in the icon.
    spans = []
    for x in range(741, 452, -1):
        r, g, b = f.pixel(x, 1203, "cb")
        if r > 135 and r > 1.65*g and r > 2*b:
            if not spans or spans[-1][0]-x > 3:
                spans.append([x, x])
            else:
                spans[-1][0] = x
    return [round((l+r)/2)-720 for l, r in spans if 14 <= r-l <= 32]


def _health(f, dx):
    # A cyan bonus can separate the current HP from the slash. A partial
    # OCR line could otherwise report the bonus alone as the numerator.
    strip = f.image.crop(f.region(740+dx, 1185, 842+dx, 1224, "cb")).convert("RGB")
    pixels = strip.tobytes()
    cyan = sum(min(g, b) > max(100, r+75) and abs(g-b) < 22
               for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3]))
    if cyan >= 30*f.s*f.s:
        try:
            readings = []
            for channel in (strip.getchannel("G"), strip.convert("L")):
                ink = channel.point(lambda x: min(255, max(0, int((x-35)*1.6)))).resize((122, 39))
                lines = read(ink, None, 4, "en-US")
                readings.append(normalized(text_of(lines)))
            m = re.fullmatch(r"(\d{1,3})\(\+(\d{1,3})\)/(\d{2,3})", readings[0])
            if m and readings[0] == readings[1]:
                current, temporary, maximum = map(int, m.groups())
                if 0 < temporary <= current <= maximum:
                    return {"hp": [current, maximum], "temporary_hp": temporary}
        except (GameError, OSError):
            pass
        return {"hp": None}

    # With the calibrated HUD, insist on the count of digits actually visible
    # on each side of the slash. In particular 5/205 is not a read of 205/205.
    counts, pair = plain_health(strip) if f.image.size == (1902, 1233) else (None, None)
    if pair is not None:
        return {"hp": pair}
    # Reject clipped fragments such as 4/8 from the original 34/80.
    regions = ((730, 1050, 900, 1233, 4), (741, 1190, 817, 1233, 5),
               (741, 1190, 817, 1233, 2),
               (741, 1190, 817, 1233, 2.5), (730, 1135, 899, 1230, 1.8),
               (735, 1187, 848, 1228, 2.5), (725, 1160, 927, 1230, 1.8),
               (740, 1185, 862, 1224, 1.8))
    votes = []
    try:
        for l, t, r, b, zoom in regions:
            area = f.region(l+dx, t, r+dx, b, "cb")
            for s in read(f.image, area, zoom/f.s, "en-US"):
                if s.y < f.at(0, 1182, "cb")[1] or "+" in normalized(s.text):
                    continue
                pair = fraction(s.text)
                if not pair or not (0 <= pair[0] <= pair[1] and pair[1] >= 10):
                    continue
                if not counts:
                    return {"hp": pair}
                if tuple(len(str(v)) for v in pair) == counts:
                    votes.append(pair)
                    if len(votes) == 2:
                        return {"hp": pair if votes[0] == votes[1] else None}
                    break
    except (GameError, OSError):
        pass  # English OCR is optional.
    return {"hp": None}


def hit_points(f, dx):
    return _health(f, dx)["hp"]


def unit(f):
    positions = ((593, 1046), (637, 1037), (680, 1047))
    offsets = heart_offsets(f)
    for dx in offsets or [0]:
        colors = [f.pixel(x + dx, y, "cb") for x, y in positions]
        if all(min(c) >= 200 or max(c) < 35 for c in colors):
            break
    else:
        return None
    ap = sum(min(c) >= 200 for c in colors)
    if not offsets and ap == 0:
        return None
    names = f.crop(730 + dx, 1058, 1040 + dx, 1120, "cb", zoom=2.5)
    name = next((s.text.rstrip("·．,，。") for s in names if re.search("[\u4e00-\u9fff]{2}", s.text)), None)
    if not name and not ap:
        return None
    return {"name": name, "ap": ap, **_health(f, dx)}


def enemy_flags(f):
    """Approximate centres of red banners, not unit hexes. Dismiss UI and large red terrain."""
    from PIL import ImageChops as C, ImageFilter

    width, height = round(f.w / (2*f.s)), round(f.h / (2*f.s))
    red, green, blue = f.image.resize((width, height)).split()
    mask = C.darker(C.subtract(red, green).point(lambda x: 255 if x > 61 else 0),
                    C.subtract(red, blue).point(lambda x: 255 if x > 65 else 0))
    mask = C.darker(mask, green.point(lambda x: 255 if x < 53 else 0))
    mask = mask.filter(ImageFilter.MaxFilter(3))
    if mask.histogram()[255] > 50000:
        return []
    packed = mask.tobytes()
    indices = {m.start() for m in re.finditer(b"\xff", packed)}
    out = []
    while indices:
        todo = [indices.pop()]
        cluster = []
        while todo:
            p = todo.pop()
            cluster.append(p)
            for q in (p + 1, p - 1, p + width, p - width):
                if q in indices:
                    todo.append(q)
                    indices.remove(q)
        if 270 < len(cluster) < 1024:
            x0, x1 = min(i % width for i in cluster), max(i % width for i in cluster)
            y0, y1 = min(i // width for i in cluster), max(i // width for i in cluster)
            if 13 < x1-x0 < 33 and 12 < y1-y0 < 35 and 45 < y0+y1 < height*2-206:
                if x0+x1 < width*2-300 or y0+y1 > 112:
                    out.append([round((x0+x1)*f.s), round((y0+y1)*f.s)])
    return sorted(out, key=lambda p: (p[1], p[0]))


def describe(view):
    f = view.f
    if view.scene == "tactical_rout":
        return {"phase": "decision", "prompt": "现在宣布胜利吗？", "options": ["是", "否"],
                "warning": "先核对逃离战场提示，决定是否立即结束战斗。"}
    if view.scene == "tactical_retreat":
        return {"phase": "decision", "prompt": "撤退并离开战场？", "options": ["是", "否"],
                "warning": "最后一支单位撤退会输掉战斗。"}
    if view.scene == "tactical_spells":
        return {"phase": "decision", "prompt": "战斗法术", "options": ["选择法术", "关闭"]}
    if view.scene == "tactical_targeting":
        lines = f.crop(799, 780, 1095, 894, "cb")
        # Use the same card on both recognition paths: the prompt is part
        # of the decision guard. Keep invalid-target warnings, including
        # those a row below the original field prompt.
        prompt = _targeting_card(f)
        if prompt:
            status = text_of(lines + f.crop(793, 801, 1110, 949, "cb", zoom=2.45))
            if warning := re.search("无效目标|目标无效|超出射程|不在射程|超出范围|目标不可见|无法施放", status):
                prompt += " " + warning[0]
        else:
            prompt = text_of([s for s in lines if "施放法术" not in s.text]) or "指定目标"
        return {"phase": "decision", "prompt": prompt,
                "options": ["手动指定目标", "取消"]}
    phase, prompt = _phase(f)
    return {"round": view.round_label, "unit": unit(f), "enemy_flags_estimate": enemy_flags(f),
            "phase": phase, "prompt": prompt or None}


def _manual_label(f, prompt):
    # The broad pass can mangle just the four-character button. Never infer
    # manual control from a typo, a partial opposing turn or a tooltip.
    if not is_tactical(f):
        return None
    # View.scene has already read the full frame. It can veto a contradictory
    # crop, but text elsewhere on the battlefield must not count as a vote.
    context = prompt + " " + text_of(f.in_box(1535, 770, 1810, 932, "rb"))
    if re.search("自动|战斗|不是|你的|对手|对方|敌方|撤退|离开|正在|等待|取消|目标", context):
        return None
    cx, cy = f.at(1721, 858, "rb")
    first = None
    for box, zoom in [((1600, 830, 1794, 888), 3), ((1620, 831, 1798, 887), 4)]:
        rows = f.crop(*box, "rb", zoom=zoom)
        if len(rows) != 1:
            return None
        line = rows[0]
        label = normalized(line.text)
        if (label not in {"下一单位", "结束回合"} or (first and label != first)
                or abs(line.x-cx) > 5*f.s or abs(line.y-cy) > 6*f.s
                or not 96*f.s <= line.right-line.left <= 117*f.s
                or not 20*f.s <= line.bottom-line.top <= 39*f.s):
            return None
        first = label
    if (first == "下一单位" and "结束" in context) or (first == "结束回合" and "下一" in context):
        return None
    return first


def _phase(f):
    prompt = text_of(f.crop(1535, 770, 1810, 932, "rb", zoom=2.5))
    if "自动战斗" in prompt:
        phase = "auto"
    elif "不是你的回合" in prompt:
        phase = "opponent"
    elif "下一单位" in prompt or "结束回合" in prompt:
        phase = "manual"
    elif verified := _manual_label(f, prompt):
        phase, prompt = "manual", verified
    else:
        phase = "unknown"
    return phase, prompt


def wait_control(c, timeout, after_round=None):
    """Bounded observation only. Never select, dismiss, submit, retry or send keys."""
    end = time.monotonic() + timeout
    samples = 0
    previous = None
    while True:
        view = c.view
        samples += 1
        if view.scene != "tactical":
            reason = view.scene
            break
        phase, _ = _phase(view.f)
        if phase == "unknown":
            reason = "unknown_phase"
            break
        now = view.round_label if phase == "manual" else None
        if phase == "manual" and now is None:
            reason = "round_unverified"
            break
        if now is not None and (after_round is None or now > after_round):
            if now == previous:
                reason = "manual"
                break
            previous = now
        else:
            previous = None
        left = end-time.monotonic()
        if left <= 0:
            reason = "timeout"
            break
        time.sleep(min(left, .3 if previous is not None else 1.2))
        c.refresh()
    return {"reason": reason, "samples": samples, "input_sent": False}


def check_decision(view):
    if view.scene in TACTICAL_STOPS:
        raise GameError("interrupted", "Inspect this tactical decision before sending another order.",
                        screen=view.scene, decision=view.tactical,
                        hint="Do not repeat the previous order. Observe, then decide explicitly with --if-screen.")


def _selected(view):
    check_decision(view)
    return view.scene == "tactical" and unit(view.f) is not None


def act(c, args, at=None):
    mode = args.mode
    if mode == "wait":
        return wait_control(c, args.timeout, args.after_round)
    check_decision(c.view)
    if c.view.scene == "tactical":
        phase = c.view.tactical["phase"]
        if phase == "unknown":
            raise GameError("unknown_phase", "Cannot verify the tactical controls. Inspect the screen.")
        if mode != "toggle-auto" and phase in {"auto", "opponent"}:
            raise GameError("not_your_turn", "Wait for manual control.")
    if mode == "end-turn":
        c.require("tactical", "tactical_confirm")
        marker = c.mark()
        if c.view.scene == "tactical":
            c.park()
            check_decision(c.view)
            c.require("tactical")
            c.key("z", delay=1)
            check_decision(c.view)
        if c.view.scene == "tactical_confirm":
            c.click(c.view.f.at(770, 490, "cc"))
        c.receipt(marker, {"TTacticalReadyEndTurnAction"}, player=LOCAL_SIDE)
        return {"submitted": True}
    c.require("tactical")
    if mode == "next":
        c.key(".")
        c.wait_for(_selected, reason="No selected unit observed.")
        return {"verification": "unit_panel"}
    if mode == "toggle-auto":
        pos = c.view.f.at(1856, 63, "rt")
        c.hover(pos, 1)
        check_decision(c.view)
        tip = text_of(c.view.f.crop(1404, 94, 1901, 243, "rt"))
        if "自动战斗" not in tip:
            raise GameError("unknown_toggle", "Auto-combat tooltip not recognized.", tooltip=tip)
        c.require("tactical")
        old = c.view.tactical["phase"]
        c.click(pos)
        changed = (c.view.scene == "battle_result" or
                   (c.view.scene == "tactical" and {old, c.view.tactical["phase"]} == {"manual", "auto"}))
        return {"verification": "screen_changed" if changed else "input_only", "control": "toggle_auto"}
    if mode == "select":
        c.click(at)
        c.wait_for(_selected, reason="No unit panel observed.")
        return {"verification": "unit_panel", "target": at}
    before = unit(c.view.f)
    if not before:
        raise GameError("no_unit", "Select a unit first with tactical next.")
    if mode == "ability":
        c.key(str(args.slot))
        check_decision(c.view)
        return {"slot": args.slot, "verification": "input_only"}
    marker = c.mark()
    if mode == "defend":
        c.key("2")
        expected = {"TUnitSacrificeActionPointsAction", "TUnitEnterDefenseModeAction"}
    else:
        c.click(at, right=True, delay=1.25)
        # A move to a withdrawal hex opens a question before any action can be
        # logged. Report it now and never resend or confirm the click.
        check_decision(c.view)
        expected = ({"TUnitPathMoveAction"} if mode == "move" else
                    {"TUnitAttackAction", "TUnitUseAbilityAction", "TUnitAbilityAction"})
    try:
        c.receipt(marker, expected, timeout=6, player=LOCAL_SIDE)
    except GameError as error:
        # A melee command may approach and strike under one path action.
        # Keep waiting for a delayed attack until the usual timeout. A path
        # alone confirms movement, never a hit, damage or permission to retry.
        seen = error.details.get("seen")
        if (mode == "attack" and error.code == "unconfirmed" and seen and
                all(row["action"] == "TUnitPathMoveAction" for row in seen)):
            error.details.update(
                verification="movement_only", movement_receipts=seen,
                before=before, target=at, attack_confirmed=False, damage=None, retry_safe=False,
                hint="Movement was logged. The strike may already have happened. Do not repeat it. "
                     "Check the target, selected unit and in-game battle history.")
        raise
    return {"before": before, "target": at, "verification": "game_action"}
