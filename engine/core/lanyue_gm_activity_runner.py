"""GM 切磋免费活动：只挑战当前开放的共享免费次数，全部活动物品入包后停。"""
from lanyue_reward_names import format_items
from collections import Counter
import random
import time


ACTIVITY_ID = 2090
ACTIVITY_CONFIG_ID = 1296
MAX_ATTEMPTS = 2
SLEEP = 1.2
PICKUP_DELAY = SLEEP
ROUND_DELAY = SLEEP
MODES = ("normal", "hard")


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[GM切磋] " + message)


def _ok(reply):
    return reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params, message):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, message)
    if not isinstance(reply, dict) or not _ok(reply):
        _fail(flow, message)
    return reply


def _tables():
    import json
    import game_version
    out = []
    for name in ("ActivityCommon", "Activity", "Dungeon", "DropSvr", "Prop"):
        try:
            value = json.loads(game_version.config_table_path(name).read_text(encoding="utf-8-sig"))
        except Exception:
            _fail(None, "官方GM切磋配置不可读取，停止")
        if not isinstance(value, dict) or not value:
            _fail(None, "官方GM切磋配置为空或格式异常，停止")
        out.append(value)
    return tuple(out)


def _ids(value, label):
    if not isinstance(value, str) or not value.strip():
        _fail(None, "官方活动配置缺少" + label)
    result = [int(part) for part in value.split(";") if part.strip()]
    if not result or any(number <= 0 for number in result):
        _fail(None, "官方活动配置的" + label + "无效")
    return result


def _policy_from_tables(common, activities, dungeons, drops, props):
    try:
        common = common["1"]
        config_id = common["fightGm2Id"]
        if type(config_id) is not int or config_id <= 0:
            raise ValueError
        config = activities[str(config_id)]
        current = activities[str(ACTIVITY_ID)]
        if config.get("id") != config_id or current.get("id") != ACTIVITY_ID:
            raise ValueError
        mids = _ids(config["dungeonId"], "关卡列表")
        if len(mids) != 2 or len(set(mids)) != 2 or current["dungeonId"] != config["dungeonId"]:
            raise ValueError
        item_ids = {str(n) for n in _ids(config["itemId"], "奖励物品列表")}
        if current["itemId"] != config["itemId"] or not {"item"} >= {config.get("itemType")}:
            raise ValueError
        stages = {}
        maxima = set()
        for mode, mid in zip(MODES, mids):
            row = dungeons[str(mid)]
            maximum = row["dailyCountMax"]
            if type(maximum) is not int or maximum <= 0:
                raise ValueError
            maxima.add(maximum)
            name = row["name"]
            if not isinstance(name, str) or not name.strip():
                raise ValueError
            for group in row["dropId"].split(";"):
                for drop_id in (part.strip() for part in group.split(",")):
                    if not drop_id or drop_id == "-1":
                        continue
                    drop = drops[str(int(drop_id))]
                    if drop.get("id") != int(drop_id) or not isinstance(drop.get("itemId"), str):
                        raise ValueError
                    given = []
                    for token in (part.strip() for part in drop["itemId"].split(";")):
                        if token == "-1":
                            continue
                        if not token.isdigit():
                            raise ValueError
                        given.append(token)
                    if not given or not set(given) <= item_ids:
                        raise ValueError
            stages[mode] = {"mid": mid, "name": name}
        if len(maxima) != 1:
            raise ValueError
        for pid in item_ids:
            prop = props[pid]
            if prop.get("id") != int(pid) or prop.get("type") != "item" or prop.get("isConsume") != 0:
                raise ValueError
        return {"daily_max": maxima.pop(), "rewards": frozenset(item_ids), "stages": stages}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认GM切磋的关卡、奖励或次数，停止")


def _policy():
    return _policy_from_tables(*_tables())


def _wallet(flow):
    reply = _read(flow, "connector.roleHandler.getUserInfo", {},
                  "读取钱包失败，停止且不重发")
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


def _settings(info, flow=None):
    dungeon = info.get("dungeon")
    settings = info.get("everyDaySetting")
    if not isinstance(dungeon, dict) or not isinstance(settings, dict):
        _fail(flow, "活动次数或跨日资料缺失，停止")
    reset = settings.get("resetTime")
    if type(reset) is not int or reset <= 0:
        _fail(flow, "每日重置标记格式异常，停止")
    return dungeon, reset


def _counts(info, policy, flow=None):
    dungeon, reset = _settings(info, flow)
    result = {}
    for mode, stage in policy["stages"].items():
        record = dungeon.get(str(stage["mid"]))
        if record is None:
            count = 0
        else:
            if not isinstance(record, dict):
                _fail(flow, "活动次数记录格式异常，停止")
            count = record.get("dailyCount", 0)
            if type(count) is not int or count < 0:
                _fail(flow, "活动次数格式异常，停止")
        result[mode] = count
    used = sum(result.values())
    if used > policy["daily_max"]:
        _fail(flow, "服务器活动次数超过官方免费上限，停止")
    return result, reset


def _inventory(info, flow=None):
    bag = info.get("bag")
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        _fail(flow, "背包资料缺失，停止")
    maximum = bag.get("itemBagMax")
    if type(maximum) is not int or maximum <= 0:
        _fail(flow, "普通背包容量格式异常，停止")
    totals = Counter()
    occupied = 0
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
        if count > 0 and is_consume == 0:
            occupied += 1
    if occupied > maximum:
        _fail(flow, "背包占用超过容量，停止")
    return totals, maximum - occupied


def _gain(drop, flow=None):
    count = drop.get("count")
    if count is None:
        return 1
    if type(count) is not int or count <= 0:
        _fail(flow, "掉落数量格式异常，停止")
    return count


def _picks(drops, policy, flow):
    if drops is None:
        return []
    if not isinstance(drops, list):
        _fail(flow, "场景掉落列表格式异常，停止")
    result = []
    for ordinal, drop in enumerate(drops):
        if not isinstance(drop, dict):
            _fail(flow, "场景掉落项格式异常，停止")
        kind = drop.get("type")
        if kind == "exp":
            continue
        if kind != "item" or str(drop.get("subType")) not in policy["rewards"]:
            _fail(flow, "出现未识别的活动掉落，停止且不拾取")
        position = drop.get("dropIndex", ordinal)
        if type(position) is not int or position < 0:
            _fail(flow, "掉落索引格式异常，停止")
        result.append((position, str(drop["subType"]), _gain(drop, flow)))
    return result


def _gains(flow, reply, policy, picked):
    raw = reply.get("give")
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        _fail(flow, "拾取回包奖励字段格式异常，停止")
    gained = Counter()
    for row in raw:
        if not isinstance(row, dict) or row.get("type") != "item":
            _fail(flow, "拾取回包出现未识别的奖励类型，停止")
        pid = str(row.get("subType"))
        count = row.get("count")
        if pid not in policy["rewards"] or type(count) is not int or count <= 0:
            _fail(flow, "拾取回包物品或数量异常，停止")
        gained[pid] += count
    if picked and not gained:
        _fail(flow, "拾取未返回物品奖励，停止")
    return gained


def run(flow, info, record_index, mode, rounds, *, sleep=time.sleep, policy=None):
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("GM切磋：存档槽位无效")
    if mode not in MODES:
        raise ValueError("GM切磋：难度只能是普通或噩梦")
    if type(rounds) is not int or not 1 <= rounds <= MAX_ATTEMPTS:
        raise ValueError("GM切磋：次数必须为1到2")
    if not isinstance(info, dict):
        raise ValueError("GM切磋：存档资料无效")
    policy = policy or _policy()
    if mode not in policy["stages"]:
        raise ValueError("GM切磋：所选难度不在本期配置")
    import teacher_trial
    from activity_availability import require_open

    def refresh():
        try:
            fresh = teacher_trial.enter(flow, record_index)
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "刷新存档失败，停止且不重发")
        if not isinstance(fresh, dict):
            _fail(flow, "刷新存档回包格式异常，停止")
        info.clear()
        info.update(fresh)
        return info

    require_open("RUN_ACT_GM")
    current = refresh()
    counts, reset_marker = _counts(current, policy, flow)
    used = sum(counts.values())
    maximum = policy["daily_max"]
    if used >= maximum:
        print("[GM切磋] 今日共享免费次数已用%d/%d，跳过" % (used, maximum))
        return {"completed": 0, "gained": {}}
    before_inventory, free_slots = _inventory(current, flow)
    missing_slots = sum(1 for pid in policy["rewards"] if before_inventory[pid] == 0)
    if missing_slots > free_slots:
        print("[GM切磋] 背包格不足以保留全部活动奖励，跳过，不自动出售")
        return {"completed": 0, "gained": {}}
    baseline_wallet = _wallet(flow)
    chosen = policy["stages"][mode]
    total_gained = Counter()
    completed = 0
    for attempt in range(rounds):
        if used >= maximum:
            break
        require_open("RUN_ACT_GM")
        _same_wallet(flow, baseline_wallet, "开局前")
        rnd = random.randint(0, 9999)
        created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                        {"mid": chosen["mid"], "rnd": rnd}, "开局未成功或回包异常，停止且不重试")
        _no_consume(flow, created, "开局")
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int:
            _fail(flow, "开局回包缺少有效随机数，停止且不结算")
        xor = server_rnd ^ rnd
        _same_wallet(flow, baseline_wallet, "开局")
        picks = _picks(created.get("drops"), policy, flow)
        attempt_gains = Counter()
        for number, (position, pid, count) in enumerate(picks):
            salt = random.randint(1, 10000)
            picked = _read(flow, "scene.copyHandler.syncDropInfo", {
                "index": (position + salt) ^ xor, "key": salt ^ rnd},
                "活动物品领取未成功或回包异常，停止且不重发")
            _no_consume(flow, picked, "拾取")
            _same_wallet(flow, baseline_wallet, "拾取")
            attempt_gains.update(_gains(flow, picked, policy, picks))
            if number + 1 < len(picks):
                sleep(PICKUP_DELAY)
        finished = _read(flow, "scene.copyHandler.finishSingleCopy",
                         {"win": 1, "rnd": xor, "star": 3},
                         "结算未成功或回包异常，停止且不重发")
        _no_consume(flow, finished, "结算")
        _same_wallet(flow, baseline_wallet, "结算")
        current = refresh()
        after_counts, after_reset = _counts(current, policy, flow)
        if after_reset != reset_marker:
            _fail(flow, "结算跨过每日重置，停止且不重发")
        expected_counts = dict(counts)
        expected_counts[mode] += 1
        if after_counts != expected_counts or sum(after_counts.values()) != used + 1:
            _fail(flow, "结算后活动次数与本次挑战不一致，停止且不重发")
        after_inventory, _ = _inventory(current, flow)
        expected_inventory = before_inventory.copy()
        expected_inventory.update(attempt_gains)
        if after_inventory != expected_inventory:
            _fail(flow, "活动入包与本次拾取奖励不一致，停止且不重发")
        before_inventory = after_inventory
        counts, used = after_counts, sum(after_counts.values())
        completed += 1
        total_gained.update(attempt_gains)
        if attempt_gains:
            print("[GM切磋·%s] 第%d场，拾取并核对%s，今日共享%d/%d" % (
                chosen["name"], completed, format_items("item", attempt_gains), used, maximum))
        else:
            print("[GM切磋·%s] 第%d场未出现可拾取活动物品，已核对免费次数%d/%d" % (
                chosen["name"], completed, used, maximum))
        if used < maximum and attempt + 1 < rounds:
            sleep(ROUND_DELAY)
    print("[GM切磋] 结束：完成%d场，今日共享%d/%d；保留全部活动奖励，未拾取经验，未购买次数" % (
        completed, used, maximum))
    return {"completed": completed, "gained": dict(sorted(total_gained.items()))}
