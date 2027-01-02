"""v0.42 灵宠试炼：零网络假传输，验证当前周天六关和严格免费重置边界。"""
import copy
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_pet_tower_runner as pet

KEY = "RUN_PET_TOWER"
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
BEGIN = "scene.petHandler.beginChallengeDungeon"
END = "scene.petHandler.endChallengeDugeon"
RESET = "scene.petHandler.resetPetChallengeDungeon"
OMIT = object()
WRITES = (BEGIN, END, RESET)


class FakePetFlow:
    uid = "pet-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, counts=None, reset_used=0, layer=1, team=OMIT):
        counts = counts or {}
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": self.uid, "_id": "pet-role", "petDungeonSetting": {
                "layerId": layer, "trialStone": 70, "dungeonHistory": {
                    str(sid): {"dailyCnt": counts.get(sid, 1), "totalCnt": counts.get(sid, 1), "time": 0}
                    for sid in range(1, 7)
                },
            },
            "everyDaySetting": {"resetTime": 1797724800000, "cloudLadderCount": 1},
            "petDungeonTeam": ["pet-a", "pet-b"] if team is OMIT else team,
        }
        if reset_used is not OMIT:
            self.info["everyDaySetting"]["petDungeonResetCnt"] = reset_used
        self.requests = []
        self.halted = False
        self.active = None
        self.begin_error = None
        self.end_error = None
        self.reset_error = None
        self.begin_transport_fail = False
        self.end_transport_fail = False
        self.reset_transport_fail = False
        self.wallet_after_begin = None
        self.wallet_after_end = None
        self.wallet_after_reset = None
        self.begin_consume = None
        self.end_consume = None
        self.reset_consume = None
        self.end_marks_passed = True
        self.end_stone_delta = 10
        self.reset_advance = 1
        self.reset_clears = True
        self.reset_stone_delta = 0
        self.reset_uncertain_applies = False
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
            if self.entry_mutator is not None:
                self.entry_mutator(self.info)
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            return {"code": 200, "user": dict(self.wallet)}
        if self.active is None and route == END:
            raise AssertionError("finish without an accepted begin")
        if route == BEGIN:
            if self.begin_transport_fail:
                raise OSError("fixture begin response lost")
            if self.begin_error is not None:
                return {"code": 500, "error": self.begin_error}
            self.active = params["petDungeonId"]
            if self.wallet_after_begin is not None:
                self.wallet = dict(self.wallet_after_begin)
            reply = {"code": 200}
            if self.begin_consume is not None:
                reply["consume"] = copy.deepcopy(self.begin_consume)
            return reply
        if route == END:
            sid = self.active
            if self.end_transport_fail:
                if self.end_marks_passed:
                    self._pass(sid)
                self.active = None
                raise OSError("fixture finish response lost after possible settlement")
            if self.end_error is not None:
                return {"code": 500, "error": self.end_error}
            if self.end_marks_passed:
                self._pass(sid)
            self.active = None
            if self.wallet_after_end is not None:
                self.wallet = dict(self.wallet_after_end)
            reply = {"code": 200}
            if self.end_consume is not None:
                reply["consume"] = copy.deepcopy(self.end_consume)
            return reply
        if route == RESET:
            if self.reset_transport_fail:
                if self.reset_uncertain_applies:
                    self._reset()
                raise OSError("fixture reset response lost")
            if self.reset_error is not None:
                return {"code": 500, "error": self.reset_error}
            self._reset()
            if self.wallet_after_reset is not None:
                self.wallet = dict(self.wallet_after_reset)
            reply = {"code": 200}
            if self.reset_consume is not None:
                reply["consume"] = copy.deepcopy(self.reset_consume)
            return reply
        raise AssertionError("unexpected fixture route: " + route)

    def _pass(self, sid):
        setting = self.info["petDungeonSetting"]
        row = setting["dungeonHistory"][str(sid)]
        row["dailyCnt"] += int(self.end_marks_passed)
        row["totalCnt"] += int(self.end_marks_passed)
        setting["trialStone"] += self.end_stone_delta

    def _reset(self):
        eds = self.info["everyDaySetting"]
        eds["petDungeonResetCnt"] = (eds.get("petDungeonResetCnt") or 0) + self.reset_advance
        if self.reset_clears:
            for row in self.info["petDungeonSetting"]["dungeonHistory"].values():
                row["dailyCnt"] = 0
        self.info["petDungeonSetting"]["trialStone"] += self.reset_stone_delta


def run_pet(flow, rounds=1, **kwargs):
    sleeps = []
    result = pet.run(flow, flow.info, 0, rounds, sleep=sleeps.append, **kwargs)
    return result, sleeps


class PetTowerCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_daily_free_choices_without_new_directory_keys(self):
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[-24:-9], ("RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", KEY, "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        self.assertIn(KEY, REAL_TASK_KEYS)
        task = TASKS[KEY]
        self.assertEqual(task["label"], task["original_name"])
        self.assertEqual(task["label"], "灵宠试炼 · 每日六关与免费重置")
        self.assertEqual(task["group_id"], "daily-dungeons")
        self.assertFalse(task["paid"])
        # 新增「本次通关数」times：默认 all（全部可用），也可填正整数；按通过的关数计数。
        self.assertEqual(default_options(KEY), {"rounds": "2", "times": "all", "settle_seconds": 2, "round_ms": 1200})
        self.assertEqual([(o["key"], o["default"], [c["value"] for c in o.get("choices", [])]) for o in task["options"]],
                         [("rounds", "2", ["2", "1"]), ("times", "all", ["all"]), ("settle_seconds", 2, []),
                          ("round_ms", 1200, [])])
        self.assertEqual(summarize_options(task, default_options(KEY)), "今日剩余 → 可核实免费重置再一轮 · 全部可用")
        self.assertEqual(summarize_options(task, {"rounds": "1", "times": "3"}), "只打今日剩余六关 · 本次最多3关")
        rules = "\n".join(task["rules"])
        for phrase in ("官方配置", "重新进档", "字段缺省", "不重试"):
            self.assertIn(phrase, rules)
        self.assertIn(KEY, {row[0] for row in PURE_TASKS})

    def test_engine_accepts_only_two_explicit_round_choices(self):
        engine = object.__new__(LegacyEngine)
        self.assertEqual(engine.validate([KEY], {})["PET_TOWER_ROUNDS"], 2)
        self.assertIsNone(engine.validate([KEY], {})["PET_TOWER_STAGES"])
        self.assertEqual(engine.validate([KEY], {KEY: {"times": "3"}})["PET_TOWER_STAGES"], 3)
        with self.assertRaises(ValueError):
            engine.validate([KEY], {KEY: {"times": "0"}})
        for value in ("1", "2"):
            with self.subTest(value=value):
                self.assertEqual(engine.validate([KEY], {KEY: {"rounds": value}})["PET_TOWER_ROUNDS"], int(value))
        for value in ("0", "3", "auto", "sweep", "", 2, True, None):
            with self.subTest(invalid=value), self.assertRaisesRegex(ValueError, "灵宠试炼：本轮做法"):
                engine.validate([KEY], {KEY: {"rounds": value}})
        self.assertNotIn("RUN_ELITE", REAL_TASK_KEYS)

    def test_policy_enables_only_strict_adapter_for_selected_pet_tower(self):
        module = types.SimpleNamespace(RUN_PET_TOWER=False, RUN_ELITE=True,
                                       PET_TOWER_ADAPTER=False, NIGHTMARE_CARD_PAID=True)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, [KEY], rows), {KEY})
        self.assertTrue(module.RUN_PET_TOWER)
        self.assertTrue(module.PET_TOWER_ADAPTER)
        self.assertFalse(module.RUN_ELITE)
        self.assertFalse(module.NIGHTMARE_CARD_PAID)
        other = types.SimpleNamespace(RUN_PET_TOWER=True, PET_TOWER_ADAPTER=True, RUN_ELITE=False)
        configure(other, ["RUN_TEN"], rows)
        self.assertFalse(other.RUN_PET_TOWER)
        self.assertFalse(other.PET_TOWER_ADAPTER)


class PetTowerBehaviorTests(unittest.TestCase):
    def test_rounds_one_clears_only_natural_remaining_in_order(self):
        flow = FakePetFlow({1: 1, 2: 0, 3: 1, 4: 0, 5: 1, 6: 0}, reset_used=0)
        completed, sleeps = run_pet(flow, 1)
        self.assertEqual(completed, 3)
        self.assertEqual(flow.params(BEGIN), [{"petDungeonId": 2}, {"petDungeonId": 4}, {"petDungeonId": 6}])
        self.assertEqual(flow.params(END), [{"win": 1}] * 3)
        self.assertEqual(flow.count(RESET), 0)
        self.assertEqual(flow.count(WALLET), 16)  # 基线、六次关卡回读、三次开局前后与三次结算回读。
        self.assertEqual(sleeps, [2, 1.2] * 3)
        self.assertTrue(all(row["dailyCnt"] == 1 for row in flow.info["petDungeonSetting"]["dungeonHistory"].values()))
        self.assertEqual(flow.info["petDungeonSetting"]["trialStone"], 100)
        self.assertEqual(flow.info["petDungeonSetting"]["layerId"], 1)

    def test_rounds_two_clears_natural_then_explicit_free_reset_and_clears_again(self):
        flow = FakePetFlow({1: 1, 2: 1, 3: 1, 4: 1, 5: 1, 6: 0}, reset_used=0)
        completed, sleeps = run_pet(flow, 2)
        self.assertEqual(completed, 7)
        self.assertEqual(flow.params(BEGIN), [{"petDungeonId": sid} for sid in (6, 1, 2, 3, 4, 5, 6)])
        self.assertEqual(flow.params(END), [{"win": 1}] * 7)
        self.assertEqual(flow.params(RESET), [{"petDungeonId": 1}])
        reset_index = next(i for i, (route, _) in enumerate(flow.requests) if route == RESET)
        self.assertEqual([route for route, _ in flow.requests[reset_index:reset_index + 3]],
                         [RESET, ENTRY, WALLET])
        self.assertEqual(sleeps, [2, 1.2] * 7)
        self.assertEqual(flow.info["everyDaySetting"]["petDungeonResetCnt"], 1)
        self.assertTrue(all(row["dailyCnt"] == 1 for row in flow.info["petDungeonSetting"]["dungeonHistory"].values()))
        self.assertEqual(flow.info["petDungeonSetting"]["trialStone"], 140)
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})

    def test_rounds_two_with_full_progress_uses_available_free_reset_for_a_new_round(self):
        flow = FakePetFlow({sid: 1 for sid in range(1, 7)}, reset_used=0)
        completed, sleeps = run_pet(flow, 2)
        self.assertEqual(completed, 6)
        self.assertEqual(flow.params(BEGIN), [{"petDungeonId": sid} for sid in range(1, 7)])
        self.assertEqual(flow.params(RESET), [{"petDungeonId": 1}])
        self.assertEqual(sleeps, [2, 1.2] * 6)
        self.assertEqual(flow.info["petDungeonSetting"]["trialStone"], 130)

    def test_sparse_zero_reset_counter_uses_only_one_verified_free_reset(self):
        for reset_value in (OMIT, None):
            for counts in ({sid: 1 for sid in range(1, 7)}, {**{sid: 1 for sid in range(1, 6)}, 6: 0}):
                with self.subTest(counts=counts, reset_value=reset_value):
                    flow = FakePetFlow(counts, reset_used=reset_value)
                    completed, _ = run_pet(flow, 2)
                    self.assertEqual(completed, 6 + (not counts[6]))
                    self.assertEqual(flow.count(RESET), 1)
                    self.assertEqual(flow.info["everyDaySetting"]["petDungeonResetCnt"], 1)
                    self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})

    def test_sparse_reset_must_become_explicit_after_request(self):
        flow = FakePetFlow(reset_used=OMIT)
        flow.reset_advance = 0
        with self.assertRaises(RuntimeError):
            run_pet(flow, 2)
        self.assertEqual(flow.count(RESET), 1)
        self.assertEqual(flow.count(BEGIN), 0)

    def test_used_up_reset_or_round_one_never_requests_reset(self):
        for rounds, used in ((2, 1), (1, 0)):
            with self.subTest(rounds=rounds, used=used):
                flow = FakePetFlow({sid: 1 for sid in range(1, 7)}, reset_used=used)
                completed, sleeps = run_pet(flow, rounds)
                self.assertEqual(completed, 0)
                self.assertEqual(sleeps, [])
                self.assertEqual(flow.count(RESET), 0)
                self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_malformed_reset_counter_is_rejected_before_writes(self):
        for value in (True, -1, "0", 0.0, [], {}):
            with self.subTest(value=value):
                flow = FakePetFlow({6: 0}, reset_used=value)
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertTrue(flow.halted)
                self.assertFalse(any(route in WRITES for route, _ in flow.requests))

    def test_invalid_arguments_send_no_requests(self):
        for rounds in (0, 3, True, "2", None):
            flow = FakePetFlow({6: 0}, reset_used=0)
            with self.subTest(rounds=rounds), self.assertRaises(ValueError):
                pet.run(flow, flow.info, 0, rounds, sleep=lambda _: None)
            self.assertEqual(flow.requests, [])
        flow = FakePetFlow()
        for index in (-1, 8, True, "0", None):
            with self.subTest(index=index), self.assertRaises(ValueError):
                pet.run(flow, flow.info, index, 1, sleep=lambda _: None)
        with self.assertRaises(ValueError):
            pet.run(flow, [], 0, 1, sleep=lambda _: None)
        self.assertEqual(flow.requests, [])

    def test_missing_or_all_placeholder_team_blocks_clear_and_reset(self):
        for team in (None, [], ["-1", "", None], "pet-a"):
            with self.subTest(team=team):
                flow = FakePetFlow({6: 0}, reset_used=0, team=team)
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertTrue(flow.halted)
                self.assertFalse(any(route in WRITES for route, _ in flow.requests))
                flow = FakePetFlow({sid: 1 for sid in range(1, 7)}, reset_used=0, team=team)
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.count(RESET), 0)
                self.assertFalse(any(route in WRITES for route, _ in flow.requests))

    def test_begin_or_finish_error_and_positive_or_malformed_consume_stop_without_retry(self):
        cases = ("begin_error", "end_error", "begin_positive", "end_positive",
                 "begin_negative", "end_malformed")
        for case in cases:
            with self.subTest(case=case):
                flow = FakePetFlow({6: 0, 2: 0}, reset_used=0)
                if case == "begin_error":
                    flow.begin_error = "fixture begin rejected"
                elif case == "end_error":
                    flow.end_error = "fixture finish rejected"
                elif case == "begin_positive":
                    flow.begin_consume = [{"subType": "item", "count": 1}]
                elif case == "end_positive":
                    flow.end_consume = [{"subType": "ticket", "count": 1}]
                elif case == "begin_negative":
                    flow.begin_consume = [{"subType": "item", "count": -1}]
                else:
                    flow.end_consume = {"subType": "item", "count": 0}
                with self.assertRaises((RuntimeError, BatchFatal)):
                    run_pet(flow, 2)
                self.assertEqual(flow.count(BEGIN), 1)
                self.assertEqual(flow.count(END), 0 if case.startswith("begin_") else 1)
                self.assertEqual(flow.count(RESET), 0)

    def test_zero_consume_rows_do_not_trigger_stop(self):
        flow = FakePetFlow({2: 0, 4: 0, 6: 0})
        flow.begin_consume = [{"subType": "item", "count": 0}]
        flow.end_consume = []
        completed, _ = run_pet(flow, 1)
        self.assertEqual(completed, 3)

    def test_success_reply_without_actual_pass_or_with_stone_loss_stops(self):
        for flag in ("not_passed", "stone_loss"):
            with self.subTest(flag=flag):
                flow = FakePetFlow({6: 0, 2: 0}, reset_used=0)
                if flag == "not_passed":
                    flow.end_marks_passed = False
                else:
                    flow.end_stone_delta = -1
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertEqual(flow.count(BEGIN), 1)
                self.assertEqual(flow.count(END), 1)
                self.assertEqual(flow.count(RESET), 0)

    def test_wallet_change_after_begin_halts_before_wait_or_finish(self):
        flow = FakePetFlow({6: 0, 2: 0}, reset_used=0)
        flow.wallet_after_begin = {"ticket": 87, "yuanbao": 77}
        sleeps = []
        with self.assertRaises(RuntimeError):
            pet.run(flow, flow.info, 0, 2, sleep=sleeps.append)
        self.assertEqual(flow.params(BEGIN), [{"petDungeonId": 2}])
        self.assertEqual(flow.count(END), 0)
        self.assertEqual(sleeps, [])

    def test_wallet_or_day_change_after_finish_blocks_remaining_requests(self):
        for mutation in ("wallet", "day"):
            with self.subTest(mutation=mutation):
                flow = FakePetFlow({6: 0, 2: 0}, reset_used=0)
                if mutation == "wallet":
                    flow.wallet_after_end = {"ticket": 88, "yuanbao": 78}
                else:
                    flow.entry_mutator = lambda info: info["everyDaySetting"].update(resetTime=1797811200000) if info["petDungeonSetting"]["trialStone"] > 70 else None
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertEqual(flow.count(BEGIN), 1)
                self.assertEqual(flow.count(END), 1)
                self.assertEqual(flow.count(RESET), 0)

    def test_reset_error_consume_or_loss_of_reply_stops_without_second_round(self):
        cases = ("error", "consume", "transport", "unknown_applied")
        for case in cases:
            with self.subTest(case=case):
                flow = FakePetFlow({sid: 1 for sid in range(1, 7)}, reset_used=0)
                if case == "error":
                    flow.reset_error = "fixture reset rejected"
                elif case == "consume":
                    flow.reset_consume = [{"subType": "item", "count": 1}]
                elif case == "transport":
                    flow.reset_transport_fail = True
                else:
                    flow.reset_transport_fail = True
                    flow.reset_uncertain_applies = True
                with self.assertRaises((RuntimeError, BatchFatal)):
                    run_pet(flow, 2)
                self.assertEqual(flow.count(RESET), 1)
                self.assertEqual(flow.count(BEGIN), 0)
                self.assertEqual(flow.count(END), 0)

    def test_reset_reply_must_survive_counter_progress_stone_and_wallet_readback(self):
        for case in ("counter", "not_cleared", "stone", "wallet", "day", "layer"):
            with self.subTest(case=case):
                flow = FakePetFlow({sid: 1 for sid in range(1, 7)}, reset_used=0)
                if case == "counter":
                    flow.reset_advance = 0
                elif case == "not_cleared":
                    flow.reset_clears = False
                elif case == "stone":
                    flow.reset_stone_delta = -1
                elif case == "wallet":
                    flow.wallet_after_reset = {"ticket": 87, "yuanbao": 77}
                elif case == "day":
                    flow.entry_mutator = lambda info: info["everyDaySetting"].update(resetTime=1797811200000) if info["everyDaySetting"].get("petDungeonResetCnt") == 1 else None
                else:
                    flow.entry_mutator = lambda info: info["petDungeonSetting"].update(layerId=2) if info["everyDaySetting"].get("petDungeonResetCnt") == 1 else None
                with self.assertRaises(RuntimeError):
                    run_pet(flow, 2)
                self.assertEqual(flow.count(RESET), 1)
                self.assertEqual(flow.count(BEGIN), 0)

    def test_taskflow_transport_loss_halts_guard_and_forbids_followup(self):
        flow = FakePetFlow({6: 0, 2: 0}, reset_used=0)
        flow.end_transport_fail = True
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            pet.run(guard, flow.info, 0, 2, sleep=lambda _: None)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count(BEGIN), 1)
        self.assertEqual(flow.count(END), 1)
        self.assertEqual(flow.count(RESET), 0)
        before = len(flow.requests)
        with self.assertRaises(RuntimeError):
            guard.request(BEGIN, {"petDungeonId": 2})
        self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
