# -*- coding: utf-8 -*-
"""Growth liveness claims against a disposable protocol double; no live calls."""

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import lanyue_liveness_claim as claim  # noqa: E402


class Flow:
    user_agent = "fixture"
    _lanyue_slot = 2

    def __init__(self, quests=None, replies=None):
        self.calls = []
        self.quests = quests or []
        self.replies = replies or {}
        self.refreshed = {"code": 200, "quest": self.quests}
        self.entry = {"code": 200, "info": {"everyDaySetting": {"activePoint": 20, "livenessReward": {}},
                                            "everyWeekSetting": {"activePoint": 30, "livenessReward": {}}}}

    def request(self, method, args):
        self.calls.append((method, copy.deepcopy(args)))
        if method == "scene.questHandler.getQuestList":
            return self.refreshed
        if method == "connector.entryHandler.entry":
            return self.entry
        reply = self.replies.get(method, lambda a: {"code": 200})
        if isinstance(reply, Exception):
            raise reply
        return reply(copy.deepcopy(args)) if callable(reply) else copy.deepcopy(reply)


TASKS = {101: {"name": "每日签到", "point": 10}, 102: {"name": "挑战一次", "point": 15}}
TIERS = [(12, 1, 900), (2, 0, 20), (1, 0, 10), (11, 1, 30)]
READY = [{"id": 101, "status": 2}, {"id": 102, "status": 3}, {"id": 103, "status": 2},
         {"id": "101", "status": 2}, {"id": "104", "status": 2}, {"id": 102.0, "status": 2}]
INFO = {"everyDaySetting": {"activePoint": 10, "livenessReward": {}},
        "everyWeekSetting": {"activePoint": 30, "livenessReward": {"12": 1}}}


class LivenessClaimTests(unittest.TestCase):
    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_claims_only_configured_ready_tasks_once_then_server_reached_unclaimed_tier(self, _):
        flow = Flow(READY)
        result = claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertEqual(result, {"tasks_claimed": 1, "milestones_claimed": 3})
        commits = [a for m, a in flow.calls if m == "scene.questHandler.commitQuest"]
        self.assertEqual(commits, [{"qId": 101}])
        rewards = [a["rewardId"] for m, a in flow.calls if m == "scene.livenessHandler.getReward"]
        self.assertEqual(rewards, [1, 2, 11])
        self.assertEqual(sum(1 for m, _ in flow.calls if m == "connector.entryHandler.entry"), 1)
        self.assertEqual(flow.calls[0][0], "scene.questHandler.getQuestList")
        self.assertEqual(flow.calls[-1][0], "scene.livenessHandler.getReward")

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_known_digit_string_quest_id_is_claimed_once_and_unknown_ids_not_claimed(self, _):
        flow = Flow([{"id": "102", "status": 2}, {"id": 102, "status": 2},
                     {"id": "104", "status": 2}, {"id": 101.0, "status": 2},
                     {"id": True, "status": 2}])
        result = claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertEqual(result["tasks_claimed"], 1)
        self.assertEqual([args["qId"] for method, args in flow.calls if method.endswith("commitQuest")], [102])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_inconsistent_known_quest_status_is_not_mistaken_for_complete_or_claimable(self, _):
        for rows in ([{"id": 101, "status": 3}, {"id": "101", "status": 2}],
                     [{"id": "101", "status": "2"}], [{"id": 101, "status": True}]):
            flow = Flow(rows)
            with self.subTest(rows=rows), self.assertRaises(RuntimeError):
                claim.claim_liveness(flow, copy.deepcopy(INFO))
            self.assertEqual([m for m, _ in flow.calls], ["scene.questHandler.getQuestList"])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_absent_daily_claim_record_is_valid_when_fresh_points_confirmed(self, _):
        flow = Flow([])
        del flow.entry["info"]["everyDaySetting"]["livenessReward"]
        flow.entry["info"]["everyWeekSetting"]["livenessReward"] = {"11": 1}
        self.assertEqual(claim.claim_liveness(flow, copy.deepcopy(INFO)), {"tasks_claimed": 0, "milestones_claimed": 2})
        self.assertEqual([args["rewardId"] for method, args in flow.calls if method.endswith("getReward")], [1, 2])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_failed_code_even_without_error_is_not_counted_or_retried(self, _):
        flow = Flow(READY, {"scene.questHandler.commitQuest": {"code": 501},
                            "scene.livenessHandler.getReward": {"code": 501}})
        result = claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertEqual(result, {"tasks_claimed": 0, "milestones_claimed": 0})
        self.assertEqual(sum(1 for m, _ in flow.calls if m.endswith("commitQuest")), 1)
        self.assertEqual([a["rewardId"] for m, a in flow.calls if m.endswith("getReward")], [1, 2, 11])
        self.assertIn(("connector.entryHandler.entry", {"index": 2, "userAgent": "fixture"}), flow.calls)

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_no_ready_tasks_use_fresh_snapshot_and_never_claim_unreached_tiers(self, _):
        info = {"everyDaySetting": {"activePoint": 20, "livenessReward": {}},
                "everyWeekSetting": {"activePoint": 30, "livenessReward": {}}}
        flow = Flow([])
        flow.entry["info"] = {"everyDaySetting": {"activePoint": 15, "livenessReward": {"1": 1}},
                              "everyWeekSetting": {"activePoint": 29, "livenessReward": {}}}
        result = claim.claim_liveness(flow, info)
        self.assertEqual(result, {"tasks_claimed": 0, "milestones_claimed": 0})
        self.assertEqual([m for m, _ in flow.calls], ["scene.questHandler.getQuestList", "connector.entryHandler.entry"])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_no_ready_tasks_can_have_newly_reached_milestones(self, _):
        flow = Flow([])
        old = {"everyDaySetting": {"activePoint": 9, "livenessReward": {}},
               "everyWeekSetting": {"activePoint": 29, "livenessReward": {}}}
        self.assertEqual(claim.claim_liveness(flow, old), {"tasks_claimed": 0, "milestones_claimed": 3})
        self.assertEqual([args["rewardId"] for method, args in flow.calls if method.endswith("getReward")], [1, 2, 11])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_failed_refresh_never_uses_old_eligible_snapshot(self, _):
        flow = Flow([])
        flow.entry = {"code": 500}
        with self.assertRaises(RuntimeError):
            claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertEqual([m for m, _ in flow.calls], ["scene.questHandler.getQuestList", "connector.entryHandler.entry"])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_refresh_error_or_malformed_list_sends_no_write(self, _):
        for reply in ({"code": 501, "quest": READY}, {"code": 200, "quest": {}}, None):
            flow = Flow(READY)
            flow.refreshed = reply
            with self.subTest(reply=reply), self.assertRaises(RuntimeError):
                claim.claim_liveness(flow, copy.deepcopy(INFO))
            self.assertEqual([m for m, _ in flow.calls], ["scene.questHandler.getQuestList"])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_commit_exception_stops_remaining_claims_without_retry(self, _):
        flow = Flow(READY, {"scene.questHandler.commitQuest": RuntimeError("socket reset SECRET")})
        with self.assertRaises(RuntimeError) as caught:
            claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertNotIn("SECRET", str(caught.exception))
        self.assertEqual([a["qId"] for m, a in flow.calls if m.endswith("commitQuest")], [101])
        self.assertNotIn("scene.livenessHandler.getReward", [m for m, _ in flow.calls])
        self.assertNotIn("connector.entryHandler.entry", [m for m, _ in flow.calls])

    @patch.object(claim, "_tables", return_value=(TASKS, TIERS))
    def test_missing_activity_fields_prevents_milestone_writes(self, _):
        flow = Flow([], {"scene.livenessHandler.getReward": {"code": 200}})
        for info in (None, {}, {"everyDaySetting": {}, "everyWeekSetting": {}},
                     {"everyDaySetting": {"activePoint": "many", "livenessReward": {}},
                      "everyWeekSetting": {"activePoint": 30, "livenessReward": {}}}):
            flow.entry["info"] = copy.deepcopy(info)
            with self.subTest(info=info), self.assertRaises(RuntimeError):
                claim.claim_liveness(flow, copy.deepcopy(INFO))
        self.assertEqual([m for m, _ in flow.calls], ["scene.questHandler.getQuestList", "connector.entryHandler.entry"] * 4)

    def test_bundled_official_config_lights_up_real_task_ids_without_network(self):
        tasks, tiers = claim._tables()
        self.assertEqual(len(tasks), 33)
        self.assertEqual(tasks[990001]["name"], "每日登录")
        self.assertEqual({(rid, kind, need) for rid, kind, need in tiers},
                         {(1, 0, 30), (2, 0, 60), (3, 0, 90), (4, 0, 120), (5, 0, 150),
                          (11, 1, 450), (12, 1, 900)})


if __name__ == "__main__":
    unittest.main()
