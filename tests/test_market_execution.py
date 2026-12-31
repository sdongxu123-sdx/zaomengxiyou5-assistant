"""Offline contracts for the separately armed, single-write market worker.

All game transports are local fakes. No test reads an account or writes to a
game server. The real parent/child protocol is exercised with a fake worker.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps", ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.engine import LegacyEngine
from tests.test_controlled_action import make_bound_engine, make_bound_app
from lanyue.market_engine import MarketWriteRunner
from lanyue.market_execution_runner import _Boundary, _Session
from lanyue.market_terms import completion_receipt, confirmation_terms, public_projection, same_projection
from lanyue.query_engine import ReadOnlyQueryRunner
from lanyue.service import ConflictError, ValidationError, Workbench
from lanyue.storage import Storage
from test_black_market_strict import FakeMarketFlow, ready_flow, snapshot
import lanyue_black_market_runner as market


SCOPE = "fixture-account:0"
OBSERVED = datetime(2026, 12, 10, 12, 0, tzinfo=timezone(timedelta(hours=8)))


def market_view(flow=None, policy=None):
    """Use the existing normalizer on a public status, never a real socket."""
    flow, policy = ready_flow() if flow is None else (flow, flow.policy)
    raw = market.public_status(snapshot(flow, policy), observed_at=OBSERVED)
    raw["ok"] = True
    return object.__new__(ReadOnlyQueryRunner)._normalize_market(raw)["market"]


class StubRunner:
    """In-memory process-manager stand-in; does not spawn or connect."""
    def __init__(self, mode="done"):
        self.mode, self.calls, self.stops = mode, [], []
        self.started, self.release = threading.Event(), threading.Event()

    def available(self, status=None):
        return True, ""

    def stop(self, token):
        self.stops.append(token)
        self.release.set()

    def run(self, token, request, emit, cancel):
        self.calls.append((token, copy.deepcopy(request)))
        emit({"type": "stage", "stage": "connecting"})
        emit({"type": "stage", "stage": "checking"})
        if self.mode == "gate":
            self.started.set()
            cancel.wait(5)
            return {"terminal": None, "attempted": False, "cancelled": cancel.is_set(), "timed_out": False}
        if self.mode == "failed":
            return {"terminal": {"type": "error", "message": "fixture preflight failed"}, "attempted": False,
                    "cancelled": False, "timed_out": False}
        emit({"type": "stage", "stage": "submitting"})
        if self.mode == "raise":
            raise OSError("fixture manager exception")
        if self.mode == "timeout":
            return {"terminal": None, "attempted": True, "cancelled": False, "timed_out": True}
        if self.mode == "unknown":
            return {"terminal": {"type": "error", "status": "unknown", "message": "fixture ambiguous reply"},
                    "attempted": True, "cancelled": False, "timed_out": False}
        terms = confirmation_terms(request["expected"], request["action"], request["shop_id"])
        receipt = completion_receipt(terms)
        if self.mode == "wrong_receipt":
            receipt = {**receipt, "spirit_after": receipt.get("spirit_after", 1) + 1}
        elif self.mode == "raw_receipt":
            receipt = {**receipt, "raw": "fixture raw reply must not pass"}
        elif self.mode == "missing_receipt":
            receipt = None
        emit({"type": "stage", "stage": "verifying"})
        return {"terminal": {"type": "result", "status": "done", "receipt": receipt},
                "attempted": True, "cancelled": False, "timed_out": False}


class TermsTests(unittest.TestCase):
    def test_one_buy_and_one_free_refresh_receipts_are_strict(self):
        view = market_view()
        buy = confirmation_terms(view, "buy", "101")
        self.assertEqual((buy["name"], buy["price"], buy["count"], buy["spirit_before"], buy["inventory_before"]),
                         ("灵草", 310, 1, 10000, 3))
        receipt = completion_receipt(buy)
        self.assertEqual((receipt["spirit_after"], receipt["inventory_after"]), (9690, 4))
        self.assertEqual(receipt, {**receipt})
        refresh = confirmation_terms(view, "free_refresh")
        result = completion_receipt(refresh)
        self.assertEqual((result["free_used_before"], result["free_used_after"], result["free_limit"], result["free_remaining"]),
                         (0, 1, 2, 1))
        self.assertFalse(same_projection({"flag": True}, {"flag": 1}))
        self.assertEqual(public_projection(view), buy["expected"])

    def test_tickets_discounts_bought_or_unaffordable_and_unknown_quota_rejected(self):
        view = market_view()
        for sid in ("102", "999"):
            with self.subTest(shop_id=sid), self.assertRaises(ValueError):
                confirmation_terms(view, "buy", sid)
        cases = [("buy", "101", {"bought": True}), ("buy", "101", {"eligible_now": False}),
                 ("buy", "101", {"affordable": False}), ("buy", "101", {"four_fold_ticket": True}),
                 ("buy", "101", {"currency": "点券"}), ("free_refresh", None, {"free_known": False}),
                 ("free_refresh", None, {"free_used": 2, "free_remaining": 0}),
                 ("free_refresh", None, {"free_remaining": 1})]
        for action, sid, changes in cases:
            changed = copy.deepcopy(view)
            if changes.get("currency") == "点券":
                changed["offers"][0]["currency"] = "点券"
            elif action == "buy":
                changed["offers"][0].update(changes)
            else:
                changed.update(changes)
            with self.subTest(action=action, changes=changes), self.assertRaises(ValueError):
                confirmation_terms(changed, action, sid)


class BoundaryTests(unittest.TestCase):
    def boundary(self, flow=None):
        flow, policy = ready_flow() if flow is None else (flow, flow.policy)
        return flow, policy, _Boundary(flow, 0, policy, _Session(io.StringIO()))

    def test_write_requires_one_authorization_then_one_arm_and_is_consumed(self):
        flow, policy, b = self.boundary()
        suffix = policy["suffix"]
        with self.assertRaises(PermissionError):
            b.arm()
        with self.assertRaises(RuntimeError):
            b.request("scene.shopHandler.buyBlackMarket" + suffix, {"shopId": 101})
        flow, policy, b = self.boundary()
        b.authorize("buy", "101")
        with self.assertRaises(PermissionError):
            b.authorize("buy", "101")
        with self.assertRaises(RuntimeError):
            b.request("scene.shopHandler.buyBlackMarket" + suffix, {"shopId": 101})
        flow, policy, b = self.boundary()
        b.authorize("buy", "101")
        b.arm()
        reply = b.request("scene.shopHandler.buyBlackMarket" + suffix, {"shopId": 101})
        self.assertEqual(reply["code"], 200)
        self.assertTrue(b.attempted)
        with self.assertRaises(RuntimeError):
            b.request("scene.shopHandler.buyBlackMarket" + suffix, {"shopId": 101})

    def test_other_routes_or_payloads_never_reach_raw_transport(self):
        for action, sid, route, payload in [
            ("buy", "101", "scene.shopHandler.buyBlackMarket_activity", {"shopId": 102}),
            ("buy", "101", "scene.shopHandler.buyBlackMarket_activity", {"shopId": "101"}),
            ("buy", "101", "scene.shopHandler.buyBlackMarket_activity", {"shopId": 101, "extra": 1}),
            ("buy", "101", "scene.shopHandler.freeForceRefreshBlackMarket_activity", {}),
            ("free_refresh", None, "scene.shopHandler.freeForceRefreshBlackMarket_activity", {"force": True}),
            ("free_refresh", None, "scene.shopHandler.buyBlackMarket_activity", {"shopId": 101}),
            ("buy", "101", "connector.roleHandler.getUserInfo", {"extra": True}),
            ("buy", "101", "connector.entryHandler.entry", {"index": 1, "userAgent": "offline-black-market-fixture"}),
        ]:
            with self.subTest(action=action, route=route, payload=payload):
                flow, policy, b = self.boundary()
                b.authorize(action, sid)
                b.arm()
                with self.assertRaises((RuntimeError, PermissionError)):
                    b.request(route, payload)
                self.assertTrue(b.halted)
                self.assertEqual(flow.calls, [])

    def test_only_fixed_reads_and_exact_refresh_pass(self):
        flow, policy, b = self.boundary()
        suffix = policy["suffix"]
        self.assertEqual(b.request("connector.roleHandler.getUserInfo", {})["code"], 200)
        self.assertEqual(b.request("scene.shopHandler.getBlackMarket" + suffix, {})["code"], 200)
        b.authorize("free_refresh")
        b.arm()
        self.assertEqual(b.request("scene.shopHandler.freeForceRefreshBlackMarket" + suffix, {})["code"], 200)
        self.assertEqual([call[0] for call in flow.calls], ["connector.roleHandler.getUserInfo",
                         "scene.shopHandler.getBlackMarket" + suffix, "scene.shopHandler.freeForceRefreshBlackMarket" + suffix])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-market-offline-")
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.engine = make_bound_engine(self.data)
        self.bench = self.new_bench()
        self.addCleanup(self.bench.stop_market_execution)
        self.bench.real_only = True
        self.bench.market_live_enabled = True
        self.runner = StubRunner()
        self.bench.market_runner = self.runner
        self.scope = self.bench.storage.current_scope()
        self.view = self.install()

    def new_bench(self):
        return Workbench(self.data, engine=self.engine)

    def install(self, bench=None):
        bench = bench or self.bench
        view = market_view()
        bench._query_state = {"id": "black_market_status", "status": "done", "scope": self.scope, "market": view}
        return view

    def body(self, view=None, action="buy", sid="101", **changes):
        view = view or self.bench._query_state["market"]
        value = {"scope": self.scope, "action": action, "shop_id": sid, "policy_id": view["policy_id"],
                 "observed_at": view["observed_at"], "confirm": True, "acknowledge_unknown": False}
        value.update(changes)
        return value

    def wait_finished(self):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.bench._market_ctx is None:
                return self.bench.bootstrap()
            time.sleep(0.01)
        self.fail("stub market worker did not finish")

    def test_default_closed_and_confirmation_must_be_exact(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LANYUE_MARKET_LIVE_WRITE", None)
            bench = self.new_bench()
        self.assertFalse(bench.market_live_enabled)
        bench.real_only = True
        bench.market_runner = self.runner
        self.install(bench)
        with self.assertRaisesRegex(ValidationError, "默认关闭"):
            bench.start_market_execution(self.body(bench._query_state["market"]))
        for changes in ({"force": True}, {"confirm": False}, {"confirm": 1}, {"confirm": "true"}, {"confirm": None},
                        {"acknowledge_unknown": 1}, {"action": "force_refresh"}, {"shop_id": None},
                        {"shop_id": 101}, {"shop_id": "102"}, {"shop_id": "999"}, {"action": "free_refresh"},
                        {"scope": "other:0"}, {"policy_id": "0" * 16}, {"observed_at": "2026-12-10T12:00:00+08:00"}):
            bad = self.body(**changes)
            if changes.get("action") == "force_refresh":
                bad["shop_id"] = None
            if changes.get("policy_id") == "0" * 16:
                pass
            with self.subTest(changes=changes), self.assertRaises((ValidationError, ConflictError)):
                bench.start_market_execution(bad)
        for key in ("scope", "action", "shop_id", "policy_id", "observed_at", "confirm", "acknowledge_unknown"):
            bad = self.body(); bad.pop(key)
            with self.subTest(missing=key), self.assertRaises(ValidationError):
                bench.start_market_execution(bad)
        self.assertEqual(self.runner.calls, [])
        self.assertIsNone(bench._market_ctx)
        self.assertFalse(bench._query_state["market"].get("consumed", False))
        self.assertFalse(bench.bootstrap()["market_execution"]["enabled"])

    def test_exact_buy_done_is_verified_once_and_snapshot_consumed(self):
        started = self.bench.start_market_execution(self.body())
        initial = started["market_execution"]["record"]
        self.assertIn(initial["status"], ("checking", "submitting", "verifying", "done"))
        self.assertEqual((initial["action"], initial["shop_id"]), ("buy", "101"))
        self.assertTrue(started["market_execution"]["enabled"])
        boot = self.wait_finished()
        record = boot["market_execution"]["record"]
        self.assertEqual(record["status"], "done")
        self.assertTrue(record["submitted"] and record["attempted"])
        self.assertIn("灵草", record["summary"])
        self.assertIn("10000 → 9690", record["summary"])
        self.assertIn("3 → 4", record["summary"])
        self.assertTrue(any("点券与元宝未变" in fact["value"] for fact in record["facts"]))
        self.assertEqual(len(self.runner.calls), 1)
        token, request = self.runner.calls[0]
        self.assertEqual(token, record["id"])
        expected_slot = int(self.scope.rsplit(":", 1)[-1])
        self.assertEqual((request["slot"], request["scope"], request["action"], request["shop_id"]), (expected_slot, self.scope, "buy", "101"))
        self.assertTrue(same_projection(request["expected"], public_projection(self.view)))
        self.assertTrue(self.bench._query_state["market"]["consumed"])
        self.assertEqual(Storage(self.data).snapshot()["market_executions"][0]["status"], "done")
        with self.assertRaisesRegex(ConflictError, "已经提交过一次"):
            self.bench.start_market_execution(self.body())
        self.assertEqual(len(self.runner.calls), 1)

    def test_one_free_refresh_has_distinct_receipt_and_never_buys(self):
        self.bench.start_market_execution(self.body(action="free_refresh", sid=None))
        boot = self.wait_finished()
        record = boot["market_execution"]["record"]
        self.assertEqual(record["status"], "done")
        self.assertIn("0 → 1 次", record["summary"])
        self.assertIn("剩余 1 次", record["summary"])
        self.assertIn("灵魂、点券与元宝未变", record["summary"])
        self.assertEqual(self.runner.calls[0][1]["action"], "free_refresh")
        self.assertIsNone(self.runner.calls[0][1]["shop_id"])

    def test_active_worker_is_exclusive_and_stop_before_boundary_sends_nothing(self):
        self.runner.mode = "gate"
        self.bench.start_market_execution(self.body())
        self.assertTrue(self.runner.started.wait(4))
        with self.assertRaises(ConflictError):
            self.bench.start_market_execution(self.body())
        with self.assertRaises(ConflictError):
            self.bench.set_plan([])
        with self.assertRaises(ConflictError):
            self.bench.start_run()
        with self.assertRaises(ConflictError):
            self.bench.start_action("not-important")
        stopped = self.bench.stop_market_execution()
        record = stopped["market_execution"]["record"]
        self.assertEqual(record["status"], "stopped")
        self.assertFalse(record["attempted"] or record["submitted"])
        self.assertIn("没有发送", record["note"])
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIsNone(self.bench._market_ctx)
        self.assertEqual(Storage(self.data).snapshot()["market_executions"][0]["status"], "stopped")

    def test_failure_before_boundary_is_not_submitted(self):
        self.runner.mode = "failed"
        self.bench.start_market_execution(self.body())
        record = self.wait_finished()["market_execution"]["record"]
        self.assertEqual(record["status"], "failed")
        self.assertFalse(record["attempted"] or record["submitted"])
        self.assertIn("fixture preflight failed", record["message"])
        self.assertEqual(record["facts"], [])

    def test_uncertain_or_mismatched_result_is_unknown_and_never_claimed(self):
        for mode in ("unknown", "wrong_receipt", "raw_receipt", "missing_receipt", "raise", "timeout"):
            with self.subTest(mode=mode):
                temp = tempfile.TemporaryDirectory(prefix="lanyue-market-uncertain-")
                self.addCleanup(temp.cleanup)
                data = Path(temp.name)
                engine = make_bound_engine(data)
                bench = Workbench(data, engine=engine)
                bench.real_only = True
                bench.market_live_enabled = True
                runner = StubRunner(mode)
                bench.market_runner = runner
                scope = bench.storage.current_scope()
                view = self.install(bench)
                bench.start_market_execution(self.body(view, scope=scope))
                deadline = time.monotonic() + 6
                while bench._market_ctx is not None and time.monotonic() < deadline:
                    time.sleep(0.01)
                record = bench.bootstrap()["market_execution"]["record"]
                self.assertEqual(record["status"], "unknown")
                self.assertTrue(record["attempted"] and record["submitted"])
                self.assertEqual((record["facts"], record["rows"]), ([], []))
                self.assertIn("不要连续重试", record["message"])
                self.assertEqual(record["summary"], "已到达黑市提交边界，但未取得可确认的完成结果。")
                self.assertEqual(Storage(data).snapshot()["market_executions"][0]["status"], "unknown")

    def test_restart_keeps_unknown_and_needs_fresh_read_and_explicit_ack(self):
        self.runner.mode = "unknown"
        self.bench.start_market_execution(self.body())
        self.assertEqual(self.wait_finished()["market_execution"]["record"]["status"], "unknown")
        restarted = self.new_bench()
        restarted.real_only = True
        restarted.market_live_enabled = True
        fresh_runner = StubRunner("done")
        restarted.market_runner = fresh_runner
        self.assertEqual(restarted.bootstrap()["market_execution"]["record"]["status"], "unknown")
        fresh = self.install(restarted)
        before = self.body(fresh)
        with self.assertRaisesRegex(ConflictError, "上一次黑市操作结果仍未知"):
            restarted.start_market_execution(before)
        self.assertEqual(fresh_runner.calls, [])
        self.assertFalse(restarted._query_state["market"].get("consumed", False))
        restarted.start_market_execution(dict(before, acknowledge_unknown=True))
        deadline = time.monotonic() + 6
        while restarted._market_ctx is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        boot = restarted.bootstrap()
        record = boot["market_execution"]["record"]
        self.assertEqual(record["status"], "done")
        self.assertTrue(record["acknowledged_unknown"])
        self.assertEqual(len(fresh_runner.calls), 1)
        self.assertEqual([row["status"] for row in boot["market_execution"]["history"][:2]], ["done", "unknown"])


class SubprocessTests(unittest.TestCase):
    """Real parent and child entry point over an in-memory fake transport."""
    def invoke(self, mode="done", action="buy", sid="101"):
        temp = tempfile.TemporaryDirectory(prefix="lanyue-market-process-")
        self.addCleanup(temp.cleanup)
        engine = make_bound_engine(Path(temp.name))
        view = market_view()
        terms = confirmation_terms(view, action, sid)
        script = ROOT / "tests" / "fixtures" / "market_fake_worker.py"
        runner = MarketWriteRunner(engine, timeout=30, runner_script=script)
        token, events = "b" * 32, []
        request = {"slot": 0, "scope": SCOPE, **{k: terms[k] for k in ("policy_id", "action", "shop_id", "expected")}}
        with patch.dict(os.environ, {"LANYUE_FIXTURE_MARKET_MODE": mode}):
            outcome = runner.run(token, request, events.append, threading.Event())
        runtime = engine.root / "market-executions" / token / "runtime"
        calls = json.loads((runtime / "fixture-calls.json").read_text(encoding="utf-8"))
        connections = json.loads((runtime / "fixture-connected.json").read_text(encoding="utf-8"))
        return outcome, events, calls, connections, completion_receipt(terms)

    def test_real_parent_worker_buys_one_confirmed_soul_offer_only(self):
        outcome, events, calls, connections, expected = self.invoke()
        self.assertEqual(connections, 1)
        self.assertTrue(outcome["attempted"])
        self.assertEqual(outcome["terminal"]["type"], "result")
        self.assertEqual(outcome["terminal"]["status"], "done")
        self.assertEqual(outcome["terminal"]["receipt"], expected)
        writes = [call for call in calls if call[0].startswith("scene.shopHandler.") and "getBlackMarket" not in call[0]]
        self.assertEqual(writes, [["scene.shopHandler.buyBlackMarket_activity", {"shopId": 101}]])
        self.assertEqual(sum(e.get("stage") == "submitting" for e in events), 1)
        self.assertEqual(sum(e.get("stage") == "verifying" for e in events), 1)
        self.assertTrue(any(call[0] == "connector.entryHandler.entry" for call in calls))

    def test_real_parent_worker_uses_one_free_refresh_without_purchase_or_paid_api(self):
        outcome, events, calls, connections, expected = self.invoke(action="free_refresh", sid=None)
        self.assertEqual(connections, 1)
        self.assertEqual((outcome["terminal"]["type"], outcome["terminal"]["status"]), ("result", "done"))
        self.assertEqual(outcome["terminal"]["receipt"], expected)
        writes = [call for call in calls if call[0].startswith("scene.shopHandler.") and "getBlackMarket" not in call[0]]
        self.assertEqual(writes, [["scene.shopHandler.freeForceRefreshBlackMarket_activity", {}]])
        self.assertEqual(sum(e.get("stage") == "submitting" for e in events), 1)

    def test_real_parent_worker_post_submit_faults_are_unknown_with_one_write(self):
        for mode in ("transport_after_submit", "reply_error_after_mutate", "post_write_mismatch", "refresh_after_submit"):
            with self.subTest(mode=mode):
                outcome, events, calls, connections, _ = self.invoke(mode)
                self.assertEqual(connections, 1)
                self.assertTrue(outcome["attempted"])
                self.assertEqual((outcome["terminal"]["type"], outcome["terminal"]["status"]), ("error", "unknown"))
                writes = [call for call in calls if call[0].startswith("scene.shopHandler.") and "getBlackMarket" not in call[0]]
                self.assertEqual(len(writes), 1)
                self.assertEqual(sum(e.get("stage") == "submitting" for e in events), 1)

    def test_real_parent_worker_preflight_failure_never_reaches_write(self):
        outcome, events, calls, connections, _ = self.invoke("read_before_write")
        self.assertEqual(connections, 1)
        self.assertFalse(outcome["attempted"])
        self.assertEqual((outcome["terminal"]["type"], outcome["terminal"]["status"]), ("error", "failed"))
        self.assertFalse(any(call[0].startswith("scene.shopHandler.") and "getBlackMarket" not in call[0] for call in calls))
        self.assertFalse(any(e.get("stage") == "submitting" for e in events))


if __name__ == "__main__":
    unittest.main()
