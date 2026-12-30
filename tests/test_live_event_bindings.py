import types,unittest,io
from contextlib import redirect_stdout
from unittest.mock import patch
try:
 from . import test_mirror_boss_task as fixture
except ImportError:
 import test_mirror_boss_task as fixture
from lanyue.engine import LegacyEngine,REAL_TASK_KEYS
from lanyue.catalog import public_catalog
from lanyue.activity_intel import PRODUCT_ACTIVITY_RULES
from my_daily_policy import configure
import lanyue_mirror_boss_runner as mirror

class TestWindowBindings(unittest.TestCase):
 def test_both_keys_support_independent_difficulty_and_no_legacy_flags(self):
  keys=['RUN_ACT_XBAJIE','RUN_ACT_XBAILONG']
  rows=[(t["label"],t["key"],False,t["paid"],t["note"]) for t in public_catalog()["tasks"]]
  opts=object.__new__(LegacyEngine).validate(keys,{keys[0]:{'difficulty':'hard'}})
  self.assertEqual((opts['XBAJIE_MODE'],opts['XBAILONG_MODE']),('hard','normal'))
  for key in keys:
   self.assertIn(key,REAL_TASK_KEYS)
   self.assertIn(key,PRODUCT_ACTIVITY_RULES)
   module=types.SimpleNamespace(RUN_ACT_XBAJIE=True,RUN_ACT_XBAILONG=True)
   configure(module,[key],rows)
   self.assertFalse(module.RUN_ACT_XBAJIE or module.RUN_ACT_XBAILONG)
   self.assertEqual(module.XBAJIE_ADAPTER,key==keys[0])
   self.assertEqual(module.XBAILONG_ADAPTER,key==keys[1])

 def test_four_choices_from_installed_tables_with_fixture_only(self):
  policy=mirror._policy()
  for boss,aid,first in [('xbajie',1178,500123),('xbailong',1509,500128)]:
   spec=policy[boss]
   self.assertEqual((spec['activity_id'],spec['daily_max']),(aid,1))
   for offset,mode in enumerate(('normal','hard')):
    with self.subTest(boss=boss,mode=mode):
     stage=spec['stages'][mode]
     self.assertEqual(stage['mid'],first+offset)
     items=sorted(stage['classes'],key=lambda x:-stage['classes'][x])
     self.assertEqual([stage['classes'][k] for k in items],[1,1])
     self.assertFalse(mirror._has_room(stage,fixture.Counter(),{0:10,1:1}))
     flow=fixture.FakeMirrorFlow()
     flow.rewards=tuple(items)
     with patch.dict(fixture.CLASSES,stage['classes']),patch('activity_availability.require_open') as gate,redirect_stdout(io.StringIO()):
      out=mirror.run(flow,flow.info,0,boss,mode,policy=policy,sleep=lambda _:None)
      self.assertEqual(out['completed'],1)
      self.assertEqual(list(flow.info['dungeon']),[str(first+offset)])
      self.assertTrue(gate.called)
      self.assertEqual(gate.call_args.args[0],spec['key'])
      self.assertEqual(mirror.run(flow,flow.info,0,boss,'hard' if not offset else 'normal',policy=policy,sleep=lambda _:None)['completed'],0)
      self.assertEqual(flow.count(fixture.CREATE),1)

 def test_changed_stage_mapping_fails_closed(self):
  tables=mirror._tables()
  for aid in ('1178','1509'):
   with patch.dict(tables[1][aid],dungeonId='500119;500118'):
    with self.assertRaises(RuntimeError):mirror._policy_from_tables(*tables)

 def test_closed_stops_before_any_account_io(self):
  for boss in ('xbailong','xbajie'):
   flow=fixture.FakeMirrorFlow()
   with patch('activity_availability.require_open',side_effect=RuntimeError('closed')):
    with self.assertRaisesRegex(RuntimeError,'closed'):
     mirror.run(flow,flow.info,0,boss,'normal')
   self.assertEqual(flow.requests,[])
