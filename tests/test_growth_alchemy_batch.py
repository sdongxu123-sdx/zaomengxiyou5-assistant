"""v0.53 成长炼丹：零网络严格适配器、官方策略、接线与异常停止合约。"""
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
import lanyue_growth_alchemy_runner as alchemy

KEY = "RUN_GROWTH_DAN"
WALLET = "connector.roleHandler.getUserInfo"
QUESTS = "scene.questHandler.getQuestList"
ACCEPT = "scene.questHandler.acceptQuest"
EXCHANGE = "scene.itemHandler.propExchange"
COMPOSE = "scene.itemHandler.compose"
COMMIT = "scene.questHandler.commitQuest"
ROUTES = {WALLET: "wallet", QUESTS: "quests", ACCEPT: "accept", EXCHANGE: "exchange",
          COMPOSE: "compose", COMMIT: "commit"}
WRITES = ("accept", "exchange", "compose", "commit")


class FakeAlchemyFlow:
    """仅内存中的服务器状态机；失败不重试，实际写入由刷新后的状态独立核对。"""
    uid = "alchemy-fixture"

    def __init__(self, **kw):
        self.policy = alchemy._policy_default()
        self.rows = {}
        self.exp = kw.get("exp", 100)
        self.maximum = kw.get("maximum", {0: 12, 1: 12})
        self.bag = {"999997": [1, 0], "999999": [1, 1]}
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {"uid": self.uid}
        self.halted = False
        self.calls, self.counts = [], Counter()
        self.entry_calls, self.entry_fault = 0, None
        self.faults, self.consumes, self.give_override = {}, {}, {}
        self.wallet_after, self.after_hooks = {}, {}
        self.commit_apply_item = True
        self.commit_apply_exp = True
        self.commit_apply_status = True
        self.commit_item_bonus = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def set_task(self, qid, status, progress=None):
        if status is None:
            self.rows.pop(qid, None)
            return
        self.rows[qid] = {"id": qid, "taskClass": 83, "status": status,
                          "progress": {} if progress is None else copy.deepcopy(progress)}

    def set_ready(self, qid, cid):
        self.set_task(qid, 2, {str(cid): 1})

    def add(self, pid, count, cls=None):
        pid = str(pid)
        if pid in self.bag:
            self.bag[pid][0] += count
        else:
            self.bag[pid] = [count, self.policy["classes"][pid] if cls is None else cls]
        if self.bag[pid][0] < 0:
            raise AssertionError("fixture inventory underflow " + pid)
        if not self.bag[pid][0]:
            del self.bag[pid]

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
        return {"uid": self.uid, "bag": {
            "itemBagMax": self.maximum[0], "consumablesBagMax": self.maximum[1],
            "item": {pid: {"id": pid, "count": val[0], "isConsume": val[1]}
                     for pid, val in self.bag.items()},
            "rune": {"fixture-rune": {"id": "fixture-rune", "count": 1}},
        }, "growthChallenge": {"exp": self.exp}}

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard blocked request")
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
            return {"code": 200, "quest": copy.deepcopy(list(self.rows.values()))}
        return getattr(self, "_" + label)(params)

    def _reply(self, label, params):
        reply = {"code": 200}
        for hook in self.after_hooks.get(label, []):
            hook(self, params)
        if label in self.consumes:
            reply["consume"] = copy.deepcopy(self.consumes[label])
        if label in self.wallet_after:
            self.wallet = copy.deepcopy(self.wallet_after[label])
        return reply

    def _accept(self, params):
        qid = params["qId"]
        self.rows[qid] = {"id": qid, "taskClass": 83, "status": 1, "progress": {}}
        reply = self._reply("accept", params)
        if "accept" in self.give_override:
            reply["give"] = copy.deepcopy(self.give_override["accept"])
        return reply

    def _exchange(self, params):
        sid, tid, amount = str(params["sId"]), str(params["tId"]), params["num"]
        if type(amount) is not int or amount <= 0 or self.bag.get(sid, [0])[0] < amount:
            raise AssertionError("fixture bad exchange")
        self.add(sid, -amount)
        self.add(tid, amount)
        return self._reply("exchange", params)

    def _recipe(self, cid):
        return next(r for t in self.policy["tasks"].values() for r in t["recipes"] if r["id"] == cid)

    def _compose(self, params):
        recipe = self._recipe(params["composeId"])
        for pid, amount in recipe["ingredients"]:
            if self.bag.get(pid, [0])[0] < amount:
                raise AssertionError("fixture missing ingredient " + pid)
        for pid, amount in recipe["ingredients"]:
            self.add(pid, -amount)
        self.add(recipe["product"], 1)
        qid = next(q for q, t in self.policy["tasks"].items() if recipe in t["recipes"])
        self.rows[qid]["status"] = 2
        self.rows[qid]["progress"] = {str(recipe["id"]): 1}
        return self._reply("compose", params)

    def _commit(self, params):
        qid = params["qId"]
        task = self.policy["tasks"][qid]
        reward = task["reward"]
        if self.commit_apply_item:
            self.add(reward["item"], reward["count"] + self.commit_item_bonus)
        if self.commit_apply_exp:
            self.exp += reward["exp"]
        if self.commit_apply_status:
            self.rows[qid]["status"] = 3
        reply = self._reply("commit", params)
        if "commit" in self.give_override:
            supplied = self.give_override["commit"]
            if supplied is not None:
                reply["give"] = copy.deepcopy(supplied)
        else:
            reply["give"] = [{"type": "coin", "subType": "growthExp", "count": reward["exp"]},
                             {"type": "item", "subType": reward["item"], "count": reward["count"]}]
        return reply


def run_fake(flow, task="all", material="exchange", slot=0, sleeps=None, policy=None):
    sleeps = [] if sleeps is None else sleeps
    stream = io.StringIO()
    with patch.object(teacher_trial, "enter", side_effect=lambda caller, idx: caller.enter(idx)), \
            redirect_stdout(stream):
        result = alchemy.run_growth_alchemy(flow, flow.info, slot, task, material,
                                            sleep=sleeps.append, policy=policy)
    return result, stream.getvalue()


class AlchemyCatalogPolicyTests(unittest.TestCase):
    def test_catalog_and_engine_expose_validated_options(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-17], KEY)
        self.assertEqual(REAL_TASK_KEYS[-16], "RUN_GROWTH_HALO")
        self.assertEqual(REAL_TASK_KEYS[-15], "RUN_WHITE_DRAGON")
        self.assertEqual(REAL_TASK_KEYS[-14], "RUN_CELEBRATION")
        self.assertEqual(REAL_TASK_KEYS[-13], "RUN_TIME_ENERGY")
        self.assertEqual(REAL_TASK_KEYS[-12], "RUN_LANDING_NEW")
        self.assertEqual(REAL_TASK_KEYS[-11], "RUN_FAIRY_FEED")
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        self.assertEqual(len(catalog.TASKS), 101)
        task = TASKS[KEY]
        self.assertEqual(task["original_name"], "成长挑战 · 免费炼丹与领奖")
        self.assertFalse(task["paid"])
        self.assertEqual(len(task["rules"]), 4)
        self.assertIn("未真写验收", "".join(task["rules"]))
        opts = task["options"]
        self.assertEqual([o["key"] for o in opts], ["task", "material"])
        self.assertEqual([c["value"] for c in opts[0]["choices"]], ["all"] + [str(i) for i in range(831039, 831048)])
        self.assertEqual([c["value"] for c in opts[1]["choices"]], ["exchange", "held"])
        self.assertEqual(default_options(KEY), {"task": "all", "material": "exchange"})
        self.assertEqual(summarize_options(task, {}), "全部可安全完成的炼丹任务 · 仅用已有高阶材料置换缺口 · 不购买不升炉")
        self.assertEqual(summarize_options(task, {"task": "831047", "material": "held"}),
                         "炼制9品丹药 · 只用已有材料不置换 · 不购买不升炉")
        normalized = normalize_options(KEY, {"task": "831040", "material": "held"})
        self.assertEqual(normalized, {"task": "831040", "material": "held"})
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        cfg = engine.validate([KEY], {KEY: {"task": "831040", "material": "held"}})
        self.assertEqual((cfg["GROWTH_DAN_TASK"], cfg["GROWTH_DAN_MATERIAL"]), ("831040", "held"))
        for bad in ({"task": "831038"}, {"task": 831039}, {"material": "buy"}, {"material": True}):
            with self.assertRaises(ValueError):
                engine.validate([KEY], {KEY: bad})

    def test_adapter_policy_and_pure_catalog_isolate_legacy_writes(self):
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        daily = types.SimpleNamespace(**{k: False for k in REAL_TASK_KEYS})
        daily.RUN_GROWTH_DAN = True
        configure(daily, [KEY], rows)
        self.assertTrue(daily.GROWTH_DAN_ADAPTER)
        self.assertFalse(daily.RUN_GROWTH_DAN)
        configure(daily, ["RUN_STOVE"], rows)
        self.assertFalse(daily.GROWTH_DAN_ADAPTER)
        self.assertFalse(daily.RUN_GROWTH_DAN)
        self.assertIn(KEY, [row[0] for row in PURE_TASKS])

    def test_official_config_and_shape_guard(self):
        p = alchemy._policy_default()
        self.assertEqual(p["exp_max"], 630)
        self.assertEqual(list(p["tasks"]), list(range(831039, 831048)))
        self.assertEqual(sum(len(t["recipes"]) for t in p["tasks"].values()), 54)
        self.assertEqual(sum(v is not None for v in p["exchange"].values()), 24)
        t = p["tasks"][831047]
        self.assertEqual(t["name"], "炼制9品丹药")
        self.assertEqual((t["reward"]["exp"], t["reward"]["item"], t["reward"]["count"]), (10, "101098039", 25))
        self.assertTrue(all(r["product"] not in dict(r["ingredients"]) for t in p["tasks"].values() for r in t["recipes"]))
        for mutate in ("tasks", "classes", "recipes", "exp"):
            bad = copy.deepcopy(p)
            if mutate == "tasks": bad["tasks"].pop(831039)
            elif mutate == "classes": bad["classes"].pop("101098039")
            elif mutate == "recipes": bad["tasks"][831039]["recipes"] = bad["tasks"][831039]["recipes"][:-1]
            else: bad["exp_max"] = True
            with self.assertRaises(ValueError):
                alchemy._checked_policy(bad)


class AlchemyBehaviorTests(unittest.TestCase):
    def test_missing_materials_skips_zero_write(self):
        f = FakeAlchemyFlow()
        result, text = run_fake(f)
        self.assertEqual(result, {"accepted": (), "exchanged": (), "crafted": (), "claimed": (), "gained": {}, "kept": ()})
        self.assertEqual(sum(f.counts[w] for w in WRITES), 0)
        self.assertIn("不提交新写入", text)
        self.assertEqual(f.rows, {})

    def test_accept_compose_claim_held_recipe_end_to_end(self):
        f = FakeAlchemyFlow()
        for pid, n in (("101025003", 1), ("101025001", 1), ("101002004", 4)):
            f.add(pid, n + 1)  # leave one of each: actual deduction and stack release must be checked
        f.rows[831040] = {"id": 831040, "taskClass": 83, "status": 3, "progress": {"3007": 1}}
        out = io.StringIO()
        with patch.object(teacher_trial, "enter", side_effect=lambda caller, idx: caller.enter(idx)), redirect_stdout(out):
            result = alchemy.run_growth_alchemy(f, f.info, 0, "831039", "held", sleep=lambda _: None)
        self.assertEqual(result["accepted"], (831039,))
        self.assertEqual(result["exchanged"], ())
        self.assertEqual(result["crafted"], (831039,))
        self.assertEqual(result["claimed"], (831039,))
        self.assertEqual(result["gained"], {"101098006": 10})
        self.assertEqual(result["kept"], ())
        self.assertEqual(f.counts["accept"], 1)
        self.assertEqual(f.counts["exchange"], 0)
        self.assertEqual(f.counts["compose"], 1)
        self.assertEqual(f.counts["commit"], 1)
        self.assertEqual(f.rows[831039], {"id": 831039, "taskClass": 83, "status": 3, "progress": {"3001": 1}})
        self.assertEqual(f.exp, 105)
        self.assertEqual(f.bag["101098006"], [10, 1])
        self.assertEqual(f.bag["101008001"], [1, f.policy["classes"]["101008001"]])
        self.assertEqual({p: f.bag[p][0] for p in ("101025003", "101025001", "101002004")},
                         {"101025003": 1, "101025001": 1, "101002004": 1})
        self.assertEqual(f.rows[831040]["status"], 3)
        self.assertEqual(f.wallet, {"ticket": 88, "yuanbao": 77})

    def _setup_exchange(self):
        f = FakeAlchemyFlow()
        f.add("101025003", 1)
        f.add("101025001", 1)
        f.add("101002005", 2)
        f.add("101002006", 2)
        return f

    def test_exchange_only_uses_owned_higher_materials_then_crafts(self):
        f = self._setup_exchange()
        result, _ = run_fake(f, "831039", "exchange")
        self.assertEqual(result["exchanged"], (("101002005", "101002004", 2), ("101002006", "101002004", 2)))
        self.assertEqual(result["crafted"], (831039,))
        self.assertEqual((result["claimed"], result["kept"]), ((831039,), ()))
        self.assertEqual((f.counts["exchange"], f.counts["compose"], f.counts["commit"]), (2, 1, 1))
        self.assertNotIn("101002004", f.bag)
        self.assertNotIn("101002005", f.bag)
        self.assertNotIn("101002006", f.bag)
        self.assertEqual(f.bag["101008001"], [1, f.policy["classes"]["101008001"]])
        self.assertEqual(f.bag["101098006"], [10, 1])
        self.assertEqual(f.exp, 105)
        self.assertEqual(f.wallet, {"ticket": 88, "yuanbao": 77})

    def test_held_policy_never_exchanges_available_sources(self):
        f = self._setup_exchange()
        result, text = run_fake(f, "831039", "held")
        self.assertEqual(sum(f.counts[w] for w in WRITES), 0)
        self.assertFalse(result["accepted"] or result["crafted"] or result["claimed"])
        self.assertEqual((f.exp, f.wallet["ticket"], f.bag["101002005"][0], f.bag["101002006"][0]), (100, 88, 2, 2))
        self.assertIn("暂无丹引齐全", text)

    def test_only_selected_task_runs_and_ready_claim_reuses_existing_reward_stack(self):
        f = FakeAlchemyFlow()
        f.add("101098006", 3)
        f.set_ready(831039, 3001)
        f.set_ready(831040, 3007)
        result, _ = run_fake(f, "831039", "exchange")
        self.assertEqual(result["accepted"], ())
        self.assertEqual(result["crafted"], ())
        self.assertEqual(result["claimed"], (831039,))
        self.assertEqual(result["gained"], {"101098006": 10})
        self.assertEqual((f.counts["accept"], f.counts["compose"], f.counts["commit"]), (0, 0, 1))
        self.assertEqual(f.bag["101098006"], [13, 1])
        self.assertEqual(f.rows[831039]["status"], 3)
        self.assertEqual(f.rows[831040], {"id": 831040, "taskClass": 83, "status": 2, "progress": {"3007": 1}})
        self.assertEqual(f.exp, 105)

    def test_claim_keeps_ready_task_without_writing_when_no_room_or_experience_cap(self):
        f = FakeAlchemyFlow(maximum={0: 12, 1: 1})
        f.set_ready(831039, 3001)
        result, _ = run_fake(f, "831039")
        self.assertEqual(result["kept"], ((831039, "no_room"),))
        self.assertFalse(result["claimed"])
        self.assertEqual(sum(f.counts[w] for w in WRITES), 0)
        self.assertEqual(f.rows[831039]["status"], 2)
        g = FakeAlchemyFlow(exp=629)
        g.set_ready(831039, 3001)
        result, _ = run_fake(g, "831039")
        self.assertEqual(result["kept"], ((831039, "exp_cap"),))
        self.assertEqual(sum(g.counts[w] for w in WRITES), 0)
        self.assertEqual((g.exp, g.rows[831039]["status"]), (629, 2))

    def test_invalid_arguments_and_policy_reject_before_entry_or_network(self):
        f = FakeAlchemyFlow()
        for args in ((True, "exchange", {}), (-1, "exchange", {}), (8, "exchange", {}),
                     ("831038", "exchange", {}), (831039, "buy", {}),
                     ("all", "exchange", {"tasks": {}})):
            with self.subTest(args=args):
                slot, material, policy = args
                with self.assertRaises(ValueError):
                    alchemy.run_growth_alchemy(f, {}, slot, "all" if slot in (True, -1, 8) else "831039",
                                               material, sleep=lambda _: None, policy=policy)
        self.assertEqual((f.entry_calls, sum(f.counts.values())), (0, 0))

    def test_each_write_transport_or_rejected_reply_stops_without_retry(self):
        cases = (("accept", "held", None), ("compose", "held", None),
                 ("exchange", "exchange", None), ("commit", "exchange", "ready"))
        for target, material, mode in cases:
            for failure in ("transport", "code", "error", "malformed"):
                with self.subTest(target=target, failure=failure):
                    if target == "exchange":
                        f = self._setup_exchange()
                    else:
                        f = FakeAlchemyFlow()
                        if material == "held":
                            for pid, n in (("101025003", 1), ("101025001", 1), ("101002004", 4)):
                                f.add(pid, n)
                        else:
                            f.set_ready(831039, 3001)
                    f.set_fault(target, failure)
                    with self.assertRaises((OSError, RuntimeError)):
                        run_fake(f, "831039", material)
                    self.assertEqual(f.counts[target], 1)
                    later = {"accept": ("exchange", "compose", "commit"), "exchange": ("compose", "commit"),
                             "compose": ("commit",), "commit": ()}[target]
                    self.assertTrue(all(f.counts[k] == 0 for k in later))
                    self.assertTrue(f.halted)

    def test_positive_unknown_consume_and_wallet_changes_stop_after_one_write(self):
        for target, kind in [(k, "consume") for k in ("accept", "commit")] + [(k, "wallet") for k in WRITES]:
                with self.subTest(target=target, kind=kind):
                    if target == "exchange":
                        f = self._setup_exchange()
                    else:
                        f = FakeAlchemyFlow()
                        if target == "commit":
                            f.set_ready(831039, 3001)
                        else:
                            for pid, n in (("101025003", 1), ("101025001", 1), ("101002004", 4)):
                                f.add(pid, n)
                    if kind == "consume":
                        f.consumes[target] = [{"count": 1}]
                    else:
                        f.wallet_after[target] = {"ticket": 66, "yuanbao": 77}
                    with self.assertRaises(RuntimeError):
                        run_fake(f, "831039")
                    self.assertEqual(f.counts[target], 1)
                    self.assertNotEqual(getattr(f, "counts")["commit"], 2)
                    if target != "commit":
                        self.assertEqual(f.counts["commit"], 0)

    def test_accept_reward_echo_and_refresh_anomalies_stop_before_compose(self):
        for problem in ("give_extra", "status", "bag", "tasks", "class"):
            with self.subTest(problem=problem):
                f = FakeAlchemyFlow()
                for pid, n in (("101025003", 1), ("101025001", 1), ("101002004", 4)):
                    f.add(pid, n)
                if problem == "give_extra":
                    f.give_override["accept"] = [{"type": "item", "subType": "101098006", "count": 10}]
                elif problem == "status":
                    f.after_hooks["accept"] = [lambda s, p: s.rows[831039].update(status=0)]
                elif problem == "bag":
                    f.after_hooks["accept"] = [lambda s, p: s.add("101025003", 1)]
                elif problem == "tasks":
                    f.rows[831040] = {"id": 831040, "taskClass": 83, "status": 1, "progress": {}}
                    f.after_hooks["accept"] = [lambda s, p: s.rows[831040].update(status=2)]
                else:
                    f.after_hooks["accept"] = [lambda s, p: s.rows[831039].update(taskClass=98)]
                with self.assertRaises(RuntimeError):
                    run_fake(f, "831039", "held")
                self.assertEqual(f.counts["accept"], 1)
                self.assertEqual(f.counts["compose"], 0)
                self.assertEqual(f.counts["commit"], 0)

    def test_exchange_refresh_checks_both_stacks_tasks_and_experience(self):
        for problem in ("extra_material", "wrong_material", "task", "exp"):
            with self.subTest(problem=problem):
                f = self._setup_exchange()
                if problem == "extra_material":
                    hook = lambda s, p: s.add("101002006", 1)
                elif problem == "wrong_material":
                    hook = lambda s, p: s.add("999997", 1)
                elif problem == "task":
                    hook = lambda s, p: s.rows.update({831040: {"id": 831040, "taskClass": 83, "status": 1, "progress": {}}})
                else:
                    hook = lambda s, p: setattr(s, "exp", s.exp + 1)
                f.after_hooks["exchange"] = [hook]
                with self.assertRaises(RuntimeError):
                    run_fake(f, "831039", "exchange")
                self.assertEqual(f.counts["exchange"], 1)
                self.assertEqual(f.counts["compose"], 0)
                self.assertEqual(f.counts["commit"], 0)

    def test_compose_actual_inventory_progress_other_task_and_experience_are_verified(self):
        for problem in ("missing_product", "extra_product", "unused_material", "exp", "status", "progress", "other"):
            with self.subTest(problem=problem):
                f = FakeAlchemyFlow()
                for pid, n in (("101025003", 2), ("101025001", 2), ("101002004", 5)):
                    f.add(pid, n)
                f.rows[831040] = {"id": 831040, "taskClass": 83, "status": 1, "progress": {}}
                def hook(s, p, what=problem):
                    if what == "missing_product": s.add("101008001", -1)
                    elif what == "extra_product": s.add("101008001", 1)
                    elif what == "unused_material": s.add("101002004", 1)
                    elif what == "exp": s.exp += 1
                    elif what == "status": s.rows[831039]["status"] = 1
                    elif what == "progress": s.rows[831039]["progress"] = {"3002": 1}
                    else: s.rows[831040]["progress"] = {"3007": 1}
                f.after_hooks["compose"] = [hook]
                with self.assertRaises(RuntimeError):
                    run_fake(f, "831039", "held")
                self.assertEqual(f.counts["accept"], 1)
                self.assertEqual(f.counts["compose"], 1)
                self.assertEqual(f.counts["commit"], 0)
                self.assertEqual(f.exp, 101 if problem == "exp" else 100)

    def test_commit_give_is_optional_but_if_present_must_match_official_reward(self):
        good = FakeAlchemyFlow()
        good.set_ready(831039, 3001)
        good.give_override["commit"] = None
        result, _ = run_fake(good, "831039")
        self.assertEqual(result["claimed"], (831039,))
        for supplied in ([], [{"type": "coin", "subType": "growthExp", "count": 5}],
                         [{"type": "coin", "subType": "growthExp", "count": 5},
                          {"type": "item", "subType": "101098006", "count": 10},
                          {"type": "coin", "subType": "growthExp", "count": 1}],
                         [{"type": "item", "subType": "101098013", "count": 10}]):
            with self.subTest(supplied=supplied):
                f = FakeAlchemyFlow()
                f.set_ready(831039, 3001)
                f.give_override["commit"] = supplied
                with self.assertRaises(RuntimeError):
                    run_fake(f, "831039")
                self.assertEqual(f.counts["commit"], 1)

    def test_commit_rewards_experience_status_and_other_tasks_are_verified_from_refresh(self):
        for problem in ("short_item", "extra_item", "no_exp", "no_status", "other_task"):
            with self.subTest(problem=problem):
                f = FakeAlchemyFlow()
                f.set_ready(831039, 3001)
                f.rows[831040] = {"id": 831040, "taskClass": 83, "status": 1, "progress": {}}
                if problem == "short_item": f.commit_apply_item = False
                elif problem == "extra_item": f.commit_item_bonus = 1
                elif problem == "no_exp": f.commit_apply_exp = False
                elif problem == "no_status": f.commit_apply_status = False
                else: f.after_hooks["commit"] = [lambda s, p: s.rows[831040].update(progress={"3007": 1})]
                with self.assertRaises(RuntimeError):
                    run_fake(f, "831039")
                self.assertEqual(f.counts["commit"], 1)
                self.assertEqual(f.counts["compose"], 0)
                self.assertEqual(f.wallet, {"ticket": 88, "yuanbao": 77})
