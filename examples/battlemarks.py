"""Read approximate tactical hover points from a saved, unobstructed PNG.

Requires NumPy, Pillow and the sibling mapscan.py. No game connection or input.
The first list prioritizes paired gold emblems on red, calibrated against the
giant ruler in this campaign. Neither identity nor allegiance is guaranteed.
"""
import argparse
import json
from pathlib import Path

import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pydeps"))

import numpy as np
from PIL import Image
from mapscan import _blobs


def _gold_pairs(gold, red):
    # The middle of a giant's circular standard contains two near-symmetric
    # gold lobes. A tooltip can cover the top of the circle, leaving the
    # bottom red edge visible. Ignore isolated gold decorations.
    parts = [(x, y, w, h, n) for x, y, w, h, n in _blobs(gold, 19, 207)
             if 43 < x < 1852 and 4 < y < 949 and 7 <= w <= 28 and 4 <= h <= 18
             and 1.15 <= w/h <= 2.5 and n > .36*w*h]
    for x, y, w, h, n in parts:
        for u, v, width, height, count in parts:
            if not (abs(y-v) <= 2 and .84*w <= u-x <= 1.36*w and .75 < w/width < 1.35
                    and abs(h-height) <= 4 and .63 < n/count < 1.59):
                continue
            size = (u-x + (w+width)/2)/.612
            if not 28 <= size <= 81:
                continue
            cx, cy = round((x+u)/2), round((y+v)/2 - size*.076)
            radius = round(.485*size)
            area = red[max(0, cy-radius):cy+radius+1, cx-radius:cx+radius+1]
            if area.size and area.mean() >= .105:
                yield cx, cy


def _plain(red, pale):
    for x, y, w, h, n in _blobs(red, 148, 3500):
        if not (24 < x < 1870 and 23 < y < 944 and 23 <= w <= 78
                and .72*w <= h <= 1.24*w and .28*h*w <= n <= .76*w*h):
            continue
        d = round(w*.29)
        centre = pale[y-d:y+d+1, x-d:x+d+1]
        if centre.mean() >= .077:
            yield x, y


def _point(x, y, giant):
    # Only a candidate for a hover. The character and the marker's centre
    # can move independently under zoom, occlusion and targeting highlights.
    delta = 204 if giant else 147
    px = x + round((951-x)*(.042 if giant else .036))
    return dict(mark=[x, y], probe=[px, y+delta])


def scan(image):
    if image.size != (1902, 1233):
        raise ValueError("Expected an unscaled 1902 x 1233 tactical client PNG")
    a = np.asarray(image.convert("RGB"))[:1020]
    r, g, b = a.astype(np.int16).transpose(2, 0, 1)
    red = (r > 87) & (r-g > 55) & (r-b > 54) & (g < 68) & (b < 74)
    deep = (r > g+65) & (r > b+62) & (g < 84) & (r > 93)
    gold = ((r > 145) & (g > 120) & (b >= 62) & (g-b > 30)
            & (r-g > 9) & (r-g <= 39))
    pale = (r >= 132) & (g >= 132) & (b >= 132) & (abs(r-g) < 14) & (abs(b-g) < 22)
    seen = []
    result = {"gold_on_red": [], "white_on_red": []}
    for kind, centres in (("gold_on_red", _gold_pairs(gold, deep)),
                          ("white_on_red", _plain(red, pale))):
        for x, y in centres:
            # Off-screen pointers can be pinned to x=50 or 1852.
            if not 55 < x < 1847:
                continue
            if any(abs(x-u) < 18 and abs(y-v) < 18 for u, v in seen):
                continue
            item = _point(x, y, kind == "gold_on_red")
            px, py = item["probe"]
            if not (40 < px < 1865 and 94 < py < 1040):
                continue
            seen.append((x, y))
            result[kind].append(item)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    args = parser.parse_args()
    with Image.open(args.png, formats=["PNG"]) as image:
        print(json.dumps(scan(image), separators=(",", ":")))


if __name__ == "__main__":
    main()
