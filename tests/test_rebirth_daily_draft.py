"""Regression: unconfigured Rebirth must not block an unrelated daily save."""
import unittest
from unittest.mock import patch
import test_plan_scopes
from lanyue.catalog import default_options, normalize_options
from lanyue.engine import LegacyEngine
from lanyue.plan_share import export_plan, import_plan
from lanyue.service import ValidationError


class RebirthDraftTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_plan_scopes.WorkbenchScopeTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.b=self.fixture.bench
        self.b.engine.validate=LegacyEngine(self.fixture.data).validate
        status=self.b.engine.status
        self.keys={"RUN_FLUSHOU","RUN_VIP_GIFT","RUN_REBIRTH_TRIAL"}
        self.b.engine.status=lambda:{**status(),"real_tasks":list(self.keys)}
        self.b.set_plan(["RUN_FLUSHOU"])
        self.windows={"RUN_REBIRTH_TRIAL":{"state":"open","id":"test-period","start":"s","end":"e"}}
        p=patch.object(self.b,"_event_windows",return_value=self.windows)
        p.start()
        self.addCleanup(p.stop)

    def save(self,boot,plan,changes):
        return self.b.set_plan(plan,daily={
            "revision":boot["daily_revision"],"changes":changes,
            "event_periods":boot["event_periods"],"preserve_saved_plan":True})

    def test_unconfigured_does_not_auto_select_or_block_unrelated_save(self):
        before=self.b.bootstrap()
        self.assertNotIn("RUN_REBIRTH_TRIAL",before["daily_plan"])
        after=self.save(before,before["daily_plan"]+["RUN_VIP_GIFT"],{})
        self.assertEqual(after["plan"],["RUN_FLUSHOU","RUN_VIP_GIFT"])
        self.assertEqual(after["task_options"]["RUN_REBIRTH_TRIAL"]["target_layer"],"")

    def test_partial_draft_saves_imports_and_becomes_available_when_configured(self):
        before=self.b.bootstrap()
        key="RUN_REBIRTH_TRIAL"
        draft=normalize_options(key,{"mode":"run_only","target_layer":"","wait":"15"})
        after=self.save(before,before["daily_plan"],{key:draft})
        self.assertEqual(after["task_options"][key],draft)
        self.assertNotIn(key,after["daily_plan"])
        with self.assertRaises(ValueError):
            self.b.engine.validate([key],{key:draft})
        with self.assertRaises(ValidationError):
            self.save(after,after["daily_plan"]+[key],{})
        incoming=export_plan(["RUN_FLUSHOU"],{key:draft},self.keys)
        received=self.b.edit_plan_tabs({"action":"import","code":incoming["code"],
            "name":"测试","revision":after["daily_revision"]})
        self.assertEqual(received["task_options"][key],draft)
        ready={**draft,"target_layer":"13"}
        configured=self.save(received,received["daily_plan"],{key:ready})
        self.assertIn(key,configured["daily_plan"])
        self.assertEqual(configured["task_options"][key]["target_layer"],"13")

    def test_custom_wait_persists_and_reaches_execution_config(self):
        key="RUN_REBIRTH_TRIAL"
        for legacy in ("10","15","20","30"):
            self.assertEqual(normalize_options(key,{"wait":legacy})["wait"],int(legacy))
        before=self.b.bootstrap()
        draft=normalize_options(key,{"mode":"run_only","target_layer":"13","wait":47})
        after=self.save(before,before["daily_plan"]+[key],{key:draft})
        self.assertEqual(after["task_options"][key]["wait"],47)
        self.assertEqual(self.b.engine.validate([key],{key:draft})["REBIRTH_TRIAL_WAIT"],47)
        packed=export_plan([key],{key:draft},self.keys)
        imported=import_plan(packed["code"],self.keys)
        self.assertIn(key,imported["plan"])
        self.assertEqual(normalize_options(key,{"wait":0})["wait"],0)
        self.assertEqual(self.b.engine.validate([key],{key:{**draft,"wait":0}})["REBIRTH_TRIAL_WAIT"],0)
        for invalid in (-1,175,True,10.5,"x",""):
            with self.subTest(wait=invalid),self.assertRaises(ValueError):
                normalize_options(key,{"wait":invalid})

    def test_claim_only_does_not_require_a_target(self):
        before=self.b.bootstrap()
        key="RUN_REBIRTH_TRIAL"
        draft=normalize_options(key,{"mode":"claim_only","target_layer":"","wait":"10"})
        after=self.save(before,before["daily_plan"],{key:draft})
        self.assertIn(key,after["daily_plan"])
        self.assertEqual(after["task_options"][key]["target_layer"],"")

    def test_legacy_selected_empty_target_reopens_as_review_only(self):
        key="RUN_REBIRTH_TRIAL"
        self.b.storage.replace_plan(["RUN_FLUSHOU",key])
        before=self.b.bootstrap()
        self.assertIn(key,before["plan"])
        self.assertNotIn(key,before["daily_plan"])
        after=self.save(before,before["daily_plan"]+["RUN_VIP_GIFT"],{})
        self.assertIn(key,after["plan"])
        packed=export_plan([key],{key:default_options(key)},self.keys)
        self.assertEqual(packed["review"],[key])
        self.assertEqual(import_plan(packed["code"],self.keys)["plan"],[])


if __name__=="__main__":
    unittest.main()
