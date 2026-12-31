"""v0.44 三项纯领奖：离线验证一次提交、到账核对、零写跳过与停止边界。"""
import copy
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue import catalog
from lanyue.catalog import TASKS, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_reward_claim_runner as reward

ARENA = "RUN_ARENA_REWARD"
PET = "RUN_PET_ARENA_REWARD"
WISH = "RUN_WISH_POOL_REWARD"
KEYS = (ARENA, PET, WISH)
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
POOL = "scene.activityHandler.getWishPoolInfo"
CLAIM_ARENA = "scene.arenaHandler.getReward"
CLAIM_PET = "scene.petArenaHandler.getReward"
CLAIM_WISH = "scene.activityHandler.getWishReward"
WRITES = (CLAIM_ARENA, CLAIM_PET, CLAIM_WISH)


class FakeRewardFlow:
    uid = "reward-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": self.uid, "_id": "reward-role",
            "everyWeekSetting": {
                "arenaSetting": {"rewardTime": 0, "week": "w1"},
                "petArenaSetting": {"rewardTime": 0, "week": "w1"},
                "wish": {"wish_prev": {"pos": {"3": 2}}},
            },
            "arenaMoney": 10, "petArenaMoney": 20,
            "bag": {"item": {
                "a": {"id": "itemA", "count": 1},
                "b": {"id": "itemB", "count": 4},
            }},
        }
        self.requests = []
        self.halted = False
        self.errors = {}
        self.consume = {}
        self.last_key = "wish_prev"
        self.reward_mutator = None

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def writes(self):
        return sum(self.count(route) for route in WRITES)

    def fail(self, name):
        kind = self.errors.get(name)
        if kind == "transport":
            raise OSError("fixture response lost: " + name)
        if kind == "malformed":
            return []
        if kind == "code":
            return {"code": 500, "error": "fixture failure"}
        return None

    def default_claim(self, name, reply):
        weekly = self.info["everyWeekSetting"]
        if name == "arena":
            weekly["arenaSetting"]["rewardTime"] = 1700000000000
            self.info["arenaMoney"] += 5
            self.info["bag"]["item"]["a"]["count"] += 2
        elif name == "pet":
            weekly["petArenaSetting"]["rewardTime"] = 1700000000000
            self.info["petArenaMoney"] += 7
            self.info["bag"]["item"]["b"]["count"] += 1
        else:
            weekly["wish"]["wish_prev"]["reward"] = {"fixture": True}
        return reply

    def claim(self, name, reply):
        changed = self.default_claim(name, reply)
        if self.reward_mutator is not None:
            changed = self.reward_mutator(name, self, changed)
        return changed

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            failed = self.fail("entry")
            if failed is not None:
                return failed
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            failed = self.fail("wallet")
            if failed is not None:
                return failed
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if route == POOL:
            failed = self.fail("pool")
            if failed is not None:
                return failed
            return {"code": 200, "lastKey": self.last_key, "curKey": "wish_cur"}
        names = {CLAIM_ARENA: "arena", CLAIM_PET: "pet", CLAIM_WISH: "wish"}
        if route not in names:
            raise AssertionError("unexpected route: " + route)
        name = names[route]
        failed = self.fail(name)
        if failed is not None:
            return failed
        reply = {"code": 200}
        if name == "arena":
            reply.update(give=[{"type": "coin", "subType": "arenaMoney", "count": 5},
                               {"type": "item", "subType": "itemA", "count": 2}], arenaMoney=5)
        elif name == "pet":
            reply.update(give=[{"type": "coin", "subType": "petArenaMoney", "count": 7},
                               {"type": "item", "subType": "itemB", "count": 1}], petArenaMoney=7)
        if name in self.consume:
            reply["consume"] = copy.deepcopy(self.consume[name])
        return self.claim(name, reply)


def invoke(flow, key):
    fn = {ARENA: reward.claim_arena, PET: reward.claim_pet_arena, WISH: reward.claim_wish}[key]
    with redirect_stdout(io.StringIO()):
        return fn(flow, flow.info, 0)


class RewardCatalogTests(unittest.TestCase):
    def test_catalog_batch_reuses_three_real_keys_without_new_options(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS.index(ARENA), REAL_TASK_KEYS.index("RUN_FOREST") + 1)
        self.assertEqual(REAL_TASK_KEYS[-24:-9],
                         ("RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        for key, label, summary in (
            (ARENA, "竞技场 · 仅领上届奖励", "只领上届奖励 · 不报名不挑战"),
            (PET, "斗宠大会 · 仅领上届奖励", "只领上届奖励 · 不报名不挑战"),
            (WISH, "许愿池 · 仅领上期奖励", "只领上期奖励 · 不参与本期许愿"),
        ):
            task = TASKS[key]
            self.assertEqual((task["label"], task["original_name"], task["short_summary"]), (label, label, summary))
            self.assertFalse(task["paid"])
            self.assertEqual(task["options"], [])
            self.assertEqual(normalize_options(key, {}), {})
            self.assertEqual(summarize_options(task, {}), summary)
            self.assertIn(key, {row[0] for row in PURE_TASKS})
            rules = "\n".join(task["rules"])
            for phrase in ("不购买", "不重发", "点券和元宝"):
                self.assertIn(phrase, rules)

    def test_engine_accepts_batch_and_policy_only_arms_own_adapter(self):
        engine = object.__new__(LegacyEngine)
        config = engine.validate(list(KEYS), {})
        self.assertEqual(config["ARENA_PAID_EXTRA_TIMES"], 0)
        self.assertEqual(config["PET_ARENA_PAID_EXTRA_TIMES"], 0)
        module = types.SimpleNamespace(RUN_ARENA_REWARD=True, RUN_PET_ARENA_REWARD=True,
                                       RUN_WISH_POOL_REWARD=True, REWARD_CLAIM_ADAPTER=False)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, list(KEYS), rows), set(KEYS))
        self.assertTrue(module.REWARD_CLAIM_ADAPTER)
        self.assertTrue(all(getattr(module, key) for key in KEYS))
        other = types.SimpleNamespace(RUN_ARENA_REWARD=True, REWARD_CLAIM_ADAPTER=True)
        configure(other, [ARENA], rows)
        self.assertTrue(other.REWARD_CLAIM_ADAPTER)
        other2 = types.SimpleNamespace(REWARD_CLAIM_ADAPTER=True)
        configure(other2, ["RUN_FOREST"], rows)
        self.assertFalse(other2.REWARD_CLAIM_ADAPTER)


class ArenaFamilyTests(unittest.TestCase):
    def test_both_families_only_claim_once_and_verify_currency_and_items(self):
        for key, route, field, item, coin in (
            (ARENA, CLAIM_ARENA, "arenaMoney", "itemA", 5),
            (PET, CLAIM_PET, "petArenaMoney", "itemB", 7),
        ):
            with self.subTest(key=key):
                flow = FakeRewardFlow()
                before = flow.info[field]
                result = invoke(flow, key)
                self.assertEqual(result, {"status": "claimed", "coin_delta": coin, "item_kinds": 1})
                self.assertEqual(flow.writes(), 1)
                self.assertEqual(flow.count(route), 1)
                self.assertEqual(flow.info[field], before + coin)
                self.assertEqual([name for name, _ in flow.requests],
                                 [ENTRY, WALLET, route, WALLET, ENTRY])
                self.assertTrue(all(params == {} for name, params in flow.requests if name != ENTRY))

    def test_already_claimed_or_missing_marker_never_writes(self):
        for key, section in ((ARENA, "arenaSetting"), (PET, "petArenaSetting")):
            for marker, expected in ((1700000000000, "already_claimed"), (None, "needs_check")):
                with self.subTest(key=key, expected=expected):
                    flow = FakeRewardFlow()
                    setting = flow.info["everyWeekSetting"][section]
                    if marker is None:
                        del setting["rewardTime"]
                    else:
                        setting["rewardTime"] = marker
                    self.assertEqual(invoke(flow, key), {"status": expected})
                    self.assertEqual(flow.writes(), 0)
                    self.assertEqual([name for name, _ in flow.requests], [ENTRY])

    def test_invalid_marker_halts_before_wallet_or_write(self):
        for bad in (-1, True, "0", 1.0):
            with self.subTest(bad=bad):
                flow = FakeRewardFlow()
                flow.info["everyWeekSetting"]["petArenaSetting"]["rewardTime"] = bad
                with self.assertRaisesRegex(RuntimeError, "领奖时间字段异常"):
                    invoke(flow, PET)
                self.assertEqual(flow.writes(), 0)
                self.assertEqual(flow.count(WALLET), 0)
                self.assertTrue(flow.halted)

    def test_reply_and_state_anomalies_stop_without_retry(self):
        cases = {}
        cases["positive consume"] = lambda n, f, r: (r.update(consume=[{"subType": "ticket", "count": 1}]), r)[1]
        cases["negative consume"] = lambda n, f, r: (r.update(consume=[{"count": -1}]), r)[1]
        cases["wallet changes"] = lambda n, f, r: (f.wallet.update(ticket=89), r)[1]
        cases["missing give"] = lambda n, f, r: (r.pop("give"), r)[1]
        cases["malformed give row"] = lambda n, f, r: (r.update(give=["bad"]), r)[1]
        cases["unknown reward type"] = lambda n, f, r: (r["give"].append({"type": "exp", "subType": "x", "count": 1}), r)[1]
        cases["unknown coin"] = lambda n, f, r: (r["give"].append({"type": "coin", "subType": "gold", "count": 1}), r)[1]
        cases["wrong coin delta"] = lambda n, f, r: (f.info.update(petArenaMoney=20), r)[1]
        cases["wrong item delta"] = lambda n, f, r: (f.info["bag"]["item"]["b"].update(count=4), r)[1]
        cases["answer mismatch"] = lambda n, f, r: (r.update(petArenaMoney=99), r)[1]
        cases["missing post marker"] = lambda n, f, r: (f.info["everyWeekSetting"]["petArenaSetting"].update(rewardTime=0), r)[1]
        for label, mutate in cases.items():
            with self.subTest(label=label):
                flow = FakeRewardFlow()
                flow.reward_mutator = mutate
                with self.assertRaises(RuntimeError):
                    invoke(flow, PET)
                self.assertEqual(flow.count(CLAIM_PET), 1, label)
                self.assertEqual(flow.writes(), 1, label)
                self.assertTrue(flow.halted, label)

    def test_claim_transport_or_business_failure_never_refreshes_or_retries(self):
        for failure in ("transport", "code", "malformed"):
            with self.subTest(failure=failure):
                flow = FakeRewardFlow()
                flow.errors["arena"] = failure
                with self.assertRaisesRegex(RuntimeError, "结果不明|未确认成功"):
                    invoke(flow, ARENA)
                self.assertEqual(flow.count(CLAIM_ARENA), 1)
                self.assertEqual(flow.requests[-1][0], CLAIM_ARENA)
                self.assertTrue(flow.halted)


class WishRewardTests(unittest.TestCase):
    def test_wish_only_claims_participating_unclaimed_previous_period(self):
        flow = FakeRewardFlow()
        result = invoke(flow, WISH)
        self.assertEqual(result, {"status": "claimed", "period": "wish_prev", "verification": "reward_marker"})
        self.assertEqual(flow.count(CLAIM_WISH), 1)
        self.assertEqual([name for name, _ in flow.requests], [ENTRY, POOL, WALLET, CLAIM_WISH, WALLET, ENTRY])
        self.assertIn("reward", flow.info["everyWeekSetting"]["wish"]["wish_prev"])
        self.assertNotIn("wish_cur", flow.info["everyWeekSetting"]["wish"])

    def test_wish_unparticipated_already_claimed_empty_or_no_period_never_writes(self):
        cases = ("no_record", "already", "empty_pos", "no_last_key")
        expected = {"no_record": "not_participated", "already": "already_claimed",
                    "empty_pos": "not_participated", "no_last_key": "no_previous_period"}
        for case in cases:
            with self.subTest(case=case):
                flow = FakeRewardFlow()
                weekly = flow.info["everyWeekSetting"]["wish"]
                if case == "no_record":
                    del weekly["wish_prev"]
                elif case == "already":
                    weekly["wish_prev"]["reward"] = None
                elif case == "empty_pos":
                    weekly["wish_prev"]["pos"] = {}
                else:
                    flow.last_key = ""
                self.assertEqual(invoke(flow, WISH), {"status": expected[case]})
                self.assertEqual(flow.writes(), 0)
                self.assertEqual(flow.count(WALLET), 0)

    def test_wish_invalid_records_or_pool_failure_stop_before_write(self):
        for case in ("bad_pos", "bad_node", "bad_pool"):
            with self.subTest(case=case):
                flow = FakeRewardFlow()
                weekly = flow.info["everyWeekSetting"]["wish"]
                if case == "bad_pos":
                    weekly["wish_prev"]["pos"] = []
                elif case == "bad_node":
                    weekly["wish_prev"] = []
                else:
                    flow.errors["pool"] = "code"
                with self.assertRaises(RuntimeError):
                    invoke(flow, WISH)
                self.assertEqual(flow.writes(), 0)
                self.assertTrue(flow.halted)

    def test_wish_postcheck_anomalies_never_retry(self):
        cases = {}
        cases["consume"] = lambda n, f, r: (r.update(consume=[{"subType": "gem", "count": 1}]), r)[1]
        cases["wallet"] = lambda n, f, r: (f.wallet.update(yuanbao=76), r)[1]
        cases["no marker"] = lambda n, f, r: (f.info["everyWeekSetting"]["wish"]["wish_prev"].pop("reward"), r)[1]
        cases["invalid marker node"] = lambda n, f, r: (f.info["everyWeekSetting"]["wish"].update(wish_prev=[]), r)[1]
        for label, mutate in cases.items():
            with self.subTest(label=label):
                flow = FakeRewardFlow()
                flow.reward_mutator = mutate
                with self.assertRaises(RuntimeError):
                    invoke(flow, WISH)
                self.assertEqual(flow.count(CLAIM_WISH), 1)
                self.assertTrue(flow.halted)

    def test_batch_arguments_and_missing_bag_are_safe(self):
        flow = FakeRewardFlow()
        for bad in (-1, 8, True, "0"):
            with self.assertRaises(ValueError):
                reward.claim_arena(flow, flow.info, bad)
        self.assertEqual(flow.requests, [])
        with self.assertRaises(ValueError):
            reward.claim_wish(flow, [], 0)
        flow = FakeRewardFlow()
        del flow.info["bag"]
        with self.assertRaisesRegex(RuntimeError, "背包数据缺失"):
            invoke(flow, ARENA)
        self.assertEqual(flow.writes(), 0)

    def test_taskflow_preserves_batch_fatal_and_blocks_following_requests(self):
        flow = FakeRewardFlow()
        flow.errors["wish"] = "transport"
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            invoke(guard, WISH)
        self.assertTrue(guard.halted)
        before = len(flow.requests)
        with self.assertRaises(RuntimeError):
            guard.request(ENTRY, {})
        self.assertEqual(len(flow.requests), before)
        self.assertEqual(flow.count(CLAIM_WISH), 1)


if __name__ == "__main__":
    unittest.main()
