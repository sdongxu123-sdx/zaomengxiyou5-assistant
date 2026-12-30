"""周末在线奖励（活动 230）：周五/六/日按在线时长领取 6 档，只提交 status=2。"""
import re
import time
from datetime import datetime, timezone, timedelta

import activity_availability
import game_config
import item_labels
import stop_control

KEY = "RUN_WEEKEND_ONLINE"
ACTIVITY_ID = 230
TIER_IDS = (960001, 960002, 960003, 960004, 960005, 960006)
CUMULATIVE_ID = 960006
CLAIM_TIERS = TIER_IDS[:-1]
WAIT_BUDGET = 180
# 「等待在线时长」：最远的第5档要在线 20 分钟，预算留到 30 分钟，超时只截断等待
WAIT_BUDGET_LONG = 1800
SLEEP = 2
ZONE = timezone(timedelta(hours=8))

_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<br\s*/?>", re.I)
_clock = {"server": None, "wall": None}


def server_now(info=None):
    """entry 下发的 serverTime（毫秒）转北京时间。

    只在第一次拿到 serverTime 时对表，之后按本机流逝时间推算，避免收尾时
    还拿登录那一刻的时间判断开放日（跨零点会判错）。
    """
    if _clock["server"] is None:
        value = (info or {}).get("serverTime")
        try:
            _clock["server"] = int(value) / 1000.0
            _clock["wall"] = time.time()
        except (TypeError, ValueError, OverflowError):
            pass
    if _clock["server"] is not None:
        return datetime.fromtimestamp(
            _clock["server"] + (time.time() - _clock["wall"]), tz=ZONE)
    return datetime.now(ZONE)


def open_reason(info=None):
    return activity_availability.weekday_reason(KEY, now=server_now(info))


def is_open(info=None):
    return not open_reason(info)


def tier_rows():
    table = game_config.table("OnlineReward")
    rows = {}
    for qid in TIER_IDS:
        row = table.get(str(qid))
        if isinstance(row, dict):
            rows[qid] = row
    return rows


def _plain(text):
    text = _BREAK.sub("；", str(text or ""))
    text = _TAG.sub("", text)
    return re.sub(r"\s+", " ", text).strip("； ")


def reward_text(row):
    if not isinstance(row, dict):
        return ""
    buff = str(row.get("buffDescribe") or "").strip()
    if buff and buff != "-1":
        return _plain(buff)
    reward = game_config.table("Reward").get(str(row.get("rewardId") or ""))
    if not isinstance(reward, dict):
        return ""
    subs = [s.strip() for s in str(reward.get("subType") or "").split(",") if s.strip()]
    counts = [c.strip() for c in str(reward.get("count") or "").split(",") if c.strip()]
    parts = []
    for index, sub in enumerate(subs):
        count = counts[index] if index < len(counts) else "1"
        parts.append("%s×%s" % (item_labels.reward_name(sub), count))
    return "、".join(parts)


def tier_label(qid, row=None):
    row = row or {}
    desc = str(row.get("describe") or "").strip()
    suffix = "(%s)" % desc if desc else ""
    if qid == CUMULATIVE_ID:
        return "累计档" + suffix
    return "第%d档%s" % (TIER_IDS.index(qid) + 1, suffix)


def _status(quest):
    try:
        return int((quest or {}).get("status") or 0)
    except (TypeError, ValueError):
        return 0


def remaining_seconds(qid, row, quest):
    if qid == CUMULATIVE_ID or not isinstance(row, dict) \
            or not isinstance(quest, dict):
        return None
    try:
        target = int(row.get("targetNum") or 0)
        target_id = str(row.get("targetId") if row.get("targetId") is not None else "0")
        current = int((quest.get("progress") or {}).get(target_id) or 0)
    except (TypeError, ValueError):
        return None
    return max(0, target - current)


def _duration(seconds):
    seconds = max(0, int(seconds))
    minutes, rest = divmod(seconds, 60)
    return "%d分%02d秒" % (minutes, rest) if minutes else "%d秒" % rest


def _sleep(seconds):
    """分段等待；长等待期间用户点「停止」就结束等待，返回 False。"""
    end = time.time() + seconds
    while True:
        left = end - time.time()
        if left <= 0:
            return True
        if stop_control.requested():
            print("[周末在线] 收到停止请求，结束等待")
            return False
        time.sleep(min(left, 5))


def _match(quests):
    matched = {}
    for quest in quests or []:
        if not isinstance(quest, dict):
            continue
        try:
            qid = int(quest.get("id"))
        except (TypeError, ValueError):
            continue
        if qid in TIER_IDS:
            matched[qid] = quest
    return matched


def _claimed_count(matched):
    return sum(1 for qid in CLAIM_TIERS if _status(matched.get(qid)) == 3)


def _read(flow):
    try:
        reply = flow.request("scene.questHandler.getQuestList", {})
    except Exception as exc:
        print("[周末在线] 读取任务失败：%s" % exc)
        return None
    if not isinstance(reply, dict):
        print("[周末在线] 读取任务失败：回包格式异常")
        return None
    if reply.get("code") != 200 or reply.get("error"):
        print("[周末在线] 读取任务失败：%s" % (reply.get("error") or reply.get("code")))
        return None
    return _match(reply.get("quest") or [])


def _apply_reply(matched, qid, reply):
    current = dict(matched.get(qid) or {"id": qid})
    quest = reply.get("quest")
    if isinstance(quest, dict):
        current.update(quest)
    # 客户端领完自己把该条标成已领，服务器回包里的 status 不一定是即时值
    current["status"] = 3
    matched[qid] = current
    for new in reply.get("newQuest") or []:
        if not isinstance(new, dict):
            continue
        try:
            new_id = int(new.get("id"))
        except (TypeError, ValueError):
            continue
        if new_id in TIER_IDS:
            matched[new_id] = new


def _claim_one(flow, matched, qid, rows, claimed, attempted, force=False):
    """提交一档；force=True 时连 status=1 也提交，触发服务器结算本局在线时长。"""
    if qid in attempted:
        return False
    if _status(matched.get(qid)) != 2 and not force:
        return False
    if qid == CUMULATIVE_ID and _claimed_count(matched) < len(CLAIM_TIERS):
        return False
    row = rows.get(qid)
    label = tier_label(qid, row)
    attempted.add(qid)
    try:
        reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
    except Exception as exc:
        print("[周末在线] %s WARN 领取异常(不重试)：%s" % (label, exc))
        return False
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        reason = (reply.get("error") or reply.get("code")) \
            if isinstance(reply, dict) else reply
        print("[周末在线] %s WARN 未领到：%s" % (label, reason))
        return False
    configured = reward_text(row)
    actual = item_labels.give_text(reply.get("give")) if reply.get("give") else ""
    is_buff = (row or {}).get("buffDescribe") not in (None, "", "-1")
    print("[周末在线] %s 领取：%s" % (label, configured if is_buff else (actual or configured or "无")))
    claimed.append(qid)
    _apply_reply(matched, qid, reply)
    time.sleep(SLEEP)
    return True


def _claim_batch(flow, matched, rows, claimed, attempted):
    for qid in TIER_IDS:
        if _status(matched.get(qid)) != 2 or qid in attempted:
            continue
        if qid == CUMULATIVE_ID and _claimed_count(matched) < len(CLAIM_TIERS):
            continue
        _claim_one(flow, matched, qid, rows, claimed, attempted)
    return claimed


def _next_waiting(matched, claimed=()):
    for qid in CLAIM_TIERS:
        if qid in claimed:
            continue
        if _status(matched.get(qid)) == 1:
            return qid
    return None


def _refresh(flow, matched):
    fresh = _read(flow)
    if fresh is None:
        return False
    matched.clear()
    matched.update(fresh)
    return True


def _claim_cumulative(flow, matched, rows, claimed, attempted):
    """5 档齐后兜底领累计档；服务器把 960006 刷成可领有延迟。

    等待循环只盯 960001-960005，5 档一齐就退出；此时累计档在服务器上
    可能还是 status=1，_claim_batch 只领 status=2，就会漏掉需要手动补领。
    这里对累计档也走强制提交，触发服务器结算，最多重试 3 次。
    """
    for _ in range(3):
        if _status(matched.get(CUMULATIVE_ID)) == 3:
            return True
        if _claimed_count(matched) < len(CLAIM_TIERS):
            return False
        attempted.discard(CUMULATIVE_ID)
        if _claim_one(flow, matched, CUMULATIVE_ID, rows, claimed,
                      attempted, force=True):
            if not _refresh(flow, matched):
                return False
            continue
        # 提交被拒：等一拍再试，服务器可能还没把累计档置为可领
        time.sleep(SLEEP)
    return _status(matched.get(CUMULATIVE_ID)) == 3


def _session_elapsed(flow):
    """本局已在线秒数；daily_auto 进档时写入 flow.session_start。"""
    start = getattr(flow, "session_start", None)
    return int(time.monotonic() - start) if start else 0


def _finalize(flow, matched, rows, claimed, attempted, budget=WAIT_BUDGET):
    """补领并按预算等待；返回是否被「停止」请求打断。"""
    if _refresh(flow, matched):
        _claim_batch(flow, matched, rows, claimed, attempted)

    waited = 0
    probes = {}
    while waited < budget:
        qid = _next_waiting(matched, claimed)
        if qid is None:
            break
        row = rows.get(qid)
        remaining = remaining_seconds(qid, row, matched.get(qid))
        if remaining is None:
            break
        # getQuestList 的进度只含往日已结算时长，本局在线要等领奖时才计入。
        need = max(0, remaining - _session_elapsed(flow))
        if need <= 0 and probes.get(qid, 0) < 2:
            probes[qid] = probes.get(qid, 0) + 1
            if qid in attempted:
                attempted.discard(qid)
            if _claim_one(flow, matched, qid, rows, claimed, attempted, force=True):
                if not _refresh(flow, matched):
                    break
                _claim_batch(flow, matched, rows, claimed, attempted)
                continue
            if probes[qid] >= 2:
                break
            # 服务器没按本局在线结算时，退回已结算口径再等一轮
            need = remaining
            if need <= 0:
                break
        if need <= 0:
            break
        if need + 1 > budget - waited:
            break
        label = tier_label(qid, row)
        print("[周末在线] %s 还差%s，等待后领取" % (label, _duration(need)))
        pause = need + 1
        if not _sleep(pause):
            return True
        waited += pause
        if not _refresh(flow, matched):
            break
        _claim_batch(flow, matched, rows, claimed, attempted)
    # 5 档已齐但累计档还没刷成可领时，这里兜底强制领取
    _claim_cumulative(flow, matched, rows, claimed, attempted)
    return False


def _summary(matched, claimed, final, wait_online=False, stopped=False, flow=None):
    done = _claimed_count(matched)
    cumulative = _status(matched.get(CUMULATIVE_ID))
    if done >= len(CLAIM_TIERS) and cumulative == 3:
        print("[周末在线] %s领取%d档；5档与累计奖励已完成"
              % ("本次" if final else "首轮", len(claimed)))
        return
    qid = _next_waiting(matched, claimed)
    remaining = remaining_seconds(qid, tier_rows().get(qid), matched.get(qid)) \
        if qid is not None else None
    if remaining is not None and flow is not None:
        remaining = max(0, remaining - _session_elapsed(flow))
    if qid is not None and remaining is not None and remaining > 0:
        tail = "下一档%s还差%s" % (tier_label(qid, tier_rows().get(qid)), _duration(remaining))
        if final:
            if stopped:
                tail += "，收到停止请求"
            else:
                tail += "，已达等待上限" if wait_online else "，本次不等待"
    elif qid is not None:
        tail = "下一档%s待服务器刷新" % tier_label(qid, tier_rows().get(qid))
    else:
        tail = "已领%d/%d" % (done, len(CLAIM_TIERS))
    print("[周末在线] %s领取%d档；%s%s"
          % ("本次" if final else "首轮", len(claimed), tail,
             "" if final else "，收尾再补"))


def run(flow, info=None, final=False, wait_online=False):
    """领取周末在线奖励。

    final=True 时补领并按预算等待；wait_online=True（只在收尾用）时按在线时长
    一直等到 5 档与累计都领完，最多等 WAIT_BUDGET_LONG 秒。
    """
    reason = open_reason(info)
    if reason:
        print("[周末在线] %s，跳过" % reason)
        return 0
    rows = tier_rows()
    matched = _read(flow)
    if matched is None:
        return 0
    if not matched:
        print("[周末在线] 任务列表没有 960001–960006，活动可能未下发，跳过")
        return 0
    claimed, attempted = [], set()
    _claim_batch(flow, matched, rows, claimed, attempted)
    stopped = False
    if final:
        stopped = _finalize(flow, matched, rows, claimed, attempted,
                            WAIT_BUDGET_LONG if wait_online else WAIT_BUDGET)
    _summary(matched, claimed, final, wait_online, stopped, flow)
    return len(claimed)
