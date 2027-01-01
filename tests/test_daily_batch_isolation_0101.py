"""Offline batch scope regression: no real account, no game server."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine'/'core'),str(ROOT)]
import my_daily_runner as runner
from my_daily_execution import TaskFlow,TaskLocalStop,BatchFatal,classify_task_output,run_tasks

WRITE='scene.questHandler.commitQuest'
PAID='scene.shopHandler.buyWithTicket'
class Fake:
    user_agent='fixture'
    def __init__(self, *, rid='slot0', fault=False, paid=False, wallet=False):
        self.rid=rid;self.fault=fault;self.paid=paid;self.wallet=wallet;self.calls=[];self.closed=False
    def request(self,route,params=None):
        self.calls.append(route)
        if route=='connector.entryHandler.entry':
            return {'code':200,'info':{'uid':'fixture','_id':self.rid}}
        if route=='connector.roleHandler.getUserInfo' and self.wallet:return {'code':200,'user':{'ticket':20,'yuanbao':30}}
        if route==WRITE:
            if self.fault:raise OSError('fixture lost write response')
            return {'code':200,'consume':[{'subType':'ticket'}] if self.paid else []}
        return {'code':200}
    def disconnect(self):self.closed=True

class BatchRecoveryTests(unittest.TestCase):
    def run_fixture(self, first_action, *, fault=False, paid=False, mismatch=False, wallet=False):
        flows=[]
        da=SimpleNamespace(UID='fixture',RECORD_INDEX=0)
        def login(*a,**k):
            raw=Fake(rid='other' if flows and mismatch else 'slot0',fault=fault and not flows,paid=paid and not flows,wallet=wallet)
            flows.append(raw);return raw,{}
        da.login=login
        def configure(mod,keys,tasks):mod.current=keys[0]
        def main():
            flow,_=da.login()
            if da.current=='RUN_VIP_GIFT':
                try:first_action(flow)
                except Exception:
                    # Legacy adapter wrappers may catch their exception.
                    try:flow.request(WRITE,{})
                    except Exception:pass
            else:
                flow.request(WRITE,{})
        da.main=main
        with tempfile.TemporaryDirectory() as td,patch('my_daily_policy.configure',side_effect=configure),patch('activity_availability.disabled_reason',return_value=''),patch.object(runner,'load_shops',return_value={}),redirect_stdout(io.StringIO()):
            report=runner.run_selected(da,['RUN_VIP_GIFT','RUN_DEVOTE'],[('first','RUN_VIP_GIFT',None,False),('second','RUN_DEVOTE',None,False)],report_dir=td)
        return report,flows
    def test_manual_stop_interrupts_current_task_and_blocks_later_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            flag=Path(temp)/"stop.request"
            def first(flow):
                flow.request(WRITE,{})
                flag.touch()
                try:
                    flow.request(WRITE,{})
                except Exception:
                    self.fail("A broad legacy handler must not swallow manual stop")
            with patch.dict("os.environ", LANYUE_STOP_FILE=str(flag)):
                report,flows=self.run_fixture(first,wallet=True)
        self.assertEqual(report["status"],"stopped")
        self.assertEqual(report["unexecuted"],["RUN_DEVOTE"])
        self.assertEqual([row["status"] for row in report["tasks"]],["stopped"])
        self.assertEqual([raw.calls.count(WRITE) for raw in flows],[1])
        self.assertTrue(all(x.closed for x in flows))

    def test_early_failure_survives_long_output_and_later_tasks_still_run(self):
        def first(flow):
            flow.request(WRITE,{})
            print('[测试] 结算回包未确认，停止不重发')
            for _ in range(100):print('normal diagnostic '+('x'*240))
        report,flows=self.run_fixture(first,wallet=True)
        self.assertEqual([row['status'] for row in report['tasks']],['failed','complete'])
        self.assertIn('结算回包未确认',report['tasks'][0]['message'])

    def test_preflight_guard_only_stops_current_task(self):
        report,flows=self.run_fixture(lambda flow:flow.deny('本项配置无效'))
        self.assertEqual([x['status'] for x in report['tasks']],['failed','complete'])
        self.assertEqual(report['unexecuted'],[])
        self.assertEqual([raw.calls.count(WRITE) for raw in flows],[0,1])
        self.assertTrue(all(x.closed for x in flows))
    def test_preflight_paid_request_never_sent_and_next_task_runs(self):
        report,flows=self.run_fixture(lambda flow:flow.request(PAID,{}))
        self.assertEqual(report['status'],'complete_with_failures')
        self.assertEqual([x['status'] for x in report['tasks']],['failed','complete'])
        self.assertTrue(all(PAID not in f.calls for f in flows))
    def test_uncertain_write_stops_batch_and_never_resubmits(self):
        report,flows=self.run_fixture(lambda flow:flow.request(WRITE,{}),fault=True)
        self.assertEqual(report['status'],'stopped')
        self.assertEqual(report['unexecuted'],['RUN_DEVOTE'])
        self.assertEqual(len(flows),1)
        self.assertEqual(flows[0].calls.count(WRITE),1)
    def test_actual_paid_reply_is_global(self):
        report,flows=self.run_fixture(lambda flow:flow.request(WRITE,{}),paid=True)
        self.assertEqual(report['status'],'stopped')
        self.assertEqual(report['unexecuted'],['RUN_DEVOTE'])
        self.assertEqual(flows[0].calls.count(WRITE),1)
    def test_reconnect_must_preserve_save_identity(self):
        report,flows=self.run_fixture(lambda flow:flow.deny('本项参数错误'),mismatch=True)
        self.assertEqual(report['status'],'stopped')
        self.assertEqual([x['status'] for x in report['tasks']],['failed','fatal'])
        self.assertEqual(sum(f.calls.count(WRITE) for f in flows),0)
    def test_confirmed_local_stop_does_not_repeat_current_task(self):
        def first(flow):
            flow.request(WRITE,{})
            flow.deny_task('已核对成交但本项后续目标不成立')
        report,flows=self.run_fixture(first)
        self.assertEqual([x['status'] for x in report['tasks']],['failed','complete'])
        self.assertEqual([raw.calls.count(WRITE) for raw in flows],[1,1])

class DispatchTests(unittest.TestCase):
    def test_manhuang_adapter_is_top_level_independent_of_halo(self):
        import ast
        tree=ast.parse((ROOT/'engine/core/daily_auto.py').read_text(encoding='utf-8-sig'))
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        branches={node.test.id:node for node in main.body if isinstance(node,ast.If) and isinstance(node.test,ast.Name)}
        self.assertIn('MANHUANG_ADAPTER',branches)
        self.assertIn('RUN_HALO',branches)
        self.assertIsNot(branches['MANHUANG_ADAPTER'],branches['RUN_HALO'])

class ClassificationTests(unittest.TestCase):
    def test_noop_unknown_not_reported_as_completed_or_skipped(self):
        for msg in ('','[活动] 状态缺失，跳过','[灵宠试炼] 无法确认免费次数，跳过','[塔] 配置无效，正常跳过'):
            self.assertEqual(classify_task_output(msg,0)['status'],'failed')
    def test_known_skip_preserves_reason(self):
        msg='[福禄寿] 今日免费已用完(2/2)，跳过'
        self.assertEqual(classify_task_output(msg,0),{'status':'skipped','message':msg})
        self.assertEqual(classify_task_output('领取未成功：任务已领取奖励',0)['status'],'skipped')
    def test_global_failure_is_attributed_to_cause(self):
        halted=[False]
        def run(key):
            halted[0]=True
            raise RuntimeError('unknown write')
        result=run_tasks(['RUN_VIP_GIFT','RUN_DEVOTE'],run,halted=lambda:halted[0],log=lambda _:None)
        self.assertEqual(result['tasks'][0]['status'],'fatal')
        self.assertEqual(result['unexecuted'],['RUN_DEVOTE'])
if __name__=='__main__':unittest.main()
