"""v0.48 竞技场／斗宠报名：纯离线和零网络验证，不发真实游戏请求。"""
import copy
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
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
import lanyue_arena_signup_runner as signup

ARENA = "RUN_ARENA_SIGNUP"
PET = "RUN_PET_ARENA_SIGNUP"
KEYS = (ARENA, PET)
WALLET = "connector.roleHandler.getUserInfo"
ARENA_ROUTE = "scene.arenaHandler.applyFor"
PET_ROUTE = "scene.petArenaHandler.applyFor"
ARENA_HOME = "scene.arenaHandler.getArenaInfo"
PET_HOME = "scene.petArenaHandler.getArenaInfo"
OMIT = object()
BJ = timezone(timedelta(hours=8))
OPEN_SUNDAY = datetime(2026, 12, 20, 3, 45, 57, tzinfo=BJ)


class FakeSignupFlow:
    uid = "signup-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, kind="arena", flag=OMIT, rank=-1, team="default"):
        self.kind = kind
        self.flag = flag
        self.rank = rank
        self.team = (["pet-slot"] if team == "default" and kind == "petArena" else
                     ([] if team == "default" else team))
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.bag = {"item": {"a": {"id": "100", "count": 2}, "b": {"id": "200", "count": 1}}}
        self.weekly = {} if flag is OMIT else {signup.KINDS[kind]["flag"]: flag}
        self.requests = []
        self.halted = False
        self.applied = False
        self.apply_reply = None
        self.apply_exception = None
        self.home_failure = None
        self.home_consume = None
        self.apply_apply = "flag"
        self.entry_errors = 0
        self.after_week = None
        self.after_wallet = None
        self.after_bag = None

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def enter(self, slot):
        if self.entry_errors:
            self.entry_errors -= 1
            raise RuntimeError("entry transport lost")
        weekly = self.weekly
        if self.after_week is not None:
            weekly = self.after_week
        info = {"uid": self.uid, "everyWeekSetting": copy.deepcopy(weekly), "bag": copy.deepcopy(self.bag)}
        if self.team is not None:
            info["petTeam"] = copy.deepcopy(self.team)
        return info

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def writes(self):
        return self.count(ARENA_ROUTE) + self.count(PET_ROUTE)

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard blocked")
        self.requests.append((route, copy.deepcopy(params)))
        if route == WALLET:
            wallet = self.after_wallet if self.applied and self.after_wallet is not None else self.wallet
            return {"code": 200, "user": copy.deepcopy(wallet)}
        if route in (ARENA_HOME, PET_HOME):
            if self.home_failure is not None:
                failure = self.home_failure
                if isinstance(failure, Exception):
                    raise failure
                return copy.deepcopy(failure)
            reply = {"code": 200, "everyWeekSetting": {}, "self": {"rank": self.rank}}
            if self.home_consume is not None:
                reply["consume"] = self.home_consume
            return reply
        if route in (ARENA_ROUTE, PET_ROUTE):
            if self.apply_exception is not None:
                raise self.apply_exception
            reply = {"code": 200} if self.apply_reply is None else copy.deepcopy(self.apply_reply)
            flag = signup.KINDS[self.kind]["flag"]
            if self.apply_apply == "flag":
                self.weekly[flag] = 1797725100000
            elif self.apply_apply == "zero":
                self.weekly[flag] = 0
            elif self.apply_apply == "missing":
                self.weekly.pop(flag, None)
            elif self.apply_apply == "malformed":
                self.weekly[flag] = True
            if self.after_wallet is not None:
                self.wallet = copy.deepcopy(self.after_wallet)
            if self.after_bag is not None:
                self.bag = copy.deepcopy(self.after_bag)
            self.applied = True
            return reply
        raise AssertionError("unexpected route " + route)


class SignupCatalogPolicyTests(unittest.TestCase):
    def test_catalog_batch_reuses_two_real_keys_as_fixed_free_signup(self):
        self.assertEqual(catalog.VERSION, "1.1")
        self.assertEqual(len(TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        # 两项报名确认仍紧邻注册；其前一项为后加入的通天河抢船，不再假设紧跟造梦迷宫。
        self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index("RUN_RIVER_ROB") + 1], ARENA)
        self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index(ARENA) + 1], PET)
        for key, label, summary in (
            (ARENA, "竞技场 · 每周报名确认", "仅确认本周报名 · 不布阵不对战不领奖"),
            (PET, "斗宠大会 · 每周报名确认", "仅确认本周斗宠报名 · 不布阵不对战不领奖"),
        ):
            task = TASKS[key]
            self.assertEqual((task["label"], task["original_name"], task["short_summary"]), (label, label, summary))
            self.assertFalse(task["paid"])
            self.assertEqual(task["options"], [])
            self.assertEqual(normalize_options(key, {}), {})
            self.assertEqual(summarize_options(task, {}), summary)
            self.assertIn(key, {row[0] for row in PURE_TASKS})
            rules = "\n".join(task["rules"])
            for phrase in ("不重发", "不对战", "不购买", "排名", "不领奖"):
                self.assertIn(phrase, rules)

    def test_engine_policy_exclusively_arm_new_adapters(self):
        engine = object.__new__(LegacyEngine)
        engine.validate(list(KEYS), {})
        module = types.SimpleNamespace(RUN_ARENA_SIGNUP=True, RUN_PET_ARENA_SIGNUP=False,
                                       ARENA_SIGNUP_ADAPTER=False, PET_ARENA_SIGNUP_ADAPTER=False)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in catalog.public_catalog()["tasks"]]
        self.assertEqual(configure(module, [ARENA], rows), {ARENA})
        self.assertTrue(module.ARENA_SIGNUP_ADAPTER)
        self.assertFalse(module.PET_ARENA_SIGNUP_ADAPTER)
        self.assertFalse(module.RUN_ARENA_SIGNUP)
        self.assertFalse(module.RUN_PET_ARENA_SIGNUP)
        module = types.SimpleNamespace(RUN_ARENA_SIGNUP=False, RUN_PET_ARENA_SIGNUP=True,
                                       ARENA_SIGNUP_ADAPTER=False, PET_ARENA_SIGNUP_ADAPTER=False)
        configure(module, [PET], rows)
        self.assertFalse(module.ARENA_SIGNUP_ADAPTER)
        self.assertTrue(module.PET_ARENA_SIGNUP_ADAPTER)
        self.assertFalse(module.RUN_ARENA_SIGNUP)
        self.assertFalse(module.RUN_PET_ARENA_SIGNUP)

    def test_registration_window_reference_boundaries(self):
        def at(day, hour, minute=0):
            return datetime(2026, 12, day, hour, minute, tzinfo=BJ)
        for when, expected in ((at(18, 15, 59), False), (at(18, 16), True), (at(19, 0), True),
                               (at(19, 23, 59), True), (at(20, 0), True), (at(20, 21, 59), True),
                               (at(20, 22), False), (at(21, 3), False)):
            with self.subTest(when=when):
                self.assertIs(signup.registration_open(when), expected)
        self.assertTrue(signup.registration_open(OPEN_SUNDAY.astimezone(timezone.utc)))
        with self.assertRaises(ValueError):
            signup.registration_open(datetime(2026, 12, 20, 3, 0))


class SignupBehaviorTests(unittest.TestCase):
    def execute(self, flow, kind="arena", now=OPEN_SUNDAY):
        with patch.object(teacher_trial, "enter", side_effect=lambda _flow, slot: flow.enter(slot)), redirect_stdout(io.StringIO()):
            return signup.run(flow, flow.enter(0), 0, kind, now=now)

    def test_missing_flag_and_negative_rank_register_arena_once(self):
        flow = FakeSignupFlow()
        with redirect_stdout(io.StringIO()):
            result = self.execute(flow)
        self.assertEqual(result, {"kind": "arena", "status": "registered"})
        self.assertEqual(flow.count(ARENA_ROUTE), 1)
        self.assertEqual([r for r, _ in flow.requests], [ARENA_HOME, WALLET, ARENA_ROUTE, WALLET, WALLET])
        self.assertEqual(next(p for r, p in flow.requests if r == ARENA_ROUTE), {"index": 0})
        self.assertEqual(flow.count(PET_ROUTE) + flow.count(PET_HOME), 0)
        self.assertGreater(flow.weekly["applyForArenaTime"], 0)

    def test_explicit_zero_and_pet_roster_register_pet_arena_once(self):
        flow = FakeSignupFlow("petArena", flag=0, team=[{"id": "pet-a"}])
        with redirect_stdout(io.StringIO()):
            result = self.execute(flow, "petArena")
        self.assertEqual(result, {"kind": "petArena", "status": "registered"})
        self.assertEqual(flow.count(PET_ROUTE), 1)
        self.assertEqual(flow.count(ARENA_ROUTE), 0)
        self.assertGreater(flow.weekly["applyForPetArenaTime"], 0)
        self.assertEqual(flow.team, [{"id": "pet-a"}])

    def test_positive_flag_skips_both_without_writing(self):
        for kind in ("arena", "petArena"):
            with self.subTest(kind=kind):
                flow = FakeSignupFlow(kind, flag=1797725100000)
                with redirect_stdout(io.StringIO()):
                    result = self.execute(flow, kind)
                self.assertEqual(result, {"kind": kind, "status": "already_enrolled"})
                self.assertEqual(flow.requests, [])

    def test_nonnegative_rank_alone_skips_missing_or_zero_flag(self):
        for kind, flag in (("arena", OMIT), ("arena", 0), ("petArena", OMIT)):
            with self.subTest(kind=kind, flag=flag):
                flow = FakeSignupFlow(kind, flag=flag, rank=0)
                with redirect_stdout(io.StringIO()):
                    result = self.execute(flow, kind)
                self.assertEqual(result, {"kind": kind, "status": "already_ranked"})
                self.assertEqual(flow.writes(), 0)
                self.assertEqual([r for r, _ in flow.requests], [signup.KINDS[kind]["home"]])

    def test_outside_window_zero_write_after_readonly_precheck(self):
        for when in (datetime(2026, 12, 18, 15, 59, tzinfo=BJ), datetime(2026, 12, 20, 22, tzinfo=BJ)):
            with self.subTest(when=when):
                flow = FakeSignupFlow()
                with redirect_stdout(io.StringIO()):
                    result = self.execute(flow, now=when)
                self.assertEqual(result, {"kind": "arena", "status": "outside_window"})
                self.assertEqual(flow.writes(), 0)
                self.assertEqual([r for r, _ in flow.requests], [ARENA_HOME])

    def test_pet_empty_or_missing_roster_skips_but_malformed_roster_stops(self):
        for team in ([], None):
            with self.subTest(team=team):
                flow = FakeSignupFlow("petArena", team=team)
                with redirect_stdout(io.StringIO()):
                    result = self.execute(flow, "petArena")
                self.assertEqual(result["status"], "skipped_no_team")
                self.assertEqual(flow.writes(), 0)
                self.assertEqual([r for r, _ in flow.requests], [PET_HOME])
        flow = FakeSignupFlow("petArena", team="not-a-list")
        with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            self.execute(flow, "petArena")
        self.assertTrue(flow.halted)
        self.assertEqual(flow.writes(), 0)

    def test_bad_arguments_raise_before_any_request(self):
        for kind in ("unknown", "", None, "arenaHandler"):
            flow = FakeSignupFlow()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                signup.run(flow, flow.enter(0), 0, kind, now=OPEN_SUNDAY)
            self.assertEqual(flow.requests, [])
        for slot in (-1, 8, True, "0", 1.0, None):
            flow = FakeSignupFlow()
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                signup.run(flow, flow.enter(0), slot, "arena", now=OPEN_SUNDAY)
            self.assertEqual(flow.requests, [])
        with self.assertRaises(ValueError):
            signup.run(FakeSignupFlow(), [], 0, "arena", now=OPEN_SUNDAY)
        with self.assertRaises(ValueError):
            signup.run(FakeSignupFlow(), {"uid": "x"}, 0, "arena", now=datetime(2026, 12, 20, 4, 0))

    def test_malformed_initial_flag_or_weekly_state_stops_before_write(self):
        for bad in (True, False, -1, "1797725100000", 12.5, {}, []):
            with self.subTest(flag=bad):
                flow = FakeSignupFlow(flag=bad)
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.writes(), 0)
        flow = FakeSignupFlow()
        with patch.object(teacher_trial, "enter", return_value={"uid": "x", "everyWeekSetting": None}):
            with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                signup.run(flow, flow.enter(0), 0, "arena", now=OPEN_SUNDAY)
        self.assertTrue(flow.halted)
        self.assertEqual(flow.writes(), 0)

    def test_home_failure_or_bad_rank_never_registers(self):
        for failure in ({"code": 500}, {"code": 200, "error": "busy"}, "not-a-dict", RuntimeError("transport lost"),
                        {"code": 200, "self": {}}, {"code": 200, "self": {"rank": True}},
                        {"code": 200, "self": {"rank": -2}}, {"code": 200, "self": {"rank": "1"}}):
            with self.subTest(failure=failure):
                flow = FakeSignupFlow()
                flow.home_failure = failure
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.writes(), 0)

    def test_home_unexpected_consume_stops_before_register(self):
        for consume in ([{"count": 1}], [{"count": True}], [{"count": "0"}], "zero", [None]):
            with self.subTest(consume=consume):
                flow = FakeSignupFlow()
                flow.home_consume = consume
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.writes(), 0)

    def test_wallet_bag_or_refresh_failure_before_apply_never_writes(self):
        for mutation in ("wallet_bad", "bag_bad", "entry_error", "missing_uid"):
            with self.subTest(mutation=mutation):
                flow = FakeSignupFlow()
                def bad_entry(_flow, slot, mode=mutation):
                    if mode == "entry_error":
                        raise RuntimeError("transport lost")
                    info = _flow.enter(slot)
                    if mode == "missing_uid":
                        info["uid"] = ""
                    return info
                if mutation == "wallet_bad":
                    flow.wallet["ticket"] = True
                if mutation == "bag_bad":
                    flow.bag["item"]["a"]["count"] = -1
                with patch.object(teacher_trial, "enter", side_effect=bad_entry), redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    signup.run(flow, {"uid": "ok", "everyWeekSetting": {}}, 0, "arena", now=OPEN_SUNDAY)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.writes(), 0)

    def test_apply_error_transport_or_malformed_reply_reports_once_no_retry(self):
        cases = [dict(apply_exception=RuntimeError("lost")), dict(apply_reply={"code": 500}),
                 dict(apply_reply={"code": 200, "error": "not open"}), dict(apply_reply="not-a-dict"),
                 dict(apply_reply={"error": "bad"})]
        for overrides in cases:
            with self.subTest(overrides=overrides):
                flow = FakeSignupFlow()
                for key, value in overrides.items():
                    setattr(flow, key, value)
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.count(ARENA_ROUTE), 1)
                self.assertEqual(flow.count(WALLET), 1)
                with self.assertRaises(RuntimeError):
                    flow.request(ARENA_ROUTE, {"index": 0})
                self.assertEqual(flow.count(ARENA_ROUTE), 1)

    def test_positive_negative_bool_or_malformed_consume_stops_after_single_apply(self):
        for consume in ([{"count": 1}], [{"count": -1}], [{"count": True}], [{"count": 0.0}],
                        [{"count": "0"}], [None], {"count": 0}):
            with self.subTest(consume=consume):
                flow = FakeSignupFlow()
                flow.apply_reply = {"code": 200, "consume": consume}
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.count(ARENA_ROUTE), 1)
                self.assertEqual(flow.count(WALLET), 1)

    def test_valid_zero_consume_rows_are_allowed(self):
        flow = FakeSignupFlow()
        flow.apply_reply = {"code": 200, "consume": [{"type": "coin", "count": 0}, {"count": 0}]}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.execute(flow)["status"], "registered")
        self.assertEqual(flow.count(ARENA_ROUTE), 1)

    def test_wallet_change_or_unexpected_give_after_apply_stops(self):
        for change in ("ticket", "yuanbao", "give"):
            with self.subTest(change=change):
                flow = FakeSignupFlow()
                if change == "ticket":
                    flow.after_wallet = {"ticket": 89, "yuanbao": 77}
                elif change == "yuanbao":
                    flow.after_wallet = {"ticket": 88, "yuanbao": 76}
                else:
                    flow.apply_reply = {"code": 200, "give": [{"type": "coin", "count": 1}]}
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.count(ARENA_ROUTE), 1)

    def test_unconfirmed_flag_or_changed_bag_after_apply_stops(self):
        for change in ("zero", "missing", "malformed", "bag", "badbag", "refresh"):
            with self.subTest(change=change):
                flow = FakeSignupFlow()
                if change in ("zero", "missing", "malformed"):
                    flow.apply_apply = change
                elif change == "bag":
                    flow.after_bag = copy.deepcopy(flow.bag)
                    flow.after_bag["item"]["a"]["count"] += 1
                elif change == "badbag":
                    flow.after_bag = {"item": {}}
                elif change == "refresh":
                    flow.entry_errors = 0
                    original_request = flow.request
                    def losing_after_apply(route, params):
                        result = original_request(route, params)
                        if route == ARENA_ROUTE:
                            flow.entry_errors = 1
                        return result
                    flow.request = losing_after_apply
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    self.execute(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.count(ARENA_ROUTE), 1)


if __name__ == "__main__":
    unittest.main()
