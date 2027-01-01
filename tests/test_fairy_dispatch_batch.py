# -*- coding: utf-8 -*-
"""v0.59 幻兽派遣：官方策略、免费派领与异常停止，全部零网络。"""
import copy
import sys
import types
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "engine", ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
import lanyue_fairy_dispatch_runner as runner
from lanyue import catalog
from lanyue.catalog import TASKS, normalize_options, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_policy import configure

NOW = 1800000000000
A = "1000_r1_190040001_0f"
B = "1000_r1_190040001_1f"
C = "1000_r1_190110001_2f"
D = "1000_r1_190110001_3f"
E = "1000_r1_190040001_4f"
F = "1000_r1_190040001_5f"
REWARD_ROWS = {
    8001: [{"type": "item", "subType": "101098001", "count": 1}, {"type": "item", "subType": "101037001", "count": 2}],
    8002: [{"type": "item", "subType": "101035001", "count": 1}, {"type": "item", "subType": "101037001", "count": 1}],
    8003: [{"type": "item", "subType": "101035002", "count": 1}, {"type": "item", "subType": "101037001", "count": 1}],
    8004: [{"type": "item", "subType": "101042005", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
    8005: [{"type": "item", "subType": "101042006", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
    8006: [{"type": "item", "subType": "101042001", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
    8007: [{"type": "item", "subType": "101042002", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
    8008: [{"type": "item", "subType": "101042003", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
    8009: [{"type": "item", "subType": "101042004", "count": 5}, {"type": "item", "subType": "101012001", "count": 1}],
}


class FakeFairyFlow:
    def __init__(self, slot_ids=(12, 8, 7), claimed=(False, False, False), extra=False, duplicates=False):
        self.writes, self.entries, self.halted = [], 0, False
        self.policy = runner._policy_default()
        self.wallet = {"ticket": 88, "yuanbao": 77}
        rows = {}
        for pos, tid in enumerate(slot_ids):
            cost = self.policy["tasks"][tid]["rewards"][0]
            reward = [{"type": "item", "subType": pid, "count": count} for pid, count in cost]
            rows[str(pos)] = {"id": tid, "reward": copy.deepcopy(reward), "fairy": [A, B] if claimed[pos] else [],
                              "createTime": NOW - 10000, "expiredTime": NOW - 1 if claimed[pos] else 0}
        self.info = {"uid": "fixture", "serverTime": NOW, "fairyCollectData": rows,
                     "everyDaySetting": {"fairyRefreshDayNum": 0, "fairyRefreshTicketDayNum": 0, "fairySendDayNum": 0},
                     "bag": {"item": {"999997": {"id": "999997", "count": 2, "isConsume": 0},
                                      "999996": {"id": "999996", "count": 4, "isConsume": 1}},
                             "rune": {"777": {"id": "777", "count": 1}}, "itemBagMax": 10, "consumablesBagMax": 10,
                             "fairy": {}},
                     "p1": {"equipments": {"fairy": {"entityId": A, "id": "190040001", "step": 2, "name": "金莲圣子"}}},
                     "p2": {"equipments": {"fairy": {"entityId": B, "id": "190040001", "step": 1, "name": "青莲子"}}}}
        if extra:
            self.info["bag"]["fairy"] = {
                C: {"entityId": C, "id": "190110001", "step": 1, "name": "飞天兔"},
                D: {"entityId": D, "id": "190110001", "step": 1, "name": "飞天兔"},
            }
        if duplicates:
            self.info["bag"]["fairy"] = {
                E: {"entityId": E, "id": "190040001", "step": 2, "name": "金莲圣子"},
                F: {"entityId": F, "id": "190040001", "step": 1, "name": "青莲子"},
            }
        self.refresh_plan = []
        self.anomaly = None
        self.transport_fault = None
        self.code_fault = None
        self.refresh_fail = False
        self.extra_reply = {}
        self.consume_override = None

    def deny(self, message):
        self.halted = True

    def enter(self, slot):
        if self.refresh_fail:
            raise OSError("refresh unavailable")
        self.entries += 1
        return copy.deepcopy(self.info)

    def _item(self, pid):
        cls = self.policy["prop_classes"][pid]
        row = self.info["bag"]["item"].get(pid)
        if row is None:
            row = {"id": pid, "count": 0, "isConsume": cls}
            self.info["bag"]["item"][pid] = row
        return row

    def _task_reward(self, tid, index=0):
        pairs = self.policy["tasks"][tid]["rewards"][index % len(self.policy["tasks"][tid]["rewards"])]
        return [{"type": "item", "subType": pid, "count": count} for pid, count in pairs]

    def _reply(self, route):
        result = {"code": 200}
        if route in self.extra_reply:
            result.update(copy.deepcopy(self.extra_reply[route]))
        if self.consume_override is not None:
            result["consume"] = copy.deepcopy(self.consume_override)
        return result

    def request(self, route, params):
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": dict(self.wallet)}
        if not isinstance(params, dict):
            raise AssertionError("params must be dict")
        self.writes.append((route, copy.deepcopy(params)))
        if self.transport_fault == route:
            raise OSError("transport")
        if self.code_fault == route:
            return {"code": 500, "error": "failed"}
        data = self.info["fairyCollectData"]
        eds = self.info["everyDaySetting"]
        if route == runner.ROUTE_REWARD:
            pos = params["pos"]
            slot = data[str(pos)]
            if self.anomaly != "claim_not_cleared":
                slot["fairy"] = []
                slot["expiredTime"] = 0
            for entry in slot["reward"]:
                added = self._item(entry["subType"])
                added["count"] += entry["count"]
                if self.anomaly == "claim_wrong_delta":
                    added["count"] += 1
                    break
                if self.anomaly == "claim_wrong_class":
                    added["isConsume"] = 1 - added["isConsume"]
                    break
            if self.anomaly == "claim_rune":
                self.info["bag"]["rune"]["777"]["count"] += 1
            if self.anomaly == "claim_lost":
                self.info["bag"]["item"]["999997"]["count"] -= 1
            if self.anomaly == "claim_extra_stack":
                self._item("999998")["count"] = 1
            if self.anomaly == "claim_other_slot":
                data["1"]["createTime"] += 1
            if self.anomaly == "claim_quota":
                eds["fairySendDayNum"] += 1
            if self.anomaly == "wallet":
                self.wallet["yuanbao"] += 1
            if self.anomaly == "claim_new_task":
                slot["id"] = 4
                slot["reward"] = self._task_reward(4)
            return self._reply(route)
        if route == runner.ROUTE_COLLECT:
            pos = params["pos"]
            slot = data[str(pos)]
            task = self.policy["tasks"][slot["id"]]
            ids = list(params["ids"])
            if self.anomaly == "dispatch_wrong_ids":
                ids = list(reversed(ids))
            slot["fairy"] = ids
            slot["expiredTime"] = NOW + task["cd_ms"]
            if self.anomaly == "dispatch_not_running":
                slot["expiredTime"] = NOW - 1
            if self.anomaly != "dispatch_quota_same":
                eds["fairySendDayNum"] += 1
            if self.anomaly == "dispatch_other_ticket":
                eds["fairyRefreshTicketDayNum"] += 1
            if self.anomaly == "dispatch_inventory":
                self._item("999998")["count"] = 1
            if self.anomaly == "dispatch_other_slot":
                data["2"]["createTime"] += 1
            if self.anomaly == "dispatch_wrong_task":
                slot["id"] = 3
                slot["reward"] = self._task_reward(3)
            if self.anomaly == "wallet":
                self.wallet["yuanbao"] += 1
            return self._reply(route)
        if route == runner.ROUTE_REFRESH:
            if params != {"type": 0}:
                raise AssertionError("paid refresh is forbidden")
            if self.anomaly != "refresh_no_quota":
                eds["fairyRefreshDayNum"] += 1
            if self.anomaly == "refresh_ticket_quota":
                eds["fairyRefreshTicketDayNum"] += 1
            if self.anomaly == "refresh_send_quota":
                eds["fairySendDayNum"] += 1
            plan = self.refresh_plan.pop(0) if self.refresh_plan else [12, 8, 7]
            for pos, tid in enumerate(plan):
                row = data[str(pos)]
                if row["fairy"] and self.anomaly != "refresh_running_change":
                    continue
                row["id"] = tid
                row["reward"] = self._task_reward(tid, pos)
                row["createTime"] = NOW
                if not row["fairy"]:
                    row["expiredTime"] = 0
            if self.anomaly == "refresh_inventory":
                self._item("999998")["count"] = 1
            if self.anomaly == "refresh_bad_reward":
                data["0"]["reward"][0]["count"] += 99
            if self.anomaly == "wallet":
                self.wallet["yuanbao"] += 1
            return self._reply(route)
        raise AssertionError("unexpected route " + route)


class FairyCatalogPolicyTests(unittest.TestCase):
    def test_catalog_engine_policy_and_legacy_isolation(self):
        key = "RUN_FAIRY_REWARD"
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual([k for k in REAL_TASK_KEYS if k == key], [key])
        self.assertEqual(len(TASKS), 102)
        task = TASKS[key]
        self.assertEqual(task["label"], "幻兽派遣 · 自动领奖与免费派领")
        self.assertFalse(task["paid"])
        self.assertEqual(len(task["rules"]), 4)
        self.assertEqual(len(task["options"]), 7)
        self.assertEqual(task["options"][0]["type"], "toggle")
        self.assertEqual(task["options"][0]["default"], True)
        self.assertEqual(normalize_options(key, {}), {"claim_first": True, "dispatch_scope":"all", "reward_mode":"default"})
        self.assertEqual(summarize_options(task, {"claim_first": True}), "先领已达标奖励 · 用现有幻兽免费刷新与派遣 · 不花点券")
        self.assertEqual(summarize_options(task, {"claim_first": False}), "跳过领奖 · 只用现有幻兽免费刷新与派遣 · 不花点券")
        module = types.SimpleNamespace(**{k: True for k in (key, "RUN_STOVE", "RUN_TIME_ENERGY", "RUN_CELEBRATION")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [key], rows)
        self.assertTrue(module.FAIRY_DISPATCH_ADAPTER)
        self.assertTrue(module.FAIRY_DISPATCH_CLAIM_FIRST)
        self.assertFalse(module.RUN_FAIRY_REWARD)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.FAIRY_DISPATCH_ADAPTER)
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        config = engine.validate([key], {})
        self.assertIsInstance(config, dict)
        self.assertTrue(config["FAIRY_DISPATCH_CLAIM_FIRST"])
        config = engine.validate([key], {key: {"claim_first": False}})
        self.assertFalse(config["FAIRY_DISPATCH_CLAIM_FIRST"])

    def test_preference_config_and_validation(self):
        from lanyue_fairy_preference_policy import from_options, normalize
        key="RUN_FAIRY_REWARD"
        opts=normalize_options(key,{"reward_mode":"top","reward_tier_1":"妖元、幻之精华","reward_tier_2":"天清气","dispatch_scope":"2"})
        pref=from_options(opts)
        self.assertEqual(pref["groups"],[["妖元","幻之精华"],["天清气"],[]])
        self.assertEqual(pref["scope"],"2")
        engine=LegacyEngine(ROOT,app_dir=ROOT,deps_dir=ROOT/".deps",python_exe=sys.executable)
        config=engine.validate([key],{key:opts})
        self.assertEqual(config["FAIRY_DISPATCH_PREFERENCES"],pref)
        module=types.SimpleNamespace(_gc=types.SimpleNamespace(_settings=config))
        configure(module,[key],[(key,key,[],False)])
        self.assertEqual(module.FAIRY_DISPATCH_PREFERENCES,pref)
        configure(module,["RUN_STOVE"],[("RUN_STOVE","RUN_STOVE",[],False)])
        self.assertIsNone(module.FAIRY_DISPATCH_PREFERENCES)
        for bad in ("妖元、妖元","未知物品",""):
            with self.assertRaises(ValueError):
                engine.validate([key],{key:{"reward_mode":"top","reward_tier_1":bad}})
        with self.assertRaises(ValueError):
            normalize({"mode":"top","groups":[[],[],[]],"fallback":False,"scope":"1"})

    def test_preference_selects_reward_and_scope(self):
        from lanyue_fairy_preference_policy import normalize
        # Deterministic synthetic candidates, independent of the random live reward pool.
        s={"entities":[{"entityId":"a","classId":1,"step":2},{"entityId":"b","classId":2,"step":1}],
           "occupied":set(),"quota":[0,0,0],"slots":{
               0:{"state":"idle","id":1,"level":4,"reward":{"101035001":1}},
               1:{"state":"idle","id":2,"level":2,"reward":{"101035002":1}},
               2:{"state":"idle","id":3,"level":1,"reward":{"101042005":1}}}}
        p={"help":{"free_refresh":2},"tasks":{i:{"primary":[(1,1)],"secondary":1} for i in range(1,4)}}
        def pick(mode,groups,fallback=False,pos=(0,1,2)):
            return runner._choose(None,s,p,pos,normalize({"mode":mode,"groups":groups,"fallback":fallback,"scope":"all"}))
        self.assertEqual(pick("default",[[],[],[]])[1],0)
        self.assertEqual(pick("any",[["幻之精华","妖元"],[],[]])[1],1)
        self.assertEqual(pick("top",[["天清气"],["妖元"],[]])[1],2)
        self.assertIsNone(pick("top",[["风灵参"],["妖元"],[]]))
        self.assertIsNone(pick("top",[["幻之精华"],[],[]],pos=(0,)))
        s["quota"][0]=2
        self.assertEqual(pick("top",[["风灵参"],["妖元"],[]])[1],0)
        self.assertIsNone(pick("any",[["风灵参"],[],[]]))
        self.assertEqual(pick("fill",[["风灵参"],[],[]])[1],0)
        self.assertEqual(pick("any",[["风灵参"],[],[]],True)[1],0)

    def test_preferences_never_refresh_other_idle_slots(self):
        from lanyue_fairy_preference_policy import normalize
        flow=FakeFairyFlow()
        pref=normalize({"mode":"top","groups":[["风灵参"],[],[]],"fallback":False,"scope":"1"})
        # With other idle slots, refresh would change excluded slots. Force lack of match.
        with patch.object(runner,"_choose",return_value=None), patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)):
            result=runner.run_fairy_dispatch(flow,copy.deepcopy(flow.info),0,preferences=pref,sleep=None)
        self.assertFalse(result["sent"])
        self.assertEqual(flow.writes,[])

    def test_real_shaped_preference_refresh_and_dispatch(self):
        flow=FakeFairyFlow(duplicates=True)
        flow.refresh_plan=[[4,8,7],[8,7,8]]
        # Read the official fixture reward, select its name without guessing.
        from lanyue_fairy_preference_policy import REWARDS
        rewards=dict(flow.policy["tasks"][4]["rewards"][0])
        name=next(k for k,v in REWARDS.items() if v in rewards)
        pref={"mode":"top","groups":[[name],[],[]],"fallback":False,"scope":"all"}
        with patch("teacher_trial.enter",lambda caller,slot:caller.enter(slot)), redirect_stdout(StringIO()):
            result=runner.run_fairy_dispatch(flow,copy.deepcopy(flow.info),0,preferences=pref,sleep=None)
        self.assertEqual(result["dispatched"][0]["pos"],0)
        self.assertEqual(flow.writes[0],(runner.ROUTE_REFRESH,{"type":0}))
        self.assertEqual(flow.writes[1][0],runner.ROUTE_COLLECT)
        self.assertEqual(flow.info["everyDaySetting"]["fairyRefreshTicketDayNum"],0)

    def test_default_policy_is_exact_official_268(self):
        policy = runner._policy_default()
        self.assertEqual(policy["help"], {"stalls": 3, "free_refresh": 2, "ticket_refresh_max": 50, "send": 2})
        self.assertEqual(set(policy["tasks"]), set(range(1, 25)))
        self.assertEqual(len(policy["prop_classes"]), 11)
        self.assertEqual(policy["tasks"][4]["primary"], ((190040001, 1), (190040001, 2), (190040001, 3), (190040001, 4), (190040001, 5)))
        self.assertEqual(policy["tasks"][4]["secondary"], 1)
        self.assertEqual(policy["tasks"][7]["rewards"], ((("101012001", 1), ("101042005", 5)), (("101012001", 1), ("101042006", 5))))
        self.assertEqual(runner._checked_policy(policy), policy)

    def test_policy_tampering_is_rejected(self):
        for mutate in (lambda p: p["help"].__setitem__("send", "bad"), lambda p: p["tasks"].pop(24),
                       lambda p: p["tasks"][4].__setitem__("rewards", ()), lambda p: p.__setitem__("extra", 1)):
            policy = copy.deepcopy(runner._policy_default())
            mutate(policy)
            with self.assertRaises(RuntimeError) as caught:
                runner._checked_policy(policy)
            self.assertIn("内置派遣策略格式异常", str(caught.exception))

    def test_arguments_are_strict(self):
        flow, info = FakeFairyFlow(), FakeFairyFlow().info
        for slot in (True, -1, 8, "0"):
            with self.assertRaises(ValueError):
                runner.run_fairy_dispatch(flow, info, slot)
        for flag in (1, 0, None, "yes"):
            with self.assertRaises(ValueError):
                runner.run_fairy_dispatch(flow, info, 0, claim_first=flag)
        self.assertEqual(flow.writes, [])


class FairyBehaviorTests(unittest.TestCase):
    def run_fake(self, flow, claim_first=True, sleeps=None):
        sleeps = [] if sleeps is None else sleeps
        out = StringIO()
        info = copy.deepcopy(flow.info)
        with patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(out):
            result = runner.run_fairy_dispatch(flow, info, 0, claim_first=claim_first, sleep=sleeps.append)
        return result, info, out.getvalue(), sleeps

    def test_single_character_dispatch_with_bag_fairy(self):
        for kind in ("absent", "null", "empty"):
            with self.subTest(kind=kind):
                flow = FakeFairyFlow(slot_ids=(4, 8, 7))
                bag_fairy = flow.info.pop("p2")["equipments"]["fairy"]
                if kind != "absent":
                    flow.info["p2"] = None if kind == "null" else {}
                flow.info["bag"]["fairy"][B] = bag_fairy
                result, info, _, _ = self.run_fake(flow)
                self.assertEqual(result["dispatched"], [{"pos": 0, "ids": (B, A), "task": "星斗探险"}])
                self.assertEqual(flow.writes, [(runner.ROUTE_COLLECT, {"pos": 0, "ids": [B, A]})])
                self.assertEqual(info["everyDaySetting"]["fairySendDayNum"], 1)
                self.assertFalse(flow.halted)

    def test_single_character_without_equipped_fairy_claims_and_dispatches_from_bag(self):
        flow = FakeFairyFlow(slot_ids=(4, 8, 7), claimed=(True, False, False))
        for role in ("p1", "p2"):
            fairy = flow.info[role]["equipments"].pop("fairy")
            flow.info["bag"]["fairy"][fairy["entityId"]] = fairy
        flow.info.pop("p2")
        result, info, out, _ = self.run_fake(flow)
        self.assertEqual(result["claimed"], [0])
        self.assertEqual(result["dispatched"], [{"pos": 0, "ids": (B, A), "task": "星斗探险"}])
        self.assertEqual([route for route, _ in flow.writes], [runner.ROUTE_REWARD, runner.ROUTE_COLLECT])
        self.assertEqual(info["everyDaySetting"]["fairySendDayNum"], 1)
        self.assertFalse(flow.halted)
        self.assertIn("已领取档位0", out)

    def test_unoccupied_equipment_slot_uses_bag_or_skips(self):
        for body in (None, {}, "absent"):
            with self.subTest(body=body):
                flow = FakeFairyFlow(slot_ids=(4, 8, 7))
                flow.info.pop("p2")
                if body == "absent":
                    flow.info["p1"]["equipments"].pop("fairy")
                else:
                    flow.info["p1"]["equipments"]["fairy"] = body
                result, _, out, _ = self.run_fake(flow)
                self.assertEqual(result["status"], "no_action")
                self.assertFalse(flow.halted)
                self.assertEqual(flow.writes, [])
                self.assertIn("没有满足要求的空闲幻兽", out)

    def test_invalid_existing_role_or_fairy_still_refuses_writes(self):
        for mutator in (
                lambda info: info.pop("p1"),
                lambda info: info.update(p1={}),
                lambda info: info.update(p2="missing"),
                lambda info: info.update(p2={"name":"有角色"}),
                lambda info: info["p1"]["equipments"].update(fairy=[]),
                lambda info: info["p1"]["equipments"].update(fairy={"id":"190040001"})):
            with self.subTest(mutator=mutator):
                flow = FakeFairyFlow(slot_ids=(4, 8, 7))
                mutator(flow.info)
                with self.assertRaises(RuntimeError):
                    self.run_fake(flow)
                self.assertTrue(flow.halted)
                self.assertEqual(flow.writes, [])

    def test_free_refresh_then_dispatch_then_second_free_refresh(self):
        flow = FakeFairyFlow(duplicates=True)
        flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
        sleeps = []
        result, info, out, seen = self.run_fake(flow, sleeps=sleeps)
        self.assertEqual(result["claimed"], [])
        self.assertEqual(result["dispatched"], [{"pos": 0, "ids": (B, F), "task": "星斗探险"}])
        self.assertEqual(result["refreshed"], 2)
        self.assertEqual([r[0] for r in flow.writes], [runner.ROUTE_REFRESH, runner.ROUTE_COLLECT, runner.ROUTE_REFRESH])
        self.assertEqual(flow.writes[0][1], {"type": 0})
        self.assertEqual(flow.writes[1][1], {"pos": 0, "ids": [B, F]})
        self.assertEqual(flow.writes[2][1], {"type": 0})
        self.assertEqual(flow.info["everyDaySetting"], {"fairyRefreshDayNum": 2, "fairyRefreshTicketDayNum": 0, "fairySendDayNum": 1})
        self.assertEqual(info["fairyCollectData"]["0"]["fairy"], [B, F])
        self.assertEqual(flow.info["fairyCollectData"]["0"]["expiredTime"], NOW + 1800000)
        self.assertEqual(info["bag"]["item"], flow.info["bag"]["item"])
        self.assertEqual(seen, [runner.SLEEP] * 3)
        self.assertTrue(result["sent"]); self.assertIn("已使用一次免费刷新", out)

    def test_claim_then_dispatch_uses_released_fairies_and_checks_inventory(self):
        flow = FakeFairyFlow(claimed=(True, False, False), duplicates=True)
        flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
        result, info, out, _ = self.run_fake(flow)
        self.assertEqual(result["claimed"], [0])
        self.assertEqual(result["gains"], {"101042001": 5, "101012001": 1})
        self.assertEqual(result["dispatched"], [{"pos": 0, "ids": (B, F), "task": "星斗探险"}])
        self.assertEqual([r[0] for r in flow.writes], [runner.ROUTE_REWARD, runner.ROUTE_REFRESH, runner.ROUTE_COLLECT, runner.ROUTE_REFRESH])
        self.assertEqual(flow.writes[0][1], {"pos": 0})
        self.assertEqual(info["bag"]["item"]["101042001"], {"id": "101042001", "count": 5, "isConsume": 0})
        self.assertEqual(info["bag"]["item"]["101012001"], {"id": "101012001", "count": 1, "isConsume": 1})
        self.assertEqual(info["bag"]["item"]["999997"]["count"], 2)
        self.assertEqual(result["refreshed"], 2)
        self.assertIn("已领取档位0", out)

    def test_claim_first_false_skips_claim_and_occupied_fairies_prevent_wasteful_refresh(self):
        flow = FakeFairyFlow(claimed=(True, True, True))
        result, info, out, _ = self.run_fake(flow, claim_first=False)
        self.assertEqual(flow.writes, [])
        self.assertEqual(flow.info["fairyCollectData"]["0"]["fairy"], [A, B])
        self.assertEqual(result["status"], "no_action"); self.assertFalse(result["sent"])
        self.assertIn("当前没有可安全领取", out)

    def test_higher_grade_dispatched_first_and_then_second_idle_slot(self):
        flow = FakeFairyFlow(duplicates=True); flow.refresh_plan = [[3, 4, 7]]
        result, info, _, _ = self.run_fake(flow)
        self.assertEqual(result["claims"] if "claims" in result else result["claimed"], [])
        self.assertEqual(result["dispatched"], [{"pos": 0, "ids": (B, A), "task": "星斗探险"}, {"pos": 1, "ids": (F, E), "task": "星斗探险"}])
        self.assertEqual(result["refreshed"], 1)
        self.assertEqual([r[0] for r in flow.writes], [runner.ROUTE_REFRESH, runner.ROUTE_COLLECT, runner.ROUTE_COLLECT])
        self.assertEqual(flow.info["everyDaySetting"]["fairySendDayNum"], 2)

    def test_already_compatible_dispatched_before_refresh(self):
        flow = FakeFairyFlow(slot_ids=(4, 8, 7), duplicates=True); flow.refresh_plan = [[8, 7, 8]]
        result, _, _, _ = self.run_fake(flow)
        self.assertEqual([r[0] for r in flow.writes], [runner.ROUTE_COLLECT, runner.ROUTE_REFRESH, runner.ROUTE_REFRESH])
        self.assertEqual(result["refreshed"], 2)

    def test_quota_exhaustion_stops_without_refresh(self):
        flow = FakeFairyFlow(); flow.info["everyDaySetting"]["fairySendDayNum"] = 2
        result, _, out, _ = self.run_fake(flow)
        self.assertEqual(flow.writes, []); self.assertEqual(result["refreshed"], 0)
        self.assertIn("今日派遣次数已用完", out)

    def test_free_refresh_exhausted_without_match_never_pays(self):
        flow = FakeFairyFlow(); flow.refresh_plan = [[8, 7, 8], [7, 8, 7]]
        result, _, _, _ = self.run_fake(flow)
        self.assertEqual([r[0] for r in flow.writes], [runner.ROUTE_REFRESH, runner.ROUTE_REFRESH])
        self.assertEqual(result["refreshed"], 2); self.assertEqual(result["dispatched"], [])
        self.assertNotIn(1, [params.get("type") for _, params in flow.writes])

    def test_existing_fairy_stack_is_reused_not_double_counted(self):
        # Pre-existing stacks of both classes are increased in place without using extra slots.
        flow = FakeFairyFlow(claimed=(True, False, False))
        flow.info["bag"]["item"]["101042001"] = {"id": "101042001", "count": 10, "isConsume": 0}
        flow.info["bag"]["item"]["101012001"] = {"id": "101012001", "count": 7, "isConsume": 1}
        flow.refresh_plan = [[8, 7, 8], [8, 7, 8]]
        self.run_fake(flow)
        self.assertEqual(flow.info["bag"]["item"]["101042001"]["count"], 15)
        self.assertEqual(flow.info["bag"]["item"]["101012001"]["count"], 8)

    def test_no_room_skips_claim_without_write(self):
        flow = FakeFairyFlow(claimed=(True, False, False)); flow.info["everyDaySetting"]["fairySendDayNum"] = 2
        flow.info["bag"]["consumablesBagMax"] = 2
        flow.info["bag"]["item"]["999990"] = {"id": "999990", "count": 1, "isConsume": 1}
        result, info, _, _ = self.run_fake(flow)
        self.assertEqual(flow.entries, 1); self.assertEqual(flow.writes, [])
        self.assertEqual(result["kept_for_space"], [0]); self.assertEqual(info["fairyCollectData"]["0"]["fairy"], [A, B])

    def test_existing_wrong_class_fails_before_write(self):
        flow = FakeFairyFlow(claimed=(True, False, False)); flow.refresh_plan = [[8, 7, 8], [8, 7, 8]]
        flow.info["bag"]["item"]["101042001"] = {"id": "101042001", "count": 1, "isConsume": 1}
        with self.assertRaises(RuntimeError) as caught:
            self.run_fake(flow)
        self.assertIn("已有奖励物品与官方背包分类不符", str(caught.exception)); self.assertEqual(flow.writes, []); self.assertTrue(flow.halted)

    def test_wire_failures_do_not_retry(self):
        for kind in ("transport_fault", "code_fault"):
            for route in (runner.ROUTE_REWARD, runner.ROUTE_COLLECT, runner.ROUTE_REFRESH):
                slot_ids = (4, 8, 7) if route == runner.ROUTE_COLLECT else (12, 8, 7)
                flow = FakeFairyFlow(slot_ids=slot_ids, claimed=(route == runner.ROUTE_REWARD, False, False)); flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
                setattr(flow, kind, route)
                with self.assertRaises(RuntimeError) as caught:
                    self.run_fake(flow)
                self.assertIn("停止且不重发", str(caught.exception)); self.assertEqual(len(flow.writes), 1); self.assertTrue(flow.halted)

    def test_paid_or_unexpected_consume_stops_after_write(self):
        for route in (runner.ROUTE_REWARD, runner.ROUTE_COLLECT, runner.ROUTE_REFRESH):
            slot_ids = (4, 8, 7) if route == runner.ROUTE_COLLECT else (12, 8, 7)
            flow = FakeFairyFlow(slot_ids=slot_ids, claimed=(route == runner.ROUTE_REWARD, False, False)); flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
            flow.consume_override = [{"type": "coin", "subType": "ticket", "count": 1}]
            with self.assertRaises(RuntimeError) as caught:
                self.run_fake(flow)
            self.assertIn("消耗", str(caught.exception)); self.assertEqual(len(flow.writes), 1); self.assertTrue(flow.halted)

    def test_claim_reply_give_exact_or_omitted_but_wrong_is_rejected(self):
        flow = FakeFairyFlow(claimed=(True, False, False)); flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
        good = {"code": 200, "give": copy.deepcopy(REWARD_ROWS[8006]), "consume": []}
        with patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(StringIO()):
            info = copy.deepcopy(flow.info)
            flow.extra_reply[runner.ROUTE_REWARD] = {"give": copy.deepcopy(good["give"]), "consume": []}
            result = runner.run_fairy_dispatch(flow, info, 0, sleep=lambda _: None)
        self.assertEqual(result["claimed"], [0])
        flow = FakeFairyFlow(claimed=(True, False, False)); flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
        flow.extra_reply[runner.ROUTE_REWARD] = {"give": [{"type": "item", "subType": "101042001", "count": 6}]}
        with self.assertRaises(RuntimeError) as caught:
            self.run_fake(flow)
        self.assertIn("回包奖励与官方任务不符", str(caught.exception)); self.assertEqual(len(flow.writes), 1)

    def test_claim_postcheck_anomalies_stop_after_single_write(self):
        for anomaly in ("claim_not_cleared", "claim_wrong_delta", "claim_wrong_class", "claim_rune", "claim_lost", "claim_extra_stack", "claim_other_slot", "claim_quota", "wallet"):
            with self.subTest(anomaly=anomaly):
                flow = FakeFairyFlow(claimed=(True, False, False)); flow.refresh_plan = [[8, 7, 8], [8, 7, 8]]; flow.anomaly = anomaly
                with self.assertRaises(RuntimeError):
                    self.run_fake(flow)
                self.assertEqual(len(flow.writes), 1); self.assertTrue(flow.halted)

    def test_dispatch_postcheck_anomalies_stop_after_single_write(self):
        for anomaly in ("dispatch_wrong_ids", "dispatch_not_running", "dispatch_quota_same", "dispatch_other_ticket", "dispatch_inventory", "dispatch_other_slot", "dispatch_wrong_task", "wallet"):
            with self.subTest(anomaly=anomaly):
                flow = FakeFairyFlow(slot_ids=(4, 8, 7)); flow.anomaly = anomaly
                with self.assertRaises(RuntimeError):
                    self.run_fake(flow)
                self.assertEqual(len(flow.writes), 1); self.assertTrue(flow.halted)

    def test_dispatch_reply_with_unexpected_reward_stops_after_write(self):
        for key in ("give", "reward"):
            flow = FakeFairyFlow(slot_ids=(4, 8, 7)); flow.extra_reply[runner.ROUTE_COLLECT] = {key: [{"type": "item", "subType": "101042001", "count": 5}]}
            with self.assertRaises(RuntimeError) as caught:
                self.run_fake(flow)
            self.assertIn("意外发奖", str(caught.exception)); self.assertEqual(len(flow.writes), 1)

    def test_refresh_postcheck_anomalies_stop_after_single_write(self):
        for anomaly in ("refresh_no_quota", "refresh_ticket_quota", "refresh_send_quota", "refresh_inventory", "refresh_bad_reward", "wallet"):
            with self.subTest(anomaly=anomaly):
                flow = FakeFairyFlow(); flow.refresh_plan = [[8, 7, 8], [8, 7, 8]]; flow.anomaly = anomaly
                with self.assertRaises(RuntimeError):
                    self.run_fake(flow)
                self.assertEqual(len(flow.writes), 1); self.assertTrue(flow.halted)

    def test_refresh_never_changes_other_slots_running_but_fault_is_caught(self):
        # A running copy should remain byte-identical across a valid refresh.
        flow = FakeFairyFlow(); flow.info["fairyCollectData"]["0"].update(fairy=[A, B], expiredTime=NOW + 100000); flow.refresh_plan = [[4, 8, 7], [8, 7, 8]]
        # With A/B occupied there is no available pair; refresh is deliberately not requested.
        result, _, _, _ = self.run_fake(flow)
        self.assertEqual(flow.writes, []); self.assertEqual(result["refreshed"], 0)
        # Extra non-primary fairies leave one available pair, so the next step is a free refresh.
        flow = FakeFairyFlow(slot_ids=(4, 8, 7), extra=True); flow.refresh_plan = [[8, 7, 8], [8, 7, 8]]; flow.anomaly = "refresh_running_change"
        with self.assertRaises(RuntimeError) as caught:
            self.run_fake(flow)
        self.assertIn("非空闲档位发生变化", str(caught.exception)); self.assertEqual(len(flow.writes), 2)

    def test_refresh_oserror_after_write_stops(self):
        flow = FakeFairyFlow(); flow.refresh_fail = True
        with self.assertRaises(RuntimeError) as caught:
            self.run_fake(flow)
        # Initial entry also fails, so no write occurred.
        self.assertIn("刷新存档失败", str(caught.exception)); self.assertEqual(flow.writes, [])


if __name__ == "__main__":
    unittest.main()
