"""Recovery after an isolated task stops: no live network or account."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import redirect_stdout
import io,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine/core'),str(ROOT)]
import my_daily_runner as runner
from my_daily_execution import TaskFlow,BatchFatal,TaskRecoveryStop
WRITE='scene.questHandler.commitQuest'
ENTRY='connector.entryHandler.entry'
WALLET='connector.roleHandler.getUserInfo'
class Fake:
    user_agent='fixture'
    def __init__(self,rid,values,mode):
        self.rid=rid;self.values=values;self.mode=mode;self.calls=[];self.closed=False
    def request(self,route,params=None):
        self.calls.append(route)
        if route==ENTRY:return {'code':200,'info':{'uid':'fixture','_id':self.rid}}
        if route==WALLET:
            return {'code':200,'user':dict(zip(('ticket','yuanbao'),self.values))} if self.values is not None else {'code':200}
        if route==WRITE:
            if self.mode=='timeout':raise TimeoutError('fixture lost reply')
            if self.mode=='malformed':return None
            return {'code':200,'consume':[{'subType':'ticket','count':1}] if self.mode=='paid' else []}
        raise AssertionError(route)
    def disconnect(self):self.closed=True
class RecoveryTests(unittest.TestCase):
    def fixture(self,mode='adapter',after=(20,30),rid='slot0',checkpoint=(20,30)):
        flows=[]; da=SimpleNamespace(UID='fixture',RECORD_INDEX=0)
        def login(*args,**kwargs):
            first=not flows
            raw=Fake('slot0' if first else rid,checkpoint if first else after,mode if first else '')
            flows.append(raw);return raw,{}
        da.login=login
        def config(mod,keys,tasks):mod.current=keys[0]
        def main():
            guard,_=da.login()
            if da.current=='RUN_VIP_GIFT':
                try:
                    guard.request(WRITE,{})
                    if mode=='adapter':guard.deny('许愿池领奖回包未确认成功')
                    elif mode=='error':raise RuntimeError('本项解析异常')
                    elif mode=='logged':print('[测试] 执行失败：本项回包未确认，未重发')
                except Exception:
                    if mode=='error':raise
                    try:guard.request(WRITE,{})
                    except Exception:pass  # adapter attempts follow-up but guard blocks it
            else:guard.request(WRITE,{})
        da.main=main
        out=io.StringIO()
        with tempfile.TemporaryDirectory() as td,patch('my_daily_policy.configure',side_effect=config),patch('activity_availability.disabled_reason',return_value=''),patch.object(runner,'load_shops',return_value={}),redirect_stdout(out):
            report=runner.run_selected(da,['RUN_VIP_GIFT','RUN_DEVOTE'],[('first','RUN_VIP_GIFT',None,False),('second','RUN_DEVOTE',None,False)],report_dir=td)
        return report,flows,out.getvalue()
    def test_generic_adapter_refusal_and_transport_loss_have_no_replay(self):
        for mode in ('adapter','timeout','malformed','error','logged'):
            with self.subTest(mode=mode):
                report,flows,log=self.fixture(mode)
                self.assertEqual([x['status'] for x in report['tasks']],['failed','complete'])
                self.assertEqual(report['unexecuted'],[])
                self.assertEqual([raw.calls.count(WRITE) for raw in flows],[1,1])
                self.assertTrue(all(f.closed for f in flows))
                self.assertIn('余额',report['tasks'][0]['message'])
    def test_paid_response_never_recovers(self):
        report,flows,_=self.fixture('paid')
        self.assertEqual(report['status'],'stopped');self.assertEqual(len(flows),1)
        self.assertEqual(flows[0].calls.count(WRITE),1)
    def test_failed_recovery_blocks_next_changes(self):
        for opt in ({'after':(19,30)},{'after':None},{'rid':'other'},{'checkpoint':None}):
            with self.subTest(opt=opt):
                report,flows,_=self.fixture(**opt)
                self.assertEqual(report['status'],'stopped');self.assertEqual(sum(x.calls.count(WRITE) for x in flows),1)
                self.assertEqual(report['unexecuted'],['RUN_DEVOTE'])
    def test_global_paid_wallet_decrement_detected_even_no_consume_metadata(self):
        raw=Fake('slot0',(20,30),'');flow=TaskFlow(raw,{},'fixture',recovery_enabled=True)
        flow.request(ENTRY,{});flow.checkpoint();flow.request(WRITE,{})
        raw.values=(19,30)
        with self.assertRaises(BatchFatal):flow.request(WALLET,{})
        self.assertTrue(flow.batch_halted)
