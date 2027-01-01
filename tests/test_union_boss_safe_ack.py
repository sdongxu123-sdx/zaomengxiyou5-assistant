"""Offline regression for League Boss receipt and stop safety."""
import contextlib
import io
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"engine/core"))
import union_boss as u


class Flow:
    def __init__(self, response, *, join_events=(), finish=False):
        self.response=response;self.join_events=join_events;self.finish=finish
        self.events={};self.submissions=0;self.calls=[]
        self.game=types.SimpleNamespace(_running=True,set_kicked_callback=lambda _:None)
    def on(self,event,cb):self.events[event]=cb
    def disconnect(self):pass
    def push(self,event,body):self.events[event]({"type":event,"message":body})
    def request(self,route,args):
        self.calls.append(route)
        if route.endswith("challengeBoss"):
            for event,body in self.join_events:self.push(event,body)
            return {"code":200, "dungeonId":800101, "Boss":{"hpMax":u.LEVELS[1]["hpMax"]},"endTime":(time.time()+10)*1000}
        if route.endswith("attackBossCopy"):
            self.submissions+=1
            if self.finish:
                self.push("onBossCopySelfHit",{"hit":"6"})
                self.push("onLeagueBossHpChange",{"Boss":{"hp":"0"}})
                self.push("onFinishLeagueBossCopy",{"success":True})
            if isinstance(self.response,Exception):raise self.response
            return self.response
        if route.endswith("exitLeagueCopy"):return {"code":200}
        raise AssertionError(route)

class LeagueAckTests(unittest.TestCase):
    def run_offline(self,flow,**kwargs):
        out=io.StringIO();patches=[];u.telemetry.set_sink(patches.append)
        try:
            with patch.object(u,"sample_expected_hurt",return_value=1),contextlib.redirect_stdout(out):
                ok=u.run(1,connector=lambda:flow,entry=lambda _:{"uid":1,"league":{"leagueId":1}},real_damage=False,expected_dps=1,**kwargs)
        finally:u.telemetry.set_sink(None)
        return ok,out.getvalue(),patches
    def test_unconfirmed_and_rejected_stop_without_retry_even_if_finish_arrives(self):
        for response in (TimeoutError("simulated"),{"code":502},None,{"code":200,"error":True}):
            with self.subTest(response=response):
                f=Flow(response,finish=True);ok,out,_=self.run_offline(f,max_seconds=0.2)
                self.assertFalse(ok);self.assertEqual(f.submissions,1);self.assertIn("停止上报且不重发",out)
    def test_timeout_without_finish_preserves_specific_log_reason(self):
        f=Flow(TimeoutError("simulated"));ok,out,_=self.run_offline(f,max_seconds=0.2)
        self.assertFalse(ok); self.assertEqual(f.submissions,1); self.assertNotIn("尚未收到结算推送",out)
    def test_wrapped_ack_own_hit_hp_and_finish(self):
        f=Flow({"code":"200"},finish=True);ok,out,patches=self.run_offline(f,max_seconds=0.2)
        self.assertTrue(ok);self.assertEqual(f.submissions,1);self.assertIn("服务器累计伤害 6.00",out)
        self.assertTrue(any(x.get("self_hit")==6 for x in patches));self.assertTrue(any(x.get("hp")==0 for x in patches))
    def test_wrapped_hit_reaches_original_target(self):
        f=Flow({"code":200},finish=True,join_events=(("onBossCopySelfHit",{"hit":u.LEVELS[1]["hpMax"]}),))
        ok,out,_=self.run_offline(f,max_seconds=0.2,idle_mode=True)
        self.assertTrue(ok); self.assertIn("已达目标，进入挂机模式",out)
    def test_wrapped_zero_hp_prevents_submission(self):
        f=Flow({"code":200},join_events=(("onLeagueBossHpChange",{"Boss":{"hp":0}}),))
        ok,_,_=self.run_offline(f,max_seconds=0.05);self.assertFalse(ok);self.assertEqual(f.submissions,0)
    def test_no_membership_never_starts(self):
        f=Flow({"code":200})
        with self.assertRaisesRegex(RuntimeError,"未加入联盟"):
            u.run(1,connector=lambda:f,entry=lambda _:{"uid":1},real_damage=False,max_seconds=0.05)
        self.assertEqual(f.calls,[])
    def test_worker_explains_unconfirmed(self):
        from lanyue.pvp_original import _friendly
        progress,reason=_friendly("union","[联盟Boss] 伤害回包未确认，停止上报且不重发")
        self.assertIn("未自动重发",progress);self.assertIn("未重发",reason)
