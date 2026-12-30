"""Offline contracts for strict two/three-player Manhuang shared chest runs.

All transports here are in-memory fakes. Nothing reads a real session or
contacts a game service.
"""
from __future__ import annotations

from collections import Counter
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps", ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue.engine import LegacyEngine
from lanyue.manhuang_team_runner import (
    CHANGE_STATUS, CREATE_ROOM, DROP, EXIT_ROOM, JOIN_ROOM, LOADING,
    PREPARE, REWARD, SET_PASSWORD, TeamAbort, execute, resolve_profiles,
)
from lanyue.service import ConflictError, ValidationError, Workbench
from lanyue.storage import Storage


MID = 1400101
CLASSES = {"101": 0, "102": 1}


class FakeGame:
    def __init__(self, members, *, mid=MID, drop_indices=None):
        self.members = members
        self.mid = mid
        self.drop_indices = list(drop_indices if drop_indices is not None else [0, 1])
        self.by_uid = {m["uid"]: m for m in members}
        self.title_to_uid = {m["title"]: m["uid"] for m in members}
        self.flows = []
        self.calls = []
        self.rooms = 0
        self.current_room = None
        self.team_connections = 0
        self.team_ports = []
        self.wallet_reads = 0
        self.reward_replies = {}
        self.actual_replies = {}
        self.fail_route = None
        self.fail_at = 1
        self.fail_count = 0
        self.mutate_wallet = False
        self.wallet_mutated = False
        self.wire_copy_type = self.mid
        self.wire_port = 12345
        self.wire_instance = "fixture-instance"

    def attach(self, raw, slot):
        uid = str(raw["uid"])
        member = self.by_uid[uid]
        flow = FakeFlow(self, uid)
        self.flows.append(flow)
        return flow

    def snapshot(self, uid):
        m = self.by_uid[uid]
        items = {}
        for index, (pid, count) in enumerate(sorted(m["bag"].items())):
            items[str(index)] = {"id": pid, "count": count, "isConsume": CLASSES[pid]}
        return {
            "uid": m["uid"], "dungeon": {str(self.mid): {"passNum": m["passNum"]}},
            "bag": {"itemBagMax": 100, "consumablesBagMax": 100, "item": items},
        }

    def read_state(self, info, flow=None):
        m = self.by_uid[str(info["uid"])]
        return {"remain": m["remain"], "marker": "fixture-marker", "day": "fixture-day", "max": 5}

    def inventory(self, info, flow=None):
        m = self.by_uid[str(info["uid"])]
        totals = Counter({pid: value for pid, value in m["bag"].items() if value >= 0})
        occupied = Counter(1 for pid, count in m["bag"].items() if count > 0)
        # Each fixture class has only one configured reward item in one stack.
        free = {kind: 100 - sum(1 for pid, count in m["bag"].items() if count > 0 and CLASSES[pid] == kind)
                for kind in (0, 1)}
        return totals, free

    def has_room(self, classes, totals, free, flow=None):
        missing = Counter(classes[pid] for pid in classes if totals[pid] == 0)
        return all(missing[kind] <= free[kind] for kind in (0, 1))

    def wallet(self):
        self.wallet_reads += 1
        return (100, 200)

    def request(self, flow, route, data):
        self.calls.append((flow.uid, route, copy.deepcopy(data)))
        if self.fail_route == route:
            self.fail_count += 1
            if self.fail_count == self.fail_at:
                raise OSError("fixture transport failure")
        if route == CREATE_ROOM:
            self.rooms += 1
            self.current_room = {"roomId": f"fixture-room-{self.rooms}",
                                 "players": [{"uid": flow.uid}]}
            return {"code": 200, "room": copy.deepcopy(self.current_room)}
        if route == SET_PASSWORD:
            return {"code": 200}
        if route == JOIN_ROOM:
            self.current_room["players"].append({"uid": flow.uid})
            return {"code": 200, "room": copy.deepcopy(self.current_room)}
        if route in (CHANGE_STATUS, EXIT_ROOM):
            return {"code": 200}
        if route == PREPARE:
            for other in self.flows:
                other.fire("onPrepareCreateOnlineCopy", {"ok": True})
            return {"code": 200}
        if route == DROP:
            return {"code": 200, "drop": [{"dropIndex": i} for i in self.drop_indices]}
        if route == REWARD:
            index = data.get("i")
            if index not in self.drop_indices:
                raise AssertionError("reward referenced an unknown drop index")
            reply = copy.deepcopy(self.reward_replies.get(flow.uid,
                                  [{"type": "item", "subType": "101", "count": 2},
                                   {"type": "item", "subType": "102", "count": 1}]))
            actual = copy.deepcopy(self.actual_replies.get(flow.uid, reply))
            for row in actual:
                self.by_uid[flow.uid]["bag"][row["subType"]] += row["count"]
            return {"code": 200, "give": reply}
        raise AssertionError("unexpected login route " + route)

    def notify(self, flow, route, data):
        self.calls.append((flow.uid, "notify:" + route, copy.deepcopy(data)))
        if route == LOADING and data.get("percent") == 100:
            online = {"copyType": self.wire_copy_type, "instId": self.wire_instance, "ip": "127.0.0.1",
                      "port": self.wire_port, "password": "", "cg": "cg1",
                      "playerInfos": [{"uid": m["uid"]} for m in self.members]}
            for other in self.flows:
                other.fire("onCreateOnlineCopy", copy.deepcopy(online))

    def team_request(self, team, route, data):
        uid = team.uid
        self.calls.append((uid, "team:" + route, copy.deepcopy(data)))
        if route == "copy.copyHandler.enter":
            if data.get("playerId") != uid:
                return {"code": 500}
            team.fire()
            return {"code": 200}
        if route == "copy.copyHandler.battleExit":
            self.by_uid[uid]["remain"] -= 1
            if self.mutate_wallet and not self.wallet_mutated:
                self.wallet_mutated = True
                # Deliberately return a different wallet only to test guards.
                self.wallet = lambda: (99, 200)  # type: ignore[method-assign]
            return {"code": 200}
        raise AssertionError("unexpected team route " + route)


class FakeFlow:
    def __init__(self, game, uid):
        self.backend, self.uid = game, uid
        self.handlers = {}
        self.game_events = {}
        self.halted = False
        self.game = type("GameEvents", (), {"notify": lambda _self, route, data: game.notify(self, route, data)})()

    def on(self, route, callback):
        self.handlers.setdefault(route, []).append(callback)

    def fire(self, route, payload):
        for callback in self.handlers.get(route, []):
            callback(payload)

    def request(self, route, data):
        return self.backend.request(self, route, data)

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[离线 Fake] " + message + "；已停止后续请求")

    def disconnect(self):
        return None


class FakeTeam:
    def __init__(self, game):
        self.game, self.uid, self.on_loaded = game, None, None

    def connect(self, ip, port, user=None, handshake_cb=None):
        self.game.team_connections += 1
        self.game.team_ports.append(port)
        if callable(handshake_cb):
            handshake_cb({"code": 200})

    def on(self, route, callback):
        if route == "onAllLoadComplete":
            self.on_loaded = callback

    def fire(self):
        if callable(self.on_loaded):
            self.on_loaded({})

    def notify(self, route, data):
        self.game.calls.append((self.uid, "team:notify:" + route, copy.deepcopy(data)))

    def request(self, route, data):
        if route == "copy.copyHandler.enter":
            self.uid = str(data.get("playerId"))
        return self.game.team_request(self, route, data)

    def disconnect(self):
        return None


class FakeRuntime:
    def __init__(self, game):
        self.game = game
        self.ids = list(range(1400101, 1400114))
        self.sleeps = []

    def connect(self, raw, slot):
        flow = self.game.attach(raw, slot)
        return flow, self.game.snapshot(str(raw["uid"]))

    def enter(self, flow, slot):
        return self.game.snapshot(flow.uid)

    def policy(self):
        # Match the production policy: keys and room ids are multiplayer ids,
        # while each stage's "mid" names its paired single-player copy.
        return {"max": 10, "stages": {str(mid): {"mid": mid + 10000, "name": "fixture",
                                                   "classes": dict(CLASSES)} for mid in self.ids}}

    def request(self, client, route, data, timeout=15):
        return client.request(route, data)

    def client_factory(self):
        return FakeTeam(self.game)

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def state(self, info, flow=None):
        return self.game.read_state(info, flow)

    def inventory(self, info, flow=None):
        return self.game.inventory(info, flow)

    def has_room(self, classes, totals, free, flow=None):
        return self.game.has_room(classes, totals, free, flow)

    def gains(self, reply, item_classes=None, runes=None, flow=None, label="奖励"):
        rows = reply.get("give")
        if not isinstance(rows, list) or not rows:
            raise TeamAbort(label + "没有可核对的发放列表")
        result = Counter()
        for row in rows:
            if (not isinstance(row, dict) or row.get("type") != "item"
                    or row.get("subType") not in item_classes
                    or type(row.get("count")) is not int or row["count"] <= 0):
                raise TeamAbort(label + "出现未核对的类型或数量")
            result[row["subType"]] += row["count"]
        return result, Counter()

    def wallet(self, flow):
        return self.game.wallet()

    def same_wallet(self, flow, baseline, stage):
        if self.wallet(flow) != baseline:
            flow.deny(stage + "后钱包发生变化")

    def no_consume(self, flow, reply, stage):
        consumed = reply.get("consume")
        if consumed is None:
            return
        if not isinstance(consumed, list) or any(
                not isinstance(row, dict) or type(row.get("count", 0)) is not int
                or row.get("count", 0) != 0 for row in consumed):
            flow.deny(stage + "回包消耗异常")


def members(count=2):
    return [{"uid": f"fixture-uid-{i}", "title": f"title-{i}", "pid": f"{i + 1:016x}", "remain": 3 + i,
             "passNum": 1, "bag": {"101": 2, "102": 0}} for i in range(count)]


def run_case(game=None, resolve_effect=None, **overrides):
    game = game or FakeGame(members())
    rt = FakeRuntime(game)
    request = {"schema": 1, "app_dir": "unused", "mid": MID, "rounds": 1,
               "profiles": [{"profile_id": m["pid"]} for m in game.members]}
    request.update(overrides)
    effect = ({"side_effect": resolve_effect} if resolve_effect is not None
              else {"return_value": copy.deepcopy(game.members)})
    with patch("lanyue.manhuang_team_runner.resolve_profiles", **effect):
        terminal = execute(request, rt=rt, emit=lambda event: None)
    return terminal, game, rt


class RunnerTests(unittest.TestCase):
    def test_numeric_wire_forms_and_paired_stage_id_are_verified(self):
        game = FakeGame(members())
        game.wire_copy_type = str(MID)
        game.wire_port = "12345"
        game.wire_instance = 98765
        terminal, game, rt = run_case(game=game, mid=MID, rounds=1)
        self.assertEqual(terminal["status"], "done")
        self.assertEqual(terminal["receipt"]["completed"], 1)
        self.assertEqual(game.team_connections, 2)
        self.assertEqual(game.team_ports, [12345, 12345])
        self.assertEqual([m["remain"] for m in game.members], [2, 3])

    def test_success_requires_both_members_receipts_each_round(self):
        terminal, game, rt = run_case(rounds=2)
        self.assertEqual(terminal, {"type": "result", "status": "done",
                                    "receipt": {"mid": MID, "members": 2, "requested": 2,
                                                "planned": 2, "completed": 2, "reward_pieces": 24}})
        self.assertEqual([m["remain"] for m in game.members], [1, 2])
        self.assertEqual([m["bag"] for m in game.members], [{"101": 10, "102": 4}, {"101": 10, "102": 4}])
        self.assertEqual(game.rooms, 2)
        self.assertNotEqual(game.current_room["roomId"], "fixture-room-1")
        self.assertEqual(rt.sleeps.count(1.2), 1)
        self.assertEqual(sum(u == "team:copy.copyHandler.battleExit" for _uid, u, _d in game.calls), 4)
        self.assertEqual(sum(u == REWARD for _uid, u, _d in game.calls), 8)
        self.assertFalse(any(f.halted for f in game.flows))

    def test_planned_rounds_are_capped_by_weakest_member(self):
        game = FakeGame(members())
        game.members[1]["remain"] = 1
        terminal, game, rt = run_case(game, rounds=5)
        self.assertEqual(terminal["status"], "done")
        self.assertEqual((terminal["receipt"]["requested"], terminal["receipt"]["planned"],
                          terminal["receipt"]["completed"]), (5, 1, 1))
        self.assertEqual(game.rooms, 1)
        self.assertEqual([m["remain"] for m in game.members], [2, 0])

    def test_preflight_failures_never_open_a_room_or_grant_a_reward(self):
        cases = ("pass", "remain", "full", "mid", "rounds", "duplicate", "zero")
        for case in cases:
            with self.subTest(case=case):
                game = FakeGame(members())
                over = {}
                if case == "pass":
                    game.members[1]["passNum"] = 0
                elif case == "remain":
                    game.members[0]["remain"] = 0
                elif case == "full":
                    game.members[1]["bag"] = {"101": 0, "102": 0}
                    # Occupy both reward classes with unrelated full stacks.
                    game.inventory = lambda info, flow=None: (
                        Counter({"201": 100, "202": 100}), {0: 0, 1: 0})
                    game.has_room = lambda classes, totals, free, flow=None: False
                elif case == "mid":
                    over["mid"] = 1400199
                elif case == "rounds":
                    over["rounds"] = 0
                elif case == "duplicate":
                    over["profiles"] = [{"profile_id": game.members[0]["pid"]}] * 2
                elif case == "zero":
                    over["mid"] = True
                terminal, game, rt = run_case(
                    game, resolve_effect=TeamAbort("fixture duplicate") if case == "duplicate" else None, **over)
                self.assertEqual((terminal["type"], terminal["status"]), ("error", "failed"))
                self.assertEqual(game.rooms, 0)
                self.assertFalse(any(u in (DROP, REWARD, CREATE_ROOM) for _uid, u, _d in game.calls))
                self.assertEqual(rt.sleeps, [])

    def test_transport_failure_after_boundary_is_unknown_and_never_retried(self):
        game = FakeGame(members())
        game.fail_route = REWARD
        game.fail_at = 2
        terminal, game, rt = run_case(game, rounds=3)
        self.assertEqual((terminal["type"], terminal["status"]), ("error", "unknown"))
        self.assertIn("提交边界", terminal["message"])
        self.assertEqual(game.rooms, 1)
        self.assertEqual(sum(u == REWARD for _uid, u, _d in game.calls), 2)
        self.assertEqual([m["remain"] for m in game.members], [2, 3])

    def test_inconsistent_reward_reply_is_unknown_and_stops_later_members(self):
        game = FakeGame(members())
        game.reward_replies[game.members[0]["uid"]] = [
            {"type": "item", "subType": "101", "count": 3},
            {"type": "item", "subType": "102", "count": 1}]
        game.actual_replies[game.members[0]["uid"]] = [
            {"type": "item", "subType": "101", "count": 2},
            {"type": "item", "subType": "102", "count": 1}]
        terminal, game, rt = run_case(game, rounds=2)
        self.assertEqual((terminal["type"], terminal["status"]), ("error", "unknown"))
        self.assertIn("背包材料与发奖回包不一致", terminal["message"])
        self.assertEqual(game.rooms, 1)
        self.assertEqual(sum(u == REWARD for _uid, u, _d in game.calls), 4)
        self.assertEqual(game.by_uid[game.members[0]["uid"]]["remain"], 2)
        self.assertEqual(game.by_uid[game.members[1]["uid"]]["remain"], 3)

    def test_wallet_change_is_unknown_and_blocks_subsequent_rounds(self):
        game = FakeGame(members())
        game.mutate_wallet = True
        terminal, game, rt = run_case(game, rounds=2)
        self.assertEqual((terminal["type"], terminal["status"]), ("error", "unknown"))
        self.assertIn("钱包发生变化", terminal["message"])
        self.assertEqual(game.rooms, 1)
        self.assertEqual(sum(u == REWARD for _uid, u, _d in game.calls), 1)
        self.assertTrue(game.flows[0].halted)

    def test_unknown_drop_reply_is_not_interpreted_as_empty(self):
        game = FakeGame(members())
        original = game.request
        def altered(flow, route, data):
            if route == DROP:
                game.calls.append((flow.uid, route, copy.deepcopy(data)))
                return {"code": 200, "drop": []}
            return original(flow, route, data)
        game.request = altered
        terminal, game, rt = run_case(game, rounds=2)
        self.assertEqual((terminal["type"], terminal["status"]), ("error", "unknown"))
        self.assertIn("没有可核对的掉落列表", terminal["message"])
        self.assertEqual(game.rooms, 1)
        self.assertEqual(sum(u == REWARD for _uid, u, _d in game.calls), 0)


class ProfileResolutionTests(unittest.TestCase):
    def test_only_valid_local_profiles_resolve_and_credentials_stay_out_of_result(self):
        temp = tempfile.TemporaryDirectory(prefix="lanyue-team-profiles-")
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name) / "accounts"
        folder.mkdir()
        ids = []
        for index, name in enumerate(("alpha", "beta", "gamma")):
            raw = {"uid": f"uid-{index}", "username": name, "record_index": index,
                   "cookies": {"USESSIONID": "secret-a", "Uauth": "secret-b", "Pauth": "secret-c", "Xauth": "secret-d"}}
            (folder / f"{index}.json").write_text(json.dumps(raw), encoding="utf-8")
            ids.append(hashlib.sha256(str(raw["uid"]).encode()).hexdigest()[:16])
        (folder / "broken.json").write_text("{not json", encoding="utf-8")
        chosen = [{"profile_id": ids[2]}, {"profile_id": ids[0]}]
        raw = resolve_profiles(str(Path(temp.name)), chosen)
        self.assertEqual([r["username"] for r in raw], ["gamma", "alpha"])
        for invalid in ([chosen[0]], [chosen[0], chosen[0]], [chosen[0], {"profile_id": "f" * 16}],
                        [{"profile_id": ids[0], "uid": "extra"}, {"profile_id": ids[1]}]):
            with self.subTest(invalid=invalid), self.assertRaises(TeamAbort):
                resolve_profiles(str(Path(temp.name)), invalid)


class StubRunner:
    def __init__(self, mode="done"):
        self.mode, self.calls = mode, []

    def available(self, status=None):
        return True, ""

    def run(self, token, request, emit, cancel):
        self.calls.append((token, copy.deepcopy(request)))
        emit({"type": "stage", "stage": "checking"})
        if self.mode == "failed":
            return {"terminal": {"type": "error", "status": "failed", "message": "fixture preflight"}, "attempted": False}
        emit({"type": "stage", "stage": "submitting"})
        if self.mode == "unknown":
            return {"terminal": {"type": "error", "status": "unknown", "message": "fixture ambiguity"}, "attempted": True}
        if self.mode == "bad_receipt":
            return {"terminal": {"type": "result", "status": "done",
                                 "receipt": {"mid": request["mid"], "members": 9, "requested": request["rounds"],
                                             "planned": request["rounds"], "completed": request["rounds"],
                                             "reward_pieces": 12}}, "attempted": True}
        return {"terminal": {"type": "result", "status": "done",
                             "receipt": {"mid": request["mid"], "members": len(request["profiles"]),
                                         "requested": request["rounds"], "planned": request["rounds"],
                                         "completed": request["rounds"], "reward_pieces": 12}}, "attempted": True}

    def stop(self, token):
        return None


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lanyue-mh-team-service-")
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.engine = LegacyEngine(self.data)
        self.ids = ["a" * 16, "b" * 16, "c" * 16]
        self.profiles = [{"id": p, "label": f"离线测试{p[0]}", "slot": 0, "active": i == 0}
                         for i, p in enumerate(self.ids)]
        self.bench = self.make()

    def make(self, mode="done"):
        bench = Workbench(self.data, engine=self.engine)
        bench.real_only = True
        bench.manhuang_live_enabled = True
        bench.manhuang_runner = StubRunner(mode)
        bench._engine_status = lambda: {"ready": True, "real_tasks": []}
        bench.accounts.public = lambda: {"available": True, "profiles": copy.deepcopy(self.profiles), "count": 3}
        bench.accounts.active_scope = lambda: None
        return bench

    def body(self, **changes):
        value = {"mid": MID, "rounds": 2, "profiles": [{"profile_id": p} for p in self.ids[:2]],
                 "confirm": True, "acknowledge_unknown": False}
        value.update(changes)
        return value

    def wait(self, bench):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and bench._manhuang_ctx is not None:
            time.sleep(0.01)
        self.assertIsNone(bench._manhuang_ctx)
        return bench.storage.snapshot()["manhuang_executions"][0]

    def test_default_closed_exact_body_and_unknown_setting(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LANYUE_MANHUANG_TEAM_LIVE_WRITE", None)
            closed = Workbench(self.data, engine=self.engine)
        self.assertFalse(closed.manhuang_live_enabled)
        closed.real_only = True
        closed.manhuang_runner = StubRunner()
        with self.assertRaisesRegex(ValidationError, "默认关闭"):
            closed.start_manhuang_team(self.body())
        for changes in ({"force": True}, {"confirm": 1}, {"acknowledge_unknown": 1},
                        {"mid": True}, {"rounds": 6}, {"rounds": True},
                        {"profiles": [{"profile_id": self.ids[0]}] * 2},
                        {"profiles": [{"profile_id": "a" * 15}, {"profile_id": self.ids[1]}]},
                        {"profiles": [{"profile_id": "f" * 16}, {"profile_id": self.ids[1]}]}):
            with self.subTest(changes=changes), self.assertRaises((ValidationError, ConflictError)):
                self.bench.start_manhuang_team(self.body(**changes))
        for key in ("mid", "rounds", "profiles", "confirm", "acknowledge_unknown"):
            bad = self.body(); bad.pop(key)
            with self.assertRaises(ValidationError):
                self.bench.start_manhuang_team(bad)
        self.assertEqual(self.bench.manhuang_runner.calls, [])

    def test_done_receipt_persists_safe_request_and_no_credentials(self):
        boot = self.bench.start_manhuang_team(self.body())
        record = self.wait(self.bench)
        self.assertEqual(record["status"], "done")
        self.assertTrue(record["submitted"] and record["attempted"])
        self.assertIn("2 位成员完成 2 轮", record["summary"])
        self.assertEqual(len(self.bench.manhuang_runner.calls), 1)
        token, request = self.bench.manhuang_runner.calls[0]
        self.assertEqual(token, record["id"])
        self.assertEqual(set(request), {"mid", "rounds", "profiles"})
        self.assertEqual(request["profiles"], self.body()["profiles"])
        self.assertFalse(any("secret" in json.dumps(row, ensure_ascii=False).lower()
                             for row in Storage(self.data).snapshot()["manhuang_executions"]))
        self.assertTrue(boot["manhuang_team"]["enabled"])
        self.assertEqual(len(boot["manhuang_team"]["stages"]), 13)

    def test_failed_preflight_is_not_unknown_and_bad_receipt_is_never_done(self):
        self.bench.manhuang_runner = StubRunner("failed")
        self.bench.start_manhuang_team(self.body())
        record = self.wait(self.bench)
        self.assertEqual(record["status"], "failed")
        self.assertFalse(record["attempted"] or record["submitted"])
        self.assertIn("没有建房", record["summary"])
        self.bench.manhuang_runner = StubRunner("bad_receipt")
        self.bench.start_manhuang_team(self.body())
        record = self.wait(self.bench)
        self.assertEqual(record["status"], "unknown")
        self.assertIn("未取得可确认", record["summary"])
        self.assertEqual(record["facts"], [])

    def test_unknown_survives_restart_and_requires_explicit_ack(self):
        self.bench.manhuang_runner = StubRunner("unknown")
        self.bench.start_manhuang_team(self.body())
        record = self.wait(self.bench)
        self.assertEqual(record["status"], "unknown")
        self.assertEqual(Storage(self.data).snapshot()["manhuang_executions"][0]["status"], "unknown")
        restarted = self.make()
        self.assertEqual(restarted.bootstrap()["manhuang_team"]["record"]["status"], "unknown")
        with self.assertRaisesRegex(ConflictError, "上一次多人蛮荒结果仍未知"):
            restarted.start_manhuang_team(self.body())
        self.assertEqual(restarted.manhuang_runner.calls, [])
        restarted.start_manhuang_team(self.body(acknowledge_unknown=True))
        record = self.wait(restarted)
        self.assertEqual(record["status"], "done")
        self.assertTrue(record["acknowledged_unknown"])
        self.assertEqual(len(restarted.manhuang_runner.calls), 1)
        self.assertEqual([r["status"] for r in Storage(self.data).snapshot()["manhuang_executions"][:2]], ["done", "unknown"])


if __name__ == "__main__":
    unittest.main()
