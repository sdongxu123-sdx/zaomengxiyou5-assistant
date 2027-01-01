"""Scoped log clearing: preserve other saves, task history, and plan."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lanyue.service import Workbench, ConflictError
from lanyue.storage import Storage

A = "0123456789abcdef:0"
B = "0123456789abcdef:1"


class ScopedLogTests(unittest.TestCase):
    def test_current_scope_only_and_persisted(self):
        with tempfile.TemporaryDirectory() as temp:
            bench = Workbench(temp)
            bench.storage.switch_scope(A)
            for scope, rid in [(A, "a"), (B, "b")]:
                bench.storage.save_run({"id": rid, "routine_scope": scope, "status": "completed"})
                bench.storage.append_log("info", rid, rid)
            bench.storage.append_log("info", "service", None)
            bench.farm._state = {"id": "farm-a", "scope": A, "status": "done", "lines": ["receipt"], "summary": "completed"}
            before = bench.storage.snapshot()
            with patch.object(bench, "bootstrap", return_value={"cleared": True}):
                with self.assertRaises(ConflictError):
                    bench.clear_scope_logs(B)
                self.assertEqual(bench.storage.snapshot()["logs"], before["logs"])
                with patch.object(bench, "_account_idle_locked", side_effect=ConflictError("busy")):
                    with self.assertRaises(ConflictError):
                        bench.clear_scope_logs(A)
                self.assertEqual(bench.storage.snapshot()["logs"], before["logs"])
                self.assertEqual(bench.clear_scope_logs(A), {"cleared": True})
            after = Storage(temp).snapshot()
            self.assertEqual([x["message"] for x in after["logs"]], ["b", "service"])
            self.assertEqual(after["runs"], before["runs"])
            self.assertEqual(after["plan"], before["plan"])
            self.assertTrue(bench.farm.snapshot()["logs_cleared"])
            self.assertEqual(bench.farm.snapshot()["lines"], ["receipt"])
            bench.storage.append_log("info", "new", "a")
            self.assertEqual(Storage(temp).snapshot()["logs"][-1]["message"], "new")

    def test_both_server_routes_connect_to_scoped_clear(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("lanyue/server.py", "android/overlay/lanyue/server.py"):
            source = (root / name).read_text(encoding="utf-8")
            self.assertIn('if path == "/api/logs/clear":', source)
            self.assertIn('self.server.workbench.clear_scope_logs(body.get("scope"))', source)

    def test_other_farm_not_cleared(self):
        with tempfile.TemporaryDirectory() as temp:
            bench = Workbench(temp)
            bench.storage.switch_scope(A)
            bench.farm._state = {"id": "farm-b", "scope": B, "status": "done", "lines": ["receipt"]}
            with patch.object(bench, "bootstrap", return_value={}):
                bench.clear_scope_logs(A)
            self.assertNotIn("logs_cleared", bench.farm.snapshot())


if __name__ == "__main__":
    unittest.main()
