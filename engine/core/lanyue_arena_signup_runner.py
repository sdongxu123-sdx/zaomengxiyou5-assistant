"""竞技场／斗宠大会：独立、零重试的本周报名适配器。

只设置本周报名标志，不报名下一期、不布阵、不对战、不领奖、不购买。
报名时段参考现有客户端协议整理：北京时间周五 16:00 至周日 22:00。
服务端是否接受仍由服务器判定；任何未确认回包均停止，不按时间推断成功。
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))
KINDS = {
    "arena": {
        "route": "scene.arenaHandler.applyFor",
        "home": "scene.arenaHandler.getArenaInfo",
        "flag": "applyForArenaTime",
        "label": "竞技场",
    },
    "petArena": {
        "route": "scene.petArenaHandler.applyFor",
        "home": "scene.petArenaHandler.getArenaInfo",
        "flag": "applyForPetArenaTime",
        "label": "斗宠大会",
    },
}


def _fail(flow, message):
    if hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[竞技报名] " + message)


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params):
    try:
        reply = flow.request(route, params)
    except Exception as exc:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "%s 请求异常，结果不明，不重试：%s" % (route, str(exc)[:120]))
    if not _ok(reply):
        detail = reply.get("error") if isinstance(reply, dict) and reply.get("error") else (
            reply.get("code") if isinstance(reply, dict) else "非对象回包")
        _fail(flow, "%s 未成功，结果不明，不重试：%s" % (route, str(detail)[:120]))
    return reply


def _no_consume(flow, reply, where):
    consume = reply.get("consume")
    if consume is None:
        return
    if not isinstance(consume, list):
        _fail(flow, where + " 消耗字段不是列表，无法确认免费")
    for row in consume:
        if not isinstance(row, dict) or type(row.get("count")) is not int or row["count"] != 0:
            _fail(flow, where + " 出现消耗或畸形消耗记录，停止且不重试")


def _wallet(flow):
    reply = _read(flow, "connector.roleHandler.getUserInfo", {})
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包回包缺少 user")
    for key in ("ticket", "yuanbao"):
        if type(user.get(key)) is not int or user[key] < 0:
            _fail(flow, "钱包 " + key + " 不是非负整数")
    return user["ticket"], user["yuanbao"]


def _bag(flow, info):
    bag = info.get("bag") if isinstance(info, dict) else None
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        _fail(flow, "存档缺少背包物品表")
    totals = Counter()
    for key, row in bag["item"].items():
        if not isinstance(row, dict):
            _fail(flow, "背包行不是对象")
        pid = str(row.get("id", key))
        count = row.get("count")
        if not pid or type(count) is not int or count < 0:
            _fail(flow, "背包物品或数量畸形")
        totals[pid] += count
    return totals


def _flag(info, kind, *, flow=None):
    weekly = info.get("everyWeekSetting") if isinstance(info, dict) else None
    if not isinstance(weekly, dict):
        if flow is None:
            raise RuntimeError("[竞技报名] 存档缺少每周设置")
        _fail(flow, "存档缺少每周设置")
    name = KINDS[kind]["flag"]
    value = weekly.get(name)
    if value is None or (type(value) is int and value == 0):
        return False
    if type(value) is int and value > 0:
        return True
    if flow is None:
        raise RuntimeError("[竞技报名] 报名时间标记畸形")
    _fail(flow, name + " 不是有效的报名时间标记")


def registration_open(now=None):
    """按北京时间判断参考报名时段：周五 >=16:00，周六全天，周日 <22:00。"""
    now = now if now is not None else datetime.now(BEIJING)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("报名时段判断需要带时区的时间")
    local = now.astimezone(BEIJING)
    weekday, hour = local.weekday(), local.hour
    return weekday == 4 and hour >= 16 or weekday == 5 or weekday == 6 and hour < 22


def run(flow, info, record_index, kind, *, now=None):
    """本周未报名、有阵容且处于时段内时仅发送一次 applyFor；回读确认。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("竞技报名：存档槽位无效")
    if kind not in KINDS:
        raise ValueError("竞技报名：未知报名类型")
    if not isinstance(info, dict):
        raise ValueError("竞技报名：存档信息无效")
    # 先固定本次判断所用时间，避免跨时段时只检查了部分条件。
    opened = registration_open(now)
    spec, label = KINDS[kind], KINDS[kind]["label"]
    try:
        before_week = info.get("everyWeekSetting")
        if not isinstance(before_week, dict):
            _fail(flow, "当前存档缺少每周设置")
        if _flag(info, kind, flow=flow):
            print("[%s] 本周已有报名记录，跳过；不发送报名。" % label, flush=True)
            return {"kind": kind, "status": "already_enrolled"}

        from teacher_trial import enter
        fresh = enter(flow, record_index)
        if not isinstance(fresh, dict) or not fresh.get("uid"):
            _fail(flow, "刷新存档未返回有效角色信息")
        if _flag(fresh, kind, flow=flow):
            info.clear()
            info.update(deepcopy(fresh))
            print("[%s] 刷新后已有报名记录，跳过；不发送报名。" % label, flush=True)
            return {"kind": kind, "status": "already_enrolled"}

        # 报名控制台若不写哨兵字段，只有确认榜单排名为负数才进一步视作未报名。
        home = _read(flow, spec["home"], {})
        self_row = home.get("self")
        if not isinstance(self_row, dict) or type(self_row.get("rank")) is not int or self_row["rank"] < -1:
            _fail(flow, "报名首页未给出可核实的榜单排名")
        _no_consume(flow, home, "报名首页")
        if self_row["rank"] >= 0:
            print("[%s] 已在榜单中，跳过；不发送报名。" % label, flush=True)
            return {"kind": kind, "status": "already_ranked"}
        if kind == "petArena":
            team = fresh.get("petTeam")
            if team is None or team == []:
                print("[斗宠大会] 游戏内斗宠阵容为空，跳过；不发送报名。", flush=True)
                return {"kind": kind, "status": "skipped_no_team"}
            if not isinstance(team, list):
                _fail(flow, "斗宠阵容字段畸形，无法确认可报名")
        if not opened:
            print("[%s] 当前不在参考报名时段，跳过；不发送报名。" % label, flush=True)
            return {"kind": kind, "status": "outside_window"}

        wallet_before = _wallet(flow)
        bag_before = _bag(flow, fresh)
        reply = _read(flow, spec["route"], {"index": 0})
        _no_consume(flow, reply, "报名回包")
        if _wallet(flow) != wallet_before:
            _fail(flow, "报名后钱包发生变化；停止，不重发")
        if reply.get("give") not in (None, []):
            _fail(flow, "报名回包含未预期奖励；停止，不重发")
        try:
            after = enter(flow, record_index)
        except Exception as exc:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "报名后刷新异常，结果不明，不重试：%s" % str(exc)[:120])
        if not isinstance(after, dict) or not after.get("uid"):
            _fail(flow, "报名后刷新未返回有效角色信息")
        if not _flag(after, kind, flow=flow):
            _fail(flow, "报名回包未在刷新存档中体现为已报名；不重发")
        if _wallet(flow) != wallet_before:
            _fail(flow, "报名回读时钱包与基线不符；不重发")
        if _bag(flow, after) != bag_before:
            _fail(flow, "报名后背包与基线不符；不重发")
        # 仅在完整核对成功后更新调用方持有的存档视图。
        info.clear()
        info.update(deepcopy(after))
        print("[%s] 报名已由刷新存档确认；本周只能确认一次，不重发。" % label, flush=True)
        return {"kind": kind, "status": "registered"}
    except Exception as exc:
        if getattr(flow, "halted", False) or str(exc).startswith("[竞技报名]"):
            raise
        _fail(flow, "报名流程异常，结果不明，不重试：%s" % str(exc)[:120])
