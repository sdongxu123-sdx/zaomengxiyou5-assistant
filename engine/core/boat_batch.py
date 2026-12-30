"""Business layer over the existing single-item runner. No login or web endpoint."""
from copy import deepcopy
import time
try:
    import lanyue_time_energy_runner as single
except ModuleNotFoundError:  # imported by the workbench parent, not daily_auto
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent))
    import lanyue_time_energy_runner as single


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def snapshot(info, policy):
    state = single._state(None, info, policy)
    check(info.get("uid"), "缺少角色")
    counters = info["everyWeekSetting"]["timeEnergy"]
    check(all(type(k) in (int, str) and str(k) in {str(i) for i in state["used"]}
              for k in counters), "未知周项目")
    check(type(info.get("everyDaySetting")) is dict and
          type(info["everyDaySetting"].get("landformChallengeCnt")) is int, "藏宝洞今日次数不明")
    daily = {}
    for row in policy["rows"]:
        target = single._target(None, info, row)
        check(target["known"], "今日状态不明")
        if row["type"] == 0:
            for stage in row["dungeons"]:
                key = str(stage)
                check(stage not in info["dungeon"], "关卡标识不明确")
                if key in info["dungeon"]:
                    record = info["dungeon"][key]
                    check(type(record) is dict and type(record.get("dailyCount")) is int
                          and record["dailyCount"] >= 0, "关卡记录缺失或已买未打")
                    daily[("stage", stage)] = record["dailyCount"]
        else:
            daily[("row", row["id"])] = target["today_used"]
    return dict(state, daily=daily, role=info["uid"])


def plan(boat, info, policy):
    from lanyue.boat_notes import _check
    saved = boat.get("saved")
    check(boat.get("scope") and boat.get("snapshot") and saved and not boat.get("stale"), "兑换明细不可用")
    check(_check(boat, saved["budget"], saved["counts"]) == saved, "兑换明细不符")
    state = snapshot(info, policy)
    check(state["energy"] == boat["energy"], "余额已变")
    rows = policy["rows"]
    check(len(rows) == len(boat["items"]) == len(saved["counts"]), "项目数不符")
    steps = []
    for row, item in zip(rows, boat["items"]):
        check((row["name"], row["cost"], row["weekly_max"]) ==
              (item["name"], item["cost"], item["week_max"]), "项目或定价变化")
        count = saved["counts"][row["name"]]
        if not count:
            continue
        quote = single._quote(None, info, row, state)
        target = quote["target"]
        check(count <= quote["max_buy"] and item["week_used"] == state["used"][row["id"]]
              and item["today"] == target["today_used"], "次数或额度已变")
        key = ("stage", target["dungeon_id"]) if row["type"] == 0 else ("row", row["id"])
        steps.extend([(row["id"], key, row["cost"])] * count)
    check(steps and sum(step[2] for step in steps) == saved["spent"], "没有选择或总额不符")
    return tuple(steps)


def authorization_summary(boat, policy=None):
    """Describe exactly what a human is confirming, without contacting a role.

    The target dungeon for a multi-stage project is deliberately resolved
    against fresh live state inside the worker.  This summary binds the saved
    project quantities, official prices and budget; it grants no authority.
    """
    from lanyue.boat_notes import _check
    single = __import__("lanyue_time_energy_runner")
    policy = single._checked_policy(single._policy_default() if policy is None else policy)
    check(isinstance(boat, dict) and boat.get("scope") and boat.get("snapshot"), "兑换明细未绑定存档")
    saved = boat.get("saved")
    check(isinstance(saved, dict) and not boat.get("stale"), "请重新选择次数")
    expected = _check(boat, saved.get("budget"), saved.get("counts"))
    check(saved == expected and type(saved.get("spent")) is int and saved["spent"] > 0, "没有可执行的已确认明细")
    rows = policy["rows"]
    check(len(rows) == len(boat.get("items", [])) == len(saved["counts"]), "官方项目数已变")
    projects, count = [], 0
    for row, item in zip(rows, boat["items"]):
        check((row["name"], row["cost"], row["weekly_max"]) == (item.get("name"), item.get("cost"), item.get("week_max")), "官方项目或定价已变")
        n = saved["counts"][row["name"]]
        check(n <= (item.get("cap") or 0), "当前可补次数不足")
        if n:
            count += n
            projects.append(dict(name=row["name"], count=n, cost=row["cost"] * n))
    check(count > 0 and sum(row["cost"] for row in projects) == saved["spent"], "确认笔数无效")
    return dict(steps=count, spent=saved["spent"], remaining=saved["remaining"],
                budget=saved["budget"], projects=projects, scope=boat["scope"], snapshot=boat["snapshot"])


def run(flow, info, slot, boat, *, current_scope, confirm=None, sleep=time.sleep):
    """Trusted in-process caller only. No automatic consent from saved preferences."""
    if not callable(confirm):
        raise PermissionError("未批准逐项兑换")
    check(type(slot) is int and 0 <= slot <= 7 and not getattr(flow, "halted", False), "槽位或状态异常")
    boat = deepcopy(boat)
    policy = single._checked_policy(single._policy_default())
    check(current_scope() == (boat["scope"], slot), "存档切换")
    steps = plan(boat, info, policy)
    expected = snapshot(info, policy)
    if confirm(boat["scope"], slot, boat["snapshot"], steps, boat["saved"]["budget"]) is not True:
        raise PermissionError("未批准本次明细")
    done = 0
    for rid, key, cost in steps:
        check(current_scope() == (boat["scope"], slot) and not getattr(flow, "halted", False), "作用域失效")
        single.taskbook._refresh(flow, info, slot)
        check(snapshot(info, policy) == expected, "提交前状态变化")
        check(current_scope() == (boat["scope"], slot), "存档切换")
        expected["energy"] -= cost
        expected["used"][rid] += 1
        expected["daily"][key] -= 1
        check(expected["daily"][key] >= 0 and expected["energy"] >= boat["saved"]["remaining"], "超出选择")
        result = single.run_time_energy(flow, info, slot, action="exchange", target=str(rid),
                                        count="1", policy=policy, sleep=sleep)
        if (result.get("succeeded") != 1 or result.get("target") != rid
                or snapshot(info, policy) != expected):
            single._fail(flow, "逐项核对失败，停止且不补发")
        done += 1
    return dict(confirmed=done, spent=boat["energy"]-expected["energy"], remaining=expected["energy"])
