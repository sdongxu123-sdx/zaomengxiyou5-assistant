"""真实存档槽位：只读快照、本机槽位选择、明确确认的新建写入边界。"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lanyue.accounts import AccountCenter, AccountSwitchError
from lanyue.query_engine import ReadOnlyQueryError
from lanyue.server import create_server
from lanyue.service import ConflictError, EngineNotReady, ValidationError, Workbench
from test_accounts import FixtureEngine, _session

ROOT = Path(__file__).resolve().parents[1]


def _core_module(name):
    spec = importlib.util.spec_from_file_location("fixture_" + name, ROOT / "engine" / "core" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _RoleProbe:
    def __init__(self, bench):
        self.bench = bench
        self.calls = []
        self.error = None
        self.override = None
        self.slots = [
            {"index": 0, "status": 1, "p1": {"name": "最近主档", "level": 168}, "p2": None},
            {"index": 1, "status": 0, "p1": None, "p2": None},
            {"index": 2, "status": 1, "p1": {"name": "另一存档", "level": 72}, "p2": {"name": "同行", "level": 40}},
            {"index": 3, "status": 3, "p1": None, "p2": None},
        ]

    def run(self, query_id, request_id, cancel):
        self.calls.append((query_id, request_id))
        if self.error is not None:
            raise self.error
        if self.override is not None:
            return json.loads(json.dumps(self.override))
        slot = self.bench.engine.status()["account"]["slot"]
        return {"summary": "fixture real read model", "structured": {"active_slot": slot, "slots": json.loads(json.dumps(self.slots))}}


class _RoleFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-role-saves-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.core = self.root / "core"
        folder = self.core / "accounts"
        folder.mkdir(parents=True)
        self.first = _session("1234567890123", 2)
        self.second = _session("9876543210987", 0)
        (folder / "first.json").write_text(json.dumps(self.first), encoding="utf-8")
        (folder / "second.json").write_text(json.dumps(self.second), encoding="utf-8")
        self.local = self.core / "account.local.json"
        self.local.write_text(json.dumps(self.second), encoding="utf-8")
        (self.core / "lanyue_create_role.py").write_text("# fixture sentinel; subprocess is replaced in tests\n", encoding="utf-8")
        self.engine = FixtureEngine(self.core)
        self.engine.python_exe = sys.executable
        old = os.environ.get("LANYUE_REAL_ONLY")
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.addCleanup(lambda: os.environ.__setitem__("LANYUE_REAL_ONLY", old) if old is not None else os.environ.pop("LANYUE_REAL_ONLY", None))
        self.bench = Workbench(self.root / "data", engine=self.engine)
        self.probe = _RoleProbe(self.bench)
        self.bench.query_runner = self.probe

    def _assert_local_is_second(self):
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")), self.second)


class AccountSlotTests(_RoleFixture):
    def test_set_slot_is_local_verified_and_rejects_invalid_slots(self):
        center = AccountCenter(self.engine)
        # The centre starts on the second account at slot 0; selecting another
        # server-confirmed account keeps its session and changes only the slot.
        first = next(row for row in center.public()["profiles"] if row["label"].startswith("123"))
        center.activate(first["id"])
        before_uid = json.loads(self.local.read_text(encoding="utf-8"))["uid"]
        result = center.set_slot(1)
        self.assertFalse(result["already_selected"])
        updated = json.loads(self.local.read_text(encoding="utf-8"))
        self.assertEqual(updated["record_index"], 1)
        self.assertEqual(updated["uid"], before_uid)
        self.assertEqual(updated["cookies"], self.first["cookies"])
        self.assertEqual(result["profile"]["label"], "123••••0123 · 存档 2")
        self.assertEqual(result["profile"]["slot"], 1)
        self.assertTrue(center.set_slot(1)["already_selected"])
        for invalid in (True, False, -1, 8, "1", 1.0, None):
            with self.subTest(invalid=invalid), self.assertRaises(AccountSwitchError):
                center.set_slot(invalid)
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8"))["record_index"], 1)


class RoleWorkbenchTests(_RoleFixture):
    def test_read_only_list_and_switch_existing_slot_clear_old_views(self):
        self.bench._query_state = {"summary": "previous-account"}
        self.bench._action_state = {"summary": "previous-action"}
        self.bench.farm._state = {"status": "done", "summary": "previous-farm"}
        snapshot = self.bench.read_role_saves()
        self.assertEqual(snapshot["active_slot"], 0)
        self.assertEqual([call[0] for call in self.probe.calls], ["role_records"])
        out = self.bench.switch_role_slot(2)
        self.assertFalse(out["already_selected"])
        self.assertEqual(out["saves"]["active_slot"], 2)
        self.assertEqual(out["workbench"]["engine"]["account"]["label"], "987••••0987 · 存档 3")
        self.assertIsNone(out["workbench"]["query"])
        self.assertIsNone(out["workbench"]["action"])
        self.assertEqual(out["workbench"]["farm"]["status"], "idle")
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8"))["record_index"], 2)
        self.assertTrue(all(call[0] == "role_records" for call in self.probe.calls))
        self.assertEqual(self.probe.calls[-1], ("role_records", "saves-" + self.probe.calls[-1][1].split("-", 1)[1]))
        self.assertIn("仅更新本机选择，未发送游戏写入", out["workbench"]["logs"][-1]["message"])
        serial = json.dumps(out, ensure_ascii=False)
        for raw in (self.first, self.second):
            self.assertNotIn(raw["username"], serial)
            for value in raw["cookies"].values():
                self.assertNotIn(value, serial)
        # Already-selected slot is idempotent and does not duplicate logs.
        count = len(out["workbench"]["logs"])
        again = self.bench.switch_role_slot(2)
        self.assertTrue(again["already_selected"])
        self.assertEqual(len(again["workbench"]["logs"]), count)

    def test_switch_never_selects_empty_frozen_unknown_or_invalid_slots(self):
        for slot in (1, 3, 4, -1, 8, True, "2", None):
            with self.subTest(slot=slot), self.assertRaises(ValidationError):
                self.bench.switch_role_slot(slot)
        self._assert_local_is_second()
        self.assertEqual(len(self.bench.bootstrap()["logs"]), 0)

    def test_read_failure_and_busy_operations_block_without_mutation(self):
        self.probe.error = ReadOnlyQueryError("fixture transient failure")
        with self.assertRaises(EngineNotReady):
            self.bench.read_role_saves()
        self._assert_local_is_second()
        self.probe.error = None
        self.bench._query_ctx = object()
        with self.assertRaisesRegex(ConflictError, "只读查询正在执行"):
            self.bench.switch_role_slot(2)
        self._assert_local_is_second()
        self.bench._query_ctx = None
        with mock.patch.object(type(self.bench.login_center), "busy", new_callable=mock.PropertyMock, return_value=True):
            with self.assertRaisesRegex(ConflictError, "账号登录验证正在进行"):
                self.bench.create_role_save(1, 2008, True)
        self._assert_local_is_second()
        self.probe.override = {"structured": {"active_slot": 0, "slots": "malformed"}}
        with self.assertRaises(EngineNotReady):
            self.bench.read_role_saves()
        self.bench.real_only = False
        with self.assertRaises(ValidationError):
            self.bench.read_role_saves()

    def test_creation_requires_explicit_confirmation_and_empty_server_slot(self):
        with mock.patch("lanyue.service.subprocess.run") as run:
            for slot, role, confirm in ((1, 2008, False), (1, 2008, None), (0, 2008, True), (3, 2008, True),
                                        (1, 9999, True), (1, True, True), (True, 2008, True), (8, 2008, True)):
                with self.subTest(slot=slot, role=role, confirm=confirm), self.assertRaises(ValidationError):
                    self.bench.create_role_save(slot, role, confirm)
            run.assert_not_called()
        self.assertEqual(len(self.probe.calls), 2)
        self._assert_local_is_second()

    def test_confirmed_creation_sends_once_then_rechecks_and_selects_verified_slot(self):
        calls = []
        def create_once(cmd, **kwargs):
            calls.append((list(cmd), kwargs))
            self.probe.slots[1] = {"index": 1, "status": 1, "p1": {"name": "新角色", "level": 1}, "p2": None}
            return SimpleNamespace(returncode=0, stdout="noise\n__ROLE_CREATE_STATE__" + json.dumps({"created": True, "slot": 1, "role_id": 2008, "role_name": "瑶瑶"}) + "\n")
        with mock.patch("lanyue.service.subprocess.run", side_effect=create_once) as run:
            out = self.bench.create_role_save(1, 2008, True)
            self.assertEqual(run.call_count, 1)
        self.assertTrue(out["created"])
        self.assertEqual(out["role_name"], "瑶瑶")
        cmd, kwargs = calls[0]
        self.assertEqual(cmd[1:], ["-X", "utf8", "-u", str((self.core / "lanyue_create_role.py").resolve()), "--slot", "1", "--role", "2008", "--confirm-create"])
        self.assertEqual(kwargs["timeout"], 55)
        self.assertFalse(kwargs["check"])
        self.assertEqual(out["saves"]["active_slot"], 1)
        self.assertEqual(out["workbench"]["engine"]["account"]["label"], "987••••0987 · 存档 2")
        self.assertEqual([call[0] for call in self.probe.calls], ["role_records", "role_records"])
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8"))["record_index"], 1)
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8"))["uid"], self.second["uid"])
        messages = [entry["message"] for entry in out["workbench"]["logs"]]
        self.assertTrue(any("已在存档 2 创建 瑶瑶" in message for message in messages))
        self.assertTrue(any("本机选择为存档 2" in message for message in messages))

    def test_unconfirmed_or_unlisted_creation_is_not_reported_as_success(self):
        for stdout, code in (("", 1), ("__ROLE_CREATE_STATE__" + json.dumps({"created": False}), 0),
                             ("__ROLE_CREATE_STATE__" + json.dumps({"created": True, "slot": 2, "role_id": 2008, "role_name": "瑶瑶"}), 0),
                             ("prefix __ROLE_CREATE_STATE__" + json.dumps({"created": True, "slot": 1, "role_id": 2008}), 0)):
            with self.subTest(code=code, stdout=stdout[:38]), mock.patch("lanyue.service.subprocess.run", return_value=SimpleNamespace(returncode=code, stdout=stdout)):
                with self.assertRaisesRegex(EngineNotReady, "不要立即重复创建"):
                    self.bench.create_role_save(1, 2008, True)
            self._assert_local_is_second()
        # Acknowledged but the fresh list still says empty: never claim or select it.
        response = SimpleNamespace(returncode=0, stdout="__ROLE_CREATE_STATE__" + json.dumps({"created": True, "slot": 1, "role_id": 2008, "role_name": "瑶瑶"}))
        with mock.patch("lanyue.service.subprocess.run", return_value=response):
            with self.assertRaisesRegex(EngineNotReady, "本机槽位未自动切换"):
                self.bench.create_role_save(1, 2008, True)
        self._assert_local_is_second()
        self.assertEqual(len(self.probe.calls), 6)
        with mock.patch("lanyue.service.subprocess.run", side_effect=TimeoutError):
            with self.assertRaisesRegex(EngineNotReady, "不要立即重复创建"):
                self.bench.create_role_save(1, 2008, True)
        self._assert_local_is_second()

    def test_http_saves_read_switch_and_create_boundaries(self):
        server = create_server("127.0.0.1", 0, data_dir=self.root / "http-data", engine=self.engine)
        server.workbench.query_runner = self.probe
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base + "/api/accounts/saves") as response:
                out = json.loads(response.read().decode("utf-8"))
            self.assertEqual(out["active_slot"], 0)
            self.assertEqual(len(out["slots"]), 4)
            self.assertNotIn("fixture-only", json.dumps(out))
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base + "/api/accounts/saves/switch", data=b'{"slot":1}', headers={"Content-Type": "application/json"}, method="POST"))
            self.assertEqual(caught.exception.code, 400)
            self._assert_local_is_second()
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base + "/api/accounts/saves/create", data=b'{"slot":1,"role":2008}', headers={"Content-Type": "application/json"}, method="POST"))
            self.assertEqual(caught.exception.code, 400)
            request = Request(base + "/api/accounts/saves/switch", data=b'{"slot":2}', headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(request) as response:
                out = json.loads(response.read().decode("utf-8"))
            self.assertEqual(out["workbench"]["version"], "1.0")
            self.assertEqual(out["saves"]["active_slot"], 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


class RoleCreateAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = _core_module("lanyue_create_role")

    def test_arguments_are_strict_and_roles_are_whitelisted(self):
        self.assertEqual(self.adapter._arguments(["--slot", "7", "--role", "2008", "--confirm-create"]), (7, 2008))
        for argv in ([], ["--slot", "1", "--role", "2008"], ["--slot", "8", "--role", "2008", "--confirm-create"],
                     ["--slot", "1", "--role", "9999", "--confirm-create"], ["--slot", "1", "--role", "2008", "--apply"],
                     ["--slot", " 1", "--role", "2008", "--confirm-create"], ["--slot", "1", "--role", "2008", "--confirm-create", "extra"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                self.adapter._arguments(argv)

    def test_single_protocol_request_and_confirmation_contract(self):
        class Flow:
            def __init__(self, reply):
                self.reply, self.calls, self.disconnected = reply, [], False
            def request(self, route, args):
                self.calls.append((route, args))
                return self.reply
            def disconnect(self):
                self.disconnected = True
        for reply in ({"code": 500, "record": {}}, {"code": 200, "error": "x", "record": {}}, {"code": 200}, [], None, {"code": 200, "record": "bad"}):
            flow = Flow(reply)
            with self.subTest(reply=reply), self.assertRaises(RuntimeError):
                self.adapter.create(flow, 1, 2008)
            self.assertEqual(len(flow.calls), 1)
        flow = Flow({"code": 200, "record": {"index": 1}})
        self.assertEqual(self.adapter.create(flow, 1, 2008), {"created": True, "slot": 1, "role_id": 2008, "role_name": "瑶瑶"})
        self.assertEqual(flow.calls, [("connector.roleHandler.createRecord", {"index": 1, "isNewPlayer": True, "roleId1": 2008})])
        with mock.patch.object(self.adapter, "payload", side_effect=RuntimeError("private token=adapter-secret")):
            with mock.patch("sys.stdout") as stdout:
                self.assertEqual(self.adapter.main(["--slot", "1", "--role", "2008", "--confirm-create"]), 1)
            stdout.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
