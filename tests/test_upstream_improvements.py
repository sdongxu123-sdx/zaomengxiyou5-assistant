"""Offline regression tests for independent reference-inspired improvements."""
import copy
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
sys.path.insert(0, str(CORE))
sys.path.insert(0, str(ROOT))
import lanyue_main_catalog as catalog
from lanyue_manhuang_unlock import unlock_state
from pypomelo import package
from pypomelo.client import PomeloClient
from pypomelo.flow import GameLoginFlow
from bag_warehouse import TABLES, sale_rejected_without_change


class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = json.loads((CORE / "cg_config_out_cg1_20261228_2" / "Dungeon.json").read_text(encoding="utf-8-sig"))
        cls.stages = json.loads((CORE / "main_custom_stages.json").read_text(encoding="utf-8-sig"))
        cls.routes = json.loads((CORE / "main_boss_routes.json").read_text(encoding="utf-8-sig"))

    def test_current_catalog_and_boss(self):
        stages,routes=catalog.scan(self.table,self.stages,self.routes)
        self.assertEqual([x["mid"] for x in stages],list(range(1,82)))
        self.assertEqual(routes["81"],{"normal":1097})
        for mid,value in self.routes.items():
            self.assertEqual(routes[mid],value)

    def test_future_contiguous_stage_and_boss(self):
        rows=copy.deepcopy(self.table)
        rows["81"]["nextId"]=82
        rows["82"]=dict(rows["81"],id=82,prevId="81",nextId=-1,name="New stage",mapURL="No_29-1")
        rows["1098"]=dict(rows["1097"],id=1098,name="New stage-BOSS",mapURL="No_29-1_a",
                          replayBId=82,finishBId=82,fromId=82,comefromId="82")
        stages,routes=catalog.scan(rows,self.stages,self.routes)
        self.assertEqual(stages[-1]["mid"],82)
        self.assertEqual(routes["82"],{"normal":1098})
        rows["1099"]=dict(rows["1098"],id=1099)
        self.assertNotIn("82",catalog.scan(rows,self.stages,self.routes)[1])

    def test_malformed_chain_falls_back(self):
        for nxt in (1,9000,True,"82"):
            rows=copy.deepcopy(self.table)
            rows["81"]["nextId"]=nxt
            self.assertEqual(catalog.scan(rows,self.stages,self.routes),(self.stages,self.routes))

    def test_unrelated_boss_not_guessed(self):
        rows=copy.deepcopy(self.table)
        rows["1097"]["finishBId"]=80
        self.assertNotIn("81",catalog.scan(rows,self.stages,self.routes)[1])

    def test_manhuang_first_clear_classification(self):
        mid=1400101
        self.assertEqual(unlock_state({"dungeon":{"48":{"passNum":1}}},mid,self.table),"unlocked")
        self.assertEqual(unlock_state({"dungeon":{"48":{"passNum":0}}},mid,self.table),"locked")
        self.assertEqual(unlock_state({"dungeon":{"48":{"passNum":True}}},mid,self.table),"unknown")
        self.assertEqual(unlock_state({"dungeon":{"1400101":{"passNum":1}}},1400102,self.table),"unlocked")
        self.assertEqual(unlock_state({"dungeon":{"48":{"passNum":1}}},1400199,self.table),"unknown")


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.c=PomeloClient()
        self.c._sock=Mock()
        self.c._running=True
        self.c.heartbeat=10
    def tearDown(self):
        self.c.disconnect()

    def test_peer_heartbeat_reply_and_periodic_independent(self):
        # A server heartbeat does not reset the independent periodic timer.
        periodic=Mock();self.c._hb_timer=periodic
        with patch("pypomelo.client.time.monotonic",side_effect=[10,10.1,12]):
            self.c._handle_package(package.TYPE_HEARTBEAT,b"")
            self.c._handle_package(package.TYPE_HEARTBEAT,b"")
            self.c._send_heartbeat()
        self.assertEqual(self.c._sock.sendall.call_count,2)
        periodic.cancel.assert_not_called()
        self.assertEqual(self.c._sock.sendall.call_args.args[0],package.encode(package.TYPE_HEARTBEAT,None))

    def test_send_on_closed_socket_fails_and_releases_pending(self):
        self.c._sock.sendall.side_effect=OSError("fake disconnected")
        self.c._pending[5]={"route":"test","callback":Mock()}
        with self.assertRaises(OSError):
            self.c._send_package(package.TYPE_HEARTBEAT)
        self.assertFalse(self.c._running)
        self.assertIsNone(self.c._sock)
        self.assertEqual(self.c._pending,{})

    def test_eof_cleans_pending_and_socket(self):
        sock=self.c._sock
        sock.recv.return_value=b""
        self.c._pending[1]={"route":"test","callback":Mock()}
        self.c._read_loop()
        self.assertFalse(self.c._running)
        self.assertEqual(self.c._pending,{})
        sock.close.assert_called_once()

    def test_sync_disconnect_fails_quick_and_does_not_resubmit(self):
        class Fake:
            _running=True
            def __init__(self): self.sends=0; self.cancelled=[]
            def request(self, route, data, cb):
                self.sends+=1;self._running=False;return 1
            def cancel_request(self,rid):self.cancelled.append(rid)
        f=Fake();flow=GameLoginFlow("fixture","fixture")
        start=time.monotonic()
        with self.assertRaises(ConnectionError):
            flow._request_sync(f,"test",{},timeout=15)
        self.assertLess(time.monotonic()-start,1.0)
        self.assertEqual((f.sends,f.cancelled),(1,[1]))

    def test_sync_success(self):
        class Fake:
            _running=True
            def request(self,route,data,callback): callback({"code":200});return 2
        self.assertEqual(GameLoginFlow("fixture","fixture")._request_sync(Fake(),"test",{}),{"code":200})


class SaleTests(unittest.TestCase):
    def result(self):
        r={"verified":False,"reply":{"code":502},"before":{x:3 for x in TABLES},"after":{x:3 for x in TABLES}}
        for name in ("ticket","yuanbao","spirit"):
            r[name+"_before"]=r[name+"_after"]=42
        return r

    def test_confirmed_password_rejection_only(self):
        self.assertTrue(sale_rejected_without_change(self.result()))
        for change in ("ticket_after","yuanbao_after","spirit_after"):
            r=self.result();r[change]=41
            self.assertFalse(sale_rejected_without_change(r))
        r=self.result();r["after"]["bag"]=2
        self.assertFalse(sale_rejected_without_change(r))
        r=self.result();r["reply"]={"code":200}
        self.assertFalse(sale_rejected_without_change(r))
        r=self.result();r["spirit_after"]=None
        self.assertFalse(sale_rejected_without_change(r))
        r=self.result();r["reply"]["consume"]=[{"count":1}]
        self.assertFalse(sale_rejected_without_change(r))


if __name__=="__main__":
    unittest.main()
