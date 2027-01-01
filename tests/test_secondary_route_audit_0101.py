"""Offline secondary-password regression. No real game session or secrets."""
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import pet_catch_filter as pets
from lanyue import petlab_worker, secondary
from lanyue.bridge import _quota_request
from lanyue.service import ConflictError
from my_daily_execution import TaskFlow, TaskLocalStop
ROOT = Path(__file__).resolve().parents[1]
PIN = "DUMMY_FIXTURE_519"
class Fake:
    def __init__(self, reply=None):
        self.reply = {"code":200} if reply is None else reply
        self.calls = []
    def request(self, route, params):
        self.calls.append((route,params))
        return self.reply
class RouteTests(unittest.TestCase):
    def test_official_quota_exact_allowlist(self):
        cfg=json.loads((ROOT/"engine/core/cg_config_out_cg1_20261228_2/SecondPassword.json").read_text(encoding="utf8"))
        routes=["scene.copyHandler.copyBuyCount","scene.demonTowerHandler.buyChallengeNum","scene.copyHandler.buyDungeonTreasureCnt",
                "scene.fairyHandler.buyCollectCount","scene.copyHandler.buyDungeonWingCnt","scene.haloHandler.buyHaloRewardCnt"]
        for i,route in enumerate(routes):
            official=hashlib.md5(route.encode()).hexdigest() in cfg
            self.assertEqual(official,i<3)
            f=Fake()
            _quota_request(f,route,{"buyNum":1},PIN)
            self.assertEqual(f.calls,[(route,{"buyNum":1,**({"password":PIN} if official else {})})])
            f=Fake()
            _quota_request(f,route,{"buyNum":1})
            self.assertEqual(f.calls,[(route,{"buyNum":1})])
    def test_release_pin_only_protected_route(self):
        f=Fake()
        with patch.object(pets,"_LANYUE_SECONDARY",PIN,create=True):
            self.assertTrue(pets.release(f,"test-entity")[0])
        self.assertEqual(f.calls,[(pets.ROUTE_FREE,{"entityId":"test-entity","password":PIN})])
        f=Fake()
        self.assertTrue(pets.release(f,"test-entity")[0])
        self.assertEqual(f.calls,[(pets.ROUTE_FREE,{"entityId":"test-entity"})])
    def test_release_rejected_not_repeated(self):
        for code in (502,"502"):
            f=Fake({"code":code,"error":PIN})
            with patch.object(pets,"_LANYUE_SECONDARY",PIN,create=True):
                with self.assertRaisesRegex(RuntimeError,"502") as cm:
                    pets.release(f,"test")
            self.assertNotIn(PIN,str(cm.exception))
            self.assertEqual(len(f.calls),1)
    def test_daily_502_local_and_no_retry(self):
        for code in (502,"502"):
            f=Fake({"code":code,"error":"fixture"})
            guard=TaskFlow(f,{},"fixture")
            with patch("my_daily_execution.check_play_session"):
                with self.assertRaisesRegex(TaskLocalStop,"502"):
                    guard.request("scene.questHandler.commitQuest",{})
                with self.assertRaises(TaskLocalStop):
                    guard.request("scene.questHandler.commitQuest",{})
                self.assertEqual(len(f.calls),1)
                guard.begin_task();f.reply={"code":200}
                guard.request("scene.questHandler.commitQuest",{})
                self.assertEqual(len(f.calls),2)
    def test_stdout_replaces_exact_secret_even_without_field_name(self):
        with patch.object(petlab_worker,"_emit") as emit:
            c=petlab_worker._Capture("capture",io.StringIO(),PIN)
            c.write("mock echo="+PIN+"\n")
            c.flush()
            self.assertNotIn(PIN,str(emit.call_args))
            self.assertIn("[已隐藏]",str(emit.call_args))
    def test_vault_scope_change_stops_before_decrypting(self):
        scope="0123456789abcdef:0"
        bench=SimpleNamespace(real_only=True,storage=SimpleNamespace(root=ROOT,current_scope=lambda:"0123456789abcdef:1"),
                              accounts=SimpleNamespace(active_scope=lambda:scope))
        with patch.object(secondary,"_load",return_value=(True,b"fixture")),patch.object(secondary,"_dpapi") as decrypt:
            with self.assertRaises(ConflictError):
                secondary.for_action(bench,scope)
            decrypt.assert_not_called()
    def test_disabled_vault_does_not_decrypt(self):
        bench=SimpleNamespace(storage=SimpleNamespace(root=ROOT))
        with patch.object(secondary,"_load",return_value=(False,b"fixture")),patch.object(secondary,"_dpapi") as decrypt:
            self.assertEqual(secondary.for_action(bench,"0123456789abcdef:0"),"")
            decrypt.assert_not_called()
if __name__=="__main__":
    unittest.main()
