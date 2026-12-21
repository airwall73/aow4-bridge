"""Short decision packets. Only current observations may authorize an action."""
from __future__ import annotations

import json
from pathlib import Path

from . import GameError
from .paths import replace

SCALARS = ("screen", "turn", "guard", "size", "prompt", "research_badge", "pending_turn",
           "submission_confirmed", "post_input_resamples")
FIELDS = ("resources", "city", "army", "hero", "tactical", "prepared", "tome", "trespass",
          "enchantment", "transformation", "targeting", "battle", "choices", "story", "suggest")
SCOPE_KEYS = ("research", "cities", "armies")


def _short(obj, depth=0):
    if depth > 5:
        return None
    if isinstance(obj, dict):
        return {k: _short(v, depth + 1) for k, v in list(obj.items())[:24]
                if k not in ("box", "at", "buttons", "effects", "affected_text")}
    if isinstance(obj, (list, tuple)):
        return [_short(v, depth + 1) for v in obj[:8]]
    if isinstance(obj, str):
        return obj[:120]
    return obj


def compact(state, limit=4800):
    """Bound the UTF-8 budget. Keep life, phase, turn and guard ahead of choice lists."""
    result = {k: _short(state[k]) for k in SCALARS if k in state}
    for key in FIELDS:
        if key not in state:
            continue
        value = state[key]
        if isinstance(value, list) and len(value) > 8:
            result[key + "_count"] = len(value)
        short = _short(value)
        if len(json.dumps({**result, key: short}, ensure_ascii=False).encode()) < limit - 260:
            result[key] = short
        else:
            result.setdefault("omitted", []).append(key)
    return result


def world(session):
    return f"{session.data['id']}.{session.data.get('world_epoch', 0)}"


def read_file(path, maximum=256 * 1024):
    def one(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("duplicate key")
            obj[k] = v
        return obj
    try:
        path = Path(path)
        if not path.is_file() or path.stat().st_size > maximum:
            raise ValueError("missing file or size limit exceeded")
        with path.open("rb") as stream:
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError("size limit exceeded")
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=one,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite JSON")))
        if not isinstance(obj, dict):
            raise ValueError("expected an object")
        return obj
    except (OSError, TypeError, ValueError, RecursionError) as exc:
        raise GameError("invalid_json", f"Cannot read bounded JSON object: {exc}") from exc


def _memory(session):
    path = session.paths.local / "field.json"
    if not path.exists():
        return {}
    obj = read_file(path)
    if obj.get("world") != world(session):
        return {}
    return obj.get("facts", {}) if isinstance(obj.get("facts"), dict) else {}


def remember(session, state, report):
    """Store only dated facts from a verified strategic view. Never cache target coordinates."""
    turn = state.get("turn")
    if type(turn) is not int or turn < 1 or state.get("screen") not in {
            "map", "army", "cities", "armies", "city", "construction", "recruitment"}:
        return
    values = {k: report[k] for k in SCOPE_KEYS if report.get(k) is not None}
    name = (state.get("city") or {}).get("name")
    if name:
        values["city/" + name[:48]] = state["city"]
    if state["screen"] in ("cities", "armies") and state.get("choices"):
        values[state["screen"]] = state["choices"]
    if not values:
        return
    facts = _memory(session)
    for key, value in values.items():
        facts.pop(key, None)
        item = {"turn": turn, "revision": session.data.get("revision", 0), "value": _short(value)}
        if isinstance(value, list):
            item.update(visible_only=True, count=len(value))
        facts[key] = item
    city_keys = [k for k in facts if k.startswith("city/")]
    for key in city_keys[:-6]:
        facts.pop(key)
    payload = {"world": world(session), "facts": facts}
    replace(session.paths.local / "field.json", json.dumps(payload, ensure_ascii=False).encode())


def context(paths, state, session=None, tags=(), task_id=None):
    from . import lessons
    scene = state.get("screen")
    if not isinstance(scene, str) or not scene:
        raise GameError("invalid_state", "Expected a CLI state with a screen.")
    result = {"state": compact(state)}
    if session is not None:
        result["world"] = world(session)
        turn = state.get("turn")
        if type(turn) is int:
            facts = {}
            try:
                for key, entry in _memory(session).items():
                    if not isinstance(entry, dict) or type(entry.get("turn")) is not int:
                        continue
                    age = turn - entry["turn"]
                    if 0 <= age <= 2:
                        facts[key] = {"age_turns": age, "same_revision": entry.get("revision") ==
                                      session.data.get("revision", 0), **entry}
                if facts:
                    result["last_seen"] = facts
            except (GameError, OSError, TypeError) as exc:
                result["memory_warning"] = str(exc)[:130]
    try:
        matches = lessons.search(paths, screen=scene, tags=tags or (), limit=3)
        result["related"] = [{k: item[k] for k in ("id", "name")} for item in matches]
    except GameError as exc:
        result["lessons_warning"] = exc.code
    if task_id:
        from .tasks import load, summary
        task = load(paths, task_id)
        result["task"] = summary(task, short=True)
        result["task"]["same_world"] = world(session) == task["world"] if session is not None else None
    # No hidden inference from stale data. Keep the packet small even for a large empire.
    while len(json.dumps(result, ensure_ascii=False).encode()) > 10500 and result.get("last_seen"):
        key = max(result["last_seen"], key=lambda k: (result["last_seen"][k]["age_turns"],
                                                       k.startswith("city/")))
        del result["last_seen"][key]
        result["partial_history"] = True
    return result


def offline(paths, path, tags=(), task_id=None):
    src = read_file(path, 1024 * 1024)
    state = src.get("state", (src.get("error") or {}).get("state", src))
    if not isinstance(state, dict):
        raise GameError("invalid_state", "Missing state.")
    result = context(paths, state, tags=tags, task_id=task_id)
    result["state"].pop("guard", None)
    return {"offline": True, **result}
