"""Offline AST-loaded production stove runner; no account import."""
import ast
import copy
import io
import json
import sys
import unittest
from pathlib import Path
from contextlib import redirect_stdout
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine'/'core'),str(ROOT)]
from my_daily_execution import classify_task_output
from lanyue_reward_names import format_reward_rows

def stove_runner():
    path=ROOT/'engine'/'core'/'daily_auto.py'
    tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_stove')
    scope={'json':json,'RECORD_INDEX':0,'format_reward_rows':format_reward_rows}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),scope)
    return scope['run_stove']

ENTRY='connector.entryHandler.entry'
LOTTERY='scene.petHandler.petElfLottery'
WALLET='connector.roleHandler.getUserInfo'

class Flow:
    user_agent='fixture'
    def __init__(self,info,after=None):
        self.info=info
        self.after=after
        self.calls=[]
    def request(self,route,args):
        self.calls.append((route,copy.deepcopy(args)))
        if route==ENTRY:
            return {'code':200,'info':copy.deepcopy(self.after if any(r==LOTTERY for r,_ in self.calls) else self.info)}
        if route==WALLET:return {'code':200,'user':{'ticket':5}}
        if route==LOTTERY:return {'code':200,'consume':[]}
        raise AssertionError(route)
def info(count=1,vip=8):
    return {'vip':{'level':vip},'everyDaySetting':{'petElfLottery':{'1':count}}}

class StoveQuotaStatusTests(unittest.TestCase):
    def test_confirmed_exhaustion_and_nonvip_zero_quota_use_only_read(self):
        for state in (info(),info("1","8"),{'everyDaySetting':{}}):
            flow=Flow(state)
            out=io.StringIO()
            with redirect_stdout(out):
                stove_runner()(flow)
            self.assertEqual([r for r,_ in flow.calls],[ENTRY])
            self.assertEqual(classify_task_output(out.getvalue(),0)['status'],'skipped')

    def test_unrecorded_counter_keeps_existing_zero_semantics(self):
        for daily in ({},{'petElfLottery':{}}):
            flow=Flow({'vip':{'level':8},'everyDaySetting':daily},info())
            with redirect_stdout(io.StringIO()):
                stove_runner()(flow)
            self.assertEqual([r for r,_ in flow.calls],[ENTRY,WALLET,LOTTERY,ENTRY,WALLET])
            self.assertEqual(flow.calls[2][1],{'id':1})

    def test_invalid_counts_never_look_exhausted_and_never_write(self):
        bad=[info(True),info(1.9),info(None),info(-1),info("1.0"),info(""),
             info(1,True),info(1,8.9),info(1,None),{'vip':{'level':8},'everyDaySetting':{'petElfLottery':[]}},
             {'vip':{'level':8},'everyDaySetting':None}]
        for state in bad:
            flow=Flow(state)
            out=io.StringIO()
            with self.subTest(state=state),redirect_stdout(out),self.assertRaises(RuntimeError):
                stove_runner()(flow)
            self.assertEqual([r for r,_ in flow.calls],[ENTRY])
            self.assertNotIn('跳过',out.getvalue())

    def test_invalid_after_count_does_not_pass_success_verification(self):
        for after in (info(True),info(1.9),info(None),{'vip':{'level':8},'everyDaySetting':{}}):
            flow=Flow(info(0),after)
            out=io.StringIO()
            with self.subTest(after=after),redirect_stdout(out),self.assertRaises(RuntimeError):
                stove_runner()(flow)
            self.assertEqual(sum(r==LOTTERY for r,_ in flow.calls),1)
            self.assertNotIn('免费聚灵成功',out.getvalue())

if __name__=="__main__":unittest.main()
