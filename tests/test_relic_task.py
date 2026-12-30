"""v0.35 遗迹寻宝每日任务领奖：只领已完成任务的离线合约测试。

活动配置、回包与任务状态全部由确定性替身提供，不连接游戏服、不写真实账号。
"""
import contextlib
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import relic_tasks


DESCRIBE = {
    860045: "挑战福星1次",
    860046: "挑战精英副本1次",
    860047: "通关天树王1次",
    860048: "通关神兽森林1次",
}


def task_rows():
    """故意打乱配置顺序，工作器必须按官方 order 处理。"""
    return {
        str(qid): {
            "id": qid, "activityId": 2087, "order": order,
            "describe": DESCRIBE[qid], "rewardId": 10871,
        }
        for qid, order in ((860048, 4), (860046, 2), (860047, 5), (860045, 9))
    }


class FakeRelicFlow:
    uid = "relic-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, statuses=None):
        self.quests = {qid: {"id": qid, "status": status}
                       for qid, status in (statuses or {
                           860045: 3, 860046: 2, 860047: 1, 860048: 2,
                       }).items()}
        self.requests = []
        self.wallet = {"ticket": 321, "yuanbao": 654}
        self.after_commit_wallet = None
        self.commit_reply = {"code": 200, "give": [{"type": "item", "count": 1}]}
        self.mark_claimed = True
        self.fail_commit = False

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def request(self, route, params):
        self.requests.append((route, dict(params)))
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": dict(self.wallet)}
        if route == "scene.questHandler.getQuestList":
            return {"code": 200, "quest": [dict(row) for row in self.quests.values()]}
        if route == "scene.questHandler.commitQuest":
            if self.fail_commit:
                raise OSError("fixture transport lost after possible write")
            if self.commit_reply.get("code") == 200 and not self.commit_reply.get("error"):
                if self.mark_claimed:
                    self.quests[params["qId"]]["status"] = 3
                if self.after_commit_wallet is not None:
                    self.wallet = dict(self.after_commit_wallet)
            return dict(self.commit_reply)
        raise AssertionError(f"unexpected fixture route: {route}")


class RelicCatalogPolicyTests(unittest.TestCase):
    def test_real_catalog_and_engine_order_leave_liveness_last(self):
        # 镜像首领由两个扩为四个（新增邪八戒/邪白龙），其余后续登记顺序不变。
        self.assertEqual(REAL_TASK_KEYS[-30:-9], ("RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS["RUN_RELIC_TREASURE"]
        self.assertEqual(task["label"], "遗迹寻宝 · 每日任务领奖")
        self.assertEqual(default_options("RUN_RELIC_TREASURE"), {})
        self.assertEqual(task["options"], [])
        self.assertIn("不进入寻宝", summarize_options(task, {}))
        self.assertTrue(any("不消耗藏宝图残页" in rule for rule in task["rules"]))
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        self.assertFalse(shown["RUN_RELIC_TREASURE"]["paid"])
        engine = object.__new__(LegacyEngine)
        self.assertIn("PET_PVE_MODE", engine.validate(["RUN_RELIC_TREASURE"], {}))
        self.assertEqual(
            engine.execution_order(["RUN_LIVENESS", "RUN_FOREST", "RUN_RELIC_TREASURE", "RUN_FLUSHOU"]),
            ["RUN_FLUSHOU", "RUN_FOREST", "RUN_RELIC_TREASURE", "RUN_LIVENESS"],
        )

    def test_policy_enables_only_the_selected_relic_task(self):
        module = types.SimpleNamespace(
            RUN_RELIC_TREASURE=False, RUN_LIVENESS=True, RUN_FOREST=True,
            RUN_PET_PVE_DAILY=True, RUN_HALO=True, PET_PVE_MODE="manual",
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"])
                for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_RELIC_TREASURE"], rows), {"RUN_RELIC_TREASURE"})
        self.assertTrue(module.RUN_RELIC_TREASURE)
        for attr in ("RUN_LIVENESS", "RUN_FOREST", "RUN_PET_PVE_DAILY", "RUN_HALO"):
            self.assertFalse(getattr(module, attr), attr)


class RelicClaimTests(unittest.TestCase):
    def setUp(self):
        self.config_patch = patch.object(
            relic_tasks, "config_table_path",
            return_value=types.SimpleNamespace(
                read_text=lambda encoding: json.dumps(task_rows(), ensure_ascii=False)),
        )
        self.snapshot_patch = patch.object(
            relic_tasks, "availability_snapshot",
            return_value={"RUN_RELIC_TREASURE": {"id": 2087}},
        )
        self.open_patch = patch.object(relic_tasks, "require_open")
        for item in (self.config_patch, self.snapshot_patch, self.open_patch):
            item.start()
            self.addCleanup(item.stop)

    def claim(self, flow):
        with contextlib.redirect_stdout(io.StringIO()):
            return relic_tasks.claim(flow, 0)

    def test_only_completed_unclaimed_tasks_are_committed_in_config_order(self):
        flow = FakeRelicFlow()
        result = self.claim(flow)
        self.assertEqual(result, {"claimed": [860046, 860048], "pending": ["通关天树王1次"]})
        self.assertEqual([p for route, p in flow.requests if route.endswith("commitQuest")],
                         [{"qId": 860046}, {"qId": 860048}])
        self.assertEqual(flow.count("scene.questHandler.commitQuest"), 2)
        self.assertEqual(flow.count("scene.questHandler.getQuestList"), 6)
        self.assertEqual({qid: row["status"] for qid, row in flow.quests.items()},
                         {860045: 3, 860046: 3, 860047: 1, 860048: 3})
        self.assertTrue(all(route in {"connector.roleHandler.getUserInfo", "scene.questHandler.getQuestList",
                                      "scene.questHandler.commitQuest"} for route, _ in flow.requests))
        self.assertFalse(any("RelicTreasure" in route or "begin" in route for route, _ in flow.requests))

    def test_nothing_completed_sends_no_write(self):
        flow = FakeRelicFlow({860045: 3, 860046: 1, 860047: 0, 860048: 3})
        result = self.claim(flow)
        self.assertEqual(result, {"claimed": [], "pending": ["挑战精英副本1次", "通关天树王1次"]})
        self.assertEqual(flow.count("scene.questHandler.commitQuest"), 0)

    def test_unconfirmed_claim_flag_raises_without_resending(self):
        flow = FakeRelicFlow()
        flow.mark_claimed = False
        with self.assertRaisesRegex(RuntimeError, "领奖标志未确认，不重发"):
            self.claim(flow)
        self.assertEqual([p for route, p in flow.requests if route.endswith("commitQuest")],
                         [{"qId": 860046}])

    def test_consume_in_reply_or_wallet_change_stops_without_next_task(self):
        for mutation, message in (
            (lambda f: setattr(f, "commit_reply", {"code": 200, "consume": [{"subType": "item", "count": 1}]}),
             "出现消耗或余额变化"),
            (lambda f: setattr(f, "after_commit_wallet", {"ticket": 321, "yuanbao": 655}),
             "出现消耗或余额变化"),
        ):
            with self.subTest(message=message):
                flow = FakeRelicFlow()
                mutation(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    self.claim(flow)
                self.assertEqual(flow.count("scene.questHandler.commitQuest"), 1)

    def test_transport_uncertainty_halts_guard_and_blocks_all_followup_requests(self):
        flow = FakeRelicFlow()
        flow.fail_commit = True
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            self.claim(guard)
        self.assertTrue(guard.halted)
        self.assertEqual(guard.writes, 0)
        self.assertEqual(flow.count("scene.questHandler.commitQuest"), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request("connector.roleHandler.getUserInfo", {})
        self.assertEqual(len(flow.requests), count)

    def test_error_reply_is_not_treated_as_claimed_or_retried(self):
        flow = FakeRelicFlow()
        flow.commit_reply = {"code": 500, "error": "fixture rejected"}
        with self.assertRaisesRegex(RuntimeError, "遗迹任务领奖失败"):
            self.claim(flow)
        self.assertEqual(flow.count("scene.questHandler.commitQuest"), 1)
        self.assertEqual(flow.quests[860046]["status"], 2)

    def test_closed_activity_or_incomplete_config_sends_no_requests(self):
        flow = FakeRelicFlow()
        with patch.object(relic_tasks, "require_open", side_effect=RuntimeError("已过期；未执行该活动")):
            with self.assertRaisesRegex(RuntimeError, "已过期"):
                self.claim(flow)
        self.assertEqual(flow.requests, [])
        rows = task_rows()
        del rows["860048"]
        with patch.object(relic_tasks, "config_table_path",
                          return_value=types.SimpleNamespace(read_text=lambda encoding: json.dumps(rows))):
            with self.assertRaisesRegex(RuntimeError, "配置不完整"):
                self.claim(flow)
        self.assertEqual(flow.requests, [])


if __name__ == "__main__":
    unittest.main()
