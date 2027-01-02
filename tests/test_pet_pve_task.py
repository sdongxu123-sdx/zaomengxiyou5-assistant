"""万兽秘境 v0.34：目录、免费分支及内置适配器的离线契约测试。

所有传输均由 FakeFlow 接管；不会登录、连接游戏服或改动真实存档。
"""
import contextlib
import io
import sys
import types
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.catalog import TASKS, default_options, normalize_options, public_catalog, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_policy import configure
from pet_pve_daily import run as run_battle
from new_sweep import run as run_sweep


class FakeFlow:
    """只实现两个内置适配器使用的只读/结算协议，不包含任何凭据。"""

    uid = "10001"
    user_agent = "lanyue-fixture"

    def __init__(self, copies=None, used=0, energy=10):
        self.copy = copies or {}
        self.used = used
        self.energy = energy
        self.requests = []
        self.current = None
        self.session = 10
        self.fail_start = False

    def request(self, route, params):
        self.requests.append((route, dict(params)))
        if route == "connector.entryHandler.entry":
            return {"code": 200, "info": {"_id": f"{self.uid}_r0", "uid": self.uid, "sweepEnergy": self.energy}}
        if route == "connector.roleHandler.getUserInfo":
            return {"code": 200, "user": {"ticket": 123, "yuanbao": 456}}
        if route == "scene.petPvpHandler.getPetPVPInfo":
            return {"code": 200, "petPve": {"copy": dict(self.copy), "count": self.used}}
        if route == "scene.petPvpHandler.enterPveWait":
            self.current = params["copyId"]
            return {"code": 200}
        if route == "scene.petPvpHandler.startPveBattle":
            if self.fail_start:
                raise OSError("fixture transport lost after write")
            self.session += 1
            return {"code": 200, "session": self.session}
        if route == "scene.petPvpHandler.endPveBattle":
            mid = str(self.current)
            was_first = self.copy.get(mid, 0) < 1
            self.copy[mid] = self.copy.get(mid, 0) + 1
            if not was_first:
                self.used += 1
            return {"code": 200, "finish": True, "winType": 1, "give": [{"name": "测试结算", "count": 1}]}
        if route == "scene.petPvpHandler.sweepPetPve":
            mid=str(params["mid"]);self.copy[mid] = self.copy.get(mid, 0) + 1
            self.used += 1
            self.energy -= 5
            return {"code": 200, "give": [{"name": "测试扫荡", "count": 1}], "consume": []}
        raise AssertionError(f"unexpected fixture route: {route}")

    def count(self, route):
        return sum(1 for item, _ in self.requests if item == route)


class PetPveCatalogTests(unittest.TestCase):
    def test_catalog_and_engine_expose_only_verified_free_choices(self):
        # 万兽秘境两项紧接十绝阵单账号之后注册；后续新增镜像首领/任务不改变这一相对顺序。
        self.assertEqual(list(REAL_TASK_KEYS[REAL_TASK_KEYS.index("RUN_HALO_SOLO") + 1:][:2]),
                         ["RUN_PET_PVE_FIRST", "RUN_PET_PVE_DAILY"])
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        first, daily = TASKS["RUN_PET_PVE_FIRST"], TASKS["RUN_PET_PVE_DAILY"]
        self.assertEqual(default_options("RUN_PET_PVE_FIRST"), {})
        # 第6关日常新增「本次通关数」times，默认 all（全部可用）。
        self.assertEqual(default_options("RUN_PET_PVE_DAILY"),
                         {"mode": "manual", "stage":"auto", "times": "all", "round_seconds": 3, "sweep_round_seconds": 2})
        self.assertIn("首通", summarize_options(first, {}))
        self.assertIn("协议挑战", summarize_options(daily, default_options("RUN_PET_PVE_DAILY")))
        self.assertIn("耗能扫荡", summarize_options(daily, normalize_options("RUN_PET_PVE_DAILY", {"mode": "sweep"})))
        self.assertIn("不是实时手操", daily["rules"][1])
        shown = {row["key"]: row for row in public_catalog()["tasks"]}
        for key in ("RUN_PET_PVE_FIRST", "RUN_PET_PVE_DAILY"):
            self.assertFalse(shown[key]["paid"])
        self.assertEqual([c["value"] for c in shown["RUN_PET_PVE_DAILY"]["options"][0]["choices"]],
                         ["manual", "sweep","first","first_then_manual","first_then_sweep"])

        engine = object.__new__(LegacyEngine)
        both = ["RUN_PET_PVE_FIRST", "RUN_PET_PVE_DAILY"]
        self.assertEqual(engine.validate(both, {})["PET_PVE_MODE"], "manual")
        selected = engine.validate(both, {"RUN_PET_PVE_DAILY": {"mode": "sweep"}})
        self.assertEqual(selected["PET_PVE_MODE"], "sweep")
        with self.assertRaises(ValueError):
            engine.validate(["RUN_PET_PVE_DAILY"], {"RUN_PET_PVE_DAILY": {"mode": "buy"}})
        with self.assertRaises(ValueError):
            normalize_options("RUN_PET_PVE_DAILY", {"mode": "buy"})
        self.assertEqual(normalize_options("RUN_PET_PVE_DAILY", {"mode": "manual", "attempts": 99}),
                         {"mode": "manual", "stage":"auto", "times": "all", "round_seconds": 3})

    def test_policy_enables_requested_pet_task_without_enabling_other_switches(self):
        module = types.SimpleNamespace(
            RUN_PET_PVE_FIRST=True, RUN_PET_PVE_DAILY=True, RUN_PET_TOWER=True,
            RUN_HALO=True, RUN_LIVENESS=True, PET_PVE_MODE="manual",
        )
        rows = [(t["label"], t["key"], False, t["paid"], t["note"]) for t in public_catalog()["tasks"]]
        self.assertEqual(configure(module, ["RUN_PET_PVE_DAILY"], rows), {"RUN_PET_PVE_DAILY"})
        self.assertFalse(module.RUN_PET_PVE_FIRST)
        self.assertTrue(module.RUN_PET_PVE_DAILY)
        for attr in ("RUN_PET_TOWER", "RUN_HALO", "RUN_LIVENESS"):
            self.assertFalse(getattr(module, attr), attr)


class PetPveWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix="lanyue-pet-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.sleeps = []

    def _run(self, flow, mode="first", **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return run_battle(flow, 0, mode, report_dir=self.tmp.name,
                              sleep=self.sleeps.append, **kwargs)

    def test_first_clear_fills_only_missing_prefix_stages_and_preserves_repeat_counter(self):
        flow = FakeFlow({"2200101": 1, "2200102": 1, "2200103": 1}, used=1)
        report = self._run(flow, "first")
        entered = [params["copyId"] for route, params in flow.requests
                   if route == "scene.petPvpHandler.enterPveWait"]
        self.assertEqual(entered, [2200104, 2200105, 2200106])
        self.assertEqual(flow.copy, {str(2200100 + i): 1 for i in range(1, 7)})
        self.assertEqual(flow.used, 1)  # 首通不占每日重复次数。
        self.assertEqual([r["first"] for r in report["completed"]], [True, True, True])
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["settlement_mode"], "tested_result_parameters")
        self.assertEqual(flow.count("scene.petPvpHandler.endPveBattle"), 3)
        self.assertEqual(self.sleeps.count(3), 6)  # 每场：结算前3秒、入包核对后3秒。
        self.assertFalse(any("withticket" in r or "buy" in r for r, _ in flow.requests))
        # 报告仅落在调用方临时目录，测试结束自动清理。
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.private.json"))), 1)

    def test_daily_manual_stops_at_server_free_cap_and_counts_only_repeat_clear(self):
        copies = {str(2200100 + i): 100 + i for i in range(1, 7)}
        flow = FakeFlow(copies, used=1)
        before_last = copies["2200106"]
        report = self._run(flow, "daily")
        self.assertEqual(flow.count("scene.petPvpHandler.enterPveWait"), 1)
        self.assertEqual(flow.count("scene.petPvpHandler.endPveBattle"), 1)
        self.assertEqual(flow.used, 2)  # 内置配置当前上限为2；仅使用已有第2次免费额度。
        self.assertEqual(flow.copy["2200106"], before_last + 1)
        self.assertEqual([(r["copyId"], r["first"]) for r in report["completed"]], [(2200106, False)])
        self.assertEqual(report["after_wallet"], {"ticket": 123, "yuanbao": 456})

    def test_daily_auto_chooses_highest_cleared_without_needing_stage_six(self):
        flow = FakeFlow({"2200101": 1}, used=0)
        report = self._run(flow, "daily")
        self.assertEqual([r["copyId"] for r in report["completed"]], [2200101,2200101])
        self.assertEqual(flow.used, 2)

    def test_manual_selected_earlier_stage_and_first_target(self):
        flow=FakeFlow({str(2200100+i):1 for i in range(1,7)},used=1)
        report=self._run(flow,"daily",target=2200103)
        self.assertEqual([r["copyId"] for r in report["completed"]],[2200103])
        self.assertEqual(flow.copy["2200103"],2)
        flow=FakeFlow({"2200101":1})
        report=self._run(flow,"first",target=2200103)
        self.assertEqual([r["copyId"] for r in report["completed"]],[2200102,2200103])
        self.assertEqual(flow.used,0)

    def test_selected_uncleared_skips_and_sweep_can_choose_all_six(self):
        flow=FakeFlow({"2200101":1})
        report=self._run(flow,"daily",target=2200105)
        self.assertEqual(report["completed"],[])
        self.assertEqual(flow.count("scene.petPvpHandler.enterPveWait"),0)
        for stage in range(2200101,2200107):
            with self.subTest(stage=stage),TemporaryDirectory() as folder:
                f=FakeFlow({str(stage):1},used=1,energy=5)
                result=run_sweep(f,0,stage,report_dir=folder,sleep=lambda _:None)
                self.assertEqual(len(result["rounds"]),1)
                self.assertEqual(f.copy[str(stage)],2)
                self.assertEqual(f.used,2)
                self.assertEqual(f.energy,0)

    def test_unified_first_then_sweep_remains_in_shared_free_quota(self):
        from pet_pve_daily import run_unified
        f=FakeFlow({"2200101":1},used=1,energy=5)
        result=run_unified(f,0,"first_then_sweep",target=2200103,report_dir=self.tmp.name,sleep=lambda _:None)
        self.assertEqual(f.copy["2200102"],1)
        self.assertEqual(f.copy["2200103"],2)
        self.assertEqual(f.used,2)
        self.assertEqual(len(result["rounds"]),1)


    def test_exhausted_daily_cap_skips_without_battle_requests(self):
        copies = {str(2200100 + i): 1 for i in range(1, 7)}
        flow = FakeFlow(copies, used=2)
        report = self._run(flow, "daily")
        self.assertEqual(report["completed"], [])
        self.assertEqual(flow.count("scene.petPvpHandler.startPveBattle"), 0)
        self.assertEqual(flow.used, 2)

    def test_uncertain_battle_request_persists_and_blocks_resend_on_next_run(self):
        copies = {str(2200100 + i): 1 + int(i >= 3) for i in range(1, 7)}
        flow = FakeFlow(copies, used=1)
        # 104 已假装通过，实际选择当前未通的首个关卡 105 来注入失败。
        copies["2200104"] = 0
        flow.fail_start = True
        with self.assertRaisesRegex(RuntimeError, "结果不明，停止且不重发"):
            self._run(flow, "first")
        self.assertEqual(flow.count("scene.petPvpHandler.startPveBattle"), 1)
        calls_before = len(flow.requests)
        flow.fail_start = False
        with self.assertRaisesRegex(RuntimeError, "有结果未确认"):
            self._run(flow, "first")
        self.assertEqual(len(flow.requests), calls_before)  # 第二次调用没有发送任何协议请求。

    def test_sweep_uses_only_energy_and_free_quota_until_exhausted(self):
        copies = {str(2200100 + i): 1 for i in range(1, 7)}
        flow = FakeFlow(copies, used=0, energy=10)
        with contextlib.redirect_stdout(io.StringIO()):
            report = run_sweep(flow, 0, 2200106, report_dir=self.tmp.name, sleep=self.sleeps.append)
        self.assertEqual(flow.count("scene.petPvpHandler.sweepPetPve"), 2)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(len(report["rounds"]), 2)
        self.assertEqual(flow.used, 2)
        self.assertEqual(flow.energy, 0)
        self.assertEqual(flow.count("scene.petPvpHandler.enterPveWait"), 0)
        self.assertEqual(flow.count("scene.petPvpHandler.startPveBattle"), 0)
        sweep_calls = [params for route, params in flow.requests if route == "scene.petPvpHandler.sweepPetPve"]
        self.assertEqual(sweep_calls, [{"mid": 2200106}, {"mid": 2200106}])
        self.assertFalse(any("buy" in r or "ticket" in r.lower() and r.endswith("withticket") for r, _ in flow.requests))

    def test_sweep_skips_low_energy_or_uncleared_without_write(self):
        copies = {str(2200100 + i): 1 for i in range(1, 7)}
        low = FakeFlow(copies, used=0, energy=4)
        with contextlib.redirect_stdout(io.StringIO()):
            empty = run_sweep(low, 0, 2200106, report_dir=self.tmp.name, sleep=self.sleeps.append)
        self.assertEqual(empty["rounds"], [])
        self.assertEqual(low.count("scene.petPvpHandler.sweepPetPve"), 0)
        self.assertEqual(low.energy, 4)
        locked = FakeFlow({}, used=0, energy=10)
        with TemporaryDirectory(prefix="lanyue-sweep-locked-") as other:
            with contextlib.redirect_stdout(io.StringIO()):
                report = run_sweep(locked, 0, 2200106, report_dir=other, sleep=self.sleeps.append)
            self.assertEqual(report["rounds"], [])
            self.assertEqual(locked.count("scene.petPvpHandler.sweepPetPve"), 0)

    def test_uncertain_repeat_cannot_switch_to_sweep(self):
        from pet_pve_daily import run_unified
        f=FakeFlow({"2200101":1})
        original=f.request
        def wrong(route,params):
            reply=original(route,params)
            if route=="scene.petPvpHandler.endPveBattle":f.used=2
            return reply
        f.request=wrong
        with self.assertRaisesRegex(RuntimeError,"免费次数变化不符"):
            run_unified(f,0,"manual",target=2200101,report_dir=self.tmp.name,sleep=lambda _:None)
        writes=f.count("scene.petPvpHandler.sweepPetPve")
        with self.assertRaisesRegex(RuntimeError,"存在结果未确认"):
            run_unified(f,0,"sweep",target=2200101,report_dir=self.tmp.name,sleep=lambda _:None)
        self.assertEqual(f.count("scene.petPvpHandler.sweepPetPve"),writes)

    def test_sweep_transport_failure_is_not_retried(self):
        copies = {str(2200100 + i): 1 for i in range(1, 7)}
        flow = FakeFlow(copies, used=0, energy=10)
        original = flow.request
        def lost(route, params):
            if route == "scene.petPvpHandler.sweepPetPve":
                flow.requests.append((route, dict(params)))
                raise OSError("fixture transport lost after write")
            return original(route, params)
        flow.request = lost
        with self.assertRaisesRegex(RuntimeError, "扫荡结果不明"):
            run_sweep(flow, 0, 2200106, report_dir=self.tmp.name, sleep=self.sleeps.append)
        self.assertEqual(flow.count("scene.petPvpHandler.sweepPetPve"), 1)
        with self.assertRaisesRegex(RuntimeError, "存在结果未确认"):
            run_sweep(flow, 0, 2200106, report_dir=self.tmp.name, sleep=self.sleeps.append)
        self.assertEqual(flow.count("scene.petPvpHandler.sweepPetPve"), 1)


if __name__ == "__main__":
    unittest.main()
