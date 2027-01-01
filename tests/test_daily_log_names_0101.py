"""Offline presentation regression: task IDs, active holiday names and log privacy."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from contextlib import redirect_stdout
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine'/'core'),str(ROOT)]
from my_daily_catalog import log_task_name, BY_KEY, validate_plan
from lanyue.bridge import _ProtocolWriter, _display_log, _snapshot_report
import my_daily_runner as runner


class DailyLogNamesTests(unittest.TestCase):
    def test_current_holiday_name_changes_with_official_window(self):
        key='RUN_THANKSGIVING_LOGIN'
        for name in ('新年三日登录','春日七日登录'):
            self.assertEqual(log_task_name(key,'感恩节五日登录',{key:{'status':'open','name':name}}),name)
            self.assertEqual(log_task_name(key,'感恩节五日登录',{key:{'state':'open','name':name}}),name)
        for status in ('unknown','expired','future'):
            self.assertEqual(log_task_name(key,'感恩节五日登录',{key:{'status':status,'name':'旧节日'}}),'节日登录有礼')
        self.assertEqual(log_task_name('RUN_ANCIENT_FORMULA','上古丹方',{}),'炼制丹方')

    def test_internal_job_label_and_key_unchanged(self):
        key='RUN_FUN_BLACK_MARKET'
        self.assertEqual(BY_KEY[key][1],'黑市灵魂日常')
        plan={'uid':'fixture','slot':0,'jobs':[{'kind':'black','label':'黑市灵魂日常','args':{}}]}
        self.assertEqual(validate_plan([key],plan,'fixture',0),plan['jobs'])
        self.assertEqual(log_task_name(key,BY_KEY[key][1],{}),'黑市')

    def test_runner_current_name_and_generic_fallback_for_display_errors(self):
        key='RUN_THANKSGIVING_LOGIN'
        da=SimpleNamespace(UID='fixture',RECORD_INDEX=0,login=lambda:None,main=lambda:None)
        for windows,expected in (({key:{'status':'open','name':'春日登录'}},'春日登录'),(RuntimeError('offline name config'),'节日登录有礼')):
            output=io.StringIO()
            patch_args={'side_effect':windows} if isinstance(windows,Exception) else {'return_value':windows}
            with tempfile.TemporaryDirectory() as td, patch('activity_availability.availability_snapshot',**patch_args),patch('activity_availability.disabled_reason',return_value=''),patch('my_daily_policy.configure'),redirect_stdout(output):
                report=runner.run_selected(da,[key],[('感恩节五日登录',key,False,False)],report_dir=td)
            self.assertIn('[我的日常] 执行：'+expected,output.getvalue())
            self.assertNotIn('感恩节五日登录',output.getvalue())
            self.assertEqual(report['tasks'][0]['key'],key)

    def test_service_records_current_official_status_label(self):
        import time
        from test_plan_scopes import WorkbenchScopeTests
        case=WorkbenchScopeTests()
        case.setUp()
        try:
            b=case.bench
            key='RUN_THANKSGIVING_LOGIN'
            old_status=b.engine.status
            b.engine.status=lambda:{**old_status(),'real_tasks':[key]}
            b.engine.execution_order=list
            b.engine.validate=lambda *a,**kw:{}
            def simulate(run_id,plan,opts,emit,cancel,**kw):
                assert plan==[key]
                emit({'type':'report','report':{'status':'running','tasks':[{'key':key,'status':'running'}]}})
                emit({'type':'finished','report':{'status':'complete','tasks':[{'key':key,'status':'complete'}]}})
            b.engine.run=simulate
            b.storage.replace_plan([key])
            with patch.object(b,'_event_windows',return_value={key:{'state':'open','name':'模拟节日登录','id':'fixture'}}):
                b.start_run()
                for _ in range(200):
                    state=b.storage.snapshot()
                    if state['runs']:break
                    time.sleep(.01)
            self.assertEqual(state['runs'][0]['tasks'][0]['key'],key)
            self.assertEqual(state['runs'][0]['tasks'][0]['label'],'模拟节日登录')
            logs=[row['message'] for row in state['logs']]
            self.assertIn('[真实] 已完成：模拟节日登录',logs)
        finally:case.tearDown()

    def test_all_real_task_names_match_product_and_active_windows(self):
        from lanyue.catalog import TASKS
        from lanyue.engine import REAL_TASK_KEYS
        from activity_availability import availability_snapshot
        states=availability_snapshot()
        for key in REAL_TASK_KEYS:
            with self.subTest(key=key):
                label=log_task_name(key,TASKS[key]["label"],states)
                self.assertIsInstance(label,str)
                self.assertTrue(label.strip())
                for old in ("感恩节五日登录","黑市灵魂日常","上古丹方","趣味活动","幻兽派遣日常","遗迹每日任务领奖"):
                    self.assertNotIn(old,label)

    def test_inner_prefixes_current_name_and_official_rewards(self):
        from unittest.mock import patch
        events=[]
        writer=_ProtocolWriter(SimpleNamespace(emit=events.append,raw_out=io.StringIO()))
        writer.write("[我的日常] 执行：模拟节日登录"+chr(10))
        writer.write("[节日登录] 今日已领"+chr(10))
        writer.write("[我的日常] 执行：模拟霜华盛典"+chr(10))
        writer.write("[盛典福利] 领取核对成功"+chr(10))
        self.assertEqual(events[1]["text"],"[模拟节日登录] 今日已领")
        self.assertEqual(events[3]["text"],"[模拟霜华盛典] 领取核对成功")
        self.assertEqual(_display_log("[炼丹炉] 校验失败","聚灵池"),"[聚灵池] 校验失败")
        self.assertEqual(_display_log("[重阳采菊] 异常停止本项：原始原因","模拟登高"),"[模拟登高] 异常停止本项：原始原因")
        with patch("lanyue_reward_names.reward_name",return_value="模拟道具"):
            text=_display_log("[聚灵池] 免费聚灵成功；次数0→1；奖励[{'type':'item','subType':101,'count':2}]")
            self.assertTrue(text.endswith("模拟道具×2"))
        with patch("lanyue_reward_names.stage_name",return_value="模拟关卡"):
            self.assertIn("模拟关卡",_display_log("[成长通关] 通关(mid=1234)"))
        self.assertIn("原始原因",_display_log("[成长通关] 执行失败：原始原因"))

    def test_known_machine_packets_and_paths_not_exposed(self):
        packet='__BLACK_MARKET_STATE__'+json.dumps({'username':'fixture-secret','spirit':123456789,'free_remaining':2,'rows':['x'*10000]})
        events=[]
        session=SimpleNamespace(emit=events.append,raw_out=io.StringIO())
        writer=_ProtocolWriter(session)
        writer.write(packet[:9000]);writer.write(packet[9000:]);writer.write(chr(10));writer.flush()
        self.assertEqual(events,[{'type':'log','text':'[黑市] 当前剩余免费刷新 2 次。'}])
        self.assertNotIn('fixture-secret',str(events))
        fashion='__FASHION_ONLINE_STATE__'+json.dumps({'uid':'fixture-uid','record':'fixture-record','estimated_seconds':1800,'target_seconds':1800,'claimed':True,'other':'x'*9000})
        writer.write(fashion[:8500]);writer.write(fashion[8500:]);writer.write(chr(10));writer.flush()
        self.assertEqual(events[-1]['text'],'[时装在线领奖] 当前在线 1800 / 1800 秒 · 已领取。')
        self.assertNotIn('fixture-uid',str(events));self.assertNotIn('fixture-record',str(events))
        self.assertEqual(_display_log('== 存档列表 (uid=fixture-uid 昵称=fixture-name 共8槽) =='),'== 存档列表 · 共8个槽位 ==')
        self.assertEqual(_display_log('[黑市日常] 报告：D:/private/path/report.json'),'[黑市] 报告已保存。')
        self.assertEqual(_display_log('[我的日常汇总] 失败1；未执行2项。记录：D:/a/report.json'),'[我的日常汇总] 失败1；未执行2项。')
        self.assertIn('炼制丹方',_display_log('[上古丹方] 材料数量核对失败'))
        self.assertIn('材料数量核对失败',_snapshot_report({'tasks':[{'key':'RUN_ANCIENT_FORMULA','status':'failed','message':'[上古丹方] 材料数量核对失败'}]})['tasks'][0]['message'])

if __name__=='__main__':
    unittest.main()
