"""An offline notebook. All lesson fields are inert text, including frame names."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import unicodedata

from . import GameError
from .pve_lessons import PVE_LESSONS


# These IDs may have first belonged to a valid v1 local-only record.
# Preserve its local first revision and any subsequent optimistic edits.
_IMPORTED_BEFORE_BUNDLING = frozenset({
    "tactics.brutal.t02.contact", "tactics.hard.t25.ambush",
    "tactics.hard.t25.reinforcements", "tactics.hard.t28.hidden-guards",
    *(row["id"] for row in PVE_LESSONS),
})

_IMPORT_BYTES = 1024 * 1024
_STORE_BYTES = 8 * _IMPORT_BYTES
_ID = r"[a-z0-9][a-z0-9._-]{0,63}"
_SCREEN = r"[a-z][a-z0-9_]{0,47}"
_TAG = r"[\w][\w.-]{0,47}"
_FRAME = r"[\w-][\w.-]{0,119}\.png"
_FIELDS = {"id", "name", "screens", "tags", "trigger", "advice", "checks",
           "evidence", "exceptions", "frames", "counterexamples", "revision_note"}


def _check(condition, message):
    if not condition:
        raise GameError("lesson_invalid", message)


def _plain(value, field, size, *, empty=False, pattern=None):
    _check(type(value) is str and len(value) <= size, f"Invalid text or length for {field}.")
    _check(not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value),
           f"Control characters are not allowed in {field}.")
    value = value.strip()
    _check(empty or value, f"Missing text in {field}.")
    if pattern:
        _check(re.fullmatch(pattern, value), f"Invalid {field}.")
    return value


def _strings(value, field, count, size, *, optional=False, pattern=None):
    _check(type(value) is list and (optional or value) and len(value) <= count,
           f"Invalid list for {field}.")
    result = [_plain(v, field, size, pattern=pattern) for v in value]
    _check(len(set(result)) == len(result), f"Repeated value in {field}.")
    return result


def _paragraph(value, field):
    if type(value) is list:
        value = " ".join(_strings(value, field, 16, 2048))
    return _plain(value, field, 2048)


def _lesson(row):
    _check(type(row) is dict, "A lesson must be a JSON object.")
    row = dict(row)
    for alias, key in (("title", "name"), ("when", "trigger"), ("lesson", "advice")):
        if alias in row:
            _check(key not in row, f"Specify only one of {key} and {alias}.")
            row[key] = row.pop(alias)
    _check(row.keys() <= _FIELDS, "Unexpected lesson field.")
    screens = _strings(row.get("screens"), "screens", 24, 48, pattern=_SCREEN + r"|\*")
    _check("*" not in screens or len(screens) == 1, "Use * alone for all screens.")
    frames = _strings(row.get("frames", []), "frames", 64, 124, optional=True, pattern=_FRAME)
    _check(all(".." not in f and f.casefold() != "latest.png" for f in frames),
           "Use only stable frame names.")
    return {
        "id": _plain(row.get("id"), "id", 64, pattern=_ID),
        "name": _plain(row.get("name"), "name", 120),
        "screens": screens,
        "tags": _strings(row.get("tags"), "tags", 32, 48, pattern=_TAG),
        "trigger": _plain(row.get("trigger"), "trigger", 1024),
        "advice": _plain(row.get("advice"), "advice", 2048),
        "checks": _strings(row.get("checks"), "checks", 16, 512),
        "evidence": _paragraph(row.get("evidence"), "evidence"),
        "exceptions": _paragraph(row.get("exceptions"), "exceptions"),
        "frames": frames,
        "counterexamples": _strings(row.get("counterexamples", []), "counterexamples",
                                    32, 1024, optional=True),
        "revision_note": _plain(row.get("revision_note", ""), "revision_note", 512, empty=True),
    }


def _unique_object(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), "Repeated JSON field.")
    return obj


def _read(path, limit):
    try:
        _check(path.is_file(), "Expected a regular JSON file.")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        _check(len(raw) <= limit, "Lesson file exceeds its byte limit.")
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                          parse_constant=lambda _: _check(False, "Invalid JSON number."))
    except (ValueError, RecursionError, OSError) as exc:
        raise GameError("lesson_invalid", "Cannot read UTF-8 lesson JSON.") from exc


def _path(paths):
    return Path(paths.local) / "lessons.json"


def _load(path):
    # Keep each revision in order. Only local revisions are persisted.
    entries = {}
    for row in _BUILTINS:
        item = _lesson(row)
        _check(item["id"] not in entries, "Duplicate built-in lesson.")
        entries[item["id"]] = [dict(item, source="builtin", revision=1)]
    try:
        if path.is_symlink():
            raise GameError("lesson_store", "The local lesson store must be a regular file.")
        if not path.exists():
            return entries
        data = _read(path, _STORE_BYTES)
        _check(type(data) is dict and data.keys() == {"version", "history"}
               and type(data["version"]) is int and data["version"] == 1
               and type(data["history"]) is list, "Invalid lesson store.")
        for row in data["history"]:
            _check(type(row) is dict and row.keys() == _FIELDS | {"revision"},
                   "Invalid saved lesson fields.")
            revision = row.pop("revision")
            item = _lesson(row)
            versions = entries.setdefault(item["id"], [])
            if (revision == 1 and len(versions) == 1 and versions[0]["source"] == "builtin"
                    and item["id"] in _IMPORTED_BEFORE_BUNDLING):
                # An earlier manual import owns revision 1. Keep its history
                # and optimistic revision checks intact across the upgrade.
                versions.clear()
            _check(type(revision) is int and revision == len(versions) + 1,
                   "Invalid lesson revision.")
            if versions:
                _check(item["revision_note"] and
                       set(versions[-1]["counterexamples"]) <= set(item["counterexamples"]),
                       "Missing revision note or prior counterexample.")
            versions.append(dict(item, revision=revision, source="local"))
    except (OSError, GameError) as exc:
        raise GameError("lesson_store", "Check the local lesson store. It was left unchanged.",
                        path=str(path)) from exc
    return entries


def catalog(paths) -> list[dict]:
    """Return the current revision of each lesson. Reads never create directories."""
    return [versions[-1] for versions in _load(_path(paths)).values()]


def history(paths, lesson_id) -> list[dict]:
    """Return oldest to newest revisions, including the built-in version if any."""
    key = _plain(lesson_id, "id", 64, pattern=_ID)
    return _load(_path(paths)).get(key, [])


def _fold(text):
    return unicodedata.normalize("NFKC", text).casefold()


def search(paths, screen=None, tags=(), text="", limit=4) -> list[dict]:
    """Filter by screen, any requested tag and all literal words. Never run lesson text."""
    _check(type(limit) is int and 1 <= limit <= 50, "limit must be an integer from 1 to 50.")
    if screen is not None:
        screen = _plain(screen, "screen", 48, pattern=_SCREEN)
    if type(tags) is str:
        tags = tags.split(",") if tags.strip() else []
    _check(type(tags) in (list, tuple) and len(tags) <= 32, "Invalid tags.")
    wanted = {_fold(_plain(tag, "tag", 48, pattern=_TAG)) for tag in tags}
    words = set(_fold(_plain(text, "text", 512, empty=True)).split())
    matches = []
    for item in catalog(paths):
        direct = screen is not None and screen in item["screens"]
        if screen is not None and not direct and "*" not in item["screens"]:
            continue
        overlap = len(wanted.intersection(map(_fold, item["tags"])))
        if wanted and not overlap:
            continue
        title = _fold(item["id"] + " " + item["name"] + " " + " ".join(item["tags"]))
        body = _fold(" ".join([item["trigger"], item["advice"], item["evidence"],
                               item["exceptions"], item["revision_note"], *item["checks"],
                               *item["counterexamples"], *item["frames"]]))
        if not all(w in title or w in body for w in words):
            continue
        rank = (direct, overlap, sum(w in title for w in words), item["source"] == "local")
        matches.append((rank, item))
    matches.sort(key=lambda pair: pair[0], reverse=True)
    # A user can have imported the practice-machine report before it became a
    # built-in lesson. Keep that user's wording and count the encounter once.
    if any(item["id"] == "lab67.b01.contact" and item["source"] == "local" for _, item in matches):
        matches = [(rank, item) for rank, item in matches
                   if item["id"] != "tactics.brutal.t02.contact" or item["source"] == "local"]
    return [item for _, item in matches[:limit]]


def _update(entries, rows, replace):
    added, updated = [], []
    for row in rows:
        _check(type(row) is dict, "Expected a lesson object.")
        key = _plain(row.get("id"), "id", 64, pattern=_ID)
        _check(key not in added and key not in updated, "Repeated lesson id in one import.")
        versions = entries.setdefault(key, [])
        if versions and not replace:
            raise GameError("lesson_exists", "Use replace and give a revision_note.", id=key)
        if "expected_revision" in row:
            expected = row.pop("expected_revision")
            _check(type(expected) is int and expected >= 0, "Invalid expected_revision.")
            if expected != len(versions):
                raise GameError("lesson_revision", "The lesson revision changed.",
                                id=key, revision=len(versions))
        if versions:
            previous = versions[-1]
            _plain(row.get("revision_note"), "revision_note", 512)
            # A counterexample can be appended without copying or modifying the advice.
            if row.keys() == {"id", "revision_note", "counterexamples"}:
                _check(row["counterexamples"], "An example is required.")
                row = {**{k: previous[k] for k in _FIELDS}, **row}
            item = _lesson(row)
            examples = dict.fromkeys(previous["counterexamples"] + item["counterexamples"])
            _check(len(examples) <= 32, "Too many counterexamples.")
            item["counterexamples"] = list(examples)
            updated.append(key)
        else:
            item = _lesson(row)
            added.append(key)
        versions.append(dict(item, source="local", revision=len(versions) + 1))
    return added, updated


def learn(paths, file, replace=False) -> dict:
    """Validate a JSON object or array. Commit all entries together or none of them."""
    _check(type(replace) is bool, "replace must be a boolean.")
    _check(isinstance(file, (str, os.PathLike)), "Expected the path of a JSON file.")
    rows = _read(Path(file), _IMPORT_BYTES)
    rows = [rows] if type(rows) is dict else rows
    _check(type(rows) is list and 1 <= len(rows) <= 128, "Import 1 to 128 lessons at once.")
    path = _path(paths)
    # Exclusive creation also locks the read-modify-write cycle against a second writer.
    pending = path.with_suffix(".json.pending")
    owned = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with pending.open("xb") as out:
            owned = True
            entries = _load(path)
            added, updated = _update(entries, rows, replace)
            records = [{k: v for k, v in item.items() if k != "source"}
                       for versions in entries.values() for item in versions
                       if item["source"] == "local"]
            payload = json.dumps({"version": 1, "history": records}, ensure_ascii=False,
                                 indent=2).encode("utf-8") + b"\n"
            _check(len(payload) <= _STORE_BYTES, "Local lesson store would exceed its byte limit.")
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(pending, path)
        owned = False
    except FileExistsError as exc:
        raise GameError("lesson_busy", "Check for a pending lesson import.", path=str(pending)) from exc
    except OSError as exc:
        raise GameError("lesson_store", "Could not save lessons.", path=str(path)) from exc
    finally:
        if owned:
            try:
                pending.unlink(missing_ok=True)
            except OSError:
                pass  # Leave this pending file intact. Subsequent imports will stop safely.
    return {"added": added, "updated": updated, "total": len(entries), "path": str(path)}


# Evidence references are labels only. No source screenshots are needed at run time.
_BUILTINS = [
    {
        "id": "focus-fire",
        "name": "开荒先看谁会被集火",
        "screens": ["battle", "army"],
        "tags": ["combat", "attrition", "poison", "frontline"],
        "trigger": "预览显示低风险，但己方只有少数能接战的单位，敌人有多支能集中火力或叠加持续伤害的单位。",
        "advice": "先找出最容易被围攻的前排。若它倒下就得中断开荒，且目标不紧迫，换近处能安全练级的目标，或先恢复再来。只有新兵赶得上或城址本身值得开发时才提前投入。",
        "checks": [
            "对照敌人数量、当前血量与前排能否轮换。",
            "估算绕路的时间和补回前排的时间，若绕路代价更高就重算。",
            "战后记下最低血量与实际损失，留作下次遇到相近阵容时的依据。",
        ],
        "exceptions": "必须守城、援军赶不及或有明确的控场与解毒办法时，重新评估当场作战。两场战力和阵容都变了，不能从本例推导必胜比例。",
        "evidence": "困难主局。第 4 回合放弃的试错中，铁矿预览为 280 对 225，自动和同场手动重试都损失两名水兵。正式路线第 4 回合绕开，第 12 回合六人队以 505 对 255 清矿，零阵亡，一名水兵仍受重伤。",
        "frames": ["t4foe.png", "t4res.png", "t4manualres.png", "t4backsite.png", "t12guard.png", "t12auto.png"],
    },
    {
        "id": "outposts",
        "name": "把建城加速的等待时间也算进去",
        "screens": ["map", "empire", "cities"],
        "tags": ["expansion", "outpost", "imperium", "growth"],
        "trigger": "已有可守的哨站，帝权即将够升城，科技树里又有能省工期或增加初始人口的选项。",
        "advice": "分别算立即升城和先买科技两条路线的落城回合。把等科技、重新攒升城费、建城工期都算上。先确认城址、发展金与守备，再按剩余建城次数计算实际节省的工期和新增人口。比较整合附庸或攻取邻城。",
        "checks": [
            "核对科技解锁条件、帝权库存与净收入、可用城位。",
            "写下两条路线最早能开工和完工的回合，别把没有攒够的帝权提前花掉。",
            "以实际工期和落城人口核对收益，首城延误时再判断后续城能否补回。",
        ],
        "exceptions": "对手可能抢地、急需边境补给或额外城位尚未落实时，先保住关键城址。如果为了科技等的时间超过省下的工期，首座新城可能更晚落地。",
        "evidence": "困难主局。正式路线第 5 回合南哨站显示 200 帝权、3 回合。第 9 回合先付 100 帝权买丰硕整合，再付 200 升城。芬斯特丹第 10 回合以 2 人口成立。东哨站第 14 回合开始升城，莫奈港第 15 回合也以 2 人口成立。没有实测提前升南城的另一条路线。",
        "frames": ["t5out.png", "t9emp.png", "t9second.png", "t10new.png", "t14found.png", "t15monet.png"],
    },
    {
        "id": "province-cost",
        "name": "并省前同时看建造优惠和稳定度",
        "screens": ["city", "construction"],
        "tags": ["city", "province", "boost", "stability", "research"],
        "trigger": "城市刚增长人口，有多个行省可并，或当前建筑只差一项加速条件。",
        "advice": "初期优先比较能促建的农场、林场与采石场，同时为研究站留地。再看稳定度、威胁和宣称，关键材料与唯一通路可评估承担争议的代价。比较实际返金、提前完工的收益以及全城可能损失的产出。",
        "checks": [
            "并省前记录目标建筑进度、剩余回合、库存、稳定度和实际产出。",
            "并省后检查队列、库存是否变化，再核对知识、金和法力净收入。",
            "若出现持续减产，比较补稳定的成本和一次性返金。",
        ],
        "exceptions": "关键资源急需、行省受到侵扰、并入会造成外交代价或稳定度下降时，逐项比较。相同的返金数并不适用于其他价格和建筑。",
        "evidence": "困难主局。正式路线第 5 回合农场令工坊退 18 金，第 17 和 22 回合林场令图书馆各退 18 金。第 12 回合并研究站后首都稳定度为 −10，知识产出由 60 降至 58。第 21 回合芬斯特丹并省后帝国知识由 90 降至 87，原因没有单独测定。",
        "frames": ["t5farm.png", "t12annex.png", "t17forest.png", "t17production.png", "t21shore.png", "t22capital.png", "t22annex.png"],
    },
    {
        "id": "rush-window",
        "name": "催建市政厅前算首名主力何时到前线",
        "screens": ["city", "construction", "recruitment"],
        "tags": ["economy", "rush", "recruitment", "timing"],
        "trigger": "核心兵种需要更高阶市政厅，现有金币能提前完工，但招募队列可能仍被占用。",
        "advice": "比较两种情况下的最早开训、出城与会师回合。若提前完工确实赶得上关键战斗，且有钱支付新兵和后续维护，再考虑催建。",
        "checks": [
            "看当前兵剩余训练时间、所需募役及升级前后的有效队列。",
            "预留单位价格、提前承担的维护与集结时间。比较只催建待进化兵能否赶上同一批练级机会。",
            "若两条路线赶上的是同一场战斗，重新判断催建是否值得。",
        ],
        "exceptions": "队列一直占满、缺募役、会师路线太长或加速后买不起目标单位时，早解锁未必早参战。若升级本身另有紧迫用途，可分开估值。",
        "evidence": "困难主局。正式路线第 14 回合先付 400 金排行会大厅。第 20 回合再付 280 金完成，另付 70 金排铁匠铺、140 金排银弹射手，余 35 金。蟹还占 1 回合，射手排在它后面。第 22 回合射手仍需 5 回合。未比较自然完工的实战结果。",
        "frames": ["t14cap.png", "t18cap.png", "t20rush.png", "t20silver.png", "t21crab.png", "t22capital.png"],
    },
    {
        "id": "crab-supply",
        "name": "按入队时间和资源余量选召唤或募蟹",
        "screens": ["spells", "recruitment"],
        "tags": ["summon", "water", "recruitment", "mana", "crab"],
        "trigger": "需要闪电符文蟹，主队附近有可施法水域，或城市已经能在募兵列表中选到蟹。",
        "advice": "急需前排且水面召唤已经给出蟹时，把准备费、选择费和后续维护一起核算。若城市能定向招蟹，加算便宜催建能否多参加几次练级。当前六人已经足够时保留不增兵的选项。",
        "checks": [
            "确认召唤候选和单独选择价，或确认本城招募选项确实可用。",
            "检查召唤后法力余额是否还够关键战斗和附魔。",
            "把新兵出城及到达主队的回合分别记下，复核实际入队速度。",
        ],
        "exceptions": "水域候选会变化，不能预先把目标单位算进阵容。补位单位还会占用过渡兵名额。缺法力或缺队列时按本局实际限制取舍。",
        "evidence": "困难主局。正式路线第 6–7 回合首只蟹花 60 法力准备、另付 80 选择，当回合合流。第 7–8 回合第二次准备及选择合计 100 法力，选择了霜冻鳐鱼。第 17 回合黄金之门定向募蟹花 80 金，面板 4 回合，第 21 回合实到巢穴。",
        "frames": ["t6cast.png", "t7crab.png", "t7join.png", "t8choose.png", "t8squad.png", "t17crab.png", "t18cap.png", "t21nestresult.png"],
    },
    {
        "id": "reinforce",
        "name": "援军先就位，再按实际参战名单决战",
        "screens": ["army", "battle"],
        "tags": ["reinforcement", "movement", "battle", "regroup"],
        "trigger": "主队与援军分开行军，新兵正赶往主队，或换回合后目标附近的守军发生变化。",
        "advice": "先调援军到能支援目标的位置，再由主力预览进攻。逐行核对两边参战单位，遗漏关键单位时先调整位置。能否一同参战从预览判断，战后再按移动力和带队技能合队。",
        "checks": [
            "核对当前被选中的是主队还是援军，再查移动力和实际可达位置。",
            "确认预览内关键英雄及目标兵种都到场，按当前预览重新清点敌方单位。",
            "用结算阵容复核有无漏援、重伤和损失。",
        ],
        "exceptions": "仅在有安全路径、增援规则允许时这样做。孤立侦察兵不主动发起战斗，新兵只向主力集结。过期的战力预览无法保证下回合阵容。",
        "evidence": "困难主局。正式路线第 20 回合祭司单队悬停为 165 对 595，未打。第 21 回合守军已变，主队、祭司、新蟹以 6+1+1 增援，923 对 305。战后祭司和新蟹合队。第 22 回合先移援军再以 6+2 参战，871 对 300。两场均零阵亡。",
        "frames": ["t20nest.png", "t21preview.png", "t21nestresult.png", "t21merge.png", "t22regroup.png", "t22pre.png", "t22result.png"],
    },
    {
        "id": "leader-fit",
        "name": "把带队技能和装备配给实际参战者",
        "screens": ["hero", "hero_skills"],
        "tags": ["hero", "skills", "equipment", "animals", "upkeep"],
        "trigger": "英雄升级、取得装备、换带队者，或队伍里增加了动物等特定单位。",
        "advice": "分别检查英雄等级、可用点数和已学技能。先补职责需要的生存、治疗、输出或控制。再查谁实际带队、受益单位有多少，比较带队增益的边际价值。将闲置防具分给经常承伤的英雄，并核对装备后的面板。",
        "checks": [
            "复核标志栏、普通技能前置与剩余点数。分开记录解锁、选择和实际学习。",
            "查技能说明中受益的单位类型以及它们所在的编队。",
            "装备或加点后核实生命、防抗和收支变化。若同时改了多项，只记录整体变化。",
        ],
        "exceptions": "同场增援的另一队不能假定共享所有带队技能。若受益单位很少、近期要拆队或英雄很少承伤，另选更适合其职责的技能和装备。",
        "evidence": "困难主局。正式路线第 10 回合海雷因升 4 级，第 14 回合升 5 级后一次花两点。第 15 回合缴获坚防盔，第 20 回合才戴上，生命上限 80→90。第 21 回合清巢后仅余 39/90，随后学习后勤训练和战群领袖，面板金、法力净收入各升 6。两项技能各自的贡献没有单独测定。",
        "frames": ["t10auto2.png", "t14skills.png", "t14h5.png", "t15get.png", "t20level.png", "t21xp.png", "t21sig275.png", "t21pack.png", "t21arm.png"],
    },
    {
        "id": "spell-budget",
        "name": "给施法留出准备时间和生效后的维护费",
        "screens": ["spells", "unit_enchant", "race_transform", "race_transform_result", "unit_enchant_result"],
        "tags": ["magic", "research", "mana", "enchantment", "casting"],
        "trigger": "关键转换或单位附魔刚研究完成，近期有战斗，法力、施法点或维持费可能限制连续施法。",
        "advice": "倒推哪一场战斗需要效果，分别检查研究、准备和生效三个阶段。准备时记一次性扣款，施放时查目标、实际受益人数及净收入。下一次施法按已到账资源预算。",
        "checks": [
            "查看当前法术是可研究、可准备、已就绪还是已生效。",
            "记录实际目标与准备前后的库存，确认没有重复扣款。",
            "生效后分开记录库存和净收入，再检查下一战可用法力是否达标。",
        ],
        "exceptions": "不同法术的选择费、目标、持续维护和生效条件不同。附魔显示值与净收入变化不一致时，保留两套读数，不从一次差额推算固定公式。",
        "evidence": "困难主局。正式路线「动物亲族」第 11 回合研究完成，第 17 回合花 150 法力准备，第 19 回合完成转换。「狂热军团」第 19 回合研究完成，第 20 回合准备扣 80，第 21 回合生效。面板维持费 8，法力净收入从 +36 到 +27。随后悬赏 200 到账，才花 90 准备令状。",
        "frames": ["t11spell.png", "t17animal2.png", "t19change.png", "t19confirm.png", "t20spell.png", "t21zeal.png", "t21applied.png", "t21cleared.png", "t22.png"],
    },
    {
        "id": "tactics.brutal.t02.contact",
        "name": "接近资源点后重数守军，给斥候留退路",
        "screens": ["army", "battle"],
        "tags": ["侦察", "接战", "守军", "撤退", "移动点", "蜘蛛", "战前判断"],
        "trigger": "远端预览看似稳妥，接近后出现额外敌卡、眼形标记或新的风险提示。",
        "advice": "靠近前先给撤回安全格留足移动点。到战前界面重数双方卡片与援军，检查新敌人的控制与位移技能，再决定是否开战。",
        "checks": [
            "记录远端旗号、目标及整队剩余移动点。移开提示框再数战前卡片。",
            "悬停高阶敌人，检查巨网和跳跃能否威胁后排。",
            "先看撤退是否可用。撤回后复核站位、移动余量和同一目标的预估。",
        ],
        "evidence": "野蛮练习局 lab67 T2 B01。远端旗号 2，预估 290 对 130。战前 290 对 395，四张敌卡，四阶猎人蜘蛛女族长有巨网和跳跃。撤回前后四人移动点均为 14、12、12、14，整队余 12/40。行军后取消，未进战术轮。",
        "exceptions": "眼形标记与预估变化同时出现，成因仍需核实。撤回后停在邻格，不能把行军耗掉的移动点算成撤退费用。",
        "counterexamples": ["同次遭遇撤回地图后，邻格再探已显示 290 对 395。"],
        "frames": ["B01-stable.png", "B01-before.png", "B01-matriarch.png", "B01-withdraw.png", "B01-post.png"],
    },
    {
        "id": "tactics.hard.t25.reinforcements",
        "name": "分开核对选中队伍与参战援军",
        "screens": ["army", "event", "battle"],
        "tags": ["战力", "增援", "援军", "预估", "剧情", "识别", "战前判断"],
        "trigger": "多支友军接近同一目标，选中队伍的数字与攻击预览不同，或预览一侧缺数。",
        "advice": "先看攻击提示中的双方总数，再核对剧情选项和战前名单。有一侧读不清时保留未知，复核当前名单和真正会参战的增援。",
        "checks": [
            "分开记选中队伍的人数、战力和同一目标的地图预览。",
            "若触发事件，检查攻击选项的参战规模与品性等代价。",
            "战前逐排数双方单位卡，检查援军是否参战。",
        ],
        "evidence": "主局困难 T25 飞禽战。选中三人队战力 450，地图、剧情攻击选项和战前均为 1149 对 335。攻击代价为品性减 5。战前己方两排共 6 加 3 人，敌方 5 人。记录第 1604 行左侧漏读，第 1614 行读出双方总数。",
        "exceptions": "这次三处画面数值一致。若画面确实显示变化，先复查目标、守军与援军，不能把所有差别归因于识别。",
        "frames": ["t25bird.png", "t25fightoption.png", "t25vs1.png"],
    },
    {
        "id": "tactics.hard.t25.ambush",
        "name": "手动侦察先看侵扰范围，拾取前停下观察",
        "screens": ["map", "army", "battle", "tactical", "tactical_retreat", "battle_result"],
        "tags": ["使者", "侦察", "手动侦察", "自动探索", "侵扰", "拾取", "伏击", "克拉肯", "撤退", "战损"],
        "trigger": "使者接近侵扰范围、巢穴或水面拾取物，或单支侦察部队遭伏击。",
        "advice": "避免让斥候自动探索危险区域。手动分段探路，先看侵扰范围、巡逻敌军和退路。拾取前停下观察事件预警与相邻格，风险不清就绕开。",
        "checks": [
            "核对自动探索状态、下一段路线和停留格。克拉肯事件期间也要检查地下水域。",
            "遭遇后查看战前撤退按钮的明暗及提示。可读文字不能证明按钮可用。",
            "在撤退格确认窗先数剩余友军。最后一支单位撤离会判负。",
            "记录本场损失，再查后续城市名册，核实该单位的长期去向。",
        ],
        "evidence": "主局困难 T25。不羁克拉肯事件警告拾取有伏击风险。单名使者遇三只克拉肯，30 对 255。记录第 1716 行有撤退文字，图中按钮灰暗。战术第 2 轮末队撤离，结算战败，己损 1、敌损 0。",
        "exceptions": "仅凭本场截图无法确认触发伏击的具体一步。撤退警告列出死亡或被打散后重现两种可能，战损 1 不能证明永久死亡。",
        "frames": ["t25kraken.png", "t25scoutambush.png", "t25retreatbutton.png", "t25escq.png", "t25escapeend.png"],
    },
    {
        "id": "tactics.hard.t28.hidden-guards",
        "name": "按资源种类和可见守军阶级总和排查隐身单位",
        "screens": ["map", "army", "battle", "battle_result"],
        "tags": ["守军", "隐身", "侦察", "资源点", "法力点", "魔法材料", "阶级", "珍珠礁盘", "战前判断"],
        "trigger": "从远处查看资源点，能看到的守军比同类地点少，或可见单位的阶级总和偏低。",
        "advice": "按玩家经验，法力点守军可能偏弱，魔法材料守军可能偏强。先按资源种类比较相近条件下的可见单位和阶级总和。若差距异常，预留隐身守军的可能性，再靠近复查。",
        "checks": [
            "记下资源种类、难度、回合、可见单位数与每个单位的阶级。看不清的阶级留空。",
            "记录远端与邻格的预览。接战后逐张检查眼形标记、新增单位、地形和双方援军。",
            "用实际战前名单决定是否交战。战后把预估、实际人数和反例一起留档。",
        ],
        "evidence": "主局困难 T28 珍珠礁盘。记录第 1929 行同一目标远端预览 680 对 140，战前为 680 对 345。战前图中敌方有五张一阶卡，第 2、3、5 张有划线眼形标记。结算己方六人无损、敌方损失五人。",
        "exceptions": "资源强弱是玩家经验假设。单次遭遇无法证明固定阶级总和、隐藏人数或战力门槛，也无法单凭眼形图标断定隐身。难度、地形、援军及识别缺数均需复查。",
        "counterexamples": ["困难 T25 飞禽战的地图、剧情和战前预估一致。选中队伍与参战总数的差异来自援军。"],
        "frames": ["t28pearl.png", "t28-b1outcome.png", "t25bird.png", "t25vs1.png"],
    },
    {
        "id": "tactics.hard.t04.risk",
        "name": "低风险矿点也可能带走两名水兵",
        "screens": ["battle", "tactical", "battle_result", "army"],
        "tags": ["手战", "开荒", "水兵", "失血", "剧毒喷吐", "战前判断", "manual", "tactics"],
        "trigger": "四人主队已有伤员，准备打带多队远程或持续伤害的守军。",
        "advice": "先看每队血条和能同时攻击伤员的敌人数。接战前就挑出伤员的退路。若退路仍在敌方射界内，考虑先恢复、增援或换目标。",
        "checks": [
            "在战略图确认己方实际生命、援军能否参战和守军组合。",
            "首轮逐一看敌方技能，圈出能越过前排击中伤员的威胁。",
            "结算分开记阵亡与重伤，再看下一仗是否需要休整。",
        ],
        "exceptions": "这一次战斗只能说明低风险也会减员，不能据此推算胜率或安全战力比。 第 12 回合的回访超出前十回合，阵容和双方战力已改变。",
        "counterexamples": [
            "work/war/progress.md 记载困难第 3 回合 290 对 180 自动全存但一人重伤。只计死亡会漏掉下一战的风险。",
        ],
        "evidence": "主局困难，战略第 4 回合，离线复盘。work/war/frames/settings1.png、t4foe.png 显示 280 对 225，低风险，四对四。 work/war/frames/t4foot2.png 战术第 1 轮可见一名水兵 34/80。t4rd7b.png 显示蹒跚幼体有剧毒喷吐。t4manualres.png 记录手战胜利、两水兵阵亡。 work/war/progress.md 记载先自动战斗后手动重试，主线随后绕行。两次结算来自同一遭遇。",
        "frames": ["settings1.png", "t4foe.png", "t4foot2.png", "t4rd7b.png", "t4manualres.png"],
    },
    {
        "id": "tactics.hard.t04.slot-shift",
        "name": "解围后重新看技能栏，同一英雄的快捷键会变",
        "screens": ["tactical"],
        "tags": ["手战", "快捷键", "技能栏", "控制区", "悬赏目标", "指挥", "manual", "tactics"],
        "trigger": "友军消灭紧贴英雄的敌方单位，或目标和站位发生变化后切回英雄。",
        "advice": "先用当前图标认出技能，再悬停核对名称、行动点、射程和目标。施放前再看一次准星与高亮格，防止按到相邻技能。",
        "checks": [
            "核对英雄名、选中光圈和剩余行动点。",
            "看技能栏是否多出靴子图标，重新读槽号。",
            "悬停确认本次技能文字，选技能后检查预览再下令。",
        ],
        "exceptions": "这组图确认了槽位变化，无法单凭两帧推出每种状态的触发条件。 旧记录第 306 行把 34/80 读成 4/8。生命异常时请看原图，当前代码已增加截断检查。",
        "evidence": "主局困难，战略第 4 回合战术第 7 轮，离线复盘。work/war/frames/t4rd7b.png 的英雄 34/80、3 点行动，面前有 6/65 的幼体，靴子占第 3 格，骷髅和号令图标在 6、7。 work/war/frames/t4rd7c.png 为同轮同英雄，同为 34/80 与 3 点行动，技能栏已去掉靴子，光芒闪电在 3，骷髅和号令图标在 5、6。work/war/records.jsonl 第 313–316 行悬停确认悬赏目标与指挥。",
        "frames": ["t4rd7b.png", "t4rd7c.png"],
    },
    {
        "id": "tactics.hard.t04.ability-vs-spell",
        "name": "分清英雄的悬赏目标与战斗法术标记悬赏",
        "screens": ["tactical"],
        "tags": ["手战", "行动点", "光芒闪电", "悬赏目标", "标记悬赏", "法力", "manual", "tactics"],
        "trigger": "领袖和友军准备集中攻击同一个目标，英雄栏或右下角有悬赏图标。",
        "advice": "先看英雄的悬赏目标能否够到。若能用，施放后再读行动点和攻击预览。需要额外刻记时另看战斗法术标记悬赏的费用与效果，分两笔记录。",
        "checks": [
            "先辨认英雄技能栏和右下角战斗法术，分别确认名称、消耗与效果。",
            "核对敌人脚下的格子、预览名称和目标标志。",
            "每次施放后核对是否仍选中英雄、行动点、法力、施法点和目标状态。",
        ],
        "exceptions": "第 7 轮记录支持英雄使用悬赏目标后仍能发动攻击，未证实两种悬赏伤害相同、可叠加或一定能命中。 本战第 7 轮的指挥只有提示文字，尚无刷新友军后再次开火的实测。",
        "evidence": "主局困难，战略第 4 回合，离线复盘。work/war/frames/t4mark.png 战术第 2 轮显示标记悬赏附加 3 层刻记，持续 3 回合。work/war/records.jsonl 第 230–232 行施法点由 45/45 到 30/45，法力由 196 到 186。 战术第 7 轮 work/war/frames/t4rd7c.png 及 work/war/records.jsonl 第 313–318 行，悬赏目标指向同一格，动作 114 后英雄仍 3 点行动，并出现光芒闪电 ×3 预览。随后动作 115 为另一次能力使用。",
        "frames": ["t4mark.png", "t4rd7c.png"],
    },
    {
        "id": "tactics.hard.t04.combined-order",
        "name": "近战回执只见移动，先看目标和当前选中单位",
        "screens": ["tactical"],
        "tags": ["手战", "近战", "反击", "自动切换", "unconfirmed", "回执", "manual", "tactics"],
        "trigger": "下达近战攻击后报告 unconfirmed，或看到移动记录却未收到预期的攻击回执。",
        "advice": "停止追加命令，待动画结束后观察原目标格、己方终点、剩余行动点和当前选中单位。若已经换人，先重新选取和判断。禁止沿用旧格直接重发。",
        "checks": [
            "下令前核对预览中攻击次数、反击及预计停留格。",
            "遇到 unconfirmed 查看 input_sent、seen、history --tactical 和新截图。",
            "区分目标仍存、目标消失、单位切换三种现象，未能确认因果时只写可见变化。",
        ],
        "exceptions": "移动回执本身无法证明攻击命中，也无法确认是哪次伤害击杀。 新战局只借鉴复核步骤，不复用任何坐标或动作编号。",
        "evidence": "主局困难，战略第 4 回合战术第 3 轮，离线复盘。work/war/frames/t4m3c.png 显示水兵预览近战攻击 ×2、37 与反击。 work/war/records.jsonl 第 243 行显示 input_sent 为真，seen 有动作 52 TUnitPathMoveAction，结果 unconfirmed。第 244 行及 work/war/frames/t4m3d.png 已选中雇工，蜘蛛不再是原格中的活目标，另三目标标出 65%、50%、25%。",
        "frames": ["t4m3c.png", "t4m3d.png"],
    },
    {
        "id": "guard.trespass",
        "name": "遇到非法入侵警告就停下行军",
        "screens": ["trespass", "army"],
        "tags": ["movement", "border", "diplomacy", "guard", "越境"],
        "trigger": "行军后出现「你即将非法入侵」及「通行」「取消」两项，背景仍可看见军队。",
        "advice": "中断后续右键和行军队列。先核实边界归属、通行权与外交后果，再由玩家决定通行或取消。恢复时重新看选中的军队与剩余路径。",
        "checks": [
            "检查前景警告和两个按钮，不能只看底部军队条。",
            "在决策结束前暂停移动、结束回合与批量指令。",
            "确认弹窗消失，重新核对行军目标和路径。",
        ],
        "exceptions": "已有通行权也要核对本次提示对应的目标势力。仅凭出现领土着色无法断定已经越境。",
        "evidence": "困难主局正式路线第 23 回合，水上行军弹出非法入侵警告。旧识别仍报告军队场景，玩家取消后才继续。",
        "frames": ["t23sea.png"],
    },
    {
        "id": "guard.army-row",
        "name": "新兵出城后按实际行重新核对选中的军队",
        "screens": ["armies", "army"],
        "tags": ["movement", "recruitment", "selection", "ocr", "新兵"],
        "trigger": "新兵入列、军队拆合或军队面板有折行，行号和上次记录对不上。",
        "advice": "先按画面从上往下数每一行。选中后对照单位头像、战力、移动力与所在位置。任何一项不符就停止行军，重新确认目标。",
        "checks": [
            "核对可见行数和行号，有缺口时不要把后面一行顺次提前。",
            "比较移动力、头像和所在城附近的地形，排除同名或单兵侦察队。",
            "下达移动前再核对选中面板。",
        ],
        "exceptions": "排序与移动力会变化。第三行、战力 90 和 40/40 只适用于这组截图，不能作为下次选择的固定规则。",
        "evidence": "困难主局正式路线第 21 回合，军队面板五行中的第三行是新蟹，旧识别漏掉折行后把第一支侦察队排成第三行。独立选中后新蟹显示 40/40、战力 90。",
        "frames": ["t21units.png", "t21crab.png", "t21join.png"],
    },
    {
        "id": "guard.cast-stage",
        "name": "转换与单位附魔超时后先辨认确认页和结算页",
        "screens": ["race_transform", "race_transform_result", "unit_enchant", "unit_enchant_result", "unknown"],
        "tags": ["casting", "enchantment", "timeout", "guard", "转换", "附魔"],
        "trigger": "施法或确认后界面仍在过渡，或回执为 timeout、unknown 且输入已经发出。",
        "advice": "暂停重发，核对法术名、目标和按钮。转换或附魔按钮还在时先确认目标和费用，只有继续按钮时先核对生效文字。画面仍不明确就再观察。",
        "checks": [
            "分清目标选择、动画、效果结算和返回地图四个阶段。",
            "核对受益种族或单位、维持费和收支。",
            "看清生效文字及继续按钮后再关闭结果页。",
        ],
        "exceptions": "召唤等法术可能进入地图选点。只有动画、超时或按钮消失时，生效状态仍记为未知。",
        "evidence": "困难主局正式路线第 19 回合动物亲族经过转换选择和动画。第 21 回合狂热军团、第 23 回合赏金猎人令状各有附魔结算，令状已生效时旧回执仍为超时。",
        "frames": ["t19change.png", "t19confirm.png", "t19harbor.png", "t21zeal.png", "t21applied.png", "t23writ.png"],
    },
    {
        "id": "guard.losses",
        "name": "逐排核对参战名单，结算缺证据时保留未知",
        "screens": ["battle", "battle_result"],
        "tags": ["combat", "reinforcement", "losses", "ocr", "战损"],
        "trigger": "预览或结算里有多排援军，或只有战力数字、胜负文字而损失标记不清。",
        "advice": "分别核对左右阵容、各排单位数与阵亡标记。预览只记参战人数。结算只按可辨认的损失记数。悬停复核深色英雄卡、俘虏和伤员，英雄阵亡时先保留重试机会。",
        "checks": [
            "先确认当前是战前预览还是战后结算。",
            "逐排数头像并对比实际增援，留意英雄与单兵另占一排。",
            "分开记录阵亡、被俘、溃逃、重伤和无法判断的格子。未知不得填零，剩余战力不能证明还能参战。",
        ],
        "exceptions": "不同阶段的战力可能变化，不能用战力差换算阵亡人数。自动与手动重试属于同一遭遇时不要重复累计损失。",
        "evidence": "困难主局第 4 回合放弃的铁矿试错中，自动与手动重试均显示两名水兵阵亡。正式路线第 21、22 回合均有八人分排参战，结算无阵亡。",
        "frames": ["t4foe.png", "t4res.png", "t4manualres.png", "t21nestresult.png", "t22pre.png", "t22result.png"],
    },
    {
        "id": "guard.turn-reading",
        "name": "回合突然倒退时先核实是否漏读数字",
        "screens": ["map", "army"],
        "tags": ["turn", "ocr", "guard", "回合"],
        "trigger": "同一路线的回合数突降、增位，或无法确认当前是哪个回合。",
        "advice": "保留异常读数，用同帧完整回合区和另一范围复核。若不能一致确认，暂停依赖回合的动作，重新看当前画面。",
        "checks": [
            "核对是否刚刚读档、切换战局或进入战术战斗。",
            "对照完整数字区域和相邻已知回合。",
            "未确认时不要自动补十位或推进回合。",
        ],
        "exceptions": "读档、切换战局和战术轮次都可能导致数字变小。上一张图的数字只能用来发现异常。",
        "evidence": "困难主局正式路线第 18 回合，旧读取曾把 18 截成 1。军队、守军与战后几张具名截图的完整回合区均可复核为 18。",
        "frames": ["t18red.png", "t18guard.png", "t18post.png"],
    },
    *PVE_LESSONS,
]
