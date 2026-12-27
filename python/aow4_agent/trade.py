"""Read the city trade panel and verify one explicit route order."""
from __future__ import annotations

import re

from . import GameError
from .ocr import normalized, read


def _capacity_retry(crop, reader):
    """Isolate the three visible glyphs, including the slash on a full 1/1 route."""
    from PIL import Image, ImageChops, ImageOps

    r, _, b = crop.split()
    gray = ImageChops.darker(r, b)
    mask = gray.point(lambda x: 255 if x >= 130 else 0)
    for left, right, width, height in ((0, 23, 10, 12), (23, 34, 6, 16), (34, 50, 10, 12)):
        rect = mask.crop((left, 0, right, mask.height)).getbbox()
        if not rect:
            return
        x0, y0, x1, y1 = rect
        if (not 0 < x0 < x1 < right-left or not 3 <= x1-x0 <= width or
                abs(y1-y0-height) > 2 or not 16 <= (y0+y1)//2 <= 20):
            return
    for pitch, level, zoom, reverse in ((45, 71, 2, True), (46, 85, 2.2, False)):
        ink = gray.crop((8, 0, 48, 31)).point(lambda x: min(255, max(0, 4*(x-level))))
        row = Image.new("L", (20+pitch*5, 49))
        for i in range(5):
            row.paste(ink, (10+i*pitch, 8))
        labels = reader(ImageOps.invert(row) if reverse else row, None, zoom)
        if len(labels) == 1:
            match = re.fullmatch(r"(([0-9])/([1-9]))\1{4}", normalized(labels[0].text))
            if match and int(match[2]) <= int(match[3]):
                yield int(match[2]), int(match[3])


def _capacity(f):
    # The gold route icon often turns 0/1 into 0/10. Crop before the icon.
    # A wider denominator is outside this verified, single-digit layout.
    from PIL import Image

    crop = f.image.crop((736, 239, 786, 270))
    strip = Image.new("RGB", (280, 41))
    for i in range(5):
        strip.paste(crop, (15+50*i, 5))
    votes = []
    for zoom in (1.8, 3, 1.5, 2):
        labels = f.reader(strip, None, zoom)
        if len(labels) != 1:
            continue
        match = re.fullmatch(r"(([0-9])/([1-9]))\1{4}", normalized(labels[0].text))
        if match and int(match[2]) <= int(match[3]):
            votes.append((int(match[2]), int(match[3])))
            if len(votes) == 2:
                break
    if len(votes) < 2 and f.image.size == (1902, 1233) and crop.mode == "RGB":
        votes.extend(_capacity_retry(crop, f.reader))
    return votes[0] if len(votes) >= 2 and len(set(votes)) == 1 else (None, None)


def _numbers(f, boxes):
    """Read the white numbers only. Repeat each field so OCR retains lone digits."""
    from PIL import Image, ImageChops as C

    def sheet(threshold):
        image = Image.new("L", (250, len(boxes)*30+10))
        widths = []
        for i, box in enumerate(boxes):
            r, g, b = f.image.crop(box).split()
            gray = C.darker(C.darker(r, b), g)
            bounds = gray.point(lambda v: 255 if v > 122 else 0).getbbox()
            if not bounds or bounds[0] == 0 or bounds[2] == gray.width:
                widths.append(0)
                continue
            widths.append(bounds[2]-bounds[0])
            gray = gray.crop((bounds[0]-1, 0, bounds[2]+1, gray.height))
            gray = gray.point(lambda v: min(255, max(0, int((v-threshold)*1.6))))
            pitch = gray.width+3
            for j in range(4):
                image.paste(gray, (125-2*pitch+2+j*pitch, i*30+5))
        return image, widths

    votes = [[] for _ in boxes]
    if not boxes:
        return []
    for threshold, zoom, english in ((35, 2.1, False), (65, 2.8, False),
                                     (15, 3, True), (15, 2, True)):
        if english and f.reader is not read:
            continue
        image, widths = sheet(threshold)
        try:
            lines = read(image, None, zoom, "en-US") if english else f.reader(image, None, zoom)
        except (GameError, OSError):
            if not english:
                raise
            break
        for i, width in enumerate(widths):
            near = [s for s in lines if abs(s.y-(17+i*30)) <= 6]
            if len(near) != 1 or not width:
                continue
            m = re.fullmatch(r"([1-9]\d{0,3})\1{3}", normalized(near[0].text))
            if m and abs(width-9*len(m[1])) <= 3:
                votes[i].append(int(m[1]))
        if all(not w or len(v) >= 2 for w, v in zip(widths, votes)):
            break
    return [v[0] if len(v) >= 2 and len(set(v)) == 1 else None for v in votes]


def _confirm_boxes(f):
    # Selection moves the camera and adds an independent quote at the bottom.
    if [s.text for s in f.crop(580, 1160, 726, 1197)] != ["建立贸易路线"]:
        return None
    red = [x for x in range(726, 810) if any(
        r > 125 and r > 2*g and r > 2*b for r, g, b in
        (f.pixel(x, y) for y in range(1166, 1194)))]
    if not red or not (12 <= red[-1]-red[0] <= 16 and 748 <= red[0] <= 775):
        return None
    if not all(g-r >= 55 and b-r >= 45 and g >= 80
               for r, g, b in (f.pixel(x, 1194) for x in (707, 715))):
        return None
    # The draft icon shifts horizontally with the printed cost.
    x = red[0]
    return [(x+15, 1167, x+39, 1192), (725, 1167, x-1, 1192)]


def _layout(f):
    # Count rows independently from the section headings. A missed or
    # clipped row could conceal a second destination of the same name.
    labels = ["自由城邦", "领袖", "哨站", "外来贸易路线"]
    original = f.crop(608, 266, 827, 1137, zoom=2.2)
    headings = [s for s in original if abs(s.x-711) <= 7]
    if [s.text for s in headings] != labels:
        # Selection can shift OCR boxes without moving the section dividers.
        # Recover only horizontal drift. All original labels must be visible
        # once in order, then independently centred at two other scales.
        anchors = [s for s in original if s.text in labels]
        if ([s.text for s in anchors] != labels or any(abs(s.x-711) > 12 for s in anchors)
                or any(s.text not in labels for s in headings)):
            return [], False
        previous = []
        for zoom in (2, 2.5):
            lines = f.crop(608, 266, 827, 1137, zoom=zoom)
            headings = [s for s in lines if abs(s.x-711) <= 7 or s.text in labels]
            if ([s.text for s in headings] != labels or
                    any(abs(s.x-711) > 7 or abs(s.y-a.y) > 2 for s, a in zip(headings, anchors)) or
                    any(abs(s.x-p.x) > 2 or abs(s.y-p.y) > 2 for s, p in zip(headings, previous))):
                return [], False
            previous = headings
    positions = []
    complete = abs(headings[0].y-290) <= 3
    for first, last in zip(headings, headings[1:]):
        length = last.y-first.y-40
        count = round(length/81.5)
        if count < 0 or abs(length-count*81.5) > 4:
            complete = False
        for i in range(count):
            top = round(first.y+23+i*81.5)
            edges = [y for y in range(top-3, top+4) if
                     f.pixel(808, y)[1] >= 44 and f.pixel(808, y-1)[1] < 31 and
                     f.pixel(808, y+1)[1] >= 14 and f.pixel(808, y+20)[1] >= 12]
            if len(edges) != 1:
                complete = False
                continue
            positions.append((first.text, edges[0]))
    return positions, complete


def _destination(lines, top):
    names = []
    for sample in lines:
        matches = [s for s in sample if 542 <= s.left <= 550 and
                   min(abs(s.y-top-21), abs(s.y-top-37)) <= 5 and
                   re.fullmatch(r"[一-鿿]{2,14}", s.text) and
                   abs(s.right-s.left-18.5*len(s.text)) <= 5]
        if len(matches) == 1:
            names.append(matches[0].text)
    if len(names) >= 2 and len(set(names)) == 1:
        return names[0]


def panel(f):
    data = {"used": None, "capacity": None, "selected": None,
            "confirm": None, "complete": False, "visible_only": True}
    if f.image.size != (1902, 1233):
        return data, []
    used, capacity = _capacity(f)
    positions, complete = _layout(f)
    data.update(used=used, capacity=capacity)
    if not positions:
        return data, []
    lines = [f.crop(l, 310, 840, 1136, zoom=z) for l, z in ((540, 2.5), (542, 2), (530, 2.5))]
    boxes = []
    for _, top in positions:
        boxes.extend([(850, top+10, 901, top+34), (850, top+41, 901, top+66)])
    button = _confirm_boxes(f)
    numbers = _numbers(f, boxes + (button or []))
    rows = []
    for i, (category, top) in enumerate(positions):
        name = _destination(lines, top)
        turns, draft = numbers[2*i:2*i+2]
        # Grey rows can still produce a detailed tooltip. Look for the red
        # draft icon and bright name on the row itself, independently.
        red = sum(r > 120 and r > 2*g and r > 2*b for x in range(902, 919)
                  for r, g, b in (f.pixel(x, y) for y in range(top+42, top+65)))
        bright = f.image.crop((543, top+7, 635, top+48)).convert("L").getextrema()[1]
        dimmed = True if bright < 115 and red < 5 else False if bright > 185 and red >= 20 else None
        r, g, b = f.pixel(810, top+36)
        selected = b-g >= 9 and g-r >= 15 and b >= 50 and min(f.pixel(810, top)) >= 80
        enabled = bool(used is not None and used < capacity and name and
                       dimmed is False and turns and draft)
        rows.append({"index": i+1, "name": name, "category": category, "dimmed": dimmed,
                     "selected": selected, "turns": turns, "draft": draft, "enabled": enabled,
                     "at": [570, top+(37 if category == "哨站" else 21)]})
    selected = [row for row in rows if row["selected"]]
    data["complete"] = complete and all(row["name"] for row in rows) and len(selected) <= 1
    if len(selected) == 1:
        data["selected"] = selected[0]["name"]
    if button and numbers[-2] and numbers[-1]:
        data["confirm"] = {"turns": numbers[-2], "draft": numbers[-1], "at": [714, 1178]}
    return data, rows


def _identity(view, source, turn):
    if view.scene not in {"city", "trade_routes"} or view.f.image.size != (1902, 1233):
        raise GameError("wrong_screen", "A verified 1902x1233 city or trade panel is required.",
                        actual=view.scene)
    name = view.city.get("name")
    if not name or normalized(name) != normalized(source):
        raise GameError("selection_mismatch", "Cannot verify the source city.", expected=source, actual=name)
    if turn is None or view.turn != turn:
        raise GameError("wrong_turn", "Cannot verify the same turn.", expected=turn, actual=view.turn)


def _idle(view):
    # city_details already requires the infinity icon and matching queue OCR.
    if view.city.get("unit") != "生产口粮":
        raise GameError("queue_busy", "The recruitment queue is busy or unreadable.",
                        unit=view.city.get("unit"), order_sent=False)


def _quote(view, destination):
    data, rows = view.trade
    if data["used"] is None or data["capacity"] is None:
        raise GameError("unreadable_routes", "Cannot verify trade route capacity.")
    if data["used"] >= data["capacity"]:
        raise GameError("routes_full", "All trade route slots are in use.")
    if not data["complete"]:
        raise GameError("unreadable_routes", "An obscured row could hide a duplicate name.")
    matches = [row for row in rows if normalized(row["name"]) == normalized(destination)]
    if len(matches) != 1:
        raise GameError("ambiguous" if matches else "not_found", "Expected one exact destination name.",
                        destination=destination, count=len(matches))
    row = matches[0]
    if row["dimmed"] is not False or not row["enabled"]:
        raise GameError("unavailable", "This destination is disabled or its quote is unreadable.", choice=row)
    return row, (data["used"], data["capacity"], row["category"], row["name"],
                 row["draft"], row["turns"], row["at"])


def _prepare(c, source, turn, destination):
    c.require("city", "trade_routes")
    _identity(c.view, source, turn)
    if destination is not None:
        _idle(c.view)
    if c.view.scene == "city":
        f = c.view.f
        # Alternating light/dark strokes of the turquoise route symbol.
        if (min(f.pixel(x, 430)[1] for x in (445, 455, 465)) < 125 or
                max(f.pixel(x, 430)[1] for x in (450, 460, 470)) > 85):
            raise GameError("not_found", "Cannot verify the city trade tab.")
        c.click(f.at(460, 430))
        c.require("trade_routes")
        _identity(c.view, source, turn)
    if not c.view.trade[0]["complete"] and c.view.f.has("从本城邦建立贸易路线"):
        # The tab's own tooltip can cover names. Move the pointer once.
        c.park()
        c.require("trade_routes")
        _identity(c.view, source, turn)
    if destination is not None:
        _idle(c.view)


def routes(c, source=None, destination=None):
    """Open/read the visible routes, or authorize exactly one named destination."""
    c.require("city", "trade_routes")
    if destination is not None and (not source or not source.strip() or not destination.strip()):
        raise GameError("usage", "Provide both the source city and exact destination name.")
    if c.session.data.get("pending_turn") is not None:
        raise GameError("pending_turn", "Finish the submitted turn first.")
    source = source or c.view.city.get("name") or ""
    turn = c.view.turn
    _prepare(c, source, turn, destination)
    if destination is None:
        return {"visible_only": True, "source": source, "trade_routes": c.view.trade[0],
                "recruitment_idle": c.view.city.get("unit") == "生产口粮"}
    row, quote = _quote(c.view, destination)
    if not row["selected"]:
        c.click(row["at"], delay=1.05)
    # A hover can highlight a row without selecting it. Verify the selected
    # blue row, unchanged quote and independent footer again on a fresh frame.
    for attempt in range(2):
        if attempt:
            c.refresh()
        c.require("trade_routes")
        _identity(c.view, source, turn)
        _idle(c.view)
        chosen, current = _quote(c.view, destination)
        data = c.view.trade[0]
        button = data["confirm"]
        if (quote != current or not chosen["selected"] or data["selected"] != row["name"] or
                not button or (button["draft"], button["turns"]) != (row["draft"], row["turns"])):
            raise GameError("selection_mismatch", "Cannot verify this selection and the matching build quote.",
                            order_sent=False)
    marker = c.mark()
    c.click(button["at"], delay=1.1)
    c.receipt(marker, {"TCityBuildSupplyRouteAction"})
    _identity(c.view, source, turn)
    if c.view.city.get("unit") != "贸易路线":
        raise GameError("unconfirmed", "Build receipt seen. Cannot verify the route queue. Do not repeat.")
    if c.view.scene == "trade_routes":
        from .vision import red_close
        data = c.view.trade[0]
        if ((data["used"], data["capacity"]) != (quote[0]+1, quote[1]) or
                not red_close(c.view.f, 944, 122)):
            raise GameError("unconfirmed", "Cannot verify the updated route count. Do not repeat the order.")
        c.click(c.view.f.at(944, 122))
        c.require("city")
        _identity(c.view, source, turn)
        if c.view.city.get("unit") != "贸易路线":
            raise GameError("unconfirmed", "Route queue no longer visible. Check the city before continuing.")
    return {"source": source, "queued": chosen, "verification": "game_action", "queue_confirmed": True}
