"""v0.51 竞技场／斗宠大会免费对战：零网络结算、容量零写、异常不重试与接线。"""
import copy
from datetime import datetime, timezone, timedelta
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
import lanyue_arena_battle_runner as arena

NOW = datetime(2026, 12, 20, 4, tzinfo=timezone(timedelta(hours=8)))
WALLET = "connector.roleHandler.getUserInfo"


class FakeArenaFlow:
    def __init__(self, kind="arena", used=None, enrolled=True, team=True):
        self.kind = kind
        self.policy = arena._policy()
        self.counts = {str(i): 0 for i in range(7)}
        if used is not None:
            self.counts["0"] = used
        self.enrolled = enrolled
        self.team = ["pet-a", "pet-b"] if team else []
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.money = 100
        self.reset = 1797724800000
        self.halted = False
        self.flag_override = None
        self.calls = []
        self.faults = {}
        self.counts_by = {}
        self.hooks = {}
        self.gain = 20 if kind == "arena" else 15
        self.pending = None
        self.entry_calls = 0
        self.rows = ([{"rid": "r-low", "index": 0, "p1": {"fightPower": 100}}, {"rid": "r-high", "index": 1, "p2": {"fightPower": 900}},
                      {"rid": "r-mid", "index": 0, "p1": {"fightPower": 500}}, {"rid": "self-r", "index": 0, "p1": {"fightPower": 1}},
                      {"rid": "bad-power", "index": 0, "p1": {"fightPower": True}}]
                     if kind == "arena" else
                     [{"rid": "r-low", "pets": [{"fightPower": 10}, {"fightPower": 20}]}, {"rid": "r-high", "pets": [{"fightPower": 400}, {"fightPower": 600}]},
                      {"rid": "r-mid", "pets": [{"fightPower": 150}, {"fightPower": 200}]}, {"rid": "self-r", "pets": [{"fightPower": 1}]},
                      {"rid": "bad-power", "pets": [{"fightPower": None}]}])

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[my-daily] " + message + "; stopped")

    def enter(self, slot):
        self.entry_calls += 1
        if self.halted:
            raise RuntimeError("guard stopped refresh")
        return copy.deepcopy(self.info())

    def info(self):
        week = {"resetTime": self.reset, self.kind + "Setting": {"week": copy.deepcopy(self.counts)}}
        flag_key = "applyForArenaTime" if self.kind == "arena" else "applyForPetArenaTime"
        week[flag_key] = 123 if self.enrolled else 0
        if self.flag_override is not None:
            week[flag_key] = self.flag_override
        return {"uid": "arena-fixture", "bag": {"item": {}}, "petTeam": copy.deepcopy(self.team),
                "everyDaySetting": {"resetTime": self.reset}, "everyWeekSetting": week,
                self.kind + "Money": self.money}

    def fault(self, label, mode, at=1):
        self.faults[label] = (at, mode)

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("guard stopped transport")
        label = "wallet" if route == WALLET else "home" if route.endswith(".getArenaInfo") else "begin" if route.endswith(".beginArenaBattle") else "end" if route.endswith(".endArenaBattle") else "unexpected"
        if label == "unexpected":
            raise AssertionError("unexpected route " + route)
        self.calls.append((label, copy.deepcopy(params)))
        self.counts_by[label] = self.counts_by.get(label, 0) + 1
        at, mode = self.faults.get(label, (-1, None))
        if at == self.counts_by[label]:
            if mode == "transport":
                self.halted = True
                raise OSError("lost transport")
            if mode == "code":
                return {"code": 500, "error": "server refused"}
            if mode == "malformed":
                return {"code": 200, "consume": {"count": 0}}
            if mode == "consume":
                return {"code": 200, "consume": [{"count": 1}]}
            if mode == "negconsume":
                return {"code": 200, "consume": [{"count": -1}]}
            if mode == "zero":  # zero consumption is allowed
                pass
        if label == "wallet":
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if label == "home":
            return {"code": 200, "jjcChallengeNum": ";".join(map(str, self.policy["schedule"])),
                    "self": {"rid": "self-r", "rank": 2 if self.enrolled else -1}, "recommend": copy.deepcopy(self.rows), "everyWeekSetting": {"arenaWinNumCurr": 0}}
        if label == "begin":
            if self.halted:
                raise RuntimeError("guard stopped begin")
            self.pending = params["targetId"]
            reply = {"code": 200, "userData": {"rid": self.pending}}
            if mode == "bad-rid":
                reply["userData"]["rid"] = "other"
            if mode == "no-rid":
                reply = {"code": 200}
            if mode == "wallet":
                self.wallet["yuanbao"] -= 1
            if mode == "zero":
                reply["consume"] = [{"count": 0}]
            return reply
        if mode == "wallet":
            self.wallet["ticket"] -= 20
        if label == "end" and self.pending is not None:
            if params != {"targetId": self.pending, "win": 1}:
                raise AssertionError("bad end args")
            self.pending = None
            self.counts["0"] = self.counts.get("0", 0) + 1
            self.money += self.gain
            hook = self.hooks.get("after-end")
            if hook:
                hook(self)
            reply = {"code": 200, "give": [{"type": "coin", "subType": "arenaCoin", "count": self.gain}]}
            if mode == "zero":
                reply["consume"] = [{"count": 0}]
            return reply
        raise AssertionError("end without pending")


def run_fake(flow, max_rounds=0, mode="lowest"):
    sleeps = []
    out = io.StringIO()
    with patch.object(teacher_trial, "enter", side_effect=lambda _flow, slot: flow.enter(slot)), redirect_stdout(out):
        result = arena.run(flow, flow.info(), 0, flow.kind, max_rounds, mode, sleep=sleeps.append, now=NOW)
    return result, sleeps, out.getvalue()


class ArenaBattleBehaviorTests(unittest.TestCase):
    def test_arena_all_remaining_lowest_and_settlement(self):
        f = FakeArenaFlow("arena", used=8)
        result, sleeps, out = run_fake(f)
        self.assertEqual(result, {"kind": "arena", "completed": 2, "gain_money": 40, "status": "completed"})
        self.assertEqual(f.money, 140)
        self.assertEqual(f.counts["0"], 10)
        self.assertEqual(sleeps, [22.0, 22.0, 22.0])
        self.assertEqual([p for label, p in f.calls if label == "begin"], [{"targetId": "r-low"}, {"targetId": "r-low"}])
        self.assertEqual([p for label, p in f.calls if label == "end"], [{"targetId": "r-low", "win": 1}] * 2)
        self.assertIn("未使用点券续战", out)
        self.assertFalse(any("WithTicket" in str(c) or "refreshRival" in str(c) for c in f.calls))

    def test_highest_and_first_selection(self):
        for mode, rid in (("highest", "r-high"), ("first", "r-low")):
            with self.subTest(mode=mode):
                f = FakeArenaFlow("arena", used=0)
                result, _, _ = run_fake(f, 1, mode)
                self.assertEqual(result["completed"], 1)
                self.assertEqual([p for label, p in f.calls if label == "begin"], [{"targetId": rid}])

    def test_max_rounds_caps_but_never_exceeds_remaining(self):
        f = FakeArenaFlow("arena", used=7)
        result, _, _ = run_fake(f, 2, "lowest")
        self.assertEqual((result["completed"], f.counts["0"], f.entry_calls), (2, 9, 3))
        f = FakeArenaFlow("arena", used=9)
        result, _, _ = run_fake(f, 5, "lowest")
        self.assertEqual((result["completed"], f.counts["0"], result["status"]), (1, 10, "completed"))

    def test_used_zero_missing_day_key_is_free_and_zero_give_still_wallet_only(self):
        f = FakeArenaFlow("arena", used=None)
        f.counts = {str(i): 0 for i in range(1, 7)}  # real Sunday returns no "0" key
        f.fault("begin", "zero")
        f.fault("end", "zero")
        result, _, _ = run_fake(f, 1)
        self.assertEqual((result["completed"], f.counts["0"]), (1, 1))
        self.assertEqual(f.counts, {"0": 1, **{str(i): 0 for i in range(1, 7)}})

    def test_pet_requires_team_then_free_quota_not_enrollment(self):
        for kw, status in (({"enrolled": False, "team": False}, "no_team"),
                           ({"team": False}, "no_team"), ({"used": 10}, "no_free_attempts")):
            with self.subTest(status=status, kw=kw):
                f = FakeArenaFlow("petArena", **kw)
                result, sleeps, _ = run_fake(f)
                self.assertEqual((result["status"], result["completed"], result["gain_money"]), (status, 0, 0))
                self.assertEqual([l for l, _ in f.calls if l == "wallet"], [])
                self.assertEqual(sleeps, [])

    def test_unregistered_free_battles_do_not_submit_registration(self):
        for kind in ("arena", "petArena"):
            f = FakeArenaFlow(kind, used=9, enrolled=False)
            result, _, out = run_fake(f)
            self.assertEqual((result["completed"], f.counts["0"]), (1, 10))
            self.assertIn("不自动报名", out)
            self.assertFalse(any(label not in ("home", "wallet", "begin", "end") for label, _ in f.calls))
            self.assertEqual(f.wallet, {"ticket": 88, "yuanbao": 77})

    def test_unregistered_unchanged_balance_is_valid_only_with_confirmed_free_count(self):
        for kind in ("arena", "petArena"):
            f = FakeArenaFlow(kind, used=9, enrolled=False)
            f.gain = 0
            result, _, out = run_fake(f)
            self.assertEqual((result["completed"], result["gain_money"], f.counts["0"]), (1,0,10))
            self.assertIn("未见%s奖励到账" % ("竞技币" if kind == "arena" else "斗宠积分"), out)
            f = FakeArenaFlow(kind, used=9, enrolled=False)
            f.gain = -1
            with self.assertRaises(RuntimeError):
                run_fake(f)
            self.assertTrue(f.halted)

    def test_home_only_week_counter_and_pet_display_power(self):
        class HomeOnly(FakeArenaFlow):
            def info(self):
                data = super().info()
                data.pop("everyWeekSetting")
                data.pop("petTeam", None)
                return data
            def request(self, route, params):
                result = super().request(route, params)
                if route.endswith(".getArenaInfo"):
                    result["everyWeekSetting"][self.kind + "Setting"] = {"week": copy.deepcopy(self.counts)}
                    result["petTeam"] = copy.deepcopy(self.team)
                return result
        f = HomeOnly("petArena", used=9, enrolled=False)
        f.rows = [{"rid":"r-low", "totalScore":1000, "battleScore":950},
                  {"rid":"r-high", "totalScore":1000, "battleScore":100}]
        result, _, _ = run_fake(f, 5, "highest")
        self.assertEqual(result["completed"], 1)
        self.assertEqual([p for label,p in f.calls if label=="begin"], [{"targetId":"r-high"}])
        f = HomeOnly("petArena", used=10)
        self.assertEqual(run_fake(f)[0]["status"], "no_free_attempts")
        self.assertFalse(any(l in ("begin", "end") for l,_ in f.calls))

    def test_pet_success_uses_pet_wallet_and_waits(self):
        f = FakeArenaFlow("petArena", used=9)
        result, sleeps, _ = run_fake(f, 5, "highest")
        self.assertEqual(result, {"kind": "petArena", "completed": 1, "gain_money": 15, "status": "completed"})
        self.assertEqual(f.money, 115)
        self.assertEqual(sleeps, [2.0])
        self.assertEqual([p for label, p in f.calls if label == "begin"], [{"targetId": "r-high"}])

    def test_no_usable_recommendation_is_zero_write(self):
        for kind in ("arena", "petArena"):
            for rows in ([], [{"rid": "self-r"}], [{"rid": "bad-power"}, {"rid": ""}, "junk"]):
                with self.subTest(kind=kind, rows=rows):
                    f = FakeArenaFlow(kind, used=0)
                    f.rows = rows
                    result, sleeps, _ = run_fake(f, 0, "lowest")
                    self.assertEqual(result["status"], "no_opponent")
                    self.assertEqual(result["completed"], 0)
                    self.assertFalse(any(l in ("begin", "end") for l, _ in f.calls))
                    self.assertEqual(sleeps, [])
                    # 'first' accepts a valid row even when power fields are absent.
        f = FakeArenaFlow("arena", used=0); f.rows = [{"rid": "plain"}]
        self.assertEqual(run_fake(f, 1, "first")[0]["completed"], 1)

    def test_bad_parameters_raise_before_refresh(self):
        for args in [(True, "lowest"), (-1, "lowest"), (11, "lowest"), (None, "lowest"), (1, "bad")]:
            f = FakeArenaFlow()
            with self.assertRaises(ValueError), patch.object(teacher_trial, "enter") as enter:
                arena.run(f, f.info(), 0, "arena", args[0], args[1], now=NOW)
                enter.assert_not_called()
        for now in (datetime(2026, 12, 20), "x"):
            with self.assertRaises(ValueError):
                arena.run(f, f.info(), 0, "arena", now=now)
        with self.assertRaises(ValueError):
            arena.run(f, f.info(), 0, "other", now=NOW)
        for slot in (True, -1, 8, "0"):
            with self.assertRaises(ValueError):
                arena.run(f, f.info(), slot, "arena", now=NOW)
        with self.assertRaises(ValueError):
            arena.run(f, f.info(), 0, "arena", policy={}, now=NOW)

    def test_malformed_readonly_state_and_mismatched_daily_limit_fail_zero_write(self):
        mutations = [
            lambda f: f.policy.update(schedule=(10, 5, 5, 5, 5, 10, 9)),
            lambda f: f.__setattr__("flag_override", "yes"),
            lambda f: f.__setattr__("reset", 0),
        ]
        for mutate in mutations:
            f = FakeArenaFlow(); mutate(f)
            with self.assertRaises(RuntimeError):
                with patch.object(teacher_trial, "enter", side_effect=lambda _flow, _slot: f.info()):
                    arena.run(f, f.info(), 0, "arena", now=NOW)
            self.assertFalse(any(l in ("begin", "end") for l, _ in f.calls))
        # Directly malformed archived state: counters, currency, team, reset.
        cases = [("counts", "1"), ("counts", -1), ("counts", {"bad": 1}), ("money", "100"), ("money", -1), ("money", True), ("reset", 0), ("reset", True)]
        for field, value in cases:
            f = FakeArenaFlow()
            with patch.object(teacher_trial, "enter", side_effect=lambda _flow, _slot: copy.deepcopy(info)):
                info = f.info()
                if field == "counts":
                    info["everyWeekSetting"]["arenaSetting"]["week"] = value if isinstance(value, dict) else {"0": value}
                elif field == "money":
                    info["arenaMoney"] = value
                else:
                    info["everyDaySetting"]["resetTime"] = value
                # Refresh returns the same malformed state.
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    arena.run(f, info, 0, "arena", now=NOW)
            self.assertFalse(any(l in ("begin", "end") for l, _ in f.calls))
        f = FakeArenaFlow("petArena"); f.team = {"bad": 1}
        with patch.object(teacher_trial, "enter", side_effect=lambda _flow, _slot: copy.deepcopy(f.info())), self.assertRaises(RuntimeError):
            arena.run(f, f.info(), 0, "petArena", now=NOW)
        f = FakeArenaFlow("arena", used=11)
        with patch.object(teacher_trial, "enter", side_effect=lambda _flow, _slot: f.info()), self.assertRaises(RuntimeError), redirect_stdout(io.StringIO()):
            arena.run(f, f.info(), 0, "arena", now=NOW)


class ArenaBattleFaultTests(unittest.TestCase):
    def assert_fault(self, label, mode, points="begin"):
        f = FakeArenaFlow("arena", used=0)
        f.fault(label, mode)
        with redirect_stdout(io.StringIO()), self.assertRaises((RuntimeError, OSError)):
            run_fake(f, 1)
        self.assertTrue(f.halted)
        self.assertEqual(f.counts_by.get(points, 0), 1)
        self.assertEqual(f.counts["0"], 0)
        self.assertEqual(f.money, 100)
        with self.assertRaises(RuntimeError):
            f.request(WALLET, {})
        return f

    def test_begin_transport_and_business_faults_never_retry_or_settle(self):
        for mode in ("transport", "code", "malformed", "consume", "negconsume"):
            with self.subTest(mode=mode):
                f = self.assert_fault("begin", mode)
                self.assertEqual(f.counts_by.get("end", 0), 0)

    def test_end_transport_and_business_faults_never_retry_or_claim_progress(self):
        for mode in ("transport", "code", "malformed", "consume", "negconsume"):
            with self.subTest(mode=mode):
                f = self.assert_fault("end", mode, "end")
                self.assertEqual(f.counts_by["begin"], 1)
                self.assertEqual(f.counts_by["end"], 1)
                self.assertEqual(f.entry_calls, 1)  # only initial refresh; no blind post-success settlement

    def test_real_pomelo_correlated_sparse_ack_but_not_conflicting_id(self):
        from pypomelo.flow import GameLoginFlow
        from pypomelo.client import PomeloClient
        from my_daily_policy import FreeDailyFlow
        c = PomeloClient()
        c._running = True
        base = GameLoginFlow("fixture", "fixture")
        base.game = c
        flow = FreeDailyFlow(base, {})
        sent = []
        def send_in_memory(package_type, payload):
            # Actual production codec and request-ID callback dispatch, but no socket.
            request_id = c._req_id
            sent.append(c._pending[request_id]["route"])
            response = lambda msg_id, body: bytes([4]) + c.codec._write_varint(msg_id) + body
            # A response for an unrelated ID must not release this pending request.
            c._on_data(response(request_id + 10, b'{"code":200,"rid":"other"}'))
            self.assertIn(request_id, c._pending)
            c._on_data(response(request_id, b'{"code":200,"data":1}'))
        c._send_package = send_in_memory
        reply = base._request_sync(c, "scene.arenaHandler.beginArenaBattle", {"targetId":"r-1"})
        self.assertEqual(sent, ["scene.arenaHandler.beginArenaBattle"])
        arena._verify_begin_target(flow, reply, "r-1", "竞技场")
        self.assertFalse(flow.halted)
        with self.assertRaises(RuntimeError):
            arena._verify_begin_target(flow, {"code":200,"userData":{"rid":"wrong"}}, "r-1", "竞技场")
        self.assertTrue(flow.halted)

    def test_bad_or_missing_actual_target_never_sends_end(self):
        for mode in ("bad-rid", "no-rid"):
            f = FakeArenaFlow()
            f.fault("begin", mode)
            with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                run_fake(f, 1)
            self.assertEqual(f.counts_by.get("end", 0), 0)

    def test_wallet_change_on_begin_or_end_stops_immediately(self):
        for label, mode, points in (("begin", "wallet", "begin"), ("end", "wallet", "end")):
            for kind in ("arena", "petArena"):
                with self.subTest(kind=kind, label=label):
                    f = FakeArenaFlow(kind)
                    f.fault(label, mode)
                    with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                        run_fake(f, 1)
                    self.assertEqual(f.counts_by.get(points, 0), 1)
                    self.assertTrue(f.halted)
                    if label == "begin":
                        self.assertEqual(f.counts_by.get("end", 0), 0)

    def test_refresh_transport_and_guard_blocking(self):
        f = FakeArenaFlow(); f.halted = True
        with self.assertRaises(RuntimeError), redirect_stdout(io.StringIO()):
            run_fake(f)
        self.assertEqual(f.calls, [])

    def test_settlement_receipt_consistency(self):
        def scenario(mutator):
            f = FakeArenaFlow("arena", used=0)
            f.hooks["after-end"] = mutator
            with self.assertRaises(RuntimeError), redirect_stdout(io.StringIO()):
                run_fake(f, 1)
            self.assertEqual(f.counts_by["begin"], 1)
            self.assertEqual(f.counts_by["end"], 1)
            self.assertTrue(f.halted)
        def unchanged(f): f.counts["0"] -= 1
        def doubled(f): f.counts["0"] += 1
        def wrong_day(f): f.counts["0"] -= 1; f.counts["1"] += 1
        def no_gain(f): f.money -= f.gain
        def loss(f): f.money -= f.gain + 1
        def marker(f): f.reset += 1
        for mutation in (unchanged, doubled, wrong_day, no_gain, loss, marker):
            with self.subTest(mutation=mutation.__name__):
                scenario(mutation)


class ArenaBattleCatalogPolicyTests(unittest.TestCase):
    def test_catalog_and_real_keys_smoke(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual((len(TASKS), len(REAL_TASK_KEYS)), (101, 77))
        self.assertEqual(REAL_TASK_KEYS[-20:-9], ("RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        for key in ("RUN_ARENA", "RUN_PET_ARENA"):
            task = TASKS[key]
            raw = default_options(key)
            self.assertEqual(raw, {"rounds": "all", "opponent": "lowest",
                                   "battle_seconds": 22 if key=="RUN_ARENA" else 2,
                                   "round_seconds": 22 if key=="RUN_ARENA" else 8})
            norm = normalize_options(key, raw)
            self.assertFalse(task["paid"])
            self.assertEqual(len(task["rules"]), 4)
            self.assertIn("全部剩余免费次数", summarize_options(task, norm))
        self.assertEqual(summarize_options(TASKS["RUN_ARENA"], {"rounds": "2", "opponent": "highest"}), "最多2场 · 优先较高显示战力 · 不花点券续战")
        self.assertEqual(summarize_options(TASKS["RUN_PET_ARENA"], {"rounds": "10", "opponent": "first"}), "最多10场 · 按首页推荐顺序 · 斗宠需已报名且有阵容")

    def test_engine_validation_and_defaults(self):
        engine = LegacyEngine(str(ROOT / "nonexistent-arena-fixture"))
        self.assertEqual(arena._policy(), {"schedule": (10, 5, 5, 5, 5, 10, 10), "paid_ticket": 20})
        config = engine.validate([], {})
        self.assertEqual([config[k] for k in ("ARENA_FREE_ROUNDS", "ARENA_FREE_MODE", "PET_ARENA_FREE_ROUNDS", "PET_ARENA_FREE_MODE")], [0, "lowest", 0, "lowest"])
        for key, rounds, mode, n in (("RUN_ARENA", "all", "lowest", 0), ("RUN_PET_ARENA", "10", "first", 10), ("RUN_ARENA", "1", "highest", 1)):
            c = engine.validate([key], {key: {"rounds": rounds, "opponent": mode}})
            prefix = "ARENA_FREE_" if key == "RUN_ARENA" else "PET_ARENA_FREE_"
            self.assertEqual((c[prefix + "ROUNDS"], c[prefix + "MODE"]), (n, mode))
        for bad in ({"rounds": "11", "opponent": "lowest"}, {"rounds": 1, "opponent": "lowest"}, {"rounds": "all", "opponent": "random"}, {"rounds": "all", "opponent": 1}):
            with self.assertRaises(ValueError):
                engine.validate(["RUN_ARENA"], {"RUN_ARENA": bad})

    def test_policy_isolates_legacy_and_lists_tasks(self):
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in catalog.public_catalog()["tasks"]]
        module = types.SimpleNamespace(RUN_ARENA=True, RUN_PET_ARENA=False,
                                       ARENA_BATTLE_ADAPTER=False, PET_ARENA_BATTLE_ADAPTER=False)
        self.assertEqual(configure(module, ["RUN_ARENA"], rows), {"RUN_ARENA"})
        self.assertTrue(module.ARENA_BATTLE_ADAPTER)
        self.assertFalse(module.PET_ARENA_BATTLE_ADAPTER)
        self.assertFalse(module.RUN_ARENA)
        self.assertFalse(module.RUN_PET_ARENA)
        module = types.SimpleNamespace(RUN_ARENA=False, RUN_PET_ARENA=True,
                                       ARENA_BATTLE_ADAPTER=False, PET_ARENA_BATTLE_ADAPTER=False)
        configure(module, ["RUN_PET_ARENA"], rows)
        self.assertFalse(module.ARENA_BATTLE_ADAPTER)
        self.assertTrue(module.PET_ARENA_BATTLE_ADAPTER)
        self.assertFalse(module.RUN_ARENA)
        self.assertFalse(module.RUN_PET_ARENA)
        labels = [row[0] for row in PURE_TASKS]
        self.assertIn("RUN_ARENA", labels)
        self.assertIn("RUN_PET_ARENA", labels)


if __name__ == "__main__":
    unittest.main()
