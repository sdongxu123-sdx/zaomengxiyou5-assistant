"""v0.37 噩梦免费共享宝箱：离线假传输合约，不连接游戏服。"""
import contextlib
import copy
import io
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_nightmare_runner as nightmare


PREFIX = "scene.copyHandler."


class FakeNightmareFlow:
    uid = "nightmare-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.requests = []
        self.info = {
            "uid": self.uid,
            "_id": "nightmare-role",
            "dungeon": {
                "40010": {"passNum": 1},
                "40020": {"passNum": 0},
                "40100": {"passNum": 2},
            },
            "dungeonTreasure": {"1400200": {"remainCnt": 2}},
        }
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.active_mid = None
        self.create_reply = {
            "code": 200, "rnd": 123,
            "drops": [
                {"type": "coin", "subType": "exp", "dropIndex": 0},
                {"dropIndex": 5, "id": "first"},
                {"id": "second"},
            ],
        }
        self.finish_reply = {"code": 200}
        self.chest_reply = {
            "code": 200,
            "drop": [
                {"type": "coin", "subType": "exp", "dropIndex": 99},
                {"dropIndex": 2, "id": "r1"},
                {"dropIndex": 7, "id": "r2"},
            ],
        }
        self.reward_consumes = {}
        self.sync_reply = None
        self.cards_reply = {"code": 200, "items": ["one", "two", "three", "four"]}
        self.turn_reply = {"code": 200, "consume": [], "give": [{"subType": "gem", "count": 1}]}
        self.after_create_wallet = None
        self.after_finish_wallet = None
        self.after_finish_remain_delta = -1
        self.after_turn_wallet = None
        self.fail_finish = False

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def params(self, route):
        return [value for item, value in self.requests if item == route]

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == "connector.entryHandler.entry":
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": dict(self.wallet)}
        if route == PREFIX + "createSinglePlayerCopy":
            self.active_mid = params["mid"]
            if self.create_reply.get("code", 200) == 200 and not self.create_reply.get("error"):
                if self.after_create_wallet is not None:
                    self.wallet = dict(self.after_create_wallet)
            return copy.deepcopy(self.create_reply)
        if route == PREFIX + "syncDropInfo":
            return copy.deepcopy(self.sync_reply) if self.sync_reply is not None else {"code": 200}
        if route == PREFIX + "getDungeonTreasureDrop":
            return copy.deepcopy(self.chest_reply)
        if route == PREFIX + "getDungeonTreasureReward":
            reply = {"code": 200, "give": [{"id": "fixture-reward", "count": 1}],
                     "consume": copy.deepcopy(self.reward_consumes.get(params["i"], []))}
            return reply
        if route == PREFIX + "finishSingleCopy":
            if self.fail_finish:
                raise OSError("fixture transport lost after possible write")
            if self.finish_reply.get("code", 200) == 200 and not self.finish_reply.get("error"):
                rec = self.info["dungeonTreasure"]["1400200"]
                rec["remainCnt"] += self.after_finish_remain_delta
                if self.after_finish_wallet is not None:
                    self.wallet = dict(self.after_finish_wallet)
            return copy.deepcopy(self.finish_reply)
        if route == PREFIX + "getCard":
            return copy.deepcopy(self.cards_reply)
        if route == PREFIX + "turnCard":
            if self.turn_reply.get("code", 200) == 200 and not self.turn_reply.get("error"):
                if self.after_turn_wallet is not None:
                    self.wallet = dict(self.after_turn_wallet)
            return copy.deepcopy(self.turn_reply)
        raise AssertionError("unexpected fixture route: " + route)


def run_nightmare(flow, **overrides):
    options = dict(info=flow.info, record_index=0, mid=40010, flip="free", times=1)
    options.update(overrides)
    sleeps = []
    with contextlib.redirect_stdout(io.StringIO()):
        with patch.object(nightmare.random, "randint", return_value=77):
            result = nightmare.run_rounds(flow, sleep=sleeps.append, **options)
    return result, sleeps


class NightmareCatalogPolicyTests(unittest.TestCase):
    def test_catalog_and_engine_contract_keep_old_entry_closed(self):
        self.assertEqual(REAL_TASK_KEYS[-35:-9], ("RUN_ELITE_FREE", "RUN_ADVANCED_ELITE", "RUN_NIGHTMARE_FREE",
                                                "RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG",
                                                "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        self.assertNotIn("RUN_DEMON_TOWER", REAL_TASK_KEYS)
        task = TASKS["RUN_NIGHTMARE_FREE"]
        self.assertEqual(default_options("RUN_NIGHTMARE_FREE"),
                         {"stage": "auto", "flip": "free", "times": "1", "settle_seconds": 25, "round_ms": 1200})
        stage = task["options"][0]
        self.assertEqual(len(stage["choices"]), 28)
        self.assertEqual({c["value"] for c in stage["choices"]} - {"auto"},
                         {str(value) for value in nightmare.STAGES})
        self.assertEqual(stage["choices"][1], {"value": "40270", "label": "40270 七星殿", "description": ""})
        self.assertIn("自动选关", summarize_options(task, default_options("RUN_NIGHTMARE_FREE")))
        chosen = normalize_options("RUN_NIGHTMARE_FREE", {"stage": "40010", "flip": "none", "times": "2"})
        self.assertEqual(summarize_options(task, chosen), "昆仑宫 · 不翻牌 · 最多2次")
        free = normalize_options("RUN_NIGHTMARE_FREE", {"stage": "40100", "flip": "free", "times": "1"})
        self.assertEqual(summarize_options(task, free), "积雪泉 · 免费首翻 · 最多1次")
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        self.assertFalse(shown["RUN_NIGHTMARE_FREE"]["paid"])
        self.assertIn("RUN_NIGHTMARE_FREE", {row[0] for row in PURE_TASKS})

    def test_validate_maps_only_real_choices_and_keeps_old_nightmare_closed(self):
        engine = object.__new__(LegacyEngine)
        base = engine.validate(["RUN_NIGHTMARE_FREE"], {
            "RUN_NIGHTMARE_FREE": default_options("RUN_NIGHTMARE_FREE")})
        self.assertEqual((base["NIGHTMARE_FREE_MID"], base["NIGHTMARE_FREE_FLIP"], base["NIGHTMARE_FREE_TIMES"]),
                         (0, "free", 1))
        selected = engine.validate(["RUN_NIGHTMARE_FREE"], {
            "RUN_NIGHTMARE_FREE": {"stage": "40010", "flip": "none", "times": "2"}})
        self.assertEqual((selected["NIGHTMARE_FREE_MID"], selected["NIGHTMARE_FREE_FLIP"], selected["NIGHTMARE_FREE_TIMES"]),
                         (40010, "none", 2))
        for values, message in (
            ({"stage": "40015"}, "不在真实的噩梦副本列表"),
            ({"stage": True}, "不在真实的噩梦副本列表"),
            ({"flip": "paid"}, "只翻首张免费牌或不翻牌"),
            ({"flip": None}, "只翻首张免费牌或不翻牌"),
            ({"times": "0"}, "每批最多99轮"),
            ({"times": "100"}, "每批最多99轮"),
            ({"times": True}, "每批最多99轮"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                engine.validate(["RUN_NIGHTMARE_FREE"], {"RUN_NIGHTMARE_FREE": values})
        with self.assertRaisesRegex(ValueError, "尚未接入"):
            engine.validate(["RUN_DEMON_TOWER"], {"RUN_DEMON_TOWER": default_options("RUN_DEMON_TOWER")})

    def test_policy_uses_independent_adapter_not_old_nightmare_flags(self):
        module = types.SimpleNamespace(
            RUN_DEMON_TOWER=True, RUN_NIGHTMARE_FREE=False, RUN_RELIC_TREASURE=True,
            RUN_LIVENESS=True, NIGHTMARE_CARD_STRATEGY="dynamic",
            NIGHTMARE_FREE_ADAPTER=False,
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"])
                for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_NIGHTMARE_FREE"], rows), {"RUN_NIGHTMARE_FREE"})
        self.assertTrue(module.RUN_NIGHTMARE_FREE)
        self.assertTrue(module.NIGHTMARE_FREE_ADAPTER)
        for attr in ("RUN_DEMON_TOWER", "RUN_RELIC_TREASURE", "RUN_LIVENESS"):
            self.assertFalse(getattr(module, attr), attr)


class NightmareBehaviorTests(unittest.TestCase):
    def test_free_first_flip_one_round_checks_wallet_chest_and_shared_count(self):
        flow = FakeNightmareFlow()
        completed, sleeps = run_nightmare(flow)
        self.assertEqual((completed, sleeps), (1, [25, 1.2]))
        self.assertEqual(flow.info["dungeonTreasure"]["1400200"]["remainCnt"], 1)
        xor = 123 ^ 77
        self.assertEqual([route for route, _ in flow.requests], [
            "connector.entryHandler.entry", "connector.roleHandler.getUserInfo",
            PREFIX + "createSinglePlayerCopy", "connector.roleHandler.getUserInfo",
            PREFIX + "syncDropInfo", PREFIX + "syncDropInfo",
            PREFIX + "getDungeonTreasureDrop",
            PREFIX + "getDungeonTreasureReward", PREFIX + "getDungeonTreasureReward",
            PREFIX + "finishSingleCopy", "connector.roleHandler.getUserInfo",
            PREFIX + "getCard", PREFIX + "turnCard", "connector.roleHandler.getUserInfo",
            "connector.entryHandler.entry",
        ])
        self.assertEqual(flow.params(PREFIX + "createSinglePlayerCopy"), [{"mid": 40010, "rnd": 77}])
        self.assertEqual(flow.params(PREFIX + "syncDropInfo"), [
            {"index": (5 + 77) ^ xor, "key": 77 ^ 77},
            {"index": (2 + 77) ^ xor, "key": 77 ^ 77},
        ])
        self.assertEqual(flow.params(PREFIX + "getDungeonTreasureReward"), [{"i": 2}, {"i": 7}])
        self.assertEqual(flow.params(PREFIX + "finishSingleCopy"), [{
            "win": 1, "rnd": xor, "star": 3, "starInfo": 7,
            "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
            "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
        }])
        self.assertEqual(flow.params(PREFIX + "getCard"), [{}])
        self.assertEqual(flow.params(PREFIX + "turnCard"), [{}])
        self.assertFalse(any(word in route for route, _ in flow.requests
                             for word in ("sweep", "buy", "price", "ticket", "with")))

    def test_two_rounds_refresh_auto_highest_and_stop_at_zero(self):
        flow = FakeNightmareFlow()
        completed, sleeps = run_nightmare(flow, mid=0, flip="none", times=2)
        self.assertEqual((completed, sleeps), (2, [25, 1.2, 25, 1.2]))
        self.assertEqual([p["mid"] for p in flow.params(PREFIX + "createSinglePlayerCopy")], [40100, 40100])
        self.assertEqual(flow.count("connector.entryHandler.entry"), 3)
        self.assertEqual(flow.info["dungeonTreasure"]["1400200"]["remainCnt"], 0)
        self.assertEqual(flow.count(PREFIX + "turnCard"), 0)
        self.assertEqual(flow.count(PREFIX + "getCard"), 0)

    def test_one_remaining_runs_once_even_when_two_requested(self):
        flow = FakeNightmareFlow()
        flow.info["dungeonTreasure"]["1400200"]["remainCnt"] = 1
        completed, sleeps = run_nightmare(flow, mid=0, flip="none", times=2)
        self.assertEqual((completed, sleeps), (1, [25, 1.2]))
        self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)

    def test_unpassed_missing_exhausted_or_no_history_sends_no_write(self):
        cases = (
            {"mid": 40020, "remain": 2, "message": "尚未通关"},
            {"mid": 40030, "remain": 2, "message": "没有通关记录"},
            {"mid": 40010, "remain": 0, "message": "当前共享宝箱已用完"},
            {"mid": 0, "remain": 2, "message": "没有通关记录", "clear": True},
        )
        for case in cases:
            with self.subTest(case=case):
                flow = FakeNightmareFlow()
                if case.get("clear"):
                    flow.info["dungeon"] = {}
                flow.info["dungeonTreasure"]["1400200"]["remainCnt"] = case["remain"]
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    result = nightmare.run_rounds(flow, flow.info, 0, case["mid"], "free", 2, sleep=lambda _: None)
                self.assertEqual(result, 0)
                self.assertIn(case["message"], output.getvalue())
                self.assertEqual([route for route, _ in flow.requests], [
                    "connector.entryHandler.entry", "connector.roleHandler.getUserInfo"])

    def test_missing_or_malformed_shared_record_blocks_before_write(self):
        for value in (None, True, "2", -1):
            with self.subTest(value=value):
                flow = FakeNightmareFlow()
                if value is None:
                    del flow.info["dungeonTreasure"]
                else:
                    flow.info["dungeonTreasure"]["1400200"]["remainCnt"] = value
                with self.assertRaisesRegex(RuntimeError, "噩梦共享宝箱次数"):
                    run_nightmare(flow, times=2)
                self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 0)

    def test_rejected_start_or_finish_is_not_retried_or_counted(self):
        for attr, reply, expected_finish in (
            ("create_reply", {"code": 500, "error": "fixture start rejected"}, 0),
            ("finish_reply", {"code": 500, "error": "fixture finish rejected"}, 1),
        ):
            with self.subTest(attr=attr):
                flow = FakeNightmareFlow()
                setattr(flow, attr, reply)
                completed, sleeps = run_nightmare(flow, times=2)
                self.assertEqual((completed, sleeps), (0, [25] if attr == "finish_reply" else []))
                self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)
                self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), expected_finish)
                self.assertEqual(flow.info["dungeonTreasure"]["1400200"]["remainCnt"], 2)
                self.assertEqual(flow.count(PREFIX + "turnCard"), 0)

    def test_bad_rnd_or_wallet_change_blocks_settlement(self):
        flow = FakeNightmareFlow()
        flow.create_reply = {"code": 200}
        with self.assertRaisesRegex(RuntimeError, "缺少有效随机数"):
            run_nightmare(flow)
        self.assertEqual(flow.count(PREFIX + "syncDropInfo"), 0)
        self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), 0)
        flow = FakeNightmareFlow()
        flow.after_create_wallet = {"ticket": 88, "yuanbao": 70}
        with self.assertRaisesRegex(RuntimeError, "开局后点券或元宝变化"):
            run_nightmare(flow)
        self.assertEqual(flow.count(PREFIX + "syncDropInfo"), 0)
        self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), 0)

    def test_drop_chest_or_reward_failure_stops_without_settlement_or_resend(self):
        cases = (
            ("sync", lambda f: setattr(f, "sync_reply", {"code": 500, "error": "fixture drop"}), "场景掉落领取未成功"),
            ("chest-empty", lambda f: setattr(f, "chest_reply", {"code": 200, "drop": []}), "没有可核对的奖励列表"),
            ("chest-consume", lambda f: setattr(f, "chest_reply", {"code": 200, "consume": [{"count": 1}], "drop": [{"dropIndex": 0}]}), "共享宝箱读取出现消耗"),
            ("reward-consume", lambda f: setattr(f, "reward_consumes", {2: [{"type": "item", "subType": "101006501", "count": 1}]}), "共享宝箱领取出现消耗"),
        )
        for label, mutate, message in cases:
            with self.subTest(label=label):
                flow = FakeNightmareFlow()
                mutate(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_nightmare(flow, times=2)
                self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)
                self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), 0)
                self.assertEqual(flow.info["dungeonTreasure"]["1400200"]["remainCnt"], 2)

    def test_free_flip_rejects_any_positive_or_malformed_charge(self):
        cases = (
            ("not-four", "cards", {"code": 200, "items": ["one", "two", "three"]}, 0, "不是四张"),
            ("positive-key", "turn", {"code": 200, "consume": [{"type": "item", "count": 1}]}, 1, "免费首翻出现或疑似出现"),
            ("positive-other", "turn", {"code": 200, "consume": [{"type": "gem", "count": 1}]}, 1, "免费首翻出现或疑似出现"),
            ("negative", "turn", {"code": 200, "consume": [{"count": -1}]}, 1, "回包消耗数量格式异常"),
            ("bool", "turn", {"code": 200, "consume": [{"count": True}]}, 1, "回包消耗数量格式异常"),
            ("string", "turn", {"code": 200, "consume": [{"count": "1"}]}, 1, "回包消耗数量格式异常"),
        )
        for label, attribute, reply, expected_turns, message in cases:
            with self.subTest(label=label):
                flow = FakeNightmareFlow()
                if attribute == "cards":
                    flow.cards_reply = reply
                else:
                    flow.turn_reply = reply
                with self.assertRaisesRegex(RuntimeError, message):
                    run_nightmare(flow, times=2)
                self.assertEqual(flow.count(PREFIX + "turnCard"), expected_turns)
                self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)
                self.assertEqual(flow.count("connector.entryHandler.entry"), 1)

    def test_postchecks_for_remain_wallet_and_turn_charge_stop_before_retry(self):
        cases = (
            (lambda f: setattr(f, "after_finish_remain_delta", 0), "共享免费次数变化不符"),
            (lambda f: setattr(f, "after_finish_wallet", {"ticket": 88, "yuanbao": 70}), "结算后点券或元宝变化"),
            (lambda f: setattr(f, "after_turn_wallet", {"ticket": 87, "yuanbao": 77}), "翻牌后点券或元宝变化"),
        )
        for mutate, message in cases:
            with self.subTest(message=message):
                flow = FakeNightmareFlow()
                mutate(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_nightmare(flow, times=2)
                self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)
                self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), 1)
                if message == "结算后点券或元宝变化":
                    self.assertEqual(flow.count(PREFIX + "turnCard"), 0)

    def test_finish_transport_loss_halts_guard_without_resend(self):
        flow = FakeNightmareFlow()
        flow.fail_finish = True
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            run_nightmare(guard, flip="none", times=2)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count(PREFIX + "finishSingleCopy"), 1)
        self.assertEqual(flow.count(PREFIX + "createSinglePlayerCopy"), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request("connector.roleHandler.getUserInfo", {})
        self.assertEqual(len(flow.requests), count)

    def test_large_batch_still_stops_at_current_quota(self):
        flow = FakeNightmareFlow()
        completed,_ = run_nightmare(flow,times=99)
        self.assertEqual(completed,2)
        self.assertEqual(flow.count("scene.copyHandler.buyDungeonTreasureCnt"),0)

    def test_invalid_arguments_send_no_requests(self):
        cases = (
            {"record_index": True}, {"record_index": -1}, {"record_index": 8},
            {"mid": 40015}, {"mid": True}, {"mid": "40010"},
            {"flip": "paid"}, {"flip": "both"}, {"flip": None},
            {"times": 0}, {"times": 100}, {"times": True}, {"times": "1"},
            {"info": None},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                flow = FakeNightmareFlow()
                run_nightmare(flow, **overrides)
                self.assertEqual(flow.requests, [])


if __name__ == "__main__":
    unittest.main()
