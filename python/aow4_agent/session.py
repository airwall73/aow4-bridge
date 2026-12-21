"""One agent-owned, windowed game. Never attach to a user's ordinary session."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import time
import uuid

from . import GameError, game_log
from .paths import Paths, EXE_HASH, apply_window, replace, restore_window


@dataclass
class Session:
    paths: Paths
    data: dict

    @classmethod
    def read(cls, paths, required=True):
        if not paths.session.is_file():
            if not required:
                return cls(paths, {})
            raise GameError("no_session", "No agent session. Run launch, then observe.")
        data = json.loads(paths.session.read_text("utf-8"))
        if Path(data["exe"]).resolve() != paths.exe.resolve() or Path(data["config"]) != paths.config:
            raise GameError("different_install", "Session belongs to another installation or profile.")
        return cls(paths, data)

    def write(self):
        replace(self.paths.session, json.dumps(self.data, ensure_ascii=False, indent=2).encode())

    @property
    def pid(self):
        return self.data.get("pid")

    @property
    def player(self):
        return int(self.data.get("player", 1))

    @property
    def log(self):
        name = self.data.get("log")
        if name:
            file = self.paths.logs / Path(name).name
            if file.suffix == ".clg" and file.is_file():
                return file
            return None
        if not self.pid:
            return None
        return game_log.newest(self.paths.logs, self.data["started"])

    def is_live(self):
        from . import win32
        return bool(self.pid and not self.data.get("closed") and self.pid in win32.game_pids()
                    and win32.image_path(self.pid) == self.paths.exe.resolve())

    def connect(self, timeout=0):
        from . import win32
        if not self.pid or self.data.get("closed") or (not timeout and not self.is_live()):
            pending = bool(self.data.get("restore_pending"))
            raise GameError("no_game", "The agent game is not running.", restore_pending=pending,
                            input_sent=False, hint="restore or launch" if pending else "launch")
        deadline = time.monotonic() + timeout
        while True:
            try:
                return win32.Window(self.paths.exe, self.pid)
            except GameError as exc:
                if time.monotonic() >= deadline or exc.code not in {"no_game", "not_ready"}:
                    raise
                if not self.is_live():
                    raise GameError("exited", "The agent game exited. Run restore or launch.")
                time.sleep(.5)

    def launch(self, timeout=120, allow_unknown=False):
        from . import win32
        if self.is_live():
            return self.connect(timeout), False
        if win32.game_pids():
            raise GameError("other_game", "AoW4 is already running outside this session. No changes made.")
        if self.data.get("restore_pending"):
            self.restore()
        if not self.paths.exe.exists():
            raise GameError("game_missing", "Set AOW4_GAME_DIR to the folder containing AOW4.exe.")
        if not self.paths.config.exists():
            raise GameError("config", "Start the installed game once to create its video configuration.")
        fingerprint = self.paths.fingerprint()
        if fingerprint != EXE_HASH and not allow_unknown:
            raise GameError("different_build", "Untested build. Inspect doctor, then use launch --allow-unknown-build if intended.",
                            sha256=fingerprint)
        win32.prepare()
        tag = uuid.uuid4().hex[:12]
        def record(original, backup):
            self.data = {
                "id": tag, "exe": str(self.paths.exe), "config": str(self.paths.config),
                "started": time.time(), "pid": None, "original": original, "backup": backup,
                "restore_pending": True, "build_verified": fingerprint == EXE_HASH, "player": 1,
            }
            self.write()

        try:
            original, _ = apply_window(self.paths, tag, record)
        except GameError as exc:
            if exc.code == "config_changed":
                self.data["restore_pending"] = False
                self.write()
            raise
        try:
            self.data["pid"] = win32.start(self.paths.exe)
        except Exception:
            restore_window(self.paths, original)
            self.data["restore_pending"] = False
            self.write()
            raise
        self.write()
        return self.connect(timeout), True

    def restore(self):
        from . import win32
        if not self.data.get("restore_pending"):
            return {"restored": False, "pending": False}
        if win32.game_pids():
            raise GameError("running", "Video settings may be restored only after AoW4 exits.")
        changed = restore_window(self.paths, self.data["original"])
        self.data["restore_pending"] = False
        self.data["closed"] = time.time()
        self.write()
        return {"restored": changed, "pending": False}

    def close(self, window, timeout):
        from . import win32
        window.request_close()
        deadline = time.monotonic() + timeout
        # QueryFullProcessImageName can fail while a process is still in the OS
        # process snapshot. Wait for its PID to disappear before restoring settings.
        while self.pid in win32.game_pids():
            if time.monotonic() >= deadline:
                raise GameError("exit_pending", "Game has not exited. Inspect for a confirmation. Never force-killed.",
                                hint="observe, then restore after exit")
            time.sleep(.5)
        return {"closed": True, **self.restore()}
