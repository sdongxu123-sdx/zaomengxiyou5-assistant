# -*- coding: utf-8 -*-
"""副本一键刷图：可选先首通，再按显式次数逐场挑战并回读确认。

复用 lanyue_dungeon_first_clear 的只读条件核对、真实创建/结算和同存档回读。
每次重复都重新读取存档、额度与通关次数；只有本次回读比调用前增加才计一场。
遇到拒绝、回包未知、记录未同步或额度用尽立即停止，不自动重发、不购买次数。
"""

from __future__ import annotations

import argparse
import time

import lanyue_dungeon_first_clear as first
from lanyue_main_first_clear import CONFIRMED, FAILED, LABELS, SKIPPED, UNVERIFIED


def run_dungeon_farm(flow, kind_key, mid, times, *, first_clear=True, entry,
                     notify=None, sleep=time.sleep, wait_seconds=None,
                     pet_round_wait=None, sync_attempts=3, sync_interval=1.5,
                     catalog=None, progress=None):
    """先首通（可选）后重复；返回首通/重复的权威状态和确认的重复场数。"""
    if type(times) is not int or times < 0:
        raise ValueError("重复次数须为非负整数")
    if type(first_clear) is not bool:
        raise ValueError("首通选项须为布尔值")
    if not first_clear and times < 1:
        raise ValueError("不执行首通时至少设置 1 次重复挑战")
    common = dict(entry=entry, sleep=sleep, wait_seconds=wait_seconds,
                  pet_round_wait=pet_round_wait, sync_attempts=sync_attempts,
                  sync_interval=sync_interval, catalog=catalog)
    initial = None
    if first_clear:
        initial = first.run_dungeon_first_clear(
            flow, kind_key, mid, notify=notify, allow_repeat=False, **common)
        if initial["state"] not in (CONFIRMED, SKIPPED):
            return {**initial, "completed": 0, "total": times,
                    "phase": "first", "first_clear": initial}

    completed = 0
    for index in range(times):
        # 重复场不再次上报“首通已确认”；父进程只应看到一次首通状态迁移。
        one = first.run_dungeon_first_clear(
            flow, kind_key, mid, notify=None, allow_repeat=True, **common)
        if one["state"] != CONFIRMED:
            state = FAILED if one["state"] in (FAILED, SKIPPED) else UNVERIFIED
            return {**one, "state": state, "label": LABELS[state],
                    "reason": "重复第 %d/%d 场未确认：%s" % (index + 1, times, one["reason"]),
                    "completed": completed, "total": times, "phase": "repeat",
                    "first_clear": initial}
        completed += 1
        if progress is not None:
            progress(completed, times, one)
    if initial is not None:
        result = dict(initial)
        result.update(completed=completed, total=times, phase="done")
        return result
    # 不执行首通时没有 initial；各场已在上方确认，不额外发只读或写请求。
    mid_i = int(mid)
    kind = first.find_kind(kind_key, catalog or first.load_catalog())
    display = str(mid_i)
    if kind is not None:
        stage = first.find_stage(kind, mid_i)
        if stage is not None:
            display = "%s·%s" % (kind["label"], stage["name"])
    return {"state": CONFIRMED, "label": LABELS[CONFIRMED], "kind": kind_key,
            "mid": mid_i, "name": display,
            "reason": "已完成并回读确认 %d 次重复挑战" % completed,
            "before": None, "after": None, "created": False, "settled": False,
            "readbacks": 0, "completed": completed, "total": times,
            "phase": "done", "first_clear": None}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", required=True)
    parser.add_argument("--mid", type=int, required=True)
    parser.add_argument("--times", type=int, default=0)
    parser.add_argument("--first-clear", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--wait-seconds", type=float, default=None)
    parser.add_argument("--sync-attempts", type=int, default=3)
    parser.add_argument("--sync-interval", type=float, default=1.5)
    args = parser.parse_args(argv)

    import main_farm

    def notify(state, text):
        print("[首通] %s：%s" % (LABELS.get(state, state), text), flush=True)

    def progress(done, total, one):
        print("[一键刷图] %d/%d 完成：%s 第 %d 次重复挑战已回读确认（passNum/copy %s→%s）"
              % (done, total, one["name"], done, one.get("before"), one.get("after")), flush=True)

    flow = main_farm._connect()
    try:
        slot = main_farm._slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        outcome = run_dungeon_farm(
            flow, args.kind, args.mid, args.times, first_clear=args.first_clear,
            entry=lambda: main_farm._entry(flow), notify=notify,
            wait_seconds=args.wait_seconds, sync_attempts=args.sync_attempts,
            sync_interval=args.sync_interval, progress=progress)
        if outcome["state"] not in (CONFIRMED, SKIPPED) or outcome["completed"] != args.times:
            raise RuntimeError("%s；未继续重复挑战" % outcome["reason"])
        print("[一键刷图] 本批完成", flush=True)
        return 0
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    import sys

    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print("[一键刷图] 已停止：%s" % exc, flush=True)
        sys.exit(1)
