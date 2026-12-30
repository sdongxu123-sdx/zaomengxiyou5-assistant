# -*- coding: utf-8 -*-
"""时光之舟：查看时光能量与每周额度，按配置兑换副本次数。

只读部分完全取自进档回包，不用多发一条请求：
  info.energy                                  当前时光能量
  info.everyWeekSetting.timeEnergy[energyId]   本周已兑换次数
  目标状态按 type 从不同字段读：
    type 0 关卡类   info.dungeon[mid].dailyCount              组内任一关已用即视为已消耗
    type 1 藏宝洞   info.everyDaySetting.landformChallengeCnt 今日已用，剩 x/5
    type 2 镇妖塔   info.demonTower.count                     今日剩余 x/5
    type 4 共享宝箱 info.dungeonTreasure[shareId].remainCnt   今日剩余 x/2

兑换是写操作：必须带 --apply 才发请求。每一轮只发一条购买请求 + 一条进档核对；
购买被服务器拒绝、回包消耗的不是时光能量、或核对发现状态没变，都立即停止且不重发。

兑换上限：兑 1 次只把 1 次今日消耗补回来（口径来自 2026-10-23 天树王：一周能换 6 次，
但当日 2 次免费次数打完之前只能兑 2 次，兑来的次数要先打完才能继续兑），
所以现在能兑的次数 = min(本周剩余额度, 能量 // 每次消耗, 今日已用次数)，不是周额度。

时光之礼（--claim）走 scene.activityHandler.getTimeGift，只做免费的普通寻回
（{"double": 0}）；双倍寻回要花点券，本工具不发那条请求。
"""

import argparse
import json
import os
import time
from datetime import datetime
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path



import events  # noqa: E402
from runtime_paths import static_table

with open(static_table("time_energy_catalog.json"), encoding="utf-8") as file:
    CATALOG = {int(key): value for key, value in json.load(file).items()}

ROUTES = {
    0: "scene.activityHandler.copyBuyCountByEnergy",
    1: "scene.activityHandler.buyLandformChallengeCnt",
    2: "scene.activityHandler.buyDemonTowerCnt",
    4: "scene.activityHandler.buyDungeonTreasureCnt",
}
TYPE_NAMES = {0: "关卡次数", 1: "藏宝洞次数", 2: "镇妖塔次数", 4: "共享宝箱次数"}
GIFT_ROUTE = "scene.activityHandler.getTimeGift"
LANDFORM_MAX = 5
DEMON_TOWER_MAX = 5
SHARE_MAX = 2
PACE_SECONDS = 2.0
MAX_BUY_PER_RUN = 15


def emit(kind, payload):
    """kind 是完整事件名（TB_STATE/TB_RESULT），标记形如 __TB_STATE__{json}。"""
    events.emit(kind, payload)


def _emit_save_state(flow, info, slot):
    """兑换/寻回后同一条连接上回传次数与周常：能量、今日已用都变了，界面不必再登录一次。"""
    import daily_auto
    import save_snapshot
    try:
        wing = flow.request("scene.copyHandler.getDungeonWingId", {})
    except Exception as exc:
        wing = {"error": "请求异常：%s" % type(exc).__name__}
    try:
        elite = save_snapshot.elite_state(flow, info)
    except Exception:
        elite = None
    try:
        payload = save_snapshot.build(info, slot, daily_auto.daily_quota_report,
                                      wing, save_snapshot.selection(), elite)
    except Exception as exc:
        print("[存档] 结束后整理次数失败：%s；界面会再补读一次" % exc, flush=True)
        return
    save_snapshot.emit(payload)


def _weekly_used(info, energy_id):
    records = (info.get("everyWeekSetting") or {}).get("timeEnergy") or {}
    return int(records.get(str(energy_id), records.get(energy_id, 0)) or 0)


def _target(info, config):
    """返回 (目标次数是否已消耗、给人看的说明、兑换请求要带的关卡 id、今日已用次数)。

    今日已用次数就是服务器允许兑换的上限：兑一次只补回一次今日消耗，所以
    打了多少才能兑多少。为负数表示买来的次数还没打完，此时继续兑会被拒绝。

    “未消耗”时买次数属于浪费，页面会把按钮置灰；类型不认识时返回 None，
    当成无法确认，不默认成“已消耗所以可以买”。
    """
    category = int(config["type"])
    if category == 0:
        dungeon = info.get("dungeon") or {}
        records = []
        for value in config["dungeonId"].split(";"):
            mid = int(value)
            record = dungeon.get(str(mid)) or dungeon.get(mid) or {}
            records.append((mid, int(record.get("dailyCount") or 0)))
        for mid, used in records:
            if used > 0:
                return True, "关卡%d已用%d次" % (mid, used), mid, used
        bought = [item for item in records if item[1] < 0]
        if bought:
            mid, used = min(bought, key=lambda item: item[1])
            return False, "关卡%d买了%d次未打" % (mid, -used), None, used
        return False, "该组关卡还没消耗免费次数", None, 0
    if category == 1:
        used = int((info.get("everyDaySetting") or {}).get("landformChallengeCnt") or 0)
        remaining = max(0, LANDFORM_MAX - used)
        return (remaining < LANDFORM_MAX, "今日剩余%d/%d次" % (remaining, LANDFORM_MAX),
                None, max(0, used))
    if category == 2:
        remaining = int((info.get("demonTower") or {}).get("count") or 0)
        return (remaining < DEMON_TOWER_MAX, "今日剩余%d/%d次" % (
            remaining, DEMON_TOWER_MAX), None, max(0, DEMON_TOWER_MAX - remaining))
    if category == 4:
        share_id = str(config["dungeonTreasureShareId"])
        record = (info.get("dungeonTreasure") or {}).get(share_id) or {}
        remaining = int(record.get("remainCnt") or 0)
        return (remaining < SHARE_MAX, "今日剩余%d/%d次" % (remaining, SHARE_MAX),
                None, max(0, SHARE_MAX - remaining))
    return None, "兑换类型 %s 没有已知字段，无法确认" % category, None, 0


def row_payload(info, config, energy):
    """把一行兑换项目整理成页面表格直接可用的样子（全部来自本次进档的 info）。"""
    energy_id = int(config["id"])
    cost = int(config["consume_count"])
    weekly_max = int(config["weekChangeNum"])
    used = _weekly_used(info, energy_id)
    weekly_left = max(0, weekly_max - used)
    available, target_state, mid, today_used = _target(info, config)
    affordable = energy >= cost
    cap_reason = ""
    if available is None:
        verdict, stop_text, max_buy = "unknown", "无法确认当前次数，先去游戏内核对", 0
    elif today_used < 0:
        verdict, stop_text, max_buy = "idle", "%s，先打完这些才能继续兑换" % target_state, 0
    elif today_used == 0:
        verdict, stop_text, max_buy = "idle", "%s，现在兑换是浪费" % target_state, 0
    elif weekly_left <= 0:
        verdict, stop_text, max_buy = "full", "本周兑换额度已用完，等周一刷新", 0
    elif not affordable:
        verdict, stop_text, max_buy = "poor", "能量不足（%d/%d）" % (energy, cost), 0
    else:
        verdict, stop_text = "ready", ""
        limits = (("今日已打 %d 次" % today_used, today_used),
                  ("本周额度还剩 %d 次" % weekly_left, weekly_left),
                  ("能量只够 %d 次" % (energy // cost), energy // cost))
        cap_reason, max_buy = min(limits, key=lambda item: item[1])
        max_buy = min(max_buy, MAX_BUY_PER_RUN)
    return {
        "energyId": energy_id,
        "name": config["name"],
        "type": int(config["type"]),
        "typeName": TYPE_NAMES.get(int(config["type"]), "未知"),
        "cost": cost,
        "weeklyUsed": used,
        "weeklyMax": weekly_max,
        "weeklyLeft": weekly_left,
        "targetState": target_state,
        "targetKnown": available is not None,
        "targetUsed": bool(available),
        "todayUsed": today_used,
        "mid": mid,
        "affordable": affordable,
        "verdict": verdict,
        "stopText": stop_text,
        "maxBuy": max_buy,
        "capReason": cap_reason,
        "buyCost": max_buy * cost,
        "openModule": config.get("openModule"),
        "showLevel": config.get("showLevel"),
        "route": ROUTES.get(int(config["type"])),
    }


def status_payload(info, slot):
    """纯本地计算：能量 + 全部兑换项，一条请求都不多发。"""
    info = info if isinstance(info, dict) else {}
    energy = int(info.get("energy") or 0)
    rows = [row_payload(info, config, energy)
            for config in sorted(CATALOG.values(), key=lambda item: (item["order"], item["id"]))]
    import weekly_progress
    cap, regen, gift_max, gift_energy, offline_max = weekly_progress.energy_config()
    raw_days = info.get("energyOfflineDay")
    try:
        offline_day = None if raw_days is None else int(raw_days)
    except (TypeError, ValueError):
        offline_day = None
    # 客户端结算按 min(离线天数, offlineTimeMax) 天计（TimeGiftView.count）；
    # 该字段领取后是否被服务器清零未确认，所以只报「存档记着离线 N 天」不断言还有得领。
    settle_day = (min(offline_day, offline_max)
                  if offline_day and offline_max else offline_day)
    return {
        "slot": int(slot),
        "energy": energy,
        "energyMax": cap,
        "energyRegen": regen,
        "giftMax": gift_max,
        "giftEnergy": gift_energy,
        "offlineDay": offline_day,
        "settleDay": settle_day,
        "offlineMax": offline_max,
        "overflow": max(0, energy + regen - cap),
        "roles": [str(info[key]["name"]) for key in ("p1", "p2")
                  if isinstance(info.get(key), dict) and info[key].get("name")],
        "rows": rows,
        "readyIds": [row["energyId"] for row in rows if row["verdict"] == "ready"],
        "scannedAt": datetime.now().strftime("%H:%M:%S"),
    }


def show_status(info, slot):
    """命令行打印整张表；页面走 status_payload，不再往运行日志刷十几行。"""
    payload = status_payload(info, slot)
    print("[槽%d 时光之舟] 当前时光能量：%d（正常上限 %d，每天 +%d）" % (
        slot, payload["energy"], payload["energyMax"], payload["energyRegen"]), flush=True)
    for row in payload["rows"]:
        print("  %2d %-8s 每次%d能量 周剩余%d/%d %s 现在能兑%d次%s" %
              (row["energyId"], row["name"], row["cost"], row["weeklyLeft"], row["weeklyMax"],
               row["targetState"], row["maxBuy"],
               "（当前无须兑换）" if row["verdict"] == "idle" else ""),
              flush=True)


def reentry(flow, slot):
    """重新进一次档，拿最新 info 用于兑换后核对。"""
    result = flow.request("connector.entryHandler.entry",
                          {"index": slot, "userAgent": flow.user_agent})
    return (result or {}).get("info") or {}


def exchange(flow, info, slot, energy_id, times, apply=True, log=None, pace=PACE_SECONDS):
    """按配置兑换 times 次。返回 (是否全部成功, 文案, 成功次数, 每轮明细)。"""
    log = log or (lambda text: print(text, flush=True))
    if energy_id not in CATALOG:
        return False, "没有这个兑换项目：%s" % energy_id, 0, []
    if times < 1 or times > MAX_BUY_PER_RUN:
        return False, "兑换次数须为 1～%d" % MAX_BUY_PER_RUN, 0, []
    config = CATALOG[energy_id]
    category = int(config["type"])
    route = ROUTES.get(category)
    if route is None:
        return False, "%s 的兑换类型 %s 没有已知路由，已停止" % (config["name"], category), 0, []
    cost = int(config["consume_count"])
    weekly_max = int(config["weekChangeNum"])
    rounds = []
    done = 0
    if not apply:
        plan = row_payload(info, config, int(info.get("energy") or 0))
        return False, ("预演：%s 每次 %d 能量，现在最多能兑 %d 次（%s），"
                       "本周剩余额度 %d 次，当前能量 %d，计划 %d 次约 %d 能量（%s）" % (
                           config["name"], cost, plan["maxBuy"],
                           plan["capReason"] or plan["stopText"], plan["weeklyLeft"],
                           int(info.get("energy") or 0), min(times, plan["maxBuy"]),
                           min(times, plan["maxBuy"]) * cost, plan["targetState"])), 0, []
    for index in range(times):
        energy = int(info.get("energy") or 0)
        used = _weekly_used(info, energy_id)
        available, target_state, mid, today_used = _target(info, config)
        if available is None:
            message = "无法确认目标次数（%s），不发送请求" % target_state
        elif energy < cost:
            message = "能量不足（%d/%d）" % (energy, cost)
        elif used >= weekly_max:
            message = "本周额度已用完（%d/%d）" % (used, weekly_max)
        elif today_used < 0:
            message = "%s，先打完这些才能继续兑换" % target_state
        elif today_used == 0:
            message = "今天没有可兑换的次数（%s），打完之后重新读取才能继续兑" % target_state
        else:
            message = None
        if message is not None:
            rounds.append({"ok": False, "sent": False, "text": message})
            log("[时光之舟] 第 %d 次未发送：%s" % (index + 1, message))
            break
        payload = {"energyId": energy_id}
        if category == 0:
            payload["dungeonId"] = mid
        result = flow.request(route, payload)
        if not isinstance(result, dict) or result.get("code") != 200 or result.get("error"):
            rounds.append({"ok": False, "sent": True,
                           "text": "服务器拒绝或回包异常：%s" % (result,)})
            log("[时光之舟] 第 %d 次兑换失败，不重发该请求：%s" % (index + 1, result))
            break
        consume = result.get("consume") or []
        if any(item.get("type") != "coin" or item.get("subType") != "energy" for item in consume):
            rounds.append({"ok": False, "sent": True,
                           "text": "回包出现非时光能量消耗，已停止：%s" % (consume,)})
            log("[时光之舟] 第 %d 次回包消耗异常，停止后续兑换" % (index + 1,))
            break
        info = reentry(flow, slot)
        new_energy = int(info.get("energy") or 0)
        new_used = _weekly_used(info, energy_id)
        if new_energy >= energy or new_used <= used:
            rounds.append({"ok": False, "sent": True,
                           "text": "服务器状态未确认本次兑换（能量%d→%d，周已用%d→%d）" %
                                (energy, new_energy, used, new_used)})
            log("[时光之舟] 第 %d 次未能核对到账，停止且不重发" % (index + 1,))
            break
        done += 1
        rounds.append({"ok": True, "sent": True,
                       "text": "能量%d→%d，本周已用%d→%d" % (energy, new_energy, used, new_used)})
        log("[时光之舟] %s 第%d次成功：能量%d→%d，周已用%d→%d" %
            (config["name"], done, energy, new_energy, used, new_used))
        if index + 1 < times and pace:
            time.sleep(pace)
    stopped = next((item["text"] for item in rounds if not item["ok"]), "")
    text = "%s：成功兑换 %d/%d 次" % (config["name"], done, times)
    if stopped:
        text += "；停止原因：%s" % stopped
    return done == times, text, done, rounds


def claim_gift(flow, info, slot, apply=True, log=None):
    """普通寻回（`{"double": 0}`，免费）：只发一条请求，再进档核对一次。

    双倍寻回要花点券，本工具不发那条请求。服务器领取后是否会清零
    `energyOfflineDay` 未确认，所以核对只看能量是否变多，看不清就照实说。
    """
    log = log or (lambda text: print(text, flush=True))
    import weekly_progress
    cap, regen, gift_max, gift_energy, offline_max = weekly_progress.energy_config()
    raw_days = info.get("energyOfflineDay")
    try:
        days = None if raw_days is None else int(raw_days)
    except (TypeError, ValueError):
        days = None
    if days is None:
        return False, "没读到存档里的离线天数，无法确认有没有得领，不发送请求", None
    if days <= 0:
        return False, "存档记录离线 %d 天，没有可寻回的天数" % days, None
    settle = min(days, offline_max) if offline_max else days
    est = settle * gift_energy if gift_energy else 0
    if not apply:
        return False, ("预演：普通寻回按 %d 天结算，约 +%d 能量，"
                       "只发一条 getTimeGift（double=0，免费）" % (settle, est)), None
    before = int(info.get("energy") or 0)
    reply = flow.request(GIFT_ROUTE, {"double": 0})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        log("[时光之礼] 服务器未接受本次寻回，不重发：%s" % (reply,))
        return False, "服务器未接受本次寻回（可能已经领过）：%s" % (reply,), reply
    after = reentry(flow, slot)
    now = int(after.get("energy") or 0)
    left = after.get("energyOfflineDay")
    text = "能量 %d→%d，存档离线天数 %s→%s" % (before, now, days, left)
    if now > before:
        log("[时光之礼] 普通寻回成功：%s" % text)
        return True, "普通寻回成功（按 %d 天结算，配置约 +%d 能量）：%s" % (
            settle, est, text), reply
    log("[时光之礼] 服务器接受但核对未见能量变多：%s" % text)
    return False, "服务器接受了请求，但重进档核对时能量没变多（%s）；" \
                  "请到游戏内确认，本工具不重发该请求" % text, reply


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", type=int, choices=range(8), required=True)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--claim", action="store_true",
                        help="普通寻回时光之礼（免费，不含双倍）")
    parser.add_argument("--energy-id", type=int, choices=sorted(CATALOG))
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--fill", action="store_true",
                        help="兑换到如今允许的上限（今日已用、本周剩余额度、能量三者取最小）")
    parser.add_argument("--apply", action="store_true", help="真正发送兑换请求")
    parser.add_argument("--text", action="store_true", help="命令行打印整张表")
    args = parser.parse_args()
    import daily_auto
    flow, info = daily_auto.login(record_index=args.slot)
    try:
        if not (info.get("p1") or {}).get("level"):
            print("[槽%d] 没有可用角色，停止" % args.slot, flush=True)
            return
        if args.claim:
            ok, text, reply = claim_gift(flow, info, args.slot, apply=args.apply)
            accepted = isinstance(reply, dict) and reply.get("code") == 200
            emit("TB_RESULT", {"action": "claim", "name": "时光之礼", "ok": bool(ok),
                               "applied": bool(args.apply), "accepted": bool(accepted),
                               "done": 1 if ok else 0,
                               "text": text, "rounds": [], "raw": reply})
            after = reentry(flow, args.slot) if args.apply else info
            emit("TB_STATE", status_payload(after, args.slot))
            if args.apply and os.environ.get("ZM5_EMIT_SAVE_STATE") == "1":
                _emit_save_state(flow, after, args.slot)
            print("[时光之礼] %s" % text, flush=True)
            return
        if args.energy_id is None:
            payload = status_payload(info, args.slot)
            emit("TB_STATE", payload)
            if args.text:
                show_status(info, args.slot)
            else:
                print("[时光之舟] 槽%d 能量%d/%d，可兑换 %d 项" % (
                    args.slot, payload["energy"], payload["energyMax"],
                    len(payload["readyIds"])), flush=True)
            return
        config = CATALOG[int(args.energy_id)]
        plan = row_payload(info, config, int(info.get("energy") or 0))
        times = plan["maxBuy"] if args.fill else args.times
        action = "fill" if args.fill else "buy"
        if args.fill and times < 1:
            text = plan["stopText"] or "没有可兑换的额度"
            print("[时光之舟] %s 不兑换：%s" % (config["name"], text), flush=True)
            emit("TB_RESULT", {"action": action, "energyId": plan["energyId"],
                               "name": config["name"], "ok": False, "applied": False,
                               "done": 0, "text": text, "rounds": []})
            return
        ok, text, done, rounds = exchange(flow, info, args.slot, int(args.energy_id),
                                          max(1, int(times)), apply=args.apply)
        emit("TB_RESULT", {"action": action, "energyId": plan["energyId"],
                           "name": config["name"], "times": max(1, int(times)),
                           "ok": bool(ok), "applied": bool(args.apply), "done": done,
                           "text": text, "rounds": rounds})
        after = reentry(flow, args.slot) if args.apply else info
        emit("TB_STATE", status_payload(after, args.slot))
        if args.apply and os.environ.get("ZM5_EMIT_SAVE_STATE") == "1":
            _emit_save_state(flow, after, args.slot)
    finally:
        flow.disconnect()


if __name__ == "__main__":
    main()
