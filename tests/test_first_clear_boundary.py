# -*- coding: utf-8 -*-
"""首通边界：记录状态分类与“禁止预设胜利冒充首通”的离线回归。"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests", ROOT / "engine" / "core"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.farm import MainFarmRunner  # noqa: E402
from lanyue.service import ValidationError  # noqa: E402
from lanyue_first_clear import (  # noqa: E402
    ensure_win_settlement_allowed, stage_state, win_settlement_allowed,
)
import lanyue_main_stage_status as status  # noqa: E402
from test_main_farm import (  # noqa: E402
    _FakeProcess, _ProgressProbe, _Workbench, progress_snapshot,
)


class RecordStateTests(unittest.TestCase):
    def test_missing_zero_cleared_and_invalid_are_distinct(self):
        dungeon = {
            "1": {"passNum": 3},
            "2": {},
            "3": {"passNum": "2"},
            "4": {"passNum": 0},
            "5": {"passNum": -1},
            "6": {"passNum": True},
            "7": {"passNum": "abc"},
            "8": None,
            "9": [],
        }
        expected = {
            1: "cleared", 2: "zero", 3: "cleared", 4: "zero",
            5: "invalid", 6: "invalid", 7: "invalid", 8: "missing",
            9: "invalid", 10: "missing",
        }
        self.assertEqual({mid: stage_state(dungeon, mid) for mid in expected}, expected)
        self.assertEqual(stage_state(None, 1), "invalid")
        self.assertEqual(stage_state([], 1), "invalid")

    def test_win_settlement_only_for_already_cleared_stage(self):
        self.assertTrue(win_settlement_allowed("cleared"))
        for state in ("missing", "zero", "invalid", "unknown"):
            with self.subTest(state=state):
                self.assertFalse(win_settlement_allowed(state))
                with self.assertRaisesRegex(ValueError, "不能用预设胜利结算"):
                    ensure_win_settlement_allowed("increase", state, 1)
                self.assertTrue(ensure_win_settlement_allowed("keep", state, 1))
        self.assertTrue(ensure_win_settlement_allowed("increase", "cleared", 1))


class AdapterStateTests(unittest.TestCase):
    def test_main_stage_states_preserve_record_distinction(self):
        info = {"dungeon": {
            "1": {"passNum": 3}, "2": {}, "3": {"passNum": "2"},
            "4": {"passNum": -1}, "5": None, "6": {"passNum": True},
        }}
        states = status.main_record_states(info, mids=[1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(states, {
            "1": "cleared", "2": "zero", "3": "cleared",
            "4": "invalid", "5": "missing", "6": "invalid", "7": "missing",
        })

    def test_first_group_states_align_with_group_rows(self):
        info = {"dungeon": {"30010": {"passNum": 1}, "30020": {}, "40010": {"passNum": 2}}}
        groups, flags = status._first_group_rows(info)
        self.assertTrue(groups)
        by_label = {label: items for label, items in groups}
        state_by_label = {label: values for label, values in flags}
        self.assertEqual(set(by_label), set(state_by_label))
        for label, items in by_label.items():
            self.assertEqual(len(items), len(state_by_label[label]))
            self.assertTrue(all(value in ("missing", "zero", "cleared", "invalid")
                                for value in state_by_label[label]))
        self.assertEqual(state_by_label["精英"][0], "cleared")
        self.assertEqual(state_by_label["精英"][1], "zero")
        self.assertEqual(state_by_label["噩梦"][0], "cleared")


class FarmPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = ROOT / "engine" / "core"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wb = _Workbench(Path(self.tmp.name), self.core)
        self.wb.farm = MainFarmRunner(self.wb)
        self.runner = self.wb.farm
        _FakeProcess.commands = []
        _FakeProcess.scenario = "done"
        patcher = patch("lanyue.farm.subprocess.Popen", _FakeProcess)
        patcher.start()
        self.addCleanup(patcher.stop)

    def payload(self, **changes):
        value = {"confirm": True, "mid": 1, "times": 2, "progress": "keep", "loot": "small",
                 "base_seconds": 0.1, "boss_seconds": 0.2, "round_seconds": 0.3, "allow_supplies": False}
        value.update(changes)
        return value

    def settle(self):
        deadline = time.time() + 3
        while time.time() < deadline:
            snap = self.runner.snapshot()
            if snap["status"] != "running":
                return snap
            time.sleep(0.01)
        self.fail("fake farm process did not settle")

    def test_increase_on_unrecorded_stage_is_blocked_before_any_process(self):
        for passed in ((), (2,)):
            with self.subTest(passed=passed):
                probe = _ProgressProbe({"structured": progress_snapshot(passed=passed)})
                self.wb.query_runner = probe
                mid = 1 if not passed else 3
                with self.assertRaisesRegex(ValidationError, "尚无通关记录.*未创建副本"):
                    self.wb.farm.start(self.payload(mid=mid, progress="increase", times=2))
                self.assertEqual([], _FakeProcess.commands)
                self.assertFalse(self.runner.active)
                self.assertFalse(any("准备执行" in entry[1] for entry in self.wb.storage.logs))

    def test_increase_on_recorded_stage_still_runs(self):
        self.wb.query_runner = _ProgressProbe({"structured": progress_snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(mid=1, progress="increase", times=2))
        state = self.settle()
        self.assertEqual(("done", 2, 2), (state["status"], state["completed"], state["total"]))
        self.assertEqual(1, len(_FakeProcess.commands))

    def test_keep_on_unrecorded_stage_is_not_treated_as_a_clear(self):
        self.wb.query_runner = _ProgressProbe({"structured": progress_snapshot(passed=())})
        self.wb.farm.start(self.payload(mid=1, progress="keep", times=2))
        state = self.settle()
        self.assertEqual("done", state["status"])
        self.assertNotIn("--progress", " ".join(_FakeProcess.commands[0][:2]))
        self.assertEqual("keep", _FakeProcess.commands[0][_FakeProcess.commands[0].index("--progress") + 1])


if __name__ == "__main__":
    unittest.main()
