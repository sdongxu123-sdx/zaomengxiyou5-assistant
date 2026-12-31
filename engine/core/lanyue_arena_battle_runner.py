"""竞技场／斗宠大会：只用当日免费次数的严格单场结算适配器。

不报名、不刷新对手、不扫荡、不领奖、不使用点券续战。协议参数来自内置参考实现；
本版只有隔离测试与真号只读证据，尚无真实开战／胜利结算／奖励到账验收。
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import time

from game_version import latest_config_folder
from lanyue_reward_names import reward_name

BEIJING = timezone(timedelta(hours=8))
KINDS = {
    "arena": {"label": "竞技场", "money": "arenaMoney", "flag": "applyForArenaTime", "setting": "arenaSetting", "battle_wait": 22.0, "round_wait": 22.0},
    "petArena": {"label": "斗宠大会", "money": "petArenaMoney", "flag": "applyForPetArenaTime", "setting": "petArenaSetting", "battle_wait": 2.0, "round_wait": 8.0},
}
MODES = {"lowest": "优先较低显示战力", "highest": "优先较高显示战力", "first": "按首页推荐顺序"}


def _fail(flow, message):
    if hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[竞技对战] " + message)


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params):
    try:
        reply = flow.request(route, params)
    except Exception as exc:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "%s 请求异常，结果不明，不重试：%s" % (route, str(exc)[:100]))
    if not _ok(reply):
        _fail(flow, "%s 未成功，结果不明，不重试：%s" % (route, str(reply.get("error", "无成功码"))[:100] if isinstance(reply, dict) else "非对象回包"))
    return reply


def _no_consume(flow, reply, where):
    consume = reply.get("consume")
    if consume is None:
        return
    if not isinstance(consume, list):
        _fail(flow, where + " 消耗字段不是列表")
    for row in consume:
        if not isinstance(row, dict) or type(row.get("count")) is not int or row["count"] != 0:
            _fail(flow, where + " 出现消耗或畸形消耗记录，停止且不重试")


def _wallet(flow):
    user = _read(flow, "connector.roleHandler.getUserInfo", {}).get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包回包缺少 user")
    for key in ("ticket", "yuanbao"):
        if type(user.get(key)) is not int or user[key] < 0:
            _fail(flow, "钱包 " + key + " 不是非负整数")
    return user["ticket"], user["yuanbao"]


def _same_wallet(flow, before, where):
    if _wallet(flow) != before:
        _fail(flow, where + "钱包变化；免费对战不得使用或改变点券、元宝，停止且不重试")


def _policy():
    config = latest_config_folder()
    if config is None:
        raise RuntimeError("竞技对战：没有完整的官方配置表")
    rows = json.loads((config / "Challenge.json").read_text(encoding="utf-8"))
    if not isinstance(rows, dict) or not rows:
        raise RuntimeError("竞技对战：官方 Challenge 表为空")
    schedules = set()
    tickets = set()
    for key, row in rows.items():
        if not isinstance(row, dict) or str(row.get("id")) != str(key):
            raise RuntimeError("竞技对战：官方 Challenge 行身份不符")
        text = row.get("jjcChallengeNum")
        if not isinstance(text, str):
            raise RuntimeError("竞技对战：官方每日额度不是文本")
        parts = text.split(";")
        if len(parts) != 7 or any(not p.isdecimal() or int(p) <= 0 for p in parts):
            raise RuntimeError("竞技对战：官方每日额度格式不符")
        ticket = row.get("challengeAgainTicket")
        if type(ticket) is not int or ticket <= 0:
            raise RuntimeError("竞技对战：官方续战点券配置无效")
        schedules.add(tuple(int(p) for p in parts))
        tickets.add(ticket)
    if len(schedules) != 1:
        raise RuntimeError("竞技对战：官方 Challenge 行每日额度不一致")
    return {"schedule": next(iter(schedules)), "paid_ticket": next(iter(tickets))}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _power(row, kind):
    if kind == "arena":
        from lanyue_wire_values import wire_uint
        index = wire_uint(row.get("index"),0,1)
        if index is None:
            raise ValueError("index")
        player = row.get("p1" if index == 0 else "p2")
        if not isinstance(player, dict) or not _number(player.get("fightPower")):
            raise ValueError("fightPower")
        return player["fightPower"]
    # 官方推荐列表也会仅下发总战力和阵容以外的战力；参考工具箱按差值取斗宠战力。
    if row.get("totalScore") is not None and row.get("battleScore") is not None:
        total, battle = row["totalScore"], row["battleScore"]
        if _number(total) and _number(battle) and total >= battle:
            return total - battle
    pets = row.get("pets")
    if not isinstance(pets, list) or not pets:
        raise ValueError("pets")
    powers = []
    for pet in pets:
        if not isinstance(pet, dict) or not _number(pet.get("fightPower")):
            raise ValueError("pet power")
        powers.append(pet["fightPower"])
    return sum(powers)


def _choose(flow, home, kind, mode):
    rows = home.get("recommend")
    if not isinstance(rows, list):
        _fail(flow, "首页缺少推荐对手列表")
    own = home.get("self")
    own_rid = own.get("rid") if isinstance(own, dict) else None
    usable = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rid = row.get("rid")
        if not isinstance(rid, str) or not rid.strip() or rid == own_rid:
            continue
        if mode == "first":
            usable.append((0, row))
            continue
        try:
            power = _power(row, kind)
        except (TypeError, ValueError):
            continue
        usable.append((power, row))
    if not usable:
        return None
    chosen = min(usable, key=lambda pair: pair[0])[1] if mode == "lowest" else max(usable, key=lambda pair: pair[0])[1] if mode == "highest" else usable[0][1]
    return chosen["rid"]


def _is_correlated_game_flow(flow):
    """Production Pomelo request correlation: callback is dispatched by the request message ID."""
    from my_daily_policy import FreeDailyFlow
    from pypomelo.flow import GameLoginFlow
    from pypomelo.client import PomeloClient
    # Only unwrap the known free-execution wrappers; an arbitrary fake transport
    # with a generic code=200 does not prove which request was accepted.
    while isinstance(flow, FreeDailyFlow):
        flow = flow.flow
    return type(flow) is GameLoginFlow and type(flow.game) is PomeloClient


def _verify_begin_target(flow, begin, rid, label):
    # Official replies can omit duplicate role IDs. Accept only known target
    # fields, and never treat an unrelated scalar `data` as an opponent ID.
    actual_values = [begin.get("rid"), begin.get("targetId")]
    for key in ("userData", "data"):
        if isinstance(begin.get(key), dict):
            actual_values.append(begin[key].get("rid"))
    actual_values = [value for value in actual_values if value is not None]
    if actual_values and any(not isinstance(value, str) or value != rid for value in actual_values):
        _fail(flow, "开战回包明确返回的实际对手不一致；不结算、不重试")
    if not actual_values:
        if not _is_correlated_game_flow(flow):
            _fail(flow, "开战回包缺少实际对手，且无法证明请求响应关联；不结算、不重试")
        print("[%s] 开战成功回执已按 Pomelo 消息ID关联至此次指定对手请求；回包未重复提供角色ID，按原指定目标结算。" % label, flush=True)


def _state(flow, info, kind, day, schedule, label):
    """校验每日额度、周计数、报名、余额与重置标记；首页只读。"""
    spec = KINDS[kind]
    home = _read(flow, "scene.%sHandler.getArenaInfo" % kind, {})
    _no_consume(flow, home, "竞技首页只读")
    raw = home.get("jjcChallengeNum")
    if not isinstance(raw, str) or tuple(int(p) if p.isdecimal() else -1 for p in raw.split(";")) != schedule:
        _fail(flow, "服务器每日免费额度与官方 Challenge 配置不一致")
    limit = schedule[day]
    week = info.get("everyWeekSetting")
    home_week = home.get("everyWeekSetting")
    if ((week is not None and not isinstance(week, dict))
            or (home_week is not None and not isinstance(home_week, dict))):
        _fail(flow, "存档或首页每周竞技资料畸形")
    # 首页是更新的官方快照；部分账号只在 getArenaInfo 下发竞技计数。
    week = dict(week or {})
    week.update(home_week or {})
    if not isinstance(week, dict) or not isinstance(week.get(spec["setting"]), dict) or not isinstance(week[spec["setting"]].get("week"), dict):
        _fail(flow, "存档缺少每周竞技计数")
    counts = week[spec["setting"]]["week"]
    for key, value in counts.items():
        if key not in {str(i) for i in range(7)} or type(value) is not int or value < 0:
            _fail(flow, "竞技每周计数畸形")
    used = counts.get(str(day), 0)
    if used > limit:
        _fail(flow, "竞技每日已用次数超过官方免费额度")
    if not isinstance(info.get("everyDaySetting"), dict) or type(info["everyDaySetting"].get("resetTime")) is not int or info["everyDaySetting"]["resetTime"] <= 0:
        _fail(flow, "存档缺少有效的每日重置标记")
    flag = week.get(spec["flag"])
    if flag is not None and (type(flag) is not int or flag < 0):
        _fail(flow, "本周报名标记畸形")
    own_rank = home.get("self", {}).get("rank") if isinstance(home.get("self"), dict) else None
    enrolled = (type(flag) is int and flag > 0) or (type(own_rank) is int and own_rank >= 0)
    if kind == "petArena":
        team = home.get("petTeam", info.get("petTeam"))
        if not isinstance(team, list):
            _fail(flow, "斗宠阵容字段畸形")
        if not team:
            return {"home": home, "enrolled": enrolled, "used": used, "limit": limit, "money": 0, "marker": None, "team_ok": False}
    money = info.get(spec["money"])
    if type(money) is not int or money < 0:
        _fail(flow, "存档缺少有效的" + label + "币余额")
    return {"home": home, "enrolled": enrolled, "used": used, "limit": limit, "money": money,
            "counts": deepcopy(counts), "marker": (info["everyDaySetting"]["resetTime"], tuple(str(i) for i in range(7))), "team_ok": True}


def _refresh(flow, info, record_index, label):
    from teacher_trial import enter
    try:
        fresh = enter(flow, record_index)
    except Exception as exc:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, label + " 刷新存档异常，结果不明，不重试：" + str(exc)[:100])
    if not isinstance(fresh, dict) or not fresh.get("uid"):
        _fail(flow, label + " 刷新未返回有效存档")
    info.clear()
    info.update(deepcopy(fresh))
    return fresh


def run(flow, info, record_index, kind, max_rounds=0, mode="lowest", *, sleep=time.sleep, policy=None, now=None):
    """最多 max_rounds 场；0 表示当日剩余全打。逐场核对后刷新，每场最多两个写请求。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("竞技对战：存档槽位无效")
    if kind not in KINDS:
        raise ValueError("竞技对战：未知类型")
    if type(max_rounds) is not int or not 0 <= max_rounds <= 10:
        raise ValueError("竞技对战：本次最多次数只能选全部或1至10次")
    if mode not in MODES:
        raise ValueError("竞技对战：未知对手选择策略")
    if not isinstance(info, dict):
        raise ValueError("竞技对战：存档信息无效")
    if now is None:
        now = datetime.now(BEIJING)
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("竞技对战：时间必须带时区")
    day = (now.astimezone(BEIJING).weekday() + 1) % 7
    cfg = _policy() if policy is None else policy
    schedule = cfg.get("schedule") if isinstance(cfg, dict) else None
    if not isinstance(schedule, tuple) or len(schedule) != 7 or any(type(v) is not int or v <= 0 for v in schedule):
        raise ValueError("竞技对战：额度策略无效")
    spec, label = KINDS[kind], KINDS[kind]["label"]
    currency = reward_name("coin", spec["money"])
    fresh = _refresh(flow, info, record_index, label)
    state = _state(flow, fresh, kind, day, schedule, label)
    if not state["enrolled"]:
        print("[%s] 本周尚未报名，仍可使用当日免费次数；不自动报名，不计排名/赛季奖励。" % label, flush=True)
    if not state["team_ok"]:
        print("[%s] 游戏内斗宠阵容为空，跳过；不发送战斗。" % label, flush=True)
        return {"kind": kind, "completed": 0, "gain_money": 0, "status": "no_team"}
    remaining = state["limit"] - state["used"]
    if remaining <= 0:
        from game_version import quota_notice
        quota_notice("RUN_ARENA" if kind=="arena" else "RUN_PET_ARENA", max_rounds or 1)
        print("[%s] 次数不足，今日免费次数已用尽，不花点券；跳过。" % label, flush=True)
        return {"kind": kind, "completed": 0, "gain_money": 0, "status": "no_free_attempts"}
    budget = remaining if max_rounds == 0 else min(remaining, max_rounds)
    completed, gained = 0, 0
    while completed < budget:
        state = _state(flow, info, kind, day, schedule, label)
        if not state["team_ok"]:
            _fail(flow, "对战中阵容状态变化，停止")
        if state["used"] >= state["limit"]:
            break
        rid = _choose(flow, state["home"], kind, mode)
        if rid is None:
            own=state["home"].get("self")
            own_rid=own.get("rid") if isinstance(own,dict) else None
            only_self=all(isinstance(r,dict) and own_rid is not None and r.get("rid")==own_rid for r in state["home"]["recommend"])
            if only_self:print("[%s] 首页没有可用的推荐对手，正常跳过；不刷新、不重试。" % label, flush=True)
            else:print("[%s] 推荐对手信息缺失或格式异常，未发送战斗请求；请检查推荐列表。" % label, flush=True)
            break
        wallet = _wallet(flow)
        route = "scene.%sHandler." % kind
        begin = _read(flow, route + "beginArenaBattle", {"targetId": rid})
        _no_consume(flow, begin, "创建战斗回包")
        _same_wallet(flow, wallet, "创建战斗后")
        _verify_begin_target(flow, begin, rid, label)
        _same_wallet(flow, wallet, "等待结算前")
        sleep(spec["battle_wait"])
        end = _read(flow, route + "endArenaBattle", {"targetId": rid, "win": 1})
        _no_consume(flow, end, "结算回包")
        _same_wallet(flow, wallet, "结算后")
        fresh = _refresh(flow, info, record_index, label)
        after = _state(flow, fresh, kind, day, schedule, label)
        if after["marker"] != state["marker"] or after["limit"] != state["limit"]:
            _fail(flow, "结算后每日重置标记、周计数结构或额度发生变化，停止")
        expected = deepcopy(state["counts"])
        expected[str(day)] = expected.get(str(day), 0) + 1
        if after["counts"] != expected or after["used"] != state["used"] + 1:
            _fail(flow, "结算后当日免费次数未恰好增加一次，停止")
        gain = after["money"] - state["money"]
        if gain < 0 or (gain == 0 and state["enrolled"]):
            _fail(flow, "结算后%s余额异常或已报名却未增加；不假定奖励到账，停止" % currency)
        if gain == 0:
            print("[%s] 本周未报名；免费对战计数已核对，未见%s奖励到账。" % (label, currency), flush=True)
        if _wallet(flow) != wallet:
            _fail(flow, "结算回读时钱包与基线不符，停止")
        completed += 1
        gained += gain
        print("[%s] 第%d场已由刷新存档确认：%s +%d，今日免费计数 %d/%d。" % (label, completed, currency, gain, after["used"], after["limit"]), flush=True)
        if completed < budget:
            sleep(spec["round_wait"])
    if max_rounds > completed == remaining:
        from game_version import quota_notice
        quota_notice("RUN_ARENA" if kind=="arena" else "RUN_PET_ARENA", max_rounds-completed)
        print("[%s] 次数不足，已停止" % label)
    status = "completed" if completed >= budget else ("exhausted" if state["used"] >= state["limit"] else "no_opponent")
    print("[%s] 本次确认 %d 场；%s +%d；未使用点券续战。" % (label, completed, currency, gained), flush=True)
    return {"kind": kind, "completed": completed, "gain_money": gained, "status": status}
