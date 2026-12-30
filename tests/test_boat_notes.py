from pathlib import Path
import tempfile,unittest,threading
from types import SimpleNamespace
from lanyue.boat_notes import with_notes,store_notes,consume_notes
from lanyue.service import Workbench,ConflictError
class Notes(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    self.data={'energy':7,'items':[dict(name='甲',cap=3,cost=2),dict(name='乙',cap=1,cost=5),dict(name='丙',cap=None,cost=1)]}
    self.boat=with_notes(self.root,'A:0',self.data)
    self.body=dict(snapshot=self.boat['snapshot'],budget=7,counts={'丙':0,'乙':1,'甲':1})
 def test_restart_and_isolation(self):
    got=store_notes(self.root,self.boat,self.body)
    self.assertEqual((got['spent'],got['remaining']),(7,0))
    self.assertEqual(with_notes(self.root,'A:0',self.data)['saved'],got)
    for key in ('B:0','A:2',None): self.assertIsNone(with_notes(self.root,key,self.data)['saved'])
 def test_reject_without_mutations(self):
    for patch in [dict(budget=b) for b in [None,False,6,8,-1,7.5]]+[dict(snapshot='old'),dict(action='gift'),dict(counts={})]+[dict(counts={**self.body['counts'],k:v}) for k,v in [('甲',True),('甲',-1),('甲',1.5),('丙',1),('乙',2),('无',0)]]:
        with self.assertRaises(ValueError):store_notes(self.root,self.boat,dict(self.body,**patch))
    self.assertFalse(list(self.root.iterdir()))
 def test_stale(self):
    store_notes(self.root,self.boat,self.body)
    self.data['items'][0]['cost']=1
    q=with_notes(self.root,'A:0',self.data)
    self.assertTrue(q['stale']);self.assertIsNone(q['saved'])
 def test_scope_change(self):
    obj=Workbench.__new__(Workbench);obj._lock=threading.RLock()
    obj._query_state=dict(id='time_energy_exchange',scope='A:0',boat=self.boat,status='done')
    obj.storage=SimpleNamespace(root=self.root,current_scope=lambda:'B:1')
    with self.assertRaises(ConflictError):obj.save_boat_notes(self.body)
    obj.storage.current_scope=lambda:'A:0'
    obj.accounts=SimpleNamespace(active_scope=lambda:'B:1')
    with self.assertRaises(ConflictError):obj.save_boat_notes(self.body)
    obj.accounts.active_scope=lambda:'A:0'
    obj._query_state['scope']='A:1'
    with self.assertRaises(ConflictError):obj.save_boat_notes(self.body)
    self.assertFalse(list(self.root.iterdir()))
    obj._query_state['scope']='A:0'
    self.boat['stale']=True
    self.assertEqual(obj.save_boat_notes(self.body)['saved']['spent'],7)
    self.assertNotIn('stale',self.boat)
 def test_zero(self):
    self.body.update(budget=0,counts=dict.fromkeys(self.body['counts'],0))
    self.assertEqual(store_notes(self.root,self.boat,self.body)['spent'],0)
 def test_consumed_notes_are_not_restored_by_refresh(self):
    store_notes(self.root,self.boat,self.body)
    other=dict(self.data); other['scope']='B:0'
    other_boat=with_notes(self.root,'B:0',other)
    store_notes(self.root,other_boat,dict(self.body,snapshot=other_boat['snapshot']))
    self.assertTrue(consume_notes(self.root,'A:0'))
    refreshed=with_notes(self.root,'A:0',self.data)
    self.assertIsNone(refreshed['saved']); self.assertNotIn('stale',refreshed)
    self.assertFalse(consume_notes(self.root,'A:0'))
    self.assertEqual(with_notes(self.root,'B:0',other)['saved']['spent'],7)
    self.assertIsNone(with_notes(self.root,None,self.data)['saved'])
    self.assertFalse(consume_notes(self.root,None))
