"""新成长登录有礼：只按真实进度领取当天免费一档，逐项核对物品入包。"""
from lanyue_reward_names import format_items
from collections import Counter
import time

from lanyue_taskbook_runner import (
    _wallet, _same_wallet, _no_consume, _inventory, _refresh, _tables, _fail,
)

ACTIVITY_ID = 1840
LAST_DAY = 8
SLEEP = 1.2
SUPPORTED_DAYS = (1, 3, 4, 5, 6, 7, 8)


def _policy_from(landing_table, prop_table):
    """校验活动 1840 的八个官方日档；仅开放纯背包物品日供严格领奖。"""
    if not all(isinstance(x, dict) for x in (landing_table, prop_table)):
        raise ValueError("新成长登录有礼：官方表格式无效")
    rows = [row for row in landing_table.values()
            if isinstance(row, dict) and row.get("activityId") == ACTIVITY_ID]
    if len(rows) != LAST_DAY or {row.get("id") for row in rows} != set(range(101, 109)):
        raise ValueError("新成长登录有礼：官方八天日档不完整")
    by_id = {row["id"]: row for row in rows}
    days = {}
    for day in range(1, LAST_DAY + 1):
        row = by_id[100 + day]
        if row.get("landingType") != 100 or not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("新成长登录有礼：日档类型或名称无效")
        kinds = str(row.get("type", "")).split(";")
        pid_groups = str(row.get("subType", "")).split(";")
        count_groups = str(row.get("count", "")).split(";")
        if not kinds or not (len(kinds) == len(pid_groups) == len(count_groups)):
            raise ValueError("新成长登录有礼：官方奖励字段不对齐")
        parts = []
        for kind, pid_group, amount_group in zip(kinds, pid_groups, count_groups):
            pids, counts = pid_group.split(","), amount_group.split(",")
            if kind not in ("item", "feather") or not pids or len(pids) != len(counts):
                raise ValueError("新成长登录有礼：官方奖励组无效")
            for pid, amount in zip(pids, counts):
                if (not pid.isascii() or not pid.isdigit() or str(int(pid)) != pid
                        or not amount.isascii() or not amount.isdigit() or int(amount) <= 0):
                    raise ValueError("新成长登录有礼：官方奖励编号或数量无效")
                parts.append((kind, pid, int(amount)))
        if any(kind != "item" for kind, _, _ in parts):
            # 第 2 天同时含羽毛，现有官方资料不足以核对羽毛袋结构，整日零写跳过。
            continue
        if len({pid for _, pid, _ in parts}) != len(parts):
            raise ValueError("新成长登录有礼：官方日档存在重复物品")
        items = []
        for _, pid, amount in parts:
            prop = prop_table.get(pid)
            cls = prop.get("isConsume") if isinstance(prop, dict) else None
            if (not isinstance(prop, dict) or str(prop.get("id")) != pid
                    or prop.get("type") != "item" or type(cls) is not int or cls not in (0, 1)):
                raise ValueError("新成长登录有礼：官方物品分类无效")
            items.append((pid, amount, cls))
        if not items:
            raise ValueError("新成长登录有礼：官方日档奖励为空")
        days[day] = {"name": row["name"], "items": tuple(items)}
    if tuple(sorted(days)) != SUPPORTED_DAYS or sorted(set(range(1, 9)) - set(days)) != [2]:
        raise ValueError("新成长登录有礼：可核对日档范围不符")
    return {"activity_id": ACTIVITY_ID, "days": days, "unsupported_days": (2,)}


def _policy_default():
    try:
        return _policy_from(*_tables("LandingReward.json", "Prop.json"))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("新成长登录有礼：读取官方配置失败") from exc


def _checked_policy(policy):
    if (not isinstance(policy, dict) or policy.get("activity_id") != ACTIVITY_ID
            or not isinstance(policy.get("days"), dict) or tuple(sorted(policy["days"])) != SUPPORTED_DAYS
            or policy.get("unsupported_days") != (2,)):
        raise ValueError("新成长登录有礼：策略无效")
    for day, reward in policy["days"].items():
        if (type(day) is not int or not isinstance(reward, dict)
                or not isinstance(reward.get("name"), str) or not reward["name"].strip()
                or not isinstance(reward.get("items"), tuple) or not reward["items"]):
            raise ValueError("新成长登录有礼：策略无效")
        pids = set()
        for item in reward["items"]:
            if not isinstance(item, tuple) or len(item) != 3:
                raise ValueError("新成长登录有礼：策略无效")
            pid, amount, cls = item
            if (not isinstance(pid, str) or not pid.isascii() or not pid.isdigit()
                    or type(amount) is not int or amount <= 0 or type(cls) is not int or cls not in (0, 1)
                    or pid in pids):
                raise ValueError("新成长登录有礼：策略无效")
            pids.add(pid)
    return policy


def _positive_classes(info, pid):
    bag = info.get("bag") if isinstance(info, dict) else None
    rows = bag.get("item") if isinstance(bag, dict) else None
    if not isinstance(rows, dict):
        _fail(None, "新成长登录有礼：背包物品资料无效，停止")
    return {row.get("isConsume") for key, row in rows.items()
            if isinstance(row, dict) and str(row.get("id", key)) == pid and type(row.get("count")) is int
            and row["count"] > 0}


def _landing_state(flow, info):
    raw = info.get("landingReward")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        _fail(flow, "新成长登录有礼：登录有礼资料格式异常，停止")
    day, last = raw.get("day"), raw.get("lastGetTime")
    if type(day) is not int or not 0 <= day <= LAST_DAY or type(last) is not int or last < 0:
        _fail(flow, "新成长登录有礼：已领天数或时间格式异常，停止")
    return day, last


def run_landing_reward(flow, info, record_index, *, sleep=time.sleep, policy=None):
    """新版 1840：每次最多领当前一天；不切老路由、不补签、不购买、不重试。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("新成长登录有礼：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("新成长登录有礼：存档资料无效")
    if policy is None:
        try:
            policy = _policy_default()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("新成长登录有礼：策略无效") from exc
    policy = _checked_policy(policy)
    _refresh(flow, info, record_index)
    login_act = info.get("loginAct")
    if type(login_act) is not int or login_act != ACTIVITY_ID:
        print("[新成长登录有礼] 当前登录活动不是新版 1840，零写跳过")
        return {"status": "inactive", "day": None, "claimed": 0, "gains": {}}
    state = _landing_state(flow, info)
    if state is None:
        print("[新成长登录有礼] 当前存档没有新版登录有礼进度，零写跳过")
        return {"status": "no_progress", "day": None, "claimed": 0, "gains": {}}
    day, last_get = state
    if day >= LAST_DAY:
        print("[新成长登录有礼] 八天奖励已全部领取，本次零写跳过")
        return {"status": "already_complete", "day": day, "claimed": 0, "gains": {}}
    next_day = day + 1
    reward = policy["days"].get(next_day)
    if reward is None:
        print("[新成长登录有礼] 第%d天奖励含羽毛，当前无法独立核对羽毛袋；保留未领" % next_day)
        return {"status": "unsupported_reward", "day": day, "claimed": 0, "gains": {}}
    items, name = reward["items"], reward["name"]
    totals, free, runes = _inventory(info, flow)
    classes = {pid: cls for pid, _, cls in items}
    for pid, _, cls in items:
        existing = _positive_classes(info, pid)
        if existing and existing != {cls}:
            _fail(flow, "新成长登录有礼：背包既有堆叠分类与官方物品不符，停止")
    missing = Counter(cls for pid, cls in classes.items() if totals[pid] == 0)
    if any(missing[kind] > free[kind] for kind in (0, 1)):
        print("[新成长登录有礼] 第%d天奖励需要新的背包格，当前空位不足，保留未领" % next_day)
        return {"status": "no_room", "day": day, "claimed": 0, "gains": {}}
    expected_free = dict(free)
    for pid, cls in classes.items():
        if totals[pid] == 0:
            expected_free[cls] -= 1
    expected = Counter({pid: amount for pid, amount, _ in items})
    wallet = _wallet(flow)
    reply = flow.request("scene.activityHandler.getLandingReward", {"loginAct": ACTIVITY_ID})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        _fail(flow, "新成长登录有礼：领取未获确认，停止且不重试")
    _no_consume(flow, reply, "新成长登录有礼领取")
    give = reply.get("give")
    if give is not None and give != []:
        if not isinstance(give, list):
            _fail(flow, "新成长登录有礼：奖励回包格式异常，停止")
        actual = Counter()
        for row in give:
            if not isinstance(row, dict) or row.get("type") != "item":
                _fail(flow, "新成长登录有礼：奖励回包含非物品或未知类型，停止")
            pid, amount = row.get("subType"), row.get("count")
            if not isinstance(pid, str) or not pid.isdigit() or type(amount) is not int or amount <= 0:
                _fail(flow, "新成长登录有礼：奖励回包编号或数量异常，停止")
            actual[pid] += amount
        if actual != expected:
            _fail(flow, "新成长登录有礼：奖励回包与官方日档不符，停止")
    _same_wallet(flow, wallet, "新成长登录有礼领取")
    sleep(SLEEP)
    _refresh(flow, info, record_index)
    if info.get("loginAct") != ACTIVITY_ID:
        _fail(flow, "新成长登录有礼：领取后登录活动标识变化，停止")
    after = _landing_state(flow, info)
    if after is None or after[0] != next_day or after[1] <= last_get:
        _fail(flow, "新成长登录有礼：领取后已领天数或领取时间未按预期推进，停止")
    fresh_totals, fresh_free, fresh_runes = _inventory(info, flow)
    delta = fresh_totals - totals
    if (delta != expected or fresh_free != expected_free or fresh_runes != runes
            or any(fresh_totals[pid] < amount for pid, amount in totals.items())):
        _fail(flow, "新成长登录有礼：奖励入包、容量或灵符出现未确认变化，停止")
    for pid, _, cls in items:
        if _positive_classes(info, pid) != {cls}:
            _fail(flow, "新成长登录有礼：到账物品分类与官方不符，停止")
    _same_wallet(flow, wallet, "新成长登录有礼到账核对")
    gains = {pid: amount for pid, amount, _ in items}
    print("[新成长登录有礼] 已领取第%d天“%s”一档并核对入包：%s" % (
        next_day, name, format_items("item", gains)))
    return {"status": "claimed", "day": next_day, "claimed": 1, "gains": gains}
