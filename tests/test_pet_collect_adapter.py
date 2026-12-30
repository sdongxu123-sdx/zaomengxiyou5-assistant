"""Pure adapter tests for pet collection classification; no game connection."""
from __future__ import annotations

import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "engine" / "core" / "lanyue_pet_collect_status.py"
SPEC = importlib.util.spec_from_file_location("lanyue_pet_collect_helper_test", HELPER)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)


class PetCollectAdapterTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"101003008": {"name": "金焰铁", "hours": [3, 6, 12]}}
        self.record = {"collectId": 101003008, "gear": 1, "reward": 0,
                       "finishTime": 2000, "outputCount": 4,
                       "pet": {"name": "炎龙", "level": 30, "entityId": "SECRET_ENTITY"},
                       "petEntityId": "SECOND_SECRET_ENTITY"}

    def classify(self, record, now=1999, has_field=True):
        return helper._slot(0, record, has_field, now, self.catalog)

    def test_running_and_due_use_only_the_supplied_server_time(self):
        running = self.classify(self.record)
        self.assertEqual(running["state"], "running")
        self.assertEqual(running["remain_ms"], 1)
        self.assertEqual((running["material"], running["gear_text"]), ("金焰铁", "6 小时"))
        self.assertEqual((running["pet_name"], running["pet_level"], running["output_count"]), ("炎龙", 30, 4))
        for now in (2000, 2001, 999999999):
            with self.subTest(server_time=now):
                due = self.classify(self.record, now)
                self.assertEqual((due["state"], due["remain_ms"]), ("claimable", 0))
        self.assertNotIn("SECRET_ENTITY", str(running))
        self.assertNotIn("SECOND_SECRET_ENTITY", str(running))

    def test_reward_marker_wins_without_inferring_eligibility_to_redo(self):
        for reward in (1, -1, "2"):
            with self.subTest(reward=reward):
                row = self.classify(dict(self.record, reward=reward), now=1)
                self.assertEqual((row["state"], row["remain_ms"]), ("claimed", None))
                self.assertNotIn("canReGo", row)
        missing = self.classify(dict(self.record, reward=None))
        self.assertEqual((missing["state"], missing["remain_ms"]), ("unknown", None))

    def test_missing_time_record_or_field_never_becomes_claimable_or_idle(self):
        self.assertEqual(self.classify(dict(self.record, finishTime=None))["state"], "unknown")
        self.assertEqual(self.classify(dict(self.record, finishTime="bad"))["state"], "unknown")
        self.assertEqual(self.classify(self.record, now=None)["state"], "unknown")
        self.assertEqual(self.classify(self.record, now=0)["state"], "running")
        # Zero is filtered by payload before the slot classifier; unknown timestamp is None.
        self.assertEqual(self.classify("not-a-record")["state"], "unknown")
        self.assertEqual(self.classify(None)["state"], "idle")
        for row in (self.classify(None), self.classify("not-a-record"), self.classify(self.record, has_field=False)):
            self.assertNotEqual(row["state"], "claimable")
        self.assertEqual(self.classify(self.record, has_field=False)["state"], "unknown")

    def test_unknown_config_and_odd_pet_shapes_are_displayed_without_guessing(self):
        row = self.classify(dict(self.record, collectId=999, gear=9,
                                 pet={"nickName": "备用显示名", "level": -2}), now=2000)
        self.assertEqual(row["state"], "claimable")
        self.assertEqual((row["material"], row["gear_text"]), ("未识别材料", "时长档位未知"))
        self.assertEqual((row["pet_name"], row["pet_level"]), ("备用显示名", None))
        no_name = self.classify(dict(self.record, pet={}, outputCount=-1, finishTime=True), now=2000)
        self.assertEqual((no_name["pet_name"], no_name["output_count"], no_name["state"]), ("", None, "unknown"))

    def test_bundled_table_has_material_names_and_duration_tabs(self):
        catalog = helper._catalog()
        self.assertTrue(catalog)
        self.assertTrue(all(row["name"] and row["hours"] for row in catalog.values()))
        self.assertEqual(catalog["101003008"]["name"], "金焰铁")
        self.assertEqual(catalog["101003008"]["hours"], [3, 6, 12])

    def test_arguments_are_rejected_before_connecting_and_errors_are_not_printed(self):
        self.assertEqual(helper.main(["--apply"]), 2)
        self.assertEqual(helper.main(["--reward"]), 2)
        with patch.object(helper, "payload", side_effect=RuntimeError("token=DO_NOT_PRINT")), redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(helper.main([]), 1)
        self.assertEqual(captured.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
