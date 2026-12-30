import copy, io, unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from lanyue import catalog
from lanyue.engine import LegacyEngine
from lanyue.storage import RETIRED
from test_mirror_boss_task import FakeMirrorFlow, POLICY, CREATE, FINISH, mirror
from test_plan_scopes import WorkbenchScopeTests
class EventCounts(unittest.TestCase):
    def test_all_dual_events_count_option_and_engine(self):
        caps=catalog._event_limits()
        for key in catalog.BOSS_KEYS:
            with self.subTest(key=key):
                option=next(o for o in catalog.task_view(key)['options'] if o['key']=='rounds')
                self.assertEqual(option['max'],caps.get(key,{}).get('free',1))
                self.assertEqual(catalog.default_options(key)['rounds'],'1')
                cfg=LegacyEngine.validate(object.__new__(LegacyEngine),[key],{key:{'difficulty':'hard','rounds':'2'}})
                self.assertEqual(cfg[key.removeprefix('RUN_ACT_')+'_ROUNDS'],2)
                for v in ('0','-1','1.5',True,None):
                    with self.assertRaises(ValueError):
                        LegacyEngine.validate(object.__new__(LegacyEngine),[key],{key:{'rounds':v}})
        print('OFFICIAL LIMITS', {k:v['free'] for k,v in caps.items()})
    def test_multi_round_and_shared_bound(self):
        p=copy.deepcopy(POLICY); p['xtang']['daily_max']=2
        for initial,asked,expected in (({},1,1),({},2,2),({},7,2),({'500117':1},2,1),({'500117':2},2,0)):
            f=FakeMirrorFlow(counts=initial)
            with patch('activity_availability.require_open'), redirect_stdout(io.StringIO()):
                got=mirror.run(f,f.info,0,'xtang','normal',asked,sleep=lambda _:None,policy=p)
            self.assertEqual(got['completed'],expected)
            self.assertEqual((f.count(CREATE),f.count(FINISH)),(expected,expected))
            self.assertEqual(f.wallet,{'ticket':88,'yuanbao':77})
    def test_retired_only_requested_entry(self):
        self.assertIn('RUN_GROWTH_ACCEPTALL',RETIRED)
        self.assertNotIn('RUN_ACCEPT_DAILY_TASKS',RETIRED)
        c=WorkbenchScopeTests(); c.setUp()
        try:
            b=c.bench
            status=b.engine.status
            b.engine.status=lambda:{**status(),'real_tasks':['RUN_GROWTH_ACCEPTALL','RUN_ACCEPT_DAILY_TASKS','RUN_ARENA']}
            b.storage.replace_plan(['RUN_GROWTH_ACCEPTALL','RUN_ARENA','RUN_ACCEPT_DAILY_TASKS'])
            boot=b.bootstrap()
            self.assertNotIn('RUN_GROWTH_ACCEPTALL',[t['key'] for t in boot['catalog']['tasks']])
            self.assertEqual(set(boot['daily_plan']),{'RUN_ARENA','RUN_ACCEPT_DAILY_TASKS'})
        finally: c.tearDown()

