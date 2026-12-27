"""Chinese UI recognition for AoW4. Missing data stays missing.

Positions are client pixels. Expensive scans are cached per frame. The UI scale
and the game language in doctor describe the layout tested against live play.
"""
from __future__ import annotations

import re
from functools import cached_property
from statistics import median

from .battle import battle_details, reward_offset
from .city import city_details
from .ocr import Frame, normalized

MAP = {"map", "army"}
LISTS = {"cities", "armies"}
CITY = {"city", "construction", "recruitment"}
TACTICAL_STOPS = {"tactical_retreat", "tactical_rout", "tactical_spells", "tactical_targeting"}


def first_number(text):
    m = re.search(r"\d+", normalized(text))
    return int(m[0]) if m else None


def fraction(text):
    m = re.search(r"(\d{1,3})/(\d{1,3})", normalized(text))
    return [int(m[1]), int(m[2])] if m else None


def priced(text):
    m = re.fullmatch(r"[^\d+-]*(-?\d{1,6})([+-]\d{1,5})", normalized(text).replace("−", "-"))
    return {"stock": int(m[1]), "income": int(m[2])} if m else None


def numbered(entries):
    return [{"index": i, **item} for i, item in enumerate(entries, 1)]


def text_of(lines):
    return " ".join(s.text for s in lines)


def clean_name(label):
    return re.sub(r"^[®@?？．·,，+一\-。、》:：\s]+", "", label)


def resource_values(lines, scale, width):
    """Do not parse runs that join unrelated numbers or map uncertain slots by index."""
    hud = {}
    mid = width / 2
    for s in lines:
        label = normalized(s.text)
        x = s.x / scale
        cx = (s.x - mid) / scale
        if 25 <= x <= 97 and re.fullmatch(r"\D*\d{1,5}", label):
            hud["knowledge"] = first_number(label)
        if 100 <= x < 235 and (value := priced(label)):
            hud["imperium"] = value
        if -235 < cx < -77 and (value := priced(label)):
            hud["gold"] = value
        if -77 <= cx < 31 and (value := priced(label)):
            hud["mana"] = value
        if 31 <= cx < 112 and (value := priced(label)):
            hud["special"] = value
        if 112 <= cx < 250 and (pair := fraction(label)):
            hud["casting"] = pair
    return hud


def read_turn_digits(f):
    """A separate numeric pass for a correctly positioned label with unreadable digits."""
    from . import GameError
    from .ocr import read
    labels = f.crop(1661, 1134, 1795, 1179, "rb", zoom=1.5) + f.crop(1645, 1120, 1800, 1195, "rb", zoom=2)
    if not any(re.search("[回固0向。口][合口凵]", s.text) for s in labels):
        return None
    votes = []
    try:
        for box, zoom in [((1645, 1120, 1800, 1195), 3), ((1665, 1118, 1780, 1195), 3),
                          ((1661, 1134, 1795, 1179), 2), ((1691, 1142, 1758, 1170), 2)]:
            for s in read(f.image, f.region(*box, "rb"), zoom / f.s, "en-US"):
                m = re.fullmatch(r"\D*([1-9]\d{0,3})", normalized(s.text))
                x, y = f.at(1732, 1159, "rb")
                if m and abs(s.y-y) <= 8*f.s and abs(s.x-x) <= 22*f.s:
                    value = int(m[1])
                    if value in votes:
                        return value
                    votes.append(value)
                    break
    except (GameError, OSError):
        pass  # Optional OCR model. Never infer the turn from the previous one.
    return None


def compact_hud(f):
    """The extra resource between mana and casting is faction-specific.
    Use both icon colours, independent of digits or the background map.
    """
    strip = f.image.crop(f.region(700, 3, 955, 29, "ct")).resize((255, 26)).convert("RGB")
    pixels = strip.load()

    def centre(start, end, match):
        counts = [(x, sum(match(*pixels[x-700, y]) for y in range(26))) for x in range(start, end)]
        for i in range(len(counts)-4):
            if sum(n for _, n in counts[i:i+5]) >= 44:
                return counts[i][0] + 4
        return None

    gold = centre(700, 825, lambda r, g, b: r > 140 and r > b+80 and g > b+25)
    if gold is None or gold < 759:
        return None
    mana = centre(844, 955, lambda r, g, b: b > 150 and b > r+65 and b > g+15)
    if mana is None or mana < 890 or not 85 <= mana-gold <= 168:
        return None
    return {"gold": (gold+10, 0, mana-9, 34), "mana": (mana+10, 0, 1007, 34),
            "casting": (1008, 0, 1150, 34)}


def read_hud(f):
    """Read each counter separately to prevent the OCR engine joining adjacent values."""
    from collections import Counter

    broad = resource_values(f.in_box(0, 0, 1330, 34), f.s, f.w)
    broad.update(resource_values(f.crop(0, 0, 1175, 35, zoom=3), f.s, f.w))
    boxes = {"knowledge": (53, 1, 102, 30), "imperium": (128, 0, 219, 32),
             "gold": (732, 0, 852, 34), "mana": (859, 0, 953, 34),
             "special": (978, 0, 1059, 34), "casting": (1081, 0, 1168, 34)}
    result = {}
    if layout := compact_hud(f):
        boxes.pop("special")
        boxes.update(layout)
    for key, region in boxes.items():
        anchor = "lt" if region[0] < 500 else "ct"
        candidates = []
        for zoom in (2.4, 3.4, 2.85):
            parts = sorted(f.crop(*region, anchor, zoom=zoom), key=lambda s: s.left)
            text = normalized("".join(s.text for s in parts))
            if key == "knowledge":
                value = first_number(text) if re.fullmatch(r"\D*\d{1,5}", text) else None
            elif key == "casting":
                value = fraction(text)
                if value and (value[0] > value[1] or not value[1]):
                    value = None
            else:
                value = priced(text)
            if value is not None:
                candidates.append(value)
                if value == broad.get(key) or candidates.count(value) >= 2:
                    break
        if candidates:
            votes = Counter(str(v) for v in candidates)
            result[key] = max(candidates, key=lambda x: (votes[str(x)], x == broad.get(key)))
        elif key in broad and key != "knowledge":
            value = broad[key]
            if key == "casting" or value["stock"] < 100000:
                result[key] = value
    return result


def research_progress(f, lines):
    # Keep digits from other lines out of the fraction. The purple book after
    # its denominator sometimes reads as a trailing 0, e.g. 110/1500.
    label = next((s for s in lines if "剩余回合" in normalized(s.text)), None)
    if label is None:
        return None
    row = sorted((s for s in lines if abs(s.y-label.y) < 10*f.s), key=lambda s: s.left)
    y = round(label.y/f.s)
    end = min(464, round(row[-1].right/f.s)+12)

    def purple(x, y):
        r, g, b = f.pixel(x, y)
        return min(r, b) > max(115, g+38)

    def parse_row(items):
        m = re.search(r"(\d{1,6})/(\d{1,6})", normalized(text_of(items)))
        if m and int(m[2]) > 0 and int(m[1]) <= int(m[2]):
            return [int(m[1]), int(m[2])]

    original = parse_row(row)
    for x in range(170, end):
        if sum(purple(x, yy) for yy in range(y-6, y+7, 2)) >= 3:
            readings = [original]
            for zoom, pad in ((1.8, 24), (2.2, 21), (3.0, 26), (1.6, 22)):
                value = parse_row(f.crop(20, y-pad, x-1, y+20, zoom=zoom))
                if value:
                    if value in readings:
                        return value
                    readings.append(value)
            return None
    return original


def research_badge(f):
    # The turns digit at the foot of the book icon is separate from the artwork.
    area = f.image.crop(f.region(44, 101, 68, 120)).convert("L")
    return sum(area.histogram()[141:]) >= max(3, int(6 * f.s**2))


def preview_check(f):
    """Two independent colour anchors for the random faction confirm and cancel buttons."""
    def hits(x, red):
        box = f.image.crop(f.region(x-23, 1081, x+23, 1128, "lb")).resize((40, 40))
        return sum((r > 85 and r > g+23 and r > b+20) if red else
                   (g > 90 and g > r+20 and g > b+3)
                   for r, g, b in box.convert("RGB").get_flattened_data())
    return hits(144, False) > 30 and hits(452, True) > 30


def red_close(f, x, y):
    box = f.image.crop(f.region(x - 12, y - 9, x + 12, y + 12)).resize((24, 21))
    colors = box.convert("RGB").get_flattened_data()
    hits = sum(r > 80 and r > g*1.85 and r > b*1.64 for r, g, b in colors)
    # Autumn foliage and underground lava can match the red count at two
    # panel positions at once. The actual close icon also has a dark backing.
    return 72 < hits < 230 and sum(max(rgb) < 70 for rgb in colors) >= 62


def _panel_label(f, lines, text, x, y, anchor="lt"):
    cx, cy = f.at(x, y, anchor)
    return any(s.text == text and abs(s.x-cx) <= 22*f.s and abs(s.y-cy) <= 12*f.s for s in lines)


def _tracked_objective(f, lines):
    # A tracker title starts at the left edge, followed by a bulleted
    # progress count on the first or second line, underneath the list area.
    if any(_panel_label(f, lines, label, x, y) for label, x, y in (
            ("城邦", 260, 163), ("名称", 246, 236), ("英雄总览", 244, 164))):
        return False
    title = any(abs(s.left-100*f.s) <= 12*f.s and abs(s.y-145*f.s) <= 7*f.s
                and re.search(r"[\u4e00-\u9fff]{2}", s.text) for s in lines)
    return title and any(abs(s.left-103*f.s) <= 12*f.s
                         and min(abs(s.y-y*f.s) for y in (171, 195)) <= 7*f.s
                         and re.match(r"[·•]\d{1,4}[/／]\d{1,4}[\u4e00-\u9fff]", s.text)
                         for s in lines)


def army_list_visible(f):
    # A world-event banner can mention armies in this exact corner of the
    # map. Cross-check the centered heading with a tab, column or close icon.
    close = red_close(f, 713, 132)

    def matches(lines):
        title = _panel_label(f, lines, "军队", 355, 162)
        tabs = sum(_panel_label(f, lines, text, x, y) for text, x, y in
                   (("开启", 177, 243), ("溃逃", 532, 243), ("单位", 477, 278)))
        return (title and (close or tabs >= 1)) or (close and tabs >= 2)

    if matches(f.in_box(100, 120, 660, 298)):
        return True
    return close and matches(f.crop(108, 125, 655, 293))


def settings_visible(f):
    # A full-frame read can miss all text on the darkened overlay. A local
    # title or three anchored tabs must agree with all three footer buttons.
    if f.lines and not f.has("设置", "图像", "音频", "恢复默认"):
        return False
    tabs = f.in_box(400, 244, 1515, 294, "cc")
    count = sum(_panel_label(f, tabs, label, x, 270, "cc") for label, x in
                (("主要", 456), ("界面", 704), ("图像", 951), ("音频", 1200), ("在线", 1447)))
    if count < 3 and "设置" not in text_of(f.crop(824, 169, 1050, 235, "cc")):
        return False
    footer = f.crop(445, 966, 1454, 1052, "cc")
    return all(_panel_label(f, footer, label, x, 1008, "cc") for label, x in
               (("恢复默认", 599), ("取消", 951), ("应用", 1302)))


def event_rows(f):
    """Locate button bands by a luminance step at the left margin, including disabled rows."""
    if not f.in_box(72, 125, 1000, 1145):
        return []
    lines = f.crop(75, 125, 1140, 1180, zoom=1.65)
    for left in (112, 320):
        # Both the wide and the inset story layout use 41px high buttons with a 10px gap.
        x = round(left * f.s)
        ys = []
        pixels = f.image.load()
        for y in range(round(340*f.s), min(f.h, round(1175*f.s))):
            before = pixels[x-round(5*f.s), y]
            after = pixels[x+round(7*f.s), y]
            if after[0]-before[0] > 7 and after[0] >= after[2]-4 and before[0] < 65:
                ys.append(y)
        spans = []
        for y in ys:
            if not spans or y - spans[-1][1] > 3*f.s:
                spans.append([y, y])
            else:
                spans[-1][1] = y
        def ink(y):
            hits = 0
            for offset in (-15, -7, 0, 8, 15):
                pos = y+round(f.s*offset)
                if not 0 <= pos < f.h:
                    continue
                r, g, b = pixels[x+round(8*f.s), pos]
                if (20 <= r <= 35 and 13 <= g <= 26 and 7 <= b <= 16 and r > g > b or
                        44 <= r <= 75 and 30 <= g <= 52 and 9 <= b <= 25 or
                        24 <= r <= 43 and abs(r-g) < 5 and abs(g-b) < 5):
                    hits += 1
            return hits >= 4

        # The scenic artwork can erase an edge or join two neighbouring bands.
        # Also recover text aligned over the coloured inset of the actual button.
        centres = [(a+b)//2 for a, b in spans if 26*f.s < b-a < 49*f.s and ink((a+b)//2)]
        for s in lines:
            if (13*f.s <= s.left-x <= 41*f.s and s.y > 340*f.s and ink(s.y) and
                    not any(abs(s.y-y) <= 20*f.s for y in centres)):
                centres.append(s.y)
        # Wrapped options have a 28px baseline spacing inside one taller button.
        # A separate option always has a gap and a new 41px band.
        groups = []
        for y in sorted(centres):
            if groups and y-groups[-1][-1] < 36*f.s:
                groups[-1].append(y)
            else:
                groups.append([y])
        choices = []
        for group in groups:
            y = (group[0]+group[-1])//2
            fragments = [s for s in lines if x+8*f.s < s.left < x+100*f.s
                         and group[0]-19*f.s < s.y < group[-1]+19*f.s and re.search(r"[\u4e00-\u9fff]", s.text)]
            if not fragments:
                fragments = [s for s in f.lines if x+8*f.s < s.left < x+100*f.s
                             and abs(s.y-y) < 19*f.s and len(s.text) > 1]
            label = clean_name(text_of(fragments))
            if label:
                at = [x+round(160*f.s), y]
                band = f.image.crop((x+round(18*f.s), y-round(9*f.s),
                                     x+round(305*f.s), y+round(9*f.s)))
                colors = band.resize((280, 18)).get_flattened_data()
                gold = sum(r > 90 and r-b > 25 for r, g, b in colors)
                gray = sum(r > 90 and abs(r-b) < 11 for r, g, b in colors)
                choices.append({"name": label, "at": at, "dimmed": gray > 125 and gray > 4*gold})
        if choices and any(abs(s.left-x) < 32*f.s and s.y < choices[0]["at"][1]-35*f.s
                           for s in lines):
            # A single mandatory continuation also uses grey ink.
            if len(choices) == 1:
                choices[0]["dimmed"] = False
            return numbered(choices)
    return []


def _portrait_slot(f, x, y):
    """True for a portrait, False for an empty band, None for partial rendering."""
    from PIL import ImageChops, ImageStat
    box = f.image.crop((x-round(22*f.s), y-round(23*f.s),
                        x+round(22*f.s), y+round(30*f.s))).convert("L").resize((44, 53))
    # Empty slots have horizontal bands, even when the row is highlighted.
    # A faint portrait still has edges across those bands.
    edges = ImageChops.difference(box.crop((0, 0, 37, 53)), box.crop((7, 0, 44, 53)))
    if (ImageStat.Stat(box).stddev[0] > 17 and sum(box.histogram()[100:]) >= 24 and
            sum(edges.histogram()[17:]) >= 90):
        return True
    if box.getextrema()[1] < 95 and edges.getextrema()[1] <= 6:
        return False
    return None


def army_rows(f):
    """Pair the movement column with portrait slots. Index is the visible row, not a persistent ID."""
    rows = []
    missing_portraits = False
    # A single OCR pass can drop a numerator or an entire row. Derive the
    # visible index from its baseline, never by numbering successful reads.
    votes = {}
    for zoom in (3, 2, 3.5, 4):
        seen = set()
        for s in f.crop(0, 289, 227, 1225, zoom=zoom):
            index = 1 + round((s.y/f.s - 336)/81.5)
            if not (1 <= index <= 11 and 148 <= s.x/f.s < 221 and
                    abs(s.y/f.s - (336 + (index-1)*81.5)) < 9):
                continue
            row = votes.setdefault(index, {})
            pair = fraction(s.text)
            if not pair or not 0 <= pair[0] <= pair[1] or not pair[1] or index in seen:
                continue
            row.setdefault(tuple(pair), []).append(s.y)
            seen.add(index)
        if (votes and len(votes) == max(votes) and all(
                len(row) == 1 and len(next(iter(row.values()))) >= 2 for row in votes.values())):
            break
    for index, row in sorted(votes.items()):
        # Contradictory or incomplete readings leave a gap. pick() resolves
        # explicit indices, so the next army cannot take the missing index.
        if len(row) != 1:
            continue
        pair, ys = next(iter(row.items()))
        if len(ys) < 2:
            continue
        y = round(median(ys))
        slots = [_portrait_slot(f, round((279 + 75*i)*f.s), y) for i in range(6)]
        count = slots.count(True)
        missing_portraits |= not count
        contiguous = None not in slots and slots == sorted(slots, reverse=True)
        rows.append({"index": index, "movement": pair[0], "max_movement": pair[1],
                     "units_estimate": count if count and contiguous else None,
                     "at": [round(182*f.s), y]})
    # A visible army with no portraits signals an incomplete list. Earlier
    # rows may also lack their last units. Keep row identities and movement.
    if missing_portraits:
        for row in rows:
            row["units_estimate"] = None
    return rows


def city_rows(f):
    names = f.crop(72, 256, 280, 1225, zoom=2)
    # The name's left edge can drift right during list fade-in (124 on
    # a 1902-wide T35 frame). Section headings are centered beyond x=200.
    left_limit = 140*f.s
    if not any(s.left <= left_limit and re.search(r"[\u4e00-\u9fffA-Za-z]", s.text) for s in names):
        names = f.crop(70, 253, 257, 1225, zoom=2.5)
    result = []
    for s in names:
        if s.left > left_limit or not re.search(r"[\u4e00-\u9fffA-Za-z]", s.text):
            continue
        if result and abs(s.y - result[-1]["at"][1]) < 48*f.s:
            continue
        result.append({"name": s.text, "at": s.point})
    return numbered(result)


def _recruit_digits(f, name_y, gold):
    # The coin and hourglass can be joined to a digit, e.g. 3 becomes 31.
    # Accept only matching reads that end before the icon on this same row.
    y = round(name_y/f.s)
    boxes = ([(800, y+14, 858, y+43, z) for z in (3, 3.5, 4)] if gold else
             [(821, y-10, 882, y+23, 2.2), (819, y-6, 882, y+20, 2.1),
              (821, y-10, 882, y+23, 2.5),
              (807, y-7, 890, y+24, 3.3), (819, y-6, 882, y+20, 3.3)])
    seen = None
    for l, t, r, b, zoom in boxes:
        lines = f.crop(l, t, r, b, zoom=zoom)
        if len(lines) != 1:
            continue
        s = lines[0]
        label = normalized(s.text)
        if not (l*f.s < s.left and 854*f.s <= s.right <= 860*f.s and
                re.fullmatch(r"[1-9]\d{0,3}", label)):
            continue
        if seen is not None:
            return int(label) if label == seen else None
        seen = label


def production_rows(f, units):
    """Read the actual visible scroll area, including unavailable rows. No click by guessed index."""
    lines = f.crop(465, 100, 923, 1210) if units else f.crop(570, 275, 888, 1200)
    lines = [s for s in lines if s.y > 288*f.s]
    result = []
    for name in lines:
        if not (574*f.s <= name.left <= 612*f.s) or not re.search("[\u4e00-\u9fff]{2,}", name.text):
            continue
        if ("已促建" in name.text or
                re.fullmatch(r"[I1V0-9ⅠⅡⅢⅣⅤ]+阶", normalized(name.text), re.I)):
            continue
        if result and abs(name.y - result[-1]["at"][1]) < 40*f.s:
            continue
        turns = cost = None
        for s in lines:
            if s.left < 792*f.s:
                continue
            offset = (s.y - name.y)/f.s
            if -11 <= offset <= 15:
                turns = first_number(s.text)
                if units and turns and turns >= 10 and s.left >= 847*f.s:
                    turns = None  # Only a single digit fits to the left of the hourglass.
            elif 16 <= offset <= 41:
                cost = first_number(s.text)
                # Gold and mana can be joined into one OCR run (e.g. 50 + 50 → 5050).
                # Only use the price to the left of the gold symbol in a mixed row.
                if not units and s.left < 818*f.s and s.right > 853*f.s:
                    cy = round(s.y/f.s)
                    gold = f.crop(760, cy-17, 821, cy+17, zoom=2.5)
                    cost = first_number(text_of(gold))
                    break
        if units and cost is None:
            cost = _recruit_digits(f, name.y, True)
        if units and turns is None:
            turns = _recruit_digits(f, name.y, False)
        # Detect greyed-out rows in parchment. The engine can still veto a bright row.
        y = round(name.y/f.s + 9)
        light = median(f.pixel(x, y)[0] for x in (764, 771, 779, 790, 803))
        label = clean_name(name.text).lstrip("；;")
        label = re.sub(r"^[1I]{2,3}(?=阶市政厅)", lambda m: "I"*len(m[0]), label)
        result.append({"name": label, "turns": turns, "gold": cost,
                       "dimmed": light < 163, "at": [round(678*f.s), name.y+round(10*f.s)]})
    return numbered(result)


def research_rows(f):
    lines = f.crop(450, 674, 1475, 824, "cc", zoom=2)
    rows = []
    for x in (655, 959, 1263):
        px, py = f.at(x, 615, "cc")
        near = [s for s in lines if abs(s.x-px) < 139*f.s]
        names = [s for s in near if s.y > py+112*f.s and re.search("[\u4e00-\u9fff]", s.text)]
        turns = next((first_number(s.text) for s in near if s.y < py+112*f.s
                      and first_number(s.text) is not None), None)
        rows.append({"name": text_of(names) or None, "at": [px, py], "turns": turns})
    return numbered(rows)


def _strength_span(f):
    """Find the green numeral band before OCR. A tooltip can hide it entirely."""
    from PIL import ImageChops
    area = f.image.crop(f.region(565, 1022, 668, 1043, "cb")).resize((103, 21))
    red, green, blue = area.convert("RGB").split()
    excess = ImageChops.subtract(green, ImageChops.lighter(red, blue))
    mask = ImageChops.darker(green.point(lambda v: 255 if v >= 125 else 0),
                             excess.point(lambda v: 255 if v >= 15 else 0))
    runs = []
    for x, ink in enumerate(mask.getprojection()[0]):
        if not ink:
            continue
        if not runs or x-runs[-1][1] > 4:
            runs.append([x, x+1])
        runs[-1][1] = x+1
    candidates = []
    for left, right in runs:
        if left == 0 or right == 103 or not 14 <= right-left <= 51:
            continue
        box = mask.crop((left, 0, right, 21)).getbbox()
        if box and 1 <= box[1] <= 7 and 12 <= box[3] <= 19 and box[3]-box[1] >= 9:
            candidates.append((565+left, 565+right))
    return candidates[0] if len(candidates) == 1 else None


def _army_strength(f, broad):
    span = _strength_span(f)
    if span is None:
        return None
    start, end = span
    left, cy = f.at(start, 1032, "cb")
    right, _ = f.at(end, 1032, "cb")

    def candidate(lines):
        values = []
        for s in lines:
            text = normalized(s.text)
            # Single digits and partial reads such as 648 -> 8 or 48 are
            # unsafe. Check both ends and the width of the actual ink.
            if (abs(s.y-cy) <= 4*f.s and abs(s.left-left) <= 4*f.s and
                    abs(s.right-right) <= 4*f.s and re.fullmatch(r"[1-9]\d{1,4}", text) and
                    abs(end-start - (10*len(text)-2)) <= 4):
                values.append(int(text))
        return values[0] if len(values) == 1 else None

    previous = candidate(broad)
    for zoom, pad in ((2, 13), (2.5, 13), (1.5, 18), (3.5, 15), (4.2, 8)):
        value = candidate(f.crop(start-pad, 1013, end+5, 1052, "cb", zoom=zoom))
        if value is None:
            continue
        if previous is not None:
            return value if value == previous else None
        previous = value
    return None


def selected_army(f):
    lines = f.crop(555, 980, 1320, 1062, "cb", zoom=2)
    mid = f.w/2
    _, name_y = f.at(951, 1021, "cb")
    name = next((s.text for s in lines if abs(s.y-name_y) <= 10*f.s and abs(s.x-mid) < 145*f.s and
                 re.search("[\u4e00-\u9fff]{2,}", s.text)), None)
    moves = next((fraction(s.text) for s in lines if s.x > mid+185*f.s and fraction(s.text)), None)
    if name and "军队" in name:
        # For a single unit the whole readout shifts left. Starting at 1197
        # clips 40/40 into a credible 0/40. Include the entire numerator
        # and check two reads of this frame before reporting a value.
        previous = None
        moves = None
        for left, top, right, bottom, zoom in ((1184, 1013, 1270, 1049, 4.6),
                                              (1184, 1013, 1270, 1049, 3.6),
                                              (1178, 1002, 1289, 1059, 3.6),
                                              (1184, 1013, 1270, 1049, 2.7),
                                              (1154, 998, 1292, 1057, 3.1)):
            tight = f.crop(left, top, right, bottom, "cb", zoom=zoom)
            candidates = [pair for s in tight if (pair := fraction(s.text))
                          and pair[1] and pair[0] <= pair[1]]
            if len(candidates) != 1:
                continue
            clean = candidates[0]
            if previous is not None:
                moves = clean if previous == clean else None
                break
            previous = clean
    if moves and moves[0] > moves[1]:
        moves = None
    if name and (moves or "军队" in name):
        return {"name": name, "movement": moves[0] if moves else None,
                "max_movement": moves[1] if moves else None, "strength": _army_strength(f, lines)}
    return None


def governance(f):
    header = f.crop(510, 95, 897, 346)
    mode = next((s.text for s in header if 305*f.s < s.y < 338*f.s), None)
    box = f.image.crop(f.region(758, 379, 778, 398)).resize((20, 19))
    check = sum(g > 75 and g > r * 1.4 and b > r * 1.1
                for r, g, b in box.convert("RGB").get_flattened_data())
    auto = True if check > 72 else False if box.convert("L").getextrema()[1] < 80 else None
    return {"annex": mode, "auto_production": auto}


def empire_tree(f):
    # On the default zoom the six affinity branches form a ring around a bright centre.
    if not any("关闭" in s.text for s in f.in_box(870, 1100, 1025, 1195, "cb")):
        return False
    centre = f.image.crop(f.region(935, 608, 965, 636, "cc")).convert("L").resize((1, 1))
    roots = [(880, 590), (913, 542), (988, 542), (1025, 593), (1000, 654), (902, 653)]
    return (centre.getpixel((0, 0)) > 155 and
            sum(max(f.pixel(x, y, "cc")) < 135 for x, y in roots) >= 4)


def trespass_warning(f):
    """A modal can cover the map while the previously selected army is still readable."""
    center = f.in_box(570, 355, 1340, 922, "cc")
    if not any(re.search(r"非法[侵入]|通行|领地|取消", line.text) for line in center):
        return None

    def read(rows):
        heading = next((s for s in rows if re.search(r"即将非法(?:入侵|侵入)", s.text)
                        and abs(s.x-f.w/2) < 135*f.s), None)
        buttons = [s for s in rows if normalized(s.text) in {"通行", "取消"}]
        pair = any(a.text == "通行" and b.text == "取消" and
                   a.x < f.w/2 < b.x and abs(a.y-b.y) <= 15*f.s
                   for a in buttons for b in buttons)
        # A partial title still blocks movement when the two controls and
        # territorial warning are visible. Both are distinct from a tooltip.
        if not heading and not (pair and any(re.search(r"非法(?:侵入|入侵)|进入.+领地", s.text)
                                             for s in rows)):
            return None
        return {"title": heading.text if heading else None,
                "message": [s.text for s in rows if s != heading and s not in buttons],
                "buttons": [s.as_dict() for s in buttons]}

    return read(center) or read(f.crop(570, 355, 1340, 922, "cc", zoom=1.7))


def quest_notice(f):
    # A quest result scroll leaves both the real HUD and the turn label visible behind it.
    points = [(650, 442), (1205, 436), (694, 587), (1180, 695), (660, 805), (1260, 844)]
    pixels = [f.pixel(x, y, "cc") for x, y in points]
    if sum(r > 144 and 10 < r-g < 51 and g-b > 26 for r, g, b in pixels) < 4:
        return []
    text = f.crop(573, 220, 1333, 1055, "cc")
    if not any(x in text_of(text) for x in ("任务", "失败", "完成", "到期")):
        return []
    return numbered([{"name": s.text, "at": s.point} for s in text
                     if s.text == "关闭" and abs(s.x-f.w/2) < 48*f.s and s.y > f.h/2])


def notice_rows(f):
    """Find the paired dark buttons on the parchment message over a dimmed map."""
    def paper(x, y):
        r, g, b = f.pixel(x, y, "cc")
        return r > 145 and r-g > 12 and g-b > 26

    def button(y):
        for x in (678, 906, 1034, 1220):
            r, g, b = f.pixel(x, y, "cc")
            if r >= 68 or b < r or g < r:
                return False
        return paper(965, y) and paper(1021, y-30) and paper(966, y+30)

    y = next((y for y in range(695, 926, 5) if button(y) and button(y+10)), None)
    if not y:
        return []
    rows = []
    for zoom in (1.5, 3, 4):
        for line in f.crop(590, y-46, 1300, y+60, "cc", zoom=zoom):
            if abs(line.y-f.at(0, y+6, "cc")[1]) > 18*f.s:
                continue
            if not any(abs(r["at"][0]-line.x) < 60*f.s for r in rows):
                rows.append({"name": line.text, "at": line.point})
        if len(rows) >= 2:
            break
    rows.sort(key=lambda r: r["at"][0])
    return numbered(rows)


def contact_rows(f):
    lines = f.crop(665, 967, 1233, 1210, "cb", zoom=2.3)
    labels = {"送上礼物": "gift", "进行威胁": "threaten", "开始外交": "talk", "再见": "leave"}
    rows = []
    for line in lines:
        for key, action in labels.items():
            if line.text.startswith(key) and abs(line.x - f.w/2) < 75*f.s:
                rows.append({"name": line.text, "action": action, "at": line.point})
    return numbered(rows)


def spell_rows(f):
    lines = f.crop(986, 257, 1488, 889, "cc", zoom=2.3)
    rows = []
    for y in (364, 547, 730):
        for x in (1126, 1328):
            px, py = f.at(x, y, "cc")
            names = [s for s in lines if abs(s.x-px) < 60*f.s and
                     68*f.s < s.y-py < 101*f.s and re.search("[\u4e00-\u9fff]{2,}", s.text)]
            if names:
                rows.append({"name": text_of(names), "at": [px, py]})
    return numbered(rows)


def prepared_spells(f):
    lines = f.crop(410, 255, 949, 855, "cc")
    items = []
    for x, y in ((538, 461), (820, 461), (680, 712)):
        px, py = f.at(x, y, "cc")
        near = [s for s in lines if abs(s.x-px) < 108*f.s]
        names = [s for s in near if 74*f.s < s.y-py < 103*f.s
                 and re.search("[\u4e00-\u9fff]{2,}", s.text)]
        if names:
            items.append({"name": clean_name(text_of(names)), "at": [px, py],
                          "ready": any("就绪" in s.text and 45*f.s < s.y-py < 74*f.s for s in near)})
    return numbered(items)


def casting_prompt(f):
    return f.crop(618, 951, 1285, 1227, "cb")


def _single_label(f, box, anchor):
    lines = f.in_box(*box, anchor)
    return lines[0].text if len(lines) == 1 else None


def transformation(f):
    """Identify the race picker and its separate, post-animation result."""
    if (_single_label(f, (1400, 325, 1740, 388), "rb") == "种族转换" and
            _single_label(f, (1370, 1030, 1780, 1075), "rb") == "转换" and
            _single_label(f, (1370, 1085, 1780, 1135), "rb") == "取消"):
        return {"stage": "select", "race": _single_label(f, (1410, 406, 1728, 460), "rb"),
                "spell": _single_label(f, (1360, 590, 1790, 642), "rb"),
                "effects": [s.text for s in f.in_box(1335, 645, 1810, 1020, "rb")]}
    if (any("结果" in s.text for s in f.in_box(825, 872, 1070, 925, "cb")) and
            _single_label(f, (800, 1125, 1100, 1185), "cb") == "关闭"):
        spell = _single_label(f, (815, 118, 1178, 215), "ct")
        effects = [s.text for s in f.in_box(660, 951, 1245, 1120, "cb")]
        if spell and any("种族" in text for text in effects):
            return {"stage": "result", "spell": spell, "race": None, "effects": effects}
    return None


def enchantment(f):
    def unit_title():
        # Whole-screen OCR sometimes drops a glyph. Re-read the title only
        # after both right-hand buttons match. Partial text is not enough.
        box = (1400, 325, 1740, 388)
        return (_single_label(f, box, "rb") == "单位附魔" or
                [s.text for s in f.crop(*box, "rb", zoom=2)] == ["单位附魔"])

    if (_single_label(f, (1370, 1030, 1780, 1075), "rb") == "附魔" and
            _single_label(f, (1370, 1085, 1780, 1135), "rb") == "取消" and unit_title()):
        return {"stage": "select", "spell": _single_label(f, (1360, 527, 1790, 566), "rb"),
                "upkeep_text": _single_label(f, (1360, 566, 1790, 601), "rb"),
                "effects": [s.text for s in f.in_box(1335, 605, 1810, 1020, "rb")],
                "affected_text": [s.text for s in f.in_box(40, 214, 605, 1000)]}
    if _single_label(f, (800, 1090, 1100, 1140), "cb") == "继续":
        title = _single_label(f, (705, 1018, 1195, 1080), "cb")
        # The result has a circular spell icon above the centered title.
        def rim(x, y):
            r, g, b = f.pixel(x, y, "cb")
            neutral = 44 <= min(r, g, b) <= max(r, g, b) <= 77 and max(r, g, b)-min(r, g, b) <= 4
            gold = 49 <= r <= 76 and 33 <= g <= 55 and b <= 20 and r-g >= 10
            # Some enchantments have a charcoal rim. A uniformly dark
            # background lacks the light artwork immediately inside the circle.
            if 15 <= min(r, g, b) <= max(r, g, b) <= 24 and max(r, g, b)-min(r, g, b) <= 3:
                inner = f.pixel(x+round((951-x)*.08), y+round((953-y)*.08), "cb")
                return min(inner) >= 75 and max(inner) >= 130
            return neutral or gold
        if title and re.search(r"[一-龥]{2}", title):
            points = ((951, 901), (951, 1006), (898, 950), (1004, 950))
            if sum(rim(x, y) for x, y in points) >= 3:
                return {"stage": "result", "spell": title}
            # Other schools use coloured rims. Verify a common ring colour
            # at all four points, bounded by artwork and a different exterior.
            edge = [f.pixel(x, y, "cb") for x, y in points]
            if all(max(c)-min(c) <= 6 for c in zip(*edge)):
                def contrast(x, y, color):
                    inside = f.pixel(x+round((951-x)*.08), y+round((953-y)*.08), "cb")
                    outside = f.pixel(x-round((951-x)*.08), y-round((953-y)*.08), "cb")
                    return (max(inside) >= 120 and
                            max(abs(a-b) for a, b in zip(inside, color)) >= 55 and
                            max(abs(a-b) for a, b in zip(outside, color)) >= 20)
                if sum(contrast(x, y, rgb) for (x, y), rgb in zip(points, edge)) >= 3:
                    return {"stage": "result", "spell": title}
    return None


def tome_info(f):
    labels = f.crop(555, 461, 1315, 638, "cc")
    name = next((s.text for s in labels if "魔典" in s.text), None)
    if not name:
        name = next((s.text for s in f.in_box(555, 461, 1315, 555, "cc") if "魔典" in s.text), None)
    spells = f.crop(580, 749, 1320, 1018, "cc", zoom=2.3)
    return {"name": name, "description": text_of([s for s in labels if s.y > f.at(0, 583, "cc")[1]]),
            "unlocks": [s.text for s in spells if re.search("[\u4e00-\u9fff]{2}", s.text)]}


def campaign_rows(f):
    lines = f.crop(297, 297, 618, 909, "cc", zoom=1.6)
    rows = []
    for s in lines:
        m = re.fullmatch(r"[回0口。]合(\d{1,4})", normalized(s.text))
        if not m:
            continue
        names = [n for n in lines if 18*f.s < s.y-n.y < 42*f.s and
                 n.left < f.at(362, 0, "cc")[0] and not re.fullmatch(r"\d+", n.text)]
        if len(names) != 1:
            continue
        name = names[0]
        x = f.at(547, 0, "cc")[0]
        y = name.y + round(18*f.s)
        r, g, b = f.image.getpixel((x, y))[:3]
        rows.append({"name": name.text, "turn": int(m[1]), "at": name.point,
                     "selected": b > 39 and b-r > 26})
    return numbered(rows)


def save_rows(f):
    lines = f.crop(631, 301, 1194, 899, "cc", zoom=1.55)
    slots = []
    for s in lines:
        if re.search(r"\d{1,2}:\d\d", normalized(s.text)):
            continue
        if s.left > f.at(724, 0, "cc")[0] or "空的存档" in s.text:
            continue
        if slots and abs(s.y-slots[-1]["at"][1]) < 42*f.s:
            continue
        dates = [d for d in lines if 18*f.s < d.y-s.y < 49*f.s and
                 re.search(r"\d{1,2}:\d\d", normalized(d.text))]
        slots.append({"name": s.text, "at": s.point, "saved_at": dates[0].text if dates else None})
    return numbered(slots)


def city_panel(f):
    lines = f.crop(0, 640, 460, 942)
    return {**city_details(f, lines),
            "queues": [s.text for s in lines if re.search("[\u4e00-\u9fff]{2,}", s.text)],
            "province": text_of(f.in_box(100, 1010, 395, 1130, "lb")) or None}


class View:
    """Semantic UI state derived from one screenshot. No background inputs here."""

    def __init__(self, frame: Frame):
        self.f = frame

    @cached_property
    def hud(self):
        return read_hud(self.f)

    @cached_property
    def turn(self):
        if self.scene in TACTICAL_STOPS | {"tactical", "tactical_confirm", "trespass"}:
            return None
        return self.round_label

    @cached_property
    def round_label(self):
        f = self.f
        # A low-resolution pass can read 回合18 as a genuine-looking 回合1
        # or 回合8. Cross-check the centered counter at two scales on this frame.
        cx, cy = f.at(1722, 1159, "rb")
        wide = (1645, 1120, 1800, 1195)
        votes, centered = {}, set()
        for box, zoom in [(wide, 4.5), (wide, 5), (wide, 4), ((1690, 1140, 1760, 1173), 5),
                          (wide, 3), ((1661, 1134, 1795, 1179), 3.5), (wide, 2),
                          ((1661, 1134, 1795, 1179), 2.6), ((1691, 1142, 1758, 1170), 4),
                          ((1615, 1141, 1825, 1183), 3.3)]:
            for line in f.crop(*box, "rb", zoom=zoom):
                m = re.fullmatch(r"[回0口囗。向固徊][合口凵]:?([1-9]\d{0,3})([“·,」.]?)",
                                 normalized(line.text))
                if not m or abs(line.y-cy) > 6*f.s:
                    continue
                number = int(m[1])
                if m[2]:
                    # A speck just past the number can support, but never
                    # replace, a centered unambiguous reading.
                    if not 3*f.s <= line.x-cx <= 9*f.s:
                        continue
                elif (abs(line.x-cx) > 3*f.s or
                      (len(m[1]) == 1 and line.right-line.left > 45*f.s)):
                    continue
                else:
                    centered.add(number)
                votes[number] = votes.get(number, 0)+1
                if votes[number] >= 2 and number in centered and len(centered) == 1:
                    return number
                break
        if len(centered) > 1:
            return None
        fallback = read_turn_digits(f)
        return fallback if not centered or fallback in centered else None

    @cached_property
    def event(self):
        return event_rows(self.f)

    @cached_property
    def notices(self):
        return quest_notice(self.f) or notice_rows(self.f)

    @cached_property
    def trespass(self):
        return trespass_warning(self.f)

    @cached_property
    def army(self):
        return selected_army(self.f)

    @cached_property
    def city(self):
        return city_panel(self.f)

    @cached_property
    def transformation(self):
        return transformation(self.f)

    @cached_property
    def enchantment(self):
        return enchantment(self.f)

    def _army_under_city_close(self):
        """Veto only the color-only city fallback, never a positive city read."""
        f = self.f
        if (f.has("请确认", "是否确定", "确认操作", "是否要", "你即将", "是否继续") or
                not _tracked_objective(f, f.crop(95, 118, 432, 224)) or
                self.round_label is None or normalized(self.prompt) not in
                {"需要下令", "结束回合", "选择研究"}):
            return False
        # selected_army already validates the movement fraction twice for
        # names containing 军队, and reads strength against the green ink.
        army = self.army
        if not (army and re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{2,12}军队",
                                      normalized(army.get("name") or "")) and
                (army.get("strength") or 0) > 0 and (army.get("max_movement") or 0) > 0 and
                army.get("movement") is not None and 0 <= army["movement"] <= army["max_movement"]):
            return False
        return bool(self.city) and not any(self.city.values())

    @cached_property
    def scene(self):
        f = self.f
        if self.trespass:
            return "trespass"
        if f.has("新游戏") and f.has("加载游戏", "退出游戏", "创建派系"):
            return "menu"
        if f.has("未知界域") and f.has("官方", "选择", "自定义"):
            return "realms"
        if f.has("界域设置", "界域设定") and f.has("下一页", "相对地图大小"):
            return "advanced" if f.has("游戏流程") else "realm_setup"
        if f.has("创建派系", "你的征途") and f.has("筛选", "资料库", "随机派系"):
            return "factions"
        from .tactical import confirmation_scene, is_tactical, tactical_scene
        if preview_check(f) and not self.hud:
            # Lava and a green unit badge can imitate both faction buttons.
            # A collision only vetoes the shortcut. Keep the usual priority of
            # pause, results, shaded dialogs and targeting over the battlefield.
            combat = is_tactical(f, arrows_only=True) and (
                self.round_label is not None or tactical_scene(f) != "tactical")
            if not combat and not confirmation_scene(f):
                return "faction_preview"
        if f.has("正在前往界域", "正在加载"):
            return "loading"
        if f.has("初始魔法", "新的统治者", "塑造新的", "这个界域的主人"):
            return "intro"
        if f.has("开启英雄界面") and f.has("获取奖励", "解除附魔装备"):
            return "reward"
        if f.has("标志性技能") and f.has("可用", "重置技能", "凡世冠军"):
            return "hero_skills"
        if f.has("调整外观") and f.has("声望等级", "方可升级"):
            return "hero"
        if f.has("创建悬赏") and f.has("胜利条件", "军事胜利", "取消追踪"):
            return "quests"
        if f.has("确定要结束", "确定结束回合", "仍然结束回合"):
            return "confirm_turn"
        if f.has("进度未保存", "未保存的进度"):
            return "unsaved"
        if f.has("新存档") and f.has("保存", "存档名称", "空的存档"):
            return "save"
        if f.has("加载存档", "载入存档"):
            return "load"
        if f.has("返回主菜单", "退出至主菜单", "恢复游戏", "返回游戏"):
            return "pause"
        buttons = text_of(f.crop(584, 1040, 1390, 1183, "cb", zoom=2.8))
        if "自动战斗" in buttons and ("手动战斗" in buttons or "撤退" in buttons):
            return "battle"
        if (("观看录像" in buttons and "关闭" in buttons) or reward_offset(f, buttons)
                or f.has("战斗结果", "重播战斗")):
            return "battle_result"
        if confirmation := confirmation_scene(f):
            return confirmation
        if is_tactical(f):
            return tactical_scene(f)
        if f.has("胜利详情", "游戏结束", "最终排名", "进入万神殿"):
            return "game_over"
        header = text_of(f.in_box(612, 37, 1278, 130, "ct"))
        if ("魔典" in header and ("选择" in header or "下一部" in header)) or (
                f.has("初始加成", "显示魔典图书馆") and "魔典" in text_of(f.crop(610, 55, 1280, 138, "ct"))):
            return "tome"
        if ("奥术研究" in text_of(f.in_box(760, 374, 1165, 518, "cc")) or
                f.has("随机重排研究", "显示魔典图书馆", "奥术研究") and
                "奥术研究" in text_of(f.crop(788, 394, 1132, 488, "cc", zoom=1.85))):
            return "research"
        if empire_tree(f) or (f.has("帝国发展") and f.has("理念", "帝国技能", "普通技能")):
            return "empire"
        if f.has("种族转换", "结果") and self.transformation:
            return "race_transform" if self.transformation["stage"] == "select" else "race_transform_result"
        if (f.has("单位附魔", "继续") or (f.has("附魔") and f.has("取消"))) and self.enchantment:
            return "unit_enchant" if self.enchantment["stage"] == "select" else "unit_enchant_result"
        if f.has("取消", "施放法术", "目标无效", "目标不可见") or "取消" in buttons:
            targeting = text_of(casting_prompt(f))
            if "取消" in targeting and any(t in targeting for t in ("目标", "选择己方", "施放法术", "世界框格")):
                return "targeting"
        if any(t in header for t in ("法术书", "世界地图法术", "已准备的法术")) or (
                f.has("关闭") and "准备一项法术" in text_of(f.crop(495, 214, 855, 315, "cc"))):
            return "spells"
        if f.has("帝国关系", "战争正当性平衡") and f.has("谈判", "宣战", "再见", "对方资产"):
            if f.has("你的资产", "对方资产"):
                return "negotiation"
            return "audience"
        if f.has("开始外交", "如何迎接", "进行威胁") and len(contact_rows(f)) >= 2:
            return "contact"
        if f.has("键位绑定") and f.has("键盘与", "恢复默认"):
            return "settings"
        if settings_visible(f):
            return "settings"
        headers = text_of(f.in_box(120, 115, 510, 214))
        if "外交概览" in headers or "外交概览" in text_of(f.crop(130, 106, 512, 210)):
            return "diplomacy"
        if "任务" in headers or f.has("创建悬赏", "万神殿任务"):
            return "quests"
        if "英雄总览" in headers or f.has("英雄容量", "万神殿招募"):
            return "heroes"
        if "收藏" in headers and f.has("收集效果", "神器"):
            return "materials"
        if f.has("物品锻炉", "锻造物品") and f.has("锻造", "灌注"):
            return "forge"
        if army_list_visible(f):
            return "armies"
        if "城邦" in headers and f.has("名称"):
            return "cities"
        if red_close(f, 495, 132) and len(self.hud) >= 2:
            # The city list and hero overview share this close icon. Returning
            # from a hero can leave full-frame OCR blank over the whole list.
            panel = f.crop(52, 99, 491, 328)
            if all(_panel_label(f, panel, text, x, y) for text, x, y in (
                    ("英雄总览", 244, 164), ("英雄", 81, 301), ("监狱", 244, 301), ("墓穴", 407, 301))):
                return "heroes"
            # A red patch on the world map can resemble the list close icon.
            # Veto only this fallback. Keep ordinary map and panel priorities.
            if not _tracked_objective(f, panel) or self.round_label is None:
                return "cities"
        if len(self.hud) >= 2:
            if self.notices:
                return "notice"
            if red_close(f, 944, 122):
                subpanel = f.crop(510, 95, 897, 346)
                if (any(s.text == "贸易路线" and abs(s.y-197*f.s) <= 8*f.s for s in subpanel)
                        and any(s.text.startswith("启用贸易路线") for s in subpanel)):
                    return "trade_routes"
                if "城邦" in text_of(subpanel):
                    return "governance"
            production = text_of(f.crop(530, 125, 849, 204, zoom=2.1))
            if "建造建" in production:
                return "construction"
            if "招募单位" in production:
                return "recruitment"
            if red_close(f, 470, 123) and red_close(f, 903, 122):
                return "city_subpanel"
            if f.has("未并入行省", "生产口粮", "生产货品") or (
                    len(f.in_box(0, 465, 455, 509)) > 3 and f.in_box(0, 317, 460, 443)):
                return "city"
            if red_close(f, 470, 123) and not self._army_under_city_close():
                return "city"
            if self.army:
                return "army"
            if self.round_label or any(t in self.prompt for t in ("需要下令", "结束回合", "选择研究")):
                return "map"
            if self.event:
                return "event"
        return "unknown"

    @cached_property
    def prompt(self):
        text = text_of(self.f.crop(1520, 790, 1808, 901, "rb", zoom=3))
        return text or text_of(self.f.crop(1390, 730, 1860, 956, "rb", zoom=2))

    @cached_property
    def campaigns(self):
        return campaign_rows(self.f)

    @cached_property
    def trade(self):
        from .trade import panel
        return panel(self.f)

    @cached_property
    def choices(self):
        if self.scene == "trade_routes":
            return self.trade[1]
        if self.scene == "load":
            return save_rows(self.f)
        if self.scene == "research":
            return research_rows(self.f)
        if self.scene == "contact":
            return contact_rows(self.f)
        if self.scene == "notice":
            return self.notices
        if self.scene == "spells":
            return spell_rows(self.f)
        if self.scene == "event":
            return self.event
        if self.scene == "armies":
            return army_rows(self.f)
        if self.scene == "cities":
            return city_rows(self.f)
        if self.scene in ("construction", "recruitment"):
            return production_rows(self.f, self.scene == "recruitment")
        return []

    @cached_property
    def tactical(self):
        from .tactical import describe
        return describe(self)

    def describe(self, include_text=False):
        f = self.f
        result = {"screen": self.scene, "size": [f.w, f.h], "turn": self.turn}
        if len(self.hud) >= 2:
            result["resources"] = self.hud
        if self.scene in MAP | LISTS | CITY:
            result["prompt"] = self.prompt or None
            result["research_badge"] = research_badge(f)
        if self.scene in CITY or self.scene == "trade_routes":
            result["city"] = self.city
        if self.scene == "trade_routes":
            result["trade_routes"] = self.trade[0]
        if self.scene == "governance":
            result["governance"] = governance(f)
        if self.scene == "trespass":
            result["trespass"] = self.trespass
        if self.scene in {"hero", "hero_skills"}:
            title = f.in_box(1410, 111, 1849, 168, "rt")
            level = re.search(r"等级(\d{1,2})", text_of(f.in_box(1410, 203, 1849, 246, "rt")))
            result["hero"] = {"name": clean_name(text_of(title)) or None,
                              "level": int(level[1]) if level else None,
                              "visible_abilities": [s.text for s in f.in_box(1452, 424, 1727, 981, "rt")
                                                    if re.search("[一-龥]{2,}", s.text)]}
        if self.scene == "load":
            result["campaigns"] = self.campaigns
        if self.scene == "spells":
            result["prepared"] = prepared_spells(f)
        if self.scene == "tome":
            result["tome"] = tome_info(f)
        if self.scene == "targeting":
            result["targeting"] = [s.text for s in casting_prompt(f)]
        if self.scene in {"race_transform", "race_transform_result"}:
            result["transformation"] = self.transformation
        if self.scene in {"unit_enchant", "unit_enchant_result"}:
            result["enchantment"] = self.enchantment
        if self.scene == "army" or (self.scene == "armies" and self.army):
            result["army"] = self.army
        if self.choices:
            result["choices"] = self.choices
        if self.scene in TACTICAL_STOPS | {"tactical"}:
            result["tactical"] = self.tactical
        if self.scene in {"battle", "battle_result"}:
            result["battle"] = battle_details(f, self.scene == "battle_result")
        if self.scene == "event":
            last = self.choices[0]["at"][1]
            rows = f.crop(75, 125, 1140, 1180, zoom=1.65)
            result["story"] = [s.text for s in rows if s.y < last-25*f.s and len(s.text) >= 3]
        if include_text or self.scene not in (MAP | LISTS | CITY | {
                "event", "research", "menu", "realm_setup", "realms", "factions", "faction_preview", "governance"}):
            result["text"] = [s.as_dict() for s in f.lines]
        return result
