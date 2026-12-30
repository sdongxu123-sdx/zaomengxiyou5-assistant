"""Dashboard save slots are 1..8 while persisted/protocol indexes stay 0..7."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lanyue.accounts import AccountCenter, AccountSwitchError
from lanyue.query_engine import ReadOnlyQueryRunner
from lanyue.slot_display import display_slot, slot_label


class SlotDisplayTests(unittest.TestCase):
    def test_all_eight_slots_are_shifted_only_for_display(self):
        self.assertEqual([display_slot(i) for i in range(8)], [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual([slot_label(i) for i in range(8)], [f"存档 {i}" for i in range(1, 9)])

    def test_non_protocol_indexes_are_rejected(self):
        for bad in (True, False, None, "", "0", 1.0, -1, 8, 100):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                display_slot(bad)

    def test_account_view_and_saved_files_keep_raw_indexes(self):
        with tempfile.TemporaryDirectory(prefix="lanyue-slot-display-") as directory:
            core = Path(directory)
            accounts = core / "accounts"
            accounts.mkdir()

            def session(uid, slot):
                return {
                    "uid": uid, "username": "fixture-user", "record_index": slot,
                    "cookies": {key: "fixture-only" for key in ("USESSIONID", "Uauth", "Pauth", "Xauth")},
                }

            first, last = session("1000000000001", 0), session("2000000000002", 7)
            (core / "account.local.json").write_text(json.dumps(first), encoding="utf-8")
            (accounts / "first.json").write_text(json.dumps(first), encoding="utf-8")
            (accounts / "last.json").write_text(json.dumps(last), encoding="utf-8")

            class Engine:
                app_dir = core

            center = AccountCenter(Engine())
            public = center.public()
            self.assertEqual([(row["slot"], row["label"].rsplit(" ", 1)[-1]) for row in public["profiles"]], [(0, "1"), (7, "8")])
            active = center.public()["profiles"][0]
            switched = center.set_slot(7)
            self.assertEqual(switched["profile"]["slot"], 7)
            self.assertEqual(switched["profile"]["label"].rsplit(" ", 1)[-1], "8")
            self.assertEqual(json.loads((core / "account.local.json").read_text(encoding="utf-8"))["record_index"], 7)
            self.assertEqual(center.active_scope(), f"{active['id']}:7")
            with self.assertRaisesRegex(AccountSwitchError, "1–8"):
                center.set_slot(8)
            with self.assertRaisesRegex(AccountSwitchError, "1–8"):
                center.set_slot(True)

    def test_role_summary_shows_1_to_8_but_keeps_raw_structured_indexes(self):
        runner = object.__new__(ReadOnlyQueryRunner)
        raw = {"active_slot": 7, "slots": [
            {"index": 0, "status": 0, "p1": None, "p2": None},
            {"index": 7, "status": 1, "p1": {"name": "测试角色", "level": 10}, "p2": None},
        ]}
        result = runner._normalize("role_records", raw)
        self.assertEqual([row["title"] for row in result["rows"]], ["存档 1 · 空槽", "存档 8 · 已有角色"])
        self.assertEqual(result["summary"], "存档 8 当前选中 · 已有角色 1 槽 · 空槽 1 槽")
        self.assertEqual(result["facts"][0]["value"], "存档 8")
        self.assertEqual(result["facts"][2]["value"], "1")
        self.assertEqual(result["structured"]["active_slot"], 7)
        self.assertEqual([row["index"] for row in result["structured"]["slots"]], [0, 7])

    def test_stage_snapshot_note_uses_display_slot_but_preserves_raw_data(self):
        runner = object.__new__(ReadOnlyQueryRunner)
        stages = [{"mid": i, "name": "关卡", "passNum": 0} for i in range(1, 82)]
        result = runner._normalize("main_stage_status", {"slot": 7, "slot_status": 1, "stages": stages})
        self.assertIn("存档 8", result["note"])
        self.assertEqual(result["structured"]["slot"], 7)

    def test_frontend_uses_shifted_labels_without_shifting_protocol_attributes(self):
        source = (Path(__file__).resolve().parents[1] / "lanyue/static/app.js").read_text(encoding="utf-8")
        self.assertIn("function displaySlot(index)", source)
        self.assertIn("return Number.isInteger(index) && index >= 0 && index <= 7 ? index + 1 : '—';", source)
        for fragment in (
            "data-action=\"switch-role-save\" data-slot=\"${row.index}\"",
            "data-action=\"open-role-create\" data-slot=\"${row.index}\"",
            "data-action=\"confirm-role-create\" data-slot=\"${Number(ui.modal.slot)}\"",
        ):
            self.assertIn(fragment, source)
        for fragment in (
            "<option value=\"${i}\" ${Number(selected || 0) === i ? 'selected' : ''}>存档 ${displaySlot(i)}</option>",
            "${ui.boot.routine_scope?.active?'存档 '+displaySlot(ui.boot.routine_scope.slot)+' · ':''}所有账号与存档共享",
            "目标：存档 ${displaySlot(ui.modal.slot)} · 创建 1 个新角色",
            "确认在存档 ${displaySlot(ui.modal.slot)} 新建角色",
            "切换到存档 ${displaySlot(row.index)}",
            "<small>存档 ${displaySlot(row.index)}${current ? ' · 本机当前槽位' : ''}</small>",
            "本机当前槽位 ${displaySlot(saves.data.active_slot)}",
            "角色存档 1–8 可稍后切换",
        ):
            self.assertIn(fragment, source)
        for old in ("角色存档 0–7", "本机槽位 ${Number(ui.modal.slot", "当前槽位 ${Number(saves.data.active_slot)}"):
            self.assertNotIn(old, source)


if __name__ == "__main__":
    unittest.main()
