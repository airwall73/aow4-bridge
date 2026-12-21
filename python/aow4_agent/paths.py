"""Portable paths and reversible launch settings. No game data is distributed."""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import GameError

BUILD = "1.017.005.127936"
EXE_HASH = "3807bd73f3ede3181863e0bc91a84feeb2c9a2fe91aa8fd5bd43d55ed62b5d46"
DEFAULT_GAME = Path(r"D:\steam\steamapps\common\Age of Wonders 4")
ROOT = Path(__file__).resolve().parents[2]


def documents():
    if os.name == "nt":
        import ctypes as ct
        buf = ct.create_unicode_buffer(32768)
        if ct.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
            return Path(buf.value)
    return Path.home() / "Documents"


@dataclass(frozen=True)
class Paths:
    game: Path
    user: Path
    local: Path
    saves: Path | None

    @classmethod
    def discover(cls):
        game = Path(os.getenv("AOW4_GAME_DIR", DEFAULT_GAME)).resolve()
        user = Path(os.getenv("AOW4_DATA_DIR", documents() / "Paradox Interactive" / "Age of Wonders 4"))
        local = Path(os.getenv("AOW4_AGENT_DIR", ROOT / ".aow4")).resolve()
        explicit = os.getenv("AOW4_SAVE_DIR")
        saves = None
        if explicit:
            saves = Path(explicit)
        elif len(game.parents) >= 3:
            profiles = list((game.parents[2] / "userdata").glob("*/1669000/remote/Save"))
            if len(profiles) == 1:
                saves = profiles[0]
        return cls(game, user.resolve(), local, saves.resolve() if saves is not None else None)

    @property
    def exe(self):
        return self.game / "AOW4.exe"

    @property
    def config(self):
        return self.user / "Config" / "PlatformSettings0.cfg"

    @property
    def session(self):
        return self.local / "session.json"

    @property
    def logs(self):
        return self.user / "Logs"

    def fingerprint(self):
        with self.exe.open("rb") as fh:
            return hashlib.file_digest(fh, "sha256").hexdigest()

    def save_files(self):
        if not self.saves or not self.saves.is_dir():
            raise GameError("save_dir", "Set AOW4_SAVE_DIR to the active user's remote/Save directory.")
        return {f: (f.stat().st_mtime_ns, f.stat().st_size)
                for f in self.saves.glob("*/*") if f.is_file() and f.name != "metadata.blob"}


WINDOW = {
    "WindowMode": "0", "WindowedScreenMaximized": "false",
    "WindowedScreenW": "1920", "WindowedScreenH": "1280",
    "WindowedScreenX": "32", "WindowedScreenY": "48",
}


def video_data(data: bytes, changes: dict[str, str]):
    """Preserve CRLF, BOM, unrelated and unknown settings, even on restore."""
    original = {}
    for key, value in changes.items():
        if key not in WINDOW or not re.fullmatch(r"-?\d+|true|false", value):
            raise GameError("config", "Invalid video setting", key=key)
        pattern = re.compile(rb"(?m)^(Video\." + key.encode() + rb"=)([^\r\n]*)")
        matches = list(pattern.finditer(data))
        if len(matches) != 1:
            raise GameError("config", f"Expected one Video.{key} setting. Start AoW4 normally once.")
        original[key] = matches[0].group(2).decode("ascii")
        data = pattern.sub(lambda m: m.group(1) + value.encode(), data)
    return data, original


def replace(path, data):
    # Keep the previous file valid until the whole replacement is available.
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with temp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def apply_window(paths, tag, before_change=None):
    before = paths.config.read_bytes()
    updated, original = video_data(before, WINDOW)
    folder = paths.local / "backups"
    folder.mkdir(exist_ok=True, parents=True)
    backup = folder / f"{tag}.cfg"
    with backup.open("xb") as dest:
        dest.write(before)
        dest.flush()
        os.fsync(dest.fileno())
    if before_change:
        before_change(original, str(backup))
    if updated != before:
        if paths.config.read_bytes() != before:
            raise GameError("config_changed", "Video configuration changed during launch.")
        replace(paths.config, updated)
    return original, str(backup)


def restore_window(paths, original):
    """Only restore the six launch keys, never replace settings or saves wholesale."""
    if set(original) != set(WINDOW):
        raise GameError("config", "The launch backup is incomplete.")
    before = paths.config.read_bytes()
    updated, _ = video_data(before, original)
    if before != updated:
        replace(paths.config, updated)
    return before != updated
