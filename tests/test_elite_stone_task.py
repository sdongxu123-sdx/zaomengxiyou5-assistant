"""v0.43 精英免费翻牌：零网络验证免费边界、奖励保留与严格逐项核对。"""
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

from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_elite_stone_runner as stone

KEY = "RUN_ELITE_STONE"
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
FINISH = "scene.copyHandler.finishSingleCopy"
CARD = "scene.copyHandler.getCard"
TURN = "scene.copyHandler.turnCard"
WRITES = (CREATE, FINISH, CARD, TURN)
MATERIAL = "101048101"


class FakeStoneFlow:
    uid = "stone-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, used=0, records=None):
        self.wallet = {"ticket": 88, "yuanbao": 77}
        records = {30010: (5, 0), 30020: (8, 0)} if records is None else records
        self.info = {
            "uid": self.uid, "_id": "stone-role",
            "everyDaySetting": {"eliteSweep": used, "resetTime": 1797724800000},
            "dungeon": {str(mid): {"passNum": passed, "dailyCount": count}
                        for mid, (passed, count) in records.items()},
            "bag": {
                "itemBagMax": 84, "consumablesBagMax": 25,
                "item": {
                    "old-stone": {"id": stone.STONE, "count": 0, "isConsume": 0},
                    "old-material": {"id": MATERIAL, "count": 5, "isConsume": 0},
                    "old-potion": {"id": "old-potion-id", "count": 2, "isConsume": 1},
                },
            },
        }
        self.requests = []
        self.halted = False
        self.client_rnd = None
        self.server_rnd = None
        self.errors = {}
        self.consume = {}
        self.give_rows = [
            {"type": "item", "subType": stone.STONE, "count": 1},
            {"type": "item", "subType": MATERIAL, "count": 2},
        ]
        self.apply_rows = None
        self.after_turn = None
        self.finish_after_loss = False
        self.turns = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def params(self, route):
        return [value for item, value in self.requests if item == route]

    def _response(self, name):
        if name not in self.errors:
            return None
        kind = self.errors[name]
        if kind == "transport":
            raise OSError("fixture response lost: " + name)
        if kind == "malformed":
            return []
        return {"code": 500, "error": "fixture " + name + " failure"}

    def _reply(self, name):
        reply = {"code": 200}
        if name in self.consume:
            reply["consume"] = copy.deepcopy(self.consume[name])
        return reply

    def _apply(self, rows):
        bag = self.info["bag"]["item"]
        for row in rows:
            if row.get("type") != "item" or row.get("subType") not in (stone.STONE, MATERIAL):
                continue
            pid, amount = row["subType"], row["count"]
            if not isinstance(amount, int) or amount <= 0:
                continue
            if pid in bag:
                bag[pid]["count"] += amount
            else:
                bag[pid] = {"id": pid, "count": amount, "isConsume": 0}

    def _settle(self):
        self.info["everyDaySetting"]["eliteSweep"] += 1
        rec = self.info["dungeon"][str(self.active_mid)]
        rec["dailyCount"] += 1

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("fixture halted; request forbidden")
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            return {"code": 200, "user": dict(self.wallet)}
        if route == CREATE:
            failed = self._response("create")
            if failed is not None:
                return failed
            self.active_mid = params["mid"]
            self.client_rnd = params["rnd"]
            self.server_rnd = 123 if "server_rnd" not in self.errors else self.errors["server_rnd"]
            reply = self._reply("create")
            reply["rnd"] = self.server_rnd
            return reply
        if route == FINISH:
            if getattr(self, "active_mid", None) is None:
                raise AssertionError("finish without accepted create")
            if params.get("rnd") != (self.server_rnd ^ self.client_rnd):
                raise AssertionError("invalid fixture rnd xor")
            if self.errors.get("finish") == "transport":
                if self.finish_after_loss:
                    self._settle()
                raise OSError("fixture finish response lost")
            failed = self._response("finish")
            if failed is not None:
                return failed
            self._settle()
            return self._reply("finish")
        if route == CARD:
            failed = self._response("card")
            if failed is not None:
                return failed
            reply = self._reply("card")
            reply["items"] = ["server-card-value"]
            return reply
        if route == TURN:
            if self.errors.get("turn") == "transport":
                self._apply(self.give_rows)
                raise OSError("fixture turn response lost")
            failed = self._response("turn")
            if failed is not None:
                return failed
            rows = copy.deepcopy(self.give_rows)
            applied = rows if self.apply_rows is None else self.apply_rows
            if callable(applied):
                applied(self, rows)
            else:
                self._apply(applied)
            self.turns += 1
            if self.after_turn is not None:
                self.after_turn(self)
            reply = self._reply("turn")
            reply["give"] = rows
            return reply
        raise AssertionError("unexpected fixture route: " + route)


def run_stone(flow, rounds=1):
    sleeps = []
    with redirect_stdout(io.StringIO()):
        result = stone.run(flow, flow.info, 0, rounds, sleep=sleeps.append)
    return result, sleeps


class EliteStoneCatalogPolicyTests(unittest.TestCase):
    def test_catalog_replaces_old_sell_strategy_and_keeps_directory_size(self):
        self.assertEqual(len(TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-24:-9],
                         ("RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        self.assertIn(KEY, REAL_TASK_KEYS)
        task = TASKS[KEY]
        self.assertEqual(task["label"], task["original_name"])
        self.assertEqual(task["label"], "精英翻牌 · 每日免费首翻与奖励保留")
        self.assertFalse(task["paid"])
        self.assertEqual(default_options(KEY), {"rounds": "4", "settle_seconds": 25})
        self.assertEqual([(o["key"], o["default"], [c["value"] for c in o.get("choices", [])]) for o in task["options"]],
                         [("rounds", "4", ["4", "3", "2", "1"]), ("settle_seconds", 25, [])])
        self.assertEqual(summarize_options(task, default_options(KEY)), "最多4次免费首翻 · 保留全部奖励")
        self.assertEqual(summarize_options(task, {"rounds": "1"}), "最多1次免费首翻 · 保留全部奖励")
        rules = "\n".join(task["rules"])
        for phrase in ("80个精英关", "不保证每次都获得强化石", "不自动出售", "不重试"):
            self.assertIn(phrase, rules)
        self.assertIn(KEY, {row[0] for row in PURE_TASKS})

    def test_engine_accepts_only_explicit_one_to_four_round_choices(self):
        engine = object.__new__(LegacyEngine)
        self.assertEqual(engine.validate([KEY], {})["ELITE_STONE_ROUNDS"], 4)
        for value in ("1", "2", "3", "4"):
            with self.subTest(value=value):
                self.assertEqual(engine.validate([KEY], {KEY: {"rounds": value}})["ELITE_STONE_ROUNDS"], int(value))
        for value in ("0", "5", "auto", "sell", "", 2, True, None):
            with self.subTest(invalid=value), self.assertRaisesRegex(ValueError, "精英翻牌：本次最多免费翻牌次数"):
                engine.validate([KEY], {KEY: {"rounds": value}})
        self.assertNotIn("RUN_ELITE", REAL_TASK_KEYS)

    def test_policy_enables_only_strict_adapter_for_selected_stone_task(self):
        module = types.SimpleNamespace(RUN_ELITE_STONE=False, RUN_ELITE=True,
                                       ELITE_STONE_ADAPTER=False, ELITE_FREE_ADAPTER=False)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, [KEY], rows), {KEY})
        self.assertTrue(module.RUN_ELITE_STONE)
        self.assertTrue(module.ELITE_STONE_ADAPTER)
        self.assertFalse(module.RUN_ELITE)
        self.assertFalse(module.ELITE_FREE_ADAPTER)


class EliteStoneBehaviorTests(unittest.TestCase):
    def test_standalone_entry_rechecks_daily_limit(self):
        from lanyue_elite_runner import run_rounds
        for used,expected in ((3,1),(4,0),(0,3)):
            f=FakeStoneFlow(used=used)
            with redirect_stdout(io.StringIO()):
                done=run_rounds(f,f.info,0,0,"universal",3,sleep=lambda _:None)
            self.assertEqual((done,f.count(TURN)),(expected,expected))

    def test_free_flip_keeps_all_rewards_and_checks_both_progress_counters(self):
        flow = FakeStoneFlow(records={30010: (5, 0)})
        result, sleeps = run_stone(flow, 2)
        self.assertEqual(result, {"rounds": 2, "stones": 2})
        self.assertEqual(sleeps, [25, 25])
        self.assertEqual(flow.count(CREATE), 2)
        self.assertEqual(flow.count(FINISH), 2)
        self.assertEqual(flow.count(CARD), 2)
        self.assertEqual(flow.count(TURN), 2)
        self.assertEqual(flow.info["everyDaySetting"]["eliteSweep"], 2)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 2)
        self.assertEqual(flow.info["bag"]["item"][stone.STONE]["count"], 2)
        self.assertEqual(sum(row["count"] for row in flow.info["bag"]["item"].values()
                             if row["id"] == MATERIAL), 9)
        self.assertEqual(flow.info["bag"]["item"]["old-potion"]["count"], 2)
        self.assertFalse(flow.halted)
        for route, _ in flow.requests:
            self.assertIn(route, (ENTRY, WALLET) + WRITES)

    def test_daily_cap_and_requested_rounds_bound_writes(self):
        for used, rounds, expected in ((4, 4, 0), (5, 3, 0), (3, 4, 1), (0, 1, 1)):
            with self.subTest(used=used, rounds=rounds):
                flow = FakeStoneFlow(used=used)
                result, _ = run_stone(flow, rounds)
                self.assertEqual(result["rounds"], expected)
                self.assertEqual(flow.count(TURN), expected)
                self.assertEqual(flow.info["everyDaySetting"]["eliteSweep"], used + expected)

    def test_only_passed_stage_below_individual_limit_is_selected(self):
        flow = FakeStoneFlow(records={30010: (0, 0), 30020: (8, 1), 30030: (4, 1)})
        result, _ = run_stone(flow, 2)
        self.assertEqual(result["rounds"], 2)
        self.assertEqual([p["mid"] for _, p in flow.requests if _ == CREATE], [30020, 30030])

    def test_empty_server_give_is_not_filled_with_invented_rewards(self):
        flow = FakeStoneFlow(records={30010: (5, 0)})
        flow.give_rows = []
        result, _ = run_stone(flow, 1)
        self.assertEqual(result, {"rounds": 1, "stones": 0})
        self.assertEqual(sum(row["count"] for row in flow.info["bag"]["item"].values()
                             if row["id"] == MATERIAL), 5)
        self.assertEqual(sum(row["count"] for row in flow.info["bag"]["item"].values()
                             if row["id"] == stone.STONE), 0)
        self.assertEqual(flow.info["everyDaySetting"]["eliteSweep"], 1)

    def test_capacity_reserves_one_new_stack_per_kind_for_every_round(self):
        for kind in ("itemBagMax", "consumablesBagMax"):
            with self.subTest(kind=kind):
                flow = FakeStoneFlow()
                flow.info["bag"][kind] = 4 if kind == "itemBagMax" else 3
                result, sleeps = run_stone(flow, 4)
                self.assertEqual(result["rounds"], 0)
                self.assertEqual([r for r, _ in flow.requests if r in WRITES], [])
                self.assertEqual(sleeps, [])

    def test_invalid_arguments_and_unreadable_state_send_no_writes(self):
        flow = FakeStoneFlow()
        with redirect_stdout(io.StringIO()):
            for rounds in (0, 5, True, "4", None):
                with self.subTest(rounds=rounds), self.assertRaisesRegex(ValueError, "本次次数"):
                    stone.run(flow, flow.info, 0, rounds)
            for slot in (-1, 8, True, "0"):
                with self.subTest(slot=slot), self.assertRaisesRegex(ValueError, "存档槽位"):
                    stone.run(flow, flow.info, slot, 1)
            self.assertEqual(flow.requests, [])
            cases = {
                "used-missing": lambda i: i["everyDaySetting"].pop("eliteSweep"),
                "used-bool": lambda i: i["everyDaySetting"].update(eliteSweep=True),
                "reset-missing": lambda i: i["everyDaySetting"].pop("resetTime"),
                "dungeon-missing": lambda i: i.pop("dungeon"),
                "record-bad": lambda i: i["dungeon"]["30010"].update(passNum="5"),
                "bag-missing": lambda i: i.pop("bag"),
                "capacity-missing": lambda i: i["bag"].pop("itemBagMax"),
                "count-bad": lambda i: i["bag"]["item"]["old-material"].update(count=-1),
                "class-bad": lambda i: i["bag"]["item"]["old-material"].update(isConsume=9),
            }
            for name, mutate in cases.items():
                with self.subTest(case=name):
                    bad = FakeStoneFlow()
                    mutate(bad.info)
                    with self.assertRaises((RuntimeError, ValueError)):
                        stone.run(bad, bad.info, 0, 1)
                    self.assertEqual([r for r, _ in bad.requests if r in WRITES], [])

    def test_failed_or_uncertain_write_stops_without_retry(self):
        for route, name in ((CREATE, "create"), (FINISH, "finish"), (CARD, "card"), (TURN, "turn")):
            for kind in ("code", "transport"):
                with self.subTest(route=name, kind=kind):
                    flow = FakeStoneFlow()
                    flow.errors[name] = "transport" if kind == "transport" else kind
                    with self.assertRaises((RuntimeError, BatchFatal)):
                        run_stone(flow, 2)
                    self.assertEqual(flow.count(route), 1)
                    if name == "create":
                        self.assertEqual(flow.count(FINISH), 0)
                        self.assertEqual(flow.count(TURN), 0)
                    if name == "finish":
                        self.assertEqual(flow.count(CARD), 0)
                    self.assertEqual(flow.count(TURN), 1 if name == "turn" else 0)
                    self.assertTrue(flow.halted)

    def test_bad_create_rnd_and_non_success_reply_never_settle(self):
        for kind in ("code", "malformed"):
            with self.subTest(kind=kind):
                flow = FakeStoneFlow()
                flow.errors["create"] = kind
                with self.assertRaises(RuntimeError):
                    run_stone(flow, 2)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertEqual(flow.count(FINISH), 0)
        for value in (None, True, -1, "123", 1.5):
            with self.subTest(rnd=value):
                flow = FakeStoneFlow()
                flow.errors["server_rnd"] = value
                with self.assertRaises(RuntimeError):
                    run_stone(flow, 2)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertEqual(flow.count(FINISH), 0)

    def test_any_positive_or_malformed_consume_on_write_replies_halts(self):
        for name in ("create", "finish", "turn"):
            for value in ([{"subType": "ticket", "count": 1}], [{"count": -1}], [{"count": True}], "bad"):
                with self.subTest(name=name, value=value):
                    flow = FakeStoneFlow()
                    flow.consume[name] = value
                    with self.assertRaises(RuntimeError):
                        run_stone(flow, 2)
                    self.assertEqual(flow.count(CREATE), 1)
                    self.assertEqual(flow.count(TURN), 1 if name == "turn" else 0)
                    self.assertTrue(flow.halted)

    def test_invalid_reward_kinds_or_unknown_items_never_start_second_round(self):
        bad_rows = [
            [{"type": "equipment", "subType": MATERIAL, "count": 1}],
            [{"type": "gold", "count": 1}],
            [{"type": "item", "subType": "not-in-official-config", "count": 1}],
            [{"type": "item", "subType": stone.STONE, "count": 0}],
            [{"type": "item", "subType": stone.STONE, "count": True}],
            ["not-a-dict"],
        ]
        for rows in bad_rows:
            with self.subTest(rows=rows):
                flow = FakeStoneFlow()
                flow.give_rows = rows
                flow.apply_rows = []
                with self.assertRaises(RuntimeError):
                    run_stone(flow, 2)
                self.assertEqual(flow.count(TURN), 1)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertTrue(flow.halted)

    def test_reward_amounts_and_side_effects_must_match_every_delta(self):
        def change_wallet(flow):
            flow.wallet["ticket"] -= 1
        def change_reset(flow):
            flow.info["everyDaySetting"]["resetTime"] += 1
        def extra_item(flow):
            flow.info["bag"]["item"]["old-material"]["count"] += 1
        for name in ("short-stone", "short-material", "extra-item", "wallet", "reset"):
            with self.subTest(case=name):
                flow = FakeStoneFlow()
                if name == "short-stone":
                    flow.apply_rows = [flow.give_rows[1]]
                elif name == "short-material":
                    flow.apply_rows = [dict(flow.give_rows[0]), dict(flow.give_rows[1], count=1)]
                elif name == "extra-item":
                    flow.after_turn = extra_item
                elif name == "wallet":
                    flow.after_turn = change_wallet
                else:
                    flow.after_turn = change_reset
                with self.assertRaises(RuntimeError):
                    run_stone(flow, 2)
                self.assertEqual(flow.count(TURN), 1)
                self.assertEqual(flow.count(CREATE), 1)

    def test_global_counter_stage_counter_or_pass_count_mismatch_halts(self):
        def no_global(flow):
            flow.info["everyDaySetting"]["eliteSweep"] -= 1
        def no_stage(flow):
            flow.info["dungeon"].pop("30010")
        def extra_global(flow):
            flow.info["everyDaySetting"]["eliteSweep"] += 1
        def lost_pass(flow):
            flow.info["dungeon"]["30010"]["passNum"] -= 1
        for name, mutate in (("global-noop", no_global), ("global-extra", extra_global),
                             ("stage-missing", no_stage), ("pass-lost", lost_pass)):
            with self.subTest(case=name):
                flow = FakeStoneFlow()
                flow.after_turn = mutate
                with self.assertRaises(RuntimeError):
                    run_stone(flow, 2)
                self.assertEqual(flow.count(TURN), 1)
                self.assertTrue(flow.halted)

    def test_taskflow_transport_loss_halts_guard_and_blocks_followup_request(self):
        for name, route in (("finish", FINISH), ("turn", TURN)):
            with self.subTest(name=name):
                flow = FakeStoneFlow()
                flow.errors[name] = "transport"
                guard = TaskFlow(flow, {}, flow.uid)
                with self.assertRaises(BatchFatal):
                    stone.run(guard, flow.info, 0, 2, sleep=lambda _: None)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(route), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(TURN, {})
                self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
