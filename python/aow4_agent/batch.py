"""Bounded, single-session queries and orders. No shell, files or automatic retries."""
from __future__ import annotations

import shlex
import time

from . import GameError
from .control import DECISIONS
from .vision import CITY, MAP

ALLOWED = frozenset("""
    observe actions state brief overview research open cities armies army city probe find inspect
    back event contact spell empire ack combat tome tactical
""".split())
MAX_STEPS = 12
READ = {"find", "observe", "actions", "state", "probe", "inspect"}
INTERRUPT = DECISIONS | {"confirm_turn", "tactical_confirm", "unsaved", "game_over", "loading", "unknown"}


def plan(steps):
    """Parse and validate the entire plan before the command lock or first input."""
    from .arguments import parse

    if not 1 <= len(steps) <= MAX_STEPS:
        raise GameError("usage", f"Expected 1 to {MAX_STEPS} --step arguments.")
    parsed = []
    for index, line in enumerate(steps, 1):
        try:
            words = shlex.split(line)
        except ValueError as exc:
            raise GameError("usage", str(exc), step=index) from exc
        if (not words or words[0] not in ALLOWED or
                any(w in ("--h", "--he", "--hel", "--help", "--version") or w.startswith("-h")
                    for w in words)):
            raise GameError("usage", "Unsupported batch step.", step=index, allowed=sorted(ALLOWED))
        try:
            sub = parse(words)
        except GameError as exc:
            exc.details["step"] = index
            raise
        if sub.image is not None or sub.shot or sub.pretty or sub.json or sub.full:
            raise GameError("usage", "Pass output options to batch itself.", step=index)
        if sub.command == "open" and sub.panel in {"save", "load"}:
            raise GameError("usage", "Use individual commands for save and load.", step=index)
        if sub.command == "tactical" and sub.mode == "wait":
            raise GameError("usage", "Use tactical wait separately and inspect the next decision.", step=index)
        if sub.command == "back" and not sub.if_screen:
            raise GameError("usage", "Guard back with --if-screen in a batch.", step=index)
        parsed.append(sub)
    return parsed


def ensure_idle(c):
    if c.session.data.get("pending_turn") is not None:
        raise GameError("pending_turn", "Finish the submitted turn with wait-turn first.")


def brief(c, fast=True):
    """All data comes from visible panels of the current turn."""
    ensure_idle(c)
    c.require("map")
    initial = c.view.turn
    if initial is None:
        raise GameError("unreadable_turn", "Cannot check that these reports cover the same turn.")
    setting = c.fast_panels
    c.fast_panels = fast
    try:
        research = c.research_info()
        c.check(turn=initial, screen="map")
        result = c.overview()
        c.check(turn=initial, screen="map")
        return {**result, "turn": initial, "resources": c.view.hud, "research": research}
    finally:
        c.fast_panels = setting


def run(c, steps, dispatch, fast=True):
    from .commands import point

    ensure_idle(c)
    # Catch even a late invalid coordinate before the first mutation.
    for i, step in enumerate(steps, 1):
        if hasattr(step, "x"):
            try:
                point(step, c.window.size)
            except GameError as exc:
                exc.details.update(step=i, completed=[])
                raise
    trace = []
    initial = c.view.turn
    previous_speed = c.fast_panels
    c.fast_panels = fast
    try:
        for i, step in enumerate(steps, 1):
            start = time.monotonic()
            ensure_idle(c)
            c.check(step.guard, step.if_turn, step.if_screen)
            scene = c.view.scene
            if initial is not None and scene in MAP:
                c.check(turn=initial, screen=scene)
            if scene in INTERRUPT and step.command not in READ:
                if scene in {"unknown", "loading", "game_over"} or step.if_screen != scene:
                    raise GameError("interrupted", "Inspect the decision before continuing.", screen=scene)
            receipts = len(c.receipts)
            result = dispatch(c, step)
            current = c.view
            if step.command == "back" and not result["changed_screen"]:
                raise GameError("unchanged_screen", "Back did not leave the original panel.", screen=scene)
            if current.scene in MAP and initial is not None:
                # The map may fade in before the turn counter. Refresh only,
                # never re-dispatch the step that brought us here.
                c.check(turn=initial, screen=current.scene)
                current = c.view
            row = {"step": i, "command": step.command, "screen": current.scene,
                   "turn": current.turn, "result": result}
            if getattr(step, "mode", None):
                row["mode"] = step.mode
            snapshot = None
            if step.command in {"state", "actions", "observe"}:
                # Only the final state guard is valid for the next invocation.
                snapshot = c.describe()
                snapshot.pop("guard", None)
                row["result"] = {"state": snapshot}
            elif step.command not in {"probe", "inspect", "find"} and current.choices:
                row["choices"] = current.choices
            # Read only the fields included in this intermediate row. The
            # public describe() and the final decision guard remain complete.
            if current.scene == "army":
                row["army"] = current.army
            elif current.scene in CITY:
                row["city"] = current.city
            elif current.scene == "tactical":
                row["tactical"] = current.tactical
            elif current.scene in {"battle", "battle_result"}:
                if snapshot is not None and current is c.view and "battle" in snapshot:
                    row["battle"] = snapshot["battle"]
                else:
                    from .battle import battle_details
                    row["battle"] = battle_details(current.f, current.scene == "battle_result")
            if len(c.receipts) > receipts:
                row["receipts"] = c.receipts[receipts:]
            row["elapsed_ms"] = round(1000*(time.monotonic()-start))
            trace.append(row)
        return {"steps": trace}
    except Exception as failure:
        if isinstance(failure, GameError):
            failure.details.update(step=i, completed=trace)
            raise
        raise GameError("batch_failed", str(failure), step=i, completed=trace) from failure
    finally:
        c.fast_panels = previous_speed
