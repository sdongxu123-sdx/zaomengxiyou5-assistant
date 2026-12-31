"""Offline tests for the strict black-market reader and single-write primitives."""
import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine" / "core"), str(ROOT / ".deps"), str(ROOT)]
import lanyue_black_market_runner as market

BEIJING = timezone(timedelta(hours=8))
SLOT = 0
SOUL = "101"
TICKET = "102"
CONSUMABLE = "103"


def tables():
    common = {"1": {"blackMarketActivityId": 9001}}
    activity = {"9001": {"name": "夹具活动", "shelfTime": "2026/12/01-00:00:00", "underTime": "2026/12/31-23:59:59"}}
    base = {
        SOUL: {"name": "灵草", "consume_type": "coin", "consume_subType": "spirit", "consume_count": "300", "sell_subType": "2001", "sell_count": "1", "discount": "-1"},
        TICKET: {"name": "天清气", "consume_type": "coin", "consume_subType": "ticket", "consume_count": "200", "sell_subType": "2002", "sell_count": "50", "discount": "4"},
        CONSUMABLE: {"name": "灵露", "consume_type": "coin", "consume_subType": "spirit", "consume_count": "100", "sell_subType": "2003", "sell_count": "2", "discount": "-1"},
    }
    active = copy.deepcopy(base)
    active[SOUL]["consume_count"] = "310"
    props = {
        "2001": {"id": 2001, "name": "灵草", "isConsume": 0},
        "2002": {"id": 2002, "name": "天清气", "isConsume": 0},
        "2003": {"id": 2003, "name": "灵露", "isConsume": 1},
    }
    limits = {str(i): {"freeblackMarketNum": 0 if i < 5 else 1 if i == 5 else 2} for i in range(9)}
    return common, activity, base, active, props, limits


class PolicyTests(unittest.TestCase):
    def test_window_switch_fingerprint_and_official_config(self):
        common, activity, base, active, props, limits = tables()
        normal = market.policy_from_tables(common, activity, base, active, props, limits, datetime(2027, 1, 1, tzinfo=BEIJING), "fixture-normal")
        during = market.policy_from_tables(common, activity, base, active, props, limits, datetime(2026, 12, 10, tzinfo=BEIJING), "fixture-active")
        self.assertFalse(normal["active"])
        self.assertEqual(normal["suffix"], "")
        self.assertEqual(normal["market"][SOUL]["price"], 300)
        self.assertTrue(during["active"])
        self.assertEqual(during["suffix"], "_activity")
        self.assertEqual(during["market"][SOUL]["price"], 310)
        self.assertNotEqual(normal["fingerprint"], during["fingerprint"])
        self.assertTrue(normal["market"][TICKET]["four_fold_ticket"])
        from unittest.mock import patch
        historical=ROOT/'tests/fixtures/historical_config/cg_config_out_cg1_20261214_1'
        with patch('game_version.latest_config_folder',return_value=historical):
            official = market.load_policy(now=datetime(2026, 12, 20, 14, 45, tzinfo=BEIJING))
        self.assertEqual(official["version"], "cg_config_out_cg1_20261214_1")
        self.assertFalse(official["active"])
        self.assertEqual(official["activity_id"], 1951)
        self.assertEqual(len(official["market"]), 175)
        self.assertEqual(official["market"]["201012"]["currency"], "灵魂")
        self.assertEqual(official["market"]["201012"]["price"], 3000)

    def test_bad_policy_is_rejected(self):
        common, activity, base, active, props, limits = tables()
        # Each case replaces one table, leaving all other inputs valid.
        bad_inputs = [
            (common, {"9001": {"shelfTime": "2026/12/01-00:00:00", "underTime": "2026/11/01-00:00:00"}}, base, active, props, limits),
            (common, activity, {**base, SOUL: {**base[SOUL], "consume_count": "-1"}}, active, props, limits),
            (common, activity, {**base, SOUL: {**base[SOUL], "consume_count": True}}, active, props, limits),
            (common, activity, {**base, SOUL: {**base[SOUL], "name": "<b></b>"}}, active, props, limits),
            (common, activity, {**base, SOUL: {**base[SOUL], "name": "password=secret"}}, active, props, limits),
            (common, activity, {**base, SOUL: {**base[SOUL], "sell_subType": "9999"}}, active, props, limits),
            (common, activity, base, active, {**props, "2001": {**props["2001"], "name": "different"}}, limits),
            (common, activity, base, active, {**props, "2001": {**props["2001"], "isConsume": 2}}, limits),
            (common, activity, base, active, props, {k: v for k, v in limits.items() if k != "8"}),
            (common, activity, base, active, props, {**limits, "8": {"freeblackMarketNum": 99}}),
        ]
        for row in bad_inputs:
            with self.assertRaises(market.BlackMarketError):
                market.policy_from_tables(*row, now=datetime(2027, 1, 1, tzinfo=BEIJING))


class FakeMarketFlow:
    def __init__(self, policy, *, spirit=10000, ticket=1500, yuanbao=50, vip=8, free=0, full=False):
        self.policy = policy
        self.user_agent = "offline-black-market-fixture"
        self.user_agent = "offline-black-market-fixture"
        self.calls = []
        self.enters = 0
        self.fault = None
        self.raw = {SOUL: 0, TICKET: 0, CONSUMABLE: 0}
        self.ticket_value = ticket
        self.yuanbao = yuanbao
        self.info = {
            "uid": "fixture-market-account", "slot": SLOT, "spirit": spirit, "vip": {"level": vip},
            "everyDaySetting": {"resetTime": 900001},
            "bag": {"itemBagMax": 3, "consumablesBagMax": 1, "item": {
                "slot-a": {"id": "2001", "count": 3, "isConsume": 0},
            }},
        }
        if free is not None:
            self.info["everyDaySetting"]["freeblackMarketNum" + policy["suffix"]] = free
        if full:
            # Three occupied material stacks fill itemBagMax. No 2001 stack
            # exists, so buying the soul product would require a new slot.
            self.info["bag"]["item"] = {
                "slot-b": {"id": "2002", "count": 1, "isConsume": 0},
                "slot-c": {"id": "2002", "count": 1, "isConsume": 0},
                "slot-d": {"id": "2002", "count": 1, "isConsume": 0},
            }

    def enter(self, slot):
        self.enters += 1
        if self.fault == "enter_fail" and self.enters > 1:
            raise RuntimeError("offline refresh failed after submit")
        return self.info

    def _mutate_buy(self, sid):
        product = self.policy["market"].get(sid)
        if product is None:
            return
        self.raw[sid] = 1
        self.info["spirit"] -= product["price"]
        pid, count = product["product_id"], product["count"]
        entry = next((v for v in self.info["bag"]["item"].values() if str(v.get("id")) == pid), None)
        if entry is None:
            self.info["bag"]["item"]["new-slot"] = {"id": pid, "count": count, "isConsume": int(product["is_consume"])}
        else:
            entry["count"] += count

    def _fault_after_buy(self, sid):
        f = self.fault
        if f == "spirit":
            self.info["spirit"] += 1
        elif f == "ticket":
            self.ticket_value -= 1
        elif f == "yuanbao":
            self.yuanbao -= 1
        elif f == "other_bag":
            self.info["bag"]["item"]["drift"] = {"id": "9999", "count": 1, "isConsume": 0}
        elif f == "other_offer":
            self.raw[TICKET] = 1
        elif f == "target_unmarked":
            self.raw[sid] = 0
        elif f == "wrong_count":
            entry = next(v for v in self.info["bag"]["item"].values() if str(v.get("id")) == "2001")
            entry["count"] += 1
        elif f == "free_counter":
            self.info["everyDaySetting"]["freeblackMarketNum" + self.policy["suffix"]] += 1
        elif f == "daily_reset":
            self.info["everyDaySetting"]["resetTime"] += 1
        elif f == "vip":
            self.info["vip"]["level"] -= 1
        elif f == "missing_target":
            self.raw.pop(sid, None)
        elif f == "capacity":
            self.info["bag"]["itemBagMax"] += 1

    def _fault_after_refresh(self):
        f = self.fault
        field = "freeblackMarketNum" + self.policy["suffix"]
        if f == "no_counter":
            return
        if f == "increment_two":
            self.info["everyDaySetting"][field] += 2
        elif f == "ticket":
            self.ticket_value -= 1
        elif f == "spirit":
            self.info["spirit"] -= 1
        elif f == "yuanbao":
            self.yuanbao -= 1
        elif f == "bag_drift":
            self.info["bag"]["item"]["drift"] = {"id": "9999", "count": 1, "isConsume": 0}
        elif f == "reset_drift":
            self.info["everyDaySetting"]["resetTime"] += 1
        elif f == "raw_invalid":
            self.raw["outside-config"] = 1
        elif f == "end_state":
            self.raw = {SOUL: 0, TICKET: 1, CONSUMABLE: 0}

    def request(self, route, params):
        self.calls.append((route, copy.deepcopy(params)))
        suffix = self.policy["suffix"]
        field = "freeblackMarketNum" + suffix
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": {"ticket": self.ticket_value, "yuanbao": self.yuanbao}}
        if route == "connector.entryHandler.entry":
            assert params == {"index": SLOT, "userAgent": self.user_agent}
            return {"code": 200, "info": copy.deepcopy(self.enter(SLOT))}
        if route == "scene.shopHandler.getBlackMarket" + suffix:
            if self.fault == "market_read_fail":
                return {"code": 500, "error": "offline"}
            return {"code": 200, "blackMarket": {"time": 1700000000000, "data": copy.deepcopy(self.raw)}}
        if route == "scene.shopHandler.buyBlackMarket" + suffix:
            sid = str(params.get("shopId"))
            if self.fault == "request_raise":
                raise OSError("offline transport interruption")
            if self.fault == "reply_error":
                return {"code": 500, "error": "offline"}
            if self.fault == "reply_error_after_mutate":
                self._mutate_buy(sid)
                return {"code": 500, "error": "offline"}
            self._mutate_buy(sid)
            self._fault_after_buy(sid)
            return {"code": 200, "result": "raw-ok-marker"}
        if route == "scene.shopHandler.freeForceRefreshBlackMarket" + suffix:
            if self.fault == "request_raise":
                raise OSError("offline transport interruption")
            if self.fault == "reply_error":
                return {"code": 500, "error": "offline"}
            # Real free refresh bumps only the explicit counter; a successful
            # reply alone is deliberately not enough for verification.
            if self.fault != "no_counter":
                self.info["everyDaySetting"][field] += 1
            self._fault_after_refresh()
            return {"code": 200, "result": "raw-ok-marker"}
        raise AssertionError("unexpected route " + route)

    def disconnect(self):
        pass


def ready_flow(**kwargs):
    common, activity, base, active, props, limits = tables()
    policy = market.policy_from_tables(common, activity, base, active, props, limits, datetime(2026, 12, 10, tzinfo=BEIJING))
    flow = FakeMarketFlow(policy, **kwargs)
    return flow, policy


def snapshot(flow, policy=None):
    policy = policy or flow.policy
    return market.read_state(flow, flow.info, SLOT, policy, initial=True)


class ReaderTests(unittest.TestCase):
    def test_snapshot_is_sanitized_and_classifies_live_rows(self):
        flow, policy = ready_flow()
        snap = snapshot(flow)
        self.assertEqual(snap["suffix"], "_activity")
        self.assertEqual(snap["spirit"], 10000)
        self.assertEqual(snap["free_used"], 0)
        soul = next(r for r in snap["offers"] if r["id"] == SOUL)
        self.assertTrue(soul["eligible_now"])
        self.assertEqual(soul["inventory"], 3)
        ticket = next(r for r in snap["offers"] if r["id"] == TICKET)
        self.assertFalse(ticket["buyable"])
        self.assertTrue(ticket["four_fold_ticket"])
        public = market.public_status(snap)
        text = json.dumps(public, ensure_ascii=False)
        self.assertNotIn("fixture-market-account", text)
        self.assertNotIn("raw-ok-marker", text)
        self.assertNotIn("uid", public)
        self.assertEqual(len(flow.calls), 2)
        self.assertTrue(all("get" in route or "getUserInfo" in route for route, _ in flow.calls))

    def test_missing_free_counter_is_unknown_not_zero(self):
        flow, _ = ready_flow(free=None)
        snap = snapshot(flow)
        self.assertIsNone(snap["free_used"])
        self.assertIsNone(snap["free_remaining"])
        self.assertFalse(snap["free_known"])
        with self.assertRaises(market.BlackMarketError):
            market.authorize_refresh(snap)

    def test_invalid_wallet_inventory_or_market_rejected(self):
        base_flow, policy = ready_flow()
        mutations = [
            lambda f: f.info.update(spirit=True),
            lambda f: f.info.update(spirit="100"),
            lambda f: f.info.update(vip={"level": 9}),
            lambda f: f.info.update(vip={"level": True}),
            lambda f: f.info.update(everyDaySetting={"resetTime": 0, "freeblackMarketNum": 0}),
            lambda f: f.info["everyDaySetting"].update(freeblackMarketNum_activity=-1),
            lambda f: f.info["everyDaySetting"].update(freeblackMarketNum_activity=True),
            lambda f: setattr(f, "ticket_value", -1),
            lambda f: f.info["bag"].update(item=[]),
            lambda f: f.info["bag"].update(itemBagMax=0),
            lambda f: f.info["bag"]["item"]["slot-a"].update(count=True),
            lambda f: f.info["bag"]["item"]["slot-a"].update(isConsume=2),
            lambda f: f.raw.update({"999999": 0}),
            lambda f: f.raw.update({SOUL: True}),
            lambda f: f.raw.update({SOUL: 2}),
            lambda f: f.raw.update({SOUL: "0"}),
            lambda f: f.info["bag"]["item"].update({"bad": {"id": "2001", "count": 1, "isConsume": "0"}}),
        ]
        for mutate in mutations:
            flow = copy.deepcopy(base_flow)
            mutate(flow)
            with self.subTest(mutate=mutate), self.assertRaises(market.BlackMarketError):
                snapshot(flow, policy)
        flow, _ = ready_flow()
        flow.fault = "market_read_fail"
        with self.assertRaises(market.BlackMarketError):
            snapshot(flow)


class BuyTests(unittest.TestCase):
    def test_confirmation_is_required_and_false_or_nonbool_truthy_rejected(self):
        for confirmer in (None, lambda *args: False, lambda *args: 1, lambda *args: "yes", lambda *args: None):
            with self.subTest(confirmer=confirmer):
                flow, policy = ready_flow()
                if confirmer is None:
                    with self.assertRaises(PermissionError):
                        market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=None, sleep=None)
                else:
                    with self.assertRaises(PermissionError):
                        market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=confirmer, sleep=None)
                self.assertFalse(any("buyBlackMarket" in route for route, _ in flow.calls))
                self.assertEqual(flow.info["spirit"], 10000)

    def test_only_soul_and_eligible_products_can_be_authorized(self):
        flow, policy = ready_flow()
        snap = snapshot(flow)
        for sid in (TICKET, "missing", "", None):
            with self.assertRaises(market.BlackMarketError):
                market.authorize_buy(snap, sid)
        low = ready_flow(spirit=50)[1]
        flow2 = FakeMarketFlow(low, spirit=50)
        with self.assertRaises(market.BlackMarketError):
            market.run_buy(flow2, flow2.info, SLOT, low, SOUL, confirm=lambda *a: True, sleep=None)
        self.assertFalse(any("buyBlackMarket" in route for route, _ in flow2.calls))
        full_policy = policy
        full = FakeMarketFlow(full_policy, full=True)
        with self.assertRaises(market.BlackMarketError):
            market.run_buy(full, full.info, SLOT, full_policy, SOUL, confirm=lambda *a: True, sleep=None)
        self.assertFalse(any("buyBlackMarket" in route for route, _ in full.calls))

    def test_success_buys_once_with_exact_confirmed_row(self):
        flow, policy = ready_flow()
        seen = []
        def confirm(fingerprint, slot, before, proposal):
            seen.append((fingerprint, slot, before["spirit"], proposal))
            return True
        result = market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=confirm, sleep=None)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], policy["fingerprint"])
        writes = [(r, p) for r, p in flow.calls if "buyBlackMarket" in r]
        self.assertEqual(writes, [("scene.shopHandler.buyBlackMarket_activity", {"shopId": 101})])
        self.assertEqual(result["status"], "completed")
        self.assertEqual((result["spirit_before"], result["spirit_after"]), (10000, 9690))
        self.assertEqual((result["inventory_before"], result["inventory_after"]), (3, 4))
        self.assertEqual(flow.info["spirit"], 9690)
        self.assertEqual(flow.ticket_value, 1500)
        self.assertEqual(result["snapshot"]["offers"][0]["bought"], True)
        self.assertNotIn("raw-ok-marker", json.dumps(result, ensure_ascii=False))
        with self.assertRaises(market.BlackMarketError):
            market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=lambda *a: True, sleep=None)
        self.assertEqual(len([1 for r, _ in flow.calls if "buyBlackMarket" in r]), 1)

    def test_consumable_uses_consumable_capacity(self):
        flow, policy = ready_flow()
        # Consumable bag is empty but has max 1. A successful first stack is
        # permitted even though the material bag is not used for classification.
        snap = snapshot(flow)
        row = next(r for r in snap["offers"] if r["id"] == CONSUMABLE)
        self.assertEqual(row["inventory_kind"], "消耗品")
        self.assertTrue(row["new_slot_needed"])
        self.assertTrue(row["has_slot_room"])
        result = market.run_buy(flow, flow.info, SLOT, policy, CONSUMABLE, confirm=lambda *a: True, sleep=None)
        self.assertEqual((result["price"], result["count"], result["inventory_after"]), (100, 2, 2))
        self.assertEqual(flow.info["spirit"], 9900)

    def test_every_post_submit_anomaly_is_uncertain_and_never_retried(self):
        faults = ("request_raise", "reply_error", "reply_error_after_mutate", "enter_fail",
                  "spirit", "ticket", "yuanbao", "other_bag", "other_offer", "target_unmarked",
                  "wrong_count", "free_counter", "daily_reset", "vip", "missing_target", "capacity")
        for fault in faults:
            with self.subTest(fault=fault):
                flow, policy = ready_flow()
                flow.fault = fault
                with self.assertRaises(market.BlackMarketUncertain) as caught:
                    market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=lambda *a: True, sleep=None)
                self.assertNotIn("raw-ok-marker", str(caught.exception))
                self.assertEqual(len([1 for r, _ in flow.calls if "buyBlackMarket" in r]), 1)
                self.assertEqual(sum(1 for r, _ in flow.calls if "buyBlackMarket" in r or "freeForce" in r), 1)

    def test_preflight_failure_is_not_attempted(self):
        flow, policy = ready_flow()
        flow.fault = "market_read_fail"
        with self.assertRaises(market.BlackMarketError) as caught:
            market.run_buy(flow, flow.info, SLOT, policy, SOUL, confirm=lambda *a: True, sleep=None)
        self.assertNotIsInstance(caught.exception, market.BlackMarketUncertain)
        self.assertFalse(any("buyBlackMarket" in r for r, _ in flow.calls))


class RefreshTests(unittest.TestCase):
    def test_no_configured_or_known_free_refresh_means_zero_write(self):
        for kwargs in ({"vip": 4}, {"vip": 8, "free": None}, {"vip": 8, "free": 2}):
            flow, policy = ready_flow(**kwargs)
            with self.assertRaises(market.BlackMarketError) as caught:
                market.run_refresh(flow, flow.info, SLOT, policy, confirm=lambda *a: True, sleep=None)
            self.assertNotIsInstance(caught.exception, market.BlackMarketUncertain)
            self.assertFalse(any("freeForce" in r or "buyBlackMarket" in r for r, _ in flow.calls))

    def test_missing_callback_or_false_is_permission_error(self):
        for confirm in (None, lambda *a: False, lambda *a: 1):
            flow, policy = ready_flow(free=0)
            with self.assertRaises(PermissionError):
                market.run_refresh(flow, flow.info, SLOT, policy, confirm=confirm, sleep=None)
            self.assertFalse(any("freeForce" in r for r, _ in flow.calls))

    def test_successful_vip_free_refresh_only_bumps_counter(self):
        flow, policy = ready_flow(free=0)
        result = market.run_refresh(flow, flow.info, SLOT, policy, confirm=lambda *a: True, sleep=None)
        writes = [(r, p) for r, p in flow.calls if "freeForce" in r]
        self.assertEqual(writes, [("scene.shopHandler.freeForceRefreshBlackMarket_activity", {})])
        self.assertEqual(result["status"], "completed")
        self.assertEqual((result["free_used_before"], result["free_used_after"], result["free_limit"], result["free_remaining"]), (0, 1, 2, 1))
        self.assertEqual((flow.info["spirit"], flow.ticket_value, flow.yuanbao, flow.info["vip"]["level"]), (10000, 1500, 50, 8))
        self.assertNotIn("raw-ok-marker", json.dumps(result, ensure_ascii=False))
        # Once the refreshed counter reaches its limit, even a permissive
        # callback cannot authorize another write.
        flow.info["everyDaySetting"]["freeblackMarketNum_activity"] = 2
        with self.assertRaises(market.BlackMarketError):
            market.run_refresh(flow, flow.info, SLOT, policy, confirm=lambda *a: True, sleep=None)
        self.assertEqual(len([1 for r, _ in flow.calls if "freeForce" in r]), 1)

    def test_free_refresh_anomalies_are_uncertain_and_never_paid_or_retried(self):
        for fault in ("request_raise", "reply_error", "enter_fail", "no_counter", "increment_two", "ticket", "spirit", "yuanbao", "bag_drift", "reset_drift", "raw_invalid"):
            with self.subTest(fault=fault):
                flow, policy = ready_flow(free=0)
                flow.fault = fault
                with self.assertRaises(market.BlackMarketUncertain):
                    market.run_refresh(flow, flow.info, SLOT, policy, confirm=lambda *a: True, sleep=None)
                self.assertEqual(len([1 for r, _ in flow.calls if "freeForce" in r]), 1)
                self.assertFalse(any("buyBlackMarket" in r or "ticket" in r.lower() or "paid" in r.lower() for r, _ in flow.calls))

    def test_successful_refresh_can_show_the_new_offer_mix(self):
        flow, policy = ready_flow(free=1)
        flow.fault = "end_state"
        result = market.run_refresh(flow, flow.info, SLOT, policy, confirm=lambda *a: True, sleep=None)
        self.assertEqual(result["free_remaining"], 0)
        by_id = {r["id"]: r for r in result["snapshot"]["offers"]}
        self.assertTrue(by_id[TICKET]["bought"])
        self.assertEqual(flow.info["spirit"], 10000)


class ReadOnlyNormalizationTests(unittest.TestCase):
    def raw(self, flow=None):
        if flow is None:
            flow, _ = ready_flow()
        report = market.public_status(snapshot(flow))
        return {"schema": 1, "ok": True, **report, "account": "private", "cookie": "SECRET_COOKIE", "raw": {"secret": "RAW_REPLY"}}

    def normalize(self, raw):
        from lanyue.query_engine import ReadOnlyQueryRunner
        runner = object.__new__(ReadOnlyQueryRunner)
        return runner._normalize_market(raw)

    def test_normalizes_whitelisted_wallet_offers_and_ticket_is_display_only(self):
        raw = self.raw()
        result = self.normalize(raw)
        self.assertEqual(result["id"], "black_market_status")
        self.assertIn("灵魂可购 2 项", result["summary"])
        self.assertEqual(len(result["rows"]), 3)
        market_view = result["market"]
        self.assertEqual(market_view["spirit"], raw["spirit"])
        self.assertEqual(market_view["ticket"], raw["ticket"])
        self.assertEqual(market_view["yuanbao"], raw["yuanbao"])
        self.assertEqual(market_view["free_remaining"], raw["free_remaining"])
        ticket_view = next(row for row in market_view["offers"] if row["id"] == TICKET)
        self.assertEqual(ticket_view["currency"], "点券")
        self.assertTrue(ticket_view["four_fold_ticket"])
        self.assertFalse(ticket_view["buyable"] or ticket_view["eligible_now"])
        self.assertIsNone(ticket_view["affordable"])
        self.assertIn("仅展示", next(row["title"] for row in result["rows"] if TICKET in row["detail"]))
        rendered = json.dumps(result, ensure_ascii=False)
        for secret in ("private", "SECRET_COOKIE", "RAW_REPLY", "fixture-market-account", "uid"):
            self.assertNotIn(secret, rendered)
        self.assertEqual(set(market_view["offers"][0]), {"id", "product_id", "name", "count", "price", "currency", "bought", "buyable", "affordable", "four_fold_ticket", "inventory", "inventory_kind", "new_slot_needed", "has_slot_room", "eligible_now"})

    def test_missing_free_counter_stays_unknown(self):
        flow, _ = ready_flow(free=None)
        result = self.normalize(self.raw(flow))
        self.assertFalse(result["market"]["free_known"])
        self.assertIsNone(result["market"]["free_used"])
        self.assertIsNone(result["market"]["free_remaining"])
        self.assertIn("存档未返回", next(fact["value"] for fact in result["facts"] if fact["label"] == "今日免费刷新"))

    def test_rejects_untyped_or_inconsistent_ledger_and_offer_fields(self):
        from lanyue.query_engine import ReadOnlyQueryError
        def mutate(change):
            raw = self.raw()
            change(raw)
            with self.assertRaises(ReadOnlyQueryError):
                self.normalize(raw)
        mutations = [
            lambda r: r.update(schema=True), lambda r: r.update(ok=1),
            lambda r: r.update(spirit=True), lambda r: r.update(spirit=-1),
            lambda r: r.update(ticket=1.5), lambda r: r.update(vip_level=9),
            lambda r: r.update(observed_at="2026-12-20T06:00:00+00:00"),
            lambda r: r.update(observed_at="not-a-date"), lambda r: r.update(policy_id="xyz"),
            lambda r: r.update(config_version="../bad"), lambda r: r.update(free_used=2),
            lambda r: r.update(free_remaining=0), lambda r: r.update(free_known=False),
            lambda r: r.update(bag_limits={"材料": 84}), lambda r: r["bag_limits"].update({"材料": True}),
            lambda r: r.update(offers=[]), lambda r: r.update(offers="bad"),
            lambda r: r["offers"][0].update(price=True), lambda r: r["offers"][0].update(price=0),
            lambda r: r["offers"][0].update(affordable=False),
            lambda r: r["offers"][0].update(bought=True),
            lambda r: r["offers"][0].update(eligible_now=False),
            lambda r: r["offers"][0].update(product_id=None), lambda r: r["offers"][0].update(product_id="abc"),
            lambda r: r["offers"][0].update(currency="元宝"), lambda r: r["offers"][0].update(inventory_kind="其他"),
            lambda r: r["offers"][0].update(new_slot_needed=True),
            lambda r: r["offers"][1].update(eligible_now=True),
            lambda r: r["offers"][1].update(four_fold_ticket="true"),
            lambda r: r["offers"].append(copy.deepcopy(r["offers"][0])),
            lambda r: r["offers"][0].update(name="bad\nname"),
        ]
        for change in mutations:
            with self.subTest(change=str(change)):
                mutate(change)


if __name__ == "__main__":
    unittest.main()
