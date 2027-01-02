"""Only known missing model inputs may fall back; unexpected model errors stop loudly."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "engine" / "core", ROOT / ".deps", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import union_boss  # noqa: E402
import world_boss  # noqa: E402
import world_boss_model as model  # noqa: E402
from test_boss_output_upload import _Flow  # noqa: E402


def no_random(*_args, **_kwargs):
    raise AssertionError("非预期的模型异常不得调用随机输出")


class ModelInputClassificationTests(unittest.TestCase):
    def setUp(self):
        self.old_dir = model._CONFIG_DIR
        self.old_tables = dict(model._TABLES)

    def tearDown(self):
        model._CONFIG_DIR = self.old_dir
        model._TABLES.clear()
        model._TABLES.update(self.old_tables)

    def test_missing_panel_atk_is_a_known_unavailable_input(self):
        with self.assertRaises(model.ModelUnavailable) as caught:
            model.WorldBossModel({"p1": {"level": 170}, "p2": {}}, 960101)
        self.assertIn("atk", str(caught.exception))

    def test_missing_config_directory_is_a_known_unavailable_input(self):
        model._CONFIG_DIR = None
        model._TABLES.clear()
        with patch.object(model.Path, "glob", return_value=iter(())):
            with self.assertRaises(model.ModelUnavailable) as caught:
                model.WorldBossModel({"p1": {"atk": 100, "level": 170}}, 960101)
        self.assertIn("缺少客户端模型配置目录", str(caught.exception))

    def test_missing_required_table_is_a_known_unavailable_input(self):
        model._TABLES.clear()
        with tempfile.TemporaryDirectory() as folder:
            model._CONFIG_DIR = Path(folder)
            with self.assertRaises(model.ModelUnavailable) as caught:
                model._table("Equipment")
        self.assertIn("Equipment.json", str(caught.exception))

    def test_corrupt_config_is_not_reclassified_as_missing(self):
        model._TABLES.clear()
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "Equipment.json").write_text("{broken", encoding="utf-8")
            model._CONFIG_DIR = Path(folder)
            with self.assertRaises(json.JSONDecodeError) as caught:
                model.WorldBossModel({"p1": {"atk": 100, "level": 170}}, 960101)
        self.assertNotIsInstance(caught.exception, model.ModelUnavailable)

    def test_panel_format_error_is_not_swallowed_or_replaced_by_raw_panel(self):
        model._TABLES.clear()
        with tempfile.TemporaryDirectory() as folder:
            # Stop at the malformed character level before any optional configuration is needed.
            Path(folder, "Equipment.json").write_text("{}", encoding="utf-8")
            model._CONFIG_DIR = Path(folder)
            with self.assertRaises(ValueError):
                model.build_panel({"p1": {"atk": 100, "level": "bad-level"}})


class _FakeModel:
    REPORT_INTERVAL = 0.01
    panel = {"atk": 100}
    boss_level = 1
    crit_rate = 0.0
    crit_mult = 1.0

    def summary(self):
        return "fixture"

    def skill_lines(self):
        return []

    def alive_seconds(self):
        return 10

    def choose(self, _now):
        return 1

    def cast(self, *_args):
        return 1, 0.01

    def reset_after_revive(self):
        return None


class BossFallbackBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def _entry_union(self, _flow=None):
        return {"uid": "fixture", "league": {"leagueId": "fixture", "leagueName": "测试联盟"},
                "info": {"p1": {"level": 1}, "power": 2500000}}

    def _world(self, *, flow=None, **patches):
        flow = flow or _Flow("世界")
        log = io.StringIO()
        with patch.object(world_boss, "_connect", return_value=flow), \
             patch.object(world_boss, "_entry", side_effect=flow.entry):
            with contextlib.redirect_stdout(log):
                result = world_boss.run(boss_id=960101, expected_dps=12000,
                                        real_damage=True, max_seconds=3, **patches)
        return result, flow, log.getvalue()

    def _union(self, *, flow=None, **patches):
        flow = flow or _Flow("联盟")
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            result = union_boss.run(level=0, expected_dps=12000, real_damage=True,
                                    max_seconds=3, connector=lambda: flow,
                                    entry=self._entry_union, **patches)
        return result, flow, log.getvalue()

    def _assert_model_failure(self, caught, flow, stage, error_type, detail):
        text = str(caught.exception)
        self.assertIsInstance(caught.exception, model.ModelFailure)
        self.assertIn("面板估算模型" + stage + "异常", text)
        self.assertIn(error_type, text)
        self.assertIn(detail, text)
        self.assertIn("不改用随机输出", text)
        self.assertEqual(flow.sent, [])
        self.assertEqual(flow.disconnected, 1)

    def test_world_known_missing_input_still_uses_explicit_random_fallback(self):
        flow = _Flow("世界")
        with patch.object(world_boss, "WorldBossModel", side_effect=model.ModelUnavailable("缺少测试配置")), \
             patch.object(world_boss, "sample_expected_hurt", return_value=777) as sample, \
             patch.object(world_boss, "sample_hurt", side_effect=no_random):
            ok, flow, log = self._world(flow=flow)
        self.assertTrue(ok)
        self.assertEqual(flow.sent, [("世界", {"roomId": 11, "hurt": 777, "bossId": 960101})])
        self.assertEqual(flow.exit_calls, 1)
        sample.assert_called()
        self.assertIn("缺少必要数据", log)
        self.assertIn("缺少测试配置", log)
        self.assertIn("随机期望兜底", log)

    def test_world_auto_pick_known_missing_input_uses_documented_default_stage(self):
        with patch.object(world_boss, "build_panel", side_effect=model.ModelUnavailable("缺少测试配置")):
            boss_id, stage, ratio = world_boss.pick_boss({"p1": {"atk": 1}})
        stages = json.loads((ROOT / "engine" / "core" / "world_boss_stages.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(boss_id, 960101)
        self.assertEqual(stage, stages[0])
        self.assertEqual(ratio, 0.0)

    def test_world_auto_pick_unexpected_model_error_stops_instead_of_selecting_fallback(self):
        with patch.object(world_boss, "build_panel", side_effect=ValueError("坏装备字段")):
            with self.assertRaises(model.ModelFailure) as caught:
                world_boss.pick_boss({"p1": {"atk": 1}})
        self.assertIn("面板估算模型选档异常", str(caught.exception))
        self.assertIn("ValueError", str(caught.exception))
        self.assertIn("坏装备字段", str(caught.exception))

    def test_union_known_missing_input_still_uses_explicit_random_fallback(self):
        flow = _Flow("联盟")
        with patch.object(union_boss, "WorldBossModel", side_effect=model.ModelUnavailable("缺少测试配置")), \
             patch.object(union_boss, "sample_expected_hurt", return_value=888) as sample:
            ok, flow, log = self._union(flow=flow)
        self.assertTrue(ok)
        self.assertEqual(flow.sent, [("联盟", {"hurt": 888})])
        self.assertEqual(flow.exit_calls, 1)
        sample.assert_called()
        self.assertIn("缺少必要数据", log)
        self.assertIn("缺少测试配置", log)
        self.assertIn("随机期望兜底", log)

    def test_world_unexpected_constructor_error_stops_before_attack_or_random(self):
        flow = _Flow("世界")
        with patch.object(world_boss, "WorldBossModel", side_effect=RuntimeError("坏技能结构")), \
             patch.object(world_boss, "sample_expected_hurt", side_effect=no_random), \
             patch.object(world_boss, "sample_hurt", side_effect=no_random):
            with self.assertRaises(model.ModelFailure) as caught:
                self._world(flow=flow)
        self._assert_model_failure(caught, flow, "初始化", "RuntimeError", "坏技能结构")

    def test_world_summary_error_after_construction_is_not_a_fallback(self):
        flow = _Flow("世界")
        bad = _FakeModel()
        bad.summary = lambda: (_ for _ in ()).throw(ValueError("汇总字段错误"))
        with patch.object(world_boss, "WorldBossModel", return_value=bad), \
             patch.object(world_boss, "sample_expected_hurt", side_effect=no_random), \
             patch.object(world_boss, "sample_hurt", side_effect=no_random):
            with self.assertRaises(model.ModelFailure) as caught:
                self._world(flow=flow)
        self._assert_model_failure(caught, flow, "初始化检查", "ValueError", "汇总字段错误")

    def test_world_runtime_model_error_stops_without_fallback(self):
        flow = _Flow("世界")
        bad = _FakeModel()
        bad.choose = lambda _now: (_ for _ in ()).throw(RuntimeError("技能计算故障"))
        with patch.object(world_boss, "WorldBossModel", return_value=bad), \
             patch.object(world_boss, "sample_expected_hurt", side_effect=no_random), \
             patch.object(world_boss, "sample_hurt", side_effect=no_random):
            with self.assertRaises(model.ModelFailure) as caught:
                self._world(flow=flow)
        self._assert_model_failure(caught, flow, "运行", "RuntimeError", "技能计算故障")

    def test_union_unexpected_constructor_error_stops_before_attack_or_random(self):
        flow = _Flow("联盟")
        with patch.object(union_boss, "WorldBossModel", side_effect=ValueError("坏 Boss 等级")), \
             patch.object(union_boss, "sample_expected_hurt", side_effect=no_random):
            with self.assertRaises(model.ModelFailure) as caught:
                self._union(flow=flow)
        self._assert_model_failure(caught, flow, "初始化", "ValueError", "坏 Boss 等级")
        # 已进入联盟房间，异常后的清理仍只请求一次退出，不提交伤害。
        self.assertEqual(flow.exit_calls, 1)

    def test_union_runtime_model_error_stops_without_fallback(self):
        flow = _Flow("联盟")
        bad = _FakeModel()
        bad.choose = lambda _now: (_ for _ in ()).throw(model.ModelUnavailable("延迟错误也不得兜底"))
        # 联盟按真实经过时间提交模型伤害；用递增时钟确保进入首个伤害计算周期。
        clock = {"now": 1000.0}
        def tick():
            clock["now"] += 0.1
            return clock["now"]
        with patch.object(union_boss.time, "monotonic", side_effect=tick), \
             patch.object(union_boss, "WorldBossModel", return_value=bad), \
             patch.object(union_boss, "sample_expected_hurt", side_effect=no_random):
            with self.assertRaises(model.ModelFailure) as caught:
                self._union(flow=flow)
        self._assert_model_failure(caught, flow, "运行", "ModelUnavailable", "延迟错误也不得兜底")
        self.assertEqual(flow.exit_calls, 1)

    def test_worker_surfaces_specific_model_failure_but_fallback_has_no_terminal_error(self):
        from lanyue.pvp_original import _friendly
        detail = str(model.model_failure(ValueError("坏技能结构"), "初始化"))
        for kind, prefix in (("world", "[世界Boss]"), ("union", "[联盟Boss]")):
            with self.subTest(kind=kind):
                progress, reason = _friendly(kind, prefix + " 已停止：" + detail)
                self.assertIn("未改用随机伤害", progress)
                self.assertIn("ValueError", reason)
                self.assertIn("坏技能结构", reason)
                progress, reason = _friendly(kind, prefix + " 面板估算模型缺少必要数据（缺少客户端模型配置表：Equipment.json）；本次使用随机期望兜底")
                self.assertIn("缺少必要数据", progress)
                self.assertEqual(reason, "")


if __name__ == "__main__":
    unittest.main()
