"""A command operates on one window and verifies the resulting game state."""
from __future__ import annotations

import hashlib
import json
import re
import time

from . import GameError, game_log
from .ocr import Frame, match, normalized
from .vision import CITY, LISTS, MAP, TACTICAL_STOPS, View, research_badge, research_progress, text_of

DECISIONS = {"event", "tome", "battle", "battle_result", "game_over", "contact", "tactical", "notice",
             "reward", "hero_skills", "race_transform", "race_transform_result",
             "unit_enchant", "unit_enchant_result", "trespass", "trade_routes"} | TACTICAL_STOPS
ACTIONS = {
    "menu": ["saves", "new-game", "find 新游戏", "close"],
    "realms": ["new-game", "choose 未知界域", "back"],
    "realm_setup": ["new-game", "choose 高级设置", "back"],
    "factions": ["new-game", "back"],
    "faction_preview": ["new-game", "back"],
    "intro": ["continue", "key enter"],
    "map": ["brief", "overview", "research", "research list", "cities", "armies", "city open 1",
            "army select 1", "next", "open empire", "open spells", "save", "end-turn"],
    "army": ["army info", "army unit 1", "probe X Y", "army move X Y --expect move", "army explore on",
             "army guard", "army next", "back", "end-turn"],
    "cities": ["city open INDEX", "back"],
    "armies": ["army select INDEX", "back"],
    "city": ["city buildings", "city units", "city info", "city govern", "city routes", "back"],
    "trade_routes": ["city routes", "observe --full", "back"],
    "governance": ["city govern --annex balanced", "city govern --production on", "back"],
    "empire": ["probe X Y", "empire X Y", "back"],
    "spells": ["inspect INDEX", "spell pick INDEX", "spell cast INDEX", "back"],
    "targeting": ["hover X Y", "spell launch X Y", "spell cancel"],
    "race_transform": ["find 转换", "find 取消", "observe --full"],
    "race_transform_result": ["choose 关闭 --if-screen race_transform_result", "observe --full"],
    "unit_enchant": ["find 附魔", "find 取消", "observe --full"],
    "unit_enchant_result": ["choose 继续 --if-screen unit_enchant_result", "observe --full"],
    "trespass": ["choose 取消 --if-screen trespass", "observe --full"],
    "contact": ["contact leave", "contact talk", "contact gift", "contact threaten"],
    "audience": ["choose 谈判", "choose 公告", "choose 再见"],
    "negotiation": ["observe --full", "choose 返回", "choose 再见"],
    "construction": ["city build INDEX", "city units", "inspect INDEX", "back"],
    "recruitment": ["city recruit INDEX", "city buildings", "inspect INDEX", "back"],
    "event": ["event INDEX", "inspect INDEX"],
    "reward": ["choose 获取奖励 --if-screen reward", "observe --full"],
    "hero_skills": ["observe --full", "probe X Y", "back"],
    "hero": ["observe --full", "back"],
    "notice": ["ack", "inspect INDEX", "observe --full"],
    "battle": ["combat auto", "combat manual", "combat retreat", "combat spells on", "combat spells off"],
    "battle_result": ["combat accept"],
    "tactical": ["tactical next", "probe X Y", "tactical move X Y", "tactical attack X Y", "tactical defend",
                 "tactical ability SLOT", "tactical end-turn", "tactical toggle-auto"],
    "tactical_confirm": ["tactical end-turn", "back"],
    "tactical_retreat": ["observe --full", "choose 否 --if-screen tactical_retreat"],
    "tactical_rout": ["observe --full"],
    "tactical_spells": ["observe --full", "back --if-screen tactical_spells"],
    "tactical_targeting": ["observe --full", "back --if-screen tactical_targeting"],
    "research": ["research pick INDEX", "inspect INDEX", "back"],
    "tome": ["tome next", "tome previous", "tome select", "observe --full"],
    "pause": ["back", "choose 返回游戏"],
    "load": ["saves", "saves --campaign INDEX", "back"],
    "loading": ["wait --seconds 2"],
    "confirm_turn": ["observe --full", "back"],
    "unsaved": ["observe --full", "back"],
    "save": ["save", "back"],
    "unknown": ["observe --full", "screenshot", "wait --seconds 1"],
    "game_over": ["observe --full", "screenshot"],
}


def pick(choices, selector):
    token = normalized(str(selector))
    if token.isdecimal():
        index = int(token)
        for item in choices:
            if item["index"] == index:
                return item
    elif token:
        found = [i for i in choices if i.get("name") and normalized(i["name"]) == token]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise GameError("ambiguous", "Duplicate label. Use a visible index.", choices=found)
    raise GameError("not_found", "No such visible choice. Indices begin at 1.", choices=choices)


def guard_for(view, session_id, revision):
    # A guard detects a changed decision or another command, not camera animation.
    payload = [session_id, revision, view.scene, view.turn, view.f.image.size,
               [(c.get("name"), c.get("movement"), c.get("dimmed")) for c in view.choices]]
    if view.scene in TACTICAL_STOPS:
        payload.append(view.tactical)
    if view.scene == "tactical":
        info = view.tactical
        unit = info.get("unit") or {}
        payload.extend([info["round"], info["phase"], unit.get("name"), unit.get("ap")])
    if view.scene == "army":
        payload.append(view.army)
    if view.scene == "trade_routes":
        payload.extend([view.city.get("name"), view.city.get("unit"), view.trade])
    if view.scene == "armies":
        payload.append([(c.get("index"), c.get("max_movement"), c.get("units_estimate"))
                        for c in view.choices])
    if view.scene in {"hero", "hero_skills", "reward", "race_transform", "race_transform_result",
                      "unit_enchant", "unit_enchant_result", "trespass"}:
        payload.append([s.text for s in view.f.lines if len(s.text) >= 2])
    if view.scene == "load":
        payload.append([(c["name"], c["turn"], c["selected"]) for c in view.campaigns])
    if view.scene == "tome":
        from .vision import tome_info
        payload.append(tome_info(view.f)["name"])
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def _tome_arrows(f):
    """Faction creation and research have different arrow pairs."""
    def arrow(x):
        def lit(dx, dy):
            r, g, b = f.pixel(x+dx, 1155+dy, "cb")
            gold = 155 <= r <= 200 and 126 <= g <= 171 and 95 <= b <= 135 and r-g > 18 and g-b > 15
            hovered = min(r, g) > 230 and b > 195
            return gold or hovered
        return (sum(lit(dx, 0) for dx in (-5, -2, 0, 2, 5)) >= 4 and
                not lit(0, -12) and not lit(0, 12))

    pair = tuple(x for x in (704, 730, 1172, 1198) if arrow(x))
    if pair not in ((730, 1172), (704, 1198)):
        return None
    header = text_of(f.crop(610, 55, 1280, 138, "ct"))
    setup = "选择你的第" in header
    research = "选择你的下一部" in header
    if "魔典" in header and setup != research and setup == (pair == (730, 1172)):
        return ("setup" if setup else "research"), pair


class Controller:
    def __init__(self, session, window):
        self.session = session
        self.window = window
        self._view = None
        self.fast_panels = False
        self.sent = False
        self.receipts = []
        self.before_order = None  # Task runner flushes its intent before a consequential click.
        self.order_evidence = None

    def refresh(self):
        self._view = View(Frame(self.window.capture()))
        return self._view

    @property
    def view(self):
        return self._view or self.refresh()

    @property
    def guard(self):
        data = self.session.data
        return guard_for(self.view, data["id"], data.get("revision", 0))

    def check(self, guard=None, turn=None, screen=None):
        if (guard or turn is not None) and self.view.scene in MAP and self.view.turn is None:
            for _ in range(2):
                time.sleep(.3)
                v = self.refresh()
                if v.scene not in MAP or v.turn is not None:
                    break
        if guard and guard != self.guard:
            raise GameError("stale", "Decision changed. Observe again.", expected=guard, actual=self.guard)
        if turn is not None and self.view.turn != turn:
            raise GameError("wrong_turn", "Unexpected or unreadable turn.", expected=turn, actual=self.view.turn)
        if screen:
            self.require(screen)

    def _post_input_frame(self):
        """A bounded, read-only check for the first frame after unverified input."""
        if not self.sent or self._view is not None:
            return 0
        for attempt in range(3):
            v = self.view
            pending = (v.scene in {"unknown", "loading"} or
                       (v.scene in MAP and v.turn is None) or
                       (v.scene == "army" and (not v.army or v.army.get("movement") is None)))
            if not pending or attempt == 2:
                return attempt
            time.sleep(.2)
            self.refresh()

    def describe(self, full=False):
        resamples = self._post_input_frame()
        result = self.view.describe(full)
        if resamples:
            result["post_input_resamples"] = resamples
        result["guard"] = self.guard
        result["suggest"] = ACTIONS.get(self.view.scene, ["observe --full", "back"])
        if self.view.scene == "tactical" and self.view.tactical["phase"] in {"opponent", "auto"}:
            result["suggest"] = ["tactical wait", "observe", "tactical toggle-auto"]
        if self.view.scene == "tactical" and self.view.tactical["phase"] == "unknown":
            result["suggest"] = ["observe --full", "wait --seconds 1"]
        if "pending_turn" in self.session.data:
            result["pending_turn"] = self.session.data["pending_turn"]
            result["submission_confirmed"] = "id" in self.session.data.get("submission", {})
            if self.view.scene in MAP:
                result["suggest"] = ["wait-turn", "history", "observe"]
        return result

    def require(self, *screens):
        if self.view.scene not in screens:
            raise GameError("wrong_screen", "Action requires another screen.", expected=sorted(screens),
                            actual=self.view.scene, hint="observe --full")

    def _input(self):
        # Invalidate any earlier decision token before the first input, even on a timeout.
        boundary = self._view is not None and self._view.scene in {
            "load", "menu", "faction_preview", "intro", "unsaved", "game_over"}
        if not self.sent or boundary:
            data = self.session.data
            if not self.sent:
                data["revision"] = data.get("revision", 0) + 1
            if boundary:
                data["world_epoch"] = data.get("world_epoch", 0) + 1
            self.session.write()
        self.sent = True
        self._view = None

    def click(self, at, right=False, delay=.82):
        self._input()
        self.window.click(*at, right=right)
        if self.order_evidence:
            self.order_evidence("input")
        time.sleep(delay)

    def key(self, name, delay=.82, hold=.08):
        self._input()
        self.window.press(name, hold)
        time.sleep(delay)

    def hover(self, at, delay=.83):
        self._input()
        self.window.hover(*at)
        time.sleep(delay)

    def park(self):
        # Leave the tooltip area without scrolling the map along the window's edge.
        self.hover(self.view.f.at(1430, 43), delay=.09 if self.fast_panels else .24)

    def wait_for(self, predicate, timeout=6, stable=1, reason="Requested state not observed."):
        end = time.monotonic() + timeout
        hits = 0
        previous = None
        while True:
            view = self.refresh()
            if predicate(view):
                # A changing map or a fading dialog cannot supply consecutive confirmations.
                key = (view.scene, view.turn if stable > 1 and view.scene in MAP else None)
                hits = hits+1 if key == previous else 1
                previous = key
            else:
                hits = 0
                previous = None
            if hits >= stable:
                return view
            if time.monotonic() >= end:
                raise GameError("timeout", reason, screen=view.scene, turn=view.turn,
                                hint="Observe the current screen before any retry.")
            poll = .09 if self.fast_panels and stable == 1 else .24
            time.sleep(poll if timeout <= 12 else .5)

    def reach(self, *screens, timeout=6, stable=1):
        return self.wait_for(lambda v: v.scene in screens, timeout, stable,
                             f"Did not reach {', '.join(sorted(screens))}.")

    def mark(self):
        cursor = game_log.mark(self.session.log)
        if cursor.file is None:
            raise GameError("log_missing", "Cannot verify this action without the current game log.")
        if self.before_order:
            self.before_order()
        return cursor

    def receipt(self, cursor, names, timeout=4, player=None):
        if player is None:
            player = self.session.player
        row = game_log.wait_action(cursor, names, timeout, player)
        if not row:
            raise GameError("unconfirmed", "Input sent, no corresponding game action observed.",
                            expected=sorted(names), seen=game_log.since(cursor, player)[-5:],
                            hint="Inspect state and history. Do not blindly repeat the action.")
        self.receipts.append(row)
        if self.order_evidence:
            self.order_evidence("receipt")
        return row

    def choose_label(self, label, contains=False, nth=None):
        if self.view.scene == "tactical_rout":
            from .tactical import rout_labels
            return match(rout_labels(self.view.f), label, contains, nth)
        if self.view.scene == "tactical_retreat":
            # Single-character button names can be absent from full-frame OCR.
            f = self.view.f
            lines = [s for s in f.crop(403, 233, 1503, 560, "cc")
                     if s.text in {"是", "否"} and s.y >= f.at(0, 502, "cc")[1]]
            return match(lines, label, contains, nth)
        return match(self.view.f.lines, label, contains, nth)

    def back(self):
        old = self.view.scene
        quick = self.fast_panels and old in {"empire", "cities", "armies", "spells", "research", "city"}
        self.key("esc", delay=.56 if quick else 1)
        if quick and self.view.scene == old:
            for delay in (.14, .30):
                time.sleep(delay)
                if self.refresh().scene != old:
                    break
        # Closing a save browser may briefly show an unreadable main menu.
        # Wait for the transition without issuing a second Esc.
        for _ in range(5):
            if self.view.scene not in {"unknown", "loading"}:
                break
            time.sleep(.32)
            self.refresh()
        return {"from": old, "changed_screen": self.view.scene != old}

    def new_game(self, timeout=150):
        # Start at a recognized single-player step. Never click Continue or load the top save.
        self.require("menu", "realms", "realm_setup", "factions", "faction_preview", "intro")
        steps = []
        if self.view.scene == "menu":
            self.click(self.choose_label("新游戏").point, delay=1.3)
            self.reach("realms")
            steps.append("new_game")
        if self.view.scene == "realms":
            self.click(self.choose_label("未知界域", contains=True).point, delay=1.35)
            self.reach("realm_setup")
            steps.append("unknown_realm")
        if self.view.scene == "realm_setup":
            self.click(self.choose_label("下一页").point, delay=1.35)
            self.reach("factions")
            steps.append("realm_setup")
        if self.view.scene == "factions":
            # The random label is often read as 随枳派系. Bound it to the faction picker.
            candidates = [s for s in self.view.f.in_box(409, 224, 588, 305) if "派系" in s.text]
            if len(candidates) != 1:
                raise GameError("not_found", "Random faction button not recognized.")
            self.click(candidates[0].point, delay=1.5)
            self.reach("faction_preview", timeout=18, stable=2)
            steps.append("random_faction")
        if self.view.scene == "faction_preview":
            self.click(self.view.f.at(144, 1103, "lb"), delay=1.5)
            self.session.data.pop("pending_turn", None)
            self.session.data.pop("submission", None)
            self.session.write()
            self.reach("intro", "map", "event", timeout=timeout, stable=2)
            steps.append("start")
        for i in range(2):
            if self.view.scene != "intro":
                break
            self.key("enter", delay=2.1)
            self.reach("intro", "map", "event", timeout=15, stable=2)
            steps.append("intro")
        return {"steps": steps, "ready": self.view.scene in MAP | {"event"}}

    def open_list(self, screen, park=True):
        self.require(*MAP, *LISTS)
        if self.view.scene != screen:
            if park:
                self.park()
            self.key("1" if screen == "cities" else "2", delay=.49 if self.fast_panels else 1)
            self.reach(screen)
        rows = self.view.choices
        # Portraits can fade in after movement points. One extra frame, never more input.
        if not rows or (screen == "armies" and any(
                row.get("index") != i or row.get("units_estimate") is None
                for i, row in enumerate(rows, 1))):
            time.sleep(.35)
            self.refresh()
            self.require(screen)
        if not self.view.choices:
            raise GameError("no_rows", "No readable entries. Inspect the visible list before acting.")
        return self.view.choices

    def overview(self):
        self.require("map")
        cities = self.open_list("cities")
        armies = self.open_list("armies", park=not self.fast_panels)
        self.key("2", delay=.49 if self.fast_panels else 1.1)
        self.reach("map")
        return {"cities": cities, "armies": armies, "visible_only": True}

    def select(self, screen, selector):
        item = pick(self.open_list(screen), selector)
        self.click(item["at"], delay=1.12)
        if screen == "armies":
            self.wait_for(lambda v: v.scene in {"armies", "army"} and v.army is not None)
            if self.view.scene == "armies":
                self.key("2", delay=1.1)
            self.reach("army")
            if any(self.view.army.get(k) not in (None, item.get(k))
                   for k in ("movement", "max_movement")):
                raise GameError("selection_mismatch", "Army movement does not match the chosen row.",
                                selected=item, after=self.view.army)
        else:
            if self.view.scene == "cities":
                # A list click centres the camera. The banner opens the city itself.
                self.click(self.view.f.at(951, 746, "cc"), delay=1.3)
                if self.view.scene == "cities":
                    # At strategic zoom the city banner shifts upwards.
                    # A city hex is valid at both levels, independent of zoom.
                    self.click(self.view.f.at(951, 616, "cc"), delay=1.15)
            self.reach("city")
        return {"selected": item}

    def research_info(self):
        self.require(*MAP, "research")
        self.hover(self.view.f.at(53, 75), delay=.78 if self.fast_panels else 1.17)
        for attempt in range(2):
            f = self.view.f
            lines = f.crop(18, 132, 454, 752, zoom=1.8)
            active = research_badge(f)
            text = normalized(text_of(lines))
            if "未设置研究" in text or "剩余回合" in text:
                break
            short = f.crop(12, 120, 499, 320, zoom=2.3)
            lines = lines + short
            text = normalized(text_of(lines))
            if "未设置研究" in text or "剩余回合" in text:
                break
            if not attempt:
                time.sleep(.38)
                self.refresh()
        self.park()
        if "未设置研究" in text:
            # A bright book badge can coexist with an empty tooltip. Only an
            # unambiguous title confirmed on the same frame permits a new pick.
            def empty_title(rows):
                return {normalized(s.text) for s in rows
                        if 133*f.s <= s.y <= 169*f.s and s.left < 65*f.s} == {"未设置研究"}

            if ("剩余回合" in text or re.search(r"\d+/\d+", text) or
                    not empty_title(lines) or
                    not empty_title(f.crop(18, 132, 186, 181, zoom=2.4))):
                return {"active": None, "name": None}
            return {"active": False, "name": None}
        left = re.search(r"剩余回合:?(\d+)", text)
        progress = research_progress(f, lines) if left else None
        title = next((s.text for s in lines if 133*f.s <= s.y <= 169*f.s and s.left < 65*f.s), None)
        if not title and not active and not left:
            return {"active": None, "name": None}
        return {"active": True if active or left else None, "name": title,
                "remaining": int(left[1]) if left else None,
                "progress": progress}

    def research(self, selector=None, switch=False, auto=False):
        self.require(*MAP, "research")
        if self.view.scene != "research":
            if auto:
                time.sleep(.72)
                current = self.refresh()
                if current.scene in {"unknown", "loading"}:
                    current = self.wait_for(lambda v: v.scene not in {"unknown", "loading"}, timeout=5)
                if current.scene not in MAP:
                    return {"interrupted": current.scene}
            self.click(self.view.f.at(53, 75), delay=1.25)
            self.reach("research", *DECISIONS, stable=2)
            if self.view.scene not in {"research", "tome"}:
                if auto:
                    return {"interrupted": self.view.scene}
                raise GameError("interrupted", "Resolve the new decision before choosing research.")
        if self.view.scene == "tome":
            if selector is not None and not auto:
                raise GameError("tome_required", "Select a new tome first.")
            return {"tome_required": True}
        info = self.research_info()
        if self.view.scene != "research":
            if auto:
                return {"interrupted": self.view.scene}
            raise GameError("interrupted", "Research panel changed. Observe again.")
        if selector is None:
            return {"research": info}
        item = pick(self.view.choices, selector)
        if not item["name"]:
            raise GameError("unreadable_card", "Could not read the name of this research card.")
        if info.get("active") and item.get("name") and item["name"] == info.get("name"):
            return {"changed": False, "research": info}
        if info.get("active") is not False and not switch:
            if auto:
                return {"changed": False, "research": info}
            raise GameError("research_active", "Switching can lose progress. Use --switch if intended.",
                            research=info)
        self.park()
        self.require("research")
        cursor = self.mark()
        self.click(item["at"])
        self.receipt(cursor, {"TPlayerGridResearchAction"})
        self.reach(*MAP, "event")
        result = {"selected": item, "changed": True}
        if self.view.scene in MAP:
            actual = self.research_info()
            result["research"] = actual
            if item.get("name") and actual.get("name") and item["name"] != actual["name"]:
                result["warning"] = "OCR labels differ. Inspect research before switching."
        return result

    def event(self, selector):
        self.require("event")
        choice = pick(self.view.choices, selector)
        if choice.get("dimmed"):
            raise GameError("unavailable", "Event option appears disabled. Inspect the tooltip first.", choice=choice)
        cursor = self.mark()
        self.click(choice["at"], delay=1.85)
        self.receipt(cursor, {"TStoryEventButtonAction", "TMarkEventAsReadAction",
                              "TTakeTreasureRewardsAction"})
        # A scroll can fade over the new map for a few frames after the click.
        self.wait_for(lambda v: v.scene not in {"loading", "unknown"} and
                      (v.scene not in MAP or v.turn is not None), 5, stable=2,
                      reason="Event action received. Wait for the next screen before continuing.")
        return {"selected": choice}

    def ack(self):
        self.require("notice")
        item = pick(self.view.choices, "关闭" if len(self.view.choices) == 1 else "好")
        self.click(item["at"], delay=1.42)
        self.wait_for(lambda v: v.scene not in {"notice", "unknown"})
        return {"selected": item, "verification": "screen_changed"}

    def contact(self, action):
        self.require("contact")
        matches = [i for i in self.view.choices if i["action"] == action]
        if len(matches) != 1:
            raise GameError("not_found", "Greeting choice unavailable.", choices=self.view.choices)
        self.click(matches[0]["at"], delay=1.5)
        self.wait_for(lambda v: v.scene != "contact" and v.scene != "unknown", timeout=7)
        return {"selected": matches[0], "verification": "screen_changed"}

    def production(self, units, selector=None):
        self.require(*CITY)
        target = "recruitment" if units else "construction"
        if self.view.scene != target:
            self.click(self.view.f.at(457, 849 if units else 695), delay=.4 if self.fast_panels else 1)
            self.park()
            self.reach(target)
        if not self.view.choices:
            raise GameError("no_rows", "Cannot read the visible production list.")
        if selector is None:
            return {"visible_only": True}
        choice = pick(self.view.choices, selector)
        if choice["dimmed"]:
            raise GameError("unavailable", "Row appears disabled. Inspect its tooltip first.", choice=choice)
        cursor = self.mark()
        self.click(choice["at"], delay=1.1)
        actions = {"TBuildUnitAction"} if units else {
            "TStructureBuildStructureUpgradeAction", "TStructureBuildIncomePickerStructureUpgradeAction"}
        self.receipt(cursor, actions)
        self.park()
        return {"queued": choice}

    def govern(self, annex, production):
        from .vision import governance
        self.require("city", "governance")
        if self.view.scene == "city":
            self.click(self.view.f.at(459, 206))
            self.park()
            self.reach("governance")
        before = governance(self.view.f)
        labels = {"manual": "手动", "balanced": "平衡收入", "value": "最高价值",
                  "food": "食物", "production": "产能", "draft": "募役", "gold": "黄金"}
        if annex and before["annex"] != labels[annex]:
            self.click(self.view.f.at(711, 322), delay=.68)
            choices = self.view.f.crop(548, 326, 869, 650, zoom=1.85)
            item = match(choices, labels[annex], contains=True)
            marker = self.mark()
            self.click(item.point)
            self.receipt(marker, {"TCitySetAnnexAutomationAction"})
            self.park()
            self.require("governance")
            if labels[annex] not in (governance(self.view.f)["annex"] or ""):
                raise GameError("unconfirmed", "Annexation policy label has not been confirmed.")
        if production:
            desired = production == "on"
            current = governance(self.view.f)["auto_production"]
            if current is None:
                raise GameError("unknown_toggle", "Could not read the automatic production checkbox.")
            if current != desired:
                marker = self.mark()
                self.click(self.view.f.at(767, 388))
                self.receipt(marker, {"TCitySetAutoProductionAction"})
                self.park()
                self.require("governance")
                if governance(self.view.f)["auto_production"] != desired:
                    raise GameError("unconfirmed", "Production checkbox did not reach requested state.")
        return {"before": before, "after": governance(self.view.f)}

    def movement(self, x, y, expect=None):
        self.require("army")
        if expect is not None and self.view.army.get("movement") is None:
            raise GameError("unreadable_movement", "Cannot check remaining movement. No order sent.",
                            order_sent=False, before=self.view.army)
        if self.view.army.get("movement") == 0:
            raise GameError("exhausted", "Selected army has no movement remaining.")
        f = self.view.f
        if not (10 <= x < f.w-10 and 110*f.s <= y < f.h-12 and
                not (x > f.w-272*f.s and y < 338*f.s) and
                not (x > f.w-376*f.s and y > f.h-450*f.s) and
                not (abs(x-f.w/2) < 426*f.s and y > f.h-250*f.s)):
            raise GameError("outside_map", "Target is outside the map or in a HUD panel.")
        before = self.view.army
        preview = None
        if expect is not None:
            from .tooltip import tooltip
            turn = self.view.turn
            if turn is None:
                raise GameError("unreadable_turn", "Cannot verify target on an unreadable turn.")
            self.hover((x, y), 1.2)
            self.require("army")
            for attempt in range(2):
                if turn != self.view.turn or before != self.view.army:
                    raise GameError("selection_mismatch", "Army or turn changed during hover. No order sent.",
                                    order_sent=False, before=before, after=self.view.army,
                                    turn_before=turn, turn_after=self.view.turn)
                preview = tooltip(self.view.f, (x, y))
                if preview.get("found") is not False or attempt:
                    break
                # Background rendering may expose the frame before the tooltip fades in.
                # Recapture once without repeating the hover or issuing an order.
                time.sleep(.25)
                self.refresh()
                self.require("army")
            kind = {"move": "movement_cost", "attack": "attack_preview"}[expect]
            if preview.get("kind") != kind or (expect == "move" and
                    (len(preview["lines"]) != 2 or not preview.get("terrain"))):
                raise GameError("target_mismatch", "Target preview is missing, complex or different. No order sent.",
                                expected=expect, tooltip=preview, order_sent=False)
        cursor = self.mark()
        self.click([x, y], right=True, delay=1.25)
        self.receipt(cursor, {"TStackMoveAction", "TStackAttackAction", "TStackSetPathAction",
                              "TStackEnterStructureAction"})
        return {"target": [x, y], "before": before, **({"tooltip": preview} if preview else {})}

    def exploration(self, enable):
        self.require("army")
        self.hover(self.view.f.at(1251, 1077, "cb"), delay=1.13)
        tip = text_of(self.view.f.crop(1230, 1005, 1720, 1175, "cb"))
        if "自动探索" not in tip:
            from .tooltip import tooltip
            f = self.view.f
            tip = " ".join(tooltip(f, f.at(1251, 1077, "cb")).get("lines", []))
        if "开启自动探索" in tip or "启用自动探索" in tip:
            current = False
        elif any(x in tip for x in ("取消自动探索", "停止自动探索", "关闭自动探索", "禁用自动探索")):
            current = True
        else:
            raise GameError("unknown_toggle", "Could not verify the current auto-explore setting.", tooltip=tip)
        self.park()
        if current == enable:
            return {"changed": False, "exploring": current}
        self.require("army")
        cursor = self.mark()
        self.key("k")
        self.receipt(cursor, {"TStackSetExplorationAction"})
        return {"changed": True, "exploring": enable}

    def inspect(self, index):
        choice = pick(self.view.choices, index)
        previous = {s.text for s in self.view.f.lines}
        self.hover(choice["at"], delay=1.12)
        tip = [s.text for s in self.view.f.lines if s.text not in previous]
        return {"target": choice, "new_text": tip}

    def current_turn(self):
        self.require(*MAP)
        turn = self.view.turn
        if turn is None:
            ready = self.wait_for(lambda v: (v.scene in MAP and v.turn is not None) or
                                  v.scene in DECISIONS | {"confirm_turn"},
                                  4, reason="Unreadable current turn. No turn submitted.")
            turn = ready.turn if ready.scene in MAP else None
        return turn

    def end_turn(self, timeout=90, submit_only=False):
        old = self.current_turn()
        if old is None:
            return {"from": old, "status": "blocked", "advanced": False}
        pending = self.session.data.get("pending_turn")
        if pending is not None:
            return self.wait_turn(pending, timeout)
        # A greeting or story can open just after the strategic HUD appears.
        time.sleep(.62)
        check = self.refresh()
        if check.scene in {"unknown", "loading"}:
            check = self.wait_for(lambda v: v.scene not in {"unknown", "loading"}, 4,
                                  reason="Map transition still in progress. No turn submitted.")
        if check.scene in DECISIONS | {"confirm_turn"}:
            return {"from": old, "status": "blocked", "advanced": False}
        current = self.current_turn() if check.scene in MAP else None
        if self.view.scene in DECISIONS | {"confirm_turn"}:
            return {"from": old, "status": "blocked", "advanced": False}
        def own_turn(v):
            return (v.scene in MAP and v.turn == old and
                    not any(x in v.prompt for x in ("正在移动", "正在等待", "不是你的回合")))
        if current != old or not own_turn(self.view):
            check = self.wait_for(lambda v: v.scene in DECISIONS | {"confirm_turn"} or own_turn(v),
                                  4, stable=2, reason="Map changed before submission. No turn submitted.")
            if check.scene not in MAP:
                return {"from": old, "status": "blocked", "advanced": False}
        cursor = self.mark()
        self.session.data.update(pending_turn=old, submission={"offset": cursor.offset})
        self.session.write()
        self.key("z", delay=.25)
        try:
            action = self.receipt(cursor, {"TStrategicReadyTurnAction"}, timeout=min(timeout, 4))
            self.session.data["submission"]["id"] = action["id"]
            self.session.write()
        except GameError:
            # A confirmation or forced decision may precede submission. Never press Z twice.
            if self.refresh().scene in DECISIONS | {"confirm_turn"}:
                self.session.data.pop("pending_turn", None)
                self.session.write()
                return {"from": old, "status": "blocked", "advanced": False}
            raise
        if submit_only:
            return {"from": old, "status": "submitted", "advanced": None}
        return self.wait_turn(old, timeout)

    def clear_unconfirmed(self, expected):
        """Clear a local pending marker only. Never send Z or undo a real submission."""
        data = self.session.data
        pending = data.get("pending_turn")
        info = data.get("submission", {})
        if expected is None or expected != pending or info.get("id") is not None or "offset" not in info:
            raise GameError("cannot_clear", "Only unconfirmed submissions with matching --if-turn can be cleared.")
        self.wait_for(lambda v: v.scene in MAP and v.turn == expected and
                      any(k in v.prompt for k in ("需要下令", "选择研究", "结束回合", "下一个")),
                      timeout=4, stable=3, reason="No stable player prompt for this turn.")
        cursor = self.mark()
        offset = info.get("offset")
        if offset is not None:
            if cursor.offset < offset or cursor.offset-offset >= 8*1024*1024:
                raise GameError("cannot_clear", "The original log interval is unavailable.")
            actions = game_log.since(game_log.Cursor(cursor.file, offset), self.session.player)
            if any(row["action"] == "TStrategicReadyTurnAction" for row in actions):
                raise GameError("cannot_clear", "A turn receipt exists. Use wait-turn.")
        data.pop("pending_turn")
        data.pop("submission", None)
        data["revision"] = data.get("revision", 0)+1
        self.session.write()
        return {"cleared": pending, "input_sent": False}

    def wait_turn(self, old, timeout):
        if old is None:
            raise GameError("no_pending_turn", "No previous submission. Use end-turn.")
        view = self.wait_for(
            lambda v: v.scene in DECISIONS | {"confirm_turn"} or
            (v.scene in MAP and v.turn is not None and v.turn > old and
             not any(t in v.prompt for t in ("正在移动", "正在等待", "不是你的回合"))),
            timeout=timeout, stable=3, reason="No confirmed next turn yet. Use wait-turn or observe.")
        advanced = view.turn is not None and view.turn > old
        if advanced and view.turn != old+1:
            raise GameError("turn_jump", "Unexpected turn number. Observe again before advancing.",
                            expected=old+1, actual=view.turn)
        if advanced:
            self.session.data.pop("pending_turn", None)
            self.session.data.pop("submission", None)
            self.session.write()
        return {"status": "advanced" if advanced else "blocked",
                "from": old, "to": view.turn, "advanced": advanced}

    def open_panel(self, panel):
        if self.view.scene == panel:
            return {"opened": panel, "changed": False}
        if panel in LISTS:
            self.open_list(panel)
        elif panel == "research":
            return self.research()
        else:
            self.require(*MAP)
            keys = {"diplomacy": "3", "heroes": "6", "quests": "5", "materials": "7",
                    "save": "f2", "load": "f3", "pause": "esc", "city": "'"}
            positions = {"empire": (157, 75, "lt"), "spells": (1603, 1145, "rb"),
                         "forge": (257, 75, "lt")}
            if panel in keys:
                self.key(keys[panel], delay=.40 if self.fast_panels else 1.45)
            elif panel in positions:
                self.click(self.view.f.at(*positions[panel]), delay=.35 if self.fast_panels else 1.2)
            else:
                raise GameError("unknown_panel", "Unknown game panel.")
            self.park()
            self.reach(panel, timeout=4)
        return {"opened": panel, "changed": True}

    def save(self, timeout=14):
        self.require(*MAP, "save")
        before = self.session.paths.save_files()
        self.open_panel("save")
        # Never activate an existing slot or overwrite-confirmation dialog.
        self.click(self.choose_label("新存档").point, delay=.52)
        self.require("save")
        forms = self.view.f.in_box(656, 845, 1295, 938, "cc")
        if not any("存档名称" in l.text for l in forms):
            raise GameError("not_new_save", "New save form not recognized. No save requested.")
        label = self.choose_label("保存")
        if label.x < self.view.f.w / 2:
            raise GameError("not_new_save", "Save button was outside the expected area.")
        self.click(label.point)
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            after = self.session.paths.save_files()
            created = [file for file, stamp in after.items() if file not in before
                       and not file.name.upper().startswith("AUTOSAVE") and stamp[1] > 0]
            if len(created) == 1 and self.refresh().scene in MAP:
                file = created[0]
                self.session.data["last_save"] = {"name": file.name, "turn": self.view.turn,
                                                 "campaign": file.parent.name}
                self.session.write()
                return {"name": file.name, "bytes": after[file][1], "verification": "new_file"}
            time.sleep(.45)
        raise GameError("save_unconfirmed", "No unique new save confirmed. Check saves. No overwrite accepted.")

    def saves(self, campaign=None):
        self.require(*MAP, "load", "menu")
        if self.view.scene == "menu":
            self.click(self.choose_label("加载游戏").point, delay=1.65)
            self.reach("load")
        else:
            self.open_panel("load")
        if campaign is not None:
            selected = pick(self.view.campaigns, campaign)
            if not selected["selected"]:
                self.click(selected["at"], delay=1)
                self.park()
                self.require("load")
            active = [x for x in self.view.campaigns if x["selected"]]
            if len(active) != 1 or active[0]["name"] != selected["name"] or active[0]["turn"] != selected["turn"]:
                raise GameError("campaign_mismatch", "Cannot confirm the requested campaign.", current=active)
        return {"saves": self.view.choices, "campaigns": self.view.campaigns, "visible_only": True}

    def load(self, selector, discard, timeout=150, campaign=None):
        if not discard:
            raise GameError("confirmation_required", "Loading can discard progress. Pass --discard to load this save.")
        slots = self.saves(campaign)["saves"]
        active = [row for row in self.view.campaigns if row["selected"]]
        if len(active) != 1:
            raise GameError("campaign_mismatch", "Inspect the current load panel before choosing a save.")
        item = pick(slots, selector)
        self.click(item["at"], delay=.78)
        self.require("load")
        cursor = self.mark()
        self.click(self.choose_label("加载存档").point, delay=1.6)
        if self.view.scene == "unsaved":
            self.click(self.choose_label("否").point, delay=1.55)
        def loaded(v):
            if v.scene not in MAP | DECISIONS | {"intro"}:
                return False
            with cursor.file.open("rb") as f:
                f.seek(cursor.offset)
                new = f.read(16*1024*1024)
            return b"SimulationStarted" in new or b"OpenStrategic" in new
        self.wait_for(loaded, timeout=timeout, stable=2, reason="Load was not confirmed.")
        self.session.data.pop("pending_turn", None)
        self.session.data.pop("submission", None)
        self.session.write()
        return {"loaded": item, "campaign": active[0], "verification": "new_session_and_screen"}

    def combat_spells(self, desired):
        """Set one preview checkbox. This command never starts a battle."""
        def read_preview():
            self.require("battle")
            if self.view.f.image.size != (1902, 1233):
                raise GameError("unsupported_layout", "Unverified battle checkbox layout.")
            battle = self.view.describe().get("battle") or {}
            names = (battle.get("left"), battle.get("right"))
            powers = (battle.get("left_power"), battle.get("right_power"))
            counts = (battle.get("left_units"), battle.get("right_units"))
            labels = [btn.get("text") for btn in battle.get("buttons", [])]
            setting = battle.get("allow_spells")
            if (battle.get("stage") != "preview" or type(setting) is not bool or
                    not all(isinstance(n, str) and n.strip() for n in names) or
                    not all(type(n) is int and n > 0 for n in powers) or
                    not all(type(n) is int and 1 <= n <= 18 for n in counts) or
                    labels.count("自动战斗") != 1 or labels.count("手动战斗") != 1):
                raise GameError("unknown_toggle", "Cannot verify both armies and the battle spell setting.",
                                hint="Inspect the battle preview before deciding.")
            return names + powers + counts, setting

        match, current = read_preview()
        if current is desired:
            return {"allow_spells": desired, "changed": False, "verification": "battle_preview"}
        self.refresh()
        if read_preview() != (match, current):
            raise GameError("battle_mismatch", "Battle or spell setting changed before input.")
        if self.before_order:
            self.before_order()
        # Hover highlights can hide the new star colour. Move the cursor
        # off the star before re-reading, without a second click.
        park = self.view.f.at(1430, 43)
        self.click(self.view.f.at(862, 1032, "cb"), delay=.55)
        self.hover(park, delay=.42)
        if read_preview() != (match, desired):
            raise GameError("unconfirmed", "Cannot confirm the new setting on the same battle preview.",
                            hint="Inspect the battle preview. Do not toggle again blindly.")
        return {"allow_spells": desired, "changed": True, "verification": "battle_preview"}

    def combat(self, decision):
        self.require("battle_result" if decision == "accept" else "battle")
        labels = {"auto": ("自动战斗",), "manual": ("手动战斗", "进入战斗"),
                  "retreat": ("撤退",), "accept": ("接受结果", "关闭", "继续", "确定", "接受")}
        targets = [s for s in self.view.f.crop(584, 1040, 1390, 1183, "cb", zoom=2.8)
                   if s.text in labels[decision]]
        if len(targets) != 1:
            raise GameError("not_found", "Cannot uniquely identify this battle control. Inspect the screen.")
        old = self.view.scene
        if self.before_order:
            self.before_order()
        self.click(targets[0].point, delay=1.2)
        if decision == "manual":
            self.reach("tactical", timeout=70, stable=2)
        elif decision == "auto":
            self.reach("battle_result", "event", "game_over", timeout=55, stable=2)
        else:
            self.wait_for(lambda v: v.scene not in {old, "unknown"}, timeout=25, stable=2)
        return {"button": targets[0].text, "verification": "screen_changed"}

    def tome(self, mode="select", name=None):
        from .vision import tome_info
        self.require("tome")
        before = tome_info(self.view.f)
        if not before["name"]:
            raise GameError("unreadable_tome", "Cannot read the current tome.")
        if mode in ("next", "previous"):
            controls = _tome_arrows(self.view.f)
            if not controls:
                raise GameError("unreadable_tome", "Cannot verify the tome header and both page arrows.")
            layout, (left, right) = controls
            self.click(self.view.f.at(right if mode == "next" else left, 1155, "cb"), delay=1.2)

            def changed(v):
                if v.scene != "tome" or _tome_arrows(v.f) != controls:
                    return False
                current = tome_info(v.f)["name"]
                return bool(current and normalized(current) != normalized(before["name"]))

            after = self.wait_for(changed, reason="No different tome observed on the same selection screen.")
            return {"previous": before["name"], "current": tome_info(after.f)["name"],
                    "layout": layout, "verification": "tome_changed"}
        if name and normalized(name) != normalized(before["name"]):
            raise GameError("tome_mismatch", "Highlighted tome is different.", current=before["name"])
        label = self.choose_label("选择")
        marker = self.mark()
        self.click(label.point, delay=2.35)
        self.receipt(marker, {"TPlayerUnlockGridSkillGroupAction"})
        self.reach("research", "map", "event", timeout=12, stable=2)
        return {"selected": before["name"], "verification": "screen_changed"}
