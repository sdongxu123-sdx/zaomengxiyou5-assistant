"""Offline checks for globally shared named routines, revision checks and legacy data."""
import tempfile
import unittest
from unittest.mock import patch

from lanyue.storage import Storage
from lanyue.service import ConflictError, ValidationError


class TabTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Storage(self.tmp.name)
        self.a = "a"*16+":0"
        self.db.switch_scope(self.a)
        self.db.replace_plan(["RUN_FOREST"])
        self.db.set_task_options("RUN_FOREST", dict(mode="manual", stage="auto", manual_limit=6))

    def book(self):
        return self.db.plan_tabs(self.db.snapshot())

    def test_copy_and_reload(self):
        s = self.db
        s.edit_tabs("copy","default","周末")
        k = self.book()["active"]
        self.assertEqual(s.snapshot()["task_options"]["RUN_FOREST"]["manual_limit"],6)
        s.replace_plan([])
        s.set_task_options("RUN_FOREST", dict(mode="manual", stage="auto", manual_limit=4))
        s.edit_tabs("rename","default","平日")
        self.assertEqual(self.book()["active"], k)
        for other in ("b"*16+":0","a"*16+":2"):
            s.switch_scope(other)
            self.assertEqual(len(self.book()["items"]),2)
            self.assertEqual(self.book()["active"],k)
            self.assertEqual(s.snapshot()["task_options"]["RUN_FOREST"]["manual_limit"],4)
            s.switch_scope(self.a)
            self.assertEqual(self.book()["active"],k)
        self.db = s = Storage(self.tmp.name)
        self.assertEqual(self.book()["active"],k)
        self.assertEqual(self.book()["items"][0]["name"],"平日")
        s.edit_tabs("switch","default","")
        self.assertEqual(s.snapshot()["plan"],["RUN_FOREST"])
        self.assertEqual(s.snapshot()["task_options"]["RUN_FOREST"]["manual_limit"],6)
        s.edit_tabs("switch",k,"")
        self.assertEqual(s.snapshot()["plan"],[])
        self.assertEqual(s.snapshot()["task_options"]["RUN_FOREST"]["manual_limit"],4)
        s.edit_tabs("delete",k,"")
        self.assertEqual(self.book()["active"],"default")
        self.assertEqual(s.snapshot()["plan"],["RUN_FOREST"])

    def test_blank_and_names(self):
        s = self.db
        for op,key,name in (("create","default"," "),("copy","default","默认方案"),
                            ("rename","default","x"*21),("switch","missing",""),("delete","default","")):
            with self.assertRaises(ValueError):
                s.edit_tabs(op,key,name)
        s.edit_tabs("create","default","空")
        self.assertEqual(s.snapshot()["plan"],[])
        k = self.book()["active"]
        s.edit_tabs("delete","default","")
        self.assertEqual(self.book()["active"],k)

    def test_atomic(self):
        initial = self.db.snapshot()
        with patch.object(self.db,"_write_locked",side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.db.edit_tabs("create","default","周末")
        self.assertEqual(self.db.snapshot(),initial)

    def test_stale_and_expired(self):
        try:
            from .test_plan_scopes import WorkbenchScopeTests
        except ImportError:
            from test_plan_scopes import WorkbenchScopeTests
        c = WorkbenchScopeTests()
        c.setUp()
        self.addCleanup(c.tearDown)
        b = c.bench
        b.bootstrap()
        b.storage.replace_plan(["RUN_WHITE_DRAGON","RUN_FLUSHOU","RUN_LANDING_NEW"])
        boot = b.bootstrap()
        self.assertEqual(boot["plan"],["RUN_FLUSHOU"])
        with self.assertRaises(ValidationError):
            b.set_plan(["RUN_WHITE_DRAGON"])
        edit = dict(action="create",id="default",name="周末",revision=boot["daily_revision"])
        new = b.edit_plan_tabs(edit)
        self.assertEqual(new["plan"],[])
        with self.assertRaises(ConflictError):
            b.edit_plan_tabs(edit)
        with self.assertRaises(ConflictError):
            b.set_plan([],daily=dict(revision=edit["revision"],changes={}))
        for key,confirmed,flag in (("RUN_FLUSHOU",[],True),("RUN_FLUSHOU",["RUN_FLUSHOU"],False),
                                   ("RUN_LANDING_NEW",["RUN_LANDING_NEW"],True)):
            with self.assertRaises(ValidationError):
                b.start_run([key],daily=dict(confirmed=confirmed,standalone=flag,revision=new["daily_revision"]))

