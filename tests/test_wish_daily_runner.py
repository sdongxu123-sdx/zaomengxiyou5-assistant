"""Offline wish daily tests; all transport is mocked."""
import copy
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"engine"/"core"),str(ROOT/"tests"),str(ROOT)]
import lanyue_wish_daily_runner as wish
from test_reward_claim_batch import FakeRewardFlow, ENTRY, POOL, CLAIM_WISH
from my_daily_execution import TaskFlow, BatchFatal

def row(wid,pos,name,union=0):
    return {"id":wid,"wishPos":pos,"name":name,"unionType":union,"consume_type":"coin",
            "consume_subType":"spirit","consume_count":"1000,2000,4000,8000,16000,32000,64000,128000,256000,512000",
            "wishCount":10,"base_subType":1,"reward_subType":2}
TABLE={"100":row(100,3,"彻悟池"),"101":row(101,4,"无量池"),
       "102":row(102,13,"轮回池",11),"103":row(103,14,"圆满池",11)}
COMMON={"wishMax":3,"maxLevel":10}

class Flow(FakeRewardFlow):
    def __init__(self,positions=None):
        super().__init__()
        self.info.update(spirit=20000000,p1={"level":160},league={"leagueId":"fixture-league","camp":1})
        self.info["everyWeekSetting"]["wish"]["wish_cur"]={"pos":{str(k):v for k,v in (positions or {}).items()}}
        self.wish_fault=None
    def request(self,route,args):
        if route==POOL:
            self.requests.append((route,copy.deepcopy(args)))
            return {"code":200,"curKey":"wish_cur","lastKey":self.last_key,
                    "cur":{str(row["wishPos"]):{"id":row["id"]} for row in TABLE.values()}}
        if route==wish.WISH:
            self.requests.append((route,copy.deepcopy(args)))
            if self.wish_fault=="transport":raise OSError("fixture")
            cfg=TABLE[str(args["wishId"])]
            p=str(cfg["wishPos"])
            pos=self.info["everyWeekSetting"]["wish"]["wish_cur"]["pos"]
            used=pos.get(p,0)
            cost=int(cfg["consume_count"].split(",")[used])
            pos[p]=used+1
            self.info["spirit"]-=cost
            if self.wish_fault=="wallet":self.wallet["ticket"]-=1
            if self.wish_fault=="wrong_count":pos[p]+=1
            if self.wish_fault=="wrong_consume":cost+=1
            return {"code":200,"consume":[{"type":"coin","subType":"spirit","count":cost}]}
        return super().request(route,args)

def run(flow,mode="random",count="1"):
    with patch.object(wish,"_policy",return_value=(copy.deepcopy(TABLE),COMMON)),redirect_stdout(io.StringIO()):
        return wish.run_wish_daily(flow,flow.info,0,mode,count,sleep=lambda _:None)

class WishDailyTests(unittest.TestCase):
    def test_claim_only_preserves_old_default_no_wish(self):
        f=Flow()
        self.assertEqual(run(f,"claim")["status"],"claimed")
        self.assertEqual(f.count(CLAIM_WISH),1)
        self.assertEqual(f.count(wish.WISH),0)

    def test_random_once_uses_existing_position_and_at_most_three_no_repeat(self):
        f=Flow({3:1})
        first=run(f)
        self.assertEqual(first["wishes"],2)
        self.assertEqual(first["spirit_spent"],2000)
        pos=f.info["everyWeekSetting"]["wish"]["wish_cur"]["pos"]
        self.assertEqual(len(pos),3);self.assertEqual(set(pos.values()),{1})
        again=run(f)
        self.assertEqual(again["wishes"],0)
        self.assertEqual(f.count(wish.WISH),2)
        self.assertEqual(f.count(CLAIM_WISH),1)

    def test_random_max_respects_character_level_and_cost_per_increment(self):
        f=Flow({3:1,4:1,13:1})
        f.info["p1"]["level"]=40  # ceil(40/10)-2 = 2
        first=run(f,"random","max")
        self.assertEqual(first["wishes"],3)
        self.assertEqual(first["spirit_spent"],6000)
        self.assertEqual(set(f.info["everyWeekSetting"]["wish"]["wish_cur"]["pos"].values()),{2})
        self.assertEqual(run(f,"random","max")["wishes"],0)

    def test_ranked_goals_and_slot_occupancy_follow_reference(self):
        f=Flow({3:1,4:1,13:1})
        # Prefer base over reward, so ranked max still only targets one wish.
        with patch("wish_pool_order.load_order",return_value={"ranks":{1:0,2:1},"maxRank":0}):
            self.assertEqual(run(f,"ranked","max")["wishes"],0)
        self.assertEqual(f.count(wish.WISH),0)

    def test_spirit_limit_prevents_write(self):
        f=Flow();f.info["spirit"]=999
        self.assertEqual(run(f)["wishes"],0)
        self.assertEqual(f.count(wish.WISH),0)

    def test_unknown_or_changed_result_never_retries(self):
        for fault in ("transport","wallet","wrong_count","wrong_consume"):
            with self.subTest(fault=fault):
                f=Flow();f.wish_fault=fault
                guard=TaskFlow(f,{},f.uid)
                with self.assertRaises(RuntimeError):run(guard)
                self.assertTrue(guard.batch_halted)
                self.assertEqual(f.count(wish.WISH),1)

    def test_current_official_table_has_only_spirit_costs(self):
        table,common=wish._policy()
        self.assertTrue(table)
        self.assertEqual(common["wishMax"],3)
        self.assertTrue(all(r["consume_type"]=="coin" and r["consume_subType"]=="spirit" for r in table.values()))
        self.assertTrue(all(int(c)>0 for r in table.values() for c in r["consume_count"].split(",")))

if __name__=="__main__":unittest.main()
