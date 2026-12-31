"""Offline regression for weekend quest parsing and zero-write results."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine" / "core"))
import weekend_online as weekend

class Flow:
    def __init__(self, quests):
        self.quests = quests
        self.calls = []
    def request(self, route, args):
        self.calls.append((route, copy.deepcopy(args)))
        if route.endswith("getQuestList"):
            return {"code": 200, "quest": copy.deepcopy(self.quests)}
        if route.endswith("getUserInfo"):
            return {"code": 200, "user": {"ticket": 1, "yuanbao": 1}}
        raise AssertionError("zero-write fixture: " + route)

class WeekendStatusTests(unittest.TestCase):
    def test_string_ids_and_currently_claimed_are_accurate_zero_write_skip(self):
        flow = Flow([{"id": "960001", "status": 3}, {"id": 960002, "status": 3},
                     {"id": "other-activity", "status": 2}, {"id": 960001.0, "status": 2}])
        logs = []
        result = weekend.run(flow, {"_id": "fixture"}, "buff", log=logs.append)
        self.assertEqual(result["claimed"], [])
        self.assertIn("已领取1档", logs[-1])
        self.assertTrue(all(route.endswith(("getQuestList", "getUserInfo")) for route, _ in flow.calls))

    def test_insufficient_online_time_is_distinguished_from_already_claimed(self):
        flow = Flow([{"id": "960002", "status": 1, "progress": {"0": 0}}])
        logs = []
        result = weekend.run(flow, {"_id": "fixture"}, "rest", log=logs.append)
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(result["waiting"], [960002])
        self.assertTrue(any("条件未达标" in line for line in logs))

    def test_missing_list_and_conflicting_status_fail_rather_than_skip(self):
        for quests in (None, {}, [{"id": 960001, "status": 3}, {"id": "960001", "status": 2}],
                       [{"id": 960001, "status": "2"}], [{"id": 960001, "status": True}]):
            flow = Flow(quests)
            with self.subTest(quests=quests), self.assertRaises(RuntimeError):
                weekend.run(flow, {"_id": "fixture"}, "buff")
            self.assertEqual([route for route, _ in flow.calls], ["scene.questHandler.getQuestList"])

if __name__ == "__main__":
    unittest.main()
