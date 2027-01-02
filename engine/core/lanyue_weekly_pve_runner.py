"""周常免费 PvE 批处理：镇妖塔与单人版蛮荒。

只走明确核对过的内置协议；不购买次数、不邀请队友、不切层、不自动出售。
每次游戏写之前核对钱包与容量，结算后重新进档核对次数和实际入包。
"""
from collections import Counter
from lanyue_reward_names import format_items, tower_layer_name
import copy
import json
import random
import time


ROUND_CHOICES = (1, 2, 3, 4, 5)
SLEEP = 1.2
TOWER_PICKUP_DELAY = SLEEP
TOWER_BATTLE_DELAY = SLEEP
MANHUANG_PICKUP_DELAY = SLEEP
MANHUANG_ROUND_DELAY = SLEEP
TOWER_BATTLES = 5
TOWER_LAYERS = tuple(range(1, 17))
SOUL_ID = "101026006"
SHARE_ID = 1400100
MULTI_IDS = tuple(range(1400101, 1400114))


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[周常PvE] " + message)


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


def _tables(names, label):
    import game_version
    out = []
    for name in names:
        try:
            value = json.loads(game_version.config_table_path(name).read_text(encoding="utf-8-sig"))
        except Exception:
            _fail(None, "官方" + label + "配置不可读取，停止")
        if not isinstance(value, dict) or not value:
            _fail(None, "官方" + label + "配置为空或格式异常，停止")
        out.append(value)
    return tuple(out)


def _tokens(raw, allowed_delimiters):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("empty ids")
    text = raw
    for delimiter in allowed_delimiters:
        text = text.replace(delimiter, ";")
    result = []
    for token in (part.strip() for part in text.split(";")):
        if not token or token == "-1":
            continue
        if not token.isdigit() or int(token) <= 0:
            raise ValueError("invalid id")
        result.append(int(token))
    if not result:
        raise ValueError("missing ids")
    return result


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
        _fail(flow, stage + "后钱包发生变化，停止后续请求")


def _no_consume(flow, reply, stage):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, stage + "回包消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, stage + "回包消耗记录格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, stage + "回包消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, stage + "出现或疑似出现消耗，停止后续请求")


def _inventory(info, flow=None):
    bag = info.get("bag")
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        _fail(flow, "背包资料缺失，停止")
    maximum = {}
    for kind, field in ((0, "itemBagMax"), (1, "consumablesBagMax")):
        value = bag.get(field)
        if type(value) is not int or value <= 0:
            _fail(flow, "背包容量格式异常，停止")
        maximum[kind] = value
    totals = Counter()
    occupied = Counter()
    for key, row in bag["item"].items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录格式异常，停止")
        pid = str(row.get("id", key))
        count = row.get("count")
        if not pid.isdigit() or type(count) is not int or count < 0:
            _fail(flow, "背包物品数量格式异常，停止")
        is_consume = row.get("isConsume")
        if type(is_consume) is not int or is_consume not in (0, 1):
            _fail(flow, "背包物品分类格式异常，停止")
        totals[pid] += count
        if count > 0:
            occupied[is_consume] += 1
    for kind in (0, 1):
        if occupied[kind] > maximum[kind]:
            _fail(flow, "背包占用超过容量，停止")
    return totals, {kind: maximum[kind] - occupied[kind] for kind in (0, 1)}


def _has_room(classes, inventory, free, flow=None):
    missing = Counter(classes[pid] for pid in classes if inventory[pid] == 0)
    if any(missing[kind] > free[kind] for kind in (0, 1)):
        return False
    return True


def _gains(reply, item_classes=None, runes=None, flow=None, label="奖励"):
    give = reply.get("give")
    if not isinstance(give, list) or not give:
        _fail(flow, label + "回包没有可核对的发放列表，停止")
    items, stone_runes = Counter(), Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, label + "发放记录格式异常，停止")
        kind = row.get("type")
        pid = row.get("subType")
        count = row.get("count")
        if not isinstance(pid, str) or not pid.isdigit() or type(count) is not int or count <= 0:
            _fail(flow, label + "类型或数量格式异常，停止")
        if item_classes is not None and kind == "item" and pid in item_classes:
            items[pid] += count
        elif runes is not None and kind == "rune" and pid in runes:
            stone_runes[pid] += count
        else:
            _fail(flow, label + "出现未核对的类型或物品，停止")
    return items, stone_runes


def _policy_from_tables(demon, drops, props):
    try:
        layers = {}
        if not isinstance(demon, dict) or len(demon) != len(TOWER_LAYERS):
            raise ValueError
        for layer in TOWER_LAYERS:
            row = demon[str(layer)]
            if not isinstance(row, dict) or row.get("id") != layer:
                raise ValueError
            power = row.get("needPower")
            if type(power) is not int or power <= 0:
                raise ValueError
            rune_ids, item_classes = set(), {}
            requirements = []
            for field in ("towerDropId", "towerDropId_Vip"):
                raw = row.get(field)
                if not isinstance(raw, str):
                    raise ValueError
                groups = raw.split(";")
                if len(groups) != TOWER_BATTLES:
                    raise ValueError
                required = 0
                for group in groups:
                    drop_ids = _tokens(group, ",")
                    for drop_id in drop_ids:
                        drop = drops[str(drop_id)]
                        if not isinstance(drop, dict) or drop.get("id") != drop_id:
                            raise ValueError
                        if "runeId" in drop:
                            number = drop.get("runeMaxNum")
                            if type(number) is not int or number <= 0:
                                raise ValueError
                            for rid in _tokens(drop["runeId"], ","):
                                rune_ids.add(str(rid))
                            required += number
                        elif "itemId" in drop:
                            number = drop.get("itemMaxNum")
                            if type(number) is not int or number <= 0:
                                raise ValueError
                            for pid in _tokens(drop["itemId"], ",;"):
                                prop = props.get(str(pid))
                                if (not isinstance(prop, dict) or prop.get("id") != pid
                                        or prop.get("type") != "item"):
                                    raise ValueError
                                consumption = prop.get("isConsume")
                                if type(consumption) is not int or consumption not in (0, 1):
                                    raise ValueError
                                if str(pid) in item_classes and item_classes[str(pid)] != consumption:
                                    raise ValueError
                                item_classes[str(pid)] = consumption
                        else:
                            raise ValueError
                requirements.append(required)
            if not rune_ids or not item_classes or any(number <= 0 for number in requirements):
                raise ValueError
            layers[str(layer)] = {
                "required_runes": max(requirements), "runes": frozenset(rune_ids),
                "items": item_classes,
            }
        return {"layers": layers}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认镇妖塔层数、五场掉落、奖励类型或容量需求，停止")


def _policy():
    return _policy_from_tables(*_tables(("DemonTowerChallenge", "DropSvr", "Prop"), "镇妖塔"))


def _tower_state(info, flow=None):
    tower = info.get("demonTower")
    settings = info.get("everyDaySetting")
    if not isinstance(tower, dict) or not isinstance(settings, dict):
        _fail(flow, "镇妖塔次数、层数或每日重置资料缺失，停止")
    count = tower.get("count")
    marker = settings.get("demonTowerResetTime")
    if type(count) is not int or count < 0:
        _fail(flow, "镇妖塔免费次数格式异常，停止")
    if type(marker) is not int or marker <= 0:
        _fail(flow, "镇妖塔每日重置标记格式异常，停止")
    cur, best = tower.get("cur"), tower.get("bestRecord")
    if not isinstance(cur, dict) or not isinstance(best, dict):
        _fail(flow, "镇妖塔当前进度或最高纪录缺失，停止")
    layer, index, target = cur.get("layer"), cur.get("index"), best.get("layer")
    if type(layer) is not int or layer not in TOWER_LAYERS:
        _fail(flow, "镇妖塔当前层数格式异常，停止")
    if type(index) is not int or index < -1 or index > TOWER_BATTLES:
        _fail(flow, "镇妖塔当前进度格式异常，停止")
    if type(target) is not int or target not in TOWER_LAYERS:
        _fail(flow, "镇妖塔最高纪录层数格式异常，停止")
    return {"count": count, "marker": marker, "layer": layer, "index": index, "target": target}


def _rune_bag(info, flow=None):
    bag = info.get("bag")
    maximum = bag.get("runeBagMax") if isinstance(bag, dict) else None
    runes = bag.get("rune") if isinstance(bag, dict) else None
    if type(maximum) is not int or maximum <= 0 or not isinstance(runes, dict):
        _fail(flow, "灵符背包资料或容量格式异常，停止")
    if len(runes) > maximum:
        _fail(flow, "灵符背包占用超过容量，停止")
    return runes, maximum


def _verify_runes(before, after, gained, flow=None):
    if not isinstance(after, dict):
        _fail(flow, "结算后灵符背包格式异常，停止")
    if any(key not in after for key in before):
        _fail(flow, "结算后已有灵符消失，停止")
    if any(after[key] != value for key, value in before.items()):
        _fail(flow, "结算后已有灵符发生变化，停止")
    added = [key for key in after if key not in before]
    if len(added) != sum(gained.values()):
        _fail(flow, "结算后新增灵符数量与发奖回包不一致，停止")


def run_tower(flow, info, record_index, rounds, *, target_layer="best", sleep=time.sleep, policy=None):
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("镇妖塔：存档槽位无效")
    if type(rounds) is not int or rounds not in ROUND_CHOICES:
        raise ValueError("镇妖塔：本次最多挑战轮数只能选1至5轮")
    if not isinstance(info, dict):
        raise ValueError("镇妖塔：存档资料无效")
    p = _policy() if policy is None else policy
    try:
        layers = p["layers"]
        if not all(str(layer) in layers for layer in TOWER_LAYERS):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("镇妖塔：配置资料无效")
    import teacher_trial

    initial_uid = info.get("uid")
    initial_role = info.get("_id") or info.get("rid")
    if initial_uid is not None and (type(initial_uid) not in (str,int) or not initial_uid):
        _fail(flow, "镇妖塔当前存档身份格式异常，停止")

    def refresh():
        nonlocal initial_uid, initial_role
        try:
            fresh = teacher_trial.enter(flow, record_index)
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "刷新存档失败，停止且不重发")
        if not isinstance(fresh, dict) or not fresh.get("uid"):
            _fail(flow, "刷新存档回包格式异常，停止")
        fresh_role = fresh.get("_id") or fresh.get("rid")
        if type(fresh["uid"]) not in (str,int):
            _fail(flow, "镇妖塔刷新后账号身份格式异常，停止且不重发")
        if ((initial_uid is not None and fresh["uid"] != initial_uid)
                or (initial_role is not None and fresh_role != initial_role)):
            _fail(flow, "镇妖塔刷新后账号或存档身份变化，停止且不重发")
        if initial_uid is None:
            initial_uid = fresh["uid"]
        if initial_role is None:
            initial_role = fresh_role
        info.clear()
        info.update(fresh)
        return info

    current = refresh()
    state = _tower_state(current, flow)
    if state["count"] == 0:
        from game_version import quota_notice
        quota_notice("RUN_DEMON_TOWER2", rounds, lambda: _wallet(flow)[0],info=current)
        print("[镇妖塔] 次数不足，今日免费挑战次数已用完，跳过")
        return {"completed": 0, "battles": 0, "gains": {}}
    highest = state["target"]
    if target_layer not in ("current","best",*(str(i) for i in TOWER_LAYERS)):
        raise ValueError("镇妖塔：无效层段")
    goal = highest if target_layer=="best" else state["layer"] if target_layer=="current" else int(target_layer)
    if goal > highest:
        print("[镇妖塔] 所选层段未解锁：%s；服务器最高纪录%s，跳过，未开局" %
              (tower_layer_name(goal), tower_layer_name(highest)))
        return {"completed": 0, "battles": 0, "gains": {}}
    if 0 <= state["index"] < TOWER_BATTLES - 1:
        print("[镇妖塔] 当前%s已有中途进度（已完成%d/%d场），今日剩余免费次数%d；保留未完成进度，跳过，不切层" %
              (tower_layer_name(state["layer"]), state["index"]+1, TOWER_BATTLES, state["count"]))
        return {"completed": 0, "battles": 0, "gains": {}}
    if state["index"] not in (-1, TOWER_BATTLES - 1):
        _fail(flow, "镇妖塔当前进度格式异常，未确认整轮完成或起点，停止")
    if target_layer=="best" and state["layer"] != goal:
        print("[镇妖塔] 当前%s，最高纪录%s；已选最高纪录模式（不切层），未在最高纪录起点，跳过" %
              (tower_layer_name(state["layer"]), tower_layer_name(goal)))
        return {"completed": 0, "battles": 0, "gains": {}}
    chosen = layers[str(goal)]
    totals, free = _inventory(current, flow)
    runes_before, rune_max = _rune_bag(current, flow)
    if rune_max - len(runes_before) < chosen["required_runes"]:
        print("[镇妖塔] 灵符背包空位不足以预留该层段一整轮掉落，跳过，不自动出售")
        return {"completed": 0, "battles": 0, "gains": {}}
    if not _has_room(chosen["items"], totals, free, flow):
        print("[镇妖塔] 普通栏空位不足以保留该层段全部物品奖励，跳过，不自动出售")
        return {"completed": 0, "battles": 0, "gains": {}}
    wallet = _wallet(flow)
    switched = reselected = 0

    def select_step(step):
        """Official client layer selection; never replay an uncertain write.

        A terminal index is a completed five-battle round, not a mid-round
        save. The reference client selects the same layer to start a fresh
        round. This is not a quota reset or purchase: only the exact verified
        -1 start state, unchanged quota/marker/bag/wallet may proceed.
        """
        nonlocal state, current, switched, reselected
        same_group = (step == state["layer"])
        stage = "同层重新选组" if same_group else "指定层段切层"
        if (state["count"] <= 0 or state["index"] not in (-1, TOWER_BATTLES-1)
                or step > state["target"]
                or (same_group and state["index"] != TOWER_BATTLES-1)
                or (not same_group and state["index"] != -1)):
            _fail(flow, "镇妖塔选组前次数、层段或完成状态不符合要求，停止")
        before_items = totals.copy()
        before_runes = copy.deepcopy(runes_before)
        _same_wallet(flow, wallet, stage+"前")
        result = _read(flow, "scene.demonTowerHandler.switchToLayer", {"layer":step},
                       stage+"回包未确认，停止且不重发")
        _no_consume(flow, result, stage)
        if result.get("give") not in (None, []) or result.get("drops") not in (None, []):
            _fail(flow, stage+"出现意外奖励回包，停止且不重发")
        _same_wallet(flow, wallet, stage)
        fresh_info = refresh()
        fresh = _tower_state(fresh_info, flow)
        if fresh != dict(state, layer=step, index=-1):
            _fail(flow, stage+"后未到起点或层段、免费次数、重置标记发生变化，停止且不重发")
        if (_inventory(fresh_info, flow) != (before_items, free)
                or _rune_bag(fresh_info, flow) != (before_runes, rune_max)):
            _fail(flow, stage+"后背包物品、灵符或容量发生变化，停止且不重发")
        _same_wallet(flow, wallet, stage+"核验后")
        current, state = fresh_info, fresh
        if same_group:
            reselected += 1
            print("[镇妖塔] %s此前五场已全部通关；同层重新选组已确认到起点，免费次数仍%d，不购买、不重置次数" %
                  (tower_layer_name(step), state["count"]))
        else:
            switched += 1
            print("[镇妖塔] 已核对切换至%s起点，免费次数仍%d" % (tower_layer_name(step), state["count"]))

    # Explicit target only: normalize the completed group to a verified
    # fresh start before the existing stepwise selection. No mid-round reset.
    if state["layer"] != goal and state["index"] == TOWER_BATTLES-1:
        select_step(state["layer"])
    while state["layer"] != goal:
        step = state["layer"] + (1 if goal > state["layer"] else -1)
        select_step(step)
    completed = 0
    total_items, total_runes = Counter(), Counter()
    for number in range(rounds):
        before_count = state["count"]
        if before_count <= 0:
            from game_version import quota_notice
            quota_notice("RUN_DEMON_TOWER2", rounds-completed, wallet[0],info=current)
            print("[镇妖塔] 次数不足，已停止")
            break
        if number:
            if state["layer"] != goal or state["index"] not in (-1, TOWER_BATTLES-1):
                print("[镇妖塔] 上一轮后服务器推进层段或进度不符合目标；提前停止，不切层")
                break
            chosen = layers[str(goal)]
            if rune_max - len(runes_before) < chosen["required_runes"] or not _has_room(
                    chosen["items"], totals, free, flow):
                print("[镇妖塔] 剩余背包空位不足；提前停止，不自动出售")
                break
            _same_wallet(flow, wallet, "下一轮开始前")
        if state["index"] == TOWER_BATTLES-1:
            select_step(goal)
        items_before, rune_before = totals.copy(), copy.deepcopy(runes_before)
        round_items, round_runes = Counter(), Counter()
        for battle in range(TOWER_BATTLES):
            _same_wallet(flow, wallet, "开局前")
            begun = _read(flow, "scene.demonTowerHandler.beginChallenge", {"type": 0},
                          "镇妖塔开局未成功或回包异常，停止且不重试")
            _no_consume(flow, begun, "开局")
            _same_wallet(flow, wallet, "开局")
            ended = _read(flow, "scene.demonTowerHandler.endChallenge", {
                "win": 1, "maxCombo": 9, "killMonsterCnt": 66,
                "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
            }, "镇妖塔结算未成功或回包异常，停止且不重试")
            _no_consume(flow, ended, "结算")
            _same_wallet(flow, wallet, "结算")
            drops = ended.get("give")
            if not isinstance(drops, list) or not drops:
                _fail(flow, "镇妖塔结算没有可核对的掉落列表，停止且不重试")
            indices = []
            for drop in drops:
                if not isinstance(drop, dict):
                    _fail(flow, "镇妖塔掉落记录格式异常，停止且不重试")
                index = drop.get("dropIndex")
                if type(index) is not int or index < 0 or index in indices:
                    _fail(flow, "镇妖塔掉落缺少有效且唯一的拾取序号，停止且不重试")
                indices.append(index)
            for position, index in enumerate(indices):
                picked = _read(flow, "scene.demonTowerHandler.getReward", {"index": index},
                               "镇妖塔奖励领取未成功或回包异常，停止且不重发")
                _no_consume(flow, picked, "领奖")
                _same_wallet(flow, wallet, "领奖")
                items, runes = _gains(picked, chosen["items"], chosen["runes"], flow, "镇妖塔")
                round_items.update(items)
                round_runes.update(runes)
                if position + 1 < len(indices):
                    sleep(TOWER_PICKUP_DELAY)
            sleep(TOWER_BATTLE_DELAY)
        current = refresh()
        after = _tower_state(current, flow)
        if after["marker"] != state["marker"]:
            _fail(flow, "镇妖塔结算跨过每日重置，停止且不重试")
        # 最后一场结束可能保留末场纪录 index=4，或解锁下一层段后前进至其起点。
        # 完整五场成功、免费次数及实际奖励独立核对；不能把合法的新进度误判为整轮失败。
        # 若没有回到原目标起点，只记本轮已完成并在下一轮前停止，从不盲目重开。
        allowed_target = {highest}
        if goal == highest and highest < max(TOWER_LAYERS):
            allowed_target.add(highest + 1)
        legal_progress = ((after["layer"] == goal and after["index"] in (-1, TOWER_BATTLES - 1))
                          or (after["layer"] == goal + 1 and after["index"] == -1))
        if (not legal_progress or after["target"] not in allowed_target or after["layer"] > after["target"]):
            _fail(flow, "镇妖塔五场结算后的层段或纪录不符合已完成状态，停止且不重试")
        if after["count"] != before_count - 1:
            _fail(flow, "镇妖塔结算后免费次数未恰减1，停止且不重试")
        after_totals, after_free = _inventory(current, flow)
        expected = items_before.copy()
        expected.update(round_items)
        if after_totals != expected:
            _fail(flow, "镇妖塔物品入包与发奖回包不一致，停止且不重试")
        after_runes, _ = _rune_bag(current, flow)
        _verify_runes(rune_before, after_runes, round_runes, flow)
        _same_wallet(flow, wallet, "结算核验后")
        completed += 1
        totals, free, runes_before, state = after_totals, after_free, after_runes, after
        total_items.update(round_items)
        total_runes.update(round_runes)
        progress = "起点" if state["index"] == -1 else "已通关第%d层" % ((state["layer"] - 1) * 10 + state["index"] + 1)
        rewards = "、".join(filter(None, (format_items("rune", round_runes), format_items("item", round_items)))) or "奖励明细未展示"
        print("[镇妖塔·%s] 完成第%d轮5场；奖励：%s；今日剩余免费次数%d；当前%s（%s），最高纪录所在层段%s" % (
            tower_layer_name(goal), completed, rewards, state["count"],
            tower_layer_name(state["layer"]), progress, tower_layer_name(state["target"])))
        if state["layer"] != goal and completed < rounds:
            print("[镇妖塔] 本轮已完成，服务器已推进层段；保留当前记录，不跨层开启下一轮。")
            break
    print("[镇妖塔] 结束：完成%d轮，共%d场；今日剩余免费次数%d；%s，%s，未购买、未重置次数" % (
        completed, completed * TOWER_BATTLES, state["count"],
        "逐段切层%d次" % switched if switched else "未跨层",
        "同层重新选组%d次" % reselected if reselected else "未重新选组"))
    return {"completed": completed, "battles": completed * TOWER_BATTLES,
            "items": dict(sorted(total_items.items())), "runes": dict(sorted(total_runes.items()))}


def _policy_from_manhuang(share_table, dungeons, grades, drops, props):
    try:
        share = share_table[str(SHARE_ID)]
        if not isinstance(share, dict) or share.get("id") != SHARE_ID:
            raise ValueError
        for field in ("challengeNumDaily", "initChallengeNum", "challengeNumMax"):
            if type(share.get(field)) is not int or share[field] < 0:
                raise ValueError
        if (share["challengeNumMax"] <= 0 or share["initChallengeNum"] > share["challengeNumMax"]
                or share["challengeNumDaily"] <= 0):
            raise ValueError
        if type(share.get("purchaseTicket")) is not int or share["purchaseTicket"] <= 0:
            raise ValueError
        shared = _tokens(share.get("shareDailyDungeonId"), ";")
        stages = {}
        for multi in MULTI_IDS:
            solo = multi + 10000
            if multi not in shared or solo not in shared:
                raise ValueError
            multi_row, solo_row = dungeons[str(multi)], dungeons[str(solo)]
            if not isinstance(multi_row, dict) or not isinstance(solo_row, dict):
                raise ValueError
            name = multi_row.get("name")
            if (multi_row.get("id") != multi or solo_row.get("id") != solo
                    or not isinstance(name, str) or not name.strip() or solo_row.get("name") != name):
                raise ValueError
            grade = grades[str(solo)]
            if not isinstance(grade, dict) or grade.get("id") != solo or grade.get("treasureShareId") != SHARE_ID:
                raise ValueError
            drop_ids = _tokens(grade.get("treasureDropId"), ",;")
            classes = {}
            for drop_id in drop_ids:
                drop = drops[str(drop_id)]
                if not isinstance(drop, dict) or drop.get("id") != drop_id or "itemId" not in drop:
                    raise ValueError
                number = drop.get("itemMaxNum")
                if type(number) is not int or number <= 0:
                    raise ValueError
                for pid in _tokens(drop["itemId"], ",;"):
                    prop = props.get(str(pid))
                    if (not isinstance(prop, dict) or prop.get("id") != pid
                            or prop.get("type") != "item" or prop.get("isConsume") != 0):
                        raise ValueError
                    classes[str(pid)] = 0
            if not classes:
                raise ValueError
            stages[str(multi)] = {"mid": solo, "name": name, "classes": classes}
        return {"share_id": SHARE_ID, "max": share["challengeNumMax"], "stages": stages}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认蛮荒单人关卡、共享宝箱池、官方上限或掉落，停止")


def _policy_manhuang():
    return _policy_from_manhuang(*_tables(
        ("DungeonTreasureShare", "Dungeon", "DungeonGrade", "DropSvr", "Prop"), "蛮荒"))


def _man_state(info, flow=None):
    treasure = info.get("dungeonTreasure")
    settings = info.get("everyDaySetting")
    dungeon = info.get("dungeon")
    if not isinstance(treasure, dict) or not isinstance(settings, dict) or not isinstance(dungeon, dict):
        _fail(flow, "蛮荒共享次数、通关资料或设置缺失，停止")
    record = treasure.get(str(SHARE_ID), treasure.get(SHARE_ID))
    if not isinstance(record, dict):
        _fail(flow, "蛮荒共享宝箱记录缺失或格式异常，停止")
    remain, marker = record.get("remainCnt"), record.get("t")
    day = settings.get("resetTime")
    if type(remain) is not int or remain < 0:
        _fail(flow, "蛮荒共享宝箱次数格式异常，停止")
    if type(marker) is not int or marker <= 0 or type(day) is not int or day <= 0:
        _fail(flow, "蛮荒重置标记格式异常，停止")
    return {"remain": remain, "marker": marker, "day": day}


def _manhuang_record_state(dungeon, mid, flow=None):
    """Validate first-clear evidence, accepting the same count shapes as first-clear."""
    from lanyue_first_clear import stage_state
    if not isinstance(dungeon, dict):
        _fail(flow, "蛮荒通关资料缺失，停止")
    key = str(mid)
    if key in dungeon and mid in dungeon:
        if (dungeon[key] != dungeon[mid]
                or stage_state({key: dungeon[key]}, mid) != stage_state({key: dungeon[mid]}, mid)):
            _fail(flow, "蛮荒同关卡的通关记录冲突，停止")
    present = key in dungeon or mid in dungeon
    row = dungeon.get(key, dungeon.get(mid))
    state = stage_state({key: row} if present else {}, mid)
    if state == "invalid":
        _fail(flow, "蛮荒通关记录格式异常，停止")
    return state


def _choose_manhuang(info, p, flow=None):
    dungeon = info.get("dungeon")
    if not isinstance(dungeon, dict):
        _fail(flow, "蛮荒通关资料缺失，停止")
    target = None
    for multi in MULTI_IDS:
        if _manhuang_record_state(dungeon, multi, flow) == "cleared":
            target = multi
    return p["stages"][str(target)] if target is not None else None


def run_manhuang(flow, info, record_index, rounds, *, sleep=time.sleep, policy=None, target_mid=None):
    """领取已有共享宝箱的免费材料。

    target_mid=None 沿用自动选最高已通关；显式目标只会尝试所选关卡，
    未通关、未解锁或资料异常时不建立副本，也绝不自动切换关卡。
    """
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("蛮荒：存档槽位无效")
    if type(rounds) is not int or rounds not in ROUND_CHOICES:
        raise ValueError("蛮荒：本次最多挑战轮数只能选1至5轮")
    if not isinstance(info, dict):
        raise ValueError("蛮荒：存档资料无效")
    if target_mid is not None and (type(target_mid) is not int or target_mid not in MULTI_IDS):
        raise ValueError("蛮荒：所选关卡不在官方多人蛮荒副本周常白名单中")
    p = _policy_manhuang() if policy is None else policy
    try:
        if p["share_id"] != SHARE_ID or p["max"] <= 0:
            raise ValueError
        if not all(str(mid) in p["stages"] for mid in MULTI_IDS):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("蛮荒：配置资料无效")
    import teacher_trial

    def refresh():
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

    current = refresh()
    state = _man_state(current, flow)
    if state["remain"] == 0:
        from game_version import quota_notice
        quota_notice("RUN_MANHUANG", rounds, lambda: _wallet(flow)[0], SHARE_ID, current)
        print("[蛮荒·单人版] 次数不足，共享宝箱剩余次数为0，跳过，不购买")
        return {"completed": 0, "gains": {}}
    if state["remain"] > p["max"]:
        _fail(flow, "蛮荒共享宝箱次数超过官方上限，停止")
    chosen = _choose_manhuang(current, p, flow)
    if target_mid is not None:
        if _manhuang_record_state(current["dungeon"], target_mid, flow) != "cleared":
            print("[蛮荒·单人版] 所选关卡“%s”尚无通关记录，未开局；请先在「一键刷图 → 副本首通」完成对应首通或在游戏内通关，不自动切换其他关卡" % p["stages"][str(target_mid)]["name"])
            return {"completed": 0, "gains": {}}
        chosen = p["stages"][str(target_mid)]
    elif chosen is None:
        print("[蛮荒·单人版] 没有已通关的官方关卡记录，跳过")
        return {"completed": 0, "gains": {}}
    totals, free = _inventory(current, flow)
    if not _has_room(chosen["classes"], totals, free, flow):
        print("[蛮荒·单人版] 普通背包空位不足以保留该关全部配置奖励，跳过，不自动出售")
        return {"completed": 0, "gains": {}}
    wallet = _wallet(flow)
    completed = 0
    total = Counter()
    for number in range(rounds):
        before_remain = state["remain"]
        if before_remain <= 0:
            from game_version import quota_notice
            quota_notice("RUN_MANHUANG", rounds-completed, wallet[0], SHARE_ID, current)
            print("[蛮荒·单人版] 次数不足，已停止")
            break
        if number:
            _same_wallet(flow, wallet, "下一轮开始前")
            if not _has_room(chosen["classes"], totals, free, flow):
                print("[蛮荒·单人版] 剩余普通背包空位不足，提前停止，不自动出售")
                break
        items_before = totals.copy()
        rnd = random.randint(0, 9999)
        _same_wallet(flow, wallet, "开局前")
        created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                        {"mid": chosen["mid"], "rnd": rnd},
                        "蛮荒单人开局未成功或回包异常，停止且不重试")
        _no_consume(flow, created, "开局")
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int or server_rnd < 0:
            _fail(flow, "蛮荒开局回包缺少有效随机数，停止且不结算")
        xor = server_rnd ^ rnd
        _same_wallet(flow, wallet, "开局")
        found = _read(flow, "scene.copyHandler.getDungeonTreasureDrop", {},
                      "蛮荒共享宝箱掉落查询未成功或回包异常，停止且不重试")
        _no_consume(flow, found, "查看共享宝箱")
        _same_wallet(flow, wallet, "查看共享宝箱")
        rows = found.get("drop")
        if not isinstance(rows, list) or not rows:
            _fail(flow, "蛮荒共享宝箱没有可核对的掉落列表，停止且不结算")
        indices = []
        for ordinal, row in enumerate(rows):
            if not isinstance(row, dict):
                _fail(flow, "蛮荒共享宝箱掉落记录格式异常，停止且不结算")
            index = row.get("dropIndex", ordinal)
            if type(index) is not int or index < 0 or index in indices:
                _fail(flow, "蛮荒共享宝箱掉落序号无效或重复，停止且不结算")
            indices.append(index)
        gained = Counter()
        for position, index in enumerate(indices):
            reward = _read(flow, "scene.copyHandler.getDungeonTreasureReward", {"i": index},
                           "蛮荒共享宝箱领奖未成功或回包异常，停止且不重发")
            _no_consume(flow, reward, "领奖")
            _same_wallet(flow, wallet, "领奖")
            items, _ = _gains(reward, chosen["classes"], None, flow, "蛮荒宝箱")
            gained.update(items)
            if position + 1 < len(indices):
                sleep(MANHUANG_PICKUP_DELAY)
        finished = _read(flow, "scene.copyHandler.finishSingleCopy",
                         {"win": 1, "rnd": xor, "star": 3},
                         "蛮荒单人结算未成功或回包异常，停止且不重试")
        _no_consume(flow, finished, "结算")
        _same_wallet(flow, wallet, "结算")
        current = refresh()
        after = _man_state(current, flow)
        if after["marker"] != state["marker"] or after["day"] != state["day"]:
            _fail(flow, "蛮荒结算跨过重置时间，停止且不重试")
        if after["remain"] != before_remain - 1:
            _fail(flow, "蛮荒结算后共享宝箱次数未恰减1，停止且不重试")
        after_totals, after_free = _inventory(current, flow)
        expected = items_before.copy()
        expected.update(gained)
        if after_totals != expected:
            _fail(flow, "蛮荒材料入包与共享宝箱发奖回包不一致，停止且不重试")
        _same_wallet(flow, wallet, "结算核验后")
        completed += 1
        totals, free, state = after_totals, after_free, after
        total.update(gained)
        print("[蛮荒·单人版·%s] 完成第%d轮；奖励：%s；共享宝箱剩余%d" % (
            chosen["name"], completed, format_items("item", gained) or "奖励明细未展示", state["remain"]))
        sleep(MANHUANG_ROUND_DELAY)
    print("[蛮荒·单人版] 结束：完成%d轮；共享宝箱剩余%d，未邀请队友、未购买次数" % (
        completed, state["remain"]))
    return {"completed": completed, "gains": dict(sorted(total.items()))}
