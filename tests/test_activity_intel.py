"""Versioned activity intelligence and product-task coverage, entirely local."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lanyue.activity_intel import (
    ActivityLedger, LEDGER_FILE, MAX_SNAPSHOTS, PRODUCT_ACTIVITY_RULES,
    _unknown_annotations, product_activity_links,
)
from lanyue.engine import REAL_TASK_KEYS, TASKS
from lanyue.release_monitor import BEIJING, activity_radar


class ActivityFixture:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-activity-coverage-")
        self.addCleanup(self.tmp.cleanup)
        self.core = Path(self.tmp.name)
        self.now = datetime(2026, 12, 20, 12, 0, tzinfo=BEIJING)
        self.folder = self.core / "cg_config_out_cg1_20261220_1"
        self.folder.mkdir()
        for name in ("Pet", "Shop", "Dungeon", "Prop"):
            self.write(name, {})
        self.activity = {
            "1": {"id": 9001, "name": "镜像挑战-唐", "dungeonId": 500120, "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "2": {"id": 9002, "name": "镜像挑战-龙", "dungeonId": "1;500116;2", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "3": {"id": 9003, "name": "镜像挑战-别号", "dungeonId": "500118", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "4": {"id": 9004, "name": "炼制丹方", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "5": {"id": 9005, "name": "凶兽入侵", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "6": {"id": 9006, "name": "秋枫盛典", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "7": {"id": 9007, "name": "登云梯", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "8": {"id": 9008, "name": "遗迹寻宝", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "9": {"id": 9009, "name": "同名但无官方关联", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "10": {"id": 9100, "name": "伪造同名遗迹寻宝", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
            "11": {"id": 9101, "name": "password=must-not-leak", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"},
        }
        self.write("Activity", self.activity)
        self.write("StoveHelper", {"1": {"activityId": 9004}})
        self.write("ActivityCommon", {"1": {"xiongShouId": "9005"}})
        self.write("HolidayWelfareHelper", {"1": {"activityId": "9006"}})
        self.write("CloudLadderHelp", {"1": {"activityId": 9007}})
        self.write("Common", {"1": {"relicTreasureActivityId": "9008"}})

    def write(self, name, value):
        (self.folder / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class CoverageTests(ActivityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.activity["12"] = {"id": 9012, "name": "节日登录-当期新名称", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/25-00:00:00"}
        self.write("Activity", self.activity)
        self.write("Common", {"1": {"relicTreasureActivityId": "9008", "landingRewardOther": "9012"}})
        self.activity["13"]={"id":9013,"name":"轮回试炼-夹具","posName":"cyclicTrial","shelfTime":"2026/12/20-00:00:00","underTime":"2026/12/25-00:00:00"}
        self.write("Activity", self.activity)
        self.write("CyclicTrial", {"1":{"activityId":9013}})

    def test_every_rule_is_a_real_product_task_with_the_exact_declared_label(self):
        from lanyue.activity_intel import _availability_module
        rules_module = _availability_module().RULES
        expected_keys = {k for k in REAL_TASK_KEYS if k in rules_module and k in TASKS}
        self.assertEqual(set(PRODUCT_ACTIVITY_RULES), expected_keys)
        self.assertEqual(set(PRODUCT_ACTIVITY_RULES) & set(REAL_TASK_KEYS), set(PRODUCT_ACTIVITY_RULES))
        for key, rule in PRODUCT_ACTIVITY_RULES.items():
            with self.subTest(key=key):
                self.assertEqual(rule["label"], TASKS[key]["label"])
                self.assertNotIn("dungeons", rule)
                self.assertNotIn("ref", rule)
        self.assertEqual(len(PRODUCT_ACTIVITY_RULES), 19)

    def test_radar_links_only_through_official_relations_not_similar_names(self):
        radar = activity_radar(now=lambda: self.now, core_dir=self.core)
        rows = {row["id"]: row for row in radar["activities"]}
        self.assertEqual(radar["coverage_errors"], [])
        self.assertEqual(radar["coverage_rule_count"], len(PRODUCT_ACTIVITY_RULES))
        self.assertEqual((radar["linked_count"], radar["unreviewed_count"]), (10, 2))
        expected = {"9001": "RUN_ACT_GM", "9002": "RUN_ACT_XTANG", "9003": "RUN_ACT_XLONG",
                    "9004": "RUN_ANCIENT_FORMULA", "9005": "RUN_BEAST_INVASION", "9006": "RUN_CELEBRATION",
                    "9007": "RUN_CLOUD_LADDER", "9008": "RUN_RELIC_TREASURE",
                    "9012": "RUN_THANKSGIVING_LOGIN", "9013": "RUN_REBIRTH_TRIAL"}
        for activity_id, key in expected.items():
            with self.subTest(activity=activity_id):
                cap = rows[activity_id]["capability"]
                self.assertEqual(cap["state"], "linked")
                self.assertEqual(cap["badge"], "可执行")
                self.assertEqual(cap["task_keys"], [key])
                self.assertEqual(cap["task_labels"], [PRODUCT_ACTIVITY_RULES[key]["label"]])
                self.assertIn("只覆盖该任务声明的范围", cap["note"])
        for activity_id in ("9009", "9100"):
            self.assertEqual(rows[activity_id]["capability"]["state"], "unreviewed")
            self.assertEqual(rows[activity_id]["capability"]["badge"], "未接入自动执行")
            self.assertEqual(rows[activity_id]["capability"]["task_labels"], [])
            self.assertIn("不会", rows[activity_id]["capability"]["note"])
        self.assertNotIn("9101", rows)
        self.assertNotIn("password", json.dumps(radar, ensure_ascii=False))
        self.assertEqual(radar["open_count"], 12)

    def test_missing_or_dangling_official_reference_never_falls_back_to_name(self):
        self.write("StoveHelper", {"1": {"activityId": "999999"}})
        (self.folder / "CloudLadderHelp.json").unlink()
        links, failed = product_activity_links(self.folder)
        self.assertEqual(failed, ["RUN_ANCIENT_FORMULA", "RUN_CLOUD_LADDER"])
        self.assertNotIn("9004", links)
        self.assertNotIn("9007", links)
        radar = activity_radar(now=lambda: self.now, core_dir=self.core)
        rows = {row["id"]: row for row in radar["activities"]}
        self.assertEqual(rows["9004"]["capability"]["state"], "unreviewed")
        self.assertEqual(rows["9100"]["capability"]["state"], "unreviewed")
        self.assertEqual(rows["9003"]["capability"]["task_keys"], ["RUN_ACT_XLONG"])
        self.assertEqual(radar["linked_count"], 8)
        self.assertEqual(radar["coverage_errors"], ["RUN_ANCIENT_FORMULA", "RUN_CLOUD_LADDER"])

    def test_mapping_failure_placeholder_is_explicit_unknown(self):
        rows = _unknown_annotations([{"id": "1", "name": "x"}])
        self.assertEqual(rows[0]["capability"]["state"], "unknown")
        self.assertEqual(rows[0]["capability"]["task_keys"], [])
        self.assertIn("不据此判断支持或不支持", rows[0]["capability"]["note"])


class LedgerTests(ActivityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.data = self.core / "data"

    def radar(self):
        return activity_radar(now=lambda: self.now, core_dir=self.core)

    def test_baseline_records_all_time_bound_rows_including_expired_once(self):
        self.activity["12"] = {"id": 9102, "name": "已经结束", "shelfTime": "2026/12/01-00:00:00", "underTime": "2026/12/19-23:59:59"}
        self.activity["13"] = {"id": 9103, "name": "永久占位", "shelfTime": "2020/01/01-00:00:00", "underTime": "2120/01/01-00:00:00"}
        self.write("Activity", self.activity)
        ledger = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        view = ledger.observe(self.radar())
        self.assertEqual((view["status"], view["error"], view["stored"]), ("baseline", "", 1))
        current = view["current"]
        self.assertEqual(current["version"], "cg1_20261220_1")
        self.assertEqual(current["total_limited"], 11)
        self.assertEqual(current["status_counts"], {"open": 10, "upcoming": 0, "weekday_closed": 0, "expired": 1})
        self.assertRegex(current["fingerprint"], r"^[0-9a-f]{64}$")
        self.assertEqual(current["change"]["kind"], "baseline")
        self.assertNotIn("activities", current)
        self.assertIn("不代表账号资格", view["notice"])
        raw = json.loads((self.data / LEDGER_FILE).read_text(encoding="utf-8"))
        self.assertEqual(len(raw["snapshots"]), 1)
        self.assertEqual(len(raw["snapshots"][0]["activities"]), 11)
        self.assertEqual({row["id"] for row in raw["snapshots"][0]["activities"]} & {"9102", "9103"}, {"9102"})
        self.assertNotIn("password", (self.data / LEDGER_FILE).read_text(encoding="utf-8"))
        before = (self.data / LEDGER_FILE).read_bytes()
        again = ledger.observe(self.radar())
        self.assertEqual((again["status"], again["stored"], again["current"]["recorded_at"]),
                         ("same", 1, current["recorded_at"]))
        self.assertEqual((self.data / LEDGER_FILE).read_bytes(), before)
        reloaded = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        self.assertEqual(reloaded.observe(self.radar())["status"], "same")
        self.assertEqual(len(reloaded.observe(self.radar())["history"]), 1)

    def test_added_removed_and_rescheduled_or_reworded_entries_are_diffed(self):
        ledger = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        first = ledger.observe(self.radar())["current"]
        del self.activity["9"]
        self.activity["1"]["name"] = "镜像挑战-唐-改名"
        self.activity["2"]["shelfTime"] = "2026/12/19-00:00:00"
        self.activity["2"]["weekDay"] = "0;6"
        self.activity["12"] = {"id": 9012, "name": "新增活动", "shelfTime": "2026/12/21-00:00:00", "underTime": "2026/12/25-00:00:00"}
        self.write("Activity", self.activity)
        view = ledger.observe(self.radar())
        self.assertEqual((view["status"], view["stored"]), ("changed", 2))
        self.assertNotEqual(view["current"]["fingerprint"], first["fingerprint"])
        change = view["current"]["change"]
        self.assertEqual([row["id"] for row in change["added"]], ["9012"])
        self.assertEqual([row["id"] for row in change["removed"]], ["9009"])
        self.assertEqual([row["id"] for row in change["changed"]], ["9001", "9002"])
        self.assertEqual(len(view["history"]), 2)
        persisted = json.loads((self.data / LEDGER_FILE).read_text(encoding="utf-8"))["snapshots"]
        self.assertEqual(persisted[0]["activities"][0]["name"], "镜像挑战-唐-改名")
        self.assertEqual(persisted[1]["activities"][0]["name"], "镜像挑战-唐")
        changed = {row["id"]: row for row in change["changed"]}
        self.assertEqual(changed["9001"]["before"]["name"], "镜像挑战-唐")
        self.assertEqual(changed["9002"]["before"]["weekdays"], [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(changed["9002"]["after"]["weekdays"], [0, 6])
        self.assertNotEqual(changed["9002"]["before"]["start"], changed["9002"]["after"]["start"])
        self.assertEqual(view["history"][1]["change"]["kind"], "baseline")
        reloaded = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        same = reloaded.observe(self.radar())
        self.assertEqual((same["status"], same["stored"]), ("same", 2))
        self.assertEqual(same["history"], view["history"])

    def test_unavailable_radar_keeps_previous_archive_and_corrupt_file_recovers(self):
        ledger = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        ledger.observe(self.radar())
        before = (self.data / LEDGER_FILE).read_bytes()
        failed = ledger.observe({"error": "官方限时活动表暂时无法读取", "source": "", "version": "", "activities": []})
        self.assertEqual((failed["status"], failed["current"]["version"], failed["stored"], failed["history"][0]["version"]),
                         ("unavailable", "cg1_20261220_1", 1, "cg1_20261220_1"))
        self.assertIn("无法读取", failed["error"])
        self.assertEqual((self.data / LEDGER_FILE).read_bytes(), before)
        self.assertEqual(ledger.observe(self.radar())["status"], "same")
        (self.data / LEDGER_FILE).write_text("{bad json", encoding="utf-8")
        recovered = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        self.assertEqual(recovered.observe(self.radar())["status"], "baseline")
        self.assertEqual(recovered.observe(self.radar())["stored"], 1)

    def test_retention_is_bounded_to_twelve_distinct_config_digests(self):
        ledger = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        statuses = []
        for index in range(MAX_SNAPSHOTS + 2):
            self.activity["1"]["name"] = f"镜像挑战-版本{index:02d}"
            self.write("Activity", self.activity)
            statuses.append(ledger.observe(self.radar())["status"])
        self.assertEqual(statuses[:2], ["baseline", "changed"])
        self.assertTrue(all(item == "changed" for item in statuses[2:]))
        stored = json.loads((self.data / LEDGER_FILE).read_text(encoding="utf-8"))["snapshots"]
        self.assertEqual(len(stored), MAX_SNAPSHOTS)
        self.assertEqual(stored[0]["activities"][0]["name"], "镜像挑战-版本13")
        self.assertEqual(stored[-1]["activities"][0]["name"], "镜像挑战-版本02")
        view = ledger.observe(self.radar())
        self.assertEqual((view["status"], view["stored"], len(view["history"])), ("same", 12, 12))

    def test_failed_disk_write_does_not_leave_an_unpersisted_snapshot_in_memory(self):
        ledger = ActivityLedger(self.data, core_dir=self.core, clock=lambda: self.now)
        with patch.object(ledger, "_persist_locked", side_effect=OSError("disk full")):
            failed = ledger.observe(self.radar())
        self.assertEqual((failed["status"], failed["current"], failed["stored"], len(failed["history"])),
                         ("unavailable", None, 0, 0))
        recovered = ledger.observe(self.radar())
        self.assertEqual((recovered["status"], recovered["stored"]), ("baseline", 1))
        self.assertEqual(ledger.observe(self.radar())["status"], "same")


if __name__ == "__main__":
    unittest.main()
