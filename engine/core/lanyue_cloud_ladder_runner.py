"""登云梯：按目标进度免费领档位，再使用当日免费投掷与格内赠送投掷。

只处理活动本身的免费次数。每次写前后核对钱包、服务端最终状态和消耗，
不调用购买/补点/再次挑战等付费路由；结果不明或有额外消耗立即停止。
这是协议自动化，不代打战斗，也不承诺随机落点或奖励价值。
"""
from lanyue_reward_names import format_counts, reward_counts, format_reward_rows
import time

THRESHOLDS = (6, 40, 80, 120)
MAX_COUNT = 120
DAILY_FREE_ROLLS = 1
EXTRA_ROLL_EVENT = 1
MODES = ("claim", "roll")
MAX_ROLLS = 2_147_483_647
ROLL_DELAY = 1.2


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[登云梯] " + message)


def _ok(reply):
    return reply.get("code", 200) == 200 and not reply.get("error")


def _no_consume(flow, reply, message):
    rows = reply.get("consume")
    if rows is None:
        return
    if not isinstance(rows, list):
        _fail(flow, "消耗字段格式异常，停止")
    for row in rows:
        if not isinstance(row, dict):
            _fail(flow, "消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, message)


def _read_state(info, flow=None):
    """读取并严格校验领奖进度、免费次数与已领档位。"""
    if not isinstance(info, dict):
        _fail(flow, "存档资料无效，停止")
    ladder = info.get("cloudLadder")
    daily = info.get("everyDaySetting")
    if not isinstance(ladder, dict) or not isinstance(daily, dict):
        _fail(flow, "未返回活动进度或每日次数，停止")
    pos, event = ladder.get("pos"), ladder.get("event")
    used, reward = daily.get("cloudLadderCount"), ladder.get("reward")
    if type(pos) is not int or not 0 <= pos <= MAX_COUNT:
        _fail(flow, "当前进度字段无效，停止")
    if type(event) is not int or event < 0:
        _fail(flow, "当前格子事件字段无效，停止")
    if type(used) is not int or used < 0:
        _fail(flow, "每日投掷计数无效，停止")
    if reward is None:
        reward = {}
    if not isinstance(reward, dict):
        _fail(flow, "已领档位记录格式异常，停止")
    claimed = set()
    for key in reward:
        if type(key) is str and key.isascii() and key.isdigit():
            claimed.add(str(int(key)))
        elif type(key) is int and key >= 0:
            claimed.add(str(key))
        else:
            _fail(flow, "已领档位记录键格式异常，停止")
    return {"pos": pos, "event": event, "used": used, "claimed": frozenset(claimed)}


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
    reply = _read(flow, "connector.roleHandler.getUserInfo", {},
                  "无法核对点券和元宝，停止")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    out = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        out[name] = value
    return out


def _refresh(flow, info, record_index):
    from teacher_trial import enter
    try:
        fresh = enter(flow, record_index)
    except Exception:
        _fail(flow, "刷新活动进度失败，停止")
    if not isinstance(fresh, dict):
        _fail(flow, "刷新活动进度回包无效，停止")
    info.clear()
    info.update(fresh)
    return _read_state(info, flow)


def _same_wallet(flow, baseline):
    if _wallet(flow) != baseline:
        _fail(flow, "点券或元宝余额发生变化，停止后续请求")


def _claim_ready(flow, info, record_index, baseline, state, require_open):
    """只领进度已达到且服务器未标记领取的档位，每领一档都刷新核对。"""
    count = 0
    for index, threshold in enumerate(THRESHOLDS):
        if state["pos"] < threshold or str(index) in state["claimed"]:
            continue
        require_open("RUN_CLOUD_LADDER")
        _same_wallet(flow, baseline)
        reply = _read(flow, "scene.activityHandler.getCloudLadderReward", {"i": index},
                      "档位领奖未确认成功，停止后续请求")
        _no_consume(flow, reply, "档位领奖出现非预期消耗，停止后续请求")
        fresh = _refresh(flow, info, record_index)
        _same_wallet(flow, baseline)
        if fresh["pos"] != state["pos"]:
            _fail(flow, "领奖后进度发生变化，停止后续请求")
        if str(index) not in fresh["claimed"]:
            _fail(flow, "未确认档位已领，停止且不重发")
        state = fresh
        count += 1
        print("[登云梯] 已确认领取 %d 进度档位；回包奖励：%s" % (threshold, format_reward_rows(reply.get("give"))))
    return state, count


def _can_roll(state):
    if state["pos"] >= MAX_COUNT:
        return False
    return state["used"] < DAILY_FREE_ROLLS or state["event"] == EXTRA_ROLL_EVENT


def run(flow, info, record_index, mode, rolls, *, sleep=time.sleep):
    """mode=claim 只领已达标档位；roll 先领奖，再用免费与格内赠送次数。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("登云梯：存档槽位无效")
    if mode not in MODES:
        raise ValueError("登云梯：本轮做法无效")
    if type(rolls) is not int or not 1 <= rolls <= MAX_ROLLS:
        raise ValueError("登云梯：计划投掷次数须为正整数")
    if not isinstance(info, dict):
        raise ValueError("登云梯：存档资料无效")
    from activity_availability import require_open

    require_open("RUN_CLOUD_LADDER")
    state = _refresh(flow, info, record_index)
    baseline = _wallet(flow)
    state, claimed = _claim_ready(flow, info, record_index, baseline, state, require_open)
    done = 0
    if mode == "roll":
        while done < rolls and _can_roll(state):
            require_open("RUN_CLOUD_LADDER")
            _same_wallet(flow, baseline)
            before = state
            reply = _read(flow, "scene.activityHandler.cloudLadder", {},
                          "投掷结果未确认成功，停止且不重发")
            _no_consume(flow, reply, "免费投掷出现非预期消耗，停止后续请求")
            state = _refresh(flow, info, record_index)
            _same_wallet(flow, baseline)
            after = state
            if (after["pos"], after["event"], after["used"], after["claimed"]) == (
                    before["pos"], before["event"], before["used"], before["claimed"]):
                _fail(flow, "投掷后未确认进度变化，停止且不重发")
            if after["used"] < before["used"]:
                _fail(flow, "每日投掷计数异常回退，停止后续请求")
            done += 1
            print("[登云梯] 免费投掷 %d/%d 已核对，当前进度 %d；格子奖励：%s" % (done, rolls, after["pos"], format_reward_rows(reply.get("give"))))
            state, extra = _claim_ready(flow, info, record_index, baseline, state, require_open)
            claimed += extra
            if state["pos"] >= MAX_COUNT:
                print("[登云梯] 已到本期最高进度档位，停止")
                break
            if done < rolls and _can_roll(state):
                sleep(ROLL_DELAY)
    if claimed == 0 and done == 0:
        print("[登云梯] 当前没有可领档位或免费投掷机会，跳过，不发送游戏写请求")
    return {"claimed": claimed, "rolls": done}
