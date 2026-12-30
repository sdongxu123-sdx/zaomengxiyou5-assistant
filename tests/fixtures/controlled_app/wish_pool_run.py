"""Tests-only mirror of the audited original wish helper contracts."""

import os
import time

import wish_pool_api as api


def get_status(flow, info):
    scenario = os.getenv("LANYUE_FAKE_ACTION_SCENARIO", "done")
    if scenario == "wish_fail_before":
        raise RuntimeError("模拟上期资格读取失败 token=wish-check-secret")
    pool = api.get_pool_info(flow)
    last_key = pool["lastKey"]
    weekly = (info.get("everyWeekSetting") or {}).get("wish") or {}
    record = weekly.get(last_key) if isinstance(weekly, dict) else None
    pos = record.get("pos") if isinstance(record, dict) else None
    can_claim = isinstance(pos, dict) and len(pos) > 0 and "reward" not in record
    preview = {}
    if can_claim:
        # Stand-in for the original helper's fixed preview tables. The adapter
        # passes its guard proxy, so read the fixture attribute from the raw
        # flow rather than requiring a production-only attribute on the guard.
        pairings = getattr(getattr(flow, "raw_flow", flow), "wish_pairing", {})
        for position, count in pos.items():
            if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
                raise RuntimeError("模拟上期格子计数异常")
            preview[position] = (pairings.get(str(position), "bak"), 1030001 + int(position))
    return {
        "curKey": pool["curKey"],
        "lastKey": last_key,
        "canClaimPrev": can_claim,
        "prevResult": preview,
    }


def claim_prev(flow, info):
    status = get_status(flow, info)
    if not status["canClaimPrev"]:
        return False, "模拟已无资格", None
    scenario = os.getenv("LANYUE_FAKE_ACTION_SCENARIO", "done")
    if scenario == "wish_slow_before_submit":
        time.sleep(10)
    if scenario == "wish_foreign_route":
        flow.request("scene.activityHandler.wish", {"wishId": 1030003})
        return True, "模拟绕过", {}
    try:
        raw = api.claim_prev_reward(flow)
    except Exception as exc:
        return False, str(exc), None
    if scenario == "wish_duplicate":
        api.claim_prev_reward(flow)
    return True, "模拟上期结算完成", raw
