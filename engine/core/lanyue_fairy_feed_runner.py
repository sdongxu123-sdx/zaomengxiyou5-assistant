# -*- coding: utf-8 -*-
"""幻兽灵魂喂养：只给当前出战幻兽消耗游戏内灵魂，严禁点券、购买与妖元喂养。

协议与每日计数来自随项目维护的参考实现；写入后必须重新进入存档，核对
目标幻兽的实际总经验增长、灵魂准确扣除、当日计数与钱包。未获明确真写
授权前只做官方策略、零网络合约测试与真号只读预检。
"""
import copy
from datetime import datetime, timedelta, timezone
import re
import time

import lanyue_taskbook_runner as taskbook

LABEL = "[幻兽灵魂喂养]"
UPGRADE_ROUTE = "scene.fairyHandler.upgrade"
SCOPES = ("both", "main", "secondary")
def valid_count(value):
    return isinstance(value,str) and (value=="all" or (
        1<=len(value)<=10 and value.isascii() and value.isdecimal()
        and not value.startswith("0") and int(value)<=2_147_483_647))

ROLE_NAMES = {0: "主角色", 1: "副角色"}
SLEEP = 1.2
_STAMP = re.compile(r"^\d{4}/\d{1,2}/\d{1,2}-\d{2}:\d{2}:\d{2}$")


def _policy(feed_table, exp_table, vip_table, activity_table):
    """核验四张官方表；仅保留 1–200 级灵魂档，99999 妖元档永不进入策略。"""
    if not all(isinstance(t, dict) and t for t in
               (feed_table, exp_table, vip_table, activity_table)):
        raise ValueError("幻兽喂养官方表结构异常")
    levels = set(range(1, 201))
    if {str(k) for k in range(1, 201)} | {"99999"} != set(feed_table):
        raise ValueError("FairyFeed 等级档不为 1–200 与妖元档")
    tiers, activity_ids = {}, set()
    for level in sorted(levels):
        row = feed_table.get(str(level))
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] != level:
            raise ValueError("FairyFeed 行编号异常")
        for key in ("consume_count", "fairyExpAdd", "feedDayNum", "feedDayNum_Activity"):
            if type(row.get(key)) is not int or row[key] <= 0:
                raise ValueError("FairyFeed 数值字段异常")
        aid = row.get("activityId")
        if type(aid) is not int or aid <= 0:
            raise ValueError("FairyFeed 活动编号异常")
        if row.get("consume_type") != "coin" or row.get("consume_subType") != "spirit":
            raise ValueError("FairyFeed 灵魂档消耗类型异常")
        activity_ids.add(aid)
        tiers[level] = {"cost": row["consume_count"], "exp_add": row["fairyExpAdd"],
                        "daily": row["feedDayNum"], "activity_daily": row["feedDayNum_Activity"],
                        "activity_id": aid}
    if len(activity_ids) != 1:
        raise ValueError("FairyFeed 活动编号不唯一")
    excluded = feed_table.get("99999")
    if not isinstance(excluded, dict) or type(excluded.get("id")) is not int or excluded["id"] != 99999:
        raise ValueError("FairyFeed 妖元档结构异常")
    if {str(k) for k in range(1, 201)} != set(exp_table):
        raise ValueError("FairyExp 等级档不为 1–200")
    exp_need = {}
    for level in sorted(levels):
        row = exp_table.get(str(level))
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] != level:
            raise ValueError("FairyExp 行编号异常")
        need = row.get("fairyExp")
        if type(need) is not int or need <= 0:
            raise ValueError("FairyExp 经验阈值异常")
        exp_need[level] = need
    if {str(k) for k in range(0, 9)} != set(vip_table):
        raise ValueError("VIP 等级表不为 0–8")
    vip_bonus = {}
    for level in range(0, 9):
        row = vip_table.get(str(level))
        bonus = row.get("freeFairyFeedNum") if isinstance(row, dict) else None
        if type(bonus) is not int or bonus < 0:
            raise ValueError("VIP 免费喂养次数异常")
        vip_bonus[level] = bonus
    aid = next(iter(activity_ids))
    activity = activity_table.get(str(aid))
    if not isinstance(activity, dict) or type(activity.get("id")) is not int or activity["id"] != aid:
        raise ValueError("FairyFeed 活动配置缺失")
    shelf, under, weekdays = activity.get("shelfTime"), activity.get("underTime"), activity.get("weekDay")
    if not isinstance(shelf, str) or not _STAMP.fullmatch(shelf) or not isinstance(under, str) or not _STAMP.fullmatch(under):
        raise ValueError("幻兽喂养活动时间格式异常")
    try:
        start = datetime.strptime(shelf, "%Y/%m/%d-%H:%M:%S")
        end = datetime.strptime(under, "%Y/%m/%d-%H:%M:%S")
        days = frozenset(int(part) for part in weekdays.split(";"))
    except (AttributeError, TypeError, ValueError):
        raise ValueError("幻兽喂养活动时间或星期异常")
    if start > end or not days or not days <= set(range(7)):
        raise ValueError("幻兽喂养活动范围异常")
    return {"tiers": tiers, "exp_need": exp_need, "vip_bonus": vip_bonus,
            "activity": {"id": aid, "start": start, "end": end, "weekdays": days}}


def _policy_default():
    return _policy(*taskbook._tables("FairyFeed.json", "FairyExp.json", "VIP.json", "Activity.json"))


def _checked_policy(policy):
    if not isinstance(policy, dict) or set(policy) != {"tiers", "exp_need", "vip_bonus", "activity"}:
        raise ValueError("幻兽喂养策略结构异常")
    tiers, exp_need, vip_bonus, activity = [policy[k] for k in ("tiers", "exp_need", "vip_bonus", "activity")]
    expected = {"cost", "exp_add", "daily", "activity_daily", "activity_id"}
    if not isinstance(tiers, dict) or set(tiers) != set(range(1, 201)):
        raise ValueError("幻兽喂养策略等级档异常")
    for level, row in tiers.items():
        if not isinstance(row, dict) or set(row) != expected:
            raise ValueError("幻兽喂养策略等级字段异常")
        for key in ("cost", "exp_add", "daily", "activity_daily", "activity_id"):
            if type(row[key]) is not int or row[key] <= 0:
                raise ValueError("幻兽喂养策略数值异常")
    if not isinstance(exp_need, dict) or set(exp_need) != set(range(1, 201)) or any(type(v) is not int or v <= 0 for v in exp_need.values()):
        raise ValueError("幻兽喂养经验阈值策略异常")
    if not isinstance(vip_bonus, dict) or set(vip_bonus) != set(range(9)) or any(type(v) is not int or v < 0 for v in vip_bonus.values()):
        raise ValueError("幻兽喂养 VIP 策略异常")
    if not isinstance(activity, dict) or set(activity) != {"id", "start", "end", "weekdays"}:
        raise ValueError("幻兽喂养活动策略结构异常")
    if type(activity["id"]) is not int or activity["id"] <= 0 or not isinstance(activity["start"], datetime) or not isinstance(activity["end"], datetime) or activity["start"] > activity["end"]:
        raise ValueError("幻兽喂养活动策略时间异常")
    if not isinstance(activity["weekdays"], frozenset) or not activity["weekdays"] or not activity["weekdays"] <= set(range(7)):
        raise ValueError("幻兽喂养活动策略星期异常")
    if {row["activity_id"] for row in tiers.values()} != {activity["id"]}:
        raise ValueError("幻兽喂养策略活动编号不一致")
    return policy


def _beijing_now():
    return datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)


def _activity_open(policy, now):
    act = policy["activity"]
    return act["start"] <= now <= act["end"] and (now.weekday() + 1) % 7 in act["weekdays"]


def _strict_int(value, minimum=0):
    return type(value) is int and value >= minimum


def _total_exp(policy, level, exp):
    return sum(policy["exp_need"][lv] for lv in range(1, level)) + exp


def _read_state(flow, info, policy):
    """读取当前存档的精确投影；缺失每日计数代表 0，非零非法值拒绝。"""
    if not isinstance(info, dict):
        taskbook._fail(flow, "存档结构异常，停止")
    spirit = info.get("spirit")
    if not _strict_int(spirit):
        taskbook._fail(flow, "灵魂余额缺失或格式异常，停止")
    vip = info.get("vip")
    vip_level = vip.get("level") if isinstance(vip, dict) else None
    if type(vip_level) is not int or vip_level not in policy["vip_bonus"]:
        taskbook._fail(flow, "VIP 等级缺失或不在官方表内，停止")
    eds = info.get("everyDaySetting")
    if not isinstance(eds, dict):
        taskbook._fail(flow, "每日计数存档缺失，停止")
    used = {}
    for role in (0, 1):
        key = "feedDayNum_%d" % role
        value = eds[key] if key in eds else 0
        if not _strict_int(value):
            taskbook._fail(flow, "幻兽喂养每日计数格式异常，停止")
        used[role] = value
    bag = info.get("bag")
    if not isinstance(bag, dict) or not isinstance(bag.get("fairy"), (dict, list)):
        taskbook._fail(flow, "幻兽背包结构缺失，停止")
    roles = {}
    for role, key in ((0, "p1"), (1, "p2")):
        body = info.get(key)
        if body is None and role == 1:
            roles[role] = None
            continue
        if not isinstance(body, dict):
            taskbook._fail(flow, ROLE_NAMES[role] + "存档缺失，停止")
        char_level = body.get("level")
        if type(char_level) is not int or char_level <= 0:
            taskbook._fail(flow, ROLE_NAMES[role] + "等级缺失或格式异常，停止")
        equips = body.get("equipments")
        if not isinstance(equips, dict):
            taskbook._fail(flow, ROLE_NAMES[role] + "装备存档缺失，停止")
        node = equips.get("fairy")
        if node is None or node == {}:
            roles[role] = {"char_level": char_level, "fairy": None}
            continue
        if not isinstance(node, dict):
            taskbook._fail(flow, ROLE_NAMES[role] + "出战幻兽存档格式异常，停止")
        entity, fid, name = node.get("entityId"), node.get("id"), node.get("name")
        level, exp = node.get("level"), node.get("exp")
        if not isinstance(entity, str) or not entity or not isinstance(fid, str) or not fid or not isinstance(name, str):
            taskbook._fail(flow, ROLE_NAMES[role] + "出战幻兽身份字段异常，停止")
        if type(level) is not int or level not in policy["tiers"] or not _strict_int(exp):
            taskbook._fail(flow, ROLE_NAMES[role] + "出战幻兽等级或经验格式异常，停止")
        if exp >= policy["exp_need"][level]:
            taskbook._fail(flow, ROLE_NAMES[role] + "出战幻兽经验超出当前等级阈值，停止")
        roles[role] = {"char_level": char_level, "fairy": {"entityId": entity, "id": fid, "name": name,
                       "level": level, "exp": exp, "total_exp": _total_exp(policy, level, exp),
                       "raw": copy.deepcopy(node)}}
    return {"spirit": spirit, "vip_level": vip_level, "vip_raw": copy.deepcopy(vip),
            "bag_fairy": copy.deepcopy(bag["fairy"]), "used": used, "roles": roles}


def _quota(policy, state, role, active):
    roles = state["roles"]
    row = roles[role]
    if row is None or row["fairy"] is None:
        return None, None
    tier = policy["tiers"][row["fairy"]["level"]]
    base = tier["activity_daily"] if active else tier["daily"]
    return base + policy["vip_bonus"][state["vip_level"]], tier


def _decision(policy, state, role, active):
    row = state["roles"][role]
    if row is None:
        return {"ready": False, "reason": "role_unavailable"}
    fairy = row["fairy"]
    if fairy is None:
        return {"ready": False, "reason": "no_fairy"}
    if fairy["level"] >= row["char_level"]:
        return {"ready": False, "reason": "level_cap"}
    total, tier = _quota(policy, state, role, active)
    left = max(0, total - state["used"][role])
    if left <= 0:
        return {"ready": False, "reason": "daily_quota", "total": total}
    if state["spirit"] < tier["cost"]:
        return {"ready": False, "reason": "insufficient_spirit", "total": total}
    return {"ready": True, "cost": tier["cost"], "total": total, "left": left}


def _check_reply(flow, reply, cost):
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        taskbook._fail(flow, "灵魂喂养请求被拒绝或回包异常，停止且不重发")
    consume = reply.get("consume")
    if not isinstance(consume, list) or len(consume) != 1 or not isinstance(consume[0], dict):
        taskbook._fail(flow, "灵魂喂养消耗回包不是唯一明确记录，停止")
    item = consume[0]
    if item.get("type") != "coin" or item.get("subType") != "spirit" or type(item.get("count")) is not int or item["count"] != cost:
        taskbook._fail(flow, "灵魂喂养消耗类型或数量与官方当前等级不符，停止")
    if reply.get("give") not in (None, []):
        taskbook._fail(flow, "灵魂喂养出现范围外奖励回包，停止")
    add = reply.get("addExp")
    if type(add) is not int or add <= 0:
        taskbook._fail(flow, "灵魂喂养经验回包异常，停止")
    fairy = reply.get("fairy")
    if not isinstance(fairy, dict) or type(fairy.get("level")) is not int or not _strict_int(fairy.get("exp")):
        taskbook._fail(flow, "灵魂喂养幻兽回包缺失或格式异常，停止")
    return add, fairy["level"], fairy["exp"]


def _check_after(flow, before, after, role, cost, add, reply_level, reply_exp, policy, active):
    if after["spirit"] != before["spirit"] - cost:
        taskbook._fail(flow, "写后灵魂余额未按当前官方档准确扣除，停止且不重发")
    if after["used"][role] != before["used"][role] + 1:
        taskbook._fail(flow, "写后角色每日灵魂喂养计数未恰增一，停止且不重发")
    if after["used"][1 - role] != before["used"][1 - role]:
        taskbook._fail(flow, "写后另一角色喂养计数发生意外变化，停止且不重发")
    if after["vip_raw"] != before["vip_raw"] or after["bag_fairy"] != before["bag_fairy"]:
        taskbook._fail(flow, "写后 VIP 或幻兽背包发生意外变化，停止且不重发")
    for other in (0, 1):
        if other != role and after["roles"][other] != before["roles"][other]:
            taskbook._fail(flow, "写后非目标角色或非目标幻兽发生变化，停止且不重发")
    old, new = before["roles"][role], after["roles"][role]
    if old is None or new is None or new["fairy"] is None or new["char_level"] != old["char_level"]:
        taskbook._fail(flow, "写后目标角色或出战幻兽位置发生意外变化，停止且不重发")
    a, b = old["fairy"], new["fairy"]
    if any(a[k] != b[k] for k in ("entityId", "id", "name")):
        taskbook._fail(flow, "写后目标幻兽身份改变，停止且不重发")
    if b["level"] < a["level"] or b["level"] > new["char_level"] or b["total_exp"] <= a["total_exp"]:
        taskbook._fail(flow, "写后目标幻兽等级或总经验未按预期增长，停止且不重发")
    if b["total_exp"] - a["total_exp"] != add:
        taskbook._fail(flow, "写后实际总经验增量与回包 addExp 不一致，停止且不重发")
    if (reply_level, reply_exp) != (b["level"], b["exp"]):
        taskbook._fail(flow, "写后刷新等级经验与回包幻兽数据不一致，停止且不重发")
    # 通过成长后仍须与官方阈值兼容；下一轮基于最新等级重新查消耗。
    expected_total, _ = _quota(policy, after, role, active)
    if after["used"][role] > expected_total:
        taskbook._fail(flow, "写后喂养计数超过官方今日上限，停止且不重发")
    return after["spirit"], b


def run_fairy_feed(flow, info, record_index, scope="both", count="all", *, sleep=time.sleep, policy=None, now=None):
    """给当前出战幻兽逐次做灵魂喂养；每次写前查额度，写后重新进入存档核对。"""
    if type(record_index) is not int or not 0 <= record_index <= 7 or not isinstance(info, dict):
        raise ValueError("幻兽灵魂喂养槽位或存档参数无效")
    if scope not in SCOPES or not valid_count(count):
        raise ValueError("幻兽灵魂喂养范围或次数无效")
    policy = _policy_default() if policy is None else _checked_policy(policy)
    if now is None:
        now = _beijing_now()
    if not isinstance(now, datetime) or now.tzinfo is not None:
        raise ValueError("幻兽灵魂喂养时间参数须为本地无时区时间")
    active = _activity_open(policy, now)
    limit = None if count == "all" else int(count)
    taskbook._refresh(flow, info, record_index)
    initial = _read_state(flow, info, policy)
    roles = (0, 1) if scope == "both" else ((0,) if scope == "main" else (1,))
    reports, total_feeds, total_spent, total_exp = [], 0, 0, 0
    for role in roles:
        start = initial["roles"][role]
        fairy0 = start["fairy"] if start is not None else None
        report = {"role": ROLE_NAMES[role], "fairy": fairy0["name"] if fairy0 else None,
                  "level_from": fairy0["level"] if fairy0 else None, "level_to": fairy0["level"] if fairy0 else None,
                  "feeds": 0, "spirit_spent": 0, "exp_gain": 0, "stop": None}
        while True:
            before = _read_state(flow, info, policy)
            decision = _decision(policy, before, role, active)
            if not decision["ready"]:
                report["stop"] = decision["reason"]
                break
            if limit is not None and report["feeds"] >= limit:
                report["stop"] = "count_limit"
                break
            fairy = before["roles"][role]["fairy"]
            cost = decision["cost"]
            wallet = taskbook._wallet(flow)
            params = {"entityId": fairy["entityId"], "feedId": fairy["level"], "index": role}
            try:
                reply = flow.request(UPGRADE_ROUTE, params)
            except Exception as exc:
                taskbook._fail(flow, "灵魂喂养请求异常，停止且不重发：" + str(exc))
            add, reply_level, reply_exp = _check_reply(flow, reply, cost)
            taskbook._same_wallet(flow, wallet, "幻兽灵魂喂养写后")
            if sleep:
                sleep(SLEEP)
            taskbook._refresh(flow, info, record_index)
            after = _read_state(flow, info, policy)
            spirit_left, gained = _check_after(flow, before, after, role, cost, add, reply_level, reply_exp, policy, active)
            # 钱包再次核对放在下一轮或最终统一执行；每次真正写后也立即复核，避免后续误写。
            taskbook._same_wallet(flow, wallet, "幻兽灵魂喂养写后最终")
            report["feeds"] += 1
            report["spirit_spent"] += cost
            report["exp_gain"] += add
            report["level_to"] = gained["level"]
            total_feeds += 1
            total_spent += cost
            total_exp += add
            print("%s %s「%s」Lv%d→Lv%d，消耗灵魂%d，实际经验+%d，灵魂余%d，今日已喂%d"
                  % (LABEL, ROLE_NAMES[role], gained["name"], fairy["level"], gained["level"], cost, add, spirit_left, after["used"][role]), flush=True)
        reports.append(report)
    status = "fed" if total_feeds else "not_executed"
    if not total_feeds:
        reasons = {"role_unavailable": "角色未解锁或不存在", "no_fairy": "未设置出战幻兽",
                   "level_cap": "已达角色等级上限", "daily_quota": "今日灵魂喂养次数已用完",
                   "insufficient_spirit": "灵魂不足", "count_limit": "已达本次计划次数"}
        print("%s %s；未写入。" % (LABEL, "；".join(
            item["role"] + "：" + reasons[item["stop"]] for item in reports)), flush=True)
    return {"status": status, "scope": scope, "count": count, "attempted": total_feeds,
            "gains": {"spirit_spent": total_spent, "fairy_exp": total_exp}, "roles": reports,
            "activity_open": active, "writer_called": total_feeds > 0}
