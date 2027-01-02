"""v0.46 周常免费 PvE 批：离线验证镇妖塔与蛮荒单人版的成功、容量和停止边界。"""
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
import lanyue_weekly_pve_runner as weekly

TOWER, MAN = "RUN_DEMON_TOWER2", "RUN_MANHUANG"
ENTRY = "connector.entryHandler.entry"
WALLET = "connector.roleHandler.getUserInfo"
BEGIN = "scene.demonTowerHandler.beginChallenge"
END = "scene.demonTowerHandler.endChallenge"
RUNES = "scene.demonTowerHandler.getReward"
SELECT = "scene.demonTowerHandler.switchToLayer"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
CHEST = "scene.copyHandler.getDungeonTreasureDrop"
REWARD = "scene.copyHandler.getDungeonTreasureReward"
FINISH = "scene.copyHandler.finishSingleCopy"
MAT, RUNE = "111111", "222222"
TOWER_POLICY = {"layers": {str(i): {"items": {MAT: 0}, "runes": frozenset({RUNE}),
                                      "required_runes": 5} for i in range(1, 17)}}
MAN_POLICY = {"share_id": weekly.SHARE_ID, "max": 10, "stages": {
    str(mid): {"mid": mid + 10000, "name": "离线周常%d" % i, "classes": {MAT: 0}}
    for i, mid in enumerate(weekly.MULTI_IDS)}}


class FakeBase:
    uid = "weekly-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.requests, self.errors, self.consume, self.hooks = [], {}, {}, {}
        self.halted = False
        self.info = {"uid": self.uid, "_id": "weekly-role", "bag": {
            "itemBagMax": 84, "consumablesBagMax": 25, "item": {
                "existing": {"id": "999997", "count": 2, "isConsume": 0},
                "potion": {"id": "999999", "count": 1, "isConsume": 1},
            }}}

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def failure(self, name):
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

    def add_gain(self, rows):
        bag = self.info["bag"]["item"]
        for row in rows:
            if not isinstance(row, dict):
                continue
            pid, count = row.get("subType"), row.get("count")
            if type(count) is not int or count <= 0:
                continue
            if row.get("type") == "item" and pid == MAT:
                stack = next((v for v in bag.values() if v.get("id") == MAT and v.get("isConsume") == 0), None)
                if stack is not None:
                    stack["count"] += count
                else:
                    bag["gain-%d" % len(bag)] = {"id": MAT, "count": count, "isConsume": 0}
            elif row.get("type") == "rune" and pid == RUNE:
                key = "rune-gain-%d" % len(self.info["bag"]["rune"])
                self.info["bag"]["rune"][key] = {"id": RUNE, "count": count}

    def common(self, route, params):
        if route == ENTRY:
            failed = self.failure("entry")
            return failed if failed is not None else {"code": 200, "info": copy.deepcopy(self.info)}
        if route == WALLET:
            failed = self.failure("wallet")
            return failed if failed is not None else {"code": 200, "user": copy.deepcopy(self.wallet)}
        return None


class FakeTowerFlow(FakeBase):
    def __init__(self, count=3, rune_max=10, item_max=84, initial_runes=None):
        super().__init__()
        self.info["everyDaySetting"] = {"demonTowerResetTime": 1797724800000}
        self.info["demonTower"] = {"count": count, "cur": {"layer": 3, "index": -1},
                                   "bestRecord": {"layer": 3}}
        self.info["bag"].update(runeBagMax=rune_max, rune=copy.deepcopy(initial_runes or {}))
        self.info["bag"]["itemBagMax"] = item_max
        self.rewards, self.pending, self.give_rows = 0, None, None

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        common = self.common(route, params)
        if common is not None:
            return common
        name = {BEGIN: "begin", END: "end", RUNES: "reward", SELECT: "select"}[route]
        failed = self.failure(name)
        if failed is not None:
            return failed
        if name == "select":
            cur=self.info["demonTower"]["cur"]
            target=params.get("layer")
            if set(params)!={"layer"} or type(target) is not int:
                raise AssertionError("bad layer selection")
            if target==cur["layer"] and cur["index"]!=4:
                raise AssertionError("same-group reselect requires completed terminal")
            if target!=cur["layer"] and (cur["index"]!=-1 or abs(target-cur["layer"])!=1):
                raise AssertionError("cannot discard progress or jump groups")
            cur.update(layer=target,index=-1)
            if name in self.hooks:
                self.hooks[name](self)
            return self.reply(name)
        if name == "begin":
            if params != {"type": 0}:
                raise AssertionError("bad tower begin")
        elif name == "end":
            if params != {"win": 1, "maxCombo": 9, "killMonsterCnt": 66,
                          "useMagicWeaponCnt": 0, "useBossCardCnt": 0}:
                raise AssertionError("bad tower end")
            self.pending = 100 + self.rewards
        else:
            if params != {"index": self.pending}:
                raise AssertionError("bad tower reward index")
            rows = copy.deepcopy(self.give_rows) if self.give_rows is not None else [
                {"type": "rune", "subType": RUNE, "count": 1},
                {"type": "item", "subType": MAT, "count": 1}]
            self.add_gain(rows)
            self.rewards += 1
            if self.rewards % 5 == 0:
                self.info["demonTower"]["count"] -= 1
            if name in self.hooks:
                self.hooks[name](self)
            result = self.reply(name)
            result["give"] = rows
            return result
        if name == "end":
            if name in self.hooks:
                self.hooks[name](self)
            result = self.reply(name)
            result["give"] = [{"dropIndex": self.pending}]
            return result
        if name in self.hooks:
            self.hooks[name](self)
        return self.reply(name)


class FakeManFlow(FakeBase):
    def __init__(self, remain=3, passes=None):
        super().__init__()
        self.info["everyDaySetting"] = {"resetTime": 1797724800000}
        self.info["dungeonTreasure"] = {"1400100": {"remainCnt": remain, "t": 1797724800001}}
        self.info["dungeon"] = {str(mid): {"passNum": n} for mid, n in (passes or {1400101: 2, 1400102: 1}).items()}
        self.client_rnd, self.server_rnd, self.active, self.pending = None, 4321, False, []
        self.drop_rows = [{"dropIndex": 7}]
        self.give_rows, self.apply_rows = None, None

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        common = self.common(route, params)
        if common is not None:
            return common
        name = {CREATE: "create", CHEST: "getdrop", REWARD: "reward", FINISH: "finish"}[route]
        failed = self.failure(name)
        if failed is not None:
            return failed
        if name == "create":
            if params.get("mid") not in [v["mid"] for v in MAN_POLICY["stages"].values()]:
                raise AssertionError("bad manhuang stage")
            self.client_rnd = params["rnd"]
            self.active = True
            if "create" in self.hooks:
                self.hooks["create"](self)
            result = self.reply(name)
            result["rnd"] = self.server_rnd
            return result
        if name == "getdrop":
            if not self.active or params != {}:
                raise AssertionError("bad chest query")
            self.pending = [row.get("dropIndex", i) for i, row in enumerate(self.drop_rows) if isinstance(row, dict)]
            if "getdrop" in self.hooks:
                self.hooks["getdrop"](self)
            result = self.reply(name)
            result["drop"] = copy.deepcopy(self.drop_rows)
            return result
        if name == "reward":
            if not self.pending or params.get("i") != self.pending[0]:
                raise AssertionError("bad chest reward index")
            self.pending.pop(0)
            rows = copy.deepcopy(self.give_rows) if self.give_rows is not None else [
                {"type": "item", "subType": MAT, "count": 2}]
            self.add_gain(copy.deepcopy(rows if self.apply_rows is None else self.apply_rows))
            if "reward" in self.hooks:
                self.hooks["reward"](self)
            result = self.reply(name)
            result["give"] = rows
            return result
        if not self.active or params != {"win": 1, "rnd": self.client_rnd ^ self.server_rnd, "star": 3}:
            raise AssertionError("bad manhuang finish")
        self.info["dungeonTreasure"]["1400100"]["remainCnt"] -= 1
        self.active = False
        if "finish" in self.hooks:
            self.hooks["finish"](self)
        return self.reply(name)


def run_tower(flow, rounds=1, slot=0, policy=None, target_layer="best"):
    sleeps = []
    with redirect_stdout(io.StringIO()):
        result = weekly.run_tower(flow, flow.info, slot, rounds, sleep=sleeps.append,
                                  policy=TOWER_POLICY if policy is None else policy, target_layer=target_layer)
    return result, sleeps


def run_man(flow, rounds=1, slot=0, policy=None, target_mid=None):
    sleeps = []
    with patch.object(weekly.random, "randint", return_value=17), redirect_stdout(io.StringIO()):
        result = weekly.run_manhuang(flow, flow.info, slot, rounds, sleep=sleeps.append,
                                     policy=MAN_POLICY if policy is None else policy,
                                     target_mid=target_mid)
    return result, sleeps


class WeeklyCatalogPolicyTests(unittest.TestCase):
    def test_manual_goal_and_round_limit_are_both_saved(self):
        engine = object.__new__(LegacyEngine)
        self.assertEqual(engine.validate([MAN], {MAN: {"rounds":"2"}})["MANHUANG_MANUAL_GOAL"], 0)
        for goal, name in (("1410101","九江穴"),("1410113","北冥")):
            saved = catalog.normalize_options(MAN, {"goal":goal,"rounds":"4"})
            self.assertEqual(saved, {"goal":goal,"rounds":"4","pickup_ms":1200,"round_ms":1200})
            self.assertIn(name, summarize_options(TASKS[MAN],saved))
            cfg = engine.validate([MAN], {MAN:saved})
            self.assertEqual(cfg["MANHUANG_MANUAL_GOAL"],int(goal))
            self.assertEqual(cfg["MANHUANG_SOLO_ROUNDS"],4)
        for bad in (True, None, "1400101", "1410114", 1410101):
            with self.assertRaises(ValueError):
                catalog.normalize_options(MAN, {"goal":bad})

    def test_manual_goal_routes_selected_stage_to_guarded_single_player_runner(self):
        import ast
        import runpy
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            engine = LegacyEngine(Path(tmp))
            opts = {MAN: {"goal": "1410102"}}
            cfg = engine.validate([MAN], opts)
            engine._prepare_run("goal", [MAN], opts, cfg)
            env = runpy.run_path(str(engine.root/"runs/goal/runtime/gui_config.py"))
        self.assertEqual(env["MANHUANG_MANUAL_GOAL"], 1410102)
        source = Path(__file__).resolve().parents[1]/"engine/core/daily_auto.py"
        tree = ast.parse(source.read_text("utf-8-sig"))
        branch = min((n for n in ast.walk(tree) if isinstance(n, ast.If)
                      and "蛮荒自选关卡" in ast.unparse(n)), key=lambda n: len(ast.unparse(n)))
        calls = []
        env.update(MANHUANG_ADAPTER=True, RUN_MANHUANG=True, RECORD_INDEX=0,
                   flow=object(), info={},
                   _step=lambda *args, **kwargs: calls.append((args, kwargs)))
        exec(compile(ast.Module([branch], type_ignores=[]), str(source), "exec"), env)
        self.assertEqual(len(calls), 1)
        args, kwargs = calls[0]
        self.assertIs(args[1], weekly.run_manhuang)
        self.assertEqual(args[4:], (0, 1))
        self.assertEqual(args[5], 1)
        self.assertEqual(kwargs, {"target_mid": 1400102})
        self.assertEqual(env["MANHUANG_SOLO_ROUNDS"], 1)
        # Auto mode still routes to the original highest-cleared selection.
        env.update(MANHUANG_MANUAL_GOAL=0, MANHUANG_SOLO_ROUNDS=3)
        calls.clear()
        exec(compile(ast.Module([branch], type_ignores=[]), str(source), "exec"), env)
        self.assertEqual(calls[0][1], {"target_mid": None})
        self.assertEqual(calls[0][0][5], 3)

    def test_chest_snapshot_requires_markers_and_real_balance(self):
        from lanyue_main_stage_status import manhuang_extra
        from lanyue.query_engine import ReadOnlyQueryRunner
        runner = object.__new__(ReadOnlyQueryRunner)
        info = {"dungeon":{"48":{"passNum":2}}, "everyDaySetting":{"resetTime":3},
                "dungeonTreasure":{"1400100":{"remainCnt":0,"t":1}}}
        raw = {"slot":0,"stages":[{"mid":i,"name":"关","passNum":1} for i in range(1,82)],"manhuang":[None]*13}
        self.assertEqual(manhuang_extra(info),{"remain":0,"main48":2})
        with patch.object(catalog,"_local_mh_guide",return_value={"limit":10}):
            for n in (0,10,11,True,None,-1,"2"):
                raw["mh_extra"] = {"remain":n,"main48":False}
                extra = runner._normalize("main_stage_status",raw)["mh_extra"]
                self.assertEqual(extra,{"remain": n if type(n) is int and 0<=n<=10 else None,"main48":None})
        del info["everyDaySetting"]
        self.assertIsNone(manhuang_extra(info)["remain"])

    def test_guide_links_predecessors_and_treasure(self):
        import game_version
        guide = catalog._mh_guide(game_version.config_table_path("Dungeon").parent)
        self.assertEqual(len(guide["stages"]),13)
        self.assertEqual(guide["stages"]["1410101"]["prev"],"东极妙严宫")
        self.assertEqual(guide["stages"]["1410102"]["prev"],"九江穴")
        self.assertIn("荒狰玉骨",guide["stages"]["1410102"]["materials"])

    def test_manhuang_counts_are_not_guessed(self):
        from lanyue_main_stage_status import manhuang_counts
        from lanyue.query_engine import ReadOnlyQueryRunner
        rows = {"1400101":{"passNum":0},"1400102":{"passNum":3},"1400103":{"passNum":True},
                "1400104":{"passNum":-1},"1410105":{"passNum":9},"1400113":{"passNum":1}}
        counts = manhuang_counts({"dungeon":rows})
        self.assertEqual(counts,[0,3]+[None]*10+[1])
        self.assertEqual(manhuang_counts({}), [None]*13)
        raw = {"slot":0,"stages":[{"mid":i,"name":"关","passNum":1} for i in range(1,82)],"manhuang":counts}
        runner = object.__new__(ReadOnlyQueryRunner)
        self.assertEqual(runner._normalize("main_stage_status",raw)["manhuang"],counts)
        raw["manhuang"] = counts[1:]
        self.assertNotIn("manhuang",runner._normalize("main_stage_status",raw))

    def test_catalog_and_round_choices(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(TASKS), 102)
        self.assertEqual(len(REAL_TASK_KEYS), 78)
        self.assertEqual(list(REAL_TASK_KEYS[REAL_TASK_KEYS.index("RUN_XIANJING_CLAIM") + 1:][:2]), [TOWER, MAN])
        rows = {t["key"]: t for t in public_catalog()["tasks"]}
        for key, label, original, summary in (
            (TOWER, "镇妖塔", "镇妖塔 · 免费挑战与灵符符魂领取", "最高纪录层段（不切层） · 最多 {n} 轮"),
            (MAN, "上古蛮荒 · 自选关卡免费宝箱", "上古蛮荒 · 自选关卡免费宝箱", "单人版最高已通关 · 最多{n}轮 · 只领共享宝箱材料"),
        ):
            with self.subTest(key=key):
                task = TASKS[key]
                # 展示名可用短名，original_name 仍保留原版全名。
                self.assertEqual((task["label"], task["original_name"]), (label, original))
                self.assertFalse(task["paid"])
                if key == TOWER:
                    self.assertEqual(default_options(key), {"layer": "best", "rounds": "1", "pickup_ms":1200,"battle_wait_ms":1200})
                    self.assertEqual([(o["key"], o["default"], [c["value"] for c in o["choices"]]) for o in task["options"][:2]],
                                     [("layer", "best", ["best", "current"] + [str(i) for i in range(1, 17)]),
                                      ("rounds", "1", ["1", "2", "3", "4", "5"])])
                else:
                    self.assertEqual(default_options(key), {"rounds": "1", "goal": "auto", "pickup_ms":1200,"round_ms":1200})
                    self.assertEqual([(o["key"], o["default"], [c["value"] for c in o["choices"]]) for o in task["options"][:2]],
                                     [("rounds", "1", ["1", "2", "3", "4", "5"]),
                                      ("goal", "auto", ["auto"] + [str(i) for i in range(1410101, 1410114)])])
                for n in range(1, 6):
                    self.assertEqual(summarize_options(task, {"rounds": str(n)}), summary.format(n=n))
                if key == MAN:
                    self.assertIn("自选 九江穴 · 最多4轮", summarize_options(task, {"goal": "1410101", "rounds": "4"}))
                if key == TOWER:
                    self.assertIn("第 1–5 层", summarize_options(task, {"layer": "1", "rounds": "2"}))
                self.assertEqual(rows[key]["label"], label)
                rules = "\n".join(task["rules"])
                for phrase in ("官方", "不购买", "保留", "入包", "不重试"):
                    self.assertIn(phrase, rules)
        self.assertTrue({"RUN_DEMON_TOWER2", "RUN_MANHUANG"} <= {r[0] for r in PURE_TASKS})

    def test_engine_validates_independent_round_counts(self):
        engine = object.__new__(LegacyEngine)
        for key, field, other, title in ((TOWER, "TOWER_FREE_ROUNDS", "MANHUANG_SOLO_ROUNDS", "镇妖塔"),
                                         (MAN, "MANHUANG_SOLO_ROUNDS", "TOWER_FREE_ROUNDS", "蛮荒")):
            with self.subTest(key=key):
                self.assertEqual(engine.validate([key], {})[field], 1)
                for n in range(1, 6):
                    cfg = engine.validate([key], {key: {"rounds": str(n)}})
                    self.assertEqual((cfg[field], cfg[other]), (n, 1))
                for bad in ("0", "6", "auto", None, 1, True):
                    with self.assertRaisesRegex(ValueError, title + "：本次最多挑战轮数只能选1至5轮"):
                        engine.validate([key], {key: {"rounds": bad}})
        cfg = engine.validate([TOWER, MAN], {TOWER: {"rounds": "5"}, MAN: {"rounds": "3"}})
        self.assertEqual((cfg["TOWER_FREE_ROUNDS"], cfg["MANHUANG_SOLO_ROUNDS"]), (5, 3))

    def test_policy_routes_only_to_strict_adapters_and_disables_legacy(self):
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        for selected in ([TOWER], [MAN], [TOWER, MAN]):
            module = types.SimpleNamespace(RUN_DEMON_TOWER2=True, RUN_MANHUANG=True,
                                           DEMON_TOWER_ADAPTER=False, MANHUANG_ADAPTER=False)
            self.assertEqual(configure(module, selected, rows), set(selected))
            self.assertFalse(module.RUN_DEMON_TOWER2 or module.RUN_MANHUANG)
            self.assertEqual(module.DEMON_TOWER_ADAPTER, TOWER in selected)
            self.assertEqual(module.MANHUANG_ADAPTER, MAN in selected)

    def test_official_tables_resolve_sixteen_tower_layers_and_thirteen_solo_stages(self):
        tp = weekly._policy()
        self.assertEqual(set(tp["layers"]), {str(i) for i in range(1, 17)})
        for layer, row in tp["layers"].items():
            self.assertGreater(row["required_runes"], 0)
            self.assertTrue(row["runes"])
            self.assertTrue(all(v == 0 for v in row["items"].values()))
        mp = weekly._policy_manhuang()
        self.assertEqual((mp["share_id"], mp["max"], len(mp["stages"])), (1400100, 10, 13))
        self.assertEqual(mp["stages"]["1400101"]["mid"], 1410101)
        self.assertEqual(mp["stages"]["1400113"]["mid"], 1410113)
        self.assertTrue(all(v == 0 for s in mp["stages"].values() for v in s["classes"].values()))


class TowerBehaviorTests(unittest.TestCase):
    def test_one_round_takes_five_battles_and_keeps_all_rewards(self):
        flow = FakeTowerFlow()
        result, sleeps = run_tower(flow)
        self.assertEqual(result, {"completed": 1, "battles": 5, "items": {MAT: 5}, "runes": {RUNE: 5}})
        self.assertEqual([flow.count(r) for r in (BEGIN, END, RUNES)], [5, 5, 5])
        self.assertEqual(sleeps, [1.2] * 5)
        self.assertEqual(flow.info["demonTower"]["count"], 2)
        self.assertEqual((flow.info["demonTower"]["cur"]["layer"], flow.info["demonTower"]["cur"]["index"]), (3, -1))
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        self.assertFalse(flow.halted)

    def test_multiple_rounds_stop_at_remaining_free_count_or_reserved_capacity(self):
        flow = FakeTowerFlow(count=1, rune_max=30)
        result, sleeps = run_tower(flow, 5)
        self.assertEqual((result["completed"], result["battles"], result["runes"][RUNE]), (1, 5, 5))
        self.assertEqual(flow.info["demonTower"]["count"], 0)
        self.assertEqual(len(sleeps), 5)
        flow = FakeTowerFlow(count=5, rune_max=12)
        result, sleeps = run_tower(flow, 5)
        self.assertEqual((result["completed"], result["battles"], result["runes"][RUNE], result["items"][MAT]),
                         (2, 10, 10, 10))
        self.assertEqual(flow.info["demonTower"]["count"], 3)
        self.assertEqual(len(sleeps), 10)

    def test_zero_remaining_progress_mismatch_or_small_capacity_skip_without_writes(self):
        def count_zero(f):
            f.info["demonTower"]["count"] = 0

        def wrong_layer(f):
            f.info["demonTower"]["cur"]["layer"] = 4

        def midway(f):
            f.info["demonTower"]["cur"]["index"] = 2

        def full_runes(f):
            f.info["bag"]["runeBagMax"] = 4

        def full_items(f):
            f.info["bag"]["itemBagMax"] = 1

        for mutate in (count_zero, wrong_layer, midway, full_runes, full_items):
            with self.subTest(mutate=mutate.__name__):
                flow = FakeTowerFlow()
                mutate(flow)
                result, sleeps = run_tower(flow)
                self.assertEqual(result, {"completed": 0, "battles": 0, "gains": {}})
                self.assertEqual([flow.count(r) for r in (BEGIN, END, RUNES)], [0, 0, 0])
                self.assertEqual(sleeps, [])
                self.assertFalse(flow.halted)

    def test_invalid_arguments_and_policy_send_no_request(self):
        flow = FakeTowerFlow()
        for value in (0, 6, True, "1", None):
            with self.subTest(rounds=value), self.assertRaises(ValueError):
                weekly.run_tower(flow, flow.info, 0, value, policy=TOWER_POLICY)
        for slot in (-1, 8, True, "0"):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                weekly.run_tower(flow, flow.info, slot, 1, policy=TOWER_POLICY)
        with self.assertRaises(ValueError):
            weekly.run_tower(flow, [], 0, 1, policy=TOWER_POLICY)
        with self.assertRaises(ValueError):
            weekly.run_tower(flow, flow.info, 0, 1, policy={"layers": {}})
        self.assertEqual(flow.requests, [])

    def test_malformed_daily_state_or_wallet_is_rejected_before_writing(self):
        mutators = [
            lambda f: f.info["demonTower"].update(count=True),
            lambda f: f.info["demonTower"].update(count=-1),
            lambda f: f.info["everyDaySetting"].update(demonTowerResetTime=0),
            lambda f: f.info["everyDaySetting"].pop("demonTowerResetTime"),
            lambda f: f.info["demonTower"]["cur"].update(layer=17),
            lambda f: f.info["demonTower"]["cur"].update(index=6),
            lambda f: f.info["demonTower"].update(bestRecord=None),
            lambda f: f.info["bag"].pop("rune"),
            lambda f: f.info["bag"].update(rune=[]),
            lambda f: f.info["bag"].update(runeBagMax=True),
            lambda f: f.info["bag"]["item"].update(bad={"id": MAT, "count": True, "isConsume": 0}),
            lambda f: f.wallet.update(ticket=True),
        ]
        for mutate in mutators:
            with self.subTest(index=mutators.index(mutate)):
                flow = FakeTowerFlow()
                mutate(flow)
                with self.assertRaises(RuntimeError):
                    run_tower(flow)
                self.assertEqual([flow.count(r) for r in (BEGIN, END, RUNES)], [0, 0, 0])
                self.assertTrue(flow.halted)

    def test_write_failures_never_retry(self):
        for name, route in (("begin", BEGIN), ("end", END), ("reward", RUNES)):
            for kind in ("code", "transport", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeTowerFlow()
                    flow.errors[name] = kind
                    with self.assertRaises(RuntimeError):
                        run_tower(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertTrue(flow.halted)

    def test_consume_on_each_write_or_malformed_consume_stops(self):
        cases = ([{"count": 1}], [{"count": -1}], [{"count": True}], {"count": 0}, [1])
        for name, route in (("begin", BEGIN), ("end", END), ("reward", RUNES)):
            for consumed in cases:
                with self.subTest(name=name, consumed=consumed):
                    flow = FakeTowerFlow()
                    flow.consume[name] = consumed
                    with self.assertRaises(RuntimeError):
                        run_tower(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertTrue(flow.halted)
        flow = FakeTowerFlow()
        flow.consume["begin"] = [{"count": 0}]
        self.assertEqual(run_tower(flow)[0]["completed"], 1)

    def test_wallet_change_after_each_write_stops(self):
        for name in ("begin", "end", "reward"):
            with self.subTest(name=name):
                flow = FakeTowerFlow()
                flow.hooks[name] = lambda f: f.wallet.update(ticket=f.wallet["ticket"] + 1)
                with self.assertRaises(RuntimeError):
                    run_tower(flow)
                self.assertTrue(flow.halted)
                self.assertEqual((flow.count(BEGIN), flow.count(END), flow.count(RUNES)),
                                 {"begin": (1, 0, 0), "end": (1, 1, 0), "reward": (1, 1, 1)}[name])

    def test_bad_give_rows_are_rejected_without_retry(self):
        variants = ([], [{"type": "rune", "subType": RUNE, "count": 0}],
                    [{"type": "rune", "subType": RUNE, "count": True}],
                    [{"type": "item", "subType": RUNE, "count": 1}],
                    [{"type": "item", "subType": "999998", "count": 1}],
                    [{"type": "coin", "subType": MAT, "count": 1}], ["bad"])
        for rows in variants:
            with self.subTest(rows=rows):
                flow = FakeTowerFlow()
                flow.give_rows = rows
                with self.assertRaises(RuntimeError):
                    run_tower(flow)
                self.assertEqual((flow.count(END), flow.count(RUNES)), (1, 1))
                self.assertTrue(flow.halted)

    def test_after_round_inventory_rune_state_and_wallet_are_all_verified(self):
        def lower_item(f):
            for row in f.info["bag"]["item"].values():
                if row.get("id") == MAT:
                    row["count"] -= 1

        def raise_neutral(f):
            for row in f.info["bag"]["item"].values():
                if row.get("id") == "999997":
                    row["count"] += 1

        def remove_rune(f):
            f.info["bag"]["rune"].pop(max(f.info["bag"]["rune"]))

        def no_count(f):
            f.info["demonTower"]["count"] += 1

        def wrong_layer(f):
            f.info["demonTower"]["cur"]["layer"] = 4

        def wrong_index(f):
            f.info["demonTower"]["cur"]["index"] = 0

        def moved_marker(f):
            f.info["everyDaySetting"]["demonTowerResetTime"] += 1

        for mutate in (lower_item, raise_neutral, remove_rune, no_count, wrong_layer, wrong_index, moved_marker):
            with self.subTest(mutate=mutate.__name__):
                flow = FakeTowerFlow(initial_runes={"old": {"id": "333333", "count": 1}})
                flow.hooks["reward"] = mutate
                with self.assertRaises(RuntimeError):
                    run_tower(flow)
                self.assertEqual((flow.count(END), flow.count(RUNES)), (5, 5))
                self.assertTrue(flow.halted)

    def test_confirmed_five_battles_with_terminal_or_unlocked_progress(self):
        # Same-group terminal records allow a distinct next requested round;
        # automatic progression to another group still never crosses back.
        for cur, target, done, selects in (({"layer":3,"index":4}, 3, 2, 1),
                                          ({"layer":4,"index":-1}, 4, 1, 0)):
            with self.subTest(cur=cur, target=target):
                flow = FakeTowerFlow()
                def advance(f):
                    if f.rewards == 5:
                        f.info["demonTower"]["cur"] = dict(cur)
                        f.info["demonTower"]["bestRecord"]["layer"] = target
                flow.hooks["reward"] = advance
                result, _ = run_tower(flow, 2)
                self.assertEqual((result["completed"], result["battles"], flow.info["demonTower"]["count"]),
                                 (done, done*5, 3-done))
                self.assertEqual([flow.count(r) for r in (BEGIN, END, RUNES, SELECT)], [done*5]*3+[selects])
                self.assertFalse(flow.halted)

    def test_completed_highest_group_with_new_free_attempt_no_false_skip(self):
        # Jan 2 real logs: the previous full round finished group 16 (151–155),
        # later current/explicit modes had free count but refused index=4.
        from my_daily_execution import classify_task_output
        for goal in ("16","current","best"):
            with self.subTest(goal=goal):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"].update(cur={"layer":16,"index":4},bestRecord={"layer":16})
                guard=TaskFlow(flow,{},flow.uid)
                output=io.StringIO()
                with redirect_stdout(output):
                    result=weekly.run_tower(guard,flow.info,0,1,target_layer=goal,sleep=lambda _:None,policy=TOWER_POLICY)
                # Four is the completed previous round, not a partly completed round.
                self.assertEqual(result["completed"],1)
                self.assertEqual(flow.count(SELECT),1)
                self.assertEqual(next(p for r,p in flow.requests if r==SELECT),{"layer":16})
                self.assertLess(next(i for i,(r,_) in enumerate(flow.requests) if r==SELECT),
                                next(i for i,(r,_) in enumerate(flow.requests) if r==BEGIN))
                self.assertEqual([flow.count(r) for r in (BEGIN, END, RUNES)],[5,5,5])
                self.assertEqual(flow.info["demonTower"]["count"],0)
                self.assertEqual(flow.wallet,{"ticket":88,"yuanbao":77})
                self.assertIn("同层重新选组已确认到起点",output.getvalue())
                self.assertEqual(classify_task_output(output.getvalue(),guard.writes,guard.errors,guard.skips)["status"],"complete")

    def test_terminal_select_never_repeats_or_starts_after_unconfirmed_state(self):
        # Any failure, unchanged terminal, quota/currency/marker or bag drift
        # must prevent all new challenges; no automatic reselect retry.
        mutations=(
            lambda f:f.info["demonTower"]["cur"].update(index=4),
            lambda f:f.info["demonTower"].update(count=0),
            lambda f:f.info["demonTower"]["bestRecord"].update(layer=15),
            lambda f:f.info["everyDaySetting"].update(demonTowerResetTime=1797724800001),
            lambda f:f.info["bag"]["item"]["existing"].update(count=3),
            lambda f:f.info["bag"]["rune"].update(new={"id":"333333"}),
            lambda f:f.wallet.update(ticket=87),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutations.index(mutate)):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"].update(cur={"layer":16,"index":4},bestRecord={"layer":16})
                flow.hooks["select"]=mutate
                with self.assertRaises(RuntimeError):
                    run_tower(flow,target_layer="current")
                self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[1,0,0,0])
                self.assertTrue(flow.halted)
        for kind in ("code","transport","malformed","consume"):
            with self.subTest(kind=kind):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"]["cur"]["index"]=4
                if kind=="consume":
                    flow.consume["select"]=[{"count":1}]
                else:
                    flow.errors["select"]=kind
                with self.assertRaises(RuntimeError):
                    run_tower(flow,target_layer="current")
                self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[1,0,0,0])
                self.assertTrue(flow.halted)

    def test_terminal_or_mid_progress_protections_before_selection(self):
        from my_daily_execution import classify_task_output
        for index,count,goal,rune_max,reason in ((4,0,"current",10,"次数不足"),
                                               (2,1,"current",10,"已有中途进度"),
                                               (4,1,"4",10,"层段未解锁"),
                                               (4,1,"current",4,"灵符背包空位不足")):
            with self.subTest(index=index,count=count,goal=goal,rune_max=rune_max):
                flow=FakeTowerFlow(count=count,rune_max=rune_max)
                flow.info["demonTower"]["cur"]["index"]=index
                guard=TaskFlow(flow,{},flow.uid)
                output=io.StringIO()
                with redirect_stdout(output):
                    result=weekly.run_tower(guard,flow.info,0,1,target_layer=goal,sleep=lambda _:None,policy=TOWER_POLICY)
                self.assertEqual(result["completed"],0)
                self.assertIn(reason,output.getvalue())
                self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[0,0,0,0])
                status=classify_task_output(output.getvalue(),guard.writes,guard.errors,guard.skips)["status"]
                self.assertEqual(status,"failed" if "背包" in reason else "skipped")

    def test_all_modes_preserve_real_mid_round_and_do_not_select(self):
        from my_daily_execution import classify_task_output
        for goal in ("best","current","16","15"):
            for index in (0,1,2,3):
                with self.subTest(goal=goal,index=index):
                    flow=FakeTowerFlow(count=1)
                    flow.info["demonTower"].update(cur={"layer":16,"index":index},bestRecord={"layer":16})
                    guard=TaskFlow(flow,{},flow.uid)
                    output=io.StringIO()
                    with redirect_stdout(output):
                        result=weekly.run_tower(guard,flow.info,0,1,target_layer=goal,sleep=lambda _:None,policy=TOWER_POLICY)
                    self.assertEqual(result["completed"],0)
                    self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[0,0,0,0])
                    self.assertEqual(flow.info["demonTower"]["cur"]["index"],index)
                    self.assertIn("已有中途进度（已完成%d/5场）" % (index+1),output.getvalue())
                    self.assertEqual(classify_task_output(output.getvalue(),guard.writes,guard.errors,guard.skips)["status"],"skipped")

    def test_explicit_unlocked_different_layer_from_verified_start_selects_only_needed_steps(self):
        flow=FakeTowerFlow(count=1)
        flow.info["demonTower"]["cur"]["layer"]=1
        result,_=run_tower(flow,target_layer="3")
        self.assertEqual(result["completed"],1)
        self.assertEqual([p for r,p in flow.requests if r==SELECT],[{"layer":2},{"layer":3}])
        self.assertEqual([flow.count(r) for r in (BEGIN,END,RUNES)],[5,5,5])
        self.assertEqual(flow.info["demonTower"]["count"],0)

    def test_explicit_terminal_switches_only_after_verified_reselection(self):
        for goal, expected in (("15", [16,15]), ("14", [16,15,14])):
            with self.subTest(goal=goal):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"].update(cur={"layer":16,"index":4},bestRecord={"layer":16})
                result,_=run_tower(flow,target_layer=goal)
                self.assertEqual(result["completed"],1)
                self.assertEqual([p["layer"] for r,p in flow.requests if r==SELECT],expected)
                self.assertEqual([flow.count(r) for r in (BEGIN,END,RUNES)],[5,5,5])
                self.assertEqual(flow.info["demonTower"]["count"],0)
                self.assertEqual(flow.wallet,{"ticket":88,"yuanbao":77})
                self.assertLess(max(i for i,(r,_) in enumerate(flow.requests) if r==SELECT),
                                next(i for i,(r,_) in enumerate(flow.requests) if r==BEGIN))

    def test_explicit_terminal_identity_change_blocks_further_write(self):
        for field,value in (("uid","other-account"),("_id","other-save")):
            with self.subTest(field=field):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"].update(cur={"layer":16,"index":4},bestRecord={"layer":16})
                flow.hooks["select"]=lambda f:f.info.update({field:value})
                with self.assertRaisesRegex(RuntimeError,"身份变化"):
                    run_tower(flow,target_layer="15")
                self.assertEqual([p["layer"] for r,p in flow.requests if r==SELECT],[16])
                self.assertEqual([flow.count(r) for r in (BEGIN,END,RUNES)], [0,0,0])

    def test_best_mode_never_crosses_current_layer_even_if_already_finished(self):
        for index in (-1,4):
            with self.subTest(index=index):
                flow=FakeTowerFlow(count=1)
                flow.info["demonTower"]["cur"].update(layer=2,index=index)
                result,_=run_tower(flow,target_layer="best")
                self.assertEqual(result["completed"],0)
                self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[0,0,0,0])

    def test_terminal_selection_transport_loss_halts_taskflow_without_replay(self):
        flow=FakeTowerFlow(count=1)
        flow.info["demonTower"]["cur"]["index"]=4
        flow.errors["select"]="transport"
        guard=TaskFlow(flow,{},flow.uid)
        with redirect_stdout(io.StringIO()),self.assertRaises(BatchFatal):
            weekly.run_tower(guard,flow.info,0,1,target_layer="current",sleep=lambda _:None,policy=TOWER_POLICY)
        self.assertTrue(guard.halted)
        self.assertEqual([flow.count(r) for r in (SELECT,BEGIN,END,RUNES)],[1,0,0,0])

    def test_changed_existing_rune_is_rejected(self):
        flow = FakeTowerFlow(initial_runes={"old": {"id": "333333", "count": 1}})

        def alter(f):
            f.info["bag"]["rune"]["old"]["count"] = 2
        flow.hooks["reward"] = alter
        with self.assertRaises(RuntimeError):
            run_tower(flow)
        self.assertEqual(flow.count(RUNES), 5)
        self.assertTrue(flow.halted)

    def test_taskflow_transport_losses_halt_guard(self):
        for name, route in (("begin", BEGIN), ("end", END), ("reward", RUNES)):
            with self.subTest(name=name):
                flow = FakeTowerFlow()
                flow.errors[name] = "transport"
                guard = TaskFlow(flow, {}, flow.uid)
                with redirect_stdout(io.StringIO()), self.assertRaises(BatchFatal):
                    weekly.run_tower(guard, flow.info, 0, 1, sleep=lambda _: None, policy=TOWER_POLICY)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(route), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(END, {})
                self.assertEqual(len(flow.requests), before)


class ManhuangBehaviorTests(unittest.TestCase):
    def test_one_round_uses_solo_highest_cleared_stage_and_keeps_material(self):
        flow = FakeManFlow()
        result, sleeps = run_man(flow)
        self.assertEqual(result, {"completed": 1, "gains": {MAT: 2}})
        self.assertEqual([flow.count(r) for r in (CREATE, CHEST, REWARD, FINISH)], [1, 1, 1, 1])
        create = next(p for r, p in flow.requests if r == CREATE)
        self.assertEqual(create, {"mid": 1410102, "rnd": 17})
        self.assertEqual(next(p for r, p in flow.requests if r == FINISH),
                         {"win": 1, "rnd": 4321 ^ 17, "star": 3})
        self.assertEqual(flow.info["dungeonTreasure"]["1400100"]["remainCnt"], 2)
        self.assertEqual(sleeps, [1.2])
        self.assertEqual(flow.wallet, {"ticket": 88, "yuanbao": 77})
        self.assertFalse(flow.halted)

    def test_explicit_cleared_stage_does_not_switch_to_a_higher_one(self):
        flow = FakeManFlow(remain=3)
        result, sleeps = run_man(flow, 2, target_mid=1400101)
        self.assertEqual(result, {"completed": 2, "gains": {MAT: 4}})
        creates = [p for r, p in flow.requests if r == CREATE]
        self.assertEqual([p["mid"] for p in creates], [1410101, 1410101])
        self.assertEqual(flow.info["dungeonTreasure"]["1400100"]["remainCnt"], 1)
        self.assertEqual(len(sleeps), 2)
        self.assertFalse(flow.halted)

    def test_explicit_uncleared_stage_skips_without_write_or_fallback(self):
        for passes in ({1400103: 0}, {1400101: 2, 1400103: 0}, {}):
            with self.subTest(passes=passes):
                flow = FakeManFlow(passes=passes)
                result, sleeps = run_man(flow, 3, target_mid=1400103)
                self.assertEqual(result, {"completed": 0, "gains": {}})
                self.assertEqual([flow.count(r) for r in (CREATE, CHEST, REWARD, FINISH)], [0, 0, 0, 0])
                self.assertEqual(sleeps, [])
                self.assertFalse(flow.halted)

    def test_explicit_uncleared_stage_reports_exact_verified_skip(self):
        from my_daily_execution import classify_task_output
        for records in ({"1400101": {"passNum": 1}, "1400103": {"passNum": 0}},
                        {"1400101": {"passNum": 1}}, {}, {1400103: {"passNum": "0"}}):
            with self.subTest(records=records):
                flow = FakeManFlow()
                flow.info["dungeon"] = records
                guard = TaskFlow(flow, {}, flow.uid)
                log = io.StringIO()
                with redirect_stdout(log):
                    result = weekly.run_manhuang(guard, flow.info, 0, 2, sleep=lambda _:None,
                                                 policy=MAN_POLICY, target_mid=1400103)
                self.assertEqual(result, {"completed": 0, "gains": {}})
                self.assertEqual([flow.count(r) for r in (CREATE, CHEST, REWARD, FINISH)], [0,0,0,0])
                self.assertEqual(guard.writes, 0)
                status=classify_task_output(log.getvalue(),guard.writes,guard.errors,guard.skips)
                self.assertEqual(status["status"],"skipped",status)
                self.assertIn("离线周常2",status["message"])
                self.assertIn("副本首通",status["message"])

    def test_explicit_pass_record_shapes_do_not_mistake_valid_clear_for_missing(self):
        for dungeon in ({"1400103":{"passNum":"2"}},{1400103:{"passNum":2}}):
            with self.subTest(dungeon=dungeon):
                flow=FakeManFlow()
                flow.info["dungeon"]=dungeon
                result,_=run_man(flow,target_mid=1400103)
                self.assertEqual(result,{"completed":1,"gains":{MAT:2}})
                self.assertEqual([p["mid"] for r,p in flow.requests if r==CREATE],[1410103])

    def test_malformed_or_conflicting_selected_record_fails_before_write(self):
        for dungeon in ({"1400103":[]},{"1400103":{"passNum":"wrong"}},
                        {"1400103":{"passNum":True}},{1400103:{"passNum":-1}},
                        {"1400103":{"passNum":0},1400103:{"passNum":1}},
                        {"1400103":{"passNum":1},1400103:{"passNum":True}}):
            with self.subTest(dungeon=dungeon):
                flow=FakeManFlow()
                flow.info["dungeon"]=dungeon
                with self.assertRaises(RuntimeError):
                    run_man(flow,target_mid=1400103)
                self.assertEqual([flow.count(r) for r in (CREATE,CHEST,REWARD,FINISH)],[0,0,0,0])
                self.assertTrue(flow.halted)

    def test_invalid_explicit_stage_is_rejected_before_any_request(self):
        flow = FakeManFlow()
        for target in (1400100, 1400114, 1410101, True, 0, "1400101"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                run_man(flow, target_mid=target)
        self.assertEqual(flow.requests, [])

    def test_multiple_chests_in_one_round_are_each_claimed_and_checked(self):
        flow = FakeManFlow()
        flow.drop_rows = [{"dropIndex": 3}, {"dropIndex": 9}]
        result, sleeps = run_man(flow)
        self.assertEqual(result["gains"], {MAT: 4})
        self.assertEqual([flow.count(r) for r in (CHEST, REWARD, FINISH)], [1, 2, 1])
        self.assertEqual([p["i"] for r, p in flow.requests if r == REWARD], [3, 9])
        self.assertEqual(sleeps, [1.2, 1.2])

    def test_multiple_rounds_stop_at_free_remaining(self):
        flow = FakeManFlow(remain=1)
        result, sleeps = run_man(flow, 5)
        self.assertEqual((result["completed"], result["gains"][MAT], len(sleeps)), (1, 2, 1))
        self.assertEqual(flow.info["dungeonTreasure"]["1400100"]["remainCnt"], 0)
        flow = FakeManFlow(remain=4)
        result, sleeps = run_man(flow, 3)
        self.assertEqual((result["completed"], result["gains"][MAT], len(sleeps)), (3, 6, 3))
        self.assertEqual(flow.info["dungeonTreasure"]["1400100"]["remainCnt"], 1)

    def test_zero_chests_no_cleared_stage_or_full_bag_skip_without_writes(self):
        cases = []
        flow = FakeManFlow(remain=0)
        cases.append(flow)
        flow = FakeManFlow(passes={1400101: 0, 1400102: 0})
        cases.append(flow)
        flow = FakeManFlow()
        flow.info["bag"]["itemBagMax"] = 1
        cases.append(flow)
        for flow in cases:
            with self.subTest(remain=flow.info["dungeonTreasure"]["1400100"]["remainCnt"]):
                result, sleeps = run_man(flow)
                self.assertEqual(result, {"completed": 0, "gains": {}})
                self.assertEqual([flow.count(r) for r in (CREATE, CHEST, REWARD, FINISH)], [0, 0, 0, 0])
                self.assertEqual(sleeps, [])
                self.assertFalse(flow.halted)

    def test_invalid_arguments_and_policy_send_no_request(self):
        flow = FakeManFlow()
        for value in (0, 6, True, "1", None):
            with self.subTest(rounds=value), self.assertRaises(ValueError):
                weekly.run_manhuang(flow, flow.info, 0, value, policy=MAN_POLICY)
        for slot in (-1, 8, True, "0"):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                weekly.run_manhuang(flow, flow.info, slot, 1, policy=MAN_POLICY)
        for bad in ({}, {"share_id": 1400100, "max": 10, "stages": {}},
                    {"share_id": 1, "max": 10, "stages": MAN_POLICY["stages"]},
                    {"share_id": 1400100, "max": 0, "stages": MAN_POLICY["stages"]}):
            with self.assertRaises(ValueError):
                weekly.run_manhuang(flow, flow.info, 0, 1, policy=bad)
        with self.assertRaises(ValueError):
            weekly.run_manhuang(flow, [], 0, 1, policy=MAN_POLICY)
        self.assertEqual(flow.requests, [])

    def test_malformed_state_or_wallet_zero_writes(self):
        mutators = [
            lambda f: f.info["dungeonTreasure"]["1400100"].update(remainCnt=True),
            lambda f: f.info["dungeonTreasure"]["1400100"].update(remainCnt=-1),
            lambda f: f.info["dungeonTreasure"]["1400100"].update(remainCnt=11),
            lambda f: f.info["dungeonTreasure"]["1400100"].update(t=0),
            lambda f: f.info["dungeonTreasure"].pop("1400100"),
            lambda f: f.info["everyDaySetting"].update(resetTime=True),
            lambda f: f.info.update(dungeon=[]),
            lambda f: f.info["dungeon"].update({"1400101": []}),
            lambda f: f.info["dungeon"]["1400101"].update(passNum=True),
            lambda f: f.info["dungeon"]["1400101"].update(passNum=-1),
            lambda f: f.info["bag"].update(itemBagMax=0),
            lambda f: f.wallet.update(yuanbao=False),
        ]
        for mutate in mutators:
            with self.subTest(index=mutators.index(mutate)):
                flow = FakeManFlow()
                mutate(flow)
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual([flow.count(r) for r in (CREATE, CHEST, REWARD, FINISH)], [0, 0, 0, 0])
                self.assertTrue(flow.halted)

    def test_write_failures_never_retry(self):
        for name, route in (("create", CREATE), ("getdrop", CHEST), ("reward", REWARD), ("finish", FINISH)):
            for kind in ("code", "transport", "malformed"):
                with self.subTest(name=name, kind=kind):
                    flow = FakeManFlow()
                    flow.errors[name] = kind
                    with self.assertRaises(RuntimeError):
                        run_man(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertTrue(flow.halted)

    def test_consume_on_each_write_or_malformed_consume_stops(self):
        cases = ([{"count": 1}], [{"count": -1}], [{"count": False}], {"count": 0}, [1])
        for name, route in (("create", CREATE), ("getdrop", CHEST), ("reward", REWARD), ("finish", FINISH)):
            for consumed in cases:
                with self.subTest(name=name, consumed=consumed):
                    flow = FakeManFlow()
                    flow.consume[name] = consumed
                    with self.assertRaises(RuntimeError):
                        run_man(flow)
                    self.assertEqual(flow.count(route), 1)
                    self.assertTrue(flow.halted)
        flow = FakeManFlow()
        flow.consume["finish"] = []
        self.assertEqual(run_man(flow)[0]["completed"], 1)

    def test_wallet_change_after_each_write_stops(self):
        for name in ("create", "getdrop", "reward", "finish"):
            with self.subTest(name=name):
                flow = FakeManFlow()
                flow.hooks[name] = lambda f: f.wallet.update(yuanbao=f.wallet["yuanbao"] + 1)
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual((flow.count(CREATE), flow.count(CHEST), flow.count(REWARD), flow.count(FINISH)),
                                 {"create": (1, 0, 0, 0), "getdrop": (1, 1, 0, 0),
                                  "reward": (1, 1, 1, 0), "finish": (1, 1, 1, 1)}[name])
                self.assertTrue(flow.halted)

    def test_bad_drop_list_random_or_reward_rows_stop_without_retry(self):
        for rows in ([], None, [1], [{"dropIndex": -1}], [{"dropIndex": True}], [{"dropIndex": "7"}],
                     [{"dropIndex": 7}, {"dropIndex": 7}]):
            with self.subTest(drop_rows=rows):
                flow = FakeManFlow()
                flow.drop_rows = rows
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual((flow.count(CREATE), flow.count(CHEST), flow.count(REWARD), flow.count(FINISH)),
                                 (1, 1, 0, 0))
                self.assertTrue(flow.halted)
        for rnd in (None, True, "4321", -5):
            flow = FakeManFlow()
            flow.server_rnd = rnd
            with self.assertRaises(RuntimeError):
                run_man(flow)
            self.assertEqual((flow.count(CREATE), flow.count(CHEST), flow.count(FINISH)), (1, 0, 0))
        variants = ([], [{"type": "item", "subType": "999998", "count": 1}],
                    [{"type": "rune", "subType": RUNE, "count": 1}],
                    [{"type": "item", "subType": MAT, "count": True}],
                    [{"type": "item", "subType": MAT, "count": 0}], [None])
        for rows in variants:
            with self.subTest(give_rows=rows):
                flow = FakeManFlow()
                flow.give_rows = rows
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual((flow.count(REWARD), flow.count(FINISH)), (1, 0))
                self.assertTrue(flow.halted)

    def test_inventory_or_reward_delta_mismatch_stops(self):
        for applied in ([{"type": "item", "subType": MAT, "count": 1}], [],
                        [{"type": "item", "subType": MAT, "count": 3}]):
            with self.subTest(count=sum(x["count"] for x in applied)):
                flow = FakeManFlow()
                flow.apply_rows = applied
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual((flow.count(REWARD), flow.count(FINISH)), (1, 1))
                self.assertTrue(flow.halted)

    def test_after_round_remaining_marker_day_and_inventory_are_verified(self):
        def same_remaining(f):
            f.info["dungeonTreasure"]["1400100"]["remainCnt"] += 1

        def double_spend(f):
            f.info["dungeonTreasure"]["1400100"]["remainCnt"] -= 1

        def moved_marker(f):
            f.info["dungeonTreasure"]["1400100"]["t"] += 1

        def moved_day(f):
            f.info["everyDaySetting"]["resetTime"] += 1

        def lost_item(f):
            for row in f.info["bag"]["item"].values():
                if row.get("id") == MAT:
                    row["count"] -= 1

        def extra_neutral(f):
            for row in f.info["bag"]["item"].values():
                if row.get("id") == "999997":
                    row["count"] += 1

        for mutate in (same_remaining, double_spend, moved_marker, moved_day, lost_item, extra_neutral):
            with self.subTest(mutate=mutate.__name__):
                flow = FakeManFlow()
                flow.hooks["finish"] = mutate
                with self.assertRaises(RuntimeError):
                    run_man(flow)
                self.assertEqual((flow.count(REWARD), flow.count(FINISH)), (1, 1))
                self.assertTrue(flow.halted)

    def test_taskflow_transport_losses_halt_guard(self):
        for name, route in (("create", CREATE), ("getdrop", CHEST), ("reward", REWARD), ("finish", FINISH)):
            with self.subTest(name=name):
                flow = FakeManFlow()
                flow.errors[name] = "transport"
                guard = TaskFlow(flow, {}, flow.uid)
                with patch.object(weekly.random, "randint", return_value=17), redirect_stdout(io.StringIO()), self.assertRaises(BatchFatal):
                    weekly.run_manhuang(guard, flow.info, 0, 1, sleep=lambda _: None, policy=MAN_POLICY)
                self.assertTrue(guard.halted)
                self.assertEqual(flow.count(route), 1)
                before = len(flow.requests)
                with self.assertRaises(RuntimeError):
                    guard.request(FINISH, {})
                self.assertEqual(len(flow.requests), before)


if __name__ == "__main__":
    unittest.main()
