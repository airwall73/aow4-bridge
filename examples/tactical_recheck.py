"""Read tactical HUD evidence from saved local Chinese AoW4 observations.

No game connection, no actions, no OCR model downloads. Text matches are
diagnostics. They do not establish that a ranged order is safe or available.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import sys
from unicodedata import normalize

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "python"), str(root / "pydeps")]

from PIL import Image

LAYOUT = (1902, 1233)
COUNTER = (1686, 1136, 1758, 1181)
PRIMARY = (1645, 1120, 1800, 1195)
NATIVE_PASSES = ((PRIMARY, 4.5), (PRIMARY, 5), (PRIMARY, 4),
                 ((1690, 1140, 1760, 1173), 5), (PRIMARY, 3),
                 ((1661, 1134, 1795, 1179), 3.5), (PRIMARY, 2),
                 ((1661, 1134, 1795, 1179), 2.6), ((1691, 1142, 1758, 1170), 4),
                 ((1615, 1141, 1825, 1183), 3.3))
BUTTON_PASSES = (((1652, 835, 1788, 881), 1.75), ((1633, 814, 1813, 888), 1.4),
                 ((1580, 775, 1810, 925), 2.45), ((1646, 829, 1795, 889), 3))
ROUND_HINT = re.compile(r"[回0口囗。向固徊][合口凵]:?([1-9]\d{0,3})[“·,」.]?")
ALLOW_PARTIAL = {"", "一单位", "下单位", "下一位", "下一準位", "下0单位", "下一单位"}
PROMPT_WARN = re.compile(r"回合|结[束東]|自动|法术|施法|目标|对方|等待|撤退|胜利|逃离|取消|退出|施放|正在")
RANGE = re.compile(r"超出|射程外|无法触及|不能触及|超[过過]射程|超[山岀由]射程|无[效法]|不能攻击|距离太远|无法到达|目标[不无]|攻击距离不足|没有路径")
HAZARD = re.compile(
    r"控制区|近战|反击|受到攻击|危险|防御模式|撤退|离开战场|逃离|宣[告布]胜利|敌人正在|取消|待命|结束回合|施放法术|施法|"
    r"攻击自己|己方|友军|友方|自己单位|指定目标|移动[至到后]|移动点|路径|耗尽|不足|冷却|不能使用|不能射击|按住ALT|"
    r"筑垒|房子|摧毁|阻挡|遮挡|不可用|不允许|未命中|免疫|弹药不足|远离|警告|冲锋|闪电防御|光芒闪电|雷霆打击|操纵尸体|[0-9]+/[0-9]+", re.I)
SKILLS = ("银弹射击", "火绳枪射击", "弹射器")


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def fold(text):
    return re.sub(r"[\s|\u200b]+", "", normalize("NFKC", text or ""))


def layout(f):
    need(f.image.size == LAYOUT and f.image.mode == "RGB", "expected 1902 x 1233 RGB")


def centered(q, box, x, y, dx, dy):
    return abs(q.x + box[0] - x) <= dx and abs(q.y + box[1] - y) <= dy


def earlier_rounds(f):
    """Recheck native candidate regions for conflicts, without assuming the previous turn."""
    prior = set()
    for box, zoom in NATIVE_PASSES:
        for q in f.crop(*box, "rb", zoom=zoom):
            m = ROUND_HINT.fullmatch(fold(q.text))
            if m and abs(q.x - 1722) <= 10 and abs(q.y - 1159) <= 6:
                prior.add(int(m[1]))
    return prior


def round_retry(f):
    """Only for a missing native result. Never resolve different centered numbers by voting."""
    layout(f)
    prior = earlier_rounds(f)
    if len(prior) > 1:
        return dict(value=None, reason="native_conflict", votes=[])
    tile = f.image.crop(COUNTER)
    red = tile.getchannel("R")
    binary = red.point(lambda x: 255 if x > 128 else 0)
    contrast = red.point(lambda x: max(0, min(255, (x - 102) * 4)))
    passes = ((contrast, 4.25), (binary, 3.8), (red, 4.0), (contrast, 4.0), (tile.convert("L"), 4.3))
    exact = {}
    numbers = set(prior)
    for img, zoom in passes:
        lines = f.reader(img, None, zoom)
        for q in lines:
            text = fold(q.text)
            hint = ROUND_HINT.fullmatch(text)
            if hint and centered(q, COUNTER, 1722, 1159, 10, 6):
                numbers.add(int(hint[1]))
            m = re.fullmatch(r"回合([1-9]\d?)", text)
            if (len(lines) != 1 or not m or not centered(q, COUNTER, 1722, 1159, 3, 6)
                    or not (35 <= q.right - q.left <= 45 if len(m[1]) == 1 else 46 <= q.right - q.left <= 58)):
                continue
            exact[zoom] = int(m[1])
    if len(numbers) > 1:
        return dict(value=None, reason="conflict", votes=list(exact.values()))
    if len(exact) < 2:
        return dict(value=None, reason="unreadable", votes=list(exact.values()))
    return dict(value=next(iter(exact.values())), reason="two_centered_labels", votes=list(exact.values()))


def phase_retry(f, phase, prompt):
    """Two independently scaled labels are necessary; a fragment never identifies control."""
    layout(f)
    native = fold(prompt)
    if phase != "unknown" or native not in ALLOW_PARTIAL or PROMPT_WARN.search(native):
        return dict(value=None, reason="not_blank", count=0)
    hits = 0
    for box, zoom in BUTTON_PASSES:
        tile = f.image.crop(box).convert("L").point(lambda x: max(0, min(255, (x - 90) * 4)))
        lines = f.reader(tile, None, zoom)
        if len(lines) > 1:
            return dict(value=None, reason="extra_text", count=hits)
        if not lines:
            continue
        q = lines[0]
        text = fold(q.text)
        if text not in ALLOW_PARTIAL or PROMPT_WARN.search(text):
            return dict(value=None, reason="different_control", count=hits)
        if text == "下一单位" and centered(q, box, 1720, 858, 13, 8) and 94 <= q.right - q.left <= 121:
            hits += 1
    return dict(value="下一单位" if hits >= 2 else None,
                reason="two_button_labels" if hits >= 2 else "unreadable", count=hits)


def point_ok(p):
    return (isinstance(p, (tuple, list)) and len(p) == 2 and all(type(v) is int for v in p)
            and 45 < p[0] < 1809 and 110 < p[1] < 980 and (p[0] < 1550 or p[1] < 754)
            and (p[0] >= 190 or p[1] >= 165))


def windows(p):
    need(point_ok(p), "expected a point on the inner battlefield")
    x, y = p
    for l, t, r, b, zoom in ((8, -340, 291, 109, 2), (8, -262, 231, -110, 3.5),
                              (0, -364, 202, -101, 2.5), (-402, -383, 490, 279, 1.47)):
        rect = max(0, x + l), max(0, y + t), min(1897, x + r), min(1156, y + b)
        if rect[2] - rect[0] >= 32 and rect[3] - rect[1] >= 25:
            yield rect, zoom


def scan_rows(f, p):
    layout(f)
    return [(zoom, f.crop(*box, "lt", zoom=zoom)) for box, zoom in windows(p)]


def evidence(lines, p, skill):
    x, y = p
    text = fold("|".join(q.text for q in lines))
    if RANGE.search(text):
        return "out_of_range", []
    if HAZARD.search(text):
        return "unsafe", []
    if any(k in text for k in SKILLS if k != skill):
        return "wrong_weapon", []
    hits = []
    for q in lines:
        if skill not in fold(q.text):
            continue
        if any(145 <= z.x - q.x <= 345 and abs(z.y - q.y) < 12 and re.search("[0-9]", z.text)
               for z in lines):
            return "skill_description", []
        if (re.sub(r"[^一-鿿]", "", fold(q.text)) != skill or not x + 20 <= q.x <= x + 134
                or not y - 317 <= q.y <= y - 130 or not 29 <= q.right - q.left <= 152
                or q.bottom - q.top > 37):
            continue
        damage = [z for z in lines if 16 <= z.y - q.y <= 45 and -52 <= z.x - q.x <= 78
                  and re.search("[1-9]", fold(z.text)) and not re.search("[%/]", fold(z.text))]
        if len(damage) == 1:
            hits.append([skill, q.x, q.y, fold(damage[0].text)[:30]])
    if len(hits) > 1:
        return "conflicting_aim", []
    return None, hits


def combine(passes, p, skill):
    """Positive observations require two scales. Never return an order, even for a match."""
    need(point_ok(p) and skill in SKILLS, "unsupported point or skill")
    hits = {}
    blockers = []
    words = []
    for zoom, lines in passes:
        reason, current = evidence(lines, p, skill)
        words.extend(q.text for q in lines if q.text and q.text not in words)
        if reason:
            blockers.append(reason)
        if current:
            hits[zoom] = current[0]
    items = list(hits.values())
    if items and any(abs(z[1] - items[0][1]) > 26 or abs(z[2] - items[0][2]) > 12 for z in items):
        blockers.append("conflicting_aim")
    status = blockers[0] if blockers else ("paired_text" if len(items) >= 2 else "no_aim")
    return dict(status=status, hits=items if not blockers else [], vetoes=list(dict.fromkeys(blockers)),
                preview="|".join(words)[:340])


def target_retry(f, p, skill):
    return combine(scan_rows(f, p), p, skill)



def local_file(name, suffix):
    label = str(name).replace("\\", "/")
    need(not label.startswith("//") and "://" not in label, "use a local file")
    path = Path(name)
    need(path.suffix.lower() == suffix and path.is_file(), "expected a local " + suffix)
    return path


def pair(png, observation):
    p = local_file(png, ".png")
    q = local_file(observation, ".json")
    need(q.stat().st_size <= 4_000_000, "observation too large")
    obj = json.loads(q.read_text("utf-8-sig"))
    need(isinstance(obj, dict), "invalid observation")
    data = obj.get("data", obj)
    need(isinstance(data, dict) and data.get("ok") is True and "error" not in data,
         "unsuccessful observation")
    need(data.get("protocol", "aow4/1") == "aow4/1", "unsupported protocol")
    name = data.get("image")
    need(isinstance(name, str) and name.replace("\\", "/").split("/")[-1] == p.name,
         "image name differs from observation")
    state = data.get("state")
    need(isinstance(state, dict) and state.get("screen") == "tactical", "ordinary tactical screen only")
    with Image.open(p, formats=["PNG"]) as pic:
        need(pic.size == LAYOUT, "expected 1902 x 1233")
        return p.name, state, pic.convert("RGB")


def read_frame(name, state, pic, point=None, skill=None):
    from aow4_agent import tactical
    from aow4_agent.ocr import Frame
    from aow4_agent.vision import View
    f = Frame(pic)
    layout(f)
    v = View(f)
    native = state.get("tactical") or {}
    need(isinstance(native, dict) and state.get("screen") == "tactical" and v.scene == "tactical",
         "screen mismatch")
    need(tactical.is_tactical(f) and tactical.tactical_scene(f) == "tactical"
         and tactical.confirmation_scene(f) is None, "an overlay or different screen is visible")
    phase, prompt = tactical._phase(f)
    recorded = native.get("phase")
    need(phase in {"manual", "unknown"} and recorded in {None, "manual", "unknown"},
         "not a local manual phase")
    need(not (phase == "unknown" and PROMPT_WARN.search(fold(prompt))), "unresolved prompt")
    control = phase_retry(f, phase, prompt) if phase == "unknown" else None
    if control and control["value"]:
        phase = "manual"
    raw = v.round_label
    round_other = round_retry(f) if raw is None else None
    observed = round_other["value"] if round_other else raw
    known = native.get("round")
    need(known is None or type(known) is int and (observed is None or observed == known),
         "stored and visible rounds disagree")
    if point is not None:
        need(point_ok(point) and skill in SKILLS, "bad point or skill")
    ready = phase == "manual" and observed is not None
    target = target_retry(f, point, skill) if ready and point else None
    return dict(frame=name, round=observed, native_round=raw, round_retry=round_other,
                phase=phase, prompt=prompt, phase_retry=control, unit=tactical.unit(f) if ready else None,
                target=target, automatic_order=False)


def report(pairs, point=None, skill=None):
    need(1 <= len(pairs) <= 4, "use one to four local observations")
    names = [Path(png).name.casefold() for png, _ in pairs]
    need(len(names) == len(set(names)), "duplicate image name")
    need((point is None and skill is None) or (point_ok(point) and skill in SKILLS),
         "provide both --point X Y and --skill NAME or neither")
    frames = [read_frame(*pair(*item), point, skill) for item in pairs]
    return dict(frames=frames, automatic_order=False)


def main():
    from aow4_agent import GameError
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--frame", nargs=2, action="append", required=True, metavar=("PNG", "JSON"))
    parser.add_argument("--point", nargs=2, type=int, metavar=("X", "Y"))
    parser.add_argument("--skill", choices=SKILLS)
    args = parser.parse_args()
    try:
        result = report(args.frame, args.point, args.skill)
    except (ValueError, TypeError, IndexError, KeyError, OSError, ImportError, GameError) as ex:
        parser.error(str(ex))
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
