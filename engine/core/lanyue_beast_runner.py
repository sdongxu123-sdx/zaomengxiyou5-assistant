"""凶兽入侵：只用免费普通主线寻找活动怪，仅拾取本期凶兽宝箱。

不开启宝箱、不拾取普通掉落、不花点券。每次结算后重新读档核对活动计数，
计数不符、额外消耗或回包异常就停止，不重试、不补发失败结算。
"""
from lanyue_reward_names import reward_name
import json
import math
import random
import time


MAX_ATTEMPTS = 2_147_483_647
# 最新参考在拾取后等待 5 秒再结算（实测口径：过早已结算可能不推进活动计数）。
# 这只是等待策略，不把服务器计数当成已确认，仍逐场 enter 回读。
PICKUP_WAIT = 5
ROUND_DELAY = 1.2
COUNT_FIELD = "dungeonActivityCnt"


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[凶兽入侵] " + message)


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


def _wallet(flow):
    user = _read(flow, "connector.roleHandler.getUserInfo", {},
                 "无法核对点券和元宝，停止").get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    out = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        out[name] = value
    return out


def _same_wallet(flow, baseline, when):
    if _wallet(flow) != baseline:
        _fail(flow, "点券或元宝在%s后变化，停止后续请求" % when)


def _tables():
    from game_version import config_table_path
    out = []
    for name in ("Common", "DungeonActivity", "Dungeon", "Drop"):
        try:
            value = json.loads(config_table_path(name).read_text(encoding="utf-8-sig"))
        except Exception:
            _fail(None, "官方凶兽入侵配置不可读取，未执行")
        if not isinstance(value, dict) or not value:
            _fail(None, "官方凶兽入侵配置为空，未执行")
        out.append(value)
    return out


def _policy_from_tables(common, monsters, dungeons, drops):
    """按当前官方表求本期候选关、出现率、掉率与每日上限。"""
    base = common.get("1")
    if not isinstance(base, dict):
        _fail(None, "活动公共配置缺失，未执行")
    maximum = base.get("dungeonActivityMax")
    raw_ids = base.get("dungeonActivityMonsterIDs")
    if type(maximum) is not int or maximum <= 0 or not isinstance(raw_ids, str):
        _fail(None, "活动每日上限或怪物号段无效，未执行")
    monster_ids = {x.strip() for x in raw_ids.split(";") if x.strip()}
    if not monster_ids:
        _fail(None, "活动怪物号段为空，未执行")
    from game_version import config_table_path
    table_path = config_table_path("Activity")
    try:
        activity_table = json.loads(table_path.read_text(encoding="utf-8-sig"))
        monkey = json.loads(config_table_path("ActivityCommon").read_text(encoding="utf-8-sig"))["1"]
        activity_id = monkey["xiongShouId"]
        reward = str(activity_table[str(activity_id)]["itemId"])
    except Exception:
        _fail(None, "本期凶兽活动或奖励配置不可读取，未执行")
    if type(activity_id) is not int or activity_id <= 0 or not reward.isdigit():
        _fail(None, "本期凶兽活动或奖励配置无效，未执行")
    stages = []
    for key, row in monsters.items():
        if not isinstance(row, dict) or row.get("isDungeonActivity") != 1:
            continue
        try:
            mid = int(key)
            chance = float(row["dungeonActivityChance"])
            probability = float(row["probability"])
            monster = str(row["monsterID"])
            drop_row = drops.get(str(row["dropId"]))
            dungeon = dungeons.get(str(mid))
        except (KeyError, TypeError, ValueError):
            _fail(None, "活动怪物配置字段无效，未执行")
        if dungeon is None or not isinstance(dungeon, dict):
            continue
        if dungeon.get("difficult") != 0 or monster not in monster_ids:
            continue
        if (not math.isfinite(chance) or not math.isfinite(probability)
                or not 0 <= chance <= 1 or not 0 <= probability <= 1):
            _fail(None, "活动怪物出现率或掉率无效，未执行")
        # 官方表保留后续章节的号段占位行（出现率为0）；它们不是本期候选，
        # 类似旧参考的 chance/probability>0 过滤，但结构错误仍会中止。
        if chance == 0 or probability == 0:
            continue
        if not isinstance(drop_row, dict) or str(drop_row.get("itemId")) != reward:
            _fail(None, "活动怪掉落与本期的凶兽宝箱不对应，未执行")
        name = dungeon.get("name")
        if type(name) is not str or not name:
            _fail(None, "活动主关卡名称缺失，未执行")
        parts = str(dungeon.get("monsterNum") or "").replace(" ", "").split(";")
        if not parts or not all(part.isdigit() for part in parts) or not sum(int(p) for p in parts) > 0:
            _fail(None, "活动主线怪物总数配置无效，未执行")
        stages.append({"mid": mid, "name": name, "chance": chance,
                       "probability": probability, "monster": monster,
                       "monster_total": sum(int(p) for p in parts),
                       "magic_disabled": bool(int(dungeon.get("closeMagicWeapon") or 0))})
    if not stages or len({row["mid"] for row in stages}) != len(stages):
        _fail(None, "本期活动主关卡配置为空或重复，未执行")
    stages.sort(key=lambda row: row["mid"])
    return {"daily_max": maximum, "reward": reward, "activity_id": activity_id,
            "stages": tuple(stages)}


def _policy():
    return _policy_from_tables(*_tables())


def _count(flow, info):
    daily = info.get("everyDaySetting") if isinstance(info, dict) else None
    if not isinstance(daily, dict):
        _fail(flow, "今日活动计数所在字段缺失，停止")
    if COUNT_FIELD not in daily:
        return 0
    value = daily[COUNT_FIELD]
    if type(value) is not int or value < 0:
        _fail(flow, "今日活动计数格式异常，停止")
    return value


def _passed(info, mid):
    dungeons = info.get("dungeon") if isinstance(info, dict) else None
    rec = dungeons.get(str(mid)) if isinstance(dungeons, dict) else None
    if rec is None:
        return False
    if not isinstance(rec, dict):
        _fail(None, "主线通关记录格式异常，停止")
    passed = rec.get("passNum", 0)
    if type(passed) is not int or passed < 0:
        _fail(None, "主线通关次数格式异常，停止")
    return passed > 0


def _choose_stage(info, selected, stages):
    """显式选择只检查是否已通关；自动按当前配置的每场期望出现率择优。"""
    if selected:
        return next((row for row in stages if row["mid"] == selected), None)
    eligible = [row for row in stages if _passed(info, row["mid"])]
    if not eligible:
        return None
    return max(eligible, key=lambda row: (row["chance"] * row["probability"], row["mid"]))


def _gain(drop):
    if drop.get("count") is None:
        return 1
    value = drop.get("count")
    if type(value) is not int or value <= 0:
        _fail(None, "凶兽宝箱掉落数量格式异常，停止")
    return value


def _settlement(stage, drops, xor):
    """按当前官方怪数与本次掉落实例生成结算统计，不再一律上报零战斗数据。"""
    instances = {
        (str(drop.get("monsterId")), drop.get("index"))
        for drop in drops
        if drop.get("monsterId") not in (None, "", 0, "0")
    }
    kills = max(stage["monster_total"], len(instances))
    return {
        "win": 1, "rnd": xor, "star": 3, "starInfo": 7,
        "maxCombo": int(random.triangular(50, 250, 120)),
        "killMonsterCnt": kills,
        "useMagicWeaponCnt": 0 if stage["magic_disabled"] else random.choice((2, 2, 3, 3, 4)),
        "useBossCardCnt": 0,
    }


def _no_consume(flow, reply):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, "领取回包消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, "领取回包消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "领取回包消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, "拾取出现或疑似出现消耗，停止后续请求")


def run(flow, info, record_index, stage, attempts, *, sleep=time.sleep, policy=None):
    """最多尝试指定场数；只把实际拾取并回读确认的宝箱计入完成数。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("凶兽入侵：存档槽位无效")
    if type(stage) is not int:
        raise ValueError("凶兽入侵：关卡参数无效")
    if type(attempts) is not int or not 1 <= attempts <= MAX_ATTEMPTS:
        raise ValueError("凶兽入侵：计划场数须为正整数")
    if not isinstance(info, dict):
        raise ValueError("凶兽入侵：存档资料无效")
    policy = policy or _policy()
    stages = policy["stages"]
    if stage and stage not in {row["mid"] for row in stages}:
        raise ValueError("凶兽入侵：所选关卡不在本期候选列表")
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

    require_open("RUN_BEAST_INVASION")
    current = refresh()
    chosen = _choose_stage(current, stage, stages)
    if chosen is None:
        print("[凶兽入侵] 没有符合条件的已通关候选关，跳过，不发送开局请求")
        return 0
    if stage and not _passed(current, stage):
        print("[凶兽入侵] 所选主线关尚未通关，跳过，不发送开局请求")
        return 0
    maximum = policy["daily_max"]
    used = _count(flow, current)
    if used >= maximum:
        print("[凶兽入侵] 今日已夺回%d/%d，已达每日上限，跳过" % (used, maximum))
        return 0
    baseline = _wallet(flow)
    completed = 0
    picks = 0
    for index in range(attempts):
        if used >= maximum:
            break
        tag = "凶兽入侵·%s" % chosen["name"]
        rnd = random.randint(0, 9999)
        created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                        {"mid": chosen["mid"], "rnd": rnd}, "开局未成功或回包异常，停止且不重试")
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int:
            _fail(flow, "开局回包缺少有效随机数，停止且不结算")
        xor = server_rnd ^ rnd
        _same_wallet(flow, baseline, "开局")
        drops = created.get("drops")
        drops = [] if drops is None else drops
        if not isinstance(drops, list):
            _fail(flow, "场景掉落列表格式异常，停止")
        hit = 0
        for ordinal, drop in enumerate(drops):
            if not isinstance(drop, dict):
                _fail(flow, "场景掉落项格式异常，停止")
            if drop.get("type") != "item" or str(drop.get("subType")) != policy["reward"]:
                continue
            gain = _gain(drop)
            salt = random.randint(1, 10000)
            position = drop.get("dropIndex", ordinal)
            if type(position) is not int or position < 0:
                _fail(flow, "掉落索引格式异常，停止")
            picked = flow.request("scene.copyHandler.syncDropInfo", {
                "index": (position + salt) ^ xor, "key": salt ^ rnd})
            if not isinstance(picked, dict):
                _fail(flow, "凶兽宝箱领取回包格式异常，停止且不重发")
            if not _ok(picked):
                _fail(flow, "凶兽宝箱领取未成功，停止且不重发")
            _no_consume(flow, picked)
            _same_wallet(flow, baseline, "宝箱拾取")
            hit += gain
        sleep(PICKUP_WAIT)
        finished = flow.request("scene.copyHandler.finishSingleCopy",
                                _settlement(chosen, drops, xor))
        if not isinstance(finished, dict) or not _ok(finished):
            _fail(flow, "结算未成功或回包异常，停止且不重发")
        _same_wallet(flow, baseline, "结算")
        current = refresh()
        after = _count(flow, current)
        if after != used + hit:
            _fail(flow, "结算后活动计数与已拾取宝箱不一致（%d→%d，拾取%d），停止且不重发"
                  % (used, after, hit))
        completed += 1
        picks += hit
        used = after
        if hit:
            print("[%s] 第%d场拾取并核对%s×%d，今日%d/%d"
                  % (tag, completed, reward_name("item", policy["reward"]), hit, used, maximum))
        else:
            print("[%s] 第%d场未出现本期活动宝箱，已核对计数不变（%d/%d）"
                  % (tag, completed, used, maximum))
        if used < maximum and index + 1 < attempts:
            sleep(ROUND_DELAY)
    print("[凶兽入侵] 结束：尝试%d场，拾取并核对%s×%d，今日%d/%d；未拾取普通掉落、未开箱、未购买"
          % (completed, reward_name("item", policy["reward"]), picks, used, maximum))
    return picks
