"""Conservative reading of the normal (no temporary HP) tactical fraction.

The two numbers use different type sizes. Estimate the number of digits from
the slash and the right boundary first, so a partial OCR result cannot be
accepted as a much smaller numerator. Calibrated for 1902 x 1233 only.
"""
from math import sqrt

from PIL import Image, ImageChops


# Median stroke densities on a 4-column by 6-row grid. Each cell is quantized
# to multiples of 16. The smaller typeface did not have a verified 6 or 7, so
# a close match to either larger glyph is a rejection, never a positive read.
_CURRENT = (
    "53378119a118911873172542", "257013700370037003700461",
    "615740380054033045346777", "715720471463002940294443",
    "01720392328265a612830263", "544242103475002821256431",
    "142064009455912982283443", "445600320141052036004300",
    "622784274883624991183432", "814660298449225602412200",
)
_MAXIMUM = (
    "25629359903ba13ba3484651", "025036a104a104a105b10582",
    "35626169106b035546368887", "456271681387125d514c5453",
    "00310391239184a533a40283", "777273218782016731467541",
    None, None, "2464843a6b76658ab4194544", "4652a34ac44e346b01622210",
)
_DENSITY = [
    [tuple(int(x, 16)*16 for x in (glyph or _CURRENT[i]))
     for i, glyph in enumerate(font)] for font in (_CURRENT, _MAXIMUM)
]


def _layout(ink):
    box = ink.getbbox()
    if not box or not (7 <= box[0] <= 12 and 3 <= box[1] <= 6 and 19 <= box[3] <= 22):
        return None
    for count, split in enumerate((22, 31, 40), 1):
        if ink.crop((split-3, 0, split, ink.height)).getbbox():
            continue
        slash = ink.crop((split, 0, split+7, ink.height))
        points = [(i % 7, i // 7) for i, value in enumerate(slash.get_flattened_data()) if value]
        if not 11 <= len(points) <= 21:
            continue
        xs, ys = zip(*points)
        if max(xs) >= 6 or max(ys)-min(ys) < 13 or not 2 <= max(xs)-min(xs) <= 5:
            continue
        upper = [x for x, y in points if y <= 10]
        lower = [x for x, y in points if y > 10]
        if not upper or not lower or sum(upper)/len(upper)-sum(lower)/len(lower) < 1.25:
            continue
        tail = box[2]-split
        if 17 <= tail <= 22 or 24 <= tail <= 30:
            shift = int(sum(xs)/len(xs) >= 3.05)
            return (count, 3 if tail >= 24 else 2), split+shift, 9+shift
    return None


def _digit(tile, side):
    values = tuple(tile.resize((4, 6), Image.Resampling.BILINEAR).get_flattened_data())
    (first, digit), (second, _) = sorted(
        (sqrt(sum((x-y)**2 for x, y in zip(values, ref))), i)
        for i, ref in enumerate(_DENSITY[side])
    )[:2]
    if first > 160 or second-first < 35 or (side and _MAXIMUM[digit] is None):
        return None
    return digit


def _numbers(gray, layout, level):
    counts, split, start = layout
    ink = gray.point(lambda x: min(255, max(0, 2*(x-level))))
    numbers = []
    for side, (left, top, pitch) in enumerate(((start, 5, 9), (split+7, 7, 7))):
        num = 0
        for i in range(counts[side]):
            tile = ink.crop((left+i*pitch, top, left+(i+1)*pitch, 20))
            digit = _digit(tile, side)
            if digit is None or (not i and not digit and counts[side] > 1):
                return None
            num = num*10+digit
        numbers.append(num)
    return numbers if 0 <= numbers[0] <= numbers[1] else None


def plain_health(strip):
    """Return (visible field lengths, verified pair) or None for either unknown."""
    if strip.size != (102, 39) or strip.mode != "RGB":
        return None, None
    r, _, b = strip.crop((1, 10, 84, 33)).split()
    gray = ImageChops.darker(r, b)
    layout = _layout(gray.point(lambda x: 255 if x > 128 else 0))
    if not layout:
        return None, None
    result = _numbers(gray, layout, 70)
    if result is not None and result == _numbers(gray, layout, 60):
        return layout[0], result
    return layout[0], None
