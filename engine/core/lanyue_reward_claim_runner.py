"""v0.44：竞技场、斗宠与许愿池的仅领奖适配器。

只发送一次对应的领奖请求，不沿用旧工具的私有报告、吞错或重试行为。
竞技场/斗宠以刷新后的领奖时间、钱包、背包和奖励列表核对；
许愿池没有已核实的到账回包，只核对刷新后的上期领奖标记。
"""
from lanyue_reward_names import format_items, reward_name, format_reward_rows
import copy
import re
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


def _wish_records(info, flow, *, missing_ok=False):
    weekly = info.get("everyWeekSetting")
    if missing_ok and isinstance(weekly, dict) and "wish" not in weekly:
        return {}
    records = weekly.get("wish") if isinstance(weekly, dict) else None
    if not isinstance(records, dict):
        _fail(flow, "许愿池往期记录缺失或格式异常，停止且不重发")
    return records


def _print_previous_results(info, pool, last_key, node):
    """Display only clearly identified official prize/guarantee outcome for
    the current character. The server claim marker is still the write gate."""
    if not isinstance(node, dict) or not isinstance(node.get("pos"), dict) or not node["pos"]:
        return
    last = pool.get("last")
    rid = info.get("_id") or info.get("rid")
    if not isinstance(last, dict) or not rid:
        return
    try:
        import json
        from game_version import config_table_path
        table = json.loads(config_table_path("Wish").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return
    for pos in node["pos"]:
        cell=last.get(str(pos))
        if not isinstance(cell,dict) or not isinstance(cell.get("rewardUser"),dict):
            continue
        wid=cell.get("id")
        row=table.get(str(wid)) if isinstance(table,dict) else None
        if not isinstance(row,dict) or str(row.get("id"))!=str(wid) or str(row.get("wishPos"))!=str(pos):
            continue
        won=str(rid) in cell["rewardUser"]
        prefix="reward" if won else "base"
        kind,pid=row.get(prefix+"_type"),row.get(prefix+"_subType")
        item=reward_name(kind,pid)
        if kind=="feather":
            item={160000002:"蓝色羽毛",160000003:"紫色羽毛"}.get(pid,item)
        print("[许愿池] 上期%s：%s · %s" % (row.get("name") or "格位"+str(pos),"中奖" if won else "保底",item),flush=True)


def _wish_refusal(reply):
    # Non-200 and explicit business text only. Do not use transport errors,
    # generic server faults or unknown/malformed payment responses as no-op.
    if not isinstance(reply, dict) or type(reply.get("code")) is not int or reply["code"] == 200:
        return None
    if any(reply.get(k) not in (None, []) for k in ("consume", "give", "drops")):
        return None
    text = reply.get("error") or reply.get("msg")
    if not isinstance(text, str):
        return None
    text = text.strip().rstrip("！!。")
    if re.fullmatch(r"(?:普通|普通物品|物品|消耗品|道具)?背包(?:空间不足|空位不足|容量不足|已满|不足)", text):
        return ("bag", text)
    if text in ("奖励已领取", "已领取奖励", "已领取", "上期奖励已领取", "已领过奖励", "许愿奖励已领取", "已经领取奖励"):
        return ("claimed", text)
    if text in ("没有奖励可领取", "没有可领取的奖励", "无奖励可领取", "上期没有可领取的许愿奖励",
                "上一期没有可领取的许愿奖励", "上期未许愿", "未参与上期许愿", "未参与许愿"):
        return ("none", text)
    if text in ("未到领奖时间", "还未到领奖时间", "当前不在领奖时间", "不在领奖时间", "尚未开放领奖"):
        return ("waiting", text)
    return None


def _wish_local(flow, message, status="failed"):
    deny = getattr(flow, "deny_task", None)
    if callable(deny):
        deny(message, status=status)
    raise RuntimeError("[许愿池] " + message)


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
    if last_key == "" and isinstance(pool.get("curKey"), str) and pool["curKey"]:
        print("[许愿池] 服务器确认当前没有可领取的上期期次，跳过且未发送领奖")
        return {"status": "no_previous_period"}
    if not isinstance(last_key, str) or not last_key:
        _fail(flow, "许愿池上期期次缺失或格式异常，未发送领奖")
    records = _wish_records(info, flow, missing_ok=True)
    node = records.get(last_key)
    _print_previous_results(info, pool, last_key, node)
    if node is None:
        print("[许愿池] 本存档未参与上期 %s，跳过且未发送领奖" % last_key)
        return {"status": "not_participated"}
    if not isinstance(node, dict):
        _fail(flow, "上期许愿记录格式异常，停止且不重发")
    if "reward" in node:
        print("[许愿池] 上期 %s 已领取奖励（存档已记录），跳过且未发送" % last_key)
        return {"status": "already_claimed"}
    slots = node.get("pos")
    if not isinstance(slots, dict):
        _fail(flow, "上期许愿格位记录格式异常，停止且不重发")
    if not slots:
        print("[许愿池] 上期没有可领取的奖励：本存档未参与上期任何格位，跳过且未发送领奖")
        return {"status": "not_participated"}

    baseline = _wallet(flow)
    identity = (info.get("uid"), info.get("_id") or info.get("rid"))
    before_records = copy.deepcopy(records)
    before_bag = copy.deepcopy(info.get("bag"))
    before_feather = copy.deepcopy(info.get("feather"))
    try:
        reply = flow.request("scene.activityHandler.getWishReward", {})
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "许愿池领奖结果不明，停止且不重发；请重新查询往期记录")
    if not _ok(reply):
        refusal = _wish_refusal(reply)
        if refusal:
            kind, reason = refusal
            _same_wallet(flow, baseline, "许愿池领奖拒绝")
            _refresh(flow, info, record_index)
            current_pool = _read(flow, "scene.activityHandler.getWishPoolInfo", {},
                                 "无法重新确认上期期次，停止且不重发")
            if (not all(identity) or (info.get("uid"), info.get("_id") or info.get("rid")) != identity
                    or current_pool.get("lastKey") != last_key or current_pool.get("curKey") != pool.get("curKey")
                    or not isinstance(before_bag, dict) or info.get("bag") != before_bag
                    or info.get("feather") != before_feather):
                _fail(flow, "许愿池领奖被拒绝，但存档、期次或背包变化未确认，停止且不重发")
            current_records = _wish_records(info, flow)
            fresh = current_records.get(last_key)
            if kind == "claimed" and isinstance(fresh, dict) and "reward" in fresh:
                before_with_marker = copy.deepcopy(before_records)
                before_with_marker[last_key]["reward"] = fresh["reward"]
                if current_records == before_with_marker:
                    _wish_local(flow, "服务器确认上期已领取奖励；钱包与存档均核对，不重发", "skipped")
            if current_records != before_records:
                _fail(flow, "许愿池领奖被拒绝后往期记录变化不明，停止且不重发")
            if kind == "waiting":
                _wish_local(flow, "服务器明确拒绝：%s；期次、往期记录、背包和钱包未变，本次跳过，不重发" % reason, "skipped")
            _wish_local(flow, "服务器明确拒绝：%s；期次、往期记录、背包及钱包均未变，停止本项，不重发" % reason)
        code = reply.get("code") if isinstance(reply, dict) else None
        detail = "（服务端状态码%d，具体原因未确认）" % code if type(code) is int else "（回包状态缺失或异常）"
        _fail(flow, "许愿池领奖回包未确认成功" + detail + "，停止且不重发")
    _no_consume(flow, reply, "许愿池领奖出现非预期消耗，停止且不重发")
    _same_wallet(flow, baseline, "许愿池领奖")
    _refresh(flow, info, record_index)
    fresh = _wish_records(info, flow).get(last_key)
    if not isinstance(fresh, dict) or "reward" not in fresh:
        _fail(flow, "刷新后未见上期领奖记录，未确认成功，停止且不重发")
    print("[许愿池] 上期 %s 已出现领奖记录；点券和元宝未变化。回包奖励（到账尚未逐项核对）：%s" % (last_key, format_reward_rows(reply.get("give") or reply.get("drops"))))
    return {"status": "claimed", "period": last_key, "verification": "reward_marker"}
