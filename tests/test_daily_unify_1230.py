import unittest
from lanyue.storage import Storage,RETIRED
from lanyue.catalog import normalize_options
from lanyue.engine import LegacyEngine

class DailyUnifyTests(unittest.TestCase):
    def test_only_requested_removed_and_existing_first_selection_migrates(self):
        for key in ("RUN_GROWTH_DUNGEON","RUN_GROWTH_MANHUANG","RUN_GROWTH_HALO","RUN_GROWTH_DAN","RUN_GROWTH_POINT","RUN_PET_PVE_FIRST"):
            self.assertIn(key,RETIRED)
        self.assertIn("RUN_GROWTH_CLAIM_ONLY",RETIRED)
        self.assertIn("RUN_TIME_ENERGY",RETIRED)
        from lanyue.service import Workbench
        from lanyue.catalog import TASKS
        # An old saved plan must not silently run the deleted entry.
        old_state={"plan":["RUN_FLUSHOU","RUN_GROWTH_CLAIM_ONLY","RUN_TIME_ENERGY","RUN_PET_COLLECT"],"task_options":{},"plan_books":{}}
        self.assertEqual(Workbench._daily_events(old_state,{},set(TASKS))[0],["RUN_FLUSHOU","RUN_PET_COLLECT"])
        old=Storage._clean_scheme({"plan":["RUN_FLUSHOU","RUN_PET_PVE_FIRST","RUN_PET_PVE_DAILY"],"task_options":{"RUN_PET_PVE_DAILY":{"mode":"sweep"}}})
        self.assertEqual(old["plan"],["RUN_FLUSHOU","RUN_PET_PVE_DAILY"])
        self.assertEqual(old["task_options"]["RUN_PET_PVE_DAILY"]["mode"],"first_then_sweep")
        first=Storage._clean_scheme({"plan":["RUN_PET_PVE_FIRST"]})
        self.assertEqual(first["plan"],["RUN_PET_PVE_DAILY"])
        self.assertEqual(first["task_options"]["RUN_PET_PVE_DAILY"]["mode"],"first")
    def test_six_stage_selection_and_first_mode_config(self):
        e=object.__new__(LegacyEngine);key="RUN_PET_PVE_DAILY"
        for mode in ("manual","sweep","first","first_then_manual","first_then_sweep"):
            for stage in ("auto",*(str(k) for k in range(2200101,2200107))):
                o=normalize_options(key,{"mode":mode,"stage":stage})
                config=e.validate([key],{key:o})
                self.assertEqual(config["PET_PVE_TARGET"],0 if stage=="auto" else int(stage))
                self.assertEqual(config["PET_PVE_MODE"],mode)
                if mode=="first":self.assertNotIn("times",o)
