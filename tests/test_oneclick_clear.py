"""Offline contracts for the dedicated one-click elite runner hand-off."""

import copy
import tempfile
import threading
import time
import unittest
from pathlib import Path

from lanyue.catalog import normalize_options, TASKS
from lanyue.engine import LegacyEngine
from tests.test_controlled_action import make_bound_app
from lanyue.service import ConflictError, ValidationError, Workbench


class FakeClearEngine(LegacyEngine):
    """In-memory engine boundary: records calls and never launches anything real."""

    def __init__(self, data_dir):
        super().__init__(data_dir,app_dir=make_bound_app(data_dir))
        self.calls = []
        self.validations = []
        self.gate = threading.Event()
        self.gate.set()
        self.finished = threading.Event()
        self.status_view = {
            "id": "offline-clear-fixture", "ready": True, "issues": [],
            "real_tasks": ["RUN_ELITE_FREE", "RUN_FOREST"], "read_only_tools": [],
        }

    def status(self):
        return copy.deepcopy(self.status_view)

    def validate(self, keys, options):
        self.validations.append((list(keys), copy.deepcopy(options)))

    def run(self, run_id, keys, options, emit, cancelled):
        self.calls.append({"run_id": run_id, "keys": list(keys), "options": copy.deepcopy(options),
                           "cancelled": cancelled.is_set()})
        emit({"type": "log", "text": "离线测试桩：不会连接游戏"})
        self.gate.wait(3)
        emit({"type": "finished", "report": {"status": "completed", "tasks": [
            {"key": "RUN_ELITE_FREE", "status": "complete", "message": "离线测试桩完成"}]}})
        self.finished.set()


class OneClickEliteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-oneclick-offline-")
        self.addCleanup(self.temp.cleanup)
        self.engine = FakeClearEngine(Path(self.temp.name))
        self.bench = Workbench(Path(self.temp.name), engine=self.engine, pace_seconds={"fast": 0.01})
        self.bench.real_only = True
        self.scope = self.bench.storage.current_scope()
        self.addCleanup(self._release)

    def _release(self):
        self.engine.gate.set()
        deadline = time.monotonic() + 3
        while self.bench._active is not None and time.monotonic() < deadline:
            time.sleep(0.005)

    def wait_finished(self):
        self.assertTrue(self.engine.finished.wait(3), "离线测试桩未在时限内完成")
        deadline = time.monotonic() + 3
        while self.bench._active is not None and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertIsNone(self.bench._active)

    def body(self, **changes):
        preview = self.bench._clear_execution_preview(self.bench.storage.snapshot(), self.engine.status(), self.scope)
        value = {"scope": self.scope, "fingerprint": preview["fingerprint"], "confirm": True}
        value.update(changes)
        return value

    def test_preview_comes_from_saved_options_and_does_not_write(self):
        before_plan = copy.deepcopy(self.bench.storage.snapshot()["plan"])
        boot = self.bench.bootstrap()
        preview = boot["clear_execution"]
        self.assertTrue(preview["available"])
        self.assertEqual(preview["key"], "RUN_ELITE_FREE")
        self.assertEqual(preview["scope"], self.scope)
        self.assertEqual(len(preview["fingerprint"]), 64)
        self.assertEqual(preview["options"], normalize_options("RUN_ELITE_FREE", {}))
        self.assertIn("自动选关", preview["summary"])
        self.assertEqual(preview["mode"], "card")
        self.assertEqual(boot["plan"], before_plan)
        self.assertEqual(self.engine.calls, [])
        self.assertFalse(boot["farm"]["status"] == "running")

    def test_request_shape_confirmation_fingerprint_and_scope_are_strict(self):
        before_plan = copy.deepcopy(self.bench.storage.snapshot()["plan"])
        good = self.body()
        bad_bodies = [None, [], {}, {**good, "force": True}, {**good, "confirm": False},
                      {**good, "confirm": 1}, {**good, "confirm": "true"}, {**good, "scope": "other:0"},
                      {**good, "scope": None}, {**good, "fingerprint": "0" * 64},
                      {**good, "fingerprint": "g" * 64}, {**good, "fingerprint": good["fingerprint"].upper()}]
        for bad in bad_bodies:
            with self.subTest(bad=bad), self.assertRaises((ValidationError, ConflictError)):
                self.bench.start_elite_clear(bad)
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.bench.storage.snapshot()["plan"], before_plan)

    def test_other_activity_blocks_launch(self):
        good = self.body()
        self.bench._query_ctx = object()
        try:
            with self.assertRaisesRegex(ConflictError, "只读查询"):
                self.bench.start_elite_clear(good)
        finally:
            self.bench._query_ctx = None
        self.assertEqual(self.engine.calls, [])

    def test_saved_policy_change_invalidates_confirmation(self):
        old = self.bench.bootstrap()["clear_execution"]
        self.bench.set_task_options("RUN_ELITE_FREE", {"mode": "manual", "times": "2"})
        current = self.bench.bootstrap()["clear_execution"]
        self.assertNotEqual(old["fingerprint"], current["fingerprint"])
        with self.assertRaisesRegex(ConflictError, "已更改"):
            self.bench.start_elite_clear({"scope": self.scope, "fingerprint": old["fingerprint"], "confirm": True})
        self.assertEqual(self.engine.calls, [])

    def test_non_real_product_cannot_launch(self):
        self.bench.real_only = False
        with self.assertRaisesRegex(ConflictError, "只在内置真实引擎"):
            self.bench.start_elite_clear(self.body())
        self.assertEqual(self.engine.calls, [])

    def test_universal_stones_are_standalone(self):
        from lanyue.engine import LegacyEngine
        for bad in [None,False,0,5,"2",1.5]:
            with self.assertRaises(ValidationError):
                self.bench.start_elite_clear(self.body(stone_rounds=bad))
        before=self.bench.storage.snapshot()
        self.bench.start_elite_clear(self.body(stone_rounds=3))
        self.engine.gate.set()
        self.wait_finished()
        call=self.engine.calls[0]
        cfg=object.__new__(LegacyEngine).validate(call["keys"],call["options"])
        self.assertEqual((cfg["ELITE_FREE_MODE"],cfg["ELITE_FREE_TIMES"]),("universal",3))
        for field in ("plan","task_options"):
            self.assertEqual(self.bench.storage.snapshot()[field],before[field])

    def test_confirmed_launch_runs_only_elite_and_preserves_saved_plan(self):
        self.bench.set_task_options("RUN_ELITE_FREE", {"mode": "manual", "times": "2"})
        before = self.bench.storage.snapshot()
        preview = self.bench.bootstrap()["clear_execution"]
        self.engine.gate.clear()
        started = self.bench.start_elite_clear({"scope": self.scope, "fingerprint": preview["fingerprint"], "confirm": True})
        self.assertEqual(started["active_run"]["status"], "running")
        self.assertEqual(started["active_run"]["oneclick"], "elite")
        with self.assertRaisesRegex(ConflictError, "已有一轮"):
            self.bench.start_elite_clear({"scope": self.scope, "fingerprint": preview["fingerprint"], "confirm": True})
        self.assertEqual(self.bench.storage.snapshot()["plan"], before["plan"])
        self.engine.gate.set()
        self.wait_finished()
        self.assertEqual(len(self.engine.calls), 1)
        call = self.engine.calls[0]
        self.assertTrue(call["run_id"].startswith("clear-"))
        self.assertEqual(call["keys"], ["RUN_ELITE_FREE"])
        self.assertEqual(list(call["options"]), ["RUN_ELITE_FREE"])
        self.assertEqual(call["options"]["RUN_ELITE_FREE"]["mode"], "manual")
        self.assertEqual(call["options"]["RUN_ELITE_FREE"]["times"], "2")
        self.assertEqual(self.engine.validations, [(["RUN_ELITE_FREE"], call["options"])])
        after = self.bench.storage.snapshot()
        self.assertEqual(after["plan"], before["plan"])
        self.assertEqual(after["task_options"]["RUN_ELITE_FREE"], call["options"]["RUN_ELITE_FREE"])
        record = next(r for r in after["runs"] if r["id"] == call["run_id"])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["result"], "completed")
        self.assertEqual(record["oneclick"], "elite")
        self.assertEqual([row["key"] for row in record["tasks"]], ["RUN_ELITE_FREE"])
        self.assertEqual(record["tasks"][0]["status"], "done")
        self.assertTrue(any("日常刷取 · 一键刷图 · 一键通关" in line.get("message", "") for line in after["logs"]))
        self.assertEqual(self.bench.bootstrap()["active_run"], None)


if __name__ == "__main__":
    unittest.main()
