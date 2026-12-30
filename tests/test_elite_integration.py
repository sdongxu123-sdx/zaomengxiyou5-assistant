"""Offline regression: no game connection, account fixture in a temporary directory."""
import unittest
import test_plan_scopes as scopes
import test_elite_free_task as elite
from lanyue.catalog import public_catalog, normalize_options, summarize_options, TASKS
from lanyue.engine import REAL_TASK_KEYS
from lanyue.service import ValidationError
from lanyue.toolbox_bridge import favorites

old="RUN_ELITE_STONE"
main="RUN_ELITE_FREE"


class EliteIntegration(unittest.TestCase):
    def test_auto_chooses_one_even_if_more_maps_are_available(self):
        for mode in ("sweep","manual","card"):
            with self.subTest(mode=mode):
                f=elite.FakeEliteFlow()
                f.info["dungeon"].update({"30020":{"passNum":2,"dailyCount":0},"30030":{"passNum":1,"dailyCount":1}})
                done,_=elite.run_elite(f,mid=0,times=2,mode=mode)
                self.assertEqual(done,1)
                self.assertEqual(f.info["dungeon"]["30020"]["dailyCount"],0)
                self.assertEqual(f.count("scene.copyHandler.turnCard"),int(mode=="card"))
                self.assertEqual(f.count("scene.copyHandler.sweep"),int(mode=="sweep"))

    def test_old_plan_is_not_promoted_to_new_action(self):
        case=scopes.WorkbenchScopeTests()
        case.setUp()
        self.addCleanup(case.tearDown)
        b=case.bench
        status=b.engine.status
        b.engine.status=lambda:{**status(),"real_tasks":list(REAL_TASK_KEYS)}
        b.bootstrap()
        b.storage.save_daily([old],{old:{"rounds":"4"}})
        boot=b.bootstrap()
        self.assertEqual(boot["plan"],[])
        self.assertNotIn(old,boot["task_options"])
        self.assertNotIn(old,boot["engine"]["real_tasks"])
        self.assertNotIn(old,[t["key"] for t in boot["catalog"]["tasks"]])
        self.assertIn(main,[t["key"] for t in boot["catalog"]["tasks"]])
        with self.assertRaises(ValidationError):
            b.start_run()
        with self.assertRaises(ValidationError):
            b.set_task_options(old,{"rounds":"1"})
        with self.assertRaises(ValidationError):
            b.set_plan([old])

    def test_favorite_and_existing_sweep_keep_original_mode(self):
        case=scopes.WorkbenchScopeTests()
        case.setUp()
        self.addCleanup(case.tearDown)
        b=case.bench
        status=b.engine.status
        b.engine.status=lambda:{**status(),"real_tasks":list(REAL_TASK_KEYS)}
        b.bootstrap()
        opts=normalize_options(main,dict(stage="30010",mode="sweep",times="2"))
        b.storage.save_daily([old,main],{main:opts,old:{"rounds":"3"}})
        scope=b.storage.current_scope()
        favorites(b.storage.root,scope,public_catalog(),dict(key=old,on=True))
        boot=b.bootstrap()
        self.assertEqual(boot["plan"],[main])
        self.assertEqual(boot["task_options"][main],opts)
        self.assertNotIn(old,boot["favorites"])
        self.assertEqual(boot["clear_execution"]["mode"],"sweep")
        self.assertNotIn(old,b.toggle_favorite(dict(revision=boot["daily_revision"],key=main,on=True))["favorites"])
        with self.assertRaises(ValidationError):
            b.toggle_favorite(dict(revision=boot["daily_revision"],key=old,on=True))

    def test_summary_never_overstates_real_per_stage_limit(self):
        v=normalize_options(main,dict(times="80"))
        desc=summarize_options(TASKS[main],v)
        self.assertNotIn("最多80轮",desc)
        self.assertIn("2",desc)
