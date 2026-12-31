"""造梦迷宫活跃：只挑战公开高通关率迷宫，逐局回读进度，满三次后仅领一次奖。"""
from lanyue_reward_names import format_items
from collections import Counter
from fractions import Fraction
import json
import re
import time


TASK_ID = 990020
RANK_TYPE = 100
TARGET = 3 # 官方活跃任务目标，不是每日挑战总上限。
MAX_BATCH_ROUNDS = 99 # 产品单批安全限制，并非游戏每日上限。
MIN_ATTEMPTS = 100
MIN_RATE_PERCENT = 95
WAIT = 30
GAP = 5
MAX_RANK_PAGES = 50
PAGE_SIZE = 8


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[造梦迷宫] " + message)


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


def _policy_from_tables(tasks, rewards):
    try:
        task, reward = tasks[str(TASK_ID)], rewards["10415"]
        if (task.get("id") != TASK_ID or task.get("taskType") != 31
                or task.get("targetNum") != "3" or task.get("resetType") != 1
                or task.get("openModule") != "freeMaze"
                or task.get("perDungeonId") != 3
                or reward.get("id") != 10415 or reward.get("type") != "coin"):
            raise ValueError
        names = [x.strip() for x in reward.get("subType", "").split(",")]
        amounts = [int(x.strip()) for x in reward.get("count", "").split(",")]
        if (not names or len(names) != len(amounts) or len(set(names)) != len(names)
                or any(not x or n <= 0 for x, n in zip(names, amounts))):
            raise ValueError
        return {"task_id": TASK_ID, "target": TARGET, "reward_id": 10415,
                "reward_amounts": dict(zip(names, amounts))}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方配置无法确认迷宫挑战任务或领奖内容，停止")


def _policy():
    from game_version import latest_config_folder
    root = latest_config_folder()
    def load(name):
        return json.loads((root / name).read_text(encoding="utf-8-sig"))
    return _policy_from_tables(load("Liveness.json"), load("Reward.json"))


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


def _reset(info, flow=None):
    settings = info.get("everyDaySetting")
    if not isinstance(settings, dict) or type(settings.get("resetTime")) is not int or settings["resetTime"] <= 0:
        _fail(flow, "每日重置标记缺失或格式异常，停止")
    return settings["resetTime"]


def _quest(flow, policy):
    reply = _read(flow, "scene.questHandler.getQuestList", {}, "读取迷宫挑战任务失败，停止且不重发")
    rows = reply.get("quest")
    if not isinstance(rows, list):
        _fail(flow, "任务列表格式异常，停止")
    from lanyue_wire_values import wire_id_matches
    matches = [row for row in rows if isinstance(row, dict) and wire_id_matches(row.get("id"),policy["task_id"])]
    if len(matches) != 1:
        _fail(flow, "未能唯一识别迷宫挑战任务，停止")
    row = matches[0]
    status, progress = row.get("status"), row.get("progress")
    if type(status) is not int or status not in (0, 1, 2, 3) or not isinstance(progress, dict):
        _fail(flow, "迷宫挑战任务状态或进度格式异常，停止")
    if any(key != "0" for key in progress):
        _fail(flow, "迷宫挑战任务出现了未识别的进度字段，停止")
    if status == 3:
        return status, None
    if "0" in progress:
        count = progress["0"]
        if type(count) is not int or not 0<=count<=10**9 or (status!=2 and count>policy["target"]):
            _fail(flow, "迷宫挑战任务进度数值异常，停止")
    else:
        count = None if status == 2 else 0
    if status == 2 and count is not None and count < policy["target"]:
        _fail(flow, "任务可领奖但进度未达到官方目标，停止且不盲领")
    return status, count


def _rank_candidate(row, own_uid):
    if not isinstance(row, dict):
        return None
    from lanyue_wire_values import wire_uint
    ident, uid, attempts, clears = row.get("_id"), wire_uint(row.get("uid"),1), row.get("inCnt"), row.get("outCnt")
    if (not isinstance(ident, str) or not re.fullmatch(r"[0-9]+_[0-9]", ident)
            or type(uid) is not int or uid <= 0
            or type(attempts) is not int or type(clears) is not int):
        return None
    prefix, suffix = ident.split("_")
    pos = int(suffix)
    if (str(uid) != prefix or (isinstance(own_uid, int) and uid == own_uid)):
        return None
    if attempts < MIN_ATTEMPTS or not 0 <= clears <= attempts or clears * 100 <= attempts * MIN_RATE_PERCENT:
        return None
    return {"uid": uid, "pos": pos, "attempts": attempts, "clears": clears}


def _pick_public(flow, own_uid, rank="rate"):
    if type(own_uid) is not int or own_uid <= 0:
        _fail(flow, "存档缺少有效角色编号，无法排除自己的迷宫，停止零写")
    candidates = {}
    for page in range(1, MAX_RANK_PAGES + 1):
        reply = _read(flow, "scene.userMazeHandler.getRank", {"type": RANK_TYPE, "page": page},
                      "读取公开迷宫榜失败，停止零写或不再重发")
        rows = reply.get("rows")
        if not isinstance(rows, list):
            _fail(flow, "公开迷宫榜格式异常，停止")
        if not rows:
            break
        for row in rows:
            found = _rank_candidate(row, own_uid)
            if found:
                candidates[(found["uid"], found["pos"])] = found
        if len(rows) < PAGE_SIZE:
            break
    ordered = sorted(candidates.values(), key=lambda x: (
        -Fraction(x["clears"], x["attempts"]), -x["attempts"], x["uid"], x["pos"]))
    if rank == "popular":
        ordered.sort(key=lambda x: -x["attempts"])
    # 详情可能在两次读取之间被删除或更新，只有重新核对符合同一高通过率条件的才开局。
    for row in ordered:
        try:
            reply = flow.request("scene.userMazeHandler.getMazeData", {"uid": row["uid"], "pos": row["pos"]})
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "读取公开迷宫详情连接异常，停止且不重发")
        if not isinstance(reply, dict) or not _ok(reply):
            continue
        data = reply.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("data"), str) or not data["data"]:
            continue
        fresh = _rank_candidate(data, own_uid)
        if fresh and (fresh["uid"], fresh["pos"]) == (row["uid"], row["pos"]):
            return fresh
    return None


def _reward_gains(flow, reply, policy):
    raw = reply.get("give")
    if raw is None:
        return Counter()
    if not isinstance(raw, list):
        _fail(flow, "领奖回包奖励格式异常，停止且不重发")
    reported = Counter()
    for row in raw:
        if not isinstance(row, dict) or row.get("type") != "coin":
            _fail(flow, "领奖回包出现未识别的奖励，停止且不重发")
        subtype, count = row.get("subType"), row.get("count")
        if subtype not in policy["reward_amounts"] or type(count) is not int or count <= 0:
            _fail(flow, "领奖回包点数类型或数量异常，停止且不重发")
        reported[subtype] += count
    if reported and any(reported[k] != v for k, v in policy["reward_amounts"].items()):
        _fail(flow, "领奖回包点数与官方配置不一致，停止且不重发")
    return reported


def run(flow, info, record_index, rounds, *, action="auto", rank="rate", sleep=time.sleep, policy=None):
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("造梦迷宫：存档槽位无效")
    if type(rounds) is not int or not 1 <= rounds <= MAX_BATCH_ROUNDS:
        raise ValueError("造梦迷宫：本批挑战次数为1至99次")
    if not isinstance(info, dict):
        raise ValueError("造梦迷宫：存档资料无效")
    if action not in ("auto","play","claim") or rank not in ("rate","popular"):
        raise ValueError("无效迷宫策略")
    policy = policy or _policy()
    if (not isinstance(policy, dict) or policy.get("task_id") != TASK_ID
            or policy.get("target") != TARGET
            or not isinstance(policy.get("reward_amounts"), dict) or not policy["reward_amounts"]):
        raise ValueError("造梦迷宫：任务策略无效")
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

    current = refresh()
    reset_marker = _reset(current, flow)
    status, count = _quest(flow, policy)
    already_claimed = status == 3
    extended = action == "play" or (action == "auto" and rounds > TARGET)
    if status == 3 and not extended:
        print("[造梦迷宫] 今日挑战奖励已领取，跳过，不发送任何游戏写")
        return {"completed": 0, "claimed": False, "already_claimed": True, "reported_points": {}}
    if status == 0:
        print("[造梦迷宫] 当前任务尚未开放，跳过，不发送任何游戏写")
        return {"completed": 0, "claimed": False, "already_claimed": False, "reported_points": {}}
    completed = 0
    effective = policy["target"] if status == 3 or (status == 2 and count is None) else count
    baseline = _wallet(flow)
    from lanyue_wire_values import wire_uint
    own_uid = wire_uint(current.get("uid"),1)
    for attempt in range(0 if action=="claim" else rounds):
        if (effective >= policy["target"] or status == 2) and not extended:
            break
        prior_status = status
        after_goal = effective >= policy["target"] or status in (2,3)
        chosen = _pick_public(flow, own_uid, rank)
        if chosen is None:
            print("[造梦迷宫] 公开榜没有符合条件的公开迷宫（样本量与通过率均已筛选），跳过，不降级、不使用固定样本")
            break
        _same_wallet(flow, baseline, "挑战前")
        if _reset(current, flow) != reset_marker:
            _fail(flow, "挑战前跨过每日重置，停止且不重发")
        began = _read(flow, "scene.userMazeHandler.beginChallenge",
                      {"uid": chosen["uid"], "pos": chosen["pos"]}, "公开迷宫开局未成功或回包异常，停止且不重试")
        _no_consume(flow, began, "迷宫开局")
        _same_wallet(flow, baseline, "迷宫开局")
        print("[造梦迷宫] 已进入公开高通过率迷宫（样本%d，历史通过率%.2f%%），等待结算" % (
            chosen["attempts"], chosen["clears"] * 100.0 / chosen["attempts"]))
        sleep(WAIT)
        ended = _read(flow, "scene.userMazeHandler.endChallenge",
                      {"type": "game pass", "win": True}, "迷宫结算未成功或回包异常，停止且不重发")
        _no_consume(flow, ended, "迷宫结算")
        _same_wallet(flow, baseline, "迷宫结算")
        current = refresh()
        if _reset(current, flow) != reset_marker:
            _fail(flow, "迷宫结算跨过每日重置，停止且不重发")
        status, count = _quest(flow, policy)
        if after_goal:
            # The daily quest stops providing per-round progress after its goal.
            # Verify explicit success, unchanged wallet/reset and stable quest marker;
            # never pretend its saturated counter is a daily challenge total.
            if status != prior_status or status not in (2,3):
                _fail(flow, "任务达标后状态意外变化，停止且不重发")
            completed += 1
            print("[造梦迷宫] 第%d次结算成功：每日任务已达标，钱包和任务状态未变化" % completed)
            if attempt + 1 < rounds:sleep(GAP)
            continue
        expected = effective + 1
        if status == 3:
            _fail(flow, "结算后任务直接显示已领奖，无法核对本次进度与领奖，停止且不重发")
        if count is None:
            if status != 2 or expected < policy["target"]:
                _fail(flow, "结算后任务未给出可核对进度，停止且不重发")
        elif count != expected:
            _fail(flow, "结算后任务进度未恰好增加1，停止且不重发")
        if expected < policy["target"] and status == 2:
            _fail(flow, "任务尚未达到目标却被标记可领，停止且不领奖")
        effective = expected
        completed += 1
        print("[造梦迷宫] 第%d次结算：任务进度%d/%d，钱包点券元宝未变化" % (completed, effective, policy["target"]))
        if effective >= policy["target"] and status != 2:
            _fail(flow, "已确认进度达到目标但任务未转为可领，停止且不盲领")
        if (effective < policy["target"] or extended) and attempt + 1 < rounds:
            sleep(GAP)
    reported = Counter()
    claimed = False
    if status == 2 and action != "play":
        if _reset(current, flow) != reset_marker:
            _fail(flow, "领奖前跨过每日重置，停止且不盲领")
        _same_wallet(flow, baseline, "领奖前")
        committed = _read(flow, "scene.questHandler.commitQuest", {"qId": TASK_ID},
                          "领取迷宫挑战任务奖励未成功或回包异常，停止且不重发")
        _no_consume(flow, committed, "领奖")
        _same_wallet(flow, baseline, "领奖")
        current = refresh()
        if _reset(current, flow) != reset_marker:
            _fail(flow, "领奖后每日重置标记变化，停止且不重发")
        status_after, _ = _quest(flow, policy)
        if status_after != 3:
            _fail(flow, "领奖回包成功但回读任务仍未标记已领，停止且不重发")
        reported = _reward_gains(flow, committed, policy)
        claimed = True
        if reported:
            print("[造梦迷宫] 回读任务已领取；回包点数：" + format_items("coin", reported))
        else:
            print("[造梦迷宫] 回读任务已领取；回包未列点数明细，未核对点数余额")
    if action=="claim" and not claimed and status not in (2,3):
        print("[造梦迷宫] 当前没有可领取的迷宫任务奖励，跳过，不挑战")
    print("[造梦迷宫] 结束：本次结算%d次，奖励%s" % (completed, "已确认领取标记" if claimed else "尚未领取"))
    return {"completed": completed, "claimed": claimed, "already_claimed": already_claimed,
            "reported_points": dict(sorted(reported.items()))}
