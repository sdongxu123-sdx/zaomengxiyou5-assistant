"""Contract checks against bundled zm5-toolbox. Local configuration and temporary files only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lanyue.catalog import public_catalog
from lanyue.toolbox_bridge import favorites, lookup
from lanyue.updater import _modules, CORE_DIR


class ToolboxIntegrationTests(unittest.TestCase):
    def test_favorites_are_original_format_ordered_and_scoped(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            c = public_catalog()
            slot = "0123456789abcdef:1"
            def saved(key, on=True):
                return favorites(root, slot, c, {"key":key, "on":on})
            saved("RUN_VIP_GIFT")
            self.assertEqual(saved("RUN_FLUSHOU"), ["RUN_FLUSHOU","RUN_VIP_GIFT"])
            weekly = next(g["tasks"][0] for g in c["groups"] if g["id"]=="weekly")
            saved(weekly)
            self.assertEqual(favorites(root,slot[:-1]+"2",c),[])
            self.assertEqual(saved("RUN_FLUSHOU",False),["RUN_VIP_GIFT",weekly])
            folder = root/"favorites"/slot.replace(":","-")
            for name, key in [("daily","RUN_VIP_GIFT"),("weekly",weekly)]:
                self.assertEqual(json.loads((folder/f"my_{name}_favorites.json").read_text("utf8")),{"favorites":[key]})
            with self.assertRaises(ValueError):
                favorites(root,"../..",c)
            with self.assertRaises(ValueError):
                saved("missing")


    def test_toolbox_visible_favorite_batch_and_move(self):
        from lanyue.toolbox_bridge import favorite_batch, move_favorite
        from lanyue.catalog import TASKS
        with tempfile.TemporaryDirectory() as temp:
            root, slot, catalog = Path(temp), "0123456789abcdef:1", public_catalog()
            a, b, c = "RUN_FOREST", "RUN_VIP_GIFT", "RUN_FLUSHOU"
            for key in (a,b,c):
                saved = favorites(root,slot,catalog,{"key":key, "on":True})
            self.assertEqual(saved,[c,a,b])
            for x,y in ((c,a),(a,c),(a,a),(a,"RUN_SKY")):
                with self.assertRaises(ValueError):
                    move_favorite(root,slot,catalog,x,y,saved)
            ordered = move_favorite(root,slot,catalog,a,b,saved)
            self.assertEqual(ordered,[c,b,a])
            self.assertEqual(favorites(root,slot,catalog),ordered)
            with self.assertRaises(ValueError):
                move_favorite(root,slot,catalog,a,b,saved)
            body=dict(tab="routine",favorites=ordered,revision="fixture",confirmed=[b,a],windows={})
            def validate(patch, plan=saved, tasks=TASKS):
                return favorite_batch(root,slot,catalog,plan,tasks,{**body,**patch})
            self.assertEqual(validate({}),[b,a])
            self.assertEqual(validate(dict(confirmed=[a])),[a])
            for patch in [dict(tab="weekly"),dict(favorites=saved),dict(confirmed=[]),
                          dict(confirmed=[a,a]),dict(confirmed=[a,b]),dict(confirmed=["RUN_LIVENESS"]),
                          dict(confirmed=[True]),dict(task_keys=[a]),dict(routine_only=True)]:
                with self.assertRaises(ValueError):
                    validate(patch)
            with self.assertRaises(ValueError):
                validate({},[b])
            for change in [dict(paid=True),dict(group_id="growth-tasks"),dict(group_id="limited-events")]:
                with self.assertRaises(ValueError):
                    validate({},tasks={**TASKS,a:{**TASKS[a],**change}})
            self.assertEqual(favorites(root,slot,catalog),ordered)


    def test_wish_uses_toolbox_pool_filter_and_evaluation(self):
        version,_ = _modules()
        from engine.core import wish_pool_order as order, wish_pool_data as wishes
        folder = version.latest_config_folder(CORE_DIR)
        with patch.object(wishes,"visible_pools",wraps=wishes.visible_pools) as view, \
             patch.object(order,"evaluate",wraps=order.evaluate) as evaluate:
            for n in range(5):
                data = lookup("wish",str(n))
                self.assertEqual(data["version"],folder.name.removeprefix("cg_config_out_"))
                self.assertEqual(len(data["pools"]),4 if n else 2)
                for pool in data["pools"]:
                    for item in pool["entries"]:
                        self.assertIn(item["camp"],(0,n))
                        self.assertTrue(item["reward"]["name"])
                        self.assertTrue(item["base"]["name"])
                        self.assertIn(item["suggest"],(1,10))
            self.assertEqual(view.call_count,5)
            self.assertGreater(evaluate.call_count,0)
        with self.assertRaises(ValueError):
            lookup("wish","5")

    def test_fairy_dispatch_reads_actual_tasks_and_rewards(self):
        version,_ = _modules()
        from engine.core import fairy_data as fairy
        expected = fairy.load_tasks(str(version.latest_config_folder(CORE_DIR)))
        with patch.object(fairy,"load_rewards",wraps=fairy.load_rewards) as load:
            data = lookup("fairy","0")
            load.assert_called_once()
        self.assertTrue(data["tasks"])
        self.assertEqual([r["id"] for r in data["tasks"]],list(expected))
        self.assertTrue(any(row["rewards"] for row in data["tasks"]))

