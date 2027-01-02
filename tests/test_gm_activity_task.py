"""v0.43 GM切磋：零网络验证共享免费次数、全部活动奖励入包与停止边界。"""
import copy
import io
import sys
import types
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_gm_activity_runner as gm

KEY = "RUN_ACT_GM"
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
SYNC = "scene.copyHandler.syncDropInfo"
FINISH = "scene.copyHandler.finishSingleCopy"
WRITES = (CREATE, SYNC, FINISH)
A, B, C = "101022051", "101022052", "101022053"


class FakeGmFlow:
    uid = "gm-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, counts=None):
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": self.uid, "_id": "gm-role",
            "everyDaySetting": {"resetTime": 1797724800000},
            "dungeon": {str(mid): {"dailyCount": n} for mid, n in (counts or {}).items()},
            "bag": {"itemBagMax": 84, "item": {
                "owned-c": {"id": C, "count": 2, "isConsume": 0},
                "potion": {"id": "999999", "count": 1, "isConsume": 1},
            }},
        }
        self.requests = []
        self.halted = False
        self.client_rnd = None
        self.server_rnd = 4321
        self.active = None
        self.available = {}
        self.give_rows = None
        self.apply_rows = None
        self.errors = {}
        self.consume = {}
        self.after = {}
        self.drops = None
        self.finish_apply = True
        self.gain_seq = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def fail(self, name):
        kind = self.errors.get(name)
        if kind == "transport":
            raise OSError("fixture response lost: " + name)
        if kind == "malformed":
            return []
        if kind == "code":
            return {"code": 500, "error": "fixture failure"}
        return None

    def reply(self, name):
        result = {"code": 200}
        if name in self.consume:
            result["consume"] = copy.deepcopy(self.consume[name])
        return result

    def apply_gain(self, rows):
        bag = self.info["bag"]["item"]
        for row in rows:
            if row["type"] == "item":
                bag["gain-%d" % self.gain_seq] = {"id": row["subType"], "count": row["count"], "isConsume": 0}
                self.gain_seq += 1

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            return {"code": 200, "info": copy.deepcopy(self.info), "user": self.info.get("user")}
        if route == WALLET:
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if route == CREATE:
            self.client_rnd = params["rnd"]
            failed = self.fail("create")
            if failed is not None:
                return failed
            self.active = params["mid"]
            if self.drops is None:
                drops = [
                    {"type": "exp", "dropIndex": 0, "count": 100},
                    {"type": "item", "subType": A, "dropIndex": 1, "count": 1},
                    {"type": "item", "subType": B, "dropIndex": 2, "count": 2},
                ]
            else:
                drops = copy.deepcopy(self.drops)
            self.available = {row.get("dropIndex", i): (row.get("subType"), row.get("count", 1))
                              for i, row in enumerate(drops) if row.get("type") == "item"}
            result = self.reply("create")
            result.update(rnd=self.server_rnd, drops=drops)
            if "create" in self.after:
                self.after["create"](self)
            return result
        if route == SYNC:
            failed = self.fail("sync")
            if failed is not None:
                return failed
            salt = params["key"] ^ self.client_rnd
            position = (params["index"] ^ (self.server_rnd ^ self.client_rnd)) - salt
            if position not in self.available:
                raise AssertionError("invalid fixture sync position")
            pid, amount = self.available.pop(position)
            rows = [{"type": "item", "subType": pid, "count": amount}] if self.give_rows is None else copy.deepcopy(self.give_rows)
            applied = rows if self.apply_rows is None else copy.deepcopy(self.apply_rows)
            self.apply_gain(applied)
            if "sync" in self.after:
                self.after["sync"](self)
            result = self.reply("sync")
            result["give"] = rows
            return result
        if route == FINISH:
            failed = self.fail("finish")
            if failed is not None:
                return failed
            if self.active is None or params != {"win": 1, "rnd": self.server_rnd ^ self.client_rnd, "star": 3}:
                raise AssertionError("invalid fixture finish")
            if self.finish_apply:
                key = str(self.active)
                record = self.info["dungeon"].setdefault(key, {"dailyCount": 0})
                record["dailyCount"] += 1
            if "finish" in self.after:
                self.after["finish"](self)
            self.active = None
            return self.reply("finish")
        raise AssertionError("unexpected route: " + route)


def run_gm(flow, mode="normal", rounds=2):
    sleeps = []
    with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
        result = gm.run(flow, flow.info, 0, mode, rounds, sleep=sleeps.append)
    return result, sleeps


def totals(flow):
    result = Counter()
    for row in flow.info["bag"]["item"].values():
        if row["count"]:
            result[row["id"]] += row["count"]
    return result


class GmCatalogPolicyTests(unittest.TestCase):
    def test_catalog_defines_real_free_strategy_without_new_directory_keys(self):
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[-31:-9],
                         ("RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER",
                         "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS[KEY]
        self.assertEqual(task["label"], task["original_name"])
        self.assertEqual(task["label"], "GM切磋 · 免费挑战与活动道具")
        self.assertFalse(task["paid"])
        self.assertEqual(default_options(KEY), {"difficulty": "normal", "rounds": "2", "pickup_ms": 1200, "round_ms": 1200})
        self.assertEqual([(o["key"], o["default"], [c["value"] for c in o["choices"]]) for o in task["options"][:2]],
                         [("difficulty", "normal", ["normal", "hard"]), ("rounds", "2", ["2", "1"])])
        self.assertEqual(summarize_options(task, default_options(KEY)), "普通 · 最多2场 · 只拾取活动道具并保留")
        self.assertEqual(summarize_options(task, {"difficulty": "hard", "rounds": "1"}),
                         "噩梦 · 最多1场 · 只拾取活动道具并保留")
        rules = "\n".join(task["rules"])
        for phrase in ("当期官方活动配置", "共享每日上限", "经验掉落", "全部保留", "不重试"):
            self.assertIn(phrase, rules)
        self.assertIn(KEY, {row[0] for row in PURE_TASKS})

    def test_engine_validates_difficulty_and_rounds_against_catalog_choices(self):
        engine = object.__new__(LegacyEngine)
        self.assertEqual(engine.validate([KEY], {})["GM_MODE"], "normal")
        self.assertEqual(engine.validate([KEY], {})["GM_ROUNDS"], 2)
        for difficulty in ("normal", "hard"):
            for rounds in ("1", "2"):
                with self.subTest(difficulty=difficulty, rounds=rounds):
                    config = engine.validate([KEY], {KEY: {"difficulty": difficulty, "rounds": rounds}})
                    self.assertEqual((config["GM_MODE"], config["GM_ROUNDS"]), (difficulty, int(rounds)))
        for key, value, message in (("difficulty", "auto", "难度只能"), ("difficulty", "噩梦", "难度只能"),
                                    ("rounds", "0", "最多挑战场数"), ("rounds", "3", "最多挑战场数"),
                                    ("rounds", 2, "最多挑战场数"), ("rounds", True, "最多挑战场数")):
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, message):
                engine.validate([KEY], {KEY: {key: value}})

    def test_policy_routes_only_to_new_adapter_and_disables_legacy_flag(self):
        module = types.SimpleNamespace(RUN_ACT_GM=True, GM_ADAPTER=False, RUN_ACTIVITY=True,
                                       GM_MODE="normal", GM_ROUNDS=2)
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, [KEY], rows), {KEY})
        self.assertTrue(module.GM_ADAPTER)
        self.assertFalse(module.RUN_ACT_GM)
        self.assertTrue(module.RUN_ACTIVITY)

    def test_official_config_resolves_current_gm_mapping_and_allowed_items(self):
        policy = gm._policy()
        self.assertEqual(policy["daily_max"], 2)
        self.assertEqual(policy["rewards"], frozenset({A, B, C}))
        self.assertEqual({m: r["mid"] for m, r in policy["stages"].items()}, {"normal": 500120, "hard": 500127})


class GmBehaviorTests(unittest.TestCase):
    def test_normal_two_rounds_preserves_all_items_skips_exp_and_checks_both_counts(self):
        flow = FakeGmFlow()
        result, sleeps = run_gm(flow)
        self.assertEqual(result, {"completed": 2, "gained": {A: 2, B: 4}})
        self.assertEqual(sleeps, [1.2, 1.2, 1.2])
        self.assertEqual(flow.count(CREATE), 2)
        self.assertEqual(flow.count(SYNC), 4)
        self.assertEqual(flow.count(FINISH), 2)
        self.assertEqual(totals(flow), {A: 2, B: 4, C: 2, "999999": 1})
        self.assertEqual(flow.info["dungeon"]["500120"]["dailyCount"], 2)
        self.assertFalse(flow.halted)
        self.assertTrue(all(mid == 500120 for route, p in flow.requests if route == CREATE for mid in [p["mid"]]))
        self.assertFalse(any(SYNC in r for r in []))

    def test_hard_mode_uses_hard_mid_and_honours_one_round(self):
        flow = FakeGmFlow()
        result, sleeps = run_gm(flow, "hard", 1)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(sleeps, [1.2])
        self.assertEqual([p["mid"] for r, p in flow.requests if r == CREATE], [500127])
        self.assertEqual(flow.info["dungeon"]["500127"]["dailyCount"], 1)
        self.assertNotIn("500120", flow.info["dungeon"])

    def test_shared_quota_skips_when_full_and_runs_only_remaining(self):
        for counts, rounds, expected in (({"500120": 2}, 2, 0), ({"500120": 1, "500127": 1}, 2, 0),
                                         ({"500120": 1}, 2, 1), ({}, 1, 1)):
            with self.subTest(counts=counts, rounds=rounds):
                flow = FakeGmFlow(counts)
                result, sleeps = run_gm(flow, "hard", rounds)
                self.assertEqual(result["completed"], expected)
                self.assertEqual(flow.count(FINISH), expected)
                self.assertEqual(sleeps, [1.2] * (expected + (1 if expected > 1 and rounds > 1 else 0)))

    def test_zero_item_drop_still_settles_and_checks_counter_advance(self):
        flow = FakeGmFlow()
        flow.drops = [{"type": "exp", "dropIndex": 0, "count": 12}]
        result, sleeps = run_gm(flow, rounds=2)
        self.assertEqual(result, {"completed": 2, "gained": {}})
        self.assertEqual(flow.count(SYNC), 0)
        self.assertEqual(sleeps, [1.2])
        self.assertEqual(totals(flow), {C: 2, "999999": 1})

    def test_preexisting_partial_stack_needs_only_missing_stack_slots(self):
        flow = FakeGmFlow()
        flow.info["bag"]["item"] = {"c": {"id": C, "count": 2, "isConsume": 0}}
        flow.info["bag"]["itemBagMax"] = 3
        result, _ = run_gm(flow, rounds=1)
        self.assertEqual(result["completed"], 1)
        flow = FakeGmFlow()
        flow.info["bag"]["item"] = {"c": {"id": C, "count": 2, "isConsume": 0}}
        flow.info["bag"]["itemBagMax"] = 1
        result, sleeps = run_gm(flow)
        self.assertEqual(result, {"completed": 0, "gained": {}})
        self.assertEqual(sleeps, [])
        self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_invalid_arguments_send_no_requests(self):
        flow = FakeGmFlow()
        with redirect_stdout(io.StringIO()):
            for mode in ("easy", "NORMAL", None, 1):
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "难度"):
                    gm.run(flow, flow.info, 0, mode, 1)
            for rounds in (0, 3, True, "2", None):
                with self.subTest(rounds=rounds), self.assertRaisesRegex(ValueError, "次数"):
                    gm.run(flow, flow.info, 0, "normal", rounds)
            for slot in (-1, 8, True, "0"):
                with self.subTest(slot=slot), self.assertRaisesRegex(ValueError, "存档槽位"):
                    gm.run(flow, flow.info, slot, "normal", 1)
            self.assertEqual(flow.requests, [])

    def test_malformed_state_sends_no_writes(self):
        cases = {
            "settings-missing": lambda i: i.pop("everyDaySetting"),
            "reset-missing": lambda i: i["everyDaySetting"].pop("resetTime"),
            "dungeon-missing": lambda i: i.pop("dungeon"),
            "record-bad": lambda i: i["dungeon"].update({"500120": []}),
            "count-bad": lambda i: i["dungeon"].update({"500120": {"dailyCount": True}}),
            "count-negative": lambda i: i["dungeon"].update({"500120": {"dailyCount": -1}}),
            "over-cap": lambda i: i["dungeon"].update({"500120": {"dailyCount": 2}, "500127": {"dailyCount": 1}}),
            "bag-missing": lambda i: i.pop("bag"),
            "capacity-bad": lambda i: i["bag"].update(itemBagMax=True),
            "bag-row-bad": lambda i: i["bag"]["item"].update({"bad": []}),
            "item-count-bad": lambda i: i["bag"]["item"]["potion"].update(count=-1),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                flow = FakeGmFlow()
                mutate(flow.info)
                with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
                    with self.assertRaises((RuntimeError, ValueError)):
                        gm.run(flow, flow.info, 0, "normal", 2)
                self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_closed_activity_or_bad_wallet_sends_no_writes(self):
        flow = FakeGmFlow()
        with patch("activity_availability.require_open", side_effect=RuntimeError("closed")), redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                gm.run(flow, flow.info, 0, "normal", 2)
        self.assertEqual(flow.requests, [])
        for wallet in ({"ticket": True, "yuanbao": 7}, {"ticket": -1, "yuanbao": 7}, {"yuanbao": 7}, None):
            flow = FakeGmFlow()
            flow.wallet = wallet
            with self.assertRaises(RuntimeError):
                run_gm(flow)
            self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_unknown_or_malformed_drops_stop_before_any_pick(self):
        bad_cases = [
            [{"type": "equip", "subType": A, "dropIndex": 0}],
            [{"type": "item", "subType": "unknown", "dropIndex": 0}],
            [{"type": "item", "subType": A, "dropIndex": -1}],
            [{"type": "item", "subType": A, "dropIndex": True}],
            [{"type": "item", "subType": A, "count": 0}],
            [{"type": "item", "subType": A, "count": True}],
            ["bad"],
        ]
        for drops in bad_cases:
            with self.subTest(drops=drops):
                flow = FakeGmFlow()
                flow.drops = drops
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertEqual(flow.count(SYNC), 0)
                self.assertEqual(flow.count(FINISH), 0)

    def test_create_or_finish_failure_never_retries_or_settles_more_than_once(self):
        for name, route in (("create", CREATE), ("finish", FINISH)):
            for kind in ("code", "transport", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeGmFlow()
                    flow.errors[name] = kind
                    with self.assertRaises((RuntimeError, BatchFatal)):
                        run_gm(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertEqual(flow.count(FINISH), 1 if name == "finish" else 0)
                    self.assertTrue(flow.halted)

    def test_bad_server_rnd_stops_without_pick_or_settlement(self):
        for value in (None, True, "44", 1.5):
            with self.subTest(value=value):
                flow = FakeGmFlow()
                flow.server_rnd = value
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual(flow.count(SYNC) + flow.count(FINISH), 0)

    def test_sync_failure_is_not_retried_and_does_not_finish(self):
        for kind in ("code", "transport", "malformed"):
            with self.subTest(kind=kind):
                flow = FakeGmFlow()
                flow.errors["sync"] = kind
                with self.assertRaises((RuntimeError, BatchFatal)):
                    run_gm(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 1, 0))
                self.assertTrue(flow.halted)

    def test_positive_or_malformed_consume_on_every_write_stops(self):
        for name in ("create", "sync", "finish"):
            for value in ([{"subType": "ticket", "count": 1}], [{"count": -1}], [{"count": True}], "bad", [1]):
                with self.subTest(name=name, value=value):
                    flow = FakeGmFlow()
                    flow.consume[name] = value
                    with self.assertRaises(RuntimeError):
                        run_gm(flow)
                    self.assertEqual(flow.count(CREATE), 1)
                    self.assertEqual(flow.count(FINISH), 1 if name == "finish" else 0)
                    if name == "create":
                        self.assertEqual(flow.count(SYNC) + flow.count(FINISH), 0)
                    if name == "sync":
                        self.assertEqual(flow.count(SYNC), 1)
                        self.assertEqual(flow.count(FINISH), 0)
                    self.assertTrue(flow.halted)

    def test_wallet_change_at_each_write_stops_and_is_not_retried(self):
        for name in ("create", "sync", "finish"):
            with self.subTest(name=name):
                flow = FakeGmFlow()
                flow.after[name] = lambda f: f.wallet.update(ticket=f.wallet["ticket"] - 1)
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertEqual(flow.count(SYNC), 2 if name == "finish" else (1 if name == "sync" else 0))
                self.assertEqual(flow.count(FINISH), 1 if name == "finish" else 0)
                self.assertTrue(flow.halted)

    def test_invalid_give_rows_or_missing_reward_stop_without_settlement(self):
        cases = [[], "bad", [{"type": "exp", "subType": A, "count": 1}],
                 [{"type": "item", "subType": "unknown", "count": 1}],
                 [{"type": "item", "subType": A, "count": 0}],
                 [{"type": "item", "subType": A, "count": True}], ["bad"]]
        for rows in cases:
            with self.subTest(rows=rows):
                flow = FakeGmFlow()
                flow.give_rows = rows
                flow.apply_rows = []
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 1, 0))
                self.assertTrue(flow.halted)

    def test_each_reply_must_match_actual_bag_delta(self):
        for name in ("short", "extra", "unexpected-existing"):
            with self.subTest(name=name):
                flow = FakeGmFlow()
                if name == "short":
                    flow.give_rows = [{"type": "item", "subType": A, "count": 1},
                                      {"type": "item", "subType": B, "count": 2}]
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1}]
                elif name == "extra":
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1},
                                       {"type": "item", "subType": A, "count": 1}]
                else:
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1},
                                       {"type": "item", "subType": "other-id", "count": 1}]
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 2, 1))

    def test_counts_reset_time_and_inventory_mismatches_stop_after_verification(self):
        def no_count(f):
            f.info["dungeon"]["500120"]["dailyCount"] = 0
        def wrong_stage(f):
            f.info["dungeon"]["500120"]["dailyCount"] = 0
            f.info["dungeon"]["500127"] = {"dailyCount": 1}
        def reset_moved(f):
            f.info["everyDaySetting"]["resetTime"] += 1
        def lost_item(f):
            f.info["bag"]["item"]["gain-0"]["count"] = 0
        def extra_item(f):
            f.info["bag"]["item"]["potion"]["count"] += 1
        for name, mutate in (("no-count", no_count), ("wrong-stage", wrong_stage),
                             ("reset", reset_moved), ("lost", lost_item), ("extra", extra_item)):
            with self.subTest(name=name):
                flow = FakeGmFlow()
                flow.after["finish"] = mutate
                with self.assertRaises(RuntimeError):
                    run_gm(flow)
                self.assertEqual((flow.count(CREATE), flow.count(FINISH)), (1, 1))
                self.assertEqual(flow.count(SYNC), 2)
                self.assertTrue(flow.halted)

    def test_taskflow_transport_loss_halts_guard_and_blocks_followup_request(self):
        for name, route in (("create", CREATE), ("sync", SYNC), ("finish", FINISH)):
            with self.subTest(name=name):
                flow = FakeGmFlow()
                flow.errors[name] = "transport"
                guard = TaskFlow(flow, {}, flow.uid)
                with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
                    with self.assertRaises(BatchFatal):
                        gm.run(guard, flow.info, 0, "normal", 2, sleep=lambda _: None)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(route), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(FINISH, {})
                self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
