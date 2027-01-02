"""v0.41 凶兽入侵：离线假传输合约，不连接游戏服。"""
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
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_beast_runner as beast


ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
SYNC = "scene.copyHandler.syncDropInfo"
FINISH = "scene.copyHandler.finishSingleCopy"
KEY = "RUN_BEAST_INVASION"
REWARD = "987654"
CLIENT_RND = 4444
SERVER_RND = 31337


def stage(mid, name, chance, probability, total=40, magic_disabled=False):
    return {"mid": mid, "name": name, "chance": chance, "probability": probability,
            "monster": "m-%d" % mid, "monster_total": total, "magic_disabled": magic_disabled}


STAGES = (stage(100, "测试甲", 0.15, 0.30, 36),
          stage(200, "测试乙", 0.26, 0.96, 48),
          stage(210, "测试丙", 0.26, 0.96, 40, True))
POLICY = {"daily_max": 3, "reward": REWARD, "activity_id": 2093, "stages": STAGES}


class FakeBeastFlow:
    uid = "beast-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, count=0, passed=(100, 200), limit=3):
        self.count_value = count
        self.limit = limit
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": self.uid, "_id": "beast-role",
            "dungeon": {str(mid): {"passNum": 2} for mid in passed},
            "everyDaySetting": {"dungeonActivityCnt": count},
        }
        self.drops = [
            {"type": "item", "subType": REWARD, "count": 1,
             "dropIndex": 0, "monsterId": "m-200", "index": 1},
        ]
        self.requests = []
        self.halted = False
        self.create_error = None
        self.server_rnd = SERVER_RND
        self.create_transport_fail = False
        self.wallet_after_create = None
        self.sync_replies = []
        self.sync_default_consumes = None
        self.sync_wallet_after = None
        self.sync_transport_fail = False
        self.finish_error = None
        self.finish_transport_fail = False
        self.finish_wallet_after = None
        self.finish_delta = "auto"
        self.success_syncs = 0
        self._attempt_gain = 0
        self.reward_gains = None
        self.entry_mutator = None

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def params(self, route):
        return [value for item, value in self.requests if item == route]

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("fixture halted; request forbidden")
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            self.info["everyDaySetting"]["dungeonActivityCnt"] = self.count_value
            reply = {"code": 200, "info": copy.deepcopy(self.info)}
            if self.entry_mutator is not None:
                self.entry_mutator(reply)
            return reply
        if route == WALLET:
            return {"code": 200, "user": dict(self.wallet)}
        if route == CREATE:
            self._attempt_gain = 0
            if self.create_transport_fail:
                raise OSError("fixture create response lost")
            if self.create_error is not None:
                return {"code": 500, "error": self.create_error}
            if self.wallet_after_create is not None:
                self.wallet = dict(self.wallet_after_create)
            return {"code": 200, "rnd": self.server_rnd, "drops": copy.deepcopy(self.drops)}
        if route == SYNC:
            if self.sync_transport_fail:
                raise OSError("fixture sync response lost")
            index = self.success_syncs
            if index < len(self.sync_replies):
                reply = copy.deepcopy(self.sync_replies[index])
            else:
                reply = {"code": 200, "give": [{"type": "item", "subType": REWARD, "count": 1}]}
            if reply.get("code") == 200 and not reply.get("error"):
                gains = self.reward_gains or [1] * 100
                self._attempt_gain += gains[min(index, len(gains) - 1)]
                self.success_syncs += 1
                if self.sync_wallet_after is not None:
                    self.wallet = dict(self.sync_wallet_after)
            if self.sync_default_consumes is not None:
                reply["consume"] = copy.deepcopy(self.sync_default_consumes)
            return reply
        if route == FINISH:
            if self.finish_transport_fail:
                self.count_value += self._attempt_gain
                raise OSError("fixture finish response lost after possible settlement")
            if self.finish_error is not None:
                return {"code": 500, "error": self.finish_error}
            if self.finish_wallet_after is not None:
                self.wallet = dict(self.finish_wallet_after)
            delta = self._attempt_gain if self.finish_delta == "auto" else self.finish_delta
            self.count_value += delta
            return {"code": 200}
        raise AssertionError("unexpected fixture route: " + route)


def run_beast(flow, stage_selected=0, attempts=1, policy=POLICY, **overrides):
    sleeps = []
    with contextlib.redirect_stdout(io.StringIO()), patch("activity_availability.require_open"), \
            patch.object(beast.time, "sleep", side_effect=sleeps.append):
        result = beast.run(flow, flow.info, 0, stage_selected, attempts,
                           policy=policy, sleep=sleeps.append, **overrides)
    return result, sleeps


def random_context(randoms=None):
    return (patch.object(beast.random, "randint", side_effect=randoms or [CLIENT_RND, 111, 222]),
            patch.object(beast.random, "triangular", return_value=123),
            patch.object(beast.random, "choice", return_value=3))


class BeastCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_current_official_candidates_and_safe_defaults(self):
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[-32:-9],
                         ("RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER",
                         "RUN_ANCIENT_FORMULA", KEY, "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS[KEY]
        self.assertEqual(task["label"], task["original_name"])
        self.assertEqual(task["label"], "凶兽入侵 · 免费主线寻宝箱")
        self.assertEqual(task["group_id"], "limited-events")
        self.assertFalse(task["paid"])
        self.assertEqual(default_options(KEY), {"stage": "auto", "attempts": "6", "pickup_seconds": 5, "round_ms": 1200})
        stage_options, attempt_options, timing, round_timing = task["options"]
        self.assertEqual(timing["key"], "pickup_seconds")
        self.assertEqual(len(stage_options["choices"]), 39)
        self.assertEqual(len(attempt_options["choices"]), 12)
        self.assertEqual(stage_options["choices"][1]["value"], "13")
        self.assertEqual(stage_options["choices"][-1]["value"], "54")
        self.assertIn("15%×30%=4.5%", stage_options["choices"][1]["description"])
        self.assertIn("14%×34%=4.76%", stage_options["choices"][-1]["description"])
        self.assertEqual(summarize_options(task, normalize_options(KEY)),
                         "自动择优 · 最多6场 · 只捡凶兽宝箱")
        chosen = normalize_options(KEY, {"stage": "47", "attempts": "9"})
        self.assertEqual(summarize_options(task, chosen), "琅环宝籍院 · 最多9场 · 只捡凶兽宝箱")
        self.assertIn(KEY, {row["key"] for row in public_catalog()["tasks"]})

    def test_derived_policy_matches_current_config_and_catalog(self):
        policy = beast._policy()
        self.assertEqual((policy["daily_max"], policy["reward"], policy["activity_id"]),
                         (3, "101098087", 2093))
        self.assertEqual(len(policy["stages"]), 38)
        # 49 以后有出现率为 0 的同期占位行，不当作可刷候选。
        self.assertEqual([row["mid"] for row in policy["stages"] if row["mid"] >= 49], [51, 54])
        choices = TASKS[KEY]["options"][0]["choices"][1:]
        self.assertEqual({str(row["mid"]) for row in policy["stages"]}, {row["value"] for row in choices})
        for row, choice in zip(sorted(policy["stages"], key=lambda r: r["mid"]), choices):
            self.assertEqual(row["name"], choice["label"].split(" ", 1)[1].split("（", 1)[0])
            self.assertEqual(round(row["chance"] * 100), int(choice["label"].split("出现", 1)[1].split("%", 1)[0]))
            self.assertEqual(round(row["probability"] * 100), int(choice["label"].split("掉率", 1)[1].split("%", 1)[0]))

    def test_validate_only_accepts_official_stage_and_bounded_attempts(self):
        engine = object.__new__(LegacyEngine)
        default = engine.validate([KEY], {})
        self.assertEqual((default["BEAST_TARGET_MID"], default["BEAST_ATTEMPTS"]), (0, 6))
        chosen = engine.validate([KEY], {KEY: {"stage": "47", "attempts": "12"}})
        self.assertEqual((chosen["BEAST_TARGET_MID"], chosen["BEAST_ATTEMPTS"]), (47, 12))
        auto = engine.validate([KEY], {KEY: {"stage": "auto", "attempts": "1"}})
        self.assertEqual((auto["BEAST_TARGET_MID"], auto["BEAST_ATTEMPTS"]), (0, 1))
        for values, message in (
            ({"stage": "49"}, "不在本期官方普通主线候选列表"),
            ({"stage": 47}, "不在本期官方普通主线候选列表"),
            ({"stage": True}, "不在本期官方普通主线候选列表"),
            ({"attempts": "0"}, "须为正整数"),
            ({"attempts": "2147483648"}, "须为正整数"),
            ({"attempts": 6}, "须为正整数"),
            ({"attempts": True}, "须为正整数"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                engine.validate([KEY], {KEY: values})

    def test_policy_enables_only_strict_adapter_and_disables_paid_switches(self):
        module = types.SimpleNamespace(RUN_BEAST_INVASION=False, RUN_ELITE=True,
                                       BEAST_INVASION_ADAPTER=False, NIGHTMARE_CARD_PAID=True)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, [KEY], rows), {KEY})
        self.assertTrue(module.RUN_BEAST_INVASION)
        self.assertTrue(module.BEAST_INVASION_ADAPTER)
        self.assertFalse(module.RUN_ELITE)
        self.assertFalse(module.NIGHTMARE_CARD_PAID)
        self.assertEqual(module.PAID_CONFIRM_BITS, "000")


class BeastBehaviorTests(unittest.TestCase):
    def test_auto_picks_highest_expected_candidate_and_only_picks_matching_reward(self):
        flow = FakeBeastFlow(passed=(100, 200))
        flow.drops = [
            {"type": "exp", "subType": REWARD, "count": 99},
            {"type": "item", "subType": "ordinary", "count": 9},
            {"type": "item", "subType": REWARD, "count": 2, "dropIndex": 7, "monsterId": "x", "index": 1},
            {"type": "item", "subType": REWARD, "count": 1, "monsterId": "y", "index": 2},
        ]
        flow.reward_gains = [2, 1]
        ctx = random_context()
        with ctx[0], ctx[1], ctx[2]:
            picked, sleeps = run_beast(flow, attempts=2)
        # 200 的 26%×96% 高于 100；210 未通关不可选。单场恰拾 3 个到上限，不发第二场。
        self.assertEqual(picked, 3)
        self.assertEqual(sleeps, [5])
        self.assertEqual(flow.params(CREATE), [{"mid": 200, "rnd": CLIENT_RND}])
        xor = SERVER_RND ^ CLIENT_RND
        self.assertEqual(flow.params(SYNC), [
            {"index": (7 + 111) ^ xor, "key": 111 ^ CLIENT_RND},
            {"index": (3 + 222) ^ xor, "key": 222 ^ CLIENT_RND},
        ])
        self.assertEqual(flow.params(FINISH), [{
            "win": 1, "rnd": xor, "star": 3, "starInfo": 7,
            "maxCombo": 123, "killMonsterCnt": 48, "useMagicWeaponCnt": 3, "useBossCardCnt": 0,
        }])
        self.assertEqual((flow.count(ENTRY), flow.count(WALLET)), (2, 5))
        self.assertEqual(flow.count_value, 3)
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        states = __import__("activity_availability").availability_snapshot()
        self.assertEqual(states[KEY]["status"], "open")
        self.assertEqual(states[KEY]["id"], 2093)

    def test_explicit_stage_and_multiple_rounds_recheck_every_settlement(self):
        flow = FakeBeastFlow(passed=(100, 200), limit=3)
        ctx = random_context([CLIENT_RND, 111, 5555, 222])
        with ctx[0], ctx[1], ctx[2]:
            picked, sleeps = run_beast(flow, stage_selected=100, attempts=2)
        self.assertEqual(picked, 2)
        self.assertEqual((flow.count_value, flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)),
                         (2, 2, 2, 2))
        self.assertEqual(sleeps, [5, 1.2, 5])
        self.assertEqual(flow.count(ENTRY), 3)
        self.assertEqual(flow.count(WALLET), 7)
        xor1, xor2 = SERVER_RND ^ CLIENT_RND, SERVER_RND ^ 5555
        self.assertEqual(flow.params(SYNC), [
            {"index": (0 + 111) ^ xor1, "key": 111 ^ CLIENT_RND},
            {"index": (0 + 222) ^ xor2, "key": 222 ^ 5555},
        ])
        self.assertEqual([row["rnd"] for row in flow.params(FINISH)], [xor1, xor2])
        self.assertTrue(all(row["mid"] == 100 for row in flow.params(CREATE)))
        self.assertTrue(all(row["killMonsterCnt"] == 36 for row in flow.params(FINISH)))

    def test_disabled_magic_weapon_reports_zero_magic_uses(self):
        flow = FakeBeastFlow(passed=(210,))
        with patch.object(beast.random, "randint", side_effect=[CLIENT_RND, 111]), \
                patch.object(beast.random, "triangular", return_value=88), \
                patch.object(beast.random, "choice", side_effect=AssertionError("不应抽取法宝次数")):
            picked, _ = run_beast(flow, policy={**POLICY, "stages": (STAGES[2],)})
        self.assertEqual(picked, 1)
        finish = flow.params(FINISH)[0]
        self.assertEqual((finish["killMonsterCnt"], finish["useMagicWeaponCnt"], finish["maxCombo"]),
                         (40, 0, 88))

    def test_skip_without_eligible_passed_or_free_quota_makes_no_game_write(self):
        for count, passed, stage_value in ((0, (), 0), (0, (100,), 200), (3, (200,), 0)):
            with self.subTest(count=count, passed=passed, stage=stage_value):
                flow = FakeBeastFlow(count=count, passed=passed)
                picked, sleeps = run_beast(flow, stage_selected=stage_value, attempts=2)
                self.assertEqual((picked, sleeps), (0, []))
                self.assertEqual([route for route, _ in flow.requests], [ENTRY])

    def test_missing_daily_counter_is_zero_but_malformed_counter_stops_before_writes(self):
        flow = FakeBeastFlow()
        def without_zero(reply):
            if flow.count_value == 0:
                reply["info"]["everyDaySetting"] = {}
        flow.entry_mutator = without_zero
        with patch.object(beast.random, "randint", side_effect=[CLIENT_RND, 111]), \
                patch.object(beast.random, "triangular", return_value=123), \
                patch.object(beast.random, "choice", return_value=2):
            picked, _ = run_beast(flow)
        self.assertEqual(picked, 1)
        for bad in (-1, True, "1", None, 1.5):
            with self.subTest(bad=bad):
                flow = FakeBeastFlow()
                flow.entry_mutator = lambda reply, value=bad: reply["info"]["everyDaySetting"].__setitem__("dungeonActivityCnt", value)
                with self.assertRaisesRegex(RuntimeError, "活动计数格式异常"):
                    run_beast(flow)
                self.assertEqual([route for route, _ in flow.requests], [ENTRY])

    def test_invalid_arguments_make_no_requests(self):
        for stage_value, attempts, slot, info in (
            (49, 1, 0, None), (True, 1, 0, None), ("200", 1, 0, None),
            (0, 0, 0, None), (0, 2147483648, 0, None), (0, True, 0, None), (0, "1", 0, None),
            (0, 1, -1, None), (0, 1, 8, None), (0, 1, True, None), (0, 1, 0, []),
        ):
            with self.subTest(stage=stage_value, attempts=attempts, slot=slot, info=info):
                flow = FakeBeastFlow()
                with patch.object(beast.time, "sleep") as sleeper:
                    with self.assertRaises(ValueError):
                        beast.run(flow, flow.info if info is None else info, slot,
                                  stage_value, attempts, policy=POLICY, sleep=sleeper)
                self.assertEqual(flow.requests, [])

    def test_create_error_or_lost_reply_stops_without_retry_or_finish(self):
        for attr, value in (("create_error", "拒绝"), ("create_transport_fail", True),
                            ("server_rnd", None), ("server_rnd", True)):
            with self.subTest(attr=attr, value=value):
                flow = FakeBeastFlow()
                setattr(flow, attr, value)
                with self.assertRaises((RuntimeError, OSError)):
                    run_beast(flow, attempts=2)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 0, 0))

    def test_pickup_failure_consumption_or_wallet_change_stops_before_finish(self):
        cases = (
            ({"sync_replies": [{"code": 500, "error": "背包满"}]}, "领取未成功"),
            ({"sync_replies": [{"code": 200, "consume": [{"subType": "ticket", "count": 1}]}]}, "消耗"),
            ({"sync_wallet_after": {"ticket": 87, "yuanbao": 77}}, "点券或元宝"),
            ({"wallet_after_create": {"ticket": 88, "yuanbao": 78}}, "点券或元宝"),
        )
        for attrs, message in cases:
            with self.subTest(attrs=attrs):
                flow = FakeBeastFlow()
                for name, value in attrs.items():
                    setattr(flow, name, value)
                with self.assertRaises(RuntimeError) as raised:
                    run_beast(flow, attempts=2)
                if message:
                    self.assertIn(message, str(raised.exception))
                self.assertEqual((flow.count(CREATE), flow.count(FINISH)), (1, 0))
                self.assertLessEqual(flow.count(WALLET), 3)
                self.assertEqual(flow.count_value, 0)

    def test_pickup_transport_loss_or_malformed_drop_never_finishes_or_retries(self):
        for attrs in ({"sync_transport_fail": True},
                      {"drops": {"not": "a list"}},
                      {"drops": [{"type": "item", "subType": REWARD, "dropIndex": -1}]},
                      {"drops": [{"type": "item", "subType": REWARD, "count": True}]},
                      {"drops": [{"type": "item", "subType": REWARD, "count": 0}]}):
            with self.subTest(attrs=attrs):
                flow = FakeBeastFlow()
                for name, value in attrs.items():
                    setattr(flow, name, value)
                ctx = random_context()
                with ctx[0], ctx[1], ctx[2]:
                    with self.assertRaises((RuntimeError, OSError)):
                        run_beast(flow, attempts=2)
                self.assertEqual((flow.count(CREATE), flow.count(FINISH)), (1, 0))
                self.assertLessEqual(flow.count(SYNC), 1)
                self.assertEqual(flow.count_value, 0)

    def test_failed_settlement_or_unconfirmed_count_stops_without_fallback_or_second_round(self):
        for attrs, message, entries in (
            ({"finish_error": "未满足条件"}, "结算未成功", 1),
            ({"finish_transport_fail": True}, "possible settlement", 1),
            ({"finish_delta": 0}, "活动计数与已拾取宝箱不一致", 2),
            ({"finish_delta": 2}, "活动计数与已拾取宝箱不一致", 2),
            ({"finish_wallet_after": {"ticket": 87, "yuanbao": 77}}, "点券或元宝", 1),
        ):
            with self.subTest(attrs=attrs):
                flow = FakeBeastFlow()
                for name, value in attrs.items():
                    setattr(flow, name, value)
                with patch.object(beast.random, "randint", side_effect=[CLIENT_RND, 111, 222, 333]), \
                        patch.object(beast.random, "triangular", return_value=123), \
                        patch.object(beast.random, "choice", return_value=2):
                    with self.assertRaises((RuntimeError, OSError)) as raised:
                        run_beast(flow, attempts=2)
                self.assertIn(message, str(raised.exception))
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 1, 1))
                self.assertEqual(flow.count(ENTRY), entries)

    def test_normal_empty_drop_list_still_settles_but_never_claims_fake_progress(self):
        flow = FakeBeastFlow(count=1)
        flow.drops = []
        with patch.object(beast.random, "randint", side_effect=[CLIENT_RND]), \
                patch.object(beast.random, "triangular", return_value=123), \
                patch.object(beast.random, "choice", return_value=2):
            picked, sleeps = run_beast(flow, attempts=1)
        self.assertEqual((picked, sleeps), (0, [5]))
        self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 0, 1))
        self.assertEqual(flow.count_value, 1)
        self.assertEqual(flow.params(FINISH)[0]["killMonsterCnt"], 48)

    def test_task_flow_treats_lost_finish_and_paid_consume_as_fatal_and_blocks_followups(self):
        for attrs in ({"finish_transport_fail": True},
                      {"sync_replies": [{"code": 200, "consume": [{"subType": "ticket", "count": 1}]}]}):
            with self.subTest(attrs=attrs):
                flow = FakeBeastFlow()
                for name, value in attrs.items():
                    setattr(flow, name, value)
                guard = TaskFlow(flow, {}, flow.uid)
                with contextlib.redirect_stdout(io.StringIO()), \
                        patch("activity_availability.require_open"), \
                        patch.object(beast.random, "randint", side_effect=[CLIENT_RND, 111]), \
                        patch.object(beast.random, "triangular", return_value=123), \
                        patch.object(beast.random, "choice", return_value=2):
                    with self.assertRaises(BatchFatal):
                        beast.run(guard, flow.info, 0, 0, 2, policy=POLICY, sleep=lambda _: None)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(CREATE), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(WALLET, {})
                self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
