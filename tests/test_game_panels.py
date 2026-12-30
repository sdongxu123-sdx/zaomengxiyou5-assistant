"""Offline: public views and single-action guards; never connects to a real service."""
import sys
import unittest
import time
import threading
import json
import tempfile
import shutil
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace
from lanyue import game_panels as gp
from lanyue.service import Workbench, ValidationError,ConflictError
from lanyue.engine import LegacyEngine
from lanyue.query_engine import ReadOnlyQueryRunner, ReadOnlyQueryError
from lanyue.storage import Storage

ROOT=Path(__file__).resolve().parents[1]
CORE=ROOT/'engine'/'core'
with patch.object(sys,'path',[str(CORE)]+sys.path):
    import lanyue_game_status as status
    import lanyue_game_choice as choice
    import pet_worldcup as wc

SCOPE='a'*16+':0'


def fake_river():
    return {'p1':{'level':50,'fightPower':3000},'tongtianRiver':{'goodId':4,'goodType':1},
            'everyDaySetting':{'tongtianHireApply':0,'tongtianRiverEscortNum':2}}


def lineup(current=3,guess=None):
    config={'code':200,'data':{'id':202,'area':0,'group':current},'petWorldCupData':{'guess':guess or {}}}
    reply={'code':200,'area':2,'group':current,'data':[{}, {}, {},
           {'users':[{'rid':'hidden-a','data':{'name':'private-nick','pets':[{'fightPower':8500}]}},
                     {'rid':'hidden-b','data':{}}]}]}
    return config,reply


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.reader=ReadOnlyQueryRunner(None)

    def norm(self,key,data):
        return self.reader._normalize(key,dict(scope=SCOPE,data=data))

    def test_boss_data_and_recommendation(self):
        obj=dict(panel=550000,power=10000,level=60,count=3,coins=None)
        result=self.norm('boss_status',obj)
        self.assertEqual(len(result['rows']),29)
        self.assertEqual(sum('推荐' in i['detail'] for i in result['rows']),1)
        self.assertIn('木之祖巫',result['summary'])
        obj['panel']=None
        self.assertIn('未作推荐',self.norm('boss_status',obj)['summary'])

    def test_missing_is_not_zero_and_river_off_hours(self):
        obj=status.river(fake_river())
        with patch.object(gp,'river_open',return_value=False):
            result=self.norm('river_status',obj)
            self.assertFalse(result['choices'])
            self.assertIn('未核实',result['rows'][1]['detail'])
            self.assertIn('剩余 1/3',result['rows'][0]['detail'])
        with patch.object(gp,'river_open',return_value=True):
            self.assertEqual(len(self.norm('river_status',obj)['choices']),1)
            obj['hired']=1
            self.assertFalse(self.norm('river_status',obj)['choices'])

    def test_only_normal_lineup_calls(self):
        flow=Mock()
        flow.request.side_effect=lineup()
        data,_=status.cup(flow,3)
        self.assertEqual([a.args[0].split('.')[-1] for a in flow.request.call_args_list],
                         ['getWorldCupConfig','getPetWorldCupAreaData'])
        self.assertEqual(flow.request.call_args_list[-1].args[1],{'area':2})
        out=self.norm('cup_status',data)
        self.assertNotIn('hidden-a',json.dumps(out))
        self.assertNotIn('private-nick',json.dumps(out))
        self.assertEqual(len(out['choices']),2)
        self.assertIn('阵容未公开',out['rows'][0]['detail'])

    def test_history_and_previous_guess_never_offer_submit(self):
        for args in [(4,None),(3,{'0_3':'hidden-a'})]:
            flow=Mock()
            flow.request.side_effect=lineup(*args)
            obj,_=status.cup(flow,3)
            result=self.norm('cup_status',obj)
            self.assertEqual(len(result['rows']),1)
            self.assertFalse(result['choices'])

    def test_bad_fields_and_region(self):
        for area in (-1,17,True,'0'):
            with self.assertRaises(ValueError):status.cup(None,area)
        with self.assertRaises(ReadOnlyQueryError):
            self.norm('river_status',dict(status.river(fake_river()),escort=True))
        with self.assertRaises(ReadOnlyQueryError):
            self.norm('cup_status',{'pairs':[]})
        flow=Mock()
        flow.request.side_effect=lineup()
        with self.assertRaises(ValueError):status.cup(flow,4)

    def test_river_only_one_request_and_reply_required(self):
        with patch.object(choice,'weekend',return_value=True):
            for reply,expected in [({'code':200},'unknown'),({'code':200,'everyDaySetting':{'tongtianHireApply':1}},'done')]:
                flow=Mock()
                flow.request.return_value=reply
                self.assertEqual(choice.execute(flow,fake_river(),dict(kind='river_status'),Mock()),expected)
                flow.request.assert_called_once_with('scene.tongtianHandler.hireApply',{})
            info=fake_river()
            info['everyDaySetting']['tongtianHireApply']=1
            f=Mock()
            self.assertEqual(choice.execute(f,info,dict(kind='river_status'),Mock()),'changed')
            f.request.assert_not_called()

    def test_changed_pair_prevents_submission(self):
        flow=Mock()
        flow.request.side_effect=lineup()
        with patch.object(wc,'submit_guess') as submit:
            job=dict(kind='cup_status',side=1,area=3,token='a'*64)
            self.assertEqual(choice.execute(flow,{},job,Mock()),'changed')
            submit.assert_not_called()

    def test_one_guess_and_verification(self):
        flow=Mock()
        config,reply=lineup()
        flow.request.side_effect=[config,reply,config,reply,config,reply,dict(code=200,guess={'0_3':'hidden-b'})]
        public,_=status.cup(flow,3)
        job=dict(kind='cup_status',side=1,area=3,token=public['pairs'][0]['token'])
        self.assertEqual(choice.execute(flow,{},job,Mock()),'done')
        self.assertEqual(sum(a.args[0].endswith('guessChampion') for a in flow.request.call_args_list),1)

    def test_subprocess_query_with_offline_account(self):
        with tempfile.TemporaryDirectory() as path:
            folder=Path(path)
            shutil.copy2(CORE/'lanyue_game_status.py',folder)
            (folder/'teacher_trial.py').write_text('class Flow:\n def disconnect(self):pass\ndef connect(account,slot):return Flow(),'+repr(fake_river()),'utf8')
            (folder/'account.local.json').write_text(json.dumps({'uid':'sample','record_index':0}),'utf8')
            engine=LegacyEngine(folder,app_dir=folder,deps_dir=ROOT/'.deps',python_exe=sys.executable)
            runner=ReadOnlyQueryRunner(engine)
            out=runner.run('river_status','fixture',threading.Event())
            self.assertEqual(len(out['rows']),3)
            self.assertNotIn('sample',str(out))

    def test_unknown_response_is_never_retried(self):
        engine=SimpleNamespace(app_dir=CORE,python_exe=sys.executable,deps_dir=ROOT/'.deps')
        with patch.object(gp.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout=b'')) as run:
            self.assertEqual(gp.send_once(engine,{}),'unknown')
            run.assert_called_once()


class ChoiceGuards(unittest.TestCase):
    def setUp(self):
        b=Workbench.__new__(Workbench)
        b._lock=threading.RLock()
        b.real_only=True
        b._account_idle_locked=Mock()
        b.login_center=SimpleNamespace(busy=False)
        b.accounts=Mock()
        b.accounts.active_scope.return_value=SCOPE
        b.storage=Mock()
        b.storage.current_scope.return_value=SCOPE
        b.storage.snapshot.return_value={'actions':[]}
        b._game_options=([dict(type='guess',label='fixture',side=0,token='a'*64,area=1)],time.monotonic()+60)
        b._query_state=dict(id='cup_status',scope=SCOPE,request_id='test',status='done')
        b.engine=Mock()
        b.bootstrap=Mock()
        self.b=b
        self.job=dict(scope=SCOPE,request_id='test',index=0,confirmed=True,ack=False)

    def test_bad_confirm_scope_expiry_or_extra_keys(self):
        with patch.object(gp,'send_once') as send:
            for patch_body in (dict(confirmed=False),dict(request_id='old'),dict(scope=SCOPE+'1'),
                               dict(index=True),dict(index=-1),dict(side=1)):
                with self.assertRaises((ConflictError,ValidationError)):
                    self.b.game_choice(dict(self.job,**patch_body))
            self.b._game_options=(self.b._game_options[0],0)
            with self.assertRaises(ConflictError):self.b.game_choice(self.job)
            send.assert_not_called()

    def test_ambiguous_is_not_replayed(self):
        with patch.object(gp,'send_once',side_effect=TimeoutError()) as send:
            self.b.game_choice(self.job)
            self.assertEqual(self.b._action_state['status'],'unknown')
            self.assertIsNone(self.b._action_ctx)
            with self.assertRaises(ConflictError):self.b.game_choice(self.job)
            send.assert_called_once()
            old=Storage._clean_actions([dict(self.b._action_state,status='running')])[0]
            self.assertEqual(old['status'],'unknown')
            self.assertIn('竞猜',old['message'])

