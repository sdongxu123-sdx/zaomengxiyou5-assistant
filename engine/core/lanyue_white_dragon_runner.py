"""八部天龙：只领取服务器标为可领、奖励为已知单物品的官方任务。"""
from lanyue_reward_names import reward_name
from collections import Counter
import time

from lanyue_taskbook_runner import (
    _wallet, _same_wallet, _no_consume, _inventory, _refresh,
    _quest_list, _diff_quests, _tables, _fail,
)

WHITE_CLASS = 84
SLEEP = 0.8


def _policy_from(task_table, reward_table, prop_table):
    """校验整张官方任务表；只把奖励类型可独立核对为背包单物品的任务纳入。"""
    if not all(isinstance(x, dict) for x in (task_table, reward_table, prop_table)):
        raise ValueError("八部天龙：官方表格式无效")
    if len(task_table) != 94:
        raise ValueError("八部天龙：官方任务表数量不符")
    tasks = {}
    for key, row in task_table.items():
        try:
            qid = int(key)
        except (TypeError, ValueError):
            raise ValueError("八部天龙：任务编号无效")
        if str(qid) != str(key) or not isinstance(row, dict) or row.get("id") != qid:
            raise ValueError("八部天龙：任务编号不一致")
        if (row.get("taskClass") not in (84, 85) or row.get("label") != row.get("taskClass")):
            raise ValueError("八部天龙：任务分类无效")
        if not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("八部天龙：任务名称无效")
        rid = str(row.get("rewardId"))
        reward = reward_table.get(rid)
        if not isinstance(reward, dict) or str(reward.get("id")) != rid:
            raise ValueError("八部天龙：官方奖励映射无效")
        kinds = str(reward.get("type", "")).split(";")
        pid_groups = str(reward.get("subType", "")).split(";")
        count_groups = str(reward.get("count", "")).split(";")
        if not (len(kinds) == len(pid_groups) == len(count_groups)) or not kinds:
            raise ValueError("八部天龙：官方奖励字段不对齐")
        parts = []
        for kind, pid_group, amount_group in zip(kinds, pid_groups, count_groups):
            pids, counts = pid_group.split(","), amount_group.split(",")
            if not kind or len(pids) != len(counts) or not pids:
                raise ValueError("八部天龙：官方奖励条目无效")
            for pid, amount in zip(pids, counts):
                if not pid.isascii() or not pid.isdigit() or not amount.isascii() or not amount.isdigit() or int(amount) <= 0:
                    raise ValueError("八部天龙：官方奖励条目无效")
                parts.append((kind, pid, int(amount)))
        # 仅单物品任务可由背包增量独立核对；装备、buff、货币、多物品不盲目认领。
        if len(parts) != 1 or parts[0][0] != "item":
            continue
        _, pid, amount = parts[0]
        prop = prop_table.get(pid)
        if not isinstance(prop, dict) or str(prop.get("id")) != pid or prop.get("type") != "item":
            continue
        cls = prop.get("isConsume")
        if type(cls) is not int or cls not in (0, 1):
            raise ValueError("八部天龙：官方物品分类无效")
        tasks[qid] = {"id": qid, "name": row["name"], "reward_id": int(rid),
                      "item": pid, "amount": amount, "item_class": cls}
    if len(tasks) != 8:
        raise ValueError("八部天龙：可独立核对单物品奖励的任务数量不符")
    return {"tasks": tasks, "excluded": len(task_table) - len(tasks)}


def _policy_default():
    try:
        tables = _tables("WhiteDragonTask.json", "Reward.json", "Prop.json")
    except Exception as exc:
        raise ValueError("八部天龙：读取官方配置失败") from exc
    return _policy_from(*tables)


def _task_class_ok(entry):
    return entry.get("taskClass") in (None, WHITE_CLASS)


def run_white_dragon_claim(flow, info, record_index, *, sleep=time.sleep, policy=None):
    """只领已达标单物品任务；不接取、不补做活动、不访问排行榜、不购买。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("八部天龙：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("八部天龙：存档资料无效")
    if policy is None:
        try:
            policy = _policy_default()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("八部天龙：策略无效") from exc
    if not isinstance(policy, dict) or not isinstance(policy.get("tasks"), dict) or len(policy["tasks"]) != 8:
        raise ValueError("八部天龙：策略无效")
    for qid, task in policy["tasks"].items():
        if (type(qid) is not int or not isinstance(task, dict) or task.get("id") != qid
                or not isinstance(task.get("name"), str) or task.get("item_class") not in (0, 1)
                or not isinstance(task.get("item"), str) or not task["item"].isascii() or not task["item"].isdigit()
                or type(task.get("amount")) is not int or task["amount"] <= 0):
            raise ValueError("八部天龙：策略无效")
    _refresh(flow, info, record_index)
    state = info.get("whiteDragon")
    if not isinstance(state, dict) or type(state.get("enable")) is not int or state["enable"] != 1:
        print("[八部天龙] 当前存档未开放该活动，跳过")
        return {"claimed": (), "count": 0, "gains": {}, "kept_for_space": ()}
    before = _quest_list(flow)
    for qid in policy["tasks"]:
        entry = before.get(qid)
        if entry is not None and not _task_class_ok(entry):
            _fail(flow, "八部天龙任务分类异常，停止")
    wallet = _wallet(flow)
    totals, free, runes = _inventory(info, flow)
    claimed, gains, kept = [], Counter(), []
    for qid in sorted(policy["tasks"]):
        task = policy["tasks"][qid]
        entry = before.get(qid)
        if entry is None or entry["status"] != 2:
            continue
        pid, amount, cls = task["item"], task["amount"], task["item_class"]
        existing_classes = {row.get("isConsume") for row in info["bag"]["item"].values()
                            if isinstance(row, dict) and str(row.get("id")) == pid and row.get("count", 0) > 0}
        if existing_classes and existing_classes != {cls}:
            _fail(flow, "八部天龙：背包既有堆叠分类与官方物品不符，停止")
        if totals[pid] == 0 and free[cls] <= 0:
            kept.append(qid)
            print("[八部天龙] 任务%s已达标但背包无空位，保留未领" % qid)
            continue
        reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        try:
            if (not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error")):
                _fail(flow, "八部天龙领取未获确认，停止且不重试")
            _no_consume(flow, reply, "八部天龙领取")
            give = reply.get("give")
            if give is not None:
                if not isinstance(give, list) or not give:
                    _fail(flow, "八部天龙奖励回包格式异常，停止")
                actual = Counter()
                for row in give:
                    if not isinstance(row, dict) or row.get("type") != "item":
                        _fail(flow, "八部天龙奖励回包含非物品或未知类型，停止")
                    n = row.get("count")
                    if not isinstance(row.get("subType"), str) or type(n) is not int or n <= 0:
                        _fail(flow, "八部天龙奖励回包数量异常，停止")
                    actual[(row["type"], row["subType"])] += n
                if actual != Counter({("item", pid): amount}):
                    _fail(flow, "八部天龙奖励回包与官方奖励不符，停止")
            _same_wallet(flow, wallet, "八部天龙领取")
            sleep(SLEEP)
            _refresh(flow, info, record_index)
            after = _quest_list(flow)
            _diff_quests(flow, before, after, qid)
            entry = after.get(qid)
            if not isinstance(entry, dict) or entry["status"] != 3 or not _task_class_ok(entry):
                _fail(flow, "八部天龙领取后任务标记未确认完成，停止且不重领")
            fresh_totals, fresh_free, fresh_runes = _inventory(info, flow)
            expected = dict(free)
            if totals[pid] == 0:
                expected[cls] -= 1
            delta = fresh_totals - totals
            if (fresh_free != expected or fresh_runes != runes
                    or delta != Counter({pid: amount})
                    or any(fresh_totals[k] < v for k, v in totals.items())):
                _fail(flow, "八部天龙奖励入包、容量或灵符发生未确认变化，停止")
            _same_wallet(flow, wallet, "八部天龙到账核对")
            before, totals, free = after, fresh_totals, expected
            claimed.append(qid)
            gains[pid] += amount
            print("[八部天龙] 任务“%s”已领取并核对入包：%s×%s" % (task["name"], reward_name("item",pid), amount))
        except Exception:
            raise
    if not claimed:
        print("[八部天龙] 当前没有可安全领取的已完成任务")
    return {"claimed": tuple(claimed), "count": len(claimed), "gains": dict(gains),
            "kept_for_space": tuple(kept)}
