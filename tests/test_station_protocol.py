"""Local end-to-end reads and single-use approvals with a synthetic transport."""
import json
import time
import unittest
from unittest.mock import patch
from lanyue import station
from lanyue.service import ConflictError, ValidationError
from lanyue.query_engine import ReadOnlyQueryRunner

try:
    from .test_station import fixture_engine
    from . import test_plan_scopes as fixtures
except ImportError:
    from test_station import fixture_engine
    import test_plan_scopes as fixtures


def configure(case):
    b=case.bench
    e=fixture_engine(case.core)
    b.engine.python_exe=e.python_exe
    b.engine.deps_dir=e.deps_dir
    b.engine.root=e.root
    b.query_runner=ReadOnlyQueryRunner(e)
    old=b.engine.status
    tools=b.query_runner.definitions()
    b.engine.status=lambda:{**old(),"read_only_tools":tools}
    return b


class TestProtocol(unittest.TestCase):
    def setUp(self):
        case=fixtures.WorkbenchScopeTests()
        case.setUp()
        self.addCleanup(case.tearDown)
        self.b=configure(case)
        self.b.bootstrap()
        self.scope=self.b.accounts.active_scope()

    def wait(self,condition):
        start=time.monotonic()
        while time.monotonic()-start<15:
            q=self.b._query_state
            if condition(q):
                return self.b.bootstrap()['query']
            time.sleep(.05)
        self.fail('timeout')

    def read(self,key='mail_list'):
        self.b.start_query(key,expected_scope=self.scope)
        q=self.wait(lambda q:q['status']!='running')
        self.assertEqual(q['status'],'done',q.get('message'))
        self.assertNotIn('private-',json.dumps(q))
        self.assertNotIn('BODY_NEVER_SHOW',json.dumps(q))
        self.assertNotIn('token',json.dumps(q))
        self.job=dict(scope=self.scope,kind=key,request_id=q["request_id"],count=1,index=0,confirmed=True,ack=False)
        return q

    def done(self):
        q=self.wait(lambda q:(q.get("operation") or q.get("last_operation") or {}).get("status") in ('done','failed','unknown'))
        return q.get("operation") or q["last_operation"]

    def test_inbox(self):
        self.read()
        self.b.station_action(self.job)
        self.assertEqual(self.done()['status'],'done')
        with self.assertRaises(ConflictError):
            self.b.station_action(self.job)
        self.assertNotIn("每日好礼",json.dumps(self.b.storage.snapshot()['actions'],ensure_ascii=False))

    def test_verified_material_exchange_auto_updates_list(self):
        q=self.read('material_exchange')
        row=next(x for x in q["station"]["items"] if x["offers"] and "24" in x["sub"]+x["tag"])
        offer=row["offers"][0]
        self.b.station_action(dict(self.job,index=offer["index"],count=3))
        receipt=self.done()
        self.assertEqual(receipt["status"],"done")
        fresh=self.b.bootstrap()["query"]
        self.assertNotEqual(fresh["request_id"],q["request_id"])
        self.assertNotIn("operation",fresh)
        self.assertIn("已自动更新",fresh["message"])
        same_row=next(x for x in fresh["station"]["items"] if x["name"]==row["name"])
        self.assertIn("21",same_row["tag"])
        with self.assertRaises(ConflictError):
            self.b.station_action(dict(self.job,index=offer["index"]))
        self.assertNotEqual(self.b._station_options[1],0)

    def test_choice_guards(self):
        self.read()
        for bad in [dict(count=0),dict(count=2),dict(count=True),dict(scope=self.scope+'0'),
                    dict(request_id='wrong'),dict(kind='wash_free'),dict(index=True),
                    dict(index=-1),dict(confirmed=False),dict(extra='private-mail')]:
            with self.assertRaises((ConflictError,ValidationError)):
                self.b.station_action(dict(self.job,**bad))
        self.b._station_options=(self.b._station_options[0],0)
        with self.assertRaises(ConflictError):
            self.b.station_action(self.job)

    def test_wash_review(self):
        q=self.read('wash_free')
        i=next(r['offers'][0]['index'] for r in q['station']['items'] if r['group']=='灵符')
        self.b.station_action(dict(self.job,index=i))
        op=self.wait(lambda q:q['operation']['status']!='running')['operation']
        self.assertEqual(op['status'],'review')
        with self.assertRaises(ConflictError):
            self.b.start_query('mail_list')
        body={k:self.job[k] for k in ('scope','kind','request_id','confirmed')}
        body.update(action=op['action'],decision='replace')
        with self.assertRaises(ConflictError):
            self.b.station_action(dict(body,action='old'))
        self.b.station_action(body)
        self.assertEqual(self.done()['status'],'done')
        with self.assertRaises(ConflictError):
            self.b.station_action(body)

    def test_timeout_never_replays(self):
        self.read()
        with patch.object(station,'run_child',side_effect=TimeoutError) as send:
            self.b.station_action(self.job)
            self.assertEqual(self.done()['status'],'unknown')
            self.assertEqual(send.call_count,1)
        self.assertTrue(self.read()['previous_unknown'])
        with self.assertRaises(ConflictError):
            self.b.station_action(self.job)

    def test_bad_result(self):
        self.read()
        with patch.object(station,'run_child',return_value=dict(code='refined',lines=[['a','1']])):
            self.b.station_action(self.job)
            self.assertEqual(self.done()['status'],'unknown')
