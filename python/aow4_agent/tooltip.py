"""Read visible hover panels. Nothing here sends an order or infers target legality."""
from __future__ import annotations

import re

from .ocr import normalized


def _panels(f):
    """Find gold horizontal borders framing a dark blue/purple tooltip near the cursor.

    Work in client pixels and scale only the scan thresholds. Panel separators
    can look like borders, so keep the full rectangle as well as inner sections.
    """
    from PIL import Image, ImageChops as C

    red, green, blue = f.image.split()
    dark = C.darker(green.point(lambda v: 255 if v < 59 else 0),
                    C.subtract(blue, red).point(lambda v: 255 if v >= 2 else 0))
    gold = C.darker(C.subtract(red, green).point(lambda v: 255 if v >= 2 else 0),
                    C.subtract(green, blue).point(lambda v: 255 if v > 2 else 0))
    gold = C.darker(gold, red.point(lambda v: 255 if 60 < v < 193 else 0))
    # Group about eight columns into one sample. Fill a single gap in a thin outline.
    border = C.darker(C.lighter(gold, C.offset(gold, 0, 1)), C.offset(dark, 0, -max(3, round(5*f.s))))
    width = max(1, int(f.w / (8*f.s)))
    border = border.resize((width, f.h), Image.Resampling.BOX)
    border = C.lighter(border, C.darker(C.offset(border, 1, 0), C.offset(border, -1, 0)))
    packed = border.point(lambda v: 255 if v > 96 else 0).tobytes()
    for m in re.finditer(b"\xff{12,}", packed):
        top, col = divmod(m.start(), width)
        left = round(col*f.w/width)
        right = round((m.end() % width)*f.w/width)
        if not (78*f.s < top < f.h-34 and 90*f.s <= right-left <= 660*f.s):
            continue
        height = min(f.h-top, round(1024*f.s))
        def profile(mask):
            region = mask.crop((left, top, right, top+height))
            return region.resize((1, height), Image.Resampling.BOX).tobytes()
        fill = profile(dark)
        if min(fill[4:8]) < 173 or fill[3] < 108:
            continue
        outline = profile(gold)
        for z in range(height-2, 33, -1):
            if outline[z] <= 140 or min(fill[z-1], fill[z+1]) >= 55 or fill[z] >= 55 or fill[z-3] <= 145:
                continue
            # Discard pairs of unrelated panel borders spanning the map.
            if sum(fill[4:z-3]) < 153*(z-7) or any(sum(fill[j:j+10]) <= 230 for j in range(4, z-10, 10)):
                continue
            yield left, top, right, top+z
            break


def _power(f, x, y):
    # A shield on either side can look like an extra digit. Use a narrow crop.
    votes = []
    for half, zoom in ((27, 2.5), (27, 3.5), (27, 4), (25, 2.5), (25, 3.5)):
        box = (round(x-half*f.s), round(y-14*f.s), round(x+half*f.s), round(y+16*f.s))
        parts = f.scan(box, zoom/f.s)
        text = normalized("".join(line.text for line in parts))
        if re.fullmatch(r"[1-9]\d{0,4}", text):
            n = int(text)
            if n in votes:
                return n
            votes.append(n)
    return None


def _heart(f, right, top):
    # The unit tooltip has a small red heart in the upper-right corner.
    def red(dx, dy):
        x, y = right-round(dx*f.s), top+round(dy*f.s)
        r, g, b = f.image.getpixel((x, y))[:3]
        return r >= 140 and r > 2*g and r > 1.65*b
    return all(12 <= sum(red(x, y) for x in range(5, 36)) <= 22 for y in (14, 15))


def _header_hp(f, right, top):
    # A tight crop excludes the heart, rank XP and movement fractions. Require
    # agreement at different zoom levels when the whole panel is unclear.
    box = (right-round(110*f.s), top+round(4*f.s),
           right-round(33*f.s), top+round(40*f.s))
    votes = []
    for zoom in (1.8, 2, 2.5):
        rows = f.scan(box, zoom/f.s)
        if len(rows) != 1:
            continue
        m = re.fullmatch(r"(\d{1,3})/(\d{2,3})", normalized(rows[0].text))
        if m and 0 <= int(m[1]) <= int(m[2]):
            pair = [int(m[1]), int(m[2])]
            if pair in votes:
                return pair
            votes.append(pair)


def tooltip(f, at, *, army_card=False):
    """Return only a nearby, framed, readable panel. Failure means unknown."""
    x, y = at
    boxes = []
    for l, t, r, b in _panels(f):
        dx = max(l-x, x-r, 0)
        dy = max(t-y, y-b, 0)
        # An army card tooltip can sit above the entire row of portraits.
        # This exception is only for an explicit card hover and a heart header.
        if army_card:
            if (0 <= y-b <= 165*f.s and min(abs(x-l), abs(x-r)) <= 45*f.s and
                    r-l >= 210*f.s and b-t >= 100*f.s and _heart(f, r, t)):
                boxes.append((l, t, r, b))
        elif dx**2 + dy**2 <= (102*f.s)**2:
            boxes.append((l, t, r, b))
    if not boxes:
        return {"found": False}
    l, t, r, b = max(boxes, key=lambda q: (q[2]-q[0])*(q[3]-q[1]))
    rows = f.scan((l, t+2, r, b-2), 2.35/f.s)
    # A short terrain panel always has room for two rows. At 2.35× the
    # movement-cost row can be dropped even when the title is legible.
    if len(rows) < 2 and 56*f.s <= b-t <= 85*f.s and r-l <= 320*f.s:
        alt = f.scan((l, t+2, r, b-2), 2/f.s)
        if len(alt) > len(rows):
            rows = alt
    lines = [s.text for s in rows]
    if not lines:
        return {"found": False}
    data = {"found": True, "box": [l, t, r, b], "lines": lines, "kind": "text"}
    title = next((s.text for s in rows if s.y-t < 41*f.s and re.search("[\u4e00-\u9fff]", s.text)), None)
    if title:
        data["title"] = title
    if title and title.startswith("攻击") and any("战斗" in text for text in lines[1:]):
        data.update(kind="attack_preview", forecast=next(text for text in lines[1:] if "战斗" in text))
        if 480*f.s < r-l < 535*f.s:
            data["left_power"] = _power(f, l+121*f.s, b-56*f.s)
            data["right_power"] = _power(f, r-120*f.s, b-56*f.s)
        return data
    for i, line in enumerate(lines):
        cost = re.search(r"(?<!\d)(\d{1,3})\D{0,3}移动点数花费", normalized(line))
        if cost:
            data.update(kind="movement_cost", movement_cost=int(cost[1]))
            if i:
                data["terrain"] = lines[i-1]
            break
    if any("单位" in s for s in lines[:4]):
        hp = next((re.fullmatch(r"(\d{1,4})/(\d{1,4})", normalized(s.text))
                   for s in rows if s.y-t < 42*f.s and s.x-l > (r-l)*.55 and "/" in normalized(s.text)), None)
        if hp and 0 <= int(hp[1]) <= int(hp[2]) and int(hp[2]) > 0:
            data.update(kind="unit", hp=[int(hp[1]), int(hp[2])])
    if (title and data["kind"] == "text" and r-l >= 210*f.s and b-t >= 100*f.s and
            _heart(f, r, t)):
        pair = _header_hp(f, r, t)
        if pair:
            data.update(kind="unit", hp=pair)
    return data
