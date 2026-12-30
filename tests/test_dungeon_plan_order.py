import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT/"engine/core", ROOT/".deps"):
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from lanyue.engine import LegacyEngine
from lanyue.catalog import normalize_options
from my_daily_execution import ordered_tasks

class DungeonPlanOrder(unittest.TestCase):
    def test_accept_tasks_before_selected_dungeons_even_if_selected_last(self):
        plan=["RUN_ELITE_FREE","RUN_ADVANCED_ELITE","RUN_FOREST","RUN_ACCEPT_DAILY_TASKS",
              "RUN_GROWTH_ACCEPTALL","RUN_WEEKEND_BUFF","RUN_FLUSHOU","RUN_LIVENESS","RUN_GROWTH_BUFF"]
        expected=["RUN_FLUSHOU","RUN_GROWTH_BUFF","RUN_WEEKEND_BUFF","RUN_GROWTH_ACCEPTALL","RUN_ACCEPT_DAILY_TASKS",
                  "RUN_ELITE_FREE","RUN_ADVANCED_ELITE","RUN_FOREST","RUN_LIVENESS"]
        e=object.__new__(LegacyEngine)
        self.assertEqual(e.execution_order(plan),expected)
        self.assertEqual(ordered_tasks(plan),expected)
        self.assertEqual(ordered_tasks(["RUN_ELITE_FREE"]),["RUN_ELITE_FREE"])
    def test_absolute_same_end_only_and_default_saved_options_migrate(self):
        e=object.__new__(LegacyEngine);key="RUN_ADVANCED_ELITE"
        values=normalize_options(key,{"stage":"30810","mode":"stone","times":"2"})
        self.assertEqual(values["end"],"same")
        cfg=e.validate([key],{key:values})
        self.assertEqual(cfg["ADVANCED_ELITE_MID"],30810)
        with self.assertRaises(ValueError):e.validate([key],{key:dict(values,end="30800")})
