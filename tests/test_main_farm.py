import copy
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lanyue.farm import MainFarmRunner
from lanyue.query_engine import ReadOnlyQueryError
from lanyue.service import ConflictError, EngineNotReady, ValidationError


class _Storage:
    def __init__(self):
        self.logs = []

    def append_log(self, level, message, run_id=None, **metadata):
        self.logs.append((level, message))


class _Workbench:
    def __init__(self, root, core):
        self._lock = threading.RLock()
        self._query_ctx = None
        self._action_ctx = None
        self.storage = _Storage()
        bridge = root / "bridge.py"
        bridge.write_text("", encoding="utf-8")
        self.engine = SimpleNamespace(root=str(root), app_dir=Path(core), deps_dir=root,
                                      python_exe=sys.executable, bridge_script=bridge)

    def _active_public_locked(self):
        return None

    def _engine_status(self):
        return {"ready": True}

    def bootstrap(self):
        return {"version": "0.18.0", "farm": self.farm.snapshot()}


class _FakeProcess:
    scenario = "done"
    commands = []
    environments = []

    def __init__(self, command, **kwargs):
        self.__class__.commands.append(list(command))
        self.__class__.environments.append(dict(kwargs.get("env", {})))
        self.returncode = None
        self.terminated = threading.Event()
        self.stdout = iter(self._lines())

    def _lines(self):
        yield "[辅助信息] 不入库 token=farm-child-secret\n"
        if self.scenario == "done":
            yield "[一键刷图] 1/2 完成：地面掉落2件，passNum 1→1；token=farm-child-secret\n"
            yield "[一键刷图] 2/2 完成：地面掉落1件，passNum 1→1\n"
            yield "[一键刷图] 本批完成\n"
        elif self.scenario == "failed_partial":
            yield "[一键刷图] 1/2 完成：地面掉落2件，passNum 1→1\n"
            yield "[一键刷图] 已停止：模拟异常 token=farm-child-secret\n"
        elif self.scenario == "failed_first":
            yield "[一键刷图] 已停止：第一次副本失败 token=farm-child-secret\n"
        elif self.scenario == "missing_completion":
            yield "[一键刷图] 2/2 完成：passNum 1→2\n"
        elif self.scenario in ("blocked", "stubborn"):
            self.terminated.wait(3)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.scenario=="stubborn" and self.returncode is None and timeout is not None:
            import subprocess
            raise subprocess.TimeoutExpired("fixture",timeout)
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        if self.scenario=="stubborn":return
        self.returncode = -15
        self.terminated.set()

    def kill(self):
        self.returncode=-9
        self.terminated.set()


class _ProgressProbe:
    """Stands in for the audited read-only runner; never contacts a game."""

    def __init__(self, result=None, error=None):
        self.calls = []
        self.result = result
        self.error = error
        self.gate = None
        self.entered = threading.Event()

    def run(self, query_id, request_id, cancel):
        self.calls.append(query_id)
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(3)
        if self.error is not None:
            raise self.error
        return self.result


def progress_snapshot(passed=(1, 2), status=1):
    return {"slot": 0, "slot_status": status, "stages": [
        {"mid": mid, "name": f"测试主线{mid}", "passNum": 2 if mid in passed else 0}
        for mid in range(1, 82)
    ]}


class MainFarmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = Path(__file__).resolve().parents[1] / "engine" / "core"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.wb = _Workbench(self.root, self.core)
        self.wb.farm = MainFarmRunner(self.wb)
        self.runner = self.wb.farm
        _FakeProcess.commands = []
        _FakeProcess.environments = []
        _FakeProcess.scenario = "done"
        self.patcher = patch("lanyue.farm.subprocess.Popen", _FakeProcess)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def payload(self, **changes):
        value = {"confirm": True, "mid": 1, "times": 2, "progress": "keep", "loot": "small",
                 "base_seconds": 0.1, "boss_seconds": 0.2, "round_seconds": 0.3, "allow_supplies": False}
        value.update(changes)
        return value

    def settle(self):
        deadline = time.time() + 3
        while time.time() < deadline:
            snap = self.runner.snapshot()
            if snap["status"] != "running":
                return snap
            time.sleep(0.01)
        self.fail("fake farm process did not settle")

    def test_worker_inherits_only_local_session_marker_and_rejects_revocation(self):
        folder = self.root / "local-session"
        folder.mkdir()
        token = "a" * 32
        (folder / "current").write_text(token, encoding="ascii")
        with patch.dict(os.environ, {"LANYUE_PLAY_SESSION_DIR": str(folder),
                                     "LANYUE_PLAY_SESSION_TOKEN": token,
                                     "UNRELATED_TOKEN": "sensitive", "ZM5_PASSWORD": "sensitive",
                                     "UNRELATED_COOKIE": "sensitive", "UNRELATED_SECRET": "sensitive"}):
            self.runner.start(self.payload())
            self.settle()
        env = _FakeProcess.environments[-1]
        self.assertEqual(env["LANYUE_PLAY_SESSION_DIR"], str(folder))
        self.assertEqual(env["LANYUE_PLAY_SESSION_TOKEN"], token)
        for name in ("UNRELATED_TOKEN", "ZM5_PASSWORD", "UNRELATED_COOKIE", "UNRELATED_SECRET"):
            self.assertNotIn(name, env)
        # Verify the real session guard against the exact environment captured
        # from the mocked child process; no game login.
        from importlib import import_module
        with patch.object(sys, "path", [str(self.core), *sys.path]):
            guard = import_module("pypomelo.session_guard")
        with patch.dict(os.environ, env, clear=True):
            guard.check()
            guard.invalidate("kicked")
            with self.assertRaises(guard.SessionInvalidated):
                guard.check()
        (folder / "invalid-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa").unlink()
        env.pop("LANYUE_PLAY_SESSION_TOKEN")
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(guard.SessionInvalidated):
                guard.check()

    def test_catalog_is_bundled_real_stage_data(self):
        catalog = self.runner.catalog()
        self.assertTrue(catalog["available"])
        self.assertEqual(81, len(catalog["stages"]))
        self.assertEqual("碧玉径", catalog["stages"][0]["name"])
        self.assertEqual([1, 10, 20, 50, 64], [x["mid"] for x in catalog["stages"] if x["mid"] in (1, 10, 20, 50, 64)])
        self.assertFalse(any(x["first_clear_blocked"] for x in catalog["stages"]))  # 第 64 关首通已按要求开放
        self.assertEqual(5, len(catalog["loots"]))
        self.assertTrue(all(p["help"] for p in catalog["progress"]))
        self.assertTrue(self.runner.snapshot()["status"] == "idle")

    def test_catalog_groups_stages_by_official_map_and_boss_routes(self):
        catalog = self.runner.catalog()
        self.assertEqual([
            ("yaochi", "瑶池仙境", 12),
            ("shenlei", "神雷玉府", 12),
            ("beiji", "北极天宫", 12),
            ("qinghua", "青华长乐界", 12),
            ("shizhou", "十洲三岛", 13),
            ("doufu", "斗府星宫", 19), ("yuxu","玉虚宫",1),
        ], [(m["id"], m["label"], m["count"]) for m in catalog["maps"]])
        self.assertEqual(81, sum(m["count"] for m in catalog["maps"]))
        self.assertTrue(catalog["map_source"].startswith("cg_config_out_cg1_"))
        by_mid = {s["mid"]: s for s in catalog["stages"]}
        for mid, map_id, map_name in (
            (1, "yaochi", "瑶池仙境"), (12, "yaochi", "瑶池仙境"),
            (13, "shenlei", "神雷玉府"), (25, "beiji", "北极天宫"),
            (37, "qinghua", "青华长乐界"), (49, "shizhou", "十洲三岛"),
            (62, "doufu", "斗府星宫"), (80, "doufu", "斗府星宫"),
        ):
            self.assertEqual((map_id, map_name), (by_mid[mid]["map_id"], by_mid[mid]["map_name"]))
        self.assertEqual((True, False), (by_mid[13]["normal_boss"], by_mid[13]["hidden_boss"]))
        self.assertEqual((True, True), (by_mid[14]["normal_boss"], by_mid[14]["hidden_boss"]))
        self.assertEqual((False, False), (by_mid[1]["normal_boss"], by_mid[1]["hidden_boss"]))

    def test_new_unknown_map_number_is_not_guessed_into_a_known_region(self):
        core = self.root / "map_fixture" / "core"
        config = core / "cg_config_out_cg1_20990101_1"
        config.mkdir(parents=True)
        (core / "main_custom_stages.json").write_text(json.dumps([
            {"mid": 1, "name": "旧地图关卡"}, {"mid": 101, "name": "未来新关卡"},
        ], ensure_ascii=False), encoding="utf-8")
        (core / "main_boss_routes.json").write_text('{"101":{"normal":[1]}}', encoding="utf-8")
        (config / "Dungeon.json").write_text(json.dumps({
            "1": {"mapURL": "No_27-1_V1"}, "101": {"mapURL": "No_99-1"},
        }), encoding="utf-8")
        catalog = MainFarmRunner(_Workbench(self.root, core)).catalog()
        self.assertTrue(catalog["available"])
        self.assertEqual(["doufu", "other"], [m["id"] for m in catalog["maps"]])
        newer = next(s for s in catalog["stages"] if s["mid"] == 101)
        self.assertEqual(("other", "其他主线关卡"), (newer["map_id"], newer["map_name"]))
        self.assertEqual("cg_config_out_cg1_20990101_1", catalog["map_source"])

    def test_validation_and_fixed_command(self):
        invalid = [None, {}, self.payload(confirm="yes"),
                   self.payload(mid=82), self.payload(times=0), self.payload(times=2147483648),
                   self.payload(times=True), self.payload(progress="other"), self.payload(loot="boss"),
                   self.payload(loot="hidden"), self.payload(base_seconds=-1), self.payload(round_seconds=301),
                   self.payload(allow_supplies="yes")]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    self.runner.validate(value)
        self.assertEqual(self.runner.validate(self.payload(times=201))["times"],201)
        cfg = self.runner.validate(self.payload(mid=64, times=1))
        self.assertEqual((cfg["mid"], cfg["progress"]), (64, "keep"))
        cmd = self.runner._command(cfg)
        self.assertEqual("main_farm.py", Path(cmd[2]).name)
        self.assertEqual(["--mid", "64", "--times", "1", "--progress", "keep", "--loot", "small",
                          "--base-seconds", "0.1", "--boss-seconds", "0.2", "--round-seconds", "0.3", "--skip-supplies"], cmd[3:])
        self.assertTrue(cmd[0].endswith(("python.exe", "pythonw.exe", "python")))

    def test_done_needs_all_progress_and_completion_marker(self):
        self.wb.farm.start(self.payload())
        state = self.settle()
        self.assertEqual(("done", 2, 2, False), (state["status"], state["completed"], state["total"], state["partial"]))
        self.assertIn("请以游戏内结果为准", state["summary"])
        self.assertNotIn("farm-child-secret", repr(state))
        self.assertTrue(any("--skip-supplies" in p[-1:] for p in _FakeProcess.commands))

    def test_supplies_option_omits_skip_flag(self):
        self.wb.farm.start(self.payload(times=1, allow_supplies=True))
        state = self.settle()
        self.assertEqual("failed", state["status"])  # Fake prints 2/2, never enough for configured 1.
        self.assertNotIn("--skip-supplies", _FakeProcess.commands[0])

    def test_failed_or_missing_completion_is_not_success(self):
        for scenario, completed in (("failed_partial", 1), ("failed_first", 0), ("missing_completion", 2)):
            with self.subTest(scenario=scenario):
                _FakeProcess.scenario = scenario
                self.wb.farm.start(self.payload())
                state = self.settle()
                self.assertEqual("failed", state["status"])
                self.assertTrue(state["partial"])
                self.assertEqual(completed, state["completed"])
                self.assertNotIn("farm-child-secret", repr(state))
                if scenario != "missing_completion":
                    self.assertIn("[一键刷图] 已停止", state.get("error", ""))
                if scenario == "failed_partial":
                    deadline = time.time() + 1
                    while time.time() < deadline and not any("可核对原因" in row[1] for row in self.wb.storage.logs):
                        time.sleep(0.01)
                    log = self.wb.storage.logs[-1][1]
                    self.assertIn("可核对原因：[一键刷图] 已停止", log)
                    self.assertNotIn("farm-child-secret", log)

    def test_stop_after_launch_is_uncertain_not_rolled_back(self):
        _FakeProcess.scenario = "blocked"
        self.wb.farm.start(self.payload(times=3))
        deadline = time.time() + 3
        while time.time() < deadline and not _FakeProcess.commands:
            time.sleep(0.01)
        result = self.wb.farm.stop()
        self.assertEqual("0.18.0", result["version"])
        state = self.settle()
        self.assertEqual(("stopped", True), (state["status"], state["partial"]))
        self.assertIn("角色、背包和关卡状态均可能已改变", state["summary"])

    def test_stop_stubborn_child_forces_owned_process_exit(self):
        _FakeProcess.scenario="stubborn"
        self.wb.farm.start(self.payload(times=3))
        deadline=time.time()+3
        while time.time()<deadline and not _FakeProcess.commands:time.sleep(.01)
        self.wb.farm.stop()
        state=self.settle()
        self.assertEqual((state["status"],state["partial"],state["stop_requested"]),("stopped",True,True))

    def test_stop_before_launch_never_spawns(self):
        entered = threading.Event()
        original = self.runner._worker

        def paused(ctx):
            entered.wait(2)
            return original(ctx)

        with patch.object(self.runner, "_worker", side_effect=paused):
            self.wb.farm.start(self.payload())
            self.wb.farm.stop()
            entered.set()
            state = self.settle()
        self.assertEqual(("stopped", False, 0), (state["status"], state["partial"], state["completed"]))
        self.assertEqual([], _FakeProcess.commands)

    def test_conflict_with_other_active_work(self):
        self.wb._query_ctx = object()
        with self.assertRaises(ConflictError):
            self.wb.farm.start(self.payload())
        self.wb._query_ctx = None
        self.wb._action_ctx = object()
        with self.assertRaises(ConflictError):
            self.wb.farm.start(self.payload())
        self.assertEqual("idle", self.runner.snapshot()["status"])

    def test_progress_preflight_blocks_an_unmet_previous_stage_before_spawn(self):
        probe = _ProgressProbe({"structured": progress_snapshot(passed=(1,))})
        self.wb.query_runner = probe
        with self.assertRaisesRegex(ValidationError, "第 2 关尚无通关记录.*没有创建副本"):
            self.wb.farm.start(self.payload(mid=3, times=1, progress="keep"))
        self.assertEqual(["main_stage_status"], probe.calls)
        self.assertEqual([], _FakeProcess.commands)
        self.assertFalse(self.runner.active)
        self.assertEqual("idle", self.runner.snapshot()["status"])
        self.assertFalse(any("准备执行" in entry[1] for entry in self.wb.storage.logs))

    def test_progress_preflight_allows_recorded_previous_stage_then_runs_requested_batch(self):
        probe = _ProgressProbe({"structured": progress_snapshot()})
        self.wb.query_runner = probe
        self.wb.farm.start(self.payload(mid=2, times=2))
        state = self.settle()
        self.assertEqual("done", state["status"])
        self.assertEqual(["main_stage_status"], probe.calls)
        self.assertEqual(1, len(_FakeProcess.commands))
        self.assertEqual("2", _FakeProcess.commands[0][_FakeProcess.commands[0].index("--mid") + 1])

    def test_progress_preflight_failure_or_invalid_snapshot_never_spawns(self):
        for probe, expected in (
            (_ProgressProbe(error=ReadOnlyQueryError("fixture upstream unavailable")), EngineNotReady),
            (_ProgressProbe({"structured": None}), EngineNotReady),
            (_ProgressProbe({"structured": {"slot_status": 1, "stages": []}}), EngineNotReady),
            (_ProgressProbe({"structured": progress_snapshot(passed=(1,), status=0)}), ValidationError),
        ):
            with self.subTest(probe=repr(probe.result or probe.error)):
                self.wb.query_runner = probe
                with self.assertRaises(expected):
                    self.wb.farm.start(self.payload(mid=2, times=1))
                self.assertEqual(["main_stage_status"], probe.calls)
                self.assertFalse(self.runner.active)
                self.assertEqual("idle", self.runner.snapshot()["status"])
        self.assertEqual([], _FakeProcess.commands)

    def test_pending_readonly_preflight_is_active_and_excludes_another_farm(self):
        probe = _ProgressProbe({"structured": progress_snapshot()})
        probe.gate = threading.Event()
        self.wb.query_runner = probe
        error = []

        def launch():
            try:
                self.wb.farm.start(self.payload(mid=2, times=2))
            except Exception as exc:  # captured only for assertion on this thread
                error.append(exc)

        thread = threading.Thread(target=launch)
        thread.start()
        self.assertTrue(probe.entered.wait(2))
        self.assertTrue(self.runner.active)
        self.assertEqual("idle", self.runner.snapshot()["status"])
        with self.assertRaisesRegex(ConflictError, "已有一批"):
            self.wb.farm.start(self.payload(mid=2, times=1))
        self.assertEqual(1, len(probe.calls))
        self.assertEqual([], _FakeProcess.commands)
        probe.gate.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual([], error)
        state = self.settle()
        self.assertEqual("done", state["status"])
        self.assertFalse(self.runner.active)


if __name__ == "__main__":
    unittest.main()
