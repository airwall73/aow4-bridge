"""Read the selected city's fixed left panel, independently of the production list."""
from __future__ import annotations

import re
import unicodedata

from .ocr import normalized


def _panel_strips(f):
    """Two small OCR passes over the same title, population and two current jobs."""
    from PIL import Image, ImageChops

    def patch(l, t, r, b):
        return f.image.crop(f.region(l, t, r, b)).resize((r-l, b-t))

    # The title overlays the governor and the sky. Its cream ink has high
    # red and green levels and a slightly lower blue level.
    r, g, b = patch(58, 304, 408, 352).convert("RGB").split()
    title = ImageChops.darker(ImageChops.darker(r, g), b.point(lambda v: v+30))
    strip = Image.new("L", (350, 188))
    # Windows OCR often drops a lone digit. Repeat the entire population
    # field, including both digits when present, and require exact repeats.
    pop = patch(214, 566, 250, 602).getchannel("G").point(lambda v: int(255*(v-100)/80))
    box = pop.getbbox()
    width = 0
    if box and 0 < box[0] < box[2] < 36 and 0 < box[1] < box[3] < 36:
        pop = pop.crop((box[0], 0, box[2], 36))
        width = pop.width
        pitch = width+5
        for i in range(4):
            strip.paste(pop, (175-2*pitch+2+i*pitch, 50))
    for y, top in ((754, 94), (903, 140)):
        strip.paste(patch(265, y-16, 463, y+16).convert("L"), (76, top))
    # Resizing weakens fine strokes. Two high cutoffs can lose the same
    # stroke twice. Cross-check a softer mask on scaled reference layouts.
    passes = ((218, 1.8), (220, 2.15)) if f.s == 1 else ((190, 1.8), (205, 2.15))
    for threshold, zoom in passes:
        strip.paste(title.point(lambda v: int(255*(v-threshold)/20)), (0, 0))
        yield f.reader(strip, None, zoom), width


def _centered(lines, x, y, scale=1):
    items = [s for s in lines if abs(s.x-x*scale) <= 9*scale and abs(s.y-y*scale) <= 5*scale]
    return items[0] if len(items) == 1 else None


def _title(line):
    if line and 23 <= line.bottom-line.top <= 45:
        name = normalized(line.text)
        # Reject a missing character even if OCR retained the whole word box.
        if (re.fullmatch(r"[一-鿿]{2,10}", name) and
                abs(line.right-line.left - (32*len(name)-4)) <= 8):
            return name


def _population(line, width):
    if line and (m := re.fullmatch(r"([1-9]\d?)\1\1\1", normalized(line.text))):
        count = int(m[1])
        if (count < 10 and 5 <= width <= 17) or (count >= 10 and 19 <= width <= 33):
            return count


def _job(line, scale=1):
    if not line:
        return None
    text = unicodedata.normalize("NFKC", line.text).replace(":", "：")
    text = re.sub(r"^[1Il]{2,3}(?=阶市政厅)", lambda m: "I"*len(m[0]), text)
    match = re.fullmatch(r"(IV|III|II|I)?([一-鿿]{2,11}(?:：[一-鿿]{1,8})?)", text)
    if not match:
        return None
    tier, label = match.groups()
    if tier and not label.startswith("阶市政厅"):
        return None
    expected = 16*len(label) + 6*len(tier or "") - 3
    if abs((line.right-line.left)/scale - expected) <= 9:
        return text


def _infinite(f, y):
    # Three light strokes separated by the two dark holes of the infinity
    # symbol. A numeric turn count and its hourglass must not mean "idle".
    # Downsampling shifts the middle of a stroke by up to a pixel. Require
    # strong contrast across both loops even if the bright pixels are softer.
    for dx in ((0, -1, 1) if f.s < 1 else (0,)):
        for row in range(y-1, y+2):
            light = min(f.pixel(x+dx, row)[1] for x in (358, 364, 369))
            dark = max(f.pixel(x+dx, row)[1] for x in (361, 367))
            if light >= 155 and dark <= 85:
                return True
            if f.s < 1 and light >= 110 and dark <= 75 and light-dark >= 95:
                return True
    return False


def _agree(values):
    seen = [v for v in values if v is not None]
    if len(seen) >= 2 and len(set(seen)) == 1:
        return seen[0]


def city_details(f, queue_lines):
    passes = list(_panel_strips(f))
    name = _agree(_title(_centered(lines, 175, 24)) for lines, _ in passes)
    population = _agree(_population(_centered(lines, 175, 68), width) for lines, width in passes)
    result = {"name": name, "population": population}
    for key, original_y, strip_y, idle in (("building", 754, 110, "生产货品"),
                                          ("unit", 903, 156, "生产口粮")):
        # The old queue crop is an independent read. A missing row never
        # promotes a later queued item or the other row to the first slot.
        reads = [_job(_centered(queue_lines, 364, original_y, f.s), f.s)]
        reads.extend(_job(_centered(lines, 175, strip_y)) for lines, _ in passes)
        job = _agree(reads)
        if job and ((job == idle) != _infinite(f, original_y-57) or
                    job in {"生产货品", "生产口粮"} and job != idle):
            job = None
        result[key] = job
    return result
