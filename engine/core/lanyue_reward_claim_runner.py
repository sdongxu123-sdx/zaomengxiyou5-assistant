"""v0.44：竞技场、斗宠与许愿池的仅领奖适配器。

只发送一次对应的领奖请求，不沿用旧工具的私有报告、吞错或重试行为。
竞技场/斗宠以刷新后的领奖时间、钱包、背包和奖励列表核对；
许愿池没有已核实的到账回包，只核对刷新后的上期领奖标记。
"""
from lanyue_reward_names import format_items, reward_name
import copy
from collections import Counter


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[上届奖励] " + message)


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


def _no_consume(flow, reply, message):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, message)
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, message)
        count = row.get("count", 0)
        if type(count) is not int or count < 0 or count > 0:
            _fail(flow, message)


def _wallet(flow):
    user = _read(flow, "connector.roleHandler.getUserInfo", {},
                 "无法核对点券和元宝，停止").get("user")
    if not isinstance(user, dict):
        _fail(flow, "点券元宝字段缺失，停止")
    wallet = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "点券或元宝字段无效，停止")
        wallet[name] = value
    return wallet


def _same_wallet(flow, baseline, when):
    if _wallet(flow) != baseline:
        _fail(flow, "点券或元宝在%s后变化，停止后续请求" % when)


def _refresh(flow, info, slot):
    import teacher_trial
    try:
        fresh = teacher_trial.enter(flow, slot)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "刷新存档失败，停止且不重发")
    if not isinstance(fresh, dict) or not fresh.get("uid"):
        _fail(flow, "刷新后的存档不完整，停止且不重发")
    info.clear()
    info.update(copy.deepcopy(fresh))
    return info


def _inventory(info, flow):
    bag = info.get("bag")
    rows = bag.get("item") if isinstance(bag, dict) else None
    if not isinstance(rows, dict):
        _fail(flow, "背包数据缺失，无法核对奖励入包，停止")
    totals = Counter()
    for key, row in rows.items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录异常，停止")
        item_id = str(row.get("id", key))
        if not item_id:
            _fail(flow, "背包物品编号缺失，停止")
        count = row.get("count")
        if type(count) is not int or count < 0:
            _fail(flow, "背包物品数量异常，停止")
        totals[item_id] += count
    return totals


def _coins(info, field, flow):
    value = info.get(field)
    if type(value) is not int or value < 0:
        _fail(flow, "奖励币余额字段缺失或无效，停止")
    return value


def _marker(info, section, flow):
    weekly = info.get("everyWeekSetting")
    if not isinstance(weekly, dict):
        _fail(flow, "每周奖励状态缺失，停止")
    setting = weekly.get(section)
    if setting is None:
        return None
    if not isinstance(setting, dict):
        _fail(flow, "每周奖励记录格式异常，停止")
    if "rewardTime" not in setting:
        return None
    value = setting["rewardTime"]
    if type(value) is not int or value < 0:
        _fail(flow, "上届领奖时间字段异常，停止")
    return value > 0


def _claim_arena_family(flow, info, record_index, kind):
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("存档槽位须为 0～7")
    if not isinstance(info, dict):
        raise ValueError("存档状态必须是对象")
    if kind == "arena":
        section, field = "arenaSetting", "arenaMoney"
        route, answer_field, title = ("scene.arenaHandler.getReward", "arenaMoney",
                                      "竞技场上届奖励")
    else:
        section, field = "petArenaSetting", "petArenaMoney"
        route, answer_field, title = ("scene.petArenaHandler.getReward", "petArenaMoney",
                                      "斗宠大会上届奖励")

    _refresh(flow, info, record_index)
    before_marker = _marker(info, section, flow)
    if before_marker is True:
        print("[%s] 上届奖励已经领取，跳过；未发送领奖请求" % title)
        return {"status": "already_claimed"}
    if before_marker is None:
        print("[%s] 缺少上届领奖时间标记，无法确认是否有资格；跳过且未发送" % title)
        return {"status": "needs_check"}

    coin_before = _coins(info, field, flow)
    bag_before = _inventory(info, flow)
    baseline = _wallet(flow)
    try:
        reply = flow.request(route, {})
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "领奖请求结果不明，停止且不重发；请重新查询状态")
    if not _ok(reply):
        _fail(flow, "领奖回包未确认成功，停止且不重发")
    _no_consume(flow, reply, "领奖回包出现非预期消耗，停止且不重发")
    _same_wallet(flow, baseline, "领奖")

    # 请求已经发出；此后任何异常都只停止，不重发。
    _refresh(flow, info, record_index)
    if _marker(info, section, flow) is not True:
        _fail(flow, "刷新后未见上届领奖标记，未确认到账，停止且不重发")
    coin_after = _coins(info, field, flow)
    bag_after = _inventory(info, flow)
    give = reply.get("give")
    if not isinstance(give, list):
        _fail(flow, "领奖回包缺少奖励列表，未确认到账，停止且不重发")
    expected_coins = 0
    expected_items = Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, "奖励列表格式异常，停止且不重发")
        reward_type, subtype, count = row.get("type"), row.get("subType"), row.get("count")
        if not isinstance(reward_type, str) or type(count) is not int or count <= 0:
            _fail(flow, "奖励行格式异常，停止且不重发")
        if reward_type == "coin":
            if str(subtype) != field:
                _fail(flow, "出现未核实的奖励币类型，停止且不重发")
            expected_coins += count
        elif reward_type == "item":
            if subtype is None or not str(subtype):
                _fail(flow, "道具奖励缺少编号，停止且不重发")
            expected_items[str(subtype)] += count
        else:
            _fail(flow, "出现未核实的奖励类型，停止且不重发")

    coin_delta = coin_after - coin_before
    if coin_delta < 0 or coin_delta != expected_coins:
        _fail(flow, "奖励币实际增量与领奖回包不一致，停止且不重发")
    if answer_field in reply:
        answered = reply[answer_field]
        if type(answered) is not int or answered != coin_delta:
            _fail(flow, "回包奖励币字段与实际增量不一致，停止且不重发")
    for item_id, amount in expected_items.items():
        if bag_after[item_id] - bag_before[item_id] != amount:
            _fail(flow, "道具 %s 实际入包数量与回包不一致，停止且不重发" % item_id)

    print("[%s] 领奖后状态已核对：%s +%d；道具奖励：%s；点券和元宝未变化"
          % (title, reward_name("coin", field), coin_delta, format_items("item", expected_items) or "无"))
    return {"status": "claimed", "coin_delta": coin_delta, "item_kinds": len(expected_items)}


def claim_arena(flow, info, record_index):
    """只领竞技场上届奖励；奖励时间缺失时零写跳过。"""
    return _claim_arena_family(flow, info, record_index, "arena")


def claim_pet_arena(flow, info, record_index):
    """只领斗宠大会上届奖励；奖励时间缺失时零写跳过。"""
    return _claim_arena_family(flow, info, record_index, "pet_arena")


def _wish_records(info, flow):
    weekly = info.get("everyWeekSetting")
    records = weekly.get("wish") if isinstance(weekly, dict) else None
    if not isinstance(records, dict):
        _fail(flow, "许愿池往期记录缺失或格式异常，停止且不重发")
    return records


def claim_wish(flow, info, record_index):
    """只领上期许愿奖励；以刷新后出现 reward 字段为领取标记。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("存档槽位须为 0～7")
    if not isinstance(info, dict):
        raise ValueError("存档状态必须是对象")
    _refresh(flow, info, record_index)
    pool = _read(flow, "scene.activityHandler.getWishPoolInfo", {},
                 "无法读取许愿池期次，未发送领奖")
    last_key = pool.get("lastKey")
    if not isinstance(last_key, str) or not last_key:
        print("[许愿池] 服务端未返回上期期次，跳过且未发送领奖")
        return {"status": "no_previous_period"}
    records = _wish_records(info, flow)
    node = records.get(last_key)
    if node is None:
        print("[许愿池] 本存档未参与上期 %s，跳过且未发送领奖" % last_key)
        return {"status": "not_participated"}
    if not isinstance(node, dict):
        _fail(flow, "上期许愿记录格式异常，停止且不重发")
    if "reward" in node:
        print("[许愿池] 上期 %s 已记录领奖，跳过且未发送" % last_key)
        return {"status": "already_claimed"}
    slots = node.get("pos")
    if not isinstance(slots, dict):
        _fail(flow, "上期许愿格位记录格式异常，停止且不重发")
    if not slots:
        print("[许愿池] 上期没有已许愿格位，跳过且未发送领奖")
        return {"status": "not_participated"}

    baseline = _wallet(flow)
    try:
        reply = flow.request("scene.activityHandler.getWishReward", {})
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "许愿池领奖结果不明，停止且不重发；请重新查询往期记录")
    if not _ok(reply):
        _fail(flow, "许愿池领奖回包未确认成功，停止且不重发")
    _no_consume(flow, reply, "许愿池领奖出现非预期消耗，停止且不重发")
    _same_wallet(flow, baseline, "许愿池领奖")
    _refresh(flow, info, record_index)
    fresh = _wish_records(info, flow).get(last_key)
    if not isinstance(fresh, dict) or "reward" not in fresh:
        _fail(flow, "刷新后未见上期领奖记录，未确认成功，停止且不重发")
    print("[许愿池] 上期 %s 已出现领奖记录；点券和元宝未变化。只确认领奖标记，尚未逐项核验实际奖品" % last_key)
    return {"status": "claimed", "period": last_key, "verification": "reward_marker"}
