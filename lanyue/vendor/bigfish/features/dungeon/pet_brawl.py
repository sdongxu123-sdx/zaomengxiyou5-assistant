"""灵宠乱斗：匹配后进入房间并保持在线，战斗阶段不发送操作或伪造结算。"""

import argparse
import json
import queue
import time
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from teacher_trial import connect

R_INFO = "scene.petPvpHandler.getPetPVPInfo"
R_MATCH = "scene.petPvpHandler.matchStart"
R_CANCEL = "scene.petPvpHandler.matchCancel"
R_READY = "room.waitingRoomHandler.changePlayerStatus"
R_LOADED = "room.petPvpRoomHandler.loadingEnd"
DUNGEON = 2000101
EVENTS = ("onPVPMatchResult", "onPrepareCreateOnlineCopy", "onPetPvpBtlChangeState",
          "onPetPVPFinish", "onPetPvpBtlExit", "kicked")
STAGES = {0: "准备", 1: "加载", 2: "战斗"}
COIN_DAY_MAX = 20  # PetBattleHelper.petBattleMoneyDayNum


def _daily(*sources):
    for item in sources:
        value = ((item or {}).get("everyDaySetting") or {}).get("addPetPvpM")
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return None


def _season(info):
    entry = (info or {}).get("petPvp")
    if isinstance(entry, dict):
        entry = entry.get("1")
    return entry if isinstance(entry, dict) else {}


def _games(info):
    season = _season(info)
    try:
        return int(season.get("win") or 0) + int(season.get("fail") or 0)
    except (TypeError, ValueError):
        return None


def _message(body):
    if not isinstance(body, dict):
        return {}
    inner = body.get("message")
    return inner if isinstance(inner, dict) else body


def _checked(result, name):
    if not isinstance(result, dict) or result.get("code") != 200 or result.get("error"):
        detail = result.get("error") or result.get("code") if isinstance(result, dict) else result
        raise RuntimeError("%s：%s" % (name, detail))
    return result


def _one_match(flow, events, match_seconds, battle_seconds):
    before = _checked(flow.request(R_INFO, {}), "读取乱斗状态")
    before_games = _games(before) or 0
    _checked(flow.request(R_MATCH, {}), "发起匹配")
    print("[灵宠乱斗] 已发起匹配，等待对手", flush=True)
    room_id = None
    matched = False
    loading = False
    next_loading = 0.0
    match_deadline = time.monotonic() + match_seconds
    battle_deadline = None
    try:
        while True:
            now = time.monotonic()
            deadline = battle_deadline if battle_deadline is not None else match_deadline
            if now >= deadline:
                if not matched:
                    print("[灵宠乱斗] 等待匹配超时", flush=True)
                else:
                    print("[灵宠乱斗] 已入房，挂机观察时间结束；服务器尚未推送最终结算", flush=True)
                return False, None
            if loading and now >= next_loading:
                reply = flow.request(R_LOADED, {"roomId": room_id})
                if reply.get("code") == 500:
                    loading = False
                elif reply.get("code") != 200 or reply.get("error"):
                    raise RuntimeError("上报加载状态失败：%s" % (reply.get("error") or reply.get("code")))
                next_loading = time.monotonic() + 2
            timeout = min(2, max(0.1, deadline - time.monotonic()))
            try:
                route, body = events.get(timeout=timeout)
            except queue.Empty:
                continue
            data = _message(body)
            if route == "kicked":
                raise RuntimeError("服务器断开了当前连接")
            if route == "onPVPMatchResult":
                if str(data.get("battleType") or "8") != "8":
                    continue
                if data.get("code") != 200:
                    raise RuntimeError("匹配失败：%s" % (data.get("error") or data.get("code")))
                matched = True
                battle_deadline = time.monotonic() + battle_seconds
                print("[灵宠乱斗] 已匹配到对手", flush=True)
            elif route == "onPrepareCreateOnlineCopy":
                if int(data.get("dungeonId") or 0) != DUNGEON:
                    continue
                room_id = data.get("roomId")
                if not room_id:
                    raise RuntimeError("准备入房时服务器未提供 roomId")
                if loading:
                    continue
                matched = True
                battle_deadline = time.monotonic() + battle_seconds
                _checked(flow.request(R_READY, {"roomId": room_id, "status": 4}), "准备入房")
                loading = True
                next_loading = time.monotonic()
                print("[灵宠乱斗] 已准备入房，开始保持加载与心跳", flush=True)
            elif route == "onPetPvpBtlChangeState":
                if matched:
                    stage = data.get("btlStage")
                    print("[灵宠乱斗] 战斗阶段：回合%s，阶段%s(%s)，剩余%s秒；继续挂机" %
                          (data.get("session"), stage, STAGES.get(stage, "未知"), data.get("time")),
                          flush=True)
                    if stage == 1 and room_id and not loading:
                        loading = True
                        next_loading = time.monotonic()
            elif route == "onPetPVPFinish":
                season = data.get("petPvpSeason") or {}
                print("[灵宠乱斗] 结算：乱斗币+%s，结果%s，积分%s，报告%s" %
                      (data.get("addPetBtlM"), data.get("winType"), data.get("addScore"),
                       data.get("reportId")), flush=True)
                if data.get("error"):
                    print("[灵宠乱斗] 结算提示：%s" % data["error"], flush=True)
                if isinstance(season, dict) and season:
                    print("[灵宠乱斗] 赛季：胜%s 负%s 逃跑%s" %
                          (season.get("win"), season.get("fail"), season.get("escape")), flush=True)
                daily = _daily(data)
                for _ in range(5):
                    latest = _checked(flow.request(R_INFO, {}), "核对乱斗战绩")
                    games = _games(latest)
                    if daily is None:
                        daily = _daily(latest)
                    if games is not None and games > before_games:
                        print("[灵宠乱斗] 战绩场次 %d → %d，今日乱斗币计数 %s/%d" %
                              (before_games, games, daily if daily is not None else "未知",
                               COIN_DAY_MAX), flush=True)
                        return matched, daily
                    time.sleep(2)
                print("[灵宠乱斗] 已结算但战绩尚未增加，本场不继续下一场", flush=True)
                return False, daily
            elif route == "onPetPvpBtlExit":
                print("[灵宠乱斗] 收到房间退出通知", flush=True)
                return False, None
    finally:
        if not matched:
            try:
                result = flow.request(R_CANCEL, {})
                print("[灵宠乱斗] 取消排队：%s" % (result.get("error") or result.get("code")), flush=True)
            except Exception as exc:
                print("[灵宠乱斗] 取消排队未确认：%s" % exc, flush=True)


def main():
    parser = argparse.ArgumentParser(description="灵宠乱斗匹配并挂机")
    parser.add_argument("--matches", type=int, default=4)
    parser.add_argument("--match-seconds", type=int, default=90)
    parser.add_argument("--battle-seconds", type=int, default=600)
    args = parser.parse_args()
    if args.matches < 1:
        parser.error("匹配场数须为正整数")
    if args.match_seconds < 10 or not 60 <= args.battle_seconds <= 600:
        parser.error("匹配至少等待10秒，单场挂机时间须为60～600秒")
    flow = None
    try:
        from runtime_paths import config_path
        path = Path(config_path("account.local.json"))
        with path.open(encoding="utf-8") as stream:
            account = json.load(stream)
        slot = int(account.get("record_index", 0))
        flow, _ = connect(account, slot)
        print("[灵宠乱斗] 使用存档槽 %d" % slot, flush=True)
        events = queue.Queue()
        for route in EVENTS:
            flow.on(route, lambda body, name=route: events.put((name, body)))
        for number in range(1, args.matches + 1):
            while not events.empty():
                events.get_nowait()
            print("[灵宠乱斗] 第 %d/%d 次" % (number, args.matches), flush=True)
            ok, daily = _one_match(flow, events, args.match_seconds, args.battle_seconds)
            if not ok:
                break
            if daily is not None and daily >= COIN_DAY_MAX:
                print("[灵宠乱斗] 今日乱斗币计数已达上限 %d，结束" % COIN_DAY_MAX, flush=True)
                break
            if number < args.matches:
                time.sleep(3)
    except RuntimeError as exc:
        print("[灵宠乱斗] %s" % exc, flush=True)
        return 1
    finally:
        if flow:
            flow.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
