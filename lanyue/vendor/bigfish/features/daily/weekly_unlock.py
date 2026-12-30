# -*- coding: utf-8 -*-
"""周常副本解锁条件：只用存档 info 做本地判断，不发请求。

口径来自 4.77 客户端与配置表：
  蛮荒      通关主线 48「东极妙严宫」；关卡 1400101–1400113 逐关 prevId；powerMin2 53万–189万
  十绝阵    通关主线 42「瑞光圣泉」；Dungeon.powerMin2 = 48万
  镇妖塔    通关主线 36「紫微宫」；DemonTowerChallenge.needPower 20万–77万，客户端按严格大于判断
  星斗幻境  通关主线 24「神霄府」；MazeDeploy.roleLevel 只锁属性，不锁进入
  噩梦天树王 通关 700301「天树王·金翅大鹏雕」；Dungeon.powerMin2 = 50万

战力口径与客户端 FightPowerManager.currentFightPrower 一致：出战角色。
clientStore[<存档_id>-setNotJoin].pNum == 1 表示副角色出战，否则主角色出战。
服务端是否还有额外校验未确认（例如队伍人数、活动时间）。
"""
TOWER_MAX_GROUP = 16
TOWER_NEED_POWER = {
    1: 200000, 2: 210000, 3: 220000, 4: 231000, 5: 242000, 6: 283000,
    7: 324000, 8: 349500, 9: 375000, 10: 402000, 11: 429000, 12: 458000,
    13: 487000, 14: 553500, 15: 620000, 16: 770000,
}
MANHUANG_STAGES = (
    (1400101, "九江穴", 48, 530000),
    (1400102, "瑶碧山", 1400101, 570000),
    (1400103, "太山", 1400102, 610000),
    (1400104, "鹿吴之山", 1400103, 650000),
    (1400105, "谯明之河", 1400104, 730000),
    (1400106, "小次之山", 1400105, 780000),
    (1400107, "极渊", 1400106, 860000),
    (1400108, "北极柜山", 1400107, 910000),
    (1400109, "荒域", 1400108, 1000000),
    (1400110, "圭阝山", 1400109, 1210000),
    (1400111, "钩吾山谷", 1400110, 1540000),
    (1400112, "洪蒙金山", 1400111, 1710000),
    (1400113, "北冥", 1400112, 1890000),
)
MANHUANG_BY_MID = {row[0]: row for row in MANHUANG_STAGES}
STORY_NAMES = {24: "神霄府", 36: "紫微宫", 42: "瑞光圣泉", 48: "东极妙严宫",
               700301: "天树王·金翅大鹏雕"}
HALO_STORY_ID = 42
HALO_NEED_POWER = 480000
DEMON_TOWER_STORY_ID = 36
STAR_MAZE_STORY_ID = 24
NIGHTMARE_STORY_ID = 700301
NIGHTMARE_NEED_POWER = 500000


def _int(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def format_power(value):
    """战力按万显示，和游戏内一致；读不到返回「未知」。"""
    if value is None:
        return "未知"
    if value >= 100000000:
        return "%.1f亿" % (value / 100000000.0)
    if value >= 10000:
        text = "%.1f万" % (value / 10000.0)
        return text[:-3] + "万" if text.endswith(".0万") else text
    return str(value)


def active_char(info):
    """客户端 getIsJoin: clientStore[<记录id>-setNotJoin].pNum == 1 时副角色出战。"""
    info = info if isinstance(info, dict) else {}
    p2 = info.get("p2")
    if not isinstance(p2, dict) or not p2:
        return 1
    store = info.get("clientStore")
    rid = info.get("_id")
    pnum = 0
    if isinstance(store, dict) and rid is not None:
        saved = store.get("%s-setNotJoin" % rid)
        if isinstance(saved, dict):
            pnum = _int(saved.get("pNum")) or 0
    return 2 if pnum == 1 else 1


def char_powers(info):
    """主/副角色战力与出战角色。p1 用 info.power（客户端 p1CurrentFight），缺了退回 fightPower。"""
    info = info if isinstance(info, dict) else {}
    p1 = info.get("p1") if isinstance(info.get("p1"), dict) else {}
    p2 = info.get("p2") if isinstance(info.get("p2"), dict) else {}
    p1_power = _int(info.get("power"))
    if p1_power is None:
        p1_power = _int(p1.get("fightPower"))
    p2_power = _int(p2.get("fightPower")) if p2 else None
    active = active_char(info)
    return {
        "p1Power": p1_power,
        "p2Power": p2_power,
        "p1Level": _int(p1.get("level")),
        "p2Level": _int(p2.get("level")),
        "active": active,
        "activePower": p2_power if active == 2 else p1_power,
        "pMode": _int(info.get("pMode")),
    }


def active_power(info):
    return char_powers(info)["activePower"]


def pass_num(info, mid):
    """存档 dungeon[mid].passNum。

    dungeon 整体读不到返回 None；dungeon 存在但该关没有记录时按 0：
    客户端 getRecordById 对没打过的关卡返回 null，解锁判定即「未通关」。
    """
    info = info if isinstance(info, dict) else {}
    dungeon = info.get("dungeon")
    if not isinstance(dungeon, dict):
        return None
    record = dungeon.get(str(mid))
    if not isinstance(record, dict):
        return 0
    value = _int(record.get("passNum"))
    return 0 if value is None else value


def _unknown(reason):
    return {"state": "unknown", "reason": reason, "needPower": None,
            "power": None, "shortfall": None}


def _power_fail(power, need, strict=False):
    shortfall = max(0, need - power + (1 if strict else 0))
    detail = "战力不足：需%s %s，当前 %s，差 %s" % (
        "高于" if strict else "至少", format_power(need), format_power(power),
        format_power(shortfall))
    return {"state": "locked", "reason": detail, "needPower": need,
            "power": power, "shortfall": shortfall}


def _story_fail(story_id, label="主线"):
    return {"state": "locked",
            "reason": "未通关%s %d「%s」" % (label, story_id,
                                            STORY_NAMES.get(story_id, story_id)),
            "needPower": None, "power": None, "shortfall": None}


def _story_check(info, story_id, power, need, label="主线", strict=False):
    passed = pass_num(info, story_id)
    if passed is None or power is None:
        return _unknown("存档缺少 dungeon 数据或战力字段，无法确认是否解锁。")
    if passed <= 0:
        return _story_fail(story_id, label)
    if power < need or (strict and power == need):
        return _power_fail(power, need, strict)
    return {"state": "open", "reason": "", "needPower": need, "power": power,
            "shortfall": 0}


def manhuang_unlock(info):
    """蛮荒整体能否进入：通关 48 且战力够第一关。"""
    return _story_check(info, 48, active_power(info), MANHUANG_STAGES[0][3])


def manhuang_stage(mid):
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        return None
    if 1410000 < mid < 1420000:
        mid -= 10000
    return MANHUANG_BY_MID.get(mid)


def manhuang_stage_unlock(info, mid):
    """指定关卡（1400xxx 或单人版 1410xxx）的前置通关与战力。"""
    row = manhuang_stage(mid)
    if row is None:
        return _unknown("配置表里没有这个蛮荒关卡。")
    _, name, prev_id, need = row
    power = active_power(info)
    prev_passed = pass_num(info, prev_id)
    if prev_passed is None or power is None:
        return _unknown("存档缺少 dungeon 数据或战力字段，无法确认是否解锁。")
    if prev_passed <= 0:
        return {
            "state": "locked",
            "reason": "前置关卡「%s」未通关" % STORY_NAMES.get(
                prev_id, MANHUANG_BY_MID.get(prev_id, (0, str(prev_id)))[1]),
            "needPower": need, "power": power, "shortfall": None,
        }
    if power < need:
        return _power_fail(power, need)
    return {"state": "open", "reason": "", "needPower": need, "power": power,
            "shortfall": 0}


def manhuang_auto_mid(info):
    """自动模式只回放已通关关卡，取战力够的最高一关；没有可行关卡返回 None。"""
    power = active_power(info)
    if power is None:
        return None
    feasible = [row[0] for row in MANHUANG_STAGES
                if (pass_num(info, row[0]) or 0) > 0 and power >= row[3]]
    return max(feasible) if feasible else None


def halo_unlock(info):
    return _story_check(info, HALO_STORY_ID, active_power(info), HALO_NEED_POWER)


def demon_tower_unlock(info):
    """镇妖塔整体能否进入：通关 36 且战力严格高于第 1 组。"""
    return _story_check(info, DEMON_TOWER_STORY_ID, active_power(info),
                        TOWER_NEED_POWER[1], strict=True)


def demon_tower_target(info, chosen=0):
    """选出可挑战的组。显式选组战力不够时返回 locked，不擅自改打。"""
    info = info if isinstance(info, dict) else {}
    tower = info.get("demonTower") if isinstance(info.get("demonTower"), dict) else {}
    cur = tower.get("cur") if isinstance(tower.get("cur"), dict) else {}
    best = tower.get("bestRecord") if isinstance(tower.get("bestRecord"), dict) else {}
    unlocked = _int(best.get("layer")) or _int(cur.get("layer")) or 1
    unlocked = max(1, min(TOWER_MAX_GROUP, unlocked))
    power = active_power(info)
    passed = pass_num(info, DEMON_TOWER_STORY_ID)
    if passed is None or power is None:
        return {"state": "unknown", "reason": "存档缺少镇妖塔进度或战力字段，无法确认。",
                "target": None, "unlocked": unlocked, "chosen": chosen,
                "needPower": None, "power": power, "shortfall": None, "fellBack": False}
    if passed <= 0:
        return {"state": "locked", "reason": "未通关主线 36「紫微宫」",
                "target": None, "unlocked": unlocked, "chosen": chosen,
                "needPower": None, "power": power, "shortfall": None, "fellBack": False}
    if chosen:
        target = int(chosen)
        if not 1 <= target <= unlocked:
            return {"state": "locked",
                    "reason": "第%d组未解锁（最高第%d组）" % (target, unlocked),
                    "target": None, "unlocked": unlocked, "chosen": chosen,
                    "needPower": TOWER_NEED_POWER.get(target), "power": power,
                    "shortfall": None, "fellBack": False}
        need = TOWER_NEED_POWER[target]
        if power <= need:
            fail = _power_fail(power, need, strict=True)
            fail.update({"target": None, "unlocked": unlocked, "chosen": chosen,
                         "fellBack": False})
            return fail
        return {"state": "open", "reason": "", "target": target, "unlocked": unlocked,
                "chosen": chosen, "needPower": need, "power": power,
                "shortfall": 0, "fellBack": False}
    feasible = [g for g in range(unlocked, 0, -1) if power > TOWER_NEED_POWER[g]]
    if not feasible:
        fail = _power_fail(power, TOWER_NEED_POWER[1], strict=True)
        fail.update({"target": None, "unlocked": unlocked, "chosen": chosen,
                     "fellBack": False})
        return fail
    target = feasible[0]
    return {"state": "open", "reason": "", "target": target, "unlocked": unlocked,
            "chosen": chosen, "needPower": TOWER_NEED_POWER[target], "power": power,
            "shortfall": 0, "fellBack": target != unlocked}


def star_maze_unlock(info):
    passed = pass_num(info, STAR_MAZE_STORY_ID)
    if passed is None:
        return _unknown("存档缺少 dungeon 数据，无法确认是否解锁。")
    if passed <= 0:
        return _story_fail(STAR_MAZE_STORY_ID)
    return {"state": "open", "reason": "", "needPower": None, "power": None,
            "shortfall": None}


def nightmare_unlock(info):
    power = active_power(info)
    passed = pass_num(info, NIGHTMARE_STORY_ID)
    if passed is None or power is None:
        return _unknown("存档缺少 dungeon 数据或战力字段，无法确认是否解锁。")
    if passed <= 0:
        return _story_fail(NIGHTMARE_STORY_ID, "副本")
    if power < NIGHTMARE_NEED_POWER:
        return _power_fail(power, NIGHTMARE_NEED_POWER)
    return {"state": "open", "reason": "", "needPower": NIGHTMARE_NEED_POWER,
            "power": power, "shortfall": 0}
