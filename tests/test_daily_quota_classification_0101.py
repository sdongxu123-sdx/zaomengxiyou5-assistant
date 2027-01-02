"""Exact server quota skip log regression; never reaches the game."""
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'engine'/'core'),str(ROOT)]
from my_daily_execution import classify_task_output

class QuotaClassificationTests(unittest.TestCase):
    def test_confirmed_exhausted_quota_is_skip_with_original_reason(self):
        for msg in (
            "[聚灵池] VIP8免费次数1/1，跳过（不消耗聚灵石或点券）",
            "[真实] [聚灵池] VIP8免费次数1/1，跳过（不消耗聚灵石或点券）",
            "[聚灵池] VIP0免费次数0/0，跳过（不消耗聚灵石或点券）",
            "[凶兽入侵] 今日已夺回3/3，已达每日上限，跳过",
            "[GM切磋] 今日共享免费次数已用2/2，跳过",
            "[邪·沙僧] 今日共享免费次数已用1/1，跳过",
            "[天树王] 今日共享免费次数已用2/2，跳过，不购买",
        ):
            with self.subTest(msg=msg):
                self.assertEqual(classify_task_output(msg,0),{"status":"skipped","message":msg})

    def test_star_maze_confirmed_weekly_reward_already_full(self):
        msg="[星斗幻境] 本周已领满，跳过挑战和重置"
        self.assertEqual(classify_task_output(msg,0),{"status":"skipped","message":msg})
        self.assertEqual(classify_task_output("[真实] "+msg,0)["status"],"skipped")
        for uncertain in ("[星斗幻境] 无法确认本周已领满，跳过挑战和重置",msg+"；回包异常",
                          "[未知] 本周已领满，跳过挑战和重置","[星斗幻境] 本周已领满？"):
            with self.subTest(uncertain=uncertain):
                self.assertEqual(classify_task_output(uncertain,0)["status"],"failed")
        self.assertEqual(classify_task_output(msg+"\n[星斗幻境] 结算失败：计数异常",0)["status"],"failed")
        self.assertEqual(classify_task_output(msg,0,errors=["领奖回包异常"])["status"],"failed")

    def test_advanced_elite_confirmed_no_first_clear(self):
        msg="[绝煞]绝煞尚未首通，跳过"
        for line in (msg, "[真实] "+msg, "[绝煞] 绝煞尚未首通，跳过", msg+"；请先在一键绝煞中核对首通记录"):
            self.assertEqual(classify_task_output(line,0),{"status":"skipped","message":line})
        for line in ("[绝煞]绝煞通关资料格式异常，未提交挑战", "[绝煞]无法确认绝煞尚未首通，跳过",msg+"；回包异常"):
            self.assertEqual(classify_task_output(line,0)["status"],"failed")
        self.assertEqual(classify_task_output(msg+"\n[绝煞]结算失败：回包未确认",0)["status"],"failed")

    def test_manhuang_verified_missing_selected_stage_is_skip(self):
        # The reported real log; bridge may normalize 蛮荒 to 上古蛮荒.
        observed="[真实] [上古蛮荒·单人版] 所选关卡“小次之山”尚无通关记录，未开局；请先在游戏内通关，不自动切换其他关卡"
        updated="[蛮荒·单人版] 所选关卡“小次之山”尚无通关记录，未开局；请先在「一键刷图 → 副本首通」完成对应首通或在游戏内通关，不自动切换其他关卡"
        for line in (observed,updated,"[真实] "+updated):
            self.assertEqual(classify_task_output(line,0),{"status":"skipped","message":line})
        for line in (observed+"；回包异常",observed.replace("尚无通关记录","无法确认尚无通关记录"),
                     observed.replace("上古蛮荒·单人版","其他任务"),
                     "[上古蛮荒·单人版] 所选关卡通关记录格式异常，未开局"):
            self.assertEqual(classify_task_output(line,0)["status"],"failed")
        self.assertEqual(classify_task_output(observed+"\n[蛮荒] 结算失败：回包异常",0)["status"],"failed")
        self.assertEqual(classify_task_output(observed,0,errors=["通关资料缺失"])["status"],"failed")

    def test_uncertain_or_contradictory_counts_are_not_relabelled(self):
        for msg in (
            "[聚灵池] VIP8免费次数0/1，跳过（不消耗聚灵石或点券）",
            "[凶兽入侵] 今日已夺回2/3，已达每日上限，跳过",
            "[凶兽入侵] 今日已夺回0/0，已达每日上限，跳过",
            "[邪·沙僧] 今日共享免费次数已用0/1，跳过",
            "[聚灵池] 缺少每日状态，跳过",
            "[凶兽入侵] 今日活动计数格式异常，停止",
            "[凶兽入侵] 今日已夺回3/3，已达每日上限，跳过；回包格式异常",
            "[聚灵池] VIP8免费次数?/1，跳过（不消耗聚灵石或点券）",
            "[未知] 今日共享免费次数已用1/1，跳过",
        ):
            with self.subTest(msg=msg):
                self.assertEqual(classify_task_output(msg,0)["status"],"failed")

    def test_real_failure_remains_failure_even_when_valid_exhaustion_is_logged(self):
        msg="[凶兽入侵] 今日已夺回3/3，已达每日上限，跳过"
        self.assertEqual(classify_task_output(msg,0,errors=["开局未成功"])["status"],"failed")
        self.assertEqual(classify_task_output(msg+"\n[凶兽入侵] 结算失败：计数异常",0)["status"],"failed")
        self.assertEqual(classify_task_output(msg,1)["status"],"complete")

if __name__=="__main__":unittest.main()
