"""Offline contracts for an explicitly selected, energy-only elite sweep.

These tests use an in-memory save. They prove validation and request discipline,
not that a live sweep was executed or that any reward arrived.
"""
import contextlib
import copy
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lanyue.catalog import (TASKS, default_options, normalize_options,
                            summarize_options)
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from elite_sweep_plan import Plan, STAGES, build_plan, parse_sweep_list
from lanyue_elite_sweep_list_runner import (LABEL, ROUTE,
                                           _consume_only_energy, _normalize,
                                           _rows, run_custom_sweep)


WALLET = "connector.roleHandler.getUserInfo"


class FakeSweepFlow:
    """A small mutable server stand-in, entirely local and in memory."""

    def __init__(self, energy=50, rows=None):
        self.info = {"uid": "fixture", "bag":{"item":{}}, "sweepEnergy": energy, "dungeon": {}}
        for mid, passed, used in (rows or [(30010, 5, 0), (30020, 3, 1),
                                          (30030, 0, 0), (30040, 1, 0)]):
            self.info["dungeon"][str(mid)] = {
                "id": mid, "passNum": passed, "dailyCount": used, "star": 3}
        self.calls = []
        self.enters = 0
        self.denied = []
        self.halted = False
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.enter_raise_on = set()
        self.enter_mutate = {}
        self.energy_delta = -10
        self.count_delta = 1
        self.after_sweep = None
        self.reply_maker = None
        self.wallet_raise_on = set()
        self.wallet_mutate = {}

    def deny(self, message):
        self.denied.append(str(message))
        self.halted = True

    def enter(self, flow, slot):
        assert flow is self
        self.enters += 1
        if self.enters in self.enter_raise_on:
            raise OSError("fixture enter unavailable")
        for hook in self.enter_mutate.get(self.enters, []):
            hook(self)
        return copy.deepcopy(self.info)

    def _user(self, n):
        if n in self.wallet_raise_on:
            raise OSError("fixture wallet unavailable")
        for key, delta in self.wallet_mutate.get(n, {}).items():
            self.wallet[key] += delta
        return {"code": 200, "user": dict(self.wallet)}

    def request(self, route, params):
        self.calls.append((route, copy.deepcopy(params)))
        if route == WALLET:
            return self._user(sum(1 for r, _ in self.calls if r == WALLET))
        assert route == ROUTE
        if self.after_sweep:
            self.after_sweep(self, params)
        else:
            mid = str(params["mid"])
            self.info["sweepEnergy"] += self.energy_delta
            self.info["dungeon"][mid]["dailyCount"] += self.count_delta
        if self.reply_maker:
            return self.reply_maker(self, params)
        energy = self.info.get("sweepEnergy")
        return {"code": 200, "give": [], "consume": [
            {"subType": "sweepEnergy", "count": 10, "remian": energy}]}

    @property
    def sweeps(self):
        return [(route, params) for route, params in self.calls if route == ROUTE]


def quiet_run(flow, info, rows, budget=100, slot=0):
    with patch("teacher_trial.enter", side_effect=flow.enter):
        with contextlib.redirect_stdout(io.StringIO()):
            return run_custom_sweep(flow, info, slot, rows, budget,
                                    sleep=lambda _: None)


class ParseAndConfigurationTests(unittest.TestCase):
    def test_text_supports_order_chinese_punctuation_whitespace_and_zero_rows(self):
        self.assertEqual(parse_sweep_list("30010：1， 30020:2；30030:0\r\n30040:1"),
                         [(30010, 1), (30020, 2), (30030, 0), (30040, 1)])
        self.assertEqual(parse_sweep_list("30800:2"), [(30800, 2)])

    def test_text_rejects_bad_shape_unknown_duplicate_over_limit_and_all_zero(self):
        bad = ["", "  ", None, 123, "x" * 2001, "30010", "30010:1,",
               "30010:-1", "30010:+1", "30010:1.0", "30010:true",
               "30015:1", "99999:1", "30010:3", "30010:0",
               "30010:1,30010:2", "30010：1；30010:2"]
        for text in bad:
            with self.subTest(text=str(text)[:30]), self.assertRaises(ValueError):
                parse_sweep_list(text)

    def test_catalog_exposes_default_off_sweep_fields_and_legacy_summary(self):
        task = TASKS["RUN_ELITE_FREE"]
        self.assertEqual(default_options("RUN_ELITE_FREE"), {
            "stage": "auto", "end": "same", "mode": "card", "times": "1",
            "sweep_list": "", "sweep_budget": 0, "pickup_seconds": 25, "round_ms": 1200, "settle_extra_seconds": 0})
        self.assertNotIn("RUN_ELITE_FREE", REAL_TASK_KEYS[:5])
        self.assertTrue(next(o for o in task["options"] if o["key"] == "sweep_budget")["visible_if"] == [
            {"key": "mode", "in": ["sweep"]}])
        card = normalize_options("RUN_ELITE_FREE", {"mode": "card", "sweep_list": "30010:1"})
        self.assertNotIn("sweep_list", card)
        self.assertIn("自动选关", summarize_options(task, card))
        sweep = normalize_options("RUN_ELITE_FREE", {
            "mode": "sweep", "sweep_list": "30010:1,30040:2", "sweep_budget": 30})
        self.assertEqual(summarize_options(task, sweep),
                         "逐关耗能清单 · 按填写顺序 · 预算30点 · 每轮消耗10点速通能量 · 不购买")
        self.assertFalse(task["paid"])
        self.assertIn("不购买", "".join(task["rules"]))

    def _engine(self, td):
        return LegacyEngine(Path(td))

    def test_engine_accepts_ordered_independent_counts_and_maps_them(self):
        with TemporaryDirectory() as td:
            eng = self._engine(td)
            cfg = eng.validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": {
                "mode": "sweep", "sweep_list": "30010:1，30020:2,30030:0", "sweep_budget": 40}})
        self.assertEqual(cfg["ELITE_FREE_MODE"], "sweep")
        self.assertEqual(cfg["ELITE_SWEEP_ROWS"], [[30010, 1], [30020, 2], [30030, 0]])
        self.assertEqual(cfg["ELITE_SWEEP_BUDGET"], 40)

    def test_engine_rejects_invalid_sweep_but_ignores_text_for_old_modes(self):
        with TemporaryDirectory() as td:
            eng = self._engine(td)
            base = {"mode": "sweep", "sweep_list": "30010:1", "sweep_budget": 10}
            bad = [
                {"sweep_list": "30010:1,30010:2"},
                {"sweep_list": "30015:1"}, {"sweep_list": "30010:3"},
                {"sweep_list": "30010:0"}, {"sweep_list": "垃圾"},
                {"sweep_list": 123}, {"sweep_list": "30010:1" * 1000},
                {"sweep_budget": 0}, {"sweep_budget": 15}, {"sweep_budget": 1010},
                {"sweep_budget": True}, {"sweep_budget": "10"},
                {"sweep_budget": 10, "sweep_list": "30010:2"},
                {"sweep_budget": 10, "sweep_list": "30010:1,30020:1"},
            ]
            for change in bad:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    eng.validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": {**base, **change}})
            cfg = eng.validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": {
                "mode": "card", "sweep_list": "garbage", "sweep_budget": 999}})
            self.assertEqual(cfg["ELITE_FREE_MODE"], "card")
            self.assertEqual(cfg["ELITE_SWEEP_ROWS"], [])


class SweepInputAndPreflightTests(unittest.TestCase):
    def test_rows_drops_zero_and_rejects_bad_callers(self):
        self.assertEqual(_rows([(30010, 0), (30040, 2), [30020, 1]]),
                         ((30040, 2), (30020, 1)))
        for bad in (None, [], [()], [(30015, 1)], [(30010, True)],
                    [(30010, -1)], [(30010, 3)], [(30010, 1), (30010, 2)],
                    [(30010, 1), (30010, 0)], [(True, 1)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _rows(bad)

    def test_unsafe_arguments_do_not_even_refresh_or_write(self):
        flow = FakeSweepFlow()
        with patch("teacher_trial.enter", side_effect=AssertionError("must not refresh")):
            for rows, budget, slot, info in [
                ("bad", 10, 0, flow.info), ([(30010, 1)], 15, 0, flow.info),
                ([(30010, 1)], 0, 0, flow.info), ([(30010, 1)], True, 0, flow.info),
                ([(30010, 1)], 10, True, flow.info), ([(30010, 1)], 10, -1, flow.info),
                ([(30010, 1)], 10, 8, flow.info), ([(30010, 1)], 10, 0, []),
            ]:
                with self.subTest(budget=budget, slot=slot), self.assertRaises(ValueError):
                    run_custom_sweep(flow, info, slot, rows, budget, sleep=lambda _: None)
        self.assertEqual(flow.enters, 0)
        self.assertEqual(flow.calls, [])

    def test_budget_exceeded_or_too_poor_or_unavailable_rejects_whole_plan(self):
        cases = [
            (FakeSweepFlow(energy=100), "30010:2,30020:1", 20),  # cost30 > budget
            (FakeSweepFlow(energy=25), "30010:2", 30),  # budget > actual energy
            (FakeSweepFlow(energy=100), "30030:1", 10),  # stage not cleared
            (FakeSweepFlow(energy=100, rows=[(30010, 5, 2)]), "30010:1", 10),
            (FakeSweepFlow(energy=100), "30999:1", 10),  # not even a valid key
        ]
        for flow, rows, budget in cases:
            with self.subTest(rows=rows, budget=budget):
                try:
                    result = quiet_run(flow, flow.info, rows, budget)
                    self.assertEqual(result["status"], "blocked")
                    self.assertEqual(result["completed"], 0)
                    self.assertEqual(result["steps"], [])
                except ValueError:
                    # Out-of-family IDs are rejected as configuration errors.
                    pass
                self.assertEqual(flow.sweeps, [])
                self.assertEqual(flow.denied, [])

    def test_invalid_live_fields_stop_before_wallet_or_request(self):
        mutations = [
            lambda f: f.info.pop("sweepEnergy"), lambda f: f.info.__setitem__("sweepEnergy", -1),
            lambda f: f.info.__setitem__("sweepEnergy", True),
            lambda f: f.info.pop("dungeon"), lambda f: f.info.__setitem__("dungeon", []),
            lambda f: f.info["dungeon"].__setitem__("30010", None),
            lambda f: f.info["dungeon"]["30010"].pop("id"),
            lambda f: f.info["dungeon"]["30010"].__setitem__("id", 30020),
            lambda f: f.info["dungeon"]["30010"].__setitem__("passNum", -1),
            lambda f: f.info["dungeon"]["30010"].__setitem__("dailyCount", 3),
            lambda f: f.info["dungeon"]["30010"].__setitem__("dailyCount", False),
        ]
        for mutate in mutations:
            flow = FakeSweepFlow()
            mutate(flow)
            with self.subTest(case=len(flow.denied)), self.assertRaises(RuntimeError):
                quiet_run(flow, flow.info, "30010:1", 10)
            self.assertTrue(flow.halted)
            self.assertEqual(flow.sweeps, [])
            self.assertFalse(any(route == WALLET for route, _ in flow.calls))

    def test_wallet_read_failure_blocks_first_write(self):
        flow = FakeSweepFlow()
        flow.wallet_raise_on.add(1)
        with self.assertRaises(OSError):
            quiet_run(flow, flow.info, "30010:1", 10)
        self.assertEqual(flow.sweeps, [])


class SweepExecutionContractTests(unittest.TestCase):
    def test_ordered_independent_counts_use_only_sweep_route_and_verify_each_step(self):
        flow = FakeSweepFlow(energy=50)
        before_other = copy.deepcopy(flow.info["dungeon"]["30030"])
        wallet_calls = 0
        result = quiet_run(flow, flow.info, "30010:2,30030:0,30020:1,30040:1", 40)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["planned"], 4)
        self.assertEqual(result["completed"], 4)
        self.assertEqual(result["energy_spent"], 40)
        self.assertEqual(result["budget"], 40)
        self.assertTrue(result["wallet_unchanged"])
        self.assertEqual([s["energy_before"] for s in result["steps"]], [50, 40, 30, 20])
        self.assertEqual([s["energy_after"] for s in result["steps"]], [40, 30, 20, 10])
        self.assertEqual([s["mid"] for s in result["steps"]], [30010, 30010, 30020, 30040])
        self.assertEqual([p["mid"] for _, p in flow.sweeps], [30010, 30010, 30020, 30040])
        expected_passes = {30010: 5, 30020: 3, 30040: 1}
        self.assertEqual(flow.sweeps, [
            (ROUTE, {"mid": mid, "type": 0, "passNum": expected_passes[mid]})
            for mid in (30010, 30010, 30020, 30040)])
        self.assertEqual(flow.info["sweepEnergy"], 10)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 2)
        self.assertEqual(flow.info["dungeon"]["30020"]["dailyCount"], 2)
        self.assertEqual(flow.info["dungeon"]["30040"]["dailyCount"], 1)
        self.assertEqual(flow.info["dungeon"]["30030"], before_other)
        self.assertEqual(flow.enters, 9)
        # Baseline, immediate reply check and final refreshed check, per round.
        self.assertEqual([r for r, _ in flow.calls].count(WALLET), 12)
        self.assertTrue(all(r in (WALLET, ROUTE) for r, _ in flow.calls))
        self.assertEqual(flow.denied, [])

    def test_extra_round_pacing_preserves_readback_delays_and_fixed_plan(self):
        import lanyue_elite_runner as elite
        from lanyue.task_timing import apply_timings
        flow=FakeSweepFlow(energy=50)
        sleeps=[]
        with patch.object(elite, "ROUND_DELAY", 1.2), patch("teacher_trial.enter",side_effect=flow.enter):
            apply_timings(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE":{"round_ms":3500}})
            with contextlib.redirect_stdout(io.StringIO()):
                result=run_custom_sweep(flow,flow.info,0,"30010:2",20,sleep=sleeps.append)
        self.assertEqual(result["completed"],2)
        self.assertEqual(len(sleeps),3)
        self.assertAlmostEqual(sleeps[0],1.2)
        self.assertAlmostEqual(sleeps[1],2.3)
        self.assertAlmostEqual(sleeps[2],1.2)
        self.assertEqual(len(flow.sweeps),2)

    def test_energy_boundary_rejects_shortfall_and_accepts_exact_two_rounds(self):
        flow = FakeSweepFlow(energy=15)
        result = quiet_run(flow, flow.info, "30010:2", 20)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(flow.sweeps, [])
        flow = FakeSweepFlow(energy=25)
        result = quiet_run(flow, flow.info, "30010:2", 20)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["planned"], 2)
        self.assertEqual(result["completed"], 2)
        self.assertEqual(result["energy_spent"], 20)
        self.assertEqual(flow.info["sweepEnergy"], 5)

    def test_passnum_as_input_is_unchanged_and_server_decides_daily_delta(self):
        flow = FakeSweepFlow()
        quiet_run(flow, flow.info, [(30010, 1)], 10)
        self.assertEqual(flow.sweeps[0][1], {"mid": 30010, "type": 0, "passNum": 5})

    def test_different_client_counts_are_rejected_by_postcheck(self):
        for kwargs in ({"energy_delta": -20}, {"energy_delta": 0},
                       {"count_delta": 0}, {"count_delta": 2}):
            with self.subTest(**kwargs):
                flow = FakeSweepFlow()
                for name, value in kwargs.items():
                    setattr(flow, name, value)
                with self.assertRaises(RuntimeError):
                    quiet_run(flow, flow.info, "30010:1", 10)
                self.assertEqual(len(flow.sweeps), 1)
                self.assertTrue(flow.halted)

    def test_transport_and_nonsuccess_do_not_retry(self):
        for mode in ("raise", "none", "list", "code", "error"):
            with self.subTest(mode=mode):
                flow = FakeSweepFlow()
                def reply(f, p):
                    if mode == "raise":
                        raise OSError("network uncertain")
                    return {"none": None, "list": [], "code": {"code": 500},
                            "error": {"code": 200, "error": "busy"}}[mode]
                flow.reply_maker = reply
                with self.assertRaises(RuntimeError):
                    quiet_run(flow, flow.info, "30010:1", 10)
                self.assertEqual(len(flow.sweeps), 1)
                self.assertEqual(len(flow.denied), 1)

    def test_consume_must_be_only_sweep_energy(self):
        for extra in ([{"subType": "sweepEnergy", "count": 10}],):
            _consume_only_energy(FakeSweepFlow(), {"consume": extra})
        for bad in (None, [], [{"subType":"sweepEnergy"}], "", {}, 0, [None], [{"subType": "yuanbao", "count": 1}],
                    [{"subType": "sweepEnergy", "count": 0}],
                    [{"subType": "sweepEnergy", "count": True}],
                    [{"subType": "sweepEnergy", "count": "10"}]):
            flow = FakeSweepFlow()
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                _consume_only_energy(flow, {"consume": bad})
            self.assertTrue(flow.halted)

    def test_wallet_change_after_reply_or_at_final_refresh_stops_no_retry(self):
        flow = FakeSweepFlow()
        flow.wallet_mutate[2] = {"ticket": 1}
        with self.assertRaises(RuntimeError):
            quiet_run(flow, flow.info, "30010:1", 10)
        self.assertEqual(len(flow.sweeps), 1)
        flow = FakeSweepFlow()
        flow.wallet_mutate[3] = {"yuanbao": -1}
        with self.assertRaises(RuntimeError):
            quiet_run(flow, flow.info, "30010:1", 10)
        self.assertEqual(len(flow.sweeps), 1)

    def test_postwrite_snapshot_anomalies_stop_immediately(self):
        def other_touch(f, p):
            f.info["sweepEnergy"] -= 10
            f.info["dungeon"][str(p["mid"])]["dailyCount"] += 1
            f.info["dungeon"]["30020"]["star"] = 99  # ignored by normalized raw
        # star isn't part of checked raw, so the base other mutation is valid.
        flow = FakeSweepFlow()
        flow.after_sweep = other_touch
        self.assertEqual(quiet_run(flow, flow.info, "30010:1", 10)["completed"], 1)

        def mutate_case(kind):
            def apply(f, p):
                m = str(p["mid"])
                d = f.info["dungeon"]
                if kind == "energy_up":
                    f.info["sweepEnergy"] += 1
                elif kind == "target_none":
                    d.pop(m)
                elif kind == "target_id":
                    d[m]["id"] = 30020
                elif kind == "target_pass":
                    d[m]["passNum"] += 1
                elif kind == "target_used":
                    d[m]["dailyCount"] = 3
                elif kind == "other_count":
                    d["30020"]["dailyCount"] += 1
                elif kind == "other_pass":
                    d["30020"]["passNum"] += 1
                elif kind == "extra_record":
                    d["30500"] = {"id": 30500, "passNum": 1, "dailyCount": 0}
                elif kind == "removed_other":
                    d.pop("30020")
                elif kind == "energy_type":
                    f.info["sweepEnergy"] = "40"
                elif kind == "dungeon_type":
                    f.info["dungeon"] = []
            return apply

        for kind in ("energy_up", "target_none", "target_id", "target_pass",
                     "target_used", "other_count", "other_pass", "extra_record",
                     "removed_other", "energy_type", "dungeon_type"):
            with self.subTest(kind=kind):
                flow = FakeSweepFlow()
                flow.after_sweep = mutate_case(kind)
                with self.assertRaises(RuntimeError):
                    quiet_run(flow, flow.info, "30010:1", 10)
                self.assertEqual(len(flow.sweeps), 1)
                self.assertTrue(flow.halted)

    def test_refresh_failure_before_or_after_write_never_retries(self):
        flow = FakeSweepFlow()
        flow.enter_raise_on.add(2)  # initial read is call 1; preflight before first request is 2
        with self.assertRaises(OSError):
            quiet_run(flow, flow.info, "30010:1", 10)
        self.assertEqual(flow.sweeps, [])
        flow = FakeSweepFlow()
        flow.enter_raise_on.add(3)  # post-write refresh is call 3
        with self.assertRaises(OSError):
            quiet_run(flow, flow.info, "30010:1", 10)
        self.assertEqual(len(flow.sweeps), 1)

    def test_between_preview_and_first_request_state_change_blocks_write(self):
        for kind in ("energy", "count", "other", "revision"):
            with self.subTest(kind=kind):
                flow = FakeSweepFlow()
                def mutate(f):
                    if kind == "energy":
                        f.info["sweepEnergy"] = 40
                    elif kind == "count":
                        f.info["dungeon"]["30010"]["dailyCount"] = 1
                    elif kind == "other":
                        f.info["dungeon"]["30020"]["dailyCount"] = 2
                    else:
                        f.info["dungeon"]["30040"]["passNum"] = 2
                flow.enter_mutate[2] = [mutate]
                with self.assertRaises(RuntimeError):
                    quiet_run(flow, flow.info, "30010:1", 10)
                self.assertEqual(flow.sweeps, [])
                self.assertTrue(flow.halted)

    def test_unsafe_reply_consume_after_write_stops_without_second_step(self):
        for bad in ([{"subType": "yuanbao", "count": 1}], {}, "bad"):
            with self.subTest(bad=bad):
                flow = FakeSweepFlow()
                flow.reply_maker = lambda f, p: {"code": 200, "consume": bad}
                with self.assertRaises(RuntimeError):
                    quiet_run(flow, flow.info, "30010:1,30020:1", 20)
                self.assertEqual(len(flow.sweeps), 1)



class ReceiptTests(unittest.TestCase):
    def test_both_post_submit_wallet_timeouts_halt_batch(self):
        for call in (2, 3):
            with self.subTest(call=call):
                flow = FakeSweepFlow()
                flow.wallet_raise_on.add(call)
                with self.assertRaisesRegex(RuntimeError, "结果未知"):
                    quiet_run(flow, flow.info, "30010:1,30040:1", 20)
                self.assertTrue(flow.halted)
                self.assertEqual(len(flow.sweeps), 1)
                self.assertEqual(sum(route == WALLET for route,_ in flow.calls), call)


    def test_two_round_rewards(self):
        flow = FakeSweepFlow()
        def reply(f, params):
            stock = f.info["bag"]["item"]
            stock.setdefault("100", {"count": 7})["count"] += 3
            return {"code":200, "consume":[{"subType":"sweepEnergy","count":10}],
                    "give":[{"type":"item","subType":"100","count":n} for n in (1,2)]}
        flow.info["bag"]["item"]["100"] = {"count":7}
        flow.reply_maker = reply
        result = quiet_run(flow, flow.info, "30010:1,30040:1", 20)
        self.assertEqual([r["verified_items"] for r in result["steps"]], [{"100":3}]*2)

    def test_missing_baseline(self):
        f = FakeSweepFlow()
        f.info.pop("bag")
        with self.assertRaises(RuntimeError):
            quiet_run(f, f.info, "30010:2", 20)
        self.assertFalse(f.sweeps)

    def test_unverified_never_continues(self):
        for fault in ("code","consume","give","wrong","extra","owner","balance","unknown","missing_item"):
            with self.subTest(fault=fault):
                f = FakeSweepFlow()
                def reply(f, params):
                    charge = {"subType":"sweepEnergy","count":10}
                    result = {"code":200,"consume":[charge],"give":[]}
                    if fault in result: del result[fault]
                    if fault == "wrong": charge["count"] = 11
                    if fault == "extra": f.info["bag"]["item"]["9"] = {"count":1}
                    if fault == "owner": f.info["uid"] = "other"
                    if fault == "balance": charge["remian"] = 0
                    if fault == "unknown": result["give"] = [{"type":"other"}]
                    if fault == "missing_item": result["give"] = [{"type":"item","subType":"9","count":1}]
                    return result
                f.reply_maker = reply
                with self.assertRaises(RuntimeError):
                    quiet_run(f, f.info, "30010:2", 20)
                self.assertTrue(f.halted)
                self.assertEqual(len(f.sweeps),1)

if __name__ == "__main__":
    unittest.main()

