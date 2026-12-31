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
from lanyue.catalog import default_options, task_view, normalize_options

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
        self.assertEqual((p["official_max"],p["challenge_max"],p["vote_floor"]),(30,30,21))
        self.assertEqual(rt.reward_layers(p),(3,6,9,11,13,15,25))
        self.assertEqual(rt.required_power(30,p),1720000)
        tables=fixture();tables[1]["1"]["voteFloor"]=11
        self.assertEqual(policy.from_tables(*tables)["challenge_max"],30)
        tables=fixture();tables[2]["1800114"]["consume_count"]=1
        with self.assertRaises(ValueError):policy.from_tables(*tables)
        tables=fixture();tables[0]["a"]["id"]=102
        with self.assertRaises(ValueError):policy.from_tables(*tables)
    def test_catalog_preserves_13_and_no_config_no_submission(self):
        self.assertEqual(default_options("RUN_REBIRTH_TRIAL")["target_layer"],"")
        self.assertEqual(normalize_options("RUN_REBIRTH_TRIAL",{"target_layer":"13"})["target_layer"],"13")
        self.assertEqual(normalize_options("RUN_REBIRTH_TRIAL",{"target_layer":"30","mode":"claim_only"})["target_layer"],"30")
        with mock.patch("engine.core.lanyue_rebirth_policy.public_limits",return_value={"configured":False}):
            task=task_view("RUN_REBIRTH_TRIAL")
            self.assertEqual(task["key"],"RUN_REBIRTH_TRIAL")
        class NoWrites:
            def request(self,*args):raise AssertionError("request must not occur")
        with mock.patch.object(policy,"load_policy",side_effect=ValueError("missing")):
            with self.assertRaises(RuntimeError):runner.run(NoWrites(),info(0),0)
    def test_sorted_tier_labels_default_and_existing_target(self):
        tables=fixture()
        for i in range(1,31):
            rank=("人阶","地阶","天阶")[(i-1)//10]+"壹贰叁肆伍陆柒捌玖拾"[(i-1)%10]+"重"
            tables[2][str(1800100+i)]["name"]="测试妖王·"+rank
        p=policy.from_tables(*tables)
        names={str(i):v["rank_name"] for i,v in p["floors"].items()}
        self.assertEqual(names["1"],"人阶壹重")
        self.assertEqual(names["13"],"地阶叁重")
        self.assertEqual(names["30"],"天阶拾重")
        limits={"configured":True,"official_max":30,"challenge_max":30,"vote_floor":21,
                "reward_layers":[3,6,9,11,13,15,25],"floor_names":names}
        expected=["人阶壹重（第1层）","人阶拾重（第10层）","地阶壹重（第11层）",
                  "地阶叁重（第13层）","地阶拾重（第20层）","天阶壹重（第21层）","天阶拾重（第30层）"]
        with mock.patch("engine.core.lanyue_rebirth_policy.public_limits",return_value=limits):
            o=next(o for o in task_view("RUN_REBIRTH_TRIAL")["options"] if o["key"]=="target_layer")
            self.assertEqual([c["value"] for c in o["choices"]],[""]+list(map(str,range(1,31))))
            self.assertEqual(o["default"],"")
            self.assertEqual([o["choices"][i]["label"] for i in (1,10,11,13,20,21,30)],expected)
            self.assertEqual(normalize_options("RUN_REBIRTH_TRIAL",{"target_layer":"27"})["target_layer"],"27")
        with mock.patch("engine.core.lanyue_rebirth_policy.public_limits",return_value={"configured":False}):
            o=next(o for o in task_view("RUN_REBIRTH_TRIAL")["options"] if o["key"]=="target_layer")
            self.assertEqual([c["value"] for c in o["choices"]],[""]+list(map(str,range(1,31))))
            self.assertEqual(o["default"],"")
            self.assertEqual(o["choices"][13]["label"],expected[3])

    def test_window_reward_only_and_expiry(self):
        trial={"id":101,"status":"expired","end":"2027-01-03","source":"same"}
        reward={"id":101,"status":"open","end":"2027-01-10","source":"same"}
        states={"RUN_REBIRTH_TRIAL":trial,"RUN_REBIRTH_REWARD":reward}
        self.assertTrue(avail.rebirth_task_window(states)["reward_only"])
        reward["status"]="expired"
        self.assertEqual(avail.rebirth_task_window(states)["status"],"expired")
        reward.update(status="open",id=102)
        self.assertEqual(avail.rebirth_task_window(states)["status"],"expired")
    def test_already_reached_target_or_no_claimable_rewards_are_verified_skips(self):
        import contextlib,io
        from my_daily_execution import classify_task_output
        p=policy.from_tables(*fixture())
        class Flow:
            def request(self,*args):raise AssertionError('No game mutation permitted')
        for mode in ('run_only','claim_only'):
            with mock.patch.object(policy,'load_policy',return_value=p),mock.patch.object(avail,'rebirth_task_window',return_value={'status':'open','id':101}),mock.patch.object(avail,'require_open'),mock.patch.object(rt,'wallet',return_value={'ticket':0,'yuanbao':0}),mock.patch.object(teacher,'enter',side_effect=lambda *args:info(21)),contextlib.redirect_stdout(io.StringIO()) as out:
                result=runner.run(Flow(),info(21),0,mode=mode,max_layer=21)
            self.assertEqual(result['completed'],0)
            self.assertEqual(classify_task_output(out.getvalue(),0)['status'],'skipped')

    def test_target_and_completed_floors(self):
        p=policy.from_tables(*fixture())
        requests=[]
        for current,target,expected in [(13,13,13),(20,21,21),(20,30,30),(29,30,30),(30,30,30),(14,15,15)]:
            box={"info":info(current)}
            def request(route,args):
                requests.append(route)
                if route.endswith("openChallenge"):
                    return {"code":200,"dungeonId":1800100+box["info"]["rebirthTower"]["cur"]+1,"needReport":False,"isOnline":False}
                if route.endswith("endChallenge"):
                    layer=box["info"]["rebirthTower"]["cur"]+1
                    box["info"]=info(layer)
                    return {"code":200,"rebirthTower":{"cur":layer,"score":layer*10000,"actId":101}}
                raise AssertionError(route)
            requests.clear()
            with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":2000000}):
                result=rt.run(None,box["info"],lambda:copy.deepcopy(box["info"]),request,sleep=lambda n:None,log=lambda n:None,max_layer=target,policy=p)
            self.assertEqual(result["cur"],expected)
            self.assertEqual(len(requests),2*(expected-current))
            self.assertNotIn("scene.rebirthTowerHandler.vote",requests)
    def test_end_to_end_free_21_to_30_through_daily_adapter_no_votes(self):
        p=policy.from_tables(*fixture())
        box={"info":info(20),"requests":[]}
        class Flow:
            def request(self,route,args):
                box["requests"].append((route,copy.deepcopy(args)))
                layer=box["info"]["rebirthTower"]["cur"]+1
                if route.endswith("openChallenge"):
                    self_outer.assertEqual(set(args),{"rnd"})
                    return {"code":200,"dungeonId":1800100+layer,"needReport":0,"isOnline":0}
                if route.endswith("endChallenge"):
                    self_outer.assertEqual(args,{"bossHp":0})
                    box["info"]=info(layer)
                    return {"code":200,"rebirthTower":{"cur":layer,"actId":101,"score":layer*10000}}
                raise AssertionError("Unexpected or unsafe route: "+route)
        self_outer=self
        with mock.patch.object(policy,"load_policy",return_value=p),mock.patch.object(avail,"rebirth_task_window",return_value={"status":"open","id":101}),mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1720000}),mock.patch.object(teacher,"enter",side_effect=lambda *args:copy.deepcopy(box["info"])):
            original=copy.deepcopy(box["info"])
            out=runner.run(Flow(),original,0,mode="run_only",max_layer=30,sleep=lambda _:None)
            self.assertEqual(out["layer"],30)
            self.assertEqual(len(box["requests"]),20)
            runner.run(Flow(),copy.deepcopy(box["info"]),0,mode="run_only",max_layer=30,sleep=lambda _:None)
            self.assertEqual(len(box["requests"]),20)
        self.assertEqual([r for r,_ in box["requests"]],["scene.rebirthTowerHandler.openChallenge","scene.rebirthTowerHandler.endChallenge"]*10)

    def test_custom_wait_and_serialized_dungeon_id_reach_actual_runner(self):
        p=policy.from_tables(*fixture())
        box={"info":info(20)}
        requests=[]; waits=[]
        def request(route,args):
            requests.append(route)
            if route.endswith("openChallenge"):
                return {"code":200,"dungeonId":"1800121","needReport":False,"isOnline":False}
            if route.endswith("endChallenge"):
                box["info"]=info(21)
                return {"code":200,"rebirthTower":{"cur":21,"actId":101,"score":210000}}
            raise AssertionError(route)
        with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1720000}):
            result=rt.run(None,box["info"],lambda:copy.deepcopy(box["info"]),request,wait=0,sleep=waits.append,log=lambda _:None,max_layer=21,policy=p)
        self.assertEqual(result["cur"],21)
        self.assertEqual(waits,[0])
        self.assertEqual(requests,["scene.rebirthTowerHandler.openChallenge","scene.rebirthTowerHandler.endChallenge"])

    def test_changed_progress_must_match_server_selected_next_floor(self):
        p=policy.from_tables(*fixture())
        box={"info":info(20)}
        requests=[];waits=[]
        def request(route,args):
            requests.append(route)
            if route.endswith("openChallenge"):
                box["info"]=info(21)
                return {"code":200,"dungeonId":1800122,"needReport":False,"isOnline":False}
            if route.endswith("endChallenge"):
                box["info"]=info(22)
                return {"code":200,"rebirthTower":{"cur":22,"actId":101,"score":220000}}
            raise AssertionError(route)
        with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1720000}):
            result=rt.run(None,box["info"],lambda:copy.deepcopy(box["info"]),request,wait=73,sleep=waits.append,log=lambda _:None,max_layer=22,policy=p)
        self.assertEqual(result["cur"],22)
        self.assertEqual(waits,[73])
        self.assertEqual(requests,["scene.rebirthTowerHandler.openChallenge","scene.rebirthTowerHandler.endChallenge"])

    def test_protects_21_against_battle_report_online_unknown_or_wrong_stage(self):
        p=policy.from_tables(*fixture())
        base={"code":200,"dungeonId":1800121,"needReport":False,"isOnline":False}
        variants=[{"needReport":True},{"needReport":None},{"needReport":"0"},{"needReport":0.0},
                  {"isOnline":True},{"isOnline":"false"},{"dungeonId":1800122},{"code":500},
                  {"consume":[{"count":1}]}]
        for variant in variants+[{}]:
            opened=dict(base,**variant) if variant else {k:v for k,v in base.items() if k!="needReport"}
            requests=[]
            def request(route,args):
                requests.append(route)
                if route.endswith("openChallenge"):return opened
                raise AssertionError("Unexpected settlement or vote")
            with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1720000}):
                with self.subTest(opened=opened),self.assertRaises(RuntimeError):
                    rt.run(None,info(20),lambda:info(20),request,sleep=lambda _:None,log=lambda _:None,max_layer=21,policy=p)
            self.assertEqual(requests,["scene.rebirthTowerHandler.openChallenge"])

    def test_power_gate_and_period_mismatch_have_zero_writes(self):
        p=policy.from_tables(*fixture());calls=[]
        with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1719999}):
            self.assertEqual(rt.run(None,info(20),lambda:info(20),lambda *a:calls.append(a),sleep=lambda _:None,log=lambda _:None,max_layer=21,policy=p)["cur"],20)
            bad=info(20);bad["rebirthTower"]["actId"]=102
            with self.assertRaises(RuntimeError):
                rt.run(None,bad,lambda:bad,lambda *a:calls.append(a),sleep=lambda _:None,log=lambda _:None,max_layer=21,policy=p)
        self.assertEqual(calls,[])
        self.assertEqual(normalize_options("RUN_REBIRTH_TRIAL",{"target_layer":"30"})["target_layer"],"30")
        self.assertEqual(default_options("RUN_REBIRTH_TRIAL")["target_layer"],"")

    def test_no_duplicate_settlement_after_mismatched_confirmation(self):
        p=policy.from_tables(*fixture())
        for patch in ({"cur":20,"score":200000,"actId":101},{"cur":21,"score":210000,"actId":102},{"cur":21,"score":209999,"actId":101}):
            calls=[]
            def request(route,args):
                calls.append(route)
                if route.endswith("openChallenge"):return {"code":200,"dungeonId":1800121,"needReport":False,"isOnline":False}
                if route.endswith("endChallenge"):return {"code":200,"rebirthTower":patch}
                raise AssertionError("unexpected route")
            with mock.patch.object(avail,"require_open"),mock.patch.object(rt,"wallet",return_value={"ticket":0,"yuanbao":0}),mock.patch.object(rt,"combat_power",return_value={"index":0,"value":1720000}):
                with self.assertRaises(RuntimeError):
                    rt.run(None,info(20),lambda:info(20),request,sleep=lambda _:None,log=lambda _:None,max_layer=21,policy=p)
            self.assertEqual(calls,["scene.rebirthTowerHandler.openChallenge","scene.rebirthTowerHandler.endChallenge"])

    def test_query_allows_vote_eligibility_below_challenge_cap(self):
        from lanyue.query_engine import ReadOnlyQueryRunner
        obj=object.__new__(ReadOnlyQueryRunner)
        result=obj._normalize("rebirth_trial",{"cur":30,"total_score":300000,"actId":101,"official_max":30,
                    "challenge_max":30,"vote_floor":21,"reward_layers":[3,6,9,11,13,15,25],"reward":{"1800125":1}})
        self.assertEqual(result["rebirth"]["current"],30)
        self.assertEqual(result["rows"][-1]["detail"],"可领取")
        self.assertTrue(any("下期" in f["label"] and "不影响" in f["value"] for f in result["facts"]))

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
