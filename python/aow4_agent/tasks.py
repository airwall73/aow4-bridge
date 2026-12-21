"""Local plans with explicit dependencies, one writer and durable order boundaries."""
from __future__ import annotations

import hashlib
import json
import re
import time

from . import GameError, batch, field, skills
from .paths import replace

MAX_STEPS = 12
ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
PROTOCOL = 1


def valid_id(v):
    return isinstance(v, str) and ID.fullmatch(v)


def require(ok, message):
    if not ok:
        raise GameError("invalid_plan", message)


def validate(plan):
    require(isinstance(plan, dict) and set(plan) in ({"version", "id", "goal", "turn", "steps"},
                                                   {"version", "id", "goal", "steps"}), "Invalid plan fields.")
    require(type(plan["version"]) is int and plan["version"] == PROTOCOL, "Unsupported plan version.")
    require(valid_id(plan["id"]), "Use a lowercase identifier starting with a letter.")
    goal = plan["goal"]
    require(isinstance(goal, str) and 1 <= len(goal.strip()) <= 200 and goal.isprintable(), "Invalid goal.")
    steps = plan["steps"]
    require(type(steps) is list and 1 <= len(steps) <= MAX_STEPS, "Expected 1..12 steps.")
    pending, ordered = {}, []
    seen = set()
    for step in steps:
        require(isinstance(step, dict) and {"id", "skill"} <= set(step) <= {"id", "skill", "args", "requires"},
                "Invalid step fields.")
        key, skill = step["id"], step["skill"]
        require(valid_id(key) and key not in pending, "Invalid or duplicate step ID.")
        require(isinstance(skill, str) and skill in skills.CATALOG, "Unknown skill.")
        meta = skills.CATALOG[skill]
        require(not meta["standalone"] or len(steps) == 1, "This skill must be a standalone decision.")
        if meta["entry"] in ("map", "army"):
            require(type(plan.get("turn")) is int and 1 <= plan["turn"] <= 9999, "Expected strategic turn.")
        else:
            require("turn" not in plan, "This screen has no strategic turn. Omit turn and supply a live guard.")
        args = step.get("args", {})
        skills.validate_args(skill, args)
        deps = step.get("requires", [])
        require(isinstance(deps, list) and all(valid_id(d) for d in deps) and len(deps) == len(set(deps)),
                "Invalid dependency list.")
        if meta["order"]:
            slot = (skill, (args.get("city") or "").strip())
            require(slot not in seen, "Only one operation per city queue or research slot.")
            seen.add(slot)
        pending[key] = step
    require(all(dep in pending for s in steps for dep in s.get("requires", [])), "Unknown dependency.")
    while pending:
        ready = next((k for k, s in pending.items()
                      if all(d not in pending for d in s.get("requires", []))), None)
        require(ready, "Cyclic dependencies.")
        ordered.append(pending.pop(ready))
    return ordered


def dry_run(plan):
    order = validate(plan)
    return {"offline": True, "id": plan["id"], "goal": plan["goal"], "turn": plan.get("turn"),
            "guard_required": any(skills.CATALOG[s["skill"]]["order"] for s in order),
            "sequence": [{**s, **{k: skills.CATALOG[s["skill"]][k] for k in ("entry", "order", "verify")}}
                         for s in order]}


def file(paths, task_id):
    require(valid_id(task_id), "Invalid task identifier.")
    folder = paths.local / "tasks"
    target = folder / ("run-" + task_id + ".json")
    require(not folder.is_symlink() and not target.is_symlink()
            and target.resolve().is_relative_to(paths.local.resolve()), "Unexpected task path.")
    return target


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(paths, run):
    target = file(paths, run["plan"]["id"])
    target.parent.mkdir(parents=True, exist_ok=True)
    run["updated"] = round(time.time(), 3)
    raw = json.dumps(run, ensure_ascii=False, indent=2).encode()
    if len(raw) > 240 * 1024:
        raise GameError("checkpoint_full", "Task checkpoint exceeds limit.")
    replace(target, raw)


def load(paths, task_id):
    path = file(paths, task_id)
    if not path.exists():
        raise GameError("no_task", "No checkpoint for this task.", id=task_id)
    run = field.read_file(path)
    try:
        plan = run["plan"]
        order = [s["id"] for s in validate(plan)]
        done = run["done"]
        require(run["protocol"] == PROTOCOL and plan["id"] == task_id and digest(plan) == run["digest"]
                and type(done) is list and len(done) <= len(order)
                and [x["id"] for x in done] == order[:len(done)], "Changed plan or invalid progress.")
        require(run["phase"] in {"ready", "checking", "inflight", "blocked", "uncertain",
                                 "review", "complete", "reviewed", "abandoned"}
                and isinstance(run["world"], str), "Invalid checkpoint fields.")
        active = run.get("active")
        if run["phase"] in {"checking", "inflight", "blocked", "uncertain", "review"}:
            require(len(done) < len(order) and order[len(done)] == active, "Current step is inconsistent.")
        if run["phase"] == "complete":
            require(len(order) == len(done), "Unfinished task.")
    except (KeyError, TypeError, IndexError) as exc:
        raise GameError("invalid_plan", "Damaged checkpoint. Inspect before acting.") from exc
    return run


def summary(run, short=False):
    plan, done, phase = run["plan"], run["done"], run["phase"]
    order = validate(plan)
    todo = order[len(done):]
    result = {"id": plan["id"], "goal": plan["goal"], "turn": plan.get("turn"), "phase": phase,
              "completed": [x["id"] for x in done], "total": len(order), "updated": run.get("updated"),
              "next": todo[0] if todo and phase not in ("reviewed", "abandoned") else None}
    if run.get("blocker"):
        result["blocker"] = run["blocker"]
    if run.get("note"):
        result["note"] = run["note"]
    if phase in ("inflight", "uncertain"):
        result["retry_order"] = False
        result["hint"] = "Observe the outcome. Resume checks evidence only. Abandon if a new plan is needed."
    elif phase == "review":
        result["hint"] = "Inspect the decision. Resume with --ack STEP --note EVIDENCE and a fresh guard."
    elif phase in ("checking", "blocked", "ready"):
        result["hint"] = "Resolve the interruption, check the required starting screen and resume with --guard."
    if not short:
        result.update(world=run["world"], evidence=done, pending=[s["id"] for s in todo])
        if run.get("intent"):
            result["intent"] = run["intent"]
        if run.get("interruptions"):
            result["interruptions"] = run["interruptions"][-4:]
    return result


def recent(paths):
    folder = paths.local / "tasks"
    items = sorted(folder.glob("run-*.json"), key=lambda x: x.stat().st_mtime_ns, reverse=True)[:12]
    results = []
    for p in items:
        key = p.stem[4:]
        try:
            results.append(summary(load(paths, key), short=True))
        except GameError as exc:
            results.append({"id": key, "error": exc.code})
    return results


def abandon(paths, task_id, note):
    check_note(note)
    run = load(paths, task_id)
    if run["phase"] in ("complete", "abandoned", "reviewed"):
        raise GameError("task_closed", "Task is already closed.")
    run.update(phase="abandoned", note=note)
    save(paths, run)
    return {"task": summary(run), "game_input": False}


def check_note(note):
    require(isinstance(note, str) and note.strip() and len(note) <= 240 and note.isprintable(),
            "A short, explicit human or agent observation is required.")


def begin(c, plan, guard=None):
    order = validate(plan)
    if file(c.session.paths, plan["id"]).exists():
        raise GameError("task_exists", "Use task status, then resume. Run IDs cannot be reused.")
    if any(skills.CATALOG[s["skill"]]["order"] for s in order) and not guard:
        raise GameError("guard_required", "Plans with orders require a current --guard.")
    batch.ensure_idle(c)
    c.check(guard, plan.get("turn"), skills.CATALOG[order[0]["skill"]]["entry"])
    run = {"protocol": PROTOCOL, "world": field.world(c.session), "digest": digest(plan),
           "plan": plan, "done": [], "phase": "ready", "interruptions": []}
    save(c.session.paths, run)
    return run_steps(c, run)


def resume(c, task_id, guard, ack=None, note=None):
    if not guard:
        raise GameError("guard_required", "Use turn or observe first. Resume requires a fresh guard.")
    run = load(c.session.paths, task_id)
    if run["world"] != field.world(c.session):
        raise GameError("wrong_world", "Session or game changed. Create a new plan after observing.")
    if run["phase"] in ("complete", "abandoned", "reviewed"):
        raise GameError("task_closed", "Nothing will be repeated.", task=summary(run, short=True))
    batch.ensure_idle(c)
    c.check(guard)
    plan = run["plan"]
    order = validate(plan)
    if run["phase"] == "review":
        check_note(note)
        s = order[len(run["done"])]
        require(ack == s["id"], "Acknowledge the exact step that requested review.")
        c.check(turn=plan.get("turn"), screen=skills.CATALOG[s["skill"]]["entry"])
        if s["skill"] == "move-order":
            run.update(phase="reviewed", note=note)
            save(c.session.paths, run)
            return {"task": summary(run)}
        require(s["skill"] == "review", "Only a review checkpoint accepts an acknowledgment.")
        finish(c, run, s, {"verification": "reviewed", "note": note}, [], 0)
    elif ack is not None or note is not None:
        raise GameError("not_review", "Evidence cannot override an unconfirmed game order.")
    return run_steps(c, run)


def finish(c, run, step, result, receipts, elapsed):
    row = {"id": step["id"], "skill": step["skill"], "result": result, "receipts": receipts,
           "elapsed_ms": round(elapsed * 1000), "screen": c.view.scene}
    if run.get("intent"):
        row["order"] = {k: run["intent"].get(k) for k in ("input_sent", "receipt_seen")}
    run["done"].append(row)
    for key in ("intent", "active", "blocker"):
        run.pop(key, None)
    run["phase"] = "ready"
    save(c.session.paths, run)


def run_steps(c, run):
    order = validate(run["plan"])
    turn = run["plan"].get("turn")
    paths = c.session.paths
    previous_speed, previous_hook = c.fast_panels, c.before_order
    previous_evidence = getattr(c, "order_evidence", None)
    c.fast_panels = True
    try:
        for s in order[len(run["done"]):]:
            started = time.monotonic()
            offset = len(c.receipts)
            verify = run["phase"] in {"uncertain", "inflight"}
            if not verify:
                run.update(phase="checking", active=s["id"])
                save(paths, run)
            def checkpoint():
                if verify or run["phase"] != "checking" or not skills.CATALOG[s["skill"]]["order"]:
                    raise GameError("replay_blocked", "No second order may be issued.")
                run.update(phase="inflight", intent={"step": s["id"], "screen": c.view.scene,
                           "revision": c.session.data.get("revision", 0), "time": round(time.time(), 3),
                           "input_sent": None, "receipt_seen": False})
                if s["skill"] in ("queue-unit", "queue-building"):
                    run["intent"]["gold_before"] = skills.stock(c, "gold")
                save(paths, run)  # If the process stops now, resume must only verify.

            def evidence(kind):
                if run["phase"] != "inflight" or verify:
                    return
                intent = run["intent"]
                if kind == "input" and not intent["input_sent"]:
                    intent["input_sent"] = True
                elif kind == "receipt":
                    intent.update(input_sent=True, receipt_seen=True, receipts=c.receipts[offset:])
                else:
                    return
                save(paths, run)

            c.before_order, c.order_evidence = checkpoint, evidence
            try:
                batch.ensure_idle(c)
                # A new frame is mandatory between steps. Earlier cached views cannot authorize orders.
                if run["done"] or verify:
                    c.refresh()
                meta = skills.CATALOG[s["skill"]]
                if not (verify and meta["standalone"]):
                    c.check(turn=turn, screen=meta["entry"])
                if s["skill"] == "review":
                    run.update(phase="review", blocker={"code": "review", "question": s["args"]["question"]})
                    save(paths, run)
                    return {"task": summary(run)}
                result = skills.execute(c, s, turn, verify_only=verify)
                receipts = c.receipts[offset:]
                if verify:
                    result["reconciled"] = True
                    intent = run.get("intent", {})
                    receipts = intent.get("receipts", []) + receipts
                    if s["skill"] in ("queue-unit", "queue-building"):
                        before = intent.get("gold_before")
                        now = skills.stock(c, "gold")
                        if (type(before) is not int or not 0 <= before-now <= s["args"]["max_gold"]
                                or now < s["args"]["reserve"]):
                            raise GameError("price_changed", "Check the budget before making a new plan.",
                                            before=before, now=now)
                        result["observed_gold_delta"] = now - before
                if run.get("intent") and receipts:
                    run["intent"].update(input_sent=True, receipt_seen=True, receipts=receipts)
                if s["skill"] == "move-order":
                    run.update(phase="review", blocker={"code": "verify_destination", **result})
                    run["intent"]["receipts"] = receipts
                    save(paths, run)
                    return {"task": summary(run)}
                if not meta["standalone"]:
                    c.check(turn=turn, screen="map")
            except Exception as exc:
                error = exc if isinstance(exc, GameError) else GameError("task_error", str(exc)[:200])
                pending = verify or run["phase"] == "inflight"
                if pending:
                    intent = run.setdefault("intent", {})
                    if c.receipts[offset:]:
                        intent.update(input_sent=True, receipt_seen=True, receipts=c.receipts[offset:])
                    else:
                        intent.setdefault("receipts", [])
                reason = {"step": s["id"], "code": error.code, "message": str(error)[:220],
                          "order_may_have_run": pending}
                if error.details.get("seen"):
                    reason["seen"] = error.details["seen"][-4:]
                try:
                    reason["screen"] = c.view.scene
                except Exception:
                    pass
                run.update(phase="uncertain" if pending else "blocked", blocker=reason)
                run["interruptions"] = (run["interruptions"] + [reason])[-6:]
                save(paths, run)
                raise GameError("task_interrupted", "Inspect the interruption before resuming.",
                                task=summary(run), cause=error.payload()) from exc
            finish(c, run, s, result, receipts, time.monotonic()-started)
        run["phase"] = "complete"
        save(paths, run)
        return {"task": summary(run)}
    finally:
        c.before_order, c.fast_panels = previous_hook, previous_speed
        c.order_evidence = previous_evidence
