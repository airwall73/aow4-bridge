"""Bounded turn runner. Decisions remain with the caller unless a policy is selected."""
from __future__ import annotations

from .control import DECISIONS
from .vision import MAP, research_badge


def advance(c, turns, timeout, research_first=False, event=None, auto_combat=False,
            greet=False, ack=False, tome_current=False):
    trace = []
    c.advance_trace = trace
    advanced = 0
    # Include non-turn actions in the bound. Never retry unknown or ambiguous screens.
    limit = 8*turns + 8

    def stop(reason):
        return {"reason": reason, "advanced": advanced, "target": turns, "trace": trace}

    for _ in range(limit):
        scene = c.view.scene
        if advanced >= turns:
            return stop("target")
        if scene == "event":
            if event is None or not 1 <= event <= len(c.view.choices):
                return stop("event")
            if c.view.choices[event-1].get("dimmed"):
                return stop("event_dimmed")
            trace.append({"event": c.event(str(event))["selected"]["name"]})
            continue
        if scene == "notice" and ack and any(i["name"] in {"好", "关闭"} for i in c.view.choices):
            trace.append({"notice": c.ack()["selected"]["name"]})
            continue
        if scene == "tome" and tome_current:
            trace.append({"tome": c.tome()["selected"]})
            continue
        if scene == "contact" and greet:
            trace.append({"contact": c.contact("leave")["selected"]["name"]})
            continue
        if scene in {"battle", "battle_result"} and auto_combat:
            trace.append(c.combat("auto" if scene == "battle" else "accept"))
            continue
        if scene in DECISIONS:
            return stop(scene)
        pending = c.session.data.get("pending_turn")
        if pending is not None:
            result = c.wait_turn(pending, timeout)
        elif scene == "research" or (scene in MAP and not research_badge(c.view.f)):
            if not research_first:
                return stop("research")
            info = c.research("1", auto=True)
            if "interrupted" in info:
                trace.append(info)
                continue
            if info.get("tome_required"):
                if tome_current:
                    continue
                return stop("tome")
            if not info.get("changed"):
                return stop("research_unchanged")
            trace.append({"research": info["selected"]["name"]})
            continue
        elif scene in MAP:
            result = c.end_turn(timeout)
        else:
            return stop(scene)
        trace.append(result)
        if result["advanced"]:
            advanced += 1
        elif c.view.scene not in DECISIONS:
            return stop("blocked")
    return stop("action_limit")
