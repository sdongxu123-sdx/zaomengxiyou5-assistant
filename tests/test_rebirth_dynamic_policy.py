"""Offline rotation, challenge gates and policy preservation."""
import copy
import sys
import unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"engine"/"core"),str(ROOT)]
import lanyue_rebirth_policy as policy
import rebirth_trial as rt
import lanyue_rebirth_runner as runner
import activity_availability as avail
import teacher_trial as teacher
from lanyue.catalog import default_options, task_view

def fixture():
    base=1800100
    cyclic={"1":{"id":1,"activityId":101,"dungeonId":";".join(str(base+i) for i in range(1,31)),
                 "lastCopyId":base+30,"score":10000,"isVoteOpen":1,"voteFloor":21}}
    activity={"a":{"id":101,"name":"rotated trial","posName":"0;0;cyclicTrial"}}
    dungeon={str(base+i):{"id":base+i,"type":16,"sceneId":1,"onlineCopy":0,"teamMinNum":1,"teamMaxNum":1,
                          "consume_type":"-1","consume_count":-1,"activityId":-1,"dailyCountMax":-1,
                          "difficult":3,"powerMin2":140000 if i<=10 else (560000 if i<=20 else 1720000)}
             for i in range(1,31)}
    reward={str(base+i):{"id":base+i,"subType":101,"count":i,"type":"item"} for i in (3,6,9,11,13,15,25)}
    props={"101":{"id":101,"type":"item","isConsume":0}}
    return activity,cyclic,dungeon,reward,props

def info(cur, flags=None):
    return {"uid":"offline","rebirthTower":{"cur":cur,"actId":101,"score":0,"reward":flags or {}},
            "bag":{"item":{},"rune":{},"itemBagMax":10,"consumablesBagMax":10}}

class TestPolicy(unittest.TestCase):
    def test_configuration_and_vote(self):
        p=policy.from_tables(*fixture())
        self.assertEqual((p["official_max"],p["challenge_max"],p["vote_floor"]),(30,20,21))
        self.assertEqual(rt.reward_layers(p),(3,6,9,11,13,15,25))
        self.assertEqual(rt.required_power(30,p),1720000)
        tables=fixture();tables[1]["1"]["voteFloor"]=11
        self.assertEqual(policy.from_tables(*tables)["challenge_max"],10)
        tables=fixture();tables[2]["1800114"]["consume_count"]=1
        with self.assertRaises(ValueError):policy.from_tables(*tables)
        tables=fixture();tables[0]["a"]["id"]=102
        with self.assertRaises(ValueError):policy.from_tables(*tables)
    def test_catalog_preserves_13_and_no_config_no_submission(self):
        self.assertEqual(default_options("RUN_REBIRTH_TRIAL")["target_layer"],"13")
        with mock.patch("engine.core.lanyue_rebirth_policy.public_limits",return_value={"configured":False}):
            task=task_view("RUN_REBIRTH_TRIAL")
            self.assertEqual(task["key"],"RUN_REBIRTH_TRIAL")
        class NoWrites:
            def request(self,*args):raise AssertionError("request must not occur")
        with mock.patch.object(policy,"load_policy",side_effect=ValueError("missing")):
            with self.assertRaises(RuntimeError):runner.run(NoWrites(),info(0),0)
    def test_window_reward_only_and_expiry(self):
        trial={"id":101,"status":"expired","end":"2027-01-03","source":"same"}
        reward={"id":101,"status":"open","end":"2027-01-10","source":"same"}
        states={"RUN_REBIRTH_TRIAL":trial,"RUN_REBIRTH_REWARD":reward}
        self.assertTrue(avail.rebirth_task_window(states)["reward_only"])
        reward["status"]="expired"
        self.assertEqual(avail.rebirth_task_window(states)["status"],"expired")
        reward.update(status="open",id=102)
        self.assertEqual(avail.rebirth_task_window(states)["status"],"expired")
    def test_target_and_completed_floors(self):
        p=policy.from_tables(*fixture())
        requests=[]
        for current,target,expected in [(13,13,13),(20,30,20),(24,30,24),(14,15,15)]:
            box={"info":info(current)}
            def request(route,args):
                requests.append(route)
                if route.endswith("openChallenge"):
                    return {"code":200,"dungeonId":1800100+box["info"]["rebirthTower"]["cur"]+1,"needReport":False}
                if route.endswith("endChallenge"):
                    layer=box["info"]["rebirthTower"]["cur"]+1
                    box["info"]=info(layer)
                    return {"code":200,"rebirthTower":{"cur":layer,"score":layer*10000,"actId":101}}
                raise AssertionError(route)
            requests.clear()
            with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":2000000}):
                result=rt.run(None,box["info"],lambda:copy.deepcopy(box["info"]),request,sleep=lambda n:None,log=lambda n:None,max_layer=target,policy=p)
            self.assertEqual(result["cur"],expected)
            self.assertEqual(len(requests),2 if current==14 else 0)
    def test_reward_25_only_when_achieved_and_not_already_claimed(self):
        p=policy.from_tables(*fixture())
        box={"info":info(25,{"1800113":0,"1800115":2,"1800125":1}),"writes":[]}
        class Flow:
            def request(self,route,args):
                box["writes"].append((route,args))
                self_outer.assertEqual(args,{"id":1800125})
                box["info"]["rebirthTower"]["reward"]["1800125"]=0
                box["info"]["bag"]["item"]["101"]={"id":101,"count":25,"isConsume":0}
                return {"code":200}
        self_outer=self
        with mock.patch.object(policy,"load_policy",return_value=p),mock.patch.object(avail,"rebirth_task_window",return_value={"status":"open","id":101,"reward_only":True}),mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(teacher,"enter",side_effect=lambda *args:copy.deepcopy(box["info"])),mock.patch.object(rt,"run",side_effect=AssertionError("challenge closed")):
            out=runner.run(Flow(),copy.deepcopy(box["info"]),0,max_layer=30)
            self.assertEqual(out["claimed"],[25])
            again=runner.run(Flow(),copy.deepcopy(box["info"]),0,max_layer=30)
            self.assertEqual(again["claimed"],[])
        self.assertEqual(len(box["writes"]),1)

if __name__=="__main__":unittest.main()
