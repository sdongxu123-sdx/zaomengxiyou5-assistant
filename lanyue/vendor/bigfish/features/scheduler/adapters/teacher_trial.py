# -*- coding: utf-8 -*-
"""师徒副本适配器：把 core/teacher_trial.py 包装成调度任务。

accountId 约定为 DATA_DIR/accounts/<accountId>.json 的文件名（不含扩展名），
和现有账号库保持一致；Cookie 只在适配器内部读取，不进入配置和日志。
"""
import json
import os
import time
from datetime import datetime, timedelta

from runtime_paths import data_path
from scheduler.adapters import common
from scheduler.store import TZ, now_iso

WEEKDAY_DEFAULT = 1          # 周一
ROLE_LABELS = {"teacher": "师尊券", "student": "徒弟券"}


def _teacher_module():
    import bootstrap_paths  # noqa: F401  把 core 等域目录加入 sys.path
    import teacher_trial
    return teacher_trial


def account_path(account_id):
    name = str(account_id or "").strip()
    if not name or os.path.basename(name) != name:
        raise ValueError("accountId 非法：%r" % account_id)
    if name.lower().endswith(".json"):
        name = name[:-5]
    path = os.path.join(data_path("accounts"), name + ".json")
    if not os.path.isfile(path):
        raise ValueError("本机账号库没有 %s.json" % name)
    return path


def load_account(account_id):
    with open(account_path(account_id), encoding="utf-8") as stream:
        account = json.load(stream)
    if not isinstance(account, dict) or not account.get("uid"):
        raise ValueError("账号文件缺少 uid：%s" % account_id)
    return account


def week_bounds(server_ms):
    """按游戏服 serverTime 计算周一 00:00（+08:00）起的周界；拿不到返回 (None, None)。"""
    try:
        stamp = float(server_ms)
    except (TypeError, ValueError):
        return None, None
    if stamp <= 0:
        return None, None
    current = datetime.fromtimestamp(stamp / 1000.0, TZ)
    start = (current - timedelta(days=current.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return start.isoformat(timespec="seconds"), (start + timedelta(days=7)).isoformat(timespec="seconds")


def quota_state(account_id, role, used, money, server_ms):
    module = _teacher_module()
    limit = int(module.LIMITS[role])
    start, end = week_bounds(server_ms)
    return {
        "taskType": "teacher_trial",
        "accountId": str(account_id),
        "role": role,
        "period": "weekly",
        "periodStart": start,
        "periodEnd": end,
        "timezone": "Asia/Shanghai",
        "resetSource": "server_time",
        "resetConfidence": "assumed",
        "used": int(used),
        "limit": limit,
        "remaining": max(0, limit - int(used)),
        "balance": int(money),
        "counter": module.COUNTERS[role],
        "refreshedAt": now_iso(),
    }


def verify_pair(payload):
    """校验账号对与师徒关系，并返回双方周次数；对应 POST /accounts/verify-pair。"""
    module = _teacher_module()
    master_id = str(payload.get("masterAccountId") or "")
    student_id = str(payload.get("studentAccountId") or "")
    master_slot = int(payload.get("masterSlot") or 0)
    student_slot = int(payload.get("studentSlot") or 0)
    only_role = payload.get("role")
    reasons = []
    if not master_id or not student_id:
        reasons.append("必须同时指定师尊与徒弟账号")
    elif master_id == student_id:
        reasons.append("师尊与徒弟不能使用同一个登录账号")
    if reasons:
        return {"valid": False, "reasons": reasons,
                "relation": {"linked": False}, "quotas": []}

    flows = []
    try:
        master_account = load_account(master_id)
        student_account = load_account(student_id)
        master, master_info = module.connect(master_account, master_slot)
        flows.append(master)
        student, student_info = module.connect(student_account, student_slot)
        flows.append(student)
        linked = int(module.master_uid(student)) == int(master_account["uid"])
        if not linked:
            reasons.append("RELATION_MISMATCH：所选徒弟未绑定该师尊")
        quotas = []
        if only_role in (None, "", "teacher"):
            used, money = module.status(master_info, "teacher")
            quotas.append(quota_state(master_id, "teacher", used, money, master_info.get("serverTime")))
        if only_role in (None, "", "student"):
            used, money = module.status(student_info, "student")
            quotas.append(quota_state(student_id, "student", used, money, student_info.get("serverTime")))
        return {
            "valid": linked,
            "reasons": reasons,
            "relation": {"linked": linked, "masterAccountId": master_id,
                         "studentAccountId": student_id},
            "quotas": quotas,
        }
    except Exception as exc:
        return {"valid": False, "reasons": [str(exc)],
                "relation": {"linked": False}, "quotas": []}
    finally:
        for flow in flows:
            try:
                flow.disconnect()
            except Exception:
                pass


def _snapshot(used, money, limit, role):
    if used is None:
        return {}
    used = int(used)
    return {role: {
        "used": used,
        "limit": int(limit),
        "remaining": max(0, int(limit) - used),
        "balance": money,
    }}


def _result(summary, role, params):
    module = _teacher_module()
    limit = int(module.LIMITS[role])
    result = {
        "roundsAttempted": int(summary.get("attempted") or 0),
        "roundsSucceeded": int(summary.get("succeeded") or 0),
        "quotaBefore": _snapshot(summary.get("used_before"), summary.get("money_before"), limit, role),
        "quotaAfter": _snapshot(summary.get("used_after"), summary.get("money_after"), limit, role),
        "balanceBefore": ({role: int(summary["money_before"])} if summary.get("money_before") is not None else {}),
        "balanceAfter": ({role: int(summary["money_after"])} if summary.get("money_after") is not None else {}),
    }
    if params.get("verifyReward", True):
        result["verification"] = {
            "verified": bool(summary.get("succeeded")),
            "checkedAt": now_iso(),
            "evidence": {"counter": module.COUNTERS[role],
                         "currency": module.CURRENCIES[role],
                         "rounds": int(summary.get("succeeded") or 0)},
        }
    return result


def run(ctx, item):
    module = _teacher_module()
    params = item.get("params") or {}
    role = str(params.get("role") or "")
    if role not in ("teacher", "student"):
        raise ValueError("params.role 必须是 teacher 或 student")
    accounts = item.get("accounts") or {}
    master_ref = accounts.get("master") or {}
    student_ref = accounts.get("student") or {}
    if not master_ref.get("accountId") or not student_ref.get("accountId"):
        raise ValueError("师徒副本必须绑定 master 与 student 两个账号")
    master_account = load_account(master_ref["accountId"])
    student_account = load_account(student_ref["accountId"])
    master_slot = int(master_ref.get("slot") or 0)
    student_slot = int(student_ref.get("slot") or 0)
    if str(master_account.get("uid")) == str(student_account.get("uid")):
        raise ValueError("师尊与徒弟不能使用同一个登录账号")

    limit = int(module.LIMITS[role])
    fill_remaining = bool(params.get("fill_remaining", True))
    if fill_remaining:
        requested = int(params.get("max_rounds") or limit)
    else:
        requested = int(params.get("times") or limit)
    requested = max(1, min(limit, requested))
    interval = float(params.get("intervalSeconds", 10))
    max_duration = int(params.get("max_duration_sec", 3600))
    deadline = time.time() + max(60, max_duration)
    stopped_for_time = [False]

    def cancelled():
        if time.time() >= deadline:
            stopped_for_time[0] = True
            return True
        return ctx.cancelled()

    def on_progress(kind, data):
        data = data or {}
        if kind == "plan":
            total = int(data.get("planned") or 0)
            ctx.log("计划执行 %d 轮（本周已用 %s/%d，券余额 %s）" %
                    (total, data.get("used"), limit, data.get("balance")))
            ctx.progress(roundsTotal=total, roundsDone=0, percent=0,
                         message="计划执行 %d 轮" % total)
            ctx.quota(role, data)
        elif kind == "round_done":
            done = int(data.get("index") or 0)
            total = int(data.get("rounds") or 0)
            percent = int(done * 100 / total) if total else 100
            ctx.progress(roundsTotal=total, roundsDone=done, percent=percent,
                         message="第 %d/%d 轮完成" % (done, total))
            ctx.quota(role, data)
        elif kind == "quota_full":
            ctx.progress(percent=100, roundsTotal=0, roundsDone=0,
                         message="本周次数已满")
            ctx.quota(role, data)
        elif kind == "cancelled":
            ctx.log("收到停止请求，在轮次边界停止")

    ctx.log("开始师徒副本：%s，账号 %s / %s，角色 %s" %
            (ROLE_LABELS[role], master_ref["accountId"], student_ref["accountId"], role))
    try:
        # 脚本自己的 print（含每轮奖励核对、券余额变化）一并收进运行日志
        with common.capture_logs(ctx):
            summary = module.run(
                master_account, master_slot, student_account, student_slot,
                role, requested, interval, progress=on_progress, cancelled=cancelled,
            ) or {}
    except Exception as exc:
        summary = getattr(exc, "scheduler_summary", {}) or {}
        uncertain = "结算已提交" in str(exc)
        if stopped_for_time[0]:
            summary["stop_reason"] = "max_duration"
        return {
            "status": "uncertain" if uncertain else "failed",
            "stopReason": "uncertain" if uncertain else "failed",
            "error": {"code": "RUN_UNCERTAIN" if uncertain else "RUN_FAILED",
                      "message": str(exc), "retryable": False},
            "result": _result(summary, role, params),
        }

    reason = summary.get("stop_reason")
    if stopped_for_time[0] and reason in (None, "cancelled", "finished"):
        reason = "max_duration"
        summary["stop_reason"] = reason
    if reason == "quota_full":
        status = "skipped"
    elif reason == "cancelled":
        status = "cancelled"
    elif reason in (None, "finished", "max_rounds", "max_duration"):
        status = "succeeded"
    else:
        status = "failed"
    ctx.log("师徒副本结束：计划 %s 轮，成功 %s 轮，原因 %s" %
            (summary.get("planned"), summary.get("succeeded"), reason or "finished"))
    if params.get("verifyReward", True) and summary.get("used_after") is not None:
        ctx.log("核对奖励：本周已用 %s/%d，券余额 %s" %
                (summary.get("used_after"), limit, summary.get("money_after")))
    return {
        "status": status,
        "stopReason": reason if reason != "finished" else None,
        "result": _result(summary, role, params),
    }
