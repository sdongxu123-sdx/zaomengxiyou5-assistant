"""v0.52 精英每日任务接取：官方白名单、额度、严格回读和异常不重试（零网络）。"""
import copy
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import types
import unittest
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
import teacher_trial
import lanyue_daily_accept_runner as daily

WALLET = "connector.roleHandler.getUserInfo"
QUESTS = "scene.questHandler.getQuestList"
ACCEPT = "scene.questHandler.acceptQuest"


class FakeDailyFlow:
    def __init__(self, used=0, statuses=None, level=8):
        self.policy = daily._policy()
        self.used, self.level = used, level
        self.reset = 1797724800000
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.bag = {"item": {"101005002": {"id": "101005002", "count": 2}}, "rune": {}}
        self.quests = {}
        for qid, status in (statuses or {}).items():
            self.quests[qid] = {"id": qid, "taskClass": 2, "status": status, "progress": {"0": 0}}
        self.info = self.state()
        self.halted = False
        self.calls, self.counts, self.accepted = [], {}, []
        self.entry_calls = 0
        self.entry_fault = None
        self.faults = {}
        self.on_accept = None
        self.consume = None
        self.give = []
        self.reply_quest = None

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[my-daily] " + message + "; stopped")

    def state(self):
        return {"uid": "daily-fixture", "vip": {"level": self.level}, "bag": copy.deepcopy(self.bag),
                "everyDaySetting": {"resetTime": self.reset, "dailyQuestCnt": self.used}}

    def enter(self, slot):
        self.entry_calls += 1
        if self.entry_fault:
            at, mode = self.entry_fault
            if at == self.entry_calls:
                if mode == "transport":
                    self.halted = True
                    raise OSError("entry lost")
                if mode == "exception":
                    raise RuntimeError("entry decode failed")
                return {}
        return copy.deepcopy(self.state())

    def fault(self, label, mode, at=1):
        self.faults[label] = (at, mode)

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard stopped transport")
        label = "wallet" if route == WALLET else "quests" if route == QUESTS else "accept" if route == ACCEPT else "unexpected"
        if label == "unexpected":
            raise AssertionError("unexpected route " + route)
        self.calls.append((label, copy.deepcopy(params)))
        self.counts[label] = self.counts.get(label, 0) + 1
        at, mode = self.faults.get(label, (-1, None))
        hit = at == self.counts[label]
        if hit and mode == "transport":
            self.halted = True
            raise OSError("lost transport")
        if label == "wallet":
            if hit and mode == "malformed":
                return {"code": 200, "user": {"ticket": True, "yuanbao": 0}}
            if hit and mode == "missing":
                return {"code": 200, "user": {"ticket": 88}}
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if hit and mode == "code":
            return {"code": 500, "error": "server refused"}
        if hit and mode == "error":
            return {"code": 200, "error": "server refused"}
        if hit and mode == "malformed":
            return []
        if label == "quests":
            if hit and mode == "rows":
                return {"code": 200, "quest": {"id": 3001}}
            if hit and mode == "duplicate":
                return {"code": 200, "quest": [{"id": 3001, "taskClass": 2, "status": 1}, {"id": "3001", "taskClass": 2, "status": 1}]}
            if hit and mode == "badrow":
                return {"code": 200, "quest": [{"id": "abc", "taskClass": 2, "status": 1}]}
            return {"code": 200, "quest": [copy.deepcopy(self.quests[qid]) for qid in sorted(self.quests)]}
        qid = params["qId"]
        if self.consume is not None:
            self.calls[-1] = (label, self.consume)
        reply_qid = str(qid) if mode == "string_id" else qid
        reply = {"code": 200, "consume": copy.deepcopy(self.consume), "give": copy.deepcopy(self.give),
                 "quest": copy.deepcopy(self.reply_quest if self.reply_quest is not None else
                                         {"id": reply_qid, "taskClass": 2, "status": 1})}
        if hit and mode in ("consume", "negconsume", "boolconsume", "dictconsume"):
            reply["consume"] = {"count": 0} if mode == "dictconsume" else [{"count": {"consume": 1, "negconsume": -1, "boolconsume": True}[mode]}]
        if hit and mode == "reward":
            reply["give"] = [{"type": "item", "subType": "101005002", "count": 1}]
        if hit and mode == "rewarddict":
            reply["give"] = {"type": "item"}
        if mode == "no_quest" or (hit and mode == "no_quest"):
            reply.pop("quest")
        if hit and mode in ("wrong_id", "wrong_class", "wrong_status", "bool_status"):
            reply["quest"] = {"id": 3999 if mode == "wrong_id" else qid, "taskClass": 3 if mode == "wrong_class" else 2,
                              "status": True if mode == "bool_status" else (2 if mode == "wrong_status" else 1)}
        if hit and mode == "wallet":
            self.wallet["ticket"] -= 1
        if hit and mode == "bag":
            self.bag["item"]["101005002"]["count"] += 1
        if hit and mode == "used_same":
            pass
        elif hit and mode == "used_twice":
            self.used += 2
        else:
            self.used += 1
            if hit and mode == "reset":
                self.reset += 1
            if hit and mode == "level":
                self.level = 7
        if not (hit and mode in ("no_quest", "wrong_id", "wrong_class", "wrong_status", "bool_status")):
            if qid not in self.quests:
                self.quests[qid] = {"id": qid, "taskClass": 2, "status": 1, "progress": {}}
            else:
                self.quests[qid]["status"] = 1
            self.accepted.append(qid)
        if self.on_accept:
            self.on_accept(self, qid)
        return reply


def run_daily(flow, choice="all", limit=0, slot=0, policy=None, info=None):
    sleeps = []
    with patch.object(teacher_trial, "enter", new=lambda caller, idx: caller.enter(idx)), redirect_stdout(io.StringIO()):
        result = daily.run(flow, flow.info if info is None else info, slot, choice, limit, sleep=sleeps.append, policy=policy)
    return result, sleeps


class DailyCatalogPolicyTests(unittest.TestCase):
    def test_catalog_adds_configurable_entry_to_fixed_whitelist(self):
        self.assertEqual(catalog.VERSION, "1.1")
        self.assertEqual((len(TASKS), len(REAL_TASK_KEYS), len(set(REAL_TASK_KEYS))), (101, 77, 77))
        self.assertEqual(REAL_TASK_KEYS[-18:-9], ("RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS["RUN_ACCEPT_DAILY_TASKS"]
        self.assertEqual(task["label"], "精英每日任务 · 可选接取")
        self.assertFalse(task["paid"])
        self.assertEqual([o["key"] for o in task["options"]], ["task", "tasks", "count"])
        self.assertEqual(len(task["options"][0]["choices"]), 79)
        self.assertEqual(task["options"][1]["type"], "multi")
        self.assertEqual(len(task["options"][1]["choices"]), 77)
        self.assertEqual([c["value"] for c in task["options"][2]["choices"]], ["all", "1", "2", "3", "4", "5"])
        self.assertEqual(catalog.default_options("RUN_ACCEPT_DAILY_TASKS"), {"task": "all", "tasks": [], "count": "all"})
        picked = catalog.normalize_options("RUN_ACCEPT_DAILY_TASKS", {"task": "custom", "tasks": ["3077", "3003", "3077"]})
        self.assertEqual(picked, {"task": "custom", "tasks": ["3077", "3003"], "count": "all"})
        self.assertEqual(summarize_options(task, picked), "自选精英日常 2 项（按勾选顺序） · 用尽剩余接取额度")
        self.assertEqual(summarize_options(task, {}), "全部可接取的精英日常（按编号顺序） · 用尽剩余接取额度")
        self.assertEqual(summarize_options(task, {"task": "3007", "count": "1"}), "只接取 精英蟠桃园 · 只接取所选1项")
        self.assertEqual(summarize_options(task, {"task": "all", "count": "2"}), "全部可接取的精英日常（按编号顺序） · 最多接取2项")
        self.assertEqual(len([x for x in PURE_TASKS if x[0] == "RUN_ACCEPT_DAILY_TASKS"]), 1)
        self.assertNotIn("RUN_ACCEPT_DAILY_TASKS", catalog.DEFAULT_PLAN)

    def test_official_policy_reads_seventy_seven_and_vip_quotas(self):
        p = daily._policy()
        self.assertEqual(tuple(x["id"] for x in p["tasks"]), tuple(range(3001, 3078)))
        self.assertEqual(p["tasks"][0], {"id": 3001, "mid": 30040, "name": "精英护城弱水", "reward_id": 6801})
        self.assertEqual(p["tasks"][-1], {"id": 3077, "mid": 30800, "name": "精英七星殿", "reward_id": 6877})
        self.assertEqual(p["quotas"], (3, 4, 4, 5, 5, 5, 5, 5, 5))
        projected = __import__("json").loads((ROOT / "lanyue" / "data" / "elite_daily_tasks.json").read_text(encoding="utf-8"))
        self.assertEqual([x["id"] for x in projected], list(range(3001, 3078)))
        self.assertTrue(all(x["name"] == y["name"] and x["mid"] == y["mid"] for x, y in zip(projected, p["tasks"])))
        self.assertIs(daily._checked_policy(p), p)
        for bad in ({}, {"tasks": p["tasks"][:-1], "quotas": p["quotas"]}, {"tasks": tuple(reversed(p["tasks"])), "quotas": p["quotas"]},
                    {"tasks": p["tasks"], "quotas": (3, True)}):
            with self.assertRaises(ValueError):
                daily._checked_policy(bad)

    def test_engine_accepts_only_official_choice_and_limits(self):
        rows = [{"RUN_ACCEPT_DAILY_TASKS": {}}, {"RUN_ACCEPT_DAILY_TASKS": {"task": "3007", "count": "1"}},
                {"RUN_ACCEPT_DAILY_TASKS": {"task": "all", "count": "5"}}]
        expected = [("all", 0), ("3007", 1), ("all", 5)]
        for opts, (task, count) in zip(rows, expected):
            cfg = LegacyEngine.validate(None, ["RUN_ACCEPT_DAILY_TASKS"], opts)
            self.assertEqual((cfg["DAILY_ACCEPT_TASK"], cfg["DAILY_ACCEPT_LIMIT"]), (task, count))
        for opts in ({"task": "3000"}, {"task": "3078"}, {"task": 3001}, {"task": ["3001"]}, {"task": "831001"},
                     {"count": "6"}, {"count": "0"}, {"count": 2}, {"count": True}, {"task": "all", "count": None}):
            with self.assertRaises(ValueError):
                LegacyEngine.validate(None, ["RUN_ACCEPT_DAILY_TASKS"], {"RUN_ACCEPT_DAILY_TASKS": opts})
        cfg = LegacyEngine.validate(None, ["RUN_ACCEPT_DAILY_TASKS"], {"RUN_ACCEPT_DAILY_TASKS": {"task": "custom", "tasks": ["3077", "3003", "3055"], "count": "all"}})
        self.assertEqual(cfg["DAILY_ACCEPT_TASK"], ["3077", "3003", "3055"])
        for bad in ({"task": "custom"}, {"task": "custom", "tasks": []}, {"task": "custom", "tasks": ["3000"]},
                    {"task": "custom", "tasks": ["3001", "3001"]}, {"task": "custom", "tasks": "3001"}):
            with self.assertRaises(ValueError):
                LegacyEngine.validate(None, ["RUN_ACCEPT_DAILY_TASKS"], {"RUN_ACCEPT_DAILY_TASKS": bad})

    def test_policy_routes_only_strict_adapter_and_disables_legacy(self):
        import engine.core.daily_auto as da
        mod = types.SimpleNamespace(**{k: v for k, v in vars(da).items() if k.startswith("RUN_") and isinstance(v, bool)})
        mod.RUN_ELITE = True
        mod.RUN_ACCEPT_DAILY_TASKS = True
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        selected = configure(mod, ["RUN_ACCEPT_DAILY_TASKS"], rows)
        self.assertEqual(selected, {"RUN_ACCEPT_DAILY_TASKS"})
        self.assertTrue(mod.DAILY_ACCEPT_ADAPTER)
        self.assertFalse(mod.RUN_ACCEPT_DAILY_TASKS)
        self.assertFalse(mod.RUN_ELITE)
        self.assertEqual((da.DAILY_ACCEPT_TASK, da.DAILY_ACCEPT_LIMIT), ("all", 0))
        self.assertEqual((da.ARENA_PAID_EXTRA_TIMES, da.PET_ARENA_FREE_MODE), (0, "lowest"))


class DailyAcceptBehaviorTests(unittest.TestCase):
    def test_all_fills_exact_remaining_quota_and_skips_existing_rows(self):
        f = FakeDailyFlow(statuses={3002: 1, 3003: 2, 3004: 3})
        snapshot = (copy.deepcopy(f.wallet), copy.deepcopy(f.bag))
        result, sleeps = run_daily(f)
        self.assertEqual(result, {"accepted": (3001, 3005, 3006, 3007, 3008), "count": 5, "status": "accepted"})
        self.assertEqual(f.accepted, [3001, 3005, 3006, 3007, 3008])
        self.assertEqual((f.used, f.counts["accept"], f.counts["quests"]), (5, 5, 6))
        self.assertEqual([f.quests[q]["status"] for q in (3002, 3003, 3004)], [1, 2, 3])
        self.assertTrue(all(f.quests[q]["status"] == 1 and f.quests[q]["taskClass"] == 2 for q in result["accepted"]))
        self.assertEqual((f.wallet, f.bag), snapshot)
        self.assertEqual(sleeps, [0.5] * 9)
        self.assertEqual([p for label, p in f.calls if label == "accept"], [{"qId": q} for q in result["accepted"]])
        self.assertEqual(f.info["everyDaySetting"]["dailyQuestCnt"], 5)

    def test_single_official_choice_accepts_only_that_task(self):
        f = FakeDailyFlow(used=1)
        result, sleeps = run_daily(f, "3010")
        self.assertEqual(result, {"accepted": (3010,), "count": 1, "status": "accepted"})
        self.assertEqual([q for q in f.quests], [3010])
        self.assertEqual((f.used, sleeps), (2, [0.5]))

    def test_limit_caps_acceptances_without_spending_remaining_quota(self):
        f = FakeDailyFlow(used=1)
        result, sleeps = run_daily(f, limit=2)
        self.assertEqual(result["accepted"], (3001, 3002))
        self.assertEqual((f.used, f.counts["accept"], sleeps), (3, 2, [0.5] * 3))

    def test_all_present_as_accepted_or_claimed_causes_zero_writes(self):
        f = FakeDailyFlow(used=3, statuses={q: 1 + q % 3 for q in range(3001, 3078)})
        result, sleeps = run_daily(f)
        self.assertEqual(result, {"accepted": (), "count": 0, "status": "no_candidate"})
        self.assertEqual((f.used, f.counts.get("accept", 0), f.entry_calls, sleeps), (3, 0, 1, []))
        self.assertNotIn("accept", f.counts)
        self.assertEqual(f.counts, {"wallet": 1, "quests": 1})

    def test_exhausted_server_quota_is_read_only(self):
        f = FakeDailyFlow(used=5)
        result, sleeps = run_daily(f)
        self.assertEqual(result, {"accepted": (), "count": 0, "status": "no_quota"})
        self.assertEqual((f.used, f.counts.get("accept", 0), f.entry_calls, sleeps), (5, 0, 1, []))

    def test_one_remaining_quota_only_confirms_one_even_when_limit_is_all(self):
        f = FakeDailyFlow(used=4)
        result, sleeps = run_daily(f)
        self.assertEqual(result["accepted"], (3001,))
        self.assertEqual((f.used, f.counts["accept"], sleeps), (5, 1, [0.5]))

    def test_existing_status_zero_is_accepted_and_string_reply_id_is_normalized(self):
        f = FakeDailyFlow(statuses={3003: 0})
        f.fault("accept", "string_id")
        result, _ = run_daily(f, "3003")
        self.assertEqual(result["accepted"], (3003,))
        self.assertEqual(f.quests[3003]["status"], 1)
        self.assertEqual(f.used, 1)

    def test_zero_and_none_reward_or_consume_are_allowed(self):
        for consume, give in ((None, None), ([], []), ([{"count": 0}], [])):
            with self.subTest(consume=consume, give=give):
                f = FakeDailyFlow()
                f.consume, f.give = consume, give
                result, _ = run_daily(f, "3001")
                self.assertEqual(result["accepted"], (3001,))
                self.assertEqual((f.counts["accept"], f.used), (1, 1))

    def test_invalid_argument_types_never_touch_network_or_refresh(self):
        f = FakeDailyFlow()
        cases = [(dict(slot=True), ValueError), (dict(slot=-1), ValueError), (dict(slot=8), ValueError),
                 (dict(limit=True), ValueError), (dict(limit=-1), ValueError), (dict(limit=6), ValueError),
                 (dict(choice=3001), ValueError), (dict(choice="3000"), ValueError), (dict(choice=[]), ValueError),
                 (dict(policy={}), ValueError), (dict(info=[]), ValueError)]
        for index, (kw, error) in enumerate(cases):
            with self.subTest(kw=kw):
                fresh = FakeDailyFlow() if "info" in kw else f
                with patch.object(teacher_trial, "enter", new=lambda caller, idx: caller.enter(idx)), redirect_stdout(io.StringIO()):
                    with self.assertRaises(error):
                        daily.run(fresh, fresh.info if "info" not in kw else kw["info"], kw.get("slot", 0),
                                  kw.get("choice", "all"), kw.get("limit", 0), sleep=lambda _: None, policy=kw.get("policy"))
                self.assertEqual(fresh.calls, [], "argument case %d touched transport" % index)
                self.assertEqual(fresh.entry_calls, 0)

    def test_initial_refresh_faults_do_not_write(self):
        for mode in ("transport", "shape", "exception"):
            with self.subTest(mode=mode):
                f = FakeDailyFlow()
                f.entry_fault = (1, mode)
                with patch.object(teacher_trial, "enter", new=lambda caller, idx: caller.enter(idx)), redirect_stdout(io.StringIO()):
                    with self.assertRaises((OSError, RuntimeError)):
                        daily.run(f, f.info, 0, sleep=lambda _: None)
                self.assertTrue(f.halted)
                self.assertEqual(f.calls, [])
                self.assertEqual(f.counts, {})

    def test_malformed_initial_snapshot_is_rejected_before_accept(self):
        cases = ["wallet", "bag", "vip", "used_negative", "used_over", "reset", "rows", "duplicate", "badrow"]
        for case in cases:
            with self.subTest(case=case):
                f = FakeDailyFlow(used=-1 if case == "used_negative" else 6 if case == "used_over" else 0)
                if case == "wallet":
                    f.fault("wallet", "malformed")
                elif case == "bag":
                    f.bag["item"] = []
                elif case == "vip":
                    f.level = True
                elif case == "reset":
                    f.reset = 0
                elif case in ("rows", "duplicate", "badrow"):
                    f.fault("quests", case)
                with patch.object(teacher_trial, "enter", new=lambda caller, idx: caller.enter(idx)), redirect_stdout(io.StringIO()):
                    with self.assertRaises(RuntimeError):
                        daily.run(f, f.info, 0, sleep=lambda _: None)
                self.assertTrue(f.halted)
                self.assertNotIn("accept", f.counts)
                self.assertEqual(f.accepted, [])

    def test_accept_transport_fault_never_retries_or_refreshes(self):
        f = FakeDailyFlow()
        f.fault("accept", "transport")
        with self.assertRaises(OSError):
            run_daily(f, "3001")
        self.assertTrue(f.halted)
        self.assertEqual((f.counts["accept"], f.entry_calls, f.accepted, f.used), (1, 1, [], 0))

    def test_accept_business_or_shape_failures_stop_after_one_request(self):
        for mode in ("code", "error", "malformed", "dictconsume", "consume", "negconsume", "boolconsume",
                     "reward", "rewarddict", "no_quest", "wrong_id", "wrong_class", "wrong_status", "bool_status"):
            with self.subTest(mode=mode):
                f = FakeDailyFlow()
                f.fault("accept", mode)
                with self.assertRaises(RuntimeError):
                    run_daily(f, "3001")
                self.assertTrue(f.halted)
                self.assertEqual(f.counts["accept"], 1)
                self.assertEqual(f.entry_calls, 1)
                if mode not in ("dictconsume", "consume", "negconsume", "boolconsume", "reward", "rewarddict"):
                    self.assertEqual(f.quests, {})
                else:
                    self.assertEqual(f.quests[3001]["status"], 1)  # server may have accepted; malformed reply still stops

    def test_wallet_change_seen_in_accept_reply_stops_before_refresh(self):
        f = FakeDailyFlow()
        f.fault("accept", "wallet")
        with self.assertRaises(RuntimeError):
            run_daily(f, "3001")
        self.assertTrue(f.halted)
        self.assertEqual((f.counts.get("accept", 0), f.entry_calls), (1, 1))
        self.assertEqual(f.wallet["ticket"], 87)
        self.assertEqual(f.quests[3001]["status"], 1)

    def test_wallet_read_transport_after_request_is_not_retried(self):
        f = FakeDailyFlow()
        f.fault("wallet", "transport", at=3)  # after acceptQuest has been dispatched
        with self.assertRaises(OSError):
            run_daily(f, "3001")
        self.assertTrue(f.halted)
        self.assertEqual((f.counts.get("accept", 0), f.entry_calls), (1, 1))
        self.assertEqual(f.quests[3001]["status"], 1)

    def test_bag_change_after_refresh_stops_without_another_accept(self):
        f = FakeDailyFlow()
        f.fault("accept", "bag")
        with self.assertRaises(RuntimeError):
            run_daily(f, "3001")
        self.assertTrue(f.halted)
        self.assertEqual((f.counts["accept"], f.entry_calls), (1, 2))
        self.assertEqual(f.bag["item"]["101005002"]["count"], 3)

    def test_quota_or_identity_must_remain_same_and_increment_exactly_once(self):
        for mode in ("used_same", "used_twice", "reset", "level"):
            with self.subTest(mode=mode):
                f = FakeDailyFlow()
                f.fault("accept", mode)
                with self.assertRaises(RuntimeError):
                    run_daily(f, "3001")
                self.assertTrue(f.halted)
                self.assertEqual((f.counts["accept"], f.entry_calls), (1, 2))
                self.assertEqual(f.quests[3001]["status"], 1)

    def test_other_task_rows_must_remain_byte_for_byte_equal(self):
        f = FakeDailyFlow(statuses={3002: 1})
        def change_other(flow, qid):
            if qid == 3001:
                flow.quests[3002]["progress"]["0"] = 1
        f.on_accept = change_other
        with self.assertRaises(RuntimeError):
            run_daily(f, "3001")
        self.assertEqual((f.counts["accept"], f.entry_calls), (1, 2))

    def test_extra_or_missing_task_or_wrong_refreshed_state_stops(self):
        for mode in ("extra", "missing", "wrong_status", "wrong_class"):
            with self.subTest(mode=mode):
                f = FakeDailyFlow()
                def mutate(flow, qid, kind=mode):
                    if kind == "extra":
                        flow.quests[9999] = {"id": 9999, "taskClass": 2, "status": 1}
                    elif kind == "missing":
                        flow.quests.pop(qid)
                    elif kind == "wrong_status":
                        flow.quests[qid]["status"] = 2
                    else:
                        flow.quests[qid]["taskClass"] = 3
                f.on_accept = mutate
                with self.assertRaises(RuntimeError):
                    run_daily(f, "3001")
                self.assertTrue(f.halted)
                self.assertEqual((f.counts["accept"], f.entry_calls), (1, 2))

    def test_refresh_transport_after_server_accept_stops_without_retry(self):
        f = FakeDailyFlow()
        f.entry_fault = (2, "transport")
        with self.assertRaises(OSError):
            run_daily(f, "3001")
        self.assertTrue(f.halted)
        self.assertEqual((f.counts["accept"], f.entry_calls, f.used), (1, 2, 1))
        self.assertEqual(f.quests[3001]["status"], 1)

    def test_second_task_fault_keeps_first_confirmed_result_but_does_not_retry(self):
        f = FakeDailyFlow()
        f.fault("accept", "transport", at=2)
        with self.assertRaises(OSError):
            run_daily(f, limit=3)
        self.assertTrue(f.halted)
        self.assertEqual(f.accepted, [3001])
        self.assertEqual((f.counts["accept"], f.entry_calls, f.used), (2, 2, 1))
        self.assertEqual(f.quests[3001]["status"], 1)
        self.assertNotIn(3002, f.quests)


class DailyAcceptMultiSelectTests(unittest.TestCase):
    def test_custom_order_is_kept_and_only_selected_tasks_change(self):
        f = FakeDailyFlow(statuses={3002: 1, 3006: 2})
        before = copy.deepcopy(f.quests)
        result, sleeps = run_daily(f, ["3007", "3006", "3005", "3002"])
        self.assertEqual(result, {"accepted": (3007, 3005), "count": 2, "status": "accepted"})
        self.assertEqual(f.accepted, [3007, 3005])
        self.assertEqual((f.used, f.counts["accept"], f.entry_calls), (2, 2, 3))
        self.assertEqual(sleeps, [0.5, 0.5, 0.5])
        for qid in (3002, 3006):
            self.assertEqual(f.quests[qid], before[qid])
        self.assertFalse(any(qid not in (3007, 3005) for qid in f.quests if qid not in before))

    def test_vip_quota_caps_multi_selection(self):
        for level, allowed in ((0, [3005, 3004, 3003]), (2, [3005, 3004, 3003, 3002]), (8, [3005, 3004, 3003, 3002, 3001])):
            with self.subTest(level=level):
                f = FakeDailyFlow(level=level)
                result, _ = run_daily(f, ["3005", "3004", "3003", "3002", "3001"])
                self.assertEqual(list(result["accepted"]), allowed)
                self.assertEqual((f.used, f.counts["accept"]), (len(allowed), len(allowed)))
                self.assertTrue(all(f.quests[q]["status"] == 1 for q in allowed))

    def test_explicit_limit_cannot_exceed_remaining_vip_quota(self):
        f = FakeDailyFlow(used=3, level=2)
        result, _ = run_daily(f, ["3001", "3002", "3003"], limit=5)
        self.assertEqual(result["accepted"], (3001,))
        self.assertEqual((f.used, f.counts["accept"]), (4, 1))
        f = FakeDailyFlow(level=8)
        result, _ = run_daily(f, ["3001", "3002", "3003"], limit=2)
        self.assertEqual(result["accepted"], (3001, 3002))
        self.assertEqual((f.used, f.counts["accept"]), (2, 2))

    def test_multi_target_failure_stops_without_retry_or_extra_acceptance(self):
        f = FakeDailyFlow()
        f.fault("accept", "transport", at=2)
        with self.assertRaises(OSError):
            run_daily(f, ["3007", "3004", "3001"])
        self.assertEqual(f.accepted, [3007])
        self.assertEqual((f.counts["accept"], f.entry_calls, f.used), (2, 2, 1))
        self.assertEqual(f.quests[3007]["status"], 1)
        self.assertNotIn(3004, f.quests)
        self.assertNotIn(3001, f.quests)
        self.assertTrue(f.halted)

    def test_multi_validation_rejects_empty_duplicate_numeric_and_non_official(self):
        for choice in ([], ["3001", "3001"], [3001], "3001,3001", "3001,", "3000", ["3001", "3078"], "3001,foo"):
            with self.subTest(choice=choice):
                f = FakeDailyFlow()
                with self.assertRaises(ValueError):
                    daily.run(f, f.info, 0, choice, 0, sleep=lambda _: None, policy=f.policy)
                self.assertEqual(f.calls, [])
                self.assertEqual(f.entry_calls, 0)


if __name__ == "__main__":
    unittest.main()
