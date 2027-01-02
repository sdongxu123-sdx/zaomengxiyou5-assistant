"""v0.36 精英免费重复：离线假传输合约，不连接游戏服。"""
import contextlib
import copy
import io
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_execution import BatchFatal, TaskFlow
from my_daily_policy import configure
import lanyue_elite_runner as elite


class FakeEliteFlow:
    uid = "elite-fixture"
    user_agent = "lanyue-fixture"

    def __init__(self):
        self.requests = []
        self.info = {
            "uid": self.uid, "_id": "elite-role", "sweepEnergy": 25,
            "dungeon": {
                "30010": {"passNum": 1, "dailyCount": 0},
                "30020": {"passNum": 0, "dailyCount": 0},
                "30500": {"passNum": 2, "dailyCount": 2},
            },
        }
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.active_mid = None
        self.create_reply = {"code": 200, "rnd": 123}
        self.finish_reply = {"code": 200}
        self.sweep_reply = None
        self.sweep_consume = None
        self.after_sweep_count_delta = 1
        self.after_sweep_energy_delta = -10
        self.after_create_wallet = None
        self.after_sweep_wallet = None
        self.after_turn_wallet = None
        self.sync_reply = {"code": 200, "give": [{"type": "item", "subType": "material", "count": 1}]}
        self.card_reply = {"code": 200, "items": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]}
        self.turn_reply = {"code": 200, "consume": [],
                           "give": [{"type": "item", "subType": "stone", "count": 2}]}
        self.fail_finish = False

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        if route == "connector.entryHandler.entry":
            return {"code": 200, "info": copy.deepcopy(self.info)}
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": dict(self.wallet)}
        if route == "scene.copyHandler.sweep":
            if self.sweep_reply is not None:
                return copy.deepcopy(self.sweep_reply)
            rec = self.info["dungeon"][str(params["mid"])]
            rec["dailyCount"] += self.after_sweep_count_delta
            self.info["sweepEnergy"] += self.after_sweep_energy_delta
            if self.after_sweep_wallet is not None:
                self.wallet = dict(self.after_sweep_wallet)
            consume = self.sweep_consume
            if consume is None:
                consume = [{"subType": "sweepEnergy", "remian": self.info["sweepEnergy"]}]
            return {"code": 200, "consume": copy.deepcopy(consume)}
        if route == "scene.copyHandler.createSinglePlayerCopy":
            self.active_mid = params["mid"]
            if self.create_reply.get("code", 200) == 200 and not self.create_reply.get("error"):
                if self.after_create_wallet is not None:
                    self.wallet = dict(self.after_create_wallet)
            return copy.deepcopy(self.create_reply)
        if route == "scene.copyHandler.finishSingleCopy":
            if self.fail_finish:
                raise OSError("fixture transport lost after possible write")
            if self.finish_reply.get("code", 200) == 200 and not self.finish_reply.get("error"):
                rec = self.info["dungeon"][str(self.active_mid)]
                rec["dailyCount"] += 1
            return copy.deepcopy(self.finish_reply)
        if route == "scene.copyHandler.syncDropInfo":
            return copy.deepcopy(self.sync_reply)
        if route == "scene.copyHandler.getCard":
            return copy.deepcopy(self.card_reply)
        if route == "scene.copyHandler.turnCard":
            if self.turn_reply.get("code", 200) == 200 and not self.turn_reply.get("error"):
                if self.after_turn_wallet is not None:
                    self.wallet = dict(self.after_turn_wallet)
            return copy.deepcopy(self.turn_reply)
        raise AssertionError("unexpected fixture route: " + route)


def run_elite(flow, **overrides):
    options = dict(info=flow.info, record_index=0, mid=30010, mode="sweep", times=1)
    options.update(overrides)
    sleeps = []
    with contextlib.redirect_stdout(io.StringIO()):
        with patch.object(elite.random, "randint", return_value=77):
            result = elite.run_rounds(flow, sleep=sleeps.append, **options)
    return result, sleeps


class EliteCatalogPolicyTests(unittest.TestCase):
    def test_real_catalog_and_engine_contract(self):
        self.assertEqual(REAL_TASK_KEYS[-35:-9], ("RUN_ELITE_FREE", "RUN_ADVANCED_ELITE", "RUN_NIGHTMARE_FREE", "RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG", "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        self.assertNotIn("RUN_ELITE", REAL_TASK_KEYS)
        task = TASKS["RUN_ELITE_FREE"]
        self.assertEqual(default_options("RUN_ELITE_FREE"),
                         {"stage": "auto", "end": "same", "mode": "card", "times": "1",
                          "sweep_list": "", "sweep_budget": 0, "pickup_seconds": 25, "round_ms": 1200, "settle_extra_seconds": 0})
        stage = task["options"][0]
        self.assertEqual(len(stage["choices"]), 81)
        self.assertEqual({c["value"] for c in stage["choices"]} - {"auto"},
                         {str(value) for value in elite.STAGES})
        self.assertTrue(all(" " in c["label"] and not c["label"].split(" ", 1)[1][:2].isdigit()
                            for c in stage["choices"][1:]))
        self.assertEqual(stage["choices"][1]["label"], "30010 碧玉径")
        end = next(option for option in task["options"] if option["key"] == "end")
        self.assertEqual(end["choices"][0]["value"], "same")
        self.assertEqual(len(end["choices"]), 81)
        self.assertEqual({c["value"] for c in end["choices"]} - {"same"},
                         {str(value) for value in elite.STAGES})
        self.assertIn("自动选关", summarize_options(task, default_options("RUN_ELITE_FREE")))
        chosen = normalize_options("RUN_ELITE_FREE", {"stage": "30010", "mode": "manual", "times": "2"})
        self.assertEqual(summarize_options(task, chosen), "碧玉径 · 协议通关不翻牌 · 每关最多2轮")
        ranged = normalize_options("RUN_ELITE_FREE", {
            "stage": "30010", "end": "30040", "mode": "card", "times": "1"})
        self.assertEqual(summarize_options(task, ranged), "碧玉径 → 护城弱水 · 协议通关 + 免费首翻 · 每关最多1轮")
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        self.assertFalse(shown["RUN_ELITE_FREE"]["paid"])
        self.assertIn("RUN_ELITE_FREE", {row[0] for row in PURE_TASKS})

    def test_validate_maps_only_real_choices_and_keeps_old_elite_closed(self):
        engine = object.__new__(LegacyEngine)
        base = engine.validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": default_options("RUN_ELITE_FREE")})
        self.assertEqual((base["ELITE_TARGET_MID"], base["ELITE_FREE_MODE"], base["ELITE_FREE_TIMES"],
                          base["ELITE_TARGET_END"]), (0, "card", 1, 0))
        selected = engine.validate(["RUN_ELITE_FREE"], {
            "RUN_ELITE_FREE": {"stage": "30010", "end": "30040", "mode": "manual", "times": "2"}})
        self.assertEqual((selected["ELITE_TARGET_MID"], selected["ELITE_FREE_MODE"], selected["ELITE_FREE_TIMES"],
                          selected["ELITE_TARGET_END"]), (30010, "manual", 2, 30040))
        for values, message in (
            ({"stage": "30015"}, "不在真实的精英副本列表"),
            ({"stage": True}, "不在真实的精英副本列表"),
            ({"end": "30015"}, "目标关卡不在真实的精英副本列表"),
            ({"end": True}, "目标关卡不在真实的精英副本列表"),
            ({"stage": "auto", "end": "30040"}, "自动选关不能指定范围终点"),
            ({"stage": "30040", "end": "30010"}, "目标关卡不能早于起始关卡"),
            ({"mode": "paid"}, "本轮做法只能是"),
            ({"times": "3"}, "每关只能选最多1轮或2轮"),
            ({"times": True}, "每关只能选最多1轮或2轮"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, message):
                engine.validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": values})
        with self.assertRaisesRegex(ValueError, "尚未接入"):
            engine.validate(["RUN_ELITE"], {"RUN_ELITE": default_options("RUN_ELITE")})

    def test_policy_uses_independent_adapter_not_old_elite_flags(self):
        module = types.SimpleNamespace(
            RUN_ELITE=True, RUN_ELITE_FREE=False, RUN_ACCEPT_DAILY_TASKS=True,
            RUN_RELIC_TREASURE=True, RUN_LIVENESS=True, ELITE_FREE_ADAPTER=False,
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"])
                for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_ELITE_FREE"], rows), {"RUN_ELITE_FREE"})
        self.assertTrue(module.RUN_ELITE_FREE)
        self.assertTrue(module.ELITE_FREE_ADAPTER)
        for attr in ("RUN_ELITE", "RUN_ACCEPT_DAILY_TASKS", "RUN_RELIC_TREASURE", "RUN_LIVENESS"):
            self.assertFalse(getattr(module, attr), attr)


class EliteBehaviorTests(unittest.TestCase):
    def test_sweep_one_round_checks_wallet_energy_and_count_without_other_writes(self):
        flow = FakeEliteFlow()
        completed, sleeps = run_elite(flow)
        self.assertEqual((completed, sleeps), (1, [1.2]))
        self.assertEqual(flow.info["sweepEnergy"], 15)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 1)
        self.assertEqual([route for route, _ in flow.requests], [
            "connector.entryHandler.entry", "connector.roleHandler.getUserInfo",
            "scene.copyHandler.sweep", "connector.roleHandler.getUserInfo",
            "connector.entryHandler.entry",
        ])
        sweep = [p for route, p in flow.requests if route.endswith(".sweep")][0]
        self.assertEqual(sweep, {"mid": 30010, "type": 0, "passNum": 1})

    def test_round_interval_setting_is_used_for_verified_sweep(self):
        from lanyue.task_timing import apply_timings
        flow = FakeEliteFlow()
        with patch.object(elite, "ROUND_DELAY", 1.2):
            apply_timings(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE": {"round_ms": 3500}})
            self.assertEqual(run_elite(flow), (1, [3.5]))

    def test_two_rounds_refresh_between_requests_and_auto_skips_unpassed_or_exhausted(self):
        flow = FakeEliteFlow()
        flow.info["sweepEnergy"] = 30
        completed, sleeps = run_elite(flow, mid=0, times=2)
        self.assertEqual((completed, sleeps), (2, [1.2, 1.2]))
        self.assertEqual([p["mid"] for route, p in flow.requests if route.endswith(".sweep")], [30010, 30010])
        self.assertEqual(flow.count("connector.entryHandler.entry"), 3)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 2)
        self.assertEqual(flow.info["sweepEnergy"], 10)

    def test_unpassed_or_full_stage_and_low_energy_send_no_write(self):
        for mid, energy, message in ((30020, 30, "尚未通关"), (30500, 30, "免费次数已用完"), (30010, 9, "不足10")):
            with self.subTest(mid=mid):
                flow = FakeEliteFlow()
                flow.info["sweepEnergy"] = energy
                completed, sleeps = run_elite(flow, mid=mid, times=2)
                self.assertEqual((completed, sleeps), (0, []))
                self.assertEqual(flow.count("scene.copyHandler.sweep"), 0)
                self.assertFalse(any(route.endswith((".createSinglePlayerCopy", ".finishSingleCopy"))
                                     for route, _ in flow.requests))

    def test_sweep_error_is_not_retried_or_counted(self):
        flow = FakeEliteFlow()
        flow.sweep_reply = {"code": 500, "error": "fixture rejected"}
        completed, _ = run_elite(flow, times=2)
        self.assertEqual(completed, 0)
        self.assertEqual(flow.count("scene.copyHandler.sweep"), 1)

    def test_sweep_unexpected_consume_halts_guard_before_followup(self):
        flow = FakeEliteFlow()
        flow.sweep_consume = [{"subType": "sweepEnergy"}, {"subType": "item", "count": 1}]
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaisesRegex(RuntimeError, "速通能量以外的消耗"):
            run_elite(guard)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count("scene.copyHandler.sweep"), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request("connector.roleHandler.getUserInfo", {})
        self.assertEqual(len(flow.requests), count)

    def test_sweep_postcheck_mismatch_stops_and_never_resends(self):
        mutations = (
            (lambda f: setattr(f, "after_sweep_count_delta", 0), "免费次数变化不符"),
            (lambda f: setattr(f, "after_sweep_energy_delta", -5), "能量扣除与预期不符"),
            (lambda f: setattr(f, "after_sweep_wallet", {"ticket": 87, "yuanbao": 77}), "点券或元宝变化"),
        )
        for mutate, message in mutations:
            with self.subTest(message=message):
                flow = FakeEliteFlow()
                mutate(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_elite(flow, times=2)
                self.assertEqual(flow.count("scene.copyHandler.sweep"), 1)

    def test_missing_or_malformed_energy_blocks_before_write(self):
        for value in (None, True, "25", -1):
            with self.subTest(value=value):
                flow = FakeEliteFlow()
                flow.info["sweepEnergy"] = value
                with self.assertRaisesRegex(RuntimeError, "无法确认速通能量"):
                    run_elite(flow)
                self.assertEqual(flow.count("scene.copyHandler.sweep"), 0)

    def test_manual_uses_only_protocol_settlement_and_no_drop_or_card_routes(self):
        flow = FakeEliteFlow()
        completed, sleeps = run_elite(flow, mode="manual")
        self.assertEqual((completed, sleeps), (1, [2, 1.2]))
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 1)
        self.assertEqual([route for route, _ in flow.requests], [
            "connector.entryHandler.entry", "connector.roleHandler.getUserInfo",
            "scene.copyHandler.createSinglePlayerCopy", "connector.roleHandler.getUserInfo",
            "scene.copyHandler.finishSingleCopy", "connector.roleHandler.getUserInfo",
            "connector.entryHandler.entry",
        ])
        self.assertEqual(flow.requests[2][1], {"mid": 30010, "rnd": 77})
        self.assertEqual(flow.requests[4][1], {"win": 1, "rnd": 123 ^ 77, "star": 3, "starInfo": 7})
        self.assertFalse(any(word in route for route, _ in flow.requests
                             for word in ("syncDrop", "getCard", "turnCard", "Reward", "quest", "buy", "price")))

    def test_manual_two_rounds_repeat_start_wait_and_settlement(self):
        flow = FakeEliteFlow()
        flow.info["dungeon"]["30010"]["dailyCount"] = 0
        completed, sleeps = run_elite(flow, mode="manual", times=2)
        self.assertEqual((completed, sleeps), (2, [2, 1.2, 2, 1.2]))
        self.assertEqual(flow.count("scene.copyHandler.createSinglePlayerCopy"), 2)
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 2)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 2)

    def test_manual_rejected_start_or_finish_does_not_retry_or_count(self):
        for attr, reply, expected_finish in (
            ("create_reply", {"code": 500, "error": "fixture start rejected"}, 0),
            ("finish_reply", {"code": 500, "error": "fixture finish rejected"}, 1),
        ):
            with self.subTest(attr=attr):
                flow = FakeEliteFlow()
                setattr(flow, attr, reply)
                completed, _ = run_elite(flow, mode="manual", times=2)
                self.assertEqual(completed, 0)
                self.assertEqual(flow.count("scene.copyHandler.createSinglePlayerCopy"), 1)
                self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), expected_finish)
                self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 0)

    def test_manual_missing_rnd_or_wallet_change_blocks_finish(self):
        flow = FakeEliteFlow()
        flow.create_reply = {"code": 200}
        with self.assertRaisesRegex(RuntimeError, "缺少有效随机数"):
            run_elite(flow, mode="manual")
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 0)
        flow = FakeEliteFlow()
        flow.after_create_wallet = {"ticket": 88, "yuanbao": 70}
        with self.assertRaisesRegex(RuntimeError, "开局后点券或元宝变化"):
            run_elite(flow, mode="manual")
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 0)

    def test_incomplete_read_after_submit_stops_following_task(self):
        from my_daily_execution import run_tasks
        for mode,fault in (("sweep","timeout"),("card","timeout"),("sweep","count"),("sweep","missing")):
            with self.subTest(mode=mode,fault=fault):
                fake = FakeEliteFlow()
                guard = TaskFlow(fake, {}, fake.uid)
                original = fake.request
                visited = []
                def request(route, params):
                    if route.endswith("getUserInfo") and fake.count(route)==1 and fault=="timeout":
                        raise TimeoutError("fixture")
                    data = original(route,params)
                    if route.endswith(".sweep") and fault=="count":
                        fake.info["dungeon"]["30010"]["dailyCount"]="bad"
                    return data
                fake.request = request
                if fault=="missing":
                    del fake.info["dungeon"]["30010"]["dailyCount"]
                def execute(key):
                    visited.append(key)
                    if key=="elite":
                        try:
                            run_elite(guard,mode=mode)
                        except Exception:
                            pass
                    return {"status":"complete"}
                report=run_tasks(["elite","next"], execute, halted=lambda:guard.halted,log=lambda _:None)
                self.assertTrue(guard.halted)
                self.assertEqual(visited,["elite"])
                self.assertEqual(report["status"],"stopped")
                self.assertEqual(fake.count("scene.copyHandler.sweep")+
                                 fake.count("scene.copyHandler.createSinglePlayerCopy"),
                                 0 if fault=="missing" else 1)

    def test_manual_transport_loss_halts_guard_without_resend(self):
        flow = FakeEliteFlow()
        flow.fail_finish = True
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaises(BatchFatal):
            run_elite(guard, mode="manual", times=2)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 1)
        count = len(flow.requests)
        with self.assertRaisesRegex(RuntimeError, "禁止继续请求"):
            guard.request("connector.roleHandler.getUserInfo", {})
        self.assertEqual(len(flow.requests), count)

    def test_stone_preserves_original_positions_and_only_filters_scene(self):
        f = FakeEliteFlow()
        f.create_reply = {"code": 200, "rnd": 123, "drops": [
            {"type":"item","subType":"101003001"},
            {"type":"item","subType":101005009},
            {"type":"coin","subType":"exp"},
            {"type":"coin","subType":"101005001"},
            {"type":"item","subType":"101005001"},
            {"type":"item","subType":"10100500x"}]}
        cfg = object.__new__(LegacyEngine).validate(["RUN_ELITE_FREE"], {"RUN_ELITE_FREE":{"mode":"stone"}})
        self.assertEqual(run_elite(f,mode=cfg["ELITE_FREE_MODE"])[0],1)
        self.assertEqual([p for r,p in f.requests if r.endswith(".syncDropInfo")],
                         [{"index": (i + 77) ^ (123 ^ 77), "key": 0} for i in (1,4)])
        self.assertEqual(f.count("scene.copyHandler.turnCard"),1)

    def test_elite_reward_log_uses_named_confirmed_rewards_and_excludes_skipped_drops(self):
        f = FakeEliteFlow()
        f.create_reply = {"code": 200, "rnd": 123, "drops": [
            {"type":"item","subType":"101003001","count":99},
            {"type":"item","subType":"101005001","count":2},
            {"type":"item","subType":"101005001","count":1}]}
        f.sync_reply = {"code":200,"give":[{"type":"item","subType":"101005001","count":2}]}
        f.finish_reply = {"code":200,"give":[{"type":"coin","subType":"spirit","count":100}]}
        f.turn_reply = {"code":200,"give":[{"type":"item","subType":"101005009","count":3},
            {"type":"item","subType":"unconfirmed"}]}
        tables = {"Dungeon":{"30010":{"name":"碧玉径"}},"Prop":{
            "101003001":{"name":"不应拾取"},"101005001":{"name":"万能强化石"},
            "101005009":{"name":"黑曜石"}},"ObjectType":{"spirit":{"type":"coin","subType":"spirit","describe":"灵魂"}}}
        output = io.StringIO()
        with patch("lanyue_reward_names._table", side_effect=lambda name:tables.get(name,{})), contextlib.redirect_stdout(output):
            self.assertEqual(elite.run_rounds(f,f.info,0,30010,"stone",1,sleep=lambda _:None),1)
        line = output.getvalue()
        self.assertIn("精英·碧玉径",line)
        self.assertIn("场景拾取（只捡强化石）：万能强化石×4",line)
        self.assertIn("通关奖励：灵魂×100",line)
        self.assertIn("免费首翻：黑曜石×3",line)
        self.assertIn("1项名称或数量明细暂缺",line)
        self.assertNotIn("不应拾取",line)
        self.assertNotIn("组奖励记录",line)
        self.assertEqual(f.count("scene.copyHandler.syncDropInfo"),2)
        self.assertEqual(f.count("scene.copyHandler.turnCard"),1)

    def test_elite_missing_give_reports_only_confirmed_drop_list(self):
        f=FakeEliteFlow()
        f.create_reply={"code":200,"rnd":123,"drops":[{"type":"item","subType":"101005001","count":2}]}
        f.sync_reply={"code":200}
        f.turn_reply={"code":200,"give":[]}
        with patch("lanyue_reward_names._table",side_effect=lambda name:{"101005001":{"name":"万能强化石"}} if name=="Prop" else {}), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(elite.run_rounds(f,f.info,0,30010,"card",1,sleep=lambda _:None),1)
        self.assertIn("成功领取，场景列表明细：万能强化石×2",output.getvalue())
        self.assertIn("免费首翻：非经验奖励明细暂缺（操作已确认）",output.getvalue())

    def test_no_stone_still_flips(self):
        f=FakeEliteFlow()
        f.create_reply={"code":200,"rnd":123,"drops":[{"type":"item","subType":"101003001"}]}
        self.assertEqual(run_elite(f,mode="stone")[0],1)
        self.assertEqual(f.count("scene.copyHandler.syncDropInfo"),0)
        self.assertEqual(f.count("scene.copyHandler.turnCard"),1)

    def test_card_is_real_free_flip_after_protocol_clear_and_non_exp_pickup(self):
        flow = FakeEliteFlow()
        flow.create_reply = {"code": 200, "rnd": 123, "drops": [
            {"type": "item", "subType": "material-a"},
            {"type": "coin", "subType": "exp", "count": 100},
            {"type": "item", "subType": "material-b"},
        ]}
        completed, sleeps = run_elite(flow, mode="card")
        self.assertEqual((completed, sleeps), (1, [25, 1.2]))
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 1)
        self.assertEqual(flow.info["sweepEnergy"], 25)
        self.assertEqual(flow.count("scene.copyHandler.sweep"), 0)
        self.assertEqual([p for route, p in flow.requests if route.endswith(".syncDropInfo")], [
            {"index": (0 + 77) ^ (123 ^ 77), "key": 77 ^ 77},
            {"index": (2 + 77) ^ (123 ^ 77), "key": 77 ^ 77},
        ])
        finish = [p for route, p in flow.requests if route.endswith(".finishSingleCopy")][0]
        self.assertEqual(finish, {
            "win": 1, "rnd": 123 ^ 77, "star": 3, "starInfo": 7,
            "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
            "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
        })
        self.assertEqual(flow.count("scene.copyHandler.getCard"), 1)
        self.assertEqual(flow.count("scene.copyHandler.turnCard"), 1)
        self.assertFalse(any(word in route for route, _ in flow.requests
                             for word in ("buy", "price", "key", "gem", "yuanbao")))

    def test_card_stops_on_missing_flip_or_positive_consume_without_retry(self):
        for setup, message in (
            (lambda f: setattr(f, "card_reply", {"code": 200, "items": []}), "没有返回可翻牌面"),
            (lambda f: setattr(f, "card_reply", {"code": 500, "error": "fixture"}), "牌面读取未成功"),
            (lambda f: setattr(f, "turn_reply", {"code": 200, "consume": [{"subType": "item", "count": 1}]}),
             "翻牌出现非预期消耗"),
            (lambda f: setattr(f, "after_turn_wallet", {"ticket": 87, "yuanbao": 77}), "翻牌后点券或元宝变化"),
        ):
            with self.subTest(message=message):
                flow = FakeEliteFlow()
                setup(flow)
                with self.assertRaisesRegex(RuntimeError, message):
                    run_elite(flow, mode="card", times=2)
                self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 1)
                self.assertEqual(flow.count("scene.copyHandler.getCard"), 1)
                self.assertLessEqual(flow.count("scene.copyHandler.turnCard"), 1)
                self.assertEqual(flow.info["sweepEnergy"], 25)

    def test_confirmed_bag_rejection_verifies_settlement_then_stops_only_this_task(self):
        from my_daily_execution import TaskLocalStop
        flow = FakeEliteFlow()
        flow.info["everyDaySetting"] = {"resetTime": 123456}
        flow.turn_reply = {"code": 500, "error": "背包空间不足"}
        guard = TaskFlow(flow, {}, flow.uid)
        with self.assertRaisesRegex(TaskLocalStop, "背包空间不足"):
            run_elite(guard, mode="card", times=2)
        self.assertFalse(guard.batch_halted)
        self.assertTrue(guard.halted)
        self.assertEqual(flow.count("scene.copyHandler.turnCard"), 1)
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 1)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 1)
        guard.begin_task()
        self.assertEqual(guard.request("connector.roleHandler.getUserInfo", {})["code"], 200)

    def test_unknown_or_unverified_rejections_are_still_global(self):
        for fault in ("unknown_error","payment","missing_reset","wallet","count","transport"):
            with self.subTest(fault=fault):
                flow=FakeEliteFlow()
                flow.info["everyDaySetting"]={"resetTime": 123456}
                flow.turn_reply={"code":500,"error":"背包空间不足"}
                if fault=="unknown_error":flow.turn_reply["error"]="fixture unexpected"
                if fault=="payment":flow.turn_reply["consume"]=[{"subType":"ticket","count":1}]
                if fault=="missing_reset":flow.info.pop("everyDaySetting")
                original=flow.request
                def request(route,params):
                    if route.endswith(".turnCard"):
                        if fault=="transport":raise TimeoutError("fixture")
                        reply=original(route,params)
                        if fault=="wallet":flow.wallet["ticket"]-=1
                        if fault=="count":flow.info["dungeon"]["30010"]["dailyCount"]=0
                        return reply
                    return original(route,params)
                flow.request=request
                guard=TaskFlow(flow,{},flow.uid)
                with self.assertRaises(RuntimeError):run_elite(guard,mode="card",times=2)
                self.assertTrue(guard.batch_halted)
                self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"),1)
                self.assertLessEqual(flow.count("scene.copyHandler.turnCard"),1)

    def test_confirmed_full_bag_preflight_never_starts_or_flips(self):
        flow=FakeEliteFlow()
        flow.info["bag"]={"itemBagMax":1,"consumablesBagMax":2,"item":{"a":{"id":101003001,"count":1,"isConsume":0}}}
        self.assertEqual(elite._confirmed_full_bag(flow.info),("普通物品",))
        self.assertEqual(run_elite(flow,mode="card",times=2)[0],0)
        self.assertEqual(flow.count("scene.copyHandler.createSinglePlayerCopy"),0)
        self.assertEqual(flow.count("scene.copyHandler.turnCard"),0)
        flow.info["bag"]["item"]["a"]["isConsume"]=None
        flow.info["bag"]["item"]["a"]["id"]="unknown"
        self.assertEqual(elite._confirmed_full_bag(flow.info),())

    def test_card_bad_sync_stops_before_settlement_or_flip(self):
        flow = FakeEliteFlow()
        flow.create_reply = {"code": 200, "rnd": 123, "drops": [{"type": "item", "subType": "material"}]}
        flow.sync_reply = {"code": 500, "error": "fixture pickup failed"}
        with self.assertRaisesRegex(RuntimeError, "场景掉落领取未成功"):
            run_elite(flow, mode="card")
        self.assertEqual(flow.count("scene.copyHandler.finishSingleCopy"), 0)
        self.assertEqual(flow.count("scene.copyHandler.getCard"), 0)
        self.assertEqual(flow.count("scene.copyHandler.turnCard"), 0)

    def test_explicit_start_to_end_runs_each_eligible_stage_up_to_selected_per_stage_limit(self):
        flow = FakeEliteFlow()
        flow.info["dungeon"].update({
            "30020": {"passNum": 1, "dailyCount": 0},
            "30030": {"passNum": 0, "dailyCount": 0},
            "30040": {"passNum": 2, "dailyCount": 2},
        })
        completed, sleeps = run_elite(flow, mid=30010, end=30040, mode="manual", times=2)
        self.assertEqual(completed, 4)
        self.assertEqual(sleeps, [2, 1.2, 2, 1.2, 2, 1.2, 2, 1.2])
        self.assertEqual([p["mid"] for route, p in flow.requests
                          if route.endswith(".createSinglePlayerCopy")], [30010, 30010, 30020, 30020])
        self.assertEqual([route for route, _ in flow.requests if route.endswith(".createSinglePlayerCopy")],
                         ["scene.copyHandler.createSinglePlayerCopy"] * 4)
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 2)
        self.assertEqual(flow.info["dungeon"]["30020"]["dailyCount"], 2)
        self.assertEqual(flow.info["dungeon"]["30030"]["dailyCount"], 0)
        self.assertEqual(flow.info["sweepEnergy"], 25)

    def test_auto_stays_on_highest_eligible_and_skips_unpassed_or_full(self):
        flow = FakeEliteFlow()
        flow.info["dungeon"].update({
            "30010": {"passNum": 1, "dailyCount": 1},
            "30020": {"passNum": 1, "dailyCount": 0},
            "30030": {"passNum": 1, "dailyCount": 0},
            "30040": {"passNum": 0, "dailyCount": 0},
            "30050": {"passNum": 3, "dailyCount": 2},
        })
        completed, _ = run_elite(flow, mid=0, mode="manual", times=1)
        self.assertEqual(completed, 1)
        self.assertEqual([p["mid"] for route, p in flow.requests
                          if route.endswith(".createSinglePlayerCopy")], [30030])
        self.assertEqual(flow.info["dungeon"]["30010"]["dailyCount"], 1)
        self.assertEqual(flow.info["dungeon"]["30020"]["dailyCount"], 0)
        self.assertEqual(flow.info["dungeon"]["30030"]["dailyCount"], 1)
        self.assertEqual(flow.count("scene.copyHandler.sweep"), 0)

    def test_invalid_arguments_send_no_requests(self):
        cases = (
            {"record_index": True}, {"record_index": -1}, {"record_index": 8},
            {"mid": 30015}, {"mid": True}, {"mid": "30010"},
            {"end": 30015}, {"end": True}, {"end": "30040"},
            {"mid": 0, "end": 30040}, {"mid": 30040, "end": 30010},
            {"mode": "paid"}, {"mode": None},
            {"times": 0}, {"times": 3}, {"times": True}, {"times": "1"},
            {"info": None},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                flow = FakeEliteFlow()
                run_elite(flow, **overrides)
                self.assertEqual(flow.requests, [])


if __name__ == "__main__":
    unittest.main()
