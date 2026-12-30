"""时光之舟：只做免费普通寻回，以及用已有能量补回已消耗的副本次数。

不导入旧 daily_auto 助手，不发送双倍寻回、点券购买或任何战斗请求。
所有写入前由官方配置与当前存档共同判定；回包异常、扣费或实际状态不符即停，
不重试、不重发。真实账号写入验收须另行明确授权。
"""
import time

import lanyue_taskbook_runner as taskbook


LABEL = "[时光之舟]"
SLEEP = 1.2
MAX_BATCH = 15
ACTIONS = ("gift", "exchange")
COUNTS = ("all",) + tuple(str(i) for i in range(1,16))
ROUTES = {
    0: "scene.activityHandler.copyBuyCountByEnergy",
    1: "scene.activityHandler.buyLandformChallengeCnt",
    2: "scene.activityHandler.buyDemonTowerCnt",
    4: "scene.activityHandler.buyDungeonTreasureCnt",
}
GIFT_ROUTE = "scene.activityHandler.getTimeGift"


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError(LABEL + " " + message)


def _positive(value):
    return type(value) is int and value > 0


def _nonnegative(value):
    return type(value) is int and value >= 0


def _policy(energy_table, common_table, gift_table):
    """Validate the three official tables and retain only fields needed here."""
    if not isinstance(energy_table, dict) or not energy_table:
        _fail(None, "官方 TimeEnergy 配置缺失或格式异常")
    common = common_table.get("1") if isinstance(common_table, dict) else None
    if not isinstance(common, dict):
        _fail(None, "官方 Common 能量参数缺失")
    cap, regen, offline_max = (common.get("timeEnergyMax"),
                               common.get("timeEnergyRePoint"),
                               common.get("offlineTimeMax"))
    if not all(_positive(v) for v in (cap, regen, offline_max)):
        _fail(None, "官方能量上限、回复或寻回封顶天数格式异常")

    gift_max, gift_energy = None, None
    if not isinstance(gift_table, dict) or not gift_table:
        _fail(None, "官方 TimeGift 配置缺失或格式异常")
    try:
        gift_rows = sorted(gift_table.items(), key=lambda item: int(item[0]))
    except (TypeError, ValueError):
        _fail(None, "官方 TimeGift 行编号格式异常")
    for _, row in gift_rows:
        if not isinstance(row, dict):
            continue
        maximum = row.get("timeEnergyMax")
        if not _positive(maximum) or maximum <= cap:
            continue
        kinds = str(row.get("subType", "")).split(",")
        counts = str(row.get("count", "")).split(",")
        if "energy" not in kinds or len(kinds) != len(counts):
            continue
        value = counts[kinds.index("energy")]
        if value.isascii() and value.isdigit() and int(value) > 0:
            gift_max, gift_energy = maximum, int(value)
            break
    if gift_max is None or gift_energy is None:
        _fail(None, "官方 TimeGift 缺少可核对的能量寻回配置")

    rows = []
    ids = set()
    for key, source in energy_table.items():
        if not isinstance(source, dict):
            _fail(None, "官方 TimeEnergy 行格式异常")
        rid = source.get("id")
        if not _positive(rid) or rid in ids or str(rid) != str(key):
            _fail(None, "官方 TimeEnergy 编号异常或重复")
        ids.add(rid)
        kind, cost, weekly, order = (source.get("type"), source.get("consume_count"),
                                     source.get("weekChangeNum"), source.get("order"))
        name = source.get("name")
        if (type(kind) is not int or kind not in ROUTES
                or not all(_positive(v) for v in (cost, weekly, order))
                or not isinstance(name, str) or not name.strip()):
            _fail(None, "官方 TimeEnergy 项目类型、价格、周额度或名称异常")
        if source.get("consume_type") != "coin" or source.get("consume_subType") != "energy":
            _fail(None, "官方 TimeEnergy 消耗并非只读的能量资源")
        dungeons, share_id = (), None
        if kind == 0:
            raw = source.get("dungeonId")
            parts = raw.split(";") if isinstance(raw, str) else []
            if not parts or any(not p.isascii() or not p.isdigit() or int(p) <= 0 for p in parts):
                _fail(None, "官方 TimeEnergy 关卡组格式异常")
            dungeons = tuple(int(p) for p in parts)
            if len(set(dungeons)) != len(dungeons):
                _fail(None, "官方 TimeEnergy 关卡组有重复编号")
        elif kind == 4:
            share_id = source.get("dungeonTreasureShareId")
            if not _positive(share_id):
                _fail(None, "官方 TimeEnergy 共享宝箱编号异常")
        rows.append({
            "id": rid, "name": name.strip(), "type": kind, "cost": cost,
            "weekly_max": weekly, "order": order, "dungeons": dungeons,
            "share_id": share_id,
        })
    return {
        "energy_max": cap, "regen": regen, "offline_max": offline_max,
        "gift_max": gift_max, "gift_energy_per_day": gift_energy,
        "rows": tuple(sorted(rows, key=lambda row: (row["order"], row["id"]))),
    }


def _policy_default():
    return _policy(*taskbook._tables("TimeEnergy.json", "Common.json", "TimeGift.json"))


def _checked_policy(policy):
    """Reject hand-built or mutated policy objects before any network call."""
    if not isinstance(policy, dict):
        _fail(None, "策略对象格式异常")
    keys = {"energy_max", "regen", "offline_max", "gift_max",
            "gift_energy_per_day", "rows"}
    if set(policy) != keys:
        _fail(None, "策略字段不完整或出现未知字段")
    for key in ("energy_max", "regen", "offline_max", "gift_max", "gift_energy_per_day"):
        if not _positive(policy.get(key)):
            _fail(None, "策略中的官方能量参数异常")
    if policy["gift_max"] < policy["energy_max"]:
        _fail(None, "策略中的寻回能量上限低于常规上限")
    rows = policy.get("rows")
    if not isinstance(rows, tuple) or not rows:
        _fail(None, "策略中的兑换项目列表异常")
    ids, last_order = set(), 0
    for row in rows:
        expected = {"id", "name", "type", "cost", "weekly_max", "order", "dungeons", "share_id"}
        if not isinstance(row, dict) or set(row) != expected:
            _fail(None, "策略兑换项目字段异常")
        rid, kind, cost, weekly, order = (row["id"], row["type"], row["cost"],
                                          row["weekly_max"], row["order"])
        if (not _positive(rid) or rid in ids or type(kind) is not int or kind not in ROUTES
                or not all(_positive(v) for v in (cost, weekly, order))
                or not isinstance(row["name"], str) or not row["name"].strip()
                or order < last_order):
            _fail(None, "策略兑换项目内容异常")
        ids.add(rid)
        last_order = order
        if kind == 0:
            dungeons = row["dungeons"]
            if (not isinstance(dungeons, tuple) or not dungeons
                    or any(not _positive(v) for v in dungeons) or len(set(dungeons)) != len(dungeons)
                    or row["share_id"] is not None):
                _fail(None, "策略关卡组异常")
        elif kind == 4:
            if not isinstance(row["dungeons"], tuple) or row["dungeons"] or not _positive(row["share_id"]):
                _fail(None, "策略共享宝箱异常")
        elif row["dungeons"] != () or row["share_id"] is not None:
            _fail(None, "策略其它类型项目字段异常")
    return policy


def _state(flow, info, policy):
    """Parse role info only; any missing/malformed mutable field stops the run."""
    if not isinstance(info, dict):
        _fail(flow, "角色存档格式异常")
    energy, offline = info.get("energy"), info.get("energyOfflineDay")
    if not _nonnegative(energy) or not _nonnegative(offline):
        _fail(flow, "时光能量或离线寻回天数缺失或格式异常")
    week = info.get("everyWeekSetting")
    counters = week.get("timeEnergy") if isinstance(week, dict) else None
    if not isinstance(counters, dict):
        _fail(flow, "本周时光能量兑换记录缺失或格式异常")
    used = {}
    for row in policy["rows"]:
        rid = row["id"]
        raw_key = str(rid)
        if raw_key in counters and rid in counters:
            _fail(flow, "本周兑换记录同时出现字符串与整数键，无法核对")
        value = counters.get(raw_key, counters.get(rid, 0))
        if not _nonnegative(value) or value > row["weekly_max"]:
            _fail(flow, "本周兑换次数格式异常或超过官方额度")
        used[rid] = value
    return {"energy": energy, "offline": offline, "used": used}


def _target(flow, info, row):
    """Return current-day consumed count and optional type-0 dungeon id.

    Unknown state never unlocks a purchase. Missing type-0 records are locked
    dungeons and count as zero, matching the official table/reference parser.
    """
    kind = row["type"]
    if kind == 0:
        dungeon = info.get("dungeon")
        if not isinstance(dungeon, dict):
            _fail(flow, "缺少关卡次数资料，无法确认是否已消耗")
        records = []
        for dungeon_id in row["dungeons"]:
            record = dungeon.get(str(dungeon_id))
            if record is None:
                records.append((dungeon_id, 0))
                continue
            if not isinstance(record, dict) or "dailyCount" not in record:
                _fail(flow, "关卡次数记录格式异常，无法确认是否已消耗")
            count = record.get("dailyCount")
            if type(count) is not int:
                _fail(flow, "关卡已用次数格式异常，无法确认是否已消耗")
            records.append((dungeon_id, count))
        for dungeon_id, count in records:
            if count > 0:
                return {"known": True, "available": True, "today_used": count,
                        "dungeon_id": dungeon_id}
        return {"known": True, "available": False, "today_used": 0,
                "dungeon_id": None,
                "reason": "已购买次数尚未消耗" if any(v < 0 for _, v in records) else "今日尚未消耗次数"}
    if kind == 1:
        day = info.get("everyDaySetting")
        value = day.get("landformChallengeCnt") if isinstance(day, dict) else None
        if value is None:
            value = 0
        if not _nonnegative(value) or value > 5:
            _fail(flow, "藏宝洞今日已用次数格式异常")
        return {"known": True, "available": value > 0, "today_used": value,
                "dungeon_id": None, "reason": "今日尚未消耗藏宝洞次数" if value == 0 else ""}
    if kind == 2:
        tower = info.get("demonTower")
        value = tower.get("count") if isinstance(tower, dict) else None
        if not _nonnegative(value) or value > 5:
            return {"known": False, "available": False, "today_used": 0,
                    "dungeon_id": None, "reason": "镇妖塔剩余次数未知"}
        consumed = 5 - value
        return {"known": True, "available": consumed > 0, "today_used": consumed,
                "dungeon_id": None, "reason": "今日尚未消耗镇妖塔次数" if consumed == 0 else ""}
    treasure = info.get("dungeonTreasure")
    share = treasure.get(str(row["share_id"])) if isinstance(treasure, dict) else None
    remaining = share.get("remainCnt") if isinstance(share, dict) else None
    if not _nonnegative(remaining) or remaining > 2:
        return {"known": False, "available": False, "today_used": 0,
                "dungeon_id": None, "reason": "共享宝箱剩余次数未知"}
    consumed = 2 - remaining
    return {"known": True, "available": consumed > 0, "today_used": consumed,
            "dungeon_id": None, "reason": "今日尚未消耗共享宝箱次数" if consumed == 0 else ""}


def _quote(flow, info, row, state):
    target = _target(flow, info, row)
    used = state["used"][row["id"]]
    weekly_left = row["weekly_max"] - used
    affordable = state["energy"] // row["cost"]
    if not target["available"]:
        maximum, reason = 0, target["reason"]
    elif weekly_left <= 0:
        maximum, reason = 0, "本周兑换额度已用完"
    elif affordable <= 0:
        maximum, reason = 0, "当前能量不足一次兑换"
    else:
        maximum = min(target["today_used"], weekly_left, affordable, MAX_BATCH)
        reason = ""
    return {"row": row, "target": target, "max_buy": maximum, "reason": reason,
            "weekly_left": weekly_left}


def _only_energy_consumed(flow, reply, cost):
    """A successful exchange must report exactly the official energy charge."""
    consumed = reply.get("consume")
    if not isinstance(consumed, list) or not consumed:
        _fail(flow, "兑换回包缺少可核对的能量消耗记录，停止且不重读")
    total = 0
    for item in consumed:
        if not isinstance(item, dict):
            _fail(flow, "兑换回包消耗记录格式异常，停止")
        count = item.get("count")
        if (item.get("type") != "coin" or item.get("subType") != "energy"
                or not _positive(count)):
            _fail(flow, "兑换回包出现非能量或金额异常的消耗，停止")
        total += count
    if total != cost:
        _fail(flow, "兑换回包扣除能量与官方价格不一致，停止")
    given = reply.get("give")
    if given not in (None, []):
        _fail(flow, "兑换回包出现未预期的物品或货币发放，停止")


def _gift(flow, info, slot, policy, sleep):
    before = _state(flow, info, policy)
    days = before["offline"]
    if days == 0:
        print(LABEL + " 离线寻回天数为 0，没有可免费寻回的时光能量，未发送请求")
        return {"action": "gift", "status": "no_offline_days", "sent": False,
                "energy_before": before["energy"], "energy_after": before["energy"],
                "estimated_energy_gain": 0, "observed_energy_gain": 0}
    settled = min(days, policy["offline_max"])
    estimate = settled * policy["gift_energy_per_day"]
    wallet = taskbook._wallet(flow)
    reply = taskbook._read(flow, GIFT_ROUTE, {"double": 0},
                           "普通寻回请求异常或服务器未接受，停止且不重发")
    taskbook._no_consume(flow, reply, "普通寻回")
    if taskbook._wallet(flow) != wallet:
        _fail(flow, "普通寻回后发现点券或元宝变化，停止")
    if sleep:
        sleep(SLEEP)
    taskbook._refresh(flow, info, slot)
    after = _state(flow, info, policy)
    gain = after["energy"] - before["energy"]
    if gain <= 0 or after["energy"] > policy["gift_max"]:
        _fail(flow, "普通寻回后未核对到时光能量增加，或超出官方寻回上限；不重发")
    print(LABEL + " 普通寻回完成：能量 %d → %d（增加 %d）" %
          (before["energy"], after["energy"], gain))
    return {"action": "gift", "status": "gift_claimed", "sent": True,
            "energy_before": before["energy"], "energy_after": after["energy"],
            "estimated_energy_gain": estimate, "observed_energy_gain": gain}


def _exchange(flow, info, slot, policy, target_choice, count_choice, sleep):
    state = _state(flow, info, policy)
    quotes = [_quote(flow, info, row, state) for row in policy["rows"]]
    if target_choice == "auto":
        viable = [quote for quote in quotes if quote["max_buy"] > 0]
        if not viable:
            print(LABEL + " 当前没有同时满足已消耗、周额度与能量余额的兑换项目，未发送请求")
            return {"action": "exchange", "status": "no_eligible_target", "sent": False,
                    "target": "auto", "planned": 0, "succeeded": 0,
                    "energy_before": state["energy"], "energy_after": state["energy"]}
        chosen = min(viable, key=lambda q: (-q["max_buy"], q["row"]["order"], q["row"]["id"]))
    else:
        rid = int(target_choice)
        chosen = next((q for q in quotes if q["row"]["id"] == rid), None)
        if chosen is None:
            _fail(flow, "所选兑换项目不在官方 TimeEnergy 表中")
        if chosen["max_buy"] <= 0:
            print(LABEL + " 目标当前不可安全兑换：%s，未发送请求" % chosen["reason"])
            return {"action": "exchange", "status": "target_not_eligible", "sent": False,
                    "target": rid, "planned": 0, "succeeded": 0,
                    "energy_before": state["energy"], "energy_after": state["energy"]}
    limit = MAX_BATCH if count_choice == "all" else int(count_choice)
    planned = min(limit, chosen["max_buy"])
    rid = chosen["row"]["id"]
    initial_energy = state["energy"]
    succeeded = 0
    reason = ""
    for _ in range(planned):
        state = _state(flow, info, policy)
        quote = _quote(flow, info, chosen["row"], state)
        if quote["max_buy"] <= 0:
            reason = quote["reason"]
            break
        row = chosen["row"]
        before_used = state["used"][rid]
        payload = {"energyId": rid}
        if row["type"] == 0:
            payload["dungeonId"] = quote["target"]["dungeon_id"]
        wallet = taskbook._wallet(flow)
        reply = taskbook._read(flow, ROUTES[row["type"]], payload,
                               "能量补次数请求异常或服务器未接受，停止且不重发")
        _only_energy_consumed(flow, reply, row["cost"])
        if taskbook._wallet(flow) != wallet:
            _fail(flow, "能量补次数后发现点券或元宝变化，停止")
        if sleep:
            sleep(SLEEP)
        taskbook._refresh(flow, info, slot)
        after = _state(flow, info, policy)
        if after["energy"] != state["energy"] - row["cost"]:
            _fail(flow, "兑换后能量扣减与官方价格不一致，停止且不补发")
        if after["used"][rid] != before_used + 1:
            _fail(flow, "兑换后本周已用次数没有恰好增加一次，停止且不补发")
        restored = _target(flow, info, row)
        if not restored["known"]:
            _fail(flow, "兑换后无法确认副本次数已恢复，停止且不补发")
        if row["type"] == 0:
            record = info["dungeon"].get(str(quote["target"]["dungeon_id"]))
            if (not isinstance(record, dict) or type(record.get("dailyCount")) is not int
                    or record["dailyCount"] >= quote["target"]["today_used"]):
                _fail(flow, "兑换后关卡今日已消耗次数未减少，停止且不补发")
        elif restored["today_used"] >= quote["target"]["today_used"]:
            _fail(flow, "兑换后该玩法今日已消耗次数未减少，停止且不补发")
        if any(after["used"][other] != state["used"][other] for other in state["used"] if other != rid):
            _fail(flow, "兑换后其它项目的本周兑换次数发生变化，停止")
        if after["offline"] != state["offline"]:
            _fail(flow, "兑换后离线寻回天数发生变化，停止")
        succeeded += 1
        print(LABEL + " %s 第%d次兑换成功：能量 %d → %d，本周已用 %d → %d" %
              (row["name"], succeeded, state["energy"], after["energy"], before_used, after["used"][rid]))
    final = _state(flow, info, policy)
    return {"action": "exchange", "status": "exchanged" if succeeded else "not_executed",
            "sent": succeeded > 0, "target": rid,
            "target_name": chosen["row"]["name"], "planned": planned,
            "succeeded": succeeded, "energy_before": initial_energy,
            "energy_after": final["energy"], "stop_reason": reason}


def run_time_energy(flow, info, record_index, action="gift", target="auto", count="all",
                    *, sleep=time.sleep, policy=None):
    """Claim one ordinary free recovery or exchange at most the currently safe cap."""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("槽位须为 0 到 7 的整数")
    if not isinstance(info, dict):
        raise ValueError("存档信息须为字典")
    if not isinstance(action, str) or action not in ACTIONS:
        raise ValueError("时光之舟操作只能是普通寻回或能量补次数")
    if not isinstance(target, str) or not (target == "auto" or
                                           (target.isascii() and target.isdigit() and int(target) > 0)):
        raise ValueError("目标须为自动或正整数项目编号")
    if not isinstance(count, str) or count not in COUNTS:
        raise ValueError("次数只能是全部安全次数或 1、2、3、5")
    checked = _policy_default() if policy is None else _checked_policy(policy)
    _checked_policy(checked)
    if action == "gift":
        return _gift(flow, info, record_index, checked, sleep)
    return _exchange(flow, info, record_index, checked, target, count, sleep)
