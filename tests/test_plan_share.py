"""Portable daily plans: purely local, no game connections or real credentials."""
import base64
import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lanyue.plan_share import MAX_CODE, export_plan, import_plan
from lanyue.catalog import normalize_options
from lanyue.storage import Storage
from lanyue.service import ValidationError, ConflictError
from test_plan_scopes import WorkbenchScopeTests

ALLOWED={"RUN_ARENA","RUN_FUN_CARD_CAVE","RUN_FAIRY_REWARD","RUN_ELITE_FREE","RUN_FLUSHOU"}

def encode(payload):
    raw=json.dumps(payload,separators=(",",":"),sort_keys=True).encode()
    return "LANYUE1."+base64.urlsafe_b64encode(raw).decode().rstrip("=")+"."+hashlib.sha256(raw).hexdigest()[:16]

def decode(code):
    text=code.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(text+"="*((-len(text))%4)))

class CodecTests(unittest.TestCase):
    def test_portable_roundtrip_excludes_private_inputs(self):
        plan=["RUN_ARENA","RUN_FUN_CARD_CAVE","RUN_FAIRY_REWARD"]
        opts={
            "RUN_ARENA":{"rounds":"2","opponent":"lowest","battle_seconds":12,"round_seconds":18},
            "RUN_FUN_CARD_CAVE":{"mode":"specified","code":"PRIVATETARGET01","times":"2","wait":5},
            "RUN_FAIRY_REWARD":{"claim_first":True,"dispatch_scope":"all","reward_mode":"top",
                               "reward_tier_1":"PRIVATE-NAME","reward_fallback":True},
        }
        out=export_plan(plan,opts,ALLOWED)
        raw=decode(out["code"])
        self.assertEqual(set(raw),{"v","plan","options","review"})
        self.assertEqual(raw["plan"],["RUN_ARENA"])
        self.assertEqual(set(raw["review"]),{"RUN_FUN_CARD_CAVE","RUN_FAIRY_REWARD"})
        data=json.dumps(raw)
        self.assertNotIn("PRIVATE",data)
        self.assertNotIn("code",raw["options"]["RUN_FUN_CARD_CAVE"])
        self.assertEqual(raw["options"]["RUN_FUN_CARD_CAVE"]["mode"],"recommend")
        back=import_plan(out["code"],ALLOWED)
        self.assertEqual(back["task_options"]["RUN_ARENA"],opts["RUN_ARENA"])
        self.assertEqual(back["task_options"]["RUN_FUN_CARD_CAVE"]["times"],"2")

    def test_stage_number_list_normalized_and_imported(self):
        x=normalize_options("RUN_ELITE_FREE",{"stage":"30010","mode":"sweep","sweep_list":"30010：1，30020:2"})
        code=export_plan(["RUN_ELITE_FREE"],{"RUN_ELITE_FREE":x},ALLOWED)["code"]
        self.assertEqual(import_plan(code,ALLOWED)["task_options"]["RUN_ELITE_FREE"]["sweep_list"],"30010:1,30020:2")

    def test_invalid_text_and_unknown_identity_rejected(self):
        for options in [{"RUN_FUN_CARD_CAVE":{"mode":"specified","code":"secrets"}},
                        {"RUN_ARENA":{"account":"secret"}},
                        {"RUN_ARENA":{"opponent":"user-id"}}]:
            payload={"v":1,"plan":list(options),"options":options,"review":[]}
            with self.subTest(options=options),self.assertRaises(ValueError):
                import_plan(encode(payload),ALLOWED)
        with self.assertRaises(ValueError):
            import_plan(encode({"v":1,"plan":[],"options":{},"review":[],"uid":"987654321"}),ALLOWED)

    def test_invalid_checksum_oversize_duplicate_tasks_review(self):
        payload={"v":1,"plan":["RUN_ARENA"],"options":{},"review":[]}
        code=encode(payload)
        bad=code[:-1]+("0" if code[-1]!="0" else "1")
        for c in (bad,"X"* (MAX_CODE+1),"not a code",encode({**payload,"plan":["RUN_ARENA"]*2}),
                  encode({**payload,"review":["RUN_ARENA"]}),encode({**payload,"v":True})):
            with self.subTest(code=c[:30]),self.assertRaises(ValueError):
                import_plan(c,ALLOWED)
        with self.assertRaises(ValueError):
            import_plan(code,{"RUN_FLUSHOU"})

    def test_unsupported_free_text_does_not_leak(self):
        opts={"RUN_ARENA":{"rounds":"1","opponent":"lowest","battle_seconds":12,"round_seconds":18,
                          "unknown":"PRIVATE-NEW-FIELD"}}
        data=decode(export_plan(["RUN_ARENA"],opts,ALLOWED)["code"])
        self.assertNotIn("PRIVATE",json.dumps(data))

class StorageTests(unittest.TestCase):
    def test_import_unique_atomic_and_original_retained(self):
        with tempfile.TemporaryDirectory() as root:
            db=Storage(Path(root))
            db.switch_scope("a"*16+":0")
            db.replace_plan(["RUN_ARENA"])
            before=db.export_tabs("default")
            incoming={"plan":["RUN_FLUSHOU"],"task_options":{}}
            a=db.import_tabs("默认方案",incoming)
            self.assertNotEqual(a["id"],"default")
            self.assertEqual(a["name"],"默认方案（2）")
            b=db.import_tabs("默认方案",incoming)
            self.assertEqual(b["name"],"默认方案（3）")
            self.assertEqual(db.export_tabs("default"),before)
            db.edit_tabs("switch","default","")
            self.assertEqual(db.snapshot()["plan"],["RUN_ARENA"])
            reopened=Storage(Path(root))
            self.assertEqual([x["name"] for x in reopened.plan_tabs(reopened.snapshot())["items"]],
                             ["默认方案","默认方案（2）","默认方案（3）"])

    def test_storage_write_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as root:
            db=Storage(Path(root));db.switch_scope("a"*16+":0")
            before=db.snapshot()
            with patch.object(db,"_write_locked",side_effect=OSError("fixture disk failure")):
                with self.assertRaises(OSError):
                    db.import_tabs("new",{"plan":["RUN_FLUSHOU"],"task_options":{}})
            self.assertEqual(db.snapshot(),before)

    def test_capacity_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            db=Storage(Path(root));db.switch_scope("a"*16+":0")
            for n in range(19):
                db.import_tabs("new",{"plan":[],"task_options":{}})
            before=db.snapshot()
            with self.assertRaises(ValueError):
                db.import_tabs("new",{"plan":[],"task_options":{}})
            self.assertEqual(db.snapshot(),before)

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.fixture=WorkbenchScopeTests();self.fixture.setUp()
        self.bench=self.fixture.bench
        self.bench.engine.validate=lambda *a,**k: {}
        self.addCleanup(self.fixture.tearDown)

    def test_export_import_holds_existing_plan(self):
        b=self.bench;before=b.bootstrap();src=before["plan_tabs"]["active"]
        b.storage.replace_plan(["RUN_FLUSHOU"])
        before=b.bootstrap()
        out=b.edit_plan_tabs({"action":"export","id":src,"revision":before["daily_revision"]})
        raw=decode(out["code"])
        self.assertNotIn("fixture-secret",json.dumps(raw))
        self.assertEqual(raw["plan"],["RUN_FLUSHOU"])
        after=b.edit_plan_tabs({"action":"import","code":out["code"],"name":"默认方案","revision":before["daily_revision"]})
        self.assertEqual(after["plan_import"]["name"],"默认方案（2）")
        self.assertEqual(len(after["plan_tabs"]["items"]),2)
        self.assertEqual(b.storage.export_tabs(src)["plan"],["RUN_FLUSHOU"])

    def test_invalid_and_stale_requests_leave_storage_unchanged(self):
        b=self.bench;before=b.bootstrap();snapshot=b.storage.snapshot()
        with self.assertRaises(ValidationError):
            b.edit_plan_tabs({"action":"import","code":"garbage","name":"","revision":before["daily_revision"]})
        with self.assertRaises(ConflictError):
            b.edit_plan_tabs({"action":"export","id":before["plan_tabs"]["active"],"revision":"stale"})
        self.assertEqual(b.storage.snapshot(),snapshot)
