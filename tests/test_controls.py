import unittest
from unittest.mock import patch
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from test_time_energy_batch import FakeTimeFlow, teacher_trial, te
from lanyue.stock_policy import preview, reconcile
from lanyue.boat_notes import with_notes, store_notes
import boat_batch as batch


class Material(unittest.TestCase):
    def setUp(self):
        a = dict(item="A", stable=True, kind="普通材料", locked=False, bound=False,
                 both_directions=True, place="bag", count=1, limit=5)
        self.s = dict(scope="A", complete=True, wallet={"coin":5},
                      slots=dict(bag=dict(used=2,max=2),warehouse=dict(used=1,max=1)),
                      stacks=dict(a=a,b=dict(a,place="warehouse",count=4),c=dict(a,item="C")))

    def test_both_directions(self):
        for x,y in [("a","b"),("b","a")]:
            after = preview(self.s,x,y)
            self.assertTrue(reconcile(self.s,after,x,y))
            self.assertEqual(after["slots"]["bag"]["used"],1 if x=="a" else 2)
        self.assertEqual(self.s["stacks"]["a"]["count"],1)

    def test_required(self):
        for key in self.s["stacks"]["a"]:
            state=deepcopy(self.s)
            del state["stacks"]["a"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                preview(state,"a","b")

    def test_forbidden(self):
        for field,value in [("locked",True),("bound",True),("count",5),("count",False),
                            ("both_directions",False),("stable",False),("item","B"),("kind","灵符")]:
            state=deepcopy(self.s)
            state["stacks"]["b"][field]=value
            with self.assertRaises(ValueError): preview(state,"a","b")
        for n in (0,2,True):
            with self.assertRaises(ValueError): preview(self.s,"a","b",n)

    def test_drift(self):
        for path in [("wallet","coin"),("slots","bag","used"),("stacks","c","count"),
                     ("stacks","b","count"),("slots","warehouse","max")]:
            after=preview(self.s,"a","b")
            obj=after
            for k in path[:-1]: obj=obj[k]
            obj[path[-1]]=2
            with self.assertRaises(ValueError): reconcile(self.s,after,"a","b")


class Batch(unittest.TestCase):
    def setUp(self):
        self.f=FakeTimeFlow(energy=11,dungeon={"100011":{"dailyCount":2}},
            everyDaySetting={"landformChallengeCnt":1},demonTower={"count":4},
            dungeonTreasure={"1400200":{"remainCnt":1},"1400600":{"remainCnt":2}})
        p=te._policy_default()
        items=[]
        counts={}
        for r in p["rows"]:
            n=te._target(None,self.f.info,r)["today_used"]
            items.append(dict(name=r["name"],cost=r["cost"],week_max=r["weekly_max"],week_used=0,today=n,cap=n))
            counts[r["name"]]=n
        with TemporaryDirectory() as d:
            b=with_notes(Path(d),"A",dict(energy=11,items=items))
            store_notes(Path(d),b,dict(snapshot=b["snapshot"],budget=11,counts=counts))
            self.b=with_notes(Path(d),"A",b)
        mock=patch.object(teacher_trial,"enter",lambda f,i:f.enter(i))
        mock.start()
        self.addCleanup(mock.stop)

    def execute(self,confirm=lambda *args:True):
        return batch.run(self.f,self.f.info,0,self.b,current_scope=lambda:("A",0),confirm=confirm,sleep=None)

    def test_saved_order_and_exact_balance(self):
        self.assertEqual(self.execute(),dict(confirmed=5,spent=11,remaining=0))
        self.assertEqual([w[1]["energyId"] for w in self.f.writes()],[3,3,4,6,10])

    def test_no_consent(self):
        for cb in [None,lambda *args:False,lambda *args:1]:
            with self.assertRaises(PermissionError): self.execute(cb)
        self.assertFalse(self.f.calls)

    def test_preflight(self):
        for change in [dict(energy=10),dict(everyDaySetting={}),dict(demonTower={}),
                       dict(dungeon={"100011":{"dailyCount":-1}}),
                       dict(everyWeekSetting={"timeEnergy":{"3":9}})]:
            with patch.dict(self.f.info,change),self.assertRaises((ValueError,RuntimeError)): self.execute()
        self.b["saved"]["budget"]=10
        with self.assertRaises(ValueError): self.execute()
        self.assertFalse(self.f.writes())

    def test_fail_stop(self):
        for fault in ["wrong_consume","missing_consume","paid_consume","used_twice","other_week",
                      "wallet_bump","target_unchanged","unexpected_give","transport","energy_wrong"]:
            with self.subTest(fault=fault):
                old=self.f
                self.f=deepcopy(old)
                self.f.fault=fault
                with self.assertRaises((RuntimeError,ValueError)): self.execute()
                self.assertEqual(len(self.f.writes()),1)
                self.f=old

    def test_other_daily_drift(self):
        enter=self.f.enter
        def fresh(i):
            d=enter(i)
            if self.f.writes(): d["demonTower"]["count"]=5
            return d
        self.f.enter=fresh
        with self.assertRaises(RuntimeError): self.execute()
        self.assertEqual(len(self.f.writes()),1)

    def test_refresh_failed(self):
        self.f.refresh_fail=True
        with self.assertRaises(RuntimeError): self.execute()
        self.assertFalse(self.f.writes())
