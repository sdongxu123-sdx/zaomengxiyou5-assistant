"""v0.47 天树王与造梦迷宫：纯离线协议、配置和异常停止边界。"""
import copy
import io
import sys
import types
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
import json

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import lanyue.catalog as catalog
from lanyue.catalog import TASKS, default_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import lanyue_sky_tree_runner as sky
import lanyue_free_maze_runner as maze
import teacher_trial

ENTRY, WALLET = "connector.entryHandler.entry", "connector.roleHandler.getUserInfo"
CREATE, SYNC, FINISH = "scene.copyHandler.createSinglePlayerCopy", "scene.copyHandler.syncDropInfo", "scene.copyHandler.finishSingleCopy"
SKY_WRITES = (CREATE, SYNC, FINISH)
RANK, DETAIL = "scene.userMazeHandler.getRank", "scene.userMazeHandler.getMazeData"
QUESTS, BEGIN, END = "scene.questHandler.getQuestList", "scene.userMazeHandler.beginChallenge", "scene.userMazeHandler.endChallenge"
COMMIT = "scene.questHandler.commitQuest"
MAZE_WRITES = (BEGIN, END, COMMIT)


class FakeSkyFlow:
    def __init__(self, counts=None, passnums=None):
        self.policy = sky._policy()
        self.by_mid = {s["mid"]: s for s in self.policy["stages"]}
        self.entries = set(self.by_mid)
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {
            "uid": "100001", "_id": "fixture-role",
            "everyDaySetting": {"resetTime": 1797724800000},
            "dungeon": {str(s["mid"]): {"dailyCount": (counts or {}).get(s["mid"], 0), "passNum": (passnums or {}).get(s["mid"], 3)}
                        for s in self.policy["stages"]},
            "bag": {"itemBagMax": 84, "consumablesBagMax": 25, "item": {
                "existing-normal": {"id": "999997", "count": 2, "isConsume": 0},
                "existing-potion": {"id": "999999", "count": 1, "isConsume": 1},
            }},
        }
        self.requests, self.halted, self.consume, self.errors, self.after = [], False, {}, {}, {}
        self.available, self.entry_mid, self.client_rnd, self.server_rnd = {}, None, None, None
        self.sync_give_override = None
        self.finish_give_rows = None
        self.finish_apply_rows = None
        self.hook = None
        self.gain_seq = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def fail(self, name):
        kind = self.errors.get(name)
        if kind == "transport":
            self.halted = True
            raise OSError("fixture response lost: " + name)
        if kind == "malformed":
            return []
        if kind == "code":
            return {"code": 500, "error": "fixture failure"}
        return None

    def reply(self, name):
        result = {"code": 200}
        route = {"begin": BEGIN, "end": END, "commit": COMMIT}.get(name, name)
        if route in self.consume:
            result["consume"] = copy.deepcopy(self.consume[route])
        return result

    def apply(self, rows):
        bag = self.info["bag"]["item"]
        for row in rows:
            if row.get("type") != "item":
                continue
            pid, amount = row["subType"], row["count"]
            kind = next((s["classes"].get(pid, 0) for s in self.by_mid.values() if pid in s["classes"]), 0)
            stack = next((e for e in bag.values() if e.get("id") == pid and e.get("isConsume") == kind and e.get("count", 0) > 0), None)
            if stack is not None:
                stack["count"] += amount
            else:
                bag["gain-%d" % self.gain_seq] = {"id": pid, "count": amount, "isConsume": kind}
                self.gain_seq += 1

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            failed = self.fail("entry")
            if failed is not None:
                return failed
            return {"code": 200, "info": copy.deepcopy(self.info), "user": self.info.get("user")}
        if route == WALLET:
            failed = self.fail("wallet")
            if failed is not None:
                return failed
            return {"code": 200, "user": copy.deepcopy(self.wallet)}
        if route == CREATE:
            name = "create-entry" if self.count(CREATE) % 2 == 1 else "create-boss"
            failed = self.fail(name)
            if failed is not None:
                return failed
            self.client_rnd, self.server_rnd = params["rnd"], 4321 + self.count(CREATE)
            mid = params["mid"]
            if name == "create-entry":
                if mid not in self.entries:
                    raise AssertionError("fixture expected entry")
                self.entry_mid = mid
                stage = self.by_mid[mid]
                cons = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 1)
                norm = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 0)
                drops = [{"type": "exp", "dropIndex": 9, "count": 100},
                         {"type": "item", "subType": cons, "dropIndex": 0, "count": 1},
                         {"type": "item", "subType": norm, "dropIndex": 1, "count": 2}]
            else:
                stage = self.by_mid[self.entry_mid]
                if mid != stage["boss_mid"]:
                    raise AssertionError("fixture expected boss room")
                norm = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 0)
                drops = [{"type": "item", "subType": norm, "dropIndex": 2, "count": 1},
                         {"type": "petAttr", "subType": "petEXP", "dropIndex": 4, "count": 48}]
            self.available = {row["dropIndex"]: row for row in drops}
            result = self.reply(name)
            result.update(rnd=self.server_rnd, drops=drops)
            if name in self.after:
                self.after[name](self)
            return result
        if route == SYNC:
            failed = self.fail("sync")
            if failed is not None:
                return failed
            salt = params["key"] ^ self.client_rnd
            pos = (params["index"] ^ (self.server_rnd ^ self.client_rnd)) - salt
            if pos not in self.available or self.available[pos].get("type") != "item":
                raise AssertionError("fixture sync must address an item")
            piece = self.available.pop(pos)
            self.apply([piece])
            normal_reply = [{"type": "item", "subType": piece["subType"], "count": piece["count"]}]
            result = self.reply("sync")
            result["give"] = copy.deepcopy(normal_reply if self.sync_give_override is None else self.sync_give_override)
            if "sync" in self.after:
                self.after["sync"](self)
            return result
        if route == FINISH:
            failed = self.fail("finish")
            if failed is not None:
                return failed
            stage = self.by_mid[self.entry_mid]
            cons = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 1)
            norm = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 0)
            default_items = [{"type": "item", "subType": cons, "count": 1}]
            give = default_items + [{"type": "coin", "subType": "exp", "count": 88},
                                    {"type": "petAttr", "subType": "petEXP", "count": 75},
                                    {"type": "feather", "subType": "101006303", "count": 1}]
            if self.finish_give_rows is not None:
                give = copy.deepcopy(self.finish_give_rows)
            applied = default_items if self.finish_apply_rows is None else copy.deepcopy(self.finish_apply_rows)
            self.apply(applied)
            self.info["dungeon"][str(self.entry_mid)]["dailyCount"] += 1
            if self.hook:
                self.hook(self)
            if "finish" in self.after:
                self.after["finish"](self)
            result = self.reply("finish")
            result["give"] = copy.deepcopy(give)
            return result
        raise AssertionError("unexpected route " + route)


def sky_total(flow):
    result = Counter()
    for row in flow.info["bag"]["item"].values():
        result[str(row["id"])] += row["count"]
    return dict(result)


def run_sky(flow, stage="auto", rounds=1):
    sleeps = []
    with patch.object(teacher_trial, "enter", lambda f, slot: copy.deepcopy(f.info)), redirect_stdout(io.StringIO()):
        result = sky.run(flow, flow.info, 0, stage, rounds, sleep=sleeps.append, policy=flow.policy)
    return result, sleeps


class SkyBehaviorTests(unittest.TestCase):
    def test_explicit_stage_two_rounds_wait_for_each_private_drop_and_preserve_only_items(self):
        flow = FakeSkyFlow()
        result, sleeps = run_sky(flow, "700101", 2)
        stage = next(s for s in flow.policy["stages"] if s["mid"] == 700101)
        cons = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 1)
        norm = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 0)
        self.assertEqual(result, {"completed": 2, "gained": {cons: 4, norm: 6}, "reported_resources": {"coin.exp": 176, "feather.101006303": 2, "petAttr.petEXP": 150}})
        self.assertEqual(sleeps, [1.2, 1.2, 1.2])
        self.assertEqual([(r, p["mid"]) for r, p in flow.requests if r == CREATE], [(CREATE, 700101), (CREATE, 700102)] * 2)
        self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (4, 6, 2))
        self.assertEqual(flow.info["dungeon"]["700101"]["dailyCount"], 2)
        self.assertEqual(flow.info["dungeon"]["700201"]["dailyCount"], 0)
        self.assertEqual(sky_total(flow), {"999997": 2, "999999": 1, cons: 4, norm: 6})
        self.assertFalse(flow.halted)

    def test_auto_selects_highest_cleared_then_uses_remaining_shared_quota(self):
        flow = FakeSkyFlow(counts={700301: 1}, passnums={700101: 7, 700201: 5, 700301: 18})
        result, _ = run_sky(flow, "auto", 2)
        self.assertEqual(result["completed"], 1)
        self.assertEqual([p["mid"] for r, p in flow.requests if r == CREATE], [700301, 700302])
        running = {}
        for row in flow.requests:
            if row[0] == CREATE:
                running[row[1]["mid"]] = running.get(row[1]["mid"], 0) + 1
        self.assertEqual(running, {700301: 1, 700302: 1})
        self.assertEqual(flow.info["dungeon"]["700301"]["dailyCount"], 2)

    def test_stage_explicit_but_not_cleared_or_full_is_zero_write_skip(self):
        for stage, flow in (("700201", FakeSkyFlow(passnums={700201: 0})), ("700301", FakeSkyFlow(counts={700301: 2}))):
            with self.subTest(stage=stage), redirect_stdout(io.StringIO()):
                with patch.object(teacher_trial, "enter", lambda f, slot: copy.deepcopy(f.info)):
                    result = sky.run(flow, flow.info, 0, stage, 2, sleep=lambda _: None, policy=flow.policy)
                self.assertEqual(result["completed"], 0)
                self.assertEqual([r for r, _ in flow.requests if r in SKY_WRITES], [])
                self.assertEqual(flow.info["dungeon"][stage]["dailyCount"], 2 if stage == "700301" else 0)

    def test_room_reserved_for_all_missing_stacks_in_both_bags_before_start(self):
        for field, limit in (("itemBagMax", 1), ("consumablesBagMax", 2)):
            with self.subTest(field=field):
                flow = FakeSkyFlow()
                flow.info["bag"][field] = limit
                result, _ = run_sky(flow, "700301", 1)
                self.assertEqual(result["completed"], 0)
                self.assertEqual([r for r, _ in flow.requests if r in SKY_WRITES], [])

    def test_invalid_parameters_and_bad_baseline_make_no_write(self):
        flow = FakeSkyFlow()
        for args in (("bad", 1), ("auto", 0), ("auto", 3), ("auto", True)):
            with self.subTest(args=args), redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
                with patch.object(teacher_trial, "enter", lambda f, slot: copy.deepcopy(f.info)):
                    sky.run(flow, flow.info, 0, args[0], args[1], sleep=lambda _: None, policy=flow.policy)
        self.assertEqual(flow.requests, [])
        for mutate in ("count", "missing", "reset", "bag", "wallet", "capacity"):
            with self.subTest(mutate=mutate):
                flow = FakeSkyFlow()
                if mutate == "count":
                    flow.info["dungeon"]["700101"]["dailyCount"] = True
                elif mutate == "missing":
                    del flow.info["dungeon"]["700101"]
                elif mutate == "reset":
                    flow.info["everyDaySetting"]["resetTime"] = 0
                elif mutate == "bag":
                    flow.info["bag"]["item"]["existing-normal"]["count"] = -1
                elif mutate == "wallet":
                    flow.wallet["ticket"] = "88"
                else:
                    flow.info["dungeon"]["700101"]["dailyCount"] = 3
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertEqual([r for r, _ in flow.requests if r in SKY_WRITES], [])
                self.assertTrue(flow.halted)

    def test_bad_replies_at_each_write_never_retry_or_continue_to_finish(self):
        for name, route in (("create-entry", CREATE), ("create-boss", CREATE), ("sync", SYNC)):
            for kind in ("transport", "code", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeSkyFlow()
                    flow.errors = {name: kind}
                    with redirect_stdout(io.StringIO()), self.assertRaises((RuntimeError, OSError)):
                        run_sky(flow, "700101", 1)
                    expected_attempts = {"create-entry": 1, "create-boss": 2, "sync": 1}[name]
                    self.assertEqual(flow.count(route), expected_attempts)
                    self.assertEqual(flow.count(FINISH), 0)
                    self.assertTrue(flow.halted)
        for kind in ("transport", "code", "malformed"):
            with self.subTest(name="finish", kind=kind):
                flow = FakeSkyFlow()
                flow.errors = {"finish": kind}
                with redirect_stdout(io.StringIO()), self.assertRaises((RuntimeError, OSError)):
                    run_sky(flow, "700101", 1)
                self.assertEqual(flow.count(FINISH), 1)
                self.assertTrue(flow.halted)

    def test_any_positive_negative_bool_or_malformed_consume_stops(self):
        for route in ("create-entry", "create-boss", "sync", "finish"):
            for bad in ([{"count": 1}], [{"count": -1}], [{"count": True}], [{"count": "0"}], {}, [None], "bad"):
                with self.subTest(route=route, bad=bad):
                    flow = FakeSkyFlow()
                    flow.consume = {route: bad}
                    with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                        run_sky(flow, "700101", 1)
                    self.assertTrue(flow.halted)
                    if route == "create-entry":
                        self.assertEqual(flow.count(SYNC) + flow.count(FINISH), 0)
                    if route == "create-boss":
                        self.assertEqual(flow.count(FINISH), 0)
                    if route == "sync":
                        self.assertEqual(flow.count(FINISH), 0)
                    routed = CREATE if route.startswith("create-") else {"sync": SYNC, "finish": FINISH}[route]
                    self.assertEqual(flow.count(routed), 2 if route == "create-boss" else 1)

    def test_zero_count_consume_rows_are_allowed_but_wallet_change_after_writes_stops(self):
        flow = FakeSkyFlow()
        flow.consume = {"sync": [{"count": 0}], "finish": [{"count": 0}]}
        result, _ = run_sky(flow, "700101", 1)
        self.assertEqual(result["completed"], 1)
        for point in ("sync", "finish"):
            with self.subTest(point=point):
                flow = FakeSkyFlow()
                flow.after = {point: lambda f: f.wallet.update(ticket=f.wallet["ticket"] - 1)}
                with redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "点券或元宝"):
                    run_sky(flow, "700101", 1)
                self.assertTrue(flow.halted)

    def test_official_coin_resources_in_both_rooms_do_not_prevent_item_pickup_or_counting(self):
        # 官方 700301 / 700302 Drop 表含 coin.exp 与 coin.spirit；
        # 它们可出现在普通掉落前、中、后，但不能转成物品拾取或改变原始序号。
        flow = FakeSkyFlow()
        original = flow.request
        def resource_rows(route, params):
            result = original(route, params)
            if route == CREATE:
                rows = result["drops"]
                rows.insert(0, {"type": "coin", "subType": "spirit", "count": 1240})
                rows.insert(2, {"type": "coin", "subType": "exp", "count": 2640})
                rows.append({"type": "petAttr", "subType": "petEXP", "count": 2640})
                # 游戏主场景可用全局序号（无 dropIndex）；首领房显式索引亦须遵守。
                for index, row in enumerate(rows):
                    row.pop("dropIndex", None)
                    if params["mid"] == 700302:
                        row["dropIndex"] = index + 10
                flow.available = {row.get("dropIndex", index): row for index, row in enumerate(rows)}
            return result
        flow.request = resource_rows
        result, _ = run_sky(flow, "700301", 2)
        stage = flow.by_mid[700301]
        cons = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 1)
        norm = next(pid for pid in sorted(stage["rewards"]) if stage["classes"][pid] == 0)
        self.assertEqual(result["completed"], 2)
        self.assertEqual(result["gained"], {cons: 4, norm: 6})
        self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (4, 6, 2))
        self.assertEqual([p["mid"] for r, p in flow.requests if r == CREATE], [700301, 700302] * 2)
        self.assertEqual(flow.info["dungeon"]["700301"]["dailyCount"], 2)
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        self.assertFalse(flow.halted)

    def test_official_feather_resources_only_skip_in_matching_tier(self):
        first, second, third = sky._policy()["stages"]
        self.assertEqual({x for x in first["scene_resources"] if x[0] == "feather"},
                         {("feather", "160000001"), ("feather", "160000002")})
        self.assertEqual({x for x in second["scene_resources"] if x[0] == "feather"},
                         {("feather", "160000002")})
        self.assertFalse(any(x[0] == "feather" for x in third["scene_resources"]))
        for mid, feather in ((700101, 160000001), (700201, "160000002")):
            with self.subTest(mid=mid):
                flow = FakeSkyFlow()
                original = flow.request
                def wrapped(route, params, original=original, flow=flow, feather=feather):
                    result = original(route, params)
                    if route == CREATE:
                        row = {"type": "feather", "subType": feather, "dropIndex": 12, "count": 1}
                        result["drops"].append(row)
                        flow.available[12] = row
                    return result
                flow.request = wrapped
                result, _ = run_sky(flow, str(mid), 1)
                self.assertEqual((result["completed"], flow.count(SYNC), flow.count(FINISH)), (1, 3, 1))
                self.assertFalse(flow.halted)

    def test_unknown_or_invalid_scene_resources_still_fail_closed_before_pickup(self):
        drops = [
            {"type": "coin", "subType": "ticket", "count": 1},
            {"type": "coin", "subType": "yuanbao", "count": 1},
            {"type": "coin", "subType": "spirit", "count": -1},
            {"type": "coin", "subType": "exp", "count": True},
            {"type": "feather", "subType": "160000001", "count": 1},  # 第三档无羽毛配置
            {"type": "petAttr", "subType": "unexpected", "count": 1},
            {"type": "equipment", "subType": "99999999", "count": 1},
        ]
        for drop in drops:
            with self.subTest(drop=drop):
                flow = FakeSkyFlow()
                original = flow.request
                def wrapped(route, params, original=original, flow=flow, drop=drop):
                    result = original(route, params)
                    if route == CREATE and flow.count(CREATE) == 1:
                        result["drops"].append(drop)
                    return result
                flow.request = wrapped
                with self.assertRaisesRegex(RuntimeError, "未识别的场景掉落|掉落数量格式异常"):
                    run_sky(flow, "700301", 1)
                self.assertEqual((flow.count(CREATE), flow.count(SYNC), flow.count(FINISH)), (1, 0, 0))
                self.assertTrue(flow.halted)

    def test_unknown_scene_drop_diagnostic_has_room_and_safe_scalar_fields(self):
        flow = FakeSkyFlow()
        row = {"type": "coin", "subType": "unknown", "count": 1}
        with self.assertRaisesRegex(RuntimeError, r"关卡 700302，掉落序号 0，类型 'coin'，子类型 'unknown'"):
            sky._picks([row], flow.by_mid[700301], flow, 700302)

    def test_unexpected_non_item_drop_and_tampered_give_stop(self):
        for drop in ({"type": "coin", "subType": "unknown", "dropIndex": 9, "count": 1},
                     {"type": "item", "subType": "123456789", "dropIndex": 9, "count": 1},
                     {"type": "item", "subType": "101014001", "dropIndex": 9, "count": True}):
            with self.subTest(drop=drop):
                flow = FakeSkyFlow()
                # 在第一次创建回包末尾追加一个未识别掉落。
                original_create = flow.request
                def wrapped(route, params, original_create=original_create, flow=flow):
                    result = original_create(route, params)
                    if route == CREATE and flow.count(CREATE) == 1:
                        result["drops"].append(drop)
                        flow.available[9] = drop
                    return result
                flow.request = wrapped
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertEqual(flow.count(FINISH), 0)
        for override in ([], [{"type": "item", "subType": "101014001", "count": 2}], [{"type": "equipment", "subType": "x", "count": 1}], [{"type": "item", "subType": "101014001", "count": 1}, {"type": "item", "subType": "999999999", "count": 1}]):
            with self.subTest(override=override):
                flow = FakeSkyFlow()
                flow.sync_give_override = override
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertTrue(flow.halted)
        for override in ([{"type": "equipment", "subType": "x", "count": 1}], [{"type": "feather", "subType": "x", "count": -1}], [{"type": "item", "subType": "999999999", "count": 1}], {}):
            with self.subTest(finish_override=override):
                flow = FakeSkyFlow()
                flow.finish_give_rows = override
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertTrue(flow.halted)

    def test_reported_reward_must_equal_actual_bag_delta_and_budget_must_increment_once(self):
        mutations = (
            lambda f: f.finish_give_rows[0].update(count=2),
            lambda f: f.finish_give_rows[0].update(subType="101014002"),
            lambda f: f.finish_apply_rows.append({"type": "item", "subType": "101014001", "count": 1}),
            lambda f: f.finish_give_rows.append({"type": "item", "subType": "101014001", "count": -1}),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                flow = FakeSkyFlow()
                flow.finish_give_rows = [{"type": "item", "subType": "101014001", "count": 1}]
                flow.finish_apply_rows = [{"type": "item", "subType": "101014001", "count": 1}]
                mutate(flow)
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertTrue(flow.halted)
        for mutation in ("double", "wrongstage", "reset", "budgetmax", "underoccupied"):
            with self.subTest(mutation=mutation):
                flow = FakeSkyFlow()
                if mutation == "double":
                    flow.hook = lambda f: f.info["dungeon"]["700101"].update(dailyCount=2)
                elif mutation == "wrongstage":
                    flow.hook = lambda f: f.info["dungeon"]["700201"].update(dailyCount=1)
                elif mutation == "reset":
                    flow.hook = lambda f: f.info["everyDaySetting"].update(resetTime=1797728400000)
                elif mutation == "budgetmax":
                    flow.hook = lambda f: f.info["dungeon"]["700101"].update(dailyCount=3)
                else:
                    flow.hook = lambda f: f.info["bag"].update(itemBagMax=1)
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_sky(flow, "700101", 1)
                self.assertTrue(flow.halted)


class FakeMazeFlow:
    """离线假传输：公开榜、公开迷宫详情、任务进度、领奖均不出本机。"""
    def __init__(self, status=1, count=0):
        self.policy = maze._policy()
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.info = {"uid": "100001", "everyDaySetting": {"resetTime": 1797724800000}}
        self.status, self.count = status, count
        self.quest_progress = None
        self.rows = [
            {"_id": "2_1", "uid": 2, "inCnt": 120, "outCnt": 119},
            {"_id": "3_2", "uid": 3, "inCnt": 150, "outCnt": 150},
        ]
        self.details = {}
        self.ranks_pages = {}
        self.requests, self.halted, self.consume, self.errors, self.after = [], False, {}, {}, {}
        self.end_hook = None
        self.commit_hook = None
        self.commit_give = "default"
        self.commit_marker = True

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count_route(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def fail(self, name):
        kind = self.errors.get(name)
        if kind == "transport":
            self.halted = True
            raise OSError("fixture response lost: " + name)
        if kind == "code":
            return {"code": 500, "error": "fixture failure"}
        if kind == "malformed":
            return []
        return None

    def reply(self, name):
        result = {"code": 200}
        route = {"begin": BEGIN, "end": END, "commit": COMMIT}.get(name, name)
        if route in self.consume:
            result["consume"] = copy.deepcopy(self.consume[route])
        return result

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            failed = self.fail("entry")
            return failed if failed is not None else {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            failed = self.fail("wallet")
            return failed if failed is not None else {"code": 200, "user": copy.deepcopy(self.wallet)}
        if route == RANK:
            failed = self.fail("rank")
            if failed is not None:
                return failed
            rows = self.rows if params["page"] == 1 else self.ranks_pages.get(params["page"], [])
            result = self.reply("rank")
            result["rows"] = copy.deepcopy(rows)
            return result
        if route == DETAIL:
            failed = self.fail("detail")
            if failed is not None:
                return failed
            key = (params["uid"], params["pos"])
            data = self.details.get(key)
            if data is None:
                all_rows = self.rows + [row for rows in self.ranks_pages.values() for row in rows]
                data = next((row for row in all_rows if row.get("uid") == params["uid"] and row.get("_id") == "%s_%s" % key), None)
                if data is not None:
                    data = dict(data, data="fixture-public-maze")
            result = self.reply("detail")
            result["data"] = copy.deepcopy(data)
            return result
        if route == QUESTS:
            failed = self.fail("quest")
            if failed is not None:
                return failed
            progress = {"0": self.count} if self.status != 2 else {"0": 3}
            if self.quest_progress is not None:
                progress = self.quest_progress
            result = self.reply("quest")
            result["quest"] = [{"id": 7}, {"id": 990020, "status": self.status, "progress": progress}]
            return result
        if route == BEGIN:
            failed = self.fail("begin")
            if failed is not None:
                return failed
            result = self.reply("begin")
            if "begin" in self.after:
                self.after["begin"](self)
            return result
        if route == END:
            failed = self.fail("end")
            if failed is not None:
                return failed
            self.count += 1
            if self.count >= self.policy["target"] and self.status!=3:
                self.status = 2
            if self.end_hook:
                self.end_hook(self)
            result = self.reply("end")
            if "end" in self.after:
                self.after["end"](self)
            return result
        if route == COMMIT:
            failed = self.fail("commit")
            if failed is not None:
                return failed
            if self.commit_marker:
                self.status = 3
            if self.commit_hook:
                self.commit_hook(self)
            give = [{"type": "coin", "subType": "activePoint", "count": 10},
                    {"type": "coin", "subType": "duelPoint", "count": 10}]
            result = self.reply("commit")
            result["give"] = copy.deepcopy(give if self.commit_give == "default" else self.commit_give)
            if "commit" in self.after:
                self.after["commit"](self)
            return result
        raise AssertionError("unexpected route " + route)


def run_maze(flow, rounds=3, action="auto"):
    sleeps = []
    with patch.object(teacher_trial, "enter", lambda f, slot: copy.deepcopy(f.info)), redirect_stdout(io.StringIO()):
        result = maze.run(flow, flow.info, 0, rounds, action=action, sleep=sleeps.append, policy=flow.policy)
    return result, sleeps


class MazeBehaviorTests(unittest.TestCase):
    def test_three_rounds_progress_claim_once_and_never_use_reward_balance_to_guess(self):
        flow = FakeMazeFlow()
        result, sleeps = run_maze(flow)
        self.assertEqual(result, {"completed": 3, "claimed": True, "already_claimed": False,
                                  "reported_points": {"activePoint": 10, "duelPoint": 10}})
        self.assertEqual(sleeps, [30, 5, 30, 5, 30])
        self.assertEqual((flow.count_route(BEGIN), flow.count_route(END), flow.count_route(COMMIT)), (3, 3, 1))
        self.assertEqual([(p["uid"], p["pos"]) for r, p in flow.requests if r == BEGIN], [(3, 2)] * 3)
        self.assertEqual([p for r, p in flow.requests if r == END], [{"type": "game pass", "win": True}] * 3)
        self.assertEqual([p for r, p in flow.requests if r == COMMIT], [{"qId": 990020}])
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        self.assertFalse(flow.halted)

    def test_extended_ten_challenges_claims_daily_quest_only_once(self):
        f=FakeMazeFlow()
        result,sleeps=run_maze(f,10)
        self.assertEqual(result["completed"],10)
        self.assertTrue(result["claimed"])
        self.assertEqual(f.count_route(BEGIN),10)
        self.assertEqual(f.count_route(END),10)
        self.assertEqual(f.count_route(COMMIT),1)
        self.assertEqual(sleeps.count(30),10)
        self.assertEqual(sleeps.count(5),9)
        self.assertFalse(f.halted)

    def test_after_claim_can_repeat_without_second_claim(self):
        for action,rounds in (("play",2),("auto",10)):
            with self.subTest(action=action):
                f=FakeMazeFlow(status=3,count=3)
                result,_=run_maze(f,rounds,action)
                self.assertEqual(result["completed"],rounds)
                self.assertTrue(result["already_claimed"])
                self.assertEqual(f.count_route(COMMIT),0)

    def test_claim_only_ignores_rounds_and_extra_challenge_unknown_stops(self):
        f=FakeMazeFlow(status=2)
        result,_=run_maze(f,10,"claim")
        self.assertEqual(result["completed"],0)
        self.assertTrue(result["claimed"])
        f=FakeMazeFlow(status=3,count=3)
        f.after["end"]=lambda flow:flow.wallet.update(ticket=12)
        with self.assertRaises(RuntimeError):run_maze(f,10,"play")
        self.assertEqual(f.count_route(END),1)
        self.assertTrue(f.halted)

    def test_remaining_progress_partial_rounds_and_known_marker_claim(self):
        flow = FakeMazeFlow(count=1)
        result, sleeps = run_maze(flow, 2)
        self.assertEqual(result["completed"], 2)
        self.assertTrue(result["claimed"])
        self.assertEqual(sleeps, [30, 5, 30])
        flow = FakeMazeFlow(count=1)
        result, sleeps = run_maze(flow, 1)
        self.assertEqual((result["completed"], result["claimed"]), (1, False))
        self.assertEqual(flow.count_route(COMMIT), 0)
        flow = FakeMazeFlow(status=2)
        result, sleeps = run_maze(flow, 3)
        self.assertEqual((result["completed"], result["claimed"], sleeps), (0, True, []))
        self.assertEqual((flow.count_route(BEGIN), flow.count_route(END), flow.count_route(COMMIT)), (0, 0, 1))

    def test_done_or_closed_is_zero_write_skip_and_commit_without_give_lists_are_only_marker(self):
        for status in (0, 3):
            with self.subTest(status=status):
                flow = FakeMazeFlow(status=status)
                result, _ = run_maze(flow)
                self.assertEqual(result["completed"], 0)
                self.assertFalse(result["claimed"])
                self.assertEqual([p for r, p in flow.requests if r in MAZE_WRITES], [])
                self.assertFalse(flow.halted)
        for give in (None, []):
            with self.subTest(give=give):
                flow = FakeMazeFlow(status=2)
                flow.commit_give = give
                result, _ = run_maze(flow)
                self.assertEqual(result["reported_points"], {})
                self.assertTrue(result["claimed"])

    def test_rank_filters_own_uid_low_sample_low_rate_and_stale_details_then_next_candidate(self):
        flow = FakeMazeFlow()
        flow.rows = [
            {"_id": "100001_0", "uid": 100001, "inCnt": 999, "outCnt": 999},
            {"_id": "6_1", "uid": 6, "inCnt": 99, "outCnt": 99},
            {"_id": "7_2", "uid": 7, "inCnt": 100, "outCnt": 95},
            {"_id": "8_3", "uid": 8, "inCnt": "bad", "outCnt": 1},
            {"_id": "bad", "uid": 9, "inCnt": 500, "outCnt": 500},
            {"_id": "10_1", "uid": 10, "inCnt": 200, "outCnt": 200},
            {"_id": "11_0", "uid": 11, "inCnt": 300, "outCnt": 296},
            {"_id": "12_9", "uid": 12, "inCnt": 101, "outCnt": 100},
        ]
        flow.ranks_pages = {2: [{"_id": "13_4", "uid": 13, "inCnt": 180, "outCnt": 173}]}
        flow.details = {
            (10, 1): {"code": 500},
            (11, 0): {"code": 200, "data": {"_id": "11_0", "uid": 11, "inCnt": 300, "outCnt": 100, "data": "stale"}},
            (12, 9): {"code": 200, "data": "bad-detail"},
        }
        result, _ = run_maze(flow, 1)
        self.assertEqual(result["completed"], 1)
        self.assertEqual([p for r, p in flow.requests if r == BEGIN], [{"uid": 13, "pos": 4}])
        self.assertEqual([p["page"] for r, p in flow.requests if r == RANK], [1, 2])
        self.assertEqual([(p["uid"], p["pos"]) for r, p in flow.requests if r == DETAIL],
                         [(10, 1), (12, 9), (11, 0), (13, 4)])

    def test_no_public_high_rate_candidate_makes_no_write(self):
        flow = FakeMazeFlow()
        flow.rows = [{"_id": "100001_0", "uid": 100001, "inCnt": 999, "outCnt": 999},
                     {"_id": "22_1", "uid": 22, "inCnt": 1000, "outCnt": 950},
                     {"_id": "23_1", "uid": 23, "inCnt": 100, "outCnt": 96}]
        flow.details = {(23, 1): {"code": 200, "data": {"_id": "23_1", "uid": 23, "inCnt": 100, "outCnt": 95, "data": "lower"}}}
        result, _ = run_maze(flow)
        self.assertEqual((result["completed"], result["claimed"]), (0, False))
        self.assertEqual([p for r, p in flow.requests if r in MAZE_WRITES], [])
        self.assertFalse(flow.halted)

    def test_invalid_arguments_and_bad_baseline_make_no_write(self):
        flow = FakeMazeFlow()
        for args in ((True, 1), (-1, 1), (0, 0), (0, 100), (0, True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                maze.run(flow, flow.info, args[0], args[1], sleep=lambda _: None, policy=flow.policy)
        self.assertEqual(flow.requests, [])
        for mutation in ("reset", "missing", "duplicate", "status", "progress_type", "extra_progress",
                         "negative", "over", "claim_short", "wallet_ticket", "wallet_yuanbao"):
            with self.subTest(mutation=mutation):
                flow = FakeMazeFlow()
                if mutation == "reset":
                    flow.info["everyDaySetting"]["resetTime"] = True
                elif mutation == "missing":
                    flow.rows = []
                    flow.rows = None
                elif mutation == "duplicate":
                    original = flow.request
                    def twice(route, params, original=original, flow=flow):
                        reply = original(route, params)
                        if route == QUESTS:
                            reply["quest"].append(dict(reply["quest"][-1]))
                        return reply
                    flow.request = twice
                elif mutation == "status":
                    flow.status = True
                elif mutation == "progress_type":
                    flow.quest_progress = {"0": "1"}
                elif mutation == "extra_progress":
                    flow.quest_progress = {"0": 1, "1": 0}
                elif mutation == "negative":
                    flow.quest_progress = {"0": -1}
                elif mutation == "over":
                    flow.quest_progress = {"0": 4}
                elif mutation == "claim_short":
                    flow.status, flow.quest_progress = 2, {"0": 2}
                elif mutation == "wallet_ticket":
                    flow.wallet["ticket"] = True
                else:
                    flow.wallet["yuanbao"] = -1
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_maze(flow, 1)
                self.assertEqual([p for r, p in flow.requests if r in MAZE_WRITES], [])
                self.assertTrue(flow.halted)

    def test_each_write_error_kind_never_retries_or_continues(self):
        for name, route, expected in (("begin", BEGIN, 1), ("end", END, 1), ("commit", COMMIT, 1)):
            for kind in ("transport", "code", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeMazeFlow(status=2 if name == "commit" else 1)
                    flow.errors = {name: kind}
                    with redirect_stdout(io.StringIO()), self.assertRaises((RuntimeError, OSError)):
                        run_maze(flow, 1)
                    self.assertEqual(flow.count_route(route), expected)
                    for later in MAZE_WRITES[MAZE_WRITES.index(route) + 1:]:
                        self.assertEqual(flow.count_route(later), 0)
                    self.assertTrue(flow.halted)

    def test_positive_negative_bool_malformed_consume_stops_on_all_three_writes(self):
        for route in MAZE_WRITES:
            for bad in ([{"count": 1}], [{"count": -1}], [{"count": True}], [{"count": "0"}], {}, [None], "bad"):
                with self.subTest(route=route, bad=bad):
                    flow = FakeMazeFlow(status=2 if route == COMMIT else 1)
                    flow.consume = {route: bad}
                    with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                        run_maze(flow, 1)
                    self.assertEqual(flow.count_route(route), 1)
                    for later in MAZE_WRITES[MAZE_WRITES.index(route) + 1:]:
                        self.assertEqual(flow.count_route(later), 0)
                    self.assertTrue(flow.halted)
        flow = FakeMazeFlow(status=2)
        flow.consume = {COMMIT: [{"count": 0}]}
        result, _ = run_maze(flow)
        self.assertTrue(result["claimed"])

    def test_wallet_change_after_any_write_stops_before_next_write(self):
        for point in ("begin", "end", "commit"):
            with self.subTest(point=point):
                flow = FakeMazeFlow(status=2 if point == "commit" else 1)
                flow.after = {point: lambda f: f.wallet.update(ticket=f.wallet["ticket"] - 1)}
                with redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "点券或元宝"):
                    run_maze(flow, 1)
                protected = {"begin": END, "end": COMMIT, "commit": QUESTS}[point]
                self.assertEqual(flow.count_route(protected), 1 if point == "commit" else 0)
                self.assertTrue(flow.halted)

    def test_after_settlement_only_exact_plus_one_and_expected_marker_are_accepted(self):
        mutations = {
            "unchanged": lambda f: setattr(f, "count", f.count - 1),
            "double": lambda f: setattr(f, "count", f.count + 1),
            "early_claim": lambda f: setattr(f, "status", 2),
            "already_claimed": lambda f: setattr(f, "status", 3),
            "reset_moved": lambda f: f.info["everyDaySetting"].update(resetTime=1797728400000),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                flow = FakeMazeFlow()
                flow.end_hook = mutate
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_maze(flow, 1)
                self.assertEqual(flow.count_route(COMMIT), 0)
                self.assertTrue(flow.halted)
        for status, progress in ((2, {"0": 2}), (1, None), (4, {"0": 3}), (2, {"0": 3, "x": 0})):
            with self.subTest(after_commit=(status, progress)):
                flow = FakeMazeFlow(status=2)
                def corrupt(f, status=status, progress=progress):
                    f.status, f.quest_progress = status, progress
                flow.commit_hook = corrupt
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_maze(flow, 1)
                self.assertEqual(flow.count_route(COMMIT), 1)
                self.assertTrue(flow.halted)
        flow = FakeMazeFlow(status=2)
        flow.commit_hook = lambda f: f.info["everyDaySetting"].update(resetTime=1797728400000)
        with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            run_maze(flow, 1)
        self.assertTrue(flow.halted)

    def test_claim_reward_shape_exact_official_totals_or_no_details(self):
        for give in (
            {}, "x", [None], [{"type": "item", "subType": "activePoint", "count": 10}],
            [{"type": "coin", "subType": "unknown", "count": 10}],
            [{"type": "coin", "subType": "activePoint", "count": 9}, {"type": "coin", "subType": "duelPoint", "count": 10}],
            [{"type": "coin", "subType": "activePoint", "count": 10}],
            [{"type": "coin", "subType": "activePoint", "count": True}, {"type": "coin", "subType": "duelPoint", "count": 10}],
            [{"type": "coin", "subType": "activePoint", "count": 20}, {"type": "coin", "subType": "duelPoint", "count": 10}],
        ):
            with self.subTest(give=give):
                flow = FakeMazeFlow(status=2)
                flow.commit_give = give
                with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                    run_maze(flow, 1)
                self.assertEqual(flow.count_route(COMMIT), 1)
                self.assertTrue(flow.halted)


class DailyFreeCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_three_real_free_strategies_without_new_directory_keys(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        # 三项仍按周常顺序注册（中间可能插入后加入的日常/周常任务），用相邻锚点而非旧绝对下标。
        for key, after in (("RUN_DEMON_TOWER2", "RUN_XIANJING_CLAIM"),
                           ("RUN_SKY", "RUN_MANHUANG"), ("RUN_FREE_MAZE", "RUN_SKY")):
            with self.subTest(key=key):
                self.assertEqual(REAL_TASK_KEYS[REAL_TASK_KEYS.index(after) + 1], key)
        self.assertTrue({row[0] for row in PURE_TASKS} >= {"RUN_DEMON_TOWER2", "RUN_SKY", "RUN_FREE_MAZE"})
        # 展示名可用短名，原始全名保留在 original_name；备案/规则文本仍需完整。
        for key, label, original in (
            ("RUN_DEMON_TOWER2", "镇妖塔", "镇妖塔 · 免费挑战与灵符符魂领取"),
            ("RUN_SKY", "天树王 · 每日免费手打与物品入包", "天树王 · 每日免费手打与物品入包"),
            ("RUN_FREE_MAZE", "造梦迷宫", "造梦迷宫 · 高通过率自由挑战与任务领奖"),
        ):
            with self.subTest(key=key):
                task = TASKS[key]
                self.assertEqual(task["label"], label)
                self.assertEqual(task["original_name"], original)
                self.assertFalse(task["paid"])
                self.assertGreaterEqual(len(task["rules"]), 4)

    def test_engine_validates_sky_stage_rounds_and_maze_rounds(self):
        engine = object.__new__(LegacyEngine)
        default = engine.validate([], {})
        self.assertEqual((default["SKY_STAGE"], default["SKY_ROUNDS"], default["MAZE_ROUNDS"]), ("auto", 1, 3))
        for stage in ("auto", "700101", "700201", "700301"):
            self.assertEqual(engine.validate(["RUN_SKY"], {"RUN_SKY": {"stage": stage}})["SKY_STAGE"], stage)
        for value in ("700102", "bad", 700101, None):
            with self.subTest(stage=value), self.assertRaises(ValueError):
                engine.validate(["RUN_SKY"], {"RUN_SKY": {"stage": value}})
        for key, field, values in (("RUN_SKY", "SKY_ROUNDS", ("1", "2")), ("RUN_FREE_MAZE", "MAZE_ROUNDS", ("1", "2", "3","4","10","99"))):
            for value in values:
                self.assertEqual(engine.validate([key], {key: {"rounds": value}})[field], int(value))
            for bad in ("0", "4" if key=="RUN_SKY" else "100", "auto", 1, True):
                with self.subTest(key=key, rounds=bad), self.assertRaises(ValueError):
                    engine.validate([key], {key: {"rounds": bad}})

    def test_policy_routes_selected_tasks_to_strict_adapters_and_turns_off_legacy_flags(self):
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        keys = ["RUN_DEMON_TOWER2", "RUN_SKY", "RUN_FREE_MAZE"]
        module = types.SimpleNamespace(RUN_DEMON_TOWER2=True, RUN_SKY=True, RUN_FREE_MAZE=True,
                                       DEMON_TOWER_ADAPTER=False, SKY_ADAPTER=False, MAZE_ADAPTER=False)
        self.assertEqual(configure(module, keys, rows), set(keys))
        self.assertTrue(module.DEMON_TOWER_ADAPTER and module.SKY_ADAPTER and module.MAZE_ADAPTER)
        self.assertFalse(module.RUN_DEMON_TOWER2 or module.RUN_SKY or module.RUN_FREE_MAZE)
        module = types.SimpleNamespace(RUN_DEMON_TOWER2=True, RUN_SKY=True, RUN_FREE_MAZE=True,
                                       DEMON_TOWER_ADAPTER=False, SKY_ADAPTER=False, MAZE_ADAPTER=False)
        configure(module, ["RUN_SKY"], rows)
        self.assertTrue(module.SKY_ADAPTER)
        self.assertFalse(module.MAZE_ADAPTER or module.DEMON_TOWER_ADAPTER or module.RUN_SKY)

    def test_official_tables_resolve_sky_stages_and_maze_quest_without_network(self):
        sky_policy = sky._policy()
        stages = sky_policy["stages"]
        self.assertEqual([s["mid"] for s in stages], [700101, 700201, 700301])
        self.assertEqual([s["boss_mid"] for s in stages], [700102, 700202, 700302])
        self.assertEqual(sky_policy["daily_max"], 2)
        self.assertTrue({"101014001", "101014002", "101014003", "101014004", "101026002", "101097182"} <= stages[0]["rewards"])
        self.assertEqual(maze._policy(), {
            "task_id": 990020, "target": 3, "reward_id": 10415,
            "reward_amounts": {"activePoint": 10, "duelPoint": 10},
        })


if __name__ == "__main__":
    unittest.main()
