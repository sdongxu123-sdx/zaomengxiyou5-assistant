"""v0.39 登云梯：离线假传输合约，不连接游戏服。"""
import contextlib
import copy
import io
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_cloud_ladder_runner as ladder


ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
REWARD = "scene.activityHandler.getCloudLadderReward"
ROLL = "scene.activityHandler.cloudLadder"


class FakeLadderFlow:
    uid = "ladder-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.requests = []
        self.info = {
            "uid": self.uid, "_id": "ladder-role",
            "cloudLadder": {"pos": 0, "event": 0, "reward": {}},
            "everyDaySetting": {"cloudLadderCount": 0},
        }
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.reward_replies = {}
        self.reward_consume = {}
        self.after_reward_wallet = None
        self.reward_pos_delta = 0
        self.reward_skip_record = False
        self.roll_reply = None
        self.roll_reply_on_call = {}
        self.roll_consume = []
        self.roll_step = 10
        self.roll_events = []
        self.roll_count_delta = 1
        self.roll_noop = False
        self.after_roll_wallet = None
        self.roll_transport_fail = False
        self.reward_transport_fail = False
        self.roll_calls = 0

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def params(self, route):
        return [value for item, value in self.requests if item == route]

    def configure_state(self, pos, used, event=0, reward=None):
        self.info["cloudLadder"].update(pos=pos, event=event, reward=copy.deepcopy(reward or {}))
        self.info["everyDaySetting"]["cloudLadderCount"] = used

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            return {"code": 200, "user": dict(self.wallet)}
        if route == REWARD:
            index = params["i"]
            if self.reward_transport_fail:
                raise OSError("fixture reward transport lost after possible write")
            reply = self.reward_replies.get(index, {"code": 200})
            if reply.get("code", 200) == 200 and not reply.get("error"):
                rec = self.info["cloudLadder"]
                if not self.reward_skip_record:
                    rec["reward"][str(index)] = {"reward": 100 + index, "time": 1}
                rec["pos"] += self.reward_pos_delta
                if self.after_reward_wallet is not None:
                    self.wallet = dict(self.after_reward_wallet)
            out = copy.deepcopy(reply)
            out.setdefault("consume", copy.deepcopy(self.reward_consume.get(index, [])))
            return out
        if route == ROLL:
            self.roll_calls += 1
            if self.roll_transport_fail:
                raise OSError("fixture roll transport lost after possible write")
            reply = self.roll_reply_on_call.get(self.roll_calls, self.roll_reply)
            if reply is None:
                reply = {"code": 200}
            if reply.get("code", 200) == 200 and not reply.get("error") and not self.roll_noop:
                rec = self.info["cloudLadder"]
                rec["pos"] = min(120, rec["pos"] + self.roll_step)
                rec["event"] = self.roll_events.pop(0) if self.roll_events else 0
                self.info["everyDaySetting"]["cloudLadderCount"] += self.roll_count_delta
                if self.after_roll_wallet is not None:
                    self.wallet = dict(self.after_roll_wallet)
            out = copy.deepcopy(reply)
            out.setdefault("consume", copy.deepcopy(self.roll_consume))
            return out
        raise AssertionError("unexpected fixture route: " + route)


def run_ladder(flow, **overrides):
    options = dict(info=flow.info, record_index=0, mode="claim", rolls=12)
    options.update(overrides)
    sleeps = []
    with contextlib.redirect_stdout(io.StringIO()):
        result = ladder.run(flow, sleep=sleeps.append, **options)
    return result, sleeps


class LadderCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_bounded_free_choices_and_whitelists_existing_key(self):
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-32:-9], ("RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS["RUN_CLOUD_LADDER"]
        self.assertEqual(default_options("RUN_CLOUD_LADDER"), {"mode": "claim", "rolls": "12", "roll_ms": 1200})
        self.assertEqual(normalize_options("RUN_CLOUD_LADDER"), {"mode": "claim"})
        self.assertEqual(normalize_options("RUN_CLOUD_LADDER", {"mode": "roll", "rolls": "4"}),
                         {"mode": "roll", "rolls": "4", "roll_ms": 1200})
        self.assertEqual(summarize_options(task, normalize_options("RUN_CLOUD_LADDER")),
                         "只领已达档位 · 不投掷")
        self.assertEqual(summarize_options(task, {"mode": "roll", "rolls": "5"}),
                         "先领奖再免费投掷 · 最多5次")
        self.assertEqual([c["value"] for c in task["options"][1]["choices"]],
                         [str(value) for value in range(1, 13)])
        self.assertEqual(task["label"], task["original_name"])
        self.assertFalse(task["paid"])
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        self.assertIn("RUN_CLOUD_LADDER", shown)
        self.assertFalse(shown["RUN_CLOUD_LADDER"]["paid"])
        self.assertIn("RUN_CLOUD_LADDER", {row[0] for row in PURE_TASKS})

    def test_validate_allows_only_claim_or_roll_and_positive_integer(self):
        engine = object.__new__(LegacyEngine)
        default = engine.validate(["RUN_CLOUD_LADDER"], {"RUN_CLOUD_LADDER": default_options("RUN_CLOUD_LADDER")})
        self.assertEqual((default["CLOUD_LADDER_MODE"], default["CLOUD_LADDER_MAX_ROLLS"]), ("claim", 12))
        hidden = engine.validate(["RUN_CLOUD_LADDER"], {})
        self.assertEqual((hidden["CLOUD_LADDER_MODE"], hidden["CLOUD_LADDER_MAX_ROLLS"]), ("claim", 12))
        chosen = engine.validate(["RUN_CLOUD_LADDER"], {"RUN_CLOUD_LADDER": {"mode": "roll", "rolls": "4"}})
        self.assertEqual((chosen["CLOUD_LADDER_MODE"], chosen["CLOUD_LADDER_MAX_ROLLS"]), ("roll", 4))
        for values, message in (
            ({"mode": "paid"}, "只领档位奖励或领奖后免费投掷"),
            ({"mode": None}, "只领档位奖励或领奖后免费投掷"),
            ({"mode": True}, "只领档位奖励或领奖后免费投掷"),
            ({"rolls": "0"}, "须为正整数"),
            ({"rolls": "2147483648"}, "须为正整数"),
            ({"rolls": 4}, "须为正整数"),
            ({"rolls": True}, "须为正整数"),
            ({"rolls": None}, "须为正整数"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                engine.validate(["RUN_CLOUD_LADDER"], {"RUN_CLOUD_LADDER": values})

    def test_policy_enables_only_selected_adapter_and_clears_paid_switches(self):
        module = types.SimpleNamespace(
            RUN_CLOUD_LADDER=False, RUN_STAR_MAZE=True, RUN_ELITE=True,
            CLOUD_LADDER_ADAPTER=False, NIGHTMARE_CARD_PAID=True,
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"])
                for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_CLOUD_LADDER"], rows), {"RUN_CLOUD_LADDER"})
        self.assertTrue(module.RUN_CLOUD_LADDER)
        self.assertTrue(module.CLOUD_LADDER_ADAPTER)
        self.assertFalse(module.RUN_STAR_MAZE)
        self.assertFalse(module.RUN_ELITE)
        self.assertFalse(module.NIGHTMARE_CARD_PAID)
        self.assertEqual(module.PAID_CONFIRM_BITS, "000")


class LadderClaimTests(unittest.TestCase):
    def test_claim_reachen_unclaimed_tiers_in_order_with_fresh_state(self):
        flow = FakeLadderFlow()
        flow.configure_state(120, 1, event=0, reward={"0": {"reward": 1, "time": 1},
                                                     "2": {"reward": 2, "time": 1}})
        result, sleeps = run_ladder(flow)
        self.assertEqual((result, sleeps), ({"claimed": 2, "rolls": 0}, []))
        self.assertEqual(flow.params(REWARD), [{"i": 1}, {"i": 3}])
        self.assertEqual(sorted(flow.info["cloudLadder"]["reward"]), ["0", "1", "2", "3"])
        self.assertEqual([route for route, _ in flow.requests],
                         [ENTRY, WALLET, WALLET, REWARD, ENTRY, WALLET, WALLET,
                          REWARD, ENTRY, WALLET])
        self.assertEqual(flow.count(ROLL), 0)
        self.assertEqual(flow.count(WALLET), 5)
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})

    def test_nothing_reached_unclaimed_or_free_means_zero_writes(self):
        for pos, used, event, reward in (
            (52, 1, 0, {"0": {"reward": 1, "time": 1}, "1": {"reward": 2, "time": 1}}),
            (0, 0, 0, {}),
            (5, 0, 0, {}),
        ):
            with self.subTest(pos=pos, reward=reward):
                flow = FakeLadderFlow()
                flow.configure_state(pos, used, event, reward)
                result, sleeps = run_ladder(flow)
                self.assertEqual((result, sleeps), ({"claimed": 0, "rolls": 0}, []))
                self.assertEqual([route for route, _ in flow.requests], [ENTRY, WALLET])


class LadderRollTests(unittest.TestCase):
    def test_roll_claims_after_progress_and_stops_when_daily_free_is_spent(self):
        flow = FakeLadderFlow()
        flow.configure_state(5, 0)
        result, sleeps = run_ladder(flow, mode="roll", rolls=3)
        self.assertEqual((result, sleeps), ({"claimed": 1, "rolls": 1}, []))
        self.assertEqual(flow.info["cloudLadder"]["pos"], 15)
        self.assertEqual(sorted(flow.info["cloudLadder"]["reward"]), ["0"])
        self.assertEqual(flow.params(ROLL), [{}])
        self.assertEqual(flow.params(REWARD), [{"i": 0}])
        self.assertLess([route for route, _ in flow.requests].index(ROLL),
                        [route for route, _ in flow.requests].index(REWARD))
        self.assertEqual({route for route, _ in flow.requests}, {ENTRY, WALLET, REWARD, ROLL})

    def test_extra_roll_only_while_event_is_gift_and_respects_local_cap(self):
        flow = FakeLadderFlow()
        flow.configure_state(0, 0)
        flow.roll_events = [1, 1, 0]
        result, sleeps = run_ladder(flow, mode="roll", rolls=5)
        self.assertEqual((result, sleeps), ({"claimed": 1, "rolls": 3}, [1.2, 1.2]))
        self.assertEqual(flow.info["cloudLadder"]["pos"], 30)
        self.assertEqual(flow.info["everyDaySetting"]["cloudLadderCount"], 3)
        self.assertEqual(flow.count(ROLL), 3)
        self.assertEqual(flow.params(REWARD), [{"i": 0}])
        self.assertEqual(flow.count(ENTRY), 1 + 3 + 1)
        flow = FakeLadderFlow()
        flow.configure_state(0, 0)
        flow.roll_events = [1, 1, 1]
        result, sleeps = run_ladder(flow, mode="roll", rolls=2)
        self.assertEqual((result, sleeps), ({"claimed": 1, "rolls": 2}, [1.2]))
        self.assertEqual(flow.info["everyDaySetting"]["cloudLadderCount"], 2)

    def test_used_free_roll_without_gift_event_sends_no_write(self):
        flow = FakeLadderFlow()
        flow.configure_state(52, 1, event=0, reward={"0": {"reward": 1, "time": 1}, "1": {"reward": 2, "time": 1}})
        result, sleeps = run_ladder(flow, mode="roll", rolls=12)
        self.assertEqual((result, sleeps), ({"claimed": 0, "rolls": 0}, []))
        self.assertEqual([route for route, _ in flow.requests], [ENTRY, WALLET])

    def test_existing_gift_can_be_used_once_then_requires_next_gift(self):
        flow = FakeLadderFlow()
        flow.configure_state(50, 1, event=1, reward={"0": {"reward": 1, "time": 1},
                                                    "1": {"reward": 2, "time": 1}})
        result, sleeps = run_ladder(flow, mode="roll", rolls=4)
        self.assertEqual((result, sleeps), ({"claimed": 0, "rolls": 1}, []))
        self.assertEqual(flow.info["everyDaySetting"]["cloudLadderCount"], 2)
        self.assertEqual(flow.info["cloudLadder"]["pos"], 60)
        self.assertEqual(flow.count(ROLL), 1)

    def test_top_progress_stops_even_if_extra_count_is_reported(self):
        for pos, used, event, expected in ((115, 0, 0, 1), (120, 0, 1, 0), (120, 1, 1, 0)):
            with self.subTest(pos=pos, used=used, event=event):
                flow = FakeLadderFlow()
                flow.configure_state(pos, used, event,
                                     {"0": {"reward": 1, "time": 1}, "1": {"reward": 2, "time": 1},
                                      "2": {"reward": 3, "time": 1}, "3": {"reward": 4, "time": 1}})
                flow.roll_events = [1]
                result, sleeps = run_ladder(flow, mode="roll", rolls=12)
                self.assertEqual(result, {"claimed": 0, "rolls": expected})
                self.assertLessEqual(flow.info["cloudLadder"]["pos"], 120)
                self.assertEqual(flow.count(ROLL), expected)
                self.assertEqual(flow.count(REWARD), 0)
                self.assertEqual(sleeps, [])


class LadderSafetyTests(unittest.TestCase):
    def test_malformed_server_records_stop_before_writes(self):
        cases = (
            lambda f: f.info.pop("cloudLadder"), lambda f: f.info.pop("everyDaySetting"),
            lambda f: f.info["cloudLadder"].update(pos=-1),
            lambda f: f.info["cloudLadder"].update(pos=121),
            lambda f: f.info["cloudLadder"].update(pos=True),
            lambda f: f.info["cloudLadder"].update(pos="52"),
            lambda f: f.info["cloudLadder"].update(event=-1),
            lambda f: f.info["cloudLadder"].update(event=True),
            lambda f: f.info["cloudLadder"].update(reward=[]),
            lambda f: f.info["cloudLadder"].update(reward={"bad": {}}),
            lambda f: f.info["everyDaySetting"].update(cloudLadderCount=-1),
            lambda f: f.info["everyDaySetting"].update(cloudLadderCount=True),
            lambda f: f.info["everyDaySetting"].update(cloudLadderCount=None),
        )
        for mutate in cases:
            with self.subTest(mutate=mutate):
                flow = FakeLadderFlow()
                mutate(flow)
                with self.assertRaises(RuntimeError):
                    run_ladder(flow, mode="roll")
                self.assertEqual([route for route, _ in flow.requests], [ENTRY])

    def test_invalid_arguments_or_closed_activity_send_no_requests(self):
        for overrides in (
            {"record_index": True}, {"record_index": -1}, {"record_index": 8},
            {"mode": "paid"}, {"mode": None}, {"mode": True},
            {"rolls": 0}, {"rolls": 2147483648}, {"rolls": True}, {"rolls": "1"}, {"rolls": -1},
            {"info": None},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                flow = FakeLadderFlow()
                run_ladder(flow, **overrides)
                self.assertEqual(flow.requests, [])
        flow = FakeLadderFlow()
        with patch("activity_availability.require_open", side_effect=RuntimeError("活动已过期")):
            with self.assertRaisesRegex(RuntimeError, "活动已过期"):
                run_ladder(flow)
        self.assertEqual(flow.requests, [])

    def test_reward_failure_or_unconfirmed_state_stops_without_retry(self):
        cases = (
            (lambda f: f.reward_replies.update({1: {"code": 500, "error": "fixture"}}), "档位领奖未确认成功"),
            (lambda f: setattr(f, "reward_transport_fail", True), "档位领奖未确认成功"),
            (lambda f: f.reward_consume.update({1: [{"subType": "item", "count": 1}]}), "领奖出现非预期消耗"),
            (lambda f: f.reward_consume.update({1: [{"count": 0}, {"count": True}]}), "消耗数量格式异常"),
            (lambda f: f.reward_consume.update({1: {"count": 0}}), "消耗字段格式异常"),
            (lambda f: setattr(f, "after_reward_wallet", {"ticket": 87, "yuanbao": 77}), "点券或元宝余额发生变化"),
            (lambda f: setattr(f, "reward_pos_delta", 10), "领奖后进度发生变化"),
            (lambda f: setattr(f, "reward_skip_record", True), "未确认档位已领"),
        )
        for setup, message in cases:
            with self.subTest(message=message):
                flow = FakeLadderFlow()
                flow.configure_state(85, 1, reward={"0": {"reward": 1, "time": 1},
                                                    "2": {"reward": 3, "time": 1}})
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_ladder(flow)
                self.assertEqual(flow.params(REWARD), [{"i": 1}])
                self.assertEqual(flow.count(ROLL), 0)

    def test_wallet_change_after_first_claim_prevents_second(self):
        flow = FakeLadderFlow()
        flow.configure_state(120, 1, reward={"0": {"reward": 1, "time": 1},
                                            "2": {"reward": 3, "time": 1}})
        flow.after_reward_wallet = {"ticket": 90, "yuanbao": 77}
        with self.assertRaisesRegex(RuntimeError, "点券或元宝余额发生变化"):
            run_ladder(flow)
        self.assertEqual(flow.params(REWARD), [{"i": 1}])

    def test_roll_failure_or_unconfirmed_progress_stops_without_retry(self):
        cases = (
            (lambda f: setattr(f, "roll_reply", {"code": 500, "error": "fixture"}), "投掷结果未确认成功", 0, 0),
            (lambda f: setattr(f, "roll_transport_fail", True), "投掷结果未确认成功", 0, 0),
            (lambda f: setattr(f, "roll_consume", [{"subType": "ticket", "count": 1}]), "免费投掷出现非预期消耗", 0, 0),
            (lambda f: setattr(f, "roll_consume", [{"count": True}]), "消耗数量格式异常", 0, 0),
            (lambda f: setattr(f, "roll_noop", True), "未确认进度变化", 0, 0),
            (lambda f: setattr(f, "after_roll_wallet", {"ticket": 88, "yuanbao": 78}), "点券或元宝余额发生变化", 0, 0),
            (lambda f: setattr(f, "roll_count_delta", -1), "每日投掷计数异常回退", 2, 1),
        )
        for setup, message, used, event in cases:
            with self.subTest(message=message, used=used, event=event):
                flow = FakeLadderFlow()
                flow.configure_state(10, used, event=event, reward={"0": {"reward": 1, "time": 1}})
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_ladder(flow, mode="roll", rolls=3)
                self.assertEqual(flow.count(ROLL), 1)
                self.assertEqual(flow.count(REWARD), 0)

    def test_failure_on_second_roll_does_not_send_third_or_repeat_first(self):
        flow = FakeLadderFlow()
        flow.configure_state(0, 0, event=0, reward={})
        flow.roll_events = [1]
        flow.roll_reply_on_call = {2: {"code": 500, "error": "fixture"}}
        with self.assertRaisesRegex(RuntimeError, "投掷结果未确认成功"):
            run_ladder(flow, mode="roll", rolls=5)
        self.assertEqual(flow.count(ROLL), 2)
        self.assertEqual(flow.info["cloudLadder"]["pos"], 10)
        self.assertEqual(flow.info["everyDaySetting"]["cloudLadderCount"], 1)
        self.assertEqual(flow.count(REWARD), 1)

    def test_transport_loss_and_unexpected_cost_halt_task_guard(self):
        flow = FakeLadderFlow()
        flow.configure_state(10, 0, reward={"0": {"reward": 1, "time": 1}})
        flow.roll_transport_fail = True
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            run_ladder(guard, mode="roll", rolls=2)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count(ROLL), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request(WALLET, {})
        self.assertEqual(len(flow.requests), count)

        flow = FakeLadderFlow()
        flow.configure_state(10, 0, reward={"0": {"reward": 1, "time": 1}})
        flow.roll_consume = [{"subType": "item", "count": 1}]
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaisesRegex(RuntimeError, "免费投掷出现非预期消耗"):
            run_ladder(guard, mode="roll", rolls=2)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count(ROLL), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request(WALLET, {})
        self.assertEqual(len(flow.requests), count)


if __name__ == "__main__":
    unittest.main()
