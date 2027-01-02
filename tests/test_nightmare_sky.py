"""噩梦天树王 v0.32：确定性假传输，不连接游戏、不读取真实账号。"""
import copy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import nightmare_sky
from lanyue.catalog import TASKS, default_options
from lanyue.engine import LegacyEngine


def profile(bag=0):
    return {
        "dungeon": {"700301": {"passNum": 1}},
        "power": 600000,
        "p1": {"fightPower": 550000},
        "p2": {"fightPower": 700000},
        "_id": "fixture_r0",
        "clientStore": {"fixture_r0-setNotJoin": {"pNum": 0}},
        "bag": {"item": {"101": {"count": bag}}},
    }


class WeeklyGateTests(unittest.TestCase):
    def test_unknown_story_and_power_are_skipped(self):
        for bad in (None, {}, {"dungeon": {}}, {"dungeon": {"700301": {"passNum": 0}}, "power": 600000}):
            self.assertFalse(nightmare_sky._weekly_gate(bad)[0])
        for power in (True, -1, 499999):
            info = profile()
            info["power"] = power
            self.assertFalse(nightmare_sky._weekly_gate(info)[0])
        info = profile()
        info["power"] = None
        info["p1"] = {}
        self.assertFalse(nightmare_sky._weekly_gate(info)[0])
        self.assertTrue(nightmare_sky._weekly_gate(profile())[0])

    def test_active_pet_uses_secondary_power(self):
        info = profile()
        info["clientStore"]["fixture_r0-setNotJoin"]["pNum"] = 1
        info["power"] = 999999
        info["p2"]["fightPower"] = 499999
        self.assertFalse(nightmare_sky._weekly_gate(info)[0])
        info["p2"]["fightPower"] = 500000
        self.assertTrue(nightmare_sky._weekly_gate(info)[0])

    def test_primary_power_falls_back_only_when_missing(self):
        info = profile()
        del info["power"]
        self.assertTrue(nightmare_sky._weekly_gate(info)[0])
        info["p1"]["fightPower"] = 10
        self.assertFalse(nightmare_sky._weekly_gate(info)[0])


class FakeFlow:
    def __init__(self):
        self.routes = []
        self.ended = 0
        self.bag_count = 0
        self.user_agent = "fixture"

    def enter(self, flow, slot):
        return copy.deepcopy(profile(self.bag_count))

    def request(self, route, params=None):
        self.routes.append((route, params))
        if route == "scene.copyHandler.getDungeonWingId":
            return {"code": 200, "dungeonId": 700601, "cnt": 2 - self.ended}
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": {"ticket": 88}}
        if route == "scene.copyHandler.beginDungeonWing":
            return {"code": 200, "cnt": 1 - self.ended, "drop": [{"dropIndex": 7}]}
        if route == "scene.copyHandler.getDungeonWingReward":
            self.assert_reward_param(params)
            return {"code": 200, "give": [{"type": "item", "subType": "101", "count": 2}]}
        if route == "scene.copyHandler.endDungeonWing":
            self.ended += 1
            self.bag_count += 2
            return {"code": 200, "give": []}
        raise AssertionError("未声明的路由：" + route)

    @staticmethod
    def assert_reward_param(params):
        if params != {"index": 7}:
            raise AssertionError("宝箱索引错误")


class NightmareSkyRunTests(unittest.TestCase):
    def run_worker(self, times):
        flow = FakeFlow()
        stub = types.SimpleNamespace(activity_bag_ready=lambda info, label: True)
        with patch.dict(sys.modules, {"daily_auto": stub}), \
             patch.object(nightmare_sky, "enter", flow.enter), \
             patch.object(nightmare_sky.time, "sleep", lambda seconds: None):
            nightmare_sky.run(flow, profile(), 0, times)
        return flow

    def test_one_attempt_keeps_second_weekly_allowance(self):
        flow = self.run_worker(1)
        self.assertEqual(flow.ended, 1)
        self.assertEqual(flow.bag_count, 2)
        self.assertEqual(sum(r == "scene.copyHandler.beginDungeonWing" for r, _ in flow.routes), 1)
        self.assertEqual(sum(r == "scene.copyHandler.endDungeonWing" for r, _ in flow.routes), 1)

    def test_two_attempts_check_each_reward_and_count(self):
        flow = self.run_worker(2)
        self.assertEqual(flow.ended, 2)
        self.assertEqual(flow.bag_count, 4)
        routes = [r for r, _ in flow.routes]
        self.assertEqual(routes.count("scene.copyHandler.beginDungeonWing"), 2)
        self.assertEqual(routes.count("scene.copyHandler.getDungeonWingReward"), 2)
        self.assertEqual(routes.count("scene.copyHandler.endDungeonWing"), 2)
        self.assertNotIn("scene.copyHandler.sweep", routes)
        self.assertEqual([p for r, p in flow.routes if r == "scene.copyHandler.getDungeonWingReward"],
                         [{"index": 7}, {"index": 7}])

    def test_bad_times_rejected_before_any_request(self):
        for value in (0, 3, True, "2", None):
            flow = FakeFlow()
            with self.assertRaises(ValueError):
                with patch.object(nightmare_sky, "enter", flow.enter):
                    nightmare_sky.run(flow, profile(), 0, value)
            self.assertEqual(flow.routes, [])

    def test_locked_profile_makes_no_requests(self):
        flow = FakeFlow()
        info = profile()
        info["power"] = 100
        with patch.object(nightmare_sky, "enter", flow.enter):
            nightmare_sky.run(flow, info, 0, 2)
        self.assertEqual(flow.routes, [])


class CatalogTests(unittest.TestCase):
    def test_public_option_and_engine_bounds(self):
        task = TASKS["RUN_NIGHTMARE_SKY"]
        self.assertEqual(default_options("RUN_NIGHTMARE_SKY"),
                         {"times": "2", "pickup_wait_seconds": 25, "pickup_interval_seconds": 1})
        self.assertEqual(task["options"][0]["choices"][0]["value"], "1")
        self.assertIn("免费", " ".join(task["rules"]))
        engine = LegacyEngine(data_dir=ROOT / "tests" / "_unused_fixture")
        together = [k for k in __import__("lanyue.engine", fromlist=["REAL_TASK_KEYS"]).REAL_TASK_KEYS
                    if k not in {"RUN_GROWTH_CLAIM_ONLY", "RUN_PERMANENT_FASHION"}]
        options = {k: default_options(k) for k in together}
        options["RUN_NIGHTMARE_SKY"] = {"times": "1"}
        options["RUN_REBIRTH_TRIAL"]={"mode":"run_only","target_layer":"1","wait":0}
        config = engine.validate(together, options)
        self.assertEqual(config["NIGHTMARE_SKY_TIMES"], 1)
        for bad in ("0", "3", 2, True, None):
            with self.assertRaisesRegex(ValueError, "1 次或最多 2 次"):
                engine.validate(["RUN_NIGHTMARE_SKY"], {"RUN_NIGHTMARE_SKY": {"times": bad}})


if __name__ == "__main__":
    unittest.main()
