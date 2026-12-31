"""盛典福利：只领已完成任务的盛典积分与已解锁的免费普通档奖励。

不接取或补做活动、不参加付费档、不购买、不重试。正式服配置时间窗可能已经
过期，而存档仍明确开放；是否开放只以刷新后的服务器存档状态为准。
"""
from lanyue_reward_names import reward_name
from collections import Counter
import copy
import time

from lanyue_taskbook_runner import (
    _wallet, _same_wallet, _no_consume, _inventory, _refresh,
    _quest_list, _tables, _fail,
)

CELEBRATION_CLASS = 95
CELEBRATION_SCOPES = ("all", "tasks", "levels")
SLEEP = 1.0

# 每期任务/档位数量、两种积分数量、各轨档数、原始任务与档位表签名。
# 新任务与旧档位不能拼接使用。未核对的后续配置继续拒绝执行。
_EDITIONS = {
    (396, 140): (18, 378, 70, "dfe2884cf89cf61045b91977a2f83a00fffb3f1caa8c68a7895efd06fa987aaf"),
    (264, 200): (12, 252, 100, "57f0856d8f0b830f09ac994104fd0bd8eca4a73310d85e058ef8e06c5c51ef23"),
}


def _policy(task_table, reward_table, level_table, prop_table):
    if not all(isinstance(x, dict) for x in (task_table, reward_table, level_table, prop_table)):
        raise ValueError("盛典福利：官方表格式无效")
    import hashlib
    import json
    edition = _EDITIONS.get((len(task_table), len(level_table)))
    if not edition:
        raise ValueError("盛典福利：官方任务或档位数量不符")
    low, high, per_track, signature = edition
    tasks = {}
    for key, row in task_table.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdigit() or not isinstance(row, dict):
            raise ValueError("盛典福利：任务记录无效")
        qid = int(key)
        if (qid <= 0 or str(row.get("id")) != key or row.get("taskClass") != CELEBRATION_CLASS
                or row.get("label") != CELEBRATION_CLASS or row.get("openModule") is None
                or type(row.get("activityId")) is not int or row["activityId"] <= 0
                or type(row.get("resetType")) is not int or row["resetType"] not in (0, 1)
                or not isinstance(row.get("name"), str) or not row["name"].strip()
                or not isinstance(row.get("describe"), str) or not row["describe"].strip()):
            raise ValueError("盛典福利：任务字段无效")
        rid = row.get("rewardId")
        if type(rid) is not int or str(rid) not in reward_table:
            raise ValueError("盛典福利：官方积分奖励映射无效")
        reward = reward_table[str(rid)]
        if (not isinstance(reward, dict) or str(reward.get("id")) != str(rid)
                or reward.get("type") != "coin" or reward.get("subType") != "holidayMoney"):
            raise ValueError("盛典福利：奖励不是官方盛典积分")
        amount_raw = reward.get("count")
        if not isinstance(amount_raw, str) or not amount_raw.isascii() or not amount_raw.isdigit():
            raise ValueError("盛典福利：任务积分数量无效")
        amount = int(amount_raw)
        if amount <= 0 or (rid, amount) not in ((10857, 10), (10858, 30)):
            raise ValueError("盛典福利：未知任务积分额度")
        tasks[qid] = {"id": qid, "name": row["name"], "describe": row["describe"],
                      "activity": row["activityId"], "reset_type": row["resetType"],
                      "reward_id": rid, "amount": amount}
    levels = {}
    for key, row in level_table.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdigit() or not isinstance(row, dict):
            raise ValueError("盛典福利：档位记录无效")
        lid = int(key)
        threshold, track, amount = row.get("holidayMoney"), row.get("levelType"), row.get("count")
        pid = str(row.get("subType", ""))
        if (lid <= 0 or type(row.get("id")) is not int or row["id"] != lid
                or type(threshold) is not int or threshold < 0 or threshold % 100
                or type(track) is not int or track not in (1, 2)
                or row.get("type") != "item" or not pid.isascii() or not pid.isdigit()
                or type(amount) is not int or amount <= 0
                or not isinstance(row.get("describe"), str) or not row["describe"].strip()):
            raise ValueError("盛典福利：档位字段无效")
        prop = prop_table.get(pid)
        if not isinstance(prop, dict) or str(prop.get("id")) != pid or prop.get("type") != "item":
            raise ValueError("盛典福利：档位奖励道具无效")
        item_class = prop.get("isConsume")
        if type(item_class) is not int or item_class not in (0, 1):
            raise ValueError("盛典福利：档位奖励分类无效")
        levels[lid] = {"id": lid, "track": track, "threshold": threshold,
                       "item": pid, "amount": amount, "item_class": item_class,
                       "name": row["describe"]}
    if (len(tasks) != len(task_table) or len(levels) != len(level_table)
            or sum(x["track"] == 1 for x in levels.values()) != per_track
            or sum(x["track"] == 2 for x in levels.values()) != per_track
            or sum(x["amount"] == 10 for x in tasks.values()) != low
            or sum(x["amount"] == 30 for x in tasks.values()) != high
            or hashlib.sha256(json.dumps([task_table, level_table], sort_keys=True).encode()).hexdigest() != signature):
        raise ValueError("盛典福利：官方任务或档位范围不符")
    return {"tasks": tasks, "levels": levels}


def _policy_default():
    try:
        tables = _tables("HolidayWelfareTask.json", "Reward.json", "HolidayWelfare.json", "Prop.json")
    except Exception as exc:
        raise ValueError("盛典福利：读取官方配置失败") from exc
    return _policy(*tables)


def _checked_policy(policy):
    if (not isinstance(policy, dict) or set(policy) != {"tasks", "levels"}
            or not isinstance(policy["tasks"], dict)
            or not isinstance(policy["levels"], dict)
            or (len(policy["tasks"]), len(policy["levels"])) not in _EDITIONS):
        raise ValueError("盛典福利：策略无效")
    for qid, task in policy["tasks"].items():
        if (type(qid) is not int or qid <= 0 or not isinstance(task, dict) or task.get("id") != qid
                or type(task.get("amount")) is not int or task["amount"] not in (10, 30)
                or not isinstance(task.get("name"), str)):
            raise ValueError("盛典福利：策略无效")
    normal = 0
    for lid, level in policy["levels"].items():
        if (type(lid) is not int or lid <= 0 or not isinstance(level, dict) or level.get("id") != lid
                or type(level.get("threshold")) is not int or level["threshold"] < 0
                or level.get("track") not in (1, 2) or type(level.get("track")) is not int
                or level.get("item_class") not in (0, 1) or type(level.get("item_class")) is not int
                or type(level.get("amount")) is not int or level["amount"] <= 0
                or not isinstance(level.get("item"), str) or not level["item"].isdigit()):
            raise ValueError("盛典福利：策略无效")
        normal += level["track"] == 1
    if normal * 2 != len(policy["levels"]):
        raise ValueError("盛典福利：策略无效")
    return policy


def _state(info, flow):
    state = info.get("holidayWelfare")
    if not isinstance(state, dict):
        _fail(flow, "盛典福利：存档状态格式异常，停止")
    for key in ("startTime", "open", "holidayMoney", "rewardHistory"):
        if key not in state:
            _fail(flow, "盛典福利：存档状态缺少关键字段，停止")
    start, opened, money, history = state["startTime"], state["open"], state["holidayMoney"], state["rewardHistory"]
    if not ((type(start) is int and start >= 0) or (isinstance(start, str) and start.strip())):
        _fail(flow, "盛典福利：开放时间格式异常，停止")
    if (not isinstance(opened, dict) or not isinstance(history, dict)
            or type(money) is not int or money < 0):
        _fail(flow, "盛典福利：存档奖励状态格式异常，停止")
    for key, value in opened.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdigit() or type(value) is not int:
            _fail(flow, "盛典福利：开放档位格式异常，停止")
    for key, value in history.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdigit() or int(key) <= 0 or type(value) is not int or value <= 0:
            _fail(flow, "盛典福利：已领档位记录格式异常，停止")
    return copy.deepcopy(state)


def _open(state, flow):
    if not state["startTime"]:
        return False
    if state["open"].get("1") not in (None, 0, 1):
        _fail(flow, "盛典福利：普通档开放标志异常，停止")
    return state["open"].get("1") == 1


def _other_fields(state):
    return {key: value for key, value in state.items() if key not in ("holidayMoney", "rewardHistory")}


def _task_give(flow, reply, amount):
    give = reply.get("give")
    if give is None:
        return
    if not isinstance(give, list) or not give:
        _fail(flow, "盛典福利：任务奖励回包格式异常，停止")
    actual = Counter()
    for row in give:
        if not isinstance(row, dict) or row.get("type") != "coin" or row.get("subType") != "holidayMoney":
            _fail(flow, "盛典福利：任务奖励回包含未知类型，停止")
        count = row.get("count")
        if type(count) is not int or count <= 0:
            _fail(flow, "盛典福利：任务积分回包数量异常，停止")
        actual[(row["type"], row["subType"])] += count
    if actual != Counter({("coin", "holidayMoney"): amount}):
        _fail(flow, "盛典福利：任务积分回包与官方奖励不符，停止")


def _item_give(flow, reply, level):
    give = reply.get("give")
    if give is None:
        return
    if not isinstance(give, list) or not give:
        _fail(flow, "盛典福利：档位奖励回包格式异常，停止")
    actual = Counter()
    for row in give:
        if not isinstance(row, dict) or row.get("type") != "item":
            _fail(flow, "盛典福利：档位奖励回包含未知类型，停止")
        count = row.get("count")
        if not isinstance(row.get("subType"), str) or type(count) is not int or count <= 0:
            _fail(flow, "盛典福利：档位奖励回包数量异常，停止")
        actual[row["subType"]] += count
    if actual != Counter({level["item"]: level["amount"]}):
        _fail(flow, "盛典福利：档位奖励回包与官方道具不符，停止")


def _inventory_same(flow, info, totals, free, runes):
    fresh_totals, fresh_free, fresh_runes = _inventory(info, flow)
    if fresh_totals != totals or fresh_free != free or fresh_runes != runes:
        _fail(flow, "盛典福利：钱包外背包或灵符出现未确认变化，停止")


def _claim_tasks(flow, info, slot, policy, sleep, state, rows, wallet, totals, free, runes, result, gains):
    claimed = 0
    while claimed < len(policy["tasks"]):
        ready = []
        for qid, task in policy["tasks"].items():
            entry = rows.get(qid)
            if entry is not None and entry["status"] == 2:
                ready.append(qid)
        if not ready:
            break
        qid = min(ready)
        task = policy["tasks"][qid]
        if _wallet(flow) != wallet:
            _fail(flow, "盛典福利：领取前点券或元宝基线发生变化，停止")
        reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        try:
            if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                _fail(flow, "盛典福利：任务积分领取未获确认，停止且不重试")
            _no_consume(flow, reply, "盛典福利任务领取")
            _task_give(flow, reply, task["amount"])
            _same_wallet(flow, wallet, "盛典福利任务领取")
        except Exception:
            raise
        if sleep:
            sleep(SLEEP)
        _refresh(flow, info, slot)
        after_state = _state(info, flow)
        after_rows = _quest_list(flow)
        if (_other_fields(after_state) != _other_fields(state)
                or after_state["rewardHistory"] != state["rewardHistory"]
                or after_state["holidayMoney"] != state["holidayMoney"] + task["amount"]):
            _fail(flow, "盛典福利：任务领取后积分、档位记录或开放状态不符，停止")
        if set(after_rows) != set(rows):
            _fail(flow, "盛典福利：任务领取后任务集合变化，停止")
        for other, entry in rows.items():
            if other != qid and after_rows[other]["row"] != entry["row"]:
                _fail(flow, "盛典福利：任务领取影响其它任务，停止")
        target = after_rows.get(qid)
        if not isinstance(target, dict) or target["status"] != 3 or target["taskClass"] != CELEBRATION_CLASS:
            _fail(flow, "盛典福利：任务领取后标记未确认完成，停止且不重领")
        _inventory_same(flow, info, totals, free, runes)
        _same_wallet(flow, wallet, "盛典福利任务到账核对")
        state, rows = after_state, after_rows
        claimed += 1
        result["claimed_tasks"].append(qid)
        gains["holidayMoney"] = gains.get("holidayMoney", 0) + task["amount"]
        print("[盛典福利] 任务“%s”已领取：%s +%s，核对通过" % (task["name"], reward_name("coin", "holidayMoney"), task["amount"]))
    return state, rows, totals, free, runes


def _claim_levels(flow, info, slot, policy, sleep, state, rows, wallet, totals, free, runes, result, gains):
    earned = _state(info, flow)
    candidates = [level for lid, level in sorted(policy["levels"].items())
                  if level["track"] == 1 and str(lid) not in state["rewardHistory"]
                  and state["holidayMoney"] >= level["threshold"]]
    for level in candidates:
        lid, pid, amount, cls = level["id"], level["item"], level["amount"], level["item_class"]
        if _wallet(flow) != wallet:
            _fail(flow, "盛典福利：档位领取前点券或元宝基线发生变化，停止")
        existing_classes = {row.get("isConsume") for row in info["bag"]["item"].values()
                            if isinstance(row, dict) and str(row.get("id")) == pid and row.get("count", 0) > 0}
        if existing_classes and existing_classes != {cls}:
            _fail(flow, "盛典福利：背包既有堆叠分类与官方道具不符，停止")
        if totals[pid] == 0 and free[cls] <= 0:
            result["kept_for_space"].append(lid)
            print("[盛典福利] 档位%s已解锁但背包无空位，保留未领" % lid)
            continue
        reply = flow.request("scene.activityHandler.getHolidayWelfare", {"id": lid})
        try:
            if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                _fail(flow, "盛典福利：普通档奖励领取未获确认，停止且不重试")
            _no_consume(flow, reply, "盛典福利档位领取")
            _item_give(flow, reply, level)
            _same_wallet(flow, wallet, "盛典福利档位领取")
        except Exception:
            raise
        if sleep:
            sleep(SLEEP)
        _refresh(flow, info, slot)
        after_state = _state(info, flow)
        after_rows = _quest_list(flow)
        key = str(lid)
        history = after_state["rewardHistory"]
        if (after_state["holidayMoney"] != state["holidayMoney"]
                or _other_fields(after_state) != _other_fields(state)
                or set(history) != set(state["rewardHistory"]) | {key}
                or any(history[k] != v for k, v in state["rewardHistory"].items())
                or type(history.get(key)) is not int or history[key] <= 0):
            _fail(flow, "盛典福利：档位领取后记录、积分或开放状态不符，停止")
        if after_rows != rows:
            _fail(flow, "盛典福利：档位领取影响任务列表，停止")
        fresh_totals, fresh_free, fresh_runes = _inventory(info, flow)
        expected = dict(free)
        if totals[pid] == 0:
            expected[cls] -= 1
        delta = fresh_totals - totals
        if (fresh_free != expected or fresh_runes != runes or delta != Counter({pid: amount})
                or any(fresh_totals[k] < v for k, v in totals.items())):
            _fail(flow, "盛典福利：档位奖励入包数量、容量或灵符发生未确认变化，停止")
        _same_wallet(flow, wallet, "盛典福利档位到账核对")
        state, rows, totals, free, runes = after_state, after_rows, fresh_totals, expected, fresh_runes
        result["claimed_levels"].append(lid)
        gains[pid] = gains.get(pid, 0) + amount
        print("[盛典福利] 普通档%s“%s”已领取：%s×%s，核对入包通过" % (lid, level["name"], reward_name("item", pid), amount))
    return state, rows, totals, free, runes


def run_celebration_claim(flow, info, record_index, scope="all", *, sleep=time.sleep, policy=None):
    """按范围只领已完成盛典任务及免费普通档；不补做、不碰高级档。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("盛典福利：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("盛典福利：存档资料无效")
    if scope not in CELEBRATION_SCOPES or type(scope) is not str:
        raise ValueError("盛典福利：领取范围无效")
    if policy is None:
        try:
            policy = _policy_default()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("盛典福利：策略无效") from exc
    policy = _checked_policy(policy)
    _refresh(flow, info, record_index)
    state = _state(info, flow)
    result = {"claimed_tasks": [], "claimed_levels": [], "kept_for_space": []}
    gains = {}
    if not _open(state, flow):
        print("[盛典福利] 当前存档未开放盛典福利，跳过")
        return {"claimed_tasks": (), "claimed_levels": (), "kept_for_space": (), "gains": {}}
    rows = _quest_list(flow)
    for qid, entry in rows.items():
        if qid in policy["tasks"] and entry["taskClass"] != CELEBRATION_CLASS:
            _fail(flow, "盛典福利：任务分类异常，停止")
    wallet = _wallet(flow)
    totals, free, runes = _inventory(info, flow)
    if scope in ("all", "tasks"):
        state, rows, totals, free, runes = _claim_tasks(
            flow, info, record_index, policy, sleep, state, rows, wallet, totals, free, runes, result, gains)
    if scope in ("all", "levels"):
        _claim_levels(flow, info, record_index, policy, sleep, state, rows, wallet, totals, free, runes, result, gains)
    if not result["claimed_tasks"] and not result["claimed_levels"]:
        print("[盛典福利] 当前没有可安全领取的已完成任务或免费普通档")
    return {"claimed_tasks": tuple(result["claimed_tasks"]), "claimed_levels": tuple(result["claimed_levels"]),
            "kept_for_space": tuple(result["kept_for_space"]), "gains": gains}
