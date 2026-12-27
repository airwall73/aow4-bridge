"""Read-only end-of-turn resource points for the local war room.

Call collect(Path("campaign")) from a long-lived process. Files are append-only
lean receipts. New calls parse just new receipts and retry incomplete writes.
The current turn remains provisional. Each point cites one local PNG by ID,
never a composite of several frames. No screenshots are decoded or exported.
"""
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import RLock
from typing import Optional

_FIELDS = ("gold", "gpt", "mana", "mpt", "imp", "ipt", "knowledge")
_STRATEGY = frozenset({
    "map", "army", "city", "cities", "armies", "heroes", "diplomacy",
    "construction", "recruitment", "trade_routes", "governance", "quests",
})
_LOCK = RLock()


def _number(value, lower, upper):
    return value if type(value) is int and lower <= value <= upper else None


def _resources(hud):
    hud = hud if isinstance(hud, dict) else {}
    values = []
    for key in ("gold", "mana", "imperium"):
        pair = hud.get(key)
        pair = pair if isinstance(pair, dict) else {}
        values.extend((_number(pair.get("stock"), 0, 999999),
                       _number(pair.get("income"), -9999, 9999)))
    values.append(_number(hud.get("knowledge"), 0, 99999))
    return tuple(values)


@dataclass(frozen=True)
class _Observation:
    kind: str
    turn: Optional[int] = None
    frame: Optional[str] = None
    values: tuple = ()


def _decode(record):
    if not isinstance(record, dict):
        return None
    argv, data = record.get("argv"), record.get("data")
    if not isinstance(argv, list) or not argv or not isinstance(data, dict):
        return None
    cmd = argv[0]
    if data.get("ok") is not True:
        # A load can report an unsaved-changes dialog, followed by a manual
        # confirmation. Only a subsequent verified rollback activates this hint.
        return _Observation("attempt") if cmd=="load" else None
    state = data.get("state")
    if not isinstance(state, dict):
        return None
    screen = state.get("screen")
    turn = _number(state.get("turn"), 1, 9999)
    pending = _number(state.get("pending_turn"), 1, 9999)
    if cmd=="load" and (not turn or screen not in _STRATEGY):
        return _Observation("attempt")
    if cmd=="end-turn" and pending and (turn is None or turn==pending):
        kind,turn = "boundary",pending
    elif turn and screen in _STRATEGY and pending is None:
        kind = "reload" if cmd=="load" else "sample"
    else:
        return None
    # Ignore all directories in the receipt. Only the run-local evidence path
    # is tested, even when the source was produced on another platform.
    match = re.search(r"(?:^|[\\/])lean-([0-9]{1,24})\.png\Z", str(data.get("image") or ""))
    frame = match[1] if match else None
    if not frame and kind!="reload":
        return None
    return _Observation(kind,turn,frame,_resources(state.get("resources")))


def _outlier(value, previous, index):
    """Reject strong OCR artifacts, not genuine purchases or negative income."""
    if value is None:
        return False
    votes = Counter(v for v in previous if v is not None)
    if not votes:
        return False
    # Use the most recent repeated value, not an early-turn stockpile.
    ref = next((v for v in reversed(previous) if v is not None and votes[v]>=2), None)
    if ref is None or ref==value:
        return False
    rate = index in (1,3,5,6)
    if rate and value>0 and ref >= 10*value and str(ref).startswith(str(value)):
        return True
    if votes[value]:
        return False
    return abs(value) > max(500 if rate else 2000, (abs(ref)+1)*(5 if rate else 10))


def _pick(turn, samples, boundary, folder):
    """Prefer the last supported stock change. Never interpolate a missing field."""
    def exists(item):
        return item.frame and (folder / ("lean-"+item.frame+".png")).is_file()

    ordered = list(samples)
    # A pending end-turn battle can provide a clearer duplicate HUD. It may
    # corroborate a missing/damaged income only, never override later stocks.
    for i in range(len(ordered)-1,-1,-1):
        item = ordered[i]
        if not exists(item):
            continue
        history = ordered[max(0,i-10):i]
        cols = [[s.values[k] for s in history] for k in range(len(_FIELDS))]
        clean = tuple(None if _outlier(v,cols[k],k) else v for k,v in enumerate(item.values))
        coverage = sum(v is not None for v in clean)
        if coverage < 4 and any(sum(v is not None for v in s.values)>=4 and exists(s)
                                for s in history):
            continue
        candidate = item
        if coverage < len(_FIELDS):
            if (boundary and coverage>=5 and exists(boundary)
                    and all(clean[k] is not None for k in (0,2,4))
                    and all(v==w if v is not None else w is not None and cols[k].count(w)>=2
                            for k,(v,w) in enumerate(zip(clean,boundary.values)))):
                candidate,clean = boundary,boundary.values
            else:
                for prior in reversed(history):
                    if (all(v==w if v is not None else w is None or cols[k].count(w)>=2
                            for k,(v,w) in enumerate(zip(clean,prior.values)))
                            and sum(w is not None for w in prior.values)>coverage
                            and not any(_outlier(w,cols[k],k) for k,w in enumerate(prior.values))
                            and exists(prior)):
                        candidate,clean = prior,prior.values
                        break
        return {"turn":turn,**dict(zip(_FIELDS,clean)),"frame":candidate.frame}
    return None


@dataclass
class _Branch:
    turns: dict = field(default_factory=dict)
    boundaries: dict = field(default_factory=dict)
    loading: bool = False
    jump: Optional[_Observation] = None

    def add(self, item):
        t = item.turn
        current = max(self.turns,default=0)
        if item.kind=="attempt":
            self.loading = True
            return
        if item.kind=="boundary":
            if t==current:
                self.boundaries.setdefault(t,item)
            return
        if item.kind=="reload" or (self.loading and t<current):
            # Erase the discarded branch including earlier samples of the
            # loaded turn. T57 is a same-turn reload, so a decrease alone
            # would incorrectly retain the old end-of-turn samples.
            for old in [k for k in self.turns if k>=t]:
                del self.turns[old]
                self.boundaries.pop(old,None)
            self.jump = None
        elif t<current:
            return
        elif current and t>current+1:
            # One spurious turn digit cannot discard later, lower real turns.
            if not self.jump or self.jump.turn!=t or self.jump.frame==item.frame:
                self.jump = item
                return
            self.turns[t] = [self.jump]
        self.loading = False
        self.jump = None
        if not item.frame:
            return
        bucket = self.turns.setdefault(t,[])
        if not bucket or bucket[-1].frame!=item.frame:
            bucket.append(item)
        self.boundaries.pop(t,None)

    def points(self, folder):
        return [_point for t in sorted(self.turns)
                if (_point:=_pick(t,self.turns[t],self.boundaries.get(t),folder)) is not None]


def _stamp(folder):
    try:
        return folder.stat().st_mtime_ns
    except OSError:
        return None


def _names(folder):
    from os import scandir
    with scandir(folder) as files:
        return {f.name for f in files if re.fullmatch(r"[0-9]{1,24}\.json",f.name) and f.is_file()}


def _order(name):
    return int(name[:-5])


def _read(path):
    return _decode(json.loads(path.read_bytes()))


class _History:
    def __init__(self, run):
        self.log = run / "game" / "lean-log"
        self.frames = run / "game" / "frames"
        self.stamp = None
        self.known = set()
        self.records = {}
        self.incomplete = set()
        self.latest = -1
        self.branch = _Branch()
        self.output = []

    def collect(self):
        stamp = (_stamp(self.log),_stamp(self.frames))
        if None in stamp:
            self.stamp = None
            return []
        if self.stamp==stamp and not self.incomplete:
            return [row.copy() for row in self.output]
        if self.stamp is None or self.stamp[0]!=stamp[0] or self.incomplete:
            if self.stamp is not None and self.stamp[0]==stamp[0]:
                removed,added = set(),sorted(self.incomplete,key=_order)
            else:
                try:
                    names = _names(self.log)
                except OSError:
                    return []
                removed = self.known-names
                added = sorted(names-self.known,key=_order)
            replay = bool(removed or (added and _order(added[0])<self.latest))
            for name in removed:
                self.records.pop(name,None)
            self.known.difference_update(removed)
            self.incomplete.clear()
            for name in added:
                try:
                    item = _read(self.log / name)
                except (OSError,ValueError):
                    # The writer may not have closed its last JSON yet.
                    self.incomplete.add(name)
                    continue
                self.known.add(name)
                self.latest = max(self.latest,_order(name))
                if item is not None:
                    self.records[name] = item
                    if not replay:
                        self.branch.add(item)
            if replay:
                # Rare deletion or out-of-order completion. Reuse the compact
                # in-memory records rather than rereading the whole directory.
                self.branch = _Branch()
                self.latest = max(map(_order,self.known),default=-1)
                for name in sorted(self.records,key=_order):
                    self.branch.add(self.records[name])
        self.output = self.branch.points(self.frames)
        self.stamp = stamp
        return [row.copy() for row in self.output]


@lru_cache(maxsize=4)
def _history(run):
    return _History(run)


def collect(run: Path) -> list[dict]:
    """Return turn-ordered resource points with a verified, bare frame ID.

    The input is the run folder containing game/lean-log and game/frames.
    Keep the process alive to reuse its cache. The current turn can change.
    Logs are assumed immutable once written, as with ordinary lean receipts.
    """
    with _LOCK:
        return _history(Path(run).resolve()).collect()
