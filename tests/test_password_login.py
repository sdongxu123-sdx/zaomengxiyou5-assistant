"""Direct 4399 account/password login: isolated transport only, no real credentials."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import types
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lanyue.login_center import LoginError
from lanyue.server import create_server
from lanyue.service import ConflictError, ValidationError, Workbench
from lanyue.slot_display import slot_label

UID = "9988776655443"
PASSWORD = "fixture-PASSWORD-must-not-echo-9182"
CAPTCHA = "AB12"
PNG = b"\x89PNG\r\n\x1a\n" + b"fixture-captcha-image-pixels" * 4


class FakeCookies(list):
    def add(self, values):
        for key, value in values.items():
            self.append(types.SimpleNamespace(name=key, value=value))


class FakeReply:
    def __init__(self, text="ok", status=200):
        self.text, self.status_code = text, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("fixture-http-error-" + PASSWORD)


class FakeSession:
    def __init__(self, owner):
        self.owner = owner
        self.headers = {}
        self.cookies = FakeCookies()
        self.closed = False
        self.posts = []

    def post(self, url, data=None, **kwargs):
        self.posts.append({"url": url, "data": dict(data), "kwargs": kwargs})
        self.owner.post_count += 1
        mode = self.owner.mode
        if mode == "network_error":
            raise RuntimeError("fixture-network-error-" + PASSWORD)
        if mode in ("success", "success_after_captcha") or (mode == "captcha_once" and len(self.posts) >= 2):
            self.cookies.clear()
            self.cookies.add({"USESSIONID": "fixture-session-value", "Uauth": "fixture-uauth-value",
                              "Pauth": f"{UID}|fixture%2Dhandle|fixture-pauth-value", "Xauth": "fixture-xauth-value", "Puser": "fixture-account"})
            return FakeReply("ok")
        if mode == "wrong_password":
            return FakeReply("账号或密码错误")
        if mode == "restricted":
            return FakeReply("请完成手机验证")
        if mode == "unknown":
            return FakeReply("fixture-unrecognised-response")
        return FakeReply("验证码错误")

    def close(self):
        self.closed = True


class FakePT:
    UA = "fixture-agent"
    LOGIN_URL = "https://fixture.invalid/login"
    def __init__(self, mode="success", need=False):
        self.mode, self.need = mode, need
        self.verify_calls = []
        self.downloads = []
        self.image_counter = 0
        self.post_count = 0

    def check_verify(self, username, session=None, **kwargs):
        self.verify_calls.append(username)
        if self.mode == "verify_error":
            return {"need": None, "message": "fixture failure " + PASSWORD}
        if self.need or self.mode == "captcha_once" or (self.mode == "captcha_required" and self.image_counter == 0):
            self.image_counter += 1
            return {"need": True, "session_id": "fixture-captcha-session", "img_url": "https://fixture.invalid/captcha"}
        return {"need": False, "status": "not_required"}

    def download_captcha_image(self, url, session=None):
        self.downloads.append(url)
        return PNG + bytes([self.image_counter])

    def encrypt_password(self, plain):
        assert plain == PASSWORD
        return "fixture-encrypted-password"

    def classify_login_error(self, text):
        if "验证码" in text:
            return "captcha_required", "sanitized"
        if "密码错误" in text:
            return "credentials_error", "sanitized"
        if "手机" in text:
            return "login_restricted", "sanitized"
        return "unknown_error", "sanitized"


class DirectLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-password-login-")
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        folder = self.core / "accounts"
        folder.mkdir(parents=True)
        self.old_session = {"uid": "1111222233334", "username": "fixture-existing", "record_index": 0,
                            "cookies": {key: "fixture-old-" + key for key in ("USESSIONID", "Uauth", "Pauth", "Xauth")}}
        self.local = self.core / "account.local.json"
        self.local.write_text(json.dumps(self.old_session), encoding="utf-8")
        (folder / "old.json").write_text(json.dumps(self.old_session), encoding="utf-8")
        self.old_real = os.environ.get("LANYUE_REAL_ONLY")
        os.environ["LANYUE_REAL_ONLY"] = "1"
        engine = types.SimpleNamespace(app_dir=self.core, deps_dir=self.root / ".deps", ready=True,
                                       status=lambda: {"id": "fixture-builtin", "ready": True, "issues": [], "real_tasks": [], "read_only_tools": [], "controlled_actions": [], "account": None})
        self.bench = Workbench(self.root / "data", engine=engine)
        self.pt = FakePT()
        self.sessions = []
        self.bench.login_center._ptlogin = lambda: self.pt
        def new_session(pt):
            session = FakeSession(self.pt)
            self.sessions.append(session)
            return session
        self.bench.login_center._new_session = new_session

    def tearDown(self):
        self.bench.login_center._drop_pending()
        if self.old_real is None:
            os.environ.pop("LANYUE_REAL_ONLY", None)
        else:
            os.environ["LANYUE_REAL_ONLY"] = self.old_real
        self.tmp.cleanup()

    def assert_saved_new(self, result, slot):
        self.assertTrue(result["login"]["ok"])
        self.assertTrue(result["login"]["saved"])
        # The protocol and persisted record_index stay zero-based; only the
        # player-facing label uses the 1..8 save-slot numbering.
        self.assertEqual(result["login"]["profile"]["label"], "998••••5443 · " + slot_label(slot))
        saved = json.loads(self.local.read_text(encoding="utf-8"))
        self.assertEqual(saved["uid"], UID)
        self.assertEqual(saved["username"], "fixture-account")
        self.assertEqual(saved["record_index"], slot)
        self.assertEqual(saved["cookies"]["Pauth"], f"{UID}|fixture%2Dhandle|fixture-pauth-value")
        # Never return/log the entered password, encrypted form, raw cookie or captcha answer.
        serial = json.dumps(result, ensure_ascii=False)
        for secret in (PASSWORD, "fixture-encrypted-password", "fixture-pauth-value", "fixture-captcha-session", CAPTCHA):
            self.assertNotIn(secret, serial)
        old = json.loads(next(path for path in (self.core / "accounts").glob("*.json") if path.read_text(encoding="utf-8").find("1111222233334") >= 0).read_text(encoding="utf-8"))
        self.assertEqual(old, self.old_session)

    def test_no_captcha_login_uses_same_session_and_installs(self):
        result = self.bench.start_password_login("  fixture-login  ", PASSWORD, 2)
        self.assert_saved_new(result, 2)
        self.assertEqual(len(self.sessions), 1)
        session = self.sessions[0]
        self.assertEqual(len(session.posts), 1)
        form = session.posts[0]["data"]
        self.assertEqual(form["username"], "fixture-login")
        self.assertEqual(form["password"], "fixture-encrypted-password")
        self.assertEqual(form["inputCaptcha"] if "inputCaptcha" in form else "", "")
        self.assertTrue(session.closed)
        self.assertFalse(self.bench.login_center.busy)

    def test_captcha_roundtrip_same_session_wrong_then_success(self):
        self.pt.mode = "captcha_once"
        self.pt.need = True
        start = self.bench.start_password_login("fixture-login", PASSWORD, 3)
        self.assertFalse(start["ok"])
        self.assertEqual(start["status"], "captcha_required")
        challenge = start["challenge"]
        self.assertTrue(self.bench.login_center.busy)
        image, kind = self.bench.password_captcha_image(challenge)
        self.assertEqual(kind, "image/png")
        self.assertTrue(image.startswith(PNG))
        self.assertEqual(len(self.sessions[0].posts), 0)
        with self.assertRaisesRegex(ValidationError, "验证码"):
            self.bench.password_captcha_image("wrong-challenge")
        with self.assertRaises(ConflictError):
            self.bench.start_query("main_stage_status")
        with self.assertRaises(ConflictError):
            self.bench.switch_account("0123456789abcdef")
        with self.assertRaisesRegex(ValidationError, "先完成或取消"):
            self.bench.import_cookie_session("Pauth=1|u|v; USESSIONID=a; Uauth=b; Xauth=c")
        wrong = self.bench.continue_password_login(challenge, "wrong-answer")
        self.assertEqual(wrong["status"], "captcha_required")
        self.assertEqual(wrong["challenge"], challenge)
        self.assertIn("更换图片", wrong["message"])
        self.assertEqual(len(self.pt.downloads), 2)
        second = self.sessions[0]
        self.assertEqual(len(second.posts), 1)
        self.assertEqual(second.posts[0]["data"]["inputCaptcha"], "wrong-answer")
        self.assertEqual(second.posts[0]["data"]["sessionId"], "fixture-captcha-session")
        # Supply the upstream's valid answer through the same fixture session.
        self.pt.mode = "success"
        # FakeSession emits success once mode is success; this is still the SAME session.
        done = self.bench.continue_password_login(challenge, CAPTCHA)
        self.assert_saved_new(done, 3)
        self.assertEqual(len(self.sessions), 1, "captcha retry must not create a new upstream session")
        self.assertEqual(len(second.posts), 2)
        self.assertEqual(second.posts[-1]["data"]["password"], "fixture-encrypted-password")
        self.assertTrue(second.closed)
        self.assertFalse(self.bench.login_center.busy)

    def test_password_validation_and_captcha_input_are_bounded(self):
        for user, password, slot in [("", PASSWORD, 0), ("u", "", 0), ("u\nbad", PASSWORD, 0), ("u", PASSWORD + "x" * 300, 0), ("u", PASSWORD, True), ("u", PASSWORD, 8), (None, None, 0)]:
            with self.subTest(user=user, password=password, slot=slot):
                with self.assertRaises(ValidationError) as caught:
                    self.bench.start_password_login(user, password, slot)
                self.assertNotIn(PASSWORD, str(caught.exception))
        self.pt.need = True
        start = self.bench.start_password_login("fixture-login", PASSWORD, 0)
        for bad in ("", "   ", "a" * 33, "line\nbreak", "\x00", None, 9):
            with self.assertRaisesRegex(ValidationError, "验证码"):
                self.bench.continue_password_login(start["challenge"], bad)

    def test_cancel_and_expiry_discard_pending_credentials(self):
        self.pt.need = True
        start = self.bench.start_password_login("fixture-login", PASSWORD, 0)
        challenge = start["challenge"]
        pending = self.bench.login_center._pending
        self.assertEqual(self.bench.cancel_password_login("something-else"), {"cancelled": False})
        self.assertTrue(self.bench.login_center.busy)
        self.assertEqual(self.bench.cancel_password_login(challenge), {"cancelled": True})
        self.assertIsNone(self.bench.login_center._pending)
        self.assertTrue(self.sessions[0].closed)
        self.assertFalse(self.bench.login_center.busy)
        restarted = self.bench.start_password_login("fixture-login", PASSWORD, 0)
        pending = self.bench.login_center._pending
        pending["created"] -= 9999
        with self.assertRaisesRegex(ValidationError, "失效"):
            self.bench.password_captcha_image(restarted["challenge"])
        self.assertIsNone(self.bench.login_center._pending)
        self.assertTrue(self.sessions[-1].closed)

    def test_busy_task_failure_and_old_session_never_overwritten(self):
        before = self.local.read_bytes()
        self.bench._query_ctx = object()
        try:
            with self.assertRaisesRegex(ValidationError, "只读查询"):
                self.bench.start_password_login("fixture-login", PASSWORD, 1)
            self.assertEqual(len(self.pt.verify_calls), 0)
        finally:
            self.bench._query_ctx = None
        for mode, message in [("wrong_password", "账号或密码不正确"), ("restricted", "安全验证"), ("unknown", "未能确认"), ("verify_error", "无法确认"), ("network_error", "网络")]:
            with self.subTest(mode=mode):
                self.pt.mode, self.pt.need = mode, False
                with self.assertRaisesRegex(ValidationError, message) as caught:
                    self.bench.start_password_login("fixture-login", PASSWORD, 1)
                self.assertNotIn(PASSWORD, str(caught.exception))
                self.assertEqual(self.local.read_bytes(), before)
                self.assertFalse(self.bench.login_center.busy)
                self.assertTrue(self.sessions[-1].closed)

    def test_http_flow_returns_image_and_sanitises_secrets(self):
        self.pt.mode, self.pt.need = "captcha_once", True
        server = create_server("127.0.0.1", 0, data_dir=self.root / "http-data", engine=self.bench.engine)
        server.workbench.login_center._ptlogin = lambda: self.pt
        server.workbench.login_center._new_session = lambda pt: self.sessions.append(FakeSession(self.pt)) or self.sessions[-1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        headers = {"Content-Type": "application/json"}
        try:
            request = Request(base + "/api/accounts/password/start", data=json.dumps({"username": "fixture-login", "password": PASSWORD, "slot": 1}).encode(), headers=headers, method="POST")
            with urlopen(request) as reply:
                start = json.loads(reply.read().decode("utf-8"))
            self.assertEqual(start["status"], "captcha_required")
            self.assertNotIn(PASSWORD, json.dumps(start))
            self.assertNotIn("fixture-captcha-session", json.dumps(start))
            challenge = start["challenge"]
            with urlopen(base + "/api/accounts/password/captcha?challenge=" + challenge) as reply:
                self.assertEqual(reply.headers.get_content_type(), "image/png")
                self.assertIn(b"fixture-captcha-image-pixels", reply.read())
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/api/accounts/password/captcha?challenge=not-valid")
            self.assertEqual(caught.exception.code, 400)
            self.pt.mode = "success"
            request = Request(base + "/api/accounts/password/captcha", data=json.dumps({"challenge": challenge, "captcha": CAPTCHA}).encode(), headers=headers, method="POST")
            with urlopen(request) as reply:
                done = json.loads(reply.read().decode("utf-8"))
            self.assertEqual(done["workbench"]["version"], "1.0")
            self.assert_saved_new({"login": done["login"]}, 1)
            self.assertNotIn("fixture-pauth-value", json.dumps(done))
            bad_request = Request(base + "/api/accounts/password/start", data=json.dumps({"username": "fixture\nbad", "password": PASSWORD}).encode(), headers=headers, method="POST")
            with self.assertRaises(HTTPError) as caught:
                urlopen(bad_request)
            self.assertEqual(caught.exception.code, 400)
            self.assertNotIn(PASSWORD, caught.exception.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.bench.real_only = False
        with self.assertRaisesRegex(ValidationError, "独立真实产品"):
            self.bench.start_password_login("fixture-login", PASSWORD, 0)


if __name__ == "__main__":
    unittest.main()
