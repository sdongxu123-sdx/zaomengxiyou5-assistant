"""v0.60 幻兽灵魂喂养：官表、额度、逐次回包及入账核对的零网络合约。"""
from contextlib import redirect_stdout
import copy
from datetime import datetime, timedelta, timezone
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
import lanyue_fairy_feed_runner as ff

KEY = "RUN_FAIRY_FEED"
WALLET = "connector.roleHandler.getUserInfo"
UPGRADE = ff.UPGRADE_ROUTE
OPEN = datetime(2026, 12, 20, 7, 0, 0)
ACT = datetime(2026, 5, 18, 23, 59, 59)
END = datetime(2026, 12, 21, 23, 59, 59)


class FakeFairyFlow:
    """只模拟已观测的存档投影、官方数值与回包；不联网，不是真号到账证据。"""
    uid = "fairy-feed-fixture"

    def __init__(self):
        self.policy = ff._policy_default()
        self.ticket, self.yuanbao = 88, 77
        self.halted = False
        self.denied = []
        self.calls = []
        self.enter_attempts = 0
        self.fail_enter_on = None
        self.fault = None
        self.effect = None
        self.wallet_reads = 0
        self.wallet_bump_on = None
        self.server_info = {
            "uid": self.uid,
            "spirit": 1_000_000,
            "vip": {"level": 8, "label": "fixture-vip"},
            "everyDaySetting": {"otherCounter": 7},
            "bag": {"fairy": {"fixtureNote": "empty-fairy-bag"}, "item": {"777": {"count": 1}}},
            "p1": {
                "level": 168, "name": "fixture-main", "otherBodyField": "keep",
                "equipments": {"fairy": {
                    "entityId": "fixture-main-fairy", "id": "190040001", "name": "金莲圣子",
                    "level": 45, "exp": 330, "step": 2, "extra": "keep-main"}},
            },
            "p2": {
                "level": 168, "name": "fixture-second", "otherBodyField": "keep",
                "equipments": {"fairy": {
                    "entityId": "fixture-second-fairy", "id": "190040001", "name": "青莲子",
                    "level": 12, "exp": 26, "step": 1, "extra": "keep-second"}},
            },
        }
        self.info = copy.deepcopy(self.server_info)

    def deny(self, message):
        self.halted = True
        self.denied.append(str(message))

    def enter(self, slot):
        self.calls.append(("enter", slot))
        self.enter_attempts += 1
        if self.fail_enter_on == self.enter_attempts:
            raise RuntimeError("fixture refresh failure")
        return copy.deepcopy(self.server_info)

    def writes(self):
        return [(route, params) for route, params in self.calls if route == UPGRADE]

    def wallet_calls(self):
        return [params for route, params in self.calls if route == WALLET]

    def request(self, route, params):
        if route == WALLET:
            self.calls.append((route, copy.deepcopy(params)))
            self.wallet_reads += 1
            if self.wallet_reads == self.wallet_bump_on:
                self.ticket += 1
            return {"code": 200, "user": {"ticket": self.ticket, "yuanbao": self.yuanbao}}
        if route != UPGRADE:
            raise AssertionError("测试拒绝未预期路由：" + str(route))
        self.calls.append((route, copy.deepcopy(params)))
        return self._upgrade(params)

    def _upgrade(self, params):
        mode = self.fault
        if mode == "transport":
            raise ConnectionError("fixture transport")
        if mode == "code":
            return {"code": 500}
        if mode == "error":
            return {"code": 200, "error": "fixture business rejection"}
        if mode == "malformed":
            return []
        if set(params) != {"entityId", "feedId", "index"}:
            raise AssertionError("灵魂喂养参数键错误")
        role = params["index"]
        if role not in (0, 1):
            raise AssertionError("灵魂喂养角色索引错误")
        info = self.server_info
        body = info["p1" if role == 0 else "p2"]
        fairy = body["equipments"]["fairy"]
        if params["feedId"] != fairy["level"] or params["entityId"] != fairy["entityId"]:
            raise AssertionError("喂养身份或当前等级档与存档不一致")
        level0, exp0 = fairy["level"], fairy["exp"]
        total0 = ff._total_exp(self.policy, level0, exp0)
        tier = self.policy["tiers"][level0]
        cost, add = tier["cost"], tier["exp_add"]
        if info["spirit"] < cost:
            return {"code": 200, "error": "fixture insufficient spirit"}
        info["spirit"] -= cost
        key = "feedDayNum_%d" % role
        info["everyDaySetting"][key] = info["everyDaySetting"].get(key, 0) + 1
        fairy["exp"] += add
        while fairy["exp"] >= self.policy["exp_need"][fairy["level"]]:
            fairy["exp"] -= self.policy["exp_need"][fairy["level"]]
            fairy["level"] += 1
        reply = {"code": 200, "consume": [
            {"type": "coin", "subType": "spirit", "count": cost}], "give": [],
            "addExp": add, "critRate": 0, "fairy": copy.deepcopy(fairy)}
        if mode == "no_consume":
            reply.pop("consume")
        elif mode == "empty_consume":
            reply["consume"] = []
        elif mode == "two_consume":
            reply["consume"].append(copy.deepcopy(reply["consume"][0]))
        elif mode == "cost_plus_one":
            reply["consume"][0]["count"] = cost + 1
        elif mode == "cost_bool":
            reply["consume"][0]["count"] = True
        elif mode == "consume_item":
            reply["consume"][0]["type"] = "item"
        elif mode == "consume_yuanbao":
            reply["consume"][0]["subType"] = "yuanbao"
        elif mode == "consume_bad":
            reply["consume"] = "bad"
        elif mode == "give_item":
            reply["give"] = [{"type": "item", "subType": "101035001", "count": 1}]
        elif mode == "give_dict":
            reply["give"] = {"type": "item"}
        elif mode == "no_give":
            reply.pop("give")
        elif mode == "add_zero":
            reply["addExp"] = 0
        elif mode == "add_true":
            reply["addExp"] = True
        elif mode == "missing_fairy":
            reply.pop("fairy")
        elif mode == "fairy_list":
            reply["fairy"] = []
        elif mode == "bad_reply_level":
            reply["fairy"]["level"] = str(reply["fairy"]["level"])
        elif mode == "bad_reply_exp":
            reply["fairy"]["exp"] = -1
        effect = self.effect
        if effect == "spirit_unchanged":
            info["spirit"] += cost
        elif effect == "spirit_wrong":
            info["spirit"] -= 1
        elif effect == "used_unchanged":
            info["everyDaySetting"][key] -= 1
        elif effect == "used_twice":
            info["everyDaySetting"][key] += 1
        elif effect == "other_used_changed":
            other = "feedDayNum_%d" % (1 - role)
            info["everyDaySetting"][other] = info["everyDaySetting"].get(other, 0) + 1
        elif effect == "vip_changed":
            info["vip"]["level"] = 7
        elif effect == "bag_changed":
            info["bag"]["fairy"]["unexpected"] = 1
        elif effect == "other_role_changed":
            other_body = info["p2" if role == 0 else "p1"]
            other_body["equipments"]["fairy"]["exp"] += 1
        elif effect == "target_char_changed":
            body["level"] += 1
        elif effect == "identity_changed":
            fairy["entityId"] += "-changed"
            reply["fairy"] = copy.deepcopy(fairy)
        elif effect == "fairy_removed":
            body["equipments"]["fairy"] = {}
        elif effect == "level_down":
            fairy["level"] = level0 - 1
            fairy["exp"] = exp0
            reply["fairy"] = copy.deepcopy(fairy)
        elif effect == "exp_unchanged":
            fairy["level"], fairy["exp"] = level0, exp0
        elif effect == "exp_not_equal_reply":
            reply["addExp"] = add + 1
        elif effect == "reply_fairy_mismatch":
            reply["fairy"]["exp"] += 1
        elif effect == "reply_level_mismatch":
            reply["fairy"]["level"] += 1
        elif effect == "wallet_early":
            self.ticket += 1
        elif effect == "wallet_late":
            self.wallet_bump_on = self.wallet_reads + 2
        return reply


class FairyFeedPolicyTests(unittest.TestCase):
    def test_catalog_engine_and_policy_are_exact_and_isolate_legacy(self):
        import types
        from lanyue import catalog as c
        from lanyue.engine import REAL_TASK_KEYS, LegacyEngine
        from my_daily_catalog import PURE_TASKS
        from my_daily_policy import configure
        import daily_auto
        self.assertEqual(c.VERSION, "1.0")
        self.assertEqual(len(c.TASKS), 101)
        self.assertEqual(len(c._TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(len(set(REAL_TASK_KEYS)), 77)
        self.assertEqual(REAL_TASK_KEYS[-11], KEY)
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        self.assertEqual(tuple(REAL_TASK_KEYS[-13:-9]), ("RUN_TIME_ENERGY", "RUN_LANDING_NEW", KEY, "RUN_PET_COLLECT"))
        self.assertNotIn("RUN_FUN_FAIRY_FEED", c.TASKS)
        self.assertEqual([r[0] for r in PURE_TASKS if r[0] == KEY], [KEY])
        self.assertEqual(PURE_TASKS[-2][0], KEY)
        self.assertEqual(PURE_TASKS[-1][0], "RUN_PET_COLLECT")
        public = next(t for t in c.public_catalog(allowed_keys=set(c.TASKS))["tasks"] if t["key"] == KEY)
        self.assertEqual(public["label"], "幻兽灵魂喂养 · 当前出战宠升级")
        self.assertEqual(public["group_id"], "daily-dungeons")
        self.assertFalse(public["paid"])
        self.assertFalse(public["original_default"])
        self.assertEqual(len(public["rules"]), 4)
        self.assertIn("未真写验证", public["rules"][-1])
        opts = {o["key"]: o for o in public["options"]}
        self.assertEqual(list(opts), ["scope", "count"])
        self.assertEqual([x["value"] for x in opts["scope"]["choices"]], ["both", "main", "secondary"])
        self.assertEqual([x["value"] for x in opts["count"]["choices"]], ["all", "1", "2", "3", "5"])
        self.assertEqual(c.default_options(KEY), {"scope": "both", "count": "all"})
        def text(value):
            return c.summarize_options(c.TASKS[KEY], c.normalize_options(KEY, value))
        self.assertEqual(text({}), "主副角色都喂养 · 全部可用次数 · 仅用灵魂不花点券")
        self.assertEqual(text({"scope": "main", "count": "1"}), "仅主角色 · 最多1次 · 仅用灵魂不花点券")
        self.assertEqual(text({"scope": "secondary", "count": "5"}), "仅副角色 · 最多5次 · 仅用灵魂不花点券")
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        def validated(value):
            config = engine.validate([KEY], {KEY: value})
            return {k: config["FAIRY_FEED_" + k.upper()] for k in ("scope", "count")}
        self.assertEqual(validated({}), {"scope": "both", "count": "all"})
        chosen = {"scope": "secondary", "count": "3"}
        self.assertEqual(validated(chosen), chosen)
        for bad in ({"scope": "all"}, {"scope": "both", "count": "4.5"}, {"scope": "main", "count": 1},
                    {"scope": None}, {"scope": "secondary", "count": True}):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    engine.validate([KEY], {KEY: bad})
        self.assertFalse(daily_auto.FAIRY_FEED_ADAPTER)
        self.assertEqual((daily_auto.FAIRY_FEED_SCOPE, daily_auto.FAIRY_FEED_COUNT), ("both", "all"))
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_STOVE", "RUN_FAIRY_REWARD")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.FAIRY_FEED_ADAPTER)
        self.assertEqual((module.FAIRY_FEED_SCOPE, module.FAIRY_FEED_COUNT), ("both", "all"))
        self.assertFalse(module.RUN_STOVE)
        self.assertFalse(module.RUN_FAIRY_REWARD)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.FAIRY_FEED_ADAPTER)
        self.assertEqual((module.FAIRY_FEED_SCOPE, module.FAIRY_FEED_COUNT), ("both", "all"))
        self.assertTrue(module.RUN_STOVE)

    def test_official_policy_exact_and_soul_only(self):
        p = ff._policy_default()
        self.assertEqual(len(p["tiers"]), 200)
        self.assertNotIn(99999, p["tiers"])
        self.assertEqual(p["tiers"][45], {"cost": 11300, "exp_add": 10, "daily": 10,
                                          "activity_daily": 20, "activity_id": 1965})
        self.assertEqual(p["tiers"][12]["cost"], 1100)
        self.assertTrue(all(set(row) == {"cost", "exp_add", "daily", "activity_daily", "activity_id"}
                            and row["exp_add"] == 10 and row["daily"] == 10
                            and row["activity_daily"] == 20 and row["activity_id"] == 1965
                            for row in p["tiers"].values()))
        self.assertEqual(len(p["exp_need"]), 200)
        self.assertEqual((p["exp_need"][1], p["exp_need"][12], p["exp_need"][45]), (22, 48, 400))
        self.assertEqual(p["vip_bonus"], {0: 0, 1: 0, 2: 10, 3: 10, 4: 10, 5: 10, 6: 10, 7: 10, 8: 10})
        self.assertEqual((p["activity"]["id"], p["activity"]["start"], p["activity"]["end"]),
                         (1965, ACT, END))
        self.assertEqual(p["activity"]["weekdays"], frozenset(range(7)))
        self.assertIs(ff._checked_policy(p), p)
        self.assertEqual(ff._total_exp(p, 45, 330),
                         sum(p["exp_need"][lv] for lv in range(1, 45)) + 330)

    def test_activity_window_and_weekday_inclusive_boundaries(self):
        p = ff._policy_default()
        for stamp in (ACT, END, OPEN):
            with self.subTest(stamp=stamp):
                self.assertTrue(ff._activity_open(p, stamp))
        for stamp in (ACT - timedelta(seconds=1), END + timedelta(seconds=1)):
            with self.subTest(stamp=stamp):
                self.assertFalse(ff._activity_open(p, stamp))
        custom = copy.deepcopy(p)
        custom["activity"]["weekdays"] = frozenset({0})
        self.assertTrue(ff._activity_open(custom, datetime(2026, 12, 20, 7, 0)))  # Sunday
        self.assertFalse(ff._activity_open(custom, datetime(2026, 12, 21, 0, 0)))  # Monday, before end
        self.assertIsInstance(ff._beijing_now(), datetime)
        self.assertIsNone(ff._beijing_now().tzinfo)

    def test_mutated_policy_rejected(self):
        p = ff._policy_default()
        cases = []
        for value in (None, [], {}, {"tiers": {}, "exp_need": {}, "vip_bonus": {}, "activity": {}},
                      {**p, "extra": 1}):
            cases.append(value)
        for path, value in (("cost", 0), ("exp_add", True), ("daily", 0), ("activity_daily", -1), ("activity_id", 1966)):
            bad = copy.deepcopy(p)
            bad["tiers"][1][path] = value
            cases.append(bad)
        for path, value in (("exp", 0), ("exp", True)):
            bad = copy.deepcopy(p)
            bad["tiers"][1][path] = value
            cases.append(bad)
        bad = copy.deepcopy(p); bad["tiers"].pop(200); cases.append(bad)
        bad = copy.deepcopy(p); bad["tiers"][99999] = copy.deepcopy(bad["tiers"][1]); cases.append(bad)
        bad = copy.deepcopy(p); bad["exp_need"][1] = 0; cases.append(bad)
        bad = copy.deepcopy(p); bad["exp_need"].pop(1); cases.append(bad)
        bad = copy.deepcopy(p); bad["vip_bonus"][8] = -1; cases.append(bad)
        bad = copy.deepcopy(p); bad["vip_bonus"][8] = True; cases.append(bad)
        bad = copy.deepcopy(p); bad["vip_bonus"].pop(8); cases.append(bad)
        bad = copy.deepcopy(p); bad["activity"]["start"] = "bad"; cases.append(bad)
        bad = copy.deepcopy(p); bad["activity"]["weekdays"] = frozenset(); cases.append(bad)
        bad = copy.deepcopy(p); bad["activity"]["weekdays"] = frozenset({7}); cases.append(bad)
        bad = copy.deepcopy(p); bad["activity"]["weekdays"] = {0}; cases.append(bad)
        bad = copy.deepcopy(p); bad["activity"]["id"] = 1966; cases.append(bad)
        for bad in cases:
            with self.subTest(bad=str(bad)[:100]):
                with self.assertRaises(ValueError):
                    ff._checked_policy(bad)

    def test_bad_arguments_rejected_before_refresh(self):
        bad_calls = [(True, "both", "all"), (8, "both", "all"), (0, "all", "all"),
                     (0, "both", "0"), (0, "both", 1), (0, "main", None), (0, None, "all")]
        for slot, scope, count in bad_calls:
            with self.subTest(slot=slot, scope=scope, count=count):
                flow = FakeFairyFlow()
                with self.assertRaises(ValueError):
                    ff.run_fairy_feed(flow, flow.info, slot, scope, count, now=OPEN)
                self.assertEqual(flow.calls, [])
        flow = FakeFairyFlow()
        with self.assertRaises(ValueError):
            ff.run_fairy_feed(flow, flow.info, 0, now=datetime(2026, 12, 20, 7, 0, tzinfo=timezone.utc))
        self.assertEqual(flow.calls, [])
        with self.assertRaises(ValueError):
            ff.run_fairy_feed(flow, [], 0, now=OPEN)
        self.assertEqual(flow.calls, [])

    def test_mutated_feed_and_exp_tables_cannot_become_policy(self):
        names = ("FairyFeed.json", "FairyExp.json", "VIP.json", "Activity.json")
        tables = list(ff.taskbook._tables(*names))
        for table_index, mutate in (
            (0, lambda t: t["1"].__setitem__("consume_type", "item")),
            (0, lambda t: t["1"].__setitem__("id", True)),
            (0, lambda t: t.pop("200")),
            (0, lambda t: t.pop("99999")),
            (1, lambda t: t["1"].__setitem__("fairyExp", 0)),
            (1, lambda t: t.pop("200")),
            (2, lambda t: t["8"].__setitem__("freeFairyFeedNum", -1)),
            (2, lambda t: t.pop("8")),
            (3, lambda t: t["1965"].__setitem__("underTime", "invalid")),
            (3, lambda t: t["1965"].__setitem__("weekDay", "8")),
        ):
            copied = copy.deepcopy(tables)
            mutate(copied[table_index])
            with self.subTest(table_index=table_index):
                with self.assertRaises(ValueError):
                    ff._policy(*copied)


class FairyFeedBehaviorTests(unittest.TestCase):
    fixed_now = staticmethod(lambda: OPEN)

    def run_fake(self, flow, scope="both", count="all", now=OPEN):
        sleeps, out = [], io.StringIO()
        with patch.object(teacher_trial, "enter", lambda caller, slot: caller.enter(slot)), patch.object(ff, "_beijing_now", return_value=now), redirect_stdout(out):
            result = ff.run_fairy_feed(flow, flow.info, 0, scope, count, sleep=sleeps.append, now=now)
        return result, sleeps, out.getvalue()

    def assert_stopped(self, flow, *, writes=1):
        with patch.object(teacher_trial, "enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                ff.run_fairy_feed(flow, flow.info, 0, "main", "all", sleep=lambda _: None, now=OPEN)
        self.assertTrue(flow.halted)
        self.assertTrue(flow.denied)
        self.assertEqual(len(flow.writes()), writes)
        self.assertEqual(len(flow.calls) - len(flow.wallet_calls()) - flow.enter_attempts, writes)

    def test_both_count_one_feeds_each_role_once_and_checks_net_gain(self):
        flow = FakeFairyFlow()
        result, sleeps, out = self.run_fake(flow, "both", "1")
        self.assertEqual(result["status"], "fed")
        self.assertTrue(result["writer_called"])
        self.assertEqual(result["attempted"], 2)
        self.assertEqual(result["gains"], {"spirit_spent": 12400, "fairy_exp": 20})
        self.assertTrue(result["activity_open"])
        self.assertEqual([p["index"] for route, p in flow.writes()], [0, 1])
        self.assertEqual([(p["feedId"], p["entityId"]) for route, p in flow.writes()], [
            (45, "fixture-main-fairy"), (12, "fixture-second-fairy")])
        self.assertTrue(all(set(p) == {"entityId", "feedId", "index"} for route, p in flow.writes()))
        self.assertEqual(flow.server_info["spirit"], 987600)
        self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_0"], 1)
        self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_1"], 1)
        self.assertEqual(flow.server_info["p1"]["equipments"]["fairy"]["exp"], 340)
        self.assertEqual(flow.server_info["p2"]["equipments"]["fairy"]["exp"], 36)
        self.assertEqual(len(flow.wallet_calls()), 6)
        self.assertTrue(all(p == {} for p in flow.wallet_calls()))
        self.assertEqual(sleeps, [1.2, 1.2])
        self.assertEqual([x["stop"] for x in result["roles"]], ["count_limit", "count_limit"])
        self.assertEqual([x["level_to"] for x in result["roles"]], [45, 12])
        self.assertIn("金莲圣子", out)
        self.assertIn("青莲子", out)
        self.assertEqual(flow.enter_attempts, 3)

    def test_scope_main_or_secondary_only_touches_selected_role(self):
        for scope, role, level, cost, name in (("main", 0, 45, 11300, "金莲圣子"),
                                                ("secondary", 1, 12, 1100, "青莲子")):
            with self.subTest(scope=scope):
                flow = FakeFairyFlow()
                result, sleeps, out = self.run_fake(flow, scope, "1")
                self.assertEqual(result["status"], "fed")
                self.assertEqual(result["attempted"], 1)
                writes = flow.writes()
                self.assertEqual(len(writes), 1)
                self.assertEqual(writes[0][1]["index"], role)
                self.assertEqual(writes[0][1]["feedId"], level)
                self.assertEqual(len(flow.calls), 1 + 1 + 3 + 1)
                self.assertEqual(result["gains"], {"spirit_spent": cost, "fairy_exp": 10})
                self.assertEqual(result["roles"][0]["role"], "主角色" if role == 0 else "副角色")
                self.assertEqual(result["roles"][0]["stop"], "count_limit")
                self.assertEqual(result["roles"][0]["fairy"], name)
                self.assertEqual(len(result["roles"]), 1)
                self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_%d" % role], 1)
                self.assertNotIn("feedDayNum_%d" % (1 - role), flow.server_info["everyDaySetting"])
                self.assertEqual(len(flow.wallet_calls()), 3)
                self.assertEqual(sleeps, [1.2])
                self.assertIn(name, out)

    def test_no_safe_target_cases_zero_write_and_no_wallet(self):
        cases = []
        flow = FakeFairyFlow(); flow.server_info["p1"]["equipments"]["fairy"] = {}
        cases.append(("no_fairy", flow, "main", "no_fairy"))
        flow = FakeFairyFlow(); flow.server_info["p1"]["level"] = 45
        cases.append(("level_cap", flow, "main", "level_cap"))
        flow = FakeFairyFlow(); flow.server_info["everyDaySetting"]["feedDayNum_0"] = 30
        cases.append(("daily_quota", flow, "main", "daily_quota"))
        flow = FakeFairyFlow(); flow.server_info["spirit"] = 11299
        cases.append(("insufficient_spirit", flow, "main", "insufficient_spirit"))
        flow = FakeFairyFlow(); flow.server_info["p2"] = None
        cases.append(("role_unavailable", flow, "secondary", "role_unavailable"))
        for label, flow, scope, reason in cases:
            with self.subTest(label=label):
                result, sleeps, out = self.run_fake(flow, scope, "all")
                self.assertEqual(result["status"], "not_executed")
                self.assertFalse(result["writer_called"])
                self.assertEqual(result["attempted"], 0)
                self.assertEqual(result["gains"], {"spirit_spent": 0, "fairy_exp": 0})
                self.assertEqual(result["roles"][0]["stop"], reason)
                self.assertEqual(result["roles"][0]["feeds"], 0)
                self.assertEqual(flow.writes(), [])
                self.assertEqual(flow.wallet_calls(), [])
                self.assertEqual(sleeps, [])
                self.assertEqual(flow.info, flow.server_info)
                self.assertIn("未写入", out)
                self.assertIn({"role_unavailable": "角色未解锁或不存在", "no_fairy": "未设置出战幻兽",
                               "level_cap": "已达角色等级上限", "daily_quota": "今日灵魂喂养次数已用完",
                               "insufficient_spirit": "灵魂不足"}[reason], out)

    def test_activity_quota_uses_daily_or_activity_plus_vip(self):
        closed = datetime(2026, 5, 18, 23, 0, 0)
        flow = FakeFairyFlow()
        flow.server_info["everyDaySetting"]["feedDayNum_1"] = 20
        self.assertEqual(flow.policy["tiers"][12]["daily"], 10)
        self.assertEqual(flow.policy["vip_bonus"][8], 10)
        result, _, _ = self.run_fake(flow, "secondary", "all", now=closed)
        self.assertFalse(result["activity_open"])
        self.assertEqual(result["roles"][0]["stop"], "daily_quota")
        self.assertEqual(flow.writes(), [])
        result, _, _ = self.run_fake(flow, "secondary", "1", now=OPEN)
        self.assertTrue(result["activity_open"])
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_1"], 21)
        result, _, _ = self.run_fake(flow, "secondary", "all", now=OPEN)
        self.assertEqual(result["status"], "fed")
        self.assertEqual(result["attempted"], 9)
        self.assertEqual(result["roles"][0]["stop"], "daily_quota")
        self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_1"], 30)
        result, _, _ = self.run_fake(flow, "secondary", "all", now=OPEN)
        self.assertEqual(result["status"], "not_executed")
        self.assertEqual(result["roles"][0]["stop"], "daily_quota")
        self.assertEqual(len(flow.writes()), 10)

    def test_cross_level_actual_total_exp_gain_and_next_feed_uses_new_level(self):
        flow = FakeFairyFlow()
        flow.server_info["p2"]["equipments"]["fairy"]["exp"] = 44
        result, _, _ = self.run_fake(flow, "secondary", "all")
        self.assertEqual(result["status"], "fed")
        self.assertEqual(result["roles"][0]["level_from"], 12)
        self.assertEqual(result["roles"][0]["level_to"], 17)
        self.assertEqual(result["attempted"], 30)
        writes = [p for _, p in flow.writes()]
        self.assertEqual(writes[0]["feedId"], 12)
        self.assertEqual(writes[1]["feedId"], 13)
        self.assertEqual(writes[-1]["feedId"], 17)
        self.assertEqual(writes[0]["index"], 1)
        counts = {12: 1, 13: 5, 14: 6, 15: 6, 16: 6, 17: 6}
        self.assertEqual(sum(counts.values()), 30)
        self.assertEqual(result["gains"]["fairy_exp"], 300)
        self.assertEqual(result["gains"]["spirit_spent"], sum(
            flow.policy["tiers"][lv]["cost"] * count for lv, count in counts.items()))
        self.assertEqual(result["gains"]["spirit_spent"], 41900)
        self.assertEqual(flow.server_info["everyDaySetting"]["feedDayNum_1"], 30)
        self.assertEqual(result["roles"][0]["feeds"], 30)
        self.assertEqual(result["roles"][0]["stop"], "daily_quota")
        final = flow.server_info["p2"]["equipments"]["fairy"]
        self.assertEqual((final["level"], final["exp"]), (17, 64))
        self.assertEqual(sum(p["feedId"] for _, p in flow.writes()), sum(
            lv * count for lv, count in counts.items()))
        self.assertEqual(len(flow.wallet_calls()), 90)

    def test_count_three_stops_exactly_and_keeps_role_two_untouched(self):
        flow = FakeFairyFlow()
        result, sleeps, _ = self.run_fake(flow, "both", "3")
        self.assertEqual(result["attempted"], 6)
        self.assertEqual([p["index"] for _, p in flow.writes()], [0, 0, 0, 1, 1, 1])
        self.assertEqual([x["feeds"] for x in result["roles"]], [3, 3])
        self.assertEqual([x["stop"] for x in result["roles"]], ["count_limit", "count_limit"])
        self.assertEqual(result["roles"][0]["spirit_spent"], 3 * 11300)
        self.assertEqual(result["roles"][0]["exp_gain"], 30)
        self.assertEqual(sleeps, [1.2] * 6)

    def test_bad_wire_or_reply_stops_after_single_write(self):
        modes = ("transport", "code", "error", "malformed", "no_consume", "empty_consume",
                 "two_consume", "cost_plus_one", "cost_bool", "consume_item", "consume_yuanbao",
                 "consume_bad", "give_item", "give_dict", "add_zero", "add_true",
                 "missing_fairy", "fairy_list", "bad_reply_level", "bad_reply_exp")
        for mode in modes:
            with self.subTest(mode=mode):
                flow = FakeFairyFlow()
                flow.fault = mode
                self.assert_stopped(flow)

    def test_missing_give_is_allowed_when_other_exact_fields_hold(self):
        flow = FakeFairyFlow()
        flow.fault = "no_give"
        result, _, _ = self.run_fake(flow, "main", "1")
        self.assertEqual(result["status"], "fed")
        self.assertEqual(result["attempted"], 1)

    def test_wallet_change_detected_immediately_or_after_refresh(self):
        for effect, refreshes in (("wallet_early", 1), ("wallet_late", 2)):
            with self.subTest(effect=effect):
                flow = FakeFairyFlow()
                flow.effect = effect
                self.assert_stopped(flow)
                self.assertEqual(flow.enter_attempts, refreshes)
                self.assertTrue(any("点券或元宝" in message for message in flow.denied))

    def test_every_postwrite_mismatch_stops_without_second_write(self):
        effects = ("spirit_unchanged", "spirit_wrong", "used_unchanged", "used_twice",
                   "other_used_changed", "vip_changed", "bag_changed", "other_role_changed",
                   "target_char_changed", "identity_changed", "fairy_removed", "level_down",
                   "exp_unchanged", "exp_not_equal_reply", "reply_fairy_mismatch", "reply_level_mismatch")
        for effect in effects:
            with self.subTest(effect=effect):
                flow = FakeFairyFlow()
                flow.effect = effect
                self.assert_stopped(flow)
                self.assertEqual(flow.enter_attempts, 2)
                self.assertEqual(len(flow.wallet_calls()), 2)

    def test_refresh_failure_before_or_after_write_stops_no_retry(self):
        flow = FakeFairyFlow()
        flow.fail_enter_on = 1
        self.assert_stopped(flow, writes=0)
        self.assertEqual(flow.enter_attempts, 1)
        self.assertEqual(flow.wallet_calls(), [])
        flow = FakeFairyFlow()
        flow.fail_enter_on = 2
        self.assert_stopped(flow)
        self.assertEqual(flow.enter_attempts, 2)
        self.assertEqual(len(flow.wallet_calls()), 2)

    def test_invalid_existing_counters_or_storage_refuses_before_any_write(self):
        variants = ("spirit_bool", "spirit_negative", "missing_vip", "bad_vip_level", "missing_eds",
                    "used_negative", "used_true", "missing_bag", "bad_fairy_bag", "missing_p1",
                    "bad_char_level", "missing_equipments", "bad_node", "missing_entity", "missing_name",
                    "bad_level_low", "bad_level_high", "negative_exp", "exp_at_threshold")
        for variant in variants:
            with self.subTest(variant=variant):
                flow = FakeFairyFlow()
                info, f = flow.server_info, flow.server_info["p1"]["equipments"]["fairy"]
                if variant == "spirit_bool": info["spirit"] = True
                elif variant == "spirit_negative": info["spirit"] = -1
                elif variant == "missing_vip": info.pop("vip")
                elif variant == "bad_vip_level": info["vip"]["level"] = 9
                elif variant == "missing_eds": info.pop("everyDaySetting")
                elif variant == "used_negative": info["everyDaySetting"]["feedDayNum_0"] = -1
                elif variant == "used_true": info["everyDaySetting"]["feedDayNum_0"] = True
                elif variant == "missing_bag": info.pop("bag")
                elif variant == "bad_fairy_bag": info["bag"]["fairy"] = "bad"
                elif variant == "missing_p1": info.pop("p1")
                elif variant == "bad_char_level": info["p1"]["level"] = 0
                elif variant == "missing_equipments": info["p1"].pop("equipments")
                elif variant == "bad_node": info["p1"]["equipments"]["fairy"] = "bad"
                elif variant == "missing_entity": f.pop("entityId")
                elif variant == "missing_name": f.pop("name")
                elif variant == "bad_level_low": f["level"] = 0
                elif variant == "bad_level_high": f["level"] = 201
                elif variant == "negative_exp": f["exp"] = -1
                elif variant == "exp_at_threshold": f["exp"] = flow.policy["exp_need"][45]
                self.assert_stopped(flow, writes=0)
                self.assertEqual(flow.enter_attempts, 1)
                self.assertEqual(flow.wallet_calls(), [])


if __name__ == "__main__":
    unittest.main()
