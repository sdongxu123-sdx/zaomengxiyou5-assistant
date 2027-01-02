"""v0.33 十绝阵单账号协议入口：无真实网络、账号或游戏写。"""
import contextlib
import io
import sys
import threading
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine as Engine, REAL_TASK_KEYS
from my_daily_catalog import catalog as worker_catalog
from my_daily_policy import configure
from lanyue_halo_runner import run_rounds
from halo_solo import _RoomHeartbeat, _room_ping_payload


class HaloOptionTests(unittest.TestCase):
    def test_catalog_exposes_new_real_entry_without_rewriting_legacy_rehearsal(self):
        self.assertIn("RUN_HALO_SOLO", REAL_TASK_KEYS)
        self.assertNotIn("RUN_HALO", REAL_TASK_KEYS)
        self.assertEqual(REAL_TASK_KEYS[-21:-9], ("RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS["RUN_HALO_SOLO"]
        self.assertEqual(default_options("RUN_HALO_SOLO"), {"score": "3000", "attempts": "1", "round_seconds": 2})
        self.assertEqual(summarize_options(task, default_options("RUN_HALO_SOLO")),
                         "单人协议结算 · 3000分档 · 本次最多1局")
        chosen = normalize_options("RUN_HALO_SOLO", {"score": "1000", "attempts": "5"})
        self.assertEqual(summarize_options(task, chosen), "单人协议结算 · 1000分档 · 本次最多5局")
        self.assertEqual(TASKS["RUN_HALO"]["options"][0]["key"], "runs")
        shown = next(row for row in public_catalog(set(REAL_TASK_KEYS))["tasks"]
                     if row["key"] == "RUN_HALO_SOLO")
        self.assertEqual(len(shown["options"][0]["choices"]), 2)
        self.assertEqual(len(shown["options"][1]["choices"]), 5)
        self.assertFalse(shown["paid"])
        self.assertEqual(next(row for row in worker_catalog([]) if row[1] == "RUN_HALO_SOLO")[:3],
                         ("十绝阵 · 单账号协议领奖", "RUN_HALO_SOLO", False))

    def test_real_engine_passes_whitelisted_score_and_attempts_to_isolated_config(self):
        engine = object.__new__(Engine)
        config = engine.validate(["RUN_HALO_SOLO"],
                                 {"RUN_HALO_SOLO": {"score": "1000", "attempts": "4"}})
        self.assertEqual(config["HALO_TARGET_SCORE"], 1000)
        self.assertEqual(config["HALO_SOLO_TIMES"], 4)
        self.assertEqual(config["HALO_TEAM_MODE"], "single")
        default = engine.validate(["RUN_HALO_SOLO"], {})
        self.assertEqual((default["HALO_TARGET_SCORE"], default["HALO_SOLO_TIMES"]), (3000, 1))
        with self.assertRaises(ValueError):
            engine.validate(["RUN_HALO"], {})
        for option in ({"score": "500", "attempts": "1"}, {"score": "3000", "attempts": "0"},
                       {"score": "3000", "attempts": "6"}):
            with self.assertRaises(ValueError):
                engine.validate(["RUN_HALO_SOLO"], {"RUN_HALO_SOLO": option})
        for bad in ({"score": 3000}, {"score": "3000", "attempts": 2}, {"score": "2500"}):
            with self.assertRaises(ValueError):
                normalize_options("RUN_HALO_SOLO", bad)
        # Unknown keys are intentionally ignored by the shared option validator.
        self.assertEqual(normalize_options("RUN_HALO_SOLO", {"unexpected": 1}),
                         {"score": "3000", "attempts": "1", "round_seconds": 2})

    def test_alias_enables_only_the_verified_legacy_flag(self):
        module = types.SimpleNamespace(RUN_HALO=False, RUN_VIP_GIFT=True, RUN_LIVENESS=True,
                                       RUN_ACTIVITY=True, RUN_ACT_X=True, HALO_TARGET_SCORE=3000, HALO_SOLO_TIMES=1)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        selected = configure(module, ["RUN_HALO_SOLO"], rows)
        self.assertEqual(selected, {"RUN_HALO_SOLO"})
        self.assertTrue(module.RUN_HALO)
        for key in ("RUN_VIP_GIFT", "RUN_LIVENESS", "RUN_ACTIVITY", "RUN_ACT_X"):
            self.assertFalse(getattr(module, key), key)
        self.assertEqual(module.HALO_TARGET_SCORE, 3000)
        self.assertEqual(module.HALO_SOLO_TIMES, 1)


class HaloOrchestrationTests(unittest.TestCase):
    def test_live_decimal_string_gate_is_normalized_before_room_creation(self):
        flow = types.SimpleNamespace(request=lambda route, data: {"code": 200, "dungeonId": "1500131"})
        calls = []

        def runner(f, i, dungeon, slot, score):
            calls.append((dungeon, slot, score))
            i["halo"]["haloRewardCnt"] -= 1
            return True

        with contextlib.redirect_stdout(io.StringIO()):
            ok = run_rounds(flow, {"halo": {"haloRewardCnt": 1}}, 0, 3000, 1, runner=runner)
        self.assertTrue(ok)
        self.assertEqual(calls, [(1500131, 0, 3000)])
        self.assertIs(type(calls[0][0]), int)
        # Ambiguous or non-canonical shapes are not silently coerced.
        for bad in ("", "0", "-1500131", "01500131", "1500131.0", " 1500131", "15e5", "١٥٠٠١٣١"):
            flow.request = lambda route, data, value=bad: {"code": 200, "dungeonId": value}
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(run_rounds(flow, {"halo": {"haloRewardCnt": 1}}, 0, 3000, 1,
                                            runner=lambda *a: self.fail("bad gate reached runner")))

    def test_success_runs_at_most_requested_and_uses_latest_count(self):
        flow = types.SimpleNamespace(request=lambda route, data: {"code": 200, "dungeonId": 831029})
        info = {"halo": {"haloRewardCnt": 5}}
        calls, sleeps = [], []

        def runner(f, i, dungeon, slot, score):
            calls.append((dungeon, slot, score))
            i["halo"]["haloRewardCnt"] -= 1
            return True

        with contextlib.redirect_stdout(io.StringIO()):
            ok = run_rounds(flow, info, 3, 3000, 3, runner=runner, sleep=sleeps.append)
        self.assertTrue(ok)
        self.assertEqual(calls, [(831029, 3, 3000)] * 3)
        self.assertEqual(sleeps, [2, 2])
        self.assertEqual(info["halo"]["haloRewardCnt"], 2)

    def test_existing_reward_stock_bounds_requested_rounds(self):
        flow = types.SimpleNamespace(request=lambda route, data: {"code": 200, "dungeonId": 831029})
        info = {"halo": {"haloRewardCnt": 2}}
        calls, sleeps = [], []

        def runner(f, i, dungeon, slot, score):
            calls.append(score)
            i["halo"]["haloRewardCnt"] -= 1
            return True

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(run_rounds(flow, info, 0, 1000, 5, runner=runner, sleep=sleeps.append))
        self.assertEqual(calls, [1000, 1000])
        self.assertEqual(sleeps, [2])
        self.assertEqual(info["halo"]["haloRewardCnt"], 0)
        info["halo"]["haloRewardCnt"] = 0
        calls.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(run_rounds(flow, info, 0, 3000, 5, runner=runner))
        self.assertEqual(calls, [])

    def test_invalid_choice_slot_snapshot_or_gate_sends_nothing(self):
        touched = []
        flow = types.SimpleNamespace(request=lambda route, data: touched.append(route) or {"code": 200, "dungeonId": 123})
        info = {"halo": {"haloRewardCnt": 5}}
        with contextlib.redirect_stdout(io.StringIO()):
            for args in [(True, 1), (500, 1), (3000, True), (3000, 0), (3000, 6), (3000, 1, 8)]:
                slot = args[2] if len(args) == 3 else 0
                self.assertFalse(run_rounds(flow, info, slot, args[0], args[1], runner=lambda *a: True))
            self.assertFalse(run_rounds(flow, [], 0, 3000, 1, runner=lambda *a: True))
        self.assertEqual(touched, [])
        bad_gates = [{"code": 500, "dungeonId": 831029}, {"code": 200, "error": "SECRET_GATE"},
                     {"code": 200, "dungeonId": True}, {"code": 200}, {"code": 200, "dungeonId": 0}, None]
        for gate in bad_gates:
            out = io.StringIO()
            flow.request = lambda route, data, g=gate: g
            with contextlib.redirect_stdout(out):
                self.assertFalse(run_rounds(flow, info, 0, 3000, 1, runner=lambda *a: True))
            self.assertNotIn("SECRET", out.getvalue())
        flow.request = lambda *a: (_ for _ in ()).throw(RuntimeError("SECRET_NET"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(run_rounds(flow, info, 0, 3000, 1, runner=lambda *a: True))
        self.assertNotIn("SECRET", out.getvalue())

    def test_missing_count_and_unconfirmed_or_exception_stop_without_retry(self):
        flow = types.SimpleNamespace(request=lambda route, data: {"code": 200, "dungeonId": 831029})
        for bad in ({}, {"halo": {}}, {"halo": {"haloRewardCnt": True}},
                    {"halo": {"haloRewardCnt": -1}}, {"halo": {"haloRewardCnt": "1"}}):
            calls = []
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(run_rounds(flow, bad, 0, 3000, 3, runner=lambda *a: calls.append(1) or True))
            self.assertEqual(calls, [])
        for fail in (lambda *a: False, lambda *a: None, lambda *a: 1):
            calls, sleeps = [], []
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertFalse(run_rounds(flow, {"halo": {"haloRewardCnt": 5}}, 0, 3000, 3,
                                            runner=lambda *a, f=fail: calls.append(1) or f(), sleep=sleeps.append))
            self.assertEqual((len(calls), sleeps), (1, []))
            self.assertIn("执行失败", out.getvalue())
        calls = []

        def explode(*a):
            calls.append(1)
            raise RuntimeError("SECRET_BATTLE")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(run_rounds(flow, {"halo": {"haloRewardCnt": 5}}, 0, 3000, 3, runner=explode))
        self.assertEqual(calls, [1])
        self.assertIn("执行失败", out.getvalue())
        self.assertNotIn("SECRET", out.getvalue())

    def test_legacy_dispatch_delegates_to_bounded_product_runner(self):
        source = (CORE / "daily_auto.py").read_text(encoding="utf-8")
        block = source[source.index("def run_halo(flow, info):"):source.index("def run_manhuang(flow, info):")]
        self.assertIn("from lanyue_halo_runner import run_rounds", block)
        self.assertIn("HALO_TARGET_SCORE, HALO_SOLO_TIMES", block)
        self.assertNotIn("run_halo_solo(flow", block)


class HaloRoomHeartbeatTests(unittest.TestCase):
    def test_ping_matches_observed_room_keepalive_shape(self):
        self.assertEqual(_room_ping_payload(831029, 1766550000123),
                         {"roomId": "831029", "time": 1766550000123, "code": 200})

    def test_periodic_ping_is_bounded_and_stops_cleanly(self):
        seen, calls = threading.Event(), []

        class Flow:
            def request(self, route, data, timeout=None):
                calls.append((route, data, timeout))
                seen.set()
                return {"code": 200}

        beat = _RoomHeartbeat(Flow(), 831029, interval=0.01, timeout=1.5, clock=lambda: 1766550000)
        beat.start()
        self.assertTrue(seen.wait(0.5))
        beat.stop()
        self.assertTrue(beat._finished.is_set())
        count = len(calls)
        self.assertGreaterEqual(count, 1)
        route, payload, timeout = calls[0]
        self.assertEqual(route, "room.waitingRoomHandler.ping")
        self.assertEqual(payload, {"roomId": "831029", "time": 1766550000000, "code": 200})
        self.assertEqual(timeout, 1.5)
        self.assertNotIn("uid", payload)
        # No synchronous retry loop: the worker ends on the first failed check.
        fail_calls, done = [], threading.Event()

        class FailingFlow:
            def request(self, route, data, timeout=None):
                fail_calls.append(route)
                done.set()
                raise RuntimeError("TRANSPORT_DETAIL_SHOULD_NOT_BE_PRINTED")

        failed = _RoomHeartbeat(FailingFlow(), 831029, interval=0.01)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            failed.start()
            self.assertTrue(done.wait(0.5))
            failed.stop()
        self.assertFalse(failed.last_ok)
        self.assertEqual(fail_calls, ["room.waitingRoomHandler.ping"])
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
