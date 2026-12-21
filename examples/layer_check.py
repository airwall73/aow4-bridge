"""Locate map icons or verify city information using saved local observations only.

Each --frame takes a PNG and the matching JSON returned by observe --full
--image. The program never follows paths embedded in JSON. It outputs only
a report. It has no connection to a game window.
"""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
from unicodedata import normalize

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "python"), str(root / "pydeps")]

import numpy as np
from PIL import Image


@dataclass(eq=False)
class Frame:
    name: str
    meta: dict
    pixels: np.ndarray


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def local_file(raw, extension):
    name = str(raw)
    need(not name.startswith(("//", "\\\\")) and "://" not in name, "expected a local file")
    p = Path(name)
    need(p.suffix.lower() == extension and p.is_file(), "expected a local " + extension)
    return p


def pair(png, observation):
    """Read only the two explicit local paths and cross-check their basenames."""
    p = local_file(png, ".png")
    q = local_file(observation, ".json")
    need(q.stat().st_size <= 4_000_000, "state file too large")
    data = json.loads(q.read_text("utf-8-sig"))
    need(isinstance(data, dict), "missing observation object")
    if "data" in data:
        data = data["data"]
    need(isinstance(data, dict) and data.get("ok") is True and "error" not in data,
         "an unsuccessful observation is unsafe to pair")
    need(data.get("protocol", "aow4/1") == "aow4/1", "unsupported protocol")
    image = data.get("image")
    need(isinstance(image, str) and image.replace("\\", "/").split("/")[-1] == p.name,
         "image name differs from recorded name")
    st = data.get("state")
    need(isinstance(st, dict) and isinstance(st.get("screen"), str), "missing screen data")
    with Image.open(p, formats=["PNG"]) as pic:
        need(pic.size == (1902, 1233), "expected a 1902 x 1233 client screenshot")
        return Frame(p.name, st, np.asarray(pic.convert("RGB")))


def state(frame):
    return frame.meta


def words(frame):
    tags = frame.meta.get("text", [])
    need(isinstance(tags, list) and len(tags) <= 2000, "bad OCR rows")
    items = []
    for row in tags:
        need(isinstance(row, dict) and isinstance(row.get("text"), str), "bad OCR text")
        xy = row.get("at")
        need(isinstance(xy, list) and len(xy) == 2 and all(type(n) is int for n in xy)
             and 0 <= xy[0] < 1902 and 0 <= xy[1] < 1233, "bad OCR coordinates")
        items.append((*xy, row["text"]))
    return items


def fid(frame):
    return frame.name


def im(frame):
    return frame.pixels


def crop(frame, box):
    x, y, r, b = box
    return frame.pixels[y:b, x:r].astype(np.int16)


def read(image, area, zoom):
    # Keep the desktop OCR dependency out of camera and legend analysis.
    from aow4_agent import GameError
    from aow4_agent.ocr import read as read_area
    try:
        return [(p.x, p.y, p.text) for p in read_area(image, area, zoom)]
    except GameError as exc:
        raise ValueError(str(exc)) from exc


# Interior of the fixed upper-right strategic minimap at this client size.
box = (1654, 85, 1885, 320)


def layer(n):
    rgb = [crop(n, (x - 14, 42, x + 15, 74)).mean((0, 1)) for x in (1808, 1853)]
    delta = rgb[0][0] - rgb[1][0]
    return '地表' if delta > 42 else '地下' if -31 < delta < -10 else '未知'


def profile(n):
    a = crop(n, box)
    return (a.min(2) > 148) & (np.ptp(a, axis=2) < 24)


def dominant(mask, sign):
    v, u = np.nonzero(mask)
    y = v + box[1]
    x = u + box[0]
    best = None
    for slope in np.arange(0.24, 0.605, 0.005) * sign:
        est = x - (y - 160) * slope
        hist = np.bincount(np.rint(est).astype(int), minlength=2170)
        pairs = hist + np.roll(hist, 1)
        for idx in np.argpartition(pairs, -3)[-3:]:
            if pairs[idx] < (14 if best is None else best[0] * 0.6):
                continue
            use = np.abs(est - idx + 0.5) < 1.32
            rows = np.unique(y[use])
            if len(rows) < 11:
                continue
            for seg in np.split(rows, np.where(np.diff(rows) > 3)[0] + 1):
                if len(seg) < 11:
                    continue
                width = seg[-1] - seg[0] + 1
                if len(seg) < width * 0.71:
                    continue
                valid = use & (y >= seg[0]) & (y <= seg[-1])
                err = np.median(np.abs(est[valid] - idx + 0.5))
                score = len(seg) - 0.72 * (width - len(seg)) - err * 5
                if best is not None and best[0] >= score:
                    continue
                m, b = np.polyfit(y[valid].astype(float) - 160, x[valid].astype(float), 1)
                if not 0.22 < sign * m < 0.64:
                    continue
                best = (float(score), dict(m=float(m), b=float(b), start=int(seg[0]), end=int(seg[-1]), votes=len(seg)))
    return best[1] if best is not None else None


def center(n, prior_layer=None):
    which = layer(n)
    if which == '未知' and prior_layer in ('地表', '地下'):
        which = prior_layer
    row = dict(frame=fid(n), layer=which, centre=None)
    if which == '未知':
        return row
    mask = profile(n)
    lhs, rhs = lines = [dominant(mask, s) for s in (1, -1)]
    row['edges'] = lines
    if not lhs or not rhs:
        return row
    end = min(lhs['end'], rhs['end'])
    start = max(lhs['start'], rhs['start'])
    if abs(lhs['end'] - rhs['end']) > 6 or end - start < 10:
        return row
    if abs(lhs['m'] + rhs['m']) > 0.072:
        return row
    ys, xs = np.where(mask)
    yy = ys + box[1]
    xx = xs + box[0]

    def edge(y):
        return [z['b'] + z['m'] * (y - 160) for z in lines]
    scores = []
    for y in range(end - 4, end + 6):
        xl, xr = edge(y)
        if not 13 < xr - xl < 110 or not box[0] <= xl < xr <= box[2]:
            continue
        common = np.sum((yy == y) & (xx >= xl - 1) & (xx <= xr + 1))
        scores.append((common / (xr - xl), y, xl, xr))
    if not scores:
        return row
    score, base, left, right = max(scores)
    if score < 0.66:
        return row
    m = 0.5 * (lhs['m'] - rhs['m'])
    w = right - left
    if m > 0.585 or m < 0.263:
        return row
    center_x = (left + right) * 0.5
    center_y = base - 1233 / 3804 * w / np.sqrt(1 - (m / 0.62) ** 2)
    row.update(centre=[round(center_x, 1), round(float(center_y), 1)], lower=[round(left, 1), int(base), round(right, 1)], slope=round(m, 3), overlap=end - start + 1)
    return row


def blobs(mask):
    sy, sx = np.where(mask)
    q = set(zip(sx.tolist(), sy.tolist()))
    while q:
        p = q.pop()
        pile = [p]
        xy = [p]
        while pile:
            x, y = pile.pop()
            for i in (x - 1, x, x + 1):
                for j in (y - 1, y, y + 1):
                    if (i, j) in q:
                        q.remove((i, j))
                        pile.append((i, j))
                        xy.append((i, j))
        if len(xy) > 4:
            x, y = np.array(xy).T
            yield [int(v) for v in (x.min(), y.min(), x.max(), y.max(), len(x))]


def norm(s):
    return re.sub('[^\\u4e00-\\u9fff0-9]+', '', normalize('NFKC', s))


def switch_hint(n):
    tips = [w for x, y, w in words(n) if 1520 <= x < 1880 and y < 100 and ('切换至地表' in w or '切换至地下' in w)]
    return ('地表' if '切换至地表' in tips[0] else '地下') if len(tips) == 1 else None


def camera(n):
    need(state(n).get('screen') in ('map', 'army'), '须用带右上小地图的 map 或 army 帧')
    view = center(n)
    hint = switch_hint(n)
    view['switch_hover'] = hint
    if view['layer'] == '未知':
        view['note'] = '按钮被悬停或暂不可读。只记录悬停目的层。'
    if view['centre'] is None:
        m = profile(n)
        edge = dominant(m, -1)
        if edge and edge['votes'] >= 28 and (0.28 <= abs(edge['m']) <= 0.45):
            y = edge['end']
            x = edge['b'] + edge['m'] * (y - 160)
            lo = max(0, y - 86)
            hi = min(len(m), y - 83)
            if 1670 < x < 1717 and 1 <= lo < hi and (m[lo:hi, :max(1, int(x - 1654))].sum(1).max() > 23):
                view.update(west_clip=[round(x, 1), y], note='西侧视野框截断，仅右下角可比较。')
    view.pop('edges', None)
    return view


def camera_match(rows):
    if len(rows) != 2:
        return None
    a, b = rows
    if a['centre'] is not None and b['centre'] is not None:
        dx, dy = [round(v - u, 1) for u, v in zip(a['centre'], b['centre'])]
        return dict(reference='估计中心', delta=[dx, dy], near=math.hypot(dx, dy) <= 6)
    if a.get('west_clip') and b.get('west_clip'):
        dx, dy = [round(v - u, 1) for u, v in zip(a['west_clip'], b['west_clip'])]
        return dict(reference='截断右下角', delta=[dx, dy], near=math.hypot(dx, dy) <= 4)
    return None


def legend_state(n):
    flags = []
    lines = words(n)
    for key, yy in [('胜利建筑', 624), ('交通', 674)]:
        need(any((100 < x < 245 and abs(y - yy) < 8 and (key in text) for x, y, text in lines)), '图例未完整展开或布局变化')
        p = crop(n, (365, yy - 17, 404, yy + 18))
        c = int((p[:, :, 1] - p[:, :, 0] > 10).sum())
        need(c < 35 or 395 <= c <= 620, '图例开关处于过渡态')
        flags.append(c > 350)
    return tuple(flags)


def changes(frames):
    need(2 <= len(frames) <= 3, '按时间提供关、开或开、关、开')
    if len(frames) == 3:
        first, off, on = frames
    else:
        first = None
        off, on = frames
    a, b = (legend_state(off), legend_state(on))
    if first:
        need(legend_state(first) == b, '图例未复原')
    changes = [i for i in range(2) if a[i] != b[i]]
    need(len(changes) == 1, '只允许一个图例选项变化')
    k = changes[0]
    if a[k] and (not b[k]):
        need(first is None, '三帧顺序需为开、关、开')
        on, off = (off, on)
    return (k, first, off, on)


def marker_box(kind, region, off, on, first):
    l, t, r, b, size = region
    w = r - l + 1
    h = b - t + 1
    if kind == '交通':
        if not (12 <= w <= 55 and 12 <= h <= 55 and (0.79 <= w / h <= 1.26) and (size >= 85) and (size / (w * h) > 0.29)):
            return

        def count(n):
            p = im(n)[t:b + 1, l:r + 1]
            return int((p.min(2) > 125).sum())
        if count(on) - count(off) < 16 or (first and count(first) - count(off) < 16):
            return
    elif not (36 <= w <= 163 and 31 <= h <= 158 and (0.61 <= w / h <= 1.75) and (size >= 720)):
        return
    x = round((l + r) / 2)
    y = round((t + b) / 2)
    clipped = t <= 76 or r >= 1899 or b >= 1231 or (l < 425)
    if t <= 76 and kind == '胜利建筑':
        y = round(b - 0.2 * w)
    return dict(probe=[x, y], bounds=[l, t, r, b], pixels=size, edge=clipped, identity=None)


def legend(frames):
    idx, first, off, on = changes(frames)
    kind = ['胜利建筑', '交通'][idx]
    d = np.abs(im(off).astype(np.int16) - im(on)).max(2)
    if first:
        prior = np.abs(im(first).astype(np.int16) - im(on)).max(2)
        d = np.minimum(d, np.abs(im(first).astype(np.int16) - im(off)).max(2))
        need(int((prior[76:, 423:] > 30).sum()) < 23000, '前后相机或遮挡变化过大')
    mask = d > 20
    mask[:75] = False
    mask[:, :423] = False
    need(mask.sum() < 28000, '镜头或弹窗发生变化')
    keep = []
    for z in blobs(mask):
        if (q := marker_box(kind, z, off, on, first)):
            keep.append(q)
    return dict(category=kind, frames=[f.name for f in frames], candidates=sorted(keep, key=lambda z: z['probe']), suppressed='图例左侧、顶栏及低置信小块未搜索，空白不能排除设施或通道。', automatic_order=False)


def owner_name(s):
    z = normalize('NFKC', s)
    m = re.search('拥有者\\s*[:：]\\s*([一-鿿]{2,18})(?=\\(|$)', z)
    return m[1] if m else None


def confirm_wall(im, x, y):
    values = []
    for zoom in (2.0, 2.7):
        rows = read(im, (max(0, x - 118), y - 19, min(1902, x + 123), y + 19), zoom)
        v = [int(m[1]) for u, v, t in rows if abs(v - y) <= 7 and abs(u - x) <= 18 and (m := re.fullmatch('(\\d{1,3})城防耐久', norm(t)))]
        if len(v) == 1:
            values.extend(v)
    if len(values) == 2 and values[0] == values[1]:
        return values[0]


def city(n):
    pic = Image.fromarray(im(n))
    lines = words(n)
    valid = []
    for x, y, raw in lines:
        if '城防' not in raw or y < 90 or y > 1170:
            continue
        owners = [(u, v, s) for u, v, s in lines if 19 <= v - y <= 38 and abs(u - x) < 150 and owner_name(s)]
        if len(owners) != 1:
            continue
        u, v, s = owners[0]
        name = owner_name(s)
        titles = [norm(text) for i, j, text in lines if abs(j - y + 58) < 7 and abs(i - x) < 95 and re.fullmatch('[一-鿿]{2,12}', norm(text))]
        if len(titles) != 1:
            continue
        title = titles[0]
        basic = read(pic, (max(0, x - 105), y - 86, min(x + 307, 1902), y + 65), 2.0)
        if not any((abs(j - y + 58) < 7 and norm(t) == title for i, j, t in basic)):
            continue
        confirms = []
        for zoom in (1.4, 2.0):
            owner_rows = read(pic, (max(0, u - 188), v - 18, min(1902, u + 188), v + 18), zoom)
            confirms.append(any((abs(j - v) < 6 and owner_name(t) == name for i, j, t in owner_rows)))
        if not any(confirms):
            continue
        wall = confirm_wall(pic, x, y)
        labels = [norm(text) for i, j, text in basic if abs(j - y + 29) < 7 and abs(i - x) < 105]
        group = None
        if len(labels) == 1:
            labels = labels[0]
            for kind in ('城邦', '都会', '小镇', '城市'):
                if labels.startswith(kind):
                    group = kind
        valid.append(dict(name=title, owner=name, owner_row=s, kind=group, defense=wall))
    need(len(valid) == 1, '城市名称、城防行或拥有者证据不足')
    out = valid[0]
    out.update(frame=n.name, layer=None)
    return out


def diplomacy(n):
    pic = Image.fromarray(im(n))
    lines = words(n)
    kings = [norm(txt) for u, v, txt in lines if 75 <= u <= 240 and abs(v - 330) <= 12 and (len(norm(txt)) >= 3)]
    capitals = [re.sub('^0+', '', norm(txt)) for u, v, txt in lines if 792 <= u <= 930 and abs(v - 761) <= 9]
    need(len(kings) == len(capitals) == 1 and any((abs(u - 515) <= 23 and abs(v - 761) <= 10 and norm(t).endswith('王都') for u, v, t in lines)), '未核对外交页的领袖与王都栏')
    need(re.fullmatch('[一-鿿]{2,12}', capitals[0]) and (not re.search('发现|未知|隐藏', capitals[0])), '王都不可读')
    titles = read(pic, (41, 309, 290, 351), 2.0)
    need(any((norm(t).endswith(kings[0]) for _, _, t in titles)), '领袖名称未核实')
    for z in (1.8, 2.0, 2.4):
        d = read(pic, (400, 734, 988, 790), z)
        if any((abs(y - 761) < 10 and norm(t).endswith('王都') for x, y, t in d)) and any((abs(y - 761) < 10 and re.sub('^0+', '', norm(t)) == capitals[0] for x, y, t in d)):
            return dict(frame=n.name, leader=kings[0], name=capitals[0])
    raise ValueError('外交页王都栏复读未通过')


def seat_match(city, seat):
    return city['owner'] == seat['leader'] and city['name'] == seat['name'] and (city.get('kind') != '城邦')


def report(mode, frames, seat=None):
    need(mode in ("camera", "legend", "city"), "unknown mode")
    need(1 <= len(frames) <= 6, "expected one to six distinct observations")
    need(len({p.name.casefold() for p in frames}) == len(frames), "duplicate image name")
    need(mode == "city" or seat is None, "--seat is for city mode only")
    if mode == "camera":
        rows = [camera(f) for f in frames]
        return dict(cameras=rows, comparison=camera_match(rows), automatic_order=False)
    need(all(f.meta["screen"] in ("unknown", "map", "army") for f in frames),
         "requires a strategic overview")
    need(all(words(f) for f in frames), "record with observe --full --image")
    if mode == "legend":
        known = [v.meta.get("turn") for v in frames if v.meta.get("turn") is not None]
        need(all(type(v) is int for v in known) and len(set(known)) <= 1,
             "different recorded turns")
        return legend(frames)
    if seat:
        need(seat.meta["screen"] == "diplomacy", "expected diplomatic profile")
        need(seat.name.casefold() not in {f.name.casefold() for f in frames}, "duplicate image")
    profile = diplomacy(seat) if seat else None
    rows = []
    for view in frames:
        item = city(view)
        item["matches_seat"] = seat_match(item, profile) if seat else None
        rows.append(item)
    return dict(cities=rows, seat=profile, automatic_order=False)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["camera", "legend", "city"])
    parser.add_argument("--frame", required=True, action="append", nargs=2, metavar=("PNG", "JSON"))
    parser.add_argument("--seat", nargs=2, metavar=("PNG", "JSON"))
    args = parser.parse_args()
    try:
        need(len(args.frame) <= 6, "too many observations")
        need(args.mode == "city" or not args.seat, "--seat is for city mode only")
        frames = [pair(*paths) for paths in args.frame]
        seat = pair(*args.seat) if args.seat else None
        answer = report(args.mode, frames, seat)
        print(json.dumps(answer, ensure_ascii=False, separators=(",", ":")))
    except (ValueError, OSError, TypeError, IndexError, KeyError, ImportError) as ex:
        parser.error(str(ex))


if __name__ == "__main__":
    main()
