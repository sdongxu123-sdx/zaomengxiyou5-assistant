"""Offline contract and upstream-orchestration checks for Boat exchange + play.

No account configuration, live transport, game server, or real reward is used.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue import boat_play_runner as play


class HelpersTests(unittest.TestCase):
    def test_selected_job_accepts_exactly_one_positive_official_project(self):
        catalog = {1: {"name": "项目甲", "consume_count": 2, "type": 0},
                   2: {"name": "项目乙", "consume_count": 3, "type": 0}}
        boat = {"saved": {"counts": {"项目甲": 2, "项目乙": 0}, "spent": 4}}
        self.assertEqual(play._selected_job(boat, catalog), (1, "项目甲", 2, 2))
        for counts, spent, text in [
            ({"项目甲": 1, "项目乙": 1}, 5, "只支持一个项目"),
            ({"项目甲": 0, "项目乙": 0}, 0, "只支持一个项目"),
            ({"项目甲": 16}, 32, "1～15"),
            ({"项目甲": True}, 2, "只支持一个项目"),
            ({"未知": 1}, 2, "不在官方"),
            ({"项目甲": 2}, 3, "单价不一致"),
        ]:
            with self.subTest(counts=counts, spent=spent):
                with self.assertRaisesRegex(ValueError, text):
                    play._selected_job({"saved": {"counts": counts, "spent": spent}}, catalog)
        with self.assertRaisesRegex(ValueError, "逐项明细"):
            play._selected_job({}, catalog)

    def test_terminal_numbers_require_exact_done_cost_and_readback(self):
        saved = {"remaining": 3, "spent": 4}
        self.assertEqual(play._terminal_numbers(2, 2, 2, saved, {"energy": 3}), (2, 4, 3))
        for args, info in [
            ((1, 2, 2, saved, {"energy": 3}), "不一致"),
            ((True, 2, 2, saved, {"energy": 3}), "不一致"),
            ((2, 2, 2, saved, {"energy": 4}), "不一致"),
            ((2, 2, 2, saved, {"energy": True}), "不一致"),
            ((2, 2, 2, {"remaining": 3, "spent": 5}, {"energy": 3}), "不一致"),
        ]:
            with self.subTest(args=args):
                with self.assertRaisesRegex(RuntimeError, info):
                    play._terminal_numbers(*args)

    def test_bridge_marks_attempt_only_at_write_and_emits_stages(self):
        class Raw:
            user_agent = "offline"
            def __init__(self, error=None):
                self.seen, self.error = [], error
            def request(self, route, payload=None):
                self.seen.append((route, copy.deepcopy(payload)))
                if self.error:
                    raise self.error
                return {"code": 200, "route": route}

        class Session:
            def __init__(self):
                self.events = []
            def emit(self, event):
                self.events.append(event)

        read, write = "connector.entryHandler.entry", "scene.activityHandler.copyBuyCountByEnergy"
        raw, session = Raw(), Session()
        bridge = play._FlowBridge(raw, session, [write])
        self.assertEqual(bridge.request(read, {"index": 0})["code"], 200)
        self.assertFalse(bridge.attempted)
        self.assertEqual(session.events, [])
        self.assertEqual(bridge.request(write, {"energyId": 1})["code"], 200)
        self.assertTrue(bridge.attempted)
        self.assertEqual([e["stage"] for e in session.events], ["submitting", "verifying"])
        self.assertEqual(len(raw.seen), 2)
        failed = play._FlowBridge(Raw(OSError("offline lost reply")), Session(), [write])
        with self.assertRaises(OSError):
            failed.request(write, {"energyId": 1})
        self.assertTrue(failed.attempted)  # Even a lost reply consumes the allowance.


class UpstreamOrchestrationTests(unittest.TestCase):
    def test_real_upstream_run_buys_once_plays_once_and_checks_exactly(self):
        core = ROOT / "engine" / "core"

        def load(name, filename):
            spec = importlib.util.spec_from_file_location(name, core / filename)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module

        temp = tempfile.TemporaryDirectory(prefix="lanyue-boat-upstream-offline-")
        self.addCleanup(temp.cleanup)
        shop = Path(temp.name) / "Shop.json"
        shop.write_text("{}", encoding="utf-8")

        class Raw:
            user_agent = "offline-fixture"
            def __init__(self):
                self.info = {"energy": 5, "dungeon": {"200101": {"dailyCount": 1}},
                             "everyWeekSetting": {"timeEnergy": {"1": 0}}}
                self.calls = []
            def request(self, route, payload=None):
                self.calls.append((route, copy.deepcopy(payload)))
                if route == "connector.entryHandler.entry":
                    return {"code": 200, "info": copy.deepcopy(self.info)}
                if route == "scene.activityHandler.copyBuyCountByEnergy":
                    if payload != {"energyId": 1, "dungeonId": 200101}:
                        raise AssertionError("wrong purchase payload: %r" % (payload,))
                    self.info["energy"] -= 2
                    self.info["everyWeekSetting"]["timeEnergy"]["1"] += 1
                    self.info["dungeon"]["200101"]["dailyCount"] -= 1
                    return {"code": 200, "consume": [{"type": "coin", "subType": "energy"}]}
                raise AssertionError("unexpected fixture route: " + route)

        raw = Raw()
        daily = types.ModuleType("daily_auto")
        daily.RECORD_INDEX, daily.MAX_TIMES = 0, 1
        daily._FOREST, daily._NINE_POOL, daily._TEN, daily._SKY = [], [], [], []
        daily.played = []

        def run_flushou(flow, info):
            daily.played.append((daily.RECORD_INDEX, list(daily.FLUSHOU_MIDS), daily.FLUSHOU_MODE))
            raw.info["dungeon"]["200101"]["dailyCount"] += 1

        daily.run_flushou = run_flushou
        policy = types.ModuleType("my_daily_policy")

        class FreeDailyFlow:
            def __init__(self, flow, shops):
                self.flow, self.shops, self.halted = flow, shops, False
            def request(self, route, params=None, *args, **kwargs):
                return self.flow.request(route, params, *args, **kwargs)

        policy.FreeDailyFlow = FreeDailyFlow
        version = types.ModuleType("game_version")
        version.config_table_path = lambda table: shop
        modules = {"daily_auto": daily, "my_daily_policy": policy, "game_version": version}
        with patch.dict(sys.modules, modules):
            sys.modules.pop("time_energy", None)
            sys.modules.pop("time_energy_run", None)
            energy = load("time_energy", "time_energy.py")
            runner = load("time_energy_run", "time_energy_run.py")
            name, cost = energy.CATALOG[1]["name"], energy.CATALOG[1]["consume_count"]
            saved = {"counts": {name: 1}, "spent": cost, "remaining": 5 - cost}
            rid, chosen, times, price = play._selected_job({"saved": saved}, energy.CATALOG)
            self.assertEqual((rid, chosen, times, price), (1, name, 1, cost))

            class Session:
                def __init__(self):
                    self.events = []
                def emit(self, event):
                    self.events.append(event)

            session = Session()
            bridge = play._FlowBridge(raw, session, energy.ROUTES.values())
            info = runner.refresh(bridge, 0)
            done = runner.run(bridge, info, 0, rid, times)
            final_info = runner.refresh(raw, 0)
            self.assertEqual(play._terminal_numbers(done, times, price, saved, final_info),
                             (1, cost, 5 - cost))
        self.assertEqual((daily.RECORD_INDEX, daily.MAX_TIMES), (0, 1))
        self.assertEqual(daily.played, [(0, [(200101, "福")], "once")])
        self.assertEqual([event["stage"] for event in session.events], ["submitting", "verifying"])
        self.assertTrue(bridge.attempted)
        self.assertEqual(raw.info["energy"], 5 - cost)
        self.assertEqual(raw.info["everyWeekSetting"]["timeEnergy"]["1"], 1)
        self.assertEqual(raw.info["dungeon"]["200101"]["dailyCount"], 1)
        buys = [p for route, p in raw.calls if route == "scene.activityHandler.copyBuyCountByEnergy"]
        self.assertEqual(buys, [{"energyId": 1, "dungeonId": 200101}])  # exactly one write


class ChildProtocolTests(unittest.TestCase):
    def test_real_child_script_connects_runs_two_rounds_and_emits_sanitized_result(self):
        """Exercise the actual main(), with tiny local stand-ins for game/recipes."""
        with tempfile.TemporaryDirectory(prefix="lanyue-boat-child-offline-") as tmp:
            base = Path(tmp)
            runtime, app, deps = base / "runtime", base / "app", base / "deps"
            for directory in (runtime, app, deps):
                directory.mkdir()
            (app / "account.local.json").write_text('{"uid":"offline-fixture"}', encoding="utf-8")
            (runtime / "fake_state.py").write_text(
                'STATE={"energy":5,"dungeon":{"200101":{"dailyCount":1}},"everyWeekSetting":{"timeEnergy":{"1":0}}}\n',
                encoding="utf-8")
            (runtime / "teacher_trial.py").write_text("\n".join([
                "import copy, fake_state",
                "class Flow:",
                "    user_agent='offline-child'",
                "    @property",
                "    def info(self): return fake_state.STATE",
                "    def request(self, route, payload=None, *a, **k): return {'code':200}",
                "def connect(account, slot):",
                "    raw=Flow(); return raw, copy.deepcopy(raw.info)",
            ]) + "\n", encoding="utf-8")
            (runtime / "time_energy.py").write_text("\n".join([
                "CATALOG={1:{'name':'离线项目','consume_count':2,'type':0,'weekChangeNum':6}}",
                "ROUTES={0:'fixture.writeOnce'}",
            ]) + "\n", encoding="utf-8")
            (runtime / "daily_auto.py").write_text("# Stand-in for the upstream module options.\n", encoding="utf-8")
            (runtime / "time_energy_run.py").write_text("\n".join([
                "import copy, fake_state",
                "def run(flow, info, slot, energy_id, times):",
                "    from time_energy import CATALOG",
                "    for _ in range(times):",
                "        reply=flow.request('fixture.writeOnce',{'energyId':energy_id})",
                "        if not isinstance(reply,dict) or reply.get('code')!=200: raise RuntimeError('fixture reply')",
                "        fake_state.STATE['energy']-=CATALOG[energy_id]['consume_count']",
                "    return times",
                "def refresh(flow, slot): return copy.deepcopy(fake_state.STATE)",
            ]) + "\n", encoding="utf-8")
            token = "offline-inherited-one-run-token"
            request = {"schema": 1, "token": token, "mode": "exchange_run", "slot": 0,
                       "runtime_dir": str(runtime), "app_dir": str(app), "scope": "offline-fixture:0",
                       "boat": {"scope": "offline-fixture:0", "energy": 5,
                                "saved": {"counts": {"离线项目": 2, "其他": 0}, "budget": 5,
                                          "spent": 4, "remaining": 1, "snapshot": "offline-snapshot"}}}
            request_file = base / "request.json"
            request_file.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
            env = {**os.environ, "LANYUE_BOAT_CHILD_CAPABILITY": token,
                   "LANYUE_DEPS_DIR": str(deps), "PYTHONIOENCODING": "utf-8"}
            result = subprocess.run([sys.executable, str(ROOT / "lanyue" / "boat_play_runner.py"),
                                     str(request_file)], env=env, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0,
                             result.stdout.decode("utf-8", "replace") + result.stderr.decode("utf-8", "replace"))
            events = [json.loads(line[len(play.PREFIX):]) for line in
                      result.stdout.decode("utf-8", "replace").splitlines()
                      if line.startswith(play.PREFIX)]
            self.assertEqual([e["stage"] for e in events if e["type"] == "stage"],
                             ["connecting", "checking", "submitting", "verifying", "submitting", "verifying"])
            terminal = [e for e in events if e["type"] == "result"]
            self.assertEqual(len(terminal), 1)
            self.assertEqual({k: terminal[0][k] for k in
                              ("status", "confirmed", "executed", "spent", "remaining")},
                             {"status": "done", "confirmed": 2, "executed": 2, "spent": 4, "remaining": 1})
            self.assertEqual(len([e for e in events if e["type"] == "stage" and e["stage"] == "submitting"]), 2)
            self.assertIn("不会自动重发", terminal[0]["note"])


if __name__ == "__main__":
    unittest.main()
