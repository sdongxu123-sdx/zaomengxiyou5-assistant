"""仙晶任务：按当前主角色选择官方 WhiteDragonHelper 活动，仅领取已完成奖励。"""
from collections import Counter
from copy import deepcopy
import json
import time

from game_version import config_table_path, beijing_now, _date
from lanyue_reward_names import format_counts
from lanyue_taskbook_runner import (_wallet, _same_wallet, _no_consume, _inventory, _refresh,
                                   _quest_list, _has_room, _fail)

KEY = "RUN_XIANJING_CLAIM"
FALLBACK = "仙晶任务"
SLEEP = 0.8


def _table(name):
    rows = json.loads(config_table_path(name).read_text(encoding="utf-8-sig"))
    if not isinstance(rows, dict):
        raise ValueError("仙晶任务官方表格式无效：" + name)
    return rows


def _role_family(char_id, roles):
    if type(char_id) not in (str, int) or not str(char_id).isascii() or not str(char_id).isdigit():
        return None
    row = roles.get(str(char_id))
    if not isinstance(row, dict) or str(row.get("id")) != str(char_id):
        return None
    family = row.get("roleType")
    return family if type(family) is int and 1 <= family <= 8 else None


def _helper(family, helpers):
    row = helpers.get(str(family))
    if (not isinstance(row, dict) or row.get("id") != family or row.get("roleConditions") != family
            or type(row.get("activityId")) is not int):
        return None
    title = row.get("titleName")
    parts = title.split(";") if isinstance(title, str) else []
    if len(parts) < 3 or any(not x.strip() for x in parts[:3]):
        return None
    return {"title": parts[0], "task_title": parts[1], "reward_title": parts[2],
            "activity_id": row["activityId"], "family": family}


def title_for_role_id(char_id):
    """Public display helper: official charId; no role or unknown mapping -> 仙晶任务."""
    try:
        result = _helper(_role_family(char_id, _table("Role")), _table("WhiteDragonHelper"))
        return result["title"] if result else FALLBACK
    except (OSError, ValueError, TypeError, KeyError):
        return FALLBACK


def _char_ids(info):
    return tuple(str(info[key].get("charId")) for key in ("p1", "p2")
                 if isinstance(info,dict) and isinstance(info.get(key),dict) and info[key])


def activity_title(info):
    """Use a single confirmed family; ambiguous or unknown entry returns 仙晶任务."""
    names = {title_for_role_id(cid) for cid in _char_ids(info)}
    return next(iter(names)) if len(names) == 1 else FALLBACK


def _policy(info, now=None):
    roles, helpers, activities = _table("Role"), _table("WhiteDragonHelper"), _table("Activity")
    families = {_role_family(cid, roles) for cid in _char_ids(info)}
    if not families or None in families:
        return None
    moment = beijing_now(now)
    candidates = []
    for role in families:
        helper = _helper(role, helpers)
        if not helper:
            return None
        activity = activities.get(str(helper["activity_id"]))
        if (not isinstance(activity, dict) or activity.get("id") != helper["activity_id"]
                or activity.get("roleConditions") != role
                or str(activity.get("posName", "")).split(";")[-1] != "whiteDragonTask__%d" % role
                or not _date(activity["shelfTime"]) <= moment <= _date(activity["underTime"])):
            return None
        candidates.append(helper)
    # The entry can contain two different roles. Without a proven active-role
    # selector, only common quests can be claimed; display the generic title.
    family = next(iter(families)) if len(families) == 1 else None
    helper = candidates[0] if family is not None else {"title": FALLBACK, "task_title":"任务", "reward_title":"奖励", "family":None}
    tasks, rewards = _table("WhiteDragonTask"), _table("Reward")
    props, equipment = _table("Prop"), _table("Equipment")
    parsed, excluded = {}, set()
    for key, task in tasks.items():
        if (not isinstance(task, dict) or type(task.get("id")) is not int or str(task["id"]) != key):
            raise ValueError("仙晶任务编号格式异常")
        if task.get("roleConditions") not in (0, family):
            continue
        qid, cls, tab = task["id"], task.get("taskClass"), task.get("tabLabel")
        if cls not in (84, 85) or task.get("label") != cls or tab not in (0, 1, 2, 3, 4):
            raise ValueError("仙晶任务分类异常")
        # 不由已完成状态推断至尊特权已购；不触碰 buff、超值折扣或购买。
        if cls != 84 or tab == 4:
            excluded.add(qid)
            continue
        name = task.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("仙晶任务名称缺失")
        reward = rewards.get(str(task.get("rewardId")))
        if not isinstance(reward, dict) or str(reward.get("id")) != str(task.get("rewardId")):
            raise ValueError("仙晶任务奖励映射无效")
        groups = [str(reward.get(field, "")).split(";") for field in ("type", "subType", "count")]
        if len({len(g) for g in groups}) != 1:
            raise ValueError("仙晶任务奖励字段不对齐")
        items, equips, classes = Counter(), Counter(), {}
        for kind, ids, amounts in zip(*groups):
            ids, amounts = ids.split(","), amounts.split(",")
            if len(ids) != len(amounts) or kind not in ("item", "equipment"):
                raise ValueError("仙晶任务普通奖励类型无法安全核对")
            for pid, amount in zip(ids, amounts):
                if not pid.isascii() or not pid.isdigit() or not amount.isascii() or not amount.isdigit() or int(amount) <= 0:
                    raise ValueError("仙晶任务奖励数量格式异常")
                if kind == "item":
                    prop = props.get(pid)
                    if not isinstance(prop, dict) or str(prop.get("id")) != pid or prop.get("type") != "item" or type(prop.get("isConsume")) is not int or prop["isConsume"] not in (0, 1):
                        raise ValueError("仙晶任务物品配置不明")
                    items[pid] += int(amount)
                    classes[pid] = prop["isConsume"]
                else:
                    cfg = equipment.get(pid)
                    if not isinstance(cfg, dict) or str(cfg.get("id")) != pid or cfg.get("type") != "equipment":
                        raise ValueError("仙晶任务装备配置不明")
                    equips[pid] += int(amount)
        parsed[qid] = {"name": name, "id": qid, "order": task.get("order", qid), "tab":tab,
                       "cls": cls, "daily": task.get("resetType") == 1,
                       "items":items, "equips":equips, "classes":classes}
    if not parsed:
        return None
    return dict(helper, tasks=parsed, excluded=excluded)


def _active(info):
    state = info.get("whiteDragon")
    return isinstance(state, dict) and (state.get("enable") is True or type(state.get("enable")) is int and state["enable"] == 1)


def _equip_state(info, flow):
    bag = info.get("bag", {})
    equip, maximum = bag.get("equip"), bag.get("equipBagMax")
    if not isinstance(equip, dict) or type(maximum) is not int or maximum <= 0 or len(equip) > maximum:
        return None
    if any(not isinstance(row, dict) or not str(row.get("id", "")).isdigit() for row in equip.values()):
        return None
    return deepcopy(equip), maximum


def _give(flow, reply, task):
    rows = reply.get("give")
    if rows is None:
        return
    if not isinstance(rows, list):
        _fail(flow, "仙晶任务领奖回包奖励格式异常")
    actual = Counter()
    for row in rows:
        if (not isinstance(row, dict) or row.get("type") not in ("item", "equipment")
                or type(row.get("subType")) not in (str, int) or type(row.get("count")) is not int or row["count"] <= 0):
            _fail(flow, "仙晶任务领奖回包奖励类型或数量异常")
        actual[(row["type"], str(row["subType"]))] += row["count"]
    expected = Counter({("item", pid): count for pid,count in task["items"].items()})
    expected.update({("equipment", pid): count for pid,count in task["equips"].items()})
    if actual != expected:
        _fail(flow, "仙晶任务奖励回包与官方配置不一致，停止且不重发")


def run(flow, info, record_index, *, sleep=time.sleep, now=None):
    if type(record_index) is not int or not 0 <= record_index <= 7 or not isinstance(info, dict):
        raise ValueError("仙晶任务存档资料无效")
    _refresh(flow, info, record_index)
    policy = _policy(info, now)
    title = policy["title"] if policy else FALLBACK
    result = {"claimed": (), "count": 0, "gains": {}, "kept": ()}
    if not policy or not _active(info):
        state=info.get("whiteDragon")
        explicitly_closed=isinstance(state,dict) and (state.get("enable") is False or type(state.get("enable")) is int and state["enable"]==0)
        if policy and explicitly_closed:
            print("[%s] 当前存档活动未开放，正常跳过，不发送领取请求" % title)
        else:
            print("[%s] 当前存档未确认对应活动开放；不发送领取请求" % title)
        return result
    char_ids = _char_ids(info)
    before = _quest_list(flow)
    wallet = _wallet(flow)
    totals, free, runes = _inventory(info, flow)
    claimed, kept, gains = [], [], Counter()
    for task in sorted(policy["tasks"].values(), key=lambda x: (x["tab"], x["order"],x["id"])):
        qid = task["id"]
        entry = before.get(qid)
        if not entry or entry["status"] != 2:
            continue
        if entry.get("taskClass") not in (None, task["cls"]):
            _fail(flow, "仙晶任务服务器分类与官方配置不一致")
        if not _active(info) or _char_ids(info) != char_ids:
            _fail(flow, "仙晶任务活动或主角色变化，停止")
        if not _has_room(totals, free, task["classes"]):
            kept.append(qid); print("[%s] %s：背包空间不足，保留不领" % (title, task["name"])); continue
        equip_before = _equip_state(info, flow)
        if task["equips"] and (not equip_before or equip_before[1] - len(equip_before[0]) < sum(task["equips"].values())):
            kept.append(qid); print("[%s] %s：装备背包空间不足或无法核对，保留不领" % (title, task["name"])); continue
        for pid, cls in task["classes"].items():
            if any(row.get("isConsume") != cls for row in info["bag"]["item"].values() if str(row.get("id")) == pid and row.get("count",0) > 0):
                _fail(flow, "仙晶任务背包物品分类与官方不符")
        day_marker = (info.get("everyDaySetting") or {}).get("resetTime")
        _same_wallet(flow, wallet, title+"领奖前")
        reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            _fail(flow, "仙晶任务领奖未获确认，停止且不重发")
        _no_consume(flow, reply, title+"领奖")
        _give(flow, reply, task)
        _same_wallet(flow, wallet, title+"领奖")
        if sleep:
            sleep(SLEEP)
        _refresh(flow, info, record_index)
        after = _quest_list(flow)
        if (not _active(info) or _char_ids(info) != char_ids
                or (info.get("everyDaySetting") or {}).get("resetTime") != day_marker):
            _fail(flow, "仙晶任务角色、活动或每日重置变化，停止且不重发")
        target = after.get(qid)
        if not target or target["status"] != 3 or target.get("taskClass") not in (None, task["cls"]):
            _fail(flow, "仙晶任务领奖后未确认已领取，停止且不重发")
        if any(other != qid and row["status"] == 3 and before.get(other, {}).get("status") != 3 for other,row in after.items()):
            _fail(flow, "仙晶任务领奖后其它任务也变为已领取，停止且不重发")
        fresh_totals, fresh_free, fresh_runes = _inventory(info, flow)
        expected_totals = totals.copy(); expected_totals.update(task["items"])
        expected_free = dict(free)
        for pid, amount in task["items"].items():
            if totals[pid] == 0:
                expected_free[task["classes"][pid]] -= 1
        if fresh_totals != expected_totals or fresh_free != expected_free or fresh_runes != runes:
            _fail(flow, "仙晶任务物品实际入包、背包容量或灵符变化与预期不符")
        if equip_before:
            equip_after = _equip_state(info, flow)
            if (not equip_after or equip_after[1] != equip_before[1]
                    or any(equip_after[0].get(k) != v for k,v in equip_before[0].items())):
                _fail(flow, "仙晶任务原有装备或容量变化，停止")
            added = Counter(str(v["id"]) for k,v in equip_after[0].items() if k not in equip_before[0])
            if added != task["equips"]:
                _fail(flow, "仙晶任务装备实际入包未获确认")
        _same_wallet(flow, wallet, title+"领奖回读")
        before, totals, free, runes = after, fresh_totals, fresh_free, fresh_runes
        claimed.append(qid)
        actual = Counter({("item", pid): count for pid,count in task["items"].items()})
        actual.update({("equipment", pid): count for pid,count in task["equips"].items()})
        gains.update(actual)
        print("[%s·%s] %s：已领取并核对 %s" % (title,policy["task_title"] if task["tab"]==0 else policy["reward_title"],task["name"],format_counts(actual)))
    reserved = [qid for qid in policy["excluded"] if before.get(qid, {}).get("status") == 2]
    if reserved:
        print("[%s] %d项至尊或特殊奖励未确认解锁，保留不领" % (title,len(reserved)))
    if not claimed:
        print("[%s] 没有可安全领取的已完成普通任务或奖励" % title)
    return {"claimed": tuple(claimed), "count": len(claimed), "gains": {k+":"+pid: n for (k,pid),n in gains.items()}, "kept": tuple(kept)}
