"""Pure PvP status adapter tests; no game connection or matchmaking."""
from __future__ import annotations

import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "engine" / "core" / "lanyue_pvp_status.py"
SPEC = importlib.util.spec_from_file_location("lanyue_pvp_status_helper_test", HELPER)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)


class PvpStatusAdapterTests(unittest.TestCase):
    def test_daily_task_missing_fields_are_not_filled_with_invented_activity(self):
        info = {"quest": [{"id": 990013, "status": 1, "progress": {}}], "pvpSeason": {"month": {}, "log": [], "reward": {}}}
        result = helper._pvp_section(info, 20)
        self.assertEqual((result["task_found"], result["task_status"], result["task_progress_reported"], result["task_progress"]), (True, 1, False, 0))
        self.assertIsNone(result["daily_earned"])
        self.assertIsNone(result["wins"]); self.assertIsNone(result["losses"]); self.assertIsNone(result["matches"]); self.assertIsNone(result["escape"])
        reported = helper._pvp_section({"quest": [{"id": "990013", "status": 1, "progress": {"0": 2}}],
                                        "pvpSeason": {"win": 3, "fail": 2, "pvpNum": [6], "escape": 1},
                                        "everyDaySetting": {"addPetPvpM": 7}}, 20)
        self.assertEqual((reported["task_progress_reported"], reported["task_progress"], reported["daily_earned"]), (True, 2, 7))
        self.assertEqual((reported["matches"], reported["wins"], reported["losses"], reported["escape"]), (6, 3, 2, 1))
        done = helper._pvp_section({"quest": [{"id": 990013, "status": 3, "progress": {}}]}, 20)
        self.assertEqual((done["task_status"], done["task_progress"], done["task_progress_reported"]), (3, 3, False))
        absent = helper._pvp_section({}, 20)
        self.assertEqual((absent["task_found"], absent["task_status"], absent["task_progress"]), (False, None, None))

    def test_pet_stats_use_builtin_grade_table_and_whitelist_counts(self):
        daily_limit, grades = helper._limits()
        self.assertEqual(daily_limit, 20)
        self.assertEqual(grades["1"], "青铜散仙3")
        reply = {"code": 200, "petPvp": {"2": {"level": 1, "score": 300, "win": 3, "fail": 6, "escape": 2,
                                                "log": ["PRIVATE_OPPONENT"], "name": "PRIVATE_PET"},
                                         "pet": {"btlPet": ["PRIVATE_ENTITY"]}},
                 "raw": "PVP_SECRET"}
        info = {"petBtlM": 140, "everyDaySetting": {"addPetPvpM": 7}}
        pet = helper._pet_section(reply, info, daily_limit, grades)
        self.assertEqual(pet, {"grade_name": "青铜散仙3", "level": 1, "score": 300, "wins": 3, "losses": 6, "escape": 2,
                               "daily_earned": 7, "daily_limit": 20, "coins": 140})
        for leak in ("PRIVATE_OPPONENT", "PRIVATE_PET", "PRIVATE_ENTITY", "PVP_SECRET"):
            self.assertNotIn(leak, str(pet))
        missing = helper._pet_section({"code": 200, "petPvp": {"pet": {}}}, {"petBtlM": None}, daily_limit, grades)
        self.assertIsNone(missing)
        for reply in (None, {}, {"code": 500}, {"code": 200, "error": "fail"}, {"code": 200, "petPvp": None}):
            self.assertIsNone(helper._pet_section(reply, {}, daily_limit, grades))
        odd = helper._pet_section({"code": 200, "petPvp": {"2": {"level": True, "score": -1, "win": "3", "fail": None, "escape": False}}}, {}, daily_limit, grades)
        self.assertEqual((odd["grade_name"], odd["level"], odd["score"], odd["wins"], odd["losses"], odd["escape"], odd["coins"]),
                         ("未识别段位", None, None, None, None, None, None))

    def test_only_fixed_pet_info_route_is_present_and_failures_are_silent(self):
        source = HELPER.read_text(encoding="utf-8")
        for forbidden in ("matchStart", "matchCancel", "changePlayerStatus", "loadingEnd", "endPveBattle", "endArenaBattle", "applyFor", "beginArenaBattle", "getReward"):
            self.assertNotIn(forbidden, source)
        self.assertEqual(helper.PET_INFO_ROUTE, "scene.petPvpHandler.getPetPVPInfo")
        self.assertEqual(helper.main(["--matches", "3"]), 2)
        with patch.object(helper, "payload", side_effect=RuntimeError("cookie=DO_NOT_PRINT")), redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(helper.main([]), 1)
        self.assertEqual(captured.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
