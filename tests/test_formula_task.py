"""v0.40 上古丹方：离线假传输合约，不连接游戏服。"""
import contextlib
import copy
import io
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_formula_runner as formula


ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
STOVE = "scene.activityHandler.getStove"
QUEST = "scene.questHandler.getQuestList"
CLAIM = "scene.questHandler.commitQuest"
REFINE = "scene.activityHandler.stoveRefine"
MATERIALS = (101048101, 101048102, 101048103, 101048104)
FAIL_PROP = 101048105
EXTREME = 9001015
EXTREME_PRODUCT = 101048120


class FakeFormulaFlow:
    uid = "formula-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.requests = []
        self.halted = False
        self.info = {
            "uid": self.uid, "_id": "formula-role", "bag": {"item": {
                str(pid): {"id": pid, "count": 10} for pid in MATERIALS
            }, "itemBagMax": 84, "consumablesBagMax": 25},
        }
        self.stove = {
            "id": 2092, "level": 4, "fire": 5, "openTime": 0,
            "openStove": {str(rid): {"4": 1, "5": 1} for rid in range(9001001, 9001015)},
        }
        self.quests = {str(qid): 3 for qid in range(901241, 901256)}
        self.quests["901255"] = 1
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.claim_calls = 0
        self.refine_calls = 0
        self.claim_reply = None
        self.claim_reply_on_call = {}
        self.claim_consume = []
        self.claim_no_transition = False
        self.claim_wallet_after = None
        self.refine_outcome = "success"
        self.refine_reply = None
        self.refine_consume = None
        self.refine_wallet_after = None
        self.refine_transport_fail = False
        self.task_after_refine = 2
        self.refine_recipe = EXTREME

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def params(self, route):
        return [value for item, value in self.requests if item == route]

    def set_materials(self, *counts):
        for pid, count in zip(MATERIALS, counts):
            self.info["bag"]["item"][str(pid)]["count"] = count

    def bag_count(self, pid):
        return self.info["bag"]["item"].get(str(pid), {}).get("count", 0)

    def _add_prop(self, pid):
        rows = self.info["bag"]["item"]
        if str(pid) not in rows:
            rows[str(pid)] = {"id": pid, "count": 0}
        rows[str(pid)]["count"] += 1

    def _apply_refine(self, params):
        rows = self.info["bag"]["item"]
        outcome = self.refine_outcome
        recipe_id = self.refine_recipe
        product = {9001014: 101048119, EXTREME: EXTREME_PRODUCT}[recipe_id]
        for pid, amount in zip(MATERIALS, params["items"]):
            rows[str(pid)]["count"] -= amount + (1 if outcome == "wrong_material" and pid == MATERIALS[0] else 0)
        if outcome in ("success", "paid", "wrong_level", "both_products", "wrong_progress", "wallet_changed"):
            self._add_prop(product)
        if outcome in ("failed_product", "both_products"):
            self._add_prop(FAIL_PROP)
        if outcome in ("success", "paid", "wrong_level", "both_products", "wallet_changed"):
            if outcome != "wrong_progress":
                self.stove["openStove"].setdefault(str(recipe_id), {})["5"] = 1
        if outcome == "wrong_level":
            self.stove["level"] = 3
        if self.quests.get("901255") == 1 and self.task_after_refine is not None:
            self.quests["901255"] = self.task_after_refine

    def request(self, route, params):
        if self.halted:
            raise RuntimeError("fixture halted; request forbidden")
        self.requests.append((route, copy.deepcopy(params)))
        if route == ENTRY:
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            return {"code": 200, "user": dict(self.wallet)}
        if route == STOVE:
            return {"code": 200, "stove": copy.deepcopy(self.stove)}
        if route == QUEST:
            rows = [{"id": int(qid), "state": state} for qid, state in self.quests.items()]
            rows.append({"id": 999999, "state": 2})
            return {"code": 200, "quest": rows}
        if route == CLAIM:
            self.claim_calls += 1
            qid = str(params["qId"])
            raw_reply = self.claim_reply_on_call.get(self.claim_calls, self.claim_reply)
            reply = copy.deepcopy({"code": 200} if raw_reply is None else raw_reply)
            if formula._ok(reply):
                if not self.claim_no_transition:
                    self.quests[qid] = 3
                if self.claim_wallet_after is not None:
                    self.wallet = dict(self.claim_wallet_after)
            reply["consume"] = copy.deepcopy(self.claim_consume)
            return reply
        if route == REFINE:
            self.refine_calls += 1
            if self.refine_transport_fail:
                self._apply_refine(params)
                raise OSError("fixture transport lost after possible refine")
            self._apply_refine(params)
            reply = copy.deepcopy({"code": 200} if self.refine_reply is None else self.refine_reply)
            if self.refine_consume is not None:
                reply["consume"] = copy.deepcopy(self.refine_consume)
            elif self.refine_outcome == "paid":
                reply["consume"] = [{"subType": "ticket", "count": 1}]
            if self.refine_wallet_after is not None:
                self.wallet = dict(self.refine_wallet_after)
            return reply
        raise AssertionError("unexpected fixture route: " + route)


def run_formula(flow, **overrides):
    options = dict(info=flow.info, record_index=0, mode="claim", recipe_id=0, now=lambda: 1000)
    options.update(overrides)
    with contextlib.redirect_stdout(io.StringIO()):
        return formula.run(flow, **options)


class FormulaCatalogPolicyTests(unittest.TestCase):
    def test_catalog_exposes_official_recipes_and_default_claim_only(self):
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-32:-9], (
            "RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        task = TASKS["RUN_ANCIENT_FORMULA"]
        self.assertEqual(task["label"], task["original_name"])
        self.assertEqual(task["group_id"], "limited-events")
        self.assertFalse(task["paid"])
        self.assertEqual(default_options("RUN_ANCIENT_FORMULA"), {"mode": "claim", "recipe": "auto"})
        self.assertEqual(normalize_options("RUN_ANCIENT_FORMULA"), {"mode": "claim"})
        second = task["options"][1]
        self.assertEqual([c["value"] for c in second["choices"]],
                         ["auto"] + [str(rid) for rid in range(9001001, 9001016)])
        self.assertEqual(summarize_options(task, normalize_options("RUN_ANCIENT_FORMULA")),
                         "只领已完成任务 · 不炼制")
        chosen = normalize_options("RUN_ANCIENT_FORMULA", {"mode": "refine", "recipe": "9001015"})
        self.assertEqual(chosen, {"mode": "refine", "recipe": "9001015"})
        self.assertEqual(summarize_options(task, chosen), "领奖后 → 极帝丹方（4阶） · 最多炼制1次")
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        self.assertIn("RUN_ANCIENT_FORMULA", shown)
        self.assertIn("RUN_ANCIENT_FORMULA", {row[0] for row in PURE_TASKS})

    def test_validate_allows_only_supported_mode_and_official_recipe(self):
        engine = object.__new__(LegacyEngine)
        default = engine.validate(["RUN_ANCIENT_FORMULA"], {})
        self.assertEqual((default["FORMULA_MODE"], default["FORMULA_RECIPE_ID"]), ("claim", 0))
        chosen = engine.validate(["RUN_ANCIENT_FORMULA"], {
            "RUN_ANCIENT_FORMULA": {"mode": "refine", "recipe": "9001015"}})
        self.assertEqual((chosen["FORMULA_MODE"], chosen["FORMULA_RECIPE_ID"]), ("refine", 9001015))
        auto = engine.validate(["RUN_ANCIENT_FORMULA"], {
            "RUN_ANCIENT_FORMULA": {"mode": "refine", "recipe": "auto"}})
        self.assertEqual((auto["FORMULA_MODE"], auto["FORMULA_RECIPE_ID"]), ("refine", 0))
        for values, message in (
            ({"mode": "all"}, "只领已完成任务或领奖后炼制一次"),
            ({"mode": None}, "只领已完成任务或领奖后炼制一次"),
            ({"mode": True}, "只领已完成任务或领奖后炼制一次"),
            ({"recipe": "9999999"}, "所选配方不在最新官方配方列表"),
            ({"recipe": 9001015}, "所选配方不在最新官方配方列表"),
            ({"recipe": True}, "所选配方不在最新官方配方列表"),
            ({"recipe": None}, "所选配方不在最新官方配方列表"),
            ({"mode": "claim", "recipe": "9001015"}, "只领奖做法不指定炼制配方"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                engine.validate(["RUN_ANCIENT_FORMULA"], {"RUN_ANCIENT_FORMULA": values})

    def test_policy_enables_only_selected_adapter_and_clears_paid_switches(self):
        module = types.SimpleNamespace(
            RUN_ANCIENT_FORMULA=False, RUN_STAR_MAZE=True, RUN_ELITE=True,
            FORMULA_ADAPTER=False, NIGHTMARE_CARD_PAID=True,
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_ANCIENT_FORMULA"], rows), {"RUN_ANCIENT_FORMULA"})
        self.assertTrue(module.RUN_ANCIENT_FORMULA)
        self.assertTrue(module.FORMULA_ADAPTER)
        self.assertFalse(module.RUN_STAR_MAZE)
        self.assertFalse(module.RUN_ELITE)
        self.assertFalse(module.NIGHTMARE_CARD_PAID)
        self.assertEqual(module.PAID_CONFIRM_BITS, "000")


class FormulaClaimTests(unittest.TestCase):
    def test_claims_only_ready_official_danfang_tasks_and_confirms_each(self):
        flow = FakeFormulaFlow()
        flow.quests["901248"] = 2
        flow.quests["901255"] = 2
        result = run_formula(flow)
        self.assertEqual(result, {"claimed": 2, "refine": None})
        self.assertEqual(flow.params(CLAIM), [{"qId": 901248}, {"qId": 901255}])
        self.assertEqual((flow.quests["901248"], flow.quests["901255"]), (3, 3))
        self.assertEqual(flow.count(REFINE), 0)
        self.assertEqual(flow.count(ENTRY), 3)
        self.assertEqual(flow.count(WALLET), 5)
        self.assertEqual(flow.count(QUEST), 5)
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})

    def test_invalid_or_conflicting_task_status_is_not_misclassified_as_not_ready(self):
        for status in ({}, {"status": 99}, {"state": 2, "status": 3}, {"status": True}):
            with self.subTest(status=status):
                flow = FakeFormulaFlow()
                original = flow.request
                def request(route, params):
                    if route == QUEST:
                        flow.requests.append((route, copy.deepcopy(params)))
                        return {"code": 200, "quest": [{"id": "901255", **status}]}
                    return original(route, params)
                flow.request = request
                with self.assertRaises(RuntimeError):
                    run_formula(flow)
                self.assertEqual(flow.count(CLAIM), 0)
                self.assertEqual(flow.count(REFINE), 0)

    def test_no_ready_task_makes_zero_write_requests(self):
        flow = FakeFormulaFlow()
        result = run_formula(flow)
        self.assertEqual(result, {"claimed": 0, "refine": None})
        self.assertEqual([route for route, _ in flow.requests], [ENTRY, WALLET, STOVE, QUEST])
        self.assertEqual((flow.count(CLAIM), flow.count(REFINE)), (0, 0))

    def test_claim_error_unconfirmed_cost_or_wallet_change_stops_without_retry(self):
        cases = (
            (lambda f: setattr(f, "claim_reply", {"code": 500, "error": "fixture"}), "领奖未确认成功"),
            (lambda f: setattr(f, "claim_reply", {}), "领奖未确认成功"),
            (lambda f: setattr(f, "claim_no_transition", True), "未确认丹方任务奖励已领"),
            (lambda f: setattr(f, "claim_consume", [{"subType": "item", "count": 1}]), "非预期消耗"),
            (lambda f: setattr(f, "claim_consume", [{"count": True}]), "消耗数量格式异常"),
            (lambda f: setattr(f, "claim_wallet_after", {"ticket": 87, "yuanbao": 77}), "点券或元宝余额发生变化"),
        )
        for setup, message in cases:
            with self.subTest(message=message):
                flow = FakeFormulaFlow()
                flow.quests["901255"] = 2
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_formula(flow)
                self.assertEqual(flow.params(CLAIM), [{"qId": 901255}])
                self.assertEqual((flow.claim_calls, flow.count(REFINE)), (1, 0))
                self.assertTrue(flow.halted)

    def test_second_claim_failure_does_not_repeat_first_or_refine(self):
        flow = FakeFormulaFlow()
        flow.quests["901248"] = 2
        flow.quests["901255"] = 2
        flow.claim_reply_on_call = {2: {"code": 500, "error": "fixture"}}
        with self.assertRaisesRegex(RuntimeError, "领奖未确认成功"):
            run_formula(flow, mode="refine", recipe_id=EXTREME)
        self.assertEqual(flow.params(CLAIM), [{"qId": 901248}, {"qId": 901255}])
        self.assertEqual((flow.quests["901248"], flow.quests["901255"]), (3, 2))
        self.assertEqual((flow.claim_calls, flow.count(REFINE)), (2, 0))


class FormulaRefineTests(unittest.TestCase):
    def test_auto_uses_leading_free_materials_refines_once_then_claims_completed_task(self):
        flow = FakeFormulaFlow()
        result = run_formula(flow, mode="refine")
        self.assertEqual(result, {"claimed": 1, "refine": "success"})
        self.assertEqual(flow.params(REFINE), [{"items": [2, 4, 3, 6]}])
        self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], [8, 6, 7, 4])
        self.assertEqual((flow.bag_count(EXTREME_PRODUCT), flow.bag_count(FAIL_PROP)), (1, 0))
        self.assertEqual(flow.stove["openStove"]["9001015"]["5"], 1)
        self.assertEqual(flow.params(CLAIM), [{"qId": 901255}])
        self.assertEqual(flow.quests["901255"], 3)
        self.assertEqual((flow.refine_calls, flow.claim_calls), (1, 1))
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        self.assertEqual((flow.stove["level"], flow.stove["fire"], flow.stove["id"]), (4, 5, 2092))

    def test_explicit_recipe_refines_that_recipe_without_falling_back(self):
        flow = FakeFormulaFlow()
        flow.stove["level"] = 3
        flow.stove["openStove"]["9001014"].pop("5")
        flow.refine_recipe = 9001014
        result = run_formula(flow, mode="refine", recipe_id=9001014)
        self.assertEqual(result, {"claimed": 1, "refine": "success"})
        self.assertEqual(flow.params(REFINE), [{"items": [2, 1, 4, 6]}])
        self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], [8, 9, 6, 4])
        self.assertEqual(flow.bag_count(101048119), 1)
        self.assertEqual(flow.stove["openStove"]["9001014"]["5"], 1)
        self.assertNotIn("5", flow.stove["openStove"].get("9001015", {}))
        self.assertEqual(flow.bag_count(EXTREME_PRODUCT), 0)

        flow = FakeFormulaFlow()
        flow.stove["level"] = 3
        flow.stove["openStove"]["9001014"].pop("5")
        flow.refine_recipe = 9001014
        flow.set_materials(2, 4, 3, 6)
        result = run_formula(flow, mode="refine", recipe_id=9001014)
        self.assertEqual(result, {"claimed": 0, "refine": "unavailable"})
        self.assertEqual(flow.count(REFINE), 0)
        self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], [2, 4, 3, 6])

    def test_cooldown_complete_or_insufficient_materials_skip_without_any_refine(self):
        flow = FakeFormulaFlow()
        flow.stove["openTime"] = 1000 * 1000 + 1
        self.assertEqual(run_formula(flow, mode="refine"), {"claimed": 0, "refine": "cooldown"})
        self.assertEqual(flow.count(REFINE), 0)
        for setup in (
            lambda f: f.set_materials(1, 1, 1, 1),
            lambda f: f.stove["openStove"].__setitem__("9001015", {"4": 1, "5": 1}),
            lambda f: f.stove.update(level=1),
        ):
            with self.subTest(setup=setup):
                flow = FakeFormulaFlow()
                setup(flow)
                before = [flow.bag_count(pid) for pid in MATERIALS]
                self.assertEqual(run_formula(flow, mode="refine")["refine"], "unavailable")
                self.assertEqual((flow.count(REFINE), flow.count(CLAIM)), (0, 0))
                self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], before)

    def test_legitimate_failed_product_counts_as_deduplicated_outcome_without_retry(self):
        flow = FakeFormulaFlow()
        flow.refine_outcome = "failed_product"
        result = run_formula(flow, mode="refine")
        self.assertEqual(result, {"claimed": 1, "refine": "failed"})
        self.assertEqual(flow.refine_calls, 1)
        self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], [8, 6, 7, 4])
        self.assertEqual((flow.bag_count(EXTREME_PRODUCT), flow.bag_count(FAIL_PROP)), (0, 1))
        self.assertNotIn("5", flow.stove["openStove"].get("9001015", {}))
        self.assertEqual(flow.params(CLAIM), [{"qId": 901255}])

    def test_full_product_bag_skips_refine_without_selling_or_clearing_items(self):
        # 官方分类中四种材料、成品与药渣均占普通物品格；当前占四格。
        flow = FakeFormulaFlow()
        flow.info["bag"]["itemBagMax"] = 4
        result = run_formula(flow, mode="refine")
        self.assertEqual(result, {"claimed": 0, "refine": "no_space"})
        self.assertEqual(flow.count(REFINE), 0)
        self.assertEqual([flow.bag_count(pid) for pid in MATERIALS], [10, 10, 10, 10])
        self.assertEqual((flow.bag_count(EXTREME_PRODUCT), flow.bag_count(FAIL_PROP)), (0, 0))

    def test_existing_product_and_fail_stacks_need_no_new_item_slot(self):
        flow = FakeFormulaFlow()
        rows = flow.info["bag"]["item"]
        for pid in (EXTREME_PRODUCT, FAIL_PROP):
            rows[str(pid)] = {"id": pid, "count": 1}
        flow.info["bag"]["itemBagMax"] = 6
        inventory = formula._inventory(flow.info, [EXTREME_PRODUCT, FAIL_PROP], flow)
        self.assertTrue(formula._has_room_for(
            EXTREME_PRODUCT, FAIL_PROP, flow.info, formula._tables()[3], inventory, flow))
        # 成品已有堆叠，但药渣尚未拥有且普通格已满，不冒险炼制。
        rows[str(EXTREME_PRODUCT)]["count"] = 0
        flow.info["bag"]["itemBagMax"] = 5
        inventory = formula._inventory(flow.info, [EXTREME_PRODUCT, FAIL_PROP], flow)
        self.assertFalse(formula._has_room_for(
            EXTREME_PRODUCT, FAIL_PROP, flow.info, formula._tables()[3], inventory, flow))
        # 两者都已有堆叠时不会另占新格。
        rows[str(EXTREME_PRODUCT)]["count"] = 1
        inventory = formula._inventory(flow.info, [EXTREME_PRODUCT, FAIL_PROP], flow)
        flow.info["bag"]["itemBagMax"] = 6
        room = formula._has_room_for(
            EXTREME_PRODUCT, FAIL_PROP, flow.info, formula._tables()[3], inventory, flow)
        self.assertTrue(room)

    def test_unknown_capacity_or_bag_classification_stops_before_refine(self):
        for setup, message in (
            (lambda f: f.info["bag"].pop("itemBagMax"), "背包容量字段无效"),
            (lambda f: f.info["bag"].__setitem__("itemBagMax", True), "背包容量字段无效"),
            (lambda f: f.info["bag"].__setitem__("itemBagMax", -1), "背包容量字段无效"),
            (lambda f: f.info["bag"]["item"].__setitem__(
                "1", {"id": 999999999, "count": 1}), "缺少官方分类"),
            (lambda f: f.info["bag"]["item"].__setitem__(
                "1", {"id": 999999999, "count": -1}), "背包物品数量异常"),
        ):
            with self.subTest(message=message):
                flow = FakeFormulaFlow()
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_formula(flow, mode="refine")
                self.assertEqual((flow.count(REFINE), flow.count(CLAIM)), (0, 0))
                self.assertTrue(flow.halted)

    def test_error_or_paid_or_wallet_change_stops_after_single_refine(self):
        cases = (
            (lambda f: setattr(f, "refine_reply", {"code": 500, "error": "fixture"}), "炼制结果未确认成功"),
            (lambda f: setattr(f, "refine_reply", {}), "炼制结果未确认成功"),
            (lambda f: setattr(f, "refine_transport_fail", True), "停止且不重发"),
            (lambda f: setattr(f, "refine_outcome", "paid"), "炼制出现非预期付费消耗"),
            (lambda f: setattr(f, "refine_wallet_after", {"ticket": 87, "yuanbao": 77}), "点券或元宝余额发生变化"),
            (lambda f: setattr(f, "refine_consume", [{"count": True}]), "炼制消耗数量格式异常"),
            (lambda f: setattr(f, "refine_consume", [{"subType": "ticket", "count": -1}]), "炼制消耗数量格式异常"),
            (lambda f: setattr(f, "refine_consume", [{"subType": "yuanbao", "count": 1}]), "炼制出现非预期付费消耗"),
        )
        for setup, message in cases:
            with self.subTest(message=message):
                flow = FakeFormulaFlow()
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_formula(flow, mode="refine")
                self.assertEqual(flow.refine_calls, 1)
                self.assertEqual((flow.claim_calls, flow.count(REFINE)), (0, 1))
                self.assertTrue(flow.halted)

    def test_wrong_materials_products_stove_or_missing_evidence_stops_without_claim(self):
        cases = (
            ("wrong_material", "炼制材料变化与所选配比不符"),
            ("both_products", "未确认本次炼制产物与完成记录"),
            ("wrong_progress", "未确认本次炼制产物与完成记录"),
            ("unknown", "未确认本次炼制产物与完成记录"),
            ("wrong_level", "炼制后活动、炉阶或火候意外变化"),
        )
        for outcome, message in cases:
            with self.subTest(outcome=outcome):
                flow = FakeFormulaFlow()
                flow.refine_outcome = outcome
                with self.assertRaisesRegex(RuntimeError, message):
                    run_formula(flow, mode="refine")
                self.assertEqual((flow.refine_calls, flow.claim_calls), (1, 0))
                self.assertTrue(flow.halted)

    def test_malformed_state_inventory_or_wallet_stops_before_write(self):
        cases = (
            (lambda f: f.info["bag"].update(item=[]), "背包数据缺失"),
            (lambda f: f.info["bag"]["item"]["101048101"].update(count=True), "背包物品数量异常"),
            (lambda f: f.info["bag"]["item"]["101048101"].update(count=-1), "背包物品数量异常"),
            (lambda f: f.stove.update(openStove=[]), "丹方配方记录或冷却字段无效"),
            (lambda f: f.stove.update(level=True), "丹方炉状态字段无效"),
            (lambda f: f.stove.update(id=2088), "服务器活动与当前官方丹方配置不符"),
            (lambda f: f.wallet.update(ticket=True), "钱包字段无效"),
            (lambda f: f.stove["openStove"].update({"9001015": {"5": True}}), "配方完成标记格式异常"),
        )
        for setup, message in cases:
            with self.subTest(message=message):
                flow = FakeFormulaFlow()
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_formula(flow, mode="refine")
                self.assertEqual((flow.count(REFINE), flow.count(CLAIM)), (0, 0))

    def test_invalid_arguments_make_no_requests(self):
        for overrides in (
            {"mode": "all"}, {"mode": None}, {"mode": True},
            {"recipe_id": 999999}, {"recipe_id": True}, {"recipe_id": "9001015"},
            {"mode": "claim", "recipe_id": EXTREME}, {"record_index": -1},
            {"record_index": 8}, {"record_index": True}, {"info": []},
        ):
            with self.subTest(overrides=overrides):
                flow = FakeFormulaFlow()
                with self.assertRaises(ValueError):
                    run_formula(flow, **overrides)
                self.assertEqual(flow.requests, [])

    def test_task_flow_marks_transport_loss_and_paid_cost_fatal_and_blocks_followups(self):
        for setup in (
            lambda f: setattr(f, "refine_transport_fail", True),
            lambda f: setattr(f, "refine_consume", [{"subType": "ticket", "count": 1}]),
        ):
            with self.subTest(setup=setup):
                flow = FakeFormulaFlow()
                setup(flow)
                guard = TaskFlow(flow, {}, flow.uid)
                with self.assertRaises(BatchFatal):
                    run_formula(guard, mode="refine")
                self.assertTrue(guard.halted)
                self.assertEqual((flow.refine_calls, flow.claim_calls), (1, 0))
                count = len(flow.requests)
                with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
                    guard.request(WALLET, {})
                self.assertEqual(len(flow.requests), count)


if __name__ == "__main__":
    unittest.main()
