"""当期镜像首领：只用当期免费次数，逐件核对活动掉落与双栏入包。"""
from lanyue_reward_names import format_items
from collections import Counter
import json
import random
import time


MODES = ("normal", "hard")
SLEEP = 1.2
# 只登记玩法结构与掉落规则已核对的当期双难度活动副本；活动编号和名称
# 每次更新由官方 Activity/Dungeon/DropSvr/Prop 表重新核对，不写死活动 ID。
BOSSES = {
    "xbailong": {"key": "RUN_ACT_XBAILONG", "mids": (500128, 500129), "title": "邪·白龙"},
    "xbajie": {"key": "RUN_ACT_XBAJIE", "mids": (500123, 500124), "title": "邪·八戒"},
    "xtang": {"key": "RUN_ACT_XTANG", "mids": (500116, 500117), "title": "邪·唐僧"},
    "xlong": {"key": "RUN_ACT_XLONG", "mids": (500118, 500119), "title": "邪·龙女"},
    "xwukong": {"key": "RUN_ACT_XWUKONG", "mids": (500114, 500115), "title": "邪·悟空"},
    "xyaoyao": {"key": "RUN_ACT_XYAOYAO", "mids": (500137, 500138), "title": "邪·瑶瑶"},
    "xyangjian": {"key": "RUN_ACT_XYANGJIAN", "mids": (500121, 500122), "title": "邪·二郎神"},
    "xshaseng": {"key": "RUN_ACT_XSHASENG", "mids": (500125, 500126), "title": "邪·沙僧"},
    "dragon": {"key": "RUN_ACT_DRAGON", "mids": (500107, 500108), "title": "魔龙"},
    "fightgm": {"key": "RUN_ACT_FIGHT_GM", "mids": (500112, 500113), "title": "挑战GM"},
    "christmas": {"key": "RUN_ACT_CHRISTMAS", "mids": (500101, 500130), "title": "圣诞魔人"},
}

# Each selected boss retains its own pacing when one plan selects several.
KINDS = {boss: {"pickup_wait": SLEEP, "round_wait": SLEEP} for boss in BOSSES}


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[镜像首领] " + message)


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
    import game_version
    out = []
    for name in ("ActivityCommon", "Activity", "Dungeon", "DropSvr", "Prop"):
        try:
            value = json.loads(game_version.config_table_path(name).read_text(encoding="utf-8-sig"))
        except Exception:
            _fail(None, "官方镜像首领配置不可读取，停止")
        if not isinstance(value, dict) or not value:
            _fail(None, "官方镜像首领配置为空或格式异常，停止")
        out.append(value)
    return tuple(out)


def _ids(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing " + label)
    result = [int(part.strip()) for part in value.split(";") if part.strip()]
    if not result or any(number <= 0 for number in result):
        raise ValueError("invalid " + label)
    return result


def _policy_from_tables(common, activities, dungeons, drops, props):
    try:
        common = common["1"]
        result = {}
        for code, spec in BOSSES.items():
            mids = list(spec.get("mids", ()))
            if len(mids) != 2 or len(set(mids)) != 2:
                raise ValueError("invalid stages")
            rows = []
            for mid in mids:
                row = dungeons[str(mid)]
                if row.get("id") != mid:
                    raise ValueError
                rows.append(row)
            activity_ids = {row.get("activityId") for row in rows}
            if len(activity_ids) != 1:
                raise ValueError
            activity_id = activity_ids.pop()
            if type(activity_id) is not int or activity_id <= 0:
                raise ValueError
            config = activities[str(activity_id)]
            if config.get("id") != activity_id:
                raise ValueError
            if _ids(config.get("dungeonId"), "活动关卡列表") != mids:
                raise ValueError
            stages = {}
            maxima = set()
            for mode, mid, row in zip(MODES, mids, rows):
                maximum = row.get("dailyCountMax")
                name = row.get("name")
                if (row.get("id") != mid or row.get("activityId") != activity_id
                        or type(maximum) is not int or maximum <= 0
                        or not isinstance(name, str) or not name.strip()):
                    raise ValueError
                maxima.add(maximum)
                raw_groups = row["dropId"]
                if not isinstance(raw_groups, str):
                    raise ValueError
                drop_ids = []
                for group in raw_groups.split(";"):
                    for part in (token.strip() for token in group.split(",")):
                        if not part or part == "-1":
                            continue
                        if not part.isdigit() or int(part) <= 0:
                            raise ValueError
                        drop_ids.append(int(part))
                if not drop_ids:
                    raise ValueError
                allowed = {}
                for drop_id in drop_ids:
                    drop = drops[str(drop_id)]
                    if drop.get("id") != drop_id or drop.get("type") != 1:
                        raise ValueError
                    given = []
                    raw_items = drop["itemId"]
                    if not isinstance(raw_items, str):
                        raise ValueError
                    for token in (part.strip() for part in raw_items.split(";")):
                        if token == "-1":
                            continue
                        if not token.isdigit() or int(token) <= 0:
                            raise ValueError
                        given.append(token)
                    if not given:
                        raise ValueError
                    for pid in given:
                        prop = props[pid]
                        if prop.get("id") != int(pid) or prop.get("type") != "item":
                            raise ValueError
                        kind = prop.get("isConsume")
                        if type(kind) is not int or kind not in (0, 1):
                            raise ValueError
                        if pid in allowed and allowed[pid] != kind:
                            raise ValueError
                        allowed[pid] = kind
                stages[mode] = {"mid": mid, "name": name, "rewards": frozenset(allowed), "classes": allowed}
            if len(maxima) != 1:
                raise ValueError
            result[code] = {
                "key": spec["key"], "activity_id": activity_id, "activity_config_id": activity_id,
                "title": spec["title"], "daily_max": maxima.pop(), "stages": stages,
            }
        return result
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认当期双难度活动的映射、关卡、掉落或每日次数，停止")


def _policy():
    return _policy_from_tables(*_tables())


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
        _fail(flow, "服务器活动次数超过官方每日上限，停止")
    return result, reset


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


def _room_shortages(stage, inventory, free):
    missing = Counter(stage["classes"][pid] for pid in stage["rewards"] if inventory[pid] == 0)
    return tuple((kind, missing[kind], free[kind]) for kind in (0, 1) if missing[kind] > free[kind])


def _has_room(stage, inventory, free):
    return not _room_shortages(stage, inventory, free)


def _room_reason(stage, inventory, free):
    names = {0: "普通物品", 1: "消耗品"}
    return "背包空间不足：" + "；".join("%s栏需预留%d格，现余%d格" % (names[kind], need, slots)
                                          for kind, need, slots in _room_shortages(stage, inventory, free))


def _gain(drop, flow=None):
    count = drop.get("count")
    if count is None:
        return 1
    if type(count) is not int or count <= 0:
        _fail(flow, "掉落数量格式异常，停止")
    return count


def _picks(drops, stage, flow):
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
        if kind != "item" or str(drop.get("subType")) not in stage["rewards"]:
            _fail(flow, "出现未识别的掉落，停止且不拾取")
        position = drop.get("dropIndex", ordinal)
        if type(position) is not int or position < 0:
            _fail(flow, "掉落索引格式异常，停止")
        result.append((position, str(drop["subType"]), _gain(drop, flow)))
    return result


def _gains(flow, reply, stage, picked):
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
        if pid not in stage["rewards"] or type(count) is not int or count <= 0:
            _fail(flow, "拾取回包物品或数量异常，停止")
        gained[pid] += count
    if picked and not gained:
        _fail(flow, "拾取未返回物品奖励，停止")
    return gained


def run(flow, info, record_index, boss, difficulty, rounds=1, *, sleep=time.sleep, policy=None):
    if type(rounds) is not int or not 1 <= rounds <= 2147483647:
        raise ValueError("镜像首领：挑战次数须为正整数")
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("镜像首领：存档槽位无效")
    if boss not in BOSSES:
        raise ValueError("镜像首领：所选首领不在已核对的活动列表中")
    if difficulty not in MODES:
        raise ValueError("镜像首领：难度只能是普通或噩梦")
    if not isinstance(info, dict):
        raise ValueError("镜像首领：存档资料无效")
    policies = policy or _policy()
    try:
        chosen_policy = policies[boss]
        target_key = BOSSES[boss]["key"]
        title = chosen_policy.get("title", BOSSES[boss]["title"])
        chosen = chosen_policy["stages"][difficulty]
    except (KeyError, TypeError):
        raise ValueError("镜像首领：所选首领或难度不在本期配置")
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

    require_open(target_key)
    current = refresh()
    counts, reset_marker = _counts(current, chosen_policy, flow)
    used = sum(counts.values())
    maximum = chosen_policy["daily_max"]
    if used >= maximum:
        import game_version
        game_version.quota_notice(target_key,1,info=current)
        print("[%s] 今日共享免费次数已用%d/%d，跳过" % (title, used, maximum))
        return {"completed": 0, "gained": {}}
    before_inventory, free_slots = _inventory(current, flow)
    if not _has_room(chosen, before_inventory, free_slots):
        print("[%s] %s；未发送开局请求，请清理对应栏后单独执行，不自动出售" % (title, _room_reason(chosen, before_inventory, free_slots)))
        return {"completed": 0, "gained": {}}
    baseline_wallet = _wallet(flow)
    total_gained = Counter()
    completed = 0
    attempts = min(rounds, maximum - used)
    for attempt in range(attempts):
        if used >= maximum:
            break
        if not _has_room(chosen, before_inventory, free_slots):
            print("[%s] %s；保留剩余免费次数，不自动出售" % (title, _room_reason(chosen, before_inventory, free_slots)))
            break
        require_open(target_key)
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
        picks = _picks(created.get("drops"), chosen, flow)
        attempt_gains = Counter()
        for number, (position, pid, count) in enumerate(picks):
            salt = random.randint(1, 10000)
            picked = _read(flow, "scene.copyHandler.syncDropInfo", {
                "index": (position + salt) ^ xor, "key": salt ^ rnd},
                "活动物品领取未成功或回包异常，停止且不重发")
            _no_consume(flow, picked, "拾取")
            _same_wallet(flow, baseline_wallet, "拾取")
            attempt_gains.update(_gains(flow, picked, chosen, picks))
            if number + 1 < len(picks):
                sleep(KINDS[boss]['pickup_wait'])
        finished = _read(flow, "scene.copyHandler.finishSingleCopy",
                         {"win": 1, "rnd": xor, "star": 3},
                         "结算未成功或回包异常，停止且不重发")
        _no_consume(flow, finished, "结算")
        _same_wallet(flow, baseline_wallet, "结算")
        current = refresh()
        after_counts, after_reset = _counts(current, chosen_policy, flow)
        if after_reset != reset_marker:
            _fail(flow, "结算跨过每日重置，停止且不重发")
        expected_counts = dict(counts)
        expected_counts[difficulty] += 1
        if after_counts != expected_counts or sum(after_counts.values()) != used + 1:
            _fail(flow, "结算后活动次数与本次挑战不一致，停止且不重发")
        after_inventory, free_slots = _inventory(current, flow)
        expected_inventory = before_inventory.copy()
        expected_inventory.update(attempt_gains)
        if after_inventory != expected_inventory:
            _fail(flow, "活动入包与本次拾取奖励不一致，停止且不重发")
        before_inventory = after_inventory
        counts, used = after_counts, sum(after_counts.values())
        completed += 1
        total_gained.update(attempt_gains)
        if attempt_gains:
            print("[%s·%s] 第%d场，拾取并核对%s，今日共享%d/%d" % (
                title, chosen["name"], completed,
                format_items("item", attempt_gains), used, maximum))
        else:
            print("[%s·%s] 第%d场未出现可拾取活动物品，已核对免费次数%d/%d" % (
                title, chosen["name"], completed, used, maximum))
        if used < maximum and attempt + 1 < attempts:
            sleep(KINDS[boss]['round_wait'])
    print("[%s] 结束：完成%d场，今日共享%d/%d；保留全部活动掉落，未拾取经验，未购买次数" % (
        title, completed, used, maximum))
    return {"completed": completed, "gained": dict(sorted(total_gained.items()))}
