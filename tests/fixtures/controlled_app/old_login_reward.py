"""Tests-only stand-in with the same call protocol as the original action."""

import os
import sys
import time

ROUTE = "scene.activityHandler.getRechargeLandingReward"


def execute(flow, info, claim=False, refresh=None, now=None):
    scenario = os.getenv("LANYUE_FAKE_ACTION_SCENARIO", "done")
    print("[五日登录] 模拟：已读取领取前状态。", flush=True)
    sys.stderr.write("模拟诊断 password=stderr-secret\n")
    before = {"day": 1, "total": 5, "last_date": None, "next_reward": {"day": 2, "name": "宝券", "count": 3}}
    if scenario == "skipped":
        before = {"day": 2, "total": 5, "last_date": "2026-12-19", "next_reward": {"day": 3, "name": "宝券", "count": 4}}
        return {"before": before, "skipped": True}
    if scenario == "fail_before":
        raise RuntimeError("核对失败 token=check-secret password=hunter2")
    if scenario == "foreign_route":
        flow.request("scene.shopHandler.buy", {"count": 1})
        return {"before": before}
    refresh()
    flow.request("connector.roleHandler.getUserInfo", {})
    if scenario == "slow_before_submit":
        time.sleep(10)
    reply = flow.request(ROUTE, {})
    flow.request("connector.roleHandler.getUserInfo", {})
    refresh()
    after = {"day": 2, "total": 5, "last_date": "2026-12-19", "next_reward": {"day": 3, "name": "宝券", "count": 4}}
    if scenario == "error_after_submit":
        raise RuntimeError("领取失败：token=reply-secret")
    if scenario == "duplicate":
        flow.request(ROUTE, {})
    if scenario == "bad_result":
        actual = 0
    else:
        actual = 3
    return {
        "before": before, "after": after, "reply": reply,
        "reward": {"day": 2, "name": "宝券", "count": 3, "currency": "baoquan"},
        "actual": actual, "opaque": "RAW_REPLY_SHOULD_NOT_LEAK",
    }
