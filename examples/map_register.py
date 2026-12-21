"""Estimate where to hover on a second, manually selected strategic screenshot.

Input is two to four distinct local PNG files in chronological order. Pair each
with the JSON returned by observe --image. A partial, tactical, obscured or
ambiguous result is rejected. No game/window interaction or generated orders.
"""
from argparse import ArgumentParser
import json
import math
from pathlib import Path

import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pydeps"))

from PIL import Image
from route_core import Refuse, Registration, Terrain, require

RANK = {"高": 2, "中": 1, "低": 0}


def read_pair(png, state_json):
    """Only open paths supplied by the operator. Never open a path from JSON."""
    png, state_json = Path(png), Path(state_json)
    require(png.suffix.lower() == ".png" and state_json.suffix.lower() == ".json",
            "require PNG and JSON in that order")
    require(state_json.stat().st_size <= 4_000_000, "invalid state file size")
    result = json.loads(state_json.read_text("utf-8-sig"))
    require(isinstance(result, dict), "invalid CLI result")
    if "data" in result:
        result = result["data"]
    require(isinstance(result, dict) and result.get("ok") is not False and "error" not in result,
            "unsuccessful observation")
    screen = result.get("state")
    require(isinstance(screen, dict) and screen.get("screen") in ("map", "army"),
            "strategic map or army state required")
    ref = result.get("image")
    require(isinstance(ref, str) and ref.replace("\\", "/").split("/")[-1] == png.name,
            "state and PNG names differ")
    tip = result.get("tooltip") or {}
    require(isinstance(tip, dict), "malformed tooltip")
    sweep = result.get("sweep") or []
    if sweep:
        require(isinstance(sweep, list) and isinstance(sweep[-1], dict), "bad tooltip history")
        tip = sweep[-1].get("tooltip") or tip
    require(isinstance(tip, dict), "malformed tooltip")
    box = tip.get("box")
    if box is not None:
        require(isinstance(box, list) and len(box) == 4 and all(type(i) is int for i in box)
                and 0 <= box[0] < box[2] <= 1902 and 0 <= box[1] < box[3] <= 1233, "bad tooltip box")
    elif tip.get("found"):
        raise Refuse("cannot bound tooltip; use a clear image")
    with Image.open(png, formats=["PNG"]) as image:
        require(image.size == (1902, 1233), "expected unscaled 1902 x 1233 screenshot")
        return Terrain(image), box, screen.get("turn")


def unobscured(box, xy):
    if box is not None:
        x, y = xy
        require(not (box[0] <= x <= box[2] and box[1] <= y <= box[3]), "提示卡遮住目标")


def check_match(meta):
    """With both sparse support and weak overlap, the affine fit can drift a full tile."""
    sparse = meta["pairs"] < 12 or meta["regions"] < 10
    require(not (sparse and (meta["terrain"] < .35 or meta["grid"] < 650)),
            "低重叠且地标稀疏，先换成缩放更接近的视角")


def projected(frames, points):
    rows = [dict(source=p, hover=p, confidence="高", search_px=0, why=[]) for p in points]
    steps = []
    for (a, box_a, _), (b, box_b, _) in zip(frames, frames[1:]):
        reg = Registration(a, b)
        meta = reg.summary()
        check_match(meta)
        steps.append(meta)
        for row in rows:
            if row["hover"] is None:
                continue
            try:
                unobscured(box_a, row["hover"])
                step = reg.point(row["hover"])
                unobscured(box_b, step["hover"])
                row["hover"] = step["hover"]
                row["confidence"] = min(row["confidence"], step["confidence"], key=RANK.get)
                row["why"] = list(dict.fromkeys(row["why"] + step["why"]))
                error = math.ceil(math.hypot(row["search_px"] * max(meta["scale"]), step["search_px"]))
                require(error <= 130, "累计误差过大，改用最近确认的地标")
                row["search_px"] = error
                if error > 56:
                    row["confidence"] = "低"
            except Refuse as exc:
                row.update(hover=None, confidence="拒", search_px=None, why=[str(exc)])
    return dict(results=rows, steps=steps, turns=[v[2] for v in frames], automatic_order=False)


def locate(pairs, points):
    require(2 <= len(pairs) <= 4, "expected two to four map/JSON pairs")
    require(len({Path(p[0]).name.casefold() for p in pairs}) == len(pairs),
            "use a unique PNG name for each frame")
    require(1 <= len(points) <= 32 and all(
        len(p) == 2 and all(type(v) is int for v in p) and 0 <= p[0] < 1902 and 0 <= p[1] < 1233
        for p in points), "expected up to 32 in-frame pixel pairs")
    frames = [read_pair(*pair) for pair in pairs]
    data = projected(frames, points)
    if len(frames) < 3 or not any(p["hover"] for p in data["results"]):
        return data
    try:
        direct = projected([frames[0], frames[-1]], points)["results"]
    except Refuse:
        direct = [dict(hover=None) for _ in points]
    for row, other in zip(data["results"], direct):
        if not row["hover"]:
            continue
        if not other["hover"]:
            row["confidence"] = "低"
            row["why"].append("首尾无法独立复核")
            continue
        difference = math.dist(row["hover"], other["hover"])
        row["crosscheck_px"] = round(difference, 1)
        if difference > 48:
            row.update(hover=None, confidence="拒", search_px=None, why=["连续和直接配准位置冲突"])
        elif difference > 24:
            row["confidence"] = "低"
            row["why"].append("首尾有偏差")
    return data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--frame", action="append", nargs=2, required=True, metavar=("PNG", "JSON"))
    parser.add_argument("--point", action="append", nargs=2, required=True, type=int, metavar=("X", "Y"))
    args = parser.parse_args()
    try:
        print(json.dumps(locate(args.frame, args.point), ensure_ascii=False))
    except (ValueError, OSError, TypeError, KeyError, IndexError) as ex:
        parser.error(str(ex))


if __name__ == "__main__":
    main()
