"""Read the two visible sides of an archived AoW4 spellbook.

Give one to four explicit local PNG / observation JSON pairs. Each result
describes just that frame. There is no client connection or input action.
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

TITLES = {"spells": "世界地图法术", "tactical_spells": "战斗法术"}
ROWS = ((444, 364), (626, 547), (808, 730))  # label centre, icon centre
COLUMNS = (574, 776, 1126, 1328)
ARROW_Y = 573


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def local_file(path, suffix):
    raw = str(path).replace("\\", "/")
    check(not raw.startswith("//") and "://" not in raw, "expected a local path")
    p = Path(path)
    check(p.suffix.lower() == suffix and p.is_file(), "expected a local " + suffix)
    return p


def pair(png, observation):
    """Use only explicit file paths, never a path supplied by the JSON body."""
    p = local_file(png, ".png")
    q = local_file(observation, ".json")
    check(q.stat().st_size <= 4_000_000, "observation too large")
    obj = json.loads(q.read_text("utf-8-sig"))
    check(isinstance(obj, dict), "missing observation")
    data = obj.get("data", obj)
    check(isinstance(data, dict) and data.get("ok") is True and "error" not in data,
          "unsuccessful observation")
    check(data.get("protocol", "aow4/1") == "aow4/1", "unsupported protocol")
    name = data.get("image")
    check(isinstance(name, str) and name.replace("\\", "/").split("/")[-1] == p.name,
          "image name differs from observation")
    state = data.get("state")
    check(isinstance(state, dict) and state.get("screen") in TITLES, "expected a spellbook")
    with Image.open(p, formats=["PNG"]) as pic:
        check(pic.size == (1902, 1233), "expected a 1902 x 1233 client screenshot")
        return p.name, state["screen"], pic.convert("RGB")


def read(pic, box, zoom):
    from aow4_agent import GameError
    from aow4_agent.ocr import read as read_area
    try:
        return [(a.x, a.y, a.text) for a in read_area(pic, box, zoom)]
    except GameError as ex:
        raise ValueError(str(ex)) from ex


def bevel(x, y):
    """Approximate a right-facing chevron with a bright top and thin lower rim."""
    offset = 1.36 * abs(y)
    left, right = min(-13, -20 + offset), 20 - offset
    if y <= 0:
        return left - 0.4 <= x <= right + 0.5
    return y <= 25 and (abs(x - left) < 0.5 or abs(x - right + 0.4) < 1)


SHAPE = frozenset((x, y) for y in range(-27, 29) for x in range(-23, 24) if bevel(x, y))


def arrow(pic, left):
    """Intersection over union with a geometric profile, not a click probability."""
    x = 316 if left else 1585
    sign = -1 if left else 1
    pixels = pic.load()
    visible = {(u, v) for v in range(-27, 29) for u in range(-23, 24)
               if min(pixels[x + sign * u, ARROW_Y + v]) > 104}
    score = len(visible & SHAPE) / len(visible | SHAPE)
    return dict(score=round(score, 3), candidate=[x, ARROW_Y] if score >= 0.78 else None)


def slot(pic, x, y):
    """Require the same centred Chinese name at two different OCR scales."""
    votes = []
    for zoom in (2.5, 2.0, 3.0):
        hits = set()
        for u, v, text in read(pic, (x - 98, y - 19, x + 98, y + 21), zoom):
            name = normalize("NFKC", text).strip().rstrip("·。.")
            if (abs(u - x) < 35 and abs(v - y) <= 10 and re.fullmatch("[一-鿿]{2,12}", name)
                    and name not in {"就绪", "法术维持费"}):
                hits.add(name)
        if len(hits) == 1:
            name = hits.pop()
            if name in votes:
                return name
            votes.append(name)
    return None


def scan(filename, screen, pic):
    check(screen in TITLES and pic.size == (1902, 1233) and pic.mode == "RGB",
          "unsupported spellbook view")
    titles = {normalize("NFKC", t).strip() for x, y, t in read(pic, (720, 62, 1186, 147), 1.75)
              if abs(x - 951) <= 50 and abs(y - 106) <= 16}
    check(titles == {TITLES[screen]}, "spellbook heading disagrees with the observation")
    prev = arrow(pic, left=True)
    nxt = arrow(pic, left=False)
    # The world opening spread has prepared spells at different positions on
    # the left. Never treat them as ordinary slots if the back arrow is unclear.
    left_slots = screen == "tactical_spells" or prev["candidate"] is not None
    rows = []
    for x in COLUMNS:
        if x < 950 and not left_slots:
            continue
        for y, icon_y in ROWS:
            name = slot(pic, x, y)
            if name:
                rows.append(dict(name=name, label=[x, y], hover=[x, icon_y]))
    return dict(frame=filename, book=screen, prev=prev, next=nxt, left_slots_checked=left_slots,
                rows=rows, automatic_order=False)


def report(pairs):
    check(1 <= len(pairs) <= 4, "expected one to four observations")
    names = [Path(png).name.casefold() for png, _ in pairs]
    check(len(names) == len(set(names)), "duplicate image name")
    return dict(frames=[scan(*pair(*paths)) for paths in pairs], automatic_order=False)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--frame", required=True, action="append", nargs=2, metavar=("PNG", "JSON"))
    args = parser.parse_args()
    try:
        result = report(args.frame)
    except (ValueError, OSError, TypeError, IndexError, KeyError, ImportError) as ex:
        parser.error(str(ex))
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
