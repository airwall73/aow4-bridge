"""Locate strategic-map hover candidates in one saved AoW4 client PNG.

Calibrated for 1902 x 1233 in the Chinese UI. Gold, white and blue describe
visible pixels only. Never infer allegiance or issue orders from these points.
This example uses NumPy in addition to the CLI's local OCR dependencies.
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

import numpy as np
from PIL import Image
try:
    from aow4_agent import GameError
    from aow4_agent.ocr import read
except ModuleNotFoundError as error:
    if error.name not in {"aow4_agent", "aow4_agent.ocr"}:
        raise
    read = None  # Standalone use can still return geometric candidates.


def _text(image, zoom, box=None):
    return "".join(line.text for line in read(image, box, zoom))


def _names(clip):
    names = []
    for channel, zoom in [(1, 2.5), (0, 2.5), (0, 2)]:
        ink = np.clip((222 - clip[:, :, channel].astype(np.int16)) * 3, 0, 255)
        image = Image.fromarray(np.pad(ink.astype("uint8"), 7, constant_values=255))
        label = _text(image, zoom)
        if re.search("[一-龥]{2}", label):
            if label not in names:
                names.append(label)
            if re.search("[一-龥]{2,}[0-9]{1,2}$", label):
                break
    if names:
        return names

    # Dark lettering on purple / tan plaques. Avoid the sloping shield ends.
    inner = clip[3:-3, 4:-4].astype(np.int16)
    channels = []
    for c in (2, 0, 1):
        lo, hi = np.quantile(inner[:, :, c], [.01, .65])
        channels.append((hi-lo, c, lo, hi))
    for contrast, c, lo, hi in sorted(channels, reverse=True)[:2]:
        if contrast < 30:
            continue
        z = inner[:, :, c]
        for variant in (np.where(z > lo + .4*contrast, 255, 0),
                        np.clip((z - (lo+hi)/2)*255/contrast + 127, 0, 255)):
            padded = np.pad(variant.astype("uint8"), ((8, 8), (13, 13)), constant_values=255)
            label = _text(Image.fromarray(padded), 2.5).strip("》|〈>。·， ")
            if re.search("[一-龥]{2}", label) and label not in names:
                names.append(label)
                if re.fullmatch("[一-龥]{3,}[0-9]{1,2}", label):
                    return names[:3]
    return names[:3]


def _plaques(a):
    dark = a[:1025].max(axis=2) < 15
    bright = (a[:1025, :, 0] > 195) & (a[:1025, :, 1] > 155)
    found = []
    for row in np.where(dark.sum(axis=1) >= 93)[0]:
        if not 68 <= row <= 993:
            continue
        jumps = np.where(np.diff(np.pad(dark[row].astype("int8"), 1)))[0]
        for left, right in jumps.reshape(-1, 2).tolist():
            x, w = (left+right)//2, right-left
            if not (92 <= w <= 263 and 53 <= x <= 1848):
                continue
            # Either rim can be partially occluded by a crest.
            for y in (int(row)-17, int(row)+17):
                if not 114 <= y <= 990:
                    continue
                if any(abs(x-u) < 62 and abs(y-v) < 16 for u, v, _ in found):
                    continue
                if any(dark[t-1:t+2, left+7:right-7].sum(1).max() < (w-14)*.60
                       for t in (y-17, y+17)):
                    continue
                if bright[y-11:y+12, left+5:right-5].sum() < 50:
                    plaque = a[y-11:y+12, left+12:right-12]
                    lo, hi = np.quantile(plaque, [.01, .65], axis=(0, 1))
                    if max(hi-lo) < 30:
                        continue
                if np.median(a[y-13, left+4:right-4].max(1)) < 40:
                    continue
                if np.median(a[y+14, left+4:right-4].max(1)) < 42:
                    continue
                if all(np.median(a[t, left+4:right-4].max(1)) < 18 for t in (y-18, y-19)):
                    continue
                found.append((x, y, w))
    return sorted(found, key=lambda p: p[1])


def cities(a, ocr=True):
    for x, y, w in _plaques(a):
        names = _names(a[y-15:y+16, x-w//2+10:x+w//2-10]) if ocr else []
        rim = a[y-28:y-17, x-w//2:x+w//2].astype(np.int16)
        r, g, b = rim.transpose(2, 0, 1)
        red = int(((r > 104) & (r > g+55) & (r > b+45)).sum()) > 95
        item = dict(label=[x, y], name=names, red_rim=red, probe=[x, y-102],
                    alts=[[x, y-82], [x, y-124]])
        if y-102 < 100:
            item["pan_first"] = True
        yield item


def _blobs(mask, minimum=16, maximum=970):
    """Return centre, width, height and area for each 8-connected component."""
    ys, xs = np.where(np.diff(np.pad(mask.astype("int8"), ((0, 0), (1, 1))), axis=1))
    runs, roots, last, previous = [], [], [], []
    last_y = -2

    def root(i):
        while roots[i] != i:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    for i in range(0, len(ys), 2):
        y, x, end = int(ys[i]), int(xs[i]), int(xs[i+1])
        if y != last_y:
            previous = last if y == last_y+1 else []
            last, last_y = [], y
        j = len(roots)
        roots.append(j)
        last.append((x, end, j))
        for left, right, k in previous:
            if right < x:
                continue
            if left > end:
                break
            roots[root(k)] = j
        runs.append((x, y, end))
    bounds = {}
    for i, (x, y, end) in enumerate(runs):
        k = root(i)
        left, top, right, n = bounds.get(k, (x, y, end, 0))
        left, right, n = min(x, left), max(end, right), n+end-x
        bounds[k] = left, top, right, n
        if k == i and minimum <= n <= maximum:
            yield (left+right-1)//2, (top+y)//2, right-left, y-top+1, n


def _pairs(a, mask, kind):
    points = [(x, y, w, h, n) for x, y, w, h, n in _blobs(mask)
              if 48 < x < 1840 and 115 < y < 975 and (x < 1541 or y < 785)
              and 4 <= w <= 41 and 4 <= h <= 40 and n >= .31*w*h]
    for x, y, w, h, n in points:
        if w < 9 or h < 7 or n < 42 or not .63 <= w/h <= 1.67:
            continue
        if kind == "white" and (w > h*1.33 or (h < 10 and w > 10)):
            continue
        for u, v, w1, h1, n1 in points:
            if not (.6*h <= v-y <= 1.6*h and abs(u-x) <= .62*w and w1 <= w+1
                    and .28*h <= h1 <= 1.22*h and n*.102 <= n1 <= n*.94):
                continue
            clip = a[y-h:y+2*h, x-w:x+w]
            if int((np.max(clip, 2) < 70).sum()) >= w*h*.53:
                yield x, y, w, h, v-y
                break


def _blue(a):
    # This campaign's blue standards carry a white mark on the upper half.
    r, g, b = a[:1015].astype(np.int16).transpose(2, 0, 1)
    diff = g-r
    sky = ((b > 111) & (g > 82) & (diff >= 31) & (b > g+17)
           & ((b-g)*4 >= diff) & ((b-g)*5 < diff*6))
    lite = (r > 144) & (g > 187) & (b > 199) & (b-g < 33) & (g-r < 62)
    for x, y, w, h, n in _blobs(sky, 108, 3240):
        if not (55 < x < 1795 and 103 < y < 934 and (x < 1541 or y < 785)):
            continue
        if not (12 <= w <= 58 and 25 <= h <= 103 and .32*h <= w <= .99*h and n >= .34*w*h):
            continue
        u, v = x-(w-1)//2, y-(h-1)//2
        if max(sky[v:v+h, u-13:u-3].sum(), sky[v:v+h, u+w+3:u+w+13].sum()) > h*4.8:
            continue
        marks = list(_blobs(lite[v:v+h, u:u+w], 20, 780))
        if h > 76:
            # A prominent crest above the banner increases the measured height.
            body = any(abs(cx-w//2) < .23*w and .48*h <= cy <= .72*h
                       and .13*h <= ch <= .24*h and .16*w < cw < .48*w and count > 45
                       for cx, cy, cw, ch, count in marks)
            if not body or not any(cy < h*.36 and count > 124 for _, cy, _, _, count in marks):
                continue
            trim = round(h/3)
            marks = [(cx, cy-trim, cw, ch, count) for cx, cy, cw, ch, count in marks if cy >= trim]
            h -= trim
            y += trim//2
            v += trim
            n = n*2//3
        hits = [(cx+u, cy+v, count) for cx, cy, cw, ch, count in marks
                if .12*w < cx < .87*w and .085*h < cy < .62*h and 5 <= ch <= .59*h
                and cw >= .17*w and .43*ch <= cw <= 1.92*ch and count >= cw*ch*.42
                and n*.044 <= count <= n*.43]
        if hits:
            mx, my, _ = max(hits, key=lambda p: p[2])
            offset = round(h*2.81)
            px, py = x+round((951-x)*offset/3800), y+offset
            if 116 <= py < 978:
                yield dict(tone="blue", mark=[mx, my], probe=[px, py],
                           alts=[[px, py-round(h*.42)], [px, py+round(h*.42)]])


def banners(a):
    r, g, b = a[:975].astype(np.int32).transpose(2, 0, 1)
    gold = (r > 74) & (r-g > 7) & (abs(1000*g-863*r) < 11000) & (abs(1000*b-242*r) < 15000)
    white = (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 14) & (r > 142)
    found = []
    for kind, mask in (("gold", gold), ("white", white)):
        for x, y, w, h, gap in _pairs(a, mask, kind):
            if kind == "gold":
                if any(abs(p["mark"][0]-x) < w and abs(p["mark"][1]-y) < 2*h for p in found):
                    continue
                offset = round(2*w + 2.6*h + 1.55*gap)
            else:
                offset = round(4*w + 5.3*h)
            tx, ty = x+round((951-x)*offset/3800), y+offset
            if 100 < ty < 985:
                found.append(dict(tone=kind, mark=[x, y], probe=[tx, ty]))
    found.extend(_blue(a))
    return found


def sites(a):
    """Check the adjacent label twice. Several sites share a mana icon."""
    image = Image.fromarray(a)
    r, g, b = a[:1015].astype(np.int16).transpose(2, 0, 1)
    icon = (r+31 < g) & (g > 100) & (b > 113) & (b-g > -13) & (b-g < 97)
    ink = a[:1015].min(2)
    seen = []
    for x, y, w, h, _ in _blobs(icon, 9, 160):
        if not (8 <= h <= 23 and 2 <= w <= 19 and 50 < x < 1801 and 69 < y < 1000):
            continue
        if (ink[y-10:y+12, x+9:x+92] > 145).sum() < 62:
            continue
        if any(abs(x-u) < 10 and abs(y-v) < 9 for u, v in seen):
            continue
        box = (x-13, y-21, min(x+112, a.shape[1]), y+23)
        labels = [_text(image, z, box).replace(" ", "") for z in (1.5, 2, 2.5)]
        matches = [s for s in ("法术干扰器", "浪潮法渠", "导流塔楼")
                   if sum(s in label for label in labels) >= 2]
        if len(matches) == 1:
            seen.append((x, y))
            yield dict(name=matches[0], icon=[x, y], probe=[x+38, y-3])


def scan(image, include_sites=False, ocr=True):
    if image.size != (1902, 1233):
        raise ValueError("Expected an unscaled 1902 x 1233 client image")
    a = np.asarray(image.convert("RGB"))
    result = dict(marks=banners(a))
    if ocr and read is not None:
        try:
            result["city"] = list(cities(a))
            if include_sites:
                result["sites"] = list(sites(a))
            return result
        except GameError as error:
            if error.code not in {"ocr_missing", "language_missing"}:
                raise
            result["ocr_warning"] = error.code
    elif ocr:
        result["ocr_warning"] = "agent_missing"
    result["city"] = list(cities(a, ocr=False))
    if include_sites:
        result["sites"] = None
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--sites", action="store_true", help="check visible Chinese mana site labels")
    options.add_argument("--no-ocr", action="store_true", help="geometry and colour only")
    args = parser.parse_args()
    with Image.open(args.png, formats=["PNG"]) as image:
        result = scan(image, args.sites, not args.no_ocr)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
