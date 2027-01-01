"""Offline tests preserving real settlement/eligibility distinction."""
import contextlib
import io
import unittest
from unittest.mock import patch
import test_world_boss_safe_ack as fixture
from lanyue.pvp_original import _friendly


class RewardTests(unittest.TestCase):
    def execute(self, settlement, before=5, after=5, reject_entry=False):
        class Flow(fixture.Flow):
            def push(self,event,body):
                if event=="onFinishWorldBossCopy":body=settlement
                return super().push(event,body)
            def request(self,route,args):
                if reject_entry and route.endswith("joinWorldBossCopy"):
                    return {"code":502}
                return super().request(route,args)
        w=fixture.world_module();f=Flow({"code":200},finish=True);out=io.StringIO()
        with patch.object(w,"_connect",return_value=f),patch.object(w,"_entry",side_effect=[{"uid":1,"worldBoss":{"count":before}},{"uid":1,"worldBoss":{"count":after}}]),patch.object(w,"sample_expected_hurt",return_value=1),patch("world_boss_model._table",return_value={"1":{"damage":0.05}}),contextlib.redirect_stdout(out):
            if reject_entry:
                with self.assertRaisesRegex(RuntimeError,"加入房间失败"):
                    w.run(real_damage=False,expected_dps=1,max_seconds=0.2)
                self.assertEqual(f.submissions,0)
                self.assertNotIn("结算核对",out.getvalue())
                return None
            ok=w.run(real_damage=False,expected_dps=1,max_seconds=0.2)
        self.assertTrue(ok)
        summary=next(x for x in out.getvalue().splitlines() if "结算核对：" in x)
        progress,reason=_friendly("world",summary)
        self.assertEqual(progress,reason)
        return reason

    def test_actual_below_five_percent_result_no_rank_reward_and_five_remains(self):
        reason=self.execute({"success":True,"rank":3,"hit":344,"hpMax":10000})
        for fragment in ("贡献 3.44%","排名第 3 名","未达 5% 门槛，回包无排行奖励","剩余奖励次数 5→5"):
            self.assertIn(fragment,reason)
        self.assertNotIn("无奖励",reason)

    def test_above_gate_missing_rank_reward_is_unknown_not_invented(self):
        reason=self.execute({"success":True,"rank":3,"hit":600,"hpMax":10000})
        self.assertIn("贡献 6.00%",reason)
        self.assertIn("排行奖励未确认",reason)
        self.assertNotIn("无排行奖励",reason)

    def test_server_reward_record_overrides_inference_and_counts_confirmed(self):
        reward={"type":1,"subType":"1","count":"2"}
        reason=self.execute({"success":True,"rank":3,"hit":344,"hpMax":10000,"rankReward":reward,"joinReward":reward},after=4)
        self.assertIn("服务器下发参与奖励、排行奖励记录",reason)
        self.assertNotIn("无排行奖励",reason)
        self.assertIn("剩余奖励次数 5→4",reason)

    def test_missing_count_is_never_zero(self):
        reason=self.execute({"success":True,"rank":3},after=None)
        self.assertIn("奖励次数前后值未核实",reason)
        self.assertNotIn("5→0",reason)

    def test_rejected_entry_has_no_settlement_or_submission(self):
        self.execute({},reject_entry=True)

    def test_malformed_reward_or_threshold_does_not_invent_ineligibility(self):
        w=fixture.world_module()
        for invalid in ({"bad":1}, {"type":None,"subType":"1","count":"2"}, {"type":"item","subType":"1,2","count":"2"}):
            summary=w.settlement_summary({"hit":344,"hpMax":10000,"rankReward":invalid},5,5,0.05)
            self.assertIn("排行奖励未确认",summary)
        summary=w.settlement_summary({"hit":344,"hpMax":10000},5,5,None)
        self.assertIn("排行奖励未确认",summary)
