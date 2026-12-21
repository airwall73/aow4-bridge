"""Single JSON result per call, including parse, transport, and verification errors."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

from . import GameError, __version__, game_log
from .arguments import grammar, parse, parser
from .commands import dispatch
from .control import ACTIONS, Controller
from .ocr import Frame, engine
from .paths import BUILD, EXE_HASH, Paths
from .session import Session
from .vision import View

PROTOCOL = "aow4/1"


def report(paths):
    session = Session.read(paths, required=False)
    data = {
        "os": sys.platform, "python": sys.version.split()[0], "version": __version__,
        "game": str(paths.exe), "game_found": paths.exe.is_file(), "tested_build": BUILD,
        "config": str(paths.config), "config_found": paths.config.is_file(),
        "save_directory_found": bool(paths.saves and paths.saves.is_dir()),
        "input": "isolated_window_messages", "capture": "game_client_only",
        "session": {"pid": session.pid, "restore_pending": session.data.get("restore_pending", False)},
    }
    if data["game_found"]:
        data["sha256"] = paths.fingerprint()
        data["tested_build_match"] = data["sha256"] == EXE_HASH
    try:
        import PIL
        from PIL import Image
        data["pillow"] = PIL.__version__
        data["pillow_compatible"] = hasattr(Image.Image, "get_flattened_data")
    except ImportError:
        data["pillow"] = None
    if os.name == "nt":
        from . import win32
        data["running_pids"] = win32.game_pids()
        data["session"]["running"] = session.is_live()
        if not data["session"]["running"] and session.pid:
            data["session"]["last_pid"] = session.pid
            data["session"]["pid"] = None
        if data["session"]["running"]:
            try:
                win = session.connect()
                data["session"].update({"client": win.size, "windowed": True,
                                        "desktop": win32.DESKTOP, "log": bool(session.log)})
            except GameError as exc:
                data["session"]["error"] = exc.payload()
        try:
            engine("zh-Hans-CN")
            data["ocr"] = "zh-Hans-CN"
        except (GameError, OSError) as exc:
            data["ocr_error"] = str(exc)
    data["ready"] = bool(data.get("ocr") and data.get("pillow_compatible") and data.get("tested_build_match")
                         and data["config_found"] and
                         (not data.get("running_pids") or data["session"].get("windowed")))
    return data


def screenshot(paths, image, name=None):
    if name is None:
        path = paths.local / "latest.png"
    else:
        path = Path(name).resolve()
        if path.suffix.lower() != ".png":
            raise GameError("usage", "Screenshots must use .png.")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", compress_level=2)
    return str(path)


def execute(args, paths):
    cmd = args.command
    if cmd == "schema":
        return {"version": __version__, "cli": grammar(parser()), "suggestions": ACTIONS}
    if cmd == "skills":
        from .skills import CATALOG
        if args.name and args.name not in CATALOG:
            raise GameError("unknown_skill", "Check skills for available operations.")
        found = {k: v for k, v in CATALOG.items() if (not args.name or k == args.name)
                 and (not args.screen or args.screen == v["entry"])}
        return {"offline": True, "skills": found}
    if cmd == "turn" and args.from_json is not None:
        from . import field
        return field.offline(paths, args.from_json, args.tags, args.task)
    if cmd == "task":
        from . import tasks
        if args.mode == "plan":
            return tasks.dry_run(args.plan)
        if args.mode == "status":
            return {"offline": True, "task": tasks.summary(tasks.load(paths, args.id))}
        if args.mode == "list":
            return {"offline": True, "tasks": tasks.recent(paths)}
    if cmd == "lessons":
        from . import lessons
        if args.mode == "learn":
            return {"offline": True, **lessons.learn(paths, args.file, replace=args.replace)}
        if args.mode == "history":
            items = lessons.history(paths, args.id)
        elif args.mode == "list":
            items = [{k: entry[k] for k in ("id", "name", "screens", "tags", "revision", "source")}
                     for entry in lessons.catalog(paths)]
        else:
            items = lessons.search(paths, args.screen, args.tags or (), args.text, args.limit)
        return {"offline": True, "count": len(items), "lessons": items}
    if cmd == "doctor":
        return report(paths)
    if cmd == "analyze":
        from PIL import Image
        with Image.open(args.file) as im:
            frame = Frame(im.convert("RGB"))
        result = {"offline": True, "state": View(frame).describe(args.full)}
        if args.probe:
            from .tooltip import tooltip
            x, y = args.probe
            if not (0 <= x < frame.w and 0 <= y < frame.h):
                raise GameError("out_of_bounds", "Point outside screenshot.", point=args.probe)
            result.update(at=args.probe, tooltip=tooltip(frame, args.probe))
        return result
    if cmd == "lookup":
        from .lookup import lookup
        return lookup(paths.game, args.term, args.limit, args.details)
    if os.name != "nt":
        raise GameError("windows_required", "Live controls require Windows.")
    if cmd == "capacity":
        from .capacity import capacity
        return capacity(args.samples, args.reserve)
    if args.image and Path(args.image).suffix.lower() != ".png":
        raise GameError("usage", "--image requires a PNG filename.")
    from . import win32
    with win32.command_lock():
        if cmd == "task" and args.mode == "abandon":
            return tasks.abandon(paths, args.id, args.note)
        session = Session.read(paths, required=cmd not in {"launch", "restore"})
        if cmd == "restore":
            return session.restore()
        if cmd == "history":
            return game_log.recent(session.log, args.limit, 0 if args.tactical else session.player,
                                   tactical=args.tactical)
        if cmd == "launch":
            win, created = session.launch(args.timeout, args.allow_unknown_build)
        else:
            win = session.connect()
        controller = Controller(session, win)
        result = {}
        try:
            if cmd == "screenshot":
                image = win.capture()
                return {"image": screenshot(paths, image, args.file or args.image), "size": image.size}
            controller.check(args.guard, args.if_turn, args.if_screen)
            if cmd == "close":
                if not args.discard:
                    controller.require("menu")
                controller._input()
                return session.close(win, args.timeout)
            if cmd == "launch":
                result.update({"created": created, "pid": session.pid, "desktop": win32.DESKTOP,
                               "windowed": True, "backup": session.data["backup"]})
                if created:
                    controller.reach("menu", "map", "event", timeout=args.timeout, stable=2)
                if "log" not in session.data and (log_file := session.log):
                    session.data["log"] = log_file.name
                    session.write()
            elif cmd == "turn":
                if args.refresh:
                    from .batch import brief
                    result.update(brief(controller))
            elif cmd == "task":
                if args.mode == "run":
                    result.update(tasks.begin(controller, args.plan, args.guard))
                else:
                    result.update(tasks.resume(controller, args.id, args.guard, args.ack, args.note))
            else:
                result.update(dispatch(controller, args))
            state = controller.describe(args.full or cmd in {"hover", "inspect"})
            from . import field
            warning = None
            if cmd in {"brief", "overview", "research", "city", "cities", "armies", "batch"} or (cmd == "turn" and args.refresh):
                try:
                    field.remember(session, state, result)
                except (OSError, GameError) as exc:
                    warning = str(exc)[:120]
            if cmd == "turn":
                result = field.context(paths, state, session, args.tags, args.task)
                if args.full:
                    result["state"] = state
            else:
                result["state"] = field.compact(state) if cmd == "task" and not args.full else state
            if warning:
                result["memory_warning"] = warning
            if controller.receipts:
                result["receipts"] = controller.receipts
            if args.shot or args.image:
                result["image"] = screenshot(paths, controller.view.f.image, args.image)
            return result
        except Exception as failure:
            # An action may already have happened when OCR or writing the PNG fails.
            # Preserve the receipts and the fact that inputs could have reached the game.
            if isinstance(failure, GameError):
                exc = failure
            elif isinstance(failure, (OSError, ImportError, ValueError)):
                exc = GameError("environment", str(failure))
            else:
                exc = GameError("unexpected", f"{type(failure).__name__}: {failure}")
            exc.details["input_sent"] = controller.sent
            if hasattr(controller, "advance_trace"):
                exc.details["trace"] = controller.advance_trace
                exc.details["advanced"] = sum(bool(x.get("advanced")) for x in controller.advance_trace)
            if controller.receipts:
                exc.details["receipts"] = controller.receipts
            if cmd == "launch":
                exc.details.update(created=created, pid=session.pid, desktop=win32.DESKTOP, windowed=True)
            try:
                if controller.sent:
                    controller.refresh()
                exc.details["state"] = controller.describe(args.full)
                if cmd in {"turn", "task"} and not args.full:
                    from .field import compact
                    exc.details["state"] = compact(exc.details["state"])
                if args.shot or args.image:
                    exc.details["image"] = screenshot(paths, controller.view.f.image, args.image)
            except Exception:
                # Reporting a second capture failure must not mask the original failure.
                pass
            raise exc


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    start = time.monotonic()
    result = {"protocol": PROTOCOL}
    args = None
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
        result["command"] = args.command
        result.update(execute(args, Paths.discover()))
        result["ok"] = True
        code = 0
    except GameError as exc:
        result.update(ok=False, error=exc.payload())
        code = 2 if exc.code == "usage" else 1
    except (OSError, ImportError, ValueError) as exc:
        result.update(ok=False, error={"code": "environment", "message": str(exc)})
        code = 1
    except Exception as exc:
        result.update(ok=False, error={"code": "unexpected", "message": f"{type(exc).__name__}: {exc}"})
        code = 1
    result["elapsed_ms"] = round(1000 * (time.monotonic() - start))
    print(json.dumps(result, ensure_ascii=False, indent=2 if args and args.pretty else None))
    return code
