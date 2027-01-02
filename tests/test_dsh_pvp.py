"""DSH-owned PvP bridge: argument mapping and isolated worker lifecycle.

No test connects to the game. Controller lifecycle tests replace the real
adapter with a tiny protocol-imitating child process. Separate tests verify
the production adapter path and its local protocol without signing in or
launching a game script.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from lanyue import pvp
from lanyue.service import ConflictError, ValidationError, Workbench


FAKE_WORKER = r'''
import json, os, sys, time
prefix = "@@DSPVP@@"
job = json.loads(sys.stdin.readline())
def emit(obj):
    print(prefix + json.dumps(obj), flush=True)
mode = os.environ.get("LANYUE_TEST_DSH_PVP_MODE", "done")
emit({"progress": "正在处理隔离演练任务"})
if mode == "live":
    import lanyue_boss_live_control as lc
    lc.set_sink(lambda state:emit({"live_control":state}))
    c=lc.LiveControl(300000,5.05,mode="expected",target_enabled=True)
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        c.update(300000,5.05)
        if c.revision>=2:break
        time.sleep(0.05)
    emit({"terminal":{"code":0,"reason":""}})
elif mode == "telemetry":
    emit({"telemetry":{"hp":750,"hp_max":1000,"self_hit":125,"rankings":[{"rank":1,"name":"虚拟玩家","percent":12.5,"group":"high","is_self":True,"uid":"hidden","hit":999,"secret":"hidden"}],"rankings_complete":True}})
    emit({"telemetry":{"player_count":9,"self_percent":0,"self_percent_source":"self"}})
    emit({"telemetry":{"self_percent":21.44,"self_percent_source":"rank"}})
    emit({"telemetry":{"hp":9999,"rankings":[{"rank":0,"name":"bad","percent":10}],"raw":{"cookie":"hidden"}}})
    emit({"terminal":{"code":0,"reason":""}})
elif mode == "slow":
    time.sleep(12)
elif mode == "incomplete":
    emit({"terminal": {"code": 1, "reason": "演练：原版脚本异常退出。"}})
elif mode == "crash":
    os._exit(3)
else:
    assert job["kind"] in ("world", "union", "duel", "brawl")
    emit({"terminal": {"code": 0, "reason": ""}})
'''


def _argv(kind, **params):
    return pvp.build_job(kind, params)[0]


class PvpJobMappingTests(unittest.TestCase):
    def test_production_worker_is_the_dedicated_original_adapter(self):
        worker = pvp.WORKER
        self.assertEqual(worker.name, "pvp_original.py")
        self.assertEqual(worker.parent, Path(pvp.__file__).resolve().parent)
        self.assertTrue(worker.is_file())
        self.assertNotEqual(worker, Path(pvp.__file__).resolve())

    def test_production_adapter_uses_only_original_allowlisted_scripts(self):
        from lanyue import pvp_original
        self.assertEqual(set(pvp_original.SCRIPTS), set(pvp.KINDS))
        core = Path(pvp.__file__).resolve().parent.parent / "engine" / "core"
        for filename in pvp_original.SCRIPTS.values():
            self.assertTrue((core / filename).is_file(), filename)
        # This malformed local job is rejected before any game script is run.
        result = subprocess.run(
            [sys.executable, "-I", str(pvp.WORKER)],
            input=json.dumps({"kind": "not-a-game", "argv": []}) + "\n",
            text=True, encoding="utf-8", capture_output=True, timeout=10, check=True,
        )
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(pvp.PREFIX))
        self.assertEqual(json.loads(lines[0][len(pvp.PREFIX):])["terminal"]["code"], 64)

    def test_production_adapter_filters_raw_output_and_reports_exit(self):
        # Run the actual adapter source against a harmless temporary stand-in
        # for the original script, in the same relative layout as production.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_dir = root / "lanyue"
            app_dir.mkdir()
            worker = app_dir / "pvp_original.py"
            shutil.copyfile(pvp.WORKER, worker)
            core = root / "engine" / "core"
            core.mkdir(parents=True)
            (core / "world_boss.py").write_text(
                'print("ACCOUNT_SECRET_DO_NOT_LEAK")\n'
                'print("[世界Boss] 已加入，挑战次数原为 5")\n',
                encoding="utf-8",
            )
            env = dict(os.environ, PYTHONPATH=str(core), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            result = subprocess.run(
                [sys.executable, "-u", str(worker)],
                input=json.dumps({"kind": "world", "argv": ["--safe-local-probe"]}) + "\n",
                text=True, encoding="utf-8", capture_output=True, timeout=10, check=True, env=env,
            )
        self.assertEqual(result.stderr, "")
        self.assertNotIn("ACCOUNT_SECRET_DO_NOT_LEAK", result.stdout)
        lines = result.stdout.splitlines()
        self.assertTrue(lines and all(line.startswith(pvp.PREFIX) for line in lines))
        events = [json.loads(line[len(pvp.PREFIX):]) for line in lines]
        self.assertTrue(any("已加入世界 BOSS 房间" in e.get("progress", "") for e in events))
        self.assertEqual(events[-1], {"terminal": {"code": 0, "reason": ""}})

    def test_actual_worker_bridges_public_telemetry_not_raw_identifiers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);app=root/"lanyue";app.mkdir()
            worker=app/"pvp_original.py";shutil.copyfile(pvp.WORKER,worker)
            core=root/"engine"/"core";core.mkdir(parents=True)
            actual=Path(pvp.__file__).resolve().parent.parent/"engine"/"core"/"lanyue_boss_telemetry.py"
            shutil.copyfile(actual,core/actual.name)
            (core/"world_boss.py").write_text(
                "import lanyue_boss_telemetry as t\n"
                "t.health({'hp':50,'hpMax':100,'uid':'private-id'})\n"
                "t.rankings('world',{'high':[{'rank':1,'username':'virtual','percent':'2.5','uid':123,'cookie':'private'}]},123)\n"
                "t.self_hit({'hit':20,'uid':123})\n",encoding="utf8")
            result=subprocess.run([sys.executable,"-u",str(worker)],input=json.dumps({"kind":"world","argv":[]})+"\n",
                text=True,encoding="utf8",capture_output=True,timeout=10,check=True,
                env=dict(os.environ,PYTHONPATH=str(core),PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(result.stderr,"")
        self.assertNotIn("private",result.stdout)
        events=[json.loads(line[len(pvp.PREFIX):]) for line in result.stdout.splitlines()]
        patches=[x["telemetry"] for x in events if "telemetry" in x]
        self.assertEqual(patches,[{"hp":50,"hp_max":100},{"rankings":[{"rank":1,"name":"virtual","percent":2.5,"group":"high","hit":None,"is_self":True}],"rankings_complete":False,"self_percent":2.5,"self_percent_source":"rank"},{"self_hit":20}])
        self.assertEqual(events[-1]["terminal"]["code"],0)

    def test_world_defaults_match_desktop_gui_and_special_flags(self):
        self.assertEqual(
            _argv("world", boss_id=960101),
            ["--boss-id", "960101", "--expected-dps", "300000", "--target-percent", "5.05", "--auto-boss"],
        )
        argv = _argv("world", boss_id="123", damage_mode="custom", expected_dps="12.5",
                     target_percent="2.5", auto_boss=False, attack_target=False, idle_mode=True)
        for flag in ("--mock-damage", "--no-target", "--idle-mode"):
            self.assertIn(flag, argv)
        self.assertNotIn("--auto-boss", argv)
        self.assertEqual(argv[argv.index("--boss-id") + 1], "123")
        # "custom" is the original GUI's local damage-model switch, never a
        # reason to replace the real game request with a local demo.
        self.assertIn("--expected-dps", argv)

    def test_fixed_damage_maps_both_bosses_to_explicit_engine_flag(self):
        for kind in ("world", "union"):
            with self.subTest(kind=kind):
                argv, summary = pvp.build_job(kind, {"damage_mode": "fixed", "fixed_damage": "123456789"})
                self.assertEqual(argv[argv.index("--fixed-damage") + 1], "123456789")
                self.assertIn("--mock-damage", argv)
                self.assertNotIn("--expected-dps", argv)
                self.assertEqual(summary["damage_mode"], "fixed")
                self.assertEqual(summary["fixed_damage"], 123456789)
        with self.assertRaises(ValidationError):
            pvp.build_job("world", {"damage_mode": "fixed"})
        for bad in (0, -1, 1.5, "1.0", True, "nan", "2147483648"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                pvp.build_job("union", {"damage_mode": "fixed", "fixed_damage": bad})

    def test_union_defaults_and_auto_tier(self):
        self.assertEqual(
            _argv("union"),
            ["--level", "0", "--target-percent", "0.2"],
        )
        argv = _argv("union", damage_mode="custom", expected_dps=99.5, target_percent=1,
                     attack_target=False, idle_mode=True)
        self.assertEqual(argv[:2], ["--level", "0"])
        for flag in ("--expected-dps", "99.5", "--mock-damage", "--no-target", "--idle-mode"):
            self.assertIn(flag, argv)

    def test_duel_and_brawl_use_original_gui_strategies(self):
        self.assertEqual(_argv("duel"), ["--matches", "7", "--surrender", "--robot-fail", "--robot-streak", "7"])
        self.assertEqual(_argv("duel", robot="win"), ["--matches", "7", "--surrender"])
        self.assertEqual(_argv("duel", matches=2, human="wait", robot="win"), ["--matches", "2"])
        self.assertEqual(_argv("duel", human="instant")[-4:], ["--instant-fail", "--robot-fail", "--robot-streak", "7"])
        self.assertEqual(_argv("duel", human="hybrid")[2], "--model-fail")
        self.assertEqual(
            _argv("brawl"),
            ["--matches", "4", "--human-escape-load", "--escape-limit", "3", "--robot-fail", "--robot-fail-streak", "4"],
        )
        self.assertEqual(_argv("brawl", human="robot_only", robot="win"), ["--matches", "4", "--robot-only", "--robot-win"])
        self.assertEqual(_argv("brawl", human="normal", robot="win"), ["--matches", "4", "--robot-win"])
        self.assertEqual(_argv("brawl", human="escape_match")[:5], ["--matches", "4", "--human-escape", "--escape-limit", "3"])

    def test_opt_in_local_limits_preserve_defaults_and_only_tighten(self):
        for kind in ("world","union"):
            self.assertNotIn("--max-seconds",_argv(kind))
            argv=_argv(kind,max_seconds=120)
            self.assertEqual(argv[argv.index("--max-seconds")+1],"120")
            self.assertIn("--cap-wait",argv)
            for n in (False,1,59,1801):
                with self.assertRaises(ValidationError):_argv(kind,max_seconds=n)
        self.assertEqual(_argv("duel",robot_streak=2)[-2:],["--robot-streak","2"])
        self.assertNotIn("--robot-streak",_argv("duel",robot="win",robot_streak=2))
        self.assertEqual(_argv("brawl",escape_limit=1,robot_fail_streak=2)[-2:],["--robot-fail-streak","2"])
        self.assertEqual(_argv("brawl",escape_limit=1)[4],"1")
        for kind,params in [("duel",{"robot_streak":0}),("duel",{"robot_streak":8}),("brawl",{"escape_limit":0}),("brawl",{"escape_limit":4}),("brawl",{"robot_fail_streak":5})]:
            with self.assertRaises(ValidationError):_argv(kind,**params)

    def test_rejects_unsafe_or_out_of_range_inputs(self):
        bad = [
            ("world", {"boss_id": True}), ("world", {"boss_id": "1; whoami"}), ("world", {"boss_id": -1}),
            ("world", {"expected_dps": 0}), ("world", {"expected_dps": float("nan")}),
            ("world", {"expected_dps": float("inf")}), ("world", {"target_percent": 100.01}),
            ("world", {"attack_target": 1}), ("world", {"damage_mode": "anything"}),
            ("union", {"expected_dps": "nan"}), ("union", {"target_percent": -0.1}),
            ("duel", {"matches": 0}), ("duel", {"matches": 2.5}), ("duel", {"matches": "3.0"}),
            ("duel", {"human": "local-fake"}), ("brawl", {"matches": 201}), ("brawl", {"robot": "fake"}),
            ("unknown", {}), ("world", None),
        ]
        for kind, params in bad:
            with self.subTest(kind=kind, params=params):
                with self.assertRaises(ValidationError):
                    pvp.build_job(kind, params)

    def test_metadata_comes_from_real_bundled_catalog(self):
        meta = pvp._meta()
        self.assertGreaterEqual(len(meta["world"]), 2)
        self.assertGreaterEqual(len(meta["union"]), 2)
        self.assertTrue(all(isinstance(x["id"], int) and x["name"] for x in meta["world"]))
        self.assertEqual([x["level"] for x in meta["union"]], list(range(1, len(meta["union"]) + 1)))


class _Engine:
    def __init__(self, core):
        self.app_dir = Path(core)
        self.deps_dir = Path(core)
        self.python_exe = sys.executable
        self.ready_flag = True

    def status(self):
        return {"id": "dsh-pvp-test", "ready": self.ready_flag, "issues": [], "real_tasks": [],
                "read_only_tools": [], "controlled_actions": []}


class PvpControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dsh-pvp-tests-")
        root = Path(self.tmp.name)
        core = root / "core"
        (core / "accounts").mkdir(parents=True)
        session = {"uid": "1000000000001", "username": "fixture-pvp-dsh", "record_index": 0,
                   "cookies": {k: "fixture-not-a-real-cookie" for k in ("USESSIONID", "Uauth", "Pauth", "Xauth")}}
        text = json.dumps(session)
        (core / "accounts" / "fixture.json").write_text(text, encoding="utf-8")
        (core / "account.local.json").write_text(text, encoding="utf-8")
        self.old = {k: os.environ.get(k) for k in ("LANYUE_REAL_ONLY", "LANYUE_TEST_DSH_PVP_MODE")}
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.bench = Workbench(root / "data", engine=_Engine(core))
        self.scope = self.bench.accounts.active_scope()
        self.assertTrue(self.scope)
        self.assertEqual(self.scope, self.bench.storage.current_scope())
        self.fake = root / "fake_worker.py"
        self.fake.write_text(FAKE_WORKER, encoding="utf-8")
        shutil.copyfile(Path(pvp.__file__).resolve().parent.parent/"engine"/"core"/"lanyue_boss_live_control.py",core/"lanyue_boss_live_control.py")
        self.patcher = patch.object(pvp, "WORKER", self.fake)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        for key, old in self.old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self.tmp.cleanup()

    def _mode(self, mode):
        os.environ["LANYUE_TEST_DSH_PVP_MODE"] = mode

    def _start(self, kind="world", **extra):
        request = {"cmd": "start", "scope": self.scope, "kind": kind, "params": {"boss_id": 960101}, "confirm": True}
        request.update(extra)
        return pvp.dispatch(self.bench, request)

    def _wait_idle(self, timeout=6.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            state = pvp.dispatch(self.bench, {"cmd": "poll"})
            if state["record"] is not None and not state["record"]["busy"]:
                return state["record"]
            time.sleep(0.03)
        self.fail("isolated worker did not finish")

    def test_confirmation_and_scope_guards_prevent_start(self):
        for request in (
            {"cmd": "start", "scope": self.scope, "kind": "world", "params": {"boss_id": 960101}, "confirm": False},
            {"cmd": "start", "scope": "wrong", "kind": "world", "params": {"boss_id": 960101}, "confirm": True},
            {"cmd": "start", "scope": self.scope, "kind": "world", "params": {"boss_id": 960101}, "confirm": True, "acknowledge_unknown": "yes"},
            {"cmd": "teleport"},
        ):
            with self.subTest(request=request):
                with self.assertRaises((ConflictError, ValidationError)):
                    pvp.dispatch(self.bench, request)
                self.assertIsNone(pvp.dispatch(self.bench, {"cmd": "state"})["record"])
                self.assertIsNone(self.bench._action_ctx)
        self.bench.engine.ready_flag = False
        with self.assertRaises(ConflictError):
            self._start()
        self.assertIsNone(self.bench._action_ctx)

    def test_preferences_save_restart_scope_and_no_worker(self):
        from lanyue.storage import Storage
        original=self.bench.storage.snapshot()
        state=pvp.dispatch(self.bench,{"cmd":"save","scope":self.scope,"kind":"duel","params":{"matches":3,"robot_streak":2}})
        self.assertEqual(state["configs"]["duel"]["robot_streak"],2)
        self.assertEqual(state["scope"],self.scope)
        self.assertIsNone(state["record"]);self.assertIsNone(self.bench._action_ctx)
        self.assertEqual(Storage(self.bench.storage.root).pvp_preferences(self.scope)["duel"]["matches"],3)
        with self.assertRaises(ConflictError):
            pvp.dispatch(self.bench,{"cmd":"save","scope":"wrong","kind":"duel","params":{"robot_streak":1}})
        with self.assertRaises(ValidationError):
            pvp.dispatch(self.bench,{"cmd":"save","scope":self.scope,"kind":"duel","params":{"robot_streak":8}})
        other=self.scope.rsplit(":",1)[0]+":1"
        self.bench.storage.switch_scope(other)
        self.assertEqual(self.bench.storage.pvp_preferences(other),{})
        self.assertEqual(pvp.dispatch(self.bench,{"cmd":"state"})["configs"],{})
        self.bench.storage.switch_scope(self.scope)
        self.assertEqual(self.bench.storage.pvp_preferences(self.scope)["duel"]["robot_streak"],2)
        for key in ("plan","task_options"):
            self.assertEqual(self.bench.storage.snapshot()[key],original[key])
        pvp.dispatch(self.bench,{"cmd":"save","scope":self.scope,"kind":"duel","params":{}})
        self.assertEqual(self.bench.storage.pvp_preferences(self.scope)["duel"]["robot_streak"],7)

    def test_both_http_entry_points_save_validate_and_start_once(self):
        import importlib.util
        import urllib.request,urllib.error
        from lanyue import server
        overlay=Path(server.__file__).resolve().parent.parent/"android"/"overlay"/"lanyue"/"server.py"
        spec=importlib.util.spec_from_file_location("lanyue._pvp_mobile_test",overlay)
        mobile=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mobile)
        for module in (server,mobile):
            with self.subTest(server=module.__name__):
                with module.WorkbenchHTTPServer(("127.0.0.1",0),module.WorkbenchHandler,self.bench) as http:
                    th=threading.Thread(target=http.serve_forever,daemon=True);th.start()
                    def post(payload):
                        endpoint="http://127.0.0.1:%d/api/pvp"%http.server_port
                        req=urllib.request.Request(endpoint,data=json.dumps(payload).encode("utf8"),headers={"Content-Type":"application/json"})
                        with urllib.request.urlopen(req,timeout=4) as reply:return json.load(reply)
                    try:
                        before=post({"cmd":"state"})
                        saved=post({"cmd":"save","scope":self.scope,"kind":"union","params":{"max_seconds":"120"}})
                        self.assertEqual(saved["scope"],self.scope)
                        self.assertEqual(saved["configs"]["union"]["max_seconds"],120)
                        self.assertEqual(saved["record"],before["record"])
                        for field in ({"scope":"wrong"},{"scope":self.scope,"params":{"max_seconds":1900}}):
                            request={"cmd":"save","scope":self.scope,"kind":"union","params":{"max_seconds":120}}
                            request.update(field)
                            with self.assertRaises(urllib.error.HTTPError):post(request)
                        self._mode("done")
                        started=post({"cmd":"start","scope":self.scope,"kind":"union","params":{"max_seconds":120},"confirm":True})
                        self.assertTrue(started["record"]["busy"])
                        self.assertEqual(started["record"]["options"]["max_seconds"],120)
                        self._wait_idle()
                    finally:
                        http.shutdown();th.join()
    def test_confirmed_safe_limits_reach_worker_and_remember(self):
        self._mode("done")
        self._start("brawl",params={"matches":2,"escape_limit":1,"robot_fail_streak":2})
        self._wait_idle()
        p=self.bench.storage.pvp_preferences(self.scope)["brawl"]
        self.assertEqual((p["matches"],p["escape_limit"],p["robot_fail_streak"]),(2,1,2))

    def test_active_live_adjust_scope_revision_bounds_ack_no_persistence(self):
        self._mode("live")
        started=self._start("world",params={"boss_id":960101,"damage_mode":"custom","expected_dps":300000,"target_percent":5.05,"attack_target":True,"idle_mode":True})
        token=started["record"]["id"]
        def wait_for(check):
            end=time.monotonic()+5
            while time.monotonic()<end:
                state=pvp.dispatch(self.bench,{"cmd":"poll"})["record"]
                if check(state):return state
                time.sleep(.025)
            self.fail("worker did not acknowledge adjustment")
        state=wait_for(lambda r:r["live_control"]["status"]=="ready")
        controller=pvp._CONTROLLERS[self.bench]
        proc=controller.ctx.process;path=controller.ctx.live_control_path
        req={"cmd":"adjust","id":token,"scope":self.scope,"revision":0,"confirm":True,"params":{"expected_dps":100000}}
        for extra in ({"scope":"bad"},{"id":"bad"},{"revision":1},{"confirm":False},{"params":{"expected_dps":300001}},{"params":{"damage_mode":"custom"}},{"params":{"target_percent":8}},{"params":{"expected_dps":float("nan")}}):
            with self.assertRaises((ConflictError,ValidationError)):
                pvp.dispatch(self.bench,dict(req,**extra))
        accepted=pvp.dispatch(self.bench,req)["record"]["live_control"]
        self.assertTrue(accepted["pending"]);self.assertEqual(accepted["revision"],0)
        r=wait_for(lambda r:r["live_control"]["revision"]==1 and not r["live_control"]["pending"])
        self.assertEqual(r["live_control"]["current"]["expected_dps"],100000)
        self.assertIs(controller.ctx.process,proc)
        self.assertEqual(self.bench.storage.pvp_preferences(self.scope)["world"]["expected_dps"],300000)
        req.update(revision=1,params={"expected_dps":300000,"target_percent":3})
        pvp.dispatch(self.bench,req)
        final=wait_for(lambda r:not r["busy"])
        self.assertEqual(final["live_control"]["revision"],2)
        self.assertEqual(final["live_control"]["status"],"closed")
        self.assertFalse(final["live_control"]["pending"])
        self.assertEqual(final["live_control"]["current"],{"expected_dps":300000,"target_percent":3})
        self.assertFalse(path.exists())
        with self.assertRaises(ConflictError):pvp.dispatch(self.bench,req)

    def test_telemetry_only_public_fields_retains_last_snapshot(self):
        self._mode("telemetry")
        self._start()
        final=self._wait_idle()
        t=final["telemetry"]
        self.assertEqual((t["hp"],t["hp_max"],t["self_hit"]),(750,1000,125))
        self.assertEqual(t["rankings"],[{"rank":1,"name":"虚拟玩家","percent":12.5,"hit":None,"group":"high","is_self":True}])
        self.assertFalse(t["rankings_complete"])
        self.assertEqual((t["player_count"],t["self_percent"],t["self_percent_source"]),(9,0,"self"))
        self.assertTrue(all(t[k] for k in ("updated_at","health_at","rankings_at","self_at","self_percent_at","count_at")))
        self.assertNotIn("hidden",json.dumps(t))
        self.assertFalse(final["busy"])

    def test_real_worker_normal_completion_clears_lock_without_claiming_reward(self):
        self._mode("done")
        accepted = self._start()
        self.assertTrue(accepted["record"]["busy"])
        self.assertEqual(accepted["record"]["status"], "starting")
        self.assertNotIn("scope", accepted["record"])
        final = self._wait_idle()
        self.assertEqual(final["status"], "done")
        self.assertIn("以游戏内记录为准", final["message"])
        self.assertIn("结算成功", final["message"])
        self.assertTrue(final["ended_at"])
        self.assertIsNone(self.bench._action_ctx)
        self.assertTrue(any("世界BOSS" in row.get("message", "") for row in self.bench.bootstrap().get("logs", [])
                            if isinstance(row, dict)))

    def test_stop_during_spawn_never_sends_battle_command(self):
        entered=threading.Event();release=threading.Event();owned=[]
        real_popen=subprocess.Popen
        def delayed(*a,**k):
            entered.set();release.wait(4)
            proc=real_popen(*a,**k);owned.append(proc);return proc
        with patch.object(pvp.subprocess,"Popen",side_effect=delayed):
            started=self._start()
            self.assertTrue(entered.wait(3))
            token=started["record"]["id"]
            try:
                requested=pvp.dispatch(self.bench,{"cmd":"stop","id":token})
                self.assertTrue(requested["record"]["stop_requested"])
            finally:release.set()
            final=self._wait_idle()
        self.assertEqual(final["status"],"stopped")
        self.assertEqual(final.get("progress"),"尚未连接。")
        self.assertIn("没有启动游戏对战",final["message"])
        self.assertTrue(owned and owned[0].poll() is not None)

    def test_running_job_excludes_second_start_and_stop_reports_possible_effects(self):
        self._mode("slow")
        accepted = self._start("duel", params={"matches": 2})
        token = accepted["record"]["id"]
        end = time.monotonic() + 4
        while time.monotonic() < end:
            state = pvp.dispatch(self.bench, {"cmd": "poll"})
            if state["record"]["status"] == "running":
                break
            time.sleep(0.03)
        self.assertEqual(state["record"]["status"], "running")
        self.assertIn("正在处理隔离演练任务", state["record"]["message"])
        with self.assertRaises(ConflictError):
            self._start()
        with self.assertRaises(ConflictError):
            pvp.dispatch(self.bench, {"cmd": "stop", "id": "pvp-not-the-active-id"})
        stopped = pvp.dispatch(self.bench, {"cmd": "stop", "id": token})
        self.assertEqual(stopped["record"]["id"], token)
        final = self._wait_idle()
        self.assertEqual(final["status"], "stopped")
        self.assertIn("可能仍然生效", final["message"])
        self.assertIn("不会自动重开", final["message"])
        self.assertIsNone(self.bench._action_ctx)

    def test_incomplete_requires_explicit_new_acknowledgement_and_never_auto_retries(self):
        self._mode("incomplete")
        self._start()
        first = self._wait_idle()
        self.assertEqual(first["status"], "incomplete")
        self.assertIn("核对前不会自动重发", first["message"])
        self.assertIn("原版脚本异常退出", first["message"])
        self.assertIn("实际结果以游戏内记录为准", first["message"])
        with self.assertRaises(ConflictError):
            self._start()
        with self.assertRaises(ConflictError):
            self._start(acknowledge_unknown=False)
        self.assertEqual(pvp.dispatch(self.bench, {"cmd": "state"})["record"]["id"], first["id"])
        self._mode("done")
        self._start(acknowledge_unknown=True)
        second = self._wait_idle()
        self.assertEqual(second["status"], "done")
        self.assertNotEqual(first["id"], second["id"])

    def test_missing_terminal_is_incomplete_not_success(self):
        self._mode("crash")
        self._start("brawl")
        final = self._wait_idle()
        self.assertEqual(final["status"], "incomplete")
        self.assertIn("可能已有场次或伤害生效", final["message"])
        self.assertIsNone(self.bench._action_ctx)


if __name__ == "__main__":
    unittest.main()
