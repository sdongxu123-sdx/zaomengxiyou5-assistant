"""成长挑战免费战斗任务：主线指定关卡与单人蛮荒的严格推进、领奖。

只读取最新官方表；只处理已经接取的任务（或服务器仍开放接取时补接），
每场写入均核对回执、钱包、库存及任务进度。奖励只允许该任务的官方
成长经验与物品；异常、未知或结果不符立即停止并由守卫阻断后续请求。
"""
from __future__ import annotations

from lanyue_reward_names import reward_name
from collections import Counter
import copy
import json
import random
import time

from lanyue_taskbook_runner import (
    GROWTH_CLASS, _fail, _has_room, _inventory, _no_consume, _ok,
    _quest_list, _read, _refresh, _same_wallet, _tables, _wallet,
)


SLEEP = 1.2
MAIN_IDS = tuple(range(831001, 831017))
MANHUANG_IDS = tuple(range(831035, 831039))
MAIN_BATTLES = (1, 4, 8, 16)
MANHUANG_BATTLES = (1, 5, 10, 20)
MAIN_MIDS = tuple(range(3, 49, 3))
MANHUANG_MIDS = tuple(range(1400101, 1400105))
NON_ITEM_KEYS = {
    "exp": {"feather"},
    "petAttr": {"petEXP"},
    "coin": {"exp", "spirit"},
}


def _parts(reward):
    kinds = [x.strip() for x in str(reward["type"]).replace(";", ",").split(",")]
    subs = [x.strip() for x in str(reward["subType"]).replace(";", ",").split(",")]
    counts = [x.strip() for x in str(reward["count"]).replace(";", ",").split(",")]
    if len(kinds) == 1 and len(subs) > 1:
        kinds *= len(subs)
    if not (len(kinds) == len(subs) == len(counts) == 2):
        raise ValueError("reward field count")
    return list(zip(kinds, subs, counts))


def _reward_policy(task, rewards, props):
    kind = str(task["rewardId"])
    reward = rewards[kind]
    if str(reward.get("id")) != kind:
        raise ValueError("reward id")
    growth_exp = None
    items = {}
    for typ, sub, raw_count in _parts(reward):
        if not raw_count.isascii() or not raw_count.isdigit():
            raise ValueError("reward count")
        count = int(raw_count)
        if count <= 0:
            raise ValueError("reward count")
        if typ == "coin" and sub == "growthExp":
            if growth_exp is not None:
                raise ValueError("duplicate growth exp")
            growth_exp = count
        elif typ == "item":
            if not sub.isascii() or not sub.isdigit():
                raise ValueError("reward item id")
            prop = props[sub]
            cls = prop.get("isConsume")
            if (prop.get("type") != "item" or str(prop.get("id")) != sub
                    or type(cls) is not int or cls not in (0, 1)):
                raise ValueError("item prop")
            items[sub] = items.get(sub, 0) + count
        else:
            raise ValueError("unsupported reward")
    if growth_exp is None or len(items) != 1:
        raise ValueError("unexpected reward shape")
    pid, count = next(iter(items.items()))
    return {"reward_id": kind, "exp": growth_exp, "item": pid, "count": count,
            "item_class": props[pid]["isConsume"]}


def _policy_from_tables(task_table, helper_table, dungeon_table, rewards, props):
    try:
        helper = helper_table["1"]
        if (str(helper["buffTaskId"]) != "839001"
                or helper.get("growthChallengeTime") != "2025-7-1 00:00:00"
                or type(helper.get("levelMax")) is not int or helper["levelMax"] <= 0):
            raise ValueError("helper")
        raw_max = str(helper["growthExpMax"])
        if not raw_max.isascii() or not raw_max.isdigit() or int(raw_max) <= 0:
            raise ValueError("exp max")
        main, manhuang = [], []
        if len(task_table) != 48:
            raise ValueError("task row count")
        for qid, mid in zip(MAIN_IDS, MAIN_MIDS):
            raw = task_table[str(qid)]
            name = raw.get("name")
            if (raw.get("id") != str(qid) or raw.get("taskClass") != GROWTH_CLASS
                    or raw.get("taskType") != 0 or raw.get("openModule") != "battle"
                    or str(raw.get("targetId")) != str(mid) or str(raw.get("targetNum")) != "1"
                    or not isinstance(name, str) or not name.strip()):
                raise ValueError("main task mapping")
            stage = dungeon_table[str(mid)]
            if (type(stage.get("id")) is not int or stage["id"] != mid
                    or stage.get("consume_type") != "-1" or stage.get("consume_count") != -1
                    or stage.get("teamMinNum") != 1 or stage.get("teamMaxNum") != 1
                    or stage.get("dailyCountMax") != -1
                    or stage.get("finishBId") != 0 or stage.get("replayBId") != 0):
                raise ValueError("main dungeon")
            row = {"id": qid, "name": name, "mid": mid, "progress_key": str(mid), "target": 1}
            row.update(_reward_policy(raw, rewards, props))
            main.append(row)
        for offset, (qid, multi) in enumerate(zip(MANHUANG_IDS, MANHUANG_MIDS)):
            raw = task_table[str(qid)]
            solo = multi + 10000
            name = dungeon_table[str(solo)].get("name")
            if (raw.get("id") != str(qid) or raw.get("taskClass") != GROWTH_CLASS
                    or raw.get("taskType") != 0 or raw.get("openModule") != "teamThree"
                    or str(raw.get("targetId")) != str(multi) or str(raw.get("targetNum")) != "5"
                    or not isinstance(name, str) or not name.strip()):
                raise ValueError("manhuang task mapping")
            stage = dungeon_table[str(solo)]
            drops = str(stage.get("dropId", "")).split(";")
            shared = dungeon_table[str(multi)]
            if (type(stage.get("id")) is not int or stage["id"] != solo
                    or stage.get("consume_type") != "-1" or stage.get("consume_count") != -1
                    or stage.get("difficult") != 3 or stage.get("finishBId") != multi
                    or stage.get("replayBId") != solo or any(x != "-1" for x in drops)
                    or shared.get("id") != multi or shared.get("finishBId") != 0):
                raise ValueError("manhuang solo dungeon")
            row = {"id": qid, "name": "蛮荒·" + name, "mid": solo, "multi": multi,
                   "progress_key": str(multi), "target": 5}
            row.update(_reward_policy(raw, rewards, props))
            if row["item_class"] != 1 or row["exp"] != 20 or row["count"] != 10:
                raise ValueError("manhuang reward invariants")
            manhuang.append(row)
        if len({r["id"] for r in main + manhuang}) != 20:
            raise ValueError("duplicate task")
        return {"main": tuple(main), "manhuang": tuple(manhuang), "exp_max": int(raw_max)}
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        _fail(None, "官方成长战斗任务、奖励或副本资料无法确认，停止")


def _policy():
    return _policy_from_tables(*_tables(
        "GrowthChallengeTask.json", "GrowthHelper.json", "Dungeon.json", "Reward.json", "Prop.json"))


def _checked_policy(policy, kind, exp_max=None):
    """验证策略形状；对外只接受由同一官方解析器生成的完整策略。"""
    ids = MAIN_IDS if kind == "main" else MANHUANG_IDS
    mids = MAIN_MIDS if kind == "main" else tuple(x + 10000 for x in MANHUANG_MIDS)
    try:
        rows = policy[kind]
        if not isinstance(rows, (tuple, list)) or len(rows) != len(ids):
            raise ValueError
        for qid, mid, row in zip(ids, mids, rows):
            if (row["id"] != qid or row["mid"] != mid or row["target"] != (1 if kind == "main" else 5)
                    or row["progress_key"] != str(mid if kind == "main" else mid - 10000)
                    or not row["name"] or type(row["exp"]) is not int or row["exp"] <= 0
                    or type(row["count"]) is not int or row["count"] <= 0
                    or type(row["item_class"]) is not int or row["item_class"] not in (0, 1)
                    or not str(row["item"]).isdigit() or not str(row["reward_id"]).isdigit()):
                raise ValueError
        if exp_max is not None and (type(exp_max) is not int or exp_max <= 0):
            raise ValueError
        return rows
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("成长战斗：策略资料无效")


def _task_state(snapshot, task, flow):
    entry = snapshot.get(task["id"])
    if entry is None:
        return "missing", 0
    if entry["taskClass"] != GROWTH_CLASS:
        _fail(flow, "成长战斗任务分类异常，停止")
    row, status = entry["row"], entry["status"]
    progress = row.get("progress", {})
    if not isinstance(progress, dict):
        _fail(flow, "成长战斗任务进度格式异常，停止")
    key = task["progress_key"]
    if any(not isinstance(k, str) or k != key for k in progress):
        _fail(flow, "成长战斗任务出现范围外进度，停止")
    value = progress.get(key, 0)
    if type(value) is not int or not 0 <= value <= task["target"]:
        _fail(flow, "成长战斗任务进度数值异常，停止")
    if status in (2, 3) and value != task["target"]:
        _fail(flow, "成长战斗任务状态与进度不一致，停止")
    if status == 1 and value >= task["target"]:
        _fail(flow, "成长战斗任务已满额但服务器尚未标为可领，停止且不重试")
    return status, value


def _others_same(before, after, qid, group_ids, flow, stage):
    for other in group_ids:
        if other == qid:
            continue
        old = before.get(other)
        new = after.get(other)
        if (old is None) != (new is None) or (old is not None and old["row"] != new["row"]):
            _fail(flow, stage + "后其它成长战斗任务变化，停止")


def _growth_exp(info, flow):
    gc = info.get("growthChallenge")
    if not isinstance(gc, dict) or type(gc.get("exp")) is not int or gc["exp"] < 0:
        _fail(flow, "成长挑战经验余额格式异常，停止")
    return gc["exp"]


def _inventory_state(info, flow):
    totals, free, runes = _inventory(info, flow)
    return totals.copy(), copy.deepcopy(free), copy.deepcopy(runes)


def _same_bag(info, flow, baseline, stage):
    if _inventory_state(info, flow) != baseline:
        _fail(flow, stage + "后背包或灵符栏发生变化，停止")


def _resource_only(flow, reply, stage):
    """战斗结算可附带只读展示的资源，必须是已知资源或空；物品需另行核对入包。"""
    give = reply.get("give")
    if give is None:
        return {}
    if not isinstance(give, list):
        _fail(flow, stage + "回包奖励格式异常，停止")
    out = Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, stage + "回包奖励记录格式异常，停止")
        kind = row.get("type")
        if not isinstance(kind, str) or kind not in NON_ITEM_KEYS:
            _fail(flow, stage + "出现需核对的额外奖励，停止")
        subtype = str(row.get("subType"))
        if subtype not in NON_ITEM_KEYS[kind]:
            _fail(flow, stage + "出现未知资源奖励，停止")
        amount = row.get("count")
        if type(amount) is not int or amount <= 0:
            _fail(flow, stage + "资源奖励数量异常，停止")
        out[kind + "." + subtype] += amount
    return dict(out)


def _report_give(flow, reply, task, stage):
    """核对可选的 give 回显；真实余额与入包始终另行严格验证。"""
    give = reply.get("give")
    if give is None:
        return
    if not isinstance(give, list):
        _fail(flow, stage + "奖励回显格式异常，停止")
    seen = Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, stage + "奖励记录格式异常，停止")
        kind, subtype, amount = row.get("type"), str(row.get("subType")), row.get("count")
        if type(amount) is not int or amount <= 0:
            _fail(flow, stage + "奖励数量异常，停止")
        if kind == "coin" and subtype == "growthExp":
            seen[("coin", subtype)] += amount
        elif kind == "item" and subtype == task["item"]:
            seen[("item", subtype)] += amount
        else:
            _fail(flow, stage + "出现官方任务奖励以外的回显，停止")
    expected = Counter({("coin", "growthExp"): task["exp"], ("item", task["item"]): task["count"]})
    if seen != expected:
        _fail(flow, stage + "奖励回显与官方任务奖励不一致，停止")


def _accept(flow, info, slot, task, before, group_ids, wallet, bag, exp, sleep, stage):
    reply = _read(flow, "scene.questHandler.acceptQuest", {"qId": task["id"]}, stage + "接取回执失败，停止且不重试")
    _no_consume(flow, reply, stage + "接取")
    if reply.get("give") not in (None, []):
        _fail(flow, stage + "接取出现非预期奖励，停止")
    _same_wallet(flow, wallet, stage + "接取")
    if sleep:
        sleep(SLEEP)
    _refresh(flow, info, slot)
    after = _quest_list(flow)
    _others_same(before, after, task["id"], group_ids, flow, stage + "接取")
    entry = after.get(task["id"])
    if entry is None or entry["taskClass"] != GROWTH_CLASS or entry["status"] != 1:
        _fail(flow, stage + "接取后未进入进行中列表，停止且不重试")
    status, value = _task_state(after, task, flow)
    if status != 1 or value != 0:
        _fail(flow, stage + "接取后进度不是零起点，停止")
    _same_bag(info, flow, bag, stage + "接取")
    if _growth_exp(info, flow) != exp:
        _fail(flow, stage + "接取后成长经验发生变化，停止")
    _same_wallet(flow, wallet, stage + "接取回读")
    return after


def _claim(flow, info, slot, task, before, group_ids, wallet, bag, exp_baseline, exp_max, sleep, stage):
    status, _ = _task_state(before, task, flow)
    if status != 2:
        _fail(flow, stage + "领奖前任务不是可领取状态，停止")
    totals, free, _ = bag
    if not _has_room(totals, free, {task["item"]: task["item_class"]}):
        return False, False, exp_baseline, 0
    if exp_baseline + task["exp"] > exp_max:
        return False, False, exp_baseline, 0
    reply = _read(flow, "scene.questHandler.commitQuest", {"qId": task["id"]}, stage + "领奖回执失败，停止且不重试")
    _no_consume(flow, reply, stage + "领奖")
    _same_wallet(flow, wallet, stage + "领奖")
    _report_give(flow, reply, task, stage + "领奖")
    if sleep:
        sleep(SLEEP)
    _refresh(flow, info, slot)
    after = _quest_list(flow)
    _others_same(before, after, task["id"], group_ids, flow, stage + "领奖")
    if _task_state(after, task, flow) != (3, task["target"]):
        _fail(flow, stage + "领奖后任务未标记已领，停止且不重发")
    after_bag = _inventory_state(info, flow)
    expected_free = dict(free)
    if totals[task["item"]] == 0:
        # 新物品种类占用对应栏一个空格；已有正数堆叠只增加数量，不占新格。
        expected_free[task["item_class"]] -= 1
    if after_bag[1] != expected_free or after_bag[2] != bag[2] or after_bag[0] != totals + Counter({task["item"]: task["count"]}):
        _fail(flow, stage + "领奖后实际物品入包与官方奖励不一致，停止")
    if _growth_exp(info, flow) != exp_baseline + task["exp"]:
        _fail(flow, stage + "领奖后成长经验增量与官方奖励不一致，停止")
    _same_wallet(flow, wallet, stage + "领奖回读")
    return True, True, exp_baseline + task["exp"], task["exp"]


def _run(flow, info, record_index, kind, task_choice, battles, sleep, policy):
    if type(record_index) is not int or not 0 <= record_index <= 7 or not isinstance(info, dict):
        raise ValueError("成长战斗：存档槽位或资料无效")
    label = "成长主线" if kind == "main" else "成长蛮荒"
    ids = MAIN_IDS if kind == "main" else MANHUANG_IDS
    choices = MAIN_BATTLES if kind == "main" else MANHUANG_BATTLES
    if not isinstance(task_choice, str) or (task_choice != "all" and task_choice not in {str(x) for x in ids}):
        raise ValueError(label + "：所选任务不在官方免费战斗任务范围内。")
    if type(battles) is not int or not 1 <= battles <= max(choices):
        raise ValueError(label + "：本次最多通关场数不在允许档位内。")
    p = _policy() if policy is None else policy
    rows = _checked_policy(p, kind, p.get("exp_max") if isinstance(p, dict) else None)
    exp_max = p["exp_max"]
    tasks = list(rows) if task_choice == "all" else [r for r in rows if r["id"] == int(task_choice)]
    _refresh(flow, info, record_index)
    snapshot = _quest_list(flow)
    wallet = _wallet(flow)
    bag = _inventory_state(info, flow)
    exp = _growth_exp(info, flow)
    budget = battles
    accepted, claimed, completed = [], [], []
    battle_count, total_exp, reported = 0, 0, Counter()
    for task in tasks:
        qid, name, target = task["id"], task["name"], task["target"]
        if budget <= 0:
            break
        stage = name
        status, value = _task_state(snapshot, task, flow)
        if status == 3:
            continue
        totals, free, _ = bag
        if not _has_room(totals, free, {task["item"]: task["item_class"]}) or exp + task["exp"] > exp_max:
            continue
        if status in ("missing", 0):
            snapshot = _accept(flow, info, record_index, task, snapshot, ids, wallet, bag, exp, sleep, stage)
            accepted.append(qid)
            status, value = _task_state(snapshot, task, flow)
        if status == 1:
            while value < target and budget > 0:
                _same_wallet(flow, wallet, stage + "开局前")
                if _growth_exp(info, flow) != exp:
                    _fail(flow, stage + "战斗前成长经验发生变化，停止")
                client_rnd = random.randint(0, 9999)
                created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                                {"mid": task["mid"], "rnd": client_rnd}, stage + "开局回执失败，停止且不重试")
                _no_consume(flow, created, stage + "开局")
                server_rnd = created.get("rnd")
                if type(server_rnd) is not int or server_rnd < 0:
                    _fail(flow, stage + "开局随机校验值异常，停止")
                _same_wallet(flow, wallet, stage + "开局")
                if kind == "main":
                    params = {"win": 1, "rnd": server_rnd ^ client_rnd, "star": 3, "starInfo": 7,
                              "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
                              "useMagicWeaponCnt": 0, "useBossCardCnt": 0}
                else:
                    params = {"win": 1, "rnd": server_rnd ^ client_rnd, "star": 3, "starInfo": 7}
                finished = _read(flow, "scene.copyHandler.finishSingleCopy", params,
                                 stage + "结算回执失败，停止且不重试")
                _no_consume(flow, finished, stage + "结算")
                _same_wallet(flow, wallet, stage + "结算")
                extra = _resource_only(flow, finished, stage + "结算")
                reported.update(extra)
                if sleep:
                    sleep(SLEEP)
                _refresh(flow, info, record_index)
                after = _quest_list(flow)
                _others_same(snapshot, after, qid, ids, flow, stage + "战斗")
                expected_status = 2 if value + 1 == target else 1
                got = _task_state(after, task, flow)
                if got != (expected_status, value + 1):
                    _fail(flow, stage + "战斗后任务进度未恰好增加一次，停止且不重试")
                _same_bag(info, flow, bag, stage + "战斗")
                if _growth_exp(info, flow) != exp:
                    _fail(flow, stage + "战斗后成长经验发生变化，停止")
                _same_wallet(flow, wallet, stage + "战斗回读")
                snapshot = after
                status, value = got
                budget -= 1
                battle_count += 1
                print("[%s] %s 通关 %d/%d，本次剩余场数预算 %d" % (label, name, value, target, budget))
        if status == 2:
            did_claim, did_complete, exp, gain = _claim(
                flow, info, record_index, task, snapshot, ids, wallet, bag, exp, exp_max, sleep, stage)
            if did_claim:
                claimed.append(qid)
                total_exp += gain
                snapshot = _quest_list(flow)
                bag = _inventory_state(info, flow)
            if did_complete:
                completed.append(qid)
                print("[%s] 已领取 %s 的官方奖励：%s×%d、%s×%d" % (label, name, reward_name("coin", "growthExp"), task["exp"], reward_name("item", task["item"]), task["count"]))
    if not battle_count and not claimed:
        print("[%s] 当前没有可安全推进或领取的任务，不提交新写入" % label)
    else:
        print("[%s] 本次通关 %d 场、接取 %d 项、领奖 %d 项；仅官方任务奖励，不购买不出售" %
              (label, battle_count, len(accepted), len(claimed)))
    return {"battles": battle_count, "accepted": tuple(accepted), "claimed": tuple(claimed),
            "completed": tuple(completed), "reported_growth_exp": total_exp, "reported_resources": dict(reported)}


def run_growth_dungeon(flow, info, record_index, task_choice="all", battles=16, *, sleep=time.sleep, policy=None):
    """推进成长挑战主线战斗任务；每个任务只会领取一次官方奖励。"""
    return _run(flow, info, record_index, "main", task_choice, battles, sleep, policy)


def run_growth_manhuang(flow, info, record_index, task_choice="all", battles=20, *, sleep=time.sleep, policy=None):
    """只推进成长挑战 831035–831038 四关单人蛮荒；不领共享宝箱。"""
    return _run(flow, info, record_index, "manhuang", task_choice, battles, sleep, policy)
