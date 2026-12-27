"""Room-local, immutable progress snapshots. No game, network or file writes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct

from ledger import checktext, encode, event, get, put

HEAD = "progress:head"
CAT = "progress:catalog"
ICONS = "progress:icons"
SNAP = "progress:s:"
SAFE = re.compile(r"[a-zA-Z0-9_-]{1,128}")
REF = re.compile(r"[a-f0-9]{32}")
PNG = b"\x89PNG\r\n\x1a\n"


def identifier(value):
    if (type(value) is not str or not SAFE.fullmatch(value)
            or value in ("constructor", "__proto__", "prototype")):
        raise ValueError("进度 ID 仅限 1–128 位 ASCII 字母、数字、下划线和短横线")
    return value


def icon_id(value):
    name = identifier(value)
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", name):
        raise ValueError("本机保留文件名不可用作图标 ID")
    return name


def _read(run, name, limit):
    """Only fixed filenames constructed here, including the validated icon stem."""
    root = Path(run).resolve()
    path = root / "progress" / name
    if path.resolve(strict=True) != path or not path.is_file() or path.is_symlink():
        raise ValueError("进度文件路径不安全")
    with path.open("rb") as f:
        body = f.read(limit + 1)
    if len(body) > limit:
        raise ValueError("进度文件过大")
    return body


def icon(c, run, name):
    stem = icon_id(name)
    if stem not in get(c, ICONS, []):
        raise FileNotFoundError("图标未登记")
    data = _read(run, "icons/" + stem + ".png", 1_048_576)
    if (len(data) < 45 or not data.startswith(PNG + b"\x00\x00\x00\rIHDR")
            or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
            or not all(0 < n <= 2048 for n in struct.unpack(">II", data[16:24]))):
        raise ValueError("无效的 PNG 图标")
    return data


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"进度 JSON 有重复键 {key}")
        result[key] = value
    return result


def load(run, name):
    if name not in ("catalog", "snapshot"):
        raise ValueError("未知进度文件")
    return json.loads(_read(run, name + ".json", 8_388_608).decode("utf-8-sig"),
                      object_pairs_hook=_unique)


def obj(value, allowed):
    if type(value) is not dict or set(value) - set(allowed.split()):
        raise ValueError("进度字段无效，允许 " + allowed)
    return value


def values(raw, coerce=identifier):
    if type(raw) is not list or len(raw) > 4096:
        raise ValueError("需要进度数组")
    return list(dict.fromkeys(coerce(x) for x in raw))


def note(value):
    return checktext(value, 1000)


def catalogue(raw):
    if type(raw) is not dict or len(raw) > 8192:
        raise ValueError("请提供按 ID 索引的进度目录")
    out = {}
    for key, value in raw.items():
        entry = obj(value, "name desc icon group tier kind")
        row = {"name": checktext(entry.get("name"), 180),
               "desc": checktext(entry.get("desc"), 16000, optional=True)}
        if entry.get("icon") is not None:
            row["icon"] = icon_id(entry["icon"])
        for field in ("group", "tier", "kind"):
            part = entry.get(field)
            if part is not None:
                row[field] = (part if field == "tier" and type(part) is int
                              else checktext(part, 120))
        out[identifier(key)] = row
    return out


def change(old, patch, coerce=identifier):
    """Arrays replace; add/remove operations preserve order and are idempotent."""
    if isinstance(patch, list):
        return values(patch, coerce)
    obj(patch, "add remove")
    added = values(patch.get("add", []), coerce)
    removed = set(values(patch.get("remove", []), coerce))
    if removed.intersection(added):
        raise ValueError("不能同时增加和移除同一项")
    return list(dict.fromkeys([v for v in old if v not in removed] + added))


def compose(old, patch):
    obj(patch, "turn tomes active empire notes")
    turn = patch.get("turn", old.get("turn"))
    if type(turn) is not int or not 1 <= turn < 10000:
        raise ValueError("请提供正整数回合")
    tomes = {t["id"]: t for t in old.get("tomes", [])}
    changes = patch.get("tomes", [])
    if type(changes) is not list or len(changes) > 512:
        raise ValueError("请用数组指定魔典")
    touched = set()
    for update in changes:
        obj(update, "id status research researching remove")
        key = identifier(update.get("id"))
        if key in touched:
            raise ValueError("不可重复指定同一本魔典")
        touched.add(key)
        if "remove" in update:
            if len(update) != 2 or update["remove"] is not True:
                raise ValueError("移除魔典时只填 id 和 remove:true")
            tomes.pop(key, None)
            continue
        before = tomes.get(key, {})
        status = update.get("status", before.get("status", "selected"))
        if status not in ("selected", "completed"):
            raise ValueError("未知魔典状态")
        learned = change(before.get("research", []), update.get("research", {}))
        t = dict(id=key, status=status, research=learned)
        researching = update.get("researching", before.get("researching"))
        if researching is not None:
            identifier(researching)
            if researching in learned:
                if "researching" in update:
                    raise ValueError("已完成研究不能同时标为在研")
            else:
                t["researching"] = researching
        tomes[key] = t
    update = obj(patch.get("empire", {}), "picked available")
    empire = {key: change(old.get("empire", {}).get(key, []), update.get(key, {}))
              for key in ("picked", "available")}
    picked = set(empire["picked"])
    empire["available"] = [v for v in empire["available"] if v not in picked]
    return dict(turn=turn, tomes=list(tomes.values()),
                active=change(old.get("active", []), patch.get("active", {})),
                empire=empire, notes=change(old.get("notes", []), patch.get("notes", {}), note))


def ids(snapshot):
    for tome in snapshot["tomes"]:
        yield tome["id"]
        yield from tome["research"]
        if "researching" in tome:
            yield tome["researching"]
    yield from snapshot["active"]
    yield from snapshot["empire"]["picked"]
    yield from snapshot["empire"]["available"]


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("utf8")
    return hashlib.blake2s(raw, digest_size=16).hexdigest()


def apply(c, run, payload):
    """Called only from the local operator, inside the same transaction as publication."""
    obj(payload, "op catalog snapshot patch reloadCatalog base")
    head = get(c, HEAD, {})
    ref = head.get("current", "")
    if "base" in payload and payload["base"] != ref:
        raise ValueError("当前进度已变化，请先查看最新进度")
    if "patch" in payload and "snapshot" in payload:
        raise ValueError("请单独指定 patch 或 snapshot")
    if "patch" in payload and not ref:
        raise ValueError("请先导入初始进度")
    if (type(payload.get("reloadCatalog", False)) is not bool
            or payload.get("reloadCatalog") and "catalog" in payload):
        raise ValueError("reloadCatalog 与内嵌 catalog 不可同时使用")
    old = get(c, SNAP + ref, {}) if ref else {}
    existing = get(c, CAT, {})
    sources = {"catalog", "snapshot", "patch", "reloadCatalog"} & payload.keys()
    if "catalog" in payload:
        new = catalogue(payload["catalog"])
    elif not sources or payload.get("reloadCatalog") or not ref:
        new = catalogue(load(run, "catalog"))
    else:
        new = {}
    catalog = {**existing, **new}
    if "patch" in payload:
        snap = compose(old, payload["patch"])
    elif "snapshot" in payload:
        snap = compose({}, payload["snapshot"])
    elif not sources or not ref:
        snap = compose({}, load(run, "snapshot"))
    else:
        snap = old
    missing = set(ids(snap)) - catalog.keys()
    if missing:
        raise ValueError("进度目录缺少 " + "、".join(sorted(missing)[:12]))
    current = digest(snap)
    changed = current != ref or existing != catalog
    if changed:
        if existing != catalog:
            put(c, CAT, catalog)
            put(c, ICONS, sorted({z["icon"] for z in catalog.values() if "icon" in z}))
        if current != ref:
            c.execute("INSERT OR IGNORE INTO kv(key,val) VALUES(?,?)", (SNAP + current, encode(snap)))
        head = dict(current=current, turn=snap["turn"], version=head.get("version", 0) + 1)
        put(c, HEAD, head)
        event(c, "progress", dict(head, previous=ref))
    return dict(head, changed=changed, entries=len(catalog))


def reference(c, turn):
    """An older decision cannot acquire a future observation."""
    head = get(c, HEAD)
    return head["current"] if head and head["turn"] <= turn else None


def current(c):
    head = get(c, HEAD)
    return dict(head, snapshot=get(c, SNAP + head["current"])) if head else None


def state(c, items, cache=None):
    """Only the current and decision-bound snapshots, with one shared catalogue."""
    head = get(c, HEAD)
    if not head:
        if cache is not None:
            cache.clear()
        return {"progress": None}
    refs = {head["current"]}
    for item in items:
        ref = item.get("progressRef")
        if type(ref) is str and REF.fullmatch(ref):
            refs.add(ref)
    refs = sorted(refs)
    tag = digest([head, refs])
    if cache is not None and cache.get("progressTag") == tag:
        return cache
    snaps = {}
    for start in range(0, len(refs), 300):
        keys = [SNAP + ref for ref in refs[start:start+300]]
        sql = "SELECT key,val FROM kv WHERE key IN (" + ",".join("?" for _ in keys) + ")"
        snaps.update((key[len(SNAP):], json.loads(val)) for key, val in c.execute(sql, keys))
    catalog = get(c, CAT, {})
    needed = {key for snap in snaps.values() for key in ids(snap)}
    view = dict(current=head["current"], snapshots=snaps,
                catalog={k: catalog[k] for k in sorted(needed) if k in catalog})
    data = dict(progress=view, progressTag=tag)
    if cache is not None:
        cache.clear()
        cache.update(data)
    return data
