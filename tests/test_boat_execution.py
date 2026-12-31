"""Offline contracts for the separately armed Boat exchange worker.

Every flow and runner in this module is a local stub.  No test logs in,
connects to a game server, or sends an exchange request.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps", ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.boat_execution_runner import _Boundary
from lanyue.boat_engine import BoatExchangeRunner
from lanyue.boat_notes import store_notes, with_notes
from lanyue.engine import LegacyEngine
from tests.test_controlled_action import make_bound_engine, make_bound_app
from lanyue.service import ConflictError, ValidationError, Workbench
from lanyue.storage import Storage
from test_time_energy_batch import FakeTimeFlow
import boat_batch
import lanyue_time_energy_runner as single


SCOPE = "fixture-account:0"


def priced_boat(root, scope=SCOPE, flow=None):
    """Create the existing official-priced budget shape, without transport."""
    flow = flow or FakeTimeFlow(
        energy=11, dungeon={"100011": {"dailyCount": 2}},
        everyDaySetting={"landformChallengeCnt": 1}, demonTower={"count": 4},
        dungeonTreasure={"1400200": {"remainCnt": 1}, "1400600": {"remainCnt": 2}},
    )
    policy = single._policy_default()
    items, counts = [], {}
    for row in policy["rows"]:
        n = single._target(None, flow.info, row)["today_used"]
        items.append(dict(name=row["name"], cost=row["cost"], week_max=row["weekly_max"],
                          week_used=0, today=n, cap=n))
        counts[row["name"]] = n
    boat = with_notes(Path(root), scope, dict(energy=11, items=items))
    store_notes(Path(root), boat, dict(snapshot=boat["snapshot"], budget=11, counts=counts))
    boat = with_notes(Path(root), scope, boat)
    return boat, flow


class StubRunner:
    """Stubbed process manager; never opens a socket or a subprocess."""
    def __init__(self, mode="done"):
        self.mode, self.calls, self.stops = mode, [], []
        self.started, self.release = threading.Event(), threading.Event()
        self.executed_offset = 0

    def available(self, status=None, mode="exchange"):
        return True, ""

    def stop(self, token):
        self.stops.append(token)
        self.release.set()

    def run(self, token, request, emit, cancel):
        self.calls.append((token, copy.deepcopy(request)))
        play = request.get("mode") == "exchange_run"
        if play:
            saved = request["boat"]["saved"]
            steps = sum(saved["counts"].values())
            spent, remaining = saved["spent"], saved["remaining"]
        else:
            steps, spent, remaining = 5, 11, 0
        emit({"type": "stage", "stage": "connecting"})
        emit({"type": "stage", "stage": "checking"})
        if self.mode == "gate":
            self.started.set()
            cancel.wait(5)
            return {"terminal": None, "attempted": False, "cancelled": cancel.is_set(), "timed_out": False}
        if self.mode == "failed":
            return {"terminal": {"type": "error", "message": "fixture preflight failed"}, "attempted": False,
                    "cancelled": False, "timed_out": False}
        emit({"type": "stage", "stage": "submitting", "text": "fixture submit"})
        if self.mode == "raise":
            raise OSError("fixture manager exception")
        if self.mode == "invalid":
            return {"terminal": {"type": "result", "status": "done", "confirmed": 0, "spent": 0, "remaining": 0, "executed": 0},
                    "attempted": True, "cancelled": False, "timed_out": False}
        if self.mode == "wrong_done":
            return {"terminal": {"type": "result", "status": "done", "confirmed": steps - 1, "spent": spent, "remaining": remaining, "executed": steps - 1},
                    "attempted": True, "cancelled": False, "timed_out": False}
        if self.mode in ("unknown", "error"):
            return {"terminal": {"type": "error", "status": "unknown", "message": "fixture ambiguous reply"},
                    "attempted": True, "cancelled": False, "timed_out": False}
        emit({"type": "stage", "stage": "verifying"})
        return {
            "terminal": {"type": "result", "status": "done", "confirmed": steps, "spent": spent, "remaining": remaining,
                         **({"executed": steps + self.executed_offset} if play else {}),
                         "summary": "离线适配器核对完成（桩）", "note": "仅本地桩，无真号请求。",
                         "facts": [{"label": "确认完成", "value": "5 笔"}]},
            "attempted": True, "cancelled": False, "timed_out": False,
        }


class SummaryTests(unittest.TestCase):
    def test_summary_matches_saved_order_without_network(self):
        with tempfile.TemporaryDirectory() as d:
            boat, flow = priced_boat(d)
            result = boat_batch.authorization_summary(boat)
            self.assertEqual((result["steps"], result["spent"], result["remaining"], result["budget"]), (5, 11, 0, 11))
            self.assertEqual(sum(row["count"] for row in result["projects"]), 5)
            self.assertEqual(sum(row["cost"] for row in result["projects"]), 11)
            self.assertEqual(result["scope"], SCOPE)
            self.assertEqual(flow.calls, [])

    def test_summary_rejects_unpriced_or_tampered_shape(self):
        with tempfile.TemporaryDirectory() as d:
            boat, _ = priced_boat(d)
            cases = []
            x = copy.deepcopy(boat); x["saved"]["budget"] = 10; cases.append(x)
            x = copy.deepcopy(boat); x["saved"]["spent"] = 10; cases.append(x)
            x = copy.deepcopy(boat); x["saved"]["stale"] = True; cases.append(x)
            x = copy.deepcopy(boat); x["saved"]["remaining"] = -1; cases.append(x)
            for bad in cases:
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    boat_batch.authorization_summary(bad)


class BoundaryTests(unittest.TestCase):
    class Raw:
        user_agent = "offline-fixture"
        halted = False
        def __init__(self, reply=None):
            self.calls, self.reply = [], reply
        def request(self, route, payload):
            self.calls.append((route, copy.deepcopy(payload)))
            if self.reply == "raise":
                raise ConnectionError("fixture lost reply")
            if route == "connector.roleHandler.getUserInfo":
                return {"code": 200, "user": {"ticket": 88, "yuanbao": 77}}
            return self.reply or {"code": 200, "consume": [], "give": []}

    class Session:
        def __init__(self):
            self.events = []
        def emit(self, event):
            self.events.append(event)

    def boundary(self, raw):
        policy = single._policy_default()
        return _Boundary(raw, 0, policy, single, self.Session())

    def test_only_confirmed_rows_and_exact_copy_counts_reach_transport(self):
        policy = single._policy_default()
        plain_rows = [row for row in policy["rows"] if row["type"] != 0]
        self.assertGreaterEqual(len(plain_rows), 2)
        first, second = plain_rows[0], plain_rows[1]
        steps = ((first["id"], ("row", first["id"]), first["cost"]),
                 (first["id"], ("row", first["id"]), first["cost"]),
                 (second["id"], ("row", second["id"]), second["cost"]))
        raw = self.Raw()
        guard = self.boundary(raw)
        guard.authorize(steps, 99)
        with self.assertRaises(PermissionError):
            guard.authorize(steps, 99)  # one-shot authorization
        route = single.ROUTES[first["type"]]
        self.assertEqual(guard.request(route, {"energyId": first["id"]})["code"], 200)
        self.assertEqual(guard.request(route, {"energyId": first["id"]})["code"], 200)
        self.assertTrue(guard.attempted)
        with self.assertRaises(RuntimeError):
            guard.request(route, {"energyId": first["id"]})  # third copy denied
        self.assertEqual(len(raw.calls), 2)
        self.assertTrue(all(r == route for r, _ in raw.calls))
        self.assertEqual(sum(e.get("stage") == "submitting" for e in guard.session.events), 2)
        self.assertEqual(sum(e.get("stage") == "verifying" for e in guard.session.events), 2)

    def test_unknown_route_or_payload_never_reaches_raw_flow(self):
        policy = single._policy_default()
        row = next(row for row in policy["rows"] if row["type"] in (1, 2, 4))
        raw = self.Raw()
        guard = self.boundary(raw)
        guard.authorize(((row["id"], ("row", row["id"]), row["cost"]),), row["cost"])
        bad = [("scene.equipHandler.advance", {"energyId": row["id"]}),
               (single.ROUTES[row["type"]], {"energyId": row["id"], "extra": 1}),
               (single.ROUTES[row["type"]], {"energyId": row["id"] + 1}),
               ("connector.entryHandler.entry", {"index": 1, "userAgent": "offline-fixture"})]
        for route, payload in bad:
            with self.subTest(route=route):
                guard = self.boundary(raw)
                guard.authorize(((row["id"], ("row", row["id"]), row["cost"]),), row["cost"])
                with self.assertRaises(RuntimeError):
                    guard.request(route, payload)
        self.assertEqual(raw.calls, [])

    def test_authorization_binds_stage_item_type_and_budget_totals(self):
        policy = single._policy_default()
        stage_row = next(row for row in policy["rows"] if row["type"] == 0 and len(row["dungeons"]) > 1)
        plain_row = next(row for row in policy["rows"] if row["id"] == 4)
        raw = self.Raw()
        wrong = [
            ((plain_row["id"], ("row", plain_row["id"] + 1), plain_row["cost"]), 99),
            ((plain_row["id"], ("stage", 30010), plain_row["cost"]), 99),
            ((stage_row["id"], ("stage", stage_row["dungeons"][0] + 1), stage_row["cost"]), 99),
            ((stage_row["id"], ("row", stage_row["id"]), stage_row["cost"]), 99),
            ((plain_row["id"], ("row", plain_row["id"]), plain_row["cost"]), 1),
            ((plain_row["id"], ("row", plain_row["id"]), plain_row["cost"] + 1), 99),
        ]
        for steps, budget in wrong:
            with self.subTest(steps=steps, budget=budget):
                guard = self.boundary(raw)
                with self.assertRaises(ValueError):
                    guard.authorize((steps,), budget)
                self.assertFalse(guard.authorized or guard.attempted)
        # Per-rid targets are bound, not merely members of one global set.
        second = stage_row["dungeons"][1]
        guard = self.boundary(raw)
        guard.authorize(((stage_row["id"], ("stage", stage_row["dungeons"][0]), stage_row["cost"]),), 99)
        with self.assertRaises(RuntimeError):
            guard.request(single.ROUTES[stage_row["type"]],
                          {"energyId": stage_row["id"], "dungeonId": second})
        self.assertEqual(raw.calls, [])

    def test_stage_zero_and_lost_reply_consume_allowance_without_retry(self):
        policy = single._policy_default()
        row = next(row for row in policy["rows"] if row["type"] == 0)
        did = row["dungeons"][0]
        raw = self.Raw()
        guard = self.boundary(raw)
        guard.authorize(((row["id"], ("stage", did), row["cost"]),), row["cost"])
        self.assertEqual(guard.request(single.ROUTES[0], {"energyId": row["id"], "dungeonId": did})["code"], 200)
        raw = self.Raw("raise")
        guard = self.boundary(raw)
        guard.authorize(((row["id"], ("stage", did), row["cost"]),), row["cost"])
        with self.assertRaises(ConnectionError):
            guard.request(single.ROUTES[0], {"energyId": row["id"], "dungeonId": did})
        self.assertEqual(guard.remaining[row["id"]], 0)
        self.assertEqual(len(raw.calls), 1)

    def test_refresh_and_wallet_only_follow_exact_boundary(self):
        raw = self.Raw()
        guard = self.boundary(raw)
        self.assertEqual(guard.request("connector.roleHandler.getUserInfo", {})["code"], 200)
        self.assertEqual(guard.request("connector.entryHandler.entry",
                                       {"index": 0, "userAgent": "offline-fixture"})["code"], 200)
        for route, payload in [("connector.roleHandler.getUserInfo", {"x": 1}),
                               ("connector.entryHandler.entry", {"index": 1, "userAgent": "offline-fixture"}),
                               ("connector.entryHandler.entry", {"index": 0, "userAgent": "other"})]:
            with self.assertRaises(RuntimeError):
                guard.request(route, payload)
        self.assertEqual(len(raw.calls), 2)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-boat-offline-")
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.engine = make_bound_engine(self.data)
        self.bench = self.new_bench()
        self.scope=self.bench.storage.current_scope()
        self.assertIsNotNone(self.scope)
        self.bench.real_only = True
        self.bench.boat_live_enabled = True
        self.runner = StubRunner()
        self.bench.boat_runner = self.runner
        self.boat, _ = priced_boat(self.data,scope=self.scope)
        self.install(self.boat)
        self.body = self.make_body()

    def new_bench(self):
        return Workbench(self.data, engine=self.engine)

    def install(self, boat, bench=None):
        bench = bench or self.bench
        bench._query_state = {"id": "time_energy_exchange", "status": "done",
                              "scope": self.scope, "boat": copy.deepcopy(boat)}

    def make_body(self, boat=None):
        summary = boat_batch.authorization_summary(boat or self.boat)
        return {**{key: summary[key] for key in ("scope", "snapshot", "steps", "spent", "budget", "remaining")},
                "acknowledge_unknown": False}

    def wait_finished(self):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.bench._boat_ctx is None:
                return self.bench.bootstrap()
            time.sleep(0.01)
        self.fail("stub worker did not finish")

    def test_default_enabled_explicit_off_and_invalid_fields_rejected(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LANYUE_BOAT_LIVE_EXCHANGE", None)
            bench = self.new_bench()
        self.assertTrue(bench.boat_live_enabled)
        bench.real_only = True
        bench._query_state = copy.deepcopy(self.bench._query_state)
        runner = StubRunner(); bench.boat_runner = runner
        with self.assertRaisesRegex(ValidationError, "未知字段"):
            bench.start_boat_execution({**self.body, "force": True})
        with self.assertRaisesRegex(ValidationError, "不支持的时光之舟执行方式"):
            bench.start_boat_execution({**self.body, "mode": "free_anything"})
        self.assertEqual(runner.calls, [])
        self.assertIsNone(bench._boat_ctx)
        with patch.dict(os.environ, {"LANYUE_BOAT_LIVE_EXCHANGE": "0"}, clear=False):
            disabled = self.new_bench()
        self.assertFalse(disabled.boat_live_enabled)
        disabled.real_only = True
        disabled._query_state = copy.deepcopy(self.bench._query_state)
        disabled.boat_runner = runner
        with self.assertRaisesRegex(ValidationError, "环境变量中关闭"):
            disabled.start_boat_execution(self.body)
        self.assertTrue(self.bench._query_state["boat"]["saved"])
        self.assertFalse(disabled.bootstrap()["boat_execution"]["enabled"])

    def test_exact_confirmation_done_consumes_saved_budget_once(self):
        started = self.bench.start_boat_execution(self.body)
        self.assertEqual(started["boat_execution"]["record"]["scope"], self.scope)
        boot = self.wait_finished()
        record = boot["boat_execution"]["record"]
        self.assertEqual((record["status"], record["confirmed"], record["spent"], record["remaining"]), ("done", 5, 11, 0))
        self.assertTrue(record["submitted"] and record["attempted"])
        self.assertEqual(len(self.runner.calls), 1)
        token, request = self.runner.calls[0]
        self.assertEqual(token, record["id"])
        self.assertEqual((request["slot"], request["scope"]), (0, self.scope))
        self.assertTrue(request["boat"]["saved"]["budget"] == 11)
        self.assertTrue(self.bench._query_state["boat"]["stale"])
        self.assertIsNone(self.bench._query_state["boat"]["saved"])
        refreshed = with_notes(self.data, self.scope, self.boat)
        self.assertIsNone(refreshed["saved"])
        self.assertNotIn("stale", refreshed)
        self.assertEqual(Storage(self.data).snapshot()["boat_executions"][0]["status"], "done")
        self.assertEqual(boot["boat_execution"]["history"][0]["id"], token)
        with self.assertRaisesRegex(ConflictError, "有效的逐项预算"):
            self.bench.start_boat_execution(self.body)
        self.assertEqual(len(self.runner.calls), 1)

    def test_notebook_retirement_failure_blocks_start_without_spending_approval(self):
        with patch("lanyue.boat_notes.consume_notes", side_effect=OSError("disk locked")):
            with self.assertRaisesRegex(ConflictError, "无法作废旧预算"):
                self.bench.start_boat_execution(self.body)
        self.assertEqual(self.runner.calls, [])
        self.assertIsNone(self.bench._boat_ctx)
        self.assertTrue(self.bench._query_state["boat"]["saved"])
        self.assertFalse(self.bench._query_state["boat"].get("stale"))
        self.assertTrue(with_notes(self.data, self.scope, self.boat)["saved"])
        self.assertEqual(Storage(self.data).snapshot()["boat_executions"], [])

    def test_confirmation_cannot_be_replayed_or_edited(self):
        cases = []
        for key, value in [("scope", "other:0"), ("snapshot", "0" * 32), ("steps", True),
                           ("spent", 10), ("budget", True), ("remaining", -1)]:
            bad = copy.deepcopy(self.body); bad[key] = value; cases.append(bad)
        for key in ("scope", "snapshot", "steps", "spent", "budget", "remaining"):
            bad = dict(self.body); bad.pop(key); cases.append(bad)
        for key in ("acknowledge_unknown",):
            for value in (1, None, "true"):
                bad = dict(self.body); bad[key] = value; cases.append(bad)
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises((ConflictError, ValidationError)):
                    self.bench.start_boat_execution(bad)
        self.assertEqual(self.runner.calls, [])
        self.assertTrue(self.bench._query_state["boat"]["saved"])
        self.assertTrue(with_notes(self.data, self.scope, self.boat)["saved"])
        self.assertIsNone(self.bench._boat_ctx)

    def test_active_batch_excludes_tasks_plan_and_stop_before_boundary(self):
        self.runner.mode = "gate"
        self.bench.start_boat_execution(self.body)
        self.assertTrue(self.runner.started.wait(4))
        with self.assertRaisesRegex(ConflictError, "逐项兑换"):
            self.bench.set_plan([])
        with self.assertRaisesRegex(ConflictError, "逐项兑换"):
            self.bench.start_run()
        with self.assertRaisesRegex(ConflictError, "逐项兑换"):
            self.bench.start_boat_execution(self.body)
        with self.assertRaisesRegex(ConflictError, "暂时不能改写本地预算"):
            self.bench.save_boat_notes({"snapshot": self.boat["snapshot"], "budget": 0, "counts": {}})
        stopped = self.bench.stop_boat_execution()
        self.assertEqual(stopped["boat_execution"]["record"]["status"], "stopped")
        self.assertEqual(len(self.runner.stops), 1)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIsNone(self.bench._boat_ctx)
        self.assertIn("没有发送", stopped["boat_execution"]["record"]["note"])
        self.assertEqual(Storage(self.data).snapshot()["boat_executions"][0]["status"], "stopped")

    def test_failure_before_boundary_is_not_submitted(self):
        self.runner.mode = "failed"
        self.bench.start_boat_execution(self.body)
        record = self.wait_finished()["boat_execution"]["record"]
        self.assertEqual(record["status"], "failed")
        self.assertFalse(record["attempted"] or record["submitted"])
        self.assertIn("fixture preflight failed", record["message"])
        self.assertEqual(record["facts"], [])

    def test_ambiguous_or_malformed_after_submit_is_unknown_and_clears_display_totals(self):
        for mode in ("unknown", "invalid", "wrong_done", "raise"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as other:
                self.temp.cleanup = lambda: None  # old directory is removed by TemporaryDirectory above
                self.data = Path(other)
                self.engine = make_bound_engine(self.data)
                self.bench = self.new_bench(); self.bench.real_only = True; self.bench.boat_live_enabled = True
                self.runner = StubRunner(mode); self.bench.boat_runner = self.runner
                self.boat, _ = priced_boat(self.data,scope=self.scope); self.install(self.boat)
                self.bench.start_boat_execution(self.make_body())
                boot = self.wait_finished()
                record = boot["boat_execution"]["record"]
                self.assertEqual(record["status"], "unknown")
                self.assertTrue(record["attempted"] and record["submitted"])
                self.assertEqual((record["facts"], record["rows"]), ([], []))
                self.assertIn("不要连续重试", record["message"])
                self.assertEqual(record["confirmed"], 0)
                self.assertIsNone(record["remaining"])
                self.assertEqual(len(self.runner.calls), 1)
                self.assertEqual(Storage(self.data).snapshot()["boat_executions"][0]["status"], "unknown")
                self.assertIsNone(with_notes(self.data, self.scope, self.boat)["saved"])
        # Restore the primary fixture for unittest cleanup.
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-boat-offline-restore-")
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)

    def test_restart_preserves_unknown_and_requires_fresh_read_plus_ack(self):
        self.runner.mode = "unknown"
        self.bench.start_boat_execution(self.body)
        self.assertEqual(self.wait_finished()["boat_execution"]["record"]["status"], "unknown")
        restarted = self.new_bench(); restarted.real_only = True; restarted.boat_live_enabled = True
        new_runner = StubRunner("done"); restarted.boat_runner = new_runner
        old = restarted.bootstrap()["boat_execution"]["record"]
        self.assertEqual(old["status"], "unknown")
        fresh, _ = priced_boat(self.data,scope=self.scope)
        self.install(fresh, restarted)
        new_body = self.make_body(fresh)
        with self.assertRaisesRegex(ConflictError, "上一次逐项兑换结果仍未知"):
            restarted.start_boat_execution(new_body)
        self.assertEqual(new_runner.calls, [])
        confirmed = dict(new_body, acknowledge_unknown=True)
        restarted.start_boat_execution(confirmed)
        deadline = time.monotonic() + 6
        while restarted._boat_ctx is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        boot = restarted.bootstrap()
        self.assertEqual(boot["boat_execution"]["record"]["status"], "done")
        self.assertTrue(boot["boat_execution"]["record"]["acknowledged_unknown"])
        self.assertEqual(len(new_runner.calls), 1)
        self.assertEqual([r["status"] for r in boot["boat_execution"]["history"][:2]], ["done", "unknown"])

    def test_exchange_and_play_requires_one_selected_project_before_consuming_authorization(self):
        request = {**self.body, "mode": "exchange_run"}
        with self.assertRaisesRegex(ValidationError, "只支持一个项目"):
            self.bench.start_boat_execution(request)
        self.assertEqual(self.runner.calls, [])
        self.assertIsNone(self.bench._boat_ctx)
        self.assertTrue(self.bench._query_state["boat"]["saved"])
        self.assertIsNone(self.bench.bootstrap()["boat_execution"]["record"])

    def single_project_boat(self):
        boat, _ = priced_boat(self.data,scope=self.scope)
        first = boat_batch.authorization_summary(boat)["projects"][0]
        counts = {item["name"]: 0 for item in boat["items"]}
        counts[first["name"]] = first["count"]
        budget = boat["energy"]
        store_notes(self.data, boat, dict(snapshot=boat["snapshot"], budget=budget, counts=counts))
        boat = with_notes(self.data, self.scope, boat)
        self.install(boat)
        return boat, first

    def test_play_mode_exchanges_and_executes_confirmed_single_project_with_exact_readback(self):
        boat, first = self.single_project_boat()
        request = {**self.make_body(boat), "mode": "exchange_run"}
        started = self.bench.start_boat_execution(request)
        self.assertEqual(started["boat_execution"]["record"]["mode"], "exchange_run")
        boot = self.wait_finished()
        record = boot["boat_execution"]["record"]
        # ``projects[].cost`` is the approved subtotal for the whole project.
        steps, spent = first["count"], first["cost"]
        self.assertEqual((record["status"], record["mode"], record["confirmed"], record["executed"],
                          record["spent"], record["remaining"]),
                         ("done", "exchange_run", steps, steps, spent, boat["energy"] - spent))
        self.assertIn(f"已执行并核对 {steps} 轮", record["summary"])
        self.assertEqual(record["rows"], [first])
        self.assertTrue(any(f["value"] == f"{steps} 轮" for f in record["facts"]))
        self.assertEqual(len(self.runner.calls), 1)
        actual = self.runner.calls[0][1]
        self.assertEqual(actual["mode"], "exchange_run")
        expected_counts = {item["name"]: 0 for item in boat["items"]}
        expected_counts[first["name"]] = first["count"]
        self.assertEqual(actual["boat"]["saved"]["counts"], expected_counts)
        self.assertIsNone(with_notes(self.data, self.scope, boat)["saved"])

    def test_play_mode_rejects_executed_count_mismatch_as_unknown(self):
        boat, first = self.single_project_boat()
        self.runner.executed_offset = -1
        self.bench.start_boat_execution({**self.make_body(boat), "mode": "exchange_run"})
        record = self.wait_finished()["boat_execution"]["record"]
        self.assertEqual((record["status"], record["confirmed"], record["executed"]), ("unknown", 0, 0))
        self.assertEqual((record["facts"], record["rows"]), ([], []))
        self.assertIn("副本执行成功", record["message"])
        self.assertEqual(len(self.runner.calls), 1)


class SubprocessTests(unittest.TestCase):
    """The actual parent/worker protocol, with a fixture game flow and no network."""
    def invoke(self, mode):
        temp = tempfile.TemporaryDirectory(prefix="lanyue-boat-process-")
        self.addCleanup(temp.cleanup)
        engine = make_bound_engine(Path(temp.name))
        boat, _ = priced_boat(temp.name)
        script = ROOT / "tests" / "fixtures" / "boat_fake_worker.py"
        runner = BoatExchangeRunner(engine, timeout=30, runner_script=script)
        token, events, env = "a" * 32, [], {"LANYUE_FIXTURE_BOAT_MODE": mode}
        request = {"slot": 0, "scope": SCOPE, "boat": boat}
        with patch.dict(os.environ, env):
            outcome = runner.run(token, request, events.append, threading.Event())
        runtime = engine.root / "boat-executions" / token / "runtime"
        calls = json.loads((runtime / "fixture-calls.json").read_text(encoding="utf-8"))
        connections = json.loads((runtime / "fixture-connected.json").read_text(encoding="utf-8"))
        return outcome, events, calls, connections

    def test_real_parent_worker_runs_confirmed_batch_with_only_fixture_transport(self):
        outcome, events, calls, connections = self.invoke("done")
        self.assertEqual(connections, 1)
        self.assertTrue(outcome["attempted"])
        self.assertIsNotNone(outcome["terminal"])
        terminal = outcome["terminal"]
        self.assertEqual((terminal["type"], terminal["status"]), ("result", "done"))
        self.assertEqual((terminal["confirmed"], terminal["spent"], terminal["remaining"]), (5, 11, 0))
        self.assertEqual(terminal["rows"], [])
        writes = [call for call in calls if call[0] != "connector.roleHandler.getUserInfo"
                  and call[0] != "connector.entryHandler.entry"]
        self.assertEqual(len(writes), 5)
        self.assertGreaterEqual(sum(call[0] == "connector.entryHandler.entry" for call in calls), 5)
        self.assertEqual(sum(event.get("stage") == "submitting" for event in events), 5)
        # The fixture recorded only real policy exchanges, never gift or double.
        self.assertTrue(all(call[0].startswith("scene.") for call in writes))

    def test_real_parent_worker_marks_ambiguous_after_submit_unknown(self):
        outcome, events, calls, connections = self.invoke("transport_after_submit")
        self.assertEqual(connections, 1)
        self.assertTrue(outcome["attempted"])
        self.assertEqual((outcome["terminal"]["type"], outcome["terminal"]["status"]), ("error", "unknown"))
        self.assertEqual(sum(event.get("stage") == "submitting" for event in events), 1)
        writes = [call for call in calls if call[0].startswith("scene.")]
        self.assertEqual(len(writes), 1)

    def test_real_parent_worker_pre_submit_refresh_failure_is_not_submitted(self):
        outcome, events, calls, connections = self.invoke("transport_during_refresh")
        self.assertEqual(connections, 1)
        self.assertFalse(outcome["attempted"])
        self.assertEqual((outcome["terminal"]["type"], outcome["terminal"]["status"]), ("error", "failed"))
        self.assertFalse(any(call[0].startswith("scene.") for call in calls))


if __name__ == "__main__":
    unittest.main()
