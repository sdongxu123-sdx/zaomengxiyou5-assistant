"""No real engine, account or network. Only policy metadata and local save validation."""
import unittest
from unittest.mock import Mock
from lanyue import catalog as c
from lanyue.service import Workbench,ValidationError

class NoticeTests(unittest.TestCase):
    def summary(self,k,**opts):
        return c.summarize_options(c.TASKS[k],c.normalize_options(k,opts))

    def test_five_sweep_notices(self):
        for k in ('RUN_TEN','RUN_NINE_TOWER','RUN_FOREST','RUN_PET_PVE_DAILY','RUN_ELITE_FREE'):
            with self.subTest(k=k):
                line=self.summary(k,mode='sweep')
                self.assertIn('能量',line)
                self.assertNotIn('免费扫荡',line)
                self.assertNotIn('免费首翻',line)

    def test_no_implicit_range(self):
        for k in ('RUN_TEN','RUN_NINE_TOWER'):
            self.assertIn('同一目标',self.summary(k))
        self.assertIn('单关',self.summary('RUN_ELITE_FREE'))
        self.assertIn('不主动翻牌',self.summary('RUN_ELITE_FREE',mode='sweep'))
        self.assertIn('免费首翻',self.summary('RUN_ELITE_FREE',mode='card'))

    def test_reject_incompatible_before_storage(self):
        bench=Workbench.__new__(Workbench)
        bench.real_only=True
        bench.storage=Mock()
        for opts in ({'mode':'sweep','sweep_use_all':False},):
            with self.assertRaisesRegex(ValidationError,'未更改原方案'):
                bench.set_task_options('RUN_FOREST',opts)
        bench.storage.set_task_options.assert_not_called()

    def test_preview_no_energy_or_auto_consent(self):
        self.assertIn('不消耗次数',self.summary('RUN_FOREST',mode='preview'))
        self.assertNotIn('energyAck',str(c.public_catalog()))

