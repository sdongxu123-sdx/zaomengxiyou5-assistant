# -*- coding: utf-8 -*-
"""主线首次挑战（首通）离线回归：协议执行、回读确认与父进程状态。

全部使用本地模拟 flow / 假进程，不登录游戏、不读取账号文件、不访问网络。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests", ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import lanyue_first_clear as fc  # noqa: E402
import lanyue_main_first_clear as mfc  # noqa: E402
from lanyue.farm import (  # noqa: E402
    FIRST_CLEAR_LABELS, MainFarmRunner, _parse_first_clear, _plan_text,
)
from lanyue.service import ConflictError, ValidationError  # noqa: E402
from test_main_farm import _Workbench, progress_snapshot  # noqa: E402


def info_of(dungeon, save_id="save-A", level=10):
    return {"code": 200, "info": {"_id": save_id, "uid": "u-fixture", "p1": {"level": level},
                                  "dungeon": copy.deepcopy(dungeon)}}


class FakeFlow:
    """Scripted protocol double: each queued item is a reply dict or an exception."""

    def __init__(self):
        self.requests = []
        self.queues = {}
        self.user_agent = "fixture"

    def queue(self, route, *items):
        self.queues.setdefault(route, []).extend(items)

    def request(self, route, params):
        self.requests.append((route, copy.deepcopy(params)))
        items = self.queues.get(route)
        if not items:
            raise AssertionError("unexpected request: %s" % route)
        item = items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return copy.deepcopy(item)

    def calls(self, suffix):
        return [p for r, p in self.requests if r.endswith(suffix)]

    def routes(self):
        return [r for r, _ in self.requests]


ENTRY = "connector.entryHandler.entry"
CREATE = "scene.copyHandler.createSinglePlayerCopy"
FINISH = "scene.copyHandler.finishSingleCopy"


def make_entry(flow):
    def entry():
        reply = flow.request(ENTRY, {"index": 0})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            raise RuntimeError("entry rejected")
        info = reply.get("info")
        if not isinstance(info, dict):
            raise RuntimeError("bad info")
        return info
    return entry


def run_flow(flow, mid, **kwargs):
    events = []
    picks = []
    kwargs.setdefault("stage_name", "测试关")
    out = mfc.run_first_clear(
        flow, mid, entry=make_entry(flow),
        create=lambda room: mfc.call_create(flow, room),
        finish=lambda created, rnd, win: mfc.call_finish(flow, created, rnd, win),
        pick=lambda room, created, rnd: picks.append(room),
        notify=lambda state, text: events.append((state, text)),
        sleep=lambda seconds: sleeps.append(seconds), **kwargs)
    return out, events, picks


sleeps = []


class PureHelperTests(unittest.TestCase):
    def setUp(self):
        sleeps.clear()

    def test_pass_count_distinguishes_missing_zero_cleared_and_invalid(self):
        info = {"dungeon": {"1": {"passNum": 3}, "2": {}, "3": {"passNum": "2"},
                            "4": {"passNum": 0}, "5": {"passNum": -1}, "6": {"passNum": True},
                            "7": None, "8": []}}
        self.assertEqual([fc.main_pass_count(info, m) for m in range(1, 10)],
                         [3, 0, 2, 0, None, None, 0, None, 0])
        self.assertIsNone(fc.main_pass_count({"dungeon": []}, 1))
        self.assertIsNone(fc.main_pass_count(None, 1))

    def test_stage_lock_reports_unlock_preconditions(self):
        info = {"p1": {"level": 5}, "dungeon": {"1": {"passNum": 1}, "2": {}}}
        self.assertEqual(fc.main_stage_lock(info, 1)[0], "ok")
        self.assertEqual(fc.main_stage_lock(info, 2)[0], "ok")
        self.assertEqual(fc.main_stage_lock(info, 3), ("previous", {"mid": 2}))
        self.assertEqual(fc.main_stage_lock(info, 4), ("previous", {"mid": 3}))
        # 第 64 关已开放首通：默认不再受保护，只按前置（第 63 关）判断；显式保护参数仍生效
        self.assertEqual(fc.main_stage_lock(info, 64)[0], "previous")
        self.assertEqual(fc.main_stage_lock(info, 64, protected=(64,))[0], "protected")
        self.assertEqual(fc.main_stage_lock(info, 3, protected=())[0], "previous")
        self.assertEqual(fc.main_stage_lock({"dungeon": {"1": {"passNum": -1}}}, 2)[0], "invalid")
        self.assertEqual(fc.main_stage_lock(info, 2, need_level=9), ("level", {"need": 9, "level": 5}))
        self.assertEqual(fc.main_stage_lock(info, 2, need_level=5)[0], "ok")

    def test_status_parser_maps_child_lines(self):
        self.assertEqual(_parse_first_clear("[首通] 挑战中：第 2 关 邀月廊 正在挑战"),
                         ("challenging", "第 2 关 邀月廊 正在挑战"))
        self.assertEqual(_parse_first_clear("[首通] 已获胜，等待记录同步：胜利结算已提交"),
                         ("awaiting_sync", "胜利结算已提交"))
        self.assertEqual(_parse_first_clear("[首通] 首通已确认：passNum 0→1，首通已确认"),
                         ("confirmed", "passNum 0→1，首通已确认"))
        self.assertEqual(_parse_first_clear("[首通] 挑战失败：胜利结算被服务器拒绝（x）"),
                         ("failed", "胜利结算被服务器拒绝（x）"))
        self.assertEqual(_parse_first_clear("[首通] 结果待核实：记录未同步"),
                         ("unverified", "记录未同步"))
        self.assertEqual(_parse_first_clear("[首通] 已跳过首通：本关已有通关记录"),
                         ("skipped", "本关已有通关记录"))
        self.assertIsNone(_parse_first_clear("[一键刷图] 已停止"))
        self.assertEqual(set(FIRST_CLEAR_LABELS) >= {"pending", "challenging", "awaiting_sync",
                                                     "confirmed", "failed", "unverified", "skipped", "stopped"}, True)

    def test_plan_text_separates_first_clear_from_repeats(self):
        cfg = lambda **k: {"first_clear": True, "times": 3, **k}
        self.assertEqual(_plan_text(cfg(), 1), "首通 1 场 + 重复 3 场")
        self.assertEqual(_plan_text(cfg(times=0), 1), "仅首通 1 场（不重复）")
        self.assertEqual(_plan_text(cfg(), 0), "重复 3 场（已有通关记录，跳过首通）")
        self.assertEqual(_plan_text(cfg(times=0), 0), "已有通关记录，无需首通")
        self.assertEqual(_plan_text({"first_clear": False, "times": 2}, 0), "重复 2 场")


class FirstClearExecutorTests(unittest.TestCase):
    def setUp(self):
        sleeps.clear()

    def test_unlocked_missing_record_is_confirmed_only_after_readback(self):
        flow = FakeFlow()
        # 挑战前回读（第 1 关已通关，第 2 关无记录）→ 创建 → 结算 → 回读（第 2 关 passNum=1）
        flow.queue(ENTRY, info_of({"1": {"passNum": 2}}), info_of({"1": {"passNum": 2}, "2": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 4321, "drops": []})
        flow.queue(FINISH, {"code": 200, "give": []})
        out, events, picks = run_flow(flow, 2, base_seconds=40, sync_attempts=3, sync_interval=1.5)
        self.assertEqual((out["state"], out["before"], out["after"], out["readbacks"], out["settled"]),
                         ("confirmed", 0, 1, 1, True))
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "confirmed"])
        self.assertEqual([r for r in flow.routes()], [ENTRY, CREATE, FINISH, ENTRY])
        create = flow.calls(CREATE)[0]
        self.assertEqual((create["mid"], type(create["rnd"]) is int), (2, True))
        finish = flow.calls(FINISH)[0]
        self.assertEqual((finish["win"], finish["star"], finish["starInfo"]), (1, 3, 7))
        self.assertEqual(finish["rnd"], 4321 ^ create["rnd"])
        self.assertEqual(picks, [2])
        # 主图等待真实发生，回读确认无需再查
        self.assertEqual(sleeps, [40])

    def test_explicit_zero_record_is_allowed(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({"1": {"passNum": 0}}), info_of({"1": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 55})
        flow.queue(FINISH, {"code": 200})
        out, events, _ = run_flow(flow, 1, base_seconds=0, sync_attempts=2, sync_interval=0.5)
        self.assertEqual(out["state"], "confirmed")
        self.assertEqual((out["before"], out["after"]), (0, 1))
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "confirmed"])

    def test_already_cleared_stage_skips_first_clear_without_any_write(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({"5": {"passNum": 3}}))
        out, events, picks = run_flow(flow, 5)
        self.assertEqual((out["state"], out["before"], out["after"], out["created"]), ("skipped", 3, 3, False))
        self.assertEqual([r for r in flow.routes()], [ENTRY])
        self.assertEqual([e[0] for e in events], ["skipped"])
        self.assertEqual(picks, [])

    def test_corrupt_or_missing_dungeon_data_fails_closed(self):
        for dungeon in ({"1": {"passNum": "abc"}}, {"1": {"passNum": -2}}, {"1": {"passNum": True}},
                        {"1": []}, None):
            with self.subTest(dungeon=dungeon):
                flow = FakeFlow()
                flow.queue(ENTRY, info_of(dungeon))
                out, events, _ = run_flow(flow, 1)
                self.assertEqual(out["state"], "failed")
                self.assertEqual(flow.routes(), [ENTRY])
                self.assertEqual([e[0] for e in events], ["failed"])
                self.assertIn("格式异常", out["reason"])

    def test_missing_previous_or_level_fails_before_create(self):
        cases = [
            ({"1": {"passNum": 0}}, 2, "previous", "--"),
            ({"1": {}}, 3, "previous", "--"),
            ({"1": {"passNum": 1}}, 3, "previous", "--"),
            ({"1": {"passNum": -1}}, 2, "invalid", "--"),
        ]
        for dun, mid, keyword, _ in cases:
            with self.subTest(mid=mid, keyword=keyword):
                flow = FakeFlow()
                flow.queue(ENTRY, info_of(dun))
                out, events, _ = run_flow(flow, mid)
                self.assertEqual(out["state"], "failed")
                self.assertEqual(flow.routes(), [ENTRY])
                if keyword == "previous":
                    self.assertIn("尚无通关记录", out["reason"])
                else:
                    self.assertIn("格式异常", out["reason"])
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({"1": {"passNum": 1}}, level=3))
        out, _, _ = run_flow(flow, 2, need_level=9)
        self.assertEqual(out["state"], "failed")
        self.assertIn("等级未达到", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_explicit_protected_argument_still_blocks_before_create(self):
        # 默认已无任何硬性保护关（含 64）；保护机制仍可按参数指定。
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({"63": {"passNum": 1}}))
        out, events, _ = run_flow(flow, 64, protected=(64,))
        self.assertEqual(out["state"], "failed")
        self.assertIn("首通保护", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        self.assertEqual([e[0] for e in events], ["failed"])

    def test_create_rejected_is_failed_and_never_settles(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}))
        flow.queue(CREATE, {"code": 500, "error": "次数不足"})
        out, events, _ = run_flow(flow, 1)
        self.assertEqual((out["state"], out["created"], out["settled"]), ("failed", False, False))
        self.assertIn("次数不足", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY, CREATE])

    def test_create_transport_error_is_unverified_without_settlement(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}))
        flow.queue(CREATE, TimeoutError("socket timeout"))
        out, events, _ = run_flow(flow, 1)
        self.assertEqual(out["state"], "unverified")
        self.assertIn("创建副本结果不明", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY, CREATE])
        self.assertEqual([e[0] for e in events], ["challenging", "unverified"])

    def test_finish_rejected_is_failed_after_single_readback(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), info_of({}))
        flow.queue(CREATE, {"code": 200, "rnd": 7})
        flow.queue(FINISH, {"code": 400, "error": "挑战失败"})
        out, events, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=1)
        self.assertEqual((out["state"], out["readbacks"], out["settled"]), ("failed", 1, False))
        self.assertIn("被服务器拒绝", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 1)  # 不重发结算
        self.assertEqual(flow.routes().count(CREATE), 1)
        self.assertEqual([e[0] for e in events], ["challenging", "failed"])

    def test_finish_transport_error_is_unverified_and_never_retried(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), info_of({}), info_of({}))
        flow.queue(CREATE, {"code": 200, "rnd": 9})
        flow.queue(FINISH, ConnectionResetError("reset"))
        out, events, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=2)
        self.assertEqual((out["state"], out["settled"], out["readbacks"]), ("unverified", False, 3))
        self.assertEqual(flow.routes().count(FINISH), 1)
        self.assertEqual(flow.routes().count(CREATE), 1)
        self.assertEqual(flow.routes().count(ENTRY), 4)
        self.assertEqual(sleeps, [0, 2, 2])
        self.assertEqual([e[0] for e in events], ["challenging", "unverified"])

    def test_win_settlement_without_record_change_is_unverified_after_limited_readbacks(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), info_of({}), info_of({}), info_of({}))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, {"code": 200})
        out, events, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=1.5)
        self.assertEqual((out["state"], out["created"], out["settled"], out["readbacks"]),
                         ("unverified", True, True, 3))
        self.assertIn("记录未同步", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 1)
        self.assertEqual(flow.routes().count(CREATE), 1)
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "unverified"])

    def test_delayed_record_sync_is_confirmed_without_resubmitting(self):
        flow = FakeFlow()
        # 第一次回读仍未变化（0 次），第二次回读显示 1 次
        flow.queue(ENTRY, info_of({}), info_of({}), info_of({"1": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 13})
        flow.queue(FINISH, {"code": 200})
        out, events, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=1.5)
        self.assertEqual((out["state"], out["after"], out["readbacks"]), ("confirmed", 1, 2))
        self.assertEqual(flow.routes().count(FINISH), 1)
        self.assertEqual(flow.routes().count(CREATE), 1)
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "confirmed"])
        self.assertEqual(sleeps, [0, 1.5])

    def test_readback_transport_error_then_success_confirms(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), RuntimeError("temporary read failure"), info_of({"1": {"passNum": 2}}))
        flow.queue(CREATE, {"code": 200, "rnd": 15})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=1)
        self.assertEqual((out["state"], out["after"], out["readbacks"]), ("confirmed", 2, 2))
        self.assertEqual(flow.routes().count(FINISH), 1)

    def test_readback_save_identity_mismatch_is_unverified_and_stops_reading(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}, save_id="save-A"), info_of({"1": {"passNum": 1}}, save_id="save-B"))
        flow.queue(CREATE, {"code": 200, "rnd": 17})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=1)
        self.assertEqual((out["state"], out["readbacks"]), ("unverified", 1))
        self.assertIn("存档身份", out["reason"])
        self.assertEqual(flow.routes().count(ENTRY), 2)

    def test_corrupt_readback_is_not_treated_as_cleared(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), {"code": 200, "info": {"_id": "save-A", "dungeon": {"1": {"passNum": "x"}}}},
                   info_of({"1": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 19})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_flow(flow, 1, sync_attempts=3, sync_interval=0)
        self.assertEqual((out["state"], out["readbacks"]), ("confirmed", 2))

    def test_pickup_failure_closes_copy_with_loss_settlement(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({}), info_of({}))
        flow.queue(CREATE, {"code": 200, "rnd": 23})
        flow.queue(FINISH, {"code": 200})
        events = []

        def boom(room, created, rnd):
            raise RuntimeError("拾取回包异常")

        out = mfc.run_first_clear(
            flow, 1, stage_name="测试关", entry=make_entry(flow),
            create=lambda room: mfc.call_create(flow, room),
            finish=lambda created, rnd, win: mfc.call_finish(flow, created, rnd, win),
            pick=boom, notify=lambda s, t: events.append((s, t)), sleep=lambda s: sleeps.append(s))
        self.assertEqual((out["state"], out["created"], out["settled"]), ("failed", True, False))
        finish = flow.calls(FINISH)
        self.assertEqual([(p["win"], p["rnd"]) for p in finish], [(0, 23 ^ flow.calls(CREATE)[0]["rnd"])])
        self.assertEqual([e[0] for e in events], ["challenging", "failed"])

    def test_boss_room_flow_finishes_on_last_room_and_confirms_main_stage(self):
        flow = FakeFlow()
        flow.queue(ENTRY, info_of({"1": {"passNum": 1}}), info_of({"1": {"passNum": 1}, "2": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 31}, {"code": 200, "rnd": 37})
        flow.queue(FINISH, {"code": 200})
        out, events, picks = run_flow(flow, 2, target_rooms=(102,), base_seconds=10, boss_seconds=5,
                                      sync_attempts=2, sync_interval=0)
        self.assertEqual(out["state"], "confirmed")
        self.assertEqual([p["mid"] for p in flow.calls(CREATE)], [2, 102])
        finish = flow.calls(FINISH)[0]
        self.assertEqual(finish["rnd"], 37 ^ flow.calls(CREATE)[1]["rnd"])
        self.assertEqual(picks, [2, 102])
        self.assertEqual(sleeps, [10, 5])


# ---------- 父进程（lanyue.farm.MainFarmRunner）离线状态机 ----------

class _FcProcess:
    """Fake child process printing scripted [首通]/[一键刷图] lines."""

    commands = []
    scenario = "confirmed_only"
    blocking = threading.Event()

    SCRIPTS = {
        "confirmed_only": (0, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 首通已确认：passNum 0→1，首通已确认",
            "[一键刷图] 本批完成",
        ]),
        "confirmed_repeat": (0, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 首通已确认：passNum 0→1，首通已确认",
            "[一键刷图] 1/3 完成：地面掉落1件，Boss房0件；passNum 1→2；领取 无道具",
            "[一键刷图] 2/3 完成：地面掉落1件，Boss房0件；passNum 2→3；领取 无道具",
            "[一键刷图] 3/3 完成：地面掉落1件，Boss房0件；passNum 3→4；领取 无道具",
            "[一键刷图] 本批完成",
        ]),
        "failed": (1, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 挑战失败：胜利结算被服务器拒绝（code=400）",
            "[一键刷图] 已停止：首次挑战未确认（挑战失败）：胜利结算被服务器拒绝（code=400）；未继续重复挑战",
        ]),
        "unverified": (1, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 结果待核实：结算回包成功但记录未同步（passNum 仍为 0，已只读复查 3 次）；结果待核实，未继续重复挑战，请稍后读取进度核对",
            "[一键刷图] 已停止：首次挑战未确认（结果待核实）：记录未同步；未继续重复挑战",
        ]),
        "failed_then_progress": (1, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 结果待核实：记录未同步",
            # 即使子进程异常多打印了进度行，首通未确认也不得计为成功
            "[一键刷图] 1/3 完成：passNum 0→0",
            "[一键刷图] 本批完成",
        ]),
        "skipped_repeat": (0, [
            "[首通] 已跳过首通：本关已有通关记录（passNum=2），跳过首次挑战，仅继续原重复挑战",
            "[一键刷图] 1/2 完成：passNum 2→3",
            "[一键刷图] 2/2 完成：passNum 3→4",
            "[一键刷图] 本批完成",
        ]),
        "blocked": (None, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
        ]),
    }

    def __init__(self, command, **kwargs):
        self.__class__.commands.append(list(command))
        self.returncode = None
        self.terminated = threading.Event()
        self.code, lines = self.SCRIPTS[self.scenario]
        self.stdout = self._lines(lines)

    def _lines(self, lines):
        for line in lines:
            yield line + "\n"
        if self.code is None:
            self.terminated.wait(5)
            self.returncode = -15
        else:
            self.returncode = self.code

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        for _ in self.stdout:
            pass
        if self.returncode is None:
            self.returncode = self.code if self.code is not None else -15
        return self.returncode

    def terminate(self):
        self.terminated.set()
        self.returncode = -15


class FarmFirstClearRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = ROOT / "engine" / "core"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.wb = _Workbench(self.root, self.core)
        self.wb.farm = MainFarmRunner(self.wb)
        self.runner = self.wb.farm
        _FcProcess.commands = []
        _FcProcess.scenario = "confirmed_only"
        patcher = patch("lanyue.farm.subprocess.Popen", _FcProcess)
        patcher.start()
        self.addCleanup(patcher.stop)

    def payload(self, **changes):
        value = {"confirm": True, "mid": 2, "times": 3, "progress": "increase", "loot": "small",
                 "first_clear": True, "base_seconds": 0.1, "boss_seconds": 0.2, "round_seconds": 0.3,
                 "allow_supplies": False}
        value.update(changes)
        return value

    def settle(self):
        deadline = time.time() + 3
        while time.time() < deadline:
            snap = self.runner.snapshot()
            if snap["status"] != "running":
                return snap
            time.sleep(0.01)
        self.fail("fake farm process did not settle")

    def snapshot(self, passed=(1,), status=1, record_states=None):
        data = progress_snapshot(passed=passed, status=status)
        if record_states is not None:
            data["record_states"] = record_states
        return data

    # ---- 校验与命令 ----

    def test_validate_first_clear_rules(self):
        cfg = self.runner.validate(self.payload(times=0))
        self.assertEqual((cfg["first_clear"], cfg["times"], cfg["progress"]), (True, 0, "increase"))
        cfg = self.runner.validate(self.payload(times=4))
        self.assertEqual((cfg["first_clear"], cfg["times"]), (True, 4))
        for bad in (self.payload(first_clear="yes"), self.payload(first_clear=1),
                    self.payload(progress="keep"), self.payload(times=-1)):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    self.runner.validate(bad)
        # 不勾选首次挑战时，无记录关卡仍不可用「是否通关」提交胜利结算
        plain = self.runner.validate(self.payload(times=2, first_clear=False))
        self.assertFalse(plain["first_clear"])
        # 第 64 关（穹顶宫）已按要求开放首通
        cfg64 = self.runner.validate(self.payload(mid=64, times=0))
        self.assertEqual((cfg64["mid"], cfg64["first_clear"], cfg64["times"]), (64, True, 0))
        cfg64_repeat = self.runner.validate(self.payload(mid=64, times=2, first_clear=False))
        self.assertEqual((cfg64_repeat["mid"], cfg64_repeat["progress"]), (64, "increase"))

    def test_command_passes_first_clear_and_zero_repeats(self):
        cfg = self.runner.validate(self.payload(times=0, mid=3))
        cmd = self.runner._command(cfg)
        self.assertIn("--first-clear", cmd)
        self.assertEqual(cmd[cmd.index("--times") + 1], "0")
        self.assertEqual(cmd[cmd.index("--progress") + 1], "increase")
        self.assertEqual(cmd[cmd.index("--mid") + 1], "3")

    def test_save_and_read_preference_with_first_clear(self):
        scope = "0123456789abcdef:0"
        self.wb.storage.root = self.root / "storage"
        self.wb.storage.current_scope = lambda: scope
        self.wb.accounts = SimpleNamespace(active_scope=lambda: scope)
        self.wb.login_center = SimpleNamespace(busy=False)
        self.wb.storage.root.mkdir(parents=True, exist_ok=True)
        cfg = {k: v for k, v in self.payload(times=0).items() if k != "confirm"}
        self.wb.farm.save_preference({"scope": scope, "settings": cfg})
        pref = self.wb.farm.preference(scope, self.runner.catalog())
        self.assertEqual((pref["first_clear"], pref["times"], pref["progress"]), (True, 0, "increase"))
        # 旧版 8 字段偏好仍然可读
        legacy = self.root / "storage" / "brush"
        old = {"mid": 1, "times": 2, "loot": "small", "progress": "keep", "allow_supplies": False,
               "base_seconds": 40, "boss_seconds": 10, "round_seconds": 5}
        (legacy / "0123456789abcdef-0.json").write_text(json.dumps(old), encoding="utf-8")
        pref = self.wb.farm.preference(scope, self.runner.catalog())
        self.assertEqual((pref["mid"], pref["times"], "first_clear" in pref), (1, 2, False))

    # ---- 启动前只读预检 ----

    def test_preflight_blocks_unmet_previous_stage_before_spawn(self):
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=())})
        with self.assertRaisesRegex(ValidationError, "前置第 1 关尚无通关记录.*未创建副本"):
            self.wb.farm.start(self.payload())
        self.assertEqual([], _FcProcess.commands)
        self.assertFalse(self.runner.active)

    def test_preflight_blocks_invalid_record_but_allows_stage_64(self):
        with self.assertRaisesRegex(ValidationError, "第 2 关通关记录格式异常.*未创建副本"):
            self.runner._check_progress(self.snapshot(passed=(1,), record_states={"2": "invalid"}),
                                        {"mid": 2, "times": 0, "progress": "increase", "first_clear": True})
        snap64 = self.snapshot(passed=tuple(range(1, 64)))
        self.runner._check_progress(snap64, {"mid": 64, "times": 0, "progress": "increase", "first_clear": True})
        self.assertEqual([], _FcProcess.commands)
        _FcProcess.scenario = "confirmed_only"
        self.wb.query_runner = _Probe({"structured": snap64})
        self.wb.farm.start(self.payload(mid=64, times=0))
        state = self.settle()
        self.assertEqual((state["status"], state["first_clear"]["state"]), ("done", "confirmed"))
        self.assertEqual(state["stage"]["mid"], 64)
        self.assertEqual(len(_FcProcess.commands), 1)
        self.assertEqual(("--mid", "64"), tuple(_FcProcess.commands[0][_FcProcess.commands[0].index("--mid"):_FcProcess.commands[0].index("--mid") + 2]))

    def test_preflight_skips_first_clear_for_recorded_stage_but_runs_repeats(self):
        _FcProcess.scenario = "skipped_repeat"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1, 2))})
        self.wb.farm.start(self.payload(mid=2, times=2))
        state = self.settle()
        self.assertEqual(state["status"], "done")
        self.assertEqual(state["plan"], {"first_clear_games": 0, "repeat_games": 2,
                                         "text": "重复 2 场（已有通关记录，跳过首通）"})
        self.assertIn("跳过", state["first_clear"]["detail"])
        self.assertEqual(state["first_clear"]["state"], "skipped")
        # 子进程跳过首通后仍按原计划完成 2 次重复挑战
        self.assertEqual(state["completed"], 2)

    def test_preflight_rejects_cleared_stage_with_zero_repeats(self):
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1, 2))})
        with self.assertRaisesRegex(ValidationError, "已有通关记录.*跳过首通"):
            self.wb.farm.start(self.payload(mid=2, times=0))
        self.assertEqual([], _FcProcess.commands)

    def test_preflight_failure_never_spawns(self):
        self.wb.query_runner = _Probe(error=RuntimeError("read failed"))
        with self.assertRaises(Exception):
            self.wb.farm.start(self.payload())
        self.assertEqual([], _FcProcess.commands)

    # ---- 状态机 ----

    def test_first_clear_only_succeeds_without_extra_repeats(self):
        _FcProcess.scenario = "confirmed_only"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=0))
        state = self.settle()
        self.assertEqual((state["status"], state["completed"], state["total"], state["partial"]),
                         ("done", 0, 0, False))
        self.assertEqual(state["first_clear"]["state"], "confirmed")
        self.assertEqual(state["plan"]["text"], "仅首通 1 场（不重复）")
        self.assertIn("仅首通 1 场", state["summary"])
        self.assertEqual(state["config"]["times"], 0)

    def test_first_clear_then_repeats_requires_confirmed_before_done(self):
        _FcProcess.scenario = "confirmed_repeat"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=3))
        state = self.settle()
        self.assertEqual((state["status"], state["completed"], state["total"]), ("done", 3, 3))
        self.assertEqual(state["first_clear"]["state"], "confirmed")
        self.assertEqual(state["plan"], {"first_clear_games": 1, "repeat_games": 3,
                                         "text": "首通 1 场 + 重复 3 场"})
        self.assertIn("首通已确认", state["summary"])
        self.assertIn("3 / 3", state["summary"])

    def test_failed_first_clear_is_not_success_and_does_not_claim_repeats(self):
        _FcProcess.scenario = "failed"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=3))
        state = self.settle()
        self.assertEqual((state["status"], state["completed"], state["partial"]), ("failed", 0, True))
        self.assertEqual(state["first_clear"]["state"], "failed")
        self.assertIn("首次挑战失败", state["summary"])
        self.assertIn("未继续重复挑战", state["summary"])
        self.assertIn("[一键刷图] 已停止", state.get("error", ""))

    def test_unverified_first_clear_is_not_success_even_if_child_prints_progress(self):
        _FcProcess.scenario = "failed_then_progress"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=3))
        state = self.settle()
        self.assertEqual((state["status"], state["completed"]), ("failed", 1))
        self.assertEqual(state["first_clear"]["state"], "unverified")
        self.assertIn("结果待核实", state["summary"])
        self.assertNotIn("本批完成", state["summary"])

    def test_unverified_after_sync_retries_shows_waiting_state_in_receipt(self):
        _FcProcess.scenario = "unverified"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=3))
        state = self.settle()
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["first_clear"]["state"], "unverified")
        self.assertTrue(any("已获胜，等待记录同步" in line for line in state["lines"]))
        self.assertTrue(any("结果待核实" in line for line in state["lines"]))
        self.assertEqual(state["completed"], 0)

    def test_measured_skip_still_runs_repeats_when_recorded(self):
        _FcProcess.scenario = "skipped_repeat"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=2))  # snapshot 显示无记录，子进程回读已有记录后跳过首通
        state = self.settle()
        self.assertEqual((state["status"], state["completed"], state["total"]), ("done", 2, 2))
        self.assertEqual(state["first_clear"]["state"], "skipped")

    def test_double_click_during_first_clear_is_conflict_and_spawns_once(self):
        _FcProcess.scenario = "blocked"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=1))
        deadline = time.time() + 3
        while time.time() < deadline and not _FcProcess.commands:
            time.sleep(0.01)
        with self.assertRaisesRegex(ConflictError, "已有一批"):
            self.wb.farm.start(self.payload(times=1))
        self.assertEqual(1, len(_FcProcess.commands))
        state = self.runner.snapshot()
        self.assertEqual(state["first_clear"]["state"], "challenging")
        self.assertIn("首次挑战中", state["summary"])
        self.wb.farm.stop()
        state = self.settle()
        self.assertEqual(state["status"], "stopped")

    def test_stop_while_first_clear_unconfirmed_marks_stopped_and_no_repeat_claim(self):
        _FcProcess.scenario = "blocked"
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=3))
        deadline = time.time() + 3
        while time.time() < deadline and not _FcProcess.commands:
            time.sleep(0.01)
        time.sleep(0.05)
        state = self.runner.snapshot()
        self.assertEqual((state["status"], state["first_clear"]["state"], state["completed"]), ("running", "challenging", 0))
        self.wb.farm.stop(expected_id=state["id"])
        state = self.settle()
        self.assertEqual((state["status"], state["partial"], state["completed"]), ("stopped", True, 0))
        self.assertEqual(state["first_clear"]["state"], "stopped")
        self.assertIn("首通尚未确认", state["summary"])
        self.assertIn("未继续重复挑战", state["summary"])
        self.assertIn("角色、背包和关卡状态均可能已改变", state["summary"])

    def test_stop_before_launch_never_spawns(self):
        entered = threading.Event()
        original = self.runner._worker

        def paused(ctx):
            entered.wait(2)
            return original(ctx)

        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        with patch.object(self.runner, "_worker", side_effect=paused):
            self.wb.farm.start(self.payload(times=3))
            self.wb.farm.stop()
            entered.set()
            state = self.settle()
        self.assertEqual((state["status"], state["partial"]), ("stopped", False))
        self.assertEqual([], _FcProcess.commands)

    def test_scope_change_blocks_first_clear_before_spawn(self):
        self.wb.storage.current_scope = lambda: "0123456789abcdef:0"
        self.wb.accounts = SimpleNamespace(active_scope=lambda: "0123456789abcdef:1")
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        with self.assertRaisesRegex(ConflictError, "当前账号或存档已变化"):
            self.wb.farm.start(self.payload(times=0), expected_scope="0123456789abcdef:0")
        self.assertEqual([], _FcProcess.commands)
        self.assertFalse(self.runner.active)
        self.assertEqual("idle", self.runner.snapshot()["status"])

    def test_child_secret_is_redacted_from_lines(self):
        _FcProcess.scenario = "confirmed_only"
        _FcProcess.SCRIPTS = dict(_FcProcess.SCRIPTS)
        _FcProcess.SCRIPTS["confirmed_only"] = (0, [
            "[首通] 挑战中：token=child-secret-123",
            "[首通] 首通已确认：passNum 0→1 token=child-secret-123",
            "[一键刷图] 本批完成 token=child-secret-123",
        ])
        self.addCleanup(lambda: _FcProcess.SCRIPTS.__setitem__("confirmed_only", (0, [
            "[首通] 挑战中：第 2 关 邀月廊 正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 首通已确认：passNum 0→1，首通已确认",
            "[一键刷图] 本批完成",
        ])))
        self.wb.query_runner = _Probe({"structured": self.snapshot(passed=(1,))})
        self.wb.farm.start(self.payload(times=0))
        state = self.settle()
        self.assertEqual(state["status"], "done")
        self.assertNotIn("child-secret-123", repr(state))


class EngineFlow:
    """Stateful protocol double for exercising engine/core/main_farm.run itself."""

    def __init__(self, dungeon, *, slot_status=1, save_id="save-A", sync=True,
                 sync_skips=0, create_error=None, create_reject=None, finish_raises=None,
                 finish_reject=None, drops=None):
        self.user_agent = "fixture"
        self.dungeon = copy.deepcopy(dungeon)
        self.slot_status = slot_status
        self.save_id = save_id
        self.sync = sync
        self.sync_skips = sync_skips
        self.create_error = create_error
        self.create_reject = create_reject
        self.finish_raises = finish_raises
        self.finish_reject = finish_reject
        self.drops = list(drops or [])
        self.calls = []
        self.seq = 0
        self.pending = None
        self.pending_mid = None
        self.skip_left = 0
        self.game = self
        self.wins = []

    def disconnect(self):
        return None

    def _apply_sync(self):
        mid = self.pending_mid
        self.pending_mid = None
        row = self.dungeon.setdefault(str(mid), {})
        row["passNum"] = int(row.get("passNum") or 0) + 1

    def request(self, route, params, callback=None):
        self.calls.append((route, copy.deepcopy(params)))
        reply = self._handle(route, params)
        if callback is not None:
            callback(reply, 0)
        return reply

    def _handle(self, route, params):
        if route == "connector.roleHandler.getUserInfo":
            if self.slot_status is None:
                return {"code": 500, "error": "unavailable"}
            return {"code": 200, "user": {"records": [{"index": 0, "status": self.slot_status}]}}
        if route == "connector.entryHandler.entry":
            if self.pending_mid is not None:
                if self.skip_left > 0:
                    self.skip_left -= 1
                elif self.sync:
                    self._apply_sync()
            return {"code": 200, "info": {"_id": self.save_id, "uid": "u1", "p1": {"level": 10},
                                          "dungeon": copy.deepcopy(self.dungeon)}}
        if route == "scene.copyHandler.createSinglePlayerCopy":
            if self.create_error is not None:
                raise self.create_error
            if self.create_reject is not None:
                return dict(self.create_reject)
            self.seq += 1
            self.pending = {"mid": params["mid"], "rnd": 100 + self.seq}
            return {"code": 200, "rnd": 100 + self.seq, "drops": copy.deepcopy(self.drops)}
        if route == "scene.copyHandler.syncDropInfo":
            return {"code": 200, "give": []}
        if route == "scene.copyHandler.finishSingleCopy":
            self.wins.append((self.pending["mid"], params["win"]))
            if self.finish_raises is not None:
                raise self.finish_raises
            if self.finish_reject is not None:
                return dict(self.finish_reject)
            if params["win"] == 1:
                self.pending_mid = self.pending["mid"]
                self.skip_left = self.sync_skips
                if self.sync and self.sync_skips == 0:
                    self._apply_sync()
            else:
                self.pending_mid = None
            return {"code": 200, "give": []}
        raise AssertionError("unexpected route: %s" % route)

    def names(self):
        return [r.split(".")[-1] for r, _ in self.calls]

    def payloads(self, suffix):
        return [p for r, p in self.calls if r.endswith(suffix)]


class EngineMainFarmTests(unittest.TestCase):
    """Exercise the real engine main_farm.run with a fake transport only."""

    @classmethod
    def setUpClass(cls):
        # A fresh package has no account.local.json; never let importing the
        # engine module fall into the interactive account prompt during tests.
        if "daily_auto" not in sys.modules:
            import types
            stub = types.ModuleType("daily_auto")
            stub.UID = "offline-fixture"
            stub.USERNAME = "offline-fixture"
            stub.COOKIES = {}
            stub.GATE_IPS = []
            stub.PORT = 0
            stub.RECORD_INDEX = 0
            stub.PICKUP_SUPPLIES = False
            sys.modules["daily_auto"] = stub
            cls._injected_daily_auto = True
        else:
            cls._injected_daily_auto = False
        import main_farm
        cls.mf = main_farm

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "_injected_daily_auto", False):
            sys.modules.pop("main_farm", None)
            sys.modules.pop("daily_auto", None)

    def setUp(self):
        self._orig_connect = self.mf._connect
        self._orig_index = self.mf.da.RECORD_INDEX
        self.mf.da.RECORD_INDEX = 0
        self.addCleanup(self._restore)

    def _restore(self):
        self.mf._connect = self._orig_connect
        self.mf.da.RECORD_INDEX = self._orig_index

    def run_engine(self, flow, mid, times, **kwargs):
        import contextlib
        import io
        self.mf._connect = lambda: flow
        kwargs.setdefault("first_clear", True)
        kwargs.setdefault("sync_attempts", 3)
        kwargs.setdefault("sync_interval", 0)
        buf = io.StringIO()
        error = None
        with contextlib.redirect_stdout(buf):
            try:
                self.mf.run(mid, times, "increase", "small", 0, 0, 0, False, None, **kwargs)
            except Exception as exc:  # captured for assertions on refusal paths
                error = exc
        return buf.getvalue(), error

    def test_first_clear_then_repeats_calls_real_protocol_sequence(self):
        flow = EngineFlow({"1": {"passNum": 3}})
        out, error = self.run_engine(flow, 2, 2)
        self.assertIsNone(error)
        self.assertEqual(flow.dungeon["2"]["passNum"], 3)  # 首通 1 + 重复 2
        self.assertEqual(flow.wins, [(2, 1), (2, 1), (2, 1)])
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 3)
        self.assertEqual(flow.names().count("finishSingleCopy"), 3)
        self.assertIn("[首通] 首通已确认", out)
        self.assertIn("首通 1 场 + 重复 2 场", out)
        self.assertIn("[一键刷图] 1/2 完成", out)
        self.assertIn("[一键刷图] 2/2 完成", out)
        self.assertIn("[一键刷图] 本批完成", out)
        # 首通在第一次重复之前：回读确认（entry）并刷新状态后，才出现第一次重复的 create
        names = flow.names()
        self.assertEqual(names[:8], ["getUserInfo", "entry", "entry", "createSinglePlayerCopy",
                                    "finishSingleCopy", "entry", "entry", "createSinglePlayerCopy"])
        finish = flow.payloads("finishSingleCopy")[0]
        self.assertEqual((finish["win"], finish["star"], finish["starInfo"]), (1, 3, 7))

    def test_first_clear_only_runs_exactly_one_battle(self):
        flow = EngineFlow({})
        out, error = self.run_engine(flow, 1, 0)
        self.assertIsNone(error)
        self.assertEqual(flow.wins, [(1, 1)])
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)
        self.assertIn("[一键刷图] 本批完成", out)

    def test_record_never_changes_stops_before_any_repeat(self):
        flow = EngineFlow({"1": {"passNum": 1}}, sync=False)
        out, error = self.run_engine(flow, 2, 3)
        self.assertIsNotNone(error)
        self.assertIn("首次挑战未确认", str(error))
        self.assertIn("结果待核实", str(error))
        self.assertEqual(flow.wins, [(2, 1)])
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)
        self.assertEqual(flow.names().count("finishSingleCopy"), 1)
        # 初始 1 次 + 最多 3 次只读复查；记录始终不变
        self.assertEqual(flow.names().count("entry"), 1 + 1 + 3)
        self.assertNotIn("1/3 完成", out)

    def test_delayed_sync_confirms_after_limited_readbacks(self):
        flow = EngineFlow({"1": {"passNum": 1}}, sync_skips=2)
        out, error = self.run_engine(flow, 2, 0)
        self.assertIsNone(error)
        self.assertIn("[首通] 已获胜，等待记录同步", out)
        self.assertIn("[首通] 首通已确认", out)
        self.assertEqual(flow.dungeon["2"]["passNum"], 1)
        self.assertEqual(flow.wins, [(2, 1)])
        self.assertEqual(flow.names().count("finishSingleCopy"), 1)
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)

    def test_finish_exception_is_unverified_and_never_resubmits(self):
        flow = EngineFlow({}, finish_raises=ConnectionResetError("boom"))
        out, error = self.run_engine(flow, 1, 2)
        self.assertIsNotNone(error)
        self.assertIn("结果待核实", str(error))
        self.assertEqual(flow.names().count("finishSingleCopy"), 1)
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)
        self.assertEqual(flow.wins, [(1, 1)])

    def test_finish_rejected_reports_challenge_failed(self):
        flow = EngineFlow({}, finish_reject={"code": 400, "error": "结算校验失败"})
        out, error = self.run_engine(flow, 1, 2)
        self.assertIsNotNone(error)
        self.assertIn("挑战失败", str(error))
        self.assertIn("挑战失败", out)
        self.assertEqual(flow.names().count("finishSingleCopy"), 1)
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)

    def test_create_fails_before_battle_without_settlement(self):
        flow = EngineFlow({}, create_error=RuntimeError("timeout"))
        out, error = self.run_engine(flow, 1, 2)
        self.assertIsNotNone(error)
        self.assertIn("结果待核实", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)
        self.assertEqual(flow.names().count("finishSingleCopy"), 0)

    def test_plain_increase_without_first_clear_is_still_refused(self):
        flow = EngineFlow({"1": {"passNum": 0}})
        out, error = self.run_engine(flow, 1, 2, first_clear=False)
        self.assertIsInstance(error, ValueError)
        self.assertIn("不能用预设胜利结算代替首次战斗", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 0)
        self.assertEqual(flow.names().count("finishSingleCopy"), 0)

    def test_stage_64_first_clear_is_now_supported(self):
        flow = EngineFlow({"63": {"passNum": 1}})
        out, error = self.run_engine(flow, 64, 0)
        self.assertIsNone(error, out)
        self.assertEqual(flow.wins, [(64, 1)])
        self.assertEqual(flow.dungeon["64"]["passNum"], 1)
        self.assertIn("[首通] 首通已确认", out)
        self.assertIn("[一键刷图] 本批完成", out)
        # 未通关第 63 关时仍按前置未满足拒绝
        flow = EngineFlow({"63": {}})
        out, error = self.run_engine(flow, 64, 0)
        self.assertIsNotNone(error)
        self.assertIn("前置第 63 关尚无通关记录", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 0)

    def test_unsatisfied_previous_stage_refused_before_create(self):
        flow = EngineFlow({"1": {}})
        out, error = self.run_engine(flow, 2, 1)
        self.assertIsNotNone(error)
        self.assertIn("前置第 1 关尚无通关记录", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 0)

    def test_bad_slot_status_or_corrupt_record_blocks_before_create(self):
        flow = EngineFlow({}, slot_status=0)
        out, error = self.run_engine(flow, 1, 1)
        self.assertIn("存档槽不可用", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 0)
        flow = EngineFlow({"1": {"passNum": "unknown"}})
        out, error = self.run_engine(flow, 1, 1)
        self.assertIn("格式异常", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 0)

    def test_drops_pickup_happens_before_win_settlement(self):
        drops = [{"type": "item", "subType": "101020001", "count": 1, "dropIndex": 0}]
        flow = EngineFlow({}, drops=drops)
        out, error = self.run_engine(flow, 1, 0)
        self.assertIsNone(error)
        names = flow.names()
        self.assertIn("syncDropInfo", names)
        self.assertLess(names.index("syncDropInfo"), names.index("finishSingleCopy"))
        self.assertEqual(flow.payloads("finishSingleCopy")[0]["win"], 1)

    def test_insufficient_attempts_rejection_creates_no_battle_and_no_settlement(self):
        flow = EngineFlow({}, create_reject={"code": 400, "error": "次数不足"})
        out, error = self.run_engine(flow, 1, 2)
        self.assertIsNotNone(error)
        self.assertIn("挑战失败", str(error))
        self.assertIn("次数不足", str(error))
        self.assertEqual(flow.names().count("createSinglePlayerCopy"), 1)
        self.assertEqual(flow.names().count("finishSingleCopy"), 0)
        self.assertNotIn("1/2 完成", out)

    def test_first_clear_never_calls_ticket_or_purchase_routes(self):
        flow = EngineFlow({"1": {"passNum": 1}})
        out, error = self.run_engine(flow, 2, 1)
        self.assertIsNone(error)
        used = {r for r, _ in flow.calls}
        self.assertTrue(used <= {
            "connector.roleHandler.getUserInfo", "connector.entryHandler.entry",
            "scene.copyHandler.createSinglePlayerCopy", "scene.copyHandler.syncDropInfo",
            "scene.copyHandler.finishSingleCopy",
        }, used)

    def test_already_cleared_stage_skips_first_clear_and_runs_repeats(self):
        flow = EngineFlow({"1": {"passNum": 2}})
        out, error = self.run_engine(flow, 1, 2)
        self.assertIsNone(error)
        self.assertIn("已跳过首通", out)
        self.assertEqual(flow.wins, [(1, 1), (1, 1)])
        self.assertEqual(flow.dungeon["1"]["passNum"], 4)


class _Probe:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def run(self, query_id, request_id, cancel):
        self.calls.append(query_id)
        if self.error is not None:
            raise self.error
        return self.result


if __name__ == "__main__":
    unittest.main()
