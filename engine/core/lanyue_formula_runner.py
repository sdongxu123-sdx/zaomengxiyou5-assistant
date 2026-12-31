"""上古丹方：只领已完成任务奖励，或按当前炉阶免费材料最多炼制一次。

不升炉、不购买材料、不清冷却、不自动出售背包物品，也不重发结果不明的
炼制请求。每次写后重新进档、读炉状态和点券元宝，核对实际变化。
"""
from lanyue_reward_names import format_counts, reward_counts, reward_name, format_reward_rows
import time


MODES = ("claim", "refine")


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[上古丹方] " + message)


def _ok(reply):
    return reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params, message):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, message)
    if not isinstance(reply, dict) or not _ok(reply):
        _fail(flow, message)
    return reply


def _wallet(flow):
    reply = _read(flow, "connector.roleHandler.getUserInfo", {},
                  "无法核对点券和元宝，停止")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    out = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        out[name] = value
    return out


def _same_wallet(flow, baseline):
    if _wallet(flow) != baseline:
        _fail(flow, "点券或元宝余额发生变化，停止后续请求")


def _tables():
    from game_version import config_table_path
    import json
    out = []
    for name in ("StoveHelper", "Stove", "StoveTask", "Prop"):
        try:
            value = json.loads(config_table_path(name).read_text(encoding="utf-8-sig"))
        except Exception:
            _fail(None, "官方丹方配置不可读取，未执行")
        if not isinstance(value, dict) or not value:
            _fail(None, "官方丹方配置为空，未执行")
        out.append(value)
    return out


def _helper(helper_table):
    helper = helper_table.get("1")
    if not isinstance(helper, dict):
        _fail(None, "丹方活动配置缺失，未执行")
    try:
        prop_ids = [int(x) for x in str(helper["propId"]).split(",")]
        tiers = [int(x) for x in str(helper["stoveLevel"]).split(";")]
        maximum = [int(x) for x in str(helper["inputPropMaxNum"]).split(";")]
        counts = [int(x) for x in str(helper["danFangNum"]).split(";")]
        fires = str(helper["fireName"]).split(";")
        active = int(helper["activityId"])
        fail_prop = int(helper["failProp"])
    except (KeyError, TypeError, ValueError):
        _fail(None, "丹方活动配置字段异常，未执行")
    if (len(prop_ids) != 4 or len(set(prop_ids)) != 4 or len(tiers) != len(maximum)
            or len(tiers) != len(counts) or any(x <= 0 for x in maximum)
            or any(x <= 0 for x in counts) or len(set(tiers)) != len(tiers)
            or not fires or any(not x for x in fires) or active <= 0 or fail_prop <= 0):
        _fail(None, "丹方活动配置范围异常，未执行")
    return {"active": active, "props": prop_ids, "tiers": tiers, "max": maximum,
            "counts": counts, "fires": len(fires), "fail": fail_prop}


def _state(flow, helper):
    reply = _read(flow, "scene.activityHandler.getStove", {},
                  "读取丹方炉状态未确认成功，停止")
    stove = reply.get("stove")
    if not isinstance(stove, dict):
        _fail(flow, "丹方炉状态缺失，停止")
    for name in ("id", "level", "fire", "openTime"):
        if type(stove.get(name)) is not int:
            _fail(flow, "丹方炉状态字段无效，停止")
    if stove["id"] != helper["active"]:
        _fail(flow, "服务器活动与当前官方丹方配置不符，停止")
    if stove["level"] not in helper["tiers"] or not 0 <= stove["fire"] < helper["fires"]:
        _fail(flow, "当前炉阶或火候不在官方配置范围，停止")
    if stove["openTime"] < 0 or not isinstance(stove.get("openStove"), dict):
        _fail(flow, "丹方配方记录或冷却字段无效，停止")
    return stove


def _recipes(recipe_table, helper):
    rows = []
    try:
        for raw in recipe_table.values():
            if not isinstance(raw, dict):
                raise ValueError
            rid, level, product = int(raw["id"]), int(raw["stoveLevel"]), int(raw["successProp"])
            fires = [int(x) for x in str(raw["fireLevel"]).split(";")]
            segments = str(raw["propNum"]).split(";")
            if (rid <= 0 or product <= 0 or len(fires) != helper["fires"]
                    or len(segments) != len(fires) or len(set(fires)) != len(fires)):
                raise ValueError
            inputs = []
            for segment in segments:
                values = [int(x) for x in segment.split(",")]
                if len(values) != len(helper["props"]) or any(x < 0 for x in values):
                    raise ValueError
                inputs.append(values)
            rows.append({"id": rid, "name": str(raw.get("name") or rid), "level": level,
                         "product": product, "fires": fires, "inputs": inputs})
        for level, expected in zip(helper["tiers"], helper["counts"]):
            if len([r for r in rows if r["level"] == level]) != expected:
                raise ValueError
        if len({r["id"] for r in rows}) != len(rows):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        _fail(None, "官方配方表结构异常，未执行")
    return sorted(rows, key=lambda r: r["id"])


def _inventory(info, ids, flow):
    bag = info.get("bag") if isinstance(info, dict) else None
    rows = bag.get("item") if isinstance(bag, dict) else None
    if not isinstance(rows, dict):
        _fail(flow, "背包数据缺失，停止")
    totals = {}
    wanted = {str(x) for x in ids}
    for key, row in rows.items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录异常，停止")
        item_id = str(row.get("id", key))
        if item_id not in wanted:
            continue
        count = row.get("count")
        if type(count) is not int or count < 0:
            _fail(flow, "背包物品数量异常，停止")
        totals[item_id] = totals.get(item_id, 0) + count
    return totals


def _has_room_for(product_id, fail_id, info, prop_table, inventory, flow):
    """成品和药渣沿用旧助手的背包格检查；已有堆叠不占新格。"""
    rows = info["bag"]["item"]
    used = {False: 0, True: 0}
    for key, row in rows.items():
        count = row.get("count")
        if type(count) is not int or count < 0:
            _fail(flow, "背包物品数量异常，无法核对容量，停止")
        if count == 0:
            continue
        prop = prop_table.get(str(row.get("id", key)))
        if not isinstance(prop, dict):
            _fail(flow, "背包物品缺少官方分类，无法核对容量，停止")
        kind = prop.get("isConsume")
        if type(kind) is not int or kind not in (0, 1):
            _fail(flow, "官方背包分类无效，无法核对容量，停止")
        used[kind == 1] += 1
    for item_id in (product_id, fail_id):
        if inventory.get(str(item_id), 0) > 0:
            continue
        prop = prop_table.get(str(item_id))
        if not isinstance(prop, dict):
            _fail(flow, "炼制产物缺少官方分类，未执行")
        kind = prop.get("isConsume")
        if type(kind) is not int or kind not in (0, 1):
            _fail(flow, "炼制产物背包分类无效，未执行")
        consumable = kind == 1
        capacity = info["bag"].get("consumablesBagMax" if consumable else "itemBagMax")
        if type(capacity) is not int or capacity < 0:
            _fail(flow, "背包容量字段无效，未执行")
        if used[consumable] >= capacity:
            return False
    return True


def _completed(stove, recipe, flow):
    progress = stove["openStove"].get(str(recipe["id"]), {})
    if not isinstance(progress, dict):
        _fail(flow, "配方完成记录格式异常，停止")
    value = progress.get(str(stove["fire"]), 0)
    if type(value) is not int or value not in (0, 1):
        _fail(flow, "配方完成标记格式异常，停止")
    return value == 1


def _inputs(recipe, stove, helper):
    if recipe["level"] != stove["level"] or stove["fire"] not in recipe["fires"]:
        return None
    items = recipe["inputs"][recipe["fires"].index(stove["fire"])]
    maximum = helper["max"][helper["tiers"].index(stove["level"])]
    if not 0 < sum(items) <= maximum:
        _fail(None, "当前火候配方投入超出官方边界，未执行")
    return items


def _refresh(flow, info, record_index):
    from teacher_trial import enter
    try:
        fresh = enter(flow, record_index)
    except Exception:
        _fail(flow, "刷新存档失败，停止")
    if not isinstance(fresh, dict) or not isinstance(fresh.get("bag"), dict):
        _fail(flow, "刷新存档回包无效，停止")
    info.clear()
    info.update(fresh)
    return fresh


def _quests(flow, tasks, helper):
    reply = _read(flow, "scene.questHandler.getQuestList", {},
                  "读取丹方任务未确认成功，停止")
    listed = reply.get("quest")
    if not isinstance(listed, list):
        _fail(flow, "丹方任务列表缺失，停止")
    active = {int(row["id"]) for row in tasks.values()
              if isinstance(row, dict) and type(row.get("activityId")) is int
              and row["activityId"] == helper["active"]}
    if not active:
        _fail(flow, "当前官方配置没有丹方任务，停止")
    states = {}
    for row in listed:
        if not isinstance(row, dict) or str(row.get("id")) not in {str(x) for x in active}:
            continue
        state = row.get("state", row.get("status"))
        if type(state) is not int or state not in (0, 1, 2, 3):
            _fail(flow, "丹方任务状态缺失或格式异常，停止")
        if "state" in row and "status" in row and row["state"] != row["status"]:
            _fail(flow, "丹方任务状态字段不一致，停止")
        qid = int(row["id"])
        if qid in states:
            _fail(flow, "丹方任务列表重复，停止")
        states[qid] = state
    return active, states


def _no_positive_cost(flow, reply, message):
    rows = reply.get("consume")
    if rows is None:
        return
    if not isinstance(rows, list):
        _fail(flow, "消耗字段格式异常，停止")
    for row in rows:
        if not isinstance(row, dict):
            _fail(flow, "消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, message)


def _claim_ready(flow, info, record_index, helper, tasks, baseline):
    from activity_availability import require_open
    count = 0
    while True:
        active, states = _quests(flow, tasks, helper)
        ready = sorted(qid for qid, state in states.items() if state == 2)
        if not ready:
            return count
        qid = ready[0]
        require_open("RUN_ANCIENT_FORMULA")
        _same_wallet(flow, baseline)
        reply = _read(flow, "scene.questHandler.commitQuest", {"qId": qid},
                      "丹方任务领奖未确认成功，停止后续请求")
        _no_positive_cost(flow, reply, "丹方任务领奖出现非预期消耗，停止后续请求")
        _refresh(flow, info, record_index)
        _same_wallet(flow, baseline)
        active, after = _quests(flow, tasks, helper)
        if qid not in active or after.get(qid) != 3:
            _fail(flow, "未确认丹方任务奖励已领，停止且不重发")
        count += 1
        title = next((row.get("name") for row in tasks.values() if isinstance(row,dict) and row.get("id") == qid and isinstance(row.get("name"),str)), "任务编号%d" % qid)
        print("[上古丹方] 已确认领取「%s」奖励；回包明细：%s" % (title, format_reward_rows(reply.get("give"))))


def run(flow, info, record_index, mode, recipe_id=0, *, now=time.time):
    """领已完成任务；refine 模式领奖后按配方最多炼制一次，不重试。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("上古丹方：存档槽位无效")
    if mode not in MODES:
        raise ValueError("上古丹方：本轮做法无效")
    if not isinstance(info, dict):
        raise ValueError("上古丹方：存档资料无效")
    helper_table, recipe_table, task_table, prop_table = _tables()
    helper = _helper(helper_table)
    recipes = _recipes(recipe_table, helper)
    known = {r["id"] for r in recipes}
    if type(recipe_id) is not int or (recipe_id != 0 and recipe_id not in known) or (mode == "claim" and recipe_id != 0):
        raise ValueError("上古丹方：炼制配方无效")
    from activity_availability import require_open
    require_open("RUN_ANCIENT_FORMULA")
    fresh = _refresh(flow, info, record_index)
    baseline = _wallet(flow)
    stove = _state(flow, helper)
    claimed = _claim_ready(flow, info, record_index, helper, task_table, baseline)
    result = {"claimed": claimed, "refine": None}
    if mode != "refine":
        if claimed == 0:
            print("[上古丹方] 当前没有可领的已完成任务，跳过写请求")
        return result
    if stove["openTime"] > int(float(now()) * 1000):
        print("[上古丹方] 炉仍在冷却，跳过炼制；不清冷却、不花点券")
        result["refine"] = "cooldown"
        return result
    fresh = _refresh(flow, info, record_index)
    inventory = _inventory(fresh, helper["props"] + [helper["fail"], *[r["product"] for r in recipes]], flow)
    selected = None
    for recipe in recipes:
        if recipe_id and recipe["id"] != recipe_id:
            continue
        items = _inputs(recipe, stove, helper)
        if items is None or _completed(stove, recipe, flow):
            continue
        if all(inventory.get(str(pid), 0) >= need for pid, need in zip(helper["props"], items)):
            selected = (recipe, items)
            break
    if selected is None:
        print("[上古丹方] 所选配方当前炉阶／火候不可炼、已完成或材料不足，跳过写请求")
        result["refine"] = "unavailable"
        return result
    recipe, items = selected
    before_materials = [inventory.get(str(pid), 0) for pid in helper["props"]]
    product_key = str(recipe["product"])
    fail_key = str(helper["fail"])
    before_success, before_fail = inventory.get(product_key, 0), inventory.get(fail_key, 0)
    if not _has_room_for(recipe["product"], helper["fail"], fresh, prop_table, inventory, flow):
        print("[上古丹方] 成品或药渣没有可用的背包格，跳过炼制；不自动出售或清理背包")
        result["refine"] = "no_space"
        return result
    require_open("RUN_ANCIENT_FORMULA")
    _same_wallet(flow, baseline)
    print("[上古丹方] %s：本次最多炼制一次，投入 %s" % (recipe["name"], items))
    reply = _read(flow, "scene.activityHandler.stoveRefine", {"items": items},
                  "炼制结果未确认成功，停止且不重发")
    rows = reply.get("consume")
    if rows is not None:
        if not isinstance(rows, list):
            _fail(flow, "炼制消耗字段格式异常，停止")
        for row in rows:
            if not isinstance(row, dict):
                _fail(flow, "炼制消耗字段格式异常，停止")
            amount = row.get("count", 0)
            if type(amount) is not int or amount < 0:
                _fail(flow, "炼制消耗数量格式异常，停止")
            kind = str(row.get("subType", "")).lower()
            if amount > 0 and (kind in {"ticket", "yuanbao", "gem"} or "ticket" in kind or "yuanbao" in kind):
                _fail(flow, "炼制出现非预期付费消耗，停止后续请求")
    _same_wallet(flow, baseline)
    fresh = _refresh(flow, info, record_index)
    after = _inventory(fresh, helper["props"] + [helper["fail"], recipe["product"]], flow)
    if any(before - after.get(str(pid), 0) != need
           for before, pid, need in zip(before_materials, helper["props"], items)):
        _fail(flow, "炼制材料变化与所选配比不符，停止且不重发")
    updated = _state(flow, helper)
    if (updated["id"], updated["level"], updated["fire"]) != (stove["id"], stove["level"], stove["fire"]):
        _fail(flow, "炼制后活动、炉阶或火候意外变化，停止且不重发")
    success_delta = after.get(product_key, 0) - before_success
    fail_delta = after.get(fail_key, 0) - before_fail
    completed = _completed(updated, recipe, flow)
    if completed and success_delta == 1 and fail_delta == 0:
        result["refine"] = "success"
        print("[上古丹方] 已核对材料扣减、目标丹方完成记录与成品到账：%s×%d" % (reward_name("item", product_key), success_delta))
    elif not completed and success_delta == 0 and fail_delta > 0:
        result["refine"] = "failed"
        print("[上古丹方] 服务器结果为炼制未成，材料按配比扣除并获得失败产物%s×%d；本次不重试" % (reward_name("item", fail_key), fail_delta))
    else:
        _fail(flow, "未确认本次炼制产物与完成记录，停止且不重发")
    result["claimed"] += _claim_ready(flow, info, record_index, helper, task_table, baseline)
    return result
