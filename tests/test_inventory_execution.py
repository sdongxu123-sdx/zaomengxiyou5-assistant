"""Offline guard tests for the default-closed, one-use Time Crystal action."""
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

from lanyue.engine import LegacyEngine
from tests.test_controlled_action import make_bound_engine, make_bound_app
from lanyue.inventory_execution_runner import _Boundary, CRYSTAL_ID
from lanyue.service import ConflictError, ValidationError, Workbench
from lanyue.storage import Storage


SCOPE = "fixture-account:0"
BEFORE = {"crystals": 3, "energy": 12, "ticket": 8, "yuanbao": 9, "spirit": 2, "sweepEnergy": 4}
DONE = {**BEFORE, "crystals": 2, "energy": 13}


class StubInventoryRunner:
    """No process, socket, or account is opened by this runner."""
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
        if self.mode == "preflight":
            return {"terminal": {"type": "error", "status": "failed", "message": "fixture before check"}, "attempted": False, "cancelled": False, "timed_out": False}
        emit({"type": "stage", "stage": "submitting"})
        if self.mode=="batch_done":
            assert request["job"]["expected"]["count"]==2
            return dict(terminal=dict(type="result",status="done",before=dict(count=2,ticket=100),after=dict(count=0,ticket=100,gained={"101005022":60})),attempted=True,cancelled=False,timed_out=False)
        if self.mode=="pack_done":
            return dict(terminal=dict(type="result",status="done",before=dict(count=2,ticket=100),after=dict(count=1,ticket=100,gained={"101005022":30})),attempted=True,cancelled=False,timed_out=False)
        if self.mode == "sale_batch_done":
            assert request["job"]["expected"]["count"]==3
            return {"terminal":{"type":"result","status":"done","before":{"count":11,"ticket":100,"spirit":7},"after":{"count":8,"ticket":100,"spirit":22}},"attempted":True,"cancelled":False,"timed_out":False}
        if self.mode == "sale_done":
            return {"terminal": {"type": "result", "status": "done", "before": {"count": 11, "ticket": 100, "spirit": 7}, "after": {"count": 10, "ticket": 100, "spirit":12}}, "attempted": True, "cancelled": False, "timed_out": False}
        if self.mode == "raise":
            raise OSError("fixture manager error")
        if self.mode == "vanished":
            self.started.set()
            self.release.wait(5)
            return {"terminal": None, "attempted": True, "cancelled": False, "timed_out": False}
        if self.mode == "rejected":
            return {"terminal": {"type": "error", "status": "failed", "message": "fixture rejected"}, "attempted": True, "cancelled": False, "timed_out": False}
        if self.mode == "timeout":
            return {"terminal": None, "attempted": True, "cancelled": False, "timed_out": True}
        emit({"type": "stage", "stage": "verifying"})
        if self.mode == "unknown":
            return {"terminal": {"type": "error", "status": "unknown", "message": "fixture ambiguous"}, "attempted": True, "cancelled": False, "timed_out": False}
        after = dict(DONE)
        if self.mode == "wrong_after":
            after["crystals"] = 1
        if self.mode == "wallet_changed":
            after["yuanbao"] -= 1
        if self.mode == "wrong_before":
            return {"terminal": {"type": "result", "status": "done", "before": {**BEFORE, "crystals": 4}, "after": after}, "attempted": True, "cancelled": False, "timed_out": False}
        return {"terminal": {"type": "result", "status": "done", "before": dict(BEFORE), "after": after}, "attempted": True, "cancelled": False, "timed_out": False}


class BoundaryTests(unittest.TestCase):
    class Raw:
        user_agent = "offline-fixture"
        halted = False
        def __init__(self, raises=False):
            self.calls, self.raises = [], raises
        def request(self, route, payload):
            self.calls.append((route, copy.deepcopy(payload)))
            if self.raises:
                raise ConnectionError("fixture lost reply")
            return {"code": 200}

    class Session:
        def __init__(self):
            self.events = []
        def emit(self, event):
            self.events.append(event)

    def test_exactly_one_exact_item_use_reaches_raw_transport(self):
        raw = self.Raw()
        guard = _Boundary(raw, 3, {"crystals_before": 3, "energy_before": 12}, self.Session())
        self.assertEqual(guard.request("connector.roleHandler.getUserInfo", {} )["code"], 200)
        self.assertEqual(guard.request("connector.entryHandler.entry", {"index": 3, "userAgent": "offline-fixture"})["code"], 200)
        payload = {"index": 0, "id": CRYSTAL_ID, "count": 1}
        self.assertEqual(guard.request("scene.itemHandler.useItem", payload)["code"], 200)
        self.assertTrue(guard.attempted)
        self.assertEqual([route for route, _ in raw.calls], ["connector.roleHandler.getUserInfo", "connector.entryHandler.entry", "scene.itemHandler.useItem"])
        self.assertEqual([e.get("stage") for e in guard.session.events], ["submitting", "verifying"])
        with self.assertRaises(RuntimeError):
            guard.request("scene.itemHandler.useItem", payload)
        self.assertEqual(len(raw.calls), 3)

    def test_entry_receipt_requires_real_nested_role_inventory(self):
        from lanyue.inventory_execution_runner import _entry_inventory,_SafeReceiptError
        before={"uid":"fixture-role","spirit":7,"bag":{"item":{"101":{"count":11}}}}
        after={"uid":"fixture-role","spirit":22,"bag":{"item":{"101":{"count":8}}}}
        self.assertEqual(_entry_inventory({"code":200,"info":after},before),after)
        for invalid in ({"code":200}, {"code":200,**after}, {"code":500,"info":after}, {"code":200,"info":dict(after,uid="wrong")}, {"code":200,"info":dict(after,bag={})}):
            with self.assertRaises(_SafeReceiptError):_entry_inventory(invalid,before)

    def test_sale_reply_diagnostics_never_expose_raw_error_or_password(self):
        from lanyue.inventory_execution_runner import _require_sale_reply,_sale_requires_password,_SafeSaleError
        self.assertTrue(_sale_requires_password({}, {"secondPassword":{"havePwd":True}}))
        self.assertTrue(_sale_requires_password({"secondPassword":{"havePwd":1}}, {}))
        self.assertFalse(_sale_requires_password({}, {"secondPassword":{"havePwd":False}}))
        self.assertFalse(_sale_requires_password({}, {}))
        _require_sale_reply({"code":"200"})
        for code in (502,"502",500,None):
            with self.assertRaises(_SafeSaleError) as e:
                _require_sale_reply({"code":code,"error":"PRIVATE-DUMMY"})
            self.assertNotIn("PRIVATE-DUMMY",str(e.exception))
            self.assertIn("502" if code in (502,"502") else "状态码" if code is None else "500",str(e.exception))
        class Rejected(self.Raw):
            def request(self,route,payload):
                self.calls.append((route,copy.deepcopy(payload)))
                return {"code":502,"error":"PRIVATE-DUMMY"}
        raw=Rejected();guard=_Boundary(raw,0,{"item_id":"101","count":3},self.Session(),action="sell_material",item_id="101",secondary="PRIVATE-DUMMY")
        payload={"type":"item","id":"101","count":3,"password":""}
        with self.assertRaisesRegex(_SafeSaleError,"502") as error:guard.request("scene.itemHandler.sellObject",payload)
        self.assertNotIn("PRIVATE-DUMMY",str(error.exception))
        with self.assertRaises(RuntimeError):guard.request("scene.itemHandler.sellObject",payload)
        self.assertEqual(len(raw.calls),1)

    def test_batch_sale_boundary_exact_quantity_only(self):
        payload={"type":"item","id":"101","count":3,"password":""}
        for bad in (1,4,True,0):
            raw=self.Raw()
            guard=_Boundary(raw,0,{"item_id":"101","count":3},self.Session(),action="sell_material",item_id="101")
            with self.assertRaises(RuntimeError):guard.request("scene.itemHandler.sellObject",dict(payload,count=bad))
            self.assertEqual(raw.calls,[])
        raw=self.Raw()
        guard=_Boundary(raw,0,{"item_id":"101","count":3},self.Session(),action="sell_material",item_id="101")
        guard.request("scene.itemHandler.sellObject",payload)
        with self.assertRaises(RuntimeError):guard.request("scene.itemHandler.sellObject",payload)
        self.assertEqual(raw.calls,[("scene.itemHandler.sellObject",payload)])

    def test_wrong_item_count_slot_or_any_other_route_is_denied_before_transport(self):
        bad = [
            ("scene.itemHandler.useItem", {"index": 1, "id": CRYSTAL_ID, "count": 1}),
            ("scene.itemHandler.useItem", {"index": 0, "id": CRYSTAL_ID, "count": 2}),
            ("scene.itemHandler.useItem", {"index": 0, "id": CRYSTAL_ID, "count": True}),
            ("scene.itemHandler.useItem", {"index": 0, "id": "other", "count": 1}),
            ("scene.itemHandler.useItem", {"index": 0, "id": CRYSTAL_ID, "count": 1, "password": "x"}),
            ("scene.itemHandler.propExchange", {"sId": 1, "tId": 2, "num": 1}),
            ("connector.entryHandler.entry", {"index": 2, "userAgent": "offline-fixture"}),
        ]
        for route, payload in bad:
            with self.subTest(route=route, payload=payload):
                raw = self.Raw()
                guard = _Boundary(raw, 3, {"crystals_before": 3, "energy_before": 12}, self.Session())
                with self.assertRaises(RuntimeError):
                    guard.request(route, payload)
                self.assertEqual(raw.calls, [])
                self.assertFalse(guard.attempted)

    def test_lost_reply_marks_attempted_and_a_later_retry_is_never_sent(self):
        raw = self.Raw(raises=True)
        guard = _Boundary(raw, 0, {"crystals_before": 3, "energy_before": 12}, self.Session())
        payload = {"index": 0, "id": CRYSTAL_ID, "count": 1}
        with self.assertRaises(ConnectionError):
            guard.request("scene.itemHandler.useItem", payload)
        self.assertTrue(guard.attempted)
        with self.assertRaises(RuntimeError):
            guard.request("scene.itemHandler.useItem", payload)
        self.assertEqual(len(raw.calls), 1)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-inventory-offline-")
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.engine = make_bound_engine(self.data)
        self.bench = Workbench(self.data, engine=self.engine)
        self.bench.real_only = True
        self.bench.inventory_live_enabled = True
        self.bench._engine_status = lambda: {"ready": True}
        self.runner = StubInventoryRunner()
        self.bench.inventory_runner = self.runner
        self.scope = self.bench.storage.current_scope()
        self.assertIsInstance(self.scope, str)
        self.bench._query_state = {"id": "time_crystal", "status": "done", "scope": self.scope,
                                   "crystal": {"crystals": 3, "energy": 12}}
        self.preview = self.bench.bootstrap()["inventory_execution"]["preview"]
        self.body = {"scope": self.scope, "action": "use_time_crystal", "fingerprint": self.preview["fingerprint"], "confirm": True}

    def wait_finished(self):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.bench._inventory_ctx is None:
                return self.bench.bootstrap()
            time.sleep(0.01)
        self.fail("stub worker did not finish")

    def test_closed_by_default_and_tampered_or_replayed_confirmation_is_never_run(self):
        self.bench.inventory_live_enabled = False
        with self.assertRaisesRegex(ValidationError, "默认关闭"):
            self.bench.start_inventory_execution(self.body)
        self.bench.inventory_live_enabled = True
        for key, value in [("scope", "other:0"), ("fingerprint", "0" * 64), ("action", "sell"), ("confirm", 1), ("confirm", "true")]:
            bad = dict(self.body); bad[key] = value
            with self.assertRaises((ValidationError, ConflictError)):
                self.bench.start_inventory_execution(bad)
        for key in self.body:
            bad = dict(self.body); bad.pop(key)
            with self.assertRaises(ValidationError):
                self.bench.start_inventory_execution(bad)
        with self.assertRaises(ValidationError):
            self.bench.start_inventory_execution({**self.body, "force": True})
        self.assertEqual(self.runner.calls, [])
        self.assertEqual(self.bench._query_state["crystal"], {"crystals": 3, "energy": 12})
        self.assertEqual(self.bench.bootstrap()["inventory_execution"]["history"], [])

    def test_unread_or_zero_quote_cannot_be_priced(self):
        for quote in [None, {"id": "time_crystal", "status": "running", "scope": self.scope, "crystal": {"crystals": 3, "energy": 12}},
                      {"id": "time_crystal", "status": "done", "scope": self.scope, "crystal": {"crystals": 0, "energy": 12}},
                      {"id": "time_crystal", "status": "done", "scope": self.scope, "crystal": {"crystals": True, "energy": 12}},
                      {"id": "time_crystal", "status": "done", "scope": "other:0", "crystal": {"crystals": 3, "energy": 12}}]:
            with self.subTest(quote=quote):
                self.bench._query_state = quote
                result = self.bench.bootstrap()["inventory_execution"]["preview"]
                self.assertFalse(result["available"])
                self.assertEqual(result["fingerprint"], "")
        self.assertEqual(self.runner.calls, [])

    def test_exact_confirmation_uses_one_crystal_once_then_consumes_quote(self):
        started = self.bench.start_inventory_execution(self.body)
        self.assertIn(started["inventory_execution"]["record"]["status"], ("checking", "submitting", "verifying", "done"))
        boot = self.wait_finished()
        record = boot["inventory_execution"]["record"]
        self.assertEqual(record["status"], "done")
        self.assertTrue(record["submitted"] and record["attempted"])
        self.assertIn("2", record["facts"][1]["value"]); self.assertIn("13", record["facts"][2]["value"])
        self.assertEqual(len(self.runner.calls), 1)
        token, request = self.runner.calls[0]
        self.assertEqual(token, record["id"])
        self.assertEqual(request["job"], {"action": "use_time_crystal", "scope": self.scope, "expected": {"crystals_before": 3, "energy_before": 12}})
        self.assertTrue(self.bench._query_state["crystal"] is None)
        self.assertEqual(Storage(self.data).snapshot()["inventory_executions"][0]["status"], "done")
        self.assertFalse(boot["inventory_execution"]["preview"]["available"])
        with self.assertRaisesRegex(ConflictError, "先在只读实查"):
            self.bench.start_inventory_execution(self.body)
        self.assertEqual(len(self.runner.calls), 1)

    def test_inconsistent_or_unknown_result_never_claims_done_or_retries(self):
        for mode, status in [("wrong_after", "unknown"), ("wallet_changed", "unknown"), ("wrong_before", "unknown"),
                             ("unknown", "unknown"), ("raise", "unknown"), ("timeout", "unknown"),
                             ("rejected", "failed"), ("preflight", "failed")]:
            with self.subTest(mode=mode):
                self.bench._query_state = {"id": "time_crystal", "status": "done", "scope": self.scope, "crystal": {"crystals": 3, "energy": 12}}
                body = {**self.body, "fingerprint": self.bench.bootstrap()["inventory_execution"]["preview"]["fingerprint"]}
                self.runner.mode = mode
                self.bench.start_inventory_execution(body)
                record = self.wait_finished()["inventory_execution"]["record"]
                self.assertEqual(record["status"], status)
                self.assertEqual(record["facts"], [])
                self.assertNotIn("已核对使用", record["summary"])
                self.assertIsNone(self.bench._query_state["crystal"])
                with self.assertRaises(ConflictError):
                    self.bench.start_inventory_execution(body)
        self.assertEqual(len(self.runner.calls), 8)

    def test_cancel_before_boundary_stops_without_claiming_submission(self):
        self.runner.mode = "gate"
        self.bench.start_inventory_execution(self.body)
        self.assertTrue(self.runner.started.wait(2))
        boot = self.bench.stop_inventory_execution()
        record = boot["inventory_execution"]["record"]
        self.assertEqual(record["status"], "stopped")
        self.assertFalse(record["submitted"] or record["attempted"])
        self.assertIsNone(self.bench._inventory_ctx)
        self.assertEqual(len(self.runner.stops), 1)

    def test_crash_between_attempt_and_verification_marks_unknown(self):
        self.runner.mode = "vanished"
        self.bench.start_inventory_execution(self.body)
        self.assertTrue(self.runner.started.wait(2))
        self.runner.release.set()
        record = self.wait_finished()["inventory_execution"]["record"]
        self.assertEqual(record["status"], "unknown")
        self.assertTrue(record["attempted"])
        self.assertEqual(record["facts"], [])

    def test_batch_confirmation(self):
        self.runner.mode="batch_done"
        self.bench.inventory_live_enabled=True
        terms=dict(mode="direct",drops={"101005022":dict(name="阳灼石",qty=30,kind="材料")})
        row=dict(id="101097183",name="礼包",kind="消耗品",count=2,location="bag",locked=False,pack=terms,batch=True)
        self.bench._query_state=dict(id="bag_warehouse",status="done",scope=self.scope,
                                     inventory_sale=dict(rows=[row],props={},ticket=100))
        offer=self.bench.bootstrap()["inventory_execution"]["sale_previews"][0]
        body=dict(action="use_pack",quantity=2,scope=self.scope,fingerprint=offer["fingerprint"],confirm=True)
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(dict(body,action="sell_material"))
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(dict(action="sell_material",scope=self.scope,fingerprint=offer["fingerprint"],confirm=True))
        for bad in [True,-1,0,3,"2",1.5]:
            with self.assertRaises(ValidationError):
                self.bench.start_inventory_execution(dict(body,quantity=bad))
        self.bench.start_inventory_execution(body)
        rec=self.wait_finished()["inventory_execution"]["record"]
        self.assertEqual((rec["status"],rec["kind"]),("done","use_pack"))
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(body)
        self.assertEqual(len(self.runner.calls),1)

    def test_variable_pack_totals(self):
        from lanyue.inventory_sale import reward_matches,with_quantity
        terms=dict(mode="weight",drops={"1":dict(sizes=[1,5]),"2":dict(sizes=[1])})
        self.assertTrue(reward_matches(terms,{"1":6,"2":1},3))
        self.assertFalse(reward_matches(terms,{"1":4,"2":1},3))
        self.assertFalse(reward_matches(terms,{"1":6,"2":1},2))
        with self.assertRaises(ValueError):
            with_quantity(dict(expected=dict(bag_before=3),limit=1),2)

    def test_pack_confirmation(self):
        self.runner.mode="pack_done"
        self.bench.inventory_live_enabled=True
        terms=dict(mode="direct",drops={"101005022":dict(name="阳灼石",qty=30,kind="材料")})
        row=dict(id="101097183",name="礼包",kind="消耗品",count=2,location="bag",locked=False,pack=terms)
        self.bench._query_state=dict(id="bag_warehouse",status="done",scope=self.scope,
                                     inventory_sale=dict(rows=[row],props={},ticket=100))
        offer=self.bench.bootstrap()["inventory_execution"]["sale_previews"][0]
        body=dict(action="use_pack",scope=self.scope,fingerprint=offer["fingerprint"],confirm=True)
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(dict(body,action="sell_material"))
        self.bench.start_inventory_execution(body)
        rec=self.wait_finished()["inventory_execution"]["record"]
        self.assertEqual((rec["status"],rec["kind"]),("done","use_pack"))
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(body)
        self.assertEqual(len(self.runner.calls),1)

    def test_random_pack(self):
        from lanyue.inventory_sale import reward_matches,pack_quotes
        terms=dict(mode="weight",drops={"111":dict(name="宝石",qty=1,kind="材料")})
        row=dict(id="101098001",name="盒",kind="消耗品",count=2,location="bag",locked=True,pack=terms)
        self.assertFalse(pack_quotes([row],100,self.scope))
        self.assertTrue(reward_matches(terms,{"111":1}))
        for diff in ({"111":2},{"111":1,"112":1},{"112":1},{}):
            self.assertFalse(reward_matches(terms,diff))

    def test_potion_and_sale_cannot_share_confirmation(self):
        self.runner.mode="sale_done"
        self.bench.inventory_live_enabled=True
        pid="101012001"
        rows=[dict(id=pid,name="灵魂药水",kind="消耗品",count=11,location="bag",locked=False,spirit_gain=5)]
        props={pid:dict(name="灵魂药水",isSell=1,price=5)}
        self.bench._query_state=dict(id="bag_warehouse",status="done",scope=self.scope,
                                     inventory_sale=dict(rows=rows,props=props,ticket=100))
        previews=self.bench.bootstrap()["inventory_execution"]["sale_previews"]
        self.assertEqual({x["action"] for x in previews},{"use_potion","sell_material"})
        offer=next(x for x in previews if x["action"]=="use_potion")
        body=dict(action="use_potion",scope=self.scope,fingerprint=offer["fingerprint"],confirm=True)
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(dict(body,action="sell_material"))
        self.bench.start_inventory_execution(body)
        rec=self.wait_finished()["inventory_execution"]["record"]
        self.assertEqual((rec["status"],rec["kind"]),("done","use_potion"))
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(body)
        self.assertEqual(len(self.runner.calls),1)

    def test_batch_sale_service_confirm_exact_quantity(self):
        for kind in ("材料","消耗品"):
            with self.subTest(kind=kind):
                self.runner.mode="sale_batch_done"
                self.bench.inventory_live_enabled=True
                rows=[dict(location="bag",id="101",name="普通道具",kind=kind,count=11,locked=False)]
                props={"101":dict(name="普通道具",isSell="1",price=5)}
                self.bench._query_state=dict(id="bag_warehouse",status="done",scope=self.scope,inventory_sale=dict(rows=rows,props=props,ticket=100))
                p=self.bench.bootstrap()["inventory_execution"]["sale_previews"][0]
                body=dict(scope=self.scope,action="sell_material",fingerprint=p["fingerprint"],confirm=True,quantity=3)
                for bad in (0,12,True,"3",1.5):
                    with self.assertRaises(ValidationError):self.bench.start_inventory_execution(dict(body,quantity=bad))
                self.bench.start_inventory_execution(body)
                r=self.wait_finished()["inventory_execution"]["record"]
                self.assertEqual(r["status"],"done")
                self.assertIn("出售 3 个",r["summary"])
                self.assertEqual(self.runner.calls[-1][1]["job"]["expected"]["count"],3)
                with self.assertRaises(ConflictError):self.bench.start_inventory_execution(body)
        self.assertEqual(len(self.runner.calls),2)

    def test_synthetic_sale_is_bound_once_and_clears_quote(self):
        from lanyue.inventory_sale import quote
        rows = [{"location": "bag", "id": "101", "name": "止血草", "kind": "材料", "count": 11, "locked": False}]
        props = {"101": {"name": "止血草", "isSell": "1", "price": 5}}
        candidates, eligible = quote(rows, props, 100, None)
        self.bench._query_state = {"id": "bag_warehouse", "status": "done", "scope": self.scope,
                                   "inventory_sale": {"candidates": candidates, "eligible": eligible, "rows": rows, "props": props, "ticket": 100}}
        self.runner.mode = "sale_done"
        self.bench.inventory_live_enabled = False
        previews = self.bench.bootstrap()["inventory_execution"]["sale_previews"]
        self.assertEqual(1, len(previews)); self.assertFalse(previews[0]["available"])
        sale_body = {"scope": self.scope, "action": "sell_material", "fingerprint": previews[0]["fingerprint"], "confirm": True}
        with self.assertRaisesRegex(ValidationError, "默认关闭"):
            self.bench.start_inventory_execution(sale_body)
        self.assertEqual([], self.runner.calls)
        self.bench.inventory_live_enabled = True
        self.assertTrue(self.bench.bootstrap()["inventory_execution"]["sale_previews"][0]["available"])
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution({**sale_body, "fingerprint": "0" * 64})
        started = self.bench.start_inventory_execution(sale_body)
        boot = self.wait_finished()
        record = boot["inventory_execution"]["record"]
        self.assertEqual("done", record["status"]); self.assertEqual("sell_material", record["kind"])
        self.assertIn("已核对出售", record["summary"]); self.assertEqual(1, len(self.runner.calls))
        self.assertEqual({"action": "sell_material", "scope": self.scope,
                          "expected": {"item_id": "101", "count": 1, "bag_before": 11, "ticket_before": 100},
                          "item_id": "101", "price": 5}, self.runner.calls[0][1]["job"])
        self.assertIsNone(self.bench._query_state["inventory_sale"])
        with self.assertRaises(ConflictError):
            self.bench.start_inventory_execution(sale_body)
        self.assertEqual(1, len(self.runner.calls))


if __name__ == "__main__":
    unittest.main()
