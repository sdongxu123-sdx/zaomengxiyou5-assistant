"""Server settlement status tests; only offline fixture responses, no real game."""
import unittest
import test_world_boss_safe_ack as world
import test_union_boss_safe_ack as union
from lanyue.pvp_original import _friendly


class SettlementTests(unittest.TestCase):
    def make_flow(self, base, success, exit_response):
        class F(base):
            exits=0
            def push(self,event,body):
                if event in ("onFinishWorldBossCopy","onFinishLeagueBossCopy"):
                    body={"success":success,"joinReward":{"count":"1"},"rankReward":{"count":"2"},"defeatReward":{"count":"3"}}
                return super().push(event,body)
            def request(self,route,args):
                if route.endswith(("exitWorldBossCopy","exitLeagueCopy")):
                    self.exits+=1
                    if isinstance(exit_response,Exception):raise exit_response
                    return exit_response
                return super().request(route,args)
        return F({"code":200},finish=True)

    def test_success_flag_never_uses_string_truthiness(self):
        for kind,base,fixture in (("world",world.Flow,world.AckTests()),("union",union.Flow,union.LeagueAckTests())):
            for flag in ("false","true",{},None,False,0,2):
                with self.subTest(kind=kind,flag=flag):
                    f=self.make_flow(base,flag,{"code":200});ok,out,_=fixture.run_offline(f,max_seconds=0.2)
                    self.assertFalse(ok);self.assertEqual(f.exits,1);self.assertIn("结算成功标志未确认",out)

    def test_exit_must_be_confirmed_once(self):
        for kind,base,fixture in (("world",world.Flow,world.AckTests()),("union",union.Flow,union.LeagueAckTests())):
            for reply in (None,{"code":502},{"code":200,"error":True},TimeoutError("lost")):
                with self.subTest(kind=kind,reply=reply):
                    f=self.make_flow(base,True,reply);ok,out,_=fixture.run_offline(f,max_seconds=0.2)
                    self.assertFalse(ok);self.assertEqual(f.exits,1);self.assertIn("退出回包未确认",out)

    def test_valid_result_reports_reward_fields_and_exit_once(self):
        for kind,base,fixture in (("world",world.Flow,world.AckTests()),("union",union.Flow,union.LeagueAckTests())):
            for flag in (True,1):
                with self.subTest(kind=kind,flag=flag):
                    f=self.make_flow(base,flag,{"code":"200"});ok,out,_=fixture.run_offline(f,max_seconds=0.2)
                    self.assertTrue(ok);self.assertEqual(f.exits,1)
                    self.assertTrue(all(k in out for k in ("joinReward","rankReward","defeatReward")))

    def test_worker_specific_reason_not_success(self):
        for kind in ("world","union"):
            for message in ("退出回包未确认","结算成功标志未确认"):
                progress,reason=_friendly(kind,message)
                self.assertIn("未确认",progress);self.assertIn("未确认",reason)
