"""v0.56 盛典福利：只领已完成积分与免费普通档，零网络严格核对。"""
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
from lanyue.catalog import TASKS, summarize_options, default_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import lanyue_celebration_claim_runner as party

# These receipt fixtures check the exact autumn voucher and task list.
# Keep the historical edition fixed, independently of the latest bundled data.
def setUpModule():
    tables = ROOT / "tests/fixtures/historical_config/cg_config_out_cg1_20261214_1"
    pin = patch("game_version.latest_config_folder", return_value=tables)
    pin.start()
    unittest.addModuleCleanup(pin.stop)


KEY = "RUN_CELEBRATION"
READY = [9554221, 9554421, 9554422, 9554423, 9554522, 9554523, 9554611,
         9554621, 9554622, 9554623, 9554751, 9554752, 9554753]
TASK_ROUTE = "scene.questHandler.commitQuest"
LEVEL_ROUTE = "scene.activityHandler.getHolidayWelfare"
ABSENT = object()


class FakePartyFlow:
    def __init__(self, policy, ready=(), *, money=3595, history=None, opened=None,
                 start=1796463322409, bag=None, task_fault=None, level_fault=None,
                 task_give=ABSENT, level_give=ABSENT, task_consume=None,
                 level_consume=None, effect=None, refresh_fault=None):
        self.policy = policy
        self.task_fault, self.level_fault = task_fault, level_fault
        self.task_give, self.level_give = task_give, level_give
        self.task_consume, self.level_consume = task_consume, level_consume
        self.effect, self.refresh_fault = effect, refresh_fault
        self.task_writes, self.level_writes, self.entries, self.halted = [], [], 0, False
        self.quests = [{"id": q, "taskClass": 95, "status": 2 if q in ready else 1,
                        "state": 2 if q in ready else 1, "progress": {}, "targetNum": 1}
                       for q in sorted(policy["tasks"])]
        self.info = {"uid": 1234567,
                     "holidayWelfare": {"startTime": start, "open": {"1": 1} if opened is None else opened,
                                        "holidayMoney": money,
                                        "rewardHistory": copy.deepcopy(history if history is not None else
                                                                       {str(i): 1700000000000 + i for i in range(1001, 1036)})},
                     "bag": copy.deepcopy(bag or {"item": {
                         "999997": {"id": "999997", "count": 2, "isConsume": 0},
                         "101037001": {"id": "101037001", "count": 3, "isConsume": 1}},
                         "rune": {"777": {"count": 1}}, "itemBagMax": 10, "consumablesBagMax": 10}),
                     "user": {"ticket": 88, "yuanbao": 77}}

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[任务册] " + message)

    def enter(self, index):
        self.entries += 1
        if self.refresh_fault == "after" and (self.task_writes or self.level_writes):
            raise OSError("offline refresh")
        return copy.deepcopy(self.info)

    def _give(self, kind, value, fallback):
        return copy.deepcopy(next(fallback) if value is ABSENT else value)

    def _claim_task(self, qid):
        task = self.policy["tasks"][qid]
        row = next(r for r in self.quests if r["id"] == qid)
        if row["status"] != 2:
            return {"code": 409, "error": "not ready"}
        state = self.info["holidayWelfare"]
        row["status"] = row["state"] = 3
        state["holidayMoney"] += task["amount"]
        self._task_effect(qid, task)
        return {"code": 200, "status": "ok", "reward": {"id": qid}, "give": None,
                "give_override": None, "consume": self.task_consume}

    def _task_effect(self, qid, task):
        state, bag, effect = self.info["holidayWelfare"], self.info["bag"], self.effect
        if effect == "no_money":
            state["holidayMoney"] -= task["amount"]
        elif effect == "extra_money":
            state["holidayMoney"] += 1
        elif effect == "history":
            state["rewardHistory"]["9999"] = 1
        elif effect == "other_field":
            state["open"]["2"] = 1
        elif effect == "other_task":
            next(r for r in self.quests if r["id"] != qid)["targetNum"] = 999
        elif effect == "target_status2":
            next(r for r in self.quests if r["id"] == qid)["status"] = 2
            next(r for r in self.quests if r["id"] == qid)["state"] = 2
        elif effect == "target_missing":
            self.quests = [r for r in self.quests if r["id"] != qid]
        elif effect == "bag":
            bag["item"]["999997"]["count"] += 1
        elif effect == "rune":
            bag["rune"] = {}
        elif effect == "wallet":
            self.info["user"]["ticket"] += 1

    def _claim_level(self, lid):
        level = self.policy["levels"][lid]
        state, bag, effect = self.info["holidayWelfare"], self.info["bag"], self.effect
        state["rewardHistory"][str(lid)] = 1700001000000 + lid
        pid, amount, cls = level["item"], level["amount"], level["item_class"]
        old = bag["item"].get(pid, {"id": pid, "count": 0, "isConsume": cls})
        old["count"] += amount
        bag["item"][pid] = old
        self._level_effect(lid, level)
        return {"code": 200, "status": "ok", "consume": self.level_consume}

    def _level_effect(self, lid, level):
        state, bag, effect = self.info["holidayWelfare"], self.info["bag"], self.effect
        pid, amount = level["item"], level["amount"]
        if effect == "no_history":
            state["rewardHistory"].pop(str(lid))
        elif effect == "old_history_changed":
            state["rewardHistory"]["1001"] += 1
        elif effect == "extra_history":
            state["rewardHistory"]["9999"] = 1
        elif effect == "money_down":
            state["holidayMoney"] -= 1
        elif effect == "money_up":
            state["holidayMoney"] += 1
        elif effect == "other_field":
            state["open"]["2"] = 1
        elif effect == "rows_changed":
            next(r for r in self.quests if r["id"] != READY[0])["targetNum"] = 999
        elif effect == "no_item":
            bag["item"][pid]["count"] -= amount
            if bag["item"][pid]["count"] == 0:
                del bag["item"][pid]
        elif effect == "delta":
            bag["item"][pid]["count"] += 1
        elif effect == "extra_item":
            bag["item"]["999997"]["count"] += 1
        elif effect == "free_wrong":
            bag["itemBagMax"] += 1
        elif effect == "rune":
            bag["rune"] = {}
        elif effect == "wallet":
            self.info["user"]["ticket"] += 1

    def request(self, route, params):
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": dict(self.info["user"])}
        if route == "scene.questHandler.getQuestList":
            return {"code": 200, "quest": copy.deepcopy(self.quests)}
        if route == TASK_ROUTE:
            qid = params["qId"]
            self.task_writes.append(qid)
            fault = self.task_fault
            if fault == "transport":
                raise OSError("offline")
            if fault == "code":
                return {"code": 500}
            if fault == "error":
                return {"code": 200, "error": "failed"}
            if fault == "malformed":
                return []
            reply = self._claim_task(qid)
            give = self._give("task", self.task_give, self._task_give_fallback(qid))
            reply["give"] = give
            reply.pop("give_override")
            return reply
        if route == LEVEL_ROUTE:
            lid = params["id"]
            self.level_writes.append(lid)
            fault = self.level_fault
            if fault == "transport":
                raise OSError("offline")
            if fault == "code":
                return {"code": 500}
            if fault == "error":
                return {"code": 200, "error": "failed"}
            if fault == "malformed":
                return []
            reply = self._claim_level(lid)
            reply["give"] = self._give("level", self.level_give, self._level_give_fallback(lid))
            return reply
        raise AssertionError(route)

    def _task_give_fallback(self, qid):
        return iter([[{"type": "coin", "subType": "holidayMoney", "count": self.policy["tasks"][qid]["amount"]}]])

    def _level_give_fallback(self, lid):
        level = self.policy["levels"][lid]
        return iter([[{"type": "item", "subType": level["item"], "count": level["amount"]}]])


def run_fake(flow, scope="all", **kwargs):
    sleeps = []
    with patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(io.StringIO()):
        out = party.run_celebration_claim(flow, flow.info, 0, scope=scope, sleep=sleeps.append, **kwargs)
    return out, sleeps


class PartyCatalogPolicyTests(unittest.TestCase):
    def test_catalog_validator_and_policy_are_exact_and_isolate_legacy(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[-14], KEY)
        self.assertEqual(REAL_TASK_KEYS[-13], "RUN_TIME_ENERGY")
        self.assertEqual(REAL_TASK_KEYS[-12], "RUN_LANDING_NEW")
        self.assertEqual(REAL_TASK_KEYS[-11], "RUN_FAIRY_FEED")
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        t = TASKS[KEY]
        self.assertEqual(t["label"], "限时盛典 · 已完成任务与免费普通档领奖")
        self.assertEqual(t["note"], "只领已完成盛典任务积分与已解锁免费普通档 · 不接取不补做不碰高级档不购买")
        self.assertFalse(t["paid"])
        self.assertEqual(len(t["rules"]), 4)
        self.assertEqual(default_options(KEY), {"scope": "all"})
        expect = {"all": "先领已完成任务积分 · 再领已解锁免费普通档 · 不补做不碰高级档",
                  "tasks": "只领已完成任务积分 · 不补做不碰高级档",
                  "levels": "只领已解锁免费普通档 · 不补做不碰高级档"}
        for scope, text in expect.items():
            self.assertEqual(summarize_options(t, {"scope": scope}), text)
        self.assertTrue(any(row[0] == KEY and row[1] == t["label"] and row[2] == "活动领奖" and row[3] == "限时活动" for row in PURE_TASKS))
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_CELEBRATION_ONLINE", "RUN_STOVE")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.CELEBRATION_CLAIM_ADAPTER)
        self.assertFalse(module.RUN_CELEBRATION)
        self.assertFalse(module.RUN_CELEBRATION_ONLINE)
        self.assertFalse(module.RUN_STOVE)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.CELEBRATION_CLAIM_ADAPTER)
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        cfg = engine.validate([KEY], {})
        self.assertEqual(cfg["CELEBRATION_CLAIM_SCOPE"], "all")
        self.assertEqual(engine.validate([KEY], {KEY: {"scope": "tasks"}})["CELEBRATION_CLAIM_SCOPE"], "tasks")
        for bad in ("other", ["all"], True, 1):
            with self.assertRaises(ValueError):
                engine.validate([KEY], {KEY: {"scope": bad}})
        policy = party._policy_default()
        self.assertEqual((len(policy["tasks"]), len(policy["levels"])), (396, 140))
        self.assertEqual(Counter(x["amount"] for x in policy["tasks"].values()), Counter({30: 378, 10: 18}))
        self.assertEqual(Counter(x["track"] for x in policy["levels"].values()), Counter({1: 70, 2: 70}))
        self.assertEqual(policy["levels"][1036], {"id": 1036, "track": 1, "threshold": 3500, "item": "101022092", "amount": 5, "item_class": 0, "name": "秋枫兑奖券x5"})

    def test_tampering_policy_or_arguments_is_rejected_before_entry(self):
        from lanyue_taskbook_runner import _tables
        tt, rt, lt, pt = _tables("HolidayWelfareTask.json", "Reward.json", "HolidayWelfare.json", "Prop.json")
        bad = copy.deepcopy(rt); bad["10858"]["count"] = "0"
        with self.assertRaises(ValueError):
            party._policy(tt, bad, lt, pt)
        bad = copy.deepcopy(lt); bad["1036"]["levelType"] = 2
        with self.assertRaises(ValueError):
            party._policy(tt, rt, bad, pt)
        short = dict(tt); short.pop(next(iter(short)))
        with self.assertRaises(ValueError):
            party._policy(short, rt, lt, pt)
        flow = FakePartyFlow(party._policy_default())
        for slot in (-1, 8, True, "0"):
            with self.assertRaises(ValueError):
                party.run_celebration_claim(flow, flow.info, slot, sleep=lambda _: None)
        for scope in ("bad", ["all"], None, True):
            with self.assertRaises(ValueError):
                party.run_celebration_claim(flow, flow.info, 0, scope=scope, sleep=lambda _: None)
        bad_policy = copy.deepcopy(flow.policy); bad_policy["levels"][1036]["amount"] = 0
        with self.assertRaises(ValueError):
            party.run_celebration_claim(flow, flow.info, 0, policy=bad_policy, sleep=lambda _: None)
        self.assertEqual((flow.entries, flow.task_writes, flow.level_writes), (0, [], []))


class PartyBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.policy = party._policy_default()

    def test_task_only_claims_ready_in_order_and_keeps_everything_except_points_and_marks(self):
        flow = FakePartyFlow(self.policy, READY[:3])
        old_bag = copy.deepcopy(flow.info["bag"])
        old_history = copy.deepcopy(flow.info["holidayWelfare"]["rewardHistory"])
        out, sleeps = run_fake(flow, "tasks")
        self.assertEqual(out, {"claimed_tasks": tuple(READY[:3]), "claimed_levels": (), "kept_for_space": (), "gains": {"holidayMoney": 90}})
        self.assertEqual(flow.task_writes, READY[:3])
        self.assertEqual(flow.level_writes, [])
        self.assertEqual(sleeps, [party.SLEEP] * 3)
        self.assertEqual(flow.info["holidayWelfare"]["holidayMoney"], 3685)
        self.assertEqual(flow.info["holidayWelfare"]["rewardHistory"], old_history)
        self.assertEqual(flow.info["bag"], old_bag)
        self.assertEqual(flow.info["user"], {"ticket": 88, "yuanbao": 77})
        marked = {r["id"] for r in flow.quests if r["status"] == 3}
        self.assertEqual(marked, set(READY[:3]))
        self.assertEqual(len({r["id"] for r in flow.quests}), len(self.policy["tasks"]))

    def test_levels_only_claims_unlocked_normal_tier_and_verifies_new_stack(self):
        flow = FakePartyFlow(self.policy)
        old_history = copy.deepcopy(flow.info["holidayWelfare"]["rewardHistory"])
        out, sleeps = run_fake(flow, "levels")
        self.assertEqual(out, {"claimed_tasks": (), "claimed_levels": (1036,), "kept_for_space": (), "gains": {"101022092": 5}})
        self.assertEqual((flow.task_writes, flow.level_writes, sleeps), ([], [1036], [party.SLEEP]))
        self.assertEqual(flow.info["holidayWelfare"]["holidayMoney"], 3595)
        history = flow.info["holidayWelfare"]["rewardHistory"]
        self.assertEqual(set(history), set(old_history) | {"1036"})
        self.assertTrue(all(history[k] == v for k, v in old_history.items()))
        totals, free, runes = party._inventory(flow.info)
        self.assertEqual(free, {0: 8, 1: 9})
        self.assertEqual(totals["101022092"], 5)
        self.assertEqual(runes, {"777": {"count": 1}})

    def test_all_tasks_first_then_newly_unlocked_tiers_and_never_premium(self):
        flow = FakePartyFlow(self.policy, READY[:4], money=3500)
        out, sleeps = run_fake(flow)
        self.assertEqual(out, {"claimed_tasks": tuple(READY[:4]), "claimed_levels": (1036, 1037), "kept_for_space": (), "gains": {"holidayMoney": 120, "101022092": 5, "101705003": 1}})
        self.assertEqual(flow.task_writes, READY[:4])
        self.assertEqual(flow.level_writes, [1036, 1037])
        self.assertEqual(len(sleeps), 6)
        state = flow.info["holidayWelfare"]
        self.assertEqual(state["holidayMoney"], 3620)
        self.assertEqual(len(state["rewardHistory"]), 37)
        self.assertNotIn("1071", state["rewardHistory"])
        totals, free, _ = party._inventory(flow.info)
        self.assertEqual(free, {0: 8, 1: 8})
        self.assertEqual((totals["101022092"], totals["101705003"]), (5, 1))

    def test_existing_stack_saves_slot_and_full_bag_keeps_tier_without_write(self):
        bag = {"item": {"101022092": {"id": "101022092", "count": 2, "isConsume": 0}},
               "rune": {"777": {"count": 1}}, "itemBagMax": 10, "consumablesBagMax": 10}
        flow = FakePartyFlow(self.policy, bag=bag)
        out, _ = run_fake(flow, "levels")
        self.assertEqual(out["claimed_levels"], (1036,))
        self.assertEqual(flow.info["bag"]["item"]["101022092"]["count"], 7)
        self.assertEqual(party._inventory(flow.info)[1], {0: 9, 1: 10})
        full = {str(999000 + i): {"id": str(999000 + i), "count": 1, "isConsume": 0} for i in range(10)}
        flow = FakePartyFlow(self.policy, bag={"item": full, "rune": {}, "itemBagMax": 10, "consumablesBagMax": 10})
        before = copy.deepcopy(flow.info)
        out, _ = run_fake(flow, "levels")
        self.assertEqual(out, {"claimed_tasks": (), "claimed_levels": (), "kept_for_space": (1036,), "gains": {}})
        self.assertEqual((flow.task_writes, flow.level_writes), ([], []))
        self.assertEqual(flow.info["holidayWelfare"], before["holidayWelfare"])
        self.assertEqual(flow.info["bag"], before["bag"])

    def test_closed_or_no_ready_never_writes(self):
        for opened, start in (({"1": 1}, 0), ({"1": 0}, 1796463322409), ({}, 1796463322409)):
            flow = FakePartyFlow(self.policy, READY, opened=opened, start=start)
            out, _ = run_fake(flow)
            self.assertEqual(out, {"claimed_tasks": (), "claimed_levels": (), "kept_for_space": (), "gains": {}})
            self.assertEqual((flow.task_writes, flow.level_writes, flow.entries), ([], [], 1))
        flow = FakePartyFlow(self.policy, (), money=0)
        out, _ = run_fake(flow)
        self.assertEqual(out["gains"], {})
        self.assertEqual((flow.task_writes, flow.level_writes), ([], []))

    def test_echo_none_or_exact_is_accepted_and_any_other_shape_rejected(self):
        flow = FakePartyFlow(self.policy, READY[:1], task_give=None)
        self.assertEqual(run_fake(flow, "tasks")[0]["claimed_tasks"], (READY[0],))
        for give in ([], {}, [{"type": "coin", "subType": "holidayMoney", "count": 29}],
                     [{"type": "coin", "subType": "yuanbao", "count": 30}],
                     [{"type": "coin", "subType": "holidayMoney", "count": 30}, {"type": "item", "subType": "101022092", "count": 1}],
                     [{"type": "coin", "subType": "holidayMoney", "count": True}]):
            flow = FakePartyFlow(self.policy, READY[:1], task_give=give)
            with self.assertRaises(RuntimeError):
                run_fake(flow, "tasks")
            self.assertEqual(flow.task_writes, [READY[0]])
        flow = FakePartyFlow(self.policy, level_give=None)
        self.assertEqual(run_fake(flow, "levels")[0]["claimed_levels"], (1036,))
        for give in ([], {}, [{"type": "item", "subType": "101022092", "count": 4}],
                     [{"type": "item", "subType": "101705003", "count": 5}],
                     [{"type": "coin", "subType": "holidayMoney", "count": 5}],
                     [{"type": "item", "subType": "101022092", "count": True}]):
            flow = FakePartyFlow(self.policy, level_give=give)
            with self.assertRaises(RuntimeError):
                run_fake(flow, "levels")
            self.assertEqual(flow.level_writes, [1036])

    def test_wire_failures_bad_consume_and_refresh_failure_never_retry(self):
        for fault in ("transport", "code", "error", "malformed"):
            flow = FakePartyFlow(self.policy, READY[:1], task_fault=fault)
            with self.assertRaises((RuntimeError, OSError)):
                run_fake(flow, "tasks")
            self.assertEqual(flow.task_writes, [READY[0]])
            flow = FakePartyFlow(self.policy, level_fault=fault)
            with self.assertRaises((RuntimeError, OSError)):
                run_fake(flow, "levels")
            self.assertEqual(flow.level_writes, [1036])
            self.assertEqual(flow.task_writes, [])
        for bad in ([{"count": 1}], [{"count": -1}], "bad", [3]):
            for task in (True, False):
                flow = FakePartyFlow(self.policy, READY[:1], **({"task_consume": bad} if task else {"level_consume": bad}))
                with self.assertRaises(RuntimeError):
                    run_fake(flow, "tasks" if task else "levels")
                self.assertEqual(flow.task_writes if task else flow.level_writes, [READY[0]] if task else [1036])
        flow = FakePartyFlow(self.policy, READY[:1], task_consume=[{"count": 0}], level_consume=[])
        self.assertEqual(run_fake(flow, "tasks")[0]["claimed_tasks"], (READY[0],))
        flow = FakePartyFlow(self.policy, level_consume=[{"count": 0}])
        self.assertEqual(run_fake(flow, "levels")[0]["claimed_levels"], (1036,))
        for task in (True, False):
            flow = FakePartyFlow(self.policy, READY[:1], refresh_fault="after")
            with self.assertRaises((RuntimeError, OSError)):
                run_fake(flow, "tasks" if task else "levels")
            self.assertEqual(flow.task_writes if task else flow.level_writes, [READY[0]] if task else [1036])
            self.assertEqual(flow.entries, 2)

    def test_task_post_write_accounting_anomalies_stop(self):
        effects = ("no_money", "extra_money", "history", "other_field", "other_task", "target_status2",
                   "target_missing", "bag", "rune", "wallet")
        for effect in effects:
            with self.subTest(effect=effect):
                flow = FakePartyFlow(self.policy, READY[:1], task_fault=None, effect=effect)
                with self.assertRaises(RuntimeError):
                    run_fake(flow, "tasks")
                self.assertEqual(flow.task_writes, [READY[0]])
                self.assertEqual(flow.level_writes, [])

    def test_level_post_write_history_inventory_wallet_and_task_anomalies_stop(self):
        effects = ("no_history", "old_history_changed", "extra_history", "money_down", "money_up", "other_field",
                   "rows_changed", "no_item", "delta", "extra_item", "free_wrong", "rune", "wallet")
        for effect in effects:
            with self.subTest(effect=effect):
                flow = FakePartyFlow(self.policy, effect=effect)
                with self.assertRaises(RuntimeError):
                    run_fake(flow, "levels")
                self.assertEqual(flow.level_writes, [1036])
                self.assertEqual(flow.task_writes, [])

    def test_missing_or_malformed_holiday_state_stops_before_any_write(self):
        for mutate in (lambda f: f.info.pop("holidayWelfare"), lambda f: f.info["holidayWelfare"].update(holidayMoney=True),
                       lambda f: f.info["holidayWelfare"].update(rewardHistory={"bad": 1}),
                       lambda f: f.info["holidayWelfare"].update(open={"1": True})):
            flow = FakePartyFlow(self.policy, READY[:1])
            mutate(flow)
            with self.assertRaises(RuntimeError):
                run_fake(flow)
            self.assertEqual((flow.task_writes, flow.level_writes), ([], []))


if __name__ == "__main__":
    unittest.main()
