"""Controlled single-submit action tests using stubs only.

No test in this file connects to a game server. The fake original action and
fake login gateway live under tests/fixtures/controlled_app.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LEGACY_FIXTURE = ROOT / "tests" / "fixtures" / "legacy_app"
ACTION_FIXTURE = ROOT / "tests" / "fixtures" / "controlled_app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue.catalog import VERSION  # noqa: E402
from lanyue.action_engine import ControlledActionRunner  # noqa: E402
from lanyue.engine import LegacyEngine  # noqa: E402
from lanyue.server import create_server  # noqa: E402
from lanyue.service import (  # noqa: E402
    ConflictError, EngineNotReady, ValidationError, Workbench,
)
from lanyue.storage import Storage  # noqa: E402


TERMINAL = ("done", "skipped", "failed", "stopped", "unknown")
SECRETS = (
    "RAW_REPLY_SHOULD_NOT_LEAK", "disconnect-secret", "stderr-secret",
    "check-secret", "reply-secret", "connect-secret", "hunter2",
    "rebirth-check-secret", "fixture-only-cookie-not-real",
    "wish-info-secret", "wish-check-secret",
)


def make_action_app(data_dir: Path) -> Path:
    app_dir = data_dir / "controlled_fixture"
    shutil.copytree(LEGACY_FIXTURE, app_dir, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("my_daily_execution.py", "my_daily_policy.py", "activity_availability.py"):
        (app_dir / name).write_text("# tests-only placeholder\n", encoding="utf-8")
    shutil.copytree(ACTION_FIXTURE, app_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "engine" / "core" / "lanyue_taskbook_runner.py", app_dir / "lanyue_taskbook_runner.py")
    shutil.copy2(ROOT / "engine" / "core" / "lanyue_reward_names.py", app_dir / "lanyue_reward_names.py")
    shutil.copy2(ROOT / "engine" / "core" / "lanyue_wire_values.py", app_dir / "lanyue_wire_values.py")
    (app_dir / "account.local.json").write_text(json.dumps({
        "uid": "100000001", "record_index": 0,
        "cookies": {"USESSIONID": "fixture-only-cookie-not-real"},
    }), encoding="utf-8")
    accounts = app_dir / "accounts"
    accounts.mkdir(exist_ok=True)
    (accounts / "slot-0.json").write_text('{"fixture": true}', encoding="utf-8")
    return app_dir


def make_engine(data_dir: Path, app_dir: Path | None = None) -> LegacyEngine:
    app_dir = app_dir or make_action_app(data_dir)
    return LegacyEngine(data_dir, app_dir=app_dir, deps_dir=ROOT / ".deps", python_exe=sys.executable)


def make_bound_app(data_dir: Path) -> Path:
    """Complete synthetic account and public runtime stubs for scope-sensitive tests."""
    app=make_action_app(data_dir)
    account={"uid":"100000001","username":"fixture-account","record_index":0,
             "cookies":{k:"fixture-only-cookie-not-real-"+k for k in ("USESSIONID","Uauth","Pauth","Xauth")}}
    raw=json.dumps(account,ensure_ascii=False)
    (app/"account.local.json").write_text(raw,encoding="utf-8")
    (app/"accounts"/"slot-0.json").write_text(raw,encoding="utf-8")
    return app


def make_bound_engine(data_dir: Path) -> LegacyEngine:
    return LegacyEngine(data_dir,app_dir=make_bound_app(data_dir),deps_dir=ROOT/".deps",python_exe=sys.executable)


def wait_until(predicate, timeout=12.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("condition was not reached before timeout")


class ControlledCapabilityTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-action-cap-"))
        self.addCleanup(shutil.rmtree, self.data, True)

    def test_status_exposes_only_fixed_available_actions(self):
        status = make_engine(self.data).status()
        self.assertTrue(status["ready"], status["issues"])
        rows = status["controlled_actions"]
        self.assertEqual([row["id"] for row in rows], ["old_login_reward", "rebirth_reward", "wish_prev_reward"])
        self.assertTrue(rows[0]["available"])
        self.assertEqual(rows[0]["script"], "old_login_reward.py")
        self.assertTrue(rows[1]["available"], rows[1]["issue"])
        self.assertEqual(rows[1]["script"], "rebirth_trial.py")
        self.assertTrue(rows[2]["available"], rows[2]["issue"])
        self.assertEqual(rows[2]["script"], "wish_pool_run.py")
        serialized = json.dumps(status, ensure_ascii=False)
        self.assertNotIn("fixture-only-cookie-not-real", serialized)
        self.assertNotIn("RAW_REPLY", serialized)

    def test_missing_action_script_is_reported_without_disabling_daily_modes(self):
        app = make_action_app(self.data)
        (app / "old_login_reward.py").unlink()
        status = make_engine(self.data, app).status()
        self.assertTrue(status["ready"])
        self.assertFalse(status["controlled_actions"][0]["available"])
        self.assertIn("old_login_reward.py", status["controlled_actions"][0]["issue"])
        self.assertTrue(status["controlled_actions"][1]["available"])
        self.assertEqual(len(status["read_only_tools"]), 27)

    def test_encrypted_account_is_not_opened(self):
        app = make_action_app(self.data)
        (app / "account.enc").write_bytes(b"not-a-real-encrypted-account")
        status = make_engine(self.data, app).status()
        self.assertFalse(status["controlled_actions"][0]["available"])
        self.assertIn("加密账号", status["controlled_actions"][0]["issue"])


class ControlledActionServiceTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-action-svc-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.engine = make_engine(self.data)
        self.bench = Workbench(self.data, engine=self.engine)
        previous = os.environ.get("LANYUE_FAKE_ACTION_SCENARIO")

        def restore():
            if previous is None:
                os.environ.pop("LANYUE_FAKE_ACTION_SCENARIO", None)
            else:
                os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = previous

        self.addCleanup(restore)

    def scenario(self, name):
        os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = name

    def wait_terminal(self, timeout=12.0):
        def finished():
            boot = self.bench.bootstrap()
            action = boot.get("action")
            return boot if action and action.get("status") in TERMINAL else None
        return wait_until(finished, timeout)

    def submissions(self, boot):
        action = boot["action"]
        path = self.data / "engine" / "actions" / action["id"] / "runtime" / "submissions.log"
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

    def test_done_requires_one_submission_and_returns_only_whitelisted_result(self):
        self.scenario("done")
        initial = self.bench.bootstrap()
        self.assertIsNone(initial["action"])
        self.assertEqual(initial["actions"], [])
        started = self.bench.start_action("old_login_reward")
        self.assertEqual(started["action"]["mode"], "legacy_controlled_action")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "done")
        self.assertTrue(action["submitted"])
        self.assertEqual(action["summary"], "第 2 / 5 天奖励已到账：宝券 +3")
        self.assertTrue(any(fact["label"] == "钱包复核" for fact in action["facts"]))
        self.assertEqual(action["message"], "")
        self.assertIn("仅提交一次", action["note"])
        self.assertEqual(len(self.submissions(boot)), 1)
        self.assertEqual(len(boot["actions"]), 1)
        self.assertEqual(boot["runs"], [])
        self.assertIsNone(boot["active_run"])
        self.assertEqual(self.engine._processes, {})
        self.assertEqual(self.bench.action_runner._processes, {})
        logs = "\n".join(row["message"] for row in boot["logs"])
        self.assertIn("日常刷取 · 活动副本 · 五日登录奖励 · 已到达提交边界", logs)
        self.assertIn("[模拟断开]", logs)
        self.assertIn("[已隐藏]", logs)
        self.assert_no_secrets(boot)

    def test_skipped_makes_no_request_and_is_recorded(self):
        self.scenario("skipped")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "skipped")
        self.assertFalse(action["submitted"])
        self.assertIn("未提交领奖请求", action["summary"])
        self.assertEqual(action["facts"], [{"label": "今日进度", "value": "第 2 / 5 天"}])
        self.assertEqual(self.submissions(boot), [])
        self.assertEqual(boot["actions"][0]["status"], "skipped")

    def test_pre_submit_failures_are_not_unknown_and_leak_no_secret(self):
        for scenario, expected in (
            ("fail_before", "核对失败"),
            ("connect_fail", "模拟登录失败"),
            ("foreign_route", "未审计"),
        ):
            with self.subTest(scenario=scenario):
                # Give each subtest a new bench so each journal has one record.
                data = Path(tempfile.mkdtemp(prefix="lanyue-action-pre-"))
                self.addCleanup(shutil.rmtree, data, True)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                self.scenario(scenario)
                bench.start_action("old_login_reward")
                def settled():
                    snapshot = bench.bootstrap()
                    return snapshot if snapshot["action"] and snapshot["action"]["status"] in TERMINAL else None

                boot = wait_until(settled)
                self.assertEqual(boot["action"]["status"], "failed")
                self.assertFalse(boot["action"]["submitted"])
                self.assertIn(expected, boot["action"]["message"])
                self.assertIn("未发送", boot["action"]["summary"])
                raw = (data / "state.json").read_text(encoding="utf-8")
                serialized = json.dumps(boot, ensure_ascii=False)
                for secret in SECRETS:
                    self.assertNotIn(secret, raw)
                    self.assertNotIn(secret, serialized)
                path = data / "engine" / "actions" / boot["action"]["id"] / "runtime" / "submissions.log"
                self.assertFalse(path.exists())

    def test_error_after_submit_is_unknown_and_requires_explicit_ack(self):
        self.scenario("error_after_submit")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "unknown")
        self.assertTrue(action["submitted"])
        self.assertIn("已到达提交边界", action["summary"])
        self.assertIn("请先在游戏内核对", action["message"])
        self.assertIn("不要连续重试", action["message"])
        self.assertEqual(action["facts"], [])
        self.assertEqual(len(self.submissions(boot)), 1)
        self.assert_no_secrets(boot)
        with self.assertRaisesRegex(ConflictError, "结果仍未知"):
            self.bench.start_action("old_login_reward")
        self.assertEqual(len(self.bench.bootstrap()["actions"]), 1)
        with self.assertRaisesRegex(ConflictError, "结果仍未知"):
            self.bench.start_action("old_login_reward", "yes")
        self.scenario("done")
        second = self.bench.start_action("old_login_reward", acknowledge_unknown=True)
        self.assertTrue(second["action"]["acknowledged_unknown"])
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual(len(boot["actions"]), 2)
        self.assertEqual(boot["actions"][0]["status"], "done")
        self.assertEqual(boot["actions"][1]["status"], "unknown")
        # A later success becomes the newest record; another deliberate run is
        # allowed, but each run still submits at most once.
        self.assertTrue(self.bench.start_action("old_login_reward")["action"]["id"])
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual(len(boot["actions"]), 3)

    def test_boundary_rejects_second_submit_and_reports_unknown(self):
        self.scenario("duplicate")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "unknown")
        self.assertIn("第二次领奖提交", action["message"])
        self.assertEqual(len(self.submissions(boot)), 1)

    def test_malformed_or_zero_receipt_after_submit_is_unknown(self):
        self.scenario("bad_result")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal()
        self.assertEqual(boot["action"]["status"], "unknown")
        self.assertEqual(len(self.submissions(boot)), 1)
        self.assert_no_secrets(boot)

    def test_abrupt_child_exit_after_submit_is_unknown(self):
        self.scenario("crash_after_submit")
        self.bench.start_action("old_login_reward")
        boot = self.wait_terminal()
        action = boot["action"]
        self.assertEqual(action["status"], "unknown")
        self.assertTrue(action["submitted"])
        self.assertIn("受控领奖进程", action["message"])
        self.assertEqual(len(self.submissions(boot)), 1)
        self.assertEqual(self.bench.action_runner._processes, {})

    def test_stop_after_submit_is_unknown_and_kills_owned_child(self):
        self.scenario("slow_after_submit")
        self.bench.start_action("old_login_reward")
        wait_until(lambda: any(row["message"].startswith("日常刷取 · 活动副本 · 五日登录奖励 · 已到达提交边界") for row in self.bench.bootstrap()["logs"]))
        stopped = self.bench.stop_action()
        self.assertEqual(stopped["action"]["status"], "unknown")
        self.assertTrue(stopped["action"]["submitted"])
        self.assertIn("已请求停止", stopped["action"]["message"])
        self.assertIn("不会自动重发", " ".join(row["message"] for row in stopped["logs"]))
        self.assertEqual(len(self.submissions(stopped)), 1)
        self.assertEqual(self.bench.action_runner._processes, {})

    def test_cancel_before_submit_is_stopped_and_blocks_other_mutations(self):
        self.scenario("slow_before_submit")
        self.bench.start_action("old_login_reward")
        wait_until(lambda: any("模拟：已读取领取前状态" in row["message"] for row in self.bench.bootstrap()["logs"]))
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.start_action("old_login_reward")
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.start_run()
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.start_query("wish_pool")
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.set_plan(["RUN_VIP_GIFT"])
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.update_settings({"pace": "fast"})
        with self.assertRaisesRegex(ConflictError, "受控领奖"):
            self.bench.clear_logs()
        stopped = self.bench.stop_action()
        action = stopped["action"]
        self.assertEqual(action["status"], "stopped")
        self.assertFalse(action["submitted"])
        self.assertIn("未到达提交边界", action["summary"])
        self.assertEqual(self.submissions(stopped), [])
        self.assertEqual(self.bench.action_runner._processes, {})
        # The lock is released after the owned child is reaped.
        self.bench.set_plan(["RUN_VIP_GIFT"])
        self.assertEqual(self.bench.bootstrap()["plan"], ["RUN_VIP_GIFT"])

    def test_timeouts_distinguish_before_and_after_boundary(self):
        self.scenario("slow_before_submit")
        runner = ControlledActionRunner(self.engine, timeout=1.0)
        events = []
        before = runner.run("old_login_reward", "timeout-before", events.append, __import__("threading").Event())
        self.assertTrue(before["timed_out"])
        self.assertTrue(before["cancelled"] is False)
        self.assertFalse(before["submitted"])
        self.assertIsNone(before["terminal"])
        self.assertEqual(runner._processes, {})

        self.scenario("slow_after_submit")
        events = []
        after = runner.run("old_login_reward", "timeout-after", events.append, __import__("threading").Event())
        self.assertTrue(after["timed_out"])
        self.assertTrue(after["submitted"])
        self.assertIsNone(after["terminal"])
        self.assertEqual(runner._processes, {})
        log_path = self.data / "engine" / "actions" / "timeout-after" / "runtime" / "submissions.log"
        self.assertEqual(len(log_path.read_text(encoding="utf-8").splitlines()), 1)


class ActionJournalMigrationTests(unittest.TestCase):
    def test_interrupted_records_recover_as_unknown_for_all_active_statuses(self):
        for status in ("running", "submitting", "verifying"):
            with self.subTest(status=status):
                data = Path(tempfile.mkdtemp(prefix="lanyue-action-recover-"))
                self.addCleanup(shutil.rmtree, data, True)
                storage = Storage(data)
                storage.save_action({
                    "id": "act-interrupted", "action_id": "old_login_reward", "label": "五日登录奖励 · 领取 1 次",
                    "status": status, "started_at": "2026-12-19T00:00:00.000Z", "ended_at": None,
                    "submitted": status != "running", "summary": "旧摘要", "facts": [{"label": "x", "value": "y"}],
                    "rows": [], "note": "旧说明", "message": "",
                })
                raw = json.loads((data / "state.json").read_text(encoding="utf-8"))
                self.assertEqual(raw["actions"][0]["status"], status)
                engine = make_engine(data)
                bench = Workbench(data, engine=engine)
                boot = bench.bootstrap()
                self.assertEqual(boot["action"]["status"], "unknown")
                self.assertTrue(boot["action"]["submitted"])
                self.assertTrue(boot["action"]["ended_at"])
                self.assertEqual(boot["action"]["facts"], [])
                self.assertIn("不会自动重试", boot["action"]["message"])
                with self.assertRaisesRegex(ConflictError, "结果仍未知"):
                    bench.start_action("old_login_reward")
                self.assertEqual(Storage(data).snapshot()["actions"][0]["status"], "unknown")

    def test_old_state_without_actions_remains_compatible_and_clear_runs_keeps_journal(self):
        data = Path(tempfile.mkdtemp(prefix="lanyue-action-old-"))
        self.addCleanup(shutil.rmtree, data, True)
        (data / "state.json").write_text('{"schema": 4, "plan": ["RUN_VIP_GIFT"], "logs": [], "runs": []}', encoding="utf-8")
        engine = make_engine(data)
        bench = Workbench(data, engine=engine)
        self.assertEqual(bench.bootstrap()["actions"], [])
        storage = Storage(data)
        bench.storage.save_action({"id": "act-keep", "action_id": "old_login_reward", "status": "done"})
        bench.clear_runs()
        self.assertEqual(Storage(data).snapshot()["actions"][0]["id"], "act-keep")


class ActionHttpTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-action-http-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        engine = make_engine(self.data)
        self.server = create_server(host="127.0.0.1", port=0, data_dir=self.data, pace_seconds={"fast": 0.01}, engine=engine)
        import threading
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        previous = os.environ.get("LANYUE_FAKE_ACTION_SCENARIO")
        self.addCleanup(lambda: os.environ.__setitem__("LANYUE_FAKE_ACTION_SCENARIO", previous) if previous is not None else os.environ.pop("LANYUE_FAKE_ACTION_SCENARIO", None))

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.server_close()

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_http_done_conflict_ack_and_stop(self):
        os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = "done"
        status, boot = self.request("POST", "/api/actions", {"id": "old_login_reward"})
        self.assertEqual(status, 200)
        self.assertEqual(boot["version"], VERSION)
        def action_done():
            # This is a fresh reader, separate from the server's Storage
            # instance. On Windows a read can briefly fall back to defaults
            # while the atomic state file is being replaced. Absence is not
            # the expected terminal state; let wait_until read again.
            rows = Storage(self.data).snapshot().get("actions") or []
            return len(rows) == 1 and rows[0].get("status") == "done"

        wait_until(action_done)
        status, boot = self.request("GET", "/api/bootstrap")
        self.assertEqual(boot["action"]["status"], "done")
        self.assertEqual(boot["actions"][0]["status"], "done")
        self.assertEqual(
            [row["id"] for row in boot["engine"]["controlled_actions"]],
            ["old_login_reward", "rebirth_reward", "wish_prev_reward"],
        )

        status, error = self.request("POST", "/api/actions", {"id": "RUN_FOREST"})
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "validation_error")
        self.assertEqual(len(Storage(self.data).snapshot()["actions"]), 1)

        os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = "error_after_submit"
        status, boot = self.request("POST", "/api/actions", {"id": "old_login_reward"})
        self.assertEqual(status, 200)
        def api_settled():
            code, snapshot = self.request("GET", "/api/bootstrap")
            return snapshot if code == 200 and snapshot["action"]["status"] == "unknown" else None

        # Poll through the API: bootstrap acquires the service lock only after
        # the worker has persisted and released its in-flight action guard.
        settled = wait_until(api_settled)
        self.assertEqual(settled["actions"][0]["status"], "unknown")
        status, error = self.request("POST", "/api/actions", {"id": "old_login_reward"})
        self.assertEqual(status, 409)
        self.assertEqual(error["error"]["code"], "conflict")
        os.environ["LANYUE_FAKE_ACTION_SCENARIO"] = "slow_before_submit"
        status, boot = self.request("POST", "/api/actions", {"id": "old_login_reward", "acknowledge_unknown": True})
        self.assertEqual(status, 200)
        wait_until(lambda: any("模拟：已读取领取前状态" in row["message"] for row in Storage(self.data).snapshot()["logs"]))
        status, boot = self.request("POST", "/api/actions/stop", {})
        self.assertEqual(status, 200)
        self.assertEqual(boot["action"]["status"], "stopped")
        self.assertFalse(boot["action"]["submitted"])

    def test_http_missing_id_is_validation_not_action(self):
        status, error = self.request("POST", "/api/actions", {})
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "validation_error")
        self.assertEqual(Storage(self.data).snapshot()["actions"], [])


if __name__ == "__main__":
    unittest.main()
