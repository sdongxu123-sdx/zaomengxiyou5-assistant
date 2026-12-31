"""v0.50 成长战斗：零网络守卫、官方奖励与实际入包合约、目录和适配器接线。"""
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
from lanyue.catalog import TASKS, default_options, normalize_options, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import teacher_trial
import lanyue_growth_combat_runner as growth

MAIN = "RUN_GROWTH_DUNGEON"
MAN = "RUN_GROWTH_MANHUANG"
WALLET = "connector.roleHandler.getUserInfo"
QUESTS = "scene.questHandler.getQuestList"
ACCEPT = "scene.questHandler.acceptQuest"
COMMIT = "scene.questHandler.commitQuest"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
FINISH = "scene.copyHandler.finishSingleCopy"
ROUTES = {WALLET: "wallet", QUESTS: "quests", ACCEPT: "accept", COMMIT: "commit", CREATE: "create", FINISH: "finish"}
WRITES = ("accept", "create", "finish", "commit")


class FakeGrowthFlow:
    """严格模拟服务器状态变化；不导入网络，不调用真实传输，不模拟私服。"""
    uid = "growth-fixture"

    def __init__(self, kind="main"):
        self.kind, self.policy = kind, growth._policy()
        self.rows = self.policy[kind]
        self.quests = {r["id"]: {"id": r["id"], "taskClass": 83, "status": 3,
                                 "progress": {r["progress_key"]: r["target"]}} for r in self.rows}
        self.exp = 100
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.bag = {"itemBagMax": 20, "consumablesBagMax": 20,
                    "item": {"999997": {"id": "999997", "count": 2, "isConsume": 0},
                             "999999": {"id": "999999", "count": 1, "isConsume": 1}},
                    "rune": {"fixture-rune": {"id": "fixture-rune", "count": 1}}}
        self.info = {"uid": self.uid}
        self.halted = False
        self.calls = []
        self.counts = Counter()
        self.entry_calls = 0
        self.entry_fault = None
        self.faults = {}
        self.consumes = {}
        self.give_override = {}
        self.wallet_after = {}
        self.after_hooks = {}
        self.client_rnd, self.server_rnd = 123, 4321
        self.commit_apply_item = True
        self.commit_apply_exp = True
        self.commit_apply_status = True
        self.commit_item_bonus = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def set_task(self, qid, status, value=None):
        row = next(r for r in self.rows if r["id"] == qid)
        if status is None:
            self.quests.pop(qid, None)
            return
        progress = {} if value is None else {row["progress_key"]: value}
        self.quests[qid] = {"id": qid, "taskClass": 83, "status": status, "progress": progress}

    def set_fault(self, label, mode, at=1):
        self.faults[label] = (at, mode)

    def enter(self, slot):
        self.entry_calls += 1
        if self.halted:
            raise RuntimeError("guard blocked entry")
        if self.entry_fault and self.entry_calls == self.entry_fault[0]:
            if self.entry_fault[1] == "transport":
                self.halted = True
                raise OSError("entry transport lost")
            return []
        return {"uid": self.uid, "bag": copy.deepcopy(self.bag),
                "growthChallenge": {"exp": self.exp}}

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard blocked")
        label = ROUTES.get(route)
        if label is None:
            raise AssertionError("unexpected route: " + route)
        self.counts[label] += 1
        self.calls.append((label, copy.deepcopy(params)))
        match = self.faults.get(label)
        mode = match[1] if match and match[0] == self.counts[label] else None
        if mode == "transport":
            self.halted = True
            raise OSError("transport lost: " + label)
        if mode == "code":
            return {"code": 500, "error": "fixture failure"}
        if mode == "error":
            return {"code": 200, "error": "fixture business failure"}
        if mode == "malformed":
            return []
        if label == "wallet":
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if label == "quests":
            return {"code": 200, "quest": [copy.deepcopy(v) for v in self.quests.values()]}
        if label == "accept":
            return self._accept(params)
        if label == "commit":
            return self._commit(params)
        if label == "create":
            return self._create(params)
        return self._finish(params)

    def _reply(self, label):
        reply = {"code": 200}
        if label in self.consumes:
            reply["consume"] = copy.deepcopy(self.consumes[label])
        if label in self.give_override:
            supplied = self.give_override[label]
            reply["give"] = copy.deepcopy(supplied(self, reply) if callable(supplied) else supplied)
        for hook in self.after_hooks.get(label, []):
            hook(self, reply)
        if label in self.wallet_after:
            self.wallet = copy.deepcopy(self.wallet_after[label])
        return reply

    def _accept(self, params):
        qid = params["qId"]
        self.quests[qid] = {"id": qid, "taskClass": 83, "status": 1, "progress": {}}
        return self._reply("accept")

    def _create(self, params):
        if not any(r["mid"] == params["mid"] for r in self.rows):
            raise AssertionError("unlisted dungeon")
        reply = self._reply("create")
        reply["rnd"] = self.server_rnd
        return reply

    def _finish(self, params):
        if params["rnd"] != self.server_rnd ^ self.client_rnd:
            raise AssertionError("rnd mismatch")
        # 使用最近一次开局的目标，验证回执只推进该任务。
        mid = self.last_create_mid
        task = next(r for r in self.rows if r["mid"] == mid)
        row = self.quests[task["id"]]
        key = task["progress_key"]
        value = row["progress"].get(key, 0) + 1
        row["progress"] = {key: value}
        row["status"] = 2 if value == task["target"] else 1
        return self._reply("finish")

    def _commit(self, params):
        task = next(r for r in self.rows if r["id"] == params["qId"])
        if self.commit_apply_item:
            count = task["count"] + self.commit_item_bonus
            pid = task["item"]
            if pid in self.bag["item"]:
                self.bag["item"][pid]["count"] += count
            else:
                self.bag["item"][pid] = {"id": pid, "count": count, "isConsume": task["item_class"]}
        if self.commit_apply_exp:
            self.exp += task["exp"]
        if self.commit_apply_status:
            self.quests[task["id"]]["status"] = 3
        reply = {"code": 200, "give": [
            {"type": "coin", "subType": "growthExp", "count": task["exp"]},
            {"type": "item", "subType": task["item"], "count": task["count"]},
        ]}
        if "commit" in self.give_override:
            supplied = self.give_override["commit"]
            reply["give"] = copy.deepcopy(supplied(self, reply) if callable(supplied) else supplied)
        if "commit" in self.consumes:
            reply["consume"] = copy.deepcopy(self.consumes["commit"])
        for hook in self.after_hooks.get("commit", []):
            hook(self, reply)
        if "commit" in self.wallet_after:
            self.wallet = copy.deepcopy(self.wallet_after["commit"])
        return reply


_original_request = FakeGrowthFlow.request


def _request_with_create(self, route, params):
    result = _original_request(self, route, params)
    if ROUTES.get(route) == "create" and isinstance(result, dict) and result.get("code") == 200:
        self.last_create_mid = params["mid"]
    return result


FakeGrowthFlow.request = _request_with_create


def run_flow(flow, task="all", battles=None, sleeps=None, policy=None):
    if battles is None:
        battles = 16 if flow.kind == "main" else 20
    sleeps = [] if sleeps is None else sleeps
    fn = growth.run_growth_dungeon if flow.kind == "main" else growth.run_growth_manhuang
    with patch.object(teacher_trial, "enter", side_effect=lambda caller, slot: caller.enter(slot)), \
            patch.object(growth.random, "randint", return_value=flow.client_rnd), \
            redirect_stdout(io.StringIO()):
        return fn(flow, flow.info, 0, task, battles, sleep=sleeps.append, policy=policy)


def labels(flow, name):
    return [p for l, p in flow.calls if l == name]


class GrowthCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_two_configurable_combat_entries(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        # 前面新增了藏宝洞/黑市/妖王帖等日常入口，改用相对锚点确认两项紧接在任务册之后。
        self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index("RUN_GROWTH_ACCEPTALL") + 2], MAIN)
        self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index(MAIN) + 1], MAN)
        self.assertIn("RUN_GROWTH_ACCEPTALL", REAL_TASK_KEYS)
        g, m = TASKS[MAIN], TASKS[MAN]
        self.assertEqual((g["original_name"], m["original_name"]), (g["label"], m["label"]))
        self.assertFalse(g["paid"]); self.assertFalse(m["paid"])
        self.assertEqual([o["key"] for o in g["options"]], ["task", "battles"])
        self.assertEqual([o["key"] for o in m["options"]], ["task", "battles"])
        self.assertEqual(len(g["options"][0]["choices"]), 17)
        self.assertEqual(len(m["options"][0]["choices"]), 5)
        self.assertEqual(default_options(MAIN), {"task": "all", "battles": "16"})
        self.assertEqual(default_options(MAN), {"task": "all", "battles": "20"})
        self.assertEqual([c["value"] for c in g["options"][1]["choices"]], ["16", "8", "4", "1"])
        self.assertEqual([c["value"] for c in m["options"][1]["choices"]], ["20", "10", "5", "1"])
        self.assertIn("最多16场", summarize_options(g, default_options(MAIN)))
        self.assertIn("最多20场", summarize_options(m, default_options(MAN)))
        self.assertIn("东极妙严宫", summarize_options(g, {"task": "831016", "battles": "8"}))
        self.assertIn("鹿吴之山", summarize_options(m, {"task": "831038", "battles": "5"}))
        for task in (g, m):
            self.assertTrue(any("未真写验收" in r for r in task["rules"]))
            self.assertTrue(any("不重试" in r or "不重发" not in r for r in task["rules"]))
            self.assertEqual(normalize_options(task["key"], {}), default_options(task["key"]))
        names = {row[0] for row in PURE_TASKS}
        self.assertTrue({MAIN, MAN} <= names)

    def test_engine_validates_task_and_battle_choices_before_worker(self):
        engine = LegacyEngine.validate
        config = engine(None, [MAIN, MAN], {
            MAIN: {"task": "831016", "battles": "8"}, MAN: {"task": "831038", "battles": "5"}})
        self.assertEqual(config["GROWTH_DUNGEON_TASK"], "831016")
        self.assertEqual(config["GROWTH_DUNGEON_BATTLES"], 8)
        self.assertEqual(config["GROWTH_MANHUANG_TASK"], "831038")
        self.assertEqual(config["GROWTH_MANHUANG_BATTLES"], 5)
        defaults = engine(None, [MAIN, MAN], {})
        self.assertEqual(defaults["GROWTH_DUNGEON_BATTLES"], 16)
        self.assertEqual(defaults["GROWTH_MANHUANG_BATTLES"], 20)
        for key, options in (
            (MAIN, {"task": "831017", "battles": "16"}), (MAN, {"task": "831001", "battles": "20"}),
            (MAIN, {"task": "all", "battles": "20"}), (MAN, {"task": "all", "battles": "21"}),
            (MAIN, {"task": "all", "battles": 16}), (MAN, {"task": 831035, "battles": "5"}),
        ):
            with self.subTest(key=key, options=options), self.assertRaises(ValueError):
                engine(None, [key], {key: options})

    def test_policy_arms_only_independent_combat_adapters(self):
        import daily_auto as module
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        for selected in ([MAIN], [MAN], [MAIN, MAN]):
            module.GROWTH_MAIN_COMBAT_ADAPTER = True
            module.GROWTH_MANHUANG_COMBAT_ADAPTER = True
            configure(module, selected, rows)
            self.assertEqual(module.GROWTH_MAIN_COMBAT_ADAPTER, MAIN in selected)
            self.assertEqual(module.GROWTH_MANHUANG_COMBAT_ADAPTER, MAN in selected)
            self.assertFalse(module.RUN_GROWTH_DUNGEON)
            self.assertFalse(module.RUN_GROWTH_MANHUANG)
            self.assertFalse(module.RUN_GROWTH_FREE)
            self.assertEqual(module.PAID_CONFIRM_BITS, "000")

    def test_official_policy_matches_twenty_free_combat_tasks_and_rewards(self):
        p = growth._policy()
        self.assertEqual(p["exp_max"], 630)
        self.assertEqual(tuple(r["id"] for r in p["main"]), growth.MAIN_IDS)
        self.assertEqual(tuple(r["mid"] for r in p["main"]), growth.MAIN_MIDS)
        self.assertEqual(tuple(r["id"] for r in p["manhuang"]), growth.MANHUANG_IDS)
        self.assertEqual([(r["multi"], r["mid"], r["target"]) for r in p["manhuang"]],
                         [(1400101 + i, 1410101 + i, 5) for i in range(4)])
        self.assertEqual((p["main"][0]["item"], p["main"][0]["count"], p["main"][0]["exp"], p["main"][0]["item_class"]),
                         ("101005002", 10, 5, 0))
        self.assertEqual((p["main"][-1]["item"], p["main"][-1]["count"], p["main"][-1]["exp"]),
                         ("101005017", 30, 20))
        self.assertEqual([(r["item"], r["count"], r["exp"], r["item_class"]) for r in p["manhuang"]],
                         [("101098046", 10, 20, 1), ("101098047", 10, 20, 1),
                          ("101098049", 10, 20, 1), ("101098050", 10, 20, 1)])
        self.assertEqual(sum(r["exp"] for r in p["main"]), 160)
        with self.assertRaises(ValueError):
            growth._checked_policy({}, "main")


class GrowthMainBehaviorTests(unittest.TestCase):
    def test_ready_main_task_claims_once_with_official_exp_and_actual_bag_delta(self):
        f = FakeGrowthFlow(); f.set_task(831001, 2, 1); sleeps = []
        out = run_flow(f, sleeps=sleeps)
        self.assertEqual(out["claimed"], (831001,)); self.assertEqual(out["completed"], (831001,))
        self.assertEqual(out["battles"], 0); self.assertEqual(out["reported_growth_exp"], 5)
        self.assertEqual(f.counts, Counter({"wallet": 3, "quests": 3, "commit": 1}))
        self.assertEqual(f.exp, 105)
        self.assertEqual(f.bag["item"]["101005002"], {"id": "101005002", "count": 10, "isConsume": 0})
        self.assertEqual(f.bag["item"]["999997"]["count"], 2)
        self.assertEqual(f.quests[831001]["status"], 3)
        self.assertEqual(sleeps, [1.2])
        self.assertEqual(labels(f, "commit"), [{"qId": 831001}])

    def test_in_progress_main_uses_official_single_player_combat_then_claims(self):
        f = FakeGrowthFlow(); f.set_task(831002, 1, 0)
        out = run_flow(f, task="831002", battles=1)
        self.assertEqual((out["battles"], out["claimed"], out["accepted"]), (1, (831002,), ()))
        self.assertEqual(labels(f, "create"), [{"mid": 6, "rnd": 123}])
        fin = labels(f, "finish")[0]
        self.assertEqual(fin, {"win": 1, "rnd": 4321 ^ 123, "star": 3, "starInfo": 7,
                               "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
                               "useMagicWeaponCnt": 0, "useBossCardCnt": 0})
        self.assertEqual(f.exp, 105)
        self.assertEqual(f.bag["item"]["101005003"]["count"], 10)
        self.assertEqual(f.quests[831002], {"id": 831002, "taskClass": 83, "status": 3, "progress": {"6": 1}})

    def test_missing_task_accepts_then_fights_and_claims_once(self):
        f = FakeGrowthFlow(); f.set_task(831003, None)
        out = run_flow(f, task="831003", battles=1)
        self.assertEqual((out["battles"], out["accepted"], out["claimed"], out["completed"]),
                         (1, (831003,), (831003,), (831003,)))
        order = [l for l, p in f.calls if l in WRITES]
        self.assertEqual(order, ["accept", "create", "finish", "commit"])
        self.assertEqual(f.counts["accept"], 1); self.assertEqual(f.exp, 105)
        self.assertEqual(f.bag["item"]["101005004"]["count"], 10)
        self.assertEqual(f.quests[831003]["status"], 3)

    def test_all_uses_official_order_and_battle_budget_stops_before_accept_or_further_writes(self):
        f = FakeGrowthFlow()
        f.set_task(831001, None); f.set_task(831002, 1, 0); f.set_task(831003, 1, 0)
        out = run_flow(f, battles=1)
        self.assertEqual((out["battles"], out["accepted"], out["claimed"]), (1, (831001,), (831001,)))
        self.assertEqual([l for l, p in f.calls if l in WRITES], ["accept", "create", "finish", "commit"])
        self.assertEqual(f.quests[831002], {"id": 831002, "taskClass": 83, "status": 1, "progress": {"6": 0}})
        self.assertEqual(f.quests[831003]["progress"], {"9": 0})

    def test_all_processes_only_actionable_tasks_and_skips_claimed(self):
        f = FakeGrowthFlow(); f.set_task(831001, 1, 0); f.set_task(831002, None); f.set_task(831003, 2, 1)
        out = run_flow(f, battles=4)
        self.assertEqual((out["battles"], out["accepted"], out["claimed"]), (2, (831002,), (831001, 831002, 831003)))
        self.assertEqual(f.counts["create"], 2); self.assertEqual(f.counts["finish"], 2); self.assertEqual(f.counts["commit"], 3)

    def test_zero_actionable_tasks_make_no_write(self):
        f = FakeGrowthFlow(); out = run_flow(f)
        self.assertEqual(out, {"battles": 0, "accepted": (), "claimed": (), "completed": (),
                               "reported_growth_exp": 0, "reported_resources": {}})
        self.assertEqual(set(f.counts), {"wallet", "quests"}); self.assertEqual(f.counts["create"], 0)

    def test_main_exp_cap_and_missing_normal_slot_skip_without_any_writes(self):
        f = FakeGrowthFlow(); f.set_task(831001, 2, 1); f.exp = 626
        self.assertEqual(run_flow(f)["claimed"], ()); self.assertEqual(set(f.counts), {"wallet", "quests"})
        f = FakeGrowthFlow(); f.set_task(831001, 2, 1)
        f.bag["itemBagMax"] = 1  # 唯一的普通格已被中性材料占用，无法容纳新的赤血石。
        self.assertEqual(run_flow(f)["claimed"], ()); self.assertEqual(set(f.counts), {"wallet", "quests"})

    def test_existing_normal_reward_stack_can_claim_without_extra_slot(self):
        f = FakeGrowthFlow(); f.set_task(831001, 2, 1); f.bag["itemBagMax"] = 1
        f.bag["item"] = {"101005002": {"id": "101005002", "count": 7, "isConsume": 0}}
        out = run_flow(f)
        self.assertEqual(out["claimed"], (831001,)); self.assertEqual(f.bag["item"]["101005002"]["count"], 17)

    def test_battle_readonly_resources_are_reported_not_counted_as_balance_or_bag(self):
        f = FakeGrowthFlow(); f.set_task(831001, 1, 0)
        resources = [{"type": "coin", "subType": "exp", "count": 88},
                     {"type": "coin", "subType": "spirit", "count": 3},
                     {"type": "petAttr", "subType": "petEXP", "count": 75},
                     {"type": "exp", "subType": "feather", "count": 1}]
        f.give_override["finish"] = resources
        out = run_flow(f, task="831001", battles=1)
        self.assertEqual(out["reported_resources"], {"coin.exp": 88, "coin.spirit": 3,
                                                     "petAttr.petEXP": 75, "exp.feather": 1})
        self.assertEqual(out["reported_growth_exp"], 5); self.assertEqual(f.exp, 105)
        self.assertNotIn("101006401", f.bag["item"])
        self.assertEqual(f.bag["item"]["999997"]["count"], 2)

    def test_invalid_arguments_and_policy_rejected_before_any_network(self):
        for kind in ("main", "manhuang"):
            fn = growth.run_growth_dungeon if kind == "main" else growth.run_growth_manhuang
            invalid = [(-1, "all", 16), (8, "all", 16), (True, "all", 16), (0, 831001, 16),
                       (0, "831017" if kind == "main" else "831039", 16),
                       (0, "all", True), (0, "all", "16"), (0, "all", 0)]
            for slot, task, battles in invalid:
                f = FakeGrowthFlow(kind)
                with self.subTest(kind=kind, slot=slot, task=task, battles=battles), self.assertRaises(ValueError):
                    fn(f, f.info, slot, task, battles, sleep=[].append, policy=f.policy)
                self.assertEqual(f.entry_calls, 0); self.assertEqual(f.calls, [])
        f = FakeGrowthFlow()
        with self.assertRaises(ValueError):
            run_flow(f, policy={})
        self.assertEqual((f.entry_calls, f.calls), (0, []))

    def test_entry_wallet_and_quest_failures_make_zero_writes_and_no_retry(self):
        for target, mode in (("entry", "transport"), ("entry", "shape"), ("wallet", "transport"),
                             ("wallet", "code"), ("wallet", "malformed"), ("quests", "error"), ("quests", "malformed")):
            f = FakeGrowthFlow(); f.set_task(831001, 1, 0)
            if target == "entry":
                f.entry_fault = (1, mode)
            else:
                f.set_fault(target, mode)
            with self.subTest(target=target, mode=mode), self.assertRaises((RuntimeError, OSError)):
                run_flow(f, task="831001", battles=1)
            self.assertTrue(f.halted)
            self.assertFalse(any(f.counts[x] for x in WRITES))
            if target != "entry":
                self.assertEqual(f.counts[target], 1)


class GrowthManhuangBehaviorTests(unittest.TestCase):
    def test_manhuang_five_free_battles_reach_target_then_only_official_reward_claimed(self):
        f = FakeGrowthFlow("manhuang"); f.set_task(831035, 1, 0)
        out = run_flow(f, task="831035", battles=5)
        self.assertEqual((out["battles"], out["claimed"], out["completed"]), (5, (831035,), (831035,)))
        self.assertEqual(f.counts["create"], 5); self.assertEqual(f.counts["finish"], 5); self.assertEqual(f.counts["commit"], 1)
        self.assertEqual(labels(f, "create"), [{"mid": 1410101, "rnd": 123}] * 5)
        self.assertEqual(set(labels(f, "finish")[0]), {"win", "rnd", "star", "starInfo"})
        self.assertEqual(labels(f, "finish")[0], {"win": 1, "rnd": 4321 ^ 123, "star": 3, "starInfo": 7})
        self.assertEqual(f.quests[831035], {"id": 831035, "taskClass": 83, "status": 3, "progress": {"1400101": 5}})
        self.assertEqual(f.exp, 120)
        self.assertEqual(f.bag["item"]["101098046"], {"id": "101098046", "count": 10, "isConsume": 1})
        self.assertEqual(f.bag["item"]["999999"]["count"], 1)
        self.assertNotIn("teamThree", str([r for r, p in f.calls]))
        self.assertEqual(set(f.counts), {"wallet", "quests", "create", "finish", "commit"})

    def test_manhuang_resumes_server_progress_and_only_budget_remaining_battles(self):
        f = FakeGrowthFlow("manhuang"); f.set_task(831038, 1, 3)
        out = run_flow(f, task="831038", battles=5)
        self.assertEqual((out["battles"], out["claimed"]), (2, (831038,)))
        self.assertEqual(f.counts["create"], 2); self.assertEqual(f.counts["finish"], 2); self.assertEqual(f.counts["commit"], 1)
        self.assertEqual(labels(f, "create")[0]["mid"], 1410104)
        self.assertEqual(f.bag["item"]["101098050"]["count"], 10); self.assertEqual(f.exp, 120)

    def test_manhuang_budget_one_preserves_progress_without_claim(self):
        f = FakeGrowthFlow("manhuang"); f.set_task(831036, 1, 0)
        out = run_flow(f, task="831036", battles=1)
        self.assertEqual((out["battles"], out["claimed"], out["completed"]), (1, (), ()))
        self.assertEqual(f.counts["create"], 1); self.assertEqual(f.counts["finish"], 1); self.assertEqual(f.counts["commit"], 0)
        self.assertEqual(f.quests[831036], {"id": 831036, "taskClass": 83, "status": 1, "progress": {"1400102": 1}})
        self.assertEqual(f.exp, 100); self.assertNotIn("101098047", f.bag["item"])

    def test_manhuang_all_four_tasks_in_official_order_default_twenty(self):
        f = FakeGrowthFlow("manhuang")
        for qid in growth.MANHUANG_IDS:
            f.set_task(qid, 1, 0)
        out = run_flow(f)
        self.assertEqual(out["battles"], 20); self.assertEqual(out["claimed"], growth.MANHUANG_IDS)
        self.assertEqual([p["mid"] for p in labels(f, "create")], sum(([1410101 + i] * 5 for i in range(4)), []))
        self.assertEqual(f.counts["commit"], 4); self.assertEqual(f.exp, 180)
        for r in f.policy["manhuang"]:
            self.assertEqual(f.bag["item"][r["item"]]["count"], 10)

    def test_manhuang_zero_actionable_is_zero_write(self):
        f = FakeGrowthFlow("manhuang"); out = run_flow(f)
        self.assertEqual((out["battles"], out["claimed"], out["reported_growth_exp"]), (0, (), 0))
        self.assertEqual(set(f.counts), {"wallet", "quests"})

    def test_manhuang_exp_cap_and_consumable_slot_skip_without_writes(self):
        f = FakeGrowthFlow("manhuang"); f.set_task(831035, 2, 5); f.exp = 620
        self.assertEqual(run_flow(f)["claimed"], ()); self.assertEqual(set(f.counts), {"wallet", "quests"})
        f = FakeGrowthFlow("manhuang"); f.set_task(831035, 2, 5)
        f.bag["itemBagMax"] = 1; f.bag["consumablesBagMax"] = 1  # 普通与唯一的消耗格均已占用，无新消耗品空位。
        self.assertEqual(run_flow(f)["claimed"], ()); self.assertEqual(set(f.counts), {"wallet", "quests"})
        f.bag["item"] = {"999997": f.bag["item"]["999997"],
                         "101098046": {"id": "101098046", "count": 4, "isConsume": 1}}
        self.assertEqual(run_flow(f)["claimed"], (831035,)); self.assertEqual(f.bag["item"]["101098046"]["count"], 14)


class GrowthWriteAnomalyTests(unittest.TestCase):
    def _prepare(self, kind, label):
        f = FakeGrowthFlow(kind)
        qid = 831001 if kind == "main" else 831035
        if label == "accept":
            f.set_task(qid, None)
        elif label == "commit":
            f.set_task(qid, 2, 1 if kind == "main" else 5)
        else:
            f.set_task(qid, 1, 0)
        return f, qid

    def _execute(self, f, qid, battles):
        return run_flow(f, task=str(qid), battles=battles)

    def test_every_read_write_fault_family_stops_at_once_without_second_request(self):
        for kind in ("main", "manhuang"):
            for label in WRITES:
                for mode in ("transport", "code", "error", "malformed"):
                    with self.subTest(kind=kind, label=label, mode=mode):
                        f, qid = self._prepare(kind, label); f.set_fault(label, mode)
                        with self.assertRaises((RuntimeError, OSError)):
                            self._execute(f, qid, 1 if kind == "main" else 5)
                        self.assertTrue(f.halted); self.assertEqual(f.counts[label], 1)
                        self.assertEqual(f.counts["commit"], 1 if label == "commit" else 0)

    def test_write_consume_positive_negative_bool_text_or_malformed_stops_each_stage(self):
        bad = [1, -1, True, "0", {}, [{"count": 0}, 1], [{"count": False}], [{"count": -1}]]
        for kind in ("main", "manhuang"):
            for label in WRITES:
                for consumed in bad:
                    with self.subTest(kind=kind, label=label, consumed=consumed):
                        f, qid = self._prepare(kind, label); f.consumes[label] = consumed
                        with self.assertRaises(RuntimeError):
                            self._execute(f, qid, 1 if kind == "main" else 5)
                        self.assertTrue(f.halted); self.assertEqual(f.counts[label], 1)
                        self.assertEqual(f.counts["commit"], 1 if label == "commit" else 0)
        # 零消耗清单是合法的无消耗显式回执。
        f, qid = self._prepare("main", "finish"); f.consumes["finish"] = [{"count": 0}]
        self.assertEqual(self._execute(f, qid, 1)["claimed"], (qid,))

    def test_wallet_change_after_any_write_stops_without_retry_or_reward_followup(self):
        for kind in ("main", "manhuang"):
            for label in WRITES:
                with self.subTest(kind=kind, label=label):
                    f, qid = self._prepare(kind, label)
                    f.wallet_after[label] = {"ticket": 87, "yuanbao": 77}
                    with self.assertRaises(RuntimeError):
                        self._execute(f, qid, 1 if kind == "main" else 5)
                    self.assertTrue(f.halted); self.assertEqual(f.counts[label], 1)
                    self.assertEqual(f.counts["commit"], 1 if label == "commit" else 0)

    def test_accept_rejects_missing_wrong_class_wrong_progress_or_other_task_mutation(self):
        mutations = {
            "noop": lambda f, r: f.quests.pop(831001),
            "class": lambda f, r: f.quests[831001].update(taskClass=99),
            "status": lambda f, r: f.quests[831001].update(status=2),
            "progress": lambda f, r: f.quests[831001].update(progress={"3": 1}),
            "other": lambda f, r: f.set_task(831002, 1, 0),
        }
        for name, hook in mutations.items():
            with self.subTest(name=name):
                f, qid = self._prepare("main", "accept"); f.after_hooks["accept"] = [hook]
                with self.assertRaises((RuntimeError, KeyError)):
                    self._execute(f, qid, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["accept"], 1); self.assertEqual(f.counts["create"], 0)

    def test_accept_rejects_extra_give_and_bag_or_exp_side_effects(self):
        changes = {
            "give": ("give_override", [{"type": "coin", "subType": "growthExp", "count": 5}]),
            "exp": ("exp_bonus", None), "bag": ("bag_side", None),
        }
        for name, (field, value) in changes.items():
            with self.subTest(name=name):
                f, qid = self._prepare("main", "accept")
                if field == "give_override":
                    f.give_override["accept"] = value
                elif field == "exp_bonus":
                    f.after_hooks["accept"] = [lambda f, r: setattr(f, "exp", f.exp + 1)]
                else:
                    f.after_hooks["accept"] = [lambda f, r: f.bag["item"]["999997"].update(count=3)]
                with self.assertRaises(RuntimeError):
                    self._execute(f, qid, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["accept"], 1); self.assertEqual(f.counts["create"], 0)

    def test_battle_finish_rejects_unknown_or_item_give_and_malformed_resource_rows(self):
        bad = [
            [{"type": "item", "subType": "101005002", "count": 10}],
            [{"type": "equipment", "subType": "sword", "count": 1}],
            [{"type": "coin", "subType": "growthExp", "count": 5}],
            [{"type": "coin", "subType": "exp", "count": True}],
            [{"type": "coin", "subType": "exp", "count": 0}],
            {"type": "coin", "subType": "exp", "count": 1},
        ]
        for value in bad:
            with self.subTest(value=value):
                f, qid = self._prepare("main", "finish"); f.give_override["finish"] = value
                with self.assertRaises(RuntimeError):
                    self._execute(f, qid, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["finish"], 1); self.assertEqual(f.counts["commit"], 0)

    def test_battle_progress_must_increase_exactly_once_for_only_target_and_reach_claim_state(self):
        def noop(f, r): f.quests[831001].update(status=1, progress={})
        def twice(f, r): f.quests[831001]["progress"] = {"3": 2}
        def full_but_in_progress(f, r): f.quests[831001]["status"] = 1
        def other_key(f, r): f.quests[831001].update(progress={"4": 1})
        def other_task(f, r): f.set_task(831002, 1, 0)
        def wrong_class(f, r): f.quests[831001]["taskClass"] = 99
        for hook in (noop, twice, full_but_in_progress, other_key, other_task, wrong_class):
            with self.subTest(hook=hook.__name__):
                f, qid = self._prepare("main", "finish"); f.after_hooks["finish"] = [hook]
                with self.assertRaises(RuntimeError):
                    self._execute(f, qid, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["finish"], 1); self.assertEqual(f.counts["commit"], 0)

    def test_battle_must_leave_bag_runes_exp_and_wallet_unchanged(self):
        def bag(f, r): f.bag["item"]["999997"]["count"] += 1
        def rune(f, r): f.bag["rune"]["fixture-rune"]["count"] += 1
        def exp(f, r): f.exp += 1
        def wallet(f, r): f.wallet_after["finish"] = {"ticket": 87, "yuanbao": 77}
        for hook in (bag, rune, exp, wallet):
            with self.subTest(hook=hook.__name__):
                f, qid = self._prepare("manhuang", "finish"); f.after_hooks["finish"] = [hook]
                with self.assertRaises(RuntimeError):
                    self._execute(f, qid, 5)
                self.assertTrue(f.halted); self.assertEqual(f.counts["finish"], 1); self.assertEqual(f.counts["commit"], 0)

    def test_commit_optional_or_exact_give_only_and_real_delta_still_rules(self):
        f, qid = self._prepare("main", "commit"); f.give_override["commit"] = None
        self.assertEqual(self._execute(f, qid, 1)["claimed"], (qid,)); self.assertEqual(f.exp, 105)
        valid = [{"type": "coin", "subType": "growthExp", "count": 5},
                 {"type": "item", "subType": "101005002", "count": 10}]
        malformed = [
            [],
            [{"type": "coin", "subType": "growthExp", "count": 4}, valid[1]],
            [valid[0], {"type": "item", "subType": "101005002", "count": 9}],
            [valid[0], {"type": "item", "subType": "101005003", "count": 10}],
            valid + [{"type": "coin", "subType": "exp", "count": 3}],
            [valid[0], {"type": "item", "subType": "101005002", "count": True}],
            "invalid", {"type": "coin"}, [dict(valid[0], count="5"), valid[1]],
        ]
        for value in malformed:
            with self.subTest(value=value):
                f, qid = self._prepare("main", "commit"); f.give_override["commit"] = value
                with self.assertRaises(RuntimeError):
                    self._execute(f, qid, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["commit"], 1)

    def test_commit_requires_claimed_marker_exact_inventory_and_exp_delta(self):
        mutations = {
            "status": lambda f: setattr(f, "commit_apply_status", False),
            "progress": lambda f: f.after_hooks.update(commit=[lambda f, r: f.quests[831035].update(progress={"1400101": 4})]),
            "other": lambda f: f.after_hooks.update(commit=[lambda f, r: f.set_task(831036, 1, 0)]),
            "noitem": lambda f: setattr(f, "commit_apply_item", False),
            "noexp": lambda f: setattr(f, "commit_apply_exp", False),
            "over": lambda f: setattr(f, "commit_item_bonus", 1),
            "side": lambda f: f.after_hooks.update(commit=[lambda f, r: f.bag["item"]["999997"].update(count=3)]),
        }
        for name, mutation in mutations.items():
            with self.subTest(mutation=name):
                f = FakeGrowthFlow("manhuang"); f.set_task(831035, 2, 5); mutation(f)
                with self.assertRaises(RuntimeError):
                    self._execute(f, 831035, 1)
                self.assertTrue(f.halted); self.assertEqual(f.counts["commit"], 1)


if __name__ == "__main__":
    unittest.main()
