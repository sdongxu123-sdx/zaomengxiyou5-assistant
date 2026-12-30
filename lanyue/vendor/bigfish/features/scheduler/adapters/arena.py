# -*- coding: utf-8 -*-
"""竞技场 / 斗宠大会适配器：报名、免费挑战、上届领奖。全部单账号、不花点券。"""
import random
import time
from datetime import datetime

from scheduler.adapters import common

HANDLERS = {"arena": ("arenaHandler", "竞技场"),
            "pet_arena": ("petArenaHandler", "斗宠大会")}

# getArenaInfo 里可能表示“已报名”的字段，不同版本命名不一，命中任一即视为已报名
SIGN_FIELDS = ("sign", "signed", "isSign", "isSigned", "signUp", "signup",
               "apply", "applied", "applyStatus", "signStatus")


def _route(handler, action):
    return "scene.%s.%s" % (handler, action)


def _req(flow, route, body):
    """请求；遇到“请勿频繁请求”限流时等待重试，最多 10 次约 30 秒。"""
    reply = flow.request(route, body)
    for _ in range(9):
        if not isinstance(reply, dict) or "频繁" not in str(reply.get("error") or ""):
            return reply
        time.sleep(3)
        reply = flow.request(route, body)
    return reply


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _detail(reply):
    if isinstance(reply, dict):
        return reply.get("error") or reply.get("code")
    return reply


def _money_error(reply):
    if not isinstance(reply, dict):
        return False
    err = reply.get("error")
    return err is not None and any(word in str(err) for word in
                                   ("点券", "ticket", "票", "元宝", "支付", "扣费"))


def _arena_info(flow, handler):
    reply = _req(flow, _route(handler, "getArenaInfo"), {})
    if not isinstance(reply, dict):
        raise RuntimeError("读取%s信息失败：%s" % (handler, reply))
    return reply


def _signed(info):
    for key in SIGN_FIELDS:
        if key in info:
            value = info.get(key)
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(int(value))
            if isinstance(value, str) and value.isdigit():
                return bool(int(value))
    return None


def _free_limit(info):
    cfg = str(info.get("jjcChallengeNum") or "10;5;5;5;5;10;10").split(";")
    index = (datetime.now().weekday() + 1) % len(cfg)   # 配置按周日~周六排列
    try:
        return int(cfg[index])
    except (ValueError, IndexError):
        return 0


def run_signup(ctx, item, handler, label):
    flow, info, account_id, slot = common.login(ctx, item)
    try:
        data = _arena_info(flow, handler)
        signed = _signed(data)
        if signed:
            ctx.log("%s 本周已报名，跳过（%s 槽 %d）" % (label, account_id, slot))
            return {"status": "skipped", "stopReason": "already_signed"}
        reply = _req(flow, _route(handler, "applyFor"), {})
        if not _ok(reply):
            detail = str(_detail(reply))
            if "已" in detail and "报名" in detail:
                ctx.log("%s 服务器提示已报名：%s" % (label, detail))
                return {"status": "skipped", "stopReason": "already_signed"}
            ctx.log("%s 报名被拒绝：%s" % (label, detail))
            return {"status": "failed", "stopReason": "rejected",
                    "error": {"code": "SIGNUP_REJECTED", "message": detail,
                              "retryable": False}}
        after = _arena_info(flow, handler)
        state = _signed(after)
        ctx.log("%s 报名成功（%s 槽 %d）%s" %
                (label, account_id, slot,
                 "" if state is None else "，当前状态 %s" % ("已报名" if state else "未报名")))
        return {"status": "succeeded", "result": {"signed": state}}
    finally:
        flow.disconnect()


def run_battle(ctx, item, handler, label):
    params = item.get("params") or {}
    mode = str(params.get("mode") or "fixed")
    max_times = int(params.get("max_times") or 0)
    fight_delay = bool(params.get("fight_delay", True))
    interval = max(0.0, float(params.get("intervalSeconds") or 5))
    auto_signup = bool(params.get("auto_signup", True))
    flow, info, account_id, slot = common.login(ctx, item)
    try:
        data = _arena_info(flow, handler)
        if auto_signup and not _signed(data):
            sign = _req(flow, _route(handler, "applyFor"), {})
            if _ok(sign):
                ctx.log("%s 本周尚未报名，已先自动报名" % label)
                data = _arena_info(flow, handler)
            elif not ("已" in str(_detail(sign)) and "报名" in str(_detail(sign))):
                ctx.log("%s 自动报名未成功，继续挑战：%s" % (label, _detail(sign)))
        recs = [r for r in data.get("recommend") or [] if r.get("rid")]
        if not recs:
            ctx.log("%s 没有推荐对手，结束" % label)
            return {"status": "failed", "stopReason": "no_target",
                    "error": {"code": "NO_TARGET", "message": "服务器没有推荐对手"}}
        limit = _free_limit(data)
        if max_times > 0:
            limit = min(limit, max_times)
        if limit <= 0:
            ctx.log("%s 今日免费次数为 0，跳过" % label)
            return {"status": "skipped", "stopReason": "quota_full"}
        rid = random.choice(recs)["rid"]
        ctx.log("%s 开始：%s，今日最多 %d 场（只打免费次数，不花点券）" %
                (label, "固定对手" if mode == "fixed" else "每场刷新对手", limit))
        done = 0
        previous = None
        for index in range(limit):
            if ctx.cancelled():
                ctx.log("%s 收到停止请求，第 %d 场后停止" % (label, done))
                return {"status": "cancelled", "stopReason": "cancelled",
                        "result": {"done": done, "limit": limit}}
            if mode == "refresh" and index:
                data = _arena_info(flow, handler)
                recs = [r for r in data.get("recommend") or [] if r.get("rid")]
                if not recs:
                    ctx.log("%s 刷新后没有推荐对手，停止" % label)
                    break
                choices = [r for r in recs if r["rid"] != previous] or recs
                rid = random.choice(choices)["rid"]
            begin_route = "beginArenaBattle"
            begin_body = {"targetId": rid} if handler == "arenaHandler" else {}
            begin = _req(flow, _route(handler, begin_route), begin_body)
            if _money_error(begin):
                ctx.log("%s 创建战斗触发付费，立即停止：%s" % (label, _detail(begin)))
                break
            if not _ok(begin):
                ctx.log("%s 创建战斗失败：%s" % (label, _detail(begin)))
                break
            if fight_delay:
                time.sleep(2.5)
            actual = (begin.get("userData") or {}).get("rid") or rid
            end = _req(flow, _route(handler, "endArenaBattle"),
                       {"targetId": actual, "win": 1})
            if _money_error(end):
                ctx.log("%s 结算触发付费，立即停止：%s" % (label, _detail(end)))
                break
            if not _ok(end):
                ctx.log("%s 结算失败：%s" % (label, _detail(end)))
                break
            done += 1
            previous = actual
            ctx.log("%s 第 %d/%d 场完成：%s" %
                    (label, done, limit, end.get("give") if isinstance(end, dict) else ""))
            ctx.progress(percent=int(done * 100 / limit) if limit else 100,
                         roundsDone=done, roundsTotal=limit,
                         message="第 %d/%d 场" % (done, limit))
            if done < limit and interval:
                time.sleep(interval)
        ctx.log("%s 结束：免费完成 %d/%d 场" % (label, done, limit))
        status = "succeeded" if done else "failed"
        return {"status": status, "stopReason": None if done else "no_battle",
                "result": {"done": done, "limit": limit}}
    finally:
        flow.disconnect()


def run_reward(ctx, item, handler, label):
    flow, info, account_id, slot = common.login(ctx, item)
    try:
        reply = _req(flow, _route(handler, "getReward"), {})
        if not _ok(reply):
            detail = str(_detail(reply))
            ctx.log("%s 上届领奖未完成：%s；本轮不重试" % (label, detail))
            missed = "没有" in detail or "已领" in detail
            return {"status": "skipped" if missed else "failed",
                    "stopReason": "no_reward" if missed else "rejected",
                    "error": None if missed else {"code": "REWARD_REJECTED",
                                                  "message": detail}}
        give = [g for g in reply.get("give") or [] if isinstance(g, dict)]
        if not give:
            ctx.log("%s 上届没有可领奖励" % label)
            return {"status": "skipped", "stopReason": "no_reward"}
        rank = next((int(g.get("count") or 0) for g in give
                     if g.get("type") == "prevRank"), None)
        rewards = ["%s×%s" % (g.get("subType") or g.get("id"), g.get("count"))
                   for g in give if g.get("type") != "prevRank"]
        ctx.log("%s 上届领奖成功：排名 %s，奖励 %s" %
                (label, rank if rank is not None else "未知", "、".join(rewards) or "无"))
        return {"status": "succeeded",
                "result": {"rank": rank, "rewards": rewards}}
    finally:
        flow.disconnect()


def run(ctx, item):
    task_type = str(item.get("taskType") or "")
    handler, label = HANDLERS.get(task_type.replace("_signup", "").replace("_battle", "")
                                  .replace("_reward", ""), (None, None))
    if handler is None:
        raise ValueError("未知竞技场任务：" + task_type)
    if task_type.endswith("_signup"):
        return run_signup(ctx, item, handler, label)
    if task_type.endswith("_battle"):
        return run_battle(ctx, item, handler, label)
    if task_type.endswith("_reward"):
        return run_reward(ctx, item, handler, label)
    raise ValueError("未知竞技场任务：" + task_type)
