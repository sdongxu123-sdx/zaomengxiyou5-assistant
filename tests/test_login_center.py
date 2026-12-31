"""Real sign-in center: sanitize Cookie input, validate before replacing, no credential echo."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lanyue.login_center import LoginError, parse_cookie_input, validate_cookie_session
from lanyue.server import create_server
from lanyue.service import ValidationError, Workbench


SECRET_UID = "1234567890123"
OTHER_UID = "9876543210987"
SECRET_MARKER = "fixture-top-secret-cookie-material"


def _header(uid=SECRET_UID, username="fixture%2Duser", extra=""):
    return (
        f"USESSIONID={SECRET_MARKER}-session; Uauth={SECRET_MARKER}-uauth; "
        f"Pauth={uid}|{username}|{SECRET_MARKER}-pauth; Xauth={SECRET_MARKER}-xauth{extra}"
    )


def _session(uid, slot=0):
    return {
        "uid": uid,
        "username": f"fixture-user-{uid}",
        "record_index": slot,
        "cookies": {key: f"fixture-existing-{key}-{uid}" for key in ("USESSIONID", "Uauth", "Pauth", "Xauth")},
    }


class FixtureEngine:
    def __init__(self, app_dir):
        self.app_dir = Path(app_dir)
        self.deps_dir = self.app_dir / ".deps"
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


class CookieInputTests(unittest.TestCase):
    def test_accepts_request_headers_and_builds_private_session(self):
        raw = "Cookie: " + _header(username="fixture%252Duser", extra="; extra-one=opaque-extra")
        parsed = parse_cookie_input("  " + raw + "  ", 3)
        self.assertEqual(parsed["uid"], SECRET_UID)
        self.assertEqual(parsed["username"], "fixture-user")
        self.assertEqual(parsed["record_index"], 3)
        self.assertEqual(parsed["cookies"]["Pauth"], f"{SECRET_UID}|fixture%252Duser|{SECRET_MARKER}-pauth")
        self.assertIn("extra-one", parsed["cookies"])
        again = parse_cookie_input(raw)
        self.assertEqual(again["record_index"], 0)
        self.assertNotIn("Cookie", parsed)
        self.assertNotIn("raw", parsed)
        with_blank_optional = parse_cookie_input(_header(extra="; Qnick=; home4399=1"))
        self.assertNotIn("Qnick", with_blank_optional["cookies"])
        self.assertEqual(with_blank_optional["cookies"]["home4399"], "1")

    def test_rejects_incomplete_malformed_duplicate_or_control_characters_without_echo(self):
        cases = [
            "",
            "   ",
            None,
            42,
            "USESSIONID=only-one",
            _header().replace("USESSIONID=", "USESSIONID=") + "; USESSIONID=again",
            _header() + "\nX-Injected: yes",
            _header().replace("Uauth=", "Uauth=; ignored="),
            _header() + "; broken-without-equals",
            _header() + "; =empty-name",
            _header().replace(f"{SECRET_UID}|fixture%2Duser|", "not-numeric|fixture%2Duser|"),
            _header().replace(f"Pauth={SECRET_UID}|fixture%2Duser|{SECRET_MARKER}-pauth", "Pauth=only-one-field"),
            _header(username=".."),
            _header(username="fixture%5Cbad"),
            "x=" + "a" * 17000,
        ]
        for index, raw in enumerate(cases):
            with self.subTest(index=index):
                with self.assertRaises(LoginError) as caught:
                    parse_cookie_input(raw)
                self.assertNotIn(SECRET_MARKER, str(caught.exception))
                self.assertNotIn("X-Injected", str(caught.exception))
        for bad_slot in (-1, 8, True, "0", 1.5, None):
            with self.assertRaises(LoginError):
                parse_cookie_input(_header(), bad_slot)


class RealSessionImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-cookie-login-")
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        folder = self.core / "accounts"
        folder.mkdir(parents=True)
        self.other = _session(OTHER_UID, 0)
        self.existing = _session(SECRET_UID, 1)
        (folder / "other.json").write_text(json.dumps(self.other), encoding="utf-8")
        (folder / "existing.json").write_text(json.dumps(self.existing), encoding="utf-8")
        self.local = self.core / "account.local.json"
        self.local.write_text(json.dumps(self.other), encoding="utf-8")
        self.engine = FixtureEngine(self.core)
        self.old = os.environ.get("LANYUE_REAL_ONLY")
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.bench = Workbench(self.root / "data", engine=self.engine)
        self.calls = []

        def validate(account):
            self.calls.append(dict(account))
            return account

        self.bench.login_center._validator = validate

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LANYUE_REAL_ONLY", None)
        else:
            os.environ["LANYUE_REAL_ONLY"] = self.old
        self.tmp.cleanup()

    def assert_other_active(self):
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")), self.other)

    def test_verified_cookie_becomes_active_and_old_session_is_preserved(self):
        self.bench._query_state = {"summary": "old account result"}
        self.bench._action_state = {"summary": "old account action"}
        self.bench.farm._state = {"status": "done", "summary": "old farm"}
        result = self.bench.import_cookie_session(_header(username="fixture%252Duser"), 2)
        login = result["login"]
        boot = result["workbench"]
        self.assertTrue(login["ok"])
        self.assertTrue(login["saved"])
        self.assertFalse(login["already_active"])
        self.assertEqual(login["profile"]["label"], "123••••0123 · 存档 3")
        self.assertTrue(login["profile"]["active"])
        self.assertEqual(len(self.calls), 1)
        saved = json.loads(self.local.read_text(encoding="utf-8"))
        self.assertEqual(saved["uid"], SECRET_UID)
        self.assertEqual(saved["record_index"], 2)
        self.assertEqual(saved["username"], "fixture-user")
        self.assertEqual(saved["cookies"]["Uauth"], f"{SECRET_MARKER}-uauth")
        self.assertEqual(boot["engine"]["account"]["label"], "123••••0123 · 存档 3")
        self.assertEqual(boot["accounts"]["count"], 2)
        self.assertIsNone(boot["query"])
        self.assertIsNone(boot["action"])
        self.assertEqual(boot["farm"]["status"], "idle")
        remaining = {json.loads(path.read_text(encoding="utf-8"))["uid"] for path in (self.core / "accounts").glob("*.json")}
        self.assertEqual(remaining, {SECRET_UID, OTHER_UID})
        serial = json.dumps(result, ensure_ascii=False)
        for forbidden in (SECRET_MARKER, SECRET_UID, "fixture%252Duser", "fixture-existing"):
            self.assertNotIn(forbidden, serial)
        self.assertIn("Cookie 会话校验通过并保存", boot["logs"][-1]["message"])
        self.assertNotIn(SECRET_MARKER, boot["logs"][-1]["message"])
        again = self.bench.import_cookie_session(_header(), 2)
        self.assertTrue(again["login"]["already_active"])
        self.assertEqual(len(self.calls), 2)

    def test_failed_validation_never_replaces_saved_session(self):
        before = self.local.read_bytes()

        def reject(account):
            raise LoginError("会话已过期，请重新登录。")

        self.bench.login_center._validator = reject
        with self.assertRaisesRegex(ValidationError, "会话已过期"):
            self.bench.import_cookie_session(_header(), 3)
        self.assertEqual(self.local.read_bytes(), before)
        self.assertEqual(len(self.calls), 0)

    def test_validation_returning_wrong_account_is_rejected(self):
        self.bench.login_center._validator = lambda account: {**account, "uid": OTHER_UID}
        before = self.local.read_bytes()
        with self.assertRaisesRegex(ValidationError, "账号信息不一致"):
            self.bench.import_cookie_session(_header(), 0)
        self.assertEqual(self.local.read_bytes(), before)

    def test_busy_query_blocks_network_validation(self):
        self.bench._query_ctx = object()
        try:
            with self.assertRaisesRegex(ValidationError, "只读查询正在执行"):
                self.bench.import_cookie_session(_header(), 0)
            self.assertEqual(len(self.calls), 0)
            self.assert_other_active()
        finally:
            self.bench._query_ctx = None

    def test_http_import_is_sanitised_and_guarded(self):
        server = create_server("127.0.0.1", 0, data_dir=self.root / "http-data", engine=self.engine)
        server.workbench.login_center._validator = self.bench.login_center._validator
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        headers = {"Content-Type": "application/json"}
        try:
            request = Request(base + "/api/accounts/cookie", data=json.dumps({"cookie": _header(), "slot": 2}).encode(), headers=headers, method="POST")
            with urlopen(request) as response:
                result = json.loads(response.read().decode("utf-8"))
            self.assertTrue(result["login"]["ok"])
            self.assertEqual(result["workbench"]["version"], "1.0")
            self.assertEqual(result["workbench"]["engine"]["account"]["label"], "123••••0123 · 存档 3")
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base + "/api/accounts/cookie", data=json.dumps({"cookie": "Pauth=SECRET-BAD|bad|SECRET-BAD"}).encode(), headers=headers, method="POST"))
            self.assertEqual(caught.exception.code, 400)
            body = caught.exception.read().decode("utf-8")
            self.assertNotIn("SECRET-BAD", body)
            self.assertNotIn(SECRET_MARKER, json.dumps(result, ensure_ascii=False))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.bench.real_only = False
        with self.assertRaisesRegex(ValidationError, "独立真实产品"):
            self.bench.import_cookie_session(_header(), 0)


class TokenExchangeBoundaryTests(unittest.TestCase):
    def _engine(self):
        return types.SimpleNamespace(app_dir=Path("fixture-app"), deps_dir=Path("fixture-deps"))

    def test_game_token_is_discarded_and_never_returned(self):
        calls = []
        fake = types.ModuleType("pypomelo.login4399")

        def exchange(uid, username, cookies):
            calls.append((uid, username, cookies))
            return "fixture-game-token|must-not-leave"

        fake.fetch_game_token = exchange
        with mock.patch.dict(sys.modules, {"pypomelo": types.ModuleType("pypomelo"), "pypomelo.login4399": fake}):
            result = validate_cookie_session(self._engine(), parse_cookie_input(_header()))
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["uid"], SECRET_UID)
        self.assertNotIn("fixture-game-token", json.dumps(result))
        self.assertEqual(set(result), {"uid", "username", "record_index", "cookies"})

    def test_exchange_errors_and_invalid_tokens_are_sanitised(self):
        for mode in ("raises", "invalid"):
            fake = types.ModuleType("pypomelo.login4399")

            def exchange(uid, username, cookies, mode=mode):
                if mode == "raises":
                    raise RuntimeError("SECRET-UPSTREAM-RESPONSE token=" + SECRET_MARKER)
                return "SECRET-INVALID-TOKEN"

            fake.fetch_game_token = exchange
            with self.subTest(mode=mode), mock.patch.dict(sys.modules, {"pypomelo": types.ModuleType("pypomelo"), "pypomelo.login4399": fake}):
                with self.assertRaises(LoginError) as caught:
                    validate_cookie_session(self._engine(), parse_cookie_input(_header()))
                self.assertNotIn("SECRET-", str(caught.exception))
                self.assertNotIn(SECRET_MARKER, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
