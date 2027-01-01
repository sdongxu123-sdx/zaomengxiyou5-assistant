"""Real-mode safety and isolated bridge tests (fake legacy runtime only)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "legacy_app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue.catalog import TASKS, default_options  # noqa: E402
from lanyue.engine import LegacyEngine, REAL_STARTER_PLAN, REAL_TASK_KEYS, redact_text  # noqa: E402
from lanyue.service import EngineNotReady, ValidationError, Workbench  # noqa: E402


def make_fake_legacy_app(data_dir: Path) -> Path:
    """Create a disposable copy of the tests-only runtime; never the real toolbox."""

    app_dir = data_dir / "legacy_fixture"
    shutil.copytree(FIXTURE, app_dir, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (
        "my_daily_execution.py", "my_daily_policy.py", "activity_availability.py", "lanyue_liveness_claim.py",
    ):
        path = app_dir / name
        if not path.exists():
            path.write_text("# tests-only placeholder module\n", encoding="utf-8")
    (app_dir / "account.local.json").write_text(json.dumps({
        "uid": "100000001", "record_index": 0,
        "cookies": {"USESSIONID": "fixture-only-not-a-real-session"},
    }), encoding="utf-8")
    accounts = app_dir / "accounts"
    accounts.mkdir(exist_ok=True)
    (accounts / "slot-0.json").write_text('{"fixture": true}', encoding="utf-8")
    (accounts / "slot-1.json").write_text('{"fixture": true}', encoding="utf-8")
    return app_dir


def make_engine(data_dir: Path, app_dir: Path | None = None) -> LegacyEngine:
    app_dir = app_dir or make_fake_legacy_app(data_dir)
    return LegacyEngine(data_dir, app_dir=app_dir, deps_dir=ROOT / ".deps", python_exe=sys.executable)


def wait_until(predicate, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.015)
    raise AssertionError("condition was not reached before timeout")


class RedactionAndValidationTests(unittest.TestCase):
    def test_redaction_hides_common_credentials_without_touching_plain_text(self):
        cases = {
            "token=abc123": "abc123",
            "refresh_token: very-secret": "very-secret",
            'raw {"access_token": "json-secret"}': "json-secret",
            "Authorization: Bearer eyJhbGciOi.secret": "eyJhbGciOi.secret",
            "cookie=TOP_SECRET_COOKIE": "TOP_SECRET_COOKIE",
            "password=hunter2": "hunter2",
            "密码：我的秘密": "我的秘密",
            "accessToken=flow-secret": "flow-secret",
        }
        for raw, secret in cases.items():
            with self.subTest(raw=raw):
                cleaned = redact_text(raw)
                self.assertNotIn(secret, cleaned)
                self.assertIn("[已隐藏]", cleaned)
        self.assertEqual(redact_text("普通日志：已领取 VIP 礼包"), "普通日志：已领取 VIP 礼包")
        self.assertEqual(len(redact_text("x" * 600)), 500)

    def test_whitelist_and_explicit_strategy_validation(self):
        data_dir = Path(tempfile.mkdtemp(prefix="lanyue-validate-"))
        self.addCleanup(shutil.rmtree, data_dir, True)
        engine = make_engine(data_dir)
        options = {key: default_options(key) for key in TASK_IDS_SUPPORTED()}
        with self.assertRaisesRegex(ValueError,'轮回试炼'):
            engine.validate(['RUN_REBIRTH_TRIAL'],options)
        options['RUN_REBIRTH_TRIAL']={'mode':'run_only','target_layer':'1','wait':0}
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(len(set(REAL_TASK_KEYS)), 78)
        for key in REAL_TASK_KEYS:
            with self.subTest(single=key):
                self.assertIsInstance(engine.validate([key], options), dict)
        # These representatives can run together; the other two mutually
        # exclusive routes are checked below.
        together = [k for k in REAL_TASK_KEYS if k not in {"RUN_GROWTH_CLAIM_ONLY", "RUN_PERMANENT_FASHION"}]
        config = engine.validate(together, options)
        self.assertEqual(config["FLUSHOU_MODE"], "all")
        self.assertEqual(config["FOREST_MODE"], "sweep")
        self.assertIsNone(config["STAGE_OVERRIDE"]["forest"])
        self.assertFalse(config["NIGHTMARE_CARD_PAID"])
        self.assertEqual(config["ARENA_PAID_EXTRA_TIMES"], 0)
        with self.assertRaisesRegex(ValueError, "尚未接入"):
            engine.validate(["RUN_HALO"], {"RUN_HALO": default_options("RUN_HALO")})
        manual = dict(options)
        manual["RUN_FOREST"] = {"mode": "manual", "stage": "300101", "manual_limit": 6}
        self.assertEqual(engine.validate(["RUN_FOREST"], manual)["FOREST_PLAN_TIMES"],4)
        manual["RUN_FOREST"]["manual_limit"] = 4
        self.assertEqual(engine.validate(["RUN_FOREST"], manual)["STAGE_OVERRIDE"], {"forest": 300101, "ten": None, "nine": None})
        sweep = {"RUN_FOREST": {"mode": "sweep", "sweep_use_all": False}}
        with self.assertRaisesRegex(ValueError, "用完剩余免费次数"):
            engine.validate(["RUN_FOREST"], sweep)
        fairy = {"RUN_FAIRY_REWARD": {"claim_first": False}}
        self.assertFalse(engine.validate(["RUN_FAIRY_REWARD"], fairy)["FAIRY_DISPATCH_CLAIM_FIRST"])
        # v0.42: pet tower uses the strict adapter; both explicit free-only choices validate.
        self.assertEqual(engine.validate(["RUN_PET_TOWER"], {"RUN_PET_TOWER": default_options("RUN_PET_TOWER")})["PET_TOWER_ROUNDS"], 2)
        self.assertEqual(engine.validate(["RUN_PET_TOWER"], {"RUN_PET_TOWER": {"rounds": "1"}})["PET_TOWER_ROUNDS"], 1)
        # Combined reward routes already include their granular counterpart.
        for pair in (
            ("RUN_GROWTH_CLAIM_ONLY", "RUN_GROWTH_POINT"),
            ("RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE"),
        ):
            with self.subTest(pair=pair), self.assertRaisesRegex(ValueError, "不要同时选择"):
                engine.validate(list(pair), {key: default_options(key) for key in pair})

    def test_real_order_matches_original_batch_prepare_finish_groups(self):
        data_dir = Path(tempfile.mkdtemp(prefix="lanyue-order-"))
        self.addCleanup(shutil.rmtree, data_dir, True)
        engine = make_engine(data_dir)
        plan = [
            "RUN_FASHION_ONLINE", "RUN_VIP_GIFT", "RUN_WEEKEND_ONLINE", "RUN_GROWTH_BUFF",
            "RUN_FLUSHOU", "RUN_DEVOTE", "RUN_PERMANENT_FASHION", "RUN_WEEKEND_BUFF",
        ]
        self.assertEqual(engine.execution_order(plan), [
            "RUN_FLUSHOU", "RUN_GROWTH_BUFF", "RUN_WEEKEND_BUFF",
            "RUN_VIP_GIFT", "RUN_DEVOTE",
            "RUN_WEEKEND_ONLINE", "RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE",
        ])
        # Unknown keys are kept for normal validation/rejection, not silently dropped.
        self.assertEqual(engine.execution_order(["RUN_HALO", "RUN_FASHION_ONLINE"]), ["RUN_HALO", "RUN_FASHION_ONLINE"])


def TASK_IDS_SUPPORTED():
    return REAL_TASK_KEYS


class BridgeProcessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lanyue-bridge-test-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)
        self.engine = make_engine(self.data_dir)

    def drive(self, plan, options, scenario="normal", run_id="run-test"):
        events = []
        with patch.dict(os.environ, {"LANYUE_FAKE_SCENARIO": scenario}):
            self.engine.run(run_id, plan, options, events.append, threading.Event())
        return events

    def test_status_masks_account_and_reports_ready_on_fixture(self):
        status = self.engine.status()
        self.assertTrue(status["ready"], status["issues"])
        self.assertEqual(status["account"]["label"], "100••••0001 · 存档 1")
        self.assertEqual(status["account"]["slot"], 0)
        self.assertEqual(status["account"]["profiles"], 2)
        self.assertEqual(status["real_tasks"], list(REAL_TASK_KEYS))
        self.assertEqual(status["starter_plan"], [
            "RUN_VIP_GIFT", "RUN_MONTHCARD_REWARD", "RUN_FLUSHOU", "RUN_DEVOTE", "RUN_FOREST",
        ])
        self.assertEqual(status["execution_order"]["prepare"], ["RUN_FLUSHOU", "RUN_GROWTH_BUFF", "RUN_WEEKEND_BUFF", "RUN_GROWTH_ACCEPTALL", "RUN_ACCEPT_DAILY_TASKS"])
        self.assertEqual(status["execution_order"]["finish"], ["RUN_CELEBRATION", "RUN_WEEKEND_ONLINE", "RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE", "RUN_RELIC_TREASURE", "RUN_XIANJING_CLAIM", "RUN_LIVENESS"])
        self.assertEqual([group["keys"] for group in status["exclusive_groups"]], [
            ["RUN_GROWTH_CLAIM_ONLY", "RUN_GROWTH_POINT"],
            ["RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE"],
        ])
        serialized = json.dumps(status, ensure_ascii=False)
        self.assertNotIn("fixture-only-not-a-real-session", serialized)
        self.assertNotIn("100000001", serialized)

    def test_normal_run_uses_protocol_and_sanitizes_logs_and_saved_report(self):
        plan = ["RUN_VIP_GIFT", "RUN_DEVOTE"]
        options = {key: default_options(key) for key in plan}
        events = self.drive(plan, options, run_id="run-normal")
        self.assertEqual(events[0]["type"], "hello")
        finished = [event for event in events if event["type"] == "finished"]
        self.assertEqual(len(finished), 1)
        rows = {row["key"]: row for row in finished[0]["report"]["tasks"]}
        self.assertEqual(rows["RUN_VIP_GIFT"]["status"], "complete")
        self.assertEqual(rows["RUN_DEVOTE"]["status"], "complete")
        serialized = json.dumps(events, ensure_ascii=False)
        for secret in ("TOP_SECRET_COOKIE", "hunter2", "abc123"):
            self.assertNotIn(secret, serialized)
        self.assertIn("准备账号上下文：cookie=[已隐藏] password=[已隐藏]", serialized)
        self.assertIn("raw native text", serialized)
        saved = (self.data_dir / "engine" / "reports" / "run-normal" / "report.json").read_text(encoding="utf-8")
        self.assertIn("RUN_VIP_GIFT", saved)
        self.assertNotIn("abc123", saved)

    def test_mixed_failure_is_redacted_even_in_error_report(self):
        plan = ["RUN_VIP_GIFT", "RUN_FOREST", "RUN_DEVOTE"]
        options = {key: default_options(key) for key in plan}
        events = self.drive(plan, options, scenario="mixed", run_id="run-mixed")
        finished = [event for event in events if event["type"] == "finished"][0]["report"]
        rows = {row["key"]: row for row in finished["tasks"]}
        self.assertEqual(rows["RUN_VIP_GIFT"]["status"], "complete")
        self.assertEqual(rows["RUN_FOREST"]["status"], "failed")
        self.assertNotIn("abc123", rows["RUN_FOREST"]["message"])
        self.assertIn("[已隐藏]", rows["RUN_FOREST"]["message"])
        saved = (self.data_dir / "engine" / "reports" / "run-mixed" / "report.json").read_text(encoding="utf-8")
        self.assertNotIn("abc123", saved)

    def test_expanded_whitelist_is_delivered_to_the_bridge_fixture(self):
        # Protocol-level isolation test only; it does not pretend to exercise
        # the original game's network handlers.
        plan = [k for k in REAL_TASK_KEYS if k not in {"RUN_GROWTH_CLAIM_ONLY", "RUN_PERMANENT_FASHION", "RUN_ELITE_STONE"}]
        self.assertEqual(len(plan), 75)
        self.assertTrue({"RUN_ACT_XBAJIE","RUN_ACT_XBAILONG"} <= set(plan))
        options = {key: default_options(key) for key in plan}
        options['RUN_REBIRTH_TRIAL']={'mode':'run_only','target_layer':'1','wait':0}
        events = self.drive(plan, options, run_id="run-all-free")
        report = [event for event in events if event["type"] == "finished"][0]["report"]
        self.assertEqual(report["status"], "complete")
        # The disposable fixture does not implement the original sorter; it
        # only proves every key crossed the bridge. The real PREPARE/FINISH
        # order is pinned separately in the validation tests above.
        self.assertEqual([row["key"] for row in report["tasks"]], plan)
        self.assertTrue(all(row["status"] == "complete" for row in report["tasks"]))
        self.assertEqual(report["unexecuted"], [])


class RealModeServiceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lanyue-real-test-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)
        self.app_dir = make_fake_legacy_app(self.data_dir)
        self.engine = make_engine(self.data_dir, self.app_dir)
        self.bench = Workbench(self.data_dir, pace_seconds={"fast": 0.01}, engine=self.engine)

    def real_bench(self):
        state = self.bench.bootstrap()
        self.assertTrue(state["engine"]["ready"], state["engine"]["issues"])
        self.assertEqual(state["settings"]["mode"], "demo")
        self.bench.update_settings({"mode": "real", "pace": "fast"})
        return self.bench

    def run_real(self, plan, scenario, run_id_hint=""):
        self.bench.set_plan(plan)
        with patch.dict(os.environ, {"LANYUE_FAKE_SCENARIO": scenario}):
            started = self.bench.start_run()
            self.assertEqual(started["active_run"]["mode"], "legacy_real")
            wait_until(lambda: self.bench.bootstrap()["active_run"] is None)
        return self.bench.bootstrap()

    def test_real_mode_requires_ready_engine_and_validates_before_start(self):
        missing = LegacyEngine(self.data_dir, app_dir=self.data_dir / "missing", deps_dir=ROOT / "missing", python_exe="missing")
        unavailable = Workbench(self.data_dir / "missing-engine", engine=missing)
        with self.assertRaises(EngineNotReady) as ctx:
            unavailable.update_settings({"mode": "real"})
        self.assertEqual(ctx.exception.status, 503)
        state = unavailable.bootstrap()
        self.assertEqual(state["settings"]["mode"], "demo")
        self.assertFalse(state["engine"]["ready"])
        self.assertIsNone(unavailable.bootstrap()["active_run"])

        self.real_bench()
        self.bench.set_plan(["RUN_VIP_GIFT", "RUN_HALO"])
        with self.assertRaisesRegex(ValidationError, "仅支持|尚未接入|只支持"):
            self.bench.start_run()
        self.assertIsNone(self.bench.bootstrap()["active_run"])
        self.bench.set_plan(["RUN_FOREST"])
        self.bench.set_task_options("RUN_FOREST", {"mode": "manual", "stage": "300101", "manual_limit": 6})
        self.assertEqual(self.bench.bootstrap()["task_options"]["RUN_FOREST"]["manual_limit"],6)
        with self.assertRaises(ValidationError):
            self.bench.set_task_options("RUN_FOREST", {"mode":"manual","manual_limit":0})
        self.assertIsNone(self.bench.bootstrap()["active_run"])

    def test_mixed_real_run_records_per_task_results_and_sanitized_logs(self):
        self.real_bench()
        final = self.run_real(list(REAL_STARTER_PLAN), "mixed")
        run = final["runs"][0]
        self.assertEqual(run["mode"], "legacy_real")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["result"], "completed_with_issues")
        self.assertEqual((run["completed"], run["total"]), (5, 5))
        rows = {row["key"]: row for row in run["tasks"]}
        self.assertEqual(rows["RUN_FOREST"]["status"], "failed")
        self.assertIn("[已隐藏]", rows["RUN_FOREST"]["message"])
        self.assertEqual(rows["RUN_DEVOTE"]["status"], "done")
        text = json.dumps(final["logs"], ensure_ascii=False)
        self.assertIn("[真实] 开始真实执行", text)
        self.assertIn("本轮结束", text)
        for secret in ("abc123", "TOP_SECRET_COOKIE", "hunter2", "fixture-only-not-a-real-session"):
            self.assertNotIn(secret, text)
        saved = json.dumps(final["runs"], ensure_ascii=False)
        self.assertNotIn("abc123", saved)

    def test_guard_stop_is_reported_as_blocked_not_success(self):
        self.real_bench()
        final = self.run_real(["RUN_VIP_GIFT", "RUN_DEVOTE", "RUN_FLUSHOU"], "halt")
        run = final["runs"][0]
        self.assertEqual((run["status"], run["result"]), ("stopped", "blocked"))
        rows = {row["key"]: row for row in run["tasks"]}
        # The original ordered_tasks() promotes FLUSHOU to its PREPARE group.
        self.assertEqual([row["key"] for row in run["tasks"]], ["RUN_FLUSHOU", "RUN_VIP_GIFT", "RUN_DEVOTE"])
        self.assertEqual(rows["RUN_VIP_GIFT"]["status"], "done")
        self.assertEqual(rows["RUN_DEVOTE"]["status"], "failed")
        self.assertIn("保护层", rows["RUN_DEVOTE"]["message"])
        self.assertEqual(rows["RUN_FLUSHOU"]["status"], "done")
        self.assertIn("安全中止", final["logs"][-1]["message"])
        # All three were processed: two succeeded and the guard rejected the third.
        self.assertIn("3 / 3", final["logs"][-1]["message"])
        self.assertEqual(run["result"], "blocked")

    def test_user_stop_terminates_only_owned_fixture_process(self):
        self.real_bench()
        self.bench.set_plan(["RUN_VIP_GIFT", "RUN_DEVOTE"])
        with patch.dict(os.environ, {"LANYUE_FAKE_SCENARIO": "cancel"}):
            started = self.bench.start_run()
            run_id = started["active_run"]["id"]
            wait_until(lambda: bool(self.engine._processes.get(run_id)))
            wait_until(lambda: any("正在执行" in log["message"] for log in self.bench.bootstrap()["logs"]))
            stopped = self.bench.stop_run()
        self.assertIsNone(stopped["active_run"])
        self.assertNotIn(run_id, self.engine._processes)
        run = stopped["runs"][0]
        self.assertEqual((run["mode"], run["status"], run["result"]), ("legacy_real", "stopped", "cancelled"))
        self.assertIn("手动停止", stopped["logs"][-1]["message"])
        self.assertEqual(self.bench.bootstrap()["settings"]["mode"], "real")

    def test_stop_cooperative_and_stuck_child_are_bounded(self):
        self.real_bench()
        plan = ["RUN_VIP_GIFT", "RUN_DEVOTE"]
        self.bench.set_plan(plan)
        for scenario in ("cooperative_cancel", "stuck_cancel"):
            with self.subTest(scenario=scenario), patch.dict(os.environ, {"LANYUE_FAKE_SCENARIO": scenario}):
                started = self.bench.start_run()
                run_id = started["active_run"]["id"]
                wait_until(lambda: (self.engine.root / "runs" / run_id / "stop.ready").is_file())
                wait_until(lambda: self.bench.bootstrap()["active_run"]["current_index"] is not None)
                begin = time.monotonic()
                requested = self.bench.stop_run(expected_id=run_id)
                if requested["active_run"]:
                    self.assertTrue(requested["active_run"]["stop_requested"])
                done = wait_until(lambda: (lambda x:x if x["active_run"] is None else None)(self.bench.bootstrap()), timeout=10)
                self.assertLess(time.monotonic()-begin,10)
                self.assertNotIn(run_id, self.engine._processes)
                run=next(r for r in done["runs"] if r["id"]==run_id)
                self.assertEqual((run["status"],run["result"]),("stopped","cancelled"))
                self.assertEqual([r["status"] for r in run["tasks"]],["stopped","stopped"])
                self.assertEqual(run["tasks"][1]["message"],"手动停止后未执行")
                self.assertTrue(any("手动停止后未执行" in log["message"] for log in done["logs"]))
                self.assertEqual(done["plan"],plan)

    def test_stop_during_prepare_never_launches_child(self):
        self.real_bench()
        plan=["RUN_VIP_GIFT"]
        self.bench.set_plan(plan)
        prepared=threading.Event();release=threading.Event()
        original=self.engine._prepare_run
        def delayed(*a,**k):
            prepared.set()
            release.wait(5)
            return original(*a,**k)
        with patch.object(self.engine,"_prepare_run",side_effect=delayed), patch("lanyue.engine.subprocess.Popen") as launch:
            started=self.bench.start_run()
            self.assertTrue(prepared.wait(3))
            run_id=started["active_run"]["id"]
            stopper=threading.Thread(target=self.bench.stop_run,kwargs={"expected_id":run_id})
            stopper.start()
            wait_until(lambda:self.bench.bootstrap()["active_run"].get("stop_requested"))
            release.set()
            stopper.join(6)
            self.assertFalse(stopper.is_alive())
            launch.assert_not_called()
            self.assertIsNone(self.bench.bootstrap()["active_run"])

    def test_single_real_task_does_not_run_other_saved_tasks(self):
        self.real_bench()
        saved_plan = ["RUN_FLUSHOU", "RUN_DEVOTE", "RUN_FOREST", "RUN_VIP_GIFT"]
        self.bench.set_plan(saved_plan)
        self.bench.set_task_options("RUN_FOREST", {"mode": "manual", "stage": "auto", "manual_limit": 3})
        before = self.bench.bootstrap()
        with patch.dict(os.environ, {"LANYUE_FAKE_SCENARIO": "mixed"}):
            started = self.bench.start_run(["RUN_DEVOTE"])
            active = started["active_run"]
            self.assertEqual(active["mode"], "legacy_real")
            self.assertEqual(active["selection"], "single")
            self.assertEqual([t["key"] for t in active["tasks"]], ["RUN_DEVOTE"])
            self.assertEqual(started["plan"], saved_plan)
            final = wait_until(lambda: (lambda s: s if s["active_run"] is None and s["runs"] else None)(self.bench.bootstrap()))
        run = final["runs"][0]
        self.assertEqual(run["selection"], "single")
        self.assertEqual((run["mode"], run["status"], run["result"]), ("legacy_real", "completed", "completed"))
        self.assertEqual([t["key"] for t in run["tasks"]], ["RUN_DEVOTE"])
        self.assertEqual((run["total"], run["completed"], run["tasks"][0]["status"]), (1, 1, "done"))
        self.assertEqual(final["plan"], saved_plan)
        self.assertEqual(final["task_options"], before["task_options"])
        messages = [line["message"] for line in final["logs"]]
        self.assertTrue(any("本次仅执行单项：联盟贡献" in msg and "其他项目不会运行" in msg for msg in messages), messages)
        self.assertFalse(any("正在执行：神兽森林" in msg or "正在执行：福利" in msg for msg in messages))


if __name__ == "__main__":
    unittest.main()
