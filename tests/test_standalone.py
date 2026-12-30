"""Standalone product guarantees: bundled engine and no rehearsal UI data."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lanyue import engine, updater  # noqa: E402
from lanyue.catalog import TASKS, public_catalog  # noqa: E402
from lanyue.service import ValidationError, Workbench  # noqa: E402
from lanyue.storage import Storage  # noqa: E402


class StubEngine:
    def __init__(self, allowed, ready=True):
        self.allowed = list(allowed)
        self.ready = ready

    def status(self):
        return {
            "id": "bundled-engine-stub", "ready": self.ready,
            "issues": [] if self.ready else ["offline fixture"],
            "real_tasks": self.allowed, "read_only_tools": [],
            "controlled_actions": [], "account": {"label": "fixture-account"},
        }


class StandaloneProductTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-standalone-")
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bundled_core_is_project_owned(self):
        project = Path(__file__).resolve().parents[1]
        self.assertEqual(engine.DEFAULT_APP_DIR, project / "engine" / "core")
        for name in ("teacher_trial.py", "game_version.py", "game_config_sync.py",
                     "old_login_reward.py", "pypomelo"):
            self.assertTrue((engine.DEFAULT_APP_DIR / name).exists(), name)
        # The old installation must not be a runtime dependency.
        self.assertNotIn("zm5-toolbox", str(engine.DEFAULT_APP_DIR))

    def test_offline_config_snapshot_is_available(self):
        state = updater.config_status()
        self.assertTrue(state["ready"], state)
        self.assertTrue(state["version"])
        self.assertGreater(state["tables"], 0)
        self.assertNotIn("C:\\", state["version"])

    def test_real_catalog_contains_only_engine_whitelist(self):
        allowed = ["RUN_VIP_GIFT", "RUN_FOREST", "RUN_MONTHCARD_REWARD"]
        catalog = public_catalog(allowed)
        self.assertTrue(catalog["real_only"])
        self.assertCountEqual([t["key"] for t in catalog["tasks"]], allowed)
        flat = [k for g in catalog["groups"] for k in g["tasks"]]
        self.assertEqual(set(flat), set(allowed))
        self.assertTrue(set(catalog["default_plan"]) <= set(allowed))
        self.assertTrue(set(catalog["original_default_plan"]) <= set(allowed))
        self.assertEqual(catalog["source_task_count"], 88)
        # Contract only: this does not claim those tasks are runnable on a real account.
        self.assertEqual(len(TASKS), 101)

    def test_real_only_bootstrap_drops_saved_unadapted_tasks(self):
        Storage(self.data).replace_plan(["RUN_VIP_GIFT", "RUN_WHITE_DRAGON", "RUN_FOREST"])
        allowed = ["RUN_VIP_GIFT", "RUN_FOREST"]
        with mock.patch.dict(os.environ, {"LANYUE_REAL_ONLY": "1"}):
            bench = Workbench(self.data, engine=StubEngine(allowed))
            boot = bench.bootstrap()
        self.assertTrue(boot["real_only"])
        self.assertEqual(boot["settings"]["mode"], "real")
        self.assertEqual(boot["plan"], allowed)
        self.assertEqual([t["key"] for t in boot["catalog"]["tasks"]], allowed)
        self.assertEqual(bench.storage.snapshot()["plan"], allowed)

    def test_real_only_rejects_rehearsal_mode(self):
        with mock.patch.dict(os.environ, {"LANYUE_REAL_ONLY": "1"}):
            bench = Workbench(self.data, engine=StubEngine(["RUN_VIP_GIFT"]))
            with self.assertRaisesRegex(ValidationError, "不提供本地演练"):
                bench.update_settings({"mode": "demo"})
            # Saving real settings remains available and cannot switch the product
            # into a local-rehearsal run.
            boot = bench.update_settings({"mode": "real"})
            self.assertTrue(boot["real_only"])
            self.assertEqual(boot["settings"]["mode"], "real")

    def test_real_only_blocks_all_actions_when_engine_not_ready(self):
        with mock.patch.dict(os.environ, {"LANYUE_REAL_ONLY": "1"}):
            bench = Workbench(self.data, engine=StubEngine(["RUN_VIP_GIFT"], ready=False))
            boot = bench.bootstrap()
        self.assertFalse(boot["engine"]["ready"])
        self.assertEqual([t["key"] for t in boot["catalog"]["tasks"]], ["RUN_VIP_GIFT"])


if __name__ == "__main__":
    unittest.main()
