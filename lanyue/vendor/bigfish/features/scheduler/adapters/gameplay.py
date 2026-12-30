# -*- coding: utf-8 -*-
"""其它玩法适配器：联盟贡献 / 九灵元圣 / 世界Boss / 通天河 / 星斗幻境 / 斗神大会 / 灵宠乱斗。

都复用各自域目录里已经验证过的实现：适配器只负责登录、传参、把脚本输出收进运行日志。
"""
import queue
import time

from scheduler.adapters import common


def _ok(status=True, result=None, reason=None):
    return {"status": "succeeded" if status else "failed",
            "stopReason": None if status else (reason or "failed"),
            "result": result}


def _enter(flow, slot):
    from scheduler.adapters.teacher_trial import _teacher_module
    return _teacher_module().enter(flow, slot)


def _load(module_name):
    import bootstrap_paths  # noqa: F401  把域目录加入 sys.path
    return __import__(module_name)


def run_union_devote(ctx, item):
    """联盟贡献：只发第 1 档（1000 灵魂），前后核对点券不变。"""
    flow, info, account_id, slot = common.login(ctx, item)
    try:
        league = info.get("league") or {}
        if not league.get("leagueId"):
            raise ValueError("当前存档未加入联盟")
        before = (flow.request("connector.roleHandler.getUserInfo", {}) or {}).get("user") or {}
        reply = flow.request("scene.leagueHandler.leagueDevote", {"devoteId": 1})
        after = (flow.request("connector.roleHandler.getUserInfo", {}) or {}).get("user") or {}
        if "ticket" in before and after.get("ticket") != before.get("ticket"):
            raise RuntimeError("点券余额发生变化：%s → %s" %
                               (before.get("ticket"), after.get("ticket")))
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            detail = str((reply or {}).get("error") or (reply or {}).get("code"))
            ctx.log("%s 贡献未执行：%s；点券不变" % (account_id, detail))
            missed = any(word in detail for word in ("已", "次数", "上限"))
            return {"status": "skipped" if missed else "failed",
                    "stopReason": "already_done" if missed else "rejected",
                    "error": None if missed else {"code": "DEVOTE_REJECTED",
                                                  "message": detail}}
        ctx.log("%s 贡献成功；奖励 %s；点券 %s→%s" %
                (account_id, reply.get("give"), before.get("ticket"), after.get("ticket")))
        return _ok(True, {"give": reply.get("give")})
    finally:
        flow.disconnect()


def run_union_boss(ctx, item):
    """九灵元圣：入场 → 每秒上报伤害 → 等结算推送 → 退出。"""
    params = item.get("params") or {}
    level = int(params.get("level") or 0)
    percent = float(params.get("percent_per_minute") or 0.2)
    target = float(params.get("target_percent") or 5.0)
    max_seconds = int(params.get("max_seconds") or 0)
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("union_boss")
    with common.capture_logs(ctx):
        success = module.run(level, percent_per_minute=percent, max_seconds=max_seconds,
                             target_percent=target, connector=lambda: flow,
                             entry=lambda flow: _enter(flow, slot), label=account_id)
    return _ok(bool(success), {"settled": bool(success)},
               "no_settlement" if not success else None)


def run_world_boss(ctx, item):
    """世界Boss（三界共伐）：进房 → 按战力估算伤害上报 → 等结算。"""
    params = item.get("params") or {}
    boss_id = int(params.get("boss_id") or 960101)
    target = float(params.get("target_percent") or 5.05)
    max_seconds = int(params.get("max_seconds") or 0)
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("world_boss")
    original = module._connect
    module._connect = lambda: flow
    try:
        with common.capture_logs(ctx):
            success = module.run(boss_id=boss_id, target_percent=target,
                                 max_seconds=max_seconds)
    finally:
        module._connect = original
    return _ok(bool(success), {"settled": bool(success)},
               "no_settlement" if not success else None)


def run_tongtian_rob(ctx, item):
    """通天河抢船：只在免费次数内抢，海舰可选。"""
    params = item.get("params") or {}
    max_wait = int(params.get("max_wait_seconds") or 600)
    sea_only = bool(params.get("sea_only", False))
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("tongtian_rob")
    try:
        try:
            with common.capture_logs(ctx):
                result = module._rob(flow, info, slot, max_wait, sea_only) or {}
        except Exception as exc:
            text = str(exc)
            missed = any(word in text for word in ("已用完", "未开启", "暂未开放", "关闭"))
            ctx.log("抢船未执行：%s" % text)
            return {"status": "skipped" if missed else "failed",
                    "stopReason": "river_closed" if missed else "error",
                    "error": None if missed else {"code": "ROB_FAILED", "message": text}}
        text = str(result.get("text") or "")
        ok = bool(result.get("ok"))
        ctx.log("抢船结果：%s" % (text or ("成功" if ok else "未成功")))
        missed = any(word in text for word in ("已用完", "未开启", "暂未开放"))
        return {"status": "succeeded" if ok else ("skipped" if missed else "failed"),
                "stopReason": None if ok else ("quota_full" if missed else "not_rob"),
                "result": result}
    finally:
        flow.disconnect()


def run_tongtian_escort(ctx, item):
    """通天河派船：上一艘到港先领奖，可选免费刷到海舰，再发船；发船后重进档核对在途船。"""
    params = item.get("params") or {}
    upgrade_first = bool(params.get("upgrade_first", True))
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("tongtian_rob")
    try:
        try:
            with common.capture_logs(ctx):
                # 上一艘船到港未领奖会卡住后续所有步骤：先领奖再往下走
                active = module._active_escort(info)
                if active and (int(active.get("endTime") or 0)
                               - int(info.get("serverTime") or time.time() * 1000)) <= 0:
                    step = module._single_action(flow, info, "reward", slot) or {}
                    ctx.log("先领奖：%s" % (str(step.get("text") or "未返回")))
                    after = module._after_state(flow, slot)
                    if after:
                        info = after
                if upgrade_first:
                    step = module._single_action(flow, info, "upgrade", slot) or {}
                    step_text = str(step.get("text") or "")
                    ctx.log("船档准备：%s" % (step_text or "未返回"))
                    if not step.get("ok"):
                        busy = any(word in step_text for word in ("正在护送", "待领奖", "未开启", "暂未开放"))
                        return {"status": "skipped" if busy else "failed",
                                "stopReason": "escort_busy" if busy else "upgrade_rejected",
                                "result": step}
                    if step.get("sent"):
                        after = module._after_state(flow, slot)
                        if after:
                            info = after
                result = module._single_action(flow, info, "escort", slot) or {}
                if result.get("sent"):
                    after = module._after_state(flow, slot)
                    if after:
                        module._verify_result("escort", after, result)
        except Exception as exc:
            text = str(exc)
            missed = any(word in text for word in ("已用完", "未开启", "暂未开放", "关闭"))
            ctx.log("派船未执行：%s" % text)
            return {"status": "skipped" if missed else "failed",
                    "stopReason": "river_closed" if missed else "error",
                    "error": None if missed else {"code": "ESCORT_FAILED", "message": text}}
        text = str(result.get("text") or "")
        ok = bool(result.get("ok"))
        ctx.log("派船结果：%s" % (text or ("成功" if ok else "未成功")))
        if ok:
            return _ok(True, result)
        if "请到游戏内确认" in text:
            return {"status": "uncertain", "stopReason": "verify_failed", "result": result}
        missed = any(word in text for word in ("已用完", "请先领奖", "正在护送", "还需", "未开启", "暂未开放"))
        return {"status": "skipped" if missed else "failed",
                "stopReason": "quota_full" if missed else "escort_rejected",
                "result": result}
    finally:
        flow.disconnect()


def run_star_maze(ctx, item):
    """星斗幻境：只走免费路线，一次通关若干大层。

    登录走长驻连接（复用界面挂住的同账号同槽，或在工作进程里新挂，
    任务结束释放）；任务全程与界面共用一条会话，界面开页不再顶号。
    """
    try:
        flow, info, account_id, slot, release_after = common.login_held(ctx, item)
    except Exception as exc:
        ctx.log("登录失败，任务未执行：%s" % exc)
        return {"status": "failed", "stopReason": "login_failed",
                "error": {"code": "LOGIN_FAILED", "message": str(exc)}}
    try:
        module = _load("star_maze")
        with common.capture_logs(ctx):
            module.run_star_maze(flow, info, slot)
        return _ok(True)
    except (TimeoutError, ConnectionError, OSError, RuntimeError) as exc:
        text = str(exc)
        ctx.log("任务中断：%s（连接被顶号或断开；不自动重登，避免顶掉界面连接）" % text)
        return {"status": "failed", "stopReason": "connection_lost",
                "error": {"code": "CONNECTION_LOST", "message": text}}
    finally:
        try:
            flow.disconnect()
        finally:
            if release_after:
                holder = getattr(ctx.runner, "holder", None)
                if holder is not None:
                    holder.release_task(flow, "任务结束，长连接释放")


def _queue_events(flow, module):
    events = queue.Queue()
    for route in module.EVENTS:
        flow.on(route, lambda body, name=route: events.put((name, body)))
    return events


def _drain(events):
    while not events.empty():
        events.get_nowait()


def run_doushen(ctx, item):
    """斗神大会：按配置场数连续匹配；机器人对手直接结算。可按今日乱斗币目标提前收工。"""
    params = item.get("params") or {}
    matches = max(1, int(params.get("matches") or 3))
    match_seconds = int(params.get("match_seconds") or 90)
    battle_seconds = int(params.get("battle_seconds") or 600)
    fight = bool(params.get("fight", True))
    coin_target = int(params.get("coin_target") or 0)
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("pvp_idle")
    events = _queue_events(flow, module)
    played = 0
    state = {}
    coins = module._daily_coins(info)
    try:
        with common.capture_logs(ctx):
            if coin_target and coins >= coin_target:
                ctx.log("今日乱斗币已 %d/%d，本次跳过" % (coins, coin_target))
                return _ok(True, {"played": 0, "coins": coins})
            before = module._match_count(info)
            for number in range(matches):
                if ctx.cancelled():
                    ctx.log("收到停止请求，已打 %d 场" % played)
                    break
                _drain(events)
                ctx.log("第 %d/%d 场" % (number + 1, matches))
                if not module._one_match(flow, events, slot, before,
                                         match_seconds, battle_seconds, fight=fight,
                                         state=state):
                    break
                played += 1
                info = _enter(flow, slot)
                before = module._match_count(info)
                coins = max(state.get("coins") or 0, module._daily_coins(info))
                ctx.progress(percent=int(played * 100 / matches), roundsDone=played,
                             roundsTotal=matches,
                             message="已打 %d/%d 场，今日乱斗币 %d" % (played, matches, coins))
                if coin_target and coins >= coin_target:
                    ctx.log("今日乱斗币已 %d/%d，提前收工" % (coins, coin_target))
                    break
                if number + 1 < matches:
                    time.sleep(3)
        return _ok(played > 0, {"played": played, "coins": coins},
                   "no_match" if not played else None)
    finally:
        flow.disconnect()


def run_pet_riot(ctx, item):
    """灵宠乱斗：匹配后保持在线挂机，服务器结算即结束本场。"""
    params = item.get("params") or {}
    matches = max(1, int(params.get("matches") or 4))
    match_seconds = int(params.get("match_seconds") or 90)
    battle_seconds = int(params.get("battle_seconds") or 600)
    flow, info, account_id, slot = common.login(ctx, item)
    module = _load("pet_brawl")
    events = _queue_events(flow, module)
    played = 0
    try:
        with common.capture_logs(ctx):
            for number in range(matches):
                if ctx.cancelled():
                    ctx.log("收到停止请求，已打 %d 场" % played)
                    break
                _drain(events)
                ctx.log("第 %d/%d 场" % (number + 1, matches))
                ok, daily = module._one_match(flow, events, match_seconds, battle_seconds)
                if not ok:
                    break
                played += 1
                ctx.progress(percent=int(played * 100 / matches), roundsDone=played,
                             roundsTotal=matches, message="已打 %d/%d 场" % (played, matches))
                if daily is not None and daily >= module.COIN_DAY_MAX:
                    ctx.log("今日乱斗币已达上限 %d，结束" % module.COIN_DAY_MAX)
                    break
                if number + 1 < matches:
                    time.sleep(3)
        return _ok(played > 0, {"played": played},
                   "no_match" if not played else None)
    finally:
        flow.disconnect()


def run_pet_pve(ctx, item):
    """万兽秘境：免费首通 + 重复刷次数，长连接复用，不花点券。"""
    params = item.get("params") or {}
    repeats = max(0, int(params.get("repeats") if params.get("repeats") is not None else 2))
    auto_first = bool(params.get("auto_first", True))
    battle_wait = int(params.get("battle_wait") or 20)
    try:
        flow, info, account_id, slot, release_after = common.login_held(ctx, item)
    except Exception as exc:
        ctx.log("登录失败，任务未执行：%s" % exc)
        return {"status": "failed", "stopReason": "login_failed",
                "error": {"code": "LOGIN_FAILED", "message": str(exc)}}
    module = _load("pet_pve")
    events = _queue_events(flow, module) if hasattr(flow, "on") else None
    try:
        with common.capture_logs(ctx):
            summary = module.run(flow, repeats=repeats, auto_first=auto_first,
                                 battle_wait=battle_wait, events=events,
                                 cancelled=ctx.cancelled,
                                 progress=lambda **kw: ctx.progress(**kw))
        played = summary["first"] + summary["repeated"]
        ctx.progress(percent=100, roundsDone=played,
                     message="首通 %d 层，重复 %d 次，乱斗币+%d"
                     % (summary["first"], summary["repeated"], summary["coins"]))
        stopped = summary.get("stopped")
        if stopped in (None, "cancelled"):
            return _ok(played > 0, summary, "no_battle" if not played else None)
        if stopped == "verify_failed":
            return {"status": "uncertain", "stopReason": "verify_failed",
                    "result": summary}
        if stopped == "loss":
            return {"status": "failed", "stopReason": "loss", "result": summary}
        missed = any(word in stopped for word in ("已用完", "次数", "上限", "未开启", "暂未开放"))
        ctx.log("万兽秘境未执行：%s" % stopped)
        return {"status": "skipped" if missed else "failed",
                "stopReason": "quota_full" if missed else "rejected",
                "result": summary}
    except (TimeoutError, ConnectionError, OSError, RuntimeError) as exc:
        text = str(exc)
        ctx.log("任务中断：%s（连接被顶号或断开；不自动重登，避免顶掉界面连接）" % text)
        return {"status": "failed", "stopReason": "connection_lost",
                "error": {"code": "CONNECTION_LOST", "message": text}}
    finally:
        try:
            flow.disconnect()
        finally:
            if release_after:
                holder = getattr(ctx.runner, "holder", None)
                if holder is not None:
                    holder.release_task(flow, "任务结束，长连接释放")


def run_brawl_shop(ctx, item):
    """乱斗商店周兑换：只买勾选商品，每商品单请求，买完重进档一次核对。"""
    params = item.get("params") or {}
    picks = {42842: int(params.get("xuerong") or 0),
             42838: int(params.get("sanxian") or 0),
             42843: int(params.get("lingqi") or 0)}
    if not any(v > 0 for v in picks.values()):
        ctx.log("未勾选兑换商品，任务未执行")
        return {"status": "skipped", "stopReason": "nothing_selected"}
    try:
        flow, info, account_id, slot, release_after = common.login_held(ctx, item)
    except Exception as exc:
        ctx.log("登录失败，任务未执行：%s" % exc)
        return {"status": "failed", "stopReason": "login_failed",
                "error": {"code": "LOGIN_FAILED", "message": str(exc)}}
    module = _load("brawl_shop")
    try:
        with common.capture_logs(ctx):
            summary = module.run(flow, info, picks,
                                 reread=lambda: _enter(flow, slot))
        if summary["problems"]:
            return {"status": "uncertain", "stopReason": "verify_failed",
                    "result": summary}
        bought = sum(i["count"] for i in summary["bought"])
        return _ok(bought > 0, summary, "all_skipped" if not bought else None)
    except (TimeoutError, ConnectionError, OSError, RuntimeError) as exc:
        text = str(exc)
        ctx.log("任务中断：%s（不自动重发购买请求）" % text)
        reason = "purchase_failed" if "购买" in text else "connection_lost"
        return {"status": "failed", "stopReason": reason,
                "error": {"code": reason.upper(), "message": text}}
    finally:
        try:
            flow.disconnect()
        finally:
            if release_after:
                holder = getattr(ctx.runner, "holder", None)
                if holder is not None:
                    holder.release_task(flow, "任务结束，长连接释放")


RUNNERS = {
    "union_devote": run_union_devote,
    "union_boss": run_union_boss,
    "world_boss": run_world_boss,
    "tongtian_rob": run_tongtian_rob,
    "tongtian_escort": run_tongtian_escort,
    "star_maze": run_star_maze,
    "doushen": run_doushen,
    "pet_riot": run_pet_riot,
    "pet_pve": run_pet_pve,
    "brawl_shop": run_brawl_shop,
}


def run(ctx, item):
    runner = RUNNERS.get(str(item.get("taskType") or ""))
    if runner is None:
        raise ValueError("未知玩法任务：" + str(item.get("taskType")))
    return runner(ctx, item)
