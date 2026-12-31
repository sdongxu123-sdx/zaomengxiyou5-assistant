"""成长挑战十绝阵：只使用已有奖励次数，推进已接取任务并逐项核对领奖。

战斗服由可注入的 Pomelo 客户端接口承载。每场都核对结算分数、存档中的奖励
次数与任务进度；任务奖励只接受官方成长经验与十绝阵币，并核对实际余额。
任何异常、未知回包或不一致都会停止，既不重试也不重领。正式账号的写入路径
尚未经过真实对战验收，不能把离线或只读结果当作实际通关或到账。
"""
from __future__ import annotations

from lanyue_reward_names import format_items, reward_name
from collections import Counter
import copy
import threading
import time

import lanyue_growth_combat_runner as growth_rules
import lanyue_taskbook_runner as taskbook


LABEL = "[成长十绝阵]"
GROWTH_CLASS = 83
TASK_IDS = tuple(range(831029, 831035))
TARGETS = (1, 3, 7, 15, 30, 60)
REWARD_EXP = (5, 10, 15, 20, 20, 30)
REWARD_HALO_MONEY = (1000, 2000, 3500, 5500, 8000, 10000)
REWARD_IDS = tuple(range(12630, 12636))
ROUND_CHOICES = tuple(range(6))
TARGET_SCORE = 3000
SLEEP = 1.2
ONLINE_TIMEOUT = 12.0
RESULT_TIMEOUT = 10.0
HANDSHAKE_TIMEOUT = 10.0
TEAM_TIMEOUT = 15.0


def _fail(flow, message):
    taskbook._fail(flow, LABEL + message)


def _need(flow, route, params, stage):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, stage + "未确认成功，停止且不重试")
    if not taskbook._ok(reply):
        _fail(flow, stage + "未确认成功，停止且不重试")
    return reply


def _text_list(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("missing")
    return [part.strip() for part in raw.replace(";", ",").split(",")]


def _policy(task_table, reward_table, helper_table):
    """从完整官方表生成策略；只接受与已审计版本一致的六项映射。"""
    try:
        if not isinstance(task_table, dict) or len(task_table) != 48:
            raise ValueError("task table")
        if not isinstance(reward_table, dict) or not isinstance(helper_table, dict):
            raise ValueError("table")
        raw_max = helper_table["1"]["growthExpMax"]
        if not isinstance(raw_max, str) or not raw_max.isascii() or not raw_max.isdigit():
            raise ValueError("exp max")
        exp_max = int(raw_max)
        if exp_max <= 0:
            raise ValueError("exp max")
        rows = []
        for qid, target, exp, money, rid in zip(
                TASK_IDS, TARGETS, REWARD_EXP, REWARD_HALO_MONEY, REWARD_IDS):
            raw = task_table[str(qid)]
            name = raw.get("name")
            if (raw.get("id") != str(qid) or raw.get("taskClass") != GROWTH_CLASS
                    or raw.get("taskType") != 59 or raw.get("openModule") != "tenFight"
                    or raw.get("dungeonId") != 1 or str(raw.get("targetId")) != "0"
                    or str(raw.get("targetNum")) != str(target) or raw.get("rewardId") != rid
                    or raw.get("resetType") != 0
                    or not isinstance(name, str) or not name.strip()):
                raise ValueError("growth task")
            reward = reward_table[str(rid)]
            if (reward.get("id") != rid or reward.get("type") != "coin"
                    or _text_list(reward.get("subType")) != ["growthExp", "haloMoney"]):
                raise ValueError("reward shape")
            counts = _text_list(reward.get("count"))
            if len(counts) != 2 or any(not s.isascii() or not s.isdigit() for s in counts):
                raise ValueError("reward counts")
            if (int(counts[0]), int(counts[1])) != (exp, money):
                raise ValueError("reward values")
            rows.append({"id": qid, "name": name, "target": target, "progress_key": "0",
                         "reward_id": rid, "exp": exp, "halo_money": money})
        return {"tasks": tuple(rows), "exp_max": exp_max}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方十绝阵成长任务、奖励或经验上限无法确认，停止")


def _policy_default():
    tables = taskbook._tables("GrowthChallengeTask.json", "Reward.json", "GrowthHelper.json")
    return _policy(*tables)


def _checked_policy(policy):
    try:
        rows = policy["tasks"]
        if type(policy["exp_max"]) is not int or policy["exp_max"] <= 0:
            raise ValueError("exp max")
        if not isinstance(rows, tuple) or len(rows) != len(TASK_IDS):
            raise ValueError("count")
        for qid, target, exp, money, rid, row in zip(
                TASK_IDS, TARGETS, REWARD_EXP, REWARD_HALO_MONEY, REWARD_IDS, rows):
            if (not isinstance(row, dict) or row["id"] != qid or row["target"] != target
                    or row["progress_key"] != "0" or row["exp"] != exp
                    or row["halo_money"] != money or row["reward_id"] != rid
                    or not isinstance(row["name"], str) or not row["name"].strip()):
                raise ValueError("row")
        return policy
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("成长十绝阵：策略资料无效")


def _halo(info, flow):
    halo = info.get("halo")
    if not isinstance(halo, dict):
        _fail(flow, "十绝阵存档资料缺失，停止")
    tickets, money = halo.get("haloRewardCnt"), halo.get("haloMoney")
    if type(tickets) is not int or tickets < 0 or type(money) is not int or money < 0:
        _fail(flow, "十绝阵奖励次数或余额格式异常，停止")
    return tickets, money


def _exp(info, flow, policy):
    value = growth_rules._growth_exp(info, flow)
    if value > policy["exp_max"]:
        _fail(flow, "成长经验超过官方上限，停止")
    return value


def _rows(flow, policy):
    """读取六项任务并验证各自状态、分类与进度的关系。"""
    snapshot = taskbook._quest_list(flow)
    out = {}
    for task in policy["tasks"]:
        qid = task["id"]
        entry = snapshot.get(qid)
        if entry is None:
            out[qid] = {"status": "missing", "value": 0}
            continue
        if entry["taskClass"] != GROWTH_CLASS:
            _fail(flow, "成长十绝阵任务分类异常，停止")
        row, status = entry["row"], entry["status"]
        progress = row.get("progress", {})
        if not isinstance(progress, dict) or any(k != "0" for k in progress):
            _fail(flow, "成长十绝阵任务进度出现范围外字段，停止")
        value = progress.get("0", 0)
        if type(value) is not int or not 0 <= value <= task["target"]:
            _fail(flow, "成长十绝阵任务进度数值异常，停止")
        if status in (2, 3) and value != task["target"]:
            _fail(flow, "成长十绝阵任务状态与进度不一致，停止")
        if status == 1 and value >= task["target"]:
            _fail(flow, "成长十绝阵任务已满额但服务器尚未标为可领，停止且不重试")
        if status == 0 and value != 0:
            _fail(flow, "未接取的成长十绝阵任务带有进度，停止")
        out[qid] = {"status": status, "value": value}
    return out


def _snapshot(flow, info, slot, policy):
    taskbook._refresh(flow, info, slot)
    rows = _rows(flow, policy)
    wallet = taskbook._wallet(flow)
    totals, free, runes = taskbook._inventory(info, flow)
    tickets, money = _halo(info, flow)
    return {"rows": rows, "wallet": wallet, "totals": totals.copy(), "free": copy.deepcopy(free),
            "runes": copy.deepcopy(runes), "exp": _exp(info, flow, policy),
            "tickets": tickets, "money": money}


def _unchanged_rows(rows, before, after):
    return all(after[qid] == before[qid] for qid in rows)


def _report_grant(flow, reply, task, stage):
    give = reply.get("give")
    if give is None:
        return
    if not isinstance(give, list) or not give:
        _fail(flow, stage + "奖励回显格式异常，停止")
    seen = Counter()
    for row in give:
        if not isinstance(row, dict):
            _fail(flow, stage + "奖励记录格式异常，停止")
        kind, subtype, amount = row.get("type"), str(row.get("subType")), row.get("count")
        if type(amount) is not int or amount <= 0:
            _fail(flow, stage + "奖励数量异常，停止")
        if kind == "coin" and subtype in ("growthExp", "haloMoney"):
            seen[("coin", subtype)] += amount
        else:
            _fail(flow, stage + "出现官方任务奖励以外的回显，停止")
    expected = Counter({("coin", "growthExp"): task["exp"],
                        ("coin", "haloMoney"): task["halo_money"]})
    if seen != expected:
        _fail(flow, stage + "奖励回显与官方任务奖励不一致，停止")


def _claim(flow, info, slot, policy, task, state, sleep, totals_gain, money_gain, exp_gain):
    qid = task["id"]
    stage = "%s(%s)领奖" % (task["name"], qid)
    if state["rows"][qid]["status"] != 2:
        _fail(flow, stage + "前任务并非服务器可领状态，停止")
    if state["exp"] + task["exp"] > policy["exp_max"]:
        return None, "exp_cap"
    baseline = taskbook._wallet(flow)
    if baseline != state["wallet"]:
        _fail(flow, stage + "前钱包发生变化，停止")
    before_rows, before_at = state["rows"], state
    reply = _need(flow, "scene.questHandler.commitQuest", {"qId": qid}, stage)
    taskbook._no_consume(flow, reply, stage)
    taskbook._same_wallet(flow, baseline, stage)
    _report_grant(flow, reply, task, stage)
    if sleep:
        sleep(SLEEP)
    after = _snapshot(flow, info, slot, policy)
    if not _unchanged_rows(TASK_IDS, state["rows"], after["rows"]):
        # 只允许目标从可领变为已领；其余任务连状态与进度都必须原样保留。
        others = [i for i in TASK_IDS if i != qid]
        if not _unchanged_rows(others, before_rows, after["rows"]):
            _fail(flow, stage + "后其它成长十绝阵任务发生变化，停止")
    if after["rows"][qid] != {"status": 3, "value": task["target"]}:
        _fail(flow, stage + "后任务未标为已领取，停止且不重发")
    if (after["totals"] != state["totals"] or after["free"] != state["free"]
            or after["runes"] != state["runes"]):
        _fail(flow, stage + "后背包或灵符栏发生变化，停止")
    if after["tickets"] != state["tickets"] or after["wallet"] != baseline:
        _fail(flow, stage + "后奖励次数或钱包发生变化，停止")
    if after["exp"] != state["exp"] + task["exp"]:
        _fail(flow, stage + "后成长经验增量与官方奖励不一致，停止")
    if after["money"] != state["money"] + task["halo_money"]:
        _fail(flow, stage + "后十绝阵币增量与官方奖励不一致，停止")
    gains = Counter(totals_gain)
    gains.update({"growthExp": task["exp"], "haloMoney": task["halo_money"]})
    return (after, gains, money_gain + task["halo_money"], exp_gain + task["exp"]), "claimed"


def _wait(event, timeout, flow, stage):
    if timeout < 0 or not event.wait(timeout):
        _fail(flow, stage + "超时，停止且不重试")


def _online_listener(signals, did):
    def receive(message):
        if not isinstance(message, dict):
            return
        raw = message.get("copyType")
        if type(raw) is int and raw == did or isinstance(raw, str) and raw.isascii() and raw.isdigit() and int(raw) == did:
            signals["online"] = message
            signals["online_event"].set()
    return receive


def _result_listener(signals):
    def receive(message):
        if isinstance(message, dict):
            signals["result"] = message
            signals["result_event"].set()
    return receive


def _team_request(team, route, params, timeout, flow):
    event, box = threading.Event(), {}
    def callback(reply):
        box["reply"] = reply
        event.set()
    try:
        team.request(route, params, callback)
    except Exception:
        _fail(flow, "战斗服请求异常，停止且不重试")
    if timeout < 0 or not event.wait(timeout):
        _fail(flow, route + "响应超时，停止且不重试")
    reply = box.get("reply")
    if not taskbook._ok(reply):
        _fail(flow, route + "未确认成功，停止且不重试")
    return reply


def _battle_once(flow, info, slot, policy, did, signals, client_factory, sleep,
                 timeouts, wallet):
    """完成一次房间、战斗服、结算与领奖；不重试，失败后只尝试释放房间。"""
    uid = str(flow.uid)
    if not uid.isdigit():
        _fail(flow, "当前角色编号异常，停止")
    room_id, team = None, None
    signals.update(online=None, result=None,
                   online_event=threading.Event(), result_event=threading.Event())
    try:
        made = _need(flow, "room.waitingRoomHandler.createWaitingRoom",
                     {"dungeonId": did, "type": "halo"}, "创建十绝阵房间")
        room_id = (made.get("room") or {}).get("roomId") if isinstance(made.get("room"), dict) else None
        if (not isinstance(room_id, (str, int)) or isinstance(room_id, bool)
                or not str(room_id).strip() or type(room_id) is int and room_id <= 0):
            _fail(flow, "创建房间回包缺少房间编号，停止")
        taskbook._no_consume(flow, made, "创建十绝阵房间")
        taskbook._same_wallet(flow, wallet, "创建十绝阵房间")
        prepared = _need(flow, "room.waitingRoomHandler.prepareCreateOnlineCopy",
                         {"roomId": room_id}, "准备十绝阵副本")
        taskbook._no_consume(flow, prepared, "准备十绝阵副本")
        taskbook._same_wallet(flow, wallet, "准备十绝阵副本")
        loaded = _need(flow, "room.waitingRoomHandler.loadingProgress",
                       {"roomId": room_id, "percent": 100, "version": 1}, "加载十绝阵副本")
        taskbook._no_consume(flow, loaded, "加载十绝阵副本")
        taskbook._same_wallet(flow, wallet, "加载十绝阵副本")
        _wait(signals["online_event"], timeouts["online"], flow, "等待十绝阵副本实例")
        message = signals["online"]
        ip, port, inst = message.get("ip"), message.get("port"), message.get("instId")
        if isinstance(port, str) and port.isascii() and port.isdigit():
            port = int(port)
        if (not isinstance(ip, str) or not ip.strip() or type(port) is not int
                or not 1 <= port <= 65535 or not inst
                or isinstance(inst, (dict, list, bool)) or not str(inst).strip()
                or message.get("password") is not None and not isinstance(message.get("password"), str)
                or message.get("cg") is not None and not isinstance(message.get("cg"), str)):
            _fail(flow, "副本实例连接字段异常，停止")
        if client_factory is None:
            from pypomelo.client import PomeloClient
            client_factory = PomeloClient
        try:
            team = client_factory()
        except Exception:
            _fail(flow, "无法建立战斗服客户端，停止且不重试")
        connected = threading.Event()
        try:
            team.connect(ip, port, user={}, handshake_cb=lambda *_: connected.set())
        except Exception:
            _fail(flow, "战斗服连接异常，停止且不重试")
        _wait(connected, timeouts["handshake"], flow, "战斗服握手")
        _team_request(team, "copy.copyHandler.enter", {
            "instId": inst, "playerId": uid, "password": message.get("password"),
            "abnormalFrameNum": 0, "cg": message.get("cg") or "cg1"}, timeouts["team"], flow)
        seat = {"win": True, "uid": uid, "hp": 1000, "hpMax": 1000, "frame": 0,
                "remainTime": 600, "time": 600, "remainHpPercent": 1000}
        _team_request(team, "copy.copyHandler.battleExit", {
            "battleResult": 5,
            "playerInfo": [{"playerId": uid, "hp": 1, "isme": True, "campId": 1,
                            "dead": False, "exit": False, "from": ""}],
            "data": [dict(seat, hp=1000, remainHpPercent=1000, score=1000) for _ in range(3)],
            "frameNum": 0}, timeouts["team"], flow)
        _wait(signals["result_event"], timeouts["result"], flow, "等待十绝阵服务器结算")
        result = signals["result"]
        if not isinstance(result, dict):
            _fail(flow, "十绝阵服务器结算格式异常，不领奖且不重试")
        raw_score = result.get("score")
        if isinstance(raw_score, str) and raw_score.isascii() and raw_score.isdigit():
            raw_score = int(raw_score)
        if (result.get("code") != 200 or result.get("error") or type(raw_score) is not int
                or raw_score < TARGET_SCORE):
            _fail(flow, "服务器未确认达到3000分奖励档，不领奖且不重试")
        reward = _need(flow, "scene.copyHandler.getHaloReward", {}, "领取十绝阵奖励")
        taskbook._no_consume(flow, reward, "领取十绝阵奖励")
        taskbook._same_wallet(flow, wallet, "领取十绝阵奖励")
        if sleep:
            sleep(SLEEP)
        after = _snapshot(flow, info, slot, policy)
        return after, reward
    finally:
        if team is not None:
            try:
                team.disconnect()
            except Exception:
                pass
        if room_id is not None and not getattr(flow, "halted", False):
            try:
                flow.request("room.waitingRoomHandler.exitWaitingRoom", {"roomId": room_id})
            except Exception:
                pass


def _verify_battle(before, after, policy, flow, stage):
    if after["wallet"] != before["wallet"]:
        _fail(flow, stage + "后点券或元宝发生变化，停止")
    if after["tickets"] != before["tickets"] - 1:
        _fail(flow, stage + "后奖励次数未恰好扣减一次，停止且不重试")
    if after["exp"] != before["exp"] or after["runes"] != before["runes"]:
        _fail(flow, stage + "后成长经验或灵符栏发生变化，停止")
    if after["money"] < before["money"]:
        _fail(flow, stage + "后十绝阵币余额减少，停止")
    for qid in before["totals"]:
        if after["totals"].get(qid, 0) < before["totals"][qid]:
            _fail(flow, stage + "后已有背包物品减少，停止")
    for task in policy["tasks"]:
        qid = task["id"]
        old, new = before["rows"][qid], after["rows"][qid]
        if old["status"] != 1:
            if new != old:
                _fail(flow, stage + "后非进行中的成长十绝阵任务发生变化，停止")
            continue
        if new["value"] != old["value"] + 1:
            _fail(flow, stage + "后任务进度未恰好增加一次，停止且不重试")
        expected_status = 2 if new["value"] == task["target"] else 1
        if new["status"] != expected_status:
            _fail(flow, stage + "后任务状态与本次进度不符，停止且不重试")


def run_growth_halo(flow, info, record_index, max_rounds=0, *, sleep=time.sleep,
                    policy=None, client_factory=None, timeouts=None):
    """推进已接取的十绝阵成长任务；max_rounds=0 表示最多用完当前奖励次数。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("成长十绝阵：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("成长十绝阵：存档资料无效")
    if type(max_rounds) is not int or max_rounds not in ROUND_CHOICES:
        raise ValueError("成长十绝阵：本次奖励次数上限无效")
    if client_factory is not None and not callable(client_factory):
        raise ValueError("成长十绝阵：战斗服客户端工厂无效")
    policy = _checked_policy(_policy_default() if policy is None else policy)
    bounds = {"online": ONLINE_TIMEOUT, "result": RESULT_TIMEOUT,
              "handshake": HANDSHAKE_TIMEOUT, "team": TEAM_TIMEOUT}
    if timeouts is not None:
        if not isinstance(timeouts, dict) or set(timeouts) != set(bounds):
            raise ValueError("成长十绝阵：超时设置无效")
        for k, v in timeouts.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or v != v or v == float("inf"):
                raise ValueError("成长十绝阵：超时设置无效")
        bounds = dict(timeouts)
    state = _snapshot(flow, info, record_index, policy)
    # 当前账号六项均已接取；不擅自补接，缺少或尚未接取的入口不产生写入。
    claimed, battles, gains, money_gain, exp_gain = [], 0, Counter(), 0, 0
    signals = {}
    dungeon = None
    if any(state["rows"][qid]["status"] in (1, 2) for qid in TASK_IDS):
        try:
            reply = flow.request("scene.haloHandler.getDungeonId", {})
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "读取当前十绝阵关卡失败，停止且不重发")
        raw = reply.get("dungeonId") if isinstance(reply, dict) else None
        if isinstance(raw, str) and raw.isascii() and raw.isdigit():
            raw = int(raw)
        if not taskbook._ok(reply) or type(raw) is not int or raw <= 0:
            _fail(flow, "服务器未提供有效十绝阵关卡，停止且不重发")
        dungeon = raw
        flow.on("onCreateOnlineCopy", _online_listener(signals, dungeon))
        flow.on("onHaloResult", _result_listener(signals))

    def claim_ready():
        nonlocal state, gains, exp_gain, money_gain
        for task in policy["tasks"]:
            qid = task["id"]
            if state["rows"][qid]["status"] != 2:
                continue
            news, why = _claim(flow, info, record_index, policy, task, state, sleep,
                               gains, money_gain, exp_gain)
            if news is None:
                return why
            state, gains, money_gain, exp_gain = news
            claimed.append(qid)
            print("%s %s %s×%d、%s×%d已核对到账" % (LABEL, task["name"], reward_name("coin", "growthExp"), task["exp"], reward_name("coin", "haloMoney"), task["halo_money"]))
        return "ok"

    held_reason = claim_ready()
    if held_reason != "ok":
        return {"status": held_reason, "battles": battles, "tasks_claimed": tuple(claimed),
                "gains": dict(gains), "exp_gained": exp_gain, "halo_money_gained": money_gain}
    budget = state["tickets"] if max_rounds == 0 else min(max_rounds, state["tickets"])
    status = "no_reward_slots"
    while True:
        active = [qid for qid in TASK_IDS if state["rows"][qid]["status"] == 1]
        if not active:
            status = ("all_eligible_claimed" if any(state["rows"][qid]["status"] == 3 for qid in TASK_IDS)
                      else "no_accepted_tasks")
            break
        if state["tickets"] <= 0:
            status = "no_reward_slots"
            break
        if battles >= budget:
            status = "budget_reached"
            break
        stage = "第%d场十绝阵" % (battles + 1)
        before = state
        # 先把可领任务处理完；额度不足不会进入战斗。
        held_reason = claim_ready()
        if held_reason != "ok":
            status = held_reason
            break
        if claimed and any(state["rows"][qid]["status"] == 2 for qid in TASK_IDS):
            status = "claim_pending"
            break
        if not any(state["rows"][qid]["status"] == 1 for qid in TASK_IDS):
            status = "all_eligible_claimed"
            break
        before = state
        after, reward = _battle_once(flow, info, record_index, policy, dungeon, signals,
                                     client_factory, sleep, bounds, before["wallet"])
        _verify_battle(before, after, policy, flow, stage)
        gained = Counter({pid: amount - before["totals"].get(pid, 0)
                          for pid, amount in after["totals"].items()
                          if amount > before["totals"].get(pid, 0)})
        gain_money = after["money"] - before["money"]
        gains.update(gained)
        gains["haloMoney"] += gain_money
        money_gain += gain_money
        state, battles = after, battles + 1
        print("%s 第%d场服务器结算与存档核对成功；奖励次数 %d→%d，%s增加%d；物品奖励：%s" %
              (LABEL, battles, before["tickets"], after["tickets"], reward_name("coin", "haloMoney"), gain_money, format_items("item", gained) or "无"))
        held_reason = claim_ready()
        if held_reason != "ok":
            status = held_reason
            break
    return {"status": status, "battles": battles, "tasks_claimed": tuple(claimed),
            "gains": dict(gains), "exp_gained": exp_gain, "halo_money_gained": money_gain}
