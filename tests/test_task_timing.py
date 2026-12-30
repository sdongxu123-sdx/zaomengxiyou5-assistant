import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from importlib import import_module
from lanyue.task_timing import TIMINGS, apply_timings
from lanyue.catalog import normalize_options, default_options, TASKS


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.stack = patch.object(sys, 'path', [str(Path(__file__).resolve().parents[1]/'engine/core'), *sys.path])
        self.stack.start()
        self.addCleanup(self.stack.stop)

    def test_every_setting_reaches_the_runner(self):
        for key, rows in TIMINGS.items():
            for field, _, default, low, module, attr in rows:
                with self.subTest(key=key, field=field):
                    obj = import_module(module)
                    scale = 1000 if field.endswith('_ms') else 1
                    if '.' in attr:
                        kind, name = attr.split('.')
                        target = obj.KINDS[kind]
                    else:
                        target, name = vars(obj), attr
                    before = target[name]
                    self.assertEqual(before * scale, default)
                    try:
                        apply_timings([key], {key:{field:default+1}})
                        self.assertAlmostEqual(target[name], (default+1)/scale)
                        for invalid in (True, low-1, 60001, '2'):
                            with self.assertRaises(ValueError):
                                apply_timings([key], {key:{field:invalid}})
                    finally:
                        target[name] = before

    def test_star_claim_does_not_expose_timers(self):
        key = 'RUN_STAR_MAZE'
        self.assertEqual(normalize_options(key, {'mode':'claim'}), {'mode':'claim'})
        self.assertEqual(TASKS[key]['summary'](default_options(key)), '通关并领取灵玉宝箱')
        self.assertEqual(normalize_options(key, {'layer_limit':0})['layer_limit'], 0)

    def test_layer_limit_stops_before_next_request(self):
        mod = import_module('star_maze')
        flow = Mock()
        with patch.object(mod, '_reset_cd_remaining', return_value=35), patch.object(mod,'MAX_LAYER_WAIT',20):
            with self.assertRaisesRegex(RuntimeError,'保留当前进度'):
                mod._next_chapter(flow, {'chapter':1}, print)
        flow.request.assert_not_called()
