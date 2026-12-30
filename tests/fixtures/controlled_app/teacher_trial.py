"""Tests-only fake game gateway; writes no traffic outside its runtime cwd."""

import os
import time

ROUTE = "scene.activityHandler.getRechargeLandingReward"


class FakeFlow:
    def __init__(self):
        self.scenario = os.getenv("LANYUE_FAKE_ACTION_SCENARIO", "done")
        self.rebirth_act = 2081
        self.rebirth_cur = 4
        self.rebirth_ticket = 10
        self.rebirth_yuanbao = 20
        self.rebirth_bag_count = 0
        self.rebirth_rewards = {
            "1800103": 1, "1800106": 2, "1800109": 2,
            "1800111": 2, "1800113": 2, "1800115": 2,
        }
        if self.scenario == "rebirth_skipped":
            self.rebirth_rewards = {key: 2 for key in self.rebirth_rewards}
        self.wish_cur_key = "wish_fixture_current"
        self.wish_last_key = "wish_fixture_previous"
        self.wish_rewarded = self.scenario == "wish_already_claimed"
        self.wish_previous_pos = {} if self.scenario == "wish_unparticipated" else {"3": 1, "4": 2}
        self.wish_pairing = {"3": "reward", "4": "bak"}

    def request(self, route, payload):
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": {"ticket": self.rebirth_ticket, "yuanbao": self.rebirth_yuanbao}}
        if route == ROUTE:
            with open("submissions.log", "a", encoding="utf-8") as handle:
                handle.write("ONE_SUBMISSION\n")
            if self.scenario == "crash_after_submit":
                os._exit(7)
            if self.scenario == "slow_after_submit":
                time.sleep(10)
            return {"code": 200, "consume": {}, "opaque": "RAW_REPLY_SHOULD_NOT_LEAK"}
        if route == "scene.rebirthTowerHandler.getReward":
            if payload != {"id": 1800103}:
                raise AssertionError("fake rebirth boundary expects exactly the selected layer")
            with open("rebirth_submissions.log", "a", encoding="utf-8") as handle:
                handle.write(f"REWARD {payload['id']}\n")
            if self.scenario == "rebirth_error_after_submit":
                raise RuntimeError("模拟轮回领奖回执失败 token=reply-secret")
            if self.scenario == "rebirth_crash_after_submit":
                os._exit(7)
            if self.scenario == "rebirth_slow_after_submit":
                time.sleep(10)
            if self.scenario != "rebirth_flag_stays":
                self.rebirth_rewards[str(payload["id"])] = 2
                self.rebirth_bag_count += 1
            if self.scenario == "rebirth_wallet_change":
                self.rebirth_ticket = 11
            if self.scenario == "rebirth_act_changes":
                self.rebirth_act = 2082
            if self.scenario == "rebirth_consume":
                return {"code": 200, "consume": {"material": 1}, "opaque": "RAW_REPLY_SHOULD_NOT_LEAK"}
            return {"code": 200, "consume": {}, "opaque": "RAW_REPLY_SHOULD_NOT_LEAK"}
        if route == "scene.activityHandler.getWishPoolInfo":
            if payload != {}:
                raise AssertionError("fake wish info route expects an empty payload")
            return {
                "code": 200, "curKey": self.wish_cur_key, "lastKey": self.wish_last_key,
                "cur": {}, "last": {},
            }
        if route == "scene.activityHandler.getWishReward":
            if payload != {}:
                raise AssertionError("fake wish reward expects no selected cell or amount")
            with open("wish_submissions.log", "a", encoding="utf-8") as handle:
                handle.write("GET_WISH_REWARD {}\n")
            if self.scenario == "wish_crash_after_submit":
                os._exit(7)
            if self.scenario == "wish_slow_after_submit":
                time.sleep(10)
            if self.scenario == "wish_error_after_submit":
                raise RuntimeError("模拟上期结算回包中断 token=reply-secret")
            if self.scenario == "wish_bad_code":
                return {"code": 500, "error": "模拟失败 RAW_REPLY_SHOULD_NOT_LEAK"}
            if self.scenario != "wish_flag_stays":
                self.wish_rewarded = True
            if self.scenario == "wish_period_changes":
                self.wish_cur_key = "wish_fixture_next"
            if self.scenario == "wish_wallet_change":
                self.rebirth_ticket = 11
            if self.scenario == "wish_consume":
                return {"code": 200, "consume": {"soul": 1}, "opaque": "RAW_REPLY_SHOULD_NOT_LEAK"}
            return {"code": 200, "consume": {}, "reward": "RAW_REPLY_SHOULD_NOT_LEAK"}
        raise AssertionError("unexpected fake route")

    def disconnect(self):
        print("[模拟断开] cookie=disconnect-secret", flush=True)


def connect(account, slot):
    if os.getenv("LANYUE_FAKE_ACTION_SCENARIO") == "connect_fail":
        raise RuntimeError("模拟登录失败 token=connect-secret")
    if os.getenv("LANYUE_FAKE_ACTION_SCENARIO") in ("rebirth_fail_before", "rebirth_slow_before_submit"):
        return FakeFlow(), {"uid": "fixture", "slot": slot}
    print("[模拟登录] 会话凭据仅用于测试占位符。", flush=True)
    return FakeFlow(), {"uid": "fixture", "slot": slot}


def enter(flow, slot):
    scenario = os.getenv("LANYUE_FAKE_ACTION_SCENARIO", "done")
    if scenario == "rebirth_fail_before":
        raise RuntimeError("模拟阶段标记核对失败 token=rebirth-check-secret")
    if scenario == "rebirth_slow_before_submit":
        time.sleep(10)
    wish = {}
    last = {"pos": dict(flow.wish_previous_pos)}
    if flow.wish_rewarded:
        last["reward"] = {"opaque": "RAW_REPLY_SHOULD_NOT_LEAK", "count": 999}
    wish[flow.wish_last_key] = last
    wish[flow.wish_cur_key] = {"pos": {}}
    return {
        "uid": "fixture", "slot": slot,
        "rebirthTower": {
            "cur": flow.rebirth_cur,
            "actId": flow.rebirth_act,
            "score": 456,
            "reward": dict(flow.rebirth_rewards),
        },
        "bag":{"item":({"101":{"id":101,"count":flow.rebirth_bag_count,"isConsume":0}} if flow.rebirth_bag_count else {}),
               "rune":{},"itemBagMax":10,"consumablesBagMax":10},
        "everyWeekSetting": {"wish": wish},
    }
