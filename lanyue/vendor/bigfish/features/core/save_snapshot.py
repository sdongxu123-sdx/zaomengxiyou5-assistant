# -*- coding: utf-8 -*-
"""任务结束后的存档快照：复用子进程已鉴权的连接，只补一次进档。

界面拿到这份快照就不必为新次数重新登录（换票 + query_entry + auth + entry），
少一整轮连接。只在父进程设置 ZM5_EMIT_SAVE_STATE=1 的任务上启用。
"""
import json
import os

import events


def selection():
    """父进程用 ZM5_QUOTA_SELECTION 传入界面当前勾选，口径与「读取今日次数」一致。"""
    raw = os.environ.get("ZM5_QUOTA_SELECTION") or ""
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def elite_state(flow, info):
    """重读任务列表：接取/完成状态和「VIP 与每日任务次数」在跑完后都可能变了。

    解析口径与 webui._sync_elite_thread 完全一致；读不到就返回 None，
    界面保留旧状态并在补读时再取，显示成 0 会把「未知」伪装成「已接取」。
    """
    from daily_task_quota import quota_from_info
    from toolbox_core import _ELITE_DAILY_TASKS

    reply = flow.request("scene.questHandler.getQuestList", {})
    if not isinstance(reply, dict) or reply.get("code") != 200 \
            or not isinstance(reply.get("quest"), list):
        return None
    quest = [q for q in reply["quest"] if isinstance(q, dict)
             and q.get("taskClass") == 2 and q.get("id") in _ELITE_DAILY_TASKS]

    def _left(mid):
        rec = (info.get("dungeon") or {}).get(str(mid))
        try:
            used = int((rec or {}).get("dailyCount") or 0) if isinstance(rec, dict) else 0
        except (TypeError, ValueError):
            used = 0
        return max(0, 2 - used)

    return {
        "quota": quota_from_info(info),
        # 缺 status 视为读取失败（交给调用方退回补读），不能当成「未接取」
        "statuses": {int(q["id"]): int(q["status"]) for q in quest},
        # 已接但今日次数用完的关不勾选：勾上也会在执行时被跳过
        "selected": sorted({int(_ELITE_DAILY_TASKS[q["id"]]["mid"]) for q in quest
                            if q.get("status") == 1
                            and _left(int(_ELITE_DAILY_TASKS[q["id"]]["mid"])) > 0}),
    }


def build(info, slot, quota_report, wing, selected=None, elite=None):
    from weekly_progress import weekly_progress

    report = weekly_progress(info, wing)
    report["slot"] = int(slot)
    report["roles"] = [str(info[key]["name"]) for key in ("p1", "p2")
                       if isinstance(info.get(key), dict) and info[key].get("name")]
    payload = {
        "slot": int(slot),
        "quota": quota_report(info, selected),
        "selection": selected,
        "weekly": report,
    }
    if elite is not None:
        payload["elite"] = elite
    return payload


def emit(payload):
    events.emit("SAVE_STATE", payload)
