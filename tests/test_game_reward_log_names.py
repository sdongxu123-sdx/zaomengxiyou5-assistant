"""游戏名称/奖励日志：官方本地配置与零网络假传输。"""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from test_nightmare_free_task import FakeNightmareFlow, PREFIX, nightmare
from test_arena_battle_batch import FakeArenaFlow, run_fake
import test_weekly_free_batch as weekly_fixture
from lanyue_reward_names import reward_counts, format_counts, reward_name, stage_name, tower_layer_name


class OfficialRewardLogTests(unittest.TestCase):
    def test_exact_official_labels_and_unknowns(self):
        self.assertEqual(stage_name(40270), "七星殿")
        self.assertEqual(reward_name("coin", "arenaMoney"), "竞技币")
        self.assertEqual(reward_name("coin", "petArenaMoney"), "斗宠积分")
        self.assertEqual(reward_name("item", "101026006"), "符魂")
        self.assertEqual(reward_name("rune", "210010017"), "少阴·天市符")
        self.assertEqual(tower_layer_name(16), "第151–155层")
        self.assertEqual(reward_name("item", "unknown-fixture"), "未识别奖励（item:unknown-fixture）")
        rows = [{"type":"item", "subType":"101026006", "count":2},
                {"type":"item", "subType":101026006, "count":3},
                {"type":"item", "subType":101026006, "count":True},
                {"type":"item", "subType":101026006},
                {"type":"coin", "subType":"exp", "count":10000}]
        self.assertEqual(format_counts(reward_counts(rows)), "符魂×5")

    def test_nightmare_stage_and_receipt_names_not_number_of_drop_rows(self):
        class NamedFlow(FakeNightmareFlow):
            def request(self, route, params):
                reply = super().request(route, params)
                if route == PREFIX + "getDungeonTreasureReward":
                    if params["i"] == 2:
                        reply["give"] = [{"type":"item","subType":"101098001","count":3},
                                         {"type":"item","subType":"101098001","count":2}]
                    else:
                        reply.pop("give")  # acknowledged listed row, no duplicate give fields
                return reply
        f = NamedFlow()
        f.info["dungeon"]["40270"] = {"passNum": 1}
        f.create_reply["drops"] = [{"dropIndex": 1, "type":"coin", "subType":"exp", "count":99},
                                    {"dropIndex": 2, "type":"item", "subType":"101018001", "count":1}]
        f.sync_reply = {"code":200,"give":[{"type":"item","subType":"101018001","count":1}]}
        f.chest_reply["drop"] = [{"dropIndex": 2, "type":"item","subType":"101098001","count":5},
                                   {"dropIndex": 7, "type":"item","subType":"101026006","count":14}]
        f.turn_reply["give"] = [{"type":"coin","subType":"arenaMoney","count":1000}]
        out = io.StringIO()
        with redirect_stdout(out):
            result = nightmare.run_rounds(f, f.info, 0, 40270, "free", 1, sleep=lambda _:None)
        self.assertEqual(result, 1)
        text = out.getvalue()
        self.assertIn("[噩梦·七星殿]", text)
        self.assertIn("宝箱奖励：1级宝石盒×5", text)
        self.assertIn("宝箱列表确认领取：符魂×14", text)
        self.assertIn("场景拾取：仙织革×1", text)
        self.assertIn("免费首翻：竞技币×1000", text)
        self.assertNotIn("经验×", text)

    def test_competition_currency_matches_game_wallet(self):
        for kind, currency in (("arena", "竞技币"), ("petArena", "斗宠积分")):
            f = FakeArenaFlow(kind, used=9, enrolled=False)
            f.gain = 1000
            result, _, out = run_fake(f)
            self.assertEqual(result["gain_money"], 1000)
            self.assertIn(currency + " +1000", out)
            self.assertNotIn("新增币", out)

    def test_tower_real_level_range_and_named_awards(self):
        mat, rune = "101026006", "210010017"
        policy = {"layers": {str(i): {"items": {mat:0}, "runes":frozenset({rune}),
                                             "required_runes":5} for i in range(1,17)}}
        with patch.object(weekly_fixture,"MAT",mat), patch.object(weekly_fixture,"RUNE",rune):
            f = weekly_fixture.FakeTowerFlow(count=1)
            f.info["demonTower"]["cur"]["layer"] = 16
            f.info["demonTower"]["bestRecord"]["layer"] = 16
            out = io.StringIO()
            with redirect_stdout(out):
                result = weekly_fixture.weekly.run_tower(f,f.info,0,1,policy=policy,sleep=lambda _:None)
        self.assertEqual(result["completed"], 1)
        self.assertIn("[镇妖塔·第151–155层]", out.getvalue())
        self.assertIn("少阴·天市符×5", out.getvalue())
        self.assertIn("符魂×5", out.getvalue())
