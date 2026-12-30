"""Fixture-only integration tests for the controlled rebirth reward action.

Every game response is emitted by local stdlib stubs. No real account or game
network endpoint is exercised; submission counts refer only to the fake flow.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.test_controlled_action import (
    ROOT, SECRETS, TERMINAL, ControlledActionRunner, Workbench, ConflictError,
    make_action_app, make_engine, wait_until,
)


class ControlledRebirthTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.engine = make_engine(self.data)
        self.bench = Workbench(self.data, engine=self.engine)
        previous = os.environ.get("LANYUE_FAKE_ACTION_SCENARIO")
        self.addCleanup(
            lambda: os.environ.__setitem__("LANYUE_FAKE_ACTION_SCENARIO", previous)
            if previous is not None else os.environ.pop("LANYUE_FAKE_ACTION_SCENARIO", None)
        )

    def scenario(self, name):
        os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = name

    def wait_terminal(self, action_id="rebirth_reward", timeout=12.0):
        def finished():
            boot = self.bench.bootstrap()
            action = boot.get("action")
            if action and action.get("action_id") == action_id and action.get("status") in TERMINAL:
                return boot
            return None

        return wait_until(finished, timeout)

    def submissions(self, boot, filename="rebirth_submissions.log"):
        path = self.data / "engine" / "actions" / boot["action"]["id"] / "runtime" / filename
        if not path.exists():
            return []
        return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def assert_no_secrets(self, boot):
        raw_state = (self.data / "state.json").read_text(encoding="utf-8")
        serialized = json.dumps(boot, ensure_ascii=False)
        for secret in SECRETS:
            with self.subTest(secret=secret):
                self.assertNotIn(secret, raw_state)
                self.assertNotIn(secret, serialized)

    def test_one_completed_reward_submits_only_the_selected_layer(self):
        self.scenario("rebirth_done")
        started = self.bench.start_action("rebirth_reward")
        self.assertEqual(started["action"]["action_id"], "rebirth_reward")
        self.assertEqual(started["action"]["label"], "轮回试炼阶段奖励 · 领取 1 份")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "done", action)
        self.assertTrue(action["submitted"])
        self.assertEqual(action["summary"], "已确认领取轮回试炼第 3 层阶段奖励（1 份）。")
        self.assertEqual([row["label"] for row in action["facts"]],
                         ["服务器层数", "本次核对阶段", "奖励标记", "钱包复核"])
        self.assertIn("领取前 4 层 → 领取后 4 层", action["facts"][0]["value"])
        self.assertIn("不批量领取", action["note"])
        self.assertEqual(self.submissions(boot), ["REWARD 1800103"])
        self.assertEqual(self.submissions(boot, "submissions.log"), [])
        self.assertEqual(boot["runs"], [])
        self.assert_no_secrets(boot)

    def test_no_claimable_flag_skips_without_a_request(self):
        self.scenario("rebirth_skipped")
        self.bench.start_action("rebirth_reward")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "skipped", action)
        self.assertFalse(action["submitted"])
        self.assertIn("没有可领取", action["summary"])
        self.assertIn("没有发送任何领奖请求", action["note"])
        self.assertEqual(self.submissions(boot), [])
        self.assertEqual(self.submissions(boot, "submissions.log"), [])
        self.assert_no_secrets(boot)

    def test_closed_activity_and_precheck_failure_submit_nothing(self):
        for scenario, expected in (
            ("rebirth_closed", "活动窗口未开放"),
            ("rebirth_fail_before", "阶段标记核对失败"),
        ):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-pre-"))
                self.addCleanup(shutil.rmtree, data, True)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                self.scenario(scenario)
                bench.start_action("rebirth_reward")

                def precheck_settled():
                    snap = bench.bootstrap()
                    action = snap.get("action")
                    return snap if action and action.get("status") in TERMINAL else None

                boot = wait_until(precheck_settled)
                action = boot["action"]
                self.assertEqual(action["status"], "failed", action)
                self.assertFalse(action["submitted"])
                self.assertIn("领取前核对", action["summary"])
                self.assertIn(expected, action["message"])
                path = data / "engine" / "actions" / action["id"] / "runtime" / "rebirth_submissions.log"
                self.assertFalse(path.exists())
                state = (data / "state.json").read_text(encoding="utf-8")
                for secret in SECRETS:
                    self.assertNotIn(secret, state)
                    self.assertNotIn(secret, json.dumps(boot, ensure_ascii=False))

    def test_uncertain_receipt_or_postcheck_never_claims_success(self):
        for scenario in (
            "rebirth_error_after_submit", "rebirth_flag_stays", "rebirth_consume",
            "rebirth_wallet_change", "rebirth_act_changes", "rebirth_crash_after_submit",
        ):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-unknown-"))
                self.addCleanup(shutil.rmtree, data, True)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                self.scenario(scenario)
                bench.start_action("rebirth_reward")

                def settled():
                    boot = bench.bootstrap()
                    return boot if boot.get("action") and boot["action"]["status"] in TERMINAL else None

                boot = wait_until(settled)
                action = boot["action"]
                self.assertEqual(action["status"], "unknown", action)
                self.assertTrue(action["submitted"])
                self.assertIn("请先在游戏内核对", action["message"])
                self.assertIn("不要连续重试", action["message"])
                path = data / "engine" / "actions" / action["id"] / "runtime" / "rebirth_submissions.log"
                self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
                raw = (data / "state.json").read_text(encoding="utf-8")
                serialized = json.dumps(boot, ensure_ascii=False)
                for secret in SECRETS:
                    self.assertNotIn(secret, raw)
                    self.assertNotIn(secret, serialized)

    def test_timeout_before_submit_is_failed_and_after_submit_is_unknown(self):
        for scenario, expected_status, expected_file in (
            ("rebirth_slow_before_submit", "failed", False),
            ("rebirth_slow_after_submit", "unknown", True),
        ):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-timeout-"))
                self.addCleanup(shutil.rmtree, data, True)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                bench.action_runner = ControlledActionRunner(engine, timeout=1.0)
                self.scenario(scenario)
                bench.start_action("rebirth_reward")

                def settled():
                    boot = bench.bootstrap()
                    return boot if boot.get("action") and boot["action"]["status"] in TERMINAL else None

                boot = wait_until(settled, timeout=10.0)
                action = boot["action"]
                self.assertEqual(action["status"], expected_status, action)
                self.assertEqual(action["submitted"], expected_file)
                path = data / "engine" / "actions" / action["id"] / "runtime" / "rebirth_submissions.log"
                self.assertEqual(path.exists(), expected_file)
                self.assertIn("超时", action["message"])
                wait_until(lambda: not bench.action_runner._processes)

    def test_stop_before_boundary_is_stopped_and_after_is_unknown(self):
        for scenario, expected_status, expected_count in (
            ("rebirth_slow_before_submit", "stopped", 0),
            ("rebirth_slow_after_submit", "unknown", 1),
        ):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-stop-"))
                self.addCleanup(shutil.rmtree, data, True)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                self.scenario(scenario)
                bench.start_action("rebirth_reward")
                if expected_count:
                    wait_until(lambda: bench.bootstrap()["action"]["submitted"] is True)
                    wait_until(lambda: (data / "engine" / "actions" / bench.bootstrap()["action"]["id"] /
                                        "runtime" / "rebirth_submissions.log").exists())
                else:
                    wait_until(lambda: any("正在核对领取前状态" in row["message"]
                                           for row in bench.bootstrap()["logs"]))
                boot = bench.stop_action()
                action = boot["action"]
                self.assertEqual(action["status"], expected_status, action)
                path = data / "engine" / "actions" / action["id"] / "runtime" / "rebirth_submissions.log"
                count = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
                self.assertEqual(count, expected_count)
                if expected_count:
                    self.assertIn("已请求停止", action["message"])
                else:
                    self.assertIn("未到达提交边界", action["summary"])
                    self.assertFalse(action["submitted"])

    def test_unknown_requires_explicit_ack_and_both_actions_share_journal(self):
        self.scenario("rebirth_error_after_submit")
        self.bench.start_action("rebirth_reward")
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "unknown")
        with self.assertRaisesRegex(ConflictError, "结果仍未知"):
            self.bench.start_action("rebirth_reward")
        self.scenario("rebirth_done")
        boot = self.bench.start_action("rebirth_reward", acknowledge_unknown=True)
        self.assertTrue(boot["action"]["acknowledged_unknown"])
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual([row["status"] for row in boot["actions"]], ["done", "unknown"])
        self.assertEqual([row["action_id"] for row in boot["actions"]],
                         ["rebirth_reward", "rebirth_reward"])

        self.scenario("done")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal("old_login_reward")
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual([row["action_id"] for row in boot["actions"]],
                         ["old_login_reward", "rebirth_reward", "rebirth_reward"])
        self.bench.clear_runs()
        self.assertEqual(len(self.bench.bootstrap()["actions"]), 3)
        self.assert_no_secrets(boot)


class RebirthCapabilityTests(unittest.TestCase):
    def test_missing_rebirth_file_only_disables_its_own_action(self):
        data = Path(tempfile.mkdtemp(prefix="lanyue-rebirth-cap-"))
        self.addCleanup(shutil.rmtree, data, True)
        app = make_action_app(data)
        (app / "rebirth_trial.py").unlink()
        status = make_engine(data, app).status()
        self.assertTrue(status["ready"])
        self.assertTrue(status["controlled_actions"][0]["available"])
        self.assertFalse(status["controlled_actions"][1]["available"])
        self.assertIn("rebirth_trial.py", status["controlled_actions"][1]["issue"])
        self.assertEqual(len(status["read_only_tools"]), 27)


if __name__ == "__main__":
    unittest.main()
