"""Inventory-related task failures must be actionable without stopping a batch."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine/core"))
from my_daily_execution import classify_task_output, is_expected_skip, run_tasks, TaskFlow, TaskLocalStop, BatchFatal

class InventoryClassificationTest(unittest.TestCase):
    def test_clear_inventory_actions_are_not_quota_skips(self):
        for line in ("[精英副本] 背包空间不足，未进行翻牌", "[灵宠采集] 2档背包空间不足，保留奖励", "[联盟仓库] 仓库已满，跳过"):
            self.assertFalse(is_expected_skip(line))
            self.assertEqual(classify_task_output(line,0)["status"],"failed")
            self.assertEqual(classify_task_output(line,1)["status"],"failed")
    def test_continue_after_known_inventory_failure(self):
        seen=[]
        def run(key):
            seen.append(key)
            return classify_task_output("[精英] 背包容量不足，停止本项" if key=="first" else "[灵宠] 今日次数已用完",0)
        result=run_tasks(["first","second"],run,log=lambda *_:None)
        self.assertEqual(seen,["first","second"])
        self.assertEqual([r["status"] for r in result["tasks"]],["failed","skipped"])
        self.assertFalse(result["unexecuted"])

    def test_general_first_rejection_is_local_but_unknown_is_not(self):
        class Fake:
            calls=0
            def __init__(self,reply): self.reply=reply
            def request(self,*args): self.calls+=1;return self.reply
        cases=([{'code':400,'error':'背包空间不足'},'failed'],[{'code':403,'error':'daily_limit'},'skipped'])
        for reply,status in cases:
            raw=Fake(reply);flow=TaskFlow(raw,{},'fixture')
            with self.assertRaises(TaskLocalStop):flow.request('scene.copyHandler.turnCard',{})
            self.assertFalse(flow.batch_halted);self.assertEqual(flow.local_status,status)
            with self.assertRaises(TaskLocalStop):flow.request('scene.copyHandler.turnCard',{})
            self.assertEqual(raw.calls,1)
        raw=Fake({'code':500,'error':'背包空间不足'});flow=TaskFlow(raw,{},'fixture')
        flow.request('scene.copyHandler.turnCard',{})
        with self.assertRaises(BatchFatal):flow.deny('结果未确认')
        self.assertTrue(flow.batch_halted)
        raw=Fake({'code':400,'error':'背包空间不足','consume':[{'subType':'ticket','count':1}]});flow=TaskFlow(raw,{},'fixture')
        with self.assertRaises(BatchFatal):flow.request('scene.copyHandler.turnCard',{})
        self.assertTrue(flow.batch_halted)
    def test_partial_mutation_does_not_get_generic_local_override(self):
        class Fake:
            calls=0
            def request(self,*args):
                self.calls+=1
                return {'code':200} if self.calls==1 else {'code':400,'error':'背包空间不足'}
        flow=TaskFlow(Fake(),{},'fixture')
        flow.request('scene.copyHandler.finishSingleCopy',{});flow.request('scene.copyHandler.turnCard',{})
        with self.assertRaises(BatchFatal):flow.deny('部分结算尚未核对')
        self.assertTrue(flow.batch_halted)
