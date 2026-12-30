# -*- coding: utf-8 -*-
"""主线首次挑战（首通）：真实协议链路、回读确认与状态分类。

流程与官方客户端正常通关使用同一组协议：
  1. createSinglePlayerCopy（真实创建副本，服务器返回本场随机数）
  2. syncDropInfo（按本场随机数领取本次掉落；按拾取设置可跳过）
  3. 等待挑战时长（主图 base_seconds / 首领房 boss_seconds，期间为「挑战中」）
  4. finishSingleCopy(win=1)（真实提交本场胜利结算）
  5. entryHandler.entry 重新进入同一账号、同一存档，回读同一关卡的 passNum

只有回读到 passNum 高于挑战前（且大于 0）才返回 ``confirmed``；结算回包成功但
记录未变化时返回 ``awaiting_sync`` 并在有限次数内只读复查；结算回包异常或记录
始终不变时返回 ``unverified``，绝不重发结算；服务器明确拒绝时返回 ``failed``。

本模块是纯协议编排：不读写本地账号文件、不启动子进程；所有 IO 与等待都通过
传入回调完成，便于离线用模拟 flow 验证调用顺序、回读来源和失败分支。
"""

from __future__ import annotations

import random
import time

from lanyue_first_clear import (
    MAIN_FIRST_CLEAR_PROTECTED,
    main_pass_count,
    main_stage_lock,
    stage_state,
)

CHALLENGING = "challenging"
AWAITING_SYNC = "awaiting_sync"
CONFIRMED = "confirmed"
FAILED = "failed"
UNVERIFIED = "unverified"
SKIPPED = "skipped"

LABELS = {
    CHALLENGING: "挑战中",
    AWAITING_SYNC: "已获胜，等待记录同步",
    CONFIRMED: "首通已确认",
    FAILED: "挑战失败",
    UNVERIFIED: "结果待核实",
    SKIPPED: "已跳过首通",
}


class Rejected(RuntimeError):
    """服务器给出明确拒绝回包（非 200 或带 error），可判定本步未生效。"""


def ok_reply(reply):
    return isinstance(reply, dict) and not reply.get("error") and reply.get("code") == 200


def call_create(flow, room):
    """真实创建单人副本，返回 ``(client_rnd, reply)``。"""
    client_rnd = random.randint(0, 9999)
    reply = flow.request("scene.copyHandler.createSinglePlayerCopy",
                         {"mid": int(room), "rnd": client_rnd})
    if not isinstance(reply, dict):
        raise RuntimeError("创建副本回包格式异常")
    if reply.get("error") or reply.get("code", 200) != 200:
        raise Rejected(str(reply.get("error") or ("code=%s" % reply.get("code"))))
    if type(reply.get("rnd")) is not int:
        raise RuntimeError("创建副本回包缺少有效随机数")
    return client_rnd, reply


def finish_payload(reply, client_rnd, win):
    """按官方客户端 ExitBattleServerCmd 的字段组装结算参数。"""
    payload = {"win": int(bool(win)), "rnd": int(reply["rnd"]) ^ int(client_rnd),
               "star": 3 if win else 0}
    if win:
        payload.update({"starInfo": 7, "sceneBuffScore": 0, "maxCombo": 0,
                        "killMonsterCnt": 0, "useMagicWeaponCnt": 0, "useBossCardCnt": 0})
    return payload


def call_finish(flow, created, client_rnd, win):
    """真实提交副本结算；明确拒绝抛出 :class:`Rejected`，其余异常表示结果不明。"""
    result = flow.request("scene.copyHandler.finishSingleCopy",
                          finish_payload(created, client_rnd, win))
    if not isinstance(result, dict):
        raise RuntimeError("结算回包格式异常")
    if result.get("error") or result.get("code") != 200:
        raise Rejected(str(result.get("error") or ("code=%s" % result.get("code"))))
    return result


def _short(exc, limit=160):
    text = str(exc).replace("\n", " ").strip() or type(exc).__name__
    return text[:limit]


def run_first_clear(flow, mid, *, stage_name, entry, create, finish, pick=None,
                    target_rooms=(), base_seconds=0.0, boss_seconds=0.0,
                    sync_attempts=3, sync_interval=1.0, sleep=time.sleep,
                    notify=None, protected=MAIN_FIRST_CLEAR_PROTECTED, need_level=1):
    """执行一次主线首次挑战并回读确认。

    Callbacks:
      entry() -> save info dict（每次都会真实重新进入同一存档）
      create(room) -> (client_rnd, reply)
      finish(created_reply, client_rnd, win) -> reply
      pick(room, created_reply, client_rnd) -> None（按拾取设置领取本次掉落）
      notify(state, text) -> None（状态事件：挑战中/等待同步/已确认/失败/待核实/跳过）
    """
    mid = int(mid)
    name = str(stage_name or ("第 %d 关" % mid))
    attempts_cap = max(1, min(10, int(sync_attempts or 0) or 1))
    gap = max(0.0, float(sync_interval or 0))

    def note(state, text):
        if notify is not None:
            try:
                notify(state, text)
            except Exception:
                pass

    def result(state, reason, *, before=0, after=None, created=False, settled=False, reads=0):
        if state in (FAILED, UNVERIFIED):
            # 失败与待核实也报告给调用方，界面才能区分「挑战失败」和「结果待核实」。
            note(state, reason)
        return {"state": state, "label": LABELS[state], "mid": mid, "name": name,
                "reason": reason, "before": before, "after": after, "created": created,
                "settled": settled, "readbacks": reads}

    # 1. 进入前回读：只认可校验的整数记录，未知/损坏一律不放行。
    try:
        info = entry()
    except Exception as exc:
        return result(FAILED, "无法读取当前存档（%s），未进入副本" % _short(exc))
    if not isinstance(info, dict):
        return result(FAILED, "存档回包格式异常，未进入副本")
    state0 = stage_state(info.get("dungeon"), mid)
    if state0 == "invalid":
        return result(FAILED, "第 %d 关通关记录格式异常，无法确认是否已首通，未进入副本" % mid)
    if state0 == "cleared":
        count = main_pass_count(info, mid)
        text = "本关已有通关记录（passNum=%s），跳过首次挑战，仅继续原重复挑战" % count
        note(SKIPPED, text)
        return result(SKIPPED, text, before=count, after=count)
    before = main_pass_count(info, mid)
    if before is None:
        return result(FAILED, "第 %d 关通关记录无法校验，未进入副本" % mid)
    lock, detail = main_stage_lock(info, mid, protected=protected, need_level=need_level)
    if lock == "protected":
        return result(FAILED, "第 %d 关开启首通保护（首次通关存在封禁风险），不会自动首通" % mid)
    if lock == "invalid":
        return result(FAILED, "前置第 %s 关通关记录格式异常，未进入副本" % detail.get("mid"))
    if lock == "previous":
        return result(FAILED, "前置第 %s 关尚无通关记录，本关未解锁，未进入副本" % detail.get("mid"))
    if lock == "level":
        return result(FAILED, "角色等级未达到第 %d 关要求（需要 %s 级），未进入副本"
                      % (mid, detail.get("need")))
    save_id = info.get("_id")
    note(CHALLENGING, "第 %d 关 %s 正在挑战：已开始创建副本" % (mid, name))

    # 2. 真实创建副本
    try:
        rnd, created = create(mid)
    except Rejected as exc:
        return result(FAILED, "创建副本被服务器拒绝：%s" % _short(exc))
    except Exception as exc:
        return result(UNVERIFIED, "创建副本结果不明（%s）；不会重试，请核对游戏内次数与进度" % _short(exc))
    active = (created, rnd)

    def cleanup():
        """创建后、结算前出错时只做一次失败结算来关闭当前副本。"""
        try:
            finish(active[0], active[1], False)
            return True
        except Exception:
            return False

    # 3. 领取本次掉落 + 等待挑战时长（含可选首领房）
    try:
        if pick is not None:
            pick(mid, created, rnd)
        sleep(max(0.0, float(base_seconds or 0)))
        for room in target_rooms or ():
            rrnd, rroom = create(room)
            active = (rroom, rrnd)
            if pick is not None:
                pick(room, rroom, rrnd)
            sleep(max(0.0, float(boss_seconds or 0)))
    except Rejected as exc:
        closed = cleanup()
        reason = "首领房未进入或领取被拒绝：%s；%s" % (
            _short(exc), "已按失败结算关闭副本" if closed else "关闭副本结果不明")
        return result(FAILED if closed else UNVERIFIED, reason, before=before, created=True)
    except Exception as exc:
        closed = cleanup()
        reason = "挑战过程异常（%s）；%s" % (
            _short(exc), "已按失败结算关闭副本" if closed else "关闭副本失败，结果待核实")
        return result(FAILED if closed else UNVERIFIED, reason, before=before, created=True)

    # 4. 提交胜利结算（只提交一次，任何异常都不重发）
    settled = False
    finish_error = None
    try:
        finish(active[0], active[1], True)
        settled = True
    except Rejected as exc:
        finish_error = ("rejected", _short(exc))
    except Exception as exc:
        finish_error = ("unknown", _short(exc))
    if settled:
        note(AWAITING_SYNC, "胜利结算已提交，正在回读同一存档的通关记录")

    # 5. 回读：同账号、同存档、同关卡；有限次只读复查，不重复提交战斗或消费
    reads = 0
    after = None
    last_exc = None
    mismatch = False
    attempts = 1 if (finish_error and finish_error[0] == "rejected") else attempts_cap
    for attempt in range(attempts):
        if attempt:
            sleep(gap)
        reads += 1
        try:
            fresh = entry()
        except Exception as exc:
            last_exc = exc
            continue
        if not isinstance(fresh, dict):
            last_exc = ValueError("存档回包格式异常")
            continue
        fresh_id = fresh.get("_id")
        if save_id is not None and fresh_id is not None and fresh_id != save_id:
            mismatch = True
            break
        after = main_pass_count(fresh, mid)
        if after is not None and after > before:
            note(CONFIRMED, "passNum %s→%s，首通已确认" % (before, after))
            return result(CONFIRMED, "回读确认首通：passNum %s→%s" % (before, after),
                          before=before, after=after, created=True, settled=settled, reads=reads)

    if mismatch:
        return result(UNVERIFIED, "回读到的存档身份与挑战前不一致，结果待核实；未继续重复挑战",
                      before=before, after=after, created=True, settled=settled, reads=reads)
    if finish_error and finish_error[0] == "rejected":
        reason = "胜利结算被服务器拒绝（%s）" % finish_error[1]
        if after is not None and after != before:
            reason += "；回读 passNum %s→%s" % (before, after)
        return result(FAILED, reason, before=before, after=after, created=True,
                      settled=False, reads=reads)
    if finish_error and finish_error[0] == "unknown":
        return result(UNVERIFIED, "结算回包异常（%s），回读记录未增加（passNum 仍为 %s）；"
                      "结果待核实，未重发结算" % (finish_error[1], after if after is not None else "未知"),
                      before=before, after=after, created=True, settled=False, reads=reads)
    if after is None:
        detail = "回读的通关记录格式异常"
    elif last_exc is not None:
        detail = "回读失败（%s）" % _short(last_exc)
    else:
        detail = "结算回包成功但记录未同步（passNum 仍为 %s，已只读复查 %d 次）" % (after, reads)
    return result(UNVERIFIED, detail + "；结果待核实，未继续重复挑战，请稍后读取进度核对",
                  before=before, after=after, created=True, settled=settled, reads=reads)
