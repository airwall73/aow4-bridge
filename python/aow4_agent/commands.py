"""Dispatch one CLI command. Gameplay has semantic checks, raw input only reports dispatch."""
from __future__ import annotations

import time

from . import GameError
from .control import Controller, DECISIONS, pick
from .play import advance
from .vision import CITY, MAP, TACTICAL_STOPS


def point(args, size):
    width, height = size
    if args.from_width:
        scale = width / args.from_width
        x, y = round(args.x * scale), round(args.y * scale)
    else:
        x, y = args.x, args.y
    if not (0 <= x < width and 0 <= y < height):
        raise GameError("out_of_bounds", "Outside the original game client.", point=[x, y], size=size)
    return x, y


def raw(c, args):
    cmd = args.command
    result = {"verification": "input_only"}
    if cmd in {"click", "key", "scroll", "choose"} and c.view.scene in TACTICAL_STOPS:
        if (args.if_screen != c.view.scene or cmd in {"key", "scroll"} or
                (cmd == "click" and args.right and c.view.scene != "tactical_targeting")):
            from .tactical import check_decision
            check_decision(c.view)
    if cmd in {"click", "key", "scroll", "choose"} and c.view.scene == "trespass":
        if args.if_screen != "trespass" or (cmd == "click" and args.right):
            raise GameError("interrupted", "Territorial warning. Inspect it before deciding.",
                            screen="trespass", order_sent=False)
    if cmd in {"click", "hover", "scroll"}:
        at = point(args, c.window.size)
        result["at"] = at
        if cmd == "click":
            c.click(at, args.right)
        elif cmd == "hover":
            c.hover(at, 1.1)
        else:
            c._input()
            c.window.wheel(*at, args.steps)
            time.sleep(.7)
    elif cmd == "key":
        c.key(args.key, hold=args.hold)
    elif cmd == "next":
        c.require(*MAP)
        c.key("n", delay=1.3)
    elif cmd == "choose":
        if args.label.strip().isdigit() and c.view.scene == "event":
            raise GameError("use_event", "An event index is not a text label. Use event INDEX instead.",
                            hint="event " + args.label.strip(), order_sent=False)
        line = c.choose_label(args.label, args.contains, args.nth)
        result["clicked"] = line.as_dict()
        picker = {"转换": "race_transform", "附魔": "unit_enchant"}.get(line.text)
        transforming = picker is not None and c.view.scene == picker
        c.click(line.point, delay=1.05)
        if transforming:
            # The spell animation can show a name before any buttons appear.
            # Observe until a decision is visible. Never press a second button.
            c.wait_for(lambda v: v.scene not in {"unknown", "loading", picker},
                       timeout=8, reason="Spell animation or selection is still visible.")
    return result


def army(c, args):
    mode = args.mode
    if mode == "select":
        return c.select("armies", args.selector)
    if mode in {"next", "previous"}:
        c.require(*MAP)
        c.key("." if mode == "next" else ",", delay=1.1)
        c.reach("army")
        return {"verification": "army_panel"}
    c.require("army")
    if mode == "info":
        return {"selected": c.view.army}
    if mode == "move":
        return c.movement(*point(args, c.window.size), expect=args.expect)
    if mode == "explore":
        return c.exploration(args.value == "on")
    if mode == "unit":
        from .tooltip import tooltip
        x = 652 + (args.index-1)*99
        at = c.view.f.at(x, 1127, "cb")
        c.hover(at, delay=1.1)
        lines = c.view.f.crop(x-94, 190, min(x+437, 1845), 1060, "cb", zoom=1.6)
        return {"slot": args.index, "tooltip_region": [s.text for s in lines],
                "tooltip": tooltip(c.view.f, at, army_card=True)}
    key = {"guard": "g", "wait": "j", "confirm": "m"}[mode]
    prompt = c.view.prompt if mode == "wait" else ""
    c.key(key)
    result = {"key": key, "verification": "input_only"}
    if mode == "wait":
        result["route_cancelled"] = None
        result["warning"] = ("Waiting does not clear a planned route. Inspect the path before ending "
                             "the turn. A queued move can start combat.")
        if "认移动" in prompt:
            result["move_prompt"] = prompt
    return result


def spell(c, args):
    from .vision import casting_prompt, prepared_spells, text_of
    mode = args.mode
    if mode in {"cancel", "launch"}:
        c.require("targeting")
        if mode == "cancel":
            c.click(c.choose_label("取消").point)
            c.reach("spells", *MAP)
            return {"verification": "screen_changed"}
        at = point(args, c.window.size)
        c.hover(at, .68)
        c.require("targeting")
        prompt = text_of(casting_prompt(c.view.f))
        if "施放法术" not in prompt:
            raise GameError("invalid_target", "No cast hint at this location.", prompt=prompt)
        marker = c.mark()
        c.click(at, right=True, delay=1.35)
        c.receipt(marker, {"TLaunchSpecialOperationAction", "TStrategicStartOperationAction"})
        return {"at": at}
    c.require("spells")
    if mode == "cast":
        choice = pick(prepared_spells(c.view.f), args.selector)
        if not choice["ready"]:
            raise GameError("spell_not_ready", "Cannot verify ready state.", spell=choice)
        c.click(choice["at"], delay=1)
        scene = c.reach("targeting", *DECISIONS).scene
        if scene in {"race_transform", "unit_enchant"}:
            return {"spell": choice, "verification": scene+"_screen"}
        if scene != "targeting":
            raise GameError("interrupted", "Inspect the new decision before casting.", screen=scene)
        return {"spell": choice, "verification": "targeting_screen"}
    at = pick(c.view.choices, args.selector)["at"] if mode == "pick" else point(args, c.window.size)
    marker = c.mark()
    c.click(at, delay=1.05)
    c.receipt(marker, {"TPrimeSpecialOperationAction", "TStrategicStartOperationAction"})
    c.park()
    return {"at": at}


def dispatch(c: Controller, args):
    cmd = args.command
    if cmd in {"observe", "state", "actions"}:
        return {}
    if cmd == "probe":
        from .tooltip import tooltip
        at = point(args, c.window.size)
        if c.view.scene in {"hero_skills", "empire", "spells"}:
            # A previous hover can cover the next target and pin the old tooltip.
            c.park()
        c.hover(at, .76 if c.fast_panels else 1.2)
        info = tooltip(c.view.f, at)
        if c.fast_panels and not info.get("found"):
            time.sleep(.45)
            info = tooltip(c.refresh().f, at)
        return {"at": at, "tooltip": info, "verification": "hover_only"}
    if cmd == "new-game":
        return c.new_game(args.timeout)
    if cmd == "continue":
        c.require("intro")
        c.key("enter", delay=2)
        return {"verification": "input_only"}
    if cmd == "wait":
        if args.screen:
            c.reach(args.screen, timeout=args.timeout, stable=2)
        else:
            time.sleep(args.seconds)
            c.refresh()
        return {}
    if cmd == "open":
        return c.open_panel(args.panel)
    if cmd == "overview":
        return c.overview()
    if cmd in {"brief", "batch"}:
        from .batch import brief, run
        if cmd == "brief":
            return brief(c, fast=not args.normal_speed)
        return run(c, args.plan, dispatch, fast=not args.normal_speed)
    if cmd in {"cities", "armies"}:
        c.open_list(cmd)
        return {"visible_only": True}
    if cmd == "city":
        if args.mode in {"routes", "route"}:
            from .trade import routes
            return routes(c, args.city, getattr(args, "destination", None))
        if args.mode == "open":
            return c.select("cities", args.selector)
        if args.mode == "govern":
            return c.govern(args.annex, args.production)
        if args.mode == "info":
            c.require(*CITY)
            return {}
        return c.production(args.mode in {"recruit", "units"}, getattr(args, "selector", None))
    if cmd == "army":
        return army(c, args)
    if cmd == "research":
        if args.mode == "info":
            return {"research": c.research_info()}
        return c.research(args.selector, args.switch)
    if cmd == "event":
        return c.event(args.selector)
    if cmd == "ack":
        return c.ack()
    if cmd == "contact":
        return c.contact(args.greeting)
    if cmd == "inspect":
        return c.inspect(args.selector)
    if cmd == "spell":
        return spell(c, args)
    if cmd == "empire":
        c.require("empire")
        at = point(args, c.window.size)
        marker = c.mark()
        c.click(at, delay=1)
        c.receipt(marker, {"TPlayerEmpireProgressionSkillSelectedAction"})
        return {"at": at}
    if cmd == "tactical":
        from .tactical import act
        return act(c, args, point(args, c.window.size) if hasattr(args, "x") else None)
    if cmd == "combat":
        if args.decision == "spells":
            return c.combat_spells(args.spell_setting == "on")
        return c.combat(args.decision)
    if cmd == "tome":
        return c.tome(args.mode, getattr(args, "name", None))
    if cmd == "end-turn":
        return c.end_turn(args.timeout, args.submit_only)
    if cmd == "wait-turn":
        return c.wait_turn(c.session.data.get("pending_turn"), args.timeout)
    if cmd == "clear-pending":
        return c.clear_unconfirmed(args.if_turn)
    if cmd == "advance":
        return advance(c, args.turns, args.timeout, args.research_first, args.event, args.auto_combat,
                       args.greet, args.ack, args.tome_current)
    if cmd == "save":
        return c.save(args.timeout)
    if cmd == "saves":
        return c.saves(args.campaign)
    if cmd == "load":
        return c.load(args.selector, args.discard, args.timeout, args.campaign)
    if cmd == "find":
        return {"match": c.choose_label(args.label, args.contains, args.nth).as_dict()}
    if cmd == "back":
        if c.view.scene in TACTICAL_STOPS and args.if_screen != c.view.scene:
            from .tactical import check_decision
            check_decision(c.view)
        return c.back()
    if cmd in {"click", "hover", "scroll", "key", "next", "choose"}:
        return raw(c, args)
    raise GameError("usage", "Unknown command.")
