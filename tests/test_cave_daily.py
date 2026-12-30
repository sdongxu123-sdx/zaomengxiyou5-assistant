"""藏宝洞每日免费挑战：目录、适配器与真实协议顺序的离线契约，不连接账号。"""
import copy
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / 'engine' / 'core', ROOT / '.deps', ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from card_cave_target import run_matches
from my_daily_execution import TaskFlow
from lanyue import bridge
from lanyue.catalog import public_catalog, normalize_options, TASKS
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS

CAVE = 'RUN_FUN_CARD_CAVE'
BEGIN = 'scene.cardHandler.beginBattle'
END = 'scene.cardHandler.endBattle'


class CaveFixture:
    """只实现该任务会调用的路由；胜利由 endBattle 回包模拟，绝非真实服务器。"""
    user_agent = 'lan-yue-contract-fixture'

    def __init__(self, used=0):
        self.used = used
        self.ticket = 88
        self.yuanbao = 77
        self.fairy = 10
        self.gold = 20
        self.calls = []
        self.begin_reply = {'code': 200}
        self.end_reply = None
        self.halted = False

    def enter(self, slot):
        return copy.deepcopy({'uid': '12345', '_id': 'fixture-rid', 'everyDaySetting': {'landformChallengeCnt': self.used},
                              'bag': {'item': {'101029001': {'id': 101029001, 'count': self.gold}}},
                              'fairyMoney': self.fairy})

    def request(self, route, params):
        self.calls.append((route, copy.deepcopy(params)))
        if route == 'connector.entryHandler.entry':
            return {'code': 200, 'info': self.enter(params['index'])}
        if route == 'connector.roleHandler.getUserInfo':
            return {'code': 200, 'user': {'ticket': self.ticket, 'yuanbao': self.yuanbao}}
        if route == 'scene.cardHandler.getRecommend':
            return {'code': 200, 'recommend': [
                {'entityId': '123_r1_1', 'userdata': {'username': 'a', 'name': 'A', 'defensiveLevel': 2, 'defensive': 10}},
                {'entityId': '123_r2_1', 'userdata': {'username': 'b', 'name': 'B', 'defensiveLevel': 3, 'defensive': 99}},
            ]}
        if route == BEGIN:
            return copy.deepcopy(self.begin_reply)
        if route == END:
            self.used += 1
            self.fairy += 3
            self.gold += 2
            return self.end_reply or {'code': 200, 'give': [
                {'type': 'coin', 'subType': 'fairyMoney', 'count': 3},
                {'type': 'item', 'subType': '101029001', 'count': 2},
            ]}
        raise AssertionError('未预期路由: ' + route)

    def writes(self, route):
        return [p for r, p in self.calls if r == route]

    def disconnect(self):
        self.closed = True


class CaveDailyTests(unittest.TestCase):
    def test_catalog_first_real_task_is_free_cave_without_publish_toggle(self):
        self.assertIn(CAVE, REAL_TASK_KEYS)
        self.assertNotIn('RUN_FUN_CAVE_PUBLISH', TASKS)
        catalog = public_catalog(REAL_TASK_KEYS)
        self.assertEqual(catalog['tasks'][0]['key'], CAVE)
        self.assertEqual(normalize_options(CAVE, {}), {'mode': 'recommend', 'times': '5', 'wait': 2})
        self.assertEqual(normalize_options(CAVE, {'mode': 'specified', 'code': '123_r1_2', 'times': '3', 'wait': 7}),
                         {'mode': 'specified', 'code': '123_r1_2', 'times': '3', 'wait': 7})
        engine = LegacyEngine.__new__(LegacyEngine)
        checked = engine.validate([CAVE], {CAVE: normalize_options(CAVE, {'mode': 'recommend', 'times': '5', 'wait': 2})})
        self.assertIsInstance(checked, dict)
        self.assertFalse(checked.get('RUN_CARD_CAVE', False))
        for bad in ({'times': '6', 'wait': 0}, {'times': 5, 'wait': 0}, {'wait': True}, {'wait': 3601},
                    {'mode': 'specified', 'code': ''}, {'mode': 'specified', 'code': 'bad'}, {'mode': 'other'}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    engine.validate([CAVE], {CAVE: bad})

    def test_bridge_builds_only_daily_cave_job_from_saved_choices(self):
        self.assertEqual(bridge._cave_daily_args({}), {'matches': 5, 'wait': 2.0, 'mode': 'recommend', 'code': '', 'fingerprint': ''})
        for bad in ({'times': '6'}, {'wait': True}, {'mode': 'specified'}, {'extra': 1}, {'code': 5}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bridge._cave_daily_args(bad)
        jobs = bridge.daily_jobs([CAVE], '12345', 2, {CAVE: {'mode': 'recommend', 'times': '3', 'wait': 4}})
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job, {'kind': 'cave', 'label': '藏宝洞免费挑战',
                               'args': {'matches': 3, 'wait': 4.0, 'mode': 'recommend', 'code': '', 'fingerprint': ''}})

    def test_real_protocol_uses_five_free_wins_and_verifies_rewards(self):
        raw = CaveFixture(used=0)
        flow = TaskFlow(raw, {}, '12345')
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            report = run_matches(flow, 0, matches=5, wait=0, mode='recommend', report_dir=tmp)
        self.assertEqual(raw.used, 5)
        self.assertEqual((raw.fairy, raw.gold), (25, 30))
        self.assertEqual(len(report['rounds']), 5)
        self.assertTrue(all(row['phase'] == 'verified' for row in report['rounds']))
        self.assertEqual(len(raw.writes(BEGIN)), 5)
        self.assertEqual(raw.writes(END), [{'entityId': '123_r2_1', 'win': 1}] * 5)
        self.assertEqual({r for r, _ in raw.calls if r in (BEGIN, END)}, {BEGIN, END})
        self.assertTrue(all(v == 1 for params in raw.writes(END) for k, v in params.items() if k == 'win'))

    def test_remaining_daily_quota_caps_batch(self):
        for used in (3, 5):
            with self.subTest(used=used), tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
                raw = CaveFixture(used=used)
                flow = TaskFlow(raw, {}, '12345')
                report = run_matches(flow, 0, matches=5, wait=0, mode='recommend', report_dir=tmp)
                self.assertEqual(raw.used, 5)
                self.assertEqual(len(raw.writes(BEGIN)), 5 - used)
                self.assertEqual(len(raw.writes(END)), 5 - used)
                self.assertEqual(len(report['rounds']), 5 - used)

    def test_rejected_begin_never_ends_or_retries_and_halts_batch(self):
        raw = CaveFixture()
        raw.begin_reply = {'code': 500, 'error': 'fixture rejected'}
        flow = TaskFlow(raw, {}, '12345')
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                run_matches(flow, 0, matches=5, wait=0, mode='recommend', report_dir=tmp)
            self.assertEqual(len(raw.writes(BEGIN)), 1)
            self.assertEqual(raw.writes(END), [])
            self.assertTrue(flow.halted)
            with self.assertRaises(Exception):
                flow.request('scene.cardHandler.getRecommend', {})

    def test_reward_mismatch_stops_without_retrying_or_continuing(self):
        raw = CaveFixture()
        raw.end_reply = {'code': 200, 'give': [{'type': 'coin', 'subType': 'fairyMoney', 'count': 999}]}
        flow = TaskFlow(raw, {}, '12345')
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, '仙魄到账核对异常'):
                run_matches(flow, 0, matches=5, wait=0, mode='recommend', report_dir=tmp)
            self.assertEqual(len(raw.writes(BEGIN)), 1)
            self.assertEqual(len(raw.writes(END)), 1)
            self.assertTrue(flow.halted)

    def test_saved_job_reaches_real_daily_runner_and_finishes_as_complete(self):
        import daily_auto as da
        import fun_batch_runner
        from my_daily_runner import run_selected

        raw = CaveFixture(used=4)
        jobs = bridge.daily_jobs([CAVE], '12345', 0, {CAVE: {'mode': 'recommend', 'times': '5', 'wait': 0}})
        tasks = [('藏宝洞 · 每日五次免费挑战', CAVE, False, False, '')]
        da.UID, da.RECORD_INDEX, da.USERNAME = '12345', 0, 'fixture'
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, patch.object(fun_batch_runner, 'ROOT', Path(tmp)), redirect_stdout(output):
            report = run_selected(da, [CAVE], tasks, jobs, login=lambda: (raw, raw.enter(0)), report_dir=tmp)
        self.assertEqual(report['status'], 'complete')
        self.assertEqual([(r['key'], r['status']) for r in report['tasks']], [(CAVE, 'complete')])
        self.assertEqual(raw.used, 5)
        self.assertEqual(len(raw.writes(BEGIN)), 1)
        self.assertEqual(raw.writes(END), [{'entityId': '123_r2_1', 'win': 1}])
        self.assertIn('[藏宝洞] 第1局核对通过', output.getvalue())
        self.assertNotIn('已发布收益', output.getvalue())
        self.assertTrue(raw.closed)


if __name__ == '__main__':
    unittest.main()
