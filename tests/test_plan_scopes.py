"""账号 × 存档共享日常方案：迁移、回读、执行身份隔离与切换联动。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from lanyue.accounts import AccountCenter
from lanyue.service import Workbench
from lanyue.storage import Storage


def _session(uid, slot=0):
    return {
        "uid": uid,
        "username": f"fixture-plan-{uid}",
        "record_index": slot,
        "cookies": {key: f"fixture-secret-{key}-{uid}" for key in ("USESSIONID", "Uauth", "Pauth", "Xauth")},
    }


class _Engine:
    def __init__(self, app_dir):
        self.app_dir = Path(app_dir)

    def status(self):
        raw = json.loads((self.app_dir / "account.local.json").read_text(encoding="utf-8"))
        slot = int(raw.get("record_index", 0))
        return {
            "id": "fixture", "ready": True, "issues": [],
            "account": {"label": f"fixture · 存档 {slot}", "slot": slot, "profiles": 2},
            "real_tasks": ["RUN_VIP_GIFT", "RUN_FLUSHOU", "RUN_FOREST", "RUN_LIVENESS"],
            "starter_plan": ["RUN_HALO", "RUN_VIP_GIFT", "RUN_FLUSHOU"],
            "read_only_tools": [], "controlled_actions": [],
        }


class StorageScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-scopes-")
        self.data = Path(self.tmp.name) / "data"
        self.a = "a" * 16 + ":0"
        self.b = "b" * 16 + ":3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_legacy_books_migrate_current_and_keep_all_old_copies(self):
        from lanyue.catalog import normalize_options
        self.data.mkdir()
        state=Storage._defaults()
        opt=normalize_options("RUN_FOREST",dict(mode="manual",stage="auto",manual_limit=6))
        state["scope_key"]=self.a
        state["plan"]=["RUN_FOREST"]
        state["task_options"]["RUN_FOREST"]=opt
        state["plan_books"]={
            self.a:{"active":"default","version":"old","items":[{"id":"default","name":"平日","event_skips":{"RUN_ACT_GM":"period"}},
                  {"id":"1"*32,"name":"周末","saved":{"plan":["RUN_VIP_GIFT"],"task_options":{}}}]},
            self.b:{"active":"default","version":"old","items":[{"id":"default","name":"默认方案"}]}}
        state["schemes"]={self.a:{"plan":["RUN_FOREST"],"task_options":{"RUN_FOREST":opt}},
                          self.b:{"plan":["RUN_FLUSHOU"],"task_options":{}}}
        (self.data/"state.json").write_text(json.dumps(state),encoding="utf8")
        db=Storage(self.data)
        before=db.snapshot()
        tabs=db.plan_tabs(before)
        self.assertEqual([x["name"] for x in tabs["items"]],["平日","周末","默认方案"])
        self.assertEqual(db.event_skips(before),{"RUN_ACT_GM":"period"})
        self.assertEqual(db.switch_scope(self.b),(True,True))
        after=db.snapshot()
        for k in ("plan","task_options","plan_books","schemes"):
            self.assertEqual(after[k],before[k],k)
        db.edit_tabs("switch","1"*32,"")
        self.assertEqual(db.snapshot()["plan"],["RUN_VIP_GIFT"])
        db.replace_plan(["RUN_FLUSHOU","RUN_VIP_GIFT"])
        db.switch_scope(self.a)
        reopened=Storage(self.data)
        self.assertEqual(reopened.snapshot()["plan"],["RUN_FLUSHOU","RUN_VIP_GIFT"])
        self.assertEqual(reopened.plan_tabs(reopened.snapshot())["active"],"1"*32)
        reopened.edit_tabs("switch","default","")
        self.assertEqual(reopened.snapshot()["task_options"]["RUN_FOREST"],opt)
        self.assertEqual(reopened.snapshot()["schemes"],before["schemes"])
        for key in (self.a,self.b):
            self.assertEqual(reopened.snapshot()["plan_books"][key],before["plan_books"][key])

    def test_whole_quota_modes_and_dungeon_numbers_preserve_custom_choices(self):
        from lanyue.catalog import default_options,DAILY_ALL_COUNTS,DAILY_COMPLETE_COUNTS
        self.data.mkdir()
        raw=Storage._defaults()
        raw.pop("quota_mode_version")
        raw["scope_key"]=self.a
        raw["plan"]=["RUN_ARENA","RUN_PET_ARENA","RUN_ACCEPT_DAILY_TASKS","RUN_PET_TOWER"]
        raw["task_options"]["RUN_ARENA"]["rounds"]="10"
        raw["task_options"]["RUN_ARENA"]["opponent"]="highest"
        raw["task_options"]["RUN_PET_ARENA"]["rounds"]="3"
        raw["task_options"]["RUN_PET_TOWER"]["rounds"]="1"
        (self.data/"state.json").write_text(json.dumps(raw),encoding="utf8")
        db=Storage(self.data)
        before=db.snapshot()
        self.assertEqual(before["plan"],raw["plan"])
        opts=before["task_options"]
        self.assertEqual(opts["RUN_ARENA"]["rounds"],"all")
        self.assertEqual(opts["RUN_PET_ARENA"]["rounds"],"3")
        self.assertEqual(opts["RUN_ARENA"]["opponent"],"highest")
        self.assertEqual(opts["RUN_ACCEPT_DAILY_TASKS"]["count"],"all")
        self.assertEqual(opts["RUN_PET_TOWER"]["times"],"all")
        for k,(field,_) in DAILY_ALL_COUNTS.items():
            if field in opts[k] and k not in DAILY_COMPLETE_COUNTS:self.assertNotEqual(opts[k][field],"all")
        db.switch_scope(self.b)
        self.assertEqual(db.snapshot()["task_options"],opts)
        db.set_task_options("RUN_ARENA",{"opponent":"highest","rounds":"7"})
        self.assertEqual(Storage(self.data).snapshot()["task_options"]["RUN_ARENA"]["rounds"],"7")
        db.set_task_options("RUN_ARENA",{"opponent":"highest","rounds":"10"})
        self.assertEqual(Storage(self.data).snapshot()["task_options"]["RUN_ARENA"]["rounds"],"10")

    def test_invalid_scope_cannot_change_plan(self):
        db=Storage(self.data)
        db.switch_scope(self.a)
        db.replace_plan(["RUN_VIP_GIFT"])
        before=db.snapshot()
        for bad in (None,"","../state","A"*16+":0","a"*15+":0","a"*16+":8",True):
            self.assertEqual(db.switch_scope(bad),(False,False))
            self.assertEqual(db.snapshot(),before)
        from unittest.mock import patch
        with patch.object(db,"_write_locked",side_effect=OSError("disk")):
            with self.assertRaises(OSError): db.switch_scope(self.b)
        self.assertEqual(db.snapshot(),before)



class WorkbenchScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-scoped-bench-")
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        folder = self.core / "accounts"
        folder.mkdir(parents=True)
        self.first = _session("1234567890123", 2)
        self.second = _session("9876543210987", 0)
        (folder / "first.json").write_text(json.dumps(self.first), encoding="utf-8")
        (folder / "second.json").write_text(json.dumps(self.second), encoding="utf-8")
        (self.core / "account.local.json").write_text(json.dumps(self.second), encoding="utf-8")
        self.old = os.environ.get("LANYUE_REAL_ONLY")
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.data = self.root / "data"
        self.bench = Workbench(self.data, engine=_Engine(self.core))
        self.center = AccountCenter(_Engine(self.core))

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LANYUE_REAL_ONLY", None)
        else:
            os.environ["LANYUE_REAL_ONLY"] = self.old
        self.tmp.cleanup()

    def test_studio_rechecks_event_before_start_and_blocks_stale_windows(self):
        from unittest.mock import patch
        from lanyue.service import ConflictError

        b = self.bench
        b.set_plan(["RUN_ACT_GM"])
        request = {"confirmed": ["RUN_ACT_GM"], "revision": b.bootstrap()["daily_revision"],
                   "windows": {"RUN_ACT_GM": {"state": "open", "id": "old"}}}
        for state in ("expired", "weekday_closed", "unknown", "future", "open"):
            with self.subTest(state=state), patch.object(b, "_event_windows",
                   return_value={"RUN_ACT_GM": {"state": state, "id": "new"}}), self.assertRaises(ConflictError):
                b.start_run(daily=request)
        self.assertEqual(b.bootstrap()["plan"], ["RUN_ACT_GM"])
        self.assertIsNone(b.bootstrap()["active_run"])

    def test_scoped_query_rejects_different_slot_and_allows_local_schedule(self):
        from unittest.mock import patch
        from lanyue.service import ConflictError
        b = self.bench
        definition = {"id":"main_stage_status", "label":"关卡", "available": True}
        with patch.object(b, "_engine_status", return_value={"ready":True,"read_only_tools":[definition]}):
            with self.assertRaises(ConflictError):
                b.start_query("main_stage_status", expected_scope="other:3")
        self.assertIsNone(b.bootstrap()["query"])
        definition.update(id="activity_calendar", local_only=True)
        with patch.object(b, "_engine_status", return_value={"ready":False,"read_only_tools":[definition]}), \
             patch.object(b.query_runner, "run", return_value={"summary":"ok","facts":[],"rows":[],"note":""}):
            b.start_query("activity_calendar", expected_scope="")
            for _ in range(100):
                if b._query_ctx is None:
                    break
                __import__("time").sleep(.01)
            self.assertEqual(b.bootstrap()["query"]["status"], "done")

    def test_edit_preserves_saved_plan_closed_event_and_user_order(self):
        from unittest.mock import patch
        from lanyue.engine import LegacyEngine
        from lanyue.catalog import normalize_options
        b=self.bench;b.engine.validate=lambda p,opts:LegacyEngine.validate(b.engine,p,opts)
        status=b.engine.status
        b.engine.status=lambda:{**status(),"real_tasks":["RUN_ARENA","RUN_FLUSHOU","RUN_ACT_GM","RUN_ACT_CHRISTMAS","RUN_VIP_GIFT"]}
        state=["RUN_ARENA","RUN_ACT_CHRISTMAS","RUN_FLUSHOU"]
        b.storage.replace_plan(state)
        windows={"RUN_ACT_GM":{"state":"open","id":"fixture","start":"s","end":"e"},
                 "RUN_ACT_CHRISTMAS":{"state":"expired","id":"closed"}}
        with patch.object(b,"_event_windows",return_value=windows):
            before=b.bootstrap()
            self.assertEqual(before["daily_plan"],["RUN_ARENA","RUN_FLUSHOU","RUN_ACT_GM"])
            def change(boot,plan,changes):
                return b.set_plan(plan,daily={"revision":boot["daily_revision"],"changes":changes,
                    "event_periods":boot["event_periods"],"preserve_saved_plan":True})
            a=change(before,before["daily_plan"],{"RUN_ARENA":normalize_options("RUN_ARENA",{"rounds":"1"})})
            self.assertEqual(a["plan"],state)
            self.assertEqual(a["daily_plan"],before["daily_plan"])
            self.assertEqual(a["task_options"]["RUN_ARENA"]["rounds"],"1")
            v=change(a,a["daily_plan"]+["RUN_VIP_GIFT"],{})
            self.assertEqual(v["plan"],state+["RUN_VIP_GIFT"])
            self.assertEqual(v["daily_plan"],["RUN_ARENA","RUN_FLUSHOU","RUN_VIP_GIFT","RUN_ACT_GM"])
            off=change(v,[k for k in v["daily_plan"] if k!="RUN_ACT_GM"],{})
            self.assertEqual(off["plan"],v["plan"])
            self.assertNotIn("RUN_ACT_GM",off["daily_plan"])
            on=change(off,off["daily_plan"]+["RUN_ACT_GM"],{})
            self.assertEqual(on["plan"],v["plan"]+["RUN_ACT_GM"])
            self.assertEqual(on["daily_plan"],off["daily_plan"]+["RUN_ACT_GM"])

    def test_daily_atomic_scope_and_confirmation(self):
        from unittest.mock import patch
        from lanyue.engine import LegacyEngine
        from lanyue.service import ConflictError, ValidationError

        b = self.bench
        b.engine.validate = lambda p, opts: LegacyEngine.validate(b.engine, p, opts)
        old = b.bootstrap()
        draft = {"revision": old["daily_revision"], "changes": {
            "RUN_FOREST": {"mode": "manual", "stage": "300101", "manual_limit": 4}}}
        with patch.object(b.storage, "_write_locked", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                b.set_plan(["RUN_FOREST"], daily=draft)
        self.assertEqual(b.bootstrap()["daily_revision"], old["daily_revision"])
        saved = b.set_plan(["RUN_FOREST"], daily=draft)
        self.assertEqual(saved["task_options"]["RUN_FOREST"]["stage"], "300101")
        self.assertEqual(saved["plan"], ["RUN_FOREST"])
        for bad in ({"stage":"300101"},dict(saved["task_options"]["RUN_FOREST"],manual_limit=5)):
            with self.assertRaises(ConflictError):
                b.start_run(daily={"revision":saved["daily_revision"],"confirmed":["RUN_FOREST"],
                                   "task_options":{"RUN_FOREST":bad}})
        with self.assertRaises(ConflictError):
            b.set_plan([], daily=draft)
        with self.assertRaises(ValidationError):
            b.start_run(daily={"revision": saved["daily_revision"], "confirmed": ["RUN_VIP_GIFT"]})
        with self.assertRaises(ValidationError):
            b.set_plan([], daily={"revision": saved["daily_revision"], "changes": {
                "RUN_FOREST": {"mode": "manual", "stage": "auto", "manual_limit": -5}}})
        self.assertEqual(b.bootstrap()["daily_revision"], saved["daily_revision"])
        first = next(row for row in self.center.public()["profiles"] if not row["active"])
        b.switch_account(first["id"])
        with self.assertRaises(ConflictError):
            b.start_run(daily={"revision": saved["daily_revision"], "confirmed": ["RUN_FOREST"]})

    def test_account_and_slot_share_all_plan_settings_but_not_execution_identity(self):
        b=self.bench
        boot=b.bootstrap()
        first=next(row for row in self.center.public()["profiles"] if not row["active"])
        second=self.center.active_scope().split(":")[0]
        b.set_plan(["RUN_VIP_GIFT","RUN_FOREST"])
        b.set_task_options("RUN_FOREST",{"mode":"manual","stage":"300101","manual_limit":4})
        state=b.bootstrap()
        new=b.edit_plan_tabs(dict(action="copy",id=state["plan_tabs"]["active"],name="共享方案",revision=state["daily_revision"]))
        before=b.bootstrap()
        for after in (b.switch_account(first["id"]),b.switch_account(second)):
            for k in ("plan","task_options","plan_tabs"):
                self.assertEqual(after[k],before[k],k)
        b.accounts.set_slot(3)
        after=b.bootstrap()
        self.assertEqual(after["routine_scope"]["slot"],3)
        self.assertNotEqual(after["daily_revision"],before["daily_revision"])
        for k in ("plan","task_options","plan_tabs"):
            self.assertEqual(after[k],before[k],k)
        b.set_plan(["RUN_FLUSHOU","RUN_FOREST"])
        b.accounts.set_slot(0)
        self.assertEqual(b.bootstrap()["plan"],["RUN_FLUSHOU","RUN_FOREST"])
        reopened=Workbench(self.data,engine=_Engine(self.core)).bootstrap()
        self.assertEqual(reopened["plan"],["RUN_FLUSHOU","RUN_FOREST"])
        self.assertEqual(reopened["plan_tabs"],before["plan_tabs"])
        self.assertEqual(reopened["task_options"],before["task_options"])
        self.assertNotIn("fixture-secret",json.dumps(reopened,ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
