"""1.1 release, side-effect isolation, scoped UI actions & supported data editions."""
import json
import sys
import time
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / 'engine/core', ROOT / '.deps'):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
import test_plan_scopes as scopes
import test_main_farm as farm_fixture
from lanyue import catalog
from lanyue.farm import MainFarmRunner
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from lanyue.service import ValidationError, ConflictError, EngineNotReady


class ReleaseTests(unittest.TestCase):
    def test_version_is_consistent(self):
        self.assertEqual(catalog.VERSION, '1.0')
        manifest = (ROOT/'desktop/app.manifest').read_text('utf8')
        cs = (ROOT/'desktop/LanyueDesktop.cs').read_text('utf-8-sig')
        self.assertIn('version="1.0.0.0"', manifest)
        self.assertIn('AssemblyFileVersion("1.0.0.0")', cs)
        self.assertIn('AssemblyInformationalVersion("1.0")', cs)
        html = (ROOT/'lanyue/static/index.html').read_text('utf8')
        self.assertIn('v1.0', html)
        self.assertIn('/studio.js', html)
        ui = (ROOT/'lanyue/static/studio.js').read_text('utf8')
        for placeholder in ('交给下一步 Codex', '执行表单待接入', '导航与版式已迁移'):
            self.assertNotIn(placeholder, ui)

    def test_collect_december21_new_materials_and_unknown_changes(self):
        import lanyue_pet_collect_runner as pets
        import lanyue_taskbook_runner as table
        with patch('game_version.latest_config_folder', return_value=ROOT/'tests/fixtures/historical_config/cg_config_out_cg1_20261221_2'):
            rows = pets._policy_default()['rows']
            self.assertEqual(len(rows), 85)
            self.assertEqual(rows[101002003]['name'], '仙浆藤')
            c, p = table._tables('Collect.json', 'Prop.json')
            c['101002003']['name'] = 'unverified'
            with self.assertRaises(RuntimeError):
                pets._policy(c, p)

    def test_winter_edition_is_bound_to_its_own_levels(self):
        import lanyue_celebration_claim_runner as c
        from test_celebration_claim_batch import FakePartyFlow, run_fake
        with patch('game_version.latest_config_folder', return_value=ROOT/'tests/fixtures/historical_config/cg_config_out_cg1_20261221_2'):
            p = c._checked_policy(c._policy_default())
            self.assertEqual((len(p['tasks']), len(p['levels'])), (264, 200))
            self.assertEqual(p['levels'][1036]['item'], '101022093')
            flow = FakePartyFlow(p)
            result, _ = run_fake(flow, "levels")
            self.assertEqual(result['claimed_levels'], (1036,))
            self.assertEqual(result['gains'], {'101022093': 5})
            t, r, l, items = c._tables('HolidayWelfareTask.json', 'Reward.json', 'HolidayWelfare.json', 'Prop.json')
            l['1036']['count'] += 1
            with self.assertRaises(ValueError):
                c._policy(t, r, l, items)
        with patch('game_version.latest_config_folder', return_value=ROOT/'tests/fixtures/historical_config/cg_config_out_cg1_20261214_1'):
            old, = c._tables('HolidayWelfare.json')
            with self.assertRaises(ValueError):
                c._policy(t, r, old, items)


class ScopedTests(unittest.TestCase):
    def setUp(self):
        fixture = scopes.WorkbenchScopeTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.wb = b = fixture.bench
        self.scope = b.storage.current_scope()
        b.farm.catalog = MainFarmRunner(SimpleNamespace(engine=LegacyEngine(fixture.data))).catalog
        self.pref = dict(mid=14, times=2, progress='keep', loot='boss', allow_supplies=False)
        self.wrapper = {'scope': self.scope, 'settings': self.pref}
        self.no_process = patch('lanyue.farm.subprocess.Popen', side_effect=AssertionError('process forbidden'))
        self.popen = self.no_process.start()
        self.addCleanup(self.no_process.stop)
        self.probe = patch.object(b.query_runner, 'run', side_effect=AssertionError('network forbidden'))
        self.run_query = self.probe.start()
        self.addCleanup(self.probe.stop)

    def test_save_restore_is_scoped_and_never_executes(self):
        b = self.wb
        boot = b.bootstrap()
        self.assertIsNone(boot['farm_preference'])
        result = b.farm.save_preference(self.wrapper)
        self.assertEqual(result['farm_preference'], self.pref)
        self.assertEqual(result['daily_revision'], boot['daily_revision'])
        self.assertEqual(result['plan'], boot['plan'])
        path = b.farm._preference_path(self.scope)
        self.assertEqual(json.loads(path.read_text('utf8')), self.pref)
        runner = MainFarmRunner(b)
        self.assertEqual(runner.preference(self.scope, b.farm.catalog()), self.pref)
        self.assertIsNone(runner.preference(self.scope[:-1]+'3', b.farm.catalog()))
        with patch('lanyue.farm.os.replace', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                b.farm.save_preference(dict(self.wrapper, settings=dict(self.pref, times=5)))
        self.assertEqual(json.loads(path.read_text('utf8')), self.pref)
        self.assertFalse(list(path.parent.glob('*.tmp')))
        self.assertFalse(self.popen.called or self.run_query.called)

    def test_wait_timing_is_saved_restored_and_legacy_files_still_load(self):
        b = self.wb
        timed = {**self.pref, 'base_seconds': 0, 'boss_seconds': 12.5, 'round_seconds': 300}
        result = b.farm.save_preference({'scope': self.scope, 'settings': timed})
        self.assertEqual(result['farm_preference'], timed)
        path = b.farm._preference_path(self.scope)
        self.assertEqual(json.loads(path.read_text('utf8')), timed)
        self.assertEqual(MainFarmRunner(b).preference(self.scope, b.farm.catalog()), timed)
        for changes in ({'base_seconds': -0.1}, {'boss_seconds': 300.1}, {'round_seconds': 'fast'}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                b.farm.save_preference({'scope': self.scope, 'settings': {**timed, **changes}})
        path.write_text(json.dumps(self.pref), encoding='utf8')
        self.assertEqual(MainFarmRunner(b).preference(self.scope, b.farm.catalog()), self.pref)
        self.assertFalse(self.popen.called or self.run_query.called)

    def test_save_rejects_invalid_config_and_foreign_scope(self):
        b = self.wb
        for changes in ({'times': 0}, {'times': True}, {'times': 2147483648}, {'mid': 64, 'progress': 'increase'},
                        {'loot': []}, {'mid': 1}, {'progress': {}}, {'secret': 'invalid'}, {'allow_supplies': 1}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                b.farm.save_preference(dict(self.wrapper, settings=dict(self.pref, **changes)))
        with self.assertRaises(ConflictError):
            b.farm.save_preference(dict(self.wrapper, scope=self.scope[:-1]+'1'))
        with self.assertRaises(ValidationError):
            b.farm.save_preference(dict(self.wrapper, scope='../foreign'))
        self.assertFalse(self.popen.called or self.run_query.called)

    def test_start_binds_scope_before_and_after_progress_read(self):
        b = self.wb
        start = lambda scope: b.farm.start(dict(self.pref, confirm=True), expected_scope=scope)
        with self.assertRaises(ConflictError):
            start(self.scope[:-1]+'1')
        self.assertFalse(self.run_query.called)
        snap = farm_fixture.progress_snapshot([13])
        self.run_query.side_effect = None
        self.run_query.return_value = {'structured': snap}
        with patch.object(b.accounts, 'active_scope', side_effect=[self.scope, 'switched']):
            with self.assertRaises(ConflictError):
                start(self.scope)
        snap['slot'] = 1
        with self.assertRaises(ConflictError):
            start(self.scope)
        snap['slot'] = 0
        snap['stages'][-1]['mid'] = 1
        with self.assertRaises(EngineNotReady):
            start(self.scope)
        self.assertFalse(b.farm.active)
        self.assertFalse(self.popen.called)

    def test_http_local_origin_and_scoped_confirmation(self):
        from http.client import HTTPConnection
        from lanyue.server import WorkbenchHTTPServer, WorkbenchHandler
        with WorkbenchHTTPServer(('127.0.0.1',0),WorkbenchHandler,self.wb) as server:
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                base = 'http://127.0.0.1:' + str(server.server_port)
                for path, method, origin, body, status in [
                        ('preference','PUT','https://fixture.invalid',self.wrapper,400),
                        ('start','POST',base,dict(self.pref,confirm=True),400),
                        ('stop','POST',base,{},400),
                        ('stop','POST',base,{'id':'no-longer-active'},409),
                        ('preference','PUT',base,self.wrapper,200)]:
                    with self.subTest(path=path,status=status):
                        conn = HTTPConnection('127.0.0.1',server.server_port,timeout=4)
                        try:
                            conn.request(method,'/api/farm/'+path,body=json.dumps(body),
                                         headers={'Origin':origin,'Content-Type':'application/json'})
                            resp = conn.getresponse()
                            result = json.loads(resp.read())
                            self.assertEqual(resp.status,status)
                            if status==200:
                                self.assertEqual(result['farm_preference'],self.pref)
                            self.assertIn('LanyueWorkbench/1.0',resp.getheader('Server'))
                        finally:
                            conn.close()
            finally:
                server.shutdown()
                thread.join(3)
        self.assertFalse(self.popen.called or self.run_query.called)

    def test_thread_error_releases_runner(self):
        self.run_query.side_effect = None
        self.run_query.return_value = {'structured':farm_fixture.progress_snapshot([13])}
        with patch('threading.Thread.start', side_effect=RuntimeError('not started')):
            with self.assertRaises(RuntimeError):
                self.wb.farm.start(dict(self.pref,confirm=True),expected_scope=self.scope)
        self.assertFalse(self.wb.farm.active)
        self.assertFalse(self.popen.called)
        self.assertEqual(self.wb.farm.snapshot()['status'],'failed')

    def test_stop_only_the_confirmed_batch(self):
        b = self.wb
        token = threading.Event()
        b.farm._ctx = {'record':{'id':'current'}, 'cancel': token, 'process': None}
        try:
            with self.assertRaises(ConflictError):
                b.farm.stop(expected_id='other')
            self.assertFalse(token.is_set())
            b.farm.stop(expected_id='current')
            self.assertTrue(token.is_set())
        finally:
            b.farm._ctx = None

    def test_routine_confirmation_excludes_growth_without_dropping_it_from_storage(self):
        b = self.wb
        original = b.engine.status
        b.engine.status = lambda: dict(original(), real_tasks=list(REAL_TASK_KEYS))
        b.engine.execution_order = lambda keys: keys
        b.engine.validate = lambda plan, options: None
        # Growth acceptance has been intentionally retired from the product;
        # it must not re-enter a routine confirmation from a stale plan.
        with self.assertRaises(ValidationError):
            b.set_plan(['RUN_GROWTH_ACCEPTALL','RUN_VIP_GIFT'])
        plan=['RUN_VIP_GIFT']
        b.set_plan(plan)
        rev = b.bootstrap()['daily_revision']
        body = dict(routine_only=True, revision=rev, confirmed=['RUN_VIP_GIFT'])
        with self.assertRaises(ValidationError):
            b.start_run(daily=dict(body, confirmed=['RUN_GROWTH_ACCEPTALL','RUN_VIP_GIFT']))
        with self.assertRaises(ValidationError):
            b.start_run(daily=dict(body, confirmed=['RUN_LIVENESS']))
        with self.assertRaises(ValidationError):
            b.start_run(['RUN_VIP_GIFT'], daily=body)
        calls = []
        def run(rid, keys, options, emit, cancel):
            calls.append(tuple(keys))
            emit({'type':'finished','report':{'tasks':[{'key':keys[0],'status':'skipped'}]}})
        b.engine.run=run
        b.start_run(daily=body)
        deadline=time.monotonic()+4
        while b._active is not None and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(calls, [('RUN_VIP_GIFT',)])
        self.assertEqual(b.storage.snapshot()['plan'],plan)
        self.assertFalse(self.popen.called or self.run_query.called)


if __name__ == '__main__':
    unittest.main()
