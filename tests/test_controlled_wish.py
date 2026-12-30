"""Disposable-fixture integration tests for the controlled previous-wish reward.

Only local stdlib stand-ins under tests/fixtures/controlled_app are executed.
Submission counts refer to fake flow calls, never to a live account.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from tests.test_controlled_action import (
    ROOT, SECRETS, TERMINAL, ControlledActionRunner, Workbench, ConflictError,
    make_engine, wait_until,
)


class ControlledWishTests(unittest.TestCase):
    ACTION = "wish_prev_reward"

    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-wish-"))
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

    def wait_terminal(self, timeout=12.0):
        def finished():
            boot = self.bench.bootstrap()
            action = boot.get("action")
            if action and action.get("action_id") == self.ACTION and action.get("status") in TERMINAL:
                return boot
            return None

        return wait_until(finished, timeout)

    def submissions(self, boot, filename="wish_submissions.log"):
        path = self.data / "engine" / "actions" / boot["action"]["id"] / "runtime" / filename
        if not path.exists():
            return []
        return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def assert_no_secrets(self, boot):
        raw_state = (self.data / "state.json").read_text(encoding="utf-8")
        serialized = json.dumps(boot, ensure_ascii=False)
        for secret in (*SECRETS, "RAW_REPLY_SHOULD_NOT_LEAK"):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, raw_state)
                self.assertNotIn(secret, serialized)

    def test_one_eligible_previous_period_submits_only_empty_reward_request(self):
        self.scenario("wish_done")
        started = self.bench.start_action(self.ACTION)
        self.assertEqual(started["action"]["action_id"], self.ACTION)
        self.assertEqual(started["action"]["label"], "上期许愿奖励 · 领取 1 次")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "done", action)
        self.assertTrue(action["submitted"])
        self.assertEqual(action["summary"], "已确认领取上期许愿奖励，服务器结算记录已更新。")
        self.assertEqual([row["label"] for row in action["facts"]],
                         ["上期期次", "上期参与格数", "结算标记", "钱包复核"])
        self.assertIn("2 格（中奖标记 1 · 保底标记 1）", action["facts"][1]["value"])
        self.assertEqual(action["facts"][2]["value"], "可领取 → 已出现 reward 记录")
        self.assertEqual(self.submissions(boot), ["GET_WISH_REWARD {}"])
        self.assertEqual(self.submissions(boot, "submissions.log"), [])
        self.assertEqual(boot["runs"], [])
        self.assert_no_secrets(boot)

    def test_ineligible_previous_period_skips_without_any_submission(self):
        for scenario in ("wish_unparticipated", "wish_already_claimed"):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-wish-skip-"))
                self.addCleanup(shutil.rmtree, data, True)
                self.data = data
                self.bench = Workbench(data, engine=make_engine(data))
                self.scenario(scenario)
                started = self.bench.start_action(self.ACTION)
                self.assertEqual(started["action"]["status"], "running")
                boot = self.wait_terminal()
                action = boot["action"]
                self.assertEqual(action["status"], "skipped", action)
                self.assertFalse(action["submitted"])
                self.assertEqual(action["summary"], "上一期没有可领取的许愿奖励，本次未提交领奖请求。")
                self.assertEqual(action["facts"][0]["value"], "wish_fixture_current")
                self.assertEqual(action["facts"][1], {"label": "上期资格", "value": "无可领取记录"})
                self.assertIn("没有发送 getWishReward", action["note"])
                self.assertEqual(self.submissions(boot), [])
                self.assertEqual(self.submissions(boot, "submissions.log"), [])
                self.assert_no_secrets(boot)

    def test_precheck_and_boundary_failures_never_submit(self):
        for scenario, expected in (
            ("wish_fail_before", "上期资格读取失败"),
            ("wish_foreign_route", "受控边界拒绝"),
        ):
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-wish-pre-"))
                self.addCleanup(shutil.rmtree, data, True)
                self.data = data
                self.bench = Workbench(data, engine=make_engine(data))
                self.scenario(scenario)
                self.bench.start_action(self.ACTION)
                boot = self.wait_terminal()
                action = boot["action"]
                self.assertEqual(action["status"], "failed", action)
                self.assertFalse(action["submitted"])
                self.assertIn(expected, action["message"])
                self.assertIn("未发送", action["summary"])
                self.assertEqual(self.submissions(boot), [])
                self.assertEqual(self.submissions(boot, "submissions.log"), [])
                self.assert_no_secrets(boot)

    def test_post_submit_ambiguities_are_unknown_with_one_request(self):
        scenarios = (
            "wish_error_after_submit", "wish_bad_code", "wish_flag_stays",
            "wish_wallet_change", "wish_consume", "wish_period_changes",
            "wish_crash_after_submit",
        )
        for scenario in scenarios:
            with self.subTest(scenario=scenario):
                data = Path(tempfile.mkdtemp(prefix="lanyue-wish-unknown-"))
                self.addCleanup(shutil.rmtree, data, True)
                self.data = data
                self.bench = Workbench(data, engine=make_engine(data))
                self.scenario(scenario)
                self.bench.start_action(self.ACTION)
                boot = self.wait_terminal()
                action = boot["action"]
                self.assertEqual(action["status"], "unknown", action)
                self.assertTrue(action["submitted"])
                self.assertIn("已到达提交边界", action["summary"])
                self.assertEqual(action["facts"], [])
                self.assertEqual(self.submissions(boot), ["GET_WISH_REWARD {}"])
                self.assertEqual(self.bench.action_runner._processes, {})
                self.assert_no_secrets(boot)
                with self.assertRaisesRegex(ConflictError, "结果仍未知"):
                    self.bench.start_action(self.ACTION)

    def test_boundary_blocks_duplicate_call(self):
        self.scenario("wish_duplicate")
        self.bench.start_action(self.ACTION)
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "unknown", action)
        self.assertIn("第二次", action["message"])
        self.assertEqual(self.submissions(boot), ["GET_WISH_REWARD {}"])
        self.assert_no_secrets(boot)

    def test_stop_before_and_after_submit_preserves_attribution(self):
        self.scenario("wish_slow_before_submit")
        self.bench.start_action(self.ACTION)
        wait_until(lambda: any("正在核对领取前状态" in row["message"] for row in self.bench.bootstrap()["logs"]))
        stopped = self.bench.stop_action()
        self.assertEqual(stopped["action"]["status"], "stopped")
        self.assertFalse(stopped["action"]["submitted"])
        self.assertEqual(self.submissions(stopped), [])
        self.assertEqual(self.bench.action_runner._processes, {})

        self.data = Path(tempfile.mkdtemp(prefix="lanyue-wish-stop-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.bench = Workbench(self.data, engine=make_engine(self.data))
        self.scenario("wish_slow_after_submit")
        self.bench.start_action(self.ACTION)
        wait_until(lambda: self.bench.bootstrap()["action"]["submitted"] is True)
        wait_until(lambda: (self.data / "engine" / "actions" / self.bench.bootstrap()["action"]["id"] /
                            "runtime" / "wish_submissions.log").exists())
        stopped = self.bench.stop_action()
        self.assertEqual(stopped["action"]["status"], "unknown")
        self.assertTrue(stopped["action"]["submitted"])
        self.assertIn("已请求停止", stopped["action"]["message"])
        self.assertEqual(self.submissions(stopped), ["GET_WISH_REWARD {}"])
        self.assertEqual(self.bench.action_runner._processes, {})

    def test_timeouts_distinguish_boundary_and_explicit_ack_keeps_old_unknown(self):
        runner = ControlledActionRunner(self.engine, timeout=1.0)
        self.scenario("wish_slow_before_submit")
        before = runner.run(self.ACTION, "wish-timeout-before", lambda event: None, threading.Event())
        self.assertTrue(before["timed_out"])
        self.assertFalse(before["submitted"])
        self.assertIsNone(before["terminal"])
        log_path = self.data / "engine" / "actions" / "wish-timeout-before" / "runtime" / "wish_submissions.log"
        self.assertFalse(log_path.exists())
        self.scenario("wish_slow_after_submit")
        after = runner.run(self.ACTION, "wish-timeout-after", lambda event: None, threading.Event())
        self.assertTrue(after["timed_out"])
        self.assertTrue(after["submitted"])
        self.assertIsNone(after["terminal"])
        log_path = self.data / "engine" / "actions" / "wish-timeout-after" / "runtime" / "wish_submissions.log"
        self.assertEqual(log_path.read_text(encoding="utf-8").splitlines(), ["GET_WISH_REWARD {}"])

        data = Path(tempfile.mkdtemp(prefix="lanyue-wish-ack-"))
        self.addCleanup(shutil.rmtree, data, True)
        self.data = data
        self.bench = Workbench(data, engine=make_engine(data))
        self.scenario("wish_error_after_submit")
        self.bench.start_action(self.ACTION)
        first = self.wait_terminal()
        self.assertEqual(first["action"]["status"], "unknown")
        self.scenario("wish_done")
        second = self.bench.start_action(self.ACTION, acknowledge_unknown=True)
        self.assertTrue(second["action"]["acknowledged_unknown"])
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual([row["status"] for row in boot["actions"]], ["done", "unknown"])
        self.assertEqual(boot["runs"], [])
        self.assert_no_secrets(boot)

    def test_missing_wish_module_disables_only_its_own_action(self):
        data = Path(tempfile.mkdtemp(prefix="lanyue-wish-cap-"))
        self.addCleanup(shutil.rmtree, data, True)
        app = make_engine(data).app_dir
        (app / "wish_pool_api.py").unlink()
        status = make_engine(data, app).status()
        self.assertTrue(status["ready"])
        self.assertTrue(status["controlled_actions"][0]["available"])
        self.assertTrue(status["controlled_actions"][1]["available"])
        self.assertFalse(status["controlled_actions"][2]["available"])
        self.assertIn("wish_pool_api.py", status["controlled_actions"][2]["issue"])
        self.assertEqual(len(status["read_only_tools"]), 27)


if __name__ == "__main__":
    unittest.main()
