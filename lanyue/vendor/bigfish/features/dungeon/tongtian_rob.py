"""通天河抢船与派船：抢船 10 秒刷新候选、海舰优先、首分钟等待、战斗中短间隔重试，
抢到一艘后继续抢下一艘直到今日次数用完或总超时；派船前若上一艘已到港则先领奖再发。"""

import argparse
import json
import time
import os
import sys
from datetime import datetime
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import events  # noqa: E402

FIRST_AREA_SECONDS = 60
LAST_AREA_SECONDS = 240
LIST_INTERVAL_SECONDS = 10
BUSY_RETRY_SECONDS = 0.2
ROBBED_MAX = 2
DAILY_MAX = 4
ESCORT_MAX = 3
FREE_REFRESH_MAX = 5
SHIP_NAMES = {1: "木舟", 2: "宝船", 3: "银帆", 4: "海舰"}


class RiverClosed(RuntimeError):
    pass


def emit(kind, payload):
    """kind 是完整事件名（TT_STATE/TT_RESULT/TT_ERROR），标记形如 __TT_STATE__{json}。"""
    events.emit(kind, payload)


def _result(action, ok, text, applied=False, sent=False, rounds=None, raw=None):
    return {"action": action, "ok": bool(ok), "applied": bool(applied),
            "sent": bool(sent), "text": text, "rounds": rounds or [], "raw": raw}


def _error(response):
    if not isinstance(response, dict):
        return str(response)
    if response.get("error"):
        return str(response["error"])
    if response.get("code") not in (None, 200):
        return str(response.get("message") or response.get("code"))
    return ""


def _is_busy(response):
    detail = json.dumps(response, ensure_ascii=False) if isinstance(response, dict) else str(response)
    return "战斗" in detail or "交战" in detail or "busy" in detail.lower()


def _ships(response, level, power, own_uid):
    now_ms = int(response.get("serverTime") or time.time() * 1000)
    candidates = []
    for raw in response.get("list") or []:
        try:
            ship = json.loads(raw) if isinstance(raw, str) else raw
            uid = int(ship["uid"])
            user = ship["userdata"]
            other_level = int(user["level"])
            other_power = float(user["fightPower"])
            if str(uid) == str(own_uid) or abs(level - other_level) > 10 or other_power <= 0:
                continue
            if min(power, other_power) / max(power, other_power) < 0.6:
                continue
            start_ms = int(ship["startTime"])
            end_ms = int(ship["endTime"])
            if end_ms - now_ms <= LAST_AREA_SECONDS * 1000:
                continue
            robbed = ship.get("robEvents") or []
            if isinstance(robbed, str):
                robbed = json.loads(robbed)
            if len(robbed) >= ROBBED_MAX:
                continue
            candidates.append({"uid": uid, "tier": int(ship["goodId"]) % 1000,
                               "robbed": len(robbed), "start_ms": start_ms,
                               "end_ms": end_ms, "now_ms": now_ms})
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
    # 大船优先；同档优先完整的两次被抢机会；再选最早脱离保护期的船。
    candidates.sort(key=lambda x: (-x["tier"], x["robbed"], x["start_ms"]))
    return candidates


def _wait_until_ready(ship, deadline):
    ready_at = ship["start_ms"] / 1000 + FIRST_AREA_SECONDS + 1
    server_offset = ship["now_ms"] / 1000 - time.time()
    wait = ready_at - (time.time() + server_offset)
    if wait > 0:
        print("[%s档] 首分钟保护中，等待约 %.1f 秒" % (ship["tier"], wait), flush=True)
        time.sleep(min(wait, max(0, deadline - time.monotonic())))


def _attack(flow, ship, deadline):
    """打一艘船；返回 (是否抢到, 给人看的结果, 最后一条回包)。"""
    _wait_until_ready(ship, deadline)
    if time.monotonic() >= deadline:
        return False, "等待时间已到", None
    # 同一目标战斗中且尚有两次被抢机会时，每秒重试，直到有效时段结束或用户设定超时。
    retry_until = deadline
    server_offset_ms = ship["now_ms"] - time.time() * 1000
    first_error = None
    next_check = time.monotonic() + LIST_INTERVAL_SECONDS
    waiting_since = time.monotonic()
    attempts = 0
    last_reply = None
    while time.monotonic() < retry_until:
        if time.monotonic() >= next_check:
            state = flow.request("scene.tongtianHandler.getEscortList", {})
            last_reply = state
            detail = _error(state)
            if detail:
                print("[目标刷新] %s；停止重试此船" % detail, flush=True)
                if '暂未开放' in detail or '未开启' in detail:
                    raise RiverClosed(detail)
                return False, "目标刷新失败：%s" % detail, state
            if not isinstance(state, dict) or 'list' not in state:
                print("[目标刷新] 列表资料不完整；重新选船", flush=True)
                return False, "目标列表资料不完整", state
            target = None
            for raw in state.get('list') or []:
                try:
                    row = json.loads(raw) if isinstance(raw, str) else raw
                    if str(row.get('uid')) == str(ship['uid']):
                        target = row
                        break
                except (ValueError, TypeError, AttributeError):
                    continue
            if target is None:
                print("[目标刷新] 此船已不在列表，重新选船", flush=True)
                return False, "目标已离开列表", state
            try:
                events = target.get('robEvents') or []
                if isinstance(events, str): events = json.loads(events)
                if not isinstance(events, list): raise ValueError('robEvents')
                remaining = max(0, ROBBED_MAX - len(events))
                now_ms = int(state.get('serverTime') or time.time() * 1000)
                end_ms = int(target['endTime'])
            except (KeyError, ValueError, TypeError):
                print("[目标刷新] 此船状态无法确认，重新选船", flush=True)
                return False, "目标状态无法确认", state
            if remaining == 0:
                print("[目标刷新] 剩余被抢机会0，停止重试并重新选船", flush=True)
                return False, "目标剩余被抢机会为 0", state
            if end_ms - now_ms <= LAST_AREA_SECONDS * 1000:
                print("[目标刷新] 此船进入末段保护区，重新选船", flush=True)
                return False, "目标进入末段保护区", state
            ship['robbed'] = len(events)
            ship['end_ms'] = end_ms
            server_offset_ms = now_ms - time.time() * 1000
            print("[抢船等待] 已等待%d秒，已请求%d次，最新剩余被抢机会%d" %
                  (time.monotonic()-waiting_since, attempts, remaining), flush=True)
            next_check = time.monotonic() + LIST_INTERVAL_SECONDS
            if ship['robbed'] != 0:
                print("[目标刷新] 已不足两次被抢机会，按原策略重新选船", flush=True)
                return False, "目标已不足两次被抢机会", state
        if time.time() * 1000 + server_offset_ms >= ship["end_ms"] - LAST_AREA_SECONDS * 1000:
            print("[抢船等待] 此船进入末段保护区，停止重试", flush=True)
            return False, "目标进入末段保护区", last_reply
        response = flow.request("scene.tongtianHandler.beginAttack", {"targetId": ship["uid"]})
        last_reply = response
        attempts += 1
        error = _error(response)
        if '暂未开放' in error or '未开启' in error:
            raise RiverClosed(error)
        if not error and isinstance(response, dict) and response.get("escortData"):
            rid = response["escortData"].get("uid") or ship["uid"]
            print("[%s档] 已进入抢船战斗；等待结算" % ship["tier"], flush=True)
            time.sleep(25)
            finish = flow.request("scene.tongtianHandler.endAttack", {"targetId": rid, "win": 1})
            print("[抢船结算] code=%s error=%s" %
                  ((finish or {}).get("code"), (finish or {}).get("error")), flush=True)
            if isinstance(finish, dict) and finish.get("give"):
                print("[抢船奖励] %s" % json.dumps(finish["give"], ensure_ascii=False), flush=True)
            detail = _error(finish)
            if detail:
                return False, "抢船结算失败：%s" % detail, finish
            text = "已抢到 %d 档船" % ship["tier"]
            if isinstance(finish, dict) and finish.get("give"):
                text += "，奖励已入账"
            return True, text, finish
        if first_error != error:
            print("[抢船请求] %s" % (error or response), flush=True)
            first_error = error
        if ship["robbed"] != 0 or not _is_busy(response):
            return False, error or "服务器未接受抢船请求", response
        time.sleep(BUSY_RETRY_SECONDS)
    print("[抢船等待] 本轮等待时间已到，停止重试", flush=True)
    return False, "本轮等待时间已到", last_reply


def _active_escort(info):
    escort = (info.get("tongtianRiver") or {}).get("escortData")
    if isinstance(escort, str):
        escort = json.loads(escort)
    return escort if isinstance(escort, dict) and escort.get("uid") else None


def _quota(daily, key, total):
    """有 everyDaySetting 但缺这个键时按 0 次已用算；整个字典缺失才算未知。"""
    if not isinstance(daily, dict):
        return {"used": None, "left": None, "total": total, "known": False}
    used = int(daily.get(key) or 0)
    return {"used": used, "left": max(0, total - used), "total": total, "known": True}


def state_payload(info, slot, phase="prefetch"):
    """把这次进档已拿到的通天河状态整理成页面直接可用的形状；不发请求。"""
    info = info if isinstance(info, dict) else {}
    player = info.get("p1") or {}
    daily = info.get("everyDaySetting")
    river = info.get("tongtianRiver") or {}
    tier = int(river.get("goodId") or 0) % 1000
    server_ms = int(info.get("serverTime") or time.time() * 1000)
    escort = _active_escort(info)
    escort_state = None
    if escort:
        escort_tier = int(escort.get("goodId") or 0) % 1000
        start_ms = int(escort.get("startTime") or 0)
        end_ms = int(escort.get("endTime") or 0)
        total_sec = int(escort.get("escortTime") or 0)
        if not total_sec and end_ms > start_ms:
            total_sec = (end_ms - start_ms) // 1000
        remain = max(0, round((end_ms - server_ms) / 1000)) if end_ms else 0
        escort_state = {
            "tier": escort_tier,
            "name": SHIP_NAMES.get(escort_tier, "船"),
            "startMs": start_ms,
            "endMs": end_ms,
            "totalSec": total_sec,
            "remainSec": remain,
            "arrived": remain <= 0,
        }
    return {
        "slot": int(slot),
        "phase": phase,
        "roles": [str(info[key]["name"]) for key in ("p1", "p2")
                  if isinstance(info.get(key), dict) and info[key].get("name")],
        "ship": {"tier": tier, "name": SHIP_NAMES.get(tier, "未知"),
                 "goodType": int(river.get("goodType") or 0),
                 "known": tier in SHIP_NAMES},
        "quotas": {
            "refresh": _quota(daily, "tongtianRiverEscortRefreshNum", FREE_REFRESH_MAX),
            "escort": _quota(daily, "tongtianRiverEscortNum", ESCORT_MAX),
            "rob": _quota(daily, "tongtianRiverRobNum", DAILY_MAX),
        },
        "escort": escort_state,
        "level": int(player.get("level") or 0),
        "power": int(float(player.get("fightPower") or 0)),
        "serverTime": server_ms,
        "scannedAt": datetime.now().strftime("%H:%M:%S"),
        "known": bool(player.get("level")),
    }


def _reentry(flow, slot):
    """重新进一次档，拿最新 info 用于操作后核对与刷新面板。"""
    result = flow.request("connector.entryHandler.entry",
                          {"index": slot, "userAgent": flow.user_agent})
    return (result or {}).get("info") or {}


def _verify_result(action, after, result):
    """服务器接受了写操作时，再用重进档的 info 核对一次，不把接受当成已完成。"""
    if not result.get("ok") or not after:
        return
    if action == "escort" and not _active_escort(after):
        result["ok"] = False
        result["text"] += "；但重进档没看到在途船，请到游戏内确认"
    elif action == "reward" and _active_escort(after):
        result["ok"] = False
        result["text"] += "；但重进档仍看到在途/待领奖的船，请到游戏内确认"


def _single_action(flow, info, action, slot):
    if not (info.get("p1") or {}).get("level"):
        print("[槽%d] 没有可用角色，停止" % slot, flush=True)
        return _result(action, False, "槽%d 没有可用角色" % slot)

    daily = info.get("everyDaySetting") or {}
    active = _active_escort(info)
    ship_state = info.get("tongtianRiver") or {}
    tier = int(ship_state.get("goodId") or 0) % 1000
    good_type = int(ship_state.get("goodType") or 0)
    used_refresh = int(daily.get("tongtianRiverEscortRefreshNum") or 0)

    if action == "status":
        used_escort = int(daily.get("tongtianRiverEscortNum") or 0)
        body = ("材料组 %d，当前 %s（%d档）；今日免费刷新剩余 %d/%d，发船剩余 %d/%d" %
                (good_type, SHIP_NAMES.get(tier, "未知"), tier,
                 max(0, FREE_REFRESH_MAX - used_refresh), FREE_REFRESH_MAX,
                 max(0, ESCORT_MAX - used_escort), ESCORT_MAX))
        print("[槽%d 船档] %s" % (slot, body), flush=True)
        text = "槽%d：%s" % (slot, body)
        if active:
            end_ms = int(active.get("endTime") or 0)
            server_ms = int(info.get("serverTime") or time.time() * 1000)
            remaining = max(0, round((end_ms - server_ms) / 1000))
            escort_text = ("%s，约剩 %d 秒%s" %
                           (SHIP_NAMES.get(int(active.get("goodId") or 0) % 1000, "船"),
                            remaining, "，可以领奖" if remaining == 0 else ""))
            print("[槽%d 护送] %s" % (slot, escort_text), flush=True)
            text += "；护送：" + escort_text
        return _result(action, True, text)

    if action in ("refresh", "upgrade"):
        if active:
            text = "已有正在护送或待领奖的船，停止"
            print("[槽%d 刷新] %s" % (slot, text), flush=True)
            return _result(action, False, text)
        rounds = []
        sent = applied = False
        reply = None
        while used_refresh < FREE_REFRESH_MAX and tier < 4:
            reply = flow.request("scene.tongtianHandler.freshEscortGood", {})
            sent = True
            detail = _error(reply)
            if detail:
                text = "停止：%s" % detail
                print("[槽%d 刷新] %s" % (slot, text), flush=True)
                rounds.append({"ok": False, "sent": True, "text": text})
                return _result(action, False, "免费刷新未成功：%s" % detail,
                               applied, sent, rounds, reply)
            updated = reply.get("tongtianRiver") or {}
            if "goodId" not in updated:
                text = "回包缺少新船档，停止"
                print("[槽%d 刷新] %s" % (slot, text), flush=True)
                rounds.append({"ok": False, "sent": True, "text": text})
                return _result(action, False, text, applied, sent, rounds, reply)
            tier = int(updated["goodId"]) % 1000
            applied = True
            updated_daily = reply.get("everyDaySetting") or {}
            used_refresh = int(updated_daily.get("tongtianRiverEscortRefreshNum") or (used_refresh + 1))
            text = ("当前 %s（%d档），今日免费刷新剩余 %d/%d" %
                    (SHIP_NAMES.get(tier, "未知"), tier,
                     max(0, FREE_REFRESH_MAX - used_refresh), FREE_REFRESH_MAX))
            print("[槽%d 刷新] %s" % (slot, text), flush=True)
            rounds.append({"ok": True, "sent": True, "text": text})
            if action == "refresh":
                return _result(action, True, "免费刷新完成：" + text,
                               True, True, rounds, reply)
        text = "已达海舰最高档" if tier >= 4 else "今日免费次数已用完"
        print("[槽%d 刷新] %s" % (slot, text), flush=True)
        return _result(action, True, text, applied, sent, rounds, reply)

    if action == "escort":
        if int(daily.get("tongtianRiverEscortNum") or 0) >= ESCORT_MAX:
            text = "今日护送次数已用完"
            print("[槽%d 发船] %s" % (slot, text), flush=True)
            return _result(action, False, text)
        claimed = False
        if active:
            server_ms = int(info.get("serverTime") or time.time() * 1000)
            remaining = (int(active.get("endTime") or 0) - server_ms) / 1000
            if remaining > 0:
                text = "船还需约%d秒到达" % round(remaining)
                print("[槽%d 发船] %s，暂不发新船" % (slot, text), flush=True)
                return _result(action, False, text)
            claim = flow.request("scene.tongtianHandler.getReward", {})
            detail = _error(claim)
            if detail:
                text = "领奖未成功：%s" % detail
                print("[槽%d 领奖] %s" % (slot, text), flush=True)
                return _result(action, False, text, False, True, [], claim)
            claimed = True
            gave = "，奖励已入账" if isinstance(claim, dict) and claim.get("give") else ""
            print("[槽%d 领奖] 上一艘船已领奖%s" % (slot, gave), flush=True)
        reply = flow.request("scene.tongtianHandler.escort", {})
        sent = True
    elif action == "reward":
        if not active:
            text = "当前没有待领取的船"
            print("[槽%d 领奖] %s" % (slot, text), flush=True)
            return _result(action, False, text)
        server_ms = int(info.get("serverTime") or time.time() * 1000)
        remaining = (int(active.get("endTime") or 0) - server_ms) / 1000
        if remaining > 0:
            text = "船还需约%d秒到达" % round(remaining)
            print("[槽%d 领奖] %s" % (slot, text), flush=True)
            return _result(action, False, text)
        reply = flow.request("scene.tongtianHandler.getReward", {})
        sent = True
    else:
        raise ValueError(action)
    reply = reply if isinstance(reply, dict) else {"error": str(reply)}
    label = "发船" if action == "escort" else "领奖"
    print("[槽%d %s] code=%s error=%s" %
          (slot, label, reply.get("code"), reply.get("error")), flush=True)
    if reply.get("give"):
        print("[到账] %s" % json.dumps(reply["give"], ensure_ascii=False), flush=True)
    detail = _error(reply)
    if detail:
        return _result(action, False, "%s未成功：%s" % (label, detail),
                       False, sent, [], reply)
    text = ("已先领奖，再发船成功" if action == "escort" and claimed
            else "%s成功" % label)
    if reply.get("give"):
        text += "，奖励已入账"
    return _result(action, True, text, True, sent, [], reply)


def _rob(flow, info, slot, max_wait_seconds, sea_only):
    player = info.get("p1") or {}
    if not player.get("level") or not player.get("fightPower"):
        print("[槽%d 抢船] 没有可用角色或战力，停止" % slot, flush=True)
        return _result("rob", False, "槽%d 没有可用角色或战力" % slot)
    level = int(player["level"])
    power = float(player["fightPower"])
    own_uid = info.get("uid") or player.get("uid")
    used = int((info.get("everyDaySetting") or {}).get("tongtianRiverRobNum") or 0)
    if used >= DAILY_MAX:
        print("[槽%d 抢船] 今日 %d 次已用完" % (slot, DAILY_MAX), flush=True)
        return _result("rob", False, "今日 %d 次抢船已用完" % DAILY_MAX)
    deadline = time.monotonic() + max_wait_seconds
    rejected = set()
    rounds = []
    quota_hit = False
    while time.monotonic() < deadline and used < DAILY_MAX:
        started = time.monotonic()
        response = flow.request("scene.tongtianHandler.getEscortList", {})
        error = _error(response)
        if error:
            print("[刷新列表] %s" % error, flush=True)
            if '暂未开放' in error or '未开启' in error:
                raise RiverClosed(error)
        else:
            ships = _ships(response, level, power, own_uid)
            available = [s for s in ships if s["uid"] not in rejected
                         and (not sea_only or s["tier"] == 4)]
            sea = sum(s["tier"] == 4 for s in available)
            print("[刷新列表] 可抢 %d 艘，海舰 %d 艘" % (len(available), sea), flush=True)
            if available:
                target = available[0]
                print("[目标] %s档，剩余被抢机会 %d" %
                      (target["tier"], ROBBED_MAX - target["robbed"]), flush=True)
                ok, text, reply = _attack(flow, target, deadline)
                rounds.append({"ok": ok, "sent": True, "text": text})
                if ok:
                    used += 1
                    print("[抢船] 本轮成功：%s（今日已用 %d/%d）"
                          % (text, used, DAILY_MAX), flush=True)
                    rejected.add(target["uid"])
                    continue
                if '已用完' in text:
                    quota_hit = True
                    break
                rejected.add(target["uid"])
        time.sleep(min(max(0, LIST_INTERVAL_SECONDS - (time.monotonic() - started)),
                       max(0, deadline - time.monotonic())))
    won = sum(1 for r in rounds if r.get("ok"))
    if won:
        tail = "" if used >= DAILY_MAX else "，等待时间已到"
        text = "已抢到 %d 艘船（今日 %d/%d）%s" % (won, used, DAILY_MAX, tail)
        return _result("rob", True, text, True, True, rounds)
    if used >= DAILY_MAX or quota_hit:
        return _result("rob", False, "今日 %d 次抢船已用完" % DAILY_MAX, False, True, rounds)
    print("[抢船] 等待时间已到，未完成抢船", flush=True)
    return _result("rob", False, "等待时间已到，未完成抢船", False, True, rounds)


def _after_state(flow, slot):
    """操作后重进一次档刷新面板；失败只提示，界面保留执行前状态。"""
    try:
        after = _reentry(flow, slot)
    except Exception as exc:
        print("[槽%d 回读] 重新进档失败：%s，界面保留执行前状态"
              % (slot, type(exc).__name__), flush=True)
        return None
    return after or None


def run(max_wait_seconds=600, action="rob", slot=None, sea_only=False):
    import daily_auto
    chosen_slot = daily_auto.RECORD_INDEX if slot is None else slot
    flow, info = daily_auto.login(record_index=chosen_slot)
    try:
        emit("TT_STATE", state_payload(info, chosen_slot,
                                      "read" if action == "status" else "start"))
        if action != "rob":
            result = _single_action(flow, info, action, chosen_slot)
            if result.get("sent"):
                after = _after_state(flow, chosen_slot)
                if after:
                    _verify_result(action, after, result)
                    emit("TT_STATE", state_payload(after, chosen_slot, "after"))
            emit("TT_RESULT", result)
            return
        result = _rob(flow, info, chosen_slot, max_wait_seconds, sea_only)
        emit("TT_RESULT", result)
        after = _after_state(flow, chosen_slot)
        if after:
            emit("TT_STATE", state_payload(after, chosen_slot, "after"))
    except RiverClosed as exc:
        print('[抢船] %s，停止本轮' % exc, flush=True)
        emit("TT_ERROR", {"action": action, "text": str(exc)})
    except Exception as exc:
        emit("TT_ERROR", {"action": action,
                          "text": "%s：%s" % (type(exc).__name__, exc)})
        raise
    finally:
        flow.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", choices=("status", "refresh", "upgrade", "escort", "reward", "rob"), default="rob")
    parser.add_argument("--slot", type=int, choices=range(8))
    parser.add_argument("--max-wait", type=int, default=600)
    parser.add_argument("--sea-only", action="store_true")
    args = parser.parse_args()
    run(max_wait_seconds=args.max_wait, action=args.action, slot=args.slot,
        sea_only=args.sea_only)
