import sys
from pathlib import Path
import unittest
from unittest.mock import patch
CORE=Path(__file__).resolve().parents[1]/"engine/core"
if str(CORE) not in sys.path:sys.path.insert(0,str(CORE))
from lanyue_reward_names import format_reward_rows, format_legacy_rewards

class RewardLogDetails(unittest.TestCase):
    def test_daily_and_weekly_activity_counters_have_distinct_names(self):
        from lanyue_reward_names import format_reward_rows, format_legacy_rewards
        from unittest.mock import patch
        rows = {"a": {"type":"coin","subType":"activePoint","describe":"活跃度"},
                "b": {"type":"coin","subType":"duelPoint","describe":"活跃度"}}
        with patch("lanyue_reward_names._table", side_effect=lambda name:rows if name=="ObjectType" else {}):
            self.assertEqual(format_reward_rows([{"type":"coin","subType":"activePoint","count":10},{"type":"coin","subType":"duelPoint","count":10}]),"今日活跃度×10、本周活跃度×10")
            self.assertEqual(format_legacy_rewards({"activePoint":10,"duelPoint":10}),"今日活跃度×10、本周活跃度×10")

    def test_named_receipts_aggregate_and_preserve_missing_quantity(self):
        tables={"Prop":{"101005001":{"name":"万能强化石"}},"ObjectType":{"1":{"type":"coin","subType":"spirit","describe":"灵魂"}}}
        with patch("lanyue_reward_names._table",side_effect=lambda n:tables.get(n,{})):
            rows=[{"type":"item","subType":101005001,"count":2},{"type":"item","subType":"101005001","count":3},{"type":"coin","subType":"spirit","count":100},{"type":"item","subType":"101005001","count":True}]
            self.assertEqual(format_reward_rows(rows),"灵魂×100、万能强化石×5；1项名称或数量明细暂缺")
            self.assertEqual(format_legacy_rewards({"101005001":5,"spirit":100}),"万能强化石×5、灵魂×100")
            self.assertIn("未识别奖励",format_legacy_rewards({"not-a-real-id":1}))
            self.assertIn("明细暂缺",format_reward_rows(None))
    def test_ambiguous_legacy_id_is_not_guessed(self):
        with patch("lanyue_reward_names._table",side_effect=lambda n:{"7":{"name":n}} if n in ("Prop","Rune") else {}):
            self.assertEqual(format_legacy_rewards({"7":2}),"未识别奖励（编号7）×2")

    def test_missing_reward_display_does_not_turn_verified_write_into_failure(self):
        from my_daily_execution import classify_task_output
        self.assertEqual(classify_task_output("[精英] 协议通关已核对；奖励："+format_reward_rows(None),1)["status"],"complete")
        self.assertEqual(classify_task_output("[精英] 结算失败；奖励："+format_reward_rows(None),1)["status"],"failed")
