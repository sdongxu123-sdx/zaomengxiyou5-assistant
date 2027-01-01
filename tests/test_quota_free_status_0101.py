"""A free-only quota exhaustion keeps the actual execution report."""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from lanyue.service import Workbench, _ActiveRun
from lanyue.storage import Storage

KEY = "RUN_NIGHTMARE_SKY"
SCOPE = "test-fixture:0"

class FreeQuotaStatusTests(unittest.TestCase):
    def run_fixture(self, status, *, prompt=False, failed=False):
        with tempfile.TemporaryDirectory() as temp:
            bench = Workbench.__new__(Workbench)
            bench.storage = Storage(Path(temp))
            bench.real_only = True
            bench._lock = threading.RLock()
            if prompt:
                (bench.storage.root / bench.ticket_file(SCOPE)).write_bytes(b"on")

            def run(run_id, plan, options, emit, cancel):
                emit({"type":"quota","key":KEY,"missing":1,"price":100,"balance":500,
                      "actor":"fixture","stamp":"2027-01-01"})
                if failed:
                    emit({"type":"failed","code":"unconfirmed","message":"结果未知"})
                    return
                emit({"type":"finished","report":{"status":"completed","tasks":[{"key":KEY,
                      "status":status,"message":"本周免费次数不足" if status=="skipped" else ""}]}})
            bench.engine = SimpleNamespace(run=run)
            active = _ActiveRun(record={"id":"run-fixture","routine_scope":SCOPE,"status":"running",
                  "completed":0,"tasks":[{"key":KEY,"label":"噩梦天树王","summary":"免费挑战","status":"pending"}]})
            active.quota_revision = "revision-fixture"
            bench._active = active
            bench._run_real_worker(active,[KEY],{})
            return bench.storage.snapshot(), bench.quota_note(SCOPE)

    def test_exhausted_free_quota_without_purchase_prompt_preserves_skip(self):
        state, note = self.run_fixture("skipped")
        run = state["runs"][0]
        self.assertEqual(run["result"],"completed")
        self.assertEqual(run["tasks"][0]["status"],"skipped")
        self.assertEqual(run["tasks"][0]["message"],"本周免费次数不足")
        self.assertIsNone(note)

    def test_partly_completed_task_remains_success_when_free_only(self):
        state, note = self.run_fixture("complete")
        self.assertEqual(state["runs"][0]["result"],"completed")
        self.assertEqual(state["runs"][0]["tasks"][0]["status"],"done")
        self.assertIsNone(note)

    def test_enabled_purchase_prompt_preserves_existing_stop_and_offer(self):
        state, note = self.run_fixture("skipped",prompt=True)
        self.assertEqual(state["runs"][0]["result"],"completed_with_issues")
        self.assertEqual(state["runs"][0]["tasks"][0]["status"],"stopped")
        self.assertEqual(note["items"][0]["key"],KEY)

    def test_unknown_result_is_not_hidden_by_quota_notice(self):
        for prompt in (False, True):
            with self.subTest(prompt=prompt):
                state, note = self.run_fixture("skipped",prompt=prompt,failed=True)
                self.assertEqual(state["runs"][0]["result"],"failed")
                self.assertEqual(state["runs"][0]["error"],"结果未知")
                self.assertIsNone(note)

if __name__ == "__main__":
    unittest.main()
