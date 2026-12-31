"""Verify role-derived activity labels, engine registration and wish settings."""
from pathlib import Path
from types import SimpleNamespace
import sys,unittest,ast
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine/core'),str(ROOT/'tests'),str(ROOT)]
from lanyue import catalog
from lanyue.engine import LegacyEngine,REAL_TASK_KEYS,_REAL_FINISH
from my_daily_execution import FINISH,ordered_tasks
from my_daily_policy import configure
from lanyue_role_records import collect
from test_role_saves import _RoleFixture
KEY='RUN_XIANJING_CLAIM';WISH='RUN_WISH_POOL_REWARD'
class XianjingRegistration(unittest.TestCase):
    def test_daily_registration_and_reward_sort(self):
        self.assertIn(KEY,REAL_TASK_KEYS);self.assertIn(KEY,FINISH);self.assertIn(KEY,_REAL_FINISH)
        self.assertEqual(ordered_tasks(['RUN_LIVENESS',KEY,'RUN_FOREST']),['RUN_FOREST',KEY,'RUN_LIVENESS'])
        self.assertEqual(catalog.TASKS[KEY]['group_id'],'daily-2');self.assertFalse(catalog.TASKS[KEY]['paid'])
        eng=object.__new__(LegacyEngine);self.assertEqual(eng.execution_order(['RUN_LIVENESS',KEY,'RUN_FOREST']),['RUN_FOREST',KEY,'RUN_LIVENESS'])
        eng.validate([KEY],{})
        m=SimpleNamespace(RUN_XIANJING_CLAIM=False,RUN_LIVENESS=True)
        rows=[(t['label'],t['key'],False,t['paid']) for t in catalog.public_catalog()['tasks']]
        configure(m,[KEY],rows);self.assertTrue(m.RUN_XIANJING_CLAIM);self.assertFalse(m.RUN_LIVENESS)
        tree=ast.parse((ROOT/'engine/core/daily_auto.py').read_text(encoding='utf-8-sig'))
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        self.assertTrue(any(isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id==KEY for n in main.body))
    def test_role_records_safe_summary(self):
        value=collect({'code':200,'user':{'records':[{'index':0,'status':1,'p1':{'name':'fixture','level':1,'charId':2008,'rid':'private'},'p2':None}]}})[0]
        self.assertEqual(value['p1']['activity_name'],'九尾圣狐');self.assertNotIn('charId',value['p1']);self.assertNotIn('rid',value['p1'])
    def test_wish_opt_in_old_plan_and_validation(self):
        self.assertEqual(catalog.normalize_options(WISH,{}),{'mode':'claim'})
        self.assertEqual(catalog.TASKS[WISH]['label'],'许愿池')
        e=object.__new__(LegacyEngine)
        self.assertEqual(e.validate([WISH],{})['WISH_POOL_DAILY_MODE'],'claim')
        cfg=e.validate([WISH],{WISH:{'mode':'ranked','wish_count':'max'}})
        self.assertEqual((cfg['WISH_POOL_DAILY_MODE'],cfg['WISH_POOL_DAILY_COUNT']),('ranked','max'))
        with self.assertRaises(ValueError):e.validate([WISH],{WISH:{'mode':'paid'}})
class XianjingScopedTitle(_RoleFixture):
    def test_titles_cached_only_for_current_account_and_slot(self):
        self.probe.slots[0]['p1']['activity_name']='九尾圣狐'
        self.probe.slots[2]['p1']['activity_name']='显圣真君'
        self.probe.slots[2]['p2']['activity_name']='八部天龙'
        self.bench.read_role_saves()
        scope=self.bench.storage.snapshot()['scope_key']
        self.assertEqual(self.bench._xianjing_title(scope),'九尾圣狐')
        self.assertEqual(self.bench._xianjing_title(scope.rsplit(':',1)[0]+':2'),'仙晶任务')
        self.assertEqual(self.bench._xianjing_title('other:0'),'仙晶任务')
