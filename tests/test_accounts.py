"""本机多账号切换：离线、可回读、无凭据泄露、与运行中的真实任务互斥。"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lanyue.accounts import AccountCenter, AccountSwitchError
from lanyue.server import create_server
from lanyue.service import ConflictError, ValidationError, Workbench


def _session(uid, slot=0):
    return {
        "uid": uid,
        "username": f"fixture-user-{uid}",
        "record_index": slot,
        "cookies": {key: f"fixture-only-{key}-{uid}" for key in ("USESSIONID", "Uauth", "Pauth", "Xauth")},
    }


class FixtureEngine:
    def __init__(self, app_dir):
        self.app_dir = Path(app_dir)
        self.ready = True

    def status(self):
        account = None
        try:
            raw = json.loads((self.app_dir / "account.local.json").read_text(encoding="utf-8"))
            uid = str(raw["uid"])
            account = {"label": f"{uid[:3]}••••{uid[-4:]} · 存档 {int(raw.get('record_index', 0)) + 1}", "slot": int(raw.get("record_index", 0)), "profiles": 2}
        except Exception:
            pass
        return {"id": "fixture-builtin", "ready": self.ready, "issues": [], "real_tasks": [], "read_only_tools": [], "controlled_actions": [], "account": account}


class AccountCenterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-account-center-")
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        self.saved = self.core / "accounts"
        self.saved.mkdir(parents=True)
        self.first = _session("1234567890123", 2)
        self.second = _session("9876543210987", 0)
        self.first_path = self.saved / "first.json"
        self.second_path = self.saved / "second.json"
        self.first_path.write_text(json.dumps(self.first), encoding="utf-8")
        self.second_path.write_text(json.dumps(self.second), encoding="utf-8")
        self.local = self.core / "account.local.json"
        self.local.write_text(json.dumps(self.second), encoding="utf-8")
        self.center = AccountCenter(FixtureEngine(self.core))

    def tearDown(self):
        self.tmp.cleanup()

    def test_public_view_is_masked_and_active_is_first(self):
        state = self.center.public()
        self.assertTrue(state["available"])
        self.assertEqual(state["count"], 2)
        self.assertTrue(state["profiles"][0]["active"])
        self.assertEqual(state["profiles"][0]["label"], "987••••0987 · 存档 1")
        self.assertFalse(state["profiles"][1]["active"])
        self.assertEqual(state["profiles"][1]["label"], "123••••0123 · 存档 3")
        public = json.dumps(state, ensure_ascii=False)
        for raw in (self.first, self.second):
            self.assertNotIn(str(raw["uid"]), public)
            self.assertNotIn(raw["username"], public)
            for value in raw["cookies"].values():
                self.assertNotIn(value, public)
        for item in state["profiles"]:
            self.assertEqual(set(item), {"id", "label", "slot", "active"})
            self.assertRegex(item["id"], r"^[0-9a-f]{16}$")
        self.assertNotIn("core", public)

    def test_switch_restores_saved_session_and_keeps_source(self):
        target = next(item for item in self.center.public()["profiles"] if not item["active"])
        before = self.first_path.read_bytes()
        result = self.center.activate(target["id"])
        self.assertFalse(result["already_active"])
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")), self.first)
        self.assertEqual(self.first_path.read_bytes(), before)
        active = [item for item in self.center.public()["profiles"] if item["active"]]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["id"], target["id"])
        again = self.center.activate(target["id"])
        self.assertTrue(again["already_active"])
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")), self.first)

    def test_rejects_bad_ids_and_incomplete_saved_sessions(self):
        for bad in (None, "", "../account.local", "A" * 16, "0" * 16):
            with self.assertRaises(AccountSwitchError):
                self.center.activate(bad)
        broken = _session("5555555555555")
        del broken["cookies"]["Pauth"]
        (self.saved / "broken.json").write_text(json.dumps(broken), encoding="utf-8")
        state = self.center.public()
        self.assertEqual(state["count"], 2)
        self.assertNotIn("fixture-user-5555555555555", json.dumps(state, ensure_ascii=False))
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")), self.second)

    def test_encrypted_or_unreadable_current_session_never_offers_switch(self):
        (self.core / "account.enc").write_bytes(b"opaque")
        state = self.center.public()
        self.assertFalse(state["available"])
        self.assertEqual(state["profiles"], [])
        self.assertIn("加密", state["reason"])
        (self.core / "account.enc").unlink()
        self.local.write_text("{not json", encoding="utf-8")
        state = self.center.public()
        self.assertFalse(state["available"])
        self.assertEqual(state["profiles"], [])


class AccountWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-account-bench-")
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        folder = self.core / "accounts"
        folder.mkdir(parents=True)
        self.first = _session("1234567890123", 2)
        self.second = _session("9876543210987", 0)
        (folder / "first.json").write_text(json.dumps(self.first), encoding="utf-8")
        (folder / "second.json").write_text(json.dumps(self.second), encoding="utf-8")
        (self.core / "account.local.json").write_text(json.dumps(self.second), encoding="utf-8")
        self.engine = FixtureEngine(self.core)
        self.old = os.environ.get("LANYUE_REAL_ONLY")
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.bench = Workbench(self.root / "data", engine=self.engine)
        self.target = next(item for item in self.bench.bootstrap()["accounts"]["profiles"] if not item["active"])

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LANYUE_REAL_ONLY", None)
        else:
            os.environ["LANYUE_REAL_ONLY"] = self.old
        self.tmp.cleanup()

    def test_switch_updates_bootstrap_and_clears_other_account_views(self):
        self.bench._query_state = {"summary": "first account's previous result"}
        self.bench._action_state = {"summary": "first account's previous action"}
        self.bench.farm._state = {"status": "done", "summary": "first account's farm"}
        boot = self.bench.switch_account(self.target["id"])
        self.assertEqual(boot["engine"]["account"]["label"], "123••••0123 · 存档 3")
        self.assertEqual(boot["query"], None)
        self.assertEqual(boot["action"], None)
        self.assertEqual(boot["farm"]["status"], "idle")
        self.assertEqual(boot["farm"]["summary"], "")
        self.assertEqual(json.loads((self.core / "account.local.json").read_text(encoding="utf-8")), self.first)
        serial = json.dumps(boot, ensure_ascii=False)
        for raw in (self.first, self.second):
            self.assertNotIn(raw["username"], serial)
            for value in raw["cookies"].values():
                self.assertNotIn(value, serial)
        latest = boot["logs"][-1]["message"]
        self.assertIn("已切换到本机已保存存档", latest)
        self.assertNotIn("1234567890123", latest)
        # Switching to the already active session is an idempotent no-op.
        count = len(boot["logs"])
        again = self.bench.switch_account(self.target["id"])
        self.assertEqual(len(again["logs"]), count)

    def test_busy_work_blocks_switch_without_touching_active_session(self):
        def assert_still_second():
            self.assertEqual(json.loads((self.core / "account.local.json").read_text(encoding="utf-8")), self.second)

        self.bench._query_ctx = object()
        with self.assertRaisesRegex(ConflictError, "只读查询正在执行"):
            self.bench.switch_account(self.target["id"])
        assert_still_second()
        self.bench._query_ctx = None
        self.bench._action_ctx = object()
        with self.assertRaisesRegex(ConflictError, "受控操作"):
            self.bench.switch_account(self.target["id"])
        assert_still_second()
        self.bench._action_ctx = None
        with mock.patch.object(type(self.bench.farm), "active", new_callable=mock.PropertyMock, return_value=True):
            with self.assertRaisesRegex(ConflictError, "主线刷图"):
                self.bench.switch_account(self.target["id"])
        assert_still_second()

    def test_validation_and_http_boundary(self):
        with self.assertRaises(ValidationError):
            self.bench.switch_account("not-a-profile")
        server = create_server("127.0.0.1", 0, data_dir=self.root / "http-data", engine=self.engine)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            request = Request(base + "/api/accounts/switch", data=json.dumps({"id": self.target["id"]}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(request) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["version"], "1.1")
            self.assertEqual(payload["engine"]["account"]["label"], "123••••0123 · 存档 3")
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base + "/api/accounts/switch", data=b'{"id":"invalid"}', headers={"Content-Type": "application/json"}, method="POST"))
            self.assertEqual(caught.exception.code, 400)
            self.assertNotIn("fixture-only", caught.exception.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.bench.real_only = False
        with self.assertRaises(ValidationError):
            self.bench.switch_account(self.target["id"])


if __name__ == "__main__":
    unittest.main()
