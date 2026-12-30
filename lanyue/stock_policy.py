"""Offline contract for complete, normalized material snapshots. No transport."""
from copy import deepcopy

BLOCKED = ("存取已禁用：缺少稳定堆标识、原始锁定与绑定、普通品质、堆上限、"
           "双向权限和完整钱包证据。物品编号不能当堆标识。")
LOCATIONS = {"bag", "warehouse"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(value, floor=0):
    return type(value) is int and value >= floor


def validate(state):
    require(type(state) is dict and state.get("complete") is True, "快照不完整")
    require(type(state.get("scope")) is str and state["scope"].strip(), "未绑定存档")
    wallet = state.get("wallet")
    require(type(wallet) is dict and wallet and all(number(v) for v in wallet.values()), "钱包不完整")
    slots, stacks = state.get("slots"), state.get("stacks")
    require(type(slots) is dict and set(slots) == LOCATIONS and type(stacks) is dict, "缺少仓位")
    used = dict.fromkeys(LOCATIONS, 0)
    for key, row in stacks.items():
        require(type(key) is str and key.strip() and type(row) is dict and
                row.get("stable") is True, "堆标识不稳定")
        place = row.get("place")
        require(type(place) is str and place in LOCATIONS, "位置不明")
        require(number(row.get("count"), 1) and number(row.get("limit"), row["count"]), "数量或堆上限不明")
        used[place] += 1
    for place, slot in slots.items():
        require(type(slot) is dict and number(slot.get("used")) and slot["used"] == used[place]
                and number(slot.get("max"), used[place]), "占格或容量不符")


def preview(before, source, target, quantity=1):
    validate(before)
    require(type(quantity) is int and quantity == 1, "仅允许单件核对")
    result = deepcopy(before)
    stacks = result["stacks"]
    for key in (source, target):
        require(type(key) is str and key in stacks, "未找到所选堆")
        row = stacks[key]
        require(row.get("kind") == "普通材料" and row.get("locked") is False
                and row.get("bound") is False, "仅接受明确未锁未绑定的普通材料")
        require(row.get("both_directions") is True, "缺少双向权限")
    a, b = stacks[source], stacks[target]
    require(a["place"] != b["place"], "源和目标必须分属背包和个人仓库")
    require(type(a.get("item")) is str and a["item"].strip() and a["item"] == b.get("item")
            and a["limit"] == b["limit"], "物品或上限不同")
    require(b["count"] < b["limit"], "目标堆已满")
    a["count"] -= 1
    b["count"] += 1
    if not a["count"]:
        del stacks[source]
        result["slots"][a["place"]]["used"] -= 1
    validate(result)
    return result


def reconcile(before, after, source, target):
    expected = preview(before, source, target)
    validate(after)
    import json
    def canonical(state):
        return json.dumps(state, sort_keys=True, allow_nan=False)
    require(canonical(expected) == canonical(after), "数量、占格、钱包、存档或其他状态不符")
    return True
