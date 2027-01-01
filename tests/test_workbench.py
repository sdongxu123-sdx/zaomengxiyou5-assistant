"""懒月工作台回归测试：原版任务目录、分层策略、真实执行桥接、迁移与 API。"""

from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lanyue.catalog import (  # noqa: E402
    DEFAULT_PLAN,
    TASK_IDS,
    TASKS,
    VERSION,
    canonical_key,
    default_options,
    normalize_options,
    public_catalog,
    summarize_options,
)
from lanyue.server import create_server  # noqa: E402
from lanyue.service import ConflictError, ValidationError, Workbench  # noqa: E402
from lanyue.storage import MAX_LOGS, MAX_RUNS, RETIRED, Storage  # noqa: E402


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not reached before timeout")


def summary(task_key, incoming=None):
    return summarize_options(TASKS[task_key], normalize_options(task_key, incoming or {}))


class WorkbenchCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lanyue-test-")
        self.data_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make_bench(self, **kwargs):
        return Workbench(self.data_dir, pace_seconds=kwargs.get("pace_seconds", {"fast": 0.01}))


class CatalogAndOptionTests(unittest.TestCase):
    def test_catalog_covers_all_original_switches(self):
        self.assertEqual(VERSION, "1.0")
        self.assertEqual(len(TASK_IDS), 102)
        self.assertEqual(
            list(DEFAULT_PLAN),
            ["RUN_VIP_GIFT", "RUN_MONTHCARD_REWARD", "RUN_FLUSHOU", "RUN_DEVOTE", "RUN_FOREST", "RUN_PET_TOWER"],
        )
        catalog = public_catalog()
        self.assertEqual(catalog["version"], "1.0")
        self.assertEqual(catalog["source_task_count"], 88)
        self.assertEqual(len(catalog["original_default_plan"]), 51)
        self.assertEqual(catalog["default_plan"], list(DEFAULT_PLAN))
        # 新增「日常补充」组（黑市灵魂日常、妖王帖免费抽取）；藏宝洞固定为日常第一行。
        self.assertEqual(
            [g["id"] for g in catalog["groups"]],
            ["daily-1", "daily-2", "growth-tasks", "daily-dungeons", "limited-events", "weekly", "extras"],
        )
        self.assertEqual([len(g["tasks"]) for g in catalog["groups"]], [15, 5, 20, 17, 33, 10, 2])
        self.assertEqual(catalog["groups"][0]["tasks"][0], "RUN_FUN_CARD_CAVE")
        self.assertEqual(catalog["groups"][-1]["tasks"], ["RUN_FUN_BLACK_MARKET", "RUN_FUN_MONSTER_CARD"])
        flattened = [key for group in catalog["groups"] for key in group["tasks"]]
        self.assertEqual(len(flattened), 102)
        self.assertEqual(len(set(flattened)), 102)
        self.assertEqual(set(flattened), set(TASK_IDS))
        configurable = [task["key"] for task in catalog["tasks"] if task["options"]]
        self.assertEqual(
            configurable,
            ["RUN_FUN_CARD_CAVE", "RUN_FLUSHOU", "RUN_FAIRY_REWARD", "RUN_FOREST", "RUN_PET_TOWER", "RUN_ELITE", "RUN_DEMON_TOWER", "RUN_HALO", "RUN_DEMON_TOWER2", "RUN_MANHUANG", "RUN_NIGHTMARE_SKY", "RUN_TEN", "RUN_ACCEPT_DAILY_TASKS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACT_DRAGON", "RUN_ACT_GM", "RUN_ACT_FIGHT_GM", "RUN_ACT_XWUKONG", "RUN_ACT_XYAOYAO", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XYANGJIAN", "RUN_ACT_XBAJIE", "RUN_ACT_XSHASENG", "RUN_ACT_XBAILONG", "RUN_NINE_TOWER", "RUN_SKY", "RUN_PET_PVE_DAILY", "RUN_STAR_MAZE", "RUN_CLOUD_LADDER", "RUN_THANKSGIVING_LOGIN", "RUN_BEAST_INVASION", "RUN_ANCIENT_FORMULA", "RUN_ELITE_STONE", "RUN_WANXIANG", "RUN_FREE_MAZE", "RUN_GROWTH_DUNGEON", "RUN_GROWTH_MANHUANG", "RUN_GROWTH_HALO", "RUN_GROWTH_DAN", "RUN_CELEBRATION", "RUN_WISH_POOL_REWARD", "RUN_HALO_SOLO", "RUN_ELITE_FREE", "RUN_ADVANCED_ELITE", "RUN_NIGHTMARE_FREE", "RUN_TIME_ENERGY", "RUN_FAIRY_FEED", "RUN_PET_COLLECT", "RUN_RIVER_ROB", "RUN_ACT_CHRISTMAS", "RUN_REBIRTH_TRIAL"],
        )
        short_labels = {
            "RUN_FUN_CARD_CAVE": ("藏宝洞 · 每日五次免费挑战", "藏宝洞免费挑战"),
            "RUN_DEMON_TOWER2": ("镇妖塔", "镇妖塔 · 免费挑战与灵符符魂领取"),
            "RUN_FREE_MAZE": ("造梦迷宫", "造梦迷宫 · 高通过率自由挑战与任务领奖"),
        }
        for task in catalog["tasks"]:
            self.assertTrue(task["rules"], task["key"])
            if task["key"] in short_labels:
                self.assertEqual((task["label"], task["original_name"]), short_labels[task["key"]])
            else:
                self.assertEqual(task["label"], task["original_name"])
            self.assertNotIn("summary", task, "lambda 不应被送进浏览器目录")
            self.assertTrue(TASKS[task["key"]]["note"])
            for option in task["options"]:
                self.assertIn("help", option)
                self.assertIn("visible_if", option)

    def test_legacy_aliases_resolve_to_original_keys(self):
        self.assertEqual(canonical_key("forest"), "RUN_FOREST")
        self.assertEqual(canonical_key("tower"), "RUN_DEMON_TOWER2")
        self.assertEqual(canonical_key("RUN_HALO"), "RUN_HALO")
        self.assertEqual(canonical_key("unrelated"), "unrelated")

    def test_default_summaries_are_plain_language(self):
        expected = {
            "RUN_FOREST": "自动扫荡（每次耗10能量） · 未通关先挑战 · 共享最多4次",
            "RUN_PET_TOWER": "今日剩余 → 可核实免费重置再一轮 · 全部可用",
            "RUN_ELITE": "碧玉径 起 · ≤10 关 · 体力<20停",
            "RUN_DEMON_TOWER2": "最高纪录层段（不切层） · 最多 1 轮",
            "RUN_MANHUANG": "单人版最高已通关 · 最多1轮 · 只领共享宝箱材料",
            "RUN_GROWTH_DUNGEON": "全部可推进主线任务 · 最多16场 · 逐次免费挑战并领官方奖励",
            "RUN_GROWTH_MANHUANG": "全部4项蛮荒成长任务 · 最多20场 · 只打单人版并领官方奖励",
            "RUN_GROWTH_DAN": "全部可安全完成的炼丹任务 · 仅用已有高阶材料置换缺口 · 不购买不升炉",
            "RUN_GROWTH_HALO": "全部可用奖励次数 · 只推进已接取成长任务 · 不花点券不补购",
            "RUN_WHITE_DRAGON": "仅领已达标单物品任务 · 不接取不补打不买次数",
            "RUN_CELEBRATION": "先领已完成任务积分 · 再领已解锁免费普通档 · 不补做不碰高级档",
            "RUN_TIME_ENERGY": "免费普通寻回时光能量 · 不双倍不花点券",
            "RUN_LANDING_NEW": "每日仅领当前一档 · 逐项核对物品入包 · 羽毛日暂不领",
            "RUN_FAIRY_FEED": "主副角色都喂养 · 全部可用次数 · 仅用灵魂不花点券",
            "RUN_PET_COLLECT": "全部到期档位 · 免费领取不双倍不重派",
            "RUN_ACCEPT_DAILY_TASKS": "全部可接取的精英日常（按编号顺序） · 用尽剩余接取额度",
            "RUN_DEMON_TOWER": "七星殿 · 3 次 · 扫荡 · 留币≥0",
            "RUN_HALO": "3 次 · 全翻",
            "RUN_FAIRY_REWARD": "先领已达标奖励 · 用现有幻兽免费刷新与派遣 · 不花点券",
            "RUN_FLUSHOU": "每项用完免费次数",
            "RUN_MONTHCARD_REWARD": "已开通才领 · 不续费",
        }
        for key, value in expected.items():
            with self.subTest(key=key):
                self.assertEqual(summary(key), value)

    def test_forest_manual_and_dependent_fields(self):
        raw = {"mode": "manual", "stage": "auto", "manual_limit": 6, "sweep_use_all": False}
        self.assertEqual(
            normalize_options("RUN_FOREST", raw),
            {"mode": "manual", "stage": "auto", "manual_limit": 6},
        )
        self.assertEqual(summary("RUN_FOREST", raw), "手打 · 自动选最高已开启关 · 最多 6 次")
        self.assertEqual(summary("RUN_FOREST", {"mode": "sweep", "sweep_use_all": False}), "自动扫荡（每次耗10能量） · 只扫 1 次")
        self.assertEqual(summary("RUN_FOREST", {"mode": "preview"}), "只看怪物和材料 · 不消耗次数")

    def test_pet_trial_variants(self):
        self.assertEqual(summary("RUN_PET_TOWER", {"rounds": "1"}), "只打今日剩余六关 · 全部可用")
        self.assertEqual(summary("RUN_PET_TOWER", {"rounds": "2"}), "今日剩余 → 可核实免费重置再一轮 · 全部可用")
        self.assertEqual(summary("RUN_PET_TOWER", {"rounds": "1", "times": "4"}), "只打今日剩余六关 · 本次最多4关")

    def test_elite_nightmare_tower_manhuang_variants(self):
        self.assertEqual(
            summary("RUN_ELITE", {"start": "30020", "max_stages": 5, "stamina_stop": "below10"}),
            "邀月廊 起 · ≤5 关 · 体力<10停",
        )
        manual = {"mode": "manual", "runs": 4, "fallback_manual": True, "coin_floor": 15}
        self.assertEqual(normalize_options("RUN_DEMON_TOWER", manual), {"stage": "40270", "runs": 4, "mode": "manual"})
        self.assertEqual(summary("RUN_DEMON_TOWER", manual), "七星殿 · 4 次 · 只手打")
        sweep = {"mode": "sweep", "runs": 4, "fallback_manual": True, "coin_floor": 15}
        self.assertEqual(summary("RUN_DEMON_TOWER", sweep), "七星殿 · 4 次 · 扫荡→手打 · 留币≥15")
        self.assertEqual(
            normalize_options("RUN_DEMON_TOWER", {"stage": "40260", "runs": 2, "mode": "manual", "coin_floor": 20}),
            {"stage": "40260", "runs": 2, "mode": "manual"},
        )
        self.assertEqual(summary("RUN_DEMON_TOWER2", {"rounds": "2"}), "最高纪录层段（不切层） · 最多 2 轮")
        self.assertEqual(summary("RUN_DEMON_TOWER2", {"layer": "1", "rounds": "2"}), "第 1–5 层 · 最多 2 轮")
        self.assertEqual(summary("RUN_MANHUANG", {"rounds": "2"}), "单人版最高已通关 · 最多2轮 · 只领共享宝箱材料")
        self.assertEqual(normalize_options("RUN_GROWTH_DUNGEON", {"task": "831001", "battles": "4"}),
                         {"task": "831001", "battles": "4"})
        self.assertEqual(summary("RUN_GROWTH_DUNGEON", {"task": "831001", "battles": "4"}),
                         "昆仑宫 · 最多4场 · 逐次免费挑战并领官方奖励")
        self.assertEqual(summary("RUN_GROWTH_MANHUANG", {"task": "all", "battles": "1"}),
                         "全部4项蛮荒成长任务 · 最多1场 · 只打单人版并领官方奖励")
        self.assertEqual(summary("RUN_HALO", {"runs": 4, "flip": "free"}), "4 次 · 只翻免费牌")
        self.assertEqual(summary("RUN_HALO", {"runs": 2, "flip": "none"}), "2 次 · 不翻牌")
        self.assertEqual(summary("RUN_FLUSHOU", {"mode": "once"}), "每项只打 1 次")

    def test_option_validation(self):
        bad_cases = [
            ("RUN_FOREST", "oops", "任务选项必须是一个对象"),
            ("RUN_FOREST", {"mode": "teleport"}, "不在可选范围"),
            ("RUN_FOREST", {"mode": "manual", "manual_limit": True}, "必须是数字"),
            ("RUN_FOREST", {"mode": "manual", "manual_limit": 1.5}, "必须是整数"),
            ("RUN_FOREST", {"mode": "manual", "manual_limit": 2147483648}, "1–2147483647"),
            ("RUN_FOREST", {"mode": "manual", "manual_limit": 0}, "1–2147483647"),
            ("RUN_FAIRY_REWARD", {"claim_first": "yes"}, "必须是开启或关闭"),
            ("RUN_HALO", {"flip": "all", "runs": "3"}, "必须是数字"),
        ]
        for task_key, incoming, message in bad_cases:
            with self.subTest(task_key=task_key, incoming=incoming):
                with self.assertRaises(ValueError) as ctx:
                    normalize_options(task_key, incoming)
                self.assertIn(message, str(ctx.exception))


class StorageAndPlanTests(WorkbenchCase):
    def test_bootstrap_defaults(self):
        state = self.make_bench().bootstrap()
        self.assertEqual(state["version"], "1.0")
        self.assertEqual(state["plan"], list(DEFAULT_PLAN))
        self.assertEqual(state["settings"], {"pace": "standard", "mode": "demo"})
        # 已停用入口（RETIRED）不再出现在 bootstrap 的 task_options；其余保留默认值。
        active = [key for key in TASK_IDS if key not in RETIRED]
        self.assertEqual(len(active), 90)
        self.assertEqual(len(state["task_options"]), len(active))
        for key in active:
            from lanyue.catalog import numeric_daily_options
            expected= numeric_daily_options(key,default_options(key)) if state.get('routine_scope',{}).get('active') else default_options(key)
            self.assertEqual(state["task_options"][key],expected,key)
        for key in set(TASK_IDS) & RETIRED:
            self.assertNotIn(key, state["task_options"])
        self.assertEqual(state["logs"], [])
        self.assertEqual(state["runs"], [])
        self.assertIsNone(state["active_run"])
        self.assertEqual(Storage(self.data_dir).snapshot()["schema"], 4)

    def test_plan_order_survives_restart_and_aliases_canonicalize(self):
        bench = self.make_bench()
        expected = ["RUN_FLUSHOU", "RUN_DEMON_TOWER2", "RUN_VIP_GIFT", "RUN_HALO"]
        result = bench.set_plan(["fulushou", "tower", "vip-gift", "halo"])
        self.assertEqual(result["plan"], expected)
        reloaded = self.make_bench().bootstrap()
        self.assertEqual(reloaded["plan"], expected)
        self.assertEqual(reloaded["settings"]["pace"], "standard")

    def test_plan_validation(self):
        bench = self.make_bench()
        for bad in (["vip-gift", "vip-gift"], ["forest", "RUN_FOREST"], ["unknown"], "vip-gift", [1], None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError) as ctx:
                    bench.set_plan(bad)
                self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(bench.bootstrap()["plan"], list(DEFAULT_PLAN))

    def test_settings_validation_and_persistence(self):
        bench = self.make_bench()
        updated = bench.update_settings({"pace": "slow"})
        self.assertEqual(updated["settings"]["pace"], "slow")
        self.assertEqual(self.make_bench().bootstrap()["settings"]["pace"], "slow")
        for bad in ("turbo", None, 1):
            with self.assertRaises(ValidationError):
                bench.update_settings({"pace": bad})
        with self.assertRaises(ValidationError):
            bench.update_settings({"theme": "dark"})
        with self.assertRaises(ValidationError):
            bench.update_settings(["slow"])

    def test_task_options_persist_and_normalize(self):
        bench = self.make_bench()
        updated = bench.set_task_options("forest", {
            "mode": "manual", "stage": "auto", "manual_limit": 6,
            "sweep_use_all": False, "ignored": "x",
        })
        expected = {"mode": "manual", "stage": "auto", "manual_limit": 6}
        self.assertEqual(updated["task_options"]["RUN_FOREST"], expected)
        self.assertEqual(updated["task_options"]["RUN_PET_TOWER"], default_options("RUN_PET_TOWER"))
        reloaded = self.make_bench().bootstrap()
        self.assertEqual(reloaded["task_options"]["RUN_FOREST"], expected)
        swept = bench.set_task_options("RUN_FOREST", {"mode": "sweep", "sweep_use_all": False})
        self.assertEqual(swept["task_options"]["RUN_FOREST"], {"mode": "sweep", "sweep_use_all": False})
        for key, bad in (
            ("RUN_FOREST", {"mode": "x"}),
            ("RUN_FOREST", {"mode": "manual", "manual_limit": -99}),
            ("RUN_FAIRY_REWARD", {"claim_first": 1}),
            ("not-a-task", {}),
        ):
            with self.subTest(key=key, bad=bad):
                with self.assertRaises(ValidationError) as ctx:
                    bench.set_task_options(key, bad)
                self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(ValidationError):
            bench.set_task_options("RUN_FOREST", ["manual"])
        # Fixed-strategy tasks accept an empty no-op payload without inventing options.
        fixed = bench.set_task_options("RUN_VIP_GIFT", {})
        self.assertEqual(fixed["task_options"]["RUN_VIP_GIFT"], {})

    def test_v02_state_migrates_to_original_keys(self):
        legacy = {
            "schema": 2,
            "plan": ["vip-gift", "arena", "alliance", "forest", "pet-trial", "RUN_HALO"],
            "settings": {"pace": "slow"},
            "task_options": {"forest": {"mode": "manual", "manual_limit": 7}, "halo": {"runs": 3, "flip": "broken"}},
            "logs": [{"id": "old", "ts": "2026-12-19T09:00:00.000Z", "level": "info", "message": "旧日志"}],
            "runs": [{"id": "old-run", "status": "completed", "tasks": [{"key": "forest"}]}],
        }
        (self.data_dir / "state.json").write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        state = Storage(self.data_dir).snapshot()
        self.assertEqual(state["schema"], 4)
        self.assertEqual(state["plan"], ["RUN_VIP_GIFT", "RUN_DEVOTE", "RUN_FOREST", "RUN_PET_TOWER", "RUN_HALO"])
        self.assertEqual(state["settings"]["pace"], "slow")
        self.assertEqual(state["task_options"]["RUN_FOREST"], {"mode": "manual", "stage": "auto", "manual_limit": 7})
        # One damaged strategy resets only itself; all other tasks remain usable.
        self.assertEqual(state["task_options"]["RUN_HALO"], default_options("RUN_HALO"))
        self.assertEqual(len(state["task_options"]), len(TASK_IDS))  # 原始快照保留全部 98 项，停用项只在展示/保存方案时过滤
        self.assertEqual(state["logs"][0]["message"], "旧日志")
        self.assertEqual(state["runs"][0]["id"], "old-run")

    def test_corrupt_state_file_falls_back_to_defaults(self):
        (self.data_dir / "state.json").write_text("{not valid json", encoding="utf-8")
        state = Storage(self.data_dir).snapshot()
        self.assertEqual(state["plan"], list(DEFAULT_PLAN))
        self.assertEqual(len(state["task_options"]), len(TASK_IDS))  # 原始快照保留全部 98 项，停用项只在展示/保存方案时过滤


class RunLifecycleTests(WorkbenchCase):
    def test_run_records_saved_strategies_in_order(self):
        bench = self.make_bench(pace_seconds={"fast": 0.012})
        plan = ["RUN_FLUSHOU", "RUN_FOREST", "RUN_HALO", "RUN_MANHUANG"]
        bench.set_plan(["fulushou", "forest", "halo", "manhuang"])
        bench.update_settings({"pace": "fast"})
        bench.set_task_options("RUN_FOREST", {"mode": "manual", "stage": "auto", "manual_limit": 6})
        bench.set_task_options("RUN_HALO", {"runs": 4, "flip": "free"})
        bench.set_task_options("RUN_MANHUANG", {"rounds": "2"})
        started = bench.start_run()
        active = started["active_run"]
        self.assertIsNotNone(active)
        self.assertEqual(active["status"], "running")
        self.assertEqual(active["mode"], "local_demo")
        self.assertEqual([t["key"] for t in active["tasks"]], plan)
        self.assertEqual(
            [t["summary"] for t in active["tasks"]],
            ["每项用完免费次数", "手打 · 自动选最高已开启关 · 最多 6 次", "4 次 · 只翻免费牌", "单人版最高已通关 · 最多2轮 · 只领共享宝箱材料"],
        )
        self.assertEqual(active["tasks"][1]["options"], {"mode": "manual", "stage": "auto", "manual_limit": 6})

        def completed_snapshot():
            snapshot = bench.bootstrap()
            return snapshot if snapshot["active_run"] is None and snapshot["runs"] else None

        finished = wait_until(completed_snapshot)
        run = finished["runs"][0]
        self.assertEqual(run["status"], "completed")
        self.assertEqual((run["completed"], run["total"]), (4, 4))
        self.assertEqual([t["status"] for t in run["tasks"]], ["done"] * 4)
        self.assertIsNotNone(run["ended_at"])
        self.assertEqual(run["tasks"][1]["summary"], "手打 · 自动选最高已开启关 · 最多 6 次")
        self.assertEqual(run["tasks"][2]["options"], {"runs": 4, "flip": "free"})
        self.assertEqual(self.make_bench().bootstrap()["runs"][0]["id"], run["id"])
        messages = [line["message"] for line in finished["logs"]]
        self.assertEqual(messages[0], "[演练] 开始本地演练，共 4 项。")
        self.assertIn("[演练] 正在执行：神兽森林｜手打 · 自动选最高已开启关 · 最多 6 次", messages)
        self.assertIn("[演练] 已完成：十绝阵（4 次 · 只翻免费牌）", messages)
        self.assertEqual(messages[-1], "[演练] 本地演练完成：4 项全部走完。")
        self.assertEqual(len(messages), 2 * len(plan) + 2)
        self.assertEqual(finished["settings"]["pace"], "fast")

    def test_original_default_plan_can_run_and_fixed_task_keeps_summary(self):
        bench = self.make_bench(pace_seconds={"fast": 0.012})
        original = public_catalog()["original_default_plan"]
        self.assertEqual(len(original), 51)
        self.assertTrue(all(key in TASKS for key in original))
        bench.set_plan(["RUN_MONTHCARD_REWARD"])
        self.assertEqual(summary("RUN_MONTHCARD_REWARD"), "已开通才领 · 不续费")
        self.assertEqual(bench.bootstrap()["task_options"]["RUN_MONTHCARD_REWARD"], {})
        bench.start_run()
        def completed():
            snapshot = bench.bootstrap()
            return snapshot if snapshot["active_run"] is None and snapshot["runs"] else None

        finished = wait_until(completed)
        self.assertEqual(finished["runs"][0]["tasks"][0]["summary"], "已开通才领 · 不续费")
        self.assertEqual(finished["runs"][0]["total"], 1)

    def test_single_task_run_only_executes_subset_and_preserves_saved_plan(self):
        bench = self.make_bench(pace_seconds={"fast": 0.012})
        saved_plan = ["RUN_VIP_GIFT", "RUN_FOREST", "RUN_HALO", "RUN_MANHUANG"]
        bench.set_plan(saved_plan)
        bench.update_settings({"pace": "fast"})
        bench.set_task_options("RUN_FOREST", {"mode": "manual", "stage": "auto", "manual_limit": 6})
        before = bench.bootstrap()
        started = bench.start_run(["forest"])
        active = started["active_run"]
        self.assertEqual(active["selection"], "single")
        self.assertEqual(active["total"], 1)
        self.assertEqual([t["key"] for t in active["tasks"]], ["RUN_FOREST"])
        self.assertEqual(active["tasks"][0]["options"], {"mode": "manual", "stage": "auto", "manual_limit": 6})
        self.assertEqual(started["plan"], saved_plan)
        self.assertEqual(started["task_options"], before["task_options"])
        finished = wait_until(lambda: (lambda s: s if s["active_run"] is None and s["runs"] else None)(bench.bootstrap()))
        run = finished["runs"][0]
        self.assertEqual((run["status"], run["selection"], run["completed"], run["total"]), ("completed", "single", 1, 1))
        self.assertEqual([t["key"] for t in run["tasks"]], ["RUN_FOREST"])
        self.assertEqual(run["tasks"][0]["status"], "done")
        self.assertEqual(finished["plan"], saved_plan)
        self.assertEqual(finished["task_options"]["RUN_FOREST"], {"mode": "manual", "stage": "auto", "manual_limit": 6})
        messages = [line["message"] for line in finished["logs"]]
        self.assertIn("[演练] 本次仅演练单项：神兽森林；今日计划中的其他项目不会运行。", messages[0])
        self.assertFalse(any("十绝阵" in msg or "蛮荒" in msg or "VIP" in msg.upper() for msg in messages))
        self.assertEqual(len([msg for msg in messages if msg.startswith("[演练] 已完成：")]), 1)

    def test_single_task_run_rejects_invalid_or_unselected_keys(self):
        bench = self.make_bench()
        saved_plan = ["RUN_VIP_GIFT", "RUN_FOREST"]
        bench.set_plan(saved_plan)
        for bad in ([], None, "RUN_FOREST", {"key": "RUN_FOREST"}, [1], [""],
                    ["RUN_HALO"], ["RUN_FOREST", "RUN_FOREST"], ["forest", "RUN_FOREST"],
                    ["RUN_FOREST", "RUN_HALO"]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError) as ctx:
                    bench.start_run(bad)
                self.assertEqual(ctx.exception.status, 400)
                self.assertIsNone(bench.bootstrap()["active_run"])
        self.assertEqual(bench.bootstrap()["plan"], saved_plan)
        self.assertEqual(bench.bootstrap()["runs"], [])

    def test_empty_plan_cannot_start(self):
        bench = self.make_bench()
        bench.set_plan([])
        with self.assertRaises(ValidationError) as ctx:
            bench.start_run()
        self.assertEqual(ctx.exception.status, 400)
        self.assertIsNone(bench.bootstrap()["active_run"])

    def test_running_plan_and_options_are_locked_and_stop_is_recorded(self):
        bench = self.make_bench(pace_seconds={"standard": 0.25})
        bench.set_plan(["RUN_VIP_GIFT", "RUN_DEVOTE", "RUN_FOREST"])
        bench.start_run()
        try:
            for operation in (
                lambda: bench.set_plan(["RUN_HALO"]),
                lambda: bench.update_settings({"pace": "fast"}),
                lambda: bench.set_task_options("RUN_FOREST", {"mode": "manual"}),
                lambda: bench.set_task_options("RUN_VIP_GIFT", {}),
                bench.clear_logs,
                bench.clear_runs,
                bench.start_run,
            ):
                with self.assertRaises(ConflictError) as ctx:
                    operation()
                self.assertEqual(ctx.exception.status, 409)
        finally:
            stopped = bench.stop_run()
        self.assertIsNone(stopped["active_run"])
        self.assertEqual(len(stopped["runs"]), 1)
        run = stopped["runs"][0]
        self.assertEqual(run["status"], "stopped")
        self.assertEqual(run["total"], 3)
        self.assertIn(run["completed"], (0, 1, 2))
        statuses = [t["status"] for t in run["tasks"]]
        self.assertEqual(statuses[: run["completed"]], ["done"] * run["completed"])
        if run["completed"] < run["total"]:
            self.assertEqual(statuses[run["completed"]], "stopped")
        self.assertTrue(all(status == "pending" for status in statuses[run["completed"] + 1 :]))
        self.assertIn("已手动停止", stopped["logs"][-1]["message"])
        bench.set_plan(["RUN_HALO"])
        bench.set_task_options("RUN_HALO", {"runs": 2, "flip": "none"})
        cleared = bench.clear_logs()
        self.assertEqual(cleared["logs"], [])
        self.assertEqual(len(bench.clear_runs()["runs"]), 0)
        again = bench.start_run()
        self.assertEqual([t["key"] for t in again["active_run"]["tasks"]], ["RUN_HALO"])
        wait_until(lambda: bench.bootstrap()["active_run"] is None and bench.bootstrap()["runs"])
        self.assertEqual(bench.bootstrap()["runs"][0]["tasks"][0]["summary"], "2 次 · 不翻牌")

    def test_stop_when_idle_is_a_noop(self):
        bench = self.make_bench()
        self.assertEqual(bench.stop_run()["plan"], list(DEFAULT_PLAN))
        self.assertEqual(bench.bootstrap()["runs"], [])


class StorageLimitTests(WorkbenchCase):
    def test_logs_and_runs_are_capped(self):
        storage = Storage(self.data_dir)
        for index in range(MAX_LOGS + 5):
            storage.append_log("info", f"line-{index}")
        logs = storage.snapshot()["logs"]
        self.assertEqual(len(logs), MAX_LOGS)
        self.assertEqual(logs[0]["message"], "line-5")
        self.assertEqual(logs[-1]["message"], f"line-{MAX_LOGS + 4}")
        for index in range(MAX_RUNS + 3):
            storage.save_run({"id": f"run-{index}", "status": "completed"})
        runs = storage.snapshot()["runs"]
        self.assertEqual(len(runs), MAX_RUNS)
        self.assertEqual(runs[0]["id"], f"run-{MAX_RUNS + 2}")
        self.assertEqual(runs[-1]["id"], "run-3")


class HttpTests(WorkbenchCase):
    def setUp(self):
        super().setUp()
        # Keep the local demo run active across the immediately following
        # conflict requests. At 12 ms per task it could finish between HTTP
        # round trips under load, making the conflict assertion flaky.
        self.server = create_server(host="127.0.0.1", port=0, data_dir=self.data_dir, pace_seconds={"fast": 0.4})
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        super().tearDown()

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"} if data is not None else {})
        with urlopen(req, timeout=3) as response:
            return response.status, dict(response.headers), json.loads(response.read())

    def request_error(self, method, path, body=None):
        with self.assertRaises(HTTPError) as ctx:
            self.request(method, path, body)
        return ctx.exception.code, json.loads(ctx.exception.read())

    def test_static_assets_are_local_and_guarded(self):
        for path, marker in (
            ("/", "懒月工作台"),
            ("/styles.css", ".app-shell"),
            ("/app.js", "/api/task-options/"),
            ("/favicon.svg", "<svg"),
        ):
            with self.subTest(path=path):
                with urlopen(self.base + path, timeout=3) as response:
                    text = response.read().decode("utf-8")
                    self.assertEqual(response.status, 200)
                    self.assertIn(marker, text)
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
        code, error = self.request_error("GET", "/../data/state.json")
        self.assertEqual((code, error["error"]["code"]), (404, "not_found"))

    def test_api_roundtrip_and_strategy_snapshot(self):
        status, headers, initial = self.request("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(initial["version"], "1.0")
        self.assertEqual(len(initial["catalog"]["tasks"]), 102)
        self.assertIsNone(initial["active_run"])
        _, _, updated = self.request("PUT", "/api/plan", {"plan": ["forest", "nightmare", "halo"]})
        self.assertEqual(updated["plan"], ["RUN_FOREST", "RUN_DEMON_TOWER", "RUN_HALO"])
        _, _, updated = self.request("PATCH", "/api/settings", {"pace": "fast"})
        self.assertEqual(updated["settings"]["pace"], "fast")
        _, _, updated = self.request("PUT", "/api/task-options/forest", {"options": {"mode": "manual", "stage": "auto", "manual_limit": 3}})
        self.assertEqual(updated["task_options"]["RUN_FOREST"], {"mode": "manual", "stage": "auto", "manual_limit": 3})
        _, _, updated = self.request(
            "PUT", "/api/task-options/RUN_DEMON_TOWER",
            {"options": {"stage": "40260", "runs": 2, "mode": "manual", "coin_floor": 20}},
        )
        self.assertEqual(updated["task_options"]["RUN_DEMON_TOWER"], {"stage": "40260", "runs": 2, "mode": "manual"})
        for method, path, body, code in (
            ("PUT", "/api/plan", {"plan": ["nope"]}, "validation_error"),
            ("PATCH", "/api/settings", {"pace": "slowest"}, "validation_error"),
            ("PUT", "/api/task-options/forest", {"options": {"mode": "teleport"}}, "validation_error"),
            ("PUT", "/api/task-options/unknown", {"options": {}}, "validation_error"),
            ("PUT", "/api/unknown", {}, "not_found"),
        ):
            err_code, error = self.request_error(method, path, body)
            self.assertEqual((err_code, error["error"]["code"]), (400 if code == "validation_error" else 404, code))
        _, _, started = self.request("POST", "/api/runs", {})
        self.assertEqual(started["active_run"]["status"], "running")
        summaries = [t["summary"] for t in started["active_run"]["tasks"]]
        self.assertEqual(summaries[0], "手打 · 自动选最高已开启关 · 最多 3 次")
        self.assertTrue(summaries[1].endswith("2 次 · 只手打"), summaries[1])
        self.assertEqual(summaries[2], "3 次 · 全翻")
        code, error = self.request_error("POST", "/api/runs", {})
        self.assertEqual((code, error["error"]["code"]), (409, "conflict"))
        code, error = self.request_error("PUT", "/api/task-options/RUN_HALO", {"options": {"runs": 5}})
        self.assertEqual((code, error["error"]["code"]), (409, "conflict"))
        wait_until(lambda: self.request("GET", "/api/bootstrap")[2]["active_run"] is None)
        _, _, finished = self.request("GET", "/api/bootstrap")
        self.assertEqual(finished["runs"][0]["status"], "completed")
        self.assertEqual(finished["runs"][0]["completed"], 3)
        self.assertEqual(finished["runs"][0]["tasks"][1]["options"], {"stage": "40260", "runs": 2, "mode": "manual"})
        self.assertIn("神兽森林｜手打 · 自动选最高已开启关 · 最多 3 次", finished["logs"][1]["message"])
        self.assertIn("本地演练完成", finished["logs"][-1]["message"])
        _, _, cleared = self.request("DELETE", "/api/logs")
        self.assertEqual(cleared["logs"], [])
        _, _, cleared = self.request("DELETE", "/api/runs")
        self.assertEqual(cleared["runs"], [])

    def test_single_run_api_is_an_explicit_subset_and_never_changes_the_plan(self):
        saved_plan = ["RUN_VIP_GIFT", "RUN_FOREST", "RUN_HALO"]
        self.request("PUT", "/api/plan", {"plan": saved_plan})
        self.request("PATCH", "/api/settings", {"pace": "fast"})
        updated = self.request("PUT", "/api/task-options/forest", {"options": {"mode": "manual", "stage": "auto", "manual_limit": 3}})[2]
        saved_options = updated["task_options"]
        for bad in (None, [], "RUN_FOREST", ["RUN_MANHUANG"], ["RUN_FOREST", "RUN_FOREST"]):
            with self.subTest(bad=bad):
                code, error = self.request_error("POST", "/api/runs", {"task_keys": bad})
                self.assertEqual((code, error["error"]["code"]), (400, "validation_error"))
        self.assertEqual(self.request("GET", "/api/bootstrap")[2]["runs"], [])
        # Use an explicit gate rather than expecting two HTTP calls to finish
        # before the 400 ms demonstration run on a busy machine.
        from unittest.mock import patch
        gate = threading.Event()
        worker = self.server.workbench._run_worker
        def paused(*args):
            gate.wait(5)
            return worker(*args)
        try:
            with patch.object(self.server.workbench, "_run_worker", side_effect=paused):
                _, _, started = self.request("POST", "/api/runs", {"task_keys": ["forest"]})
                active = started["active_run"]
                self.assertEqual(active["mode"], "local_demo")
                self.assertEqual(active["selection"], "single")
                self.assertEqual((active["total"], [t["key"] for t in active["tasks"]]), (1, ["RUN_FOREST"]))
                self.assertEqual(active["tasks"][0]["summary"], "手打 · 自动选最高已开启关 · 最多 3 次")
                self.assertEqual(started["plan"], saved_plan)
                self.assertEqual(started["task_options"], saved_options)
                code, error = self.request_error("POST", "/api/runs", {"task_keys": ["RUN_VIP_GIFT"]})
                self.assertEqual((code, error["error"]["code"]), (409, "conflict"))
        finally:
            gate.set()
        finished = wait_until(lambda: (lambda s: s if s["active_run"] is None and s["runs"] else None)(self.request("GET", "/api/bootstrap")[2]))
        self.assertEqual((finished["runs"][0]["status"], finished["runs"][0]["selection"]), ("completed", "single"))
        self.assertEqual([t["key"] for t in finished["runs"][0]["tasks"]], ["RUN_FOREST"])
        self.assertEqual(finished["plan"], saved_plan)
        self.assertEqual(finished["task_options"], saved_options)
        self.assertIn("本次仅演练单项：神兽森林", finished["logs"][0]["message"])

    def test_host_header_must_be_loopback(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.putrequest("GET", "/api/bootstrap", skip_host=True)
            conn.putheader("Host", "evil.example")
            conn.endheaders()
            response = conn.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(response.status, 400)
            self.assertEqual(payload["error"]["code"], "bad_request")
        finally:
            conn.close()

    def test_body_limit_and_json_type(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request("PUT", "/api/plan", body=b"[]", headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(response.status, 400)
            self.assertEqual(payload["error"]["code"], "bad_request")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
