"""天树王每日免费手打：只拾取物品，逐场核对免费计数、钱包与实际入包。"""
from lanyue_reward_names import format_items
from collections import Counter
import json
import random
import time


ENTRIES = (700101, 700201, 700301)
BOSSES = {700101: 700102, 700201: 700202, 700301: 700302}
MAX_ROUNDS = 2
SLEEP = 1.2
PICKUP_DELAY = SLEEP
ROUND_DELAY = SLEEP
# 场景的非物品资源由官方掉落表建立白名单，绝不拾取。


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[天树王] " + message)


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
    from game_version import latest_config_folder
    root = latest_config_folder()
    def load(name):
        return json.loads((root / name).read_text(encoding="utf-8-sig"))
    return load("Dungeon.json"), load("Drop.json"), load("Prop.json")


def _policy_from_tables(dungeons, drops, props):
    """从官方配置确认三组入口/首领关系及可入包物品白名单。"""
    try:
        stages = []
        for entry in ENTRIES:
            boss = BOSSES[entry]
            er, br = dungeons[str(entry)], dungeons[str(boss)]
            if (er.get("id") != entry or br.get("id") != boss
                    or not str(er.get("name") or "").strip()
                    or not str(br.get("name") or "").strip()
                    or er.get("difficult") != 3 or br.get("difficult") != 3
                    or er.get("teamMaxNum") != 1 or br.get("teamMaxNum") != 1
                    or er.get("dailyCountMax") != 2 or br.get("dailyCountMax") != -1
                    or er.get("fromId") != -1 or er.get("nextId") != -1
                    or br.get("fromId") != entry or br.get("finishBId") != entry
                    or br.get("replayBId") != entry
                    or er.get("consume_type") != "coin"
                    or er.get("consume_subType") != "ticket"
                    or type(er.get("consume_count")) is not int or er["consume_count"] <= 0
                    or br.get("consume_type") != "-1"
                    or br.get("consume_count") != -1):
                raise ValueError
            classes, scene_resources = {}, set()
            for token in (x.strip() for x in (str(er.get("dropId") or "") + ";" + str(br.get("dropId") or "")).split(";") if x.strip()):
                for did in (x.strip() for x in token.split(",")):
                    if did in ("", "-1"):
                        continue
                    if not did.isdigit():
                        raise ValueError
                    drop = drops[did]
                    if drop.get("id") != int(did) or drop.get("type") not in (0, 1):
                        raise ValueError
                    # ObjectType 声明角色经验及灵魂为 coin.exp / coin.spirit。
                    # 场景返回这些合法非物品资源时，应识别并跳过，绝不发送拾取。
                    for field in ("exp", "spirit"):
                        value = str(drop.get(field) or "0")
                        if value.isascii() and value.isdigit() and int(value) > 0:
                            scene_resources.add(("coin", field))
                            if field == "exp":
                                # 旧版开局回包也会仅返回 type=exp（没有 subType）。
                                scene_resources.update((("exp", None), ("exp", "exp")))
                    pet_exp = str(drop.get("petEXP") or "0")
                    if pet_exp.isascii() and pet_exp.isdigit() and int(pet_exp) > 0:
                        scene_resources.add(("petAttr", "petEXP"))
                    # 前两档的官方 featherId 是独立羽毛资源，并非背包物品。
                    for feather in str(drop.get("featherId") or "-1").split(";"):
                        feather = feather.strip()
                        if feather.isascii() and feather.isdigit() and int(feather) > 0:
                            scene_resources.add(("feather", feather))
                    raw = drop.get("itemId")
                    if not isinstance(raw, str):
                        raise ValueError
                    item_tokens = [x.strip() for x in raw.split(";") if x.strip() and x.strip() != "-1"]
                    # type=1 的掉落也可以只有经验、灵力等资源而 itemId=-1；
                    # 只有实际列出的物品才进入可拾取白名单。
                    for pid in item_tokens:
                        if not pid.isdigit() or int(pid) <= 0:
                            raise ValueError
                        prop = props[pid]
                        if prop.get("id") != int(pid) or prop.get("type") != "item":
                            raise ValueError
                        kind = prop.get("isConsume")
                        if type(kind) is not int or kind not in (0, 1):
                            raise ValueError
                        if pid in classes and classes[pid] != kind:
                            raise ValueError
                        classes[pid] = kind
            if not classes:
                raise ValueError
            stages.append({
                "mid": entry, "name": str(er["name"]), "boss_mid": boss,
                "boss_name": str(br["name"]), "rewards": frozenset(classes),
                "classes": classes, "scene_resources": frozenset(scene_resources),
            })
        return {"daily_max": MAX_ROUNDS, "stages": stages}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认天树王的入口、首领、每日次数或物品掉落，停止")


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
        _fail(flow, stage + "后点券或元宝发生变化，停止且不重发")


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
        _fail(flow, "每日次数或跨日资料缺失，停止")
    reset = settings.get("resetTime")
    if type(reset) is not int or reset <= 0:
        _fail(flow, "每日重置标记格式异常，停止")
    return dungeon, reset


def _counts(info, policy, flow=None):
    dungeon, reset = _settings(info, flow)
    result = {}
    for stage in policy["stages"]:
        mid = stage["mid"]
        record = dungeon.get(str(mid))
        if not isinstance(record, dict):
            _fail(flow, "每日入口记录缺失或格式异常，停止")
        used, passed = record.get("dailyCount"), record.get("passNum")
        if type(used) is not int or used < 0 or type(passed) is not int or passed < 0:
            _fail(flow, "每日入口次数或通关记录格式异常，停止")
        result[mid] = {"dailyCount": used, "passNum": passed}
    if sum(row["dailyCount"] for row in result.values()) > policy["daily_max"]:
        _fail(flow, "每日入口次数超过官方共享上限，停止")
    return result, reset


def _choose(stage, counts, policy, flow=None):
    if stage == "auto":
        for row in reversed(policy["stages"]):
            if counts[row["mid"]]["passNum"] > 0:
                return row
        return None
    mid = int(stage)
    row = next((x for x in policy["stages"] if x["mid"] == mid), None)
    if row is None:
        _fail(flow, "所选天树王关卡不在官方配置，停止")
    return row if counts[mid]["passNum"] > 0 else None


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
    totals, occupied = Counter(), Counter()
    for key, row in bag["item"].items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录格式异常，停止")
        pid = str(row.get("id", key))
        count = row.get("count")
        if not pid.isdigit() or type(count) is not int or count < 0:
            _fail(flow, "背包物品数量格式异常，停止")
        kind = row.get("isConsume")
        if type(kind) is not int or kind not in (0, 1):
            _fail(flow, "背包物品分类格式异常，停止")
        totals[pid] += count
        if count > 0:
            occupied[kind] += 1
    for kind in (0, 1):
        if occupied[kind] > maximum[kind]:
            _fail(flow, "背包占用超过容量，停止")
    return totals, {kind: maximum[kind] - occupied[kind] for kind in (0, 1)}


def _has_room(stage, inventory, free):
    missing = Counter(stage["classes"][pid] for pid in stage["rewards"] if inventory[pid] == 0)
    return all(missing[kind] <= free[kind] for kind in (0, 1))


def _gain(drop, flow=None):
    count = drop.get("count")
    if count is None:
        return 1
    if type(count) is not int or count <= 0:
        _fail(flow, "掉落数量格式异常，停止")
    return count


def _picks(drops, stage, flow, scene_mid=None):
    if drops is None:
        return []
    if not isinstance(drops, list):
        _fail(flow, "场景掉落列表格式异常，停止")
    result = []
    for ordinal, drop in enumerate(drops):
        if not isinstance(drop, dict):
            _fail(flow, "场景掉落项格式异常，停止")
        kind, subtype = drop.get("type"), drop.get("subType")
        # 不领取经验、灵魂或羽毛，只允许已证实的官方资源表示。
        # 非物品仍留在原始数组里，不能改变其他实际掉落的索引。
        if (isinstance(kind, str) and (subtype is None or type(subtype) in (str, int))
                and (kind, None if subtype is None else str(subtype)) in stage.get("scene_resources", ())):
            _gain(drop, flow)  # 不以资源回包放宽现有数量有效性和物品入包校验。
            continue
        if kind != "item" or str(subtype) not in stage["rewards"]:
            # 只显示必要的类型/编号，不倾倒服务器整个回包。
            label = lambda value: repr(value)[:48] if type(value) in (str, int) else "<格式异常>"
            _fail(flow, "出现未识别的场景掉落，停止且不拾取（关卡 %s，掉落序号 %d，类型 %s，子类型 %s）"
                  % (scene_mid if scene_mid is not None else stage["mid"], ordinal,
                     label(kind), label(subtype)))
        position = drop.get("dropIndex", ordinal)
        if type(position) is not int or position < 0:
            _fail(flow, "掉落索引格式异常，停止")
        result.append((position, str(drop["subType"]), _gain(drop, flow)))
    return result


def _sync_gains(flow, reply, stage, pid, expected):
    raw = reply.get("give")
    if not isinstance(raw, list):
        _fail(flow, "拾取回包奖励字段格式异常，停止")
    gained = Counter()
    for row in raw:
        if not isinstance(row, dict) or row.get("type") != "item":
            _fail(flow, "拾取回包出现未识别的奖励类型，停止")
        got = str(row.get("subType"))
        count = row.get("count")
        if got != pid or got not in stage["rewards"] or type(count) is not int or count <= 0:
            _fail(flow, "拾取回包物品或数量异常，停止")
        gained[got] += count
    if gained[pid] != expected or len(gained) != 1:
        _fail(flow, "拾取回包与场景列出的物品数量不一致，停止")
    return gained


def _finish_gains(flow, reply, stage):
    raw = reply.get("give")
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        _fail(flow, "结算奖励字段格式异常，停止")
    items, reported = Counter(), Counter()
    for row in raw:
        if not isinstance(row, dict):
            _fail(flow, "结算奖励项格式异常，停止")
        kind, subtype, count = row.get("type"), str(row.get("subType")), row.get("count")
        if type(count) is not int or count <= 0:
            _fail(flow, "结算奖励数量格式异常，停止")
        if kind == "item":
            if subtype not in stage["rewards"]:
                _fail(flow, "结算出现该关配置之外的物品，停止")
            items[subtype] += count
        elif ((kind == "coin" and subtype in ("exp", "spirit"))
              or (kind == "petAttr" and subtype == "petEXP")
              or kind in ("exp", "feather")):
            # 这些非物品资源由服务器直接记账，不混入背包物品增量；
            # 只逐条校验奖励类型和数量并原样报告，不宣称已核实资源余额。
            reported[kind + "." + subtype] += count
        else:
            _fail(flow, "结算出现未识别的奖励类型，停止")
    return items, reported


def run(flow, info, record_index, stage, rounds, *, sleep=time.sleep, policy=None):
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("天树王：存档槽位无效")
    if type(stage) is not str or stage not in ("auto",) + tuple(str(x) for x in ENTRIES):
        raise ValueError("天树王：关卡只能自动或选择已配置的三关")
    if type(rounds) is not int or not 1 <= rounds <= MAX_ROUNDS:
        raise ValueError("天树王：本次最多只能免费挑战1或2次")
    if not isinstance(info, dict):
        raise ValueError("天树王：存档资料无效")
    policy = policy or _policy()
    if (not isinstance(policy, dict) or policy.get("daily_max") != MAX_ROUNDS
            or not isinstance(policy.get("stages"), list)
            or [x.get("mid") for x in policy["stages"] if isinstance(x, dict)] != list(ENTRIES)):
        raise ValueError("天树王：官方配置策略无效")
    import teacher_trial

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

    def pickup(picks, xor, client_rnd, chosen, attempt_gains):
        for number, (position, pid, count) in enumerate(picks):
            salt = random.randint(1, 10000)
            picked = _read(flow, "scene.copyHandler.syncDropInfo", {
                "index": (position + salt) ^ xor, "key": salt ^ client_rnd},
                "物品拾取未成功或回包异常，停止且不重发")
            _no_consume(flow, picked, "拾取")
            _same_wallet(flow, baseline, "拾取")
            attempt_gains.update(_sync_gains(flow, picked, chosen, pid, count))
            if number + 1 < len(picks):
                sleep(PICKUP_DELAY)

    current = refresh()
    counts, reset_marker = _counts(current, policy, flow)
    used, maximum = sum(x["dailyCount"] for x in counts.values()), policy["daily_max"]
    if used >= maximum:
        print("[天树王] 今日共享免费次数已用%d/%d，跳过，不购买" % (used, maximum))
        return {"completed": 0, "gained": {}, "reported_resources": {}}
    baseline = _wallet(flow)
    total_gained, total_reported = Counter(), Counter()
    completed = 0
    for attempt in range(rounds):
        if used >= maximum:
            break
        chosen = _choose(stage, counts, policy, flow)
        if chosen is None:
            print("[天树王] 所选关卡尚无服务器通关记录，跳过，不发送开局请求")
            break
        before_inventory, free_slots = _inventory(current, flow)
        if not _has_room(chosen, before_inventory, free_slots):
            print("[天树王] 背包对应栏空位不足以保留该关全部可能物品，跳过，不拾取或出售")
            break
        _same_wallet(flow, baseline, "开局前")
        rnd = random.randint(0, 9999)
        created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                        {"mid": chosen["mid"], "rnd": rnd}, "入口开局未成功或回包异常，停止且不重试")
        _no_consume(flow, created, "入口开局")
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int or server_rnd < 0:
            _fail(flow, "入口开局回包随机数异常，停止且不结算")
        xor = server_rnd ^ rnd
        _same_wallet(flow, baseline, "入口开局")
        attempt_gains, attempt_reported = Counter(), Counter()
        pickup(_picks(created.get("drops"), chosen, flow, chosen["mid"]), xor, rnd, chosen, attempt_gains)

        brnd = random.randint(0, 9999)
        boss_created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                             {"mid": chosen["boss_mid"], "rnd": brnd}, "首领房开局未成功或回包异常，停止且不回退结算")
        _no_consume(flow, boss_created, "首领房开局")
        boss_rnd = boss_created.get("rnd")
        if type(boss_rnd) is not int or boss_rnd < 0:
            _fail(flow, "首领房开局回包随机数异常，停止且不结算")
        boss_xor = boss_rnd ^ brnd
        _same_wallet(flow, baseline, "首领房开局")
        pickup(_picks(boss_created.get("drops"), chosen, flow, chosen["boss_mid"]), boss_xor, brnd, chosen, attempt_gains)

        finished = _read(flow, "scene.copyHandler.finishSingleCopy",
                         {"win": 1, "rnd": boss_xor, "star": 3}, "首领房结算未成功或回包异常，停止且不重发")
        _no_consume(flow, finished, "首领房结算")
        _same_wallet(flow, baseline, "首领房结算")
        final_gains, final_reported = _finish_gains(flow, finished, chosen)
        attempt_gains.update(final_gains)
        attempt_reported.update(final_reported)
        current = refresh()
        after_counts, after_reset = _counts(current, policy, flow)
        if after_reset != reset_marker:
            _fail(flow, "结算跨过每日重置，停止且不重发")
        expected_counts = {mid: dict(row) for mid, row in counts.items()}
        expected_counts[chosen["mid"]]["dailyCount"] += 1
        if after_counts != expected_counts or sum(x["dailyCount"] for x in after_counts.values()) != used + 1:
            _fail(flow, "结算后入口每日次数与所选免费场次不一致，停止且不重发")
        after_inventory, _ = _inventory(current, flow)
        expected_inventory = before_inventory.copy()
        expected_inventory.update(attempt_gains)
        if after_inventory != expected_inventory:
            _fail(flow, "物品实际入包与逐件拾取及结算回包不一致，停止且不重发")
        if _wallet(flow) != baseline:
            _fail(flow, "结算回读后点券或元宝发生变化，停止且不重发")
        counts, used = after_counts, sum(x["dailyCount"] for x in after_counts.values())
        completed += 1
        total_gained.update(attempt_gains)
        total_reported.update(attempt_reported)
        if attempt_gains:
            detail = format_items("item", attempt_gains)
            print("[天树王·%s] 第%d场，核对物品入包：%s；今日共享%d/%d" % (chosen["name"], completed, detail, used, maximum))
        else:
            print("[天树王·%s] 第%d场无物品入包，已核对免费次数%d/%d" % (chosen["name"], completed, used, maximum))
        if used < maximum and attempt + 1 < rounds:
            sleep(ROUND_DELAY)
    print("[天树王] 结束：完成%d场，今日共享%d/%d；未拾取非物品掉落，未购买次数，未自动出售" % (
        completed, used, maximum))
    return {"completed": completed, "gained": dict(sorted(total_gained.items())),
            "reported_resources": dict(sorted(total_reported.items()))}
