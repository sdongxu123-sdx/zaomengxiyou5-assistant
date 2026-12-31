"""仙晶任务官方表、动态角色标题和免费领奖，零网络假流。"""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "engine" / "core"))
import lanyue_xianjing_runner as x
from lanyue.catalog import TASKS, public_catalog
from my_daily_catalog import PURE_TASKS, log_task_name

NOW=datetime(2027,1,1,tzinfo=timezone.utc)

class Fake:
    def __init__(self, char=2008, ready=(8440001,8440108,8440117,8540101), enable=1, p2=None):
        self.info={"uid":"fixture", "p1":{"charId":char}, "whiteDragon":{"enable":enable},
                   "everyDaySetting":{"resetTime":1798733379732},
                   "bag":{"item":{},"rune":{},"equip":{},"itemBagMax":80,"consumablesBagMax":80,"equipBagMax":80}}
        if p2 is not None:self.info["p2"]={"charId":p2}
        self.policy=x._policy(self.info,NOW)
        self.quests=[{"id":qid,"taskClass":85 if str(qid).startswith("85") else 84,"status":2} for qid in ready]
        self.wallet={"ticket":42,"yuanbao":13}
        self.writes=[];self.halted=False;self.fault=None
    def enter(self,index):return copy.deepcopy(self.info)
    def deny(self,message):self.halted=True;raise RuntimeError(message)
    def request(self,route,params):
        if route=="connector.roleHandler.getUserInfo":return {"code":200,"user":dict(self.wallet)}
        if route=="scene.questHandler.getQuestList":return {"code":200,"quest":copy.deepcopy(self.quests)}
        if route!="scene.questHandler.commitQuest":raise AssertionError("forbidden route: "+route)
        qid=params["qId"];self.writes.append(qid)
        task=self.policy["tasks"][qid]
        row=next(q for q in self.quests if q["id"]==qid)
        row["status"]=3 if self.fault!="state" else 2
        give=[]
        for pid,count in task["items"].items():
            item=self.info["bag"]["item"].setdefault(pid,{"id":pid,"count":0,"isConsume":task["classes"][pid]})
            item["count"]+=count if self.fault!="item" else 0
            give.append({"type":"item","subType":pid,"count":count})
        for pid,count in task["equips"].items():
            for _ in range(count):self.info["bag"]["equip"][f"gear-{len(self.info['bag']['equip'])}"]={"id":pid}
            give.append({"type":"equipment","subType":pid,"count":count})
        if self.fault=="wallet":self.wallet["ticket"]-=1
        if self.fault=="give":give[0]["count"]+=1
        return {"code":200,"give":give,"consume":[{"type":"coin","subType":"ticket","count":1}] if self.fault=="consume" else []}


def run(f):
    out=StringIO()
    with patch("teacher_trial.enter",lambda flow,slot:flow.enter(slot)),redirect_stdout(out):
        result=x.run(f,f.info,0,sleep=lambda _:None,now=NOW)
    return result,out.getvalue()


class XianjingTests(unittest.TestCase):
    def test_official_roles_and_catalog(self):
        names=("斗战胜佛","旃檀功德佛","瞬影天龙","显圣真君","净坛使者","金身罗汉","八部天龙","九尾圣狐")
        for i,title in enumerate(names,2001):
            self.assertEqual(x.title_for_role_id(i),title)
            p=x._policy({"p1":{"charId":i}},NOW)
            self.assertEqual(len(p["tasks"]),44)
            self.assertEqual(sum(t["daily"] for t in p["tasks"].values()),8)
        self.assertEqual(x.title_for_role_id(2098),"九尾圣狐")
        self.assertEqual(x.activity_title({"p1":{"charId":2008},"p2":{"charId":2007}}),"仙晶任务")
        self.assertEqual(x.activity_title({}),"仙晶任务")
        self.assertIn(x.KEY,TASKS)
        self.assertIn(x.KEY,[r[0] for r in PURE_TASKS])
        self.assertEqual(log_task_name(x.KEY),"仙晶任务")
        self.assertFalse(TASKS[x.KEY]["paid"])
    def test_daily_material_multi_item_and_role_equipment_claimed_but_premium_held(self):
        f=Fake();result,out=run(f)
        self.assertEqual(set(result["claimed"]),{8440001,8440108,8440117})
        self.assertEqual(set(f.writes),{8440001,8440108,8440117})
        self.assertIn("九尾圣狐·九尾任务",out)
        self.assertIn("九尾圣狐·九尾奖励",out)
        self.assertIn("九尾摄魂铃×1",out)
        self.assertIn("至尊或特殊奖励未确认解锁",out)
        self.assertEqual(f.wallet,{"ticket":42,"yuanbao":13})
        result,_=run(f)
        self.assertEqual(result["count"],0)
        self.assertEqual(len(f.writes),3)
    def test_inactive_unknown_mixed_and_no_space(self):
        for f in (Fake(enable=0),Fake(char=9999)):
            self.assertEqual(run(f)[0]["count"],0);self.assertEqual(f.writes,[])
        f=Fake(p2=2007); result,out=run(f)
        self.assertEqual(set(result["claimed"]),{8440001,8440108});self.assertNotIn(8440117,f.writes)
        self.assertIn("仙晶任务",out)
        f=Fake(ready=(8440117,));f.info["bag"].pop("equipBagMax")
        self.assertEqual(run(f)[0]["kept"],(8440117,));self.assertEqual(f.writes,[])
    def test_unknown_mutation_and_cost_halt_no_retry(self):
        for fault in ("state","item","wallet","give","consume"):
            f=Fake();f.fault=fault
            with self.assertRaises(RuntimeError):run(f)
            self.assertTrue(f.halted);self.assertEqual(f.writes,[8440001])
