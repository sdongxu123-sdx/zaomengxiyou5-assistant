"""只用于显示：从当前完整官方配置解析关卡、道具、灵符和货币名称。"""
from collections import Counter
from functools import lru_cache
import json


@lru_cache(maxsize=24)
def _read_table(path, modified):
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        return rows if isinstance(rows, dict) else {}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _table(name):
    try:
        from game_version import config_table_path
        path = config_table_path(name)
        return _read_table(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _name(row, field="name"):
    value = row.get(field) if isinstance(row, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else ""


def stage_name(mid):
    return _name(_table("Dungeon").get(str(mid))) or "关卡ID %s" % mid


def pet_trial_stage_name(sid):
    return _name(_table("PetChallengDungeon").get(str(sid))) or "灵宠试炼关卡ID %s" % sid


def reward_name(kind, subtype):
    subtype = str(subtype)
    table_names = {"item": "Prop", "rune": "Rune", "equip": "Equipment", "equipment": "Equipment", "pet": "Pet", "petElf": "PetElf",
                   "fashion": "Fashion", "card": "Card", "monsterCard": "MonsterCard", "mazeProp": "MazeProp", "feather": "Feather", "formationFlag": "FormationFlag", "buff": "Buff"}
    if kind in table_names:
        label = _name(_table(table_names[kind]).get(subtype))
        if label:
            return label
    if kind in ("coin", "role", "petAttr"):
        for row in _table("ObjectType").values():
            if isinstance(row, dict) and row.get("type") == kind and str(row.get("subType")) == subtype:
                label = _name(row, "describe")
                if label:
                    # ObjectType calls both "活跃度"; the official client separates
                    # the daily and weekly counters by these exact subtypes.
                    if kind == "coin" and label == "活跃度":
                        return {"activePoint": "今日活跃度", "duelPoint": "本周活跃度"}.get(subtype, label)
                    return label
    return "未识别奖励（%s:%s）" % (kind, subtype)


def reward_counts(rows):
    """仅取服务端明确的类型、编号、正整数数量；不从未知字段猜数量。"""
    result = Counter()
    if not isinstance(rows, list):
        return result
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind, subtype, count = row.get("type"), row.get("subType"), row.get("count")
        if not isinstance(kind, str) or not kind or type(subtype) not in (str, int) or not str(subtype):
            continue
        if type(count) is not int or count <= 0 or (kind == "coin" and subtype == "exp"):
            continue
        result[(kind, str(subtype))] += count
    return result


def format_counts(counts):
    return "、".join("%s×%s" % (reward_name(kind, subtype), count)
                     for (kind, subtype), count in sorted(counts.items()) if count > 0)


def format_items(kind, counts):
    return format_counts({(kind, str(key)): count for key, count in counts.items()})


def tower_layer_name(segment):
    return "第%d–%d层" % ((segment - 1) * 10 + 1, (segment - 1) * 10 + 5)


def format_reward_rows(rows):
    """Human-readable server receipt. Preserve missing details rather than claiming them."""
    if isinstance(rows, dict) and {"type", "subType", "count"}.issubset(rows):
        rows = [rows]
    if not isinstance(rows, list):
        return "奖励明细暂缺（仅显示服务器回执）"
    counts, unknown = Counter(), 0
    for row in rows:
        if not isinstance(row, dict):
            unknown += 1
            continue
        kind, subtype, count = row.get("type"), row.get("subType"), row.get("count")
        if not isinstance(kind, str) or not kind or type(subtype) not in (str, int) or not str(subtype) or type(count) is not int or count <= 0:
            unknown += 1
            continue
        counts[(kind, str(subtype))] += count
    details = format_counts(counts)
    if unknown:
        details += ("；" if details else "") + "%d项名称或数量明细暂缺" % unknown
    return details or "奖励明细暂缺（仅显示服务器回执）"


def format_legacy_rewards(amounts):
    """Legacy aggregator discarded the type; resolve only unambiguous official IDs."""
    if not isinstance(amounts, dict):
        return "奖励明细暂缺（仅显示服务器回执）"
    details = []
    for key, amount in amounts.items():
        if type(amount) is not int or amount <= 0:
            continue
        names = set()
        for table in ("Prop", "Rune", "Equipment", "Pet", "PetElf", "Fashion", "Card", "MonsterCard", "MazeProp"):
            label = _name(_table(table).get(str(key)))
            if label:
                names.add(label)
        for row in _table("ObjectType").values():
            if isinstance(row, dict) and row.get("type") in ("coin", "role", "petAttr") and str(row.get("subType")) == str(key):
                label = _name(row, "describe")
                if label:
                    names.add({"activePoint":"今日活跃度","duelPoint":"本周活跃度"}.get(str(key),label)
                              if row["type"] == "coin" and label == "活跃度" else label)
        label = next(iter(names)) if len(names) == 1 else "未识别奖励（编号%s）" % key
        details.append("%s×%d" % (label, amount))
    return "、".join(details) or "无可核对的奖励明细"
