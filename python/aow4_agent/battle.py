"""Read a battle dialog from one frame. No clicks or implicit acceptance."""
from __future__ import annotations

import re
from statistics import median

from .ocr import normalized


def _red_zero(image):
    """OCR often drops a lone red zero. Check for a single hollow glyph."""
    dots = {(x, y) for y in range(image.height) for x in range(image.width)
            for r, g, b in [image.getpixel((x, y))[:3]] if r >= 180 and max(g, b) < 95}
    if not 32 <= len(dots) <= 85:
        return False
    xs, ys = zip(*dots)
    l, t, r, b = min(xs), min(ys), max(xs), max(ys)
    if not (7 <= r-l <= 11 and 10 <= b-t <= 15):
        return False
    cx, cy = (l+r)//2, (t+b)//2
    return (all(any((x, y) in dots for x in range(l, r+1)) for y in range(t, b+1))
            and all(any((x, y) in dots for y in range(t, b+1)) for x in range(l, r+1))
            and not any((x, y) in dots for x in range(cx-1, cx+2) for y in range(cy-1, cy+2)))


def reward_offset(f, labels=None):
    """Combat loot moves only the centre result controls up by 67 px."""
    if labels is None:
        labels = " ".join(s.text for s in f.crop(584, 1040, 1390, 1183, "cb", zoom=2.8))
    if "关闭" not in labels or "收集" not in labels:
        return 0
    raised = [s.text for s in f.crop(584, 973, 1390, 1116, "cb", zoom=2.8)]
    return -67 if raised.count("观看录像") == raised.count("关闭") == 1 else 0


def _power(f, right, finished, offset=0):
    # Keep the shields and the balance bar outside the OCR box.
    y = 994 + offset if finished else 945
    left, end = (1134, 1196) if right else (700, 765)
    box = f.region(left, y-15, end, y+14, "cb")
    image = f.image.crop(box)
    if finished and f.s == 1 and _red_zero(image):
        return 0
    ink = image.getchannel("G").point(lambda x: 255 if x >= 145 else 0)
    bounds = ink.getbbox() if f.s == 1 else None

    def value_of(lines):
        if len(lines) != 1 or not re.fullmatch(r"[1-9]\d{1,4}", value := normalized(lines[0].text)):
            return None
        # Two zooms can both give 29 for 2449. Confirm the *complete* span
        # of the green digits. Preview and result fonts have different sizes.
        if bounds and 10 <= bounds[3]-bounds[1] <= 15:
            if abs(bounds[2]-bounds[0]-(10 if finished else 9)*len(value)) > 3:
                return None
        return value

    votes = []
    for zoom in (2.8, 4.5, 2):
        if value := value_of(f.scan(box, zoom/f.s)):
            if value in votes:
                return int(value)
            votes.append(value)
    # A bright map behind pale green numbers can swallow the leading digit.
    # Try a high contrast crop of the same pixels, never a later scene.
    for zoom in (2.8, 3.5, 2):
        if value := value_of(f.reader(ink, None, zoom/f.s)):
            if value in votes:
                return int(value)
            votes.append(value)
    if bounds and 10 <= bounds[3]-bounds[1] <= 15:
        from PIL import ImageOps
        padded = ImageOps.expand(ink, border=10, fill=0)
        for zoom in (2.8, 4.5):
            if value := value_of(f.reader(padded, None, zoom)):
                if value in votes:
                    return int(value)
                votes.append(value)
    return None


def _dim_skull(f, x, y):
    """Check the red forehead and both dark eye sockets on a dimmed portrait."""
    def patch(l, t, r, b):
        return f.image.crop((x+l, y+t, x+r, y+b)).get_flattened_data()

    forehead = sum(r >= 55 and r >= max(g, b)+20 for r, g, b in patch(30, 43, 47, 56))
    if forehead < 150:
        return False
    for cx in (28, 48):
        eye = sum(r < 85 and r <= max(g, b)+15 for r, g, b in patch(cx-3, 63, cx+4, 68))
        if eye < 22:
            return False
    return True


def _blue_portrait_skull(f, x, y):
    # Over a bright blue portrait the translucent skull is nearly grey. Its
    # forehead and jaw still have a red tint around two darker blue sockets.
    def patch(l, t, r, b):
        pixels = list(f.image.crop((x+l, y+t, x+r, y+b)).get_flattened_data())
        return median(r for r, g, b in pixels), median(r-b for r, g, b in pixels)

    face = [patch(30, 43, 47, 56), patch(31, 75, 46, 82)]
    eyes = [patch(25, 63, 32, 68), patch(45, 63, 52, 68)]
    return (all(tint >= 10 for _, tint in face) and all(tint <= -10 for _, tint in eyes)
            and min(r for r, _ in face) >= max(r for r, _ in eyes)+30)


def _dim_bar(hp):
    """Accept an unbroken, left-anchored dark red bar, never a red portrait."""
    pixels = hp.load()
    for x in range(2, 10):
        if sum(r >= 51 and g <= 15 and b <= 15 for r, g, b in
               (pixels[x, j] for j in range(hp.height))) < 3:
            return False
    return True


def _red_sliver(f, x, y):
    """Some surviving portraits show only one or two columns of red HP."""
    patch = f.image.crop((x+3, y+113, x+10, y+119))
    # Across all six scanlines, one saturated column or two medium-red
    # columns must touch the start. Insist on an empty bar just after them.
    if max(hi for _, hi in patch.crop((4, 0, 7, 6)).getextrema()) >= 20:
        return False
    col = []
    for i in range(3):
        pixels = patch.crop((i, 0, i+1, 6)).get_flattened_data()
        col.append(min(r if max(g, b) <= 12 and r >= max(g, b)*3 else 0 for r, g, b in pixels))
    return col[0] >= 50 or min(col[1:3]) >= 32


def _dim_hero_bar(f, x, y):
    """A dark wide rim plus a bounded health bar proves occupancy only."""
    pixels = f.image.load()

    def rim(i):
        r, g, b = pixels[x+i, y]
        return (45 <= r < 88 and 2 <= r-g <= 11 and 6 <= r-b <= 20
                and r-pixels[x+i, y+1][0] >= 44)

    # The border must bridge the normal card gap and extend into the
    # extra width of the hero portrait, even when the row layout is guessed.
    if (sum(rim(i) for i in range(5, 70, 6)) < 9 or
            not all(rim(i) for i in (75, 76, 77, 78, 79, 84, 90, 104))):
        return False

    # Check the common seven inner scanlines. The outer antialiasing
    # differs by row. Require a dark rail above, below and after the fill.
    if any(max(pixels[x+2, y+j]) >= 20 for j in range(113, 120)):
        return False
    width = 0
    for i in range(3, 108):
        if max(pixels[x+i, y+111] + pixels[x+i, y+121]) >= 20:
            return False
        col = [pixels[x+i, y+j] for j in range(113, 120)]
        if all(g >= 20 and g > r*1.42 and g > b*1.22 for r, g, b in col):
            if i != 3+width:
                return False
            width += 1
        elif any(max(rgb) >= 20 for rgb in col):
            return False
    return 16 <= width <= 101


def _slot(f, x, y, finished, zero_power=False, wide=False):
    """Use the card rim and health bar independently. A blank bar alone never proves death."""
    pixels = f.image.load()
    edge, shadow, empty, obscured = [], [], 0, 0
    for col in range(x+5, x+70, 6):
        r, g, b = pixels[col, y][:3]
        drop = r-pixels[col, y+1][0]
        if r > 87 and r-g >= 8 and r-b >= 20 and drop >= 48:
            edge.append(r-g)
        if r >= 60 and r-g >= 4 and r-b >= 8 and drop >= 44:
            shadow.append(r-g)
        elif 11 <= drop <= 40 or (40 < drop <= 44 and r <= 54):
            empty += 1
            obscured += drop >= 30
    hp = f.image.crop((x+3, y+114, x+71, y+118))
    health = [(g > 70 and g > r*1.45 and b < 95) or (r > 70 and max(g, b) < 25)
              for r, g, b in hp.get_flattened_data()]
    filled = sum(health)
    if len(edge) < 9:
        # In a result panel a darkened card can still carry HP. Keep the
        # count, but withhold losses when a captured/obscured card is possible.
        if finished and len(shadow) >= 9:
            tint = median(shadow)
            if 8 <= tint < 28 and _dim_bar(hp):
                return "alive"
            if 4 <= tint < 28 and _red_sliver(f, x, y):
                return "alive"
            if tint >= 35 and all(hi < 20 for lo, hi in hp.getextrema()):
                edge = shadow
            else:
                return "uncertain"
    if len(edge) < 9:
        if finished and obscured >= 9:
            # A dark overlay over a withdrawing hero or a modal tooltip can
            # resemble an unused card. Never discard such a final slot.
            faint = sum(g > 18 and g > r*1.42 and g > b*1.22
                        for r, g, b in hp.get_flattened_data())
            return "uncertain" if faint > 100 else "unknown"
        # Small red patches on the map can fall behind an unused third
        # row. A short health bar starts on the left edge of the card.
        start = sum(health[i:i+10].count(True) for i in range(0, len(health), hp.width))
        if len(edge) >= 3 or filled >= 32 or (filled >= 12 and (start >= 3 or edge or empty)):
            return "unknown"
        # Empty slots have a dim border. Missing pixels are not proof that
        # the last unit survived or that the slot was empty.
        if finished and wide and not zero_power and empty < 9 and _dim_hero_bar(f, x, y):
            return "uncertain"
        return "empty" if empty >= 9 else "absent"
    tint = median(edge)
    if filled >= 6 and tint < 32:
        return "alive"
    if finished and tint < 28 and _red_sliver(f, x, y):
        return "alive"
    if finished and tint >= 28 and all(hi < 20 for lo, hi in hp.getextrema()):
        if wide:
            x += 17  # The first hero's portrait is 34 pixels wider.
        center = f.image.crop((x+18, y+27, x+60, y+79))
        red = sum(r > 95 and r > 1.5*max(g, b) for r, g, b in center.get_flattened_data())
        if red >= (80 if tint >= 35 else 128) or (zero_power and ((red >= 30 and _dim_skull(f, x, y)) or
                                        _blue_portrait_skull(f, x, y))):
            return "lost"
    return "uncertain"


def _starts(f, right, y):
    # A hero portrait is 34 pixels wider than a normal card. Left-aligned
    # rows then shift every later slot. Check the gap after a normal card.
    if not right:
        if f.pixel(98, y)[0] - max(f.pixel(100, y)[0], f.pixel(101, y)[0]) > 45:
            return (23, 102, 181, 261, 340, 419)
        return (23, 136, 216, 295, 374, 453)
    # The neutral garrison panel in wonders starts 43 px further left.
    # Require both the first rim and all six gaps. A wide hero portrait
    # alone cannot establish this layout.
    def drop(x):
        return f.pixel(x, y)[0] - f.pixel(x, y+1)[0]

    # Opposing leaders can place all preview rows at a common left edge.
    # A wide portrait changes the offset within that row only.
    if (abs(drop(1328)) < 28 and all(drop(x) >= 48 for x in (1336, 1344, 1353, 1396))):
        if abs(drop(1408)) < 15 and abs(drop(1409)) < 19:
            return (1330, 1410, 1489, 1568, 1647, 1727)
        if drop(1408) >= 45 and abs(drop(1442)) < 15 and abs(drop(1443)) < 19:
            return (1330, 1444, 1523, 1602, 1682, 1761)
    if (all(drop(x) >= 48 for x in (1366, 1369, 1400, 1433)) and
            all(abs(drop(x)) < 10 for x in (1439, 1518, 1598, 1677, 1756, 1835))):
        return (1362, 1441, 1520, 1600, 1679, 1758)
    if (abs(drop(1369)) < 28 and abs(drop(1449)) < 15 and abs(drop(1450)) < 19
            and all(drop(x) >= 48 for x in (1377, 1385, 1394, 1436))):
        return (1371, 1451, 1530, 1609, 1688, 1768)
    # On the right, a wider first card extends toward the center.
    rim = [f.pixel(x, y)[0]-f.pixel(x, y+1)[0] for x in (1375, 1380, 1390, 1400)]
    return (1371 if median(rim) >= 48 else 1405, 1485, 1564, 1643, 1722, 1801)


def _roster(f, right, finished, power, detail=None):
    # Only claim counts on the calibrated layout. Slot numbers refer to visible
    # rows, not persistent unit IDs. A partial row never means zero casualties.
    if f.image.size != (1902, 1233) or f.image.mode != "RGB":
        return None, None, None
    n = 0
    lost = []
    uncertain = []
    empty_row = False
    for row, y in enumerate((534, 663, 792), 1):
        starts = _starts(f, right, y)
        wide = starts[1]-starts[0] > 90
        states = [_slot(f, x, y, finished, power == 0, wide and col == 0)
                  for col, x in enumerate(starts)]
        if all(state == "absent" for state in states):
            empty_row = True
            continue
        if empty_row or states[0] == "empty":
            return None, None, None
        blank = False
        for col, state in enumerate(states, 1):
            if state == "empty":
                blank = True
                continue
            if state in {"unknown", "absent"} or blank:
                return None, None, None
            n += 1
            if state == "uncertain":
                uncertain.append([row, col])
            if state == "lost":
                lost.append([row, col])
    if not n or not finished or uncertain:
        if detail is not None and finished and uncertain:
            # A captive or a fleeing hero may still have HP. Preserve the
            # positive evidence without calling all survivors or casualties.
            detail.update(skull_slots=lost, unchecked_slots=uncertain)
        return n or None, None, None
    if power is not None and (power == 0) != (len(lost) == n):
        return n, None, None
    return n, len(lost), lost


def _allow_spells(f):
    # Distinguish the auto-combat spell star from the reinforcement checkbox.
    # Both positions show a star. A missing star is never proof of "off".
    label = f.crop(877, 1015, 1146, 1053, "cb", zoom=2.5)
    if "ai在自动战斗中使用法术" not in normalized("".join(s.text for s in label)):
        return None
    star = f.image.crop(f.region(847, 1020, 876, 1049, "cb")).convert("RGB").resize((29, 29))

    def cyan(x, y):
        r, g, b = star.getpixel((x, y))
        return b > 145 and g > 122 and r+50 < g

    # Check the two long arms and dark spaces between them. A solid patch,
    # faded frame or partially obscured control cannot verify the setting.
    if (sum(cyan(i, 14) for i in range(4, 25)) >= 17 and
            sum(cyan(14, i) for i in range(4, 25)) >= 17 and
            95 <= sum(cyan(x, y) for x in range(29) for y in range(29)) <= 215):
        return True

    def blue(x, y):
        r, g, b = star.getpixel((x, y))
        return (25 <= r <= 98 and 43 <= g <= 109 and 70 <= b <= 135 and
                b >= r+28 and b >= g+17)

    # The unchecked blue star is smaller and has a filled centre. An
    # obscured or fading cyan star must not pass as unchecked.
    if (not any(cyan(x, y) for x in range(29) for y in range(29)) and
            sum(blue(i, 14) for i in range(5, 24)) >= 17 and
            sum(blue(14, i) for i in range(5, 25)) >= 17 and
            all(blue(x, y) for x in range(12, 17) for y in range(12, 17)) and
            83 <= sum(blue(x, y) for x in range(29) for y in range(29)) <= 143):
        return False


def _ink_title(f, offset, outcomes):
    """Two concordant OCR readings of the title itself, on this frame only."""
    from PIL import ImageOps

    title = f.image.crop(f.region(878, 884+offset, 1024, 977+offset, "cb"))
    known = set()
    for channel in ("G", "R"):
        ink = title.getchannel(channel).point(lambda x: 0 if x > 180 else 255)
        if ink.getextrema() != (0, 255):
            continue
        strip = ImageOps.expand(ink, border=(34, 15), fill=255)
        labels = [normalized("".join(line.text for line in f.reader(strip, None, z/f.s)))
                  for z in (1, 2)]
        if labels[0] == labels[1] and labels[0] in outcomes:
            known.add(labels[0])
    return known


def battle_details(f, finished):
    def text(lines):
        return " ".join(s.text for s in lines) or None

    off = reward_offset(f) if finished else 0
    caption = (text(f.crop(819, 864+off, 1085, 974+off, "cb", zoom=2.8)) if finished else
               text(f.crop(789, 882, 1114, 927, "cb", zoom=2)))
    if not finished and not re.fullmatch(r"[一-龥]{1,6}战斗", caption or ""):
        # A bright snowy landscape can hide a green forecast in grayscale.
        # Retry on this frame only. A missing forecast is never inferred from power.
        from PIL import ImageChops
        box = f.image.crop(f.region(789, 882, 1114, 927, "cb"))
        green = ImageChops.subtract(box.getchannel("G"), box.getchannel("R"))
        ink = green.point(lambda x: 255 if x > 44 else 0)
        alt = text(f.reader(ink, None, 2/f.s))
        if re.fullmatch(r"[一-龥]{1,6}战斗", alt or ""):
            caption = alt
    outcome = None
    if finished:
        outcomes = {"胜利": "victory", "失败": "defeat", "战败": "defeat", "平局": "draw"}
        # Decorative strokes near a result can be read as punctuation.
        # Only strip the edges so conflicting words still require a second read.
        trim = "’'、，。.,·；; "
        title = normalized(caption or "").strip(trim)
        if title not in outcomes:
            # Large red defeat lettering disappears in the enlarged grey crop.
            # Check the title on the original frame and its red channel. Do not
            # infer the winner from remaining power or the side of the player.
            box = f.region(819, 864+off, 1085, 974+off, "cb")
            red = f.image.crop(box).getchannel("R")
            candidates = {normalized(s.text).strip(trim)
                          for s in f.in_box(871, 900+off, 1031, 965+off, "cb")}
            candidates.add(normalized(text(f.reader(red, None, 1/f.s)) or ""))
            known = candidates.intersection(outcomes)
            if not known and f.image.mode == "RGB":
                known = _ink_title(f, off, outcomes)
            if len(known) == 1:
                caption = title = known.pop()
        outcome = outcomes.get(title)
        if outcome:
            caption = title
    result = {
        "caption": caption, "stage": "result" if finished else "preview", "outcome": outcome,
        "left": text(f.in_box(24, 445, 515, 532, "lc")),
        "right": text(f.in_box(1372, 445, 1885, 532, "rc")),
        "buttons": [s.as_dict() for s in f.crop(584, 1040+off, 1390, 1183+off, "cb", zoom=2.8)],
    }
    if not finished:
        result["allow_spells"] = _allow_spells(f)
    for side in ("left", "right"):
        right = side == "right"
        power = _power(f, right, finished, off)
        partial = {}
        units, losses, lost = _roster(f, right, finished, power, partial)
        if partial:
            result[side+"_partial"] = partial
        result.update({side+"_power": power, side+"_units": units,
                       side+"_losses": losses, side+"_lost_slots": lost})
    return result
