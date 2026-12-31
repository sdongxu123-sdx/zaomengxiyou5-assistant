"""v0.55 八部天龙：只领八项可核对单物品任务，零网络到账与异常停止。"""
from collections import Counter
import copy
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
from lanyue import catalog
from lanyue.catalog import TASKS, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import lanyue_white_dragon_runner as dragon

KEY = "RUN_WHITE_DRAGON"
READY = list(range(8440001, 8440009))


class FakeDragonFlow:
    def __init__(self, policy, ready=READY, *, enable=1, targets=None, fault=None,
                 effect=None, consume=None, give="normal", wallet_after=None, refresh_error=None):
        self.policy, self.fault, self.effect = policy, fault, effect
        self.consume, self.give, self.wallet_after, self.refresh_error = consume, give, wallet_after, refresh_error
        self.targets = copy.deepcopy(targets or {})
        self.writes, self.entries, self.halted = [], 0, False
        self.quests = [{"id": q, "taskClass": 84, "status": 2 if q in ready else 1, "state": 2 if q in ready else 1}
                       for q in policy["tasks"]] + [{"id": 8440091, "taskClass": 84, "status": 1, "state": 1}]
        self.info = {"uid": 1234567, "whiteDragon": {"enable": enable},
                     "bag": {"item": {"999997": {"id": "999997", "count": 2, "isConsume": 0},
                                      "101037001": {"id": "101037001", "count": 3, "isConsume": 1}},
                             "rune": {"777": {"count": 1}}, "itemBagMax": 10, "consumablesBagMax": 10},
                     "user": {"ticket": 88, "yuanbao": 77}}

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[任务册] " + message)

    def enter(self, index):
        self.entries += 1
        if self.refresh_error == "raise" and self.writes:
            raise OSError("offline")
        if self.refresh_error == "malformed":
            return {}
        return copy.deepcopy(self.info)

    def _commit(self, qid):
        task = self.policy["tasks"][qid]
        row = next((r for r in self.quests if r["id"] == qid), None)
        if row is None or row["status"] != 2:
            return {"code": 409, "error": "not ready"}
        pid, amount, cls = task["item"], task["amount"], task["item_class"]
        item = self.info["bag"]["item"]
        old = item.get(pid, {"id": pid, "count": 0, "isConsume": cls})
        old["count"] += amount
        item[pid] = old
        row["status"] = row["state"] = 3
        self.effect = self.effect or {}
        if self.effect.get("status2"):
            row["status"] = row["state"] = 2
        if self.effect.get("other"):
            self.quests[-1]["status"] = self.quests[-1]["state"] = 3
        if self.effect.get("rune"):
            self.info["bag"]["rune"] = {}
        if self.effect.get("wallet"):
            self.info["user"]["ticket"] += 1
        if self.effect.get("zero_consume"):
            old["count"] -= amount
        delta = self.effect.get("delta", amount)
        if delta != amount:
            old["count"] += delta - amount
        if self.effect.get("extra"):
            extra = item.setdefault("999998", {"id": "999998", "count": 0, "isConsume": 0})
            extra["count"] += 1
        give = [{"type": "item", "subType": pid, "count": amount}] if self.give == "normal" else self.give
        return {"code": 200, "consume": self.consume, "give": copy.deepcopy(give), "reward": {"id": qid}}

    def request(self, route, params):
        if route == "connector.roleHandler.getUserInfo":
            value = self.wallet_after if self.wallet_after is not None and self.writes else self.info["user"]
            return {"code": 200, "user": dict(value)}
        if route == "scene.questHandler.getQuestList":
            return {"code": 200, "quest": copy.deepcopy(self.quests)}
        if route == "scene.questHandler.commitQuest":
            self.writes.append(params["qId"])
            if self.fault == "transport":
                raise OSError("offline")
            if self.fault == "code":
                return {"code": 500}
            if self.fault == "error":
                return {"code": 200, "error": "failed"}
            if self.fault == "malformed":
                return []
            return self._commit(params["qId"])
        raise AssertionError(route)


def run_fake(flow, index=0, **kwargs):
    sleeps = []
    with patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(io.StringIO()):
        out = dragon.run_white_dragon_claim(flow, flow.info, index, sleep=sleeps.append, **kwargs)
    return out, sleeps


class DragonCatalogPolicyTests(unittest.TestCase):
    def test_catalog_validator_and_policy_are_exact_and_isolate_legacy(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-15], KEY)
        self.assertEqual(REAL_TASK_KEYS[-14], "RUN_CELEBRATION")
        self.assertEqual(REAL_TASK_KEYS[-13], "RUN_TIME_ENERGY")
        self.assertEqual(REAL_TASK_KEYS[-12], "RUN_LANDING_NEW")
        self.assertEqual(REAL_TASK_KEYS[-11], "RUN_FAIRY_FEED")
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        t = TASKS[KEY]
        self.assertEqual(t["label"], "八部天龙 · 已达标单物品任务领奖")
        self.assertEqual(t["short_summary"], "仅领已达标单物品任务 · 不接取不补打不买次数")
        self.assertEqual(summarize_options(t, {}), t["short_summary"])
        self.assertFalse(t["paid"])
        self.assertEqual(len(t["rules"]), 4)
        self.assertEqual(t["options"], [])
        self.assertEqual(dragon._policy_default()["excluded"], 86)
        policy = dragon._policy_default()
        self.assertEqual(list(policy["tasks"]), READY)
        self.assertEqual(policy["tasks"][8440001]["item"], "101037001")
        self.assertEqual(policy["tasks"][8440003]["item"], "101022076")
        self.assertTrue(all(v["amount"] == 2 for v in policy["tasks"].values()))
        self.assertIn((KEY, t["label"], "任务册", "新手与登录", "仅领当期开放且奖励可独立核对的八项单物品已达标任务，逐项核对实际入包；不补做不购买不重试"), PURE_TASKS)
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_NOVICE_GIFT", "RUN_NOVICE_CHECK", "RUN_GROWTH_BUFF")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.WHITE_DRAGON_CLAIM_ADAPTER)
        self.assertFalse(module.RUN_WHITE_DRAGON)
        self.assertFalse(module.RUN_NOVICE_GIFT)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.WHITE_DRAGON_CLAIM_ADAPTER)
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        config = engine.validate([KEY], {})
        self.assertIsInstance(config, dict)
        self.assertEqual(config["GROWTH_HALO_ROUNDS"], 0)

    def test_tampering_policy_or_arguments_is_rejected_before_entry(self):
        from lanyue_taskbook_runner import _tables
        tt, rt, pt = _tables("WhiteDragonTask.json", "Reward.json", "Prop.json")
        bad = copy.deepcopy(rt); bad["11164"]["count"] = "0"
        with self.assertRaises(ValueError):
            dragon._policy_from(tt, bad, pt)
        short = dict(tt); short.pop(next(iter(short)))
        with self.assertRaises(ValueError):
            dragon._policy_from(short, rt, pt)
        flow = FakeDragonFlow(dragon._policy_default())
        for slot in (-1, 8, True, "0"):
            with self.assertRaises(ValueError):
                dragon.run_white_dragon_claim(flow, flow.info, slot, sleep=lambda _: None)
        with self.assertRaises(ValueError):
            dragon.run_white_dragon_claim(flow, flow.info, 0, policy={"tasks": {}}, sleep=lambda _: None)
        self.assertEqual(flow.entries, 0)


class DragonBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.policy = dragon._policy_default()

    def test_all_ready_items_claimed_in_order_with_exact_inventory_and_zero_cost(self):
        flow = FakeDragonFlow(self.policy)
        out, sleeps = run_fake(flow)
        self.assertEqual(out["claimed"], tuple(READY))
        self.assertEqual(out["count"], 8)
        self.assertEqual(out["gains"], {"101037001": 4, "101022076": 12})
        self.assertEqual(flow.writes, READY)
        self.assertEqual(sleeps, [dragon.SLEEP] * 8)
        self.assertEqual(flow.info["user"], {"ticket": 88, "yuanbao": 77})
        self.assertEqual(flow.info["bag"]["item"]["101037001"]["count"], 7)
        self.assertEqual(flow.info["bag"]["item"]["101022076"]["count"], 12)
        self.assertEqual(flow.info["bag"]["rune"], {"777": {"count": 1}})
        self.assertTrue(all(r["status"] == 3 for r in flow.quests[:-1]))

    def test_new_stacks_occupy_free_slots_once_and_preserve_other_items(self):
        flow = FakeDragonFlow(self.policy, ready=[8440001, 8440003])
        flow.info["bag"]["item"] = {"999997": {"id": "999997", "count": 2, "isConsume": 0}}
        out, _ = run_fake(flow)
        self.assertEqual(out["count"], 2)
        totals, free, _ = dragon._inventory(flow.info)
        self.assertEqual(free, {0: 8, 1: 9})
        self.assertEqual(totals, Counter({"999997": 2, "101037001": 2, "101022076": 2}))

    def test_capacity_shortage_keeps_unclaimed_and_continues_existing_stack(self):
        flow = FakeDragonFlow(self.policy)
        flow.info["bag"]["item"] = {"999997": {"id": "999997", "count": 10, "isConsume": 0},
                                    "101037001": {"id": "101037001", "count": 3, "isConsume": 1}}
        flow.info["bag"]["itemBagMax"] = 1
        out, _ = run_fake(flow)
        self.assertEqual(out["claimed"], (8440001, 8440002))
        self.assertEqual(out["kept_for_space"], tuple(range(8440003, 8440009)))
        self.assertEqual(flow.writes, [8440001, 8440002])
        self.assertEqual(flow.info["bag"]["item"]["101037001"]["count"], 7)

    def test_only_status_two_is_touched_and_disabled_or_absent_activities_never_write(self):
        flow = FakeDragonFlow(self.policy, ready=[])
        flow.quests[0]["status"] = flow.quests[0]["state"] = 3
        out, _ = run_fake(flow)
        self.assertEqual((out["count"], flow.writes), (0, []))
        for enable in (0, False, None, "1"):
            flow = FakeDragonFlow(self.policy, enable=enable)
            out, _ = run_fake(flow)
            self.assertEqual((out["count"], flow.writes), (0, []))

    def test_reward_echo_absent_or_exact_is_accepted_other_shapes_rejected(self):
        flow = FakeDragonFlow(self.policy, ready=[8440001], give=None)
        self.assertEqual(run_fake(flow)[0]["count"], 1)
        for give in ([], {}, [{"type": "item", "subType": "101037001", "count": 1}],
                     [{"type": "item", "subType": "101022076", "count": 2}],
                     [{"type": "item", "subType": "101037001", "count": 2}, {"type": "coin", "subType": "yuanbao", "count": 1}],
                     [{"type": "item", "subType": "101037001", "count": True}]):
            flow = FakeDragonFlow(self.policy, ready=[8440001], give=give)
            with self.assertRaises(RuntimeError):
                run_fake(flow)
            self.assertEqual(flow.writes, [8440001])

    def test_wire_failures_and_positive_consume_stop_without_retry(self):
        for fault in ("transport", "code", "error", "malformed"):
            flow = FakeDragonFlow(self.policy, ready=[8440001], fault=fault)
            with self.assertRaises((RuntimeError, OSError)):
                run_fake(flow)
            self.assertEqual(flow.writes, [8440001])
        for consumed in ([{"count": 1}], [{"count": -1}], "bad", [3]):
            flow = FakeDragonFlow(self.policy, ready=[8440001], consume=consumed)
            with self.assertRaises(RuntimeError):
                run_fake(flow)
            self.assertEqual(flow.writes, [8440001])
        flow = FakeDragonFlow(self.policy, ready=[8440001], consume=[{"count": 0}])
        self.assertEqual(run_fake(flow)[0]["count"], 1)

    def test_post_refresh_dishonest_or_unexpected_state_stops_and_never_reclaims(self):
        effects = ({"status2": True}, {"other": True}, {"rune": True}, {"wallet": True},
                   {"zero_consume": True}, {"delta": 1}, {"extra": True})
        for effect in effects:
            with self.subTest(effect=effect):
                flow = FakeDragonFlow(self.policy, ready=[8440001], effect=effect)
                with self.assertRaises(RuntimeError):
                    run_fake(flow)
                self.assertEqual(flow.writes, [8440001])
        # 已在消耗品袋中的堆叠即使不占新格，仍要核对占用与数量字段的分类一致。
        flow = FakeDragonFlow(self.policy, ready=[8440001])
        flow.info["bag"]["item"]["101037001"]["isConsume"] = 0
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual(flow.writes, [])

    def test_wallet_change_refresh_failure_and_second_claim_failure_do_not_retry(self):
        flow = FakeDragonFlow(self.policy, ready=[8440001], wallet_after={"ticket": 87, "yuanbao": 77})
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual(flow.writes, [8440001])
        flow = FakeDragonFlow(self.policy, ready=[8440001], refresh_error="raise")
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual((flow.writes, flow.entries), ([8440001], 2))
        flow = FakeDragonFlow(self.policy, ready=[8440001, 8440002])
        original = flow.request
        def second(route, params):
            if route.endswith("commitQuest") and params["qId"] == 8440002:
                flow.writes.append(8440002)
                return {"code": 500}
            return original(route, params)
        flow.request = second
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual(flow.writes, [8440001, 8440002])
        self.assertEqual(flow.info["bag"]["item"]["101037001"]["count"], 5)
        self.assertEqual(flow.quests[0]["status"], 3)
        self.assertEqual(flow.quests[1]["status"], 2)


if __name__ == "__main__":
    unittest.main()
