"""v0.61 灵宠采集：官方材料策略、免费到期领取、逐档回包与入包核对的零网络合约。"""
from collections import Counter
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
import lanyue_pet_collect_runner as pc

KEY = "RUN_PET_COLLECT"
WALLET = "connector.roleHandler.getUserInfo"
ROUTE = pc.ROUTE


class FakeCollectFlow:
    """零网络夹具：模拟三档采集、钱包、普通/消耗背包及回包异常，不代表真号已验收。"""
    uid = "pet-collect-fixture"

    def __init__(self):
        self.policy = pc._policy_default()
        self.ticket, self.yuanbao = 88, 77
        self.halted = False
        self.denied = []
        self.calls = []
        self.enter_attempts = 0
        self.fail_enter_on = None
        self.fault = None
        self.fault_on = None
        self.effect = None
        self.wallet_reads = 0
        self.wallet_bump_on = None
        self.server_info = {
            "uid": self.uid,
            "serverTime": 20000,
            "keepNote": "untouched",
            "collectData": {
                "0": {"collectId": 101002003, "outputCount": 12, "gear": 0,
                      "petEntityId": "fixture-pet-a", "reward": 0, "createTime": 2000,
                      "finishTime": 5000, "pet": {"id": 170521201, "level": 165},
                      "extra": "keep-a"},
                "1": {"collectId": 101003015, "outputCount": 12, "gear": 1,
                      "petEntityId": "fixture-pet-b", "reward": 0, "createTime": 3000,
                      "finishTime": 7000, "pet": {"id": 170521202, "level": 106},
                      "extra": "keep-b"},
                "2": {"collectId": 101002002, "outputCount": 12, "gear": 2,
                      "petEntityId": "fixture-pet-c", "reward": 0, "createTime": 4000,
                      "finishTime": 9000, "pet": {"id": 170521203, "level": 104},
                      "extra": "keep-c"},
            },
            "bag": {
                "itemBagMax": 6, "consumablesBagMax": 10,
                "item": {
                    "101002003": {"id": 101002003, "isConsume": 0, "count": 153},
                    "101002002": {"id": 101002002, "isConsume": 0, "count": 57},
                    "999997": {"id": 999997, "isConsume": 0, "count": 2},
                    "999996": {"id": 999996, "isConsume": 1, "count": 4},
                },
                "rune": {"777": 1},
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
        return [(route, params) for route, params in self.calls if route == ROUTE]

    def wallet_calls(self):
        return [params for route, params in self.calls if route == WALLET]

    def request(self, route, params):
        if route == WALLET:
            self.calls.append((route, copy.deepcopy(params)))
            self.wallet_reads += 1
            if self.wallet_reads == self.wallet_bump_on:
                self.ticket += 1
            return {"code": 200, "user": {"ticket": self.ticket, "yuanbao": self.yuanbao}}
        if route != ROUTE:
            raise AssertionError("测试拒绝未预期路由：" + str(route))
        self.calls.append((route, copy.deepcopy(params)))
        return self._write(params)

    def _write(self, params):
        mode = self.fault if self.fault_on in (None, len(self.writes())) else None
        if mode == "transport":
            raise ConnectionError("fixture transport")
        if set(params) != {"pos", "double", "must"} or type(params["pos"]) is not int:
            raise AssertionError("采集领取参数异常")
        if params["double"] != 0 or params["must"] != 0:
            raise AssertionError("测试禁止双倍或付费立即完成")
        pos = str(params["pos"])
        info = self.server_info
        record = info["collectData"].get(pos)
        if not isinstance(record, dict) or record["reward"] != 0:
            return {"code": 200, "error": "fixture slot unavailable"}
        cid, qty = record["collectId"], record["outputCount"]
        reply = {"code": 200, "consume": [], "give": [
            {"type": "item", "subType": str(cid), "count": qty}]}
        if mode == "code":
            return {"code": 500}
        if mode == "error":
            return {"code": 200, "error": "fixture business rejection"}
        if mode == "malformed":
            return []
        if mode == "no_consume":
            reply.pop("consume")
        elif mode == "empty_consume":
            pass
        elif mode == "positive_consume":
            reply["consume"] = [{"type": "coin", "subType": "ticket", "count": 1}]
        elif mode == "consume_missing_count":
            reply["consume"] = [{"type": "coin", "subType": "ticket"}]
        elif mode == "consume_string":
            reply["consume"] = "bad"
        elif mode == "give_missing":
            reply.pop("give")
        elif mode == "give_none":
            reply["give"] = None
        elif mode == "give_split":
            reply["give"] = [{"type": "item", "subType": str(cid), "count": qty - 1},
                             {"type": "item", "subType": str(cid), "count": 1}]
        elif mode == "bad_give_empty":
            reply["give"] = []
        elif mode == "bad_give_dict":
            reply["give"] = {"type": "item"}
        elif mode == "wrong_item":
            reply["give"][0]["subType"] = "101018001"
        elif mode == "wrong_count":
            reply["give"][0]["count"] = qty - 1
        elif mode == "wrong_count_bool":
            reply["give"][0]["count"] = True
        elif mode == "wrong_count_str":
            reply["give"][0]["count"] = str(qty)
        elif mode == "give_extra":
            reply["give"].append({"type": "item", "subType": "101018001", "count": 1})
        elif mode == "give_coin":
            reply["give"][0]["type"] = "coin"
        elif mode == "subtype_nondigit":
            reply["give"][0]["subType"] = "bad"
        elif mode == "count_zero":
            reply["give"][0]["count"] = 0

        # 正常到账投影：目标 reward 变正，目标材料恰增加该档产量。
        record["reward"] = 1
        pid = str(cid)
        bag = info["bag"]["item"]
        was_existing = pid in bag
        if was_existing:
            bag[pid]["count"] += qty
        else:
            bag[pid] = {"id": cid, "isConsume": 0, "count": qty}
        effect = self.effect
        if effect == "rewards_same":
            record["reward"] = 0
        elif effect == "rewards_negative":
            record["reward"] = -1
        elif effect == "rewards_bool":
            record["reward"] = True
        elif effect == "reward_missing":
            record.pop("reward")
        elif effect == "target_extra":
            record["extra"] = "changed"
        elif effect == "target_output":
            record["outputCount"] += 1
        elif effect == "other_slot_changed":
            other = next(x for x in pc.SLOTS if x != pos)
            info["collectData"][other]["reward"] = 5
        elif effect == "bag_short":
            bag[pid]["count"] -= 1
        elif effect == "bag_over":
            bag[pid]["count"] += 1
        elif effect == "bag_missing":
            if was_existing:
                bag[pid]["count"] -= qty
            else:
                bag.pop(pid)
        elif effect == "bag_wrong":
            if was_existing:
                bag[pid]["count"] -= qty
            else:
                bag.pop(pid)
            bag["101018001"] = {"id": 101018001, "isConsume": 0, "count": qty}
        elif effect == "bag_extra":
            bag["999997"]["count"] += 1
        elif effect == "bag_loss_other":
            bag["999997"]["count"] -= 1
            bag[pid]["count"] += 1
        elif effect == "rune_changed":
            info["bag"]["rune"]["777"] += 1
        elif effect == "bag_wrong_class":
            bag[pid]["isConsume"] = 1
        return reply


class PetCollectPolicyTests(unittest.TestCase):
    def test_catalog_engine_and_policy_are_exact_and_register_new_only(self):
        import types
        from lanyue import catalog as c
        from lanyue.engine import REAL_TASK_KEYS, LegacyEngine
        from my_daily_catalog import PURE_TASKS
        from my_daily_policy import configure
        import daily_auto
        self.assertEqual(c.VERSION, "1.0")
        self.assertEqual(len(c.TASKS), 102)
        self.assertEqual(len(c._TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(len(set(REAL_TASK_KEYS)), 78)
        self.assertEqual(REAL_TASK_KEYS[-10], KEY)
        self.assertEqual(tuple(REAL_TASK_KEYS[-15:-9]), (
            "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY",
            "RUN_LANDING_NEW", "RUN_FAIRY_FEED", KEY))
        self.assertNotIn("RUN_FUN_FAIRY_FEED", c.TASKS)
        self.assertEqual([r[0] for r in PURE_TASKS if r[0] == KEY], [KEY])
        self.assertEqual(PURE_TASKS[-1][0], KEY)
        public = next(t for t in c.public_catalog(allowed_keys=set(c.TASKS))["tasks"] if t["key"] == KEY)
        self.assertEqual(public["label"], "灵宠采集 · 到期材料免费领取")
        self.assertEqual(public["group_id"], "daily-dungeons")
        self.assertFalse(public["paid"])
        self.assertFalse(public["original_default"])
        self.assertEqual(len(public["rules"]), 4)
        self.assertIn("未真写验证", public["rules"][-1])
        opts = {o["key"]: o for o in public["options"]}
        self.assertEqual(list(opts), ["mode", "position"])
        self.assertEqual([x["value"] for x in opts["mode"]["choices"]], ["claim", "renew"])
        self.assertEqual([x["value"] for x in opts["position"]["choices"]], ["all", "1", "2", "3"])
        self.assertEqual(c.default_options(KEY), {"mode":"claim", "position": "all"})
        self.assertEqual(c.normalize_options(KEY, {"position":"2"}), {"mode":"claim", "position":"2"})

        def text(value):
            return c.summarize_options(c.TASKS[KEY], c.normalize_options(KEY, value))
        self.assertEqual(text({}), "全部到期档位 · 免费领取不双倍不重派")
        self.assertEqual(text({"position": "1"}), "仅档位1 · 免费领取不双倍不重派")
        self.assertEqual(text({"position": "3"}), "仅档位3 · 免费领取不双倍不重派")
        self.assertEqual(text({"mode":"renew", "position":"3"}), "仅档位3 · 领取后继续采集")
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        self.assertEqual(engine.validate([KEY], {})["PET_COLLECT_POSITION"], "all")
        self.assertEqual(engine.validate([KEY], {})["PET_COLLECT_MODE"], "claim")
        self.assertEqual(engine.validate([KEY], {KEY: {"mode":"renew"}})["PET_COLLECT_MODE"], "renew")
        for invalid in (True, None, "paid", "automatic"):
            with self.assertRaises(Exception):
                engine.validate([KEY], {KEY:{"mode":invalid}})
        for position in ("all", "1", "2", "3"):
            self.assertEqual(engine.validate([KEY], {KEY: {"position": position}})["PET_COLLECT_POSITION"], position)
        for bad in ({"position": "0"}, {"position": "4"}, {"position": 1}, {"position": None},
                    {"position": True}, {"position": "all "}):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    engine.validate([KEY], {KEY: bad})
        self.assertFalse(daily_auto.PET_COLLECT_ADAPTER)
        self.assertEqual(daily_auto.PET_COLLECT_POSITION, "all")
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_STOVE", "RUN_FAIRY_REWARD")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.PET_COLLECT_ADAPTER)
        self.assertEqual(module.PET_COLLECT_POSITION, "all")
        self.assertFalse(module.RUN_STOVE)
        self.assertFalse(module.RUN_FAIRY_REWARD)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.PET_COLLECT_ADAPTER)
        self.assertEqual(module.PET_COLLECT_POSITION, "all")
        self.assertTrue(module.RUN_STOVE)

    @patch("game_version.latest_config_folder", return_value=ROOT / "tests/fixtures/historical_config/cg_config_out_cg1_20261214_1")
    def test_official_policy_exact_82_normal_materials_with_name_aliases(self, _tables):
        p = pc._policy_default()
        self.assertEqual(len(p["rows"]), 82)
        self.assertEqual(p["rows"][101002003], {"id": 101002003, "name": "仙浆藤",
                                                 "item_class": 0, "hours": (3, 6, 12)})
        self.assertEqual(p["rows"][101002002]["name"], "乌竹根")
        self.assertEqual(p["rows"][101003015]["name"], "辟邪晶")
        self.assertTrue(all(set(row) == {"id", "name", "item_class", "hours"}
                            and row["item_class"] == 0 and row["hours"] == (3, 6, 12)
                            for row in p["rows"].values()))
        collect, prop = pc.taskbook._tables("Collect.json", "Prop.json")
        self.assertEqual(len(collect), 82)
        self.assertEqual(collect["101003015"]["name"], "辟邪晶")
        self.assertNotEqual(prop["101003015"]["name"], "辟邪晶")
        checked = pc._checked_policy(p)
        self.assertEqual(checked, p)
        self.assertIsNot(checked, p)
        self.assertIsNot(checked["rows"][101002003], p["rows"][101002003])

    def test_mutated_policy_rejected(self):
        p = pc._policy_default()
        cases = [None, [], {}, {"rows": {}}]
        for path, value in (("id", 0), ("id", True), ("name", ""), ("name", 7),
                            ("item_class", 1), ("item_class", True),
                            ("hours", (3, 6)), ("hours", [3, 6, 12]), ("extra", 1)):
            bad = copy.deepcopy(p)
            bad["rows"][101002003][path] = value
            cases.append(bad)
        for bad in cases:
            with self.subTest(bad=str(bad)[:100]):
                with self.assertRaises(RuntimeError):
                    pc._checked_policy(bad)

    def test_mutated_official_tables_cannot_become_policy(self):
        collect, prop = pc.taskbook._tables("Collect.json", "Prop.json")
        cases = []
        for table_index, mutate in (
            (0, lambda t: t["101002003"].__setitem__("collectGear", "1;2;3")),
            (0, lambda t: t["101002003"].__setitem__("id", True)),
            (0, lambda t: t["101002003"].pop("name")),
            (0, lambda t: t.pop("101002003")),
            (0, lambda t: t.__setitem__("extra", copy.deepcopy(t["101002003"]))),
            (1, lambda t: t.pop("101002003")),
            (1, lambda t: t["101002003"].__setitem__("isConsume", 1)),
            (1, lambda t: t["101002003"].__setitem__("isConsume", True)),
            (1, lambda t: t["101002003"].__setitem__("type", "coin")),
            (1, lambda t: t["101002003"].__setitem__("name", "")),
        ):
            copied = [copy.deepcopy(collect), copy.deepcopy(prop)]
            mutate(copied[table_index])
            cases.append((table_index, copied))
        for table_index, tables in cases:
            with self.subTest(table_index=table_index):
                with self.assertRaises(RuntimeError):
                    pc._policy(*tables)


class PetCollectBehaviorTests(unittest.TestCase):
    def run_fake(self, flow, position="all"):
        sleeps, out = [], io.StringIO()
        with patch.object(teacher_trial, "enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(out):
            result = pc.run_pet_collect(flow, flow.info, 0, position, sleep=sleeps.append)
        return result, sleeps, out.getvalue()

    def assert_stopped(self, flow, position="all", *, writes=1):
        with patch.object(teacher_trial, "enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                pc.run_pet_collect(flow, flow.info, 0, position, sleep=lambda _: None)
        self.assertTrue(flow.halted)
        self.assertTrue(flow.denied)
        self.assertEqual(len(flow.writes()), writes)
        self.assertEqual(len(flow.calls) - len(flow.wallet_calls()) - flow.enter_attempts, writes)

    def test_all_three_claim_in_order_and_reconcile_existing_and_new_stacks(self):
        flow = FakeCollectFlow()
        result, sleeps, out = self.run_fake(flow)
        self.assertEqual(result, {
            "status": "claimed", "claimed_slots": ("0", "1", "2"),
            "gains": {"101002003": 12, "101003015": 12, "101002002": 12},
            "kept_for_space": (), "skipped": {"already_claimed": 0, "running": 0, "idle": 0},
            "position": "all", "paid_double_requests": 0, "restart_requests": 0})
        self.assertEqual([p for _, p in flow.writes()],
                         [{"pos": 0, "double": 0, "must": 0},
                          {"pos": 1, "double": 0, "must": 0},
                          {"pos": 2, "double": 0, "must": 0}])
        self.assertEqual(flow.enter_attempts, 4)
        self.assertEqual(len(flow.wallet_calls()), 9)
        self.assertEqual(sleeps, [1.2, 1.2, 1.2])
        records = flow.server_info["collectData"]
        self.assertTrue(all(records[pos]["reward"] > 0 for pos in pc.SLOTS))
        for pos in pc.SLOTS:
            self.assertEqual(flow.info["collectData"][pos]["extra"], records[pos]["extra"])
        items = flow.server_info["bag"]["item"]
        self.assertEqual(items["101002003"]["count"], 165)
        self.assertEqual(items["101002002"]["count"], 69)
        self.assertEqual(items["101003015"], {"id": 101003015, "isConsume": 0, "count": 12})
        self.assertEqual(items["999997"]["count"], 2)
        self.assertEqual(items["999996"]["count"], 4)
        self.assertEqual(flow.server_info["bag"]["rune"], {"777": 1})
        self.assertEqual((flow.ticket, flow.yuanbao), (88, 77))
        self.assertIn("已免费领取档位1：仙浆藤 ×12", out)
        self.assertIn("已免费领取档位2：辟邪晶 ×12", out)
        self.assertIn("已免费领取档位3：乌竹根 ×12", out)

    def test_single_position_claims_only_selected_slot(self):
        for position, pos, cid, old in (("1", "0", "101002003", 153), ("3", "2", "101002002", 57)):
            with self.subTest(position=position):
                flow = FakeCollectFlow()
                before = copy.deepcopy(flow.server_info)
                result, sleeps, _ = self.run_fake(flow, position)
                self.assertEqual(result["status"], "claimed")
                self.assertEqual(result["claimed_slots"], (pos,))
                self.assertEqual(result["gains"], {cid: 12})
                self.assertEqual(result["position"], position)
                self.assertEqual([p for _, p in flow.writes()], [{"pos": int(pos), "double": 0, "must": 0}])
                self.assertEqual(sleeps, [1.2])
                self.assertEqual(flow.server_info["bag"]["item"][cid]["count"], old + 12)
                for other in pc.SLOTS:
                    if other != pos:
                        self.assertEqual(flow.server_info["collectData"][other], before["collectData"][other])
                        other_cid = str(before["collectData"][other]["collectId"])
                        self.assertEqual(flow.server_info["bag"]["item"].get(other_cid),
                                         before["bag"]["item"].get(other_cid))
                self.assertEqual(flow.server_info["keepNote"], "untouched")

    def test_mixed_idle_running_and_claimed_are_zero_write_skips(self):
        flow = FakeCollectFlow()
        info = flow.server_info
        info["collectData"]["0"]["finishTime"] = info["serverTime"] + 1
        info["collectData"]["1"]["reward"] = 5
        info["collectData"]["2"] = []
        before = copy.deepcopy(flow.server_info)
        result, sleeps, out = self.run_fake(flow)
        self.assertEqual(result["status"], "nothing_to_claim")
        self.assertEqual(result["claimed_slots"], ())
        self.assertEqual(result["gains"], {})
        self.assertEqual(result["kept_for_space"], ())
        self.assertEqual(result["skipped"], {"already_claimed": 1, "running": 1, "idle": 1})
        self.assertEqual(flow.writes(), [])
        self.assertEqual(flow.wallet_calls(), [])
        self.assertEqual(flow.enter_attempts, 1)
        self.assertEqual(sleeps, [])
        self.assertEqual(flow.server_info, before)
        self.assertIn("本次零写", out)
        for reason in ("1档奖励已领取", "1档采集尚未到期", "1档尚未派遣采集"):
            self.assertIn(reason, out)

    def test_exact_finish_boundary_is_due_and_missing_slot_records_are_idle(self):
        flow = FakeCollectFlow()
        info = flow.server_info
        info["collectData"]["0"]["finishTime"] = info["serverTime"]
        info["collectData"].pop("1")
        info["collectData"]["2"] = []
        result, _, _ = self.run_fake(flow)
        self.assertEqual(result["claimed_slots"], ("0",))
        self.assertEqual(result["skipped"], {"already_claimed": 0, "running": 0, "idle": 2})
        self.assertEqual([p for _, p in flow.writes()], [{"pos": 0, "double": 0, "must": 0}])

    def test_full_bag_keeps_only_new_stack_but_existing_stacks_can_still_be_claimed(self):
        flow = FakeCollectFlow()
        bag = flow.server_info["bag"]
        for filler in ("999995", "999994", "999993"):
            bag["item"][filler] = {"id": int(filler), "isConsume": 0, "count": 1}
        before_new = copy.deepcopy(flow.server_info["collectData"]["1"])
        result, sleeps, out = self.run_fake(flow)
        self.assertEqual(result["status"], "claimed")
        self.assertEqual(result["claimed_slots"], ("0", "2"))
        self.assertEqual(result["kept_for_space"], ("1",))
        self.assertEqual(result["gains"], {"101002003": 12, "101002002": 12})
        self.assertEqual(result["paid_double_requests"], 0)
        self.assertEqual(result["restart_requests"], 0)
        self.assertEqual([p for _, p in flow.writes()],
                         [{"pos": 0, "double": 0, "must": 0}, {"pos": 2, "double": 0, "must": 0}])
        self.assertEqual(sleeps, [1.2, 1.2])
        self.assertEqual(len(flow.wallet_calls()), 6)
        self.assertEqual(flow.server_info["collectData"]["1"], before_new)
        self.assertNotIn("101003015", flow.server_info["bag"]["item"])
        self.assertEqual(Counter({k: v["count"] for k, v in flow.server_info["bag"]["item"].items()}), Counter({
            "101002003": 165, "101002002": 69, "999997": 2, "999996": 4,
            "999995": 1, "999994": 1, "999993": 1}))
        self.assertIn("普通背包无空位", out)

    def test_bad_arguments_and_policy_rejected_before_refresh(self):
        flow = FakeCollectFlow()
        for slot in (True, False, -1, 8, "0", None):
            with self.subTest(slot=slot):
                with self.assertRaises(ValueError):
                    pc.run_pet_collect(flow, flow.info, slot)
        for position in ("0", "4", "ALL", 1, None, True, "all "):
            with self.subTest(position=position):
                with self.assertRaises(ValueError):
                    pc.run_pet_collect(flow, flow.info, 0, position)
        with self.assertRaises(ValueError):
            pc.run_pet_collect(flow, [], 0)
        self.assertEqual(flow.calls, [])
        with self.assertRaises(RuntimeError):
            pc.run_pet_collect(flow, flow.info, 0, policy={"rows": {}})
        self.assertEqual(flow.calls, [])

    def test_malformed_state_refused_without_any_write(self):
        cases = []
        def mutate(name, fn):
            cases.append((name, fn))
        def at(path, value):
            def apply(info):
                obj = info
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
            return apply
        def delete(path):
            def apply(info):
                obj = info
                for key in path[:-1]:
                    obj = obj[key]
                obj.pop(path[-1])
            return apply
        mutate("server_missing", delete(["serverTime"]))
        for stamp in (True, 0, -1, "20000"):
            mutate("server_" + str(stamp), at(["serverTime"], stamp))
        for value in (None, [], [1]):
            mutate("data_" + str(value), at(["collectData"], value))
        mutate("data_missing", delete(["collectData"]))
        mutate("unknown_slot", at(["collectData", "3"], None))
        mutate("record_list", at(["collectData", "0"], [1]))
        mutate("record_string", at(["collectData", "0"], "bad"))
        for key, values in (
            ("collectId", (999, "101002003", True, 0)),
            ("outputCount", (0, -1, True, "12")),
            ("gear", (3, -1, True, "0")),
            ("reward", (-1, True, "0")),
            ("createTime", (0, -1, True, "2000")),
            ("finishTime", (0, -1, True, "5000")),
            ("petEntityId", ("", 7, True)),
        ):
            for value in values:
                mutate(key + "_" + str(value), at(["collectData", "1", key], value))
        mutate("pet_missing", delete(["collectData", "0", "petEntityId"]))
        for name, fn in cases:
            with self.subTest(name=name):
                flow = FakeCollectFlow()
                fn(flow.server_info)
                self.assert_stopped(flow, writes=0)
                self.assertEqual(flow.enter_attempts, 1)
                self.assertEqual(flow.wallet_calls(), [])

    def test_bad_wire_or_positive_consume_stops_after_single_write(self):
        for mode in ("transport", "code", "error", "malformed", "positive_consume", "consume_string", "consume_missing_count"):
            with self.subTest(mode=mode):
                flow = FakeCollectFlow()
                flow.fault = mode
                self.assert_stopped(flow, position="1")
                self.assertEqual(flow.enter_attempts, 1)

    def test_give_optional_or_exact_split_and_bad_give_rejected(self):
        for mode in ("empty_consume", "no_consume", "give_missing", "give_none", "give_split"):
            with self.subTest(mode=mode):
                flow = FakeCollectFlow()
                flow.fault = mode
                result, _, _ = self.run_fake(flow, "1")
                self.assertEqual(result["status"], "claimed")
                self.assertEqual(flow.server_info["bag"]["item"]["101002003"]["count"], 165)
                self.assertEqual(len(flow.writes()), 1)
        for mode in ("bad_give_empty", "bad_give_dict", "wrong_item", "wrong_count",
                     "wrong_count_bool", "wrong_count_str", "give_extra", "give_coin",
                     "subtype_nondigit", "count_zero"):
            with self.subTest(mode=mode):
                flow = FakeCollectFlow()
                flow.fault = mode
                self.assert_stopped(flow, position="1")
                self.assertEqual(flow.enter_attempts, 1)

    def test_wallet_change_detected_immediately_or_after_refresh(self):
        for bump, refreshes in ((2, 1), (3, 2)):
            with self.subTest(bump=bump):
                flow = FakeCollectFlow()
                flow.wallet_bump_on = bump
                self.assert_stopped(flow, position="1")
                self.assertEqual(flow.enter_attempts, refreshes)
                self.assertTrue(any("点券或元宝" in message for message in flow.denied))

    def test_every_postwrite_mismatch_stops_without_second_write(self):
        effects = ("rewards_same", "rewards_negative", "rewards_bool", "reward_missing",
                   "target_extra", "target_output", "other_slot_changed", "bag_short",
                   "bag_over", "bag_missing", "bag_wrong", "bag_extra", "bag_loss_other",
                   "rune_changed", "bag_wrong_class")
        for effect in effects:
            with self.subTest(effect=effect):
                flow = FakeCollectFlow()
                flow.effect = effect
                self.assert_stopped(flow)
                self.assertEqual(flow.enter_attempts, 2)
                self.assertEqual(len(flow.wallet_calls()), 2)

    def test_refresh_failure_before_or_after_write_stops_no_retry(self):
        flow = FakeCollectFlow()
        flow.fail_enter_on = 1
        self.assert_stopped(flow, position="1", writes=0)
        self.assertEqual(flow.enter_attempts, 1)
        self.assertEqual(flow.wallet_calls(), [])
        flow = FakeCollectFlow()
        flow.fail_enter_on = 2
        self.assert_stopped(flow, position="1")
        self.assertEqual(flow.enter_attempts, 2)
        self.assertEqual(len(flow.wallet_calls()), 2)
        self.assertEqual(flow.server_info["bag"]["item"]["101002003"]["count"], 165)

    def test_first_slot_success_then_second_transport_failure_never_retries(self):
        flow = FakeCollectFlow()
        flow.fault = "transport"
        flow.fault_on = 2
        self.assert_stopped(flow, writes=2)
        self.assertEqual(flow.enter_attempts, 2)
        self.assertEqual([p for _, p in flow.writes()],
                         [{"pos": 0, "double": 0, "must": 0}, {"pos": 1, "double": 0, "must": 0}])
        self.assertEqual(flow.server_info["collectData"]["0"]["reward"], 1)
        self.assertEqual(flow.server_info["collectData"]["1"]["reward"], 0)
        self.assertEqual(flow.server_info["collectData"]["2"]["reward"], 0)
        self.assertEqual(flow.server_info["bag"]["item"]["101002003"]["count"], 165)
        self.assertNotIn("101003015", flow.server_info["bag"]["item"])
        self.assertEqual(flow.server_info["bag"]["item"]["101002002"]["count"], 57)


if __name__ == "__main__":
    unittest.main()
