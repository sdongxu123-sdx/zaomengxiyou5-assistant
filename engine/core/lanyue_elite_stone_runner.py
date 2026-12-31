"""精英免费翻牌：使用每日免费机会，保留并逐项核对服务器发放的物品。

只沿用旧的免费开局、结算、读牌面、翻首牌协议；不拾取场景掉落，
不自动出售、不购买牌面，也不把强化石背包库存当成今日次数。
"""
from lanyue_reward_names import stage_name, format_items
from collections import Counter
import random
import time

from game_version import config_table_path

STONE = "101005001"
STAGES = tuple(range(30010, 30801, 10))
DAILY_LIMIT = 4
ROUND_CHOICES = (1, 2, 3, 4)
SETTLE_DELAY = 25


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[精英翻牌] " + message)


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


def _no_consume(flow, reply, message):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, "消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, "消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, message)


def _wallet(flow):
    reply = _read(flow, "connector.roleHandler.getUserInfo", {},
                  "无法读取点券和元宝，停止")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    wallet = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        wallet[name] = value
    return wallet


def _tables():
    def load(name):
        return __import__("json").loads(config_table_path(name).read_text(encoding="utf-8-sig"))

    props, grades, dungeons = load("Prop"), load("DungeonGrade"), load("Dungeon")
    if not isinstance(props.get(STONE), dict):
        raise ValueError("官方配置缺少万能强化石")
    stages = []
    for mid in STAGES:
        grade, dungeon = grades.get(str(mid)), dungeons.get(str(mid))
        if (not isinstance(grade, dict) or type(grade.get("id")) is not int or grade.get("id") != mid
                or not isinstance(dungeon, dict) or dungeon.get("difficult") != 1
                or not isinstance(dungeon.get("name"), str) or not dungeon.get("name")):
            raise ValueError("官方精英副本配置无效")
        points = str(grade.get("treasurePointTicket", "")).split(";")
        items = str(grade.get("treasureItemNum", "")).split(";")
        if not points or points[0] != "0" or not items or items[0] not in ("", "0"):
            raise ValueError("精英首翻配置与免费规则不符")
        stages.append({"mid": mid, "name": dungeon["name"]})
    return props, tuple(stages)


def _inventory(info, props, flow=None):
    """返回物品总数、已有堆叠格数和两类背包容量，不猜测缺失字段。"""
    bag = info.get("bag")
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        _fail(flow, "背包资料缺失或格式异常，停止")
    used = {"bag": 0, "consumables": 0}
    capacity = {}
    for slots, field in (("bag", "itemBagMax"), ("consumables", "consumablesBagMax")):
        maximum = bag.get(field)
        if type(maximum) is not int or maximum <= 0:
            _fail(flow, "背包容量字段无效，停止")
        capacity[slots] = maximum
    totals = Counter()
    for key, row in bag["item"].items():
        if not isinstance(row, dict):
            _fail(flow, "背包物品记录格式异常，停止")
        pid = str(row.get("id", key))
        count = row.get("count")
        if not pid or type(count) is not int or count < 0:
            _fail(flow, "背包物品数量格式异常，停止")
        totals[pid] += count
        if count > 0:
            meta = props.get(pid)
            value = row.get("isConsume")
            if value is None:
                value = meta.get("isConsume", 0) if isinstance(meta, dict) else 0
            kind = str(value).lower()
            if kind in ("1", "true"):
                used["consumables"] += 1
            elif kind in ("0", "false", ""):
                used["bag"] += 1
            else:
                _fail(flow, "无法判断背包物品分类，停止")
    return {"totals": totals, "used": used, "capacity": capacity}


def _state(info, props, flow=None):
    if not isinstance(info, dict):
        _fail(flow, "存档资料格式异常，停止")
    daily = info.get("everyDaySetting")
    if not isinstance(daily, dict):
        _fail(flow, "每日次数资料缺失，停止")
    used, reset = daily.get("eliteSweep"), daily.get("resetTime")
    if type(used) is not int or used < 0:
        _fail(flow, "无法确认已用免费翻牌次数，停止")
    if type(reset) is not int:
        _fail(flow, "无法确认每日重置时间，停止")
    inventory = _inventory(info, props, flow)
    return {"used": used, "reset": reset, "inventory": inventory,
            "stones": inventory["totals"][STONE]}


def _stage_record(info, mid, flow=None):
    dungeons = info.get("dungeon")
    if not isinstance(dungeons, dict):
        _fail(flow, "精英关卡记录缺失，停止")
    rec = dungeons.get(str(mid))
    if rec is None:
        return None
    if not isinstance(rec, dict):
        _fail(flow, "精英关卡记录格式异常，停止")
    passed, used = rec.get("passNum"), rec.get("dailyCount")
    if type(passed) is not int or passed < 0 or type(used) is not int or used < 0:
        _fail(flow, "精英关卡进度格式异常，停止")
    return {"passed": passed, "used": used}


def _choose_stage(info, stages, flow=None):
    for stage in stages:
        rec = _stage_record(info, stage["mid"], flow)
        if rec is not None and rec["passed"] > 0 and rec["used"] < 2:
            return stage, rec
    return None, None


def _has_room(inventory, remaining):
    for kind in ("bag", "consumables"):
        if inventory["used"][kind] + remaining > inventory["capacity"][kind]:
            return False
    return True


def _wallet_matches(flow, before, message):
    if _wallet(flow) != before:
        _fail(flow, message)


def _gains(flow, reply, props):
    give = reply.get("give")
    if give is None:
        give = []
    if not isinstance(give, list):
        _fail(flow, "翻牌奖励列表格式异常，停止")
    gains = Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, "翻牌奖励记录格式异常，停止")
        kind = row.get("type")
        if kind == "equipment":
            _fail(flow, "服务器发放装备，未核对也未出售，停止")
        if kind != "item":
            _fail(flow, "出现未核对的奖励类型，停止")
        pid, count = str(row.get("subType", "")), row.get("count")
        if not pid or not isinstance(props.get(pid), dict) or type(count) is not int or count <= 0:
            _fail(flow, "翻牌物品或数量无效，停止")
        gains[pid] += count
    return gains


def run(flow, info, record_index, rounds, *, sleep=time.sleep):
    """免费翻开至多 rounds 次首牌，逐轮核对奖励与服务器次数，返回完成统计。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("精英翻牌：存档槽位无效")
    if type(rounds) is not int or rounds not in ROUND_CHOICES:
        raise ValueError("精英翻牌：本次次数只能选1至4次")
    if not isinstance(info, dict):
        raise ValueError("精英翻牌：存档资料无效")
    props, stages = _tables()
    from teacher_trial import enter

    def refresh():
        try:
            fresh = enter(flow, record_index)
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "刷新存档资料失败，停止")
        if not isinstance(fresh, dict):
            _fail(flow, "刷新存档资料失败，停止")
        info.clear()
        info.update(fresh)
        return _state(info, props, flow)

    current = refresh()
    baseline = _wallet(flow)
    baseline_reset = current["reset"]
    completed, stones = 0, 0
    while completed < rounds:
        if current["used"] >= DAILY_LIMIT:
            break
        if current["reset"] != baseline_reset:
            _fail(flow, "每日重置时间变化，停止")
        _wallet_matches(flow, baseline, "点券或元宝发生变化，停止")
        stage, rec = _choose_stage(info, stages, flow)
        if stage is None:
            break
        remaining = rounds - completed
        if not _has_room(current["inventory"], remaining):
            if completed == 0:
                print("[精英翻牌] 两类背包没有足够预留格，跳过，不发送开局请求")
            break
        mid = stage["mid"]
        before_stones = current["stones"]
        inventory_before = current["inventory"]["totals"]
        rnd = random.randint(0, 9999)
        created = _read(flow, "scene.copyHandler.createSinglePlayerCopy",
                        {"mid": mid, "rnd": rnd},
                        "开局失败或结果不明，停止且不重发")
        _no_consume(flow, created, "开局出现非预期消耗，停止")
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int or server_rnd < 0:
            _fail(flow, "开局回包缺少有效随机数，停止且不结算")
        _wallet_matches(flow, baseline, "开局后点券或元宝变化，停止")
        # 与旧免费翻牌一致：不拾取任何场景掉落，等待结算后只开首张免费牌。
        sleep(SETTLE_DELAY)
        finished = _read(flow, "scene.copyHandler.finishSingleCopy", {
            "win": 1, "rnd": server_rnd ^ rnd, "star": 3, "starInfo": 7,
            "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
            "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
        }, "结算失败或结果不明，停止且不重发")
        _no_consume(flow, finished, "结算出现非预期消耗，停止")
        _wallet_matches(flow, baseline, "结算后点券或元宝变化，停止")
        cards = _read(flow, "scene.copyHandler.getCard", {},
                      "牌面读取失败或结果不明，停止且不重发")
        items = cards.get("items")
        if not isinstance(items, (list, dict)) or not items:
            _fail(flow, "服务器没有返回可翻牌面，停止且不重发")
        turned = _read(flow, "scene.copyHandler.turnCard", {},
                       "免费翻牌失败或结果不明，停止且不重发")
        _no_consume(flow, turned, "免费翻牌出现非预期消耗，停止")
        _wallet_matches(flow, baseline, "翻牌后点券或元宝变化，停止")
        gains = _gains(flow, turned, props)
        after = refresh()
        if _wallet(flow) != baseline:
            _fail(flow, "翻牌后点券或元宝发生变化，停止")
        if after["reset"] != baseline_reset:
            _fail(flow, "翻牌后每日重置时间变化，停止")
        if after["used"] != current["used"] + 1:
            _fail(flow, "免费翻牌次数变化不符，停止且不补计")
        now = _stage_record(info, mid, flow)
        if now is None or now["used"] != rec["used"] + 1 or now["passed"] != rec["passed"]:
            _fail(flow, "精英关卡次数或通关记录变化不符，停止")
        totals = after["inventory"]["totals"]
        for pid in set(totals) | set(inventory_before) | set(gains):
            if totals[pid] - inventory_before[pid] != gains[pid]:
                _fail(flow, "翻牌物品入包与回包不符，停止且不重发")
        if after["stones"] - before_stones != gains[STONE]:
            _fail(flow, "万能强化石入包与回包不符，停止")
        current = after
        completed += 1
        stones += gains[STONE]
        print("[精英翻牌] 第%d/%d次 · 精英%s · 今日%d/%d · 奖励：%s" %
              (completed, rounds, stage_name(mid), current["used"], DAILY_LIMIT, format_items("item", gains) or "无"))
    if not completed:
        print("[精英翻牌] 没有可免费翻牌的机会，未发送任何副本或翻牌请求")
    else:
        print("[精英翻牌] 已核对%d次，万能强化石净增%d；奖励均保留在背包，未出售或购买" %
              (completed, stones))
    return {"rounds": completed, "stones": stones}
