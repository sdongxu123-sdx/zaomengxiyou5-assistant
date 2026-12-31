"""v0.57 时光之舟：官方策略、免费能量寻回及能量补次数的零网络合约。"""
from contextlib import redirect_stdout
import copy
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import teacher_trial
import lanyue_time_energy_runner as te

KEY = "RUN_TIME_ENERGY"
WALLET = "connector.roleHandler.getUserInfo"
GIFT = te.GIFT_ROUTE
BY_ID = {row["id"]: row for row in te._policy_default()["rows"]}
WRITES = set(te.ROUTES.values()) | {GIFT}


class FakeTimeFlow:
    """只模拟已观测存档形状与官方价格；不联网，不代替真号验证。"""
    uid = "time-energy-fixture"

    def __init__(self, **info_overrides):
        self.policy = te._policy_default()
        self.ticket, self.yuanbao = 88, 77
        self.halted = False
        self.denied = []
        self.calls = []
        self.enters = 0
        self.fault = None
        self.refresh_fail = False
        self.wallet_bump = False
        self.gift_gain = 3
        self.server_info = {
            "uid": self.uid,
            "energy": 10,
            "energyOfflineDay": 0,
            "everyWeekSetting": {"timeEnergy": {}},
            "dungeon": {"100011": {"dailyCount": 1}},
            "everyDaySetting": {"landformChallengeCnt": 0},
            "demonTower": {"count": 5},
            "dungeonTreasure": {"1400200": {"remainCnt": 2}},
        }
        self.server_info.update(copy.deepcopy(info_overrides))
        self.info = copy.deepcopy(self.server_info)

    def deny(self, message):
        self.halted = True
        self.denied.append(str(message))

    def enter(self, slot):
        self.calls.append(("enter", slot))
        if self.refresh_fail:
            raise RuntimeError("fixture refresh failure")
        self.enters += 1
        return copy.deepcopy(self.server_info)

    def writes(self):
        return [row for row in self.calls if row[0] in WRITES]

    def _reply(self):
        if self.fault == "transport":
            raise ConnectionError("fixture transport")
        if self.fault == "code":
            return {"code": 500}
        if self.fault == "malformed":
            return []
        if self.fault == "error":
            return {"code": 200, "error": "fixture business rejection"}
        return None

    def request(self, route, params):
        if route == WALLET:
            self.calls.append((route, copy.deepcopy(params)))
            return {"code": 200, "user": {"ticket": self.ticket, "yuanbao": self.yuanbao}}
        if route not in WRITES:
            raise AssertionError("测试拒绝未预期路由：" + str(route))
        self.calls.append((route, copy.deepcopy(params)))
        early = self._reply()
        if early is not None:
            return early
        mode = self.fault
        if route == GIFT:
            if params != {"double": 0}:
                raise AssertionError("普通寻回参数错误")
            self.server_info["energy"] += self.gift_gain
            if mode == "energy_zero":
                self.server_info["energy"] -= self.gift_gain
            if mode == "energy_too_high":
                self.server_info["energy"] = self.policy["gift_max"] + 1
            if mode == "wallet_bump":
                self.ticket += 1
            reply = {"code": 200, "consume": [], "give": []}
            if mode == "consume":
                reply["consume"] = [{"type": "coin", "subType": "energy", "count": 1}]
            elif mode == "badconsume":
                reply["consume"] = "bad"
            elif mode == "negconsume":
                reply["consume"] = [{"type": "coin", "subType": "energy", "count": -1}]
            return reply

        rid = params.get("energyId")
        row = BY_ID.get(rid)
        if row is None or route != te.ROUTES[row["type"]]:
            raise AssertionError("路由或项目编号错误")
        info = self.server_info
        if info["energy"] < row["cost"]:
            return {"code": 200, "error": "insufficient fixture energy"}
        info["energy"] -= row["cost"]
        counters = info["everyWeekSetting"]["timeEnergy"]
        old = counters.get(str(rid), counters.get(rid, 0))
        counters[str(rid)] = old + (2 if mode == "used_twice" else 1)
        if row["type"] == 0:
            if set(params) != {"energyId", "dungeonId"} or params["dungeonId"] <= 0:
                raise AssertionError("关卡类参数错误")
            selected = info["dungeon"].get(str(params["dungeonId"]), {})
            if mode != "target_unchanged":
                selected["dailyCount"] = max(0, selected.get("dailyCount", 0) - 1)
        else:
            if set(params) != {"energyId"}:
                raise AssertionError("非关卡类不应携带 dungeonId")
            if row["type"] == 1:
                info["everyDaySetting"]["landformChallengeCnt"] = max(
                    0, info["everyDaySetting"]["landformChallengeCnt"] - 1)
            elif row["type"] == 2:
                info["demonTower"]["count"] += 1
            else:
                info["dungeonTreasure"][str(row["share_id"])]["remainCnt"] += 1
        if mode == "energy_wrong":
            info["energy"] -= 1
        elif mode == "energy_unchanged":
            info["energy"] += row["cost"]
        elif mode == "used_unchanged":
            counters[str(rid)] = old
        elif mode == "other_week":
            other = "4" if rid != 4 else "3"
            counters[other] = counters.get(other, 0) + 1
        elif mode == "offline_changed":
            info["energyOfflineDay"] += 1
        elif mode == "wallet_bump":
            self.ticket += 1
        reply = {"code": 200, "consume": [
            {"type": "coin", "subType": "energy", "count": row["cost"]}], "give": []}
        if mode == "missing_consume":
            reply.pop("consume")
        elif mode == "wrong_consume":
            reply["consume"][0]["count"] += 1
        elif mode == "paid_consume":
            reply["consume"][0]["subType"] = "yuanbao"
        elif mode == "nonlist_consume":
            reply["consume"] = "bad"
        elif mode == "unexpected_give":
            reply["give"] = [{"type": "item", "subType": "1", "count": 1}]
        return reply


class TimeEnergyPolicyTests(unittest.TestCase):
    def test_official_policy_is_exact_and_read_only(self):
        p = te._policy_default()
        self.assertEqual((p["energy_max"], p["regen"], p["offline_max"],
                          p["gift_max"], p["gift_energy_per_day"]), (12, 2, 5, 60, 3))
        self.assertEqual(len(p["rows"]), 11)
        self.assertEqual([(r["id"], r["type"], r["cost"], r["weekly_max"]) for r in p["rows"]], [
            (1, 0, 2, 6), (8, 0, 2, 6), (9, 0, 2, 6), (3, 0, 1, 9),
            (2, 0, 1, 12), (4, 4, 3, 6), (5, 0, 2, 9), (6, 1, 1, 15),
            (7, 0, 3, 6), (10, 2, 5, 3), (11, 4, 2, 6)])
        self.assertIs(te._checked_policy(p), p)
        self.assertEqual(set(te.ROUTES), {0, 1, 2, 4})

    def test_mutated_policy_rejected_before_request(self):
        p = te._policy_default()
        bad = []
        for key, value in (("energy_max", 0), ("gift_max", 11), ("gift_max", True),
                           ("rows", list(p["rows"])), ("extra", 1)):
            item = copy.deepcopy(p)
            item[key] = value
            bad.append(item)
        item = copy.deepcopy(p)
        item["rows"][0]["cost"] = 0
        bad.append(item)
        item = copy.deepcopy(p)
        item["rows"][0]["dungeons"] = ()
        bad.append(item)
        for policy in bad:
            flow = FakeTimeFlow(energyOfflineDay=2)
            with self.subTest(policy=str(policy)[:50]):
                with self.assertRaises(RuntimeError):
                    te.run_time_energy(flow, flow.info, 0, sleep=None, policy=policy)
                self.assertEqual(flow.calls, [])

    def test_invalid_arguments_are_rejected_before_entry(self):
        for kwargs in ({"record_index": True}, {"record_index": 8},
                       {"action": "double"}, {"action": "purchase"},
                       {"action": "exchange", "target": "0"},
                       {"action": "exchange", "target": -1},
                       {"action": "exchange", "target": "1", "count": "99"},
                       {"action": "exchange", "target": "1", "count": 1}):
            flow = FakeTimeFlow(energyOfflineDay=2)
            args = dict(record_index=0, action="exchange", target="1", count="1")
            args.update(kwargs)
            slot = args.pop("record_index")
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    te.run_time_energy(flow, flow.info, slot, sleep=None, **args)
                self.assertEqual(flow.calls, [])


class TimeEnergyBehaviorTests(unittest.TestCase):
    def run_fake(self, flow, **kwargs):
        sleeps = []
        out = io.StringIO()
        with patch.object(teacher_trial, "enter", lambda caller, index: caller.enter(index)), redirect_stdout(out):
            result = te.run_time_energy(flow, flow.info, 0, sleep=sleeps.append, **kwargs)
        return result, sleeps, out.getvalue()

    def assert_stopped(self, flow, pattern, *, entries=None, writes=None, **kwargs):
        with self.assertRaisesRegex(RuntimeError, pattern):
            self.run_fake(flow, **kwargs)
        self.assertEqual(len(flow.writes()), 1 if writes is None else writes)
        if entries is not None:
            self.assertEqual(flow.enters, entries)

    def test_gift_zero_days_sends_nothing(self):
        flow = FakeTimeFlow(energyOfflineDay=0)
        result, sleeps, text = self.run_fake(flow)
        self.assertEqual((result["status"], result["sent"], result["energy_before"],
                          result["energy_after"], result["observed_energy_gain"]), ("no_offline_days", False, 10, 10, 0))
        self.assertEqual(flow.calls, [])
        self.assertEqual(sleeps, [])
        self.assertIn("未发送请求", text)

    def test_gift_plain_success_rechecks_energy_and_wallet(self):
        flow = FakeTimeFlow(energyOfflineDay=2)
        result, sleeps, _ = self.run_fake(flow)
        self.assertEqual((result["status"], result["sent"], result["energy_before"],
                          result["energy_after"], result["observed_energy_gain"]), ("gift_claimed", True, 10, 13, 3))
        self.assertEqual(result["estimated_energy_gain"], 6)
        self.assertEqual(flow.writes(), [(GIFT, {"double": 0})])
        self.assertEqual(flow.calls.count(("enter", 0)), 1)
        self.assertEqual(sleeps, [1.2])

    def test_gift_faults_stop_once_without_retry_or_refresh(self):
        for mode in ("transport", "code", "error", "malformed", "consume", "badconsume", "negconsume"):
            flow = FakeTimeFlow(energyOfflineDay=2)
            flow.fault = mode
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"任务册|停止", entries=0)
                self.assertEqual(flow.calls.count((WALLET, {})), 1)

    def test_gift_wallet_or_postcondition_fault_stops_without_retry(self):
        for mode in ("wallet_bump", "energy_zero", "energy_too_high"):
            flow = FakeTimeFlow(energyOfflineDay=2)
            flow.fault = mode
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"变化|未核对到|上限", entries=0 if mode == "wallet_bump" else 1)

    def test_exchange_auto_success_with_exact_payload_and_charge(self):
        flow = FakeTimeFlow()
        result, sleeps, text = self.run_fake(flow, action="exchange", target="auto", count="all")
        self.assertEqual((result["status"], result["target"], result["planned"], result["succeeded"],
                          result["energy_before"], result["energy_after"]), ("exchanged", 3, 1, 1, 10, 9))
        self.assertEqual(flow.writes(), [(te.ROUTES[0], {"energyId": 3, "dungeonId": 100011})])
        self.assertEqual(flow.info["everyWeekSetting"]["timeEnergy"]["3"], 1)
        self.assertEqual(flow.info["dungeon"]["100011"]["dailyCount"], 0)
        self.assertEqual(sleeps, [1.2])
        self.assertEqual(flow.enters, 1)
        self.assertIn("九宫玄塔", text)

    def test_exchange_multiple_restores_recounts_each_time(self):
        flow = FakeTimeFlow(energy=12, dungeon={"200101": {"dailyCount": 3}})
        result, sleeps, _ = self.run_fake(flow, action="exchange", target="1", count="all")
        self.assertEqual((result["planned"], result["succeeded"], result["energy_before"],
                          result["energy_after"]), (3, 3, 12, 6))
        self.assertEqual(len(flow.writes()), 3)
        self.assertTrue(all(route == te.ROUTES[0] and params == {"energyId": 1, "dungeonId": 200101}
                            for route, params in flow.writes()))
        self.assertEqual(flow.info["dungeon"]["200101"]["dailyCount"], 0)
        self.assertEqual(flow.info["everyWeekSetting"]["timeEnergy"]["1"], 3)
        self.assertEqual(sleeps, [1.2, 1.2, 1.2])

    def test_exchange_count_limit_and_auto_priority(self):
        flow = FakeTimeFlow(energy=12, dungeon={"100011": {"dailyCount": 1}, "200101": {"dailyCount": 3}})
        result, _, _ = self.run_fake(flow, action="exchange", target="1", count="1")
        self.assertEqual((result["planned"], result["succeeded"], result["energy_after"]), (1, 1, 10))
        self.assertEqual(len(flow.writes()), 1)
        flow = FakeTimeFlow(energy=3, dungeon={"200101": {"dailyCount": 1},
                                               "100011": {"dailyCount": 2}, "200201": {"dailyCount": 2}})
        result, _, _ = self.run_fake(flow, action="exchange", target="auto", count="1")
        self.assertEqual(result["target"], 3)
        self.assertEqual(flow.writes()[0][1], {"energyId": 3, "dungeonId": 100011})

    def test_exchange_no_safe_target_sends_nothing(self):
        cases = [(FakeTimeFlow(), {"target": "10"}), (FakeTimeFlow(energy=2), {"target": "10"}),
                 (FakeTimeFlow(energy=20, dungeon={"100011": {"dailyCount": 1}},
                               everyWeekSetting={"timeEnergy": {"3": 9}}), {"target": "3"}),
                 (FakeTimeFlow(dungeon={"100011": {"dailyCount": 0}}), {"target": "3"}),
                 (FakeTimeFlow(dungeon={}, everyDaySetting={"landformChallengeCnt": 0},
                               demonTower={}, dungeonTreasure={}), {"target": "auto"}),
                 (FakeTimeFlow(dungeon={}, everyDaySetting={"landformChallengeCnt": 0},
                               demonTower={"count": 5}, dungeonTreasure={}), {"target": "auto"}),
                 (FakeTimeFlow(dungeon={}, everyDaySetting={"landformChallengeCnt": 0},
                               demonTower={}, dungeonTreasure={"1400200": {"remainCnt": 2}}), {"target": "auto"})]
        for flow, kwargs in cases:
            with self.subTest(kwargs=kwargs):
                result, sleeps, _ = self.run_fake(flow, action="exchange", **kwargs)
                self.assertEqual((result["sent"], result["succeeded"], result["planned"]), (False, 0, 0))
                self.assertEqual(flow.calls, [])
                self.assertEqual(sleeps, [])

    def test_type_one_two_four_use_their_own_routes_and_verification(self):
        cases = [
            (FakeTimeFlow(energy=10, everyDaySetting={"landformChallengeCnt": 1}), "6", 1, 9, 6),
            (FakeTimeFlow(energy=10, demonTower={"count": 1}), "10", 2, 0, 10),
            (FakeTimeFlow(energy=10, dungeonTreasure={"1400200": {"remainCnt": 1}}), "4", 1, 7, 4),
        ]
        for flow, target, planned, energy_after, rid in cases:
            with self.subTest(target=target):
                result, _, _ = self.run_fake(flow, action="exchange", target=target, count="all")
                self.assertEqual((result["planned"], result["succeeded"], result["energy_after"]),
                                 (planned, planned, energy_after))
                row = BY_ID[rid]
                self.assertEqual({route for route, _ in flow.writes()}, {te.ROUTES[row["type"]]})
                self.assertTrue(all(params == {"energyId": rid} for _, params in flow.writes()))
                self.assertEqual(flow.info["everyWeekSetting"]["timeEnergy"][str(rid)], planned)

    def test_negative_and_unknown_type_zero_counts_do_not_buy(self):
        cases = [{"100011": {"dailyCount": -1}}, {"100011": {}}, {"100011": {"dailyCount": True}},
                 {"100011": {"dailyCount": "1"}}]
        for dungeon in cases:
            flow = FakeTimeFlow(dungeon=dungeon)
            with self.subTest(dungeon=dungeon):
                if isinstance(dungeon["100011"], dict) and set(dungeon["100011"]) == {"dailyCount"} \
                        and type(dungeon["100011"]["dailyCount"]) is int:
                    result, _, _ = self.run_fake(flow, action="exchange", target="3")
                    self.assertEqual((result["status"], result["sent"]), ("target_not_eligible", False))
                else:
                    with self.assertRaises(RuntimeError):
                        self.run_fake(flow, action="exchange", target="3")
                self.assertEqual(flow.writes(), [])

    def test_exchange_wire_faults_never_retry_or_refresh(self):
        for mode in ("transport", "code", "error", "malformed"):
            flow = FakeTimeFlow()
            flow.fault = mode
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"任务册|停止", entries=0, action="exchange")
                self.assertEqual(len(flow.calls), 2)  # 一次钱包基线 + 一次写入

    def test_exchange_malformed_or_paying_consume_reply_stops(self):
        for mode in ("missing_consume", "wrong_consume", "paid_consume", "nonlist_consume", "unexpected_give"):
            flow = FakeTimeFlow()
            flow.fault = mode
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"消耗|发放|停止", entries=0, action="exchange")
                self.assertFalse(flow.denied == [])

    def test_exchange_wallet_change_or_refresh_failure_does_not_resend(self):
        for mode in ("wallet_bump", "refresh_fail"):
            flow = FakeTimeFlow()
            flow.fault = mode
            flow.refresh_fail = mode == "refresh_fail"
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"变化|刷新", entries=0, action="exchange")
                self.assertEqual(len(flow.writes()), 1)

    def test_exchange_post_state_mismatch_stops_after_first_attempt(self):
        for mode in ("energy_wrong", "energy_unchanged", "used_unchanged", "used_twice", "other_week",
                     "offline_changed", "target_unchanged"):
            flow = FakeTimeFlow()
            flow.fault = mode
            with self.subTest(mode=mode):
                self.assert_stopped(flow, r"不一致|没有恰好|发生变化|未减少|异常", entries=1, action="exchange")
                self.assertEqual(len(flow.writes()), 1)
                self.assertFalse(flow.denied == [])

    def test_exchange_rechecks_remaining_target_after_one_restore(self):
        flow = FakeTimeFlow(energy=12, dungeon={"200101": {"dailyCount": 3}})
        original = flow.request

        def one_restore(route, params):
            reply = original(route, params)
            flow.server_info["dungeon"]["200101"]["dailyCount"] = 0
            return reply

        with patch.object(flow, "request", side_effect=one_restore):
            result, sleeps, _ = self.run_fake(flow, action="exchange", target="1", count="all")
        self.assertEqual((result["planned"], result["succeeded"], result["energy_after"]), (3, 1, 10))
        self.assertEqual(len(flow.writes()), 1)
        self.assertEqual(sleeps, [1.2])


class TimeEnergyCatalogPolicyTests(unittest.TestCase):
    def test_catalog_engine_and_policy_are_exact_and_isolate_legacy(self):
        import types
        from lanyue import catalog as c
        from lanyue.engine import REAL_TASK_KEYS, LegacyEngine
        from my_daily_catalog import PURE_TASKS
        from my_daily_policy import configure
        self.assertEqual(c.VERSION, "1.0")
        self.assertEqual(len(c.TASKS), 101)
        self.assertEqual(len(c._TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(REAL_TASK_KEYS[-13], "RUN_TIME_ENERGY")
        self.assertEqual(REAL_TASK_KEYS[-12], "RUN_LANDING_NEW")
        self.assertEqual(REAL_TASK_KEYS[-11], "RUN_FAIRY_FEED")
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        self.assertEqual(len(set(REAL_TASK_KEYS)), 77)
        self.assertEqual(tuple(REAL_TASK_KEYS[-17:-9]), ("RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", KEY, "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        self.assertEqual(PURE_TASKS[-4][0], "RUN_TIME_ENERGY")
        self.assertEqual(PURE_TASKS[-3][0], "RUN_LANDING_NEW")
        self.assertEqual(PURE_TASKS[-2][0], "RUN_FAIRY_FEED")
        self.assertEqual(PURE_TASKS[-1][0], "RUN_PET_COLLECT")
        task = c.public_catalog(allowed_keys=set(c.TASKS))["tasks"]
        public = next(t for t in task if t["key"] == "RUN_TIME_ENERGY")
        self.assertEqual(public["group_id"], "daily-dungeons")
        self.assertEqual(public["label"], "时光之舟 · 免费寻回与能量补次数")
        self.assertFalse(public["paid"])
        self.assertFalse(public["original_default"])
        self.assertEqual(public["short_summary"], "免费普通寻回，或只用已有能量补已消耗次数 · 不双倍不购买")
        self.assertEqual(len(public["rules"]), 4)
        self.assertIn("未真写验证", public["rules"][3])
        opts = {o["key"]: o for o in public["options"]}
        self.assertEqual(list(opts), ["action", "target", "count"])
        self.assertEqual([x["value"] for x in opts["action"]["choices"]], ["gift", "exchange"])
        self.assertEqual(len(opts["target"]["choices"]), 12)
        self.assertEqual([x["value"] for x in opts["target"]["choices"]][1:],
                         ["1", "8", "9", "3", "2", "4", "5", "6", "7", "10", "11"])
        self.assertEqual([x["value"] for x in opts["count"]["choices"]], ["all", "1", "2", "3", "5"])
        for key in ("target", "count"):
            self.assertEqual(opts[key]["visible_if"], [{"key": "action", "in": ["exchange"]}])
        self.assertEqual(c.default_options("RUN_TIME_ENERGY"), {"action": "gift", "target": "auto", "count": "all"})
        self.assertEqual(c.normalize_options("RUN_TIME_ENERGY", {"action": "gift", "target": "99", "count": "99"}), {"action": "gift"})
        chosen = c.normalize_options("RUN_TIME_ENERGY", {"action": "exchange", "target": "2", "count": "3"})
        self.assertEqual(chosen, {"action": "exchange", "target": "2", "count": "3"})
        def text(key, value):
            return c.summarize_options(c.TASKS[key], c.normalize_options(key, value))
        self.assertEqual(text("RUN_TIME_ENERGY", {}), "免费普通寻回时光能量 · 不双倍不花点券")
        self.assertEqual(text("RUN_TIME_ENERGY", {"action": "exchange", "target": "auto", "count": "all"}),
                         "优先可补次数最多的项目 · 全部安全次数（每次最多15次） · 只用已有能量不购买")
        self.assertEqual(text("RUN_TIME_ENERGY", chosen), "神兽森林（每次1能量） · 最多补3次 · 只用已有能量不购买")
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        def validated(value):
            config = engine.validate([KEY], {KEY: value})
            return {k: config["TIME_ENERGY_" + k.upper()] for k in ("action", "target", "count")}
        self.assertEqual(validated({}), {"action": "gift", "target": "auto", "count": "all"})
        self.assertEqual(validated({"action": "gift", "target": "bogus", "count": "bogus"}), {"action": "gift", "target": "auto", "count": "all"})
        self.assertEqual(validated(chosen), chosen)
        for bad in ({"action": "double"}, {"action": "exchange", "target": "12"}, {"action": "exchange", "count": "16"},
                    {"action": "exchange", "target": 2}, {"action": "exchange", "count": 3}):
            with self.assertRaises(Exception):
                engine.validate([KEY], {KEY: bad})
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_STOVE", "RUN_CELEBRATION")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.TIME_ENERGY_ADAPTER)
        self.assertEqual((module.TIME_ENERGY_ACTION, module.TIME_ENERGY_TARGET, module.TIME_ENERGY_COUNT), ("gift", "auto", "all"))
        self.assertFalse(module.RUN_STOVE)
        self.assertFalse(module.RUN_CELEBRATION)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.TIME_ENERGY_ADAPTER)
        self.assertEqual((module.TIME_ENERGY_ACTION, module.TIME_ENERGY_TARGET, module.TIME_ENERGY_COUNT), ("gift", "auto", "all"))
        self.assertTrue(module.RUN_STOVE)


if __name__ == "__main__":
    unittest.main()
