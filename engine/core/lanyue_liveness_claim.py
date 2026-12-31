# -*- coding: utf-8 -*-
"""Growth-path liveness rewards for the product-owned daily task runner.

Only already-completed reward claims are allowed. The catalog comes from the
bundled official configuration. A task is submitted only when a fresh server
quest list marks it claimable; a milestone is submitted only when a fresh save
has reached its points and does not already record it. A failed or uncertain
write stops the remainder of this task. No scans, purchases or retries.
"""

import json
from lanyue_reward_names import format_reward_rows, _table


def _integer(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _tables():
    from game_version import latest_config_folder
    root = latest_config_folder()
    if root is None:
        raise RuntimeError("缺少最新官方活动配置，未发送领取")
    tasks, tiers = {}, []
    for name in ("Liveness", "LivenessReward"):
        try:
            data = json.loads((root / (name + ".json")).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError):
            raise RuntimeError("官方活跃度配置无法读取，未发送领取")
        if not isinstance(data, dict) or not data:
            raise RuntimeError("官方活跃度配置无效，未发送领取")
        if name == "Liveness":
            for key, row in data.items():
                if not isinstance(row, dict):
                    continue
                qid, point = _integer(row.get("id") or key), _integer(row.get("activePoint"))
                title = row.get("name")
                if qid is None or qid <= 0 or point is None or point < 0 or not isinstance(title, str) or not title.strip():
                    raise RuntimeError("官方活跃任务配置无效，未发送领取")
                tasks[qid] = {"name": " ".join(title.split())[:40], "point": point}
        else:
            for key, row in data.items():
                if not isinstance(row, dict):
                    raise RuntimeError("官方活跃里程碑配置无效，未发送领取")
                rid, kind, need = _integer(row.get("id") or key), _integer(row.get("livenessType")), _integer(row.get("activePoint"))
                if rid is None or rid <= 0 or kind not in (0, 1) or need is None or need < 0:
                    raise RuntimeError("官方活跃里程碑配置无效，未发送领取")
                tiers.append((rid, kind, need))
    if not tasks or not tiers:
        raise RuntimeError("官方活跃度配置为空，未发送领取")
    return tasks, sorted(tiers)


def _checked(reply, what, allow_missing_code=False):
    if not isinstance(reply, dict):
        raise RuntimeError(what + "回包格式不明")
    if reply.get("error") or reply.get("code", 200 if allow_missing_code else None) != 200:
        raise RuntimeError(what + "未成功")
    return reply


def _state(info):
    info = info if isinstance(info, dict) else {}
    result = {}
    for short, key in (("daily", "everyDaySetting"), ("weekly", "everyWeekSetting")):
        node = info.get(key)
        if not isinstance(node, dict):
            raise RuntimeError("存档缺少成长活跃度记录，未发送里程碑领取")
        points = _integer(node.get("activePoint"))
        if points is None or not 0 <= points <= 10**7:
            raise RuntimeError("服务器活跃度无法核对，未发送里程碑领取")
        history = node.get("livenessReward")
        if history is None:
            claimed = set()
        elif isinstance(history, dict):
            claimed = {str(k) for k in history}
        elif isinstance(history, (list, tuple, set)):
            claimed = {str(k) for k in history}
        else:
            raise RuntimeError("服务器活跃领奖记录无法核对，未发送里程碑领取")
        result[short] = points
        result[short + "_claimed"] = claimed
    return result


def _sync(state, reply, gained=0):
    """Use server settings when returned; otherwise apply the known task gain."""
    for short, key in (("daily", "everyDaySetting"), ("weekly", "everyWeekSetting")):
        node = reply.get(key) if isinstance(reply, dict) else None
        if isinstance(node, dict) and _integer(node.get("activePoint")) is not None:
            state[short] = _integer(node.get("activePoint"))
            history = node.get("livenessReward")
            if isinstance(history, (dict, list, tuple, set)):
                state[short + "_claimed"] = {str(k) for k in history}
        else:
            state[short] += gained


def _fresh_quests(flow):
    try:
        reply = flow.request("scene.questHandler.getQuestList", {})
    except Exception:
        raise RuntimeError("刷新活跃任务列表失败，未发送任何领取")
    _checked(reply, "刷新活跃任务列表")
    rows = reply.get("quest")
    if not isinstance(rows, list):
        raise RuntimeError("活跃任务列表格式不明，未发送任何领取")
    return rows


def _fresh_info(flow):
    try:
        slot = getattr(flow, "_lanyue_slot", None)
        if slot is None:
            from daily_auto import RECORD_INDEX
            slot = RECORD_INDEX
        if type(slot) is not int or not 0 <= slot <= 7:
            raise ValueError("当前存档未确认")
        reply = flow.request(
            "connector.entryHandler.entry",
            {"index": slot, "userAgent": flow.user_agent},
        )
    except Exception:
        raise RuntimeError("刷新当前存档失败，未发送后续领取")
    _checked(reply, "刷新当前存档")
    info = reply.get("info")
    if not isinstance(info, dict):
        raise RuntimeError("当前存档格式不明，未发送后续领取")
    return info


def claim_liveness(flow, info=None):
    """Claim completed tasks and reached milestones, with no blind id scans."""
    tasks, tiers = _tables()
    rows = _fresh_quests(flow)
    known = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        qid, status = row.get("id"), row.get("status")
        # Server quest IDs may be integers or digit strings. Do not coerce
        # fractional numbers, booleans or other types into a configured ID.
        if isinstance(qid, str) and qid.isascii() and qid.isdecimal() and len(qid) <= 12:
            qid = int(qid)
        if type(qid) is not int or qid not in tasks:
            continue
        if type(status) is not int or status not in (0, 1, 2, 3):
            raise RuntimeError("服务器活跃任务状态格式异常，未发送领取")
        if qid in known and known[qid] != status:
            raise RuntimeError("服务器活跃任务状态不一致，未发送领取")
        known[qid] = status
    ready = {qid for qid, status in known.items() if status == 2}
    print("[成长活跃] 新列表确认可领任务 %d 项（只匹配官方 Liveness 配置）" % len(ready), flush=True)
    claimed_tasks = 0
    for qid in sorted(ready):
        task = tasks[qid]
        try:
            reply = flow.request("scene.questHandler.commitQuest", {"qId": qid})
        except Exception:
            raise RuntimeError("提交已完成任务奖励后未取得确认，停止后续领取")
        if not isinstance(reply, dict) or reply.get("error") or reply.get("code") != 200:
            print("[成长活跃] 任务「%s」本次未领到，随后重新向服务器核对（不重试）" % task["name"], flush=True)
            continue
        claimed_tasks += 1
        print("[成长活跃] 已领取任务「%s」，配置活跃点 +%d" % (task["name"], task["point"]), flush=True)
    # Even a zero-ready or rejected-task result is not proof that the
    # caller's earlier snapshot still represents current eligibility. Use the
    # current slot's server snapshot before choosing any milestone.
    info = _fresh_info(flow)
    state = _state(info)
    print("[成长活跃] 服务器核对：今日 %d 分、本周 %d 分" % (state["daily"], state["weekly"]), flush=True)
    claimed_tiers = attempted_tiers = 0
    # Daily tiers first, then weekly. Recheck every tier against current state.
    for rid, kind, need in sorted(tiers, key=lambda x: (x[1], x[2], x[0])):
        key = "weekly" if kind == 1 else "daily"
        if str(rid) in state[key + "_claimed"] or state[key] < need:
            continue
        attempted_tiers += 1
        try:
            reply = flow.request("scene.livenessHandler.getReward", {"rewardId": rid})
        except Exception:
            raise RuntimeError("提交成长活跃里程碑后未取得确认，停止后续领取")
        if not isinstance(reply, dict) or reply.get("error") or reply.get("code") != 200:
            print("[成长活跃] %s活跃度 %d 分档本次未领到，不重试" % ("本周" if kind else "今日", need), flush=True)
            continue
        state[key + "_claimed"].add(str(rid))
        _sync(state, reply)
        claimed_tiers += 1
        rows = reply.get("give") or reply.get("drops")
        detail = format_reward_rows(rows)
        if not rows:
            official = _table("LivenessReward").get(str(rid), {})
            desc = official.get("describe") if isinstance(official,dict) else None
            if isinstance(desc,str) and desc.strip():
                detail += "；官方档位说明（非到账确认）：" + desc.strip()
        print("[成长活跃] 已领取%s活跃度 %d 分档；奖励：%s" % ("本周" if kind else "今日", need, detail), flush=True)
    if not ready and not attempted_tiers:
        print("[成长活跃] 服务器确认没有可领取的任务或里程碑", flush=True)
    print("[成长活跃] 本次领取任务 %d 项、里程碑 %d 档；仅已达标奖励，不购买活跃度" % (claimed_tasks, claimed_tiers), flush=True)
    return {"tasks_claimed": claimed_tasks, "milestones_claimed": claimed_tiers}
