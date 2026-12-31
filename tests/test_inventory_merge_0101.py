"""Offline whole-bag merge and confirmed subset tests; no account or network."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"engine"/"core"),str(ROOT)]
import bag_warehouse as bag
from lanyue.original import run, matching, Notice
from contextlib import ExitStack

MAT="101002002"
POTION="101012001"
LOCKED="101002003"
CFG={MAT:{"id":int(MAT),"type":"item","name":"材料","isConsume":0},
     POTION:{"id":int(POTION),"type":"item","name":"药品","isConsume":1},
     LOCKED:{"id":int(LOCKED),"type":"item","name":"锁定材料","isConsume":0}}
SCOPE="fixture:0"
USER={"ticket":7,"yuanbao":5}
def fixture(locked=False):
    row=lambda n:{"count":n}
    info={"uid":"fixture","rid":"slot0","spirit":9,"bag":{
          "item":{MAT:row(3),POTION:row(4)},
          "warehouseItem":{MAT:row(7),POTION:row(8)},
          "superWareHouseItem":{MAT:row(11)}}}
    if locked:
        info["bag"]["item"][LOCKED]={"count":2,"lock":1}
        info["bag"]["warehouseItem"][LOCKED]={"count":3}
    return info

class FakeFlow:
    def __init__(self,info,mode="ok"):
        self.info=copy.deepcopy(info);self.mode=mode;self.writes=[]
    def request(self,route,args):
        if route=="connector.roleHandler.getUserInfo":return {"code":200,"user":copy.deepcopy(USER)}
        self.writes.append((route,copy.deepcopy(args)))
        if self.mode=="password":return {"code":502}
        if route==bag.SYNC_ROUTE:
            source,target=("item","warehouseItem") if args["operateType"]==1 else ("warehouseItem","item")
            a,b=self.info["bag"][source],self.info["bag"][target]
            moved=[]
            for pid in set(a)&set(b):
                n=a.pop(pid)["count"];b[pid]["count"]+=n;moved.append({"id":pid,"count":n})
            if self.mode=="lost":raise OSError("fixture result missing")
            if self.mode=="wrong_moved":moved=[]
            return {"code":200,"moved":moved,"operateType":args["operateType"]}
        source,target=("item","warehouseItem") if route==bag.ROUTES["bag","warehouse"] else ("warehouseItem","item")
        pid=str(args["itemId"]);a,b=self.info["bag"][source],self.info["bag"][target]
        n=a.pop(pid)["count"];assert n==args["count"];b[pid]["count"]+=n
        return {"code":200}
    def disconnect(self):pass

class MergeTests(unittest.TestCase):
    def execute(self,direction,kind="全部",locked=False,mode="ok",stale=False):
        info=fixture(locked);flow=FakeFlow(info,mode)
        self.last_flow=flow
        src,dst=("bag","warehouse") if direction=="toStore" else ("warehouse","bag")
        with ExitStack() as st:
            st.enter_context(patch.object(bag,"props",return_value=CFG))
            st.enter_context(patch.object(bag,"rune_entries",return_value=[]))
            st.enter_context(patch("lanyue_game_status.profile",return_value=({"uid":"fixture"},0,SCOPE)))
            st.enter_context(patch("teacher_trial.connect",return_value=(flow,copy.deepcopy(flow.info))))
            st.enter_context(patch("teacher_trial.enter",side_effect=lambda flow,slot:copy.deepcopy(flow.info)))
            st.enter_context(patch("lanyue.original.emit"))
            rows=bag.state(info,USER)["rows"]
            # Exactly the same detached snapshot shape that the browser receives.
            snapshot={"rows":[{k:r.get(k) for k in ("id","name","location","count","price","kind","sellable","locked","bound","extracted")} for r in rows]}
            items=matching(snapshot["rows"],src,dst,kind)
            if stale:items[0][1]+=1
            result=run({"scope":SCOPE,"page":"bag","cmd":direction,"snapshot":snapshot,
                        "params":{"items":items,"kind":kind},"pin":"fixture-pin"})
        return result,flow
    def test_full_merge_both_directions_one_request_and_all_counts(self):
        for cmd,typ in (("toStore",1),("toBag",2)):
            result,flow=self.execute(cmd)
            self.assertTrue(result["ready"])
            self.assertEqual(flow.writes,[(bag.SYNC_ROUTE,{"operateType":typ,"password":"fixture-pin"})])
            self.assertEqual(flow.info["bag"]["superWareHouseItem"][MAT]["count"],11)
            self.assertEqual(bag.quantity(flow.info,"warehouse" if typ==1 else "bag",MAT),10)
            self.assertEqual(bag.quantity(flow.info,"warehouse" if typ==1 else "bag",POTION),12)
    def test_selected_material_or_locked_item_not_affected_by_official_all(self):
        result,flow=self.execute("toStore",kind="材料")
        self.assertTrue(result["ready"])
        self.assertEqual(len(flow.writes),1)
        self.assertEqual(flow.writes[0][0],bag.ROUTES["bag","warehouse"])
        self.assertEqual(bag.quantity(flow.info,"bag",POTION),4)
        result,flow=self.execute("toBag",locked=True)
        self.assertTrue(result["ready"])
        self.assertEqual(len(flow.writes),2)
        self.assertTrue(all(route!=bag.SYNC_ROUTE for route,_ in flow.writes))
        self.assertEqual(bag.quantity(flow.info,"warehouse",LOCKED),3)
    def test_stale_and_failed_requests_do_not_retry(self):
        with self.assertRaisesRegex(Notice,"清单已变"):
            self.execute("toStore",stale=True)
        self.assertEqual(self.last_flow.writes,[])
        for mode in ("lost","wrong_moved","password"):
            with self.assertRaises(Notice):self.execute("toStore",mode=mode)
            self.assertEqual(len(self.last_flow.writes),1)

if __name__=="__main__":unittest.main()
