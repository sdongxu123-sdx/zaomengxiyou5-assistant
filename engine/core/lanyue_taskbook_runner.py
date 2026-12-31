"""新手与成长任务册：只接取免费 PvE 成长任务，或领取服务器已完成的新手奖励。"""
from lanyue_reward_names import format_items
from collections import Counter
import time


GROWTH_CLASS = 83
NOVICE_CLASS = 98
PVE_GROWTH_MODULES = frozenset(("battle", "tenFight", "teamThree", "stove"))
PVE_GROWTH_TYPES = {"battle": {0}, "tenFight": {59}, "teamThree": {0}, "stove": {62}}
SLEEP = 0.8


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[任务册] " + message)


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params, message):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, message)
    if not _ok(reply):
        _fail(flow, message)
    return reply


def _no_consume(flow, reply, stage):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, stage + "回包消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, stage + "回包消耗记录格式异常，停止")
        # A present expense row without a quantity is unknown, not zero.
        count = row.get("count")
        if type(count) is not int or count < 0:
            _fail(flow, stage + "回包消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, stage + "出现或疑似出现消耗，停止后续请求")


def _wallet(flow):
    reply = _read(flow, "connector.roleHandler.getUserInfo", {}, "读取钱包失败，停止且不重发")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包回包格式异常，停止")
    for key in ("ticket", "yuanbao"):
        if type(user.get(key)) is not int or user[key] < 0:
            _fail(flow, "钱包字段格式异常，停止")
    return user["ticket"], user["yuanbao"]


def _same_wallet(flow, baseline, stage):
    if _wallet(flow) != baseline:
        _fail(flow, stage + "后点券或元宝发生变化，停止且不重发")


def _inventory(info, flow=None):
    bag = info.get("bag")
    if (not isinstance(bag, dict) or not isinstance(bag.get("item"), dict)
            or not isinstance(bag.get("rune"), dict)):
        _fail(flow, "背包资料缺失，停止")
    maximum = {}
    for kind, field in ((0, "itemBagMax"), (1, "consumablesBagMax")):
        value = bag.get(field)
        if type(value) is not int or value <= 0:
            _fail(flow, "背包容量格式异常，停止")
        maximum[kind] = value
    totals, occupied = Counter(), Counter()
    for key, row in bag["item"].items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录格式异常，停止")
        pid = str(row.get("id", key))
        count = row.get("count")
        if not pid.isdigit() or type(count) is not int or count < 0:
            _fail(flow, "背包物品数量格式异常，停止")
        kind = row.get("isConsume")
        if type(kind) is not int or kind not in (0, 1):
            _fail(flow, "背包物品分类格式异常，停止")
        totals[pid] += count
        if count > 0:
            occupied[kind] += 1
    for kind in (0, 1):
        if occupied[kind] > maximum[kind]:
            _fail(flow, "背包占用超过容量，停止")
    return totals, {kind: maximum[kind] - occupied[kind] for kind in (0, 1)}, bag["rune"]


def _has_room(totals, free, classes):
    missing = Counter(kind for pid, kind in classes.items() if totals[pid] == 0)
    return all(missing[kind] <= free[kind] for kind in (0, 1))


def _refresh(flow, info, record_index):
    import teacher_trial
    try:
        fresh = teacher_trial.enter(flow, record_index)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "刷新存档失败，停止且不重发")
    if not isinstance(fresh, dict) or not fresh.get("uid"):
        _fail(flow, "刷新存档回包格式异常，停止")
    info.clear()
    info.update(fresh)
    return info


def _quest_list(flow):
    reply = _read(flow, "scene.questHandler.getQuestList", {}, "读取任务列表失败，停止且不重发")
    rows = reply.get("quest")
    if not isinstance(rows, list):
        _fail(flow, "任务列表格式异常，停止")
    out = {}
    for row in rows:
        if not isinstance(row, dict):
            _fail(flow, "任务记录格式异常，停止")
        raw = row.get("id")
        if type(raw) is int:
            qid = raw
        elif isinstance(raw, str) and raw.isascii() and raw.isdigit():
            qid = int(raw)
        else:
            _fail(flow, "任务编号格式异常，停止")
        if qid in out:
            _fail(flow, "任务列表出现重复编号，停止")
        status = row.get("status", row.get("state"))
        if type(status) is not int or not 0 <= status <= 3:
            _fail(flow, "任务状态格式异常，停止")
        if "state" in row and "status" in row and row["state"] != row["status"]:
            _fail(flow, "任务状态字段互相矛盾，停止")
        out[qid] = {"row": dict(row), "status": status, "taskClass": row.get("taskClass")}
    return out


def _diff_quests(flow, before, after, qid):
    if set(after) != set(before) | {qid}:
        _fail(flow, "接取后任务列表出现范围外变化，停止")
    for other, entry in before.items():
        if other == qid:
            continue
        if other not in after or after[other]["row"] != entry["row"]:
            _fail(flow, "接取后其它任务发生变化，停止")


def _tables(*names):
    from game_version import latest_config_folder
    root = latest_config_folder()
    if root is None:
        _fail(None, "缺少完整官方配置，停止")
    def load(name):
        return __import__("json").loads((root / name).read_text(encoding="utf-8-sig"))
    return tuple(load(name) for name in names)


def _policy_growth(task_table, helper):
    try:
        conf = helper["1"]
        if str(conf["buffTaskId"]) != "839001" or conf.get("growthChallengeTime") != "2025-7-1 00:00:00":
            raise ValueError
        tasks = []
        world_boss = 0
        daily_buff = 0
        for key, raw in task_table.items():
            if (type(raw.get("id")) is not str or not raw["id"].isascii()
                    or not raw["id"].isdigit() or raw["id"] != str(key)):
                raise ValueError
            qid = int(raw["id"])
            if raw.get("taskClass") != GROWTH_CLASS:
                raise ValueError
            module, task_type = raw.get("openModule"), raw.get("taskType")
            if module == "-1" and task_type == 27:
                if qid != conf["buffTaskId"]:
                    raise ValueError
                daily_buff += 1
                continue
            if module == "worldBoss" and task_type == 86:
                world_boss += 1
                continue
            if module not in PVE_GROWTH_MODULES or task_type not in PVE_GROWTH_TYPES[module]:
                raise ValueError
            if not str(raw.get("name") or "").strip():
                raise ValueError
            tasks.append({"id": qid, "name": str(raw["name"]), "module": module})
        if (daily_buff != 1 or world_boss != 12 or len(tasks) != 35
                or len({x["id"] for x in tasks}) != 35):
            raise ValueError
        return {"tasks": tuple(sorted(tasks, key=lambda x: x["id"])), "world_boss_excluded": 12}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方成长任务表无法确认免费 PvE 范围，停止")


def _policy_novice(task_table, reward_table, prop_table):
    try:
        tasks = []
        for key, raw in task_table.items():
            qid = raw.get("id")
            if type(qid) is not int or str(qid) != str(key) or raw.get("taskClass") != NOVICE_CLASS:
                raise ValueError
            name = str(raw.get("name") or "").strip()
            order = raw.get("order")
            if not name or type(order) is not int or order <= 0:
                raise ValueError
            gift = raw.get("shopId") != -1
            if gift and qid not in tuple(981001 + i for i in range(6)):
                raise ValueError
            rid = str(raw.get("rewardId"))
            reward = reward_table[rid]
            # 官方同一奖励行混用分号与逗号作为并列分隔符，先统一再逐项对齐。
            types = [x.strip() for x in str(reward["type"]).replace(";", ",").split(",")]
            subs = [x.strip() for x in str(reward["subType"]).replace(";", ",").split(",")]
            counts = [x.strip() for x in str(reward["count"]).replace(";", ",").split(",")]
            if len(types) == 1 and len(subs) > 1:
                types *= len(subs)
            if len(types) != len(subs) or len(types) != len(counts):
                raise ValueError
            expected, items, classes = Counter(), Counter(), {}
            for kind, sub, raw_count in zip(types, subs, counts):
                if not raw_count.isascii() or not raw_count.isdigit():
                    raise ValueError
                amount = int(raw_count)
                if amount <= 0 or kind not in ("item", "feather") or not sub.isascii() or not sub.isdigit():
                    raise ValueError
                expected[(kind, sub)] += amount
                if kind == "item":
                    prop = prop_table[sub]
                    slot = prop.get("isConsume")
                    if prop.get("type") != "item" or str(prop.get("id")) != sub or type(slot) is not int or slot not in (0, 1):
                        raise ValueError
                    items[sub] += amount
                    classes[sub] = slot
            if not expected:
                raise ValueError
            # 官方表保留作废行；只校验其结构，不把作废任务列入可领取策略。
            if "作废" not in name:
                tasks.append({"id": qid, "name": name, "order": order, "gift": gift,
                              "reward_id": rid, "expected": expected, "items": items, "classes": classes})
        if len(task_table) != 43 or len(tasks) != 36 or len({x["id"] for x in tasks}) != 36:
            raise ValueError
        return {"tasks": {x["id"]: x for x in tasks}}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方新手奖励表、物品表无法确认，停止")


def _policy_growth_default():
    return _policy_growth(*_tables("GrowthChallengeTask.json", "GrowthHelper.json"))


def _policy_novice_default():
    return _policy_novice(*_tables("NewPlayerTask.json", "Reward.json", "Prop.json"))


def run_growth_accept(flow, info, record_index, *, sleep=time.sleep, policy=None):
    """只接取官方免费 PvE 成长任务；已有任务不重复接取，不完成、不领奖。"""
    if type(record_index) is not int or not 0 <= record_index <= 7 or not isinstance(info, dict):
        raise ValueError("成长挑战：存档槽位或资料无效")
    p = _policy_growth_default() if policy is None else policy
    try:
        tasks = p["tasks"]
        if (not isinstance(tasks, tuple) or len(tasks) != 35
                or len({x["id"] for x in tasks}) != 35
                or any(x["module"] not in PVE_GROWTH_MODULES for x in tasks)):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("成长挑战：策略资料无效")
    current = _refresh(flow, info, record_index)
    before = _quest_list(flow)
    wallet = _wallet(flow)
    totals, _, runes = _inventory(current, flow)
    accepted = []
    for task in tasks:
        qid = task["id"]
        old = before.get(qid)
        if old is not None and old["taskClass"] not in (None, GROWTH_CLASS):
            _fail(flow, "成长任务分类异常，停止")
        if old is not None and old["status"] != 0:
            continue
        stage = "接取%s" % task["name"]
        reply = _read(flow, "scene.questHandler.acceptQuest", {"qId": qid}, stage + "失败，停止且不重发")
        _no_consume(flow, reply, stage)
        if reply.get("give") not in (None, []):
            _fail(flow, stage + "出现非预期奖励，停止")
        _same_wallet(flow, wallet, stage)
        if sleep:
            sleep(SLEEP)
        current = _refresh(flow, info, record_index)
        after = _quest_list(flow)
        _diff_quests(flow, before, after, qid)
        entry = after.get(qid)
        if entry is None or entry["status"] != 1 or entry["taskClass"] not in (None, GROWTH_CLASS):
            _fail(flow, stage + "后任务未出现在进行中列表，停止且不重发")
        fresh_totals, _, fresh_runes = _inventory(current, flow)
        if fresh_totals != totals or fresh_runes != runes:
            _fail(flow, stage + "后背包发生变化，停止")
        _same_wallet(flow, wallet, stage + "回读")
        before = after
        accepted.append(qid)
        print("[成长挑战] 已接取：%s" % task["name"])
    if not accepted:
        print("[成长挑战] 当前没有待接取的免费 PvE 任务，不提交任何写请求")
    else:
        print("[成长挑战] 本次接取 %d 项；只接取，不战斗、不提交领奖" % len(accepted))
    return {"accepted": tuple(accepted), "count": len(accepted), "world_boss_excluded": 12}


def run_novice_claim(flow, info, record_index, *, sleep=time.sleep, policy=None):
    """仅提交服务器明确标为可领的新手任务/当天礼包，核对标记、钱包与物品入包。"""
    if type(record_index) is not int or not 0 <= record_index <= 7 or not isinstance(info, dict):
        raise ValueError("新手有礼：存档槽位或资料无效")
    p = _policy_novice_default() if policy is None else policy
    try:
        tasks = p["tasks"]
        if not isinstance(tasks, dict) or len(tasks) != 36:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("新手有礼：策略资料无效")
    current = _refresh(flow, info, record_index)
    before = _quest_list(flow)
    wallet = _wallet(flow)
    totals, free, runes = _inventory(current, flow)
    order = sorted(tasks.values(), key=lambda x: (x["order"], x["id"]))
    claimed, gains, reported = [], Counter(), Counter()
    no_room = []
    for task in order:
        qid = task["id"]
        entry = before.get(qid)
        if entry is None or entry["status"] != 2:
            continue
        if entry["taskClass"] != NOVICE_CLASS:
            _fail(flow, "新手任务分类异常，停止")
        if not _has_room(totals, free, task["classes"]):
            no_room.append(qid)
            print("[新手有礼] 背包空位不足，暂不领取：%s" % task["name"])
            continue
        stage = "领取%s" % task["name"]
        reply = _read(flow, "scene.questHandler.commitQuest", {"qId": qid}, stage + "失败，停止且不重发")
        _no_consume(flow, reply, stage)
        _same_wallet(flow, wallet, stage)
        give = reply.get("give")
        actual_give = Counter()
        if give is not None:
            if not isinstance(give, list):
                _fail(flow, stage + "回包奖励格式异常，停止")
            for row in give:
                if not isinstance(row, dict):
                    _fail(flow, stage + "回包奖励记录异常，停止")
                kind, sub, count = row.get("type"), row.get("subType"), row.get("count")
                if type(kind) is not str or type(sub) is not str or type(count) is not int or count <= 0:
                    _fail(flow, stage + "回包奖励数量格式异常，停止")
                actual_give[(kind, sub)] += count
            if actual_give != task["expected"]:
                _fail(flow, stage + "回包奖励与官方清单不符，停止")
        if sleep:
            sleep(SLEEP)
        current = _refresh(flow, info, record_index)
        after = _quest_list(flow)
        if set(after) != set(before) or any(
                other != qid and after[other]["row"] != entry_other["row"]
                for other, entry_other in before.items()):
            _fail(flow, stage + "后任务列表出现范围外变化，停止")
        if qid not in after or after[qid]["status"] != 3 or after[qid]["taskClass"] != NOVICE_CLASS:
            _fail(flow, stage + "后未确认已领取状态，停止且不重发")
        fresh_totals, fresh_free, fresh_runes = _inventory(current, flow)
        expected_free = dict(free)
        for pid, amount in task["items"].items():
            if amount > 0 and totals[pid] == 0:
                slot = task["classes"][pid]
                expected_free[slot] -= 1
        if fresh_runes != runes or fresh_free != expected_free:
            _fail(flow, stage + "后灵符栏或背包容量发生变化，停止")
        if fresh_totals - totals != task["items"] or any(fresh_totals[pid] < count for pid, count in totals.items()):
            _fail(flow, stage + "后物品入包与官方奖励不符，停止")
        _same_wallet(flow, wallet, stage + "回读")
        before, totals, free = after, fresh_totals, fresh_free
        claimed.append(qid)
        gains.update(task["items"])
        if give is not None:
            reported.update({kind + "." + sub: count for (kind, sub), count in actual_give.items() if kind != "item"})
        print("[新手有礼] 已领取并回读：%s；物品奖励：%s" % (task["name"], format_items("item", task["items"]) or "无"))
    if not claimed:
        print("[新手有礼] 当前没有可领取的新手奖励%s，不提交任何写请求" %
              ("（部分因背包空位不足而保留）" if no_room else ""))
    else:
        print("[新手有礼] 本次领取 %d 项，物品实际入包：%s%s" %
              (len(claimed), format_items("item", gains) or "无", ("；因空位保留 %d 项" % len(no_room)) if no_room else ""))
    return {"claimed": tuple(claimed), "count": len(claimed), "gains": dict(gains),
            "reported_non_items": dict(reported), "kept_for_space": tuple(no_room)}
