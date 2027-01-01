"""Exercise the generated module rather than checking that strings occur in it."""
import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lanyue.catalog import normalize_options
from lanyue.engine import LegacyEngine


class SavedRuntime(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.engine = LegacyEngine(Path(work.name))

    def emitted(self, key, incoming):
        options = {key:normalize_options(key, incoming)}
        cfg = self.engine.validate([key], options)
        self.engine._prepare_run("offline", [key], options, cfg)
        module = runpy.run_path(str(self.engine.root/"runs/offline/runtime/gui_config.py"))
        loaded = {k:v for k,v in module.items() if k.isupper()}
        self.assertEqual(loaded, cfg)
        self.assertNotIn("RECORD_INDEX", loaded)
        self.assertFalse(loaded["NIGHTMARE_CARD_PAID"])
        return loaded

    def test_elite_list_reaches_module(self):
        cfg = self.emitted("RUN_ELITE_FREE",dict(mode="sweep",sweep_list="30040:2,30010:1",sweep_budget=30))
        self.assertEqual(cfg["ELITE_SWEEP_ROWS"],[[30040,2],[30010,1]])
        self.assertEqual(cfg["ELITE_SWEEP_BUDGET"],30)
        self.assertEqual(cfg["ELITE_FREE_MODE"],"sweep")

    def test_no_cross_run_list(self):
        cfg = self.emitted("RUN_ELITE_FREE",dict(mode="manual",stage="30020",times="2"))
        self.assertEqual(cfg["ELITE_TARGET_MID"],30020)
        self.assertEqual(cfg["ELITE_FREE_TIMES"],2)
        self.assertEqual(cfg["ELITE_SWEEP_ROWS"],[])

    def test_defaults_and_other_modes(self):
        cfg = self.emitted("RUN_FOREST",dict(mode="sweep"))
        self.assertEqual(cfg["FOREST_MODE"],"sweep")
        self.assertFalse(cfg["FOREST_AUTO_CRYSTAL"])

    def test_forbid_slot_and_nonliteral(self):
        for key in ("RECORD_INDEX","lowercase","__builtins__","A.B"):
            with self.assertRaises(ValueError):
                self.engine._prepare_run("offline", [], {}, {key:1})
        with self.assertRaises((ValueError,SyntaxError)):
            self.engine._prepare_run("offline", [], {}, {"NOT_LITERAL":object()})


    def test_saved_list_is_shared_and_invalid_budget_preserves_previous(self):
        from unittest.mock import patch
        from lanyue.accounts import AccountCenter
        from lanyue.service import Workbench, ValidationError
        key="RUN_ELITE_FREE"
        policy=dict(mode="sweep",sweep_list="30040:2,30010:1",sweep_budget=30)
        self.engine.status=lambda:dict(ready=True, real_tasks=[key],starter_plan=[key])
        with patch.object(AccountCenter,"active_scope",return_value="aaaaaaaaaaaaaaaa:0") as active:
            def reopen():
                b=Workbench(self.engine.root.parent,engine=self.engine)
                b.real_only=True
                return b
            bench=reopen()
            bench.set_task_options(key,policy)
            for wrong in ({"sweep_budget":10}, {"sweep_list":"30010:1,30010:2"}):
                with self.assertRaises(ValidationError):
                    bench.set_task_options(key,{**policy, **wrong})
            for scope in ["aaaaaaaaaaaaaaaa:1","bbbbbbbbbbbbbbbb:0"]:
                active.return_value=scope
                loaded=reopen().bootstrap()["clear_execution"]["options"]
                self.assertEqual(loaded["sweep_list"],policy["sweep_list"])
                self.assertEqual(loaded["sweep_budget"],30)
            active.return_value="aaaaaaaaaaaaaaaa:0"
            loaded=reopen().bootstrap()["clear_execution"]["options"]
            self.assertEqual(loaded["sweep_list"],policy["sweep_list"])
            self.assertEqual(loaded["sweep_budget"],30)

    def test_selections_survive_task_reset(self):
        import types
        from my_daily_policy import configure
        cases=[
            ("RUN_PET_COLLECT", {"position":"2"}, {"PET_COLLECT_POSITION":"2", "PET_COLLECT_MODE":"claim"}),
            ("RUN_PET_COLLECT", {"position":"3","mode":"renew"}, {"PET_COLLECT_POSITION":"3", "PET_COLLECT_MODE":"renew"}),
            ("RUN_FAIRY_FEED", {"scope":"main","count":"1"}, {"FAIRY_FEED_SCOPE":"main","FAIRY_FEED_COUNT":"1"}),
            ("RUN_FAIRY_REWARD", {"claim_first":False}, {"FAIRY_DISPATCH_CLAIM_FIRST":False})]
        for key,opts,expected in cases:
            cfg=self.emitted(key,opts)
            module=types.SimpleNamespace(_gc=types.SimpleNamespace(_settings=cfg))
            allowed = [(k,k,[],False) for k in (key,'RUN_STOVE')]
            for k in [key,'RUN_STOVE',key]:
                configure(module,[k],allowed)
                if k==key:
                    for name,value in expected.items():
                        self.assertEqual(getattr(module,name),value)
                else:
                    self.assertEqual(module.PET_COLLECT_POSITION,'all')
                    self.assertEqual(module.PET_COLLECT_MODE,'claim')
                    self.assertEqual(module.FAIRY_FEED_COUNT,'all')

    def test_no_silent_fallback(self):
        import types
        from my_daily_policy import configure
        for key in ["RUN_PET_COLLECT","RUN_FAIRY_FEED","RUN_FAIRY_REWARD","RUN_TIME_ENERGY"]:
            module=types.SimpleNamespace(_gc=types.SimpleNamespace(_settings={"TIME_ENERGY_ACTION":"exchange"}))
            with self.assertRaises(ValueError):
                configure(module,[key],[(key,key,[],False)])

    def test_auto_exchange_stays_off_before_command(self):
        key = "RUN_TIME_ENERGY"
        opts = {key: {"action":"exchange","target":"3","count":"1"}}
        with self.assertRaises(ValueError):
            self.engine._prepare_run("not-allowed", [key], opts, self.engine.validate([key],opts))
        self.assertFalse((self.engine.root/"runs/not-allowed").exists())
