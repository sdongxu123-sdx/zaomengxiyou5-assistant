import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from lanyue.catalog import _read_limits, normalize_options
from lanyue.engine import LegacyEngine

class EventChoices(unittest.TestCase):
    def test_current_pair_and_invalid_pair(self):
        from lanyue import updater
        updater._modules()
        with TemporaryDirectory() as path:
            folder=Path(path)
            rows={str(i): dict(id=i,activityId=10,dailyCountMax=2,consume_type="coin",
                  consume_subType="ticket",consume_count=100) for i in (500107,500108)}
            helpers={k:dict(id=int(k),shareDailyDungeonId="500107;500108",dungeonTreasureShareId=-1) for k in rows}
            def read(stamp):
                (folder/"DungeonHelper.json").write_text(json.dumps(helpers))
                (folder/"Dungeon.json").write_text(json.dumps(rows))
                return _read_limits(folder,stamp)
            self.assertEqual(read(1)["RUN_ACT_DRAGON"],dict(free=2,prices=dict(normal=100,hard=100)))
            helpers["500108"]["shareDailyDungeonId"]="500107;500109"
            self.assertNotIn("RUN_ACT_DRAGON",read(4))
            helpers["500108"]["shareDailyDungeonId"]="500108;500107"
            rows["500108"]["dailyCountMax"]=1
            self.assertNotIn("RUN_ACT_DRAGON",read(2))
            rows["500108"].update(dailyCountMax=2,activityId=12)
            self.assertNotIn("RUN_ACT_DRAGON",read(3))

    def test_stop_after_current_receipt(self):
        import os
        from lanyue import updater
        updater._modules()
        from my_daily_execution import run_tasks
        with TemporaryDirectory() as tmp:
            flag=Path(tmp)/"stop.request"
            seen=[]
            def execute(key):
                self.assertTrue(flag.with_name("stop.ready").is_file())
                seen.append(key)
                flag.touch()
            with patch.dict(os.environ,LANYUE_STOP_FILE=str(flag)):
                report=run_tasks(["RUN_VIP_GIFT","RUN_DEVOTE"],execute)
            self.assertEqual(seen,["RUN_VIP_GIFT"])
            self.assertEqual(report["tasks"][0]["status"],"complete")
            self.assertEqual(report["unexecuted"],["RUN_DEVOTE"])
            self.assertEqual(report["status"],"stopped")

    def test_options(self):
        engine=object.__new__(LegacyEngine)
        key="RUN_REBIRTH_TRIAL"
        self.assertEqual(normalize_options(key,{"mode":"claim_only","wait":"20"}),{"mode":"claim_only","target_layer":""})
        cfg=engine.validate([key],{key:dict(mode="run_only",target_layer="5",wait="20")})
        self.assertEqual((cfg["REBIRTH_TRIAL_MODE"],cfg["REBIRTH_TRIAL_MAX_LAYER"],cfg["REBIRTH_TRIAL_WAIT"]),("run_only",5,20))
        with self.assertRaises(ValueError):
            engine.validate([key],{key:{"target_layer":"100"}})
        with self.assertRaises(ValueError):
            engine.validate([key],{key:{}})
        self.assertIsNone(engine.validate([key],{key:{"mode":"claim_only"}})["REBIRTH_TRIAL_MAX_LAYER"])
        k="RUN_THANKSGIVING_LOGIN"
        self.assertTrue(engine.validate([k],{k:{"mode":"preview"}})["LANDING_PREVIEW"])
