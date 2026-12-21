"""Read only allowlisted activity from the game's own .clg. No raw log text leaves here."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import time

# A running AoW4 preallocates chunks of its log. st_size alone misses fast actions.
ACTION = re.compile(rb"ACTIONExecuting Action \(PlayerID: (-?\d+) / ID (\d+) / Channel:\d+\): (T[A-Za-z0-9_]{1,120}Action)\b")
NOTIFY = re.compile(rb'__TELEMETRY__\{\s*"name": "([A-Za-z0-9_]{1,96})"')
SIGNALS = {
    "OpenTitle", "CloseTitle", "OpenLoadingScreen", "OpenStrategic", "CloseStrategic",
    "OpenEvent", "CloseEvent", "OnNewTurn", "Round", "SimulationStarted", "OnTacticalCombatDone",
    "OpenTactical", "CloseTactical", "UpdateProductionQueue", "OnSkillUnlocked", "OnPopulationGrown",
    "OpenTopbarMenu", "OpenHeroPanel", "CloseHeroPanel", "OpenDiplomacyScreen", "OpenUnitPanel",
    "ShowCombatInProgress", "HideCombatInProgress", "Started", "OpenSpecialOperationLaunchScreen",
}


@dataclass(frozen=True)
class Cursor:
    file: Path | None
    offset: int


def newest(folder, since=0):
    if not folder.is_dir():
        return None
    files = (p for p in folder.glob("Game*.clg") if p.stat().st_mtime >= since - 2)
    return max(files, key=lambda p: p.stat().st_mtime_ns, default=None)


def tail(path, limit=1024 * 1024):
    if not path:
        return 0, b""
    with path.open("rb") as f:
        start = max(0, f.seek(0, 2) - limit)
        f.seek(start)
        return start, f.read().rstrip(b"\0")


def mark(path):
    start, data = tail(path, 256 * 1024)
    return Cursor(path, start + len(data))


def records(data, player=1):
    return [
        {"id": int(m[2]), "action": m[3].decode()}
        for m in ACTION.finditer(data) if int(m[1]) == player
    ]


def since(cursor, player=1):
    if not cursor.file:
        return []
    with cursor.file.open("rb") as f:
        f.seek(cursor.offset)
        return records(f.read(8 * 1024 * 1024), player)


def wait_action(cursor, names, timeout, player=1):
    if not cursor.file:
        return None
    deadline = time.monotonic() + timeout
    while True:
        for row in since(cursor, player):
            if row["action"] in names:
                return row
        if time.monotonic() >= deadline:
            return None
        time.sleep(.15)


def is_tactical(action):
    if action.startswith("TTacticalCombat"):
        return False  # The strategic layer reports entry into and resolution of a battle.
    return action.startswith(("TTactical", "TUnit"))


def recent(path, count, player=1, tactical=False):
    _, data = tail(path, 4 * 1024 * 1024)
    signals = [m[1].decode() for m in NOTIFY.finditer(data) if m[1].decode() in SIGNALS]
    actions = [r for r in records(data, player) if is_tactical(r["action"]) == tactical]
    return {"available": bool(path), "player": player, "actions": actions[-count:],
            "scope": "tactical" if tactical else "strategic", "signals": signals[-count:]}
