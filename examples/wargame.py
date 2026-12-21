"""Read tactical badge colours and possible hover points from archived client PNGs.

Works without the game, desktop, clipboard, session files or OCR. This script has
no input commands. The 1902 x 1233 Chinese combat layout and the giant ruler's
projected height are specific to the campaign used for calibration.
"""
from argparse import ArgumentParser
from functools import lru_cache
from pathlib import Path
import json
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pydeps"))

import numpy as np
from PIL import Image


def _seeds(ink, edge):
    """Merge short horizontal transitions from the filled lower arc to the rim."""
    lower = ink[:-4] & (edge[1:-3] | edge[2:-2] | edge[3:-1] | edge[4:])
    y, x = np.where(np.diff(np.pad(lower.astype("int8"), ((0, 0), (1, 1))), axis=1))
    left, right, y = x[::2], x[1::2], y[::2]
    span, cx = right-left, (left+right-1)*.5
    ok = ((span >= 4) & (span <= 34) & (cx >= 55) & (cx <= 1846)
          & (y >= 21) & (y < 919))
    if ok.sum() > 3000:
        return np.empty((0, 2), dtype=np.int32)
    hits = []
    for u, v, d in zip(cx[ok].tolist(), y[ok].tolist(), span[ok].tolist()):
        for p in reversed(hits):
            if v-p[1] <= 3 and abs(p[0]/p[2]-u) < 18:
                p[0] += u*d
                p[1] = v
                p[2] += d
                break
        else:
            hits.append([u*d, v, d])
    seeds = [(round(total/n), y+2) for total, y, n in hits if n >= 6]
    return np.asarray(seeds, dtype=np.int32).reshape(-1, 2)


@lru_cache(maxsize=2)
def _offsets(width, fine):
    """Cached offsets for a rim, an inner ring and an outer control ring."""
    if fine:
        x, y, dr = np.mgrid[-2:2.1:1, -3:3.1:1, -2:2.1:.5].reshape(3, -1)
        radii = np.arange(10, 42.1, .5, dtype=np.float32)[:, None]
        angles = np.deg2rad(np.arange(0, 360, 6))
        base = 0
        steps = (1., .80, 1.14)
    else:
        dr, x, y = np.mgrid[12:40, -10:11:2, -1:3:2].reshape(3, -1).astype(np.int32)
        y = y-dr
        radii = dr[:, None]
        angles = np.deg2rad(np.arange(0, 360, 15))
        base = (x+y*width)[:, None]
        steps = (1., .82, 1.16)

    def offset(f):
        u = np.rint(np.cos(angles)*radii*f).astype(np.int32)
        v = np.rint(np.sin(angles)*radii*f).astype(np.int32)
        return u+v*width+base

    return x.astype(np.int32), y.astype(np.int32), dr, *map(offset, steps)


def _dedup(points, spacing):
    kept = []
    for row in sorted(points, reverse=True):
        if all((row[1]-p[1])**2 + (row[2]-p[2])**2 >= spacing**2 for p in kept):
            kept.append(row)
    return kept


def _fit(ink, rim, existing=None):
    """Fit circles to coloured pixels, even when the upper part is empty."""
    faded = existing is not None
    seeds = _seeds(ink, rim)
    if faded:
        seeds = np.asarray([(x, y) for x, y in seeds.tolist()
                            if not any(abs(x-u) < 27 and abs(y-v-r) < 15
                                       for _, u, v, r in existing)],
                           dtype=np.int32).reshape(-1, 2)
    if not 0 < len(seeds) <= (280 if faded else 180):
        return []
    width = ink.shape[1]
    colour = np.pad(ink, ((72, 0), (0, 0))).ravel()
    border = np.pad(rim, ((72, 0), (0, 0))).ravel()
    dx, dy, rad, edge, inside, outside = _offsets(width, False)
    if faded:
        edge, inside, outside = (a[:, 1:12] for a in (edge, inside, outside))
    points = []
    for start in range(0, len(seeds), 16):
        xy = seeds[start:start+16]
        centres = (xy[:, 0]+(xy[:, 1]+72)*width)[:, None, None]
        halo = border[centres+edge]
        inn, ext = colour[centres+inside], colour[centres+outside]
        if faded:
            score = (halo & inn).sum(2, dtype=np.int16)*4 - ext.sum(2, dtype=np.int16)*2
            ok = (score >= 16) & (rad >= 14) & (rad <= 36)
        else:
            h = halo.sum(2, dtype=np.int16)
            i = inn.sum(2, dtype=np.int16)
            score = h*5 + i - ext.sum(2, dtype=np.int16)*2
            ok = (score >= 31) & (h >= 4) & ((i >= 2) | (h >= 8))
        for j, k in enumerate(np.argmax(score, 1)):
            if ok[j, k]:
                points.append((int(score[j, k]), int(xy[j, 0]+dx[k]),
                               int(xy[j, 1]+dy[k]), int(rad[k])))

    dx, dy, dr, edge, inside, outside = _offsets(width, True)
    results = []
    for _, x, y, r in _dedup(points, 16 if faded else 12):
        if faded and not 26 < y < 888:
            continue
        centre = (x+dx+(y+72+dy)*width)[:, None]
        idx = np.rint(2*(r+dr-10)).astype(np.int32)
        halo = border[centre+edge[idx]]
        inn = colour[centre+inside[idx]]
        ext = colour[centre+outside[idx]].mean(1)
        h = halo.mean(1)
        if faded:
            arc = (inn & halo)[:, 3:28].mean(1)
            score = arc+h*.22-ext*.36
            ok = (score >= .706) & (arc >= .58)
        else:
            i = inn.mean(1)
            score = h+i*.225-ext*.45
            ok = (score > .29) & (h > .168) & (ext < .32) & ((i > .059) | (h > .39))
        k = int(np.argmax(score))
        u, v, radius = int(x+dx[k]), int(y+dy[k]), float(r+dr[k])
        if not ok[k] or v <= 6:
            continue
        if faded and (v < radius+1 or radius < 14 or
                      any(abs(u-xx) < 23 and abs(v-yy) < 21 for _, xx, yy, _ in existing)):
            continue
        results.append((float(score[k]), u, v, radius))
    return _dedup(results, 18 if faded else 19)


def _fraction(a, badge, green, red=None):
    """Estimate the filled fraction of a circular badge, never exact HP."""
    score, x, y, r = badge
    if red is None:
        d = int(r*.78)
        box = np.s_[y-d:y+d+1, x-d:x+d+1]
        patch = a[box].astype(np.int16)
        light = (patch.min(2) > 101) & (patch.max(2)-patch.min(2) < 78)
        if light.sum() < r*r*.06 or (patch.max(2) < 106).sum() < r*r*.085:
            return
        v, u = np.mgrid[-d:d+1, -d:d+1]
        if (green[box] & (u*u+v*v < (.8*r)**2)).sum() < r*r*.18:
            return
    d = int(r)+1
    y0 = max(0, y-d)
    v, u = np.mgrid[y0:y+d+1, x-d:x+d+1]
    squared = (u-x)**2+(v-y)**2
    zone = squared < (.92*r)**2
    box = np.s_[y0:y+d+1, x-d:x+d+1]
    fill = green[box] & zone
    friend = True
    if red is not None:
        enemy = red[box] & zone
        gc, rc = fill.sum(), enemy.sum()
        if max(gc, rc) < 8:
            arc = (squared < (.995*r)**2) & (v > y+.63*r)
            gc, rc = (mask[box].sum(where=arc) for mask in (green, red))
            if max(gc, rc) >= 9 and max(gc, rc) >= min(gc, rc)*4 and score > .415:
                return gc > rc, .09
            return
        if max(gc, rc) < min(gc, rc)*4:
            return
        friend = gc > rc
        if not friend:
            fill = enemy
    line = fill.sum(1)
    rows = np.where((line >= 3) & (line >= zone.sum(1)*.165))[0]
    if len(rows):
        fraction = (y+r*.925-y0-rows[0]+.5)/(1.85*r)
        return bool(friend), float(np.clip(fraction, 0., 1.))


def _crest(a, x, y, r, dim):
    if dim:
        # Amber terrain remains visible through a faded friendly standard.
        return False
    d = round(.65*r)
    red, green, blue = a[max(0, y-d):y+d, x-d:x+d].astype(np.int16).transpose(2, 0, 1)
    gold = ((red > 145) & (green > 120) & (blue >= 62) & (green-blue > 30)
            & (red-green > 9) & (red-green <= 39))
    return bool(gold.sum() > .14*r*r)


def _upper_crests(a, red_mask):
    """Check paired gold lobes when a larger banner crosses the upper edge."""
    r, g, b = a[:72].astype(np.int16).transpose(2, 0, 1)
    gold = ((r > 145) & (g > 120) & (b >= 62) & (g-b > 30) & (r-g > 9) & (r-g <= 39))
    if not 25 <= gold.sum() < 5500:
        return
    remaining = set(zip(*[v.tolist() for v in np.where(gold)]))
    pieces = []
    while remaining:
        stack = [remaining.pop()]
        pixels = []
        while stack:
            y, x = stack.pop()
            pixels.append((x, y))
            for v in (y-1, y, y+1):
                for u in (x-1, x, x+1):
                    if (v, u) in remaining:
                        stack.append((v, u))
                        remaining.remove((v, u))
        if not 19 <= len(pixels) <= 207:
            continue
        xs, ys = zip(*pixels)
        w, h = max(xs)-min(xs)+1, max(ys)-min(ys)+1
        if 7 <= w <= 28 and 4 <= h <= 18 and 1.15 <= w/h <= 2.5 and len(pixels) > .36*w*h:
            pieces.append(((min(xs)+max(xs))//2, (min(ys)+max(ys))//2, w, h, len(xs)))
    for x, y, w, h, n in sorted(pieces):
        for u, v, width, height, count in pieces:
            if not (abs(y-v) <= 2 and .84*w <= u-x <= 1.36*w and .75 < w/width < 1.35
                    and abs(h-height) <= 4 and .63 < n/count < 1.59):
                continue
            size = (u-x+(w+width)/2)/.612
            cx, cy = round((x+u)/2), round((y+v)/2-size*.076)
            if not (28 <= size <= 81 and 58 < cx < 1842 and 5 < cy < 56):
                continue
            d = round(.485*size)
            if red_mask[max(0, cy-d):cy+d+1, cx-d:cx+d+1].mean() >= .12:
                yield cx, cy, round(size*.52)


def _reading(a, badge, friend, fraction, faded):
    score, x, y, radius = badge
    if radius < 13.5 or y < 7 or not 56 <= x <= 1846 or y >= 920:
        return
    crest = fraction is None or _crest(a, x, y, radius, faded)
    if y <= 31 and not crest:
        return
    px = round(x+.039*(951-x)+.006*(y-450))
    delta = 145+.035*y if friend else 153
    if crest and not friend:
        delta = 222 if y < 31 else 207
    py = round(y+delta)
    if not (45 < px < 1809 and 110 < py < 981 and (px < 1550 or py < 754)):
        return
    weak = []
    hp = None
    if y <= radius+2 or fraction is None:
        weak.append("clipped")
    elif fraction <= .18:
        weak.append("critical")
        hp = 10  # A tiny sliver cannot distinguish 1 HP from a few remaining HP.
    else:
        if friend:
            q = fraction*.94 if fraction < .976 else 1.
        else:
            q = fraction*.958 if fraction < .85 else max(.9, fraction)
        hp = round(max(.05, min(1., q))*20)*5
    if score < .53 or radius < 16:
        weak.append("rim")
    if crest and y < 50:
        weak.append("top")
    row = [px, py, "友" if friend else "敌", hp, "领?" if crest else None]
    return dict(row=row, mark=[x, y], radius=radius, faded=faded, weak=weak)


def scan(image, detail=False, side=None):
    """Produce read-only hover hypotheses. Each result belongs to this one frame."""
    if image.size != (1902, 1233):
        raise ValueError("Expected an unscaled 1902 x 1233 tactical client image")
    a = np.asarray(image.convert("RGB"))
    r, g, b = a[:1020].astype(np.int16).transpose(2, 0, 1)
    green = (g > 84) & (g > r+20) & (g > b+35) & (r > 47) & (b < 105)
    red = (r > 79) & (r-g > 53) & (r-b > 51) & (g < 80) & (b < 78)
    rim = (r > 15) & (r < 59) & (abs(g-r) < 8) & (b > r+3) & (b < r+30) & (b > 29)
    rows, strong = [], []
    for badge in _fit(green | red, rim):
        fraction = _fraction(a, badge, green, red)
        if fraction is not None:
            strong.append(badge)
            item = _reading(a, badge, *fraction, False)
            if item:
                rows.append(item)
    # After selecting a unit the other green markers become translucent.
    # Recover these from a change in chroma along the lower circular outline.
    chroma = 2*g-r-b
    ink = (chroma >= 62) & (g > 52) & (g > r-9) & (g-b > 28)
    edge = (chroma < 41) & (g < 124) & (r < 144)
    for badge in _fit(ink, edge, strong):
        fraction = _fraction(a, badge, ink)
        if fraction is not None:
            item = _reading(a, badge, *fraction, True)
            if item:
                rows.append(item)
    for x, y, radius in _upper_crests(a, red):
        if not any(abs(x-t["mark"][0]) < 12 and abs(y-t["mark"][1]) < 14
                   and t["row"][4] for t in rows):
            item = _reading(a, (.4, x, y, radius), False, None, False)
            if item:
                rows.append(item)
    for colour in ("友", "敌"):
        crests = [t for t in rows if t["row"][2] == colour and t["row"][4]]
        if len(crests) > 1:
            for t in crests:
                t["weak"].append("ambiguous_crest")
                t["row"][4] = None
    for t in rows:
        x, y = t["row"][:2]
        if any((x-v["row"][0])**2+(y-v["row"][1])**2 < 42**2 for v in rows if v is not t):
            t["weak"].append("crowded")
    rows.sort(key=lambda t: (t["row"][1], t["row"][0]))
    if side:
        rows = [t for t in rows if t["row"][2] == side]
    result = dict(rows=[t["row"] for t in rows if not t["weak"]],
                  weak=[t["row"] for t in rows if t["weak"]])
    if detail:
        result["badges"] = rows
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["compact"])
    parser.add_argument("frames", nargs="+", type=Path, help="local PNG paths")
    parser.add_argument("--detail", action="store_true", help="show badge centres and uncertainty")
    parser.add_argument("--side", choices=["友", "敌"], help="filter by visible colour")
    args = parser.parse_args()
    for file in args.frames:
        with Image.open(file, formats=["PNG"]) as image:
            result = scan(image, args.detail, args.side)
        print(json.dumps(dict(frame=str(file), **result), ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
