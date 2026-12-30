# -*- coding: utf-8 -*-
"""万兽秘境（灵宠库 PVE）：五局三胜多回合，只打免费次数，不花点券。

协议已实跑验证（2026-11-17，见 docs/api-analysis/灵宠乱斗-万兽秘境.md）：
  enterPveWait {copyId} → [倒计时 → startPveBattle {} → 本地战斗 →
  endPveBattle {btlResult:5, hps}]×N 直到 finish=true。
首通仅兽印 30、不扣次数；重复通关兽印 15 + 乱斗币 10 + 灵宠库经验，扣 1 次。
PVE 乱斗币不计入 PVP 的 20/天上限（addPetPvpM）。
"""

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

R_INFO = "scene.petPvpHandler.getPetPVPInfo"
R_WAIT = "scene.petPvpHandler.enterPveWait"
R_START = "scene.petPvpHandler.startPveBattle"
R_END = "scene.petPvpHandler.endPveBattle"
DUNGEON = 2000201
EVENTS = ("kicked",)
ITEM_NAMES = {"101724001": "兽印"}
COIN_NAMES = {"petBtlMoney": "乱斗币", "petLockerPveEXP": "灵宠库经验"}
LOSS_RETRY_MAX = 2  # 失败不扣次数，最多重试 2 次


def _say(log, text):
    line = "[万兽秘境] " + text
    if log is None:
        print(line, flush=True)
    else:
        log(line)


def _checked(reply, name):
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        detail = reply.get("error") or reply.get("code") if isinstance(reply, dict) else reply
        raise RuntimeError("%s：%s" % (name, detail))
    return reply


def layers():
    from game_config import table
    rows = table("PetBattleDungeonPve")
    rows = rows.values() if isinstance(rows, dict) else rows
    mine = [r for r in rows if str(r.get("dungeonId")) == str(DUNGEON)]
    mine.sort(key=lambda r: int(r["id"]))
    return mine


def day_max():
    from game_config import table
    rows = table("PetBattleHelperPve")
    helper = rows.get("1") if isinstance(rows, dict) else (rows[0] if rows else {})
    return int((helper or {}).get("dayNumMax") or 2)


def _cleared(pve):
    copy = (pve or {}).get("copy") or {}
    return {int(k) for k in copy if str(k).isdigit()}


def _fightable(pve, rows):
    cleared = _cleared(pve)
    out = []
    for row in rows:
        rid, prev = int(row["id"]), int(row.get("prevId") or 0)
        if prev == 1 or rid in cleared or prev in cleared:
            out.append(row)
    return out


def pick_first(pve, rows):
    """未通关且已解锁的第一层（首通不扣次数）。"""
    cleared = _cleared(pve)
    for row in _fightable(pve, rows):
        if int(row["id"]) not in cleared:
            return row
    return None


def pick_repeat(pve, rows):
    """已通关的最高层（经验随层递增）。"""
    cleared = _cleared(pve)
    if not cleared:
        return None
    best = max(cleared)
    return next((r for r in _fightable(pve, rows) if int(r["id"]) == best), None)


def _give_summary(give):
    parts, coins = [], 0
    for item in give or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "coin":
            sub = str(item.get("subType"))
            name = COIN_NAMES.get(sub, sub)
            parts.append("%s+%s" % (name, item.get("count")))
            if sub == "petBtlMoney":
                try:
                    coins += int(item.get("count") or 0)
                except (TypeError, ValueError):
                    pass
        elif item.get("type") == "item":
            name = ITEM_NAMES.get(str(item.get("subType")), str(item.get("subType")))
            parts.append("%s×%s" % (name, item.get("count")))
    return "、".join(parts) or "无", coins


def _won(end):
    return isinstance(end, dict) and end.get("finish") and end.get("winType") in (1, 3)


def _drain_kicked(events):
    if events is None:
        return
    while True:
        try:
            route, _body = events.get_nowait()
        except queue.Empty:
            return
        if route == "kicked":
            raise RuntimeError("服务器断开了当前连接")


def _one_clear(flow, copy_id, battle_wait=20, sleep=time.sleep, events=None):
    """一场五局三胜。返回 (整场结算回包 or None, 拒绝原因 or None)。

    业务拒绝（次数用完等）只回原因，由调用方记一行 WARN，不重试。
    """
    state = flow.request(R_WAIT, {"copyId": copy_id}, timeout=30)
    _drain_kicked(events)
    if not isinstance(state, dict) or state.get("code") != 200 or state.get("error"):
        return None, str((state or {}).get("error") or (state or {}).get("code"))
    room_id = state.get("roomId")
    for round_no in range(1, 7):
        if state.get("finish"):
            return state, None
        countdown = min(int(state.get("time") or 15), 30)
        sleep(countdown)
        start = flow.request(R_START, {}, timeout=30)
        _drain_kicked(events)
        if not isinstance(start, dict) or start.get("code") != 200 or start.get("error"):
            return None, str((start or {}).get("error") or (start or {}).get("code"))
        session = int(start.get("session") or round_no)
        sleep(max(5, battle_wait))
        payload = {"btlResult": 5, "hps": [1, 0] if session % 2 == 1 else [0, 1]}
        if room_id is not None:
            payload["roomId"] = room_id
        state = flow.request(R_END, payload, timeout=30)
        _drain_kicked(events)
        if not isinstance(state, dict) or state.get("code") != 200 or state.get("error"):
            return None, str((state or {}).get("error") or (state or {}).get("code"))
    return None, "6 局仍未结束"


def run(flow, repeats=2, auto_first=True, battle_wait=20, events=None,
        cancelled=None, progress=None, sleep=time.sleep, log=None,
        rows=None, max_per_day=None):
    """先免费首通未通关层，再重复最高已通关层刷满次数。返回汇总 dict。"""
    rows = layers() if rows is None else rows
    cap = day_max() if max_per_day is None else max_per_day
    state = _checked(flow.request(R_INFO, {"type": 2}), "读取灵宠库状态")
    pve = state.get("petPve") or {}
    used = int(pve.get("count") or 0)
    _say(log, "今日次数 %d/%d，通关记录 %s"
         % (used, cap, sorted((pve.get("copy") or {}).keys())))
    summary = {"first": 0, "repeated": 0, "coins": 0, "stopped": None}

    def fight(row, kind):
        """打一场并按 kind 核对结算；返回 (新pve, 是否继续)。"""
        copy_id = int(row["id"])
        before_count = int(pve.get("count") or 0)
        for attempt in range(LOSS_RETRY_MAX + 1):
            if cancelled is not None and cancelled():
                summary["stopped"] = "cancelled"
                return pve, False
            end, rejected = _one_clear(flow, copy_id, battle_wait, sleep, events)
            if rejected is not None:
                _say(log, "%s %s 未执行：%s" % (kind, row.get("name"), rejected))
                summary["stopped"] = rejected
                return pve, False
            if _won(end):
                break
            _say(log, "%s %s 未判胜（winType=%s），失败不扣次数"
                 % (kind, row.get("name"), (end or {}).get("winType")))
            if attempt >= LOSS_RETRY_MAX:
                summary["stopped"] = "loss"
                return pve, False
            sleep(2)
        text, coins = _give_summary(end.get("give"))
        after = end.get("petPve") or {}
        if not after:
            after = (_checked(flow.request(R_INFO, {"type": 2}),
                              "核对结算后状态").get("petPve")) or {}
        after_count = int(after.get("count") or 0)
        if kind == "首通":
            if str(copy_id) not in {str(k) for k in (after.get("copy") or {})}:
                _say(log, "首通 %s 后通关记录未更新，停止" % row.get("name"))
                summary["stopped"] = "verify_failed"
                return pve, False
            if after_count != before_count:
                _say(log, "首通不应扣次数（%d→%d），停止核对"
                     % (before_count, after_count))
                summary["stopped"] = "verify_failed"
                return pve, False
            summary["first"] += 1
            _say(log, "首通 %s：%s，不扣次数" % (row.get("name"), text))
        else:
            if after_count != before_count + 1:
                _say(log, "重复通关后次数未增加（%d→%d），停止"
                     % (before_count, after_count))
                summary["stopped"] = "verify_failed"
                return pve, False
            summary["repeated"] += 1
            summary["coins"] += coins
            _say(log, "重复 %s：%s，次数 %d/%d"
                 % (row.get("name"), text, after_count, cap))
        if progress is not None:
            done = summary["first"] + summary["repeated"]
            progress(message="首通 %d 层，重复 %d 次" % (summary["first"], summary["repeated"]),
                     roundsDone=done)
        return after, True

    if auto_first:
        while True:
            target = pick_first(pve, rows)
            if target is None:
                break
            pve, go = fight(target, "首通")
            if not go:
                return summary
            sleep(2)
    for _ in range(max(0, int(repeats))):
        remaining = cap - int(pve.get("count") or 0)
        if remaining <= 0:
            _say(log, "今日免费次数已用完，不购买点券次数")
            break
        target = pick_repeat(pve, rows)
        if target is None:
            _say(log, "没有已通关层可重复，结束")
            break
        pve, go = fight(target, "重复")
        if not go:
            return summary
        sleep(2)
    return summary


def main():
    parser = argparse.ArgumentParser(description="万兽秘境：免费首通 + 重复刷次数")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--no-first", action="store_true", help="跳过免费首通")
    parser.add_argument("--battle-wait", type=int, default=20)
    args = parser.parse_args()
    flow = None
    try:
        from runtime_paths import config_path
        from teacher_trial import connect
        path = Path(config_path("account.local.json"))
        with path.open(encoding="utf-8") as stream:
            account = json.load(stream)
        slot = int(account.get("record_index", 0))
        flow, _ = connect(account, slot)
        print("[万兽秘境] 使用存档槽 %d" % slot, flush=True)
        events = queue.Queue()
        for route in EVENTS:
            flow.on(route, lambda body, name=route: events.put((name, body)))
        summary = run(flow, repeats=args.repeats, auto_first=not args.no_first,
                      battle_wait=args.battle_wait, events=events)
        print("[万兽秘境] 汇总：首通 %d 层，重复 %d 次，乱斗币+%d%s"
              % (summary["first"], summary["repeated"], summary["coins"],
                 "，中断：" + summary["stopped"] if summary["stopped"] else ""), flush=True)
        return 0 if summary["stopped"] is None else 1
    except RuntimeError as exc:
        print("[万兽秘境] %s" % exc, flush=True)
        return 1
    finally:
        if flow:
            flow.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())