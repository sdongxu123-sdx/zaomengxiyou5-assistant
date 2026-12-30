# -*- coding: utf-8 -*-
"""Lanyue built-in read-only adapter for the original fairy dispatch status.

No command-line arguments are accepted. This is the only entry point wired
into the workbench for dispatch; none of the original write actions can be
reached through it. Only whitelisted, display-oriented values are emitted.
"""
import json
import sys


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _plain_fairy(fairy):
    if not isinstance(fairy, dict):
        return None
    name = fairy.get("name")
    step = fairy.get("step")
    if not isinstance(name, str) or not name or isinstance(step, bool) or not isinstance(step, int):
        return None
    return {"name": name[:80], "step": step}


def _plain_task(task):
    if not isinstance(task, dict) or task.get("grade") not in ("S", "A", "B", "C"):
        return None
    name, boss, cd_text = (task.get(k) for k in ("name", "boss", "cdText"))
    if not all(isinstance(v, str) for v in (name, boss, cd_text)):
        return None
    condition2 = task.get("condition2")
    if isinstance(condition2, bool) or not isinstance(condition2, int):
        return None
    return {"grade": task["grade"], "name": name[:120], "boss": boss[:120],
            "cd_text": cd_text[:60], "condition2": condition2}


def payload():
    import daily_auto as da
    import fairy_api as api
    import fairy_data as fd
    import fairy_run as fr

    # The original read-only status path; no --apply and no refresh/collect flows.
    flow = fr.connect()
    try:
        info = fr.entry(flow)
    finally:
        flow.disconnect()
    status = fr.get_status(info, fd.DEFAULT_CONFIG_DIR)
    help_, quota = status["help"], status["quota"]
    fairies = status["fairies"] if isinstance(status["fairies"], list) else []
    by_id = {f.get("entityId"): _plain_fairy(f) for f in fairies if isinstance(f, dict)}
    slots = []
    for row in status["slots"]:
        state = row.get("state") or {}
        task = _plain_task(row.get("task"))
        reward = []
        for item in row.get("slotReward") or []:
            if not isinstance(item, dict):
                continue
            name, count, sub = item.get("name"), item.get("count"), item.get("subType")
            if isinstance(name, str) and name and isinstance(count, int) and not isinstance(count, bool):
                reward.append({"name": name[:120], "count": count, "sub_type": sub})
        assigned = [by_id.get(fid) or {"name": "已派遣幻兽", "step": None} for fid in row.get("fairyIds") or []]
        pick = row.get("pick") if isinstance(row.get("pick"), dict) else {}
        choice = {"ok": pick.get("ok") is True, "reason": str(pick.get("reason") or "")[:180],
                  "first": _plain_fairy(pick.get("first")), "second": _plain_fairy(pick.get("second"))}
        slots.append({"pos": _safe_int(row.get("pos"), -1), "state": str(state.get("state") or ""),
                      "remain_ms": _safe_int(state.get("remainMs")), "task": task,
                      "server_reward": reward, "assigned": assigned, "choice": choice})
    numeric_help = {k: _safe_int(help_.get(k)) for k in
                    ("stallNum", "refreshDayNum", "refreshTicketMaxNum", "sendDayNum", "refreshTicket", "sendTicket", "completeTicket")}
    numeric_quota = {k: _safe_int(quota.get(k)) for k in
                     ("refreshFreeUsed", "refreshFreeTotal", "refreshFreeLeft", "refreshTicketUsed", "refreshTicketTotal",
                      "sendUsed", "sendTotal", "sendLeft")}
    return {"slots": slots, "quota": numeric_quota, "help": numeric_help,
            "fairy_count": len(fairies),
            "on_role_count": sum(1 for f in fairies if isinstance(f, dict) and f.get("role") is not None)}


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        return 2
    try:
        data = payload()
    except Exception:
        # Never relay transport/login/config exceptions: they may contain paths or credentials.
        return 1
    sys.stdout.write("__FAIRY_DISPATCH_STATE__" + json.dumps(data, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
