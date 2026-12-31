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
    table_names = {"item": "Prop", "rune": "Rune", "equip": "Equipment", "equipment": "Equipment"}
    if kind in table_names:
        label = _name(_table(table_names[kind]).get(subtype))
        if label:
            return label
    if kind == "coin":
        for row in _table("ObjectType").values():
            if isinstance(row, dict) and row.get("type") == kind and str(row.get("subType")) == subtype:
                label = _name(row, "describe")
                if label:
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
