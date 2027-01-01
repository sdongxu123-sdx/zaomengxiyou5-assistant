"""Offline receipt and resource contract for the optional continue-collection mode."""
import copy
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from test_pet_collect_batch import FakeCollectFlow, pc, teacher_trial, ROUTE, WALLET


class RenewFlow(FakeCollectFlow):
    def __init__(self):
        super().__init__()
        self.server_info["vip"] = {"level":8}
        self.server_info["p1"] = {"equipments":{"pet":{"entityId":"fixture-pet-a"}}}
        self.server_info["p2"] = {"equipments":{"pet":[{"entityId":"fixture-pet-b"}]}}
        self.server_info["bag"]["pet"] = {"fixture-pet-c":{"id":170521203}}
        self.info = copy.deepcopy(self.server_info)
        self.renew_fault = None
        self.spirit=150

    def request(self, route, params):
        if route == WALLET:
            reply = super().request(route,params)
            reply["user"]["spirit"]=self.spirit
            return reply
        if route != pc.RENEW_ROUTE:
            return super().request(route,params)
        self.calls.append((route,copy.deepcopy(params)))
        if self.renew_fault=="transport":
            raise ConnectionError("fixture")
        pos = str(params["pos"])
        row = self.server_info["collectData"][pos]
        assert row["reward"] > 0 and params == {"pos":int(pos), "collectId":row["collectId"],
                                               "entityId":row["petEntityId"], "gear":row["gear"]}
        if self.renew_fault=="reject":
            return {"code":503}
        if self.renew_fault!="unchanged":
            row.update(reward=0, createTime=self.server_info["serverTime"],
                       finishTime=self.server_info["serverTime"]+3600000*(3,6,12)[row["gear"]])
        if self.renew_fault=="other":
            self.server_info["collectData"]["1"]["reward"] = 99
        if self.renew_fault=="wallet":
            self.ticket-=1
        if self.renew_fault=="spirit":
            self.spirit-=1
        if self.renew_fault=="bag":
            self.server_info["bag"]["item"]["999997"]["count"]-=1
        if self.renew_fault=="material":
            row["collectId"]=101003015
        if self.renew_fault=="consume":
            return {"code":200, "consume":[{"count":1,"subType":"spirit"}]}
        return {"code":200, "consume":[]}

    def actions(self):
        return [(r,p) for r,p in self.calls if r in (ROUTE,pc.RENEW_ROUTE)]


class ContinueCollectTests(unittest.TestCase):
    def run_fake(self, flow, mode="renew", position="all"):
        with patch.object(teacher_trial,"enter",lambda caller,slot:caller.enter(slot)), redirect_stdout(io.StringIO()):
            return pc.run_pet_collect(flow,flow.info,0,position,mode,sleep=lambda _:None)

    def test_two_stage_order_all_slots_valid_and_no_resources(self):
        f = RenewFlow()
        result = self.run_fake(f)
        self.assertEqual(result["renewed_slots"], ("0","1","2"))
        self.assertEqual(result["restart_requests"],3)
        self.assertEqual([r for r,p in f.actions()], [ROUTE]*3+[pc.RENEW_ROUTE]*3)
        self.assertEqual([p["pos"] for r,p in f.actions()], [0,1,2,0,1,2])
        self.assertEqual((f.ticket,f.yuanbao),(88,77))
        self.assertTrue(all(r["reward"]==0 for r in f.server_info["collectData"].values()))
        # Same options on the next run never overwrite the running jobs.
        before = len(f.actions())
        next_result = self.run_fake(f)
        self.assertEqual(next_result["restart_requests"],0)
        self.assertEqual(len(f.actions()),before)

    def test_old_default_and_single_already_claimed(self):
        f = RenewFlow()
        self.run_fake(f,mode="claim",position="1")
        self.assertEqual([r for r,p in f.actions()], [ROUTE])
        result = self.run_fake(f,position="1")
        self.assertEqual(result["claimed_slots"],())
        self.assertEqual(result["renewed_slots"],("0",))
        self.assertEqual([r for r,p in f.actions()],[ROUTE,pc.RENEW_ROUTE])
        self.assertTrue(all(f.server_info["collectData"][p]["reward"]==0 for p in ("1","2")))

    def test_skip_missing_busy_and_locked_gear(self):
        for variant in ("missing","busy","vip","empty"):
            with self.subTest(variant=variant):
                f = RenewFlow()
                f.server_info["collectData"]["2"]["reward"]=1
                if variant=="missing":
                    f.server_info["bag"]["pet"]={}
                elif variant=="busy":
                    f.server_info["collectData"]["0"]["petEntityId"]="fixture-pet-c"
                    f.server_info["collectData"]["0"]["finishTime"]=f.server_info["serverTime"]+1000
                elif variant=="vip":
                    f.server_info["vip"]["level"]=0
                else:
                    f.server_info["collectData"]["2"]=[]
                self.assertEqual(self.run_fake(f,position="3")["restart_requests"],0)
                self.assertEqual(f.actions(),[])

    def test_failure_halts_without_retry_or_other_renewals(self):
        for fault in ("transport","reject","unchanged","other","wallet","spirit","bag","material","consume"):
            with self.subTest(fault=fault):
                f = RenewFlow()
                f.renew_fault=fault
                with self.assertRaises(RuntimeError):
                    self.run_fake(f)
                self.assertEqual([r for r,p in f.actions()],[ROUTE]*3+[pc.RENEW_ROUTE])
                self.assertTrue(f.halted)

    def test_invalid_mode_never_reads_or_writes(self):
        f=RenewFlow()
        with self.assertRaises(ValueError):
            self.run_fake(f,mode="paid")
        self.assertEqual(f.calls,[])

if __name__=="__main__":
    unittest.main()
