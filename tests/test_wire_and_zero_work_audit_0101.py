"""Regression tests for real 2027-01-01 wire shapes and zero-work outcomes."""
import contextlib,copy,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine/core'),str(ROOT)]
from lanyue_wire_values import wire_uint,wire_id_matches
from my_daily_execution import classify_task_output
import black_market_daily,fun_batch_runner,pet_utilities,pet_pve_daily,lanyue_free_maze_runner as maze
import lanyue_elite_sweep_list_runner as elite
import lanyue_advanced_elite_runner as advanced
import lanyue_arena_battle_runner as arena
from teacher_trial import check_slot_records,SlotUnavailableError
from test_pet_pve_task import FakeFlow

class WireAudit(unittest.TestCase):
    def test_only_canonical_numeric_wire_forms(self):
        self.assertEqual(wire_uint('1800116'),1800116)
        self.assertEqual(wire_uint('0'),0)
        self.assertTrue(wire_id_matches('30810',30810))
        for bad in (True,False,1.0,'01','1.0',' 1','１','+1','-1',-1,None,'99999999999999999'):
            self.assertIsNone(wire_uint(bad),bad)
        self.assertFalse(wire_id_matches('30811',30810))

    def test_save_slots_and_dungeon_ids_accept_exact_decimal_string(self):
        self.assertEqual(check_slot_records([{'index':'0','status':'1'}],0)['status'],'1')
        with self.assertRaises(SlotUnavailableError):check_slot_records([{'index':False,'status':1}],0)
        with self.assertRaises(SlotUnavailableError):check_slot_records([{'index':0,'status':True}],0)
        row={'dungeon':{'30010':{'id':'30010','passNum':1,'dailyCount':0}},'sweepEnergy':20}
        snapshot,_=elite._normalize(None,row,0)
        self.assertTrue(snapshot['stages'][30010]['passed'])
        self.assertEqual(advanced._record({'dungeon':{'30810':{'id':'30810','passNum':1}}},30810)['passNum'],1)
        self.assertIsNone(advanced._record({'dungeon':{'30810':{'id':'30811','passNum':1}}},30810))
        self.assertEqual(arena._power({'index':'0','p1':{'fightPower':100}},'arena'),100)

    def test_maze_real_public_rank_uid_is_string_but_own_identity_still_excluded(self):
        row={'_id':'123_1','uid':'123','inCnt':200,'outCnt':198}
        self.assertEqual(maze._rank_candidate(row,321)['uid'],123)
        self.assertIsNone(maze._rank_candidate(row,123))
        self.assertIsNone(maze._rank_candidate({**row,'uid':'124'},321))
        self.assertIsNone(maze._rank_candidate({**row,'uid':True},321))

    def test_monster_card_quota_exhausted_is_not_error_or_draw(self):
        cfg={'1':{'vipFreeNum':'3','monsterCardLotteryDayNum':'50'}}
        with patch.object(pet_utilities,'table',return_value=cfg):
            info={'vip':{'level':'0'},'everyDaySetting':{'monsterCardLottery':{'freeNum_1':'3','limit_1':3}}}
            self.assertEqual(pet_utilities.free_quota(info)['remaining'],0)
            with self.assertRaises(ValueError):pet_utilities.free_quota({'vip':{'level':0},'everyDaySetting':{'monsterCardLottery':{'freeNum_1':True}}})
        class Flow:
            def request(self,route,args):
                assert route=='connector.roleHandler.getUserInfo'
                return {'code':200,'user':{}}
        with tempfile.TemporaryDirectory() as td,patch.object(fun_batch_runner,'ROOT',Path(td)),patch('teacher_trial.enter',return_value={}),patch.object(pet_utilities,'free_quota',return_value={'remaining':0}),patch.object(pet_utilities,'draw_free_cards',side_effect=AssertionError('must not draw')),contextlib.redirect_stdout(io.StringIO()) as out:
            fun_batch_runner.execute(Flow(),{},0,[{'kind':'card','label':'妖王帖','args':{'auto':True}}])
        self.assertEqual(classify_task_output(out.getvalue(),0)['status'],'skipped')

    def test_black_market_read_verified_zero_work_is_skip(self):
        class Flow:
            def request(self,route,args):
                if route=='connector.roleHandler.getUserInfo':return {'code':200,'user':{'ticket':5,'yuanbao':6}}
                if route=='scene.shopHandler.getBlackMarket':return {'code':200,'blackMarket':{'data':{}}}
                raise AssertionError(route)
        info={'spirit':150,'vip':{'level':0},'everyDaySetting':{'freeblackMarketNum':2,'resetTime':1}}
        with tempfile.TemporaryDirectory() as td,patch.object(black_market_daily,'enter',return_value=info),patch.object(black_market_daily,'config',return_value=(None,False,{}, {}, {'0':{'freeblackMarketNum':2}})),patch.object(black_market_daily,'visible_goods',return_value=[]),contextlib.redirect_stdout(io.StringIO()) as out:
            report=black_market_daily.run(Flow(),0,report_dir=td)
        self.assertEqual(report['status'],'complete')
        self.assertEqual(report['purchases'],[])
        self.assertEqual(classify_task_output(out.getvalue(),0)['status'],'skipped')

    def test_pet_pve_exhausted_and_missing_state_are_distinct(self):
        self.assertEqual(pet_pve_daily.pet_progress({'petPve':{'copy':{'2200101':'1'},'count':'2'}}),{'copy':{'2200101':1},'count':2})
        for bad in ({},{'petPve':{}},{'petPve':{'copy':{},'count':True}},{'petPve':{'copy':{'2200101':'bad'},'count':2}}):
            with self.assertRaises(RuntimeError):pet_pve_daily.pet_progress(bad)
        flow=FakeFlow(copies={'2200101':1},used=2)
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()) as out:
            report=pet_pve_daily.run(flow,0,'daily',target=2200101,max_runs=2,report_dir=td,sleep=lambda _:None)
        self.assertEqual(report['requests'],[])
        self.assertEqual(classify_task_output(out.getvalue(),0)['status'],'skipped')

    def test_paid_zero_echo_only_is_not_a_charge(self):
        from my_daily_execution import TaskFlow,BatchFatal
        class Flow:
            def __init__(self,reply):self.reply=reply
            def request(self,*args):return self.reply
        for kind in ('ticket','yuanbao','gem'):
            flow=TaskFlow(Flow({'code':200,'consume':[{'subType':kind,'count':0}]}),{},'fixture')
            self.assertEqual(flow.request('scene.copyHandler.turnCard',{})['code'],200)
            self.assertFalse(flow.halted)
            for count in (1,True,None,'0'):
                flow=TaskFlow(Flow({'code':200,'consume':[{'subType':kind,'count':count}]}),{},'fixture')
                with self.assertRaises(BatchFatal):flow.request('scene.copyHandler.turnCard',{})
        flow=TaskFlow(Flow({'code':200,'consume':{}}),{},'fixture')
        with self.assertRaises(BatchFatal):flow.request('scene.copyHandler.turnCard',{})

    def test_real_skip_messages_distinguish_action_required_and_invalid_reply(self):
        for msg in ('[竞技场] 本周已有报名记录，跳过','[扫荡] 速通能量不足，正常跳过','[造梦迷宫] 没有符合条件的公开迷宫，跳过','[斗宠大会] 首页没有可用的推荐对手，正常跳过'):
            self.assertEqual(classify_task_output(msg,0)['status'],'skipped',msg)
        for msg in ('[邪·沙僧] 背包对应栏格不足以保留本期全部活动掉落，跳过','[上古丹方] 成品或药渣没有可用的背包格，跳过','[竞技场] 推荐对手信息缺失或格式异常，未发送战斗请求'):
            self.assertEqual(classify_task_output(msg,1)['status'],'failed',msg)
        self.assertEqual(classify_task_output('[我的日常] 只读刷新失败，重连一次；不重发变更或结算请求。',1)['status'],'complete')
