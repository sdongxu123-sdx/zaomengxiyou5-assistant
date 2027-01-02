"""v0.45 镜像首领批次：零网络验证同构协议的配置、次数、双栏入包与停止边界。"""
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

import lanyue.catalog as catalog
from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_mirror_boss_runner as mirror

XT, XL = "RUN_ACT_XTANG", "RUN_ACT_XLONG"
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
SYNC = "scene.copyHandler.syncDropInfo"
FINISH = "scene.copyHandler.finishSingleCopy"
WRITES = (CREATE, SYNC, FINISH)
# 普通/噩梦宝箱是消耗品；幻之精华、万能强化石是普通物品。
A, C, B = "101098119", "101098120", "101035002"
E, F, D = "101098121", "101098122", "101005001"
STAGES = {
    ("xtang", "normal"): (500116, A, B),
    ("xtang", "hard"): (500117, C, B),
    ("xlong", "normal"): (500118, E, D),
    ("xlong", "hard"): (500119, F, D),
}
CLASSES = {A: 1, C: 1, E: 1, F: 1, B: 0, D: 0}
POLICY = {
    code: {
        "key": key, "title": title, "daily_max": 1,
        "stages": {
            mode: {"mid": STAGES[(code, mode)][0], "name": STAGES[(code, mode)][1],
                   "rewards": frozenset(STAGES[(code, mode)][1:]),
                   "classes": {pid: CLASSES[pid] for pid in STAGES[(code, mode)][1:]}}
            for mode in ("normal", "hard")
        },
    }
    for code, key, title in (("xtang", XT, "邪·唐僧"), ("xlong", XL, "邪·龙女"))
}


class FakeMirrorFlow:
    uid = "mirror-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self, boss="xtang", difficulty="normal", counts=None):
        self.boss, self.difficulty = boss, difficulty
        self.rewards = STAGES[(boss, difficulty)][1:]
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": self.uid, "_id": "mirror-role",
            "everyDaySetting": {"resetTime": 1797724800000},
            "dungeon": {str(mid): {"dailyCount": n} for mid, n in (counts or {}).items()},
            "bag": {"itemBagMax": 84, "consumablesBagMax": 25, "item": {
                "existing-material": {"id": "999997", "count": 2, "isConsume": 0},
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
                pid = row["subType"]
                kind = CLASSES.get(pid, 0)
                stack = next((entry for entry in bag.values()
                              if entry.get("id") == pid and entry.get("isConsume") == kind and entry.get("count", 0) > 0), None)
                if stack is not None:
                    stack["count"] += row["count"]
                else:
                    bag["gain-%d" % self.gain_seq] = {"id": pid, "count": row["count"], "isConsume": kind}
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
                    {"type": "item", "subType": self.rewards[0], "dropIndex": 1, "count": 1},
                    {"type": "item", "subType": self.rewards[1], "dropIndex": 2, "count": 2},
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


def run_mirror(flow, boss="xtang", difficulty="normal", slot=0):
    sleeps = []
    with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
        result = mirror.run(flow, flow.info, slot, boss, difficulty, sleep=sleeps.append, policy=POLICY)
    return result, sleeps


def totals(flow):
    result = Counter()
    for row in flow.info["bag"]["item"].values():
        if row["count"]:
            result[row["id"]] += row["count"]
    return result


class MirrorCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_two_similar_real_strategies_without_new_directory_keys(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index("RUN_ACT_GM") + 1:REAL_TASK_KEYS.index("RUN_ACT_GM") + 3], (XT, XL))
        self.assertEqual({row[0] for row in PURE_TASKS} >= {XT, XL}, True)
        for key, title in ((XT, "邪·唐僧"), (XL, "邪·龙女")):
            with self.subTest(key=key):
                task = TASKS[key]
                self.assertEqual(task["label"], title + " · 镜像首领免费挑战")
                self.assertEqual(task["label"], task["original_name"])
                self.assertFalse(task["paid"])
                self.assertEqual(default_options(key), {"difficulty": "normal", "rounds": "1", "pickup_ms": 1200, "round_ms": 1200})
                self.assertEqual([(o["key"], o["default"], [c["value"] for c in o["choices"]]) for o in task["options"] if "choices" in o],
                                 [("difficulty", "normal", ["normal", "hard"]), ("rounds", "1", ["1"])])
                self.assertEqual(summarize_options(task, {"difficulty": "normal"}), "普通 · 每日共享次数按官方配置 · 每次运行最多1场 · 只拾取活动掉落并保留")
                self.assertEqual(summarize_options(task, {"difficulty": "hard"}), "噩梦 · 每日共享次数按官方配置 · 每次运行最多1场 · 只拾取活动掉落并保留")
                rules = "\n".join(task["rules"])
                for phrase in ("当期官方活动配置", "共享每日上限", "双栏", "不重试", "不自动开箱"):
                    self.assertIn(phrase, rules)

    def test_engine_validates_each_difficulty_independently(self):
        engine = object.__new__(LegacyEngine)
        for key, field, other in ((XT, "XTANG_MODE", "XLONG_MODE"), (XL, "XLONG_MODE", "XTANG_MODE")):
            with self.subTest(key=key):
                config = engine.validate([key], {})
                self.assertEqual(config[field], "normal")
                self.assertEqual(config[other], "normal")
                for difficulty in ("normal", "hard"):
                    config = engine.validate([key], {key: {"difficulty": difficulty}})
                    self.assertEqual(config[field], difficulty)
                for value in ("auto", "噩梦", None, True):
                    with self.subTest(value=value), self.assertRaisesRegex(ValueError, "难度只能选普通或噩梦"):
                        engine.validate([key], {key: {"difficulty": value}})
        config = engine.validate([XT, XL], {XT: {"difficulty": "hard"}, XL: {"difficulty": "normal"}})
        self.assertEqual((config["XTANG_MODE"], config["XLONG_MODE"]), ("hard", "normal"))

    def test_policy_routes_both_only_to_strict_adapters_and_disables_legacy_flags(self):
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        module = types.SimpleNamespace(RUN_ACT_XTANG=True, RUN_ACT_XLONG=True, XTANG_ADAPTER=False,
                                       XLONG_ADAPTER=False, RUN_ACTIVITY=True)
        self.assertEqual(configure(module, [XT, XL], rows), {XT, XL})
        self.assertTrue(module.XTANG_ADAPTER and module.XLONG_ADAPTER and module.RUN_ACTIVITY)
        self.assertFalse(module.RUN_ACT_XTANG or module.RUN_ACT_XLONG)
        module = types.SimpleNamespace(RUN_ACT_XTANG=True, RUN_ACT_XLONG=True, XTANG_ADAPTER=False,
                                       XLONG_ADAPTER=False, RUN_ACTIVITY=True)
        configure(module, [XL], rows)
        self.assertFalse(module.XTANG_ADAPTER or module.RUN_ACT_XLONG)
        self.assertTrue(module.XLONG_ADAPTER)

    def test_official_config_resolves_both_mappings_rewards_and_dual_inventory_classes(self):
        policy = mirror._policy()
        self.assertEqual(set(policy), set(mirror.BOSSES))
        self.assertEqual(len(policy), 11)
        for boss, spec in mirror.BOSSES.items():
            self.assertEqual(policy[boss]["key"], spec["key"])
            self.assertEqual(policy[boss]["title"], spec["title"])
            self.assertGreater(policy[boss]["activity_id"], 0)
            self.assertEqual(set(policy[boss]["stages"]), {"normal", "hard"})
        for boss, aid, mids, rewards in (
            ("xtang", 1163, {"normal": 500116, "hard": 500117},
             {"normal": frozenset({A, B}), "hard": frozenset({C, B})}),
            ("xlong", 1169, {"normal": 500118, "hard": 500119},
             {"normal": frozenset({E, D}), "hard": frozenset({F, D})}),
        ):
            with self.subTest(boss=boss):
                row = policy[boss]
                self.assertEqual((row["activity_id"], row["daily_max"], row["key"]),
                                 (aid, 1, "RUN_ACT_XTANG" if boss == "xtang" else "RUN_ACT_XLONG"))
                self.assertEqual({mode: stage["mid"] for mode, stage in row["stages"].items()}, mids)
                self.assertEqual({mode: stage["rewards"] for mode, stage in row["stages"].items()}, rewards)
                self.assertEqual(row["stages"]["normal"]["classes"][A if boss == "xtang" else E], 1)
                self.assertEqual(row["stages"]["normal"]["classes"][B if boss == "xtang" else D], 0)
                self.assertEqual(row["stages"]["hard"]["classes"][C if boss == "xtang" else F], 1)
                self.assertEqual(row["stages"]["hard"]["classes"][B if boss == "xtang" else D], 0)


class MirrorBehaviorTests(unittest.TestCase):
    def test_all_four_boss_and_difficulty_combinations_use_their_own_config_and_preserve_both_rewards(self):
        for (boss, difficulty), (mid, box, material) in STAGES.items():
            with self.subTest(boss=boss, difficulty=difficulty):
                flow = FakeMirrorFlow(boss, difficulty)
                result, sleeps = run_mirror(flow, boss, difficulty)
                self.assertEqual(result, {"completed": 1, "gained": {box: 1, material: 2}})
                self.assertEqual(sleeps, [1.2])
                self.assertEqual([(r, p["mid"]) for r, p in flow.requests if r == CREATE], [(CREATE, mid)])
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 2, 1))
                self.assertEqual(flow.info["dungeon"][str(mid)]["dailyCount"], 1)
                self.assertEqual({k for k in flow.info["dungeon"]}, {str(mid)})
                self.assertEqual(totals(flow), {"999997": 2, "999999": 1, box: 1, material: 2})
                self.assertFalse(flow.halted)

    def test_shared_daily_free_quota_skips_without_writes_when_any_mode_or_boss_session_used_it(self):
        for boss, counts in (("xtang", {"500116": 1}), ("xtang", {"500117": 1}),
                             ("xlong", {"500118": 1}), ("xlong", {"500119": 1})):
            with self.subTest(boss=boss, counts=counts):
                flow = FakeMirrorFlow(boss, "normal", counts)
                result, sleeps = run_mirror(flow, boss, "hard")
                self.assertEqual(result, {"completed": 0, "gained": {}})
                self.assertEqual(sleeps, [])
                self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_no_activity_item_still_settles_and_checks_counter_advance(self):
        flow = FakeMirrorFlow()
        flow.drops = [{"type": "exp", "dropIndex": 0, "count": 12}]
        result, sleeps = run_mirror(flow)
        self.assertEqual(result, {"completed": 1, "gained": {}})
        self.assertEqual((flow.count(SYNC), flow.count(FINISH), sleeps), (0, 1, []))
        self.assertEqual(flow.info["dungeon"]["500116"]["dailyCount"], 1)

    def test_dual_inventory_needs_one_free_slot_only_for_a_missing_stack_in_its_own_category(self):
        # 普通物品 B 已有堆叠：只需新的消耗品德宝箱格。
        flow = FakeMirrorFlow()
        flow.info["bag"]["item"] = {"b": {"id": B, "count": 2, "isConsume": 0},
                                    "full-consumable": {"id": "999998", "count": 1, "isConsume": 1}}
        flow.info["bag"].update(itemBagMax=1, consumablesBagMax=1)
        result, sleeps = run_mirror(flow)
        self.assertEqual(result, {"completed": 0, "gained": {}})
        self.assertEqual(sleeps, [])
        self.assertFalse(any(r in WRITES for r, _ in flow.requests))
        # 已有消耗品宝箱堆叠：普通物品 B 与消耗品均无需新格，容量已占满也可继续。
        flow = FakeMirrorFlow()
        flow.info["bag"]["item"] = {"a": {"id": A, "count": 2, "isConsume": 1},
                                    "b": {"id": B, "count": 2, "isConsume": 0}}
        flow.info["bag"].update(itemBagMax=1, consumablesBagMax=1)
        # 同一物品已有堆叠时直接增加数量，不占新格；两类奖品均须实际入包。
        flow.drops = [{"type": "item", "subType": A, "dropIndex": 0, "count": 1},
                      {"type": "item", "subType": B, "dropIndex": 1, "count": 1}]
        result, sleeps = run_mirror(flow)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(sleeps, [1.2])
        # 普通栏满且 B 不存在：即使消耗品栏空也不能开局。
        flow = FakeMirrorFlow()
        flow.info["bag"]["item"] = {"full-ordinary": {"id": "999997", "count": 1, "isConsume": 0}}
        flow.info["bag"].update(itemBagMax=1, consumablesBagMax=5)
        result, sleeps = run_mirror(flow)
        self.assertEqual(result, {"completed": 0, "gained": {}})
        self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_full_bag_log_is_actionable_and_never_starts_battle(self):
        from my_daily_execution import classify_task_output
        flow=FakeMirrorFlow()
        flow.info["bag"]["item"]={"full":{"id":"999997","count":1,"isConsume":0}}
        flow.info["bag"].update(itemBagMax=1,consumablesBagMax=5)
        out=io.StringIO()
        with patch("activity_availability.require_open"), redirect_stdout(out):
            result=mirror.run(flow,flow.info,0,"xtang","normal",policy=POLICY,sleep=lambda _:None)
        self.assertEqual(result,{"completed":0,"gained":{}})
        self.assertFalse(any(r in WRITES for r,_ in flow.requests))
        classified=classify_task_output(out.getvalue(),0)
        self.assertEqual(classified["status"],"failed")
        self.assertIn("背包空间不足",classified["message"])
        self.assertIn("现余0格",classified["message"])

    def test_invalid_arguments_send_no_requests(self):
        flow = FakeMirrorFlow()
        with redirect_stdout(io.StringIO()):
            for boss in ("tang", "XTANG", None, 1):
                with self.assertRaisesRegex(ValueError, "不在已核对的活动列表中"):
                    mirror.run(flow, flow.info, 0, boss, "normal", policy=POLICY)
            for difficulty in ("easy", "NORMAL", None, 1):
                with self.assertRaisesRegex(ValueError, "难度"):
                    mirror.run(flow, flow.info, 0, "xtang", difficulty, policy=POLICY)
            for slot in (-1, 8, True, "0"):
                with self.assertRaisesRegex(ValueError, "存档槽位"):
                    mirror.run(flow, flow.info, slot, "xtang", "normal", policy=POLICY)
            with self.assertRaisesRegex(ValueError, "存档资料无效"):
                mirror.run(flow, [], 0, "xtang", "normal", policy=POLICY)
            with self.assertRaisesRegex(ValueError, "所选首领或难度"):
                mirror.run(flow, flow.info, 0, "xlong", "normal", policy={"xtang": POLICY["xtang"]})
            self.assertEqual(flow.requests, [])

    def test_malformed_state_sends_no_writes(self):
        cases = {
            "settings-missing": lambda i: i.pop("everyDaySetting"),
            "reset-missing": lambda i: i["everyDaySetting"].pop("resetTime"),
            "reset-bool": lambda i: i["everyDaySetting"].update(resetTime=True),
            "dungeon-missing": lambda i: i.pop("dungeon"),
            "record-bad": lambda i: i["dungeon"].update({"500116": []}),
            "count-bad": lambda i: i["dungeon"].update({"500116": {"dailyCount": True}}),
            "count-negative": lambda i: i["dungeon"].update({"500116": {"dailyCount": -1}}),
            "shared-overcap": lambda i: i["dungeon"].update({"500116": {"dailyCount": 1}, "500117": {"dailyCount": 1}}),
            "bag-missing": lambda i: i.pop("bag"),
            "items-missing": lambda i: i["bag"].pop("item"),
            "item-capacity-missing": lambda i: i["bag"].pop("itemBagMax"),
            "consumable-capacity-missing": lambda i: i["bag"].pop("consumablesBagMax"),
            "capacity-bool": lambda i: i["bag"].update(itemBagMax=True),
            "capacity-zero": lambda i: i["bag"].update(consumablesBagMax=0),
            "occupied-overcap": lambda i: (i["bag"].update(consumablesBagMax=1),
                                           i["bag"]["item"].update({"second-consumable": {"id": "999998", "count": 1, "isConsume": 1}})),
            "bag-row-bad": lambda i: i["bag"]["item"].update({"bad": []}),
            "item-count-bad": lambda i: i["bag"]["item"]["potion"].update(count=-1),
            "item-class-bad": lambda i: i["bag"]["item"]["potion"].update(isConsume=True),
            "item-id-bad": lambda i: i["bag"]["item"]["potion"].update(id="not-numeric"),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                flow = FakeMirrorFlow()
                mutate(flow.info)
                with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
                    with self.assertRaises((RuntimeError, ValueError)):
                        mirror.run(flow, flow.info, 0, "xtang", "normal", policy=POLICY)
                self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_closed_activity_or_bad_wallet_sends_no_writes(self):
        flow = FakeMirrorFlow()
        with patch("activity_availability.require_open", side_effect=RuntimeError("closed")), redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                mirror.run(flow, flow.info, 0, "xtang", "normal", policy=POLICY)
        self.assertEqual(flow.requests, [])
        for wallet in ({"ticket": True, "yuanbao": 7}, {"ticket": -1, "yuanbao": 7}, {"yuanbao": 7}, None):
            with self.subTest(wallet=wallet):
                flow = FakeMirrorFlow()
                flow.wallet = wallet
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertFalse(any(r in WRITES for r, _ in flow.requests))

    def test_unknown_wrong_stage_or_malformed_drops_stop_before_any_pick(self):
        bad_cases = [
            [{"type": "equip", "subType": A, "dropIndex": 0}],
            [{"type": "item", "subType": "unknown", "dropIndex": 0}],
            [{"type": "item", "subType": C, "dropIndex": 0}],
            [{"type": "item", "subType": E, "dropIndex": 0}],
            [{"type": "item", "subType": A, "dropIndex": -1}],
            [{"type": "item", "subType": A, "dropIndex": True}],
            [{"type": "item", "subType": A, "count": 0}],
            [{"type": "item", "subType": A, "count": True}],
            ["bad"],
        ]
        for drops in bad_cases:
            with self.subTest(drops=drops):
                flow = FakeMirrorFlow()
                flow.drops = drops
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 0, 0))

    def test_create_or_finish_failure_never_retries_or_settles_more_than_once(self):
        for name, route in (("create", CREATE), ("finish", FINISH)):
            for kind in ("code", "transport", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeMirrorFlow()
                    flow.errors[name] = kind
                    with self.assertRaises((RuntimeError, BatchFatal)):
                        run_mirror(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertEqual(flow.count(FINISH), 1 if name == "finish" else 0)
                    self.assertTrue(flow.halted)

    def test_bad_server_rnd_stops_without_pick_or_settlement(self):
        for value in (None, True, "44", 1.5):
            with self.subTest(value=value):
                flow = FakeMirrorFlow()
                flow.server_rnd = value
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual(flow.count(SYNC) + flow.count(FINISH), 0)

    def test_sync_failure_is_not_retried_and_does_not_finish(self):
        for kind in ("code", "transport", "malformed"):
            with self.subTest(kind=kind):
                flow = FakeMirrorFlow()
                flow.errors["sync"] = kind
                with self.assertRaises((RuntimeError, BatchFatal)):
                    run_mirror(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 1, 0))
                self.assertTrue(flow.halted)

    def test_positive_or_malformed_consume_on_every_write_stops(self):
        for name in ("create", "sync", "finish"):
            for value in ([{"subType": "ticket", "count": 1}], [{"count": -1}], [{"count": True}], "bad", [1]):
                with self.subTest(name=name, value=value):
                    flow = FakeMirrorFlow()
                    flow.consume[name] = value
                    with self.assertRaises(RuntimeError):
                        run_mirror(flow)
                    self.assertEqual(flow.count(CREATE), 1)
                    if name == "create":
                        self.assertEqual(flow.count(SYNC) + flow.count(FINISH), 0)
                    elif name == "sync":
                        self.assertEqual((flow.count(SYNC), flow.count(FINISH)), (1, 0))
                    else:
                        self.assertEqual((flow.count(SYNC), flow.count(FINISH)), (2, 1))
                    self.assertTrue(flow.halted)

    def test_wallet_change_at_each_write_stops_and_is_not_retried(self):
        for name in ("create", "sync", "finish"):
            with self.subTest(name=name):
                flow = FakeMirrorFlow()
                flow.after[name] = lambda f: f.wallet.update(ticket=f.wallet["ticket"] - 1)
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual(flow.count(CREATE), 1)
                self.assertEqual(flow.count(SYNC), 2 if name == "finish" else (1 if name == "sync" else 0))
                self.assertEqual(flow.count(FINISH), 1 if name == "finish" else 0)
                self.assertTrue(flow.halted)

    def test_invalid_give_rows_or_missing_reward_stop_without_settlement(self):
        cases = [[], "bad", [{"type": "exp", "subType": A, "count": 1}],
                 [{"type": "item", "subType": "unknown", "count": 1}],
                 [{"type": "item", "subType": C, "count": 1}],
                 [{"type": "item", "subType": A, "count": 0}],
                 [{"type": "item", "subType": A, "count": True}], ["bad"]]
        for rows in cases:
            with self.subTest(rows=rows):
                flow = FakeMirrorFlow()
                flow.give_rows = rows
                flow.apply_rows = []
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 1, 0))
                self.assertTrue(flow.halted)

    def test_each_reply_must_match_actual_dual_bag_delta(self):
        for name in ("short", "extra", "unexpected-existing"):
            with self.subTest(name=name):
                flow = FakeMirrorFlow()
                if name == "short":
                    flow.give_rows = [{"type": "item", "subType": A, "count": 1},
                                      {"type": "item", "subType": B, "count": 2}]
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1}]
                elif name == "extra":
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1},
                                       {"type": "item", "subType": A, "count": 1}]
                elif name == "unexpected-existing":
                    flow.apply_rows = [{"type": "item", "subType": A, "count": 1},
                                       {"type": "item", "subType": "other-id", "count": 1}]
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 2, 1))
                self.assertTrue(flow.halted)

    def test_counts_reset_time_and_dual_inventory_mismatches_stop_after_verification(self):
        def no_count(f):
            f.info["dungeon"]["500116"]["dailyCount"] = 0
        def wrong_stage(f):
            f.info["dungeon"]["500116"]["dailyCount"] = 0
            f.info["dungeon"]["500117"] = {"dailyCount": 1}
        def reset_moved(f):
            f.info["everyDaySetting"]["resetTime"] += 1
        def lost_item(f):
            f.info["bag"]["item"]["gain-0"]["count"] = 0
        def extra_item(f):
            f.info["bag"]["item"]["potion"]["count"] += 1
        for name, mutate in (("no-count", no_count), ("wrong-stage", wrong_stage),
                             ("reset", reset_moved), ("lost", lost_item), ("extra", extra_item)):
            with self.subTest(name=name):
                flow = FakeMirrorFlow()
                flow.after["finish"] = mutate
                with self.assertRaises(RuntimeError):
                    run_mirror(flow)
                self.assertEqual((flow.count(CREATE), flow.count(FINISH), flow.count(SYNC)), (1, 1, 2))
                self.assertTrue(flow.halted)

    def test_taskflow_transport_loss_halts_guard_and_blocks_followup_request(self):
        for name, route in (("create", CREATE), ("sync", SYNC), ("finish", FINISH)):
            with self.subTest(name=name):
                flow = FakeMirrorFlow()
                flow.errors[name] = "transport"
                guard = TaskFlow(flow, {}, flow.uid)
                with patch("activity_availability.require_open"), redirect_stdout(io.StringIO()):
                    with self.assertRaises(BatchFatal):
                        mirror.run(guard, flow.info, 0, "xtang", "normal", sleep=lambda _: None, policy=POLICY)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(route), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(FINISH, {})
                self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
