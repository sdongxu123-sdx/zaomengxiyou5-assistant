"""v0.49 任务册：纯离线零网络的接取／领奖、策略和适配器接线合约。"""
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
from lanyue.catalog import TASKS, normalize_options, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import teacher_trial
import lanyue_taskbook_runner as taskbook

GROWTH = "RUN_GROWTH_ACCEPTALL"
NOVICE = "RUN_NOVICE_GIFT"
KEYS = (GROWTH, NOVICE)
WALLET = "connector.roleHandler.getUserInfo"
QUESTS = "scene.questHandler.getQuestList"
ACCEPT = "scene.questHandler.acceptQuest"
COMMIT = "scene.questHandler.commitQuest"
MODULES = ("battle", "tenFight", "teamThree", "stove")


def growth_policy():
    return {"tasks": tuple({"id": 1000 + i, "name": "Fixtures %02d" % i,
                            "module": MODULES[i % len(MODULES)]} for i in range(35)),
            "world_boss_excluded": 12}


def novice_policy():
    specs = []
    for i in range(36):
        qid = 2000 + i
        if i == 0:
            items = {"700001": 2}; classes = {"700001": 0}
        elif i == 1:
            items = {"800001": 3, "700002": 1}; classes = {"800001": 1, "700002": 0}
        elif i == 2:
            items = {"999997": 2, "700003": 1}; classes = {"999997": 0, "700003": 0}
        else:
            pid = str(720000 + i); slot = i % 2
            items = {pid: 1 + i % 3}; classes = {pid: slot}
        specs.append({"id": qid, "name": "Fixtures %02d" % i, "order": i + 1,
                      "gift": i >= 30, "reward_id": str(10600 + i),
                      "expected": Counter({("item", pid): amount for pid, amount in items.items()}),
                      "items": Counter(items), "classes": classes})
    # 故意逆序，检验策略顺序不影响按 order 逐项领取。
    return {"tasks": {x["id"]: x for x in reversed(specs)}}


class FakeTaskbookFlow:
    uid = "taskbook-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, kind, policy, initial=None):
        self.kind, self.policy = kind, policy
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.bag = {"itemBagMax": 10, "consumablesBagMax": 10,
                    "item": {"999997": {"id": "999997", "count": 2, "isConsume": 0},
                             "999999": {"id": "999999", "count": 1, "isConsume": 1}}}
        self.runes = {"fixture-rune": {"id": "fixture-rune", "count": 1}}
        self.info = {"uid": self.uid}
        self.quests = {}
        if kind == "growth":
            self.quests = {x["id"]: {"id": x["id"], "taskClass": 83, "status": 1}
                           for x in policy["tasks"]}
        for qid, status in (initial or {}).items():
            if status is None:
                self.quests.pop(qid, None)
            else:
                cls = taskbook.NOVICE_CLASS if kind == "novice" else taskbook.GROWTH_CLASS
                self.quests[qid] = {"id": qid, "taskClass": cls, "status": status}
        self.calls = []
        self.counts = Counter()
        self.halted = False
        self.entry_calls = 0
        self.entry_fault = None
        self.faults = {}
        self.apply_mode = "normal"
        self.give_mode = "normal"
        self.consumes = {}
        self.wallet_after = {}
        self.bag_mutation_after = {}

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def enter(self, slot):
        self.entry_calls += 1
        if self.entry_fault is not None:
            at, mode = self.entry_fault
            if self.entry_calls == at:
                if mode == "shape":
                    return []
                self.halted = True
                raise OSError("entry transport lost")
        return {"uid": self.uid, "bag": {"itemBagMax": self.bag["itemBagMax"],
                "consumablesBagMax": self.bag["consumablesBagMax"],
                "item": copy.deepcopy(self.bag["item"]), "rune": copy.deepcopy(self.runes)}}

    def count(self, label):
        return self.counts[label]

    def fault_for(self, label):
        item = self.faults.get(label)
        if item is None:
            return None
        at, mode = item
        return mode if self.counts[label] == at else None

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard blocked")
        label = {WALLET: "wallet", QUESTS: "quests", ACCEPT: "accept",
                 COMMIT: "commit"}[route]
        self.counts[label] += 1
        self.calls.append((label, copy.deepcopy(params)))
        mode = self.fault_for(label)
        if mode == "transport":
            self.halted = True
            raise OSError("transport lost: " + label)
        if mode == "code":
            return {"code": 500, "error": "fixture failure"}
        if mode == "error":
            return {"code": 200, "error": "fixture business failure"}
        if mode == "malformed":
            return []
        if mode == "shape" and label in ("accept", "commit"):
            return {"code": 200, "give": "unexpected-reward-shape"}
        if label == "wallet":
            if mode == "shape":
                return {"code": 200, "user": []}
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if label == "quests":
            if mode == "shape":
                return {"code": 200, "quest": {}}
            return {"code": 200, "quest": [copy.deepcopy(v) for v in self.quests.values()]}
        if label == "accept":
            return self._accept(params, mode)
        return self._commit(params, mode)

    def _accept(self, params, mode):
        qid = params["qId"]
        reply = {"code": 200}
        if self.give_mode == "empty":
            reply["give"] = []
        elif self.give_mode == "extra":
            reply["give"] = [{"type": "item", "subType": "799999", "count": 1}]
        elif self.give_mode == "badrow":
            reply["give"] = [{"type": "item", "subType": "799999", "count": True}]
        if "accept" in self.consumes:
            reply["consume"] = copy.deepcopy(self.consumes["accept"])
        self._apply_growth(qid)
        if "accept" in self.wallet_after:
            self.wallet = copy.deepcopy(self.wallet_after["accept"])
        if "accept" in self.bag_mutation_after:
            self.bag_mutation_after["accept"](self)
        return reply

    def _apply_growth(self, qid):
        mode = self.apply_mode
        if mode in ("noop", "remove"):
            if mode == "remove":
                self.quests.pop(qid, None)
            return
        row = self.quests.get(qid)
        if row is None:
            row = {"id": qid, "taskClass": 83, "status": 1}
            self.quests[qid] = row
        else:
            row["status"] = 1
        if mode == "status2":
            row["status"] = 2
        elif mode == "wrongclass":
            row["taskClass"] = 99
        elif mode == "extra":
            self.quests[999999] = {"id": 999999, "taskClass": 83, "status": 1}
        elif mode == "mutate_other":
            other = next(x for x in self.quests.values() if x["id"] != qid)
            other["status"] = 3
        elif mode == "remove_other":
            other = next(x["id"] for x in self.quests.values() if x["id"] != qid)
            self.quests.pop(other)

    def _commit(self, params, mode):
        qid = params["qId"]
        task = self.policy["tasks"][qid]
        reply = {"code": 200}
        rows = [{"type": kind, "subType": sub, "count": amount}
                for (kind, sub), amount in task["expected"].items()]
        if self.give_mode == "none":
            pass
        elif self.give_mode == "empty":
            reply["give"] = []
        elif self.give_mode == "short":
            rows[0]["count"] -= 1
            reply["give"] = rows
        elif self.give_mode == "extra":
            rows.append({"type": "item", "subType": "799999", "count": 1})
            reply["give"] = rows
        elif self.give_mode == "badbool":
            rows[0]["count"] = True
            reply["give"] = rows
        elif self.give_mode == "wrongsub":
            rows[0]["subType"] = "799998"
            reply["give"] = rows
        elif self.give_mode == "dict":
            reply["give"] = rows[0]
        else:
            reply["give"] = rows
        if "commit" in self.consumes:
            reply["consume"] = copy.deepcopy(self.consumes["commit"])
        self._apply_novice(qid, task)
        if "commit" in self.wallet_after:
            self.wallet = copy.deepcopy(self.wallet_after["commit"])
        if "commit" in self.bag_mutation_after:
            self.bag_mutation_after["commit"](self)
        return reply

    def _apply_novice(self, qid, task):
        mode = self.apply_mode
        if mode == "noop":
            return
        self.quests[qid]["status"] = 3
        items = self.bag["item"]
        for pid, amount in task["items"].items():
            if pid in items:
                items[pid]["count"] += amount
            else:
                items[pid] = {"id": pid, "count": amount, "isConsume": task["classes"][pid]}
        if mode == "status1":
            self.quests[qid]["status"] = 1
        elif mode == "wrongclass":
            self.quests[qid]["taskClass"] = 99
        elif mode == "remove_self":
            self.quests.pop(qid)
        elif mode == "extra":
            self.quests[999999] = {"id": 999999, "taskClass": 98, "status": 1}
        elif mode == "mutate_other":
            other = next(x for x in self.quests.values() if x["id"] != qid)
            other["status"] = 1
        elif mode == "remove_other":
            other = next(x["id"] for x in self.quests.values() if x["id"] != qid)
            self.quests.pop(other)
        elif mode == "short_item":
            pid = next(iter(task["items"]))
            items[pid]["count"] -= 1
        elif mode == "extra_item":
            items["799999"] = {"id": "799999", "count": 1, "isConsume": 0}
        elif mode == "steal":
            items["999997"]["count"] -= 1
        elif mode == "wrong_slot":
            pid = next(iter(task["items"]))
            items[pid]["isConsume"] = 1 - task["classes"][pid]
        elif mode == "more_item":
            pid = next(iter(task["items"]))
            items[pid]["count"] += 1
        elif mode == "rune":
            self.runes["fixture-rune"]["count"] = 2


def run_growth(flow, sleeps=None, policy=None, slot=0):
    with patch.object(teacher_trial, "enter", side_effect=lambda f, idx: f.enter(idx)), \
            redirect_stdout(io.StringIO()):
        return taskbook.run_growth_accept(flow, flow.info, slot,
                                          sleep=(sleeps.append if sleeps is not None else (lambda _: None)),
                                          policy=(policy if policy is not None else flow.policy))


def run_novice(flow, sleeps=None, policy=None, slot=0):
    with patch.object(teacher_trial, "enter", side_effect=lambda f, idx: f.enter(idx)), \
            redirect_stdout(io.StringIO()):
        return taskbook.run_novice_claim(flow, flow.info, slot,
                                         sleep=(sleeps.append if sleeps is not None else (lambda _: None)),
                                         policy=(policy if policy is not None else flow.policy))


class TaskbookCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_two_fixed_taskbook_entries_and_keeps_directory_size(self):
        self.assertEqual(catalog.VERSION, "1.1")
        self.assertEqual(len(TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS.index(GROWTH), REAL_TASK_KEYS.index("RUN_PET_ARENA_SIGNUP") + 1)
        self.assertEqual(REAL_TASK_KEYS.index(NOVICE), REAL_TASK_KEYS.index(GROWTH) + 1)
        for key, label, summary in (
            (GROWTH, "成长挑战 · 免费PvE任务接取", "只接免费PvE任务 · 世界首领不接取 · 不战斗不领奖不购买"),
            (NOVICE, "新手有礼 · 已达标任务与礼包领取", "只领已达标任务与当天礼包 · 核对标记和物品入包 · 不补做不购买"),
        ):
            with self.subTest(key=key):
                task = TASKS[key]
                self.assertEqual((task["label"], task["original_name"], task["short_summary"]), (label, label, summary))
                self.assertTrue(task["paid"] is False)
                self.assertEqual(task["options"], [])
                self.assertEqual(normalize_options(key, {}), {})
                self.assertEqual(summarize_options(task, {}), summary)
                self.assertIn(key, {row[0] for row in PURE_TASKS})
                self.assertEqual(len(task["rules"]), 4)
        growth_text, novice_text = "\n".join(TASKS[GROWTH]["rules"]), "\n".join(TASKS[NOVICE]["rules"])
        for phrase in ("35", "世界首领", "不重试", "未真号验收"):
            self.assertIn(phrase, growth_text)
        for phrase in ("36", "作废", "可领", "已领取", "未真写验收"):
            self.assertIn(phrase, novice_text)

    def test_engine_accepts_both_fixed_entries_and_policy_exclusively_arms_adapters(self):
        engine = object.__new__(LegacyEngine)
        config = engine.validate(list(KEYS), {})
        self.assertNotIn("RUN_NOVICE_GIFT", config)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in catalog.public_catalog()["tasks"]]
        names = ("TASKBOOK_GROWTH_ADAPTER", "TASKBOOK_NOVICE_ADAPTER", "RUN_GROWTH_ACCEPTALL", "RUN_NOVICE_GIFT")
        module = types.SimpleNamespace(RUN_GROWTH_ACCEPTALL=True, RUN_NOVICE_GIFT=True,
                                       TASKBOOK_GROWTH_ADAPTER=False, TASKBOOK_NOVICE_ADAPTER=False)
        self.assertEqual(configure(module, [GROWTH], rows), {GROWTH})
        self.assertEqual(tuple(getattr(module, x) for x in names), (True, False, False, False))
        module = types.SimpleNamespace(RUN_GROWTH_ACCEPTALL=True, RUN_NOVICE_GIFT=True,
                                       TASKBOOK_GROWTH_ADAPTER=False, TASKBOOK_NOVICE_ADAPTER=False)
        self.assertEqual(configure(module, [NOVICE], rows), {NOVICE})
        self.assertEqual(tuple(getattr(module, x) for x in names), (False, True, False, False))
        module = types.SimpleNamespace(RUN_GROWTH_ACCEPTALL=True, RUN_NOVICE_GIFT=True,
                                       TASKBOOK_GROWTH_ADAPTER=False, TASKBOOK_NOVICE_ADAPTER=False)
        self.assertEqual(configure(module, list(KEYS), rows), set(KEYS))
        self.assertEqual(tuple(getattr(module, x) for x in names), (True, True, False, False))

    def test_official_tables_resolve_only_active_growth_pve_and_non_deprecated_novice_rewards(self):
        growth = taskbook._policy_growth_default()
        self.assertEqual(growth["world_boss_excluded"], 12)
        self.assertEqual(len(growth["tasks"]), 35)
        self.assertEqual(Counter(x["module"] for x in growth["tasks"]),
                         Counter({"battle": 16, "stove": 9, "tenFight": 6, "teamThree": 4}))
        self.assertEqual((growth["tasks"][0]["id"], growth["tasks"][-1]["id"]), (831001, 831047))
        self.assertNotIn(839001, {x["id"] for x in growth["tasks"]})
        self.assertFalse(any(x["module"] == "worldBoss" for x in growth["tasks"]))
        novice = taskbook._policy_novice_default()
        self.assertEqual(len(novice["tasks"]), 36)
        self.assertEqual({x for x in novice["tasks"] if novice["tasks"][x]["gift"]}, {981001, 981002, 981003, 981004, 981005, 981006})
        raw = taskbook._tables("NewPlayerTask.json")[0]
        deprecated = {int(k) for k, v in raw.items() if "作废" in v["name"]}
        self.assertEqual(deprecated, {980007, 980012, 980016, 980018, 980021, 980027, 980030})
        self.assertEqual(set(novice["tasks"]), {int(k) for k in raw} - deprecated)
        self.assertEqual(novice["tasks"][980032]["items"], Counter({"101005006": 3, "101005102": 6}))
        self.assertEqual(novice["tasks"][980032]["expected"],
                         Counter({("item", "101005006"): 3, ("item", "101005102"): 6}))

    def test_policy_rejects_changed_official_scope_or_malformed_reward_rows(self):
        raw_growth, helper = taskbook._tables("GrowthChallengeTask.json", "GrowthHelper.json")
        raw_growth = copy.deepcopy(raw_growth)
        raw_growth["831001"]["openModule"] = "worldBoss"
        with self.assertRaises(RuntimeError):
            taskbook._policy_growth(raw_growth, helper)
        raw_tasks, rewards, props = taskbook._tables("NewPlayerTask.json", "Reward.json", "Prop.json")
        raw_tasks, rewards, props = copy.deepcopy(raw_tasks), copy.deepcopy(rewards), copy.deepcopy(props)
        rewards["10616"]["count"] = "3,0"
        with self.assertRaises(RuntimeError):
            taskbook._policy_novice(raw_tasks, rewards, props)
        props["101005102"]["isConsume"] = True
        with self.assertRaises(RuntimeError):
            taskbook._policy_novice(raw_tasks, taskbook._tables("Reward.json")[0], props)


class GrowthBehaviorTests(unittest.TestCase):
    def test_accepts_only_pending_tasks_in_policy_order_and_refreshes_each_one(self):
        policy = growth_policy()
        initial = {1001: 0, 1002: None, 1003: 2}
        flow, sleeps = FakeTaskbookFlow("growth", policy, initial), []
        result = run_growth(flow, sleeps, policy)
        self.assertEqual(result, {"accepted": (1001, 1002), "count": 2, "world_boss_excluded": 12})
        self.assertEqual([p["qId"] for label, p in flow.calls if label == "accept"], [1001, 1002])
        self.assertEqual(sleeps, [taskbook.SLEEP, taskbook.SLEEP])
        self.assertEqual((flow.count("accept"), flow.entry_calls, flow.count("quests"), flow.count("wallet")), (2, 3, 3, 5))
        self.assertTrue(all(flow.quests[x["id"]]["status"] == (2 if x["id"] == 1003 else 1) for x in policy["tasks"]))
        self.assertEqual(len(flow.quests), 35)

    def test_zero_pending_is_zero_write(self):
        flow = FakeTaskbookFlow("growth", growth_policy())
        self.assertEqual(run_growth(flow, policy=flow.policy)["count"], 0)
        self.assertEqual((flow.count("accept"), flow.entry_calls, flow.count("quests"), flow.count("wallet")), (0, 1, 1, 1))
        self.assertFalse(flow.halted)

    def test_existing_wrong_class_stops_before_any_write(self):
        for status in (0, 1, 2):
            with self.subTest(status=status):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: status})
                flow.quests[1000]["taskClass"] = 99
                with self.assertRaises(RuntimeError):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 0)
                self.assertTrue(flow.halted)

    def test_invalid_arguments_and_policy_are_rejected_before_network(self):
        policy, flow = growth_policy(), FakeTaskbookFlow("growth", growth_policy())
        for slot in (-1, 8, True, "0", None):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                run_growth(flow, policy=policy, slot=slot)
        for bad in ({}, {"tasks": tuple()}, growth_policy()["tasks"] + ({"id": 1, "name": "bad", "module": "worldBoss"},)):
            with self.subTest(bad=type(bad)), self.assertRaises(ValueError):
                run_growth(flow, policy=bad)
        self.assertEqual(flow.entry_calls, 0)

    def test_entry_failure_and_second_refresh_failure_never_write_again(self):
        flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None, 1001: None})
        flow.entry_fault = (1, "shape")
        with self.assertRaises(RuntimeError):
            run_growth(flow, policy=flow.policy)
        self.assertEqual(flow.count("accept"), 0)
        for mode in ("transport", "shape"):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None, 1001: None})
                flow.entry_fault = (2, mode)
                with self.assertRaises((RuntimeError, OSError)):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual((flow.count("accept"), flow.entry_calls), (1, 2))
                self.assertTrue(flow.halted)

    def test_each_read_and_accept_fault_family_stops_without_retry(self):
        cases = [("accept", 1), ("accept", 1), ("accept", 1), ("accept", 1), ("accept", 1),
                 ("quests", 1), ("wallet", 1), ("quests", 2), ("wallet", 2)]
        modes = ["transport", "code", "error", "malformed", "shape",
                 "transport", "malformed", "code", "transport"]
        for (label, at), mode in zip(cases, modes):
            with self.subTest(label=label, at=at, mode=mode):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None, 1001: None})
                flow.faults[label] = (at, mode)
                with self.assertRaises((RuntimeError, OSError)):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 1 if label == "accept" or at >= 2 else 0)
                self.assertTrue(flow.halted)

    def test_accept_consume_wallet_and_out_of_scope_give_are_guarded(self):
        for consumed in (None, [], [{"count": 0}], [{"itemId": "x", "count": 0}]):
            with self.subTest(consumed=consumed):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None})
                if consumed is not None:
                    flow.consumes["accept"] = consumed
                self.assertEqual(run_growth(flow, policy=flow.policy)["accepted"], (1000,))
        bad_consumes = ({"count": 0}, [{"count": True}], [{"count": -1}], [{"count": 1}],
                        [{"count": "0"}], [1], "zero")
        for consumed in bad_consumes:
            with self.subTest(consumed=consumed):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None, 1001: None})
                flow.consumes["accept"] = consumed
                with self.assertRaises(RuntimeError):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 1)
                self.assertTrue(flow.halted)
        for give in ("empty", "extra", "badrow"):
            with self.subTest(give=give):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None})
                flow.give_mode = give
                if give == "empty":
                    # 省略或空数组都只表示回包里没有奖励条目；仍须完全无入包。
                    self.assertEqual(run_growth(flow, policy=flow.policy)["accepted"], (1000,))
                else:
                    with self.assertRaises(RuntimeError):
                        run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 1)
        flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None, 1001: None})
        flow.wallet_after["accept"] = {"ticket": 87, "yuanbao": 77}
        with self.assertRaises(RuntimeError):
            run_growth(flow, policy=flow.policy)
        self.assertEqual(flow.count("accept"), 1)
        self.assertTrue(flow.halted)

    def test_accept_must_persist_only_the_one_task_as_in_progress(self):
        bad_modes = ("noop", "status2", "wrongclass", "remove", "extra", "mutate_other", "remove_other")
        for mode in bad_modes:
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None})
                flow.apply_mode = mode
                with self.assertRaises(RuntimeError):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 1)
                self.assertTrue(flow.halted)

    def test_accept_must_leave_wallet_inventory_and_runes_unchanged(self):
        for mutation in ("add_item", "remove_item", "change_rune"):
            with self.subTest(mutation=mutation):
                flow = FakeTaskbookFlow("growth", growth_policy(), {1000: None})
                def change(f):
                    if mutation == "add_item":
                        f.bag["item"]["799999"] = {"id": "799999", "count": 1, "isConsume": 0}
                    elif mutation == "remove_item":
                        f.bag["item"]["999997"]["count"] -= 1
                    else:
                        f.runes["fixture-rune"]["count"] = 2
                flow.bag_mutation_after["accept"] = change
                with self.assertRaises(RuntimeError):
                    run_growth(flow, policy=flow.policy)
                self.assertEqual(flow.count("accept"), 1)
                self.assertTrue(flow.halted)


class NoviceBehaviorTests(unittest.TestCase):
    def test_claims_ready_tasks_by_policy_order_and_verifies_actual_inventory(self):
        policy = novice_policy()
        flow, sleeps = FakeTaskbookFlow("novice", policy, {2010: 2, 2000: 2, 2002: 2, 2001: 1, 2003: 3}), []
        result = run_novice(flow, sleeps, policy)
        self.assertEqual(result["claimed"], (2000, 2002, 2010))
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["gains"], {"700001": 2, "999997": 2, "700003": 1, "720010": 2})
        self.assertEqual(result["reported_non_items"], {})
        self.assertEqual(result["kept_for_space"], ())
        self.assertEqual([p["qId"] for label, p in flow.calls if label == "commit"], [2000, 2002, 2010])
        self.assertEqual(sleeps, [taskbook.SLEEP] * 3)
        self.assertEqual((flow.count("commit"), flow.entry_calls, flow.count("quests"), flow.count("wallet")), (3, 4, 4, 7))
        self.assertEqual(flow.bag["item"]["999997"]["count"], 4)
        self.assertEqual(flow.bag["item"]["700001"], {"id": "700001", "count": 2, "isConsume": 0})
        self.assertNotIn("800001", flow.bag["item"])
        self.assertTrue(all(flow.quests[q]["status"] == 3 for q in (2000, 2002, 2010)))
        self.assertTrue(flow.quests[2001]["status"] == 1 and flow.quests[2003]["status"] == 3)

    def test_no_ready_tasks_is_zero_write_even_when_in_progress_or_claimed_rows_exist(self):
        flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 1, 2001: 3})
        flow.quests[299999] = {"id": 299999, "taskClass": 98, "status": 2}
        result = run_novice(flow, policy=flow.policy)
        self.assertEqual(result, {"claimed": (), "count": 0, "gains": {}, "reported_non_items": {}, "kept_for_space": ()})
        self.assertEqual((flow.count("commit"), flow.entry_calls, flow.count("quests"), flow.count("wallet")), (0, 1, 1, 1))
        self.assertFalse(flow.halted)

    def test_omitted_give_still_requires_actual_inventory_and_reports_only_known_nonitems(self):
        policy = novice_policy()
        policy["tasks"][2000]["expected"] = Counter({("feather", "160000001"): 5})
        policy["tasks"][2000]["items"] = Counter(); policy["tasks"][2000]["classes"] = {}
        for mode, expected_report in (("normal", {"feather.160000001": 5}), ("none", {})):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("novice", policy, {2000: 2})
                flow.give_mode = mode
                result = run_novice(flow, policy=policy)
                self.assertEqual(result["claimed"], (2000,))
                self.assertEqual(result["gains"], {})
                self.assertEqual(result["reported_non_items"], expected_report)
                self.assertEqual(flow.bag["item"]["999997"]["count"], 2)
                self.assertEqual(flow.count("commit"), 1)

    def test_two_rewards_can_share_the_last_free_slot(self):
        policy = novice_policy()
        for qid in (2000, 2010):
            policy["tasks"][qid]["expected"] = Counter({("item", "700001"): 2})
            policy["tasks"][qid]["items"] = Counter({"700001": 2}); policy["tasks"][qid]["classes"] = {"700001": 0}
        flow = FakeTaskbookFlow("novice", policy, {2010: 2, 2000: 2})
        flow.bag["itemBagMax"] = 2
        result = run_novice(flow, policy=policy)
        self.assertEqual((result["claimed"], result["gains"]), ((2000, 2010), {"700001": 4}))
        self.assertEqual(flow.bag["item"]["700001"]["count"], 4)

    def test_missing_new_kind_without_space_is_kept_while_existing_stack_can_still_be_claimed(self):
        policy = novice_policy()
        policy["tasks"][2010]["expected"] = Counter({("item", "999999"): 2})
        policy["tasks"][2010]["items"] = Counter({"999999": 2}); policy["tasks"][2010]["classes"] = {"999999": 1}
        flow = FakeTaskbookFlow("novice", policy, {2000: 2, 2010: 2})
        flow.bag["itemBagMax"] = 1
        result = run_novice(flow, policy=policy)
        self.assertEqual(result["claimed"], (2010,))
        self.assertEqual(result["kept_for_space"], (2000,))
        self.assertEqual(result["gains"], {"999999": 2})
        self.assertEqual([p["qId"] for label, p in flow.calls if label == "commit"], [2010])
        self.assertEqual(flow.quests[2000]["status"], 2)
        self.assertEqual(flow.bag["item"]["999999"]["count"], 3)

    def test_invalid_arguments_and_policy_are_rejected_before_network(self):
        policy, flow = novice_policy(), FakeTaskbookFlow("novice", novice_policy())
        for slot in (-1, 8, True, "0", None):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                run_novice(flow, policy=policy, slot=slot)
        for bad in ({}, {"tasks": {}}, {"tasks": dict(list(policy["tasks"].items())[:-1])}):
            with self.subTest(bad=type(bad)), self.assertRaises(ValueError):
                run_novice(flow, policy=bad)
        self.assertEqual(flow.entry_calls, 0)

    def test_entry_failure_and_second_refresh_failure_never_write_again(self):
        flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
        flow.entry_fault = (1, "shape")
        with self.assertRaises(RuntimeError):
            run_novice(flow, policy=flow.policy)
        self.assertEqual(flow.count("commit"), 0)
        for mode in ("transport", "shape"):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.entry_fault = (2, mode)
                with self.assertRaises((RuntimeError, OSError)):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual((flow.count("commit"), flow.entry_calls), (1, 2))
                self.assertTrue(flow.halted)

    def test_each_read_and_commit_fault_family_stops_without_retry(self):
        cases = [("commit", 1), ("commit", 1), ("commit", 1), ("commit", 1), ("commit", 1),
                 ("quests", 1), ("wallet", 1), ("quests", 2), ("wallet", 2)]
        modes = ["transport", "code", "error", "malformed", "shape",
                 "transport", "malformed", "code", "transport"]
        for (label, at), mode in zip(cases, modes):
            with self.subTest(label=label, at=at, mode=mode):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.faults[label] = (at, mode)
                with self.assertRaises((RuntimeError, OSError)):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual(flow.count("commit"), 1 if label == "commit" or at >= 2 else 0)
                self.assertTrue(flow.halted)

    def test_commit_consume_and_wallet_are_guarded(self):
        for consumed in (None, [], [{"count": 0}], [{"itemId": "x", "count": 0}]):
            with self.subTest(consumed=consumed):
                policy = novice_policy()
                flow = FakeTaskbookFlow("novice", policy, {2000: 2})
                if consumed is not None:
                    flow.consumes["commit"] = consumed
                self.assertEqual(run_novice(flow, policy=policy)["claimed"], (2000,))
        bad_consumes = ({"count": 0}, [{"count": True}], [{"count": -1}], [{"count": 1}],
                        [{"count": "0"}], [1], "zero")
        for consumed in bad_consumes:
            with self.subTest(consumed=consumed):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.consumes["commit"] = consumed
                with self.assertRaises(RuntimeError):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual(flow.count("commit"), 1)
                self.assertTrue(flow.halted)
        flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
        flow.wallet_after["commit"] = {"ticket": 87, "yuanbao": 77}
        with self.assertRaises(RuntimeError):
            run_novice(flow, policy=flow.policy)
        self.assertEqual(flow.count("commit"), 1)
        self.assertTrue(flow.halted)

    def test_reply_rewards_must_match_official_expected_multiset(self):
        for mode in ("empty", "short", "extra", "badbool", "wrongsub", "dict"):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.give_mode = mode
                with self.assertRaises(RuntimeError):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual(flow.count("commit"), 1)
                self.assertTrue(flow.halted)

    def test_claim_must_persist_only_this_task_as_claimed(self):
        for mode in ("noop", "status1", "wrongclass", "remove_self", "extra", "mutate_other", "remove_other"):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.apply_mode = mode
                with self.assertRaises(RuntimeError):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual(flow.count("commit"), 1)
                self.assertTrue(flow.halted)

    def test_actual_items_runes_and_capacity_must_match_the_reward(self):
        for mode in ("short_item", "extra_item", "steal", "wrong_slot", "more_item", "rune"):
            with self.subTest(mode=mode):
                flow = FakeTaskbookFlow("novice", novice_policy(), {2000: 2, 2001: 2})
                flow.apply_mode = mode
                with self.assertRaises(RuntimeError):
                    run_novice(flow, policy=flow.policy)
                self.assertEqual(flow.count("commit"), 1)
                self.assertTrue(flow.halted)
        policy = novice_policy()
        policy["tasks"][2000]["expected"] = Counter({("feather", "160000001"): 1})
        policy["tasks"][2000]["items"] = Counter(); policy["tasks"][2000]["classes"] = {}
        flow = FakeTaskbookFlow("novice", policy, {2000: 2})
        flow.apply_mode = "extra_item"
        with self.assertRaises(RuntimeError):
            run_novice(flow, policy=policy)
        self.assertEqual(flow.count("commit"), 1)


if __name__ == "__main__":
    unittest.main()
