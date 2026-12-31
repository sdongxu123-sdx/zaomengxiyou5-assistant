"""自选十殿／五毒与宝塔关卡：目录、配置落盘、内核预检，全部离线。"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import Request, urlopen

from lanyue import catalog
from lanyue.engine import LegacyEngine
from lanyue.server import create_server
from lanyue.service import ValidationError, Workbench

ROOT = Path(__file__).resolve().parents[1]


def _load_executor():
    core = ROOT / "engine" / "core"
    if str(core) not in sys.path:
        sys.path.insert(0, str(core))
    name = "lanyue_stage_executor_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, core / "daily_auto.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class FixtureEngine:
    def __init__(self, app_dir):
        self.app_dir = Path(app_dir)
        self.ready = True

    def status(self):
        return {"id": "fixture-builtin", "ready": True, "issues": [], "real_tasks": [],
                "read_only_tools": [], "controlled_actions": [], "account": None}


class CatalogSelectionTests(unittest.TestCase):
    def test_every_server_stage_is_offered_without_arbitrary_ids(self):
        executor = _load_executor()
        ten = catalog.TASKS["RUN_TEN"]
        tower = catalog.TASKS["RUN_NINE_TOWER"]
        ten_stage = next(o for o in ten["options"] if o["key"] == "stage")
        tower_stage = next(o for o in tower["options"] if o["key"] == "stage")
        ten_ids = {c["value"] for c in ten_stage["choices"] if c["value"] != "auto"}
        tower_ids = {c["value"] for c in tower_stage["choices"] if c["value"] != "auto"}
        self.assertEqual(ten_ids, {str(v) for v in executor._TEN})
        self.assertEqual(tower_ids, {str(v) for v in executor._NINE_POOL})
        self.assertEqual((len(ten_ids), len(tower_ids)), (15, 25))
        self.assertEqual(ten_stage["type"], "select")
        self.assertEqual(tower_stage["type"], "select")
        self.assertEqual(ten_stage["default"], "auto")
        self.assertEqual(tower_stage["default"], "auto")
        for task in (ten, tower):
            mode = next(o for o in task["options"] if o["key"] == "mode")
            self.assertEqual({c["value"] for c in mode["choices"]}, {"manual", "sweep"})
            self.assertEqual(mode["default"], "manual")
        ten_labels = {c["value"]: c["label"] for c in ten_stage["choices"]}
        tower_labels = {c["value"]: c["label"] for c in tower_stage["choices"]}
        self.assertIn("玄冥宫", ten_labels["400101"])
        self.assertIn("蚣之炼狱", ten_labels["401501"])
        self.assertIn("九宫玄塔九层", tower_labels["100091"])
        self.assertIn("精英九宫玄塔-第9层", tower_labels["100109"])
        self.assertIn("四象宝塔-多闻天王", tower_labels["100204"])
        self.assertIn("七宝玲珑塔-托塔天王·三", tower_labels["100303"])
        self.assertIn("免费共享≤3次", catalog.summarize_options(tower, {"stage": "100204", "mode": "manual"}))
        self.assertIn("四象宝塔-多闻天王", catalog.summarize_options(tower, {"stage": "100204", "mode": "manual"}))
        self.assertIn("速通扫荡（每次耗10能量）", catalog.summarize_options(ten, {"stage": "401501", "mode": "sweep"}))
        self.assertTrue(catalog.summarize_options(ten, {"stage": "auto", "mode": "manual"}).startswith("自动选关 · "))

    def test_normalization_accepts_known_stage_and_rejects_unlisted_or_wrong_type(self):
        normalized = catalog.normalize_options("RUN_NINE_TOWER", {"stage": "100303", "mode": "sweep"})
        self.assertEqual(normalized, {"stage": "100303", "mode": "sweep", "times": "all"})
        for bad in ("100012", "100092", 100303, "auto ", "100303;drop", ""):
            with self.assertRaises(ValueError):
                catalog.normalize_options("RUN_NINE_TOWER", {"stage": bad})
        for bad in ("401502", "500101", "manual", 401201, True):
            with self.assertRaises(ValueError):
                catalog.normalize_options("RUN_TEN", {"stage": bad})
        with self.assertRaises(ValueError):
            catalog.normalize_options("RUN_TEN", {"mode": "buy"})


class EngineConfigurationTests(unittest.TestCase):
    def test_validate_emits_exact_original_config_without_clobbering_other_tasks(self):
        with tempfile.TemporaryDirectory(prefix="lanyue-stage-config-") as tmp:
            engine = LegacyEngine(tmp, app_dir=ROOT, python_exe=sys.executable)
            plan = ["RUN_FOREST", "RUN_TEN", "RUN_NINE_TOWER"]
            options = {
                "RUN_FOREST": {"mode": "manual", "manual_limit": 4, "stage": "300101"},
                "RUN_TEN": {"stage": "401501", "mode": "sweep"},
                "RUN_NINE_TOWER": {"stage": "100303", "mode": "manual"},
            }
            config = engine.validate(plan, options)
            self.assertEqual(config["TEN_MODE"], "sweep")
            self.assertEqual(config["NINE_MODE"], "manual")
            self.assertEqual(config["STAGE_OVERRIDE"], {"forest": 300101, "ten": 401501, "nine": 100303})
            self.assertFalse(config["NIGHTMARE_CARD_PAID"])
            self.assertEqual(config["ARENA_PAID_EXTRA_TIMES"], 0)
            engine._prepare_run("run-fixture", plan, options, config)
            prepared = engine.root / "runs" / "run-fixture" / "runtime" / "gui_config.py"
            text = prepared.read_text(encoding="utf-8")
            self.assertIn("'TEN_MODE': 'sweep'", text)
            self.assertIn("'nine': 100303", text)
            self.assertIn("'ten': 401501", text)
            request = json.loads((engine.root / "runs" / "run-fixture" / "request.json").read_text(encoding="utf-8"))
            self.assertEqual(request["keys"], ["RUN_FOREST", "RUN_TEN", "RUN_NINE_TOWER"])
            self.assertEqual(request["task_options"]["RUN_TEN"]["stage"], "401501")

    def test_all_orders_keep_three_stage_selections(self):
        from itertools import permutations
        engine = LegacyEngine.__new__(LegacyEngine)
        options = {k: {"mode":"manual","stage":v} for k,v in (
            ("RUN_FOREST","300101"), ("RUN_TEN","401501"), ("RUN_NINE_TOWER","100303"))}
        for order in permutations(options):
            with self.subTest(plan=order):
                cfg = engine.validate(order, options)
                self.assertEqual(cfg["STAGE_OVERRIDE"], {"forest":300101,"ten":401501,"nine":100303})
        for bad in ("400101", "300113", True, None):
            with self.assertRaisesRegex(ValueError, "神兽森林"):
                engine.validate(["RUN_FOREST"], {"RUN_FOREST":{"mode":"manual","stage":bad}})

    def test_auto_keeps_none_and_bad_values_are_rejected(self):
        engine = LegacyEngine.__new__(LegacyEngine)
        config = engine.validate(["RUN_TEN", "RUN_NINE_TOWER"], {
            "RUN_TEN": {"stage": "auto", "mode": "manual"},
            "RUN_NINE_TOWER": {"stage": "auto", "mode": "sweep"},
        })
        self.assertEqual(config["STAGE_OVERRIDE"], {"forest": None, "ten": None, "nine": None})
        with self.assertRaisesRegex(ValueError, "真实关卡列表"):
            engine.validate(["RUN_TEN"], {"RUN_TEN": {"stage": "499999", "mode": "manual"}})
        with self.assertRaisesRegex(ValueError, "真实关卡列表"):
            engine.validate(["RUN_NINE_TOWER"], {"RUN_NINE_TOWER": {"stage": "100012", "mode": "manual"}})
        with self.assertRaisesRegex(ValueError, "只能是"):
            engine.validate(["RUN_TEN"], {"RUN_TEN": {"stage": "400101", "mode": "purchase"}})


class ExecutorPreflightTests(unittest.TestCase):
    """不连接服务器：替换路线函数，确认只抵达指定池的入口，非法选关零调用。"""

    @classmethod
    def setUpClass(cls):
        cls.executor = _load_executor()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-stage-core-")
        self.log = Path(self.tmp.name) / "drops.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_nine_manual_selected_tower_keeps_custom_mid_and_material_policy(self):
        m = self.executor
        calls = []
        def clear(*args, **kwargs):
            calls.append((args, kwargs))
            return 1, {"幻化石": 2}
        info = {"dungeon": {"100303": {"passNum": 1, "dailyCount": 0}}}
        with mock.patch.object(m, "STAGE_OVERRIDE", {"nine": 100303, "ten": None, "forest": None}), \
             mock.patch.object(m, "NINE_MODE", "manual"), mock.patch.object(m, "clear_dungeon", clear), \
             mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_nine_tower(object(), info)
        self.assertEqual(len(calls), 1)
        args, kwargs = calls[0]
        self.assertEqual(args[2], 100303)
        self.assertIn("自选", args[3])
        self.assertIs(args[4], False)
        self.assertEqual(kwargs["quota"], (m._NINE_POOL, 3))
        record = json.loads(self.log.read_text(encoding="utf-8"))
        self.assertIn("九宫玄塔-100303", record["drops"])

    def test_nine_auto_uses_actual_highest_cleared_and_sweep_uses_remaining(self):
        m = self.executor
        calls = []
        info = {"dungeon": {"100011": {"passNum": 1, "dailyCount": 2}, "100071": {"passNum": 2, "dailyCount": 1},
                            "100109": {"passNum": 0, "dailyCount": 0}}}
        def clear(*args, **kwargs):
            calls.append(("clear", args[2]))
            return 1, {}
        with mock.patch.object(m, "STAGE_OVERRIDE", {"nine": None, "ten": None, "forest": None}), \
             mock.patch.object(m, "NINE_MODE", "manual"), mock.patch.object(m, "clear_dungeon", clear), \
             mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_nine_tower(object(), info)
        self.assertEqual(calls, [("clear", 100071)])
        calls.clear()
        def sweep(*args, **kwargs):
            calls.append(("sweep", args[2], args[3]))
            return {}
        with mock.patch.object(m, "STAGE_OVERRIDE", {"nine": 100204, "ten": None, "forest": None}), \
             mock.patch.object(m, "NINE_MODE", "sweep"), mock.patch.object(m, "sweep_shared", sweep), \
             mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_nine_tower(object(), {"dungeon": {"100204": {"passNum": 1, "dailyCount": 1}}})
        self.assertEqual(calls, [("sweep", 100204, 2)])

    def test_nine_rejects_unknown_or_room_id_without_entering(self):
        m = self.executor
        forbidden = mock.Mock(side_effect=AssertionError("不得进入或查询"))
        for bad in (100012, 100092, 999999, "bad"):
            with self.subTest(bad=bad), \
                 mock.patch.object(m, "STAGE_OVERRIDE", {"nine": bad, "ten": None, "forest": None}), \
                 mock.patch.object(m, "NINE_MODE", "manual"), mock.patch.object(m, "clear_dungeon", forbidden), \
                 mock.patch.object(m, "sweep_shared", forbidden), mock.patch.object(m, "DROPS_LOG", str(self.log)):
                m.run_nine_tower(forbidden, {"dungeon": {}})
            forbidden.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_ten_selected_room_manual_and_sweep_dispatch_without_fallback(self):
        m = self.executor
        info = {"dungeon": {"401501": {"passNum": 1, "dailyCount": 0}, "401001": {"passNum": 3, "dailyCount": 0}},
                "sweepEnergy": 30}
        calls = []
        def clear(*args, **kwargs):
            calls.append(("clear", args[2], args[3], kwargs["quota"]))
            return 1, {"材料": 1}
        groups = [{"key": "ten", "stages": list(m._TEN), "shared": list(m._TEN), "max": 3,
                   "prefix": "十殿阎罗/五毒炼狱", "chest": False}]
        with mock.patch.object(m, "STAGE_OVERRIDE", {"ten": 401501, "nine": None, "forest": None}), \
             mock.patch.object(m, "TEN_MODE", "manual"), mock.patch.object(m, "RUN_TEN", True, create=True), \
             mock.patch.object(m, "RUN_ELITE", False), mock.patch.object(m, "FARM_GROUPS", groups), \
             mock.patch.object(m, "clear_dungeon", clear), mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_dungeons(object(), info)
        self.assertEqual(calls, [("clear", 401501, "十殿阎罗/五毒炼狱·401501(自选)", (m._TEN, 3))])
        calls.clear()
        def sweep(*args, **kwargs):
            calls.append(("sweep", args[2], args[3]))
            return {"材料": 1}
        with mock.patch.object(m, "STAGE_OVERRIDE", {"ten": 401201, "nine": None, "forest": None}), \
             mock.patch.object(m, "TEN_MODE", "sweep"), mock.patch.object(m, "RUN_TEN", True, create=True), \
             mock.patch.object(m, "RUN_ELITE", False), mock.patch.object(m, "FARM_GROUPS", groups), \
             mock.patch.object(m, "sweep_shared", sweep), mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_dungeons(object(), info)
        self.assertEqual(calls, [("sweep", 401201, 3)])
        record = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertTrue(any("401201(自选)" in label for label in record["drops"]))

    def test_ten_rejects_unlisted_with_zero_side_effects_and_auto_is_unchanged(self):
        m = self.executor
        forbidden = mock.Mock(side_effect=AssertionError("不得进入"))
        group = {"key": "ten", "stages": list(m._TEN), "shared": list(m._TEN), "max": 3,
                 "prefix": "十殿阎罗/五毒炼狱", "chest": False}
        for bad in (401502, 100101, 0, -1, "bad"):
            with self.subTest(bad=bad), \
                 mock.patch.object(m, "STAGE_OVERRIDE", {"ten": bad, "nine": None, "forest": None}), \
                 mock.patch.object(m, "RUN_TEN", True, create=True), mock.patch.object(m, "RUN_ELITE", False), \
                 mock.patch.object(m, "FARM_GROUPS", [group]), mock.patch.object(m, "clear_dungeon", forbidden), \
                 mock.patch.object(m, "sweep_shared", forbidden), mock.patch.object(m, "DROPS_LOG", str(self.log)):
                m.run_dungeons(forbidden, {"dungeon": {}})
            forbidden.assert_not_called()
        calls = []
        info = {"dungeon": {"400101": {"passNum": 4, "dailyCount": 1}, "400301": {"passNum": 2, "dailyCount": 2}}}
        def clear(*args, **kwargs):
            calls.append(args[2])
            return 1, {}
        with mock.patch.object(m, "STAGE_OVERRIDE", {"ten": None, "nine": None, "forest": None}), \
             mock.patch.object(m, "TEN_MODE", "manual"), mock.patch.object(m, "RUN_TEN", True, create=True), \
             mock.patch.object(m, "RUN_ELITE", False), mock.patch.object(m, "FARM_GROUPS", [group]), \
             mock.patch.object(m, "clear_dungeon", clear), mock.patch.object(m, "DROPS_LOG", str(self.log)):
            m.run_dungeons(object(), info)
        self.assertEqual(calls, [400301])  # 原有规则按 passNum>0 的最大关卡，而不是最大 ID 或最高战力。

    def test_real_sweep_route_blocks_unpassed_target_before_any_request(self):
        m = self.executor
        flow = mock.Mock()
        with mock.patch.object(m, "DROPS_LOG", str(self.log)):
            result = m.sweep_shared(flow, {"dungeon": {"401501": {"passNum": 0, "dailyCount": 0}}},
                                    401501, 3, "炼狱", list(m._TEN), 3)
        self.assertEqual(result, {})
        flow.request.assert_not_called()


class OptionPersistenceTests(unittest.TestCase):
    def test_task_options_survive_http_roundtrip_and_invalid_stage_is_400(self):
        old = __import__("os").environ.get("LANYUE_REAL_ONLY")
        with tempfile.TemporaryDirectory(prefix="lanyue-stage-http-") as tmp:
            engine = FixtureEngine(Path(tmp) / "core")
            bench = Workbench(Path(tmp) / "data", engine=engine)
            server = create_server("127.0.0.1", 0, data_dir=Path(tmp) / "http", engine=engine)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                def post(key, options):
                    req = Request(base + "/api/task-options/" + key,
                                  data=json.dumps({"options": options}).encode("utf-8"),
                                  headers={"Content-Type": "application/json"}, method="PUT")
                    with urlopen(req) as response:
                        return json.loads(response.read().decode("utf-8"))
                state = post("RUN_TEN", {"stage": "401401", "mode": "sweep"})
                self.assertEqual(state["version"], "1.0")
                # RUN_TEN/RUN_NINE_TOWER 的 times 默认 all（全部可用），规范化和保存都应携带。
                self.assertEqual(state["task_options"]["RUN_TEN"], {"stage": "401401", "mode": "sweep", "times": "all"})
                self.assertEqual(state["task_options"]["RUN_NINE_TOWER"], {"stage": "auto", "mode": "manual", "times": "all"})
                bench2 = Workbench(Path(tmp) / "http", engine=engine)
                self.assertEqual(bench2.bootstrap()["task_options"]["RUN_TEN"]["stage"], "401401")
                from urllib.error import HTTPError
                with self.assertRaises(HTTPError) as caught:
                    post("RUN_TEN", {"stage": "999999"})
                self.assertEqual(caught.exception.code, 400)
                self.assertNotIn("999999", caught.exception.read().decode("utf-8"))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
        if old is None:
            __import__("os").environ.pop("LANYUE_REAL_ONLY", None)
        else:
            __import__("os").environ["LANYUE_REAL_ONLY"] = old


if __name__ == "__main__":
    unittest.main()
