"""Offline product session tests: no real login/network."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine/core"))
from pypomelo import package, session_guard, login4399
from pypomelo.client import PomeloClient
from lanyue.service import Workbench, ConflictError
import test_plan_scopes as fixtures
from my_daily_execution import run_tasks


class PlaySessionTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"LANYUE_REAL_ONLY": "1", "LANYUE_PLAY_SESSION_ENABLED": "1"})
        self.env.start()
        self.fixture = fixtures.WorkbenchScopeTests()
        self.fixture.setUp()
        self.b = self.fixture.bench
        self.scope = self.b.accounts.active_scope()
        self.summary = {"active_slot": int(self.scope.rsplit(":", 1)[1]), "slots": [{"index": 0, "status": 1}]}
        self.snapshot = patch.object(self.b, "_role_snapshot_locked", return_value=self.summary)
        self.role_read = self.snapshot.start()
        self.boot = patch.object(self.b, "bootstrap", side_effect=lambda: {"play_session": self.b.play_session_status()})
        self.boot.start()

    def tearDown(self):
        self.snapshot.stop()
        self.boot.stop()
        self.fixture.tearDown()
        self.env.stop()

    def test_startup_saved_account_unloaded_until_explicit_load(self):
        before = self.b.storage.snapshot()
        self.assertEqual(self.b.play_session_status()["state"], "unloaded")
        with self.assertRaises(ConflictError):
            self.b.read_role_saves()
        with self.assertRaises(ConflictError):
            self.b.load_play_session("wrong")
        self.role_read.assert_not_called()
        reply = self.b.load_play_session(self.scope)
        self.role_read.assert_called_once()
        self.assertEqual(reply["workbench"]["play_session"]["state"], "loaded")
        session_guard.check()
        self.assertEqual(self.b.storage.snapshot()["plan"], before["plan"])
        self.assertEqual(self.b.accounts.active_scope(), self.scope)

    def test_server_kick_invalidates_active_token_and_stops_batch(self):
        self.b.load_play_session(self.scope)
        played = []
        def execute(key):
            played.append(key)
            PomeloClient()._handle_package(package.TYPE_KICK, b"")
            return {"status": "complete"}
        report = run_tasks(["RUN_FOREST","RUN_VIP_GIFT"], execute)
        self.assertEqual(len(played), 1)
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(len(report["unexecuted"]), 1)
        self.assertEqual(self.b.play_session_status()["state"], "invalid")
        self.assertFalse(self.b.play_session_status()["ready"])
        with self.assertRaises(ConflictError):
            self.b.require_play_session()
        with patch.object(login4399.urllib.request.OpenerDirector, "open") as opened:
            with self.assertRaises(session_guard.SessionInvalidated):
                login4399.fetch_game_token("123", "fixture", {})
            opened.assert_not_called()
        self.assertEqual(self.b.accounts.active_scope(), self.scope)

    def test_stale_generation_cannot_revoke_new_explicit_load(self):
        self.b.load_play_session(self.scope)
        old_token = os.environ[session_guard.TOKEN]
        self.b.load_play_session(self.scope)
        current = os.environ[session_guard.TOKEN]
        self.assertNotEqual(old_token, current)
        with patch.dict(os.environ, {session_guard.TOKEN: old_token}):
            session_guard.invalidate("kicked")
            with self.assertRaises(session_guard.SessionInvalidated):
                session_guard.check()
        session_guard.check()
        self.assertTrue(self.b.play_session_status()["ready"])

    def test_both_web_servers_offer_explicit_load_and_local_status(self):
        for path in ("lanyue/server.py", "android/overlay/lanyue/server.py"):
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn('if path == "/api/accounts/session/load":', source)
            self.assertIn('if path == "/api/accounts/session":', source)
        studio = (ROOT / "lanyue/static/studio.js").read_text(encoding="utf-8")
        self.assertIn("!pickLocked()&&refresh", studio)
        self.assertIn("data-qp-load", studio)
        self.assertIn("playReady(b)?'已载入':'待载入'", studio)
        self.assertIn("status.state===playSession(b).state", studio)
        mobile = (ROOT / "android/overlay/lanyue/static/mobile.js").read_text(encoding="utf-8")
        self.assertIn("dataset.playSession", mobile)


if __name__ == "__main__":
    unittest.main()
