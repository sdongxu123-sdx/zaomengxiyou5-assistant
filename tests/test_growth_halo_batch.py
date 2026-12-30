"""v0.54 成长十绝阵：零网络战斗/领奖合约、策略接线和异常停止。"""
from collections import Counter
import copy
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from lanyue import catalog
from lanyue.catalog import TASKS, default_options, normalize_options, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import teacher_trial
import lanyue_growth_halo_runner as halo

KEY = "RUN_GROWTH_HALO"
WALLET = "connector.roleHandler.getUserInfo"
QUESTS = "scene.questHandler.getQuestList"
COMMIT = "scene.questHandler.commitQuest"
DID_ROUTE = "scene.haloHandler.getDungeonId"
CREATE = "room.waitingRoomHandler.createWaitingRoom"
PREPARE = "room.waitingRoomHandler.prepareCreateOnlineCopy"
LOADING = "room.waitingRoomHandler.loadingProgress"
REWARD = "scene.copyHandler.getHaloReward"
EXIT = "room.waitingRoomHandler.exitWaitingRoom"
LABELS = {WALLET: "wallet", QUESTS: "quests", COMMIT: "commit", DID_ROUTE: "dungeon",
          CREATE: "create", PREPARE: "prepare", LOADING: "loading", REWARD: "reward", EXIT: "exit"}
UNAVAILABLE = object()
UNSET = object()
WRITES = {"commit", "create", "prepare", "loading", "reward", "enter", "battle_exit", "exit"}


class FakeHaloTeam:
    def __init__(self, flow):
        self.flow = flow

    def connect(self, ip, port, user=None, handshake_cb=None):
        f = self.flow
        f.team_connect_calls.append((ip, port, copy.deepcopy(user)))
        mode = f.team_modes.get("connect")
        if mode == "raise":
            raise OSError("fixture team connect")
        if mode != "missing" and handshake_cb:
            handshake_cb({"fixture": True})

    def request(self, route, params, callback):
        f = self.flow
        short = "enter" if route.endswith(".enter") else "battle_exit" if route.endswith(".battleExit") else route
        f.calls.append(short)
        f.counts[short] += 1
        f.team_requests.append((short, copy.deepcopy(params)))
        mode = f.team_modes.get(short)
        if mode == "raise":
            raise OSError("fixture team request")
        if mode == "code":
            callback({"code": 500})
            return
        if mode == "error":
            callback({"code": 200, "error": "fixture team error"})
            return
        if short == "battle_exit" and f.team_modes.get("result") != "missing":
            f.fire("onHaloResult", f.make_result())
        callback({"code": 200})

    def disconnect(self):
        self.flow.disconnects += 1


class FakeHaloFlow:
    """仅内存中的服务器状态机；真实网络、回包差异和奖励到账均由刷新核对。"""
    uid = "1234567"

    def __init__(self, tickets=2, exp=100, money=3300):
        self.policy = halo._policy_default()
        self.rows = {}
        for task in self.policy["tasks"]:
            self.rows[task["id"]] = {
                "id": task["id"], "taskClass": 83, "status": 3,
                "progress": {"0": task["target"]},
            }
        self.tickets, self.exp, self.money = tickets, exp, money
        self.wallet = {"ticket": 88, "yuanbao": 77}
        self.bag_items = {"999997": [2, 0], "999999": [1, 1]}
        self.maximum = {"itemBagMax": 10, "consumablesBagMax": 10}
        self.runes = {"fixture-rune": {"id": "fixture-rune", "count": 1}}
        self.info = {"uid": self.uid}
        self.halted = False
        self.calls, self.counts = [], Counter()
        self.entry_calls, self.entry_mode = 0, "normal"
        self.faults, self.give_overrides, self.after = {}, {}, {}
        self.listeners = {}
        self.did, self.room_id = 1500131, "room-fixture-1"
        self.online_override, self.result_override = None, UNSET
        self.drop, self.battle_gain = {}, 120
        self.team_modes, self.team_connect_calls, self.team_requests = {}, [], []
        self.disconnects = 0

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[我的日常] " + message + "；已停止后续请求")

    def on(self, event, callback):
        self.listeners.setdefault(event, []).append(callback)

    def fire(self, event, message):
        for callback in self.listeners.get(event, []):
            callback(message)

    def set_task(self, qid, status, value=None):
        if status is None:
            self.rows.pop(qid, None)
            return
        task = next(t for t in self.policy["tasks"] if t["id"] == qid)
        if value is None:
            value = task["target"] if status in (2, 3) else 0
        self.rows[qid] = {"id": qid, "taskClass": 83, "status": status,
                          "progress": {"0": value}}

    def enter(self, slot):
        self.entry_calls += 1
        if self.entry_mode == "raise":
            raise OSError("fixture refresh failure")
        if self.entry_mode == "empty":
            return {}
        bag = {"itemBagMax": self.maximum["itemBagMax"],
               "consumablesBagMax": self.maximum["consumablesBagMax"],
               "item": {pid: {"id": pid, "count": pair[0], "isConsume": pair[1]}
                        for pid, pair in self.bag_items.items()},
               "rune": copy.deepcopy(self.runes)}
        return {"uid": self.uid, "bag": bag,
                "growthChallenge": {"exp": self.exp},
                "halo": {"haloRewardCnt": self.tickets, "haloMoney": self.money}}

    def _reply(self, label):
        mode = self.faults.get(label)
        if mode == "transport":
            raise OSError("fixture transport " + label)
        if mode == "code":
            return {"code": 500}
        if mode == "error":
            return {"code": 200, "error": "fixture error " + label}
        if mode == "malformed":
            return []
        return None

    def _consume(self, label, reply):
        mode = self.faults.get(label)
        if mode == "consume":
            reply["consume"] = [{"id": "fixture", "count": 1}]
        elif mode == "zero":
            reply["consume"] = [{"id": "fixture", "count": 0}]
        elif mode == "badconsume":
            reply["consume"] = [{"id": "fixture", "count": True}]
        elif mode == "negconsume":
            reply["consume"] = [{"id": "fixture", "count": -1}]
        return reply

    def _after(self, label):
        for mutate in self.after.get(label, []):
            mutate(self)

    def request(self, route, params):
        label = LABELS[route]
        self.calls.append(label)
        self.counts[label] += 1
        bad = self._reply(label)
        if bad is not None:
            return bad
        if label == "wallet":
            reply = {"code": 200, "user": copy.deepcopy(self.wallet)}
        elif label == "quests":
            reply = {"code": 200, "quest": [copy.deepcopy(self.rows[qid])
                                             for qid in sorted(self.rows)]}
        elif label == "dungeon":
            reply = {"code": 200, "dungeonId": str(self.did)}
        elif label == "create":
            reply = {"code": 200, "room": {"roomId": self.room_id}}
        elif label in ("prepare", "loading"):
            reply = {"code": 200}
        elif label == "reward":
            reply = {"code": 200}
        elif label == "commit":
            qid = params["qId"]
            task = next(t for t in self.policy["tasks"] if t["id"] == qid)
            give = self.give_overrides.get(qid, UNAVAILABLE)
            if give is UNAVAILABLE:
                give = [{"type": "coin", "subType": "growthExp", "count": task["exp"]},
                        {"type": "coin", "subType": "haloMoney", "count": task["halo_money"]}]
            reply = {"code": 200, "give": copy.deepcopy(give)}
        elif label == "exit":
            reply = {"code": 200}
        else:
            raise AssertionError(route)
        reply = self._consume(label, reply)
        if label in ("commit", "reward") and self.faults.get(label) not in ("consume", "badconsume", "negconsume"):
            # 正常成功才应用内存中的服务器效果；consume 异常不会到达这里。
            if label == "commit":
                task = next(t for t in self.policy["tasks"] if t["id"] == params["qId"])
                self.rows[task["id"]]["status"] = 3
                self.rows[task["id"]]["progress"]["0"] = task["target"]
                self.exp += task["exp"]
                self.money += task["halo_money"]
            else:
                self.tickets -= 1
                self.money += self.battle_gain
                for pid, (count, kind) in self.drop.items():
                    self.bag_items.setdefault(pid, [0, kind])[0] += count
                for task in self.policy["tasks"]:
                    row = self.rows.get(task["id"])
                    if row is not None and row["status"] == 1:
                        row["progress"]["0"] += 1
                        if row["progress"]["0"] == task["target"]:
                            row["status"] = 2
            self._after(label)
        elif label == "loading" and self.faults.get(label) not in ("consume", "badconsume", "negconsume"):
            message = {"copyType": self.did, "ip": "fixture-team.invalid", "port": 30120,
                       "instId": "fixture-instance", "password": "fixture-pass", "cg": "cg1"}
            if self.online_override is not None:
                message.update(self.online_override)
            elif isinstance(self.faults.get("copy_type"), str):
                message["copyType"] = self.faults["copy_type"]
            self.fire("onCreateOnlineCopy", message)
        return reply

    def make_result(self):
        if self.result_override is not UNSET:
            return copy.deepcopy(self.result_override)
        return {"code": 200, "score": halo.TARGET_SCORE}

    def make_team(self):
        if self.faults.get("factory") == "raise":
            raise OSError("fixture factory")
        return FakeHaloTeam(self)


def run_fake(flow, rounds=0, sleeps=None, **kwargs):
    if sleeps is None:
        sleeps = []
    info = {"uid": "will-refresh"}
    with patch.object(teacher_trial, "enter", side_effect=lambda caller, slot: caller.enter(slot)), \
            redirect_stdout(io.StringIO()):
        result = halo.run_growth_halo(flow, info, 0, rounds, sleep=sleeps.append,
                                      client_factory=flow.make_team, **kwargs)
    return result, sleeps


class HaloCatalogPolicyTests(unittest.TestCase):
    def test_catalog_engine_and_required_user_choices(self):
        self.assertEqual(catalog.VERSION, "1.1")
        self.assertEqual(len(catalog.TASKS), 101)
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-16], KEY)
        self.assertEqual(REAL_TASK_KEYS[-15], "RUN_WHITE_DRAGON")
        self.assertEqual(REAL_TASK_KEYS[-14], "RUN_CELEBRATION")
        self.assertEqual(REAL_TASK_KEYS[-13], "RUN_TIME_ENERGY")
        self.assertEqual(REAL_TASK_KEYS[-12], "RUN_LANDING_NEW")
        self.assertEqual(REAL_TASK_KEYS[-11], "RUN_FAIRY_FEED")
        self.assertEqual(REAL_TASK_KEYS[-10], "RUN_PET_COLLECT")
        self.assertEqual(len(set(REAL_TASK_KEYS)), 77)
        task = TASKS[KEY]
        self.assertEqual(task["label"], "成长挑战 · 十绝阵免费补打与领奖")
        self.assertEqual(task["original_name"], task["label"])
        self.assertFalse(task["paid"])
        self.assertEqual(task["short_summary"], "全部可用奖励次数 · 只推进已接取成长任务 · 不花点券不补购")
        self.assertEqual(len(task["rules"]), 4)
        self.assertIn("831029–831034", task["rules"][0])
        self.assertIn("不接取", task["rules"][0])
        self.assertIn("异常即停且不重试", task["rules"][2])
        self.assertIn("未真写验证", task["rules"][3])
        options = task["options"]
        self.assertEqual([o["key"] for o in options], ["rounds"])
        self.assertEqual(options[0]["type"], "select")
        self.assertEqual([c["value"] for c in options[0]["choices"]], ["all", "1", "2", "3", "5"])
        self.assertEqual([c["label"] for c in options[0]["choices"]],
                         ["全部可用奖励次数", "最多1场", "最多2场", "最多3场", "最多5场"])
        self.assertEqual(default_options(KEY), {"rounds": "all"})
        self.assertEqual(summarize_options(task, {}), task["short_summary"])
        self.assertEqual(summarize_options(task, {"rounds": "2"}),
                         "最多2场 · 只推进已接取成长任务 · 不花点券不补购")
        normalized = normalize_options(KEY, {"rounds": "5"})
        self.assertEqual(normalized, {"rounds": "5"})
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        cfg = engine.validate([KEY], {KEY: {"rounds": "3"}})
        self.assertEqual(cfg["GROWTH_HALO_ROUNDS"], 3)
        self.assertEqual(engine.validate([KEY], {})["GROWTH_HALO_ROUNDS"], 0)
        for bad in ({"rounds": "0"}, {"rounds": "10"}, {"rounds": 2}, {"rounds": True}, {"rounds": None}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                engine.validate([KEY], {KEY: bad})

    def test_adapter_policy_and_pure_catalog_isolate_legacy_writes(self):
        self.assertIn(KEY, [row[0] for row in PURE_TASKS])
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        daily = types.SimpleNamespace(**{k: False for k in REAL_TASK_KEYS})
        daily.RUN_GROWTH_HALO = True
        configure(daily, [KEY], rows)
        self.assertTrue(daily.GROWTH_HALO_ADAPTER)
        self.assertFalse(daily.RUN_GROWTH_HALO)
        configure(daily, ["RUN_STOVE"], rows)
        self.assertFalse(daily.GROWTH_HALO_ADAPTER)
        self.assertFalse(daily.RUN_GROWTH_HALO)

    def test_official_policy_and_shape_guard(self):
        p = halo._policy_default()
        self.assertEqual(p["exp_max"], 630)
        self.assertEqual([t["id"] for t in p["tasks"]], list(halo.TASK_IDS))
        self.assertEqual(tuple(t["target"] for t in p["tasks"]), halo.TARGETS)
        self.assertEqual(tuple(t["exp"] for t in p["tasks"]), (5, 10, 15, 20, 20, 30))
        self.assertEqual(tuple(t["halo_money"] for t in p["tasks"]), (1000, 2000, 3500, 5500, 8000, 10000))
        self.assertIs(halo._checked_policy(p), p)
        for mutate in (lambda q: q["tasks"][0].update(target=2),
                       lambda q: q["tasks"][0].update(exp=6),
                       lambda q: q["tasks"][0].update(halo_money=1),
                       lambda q: q.update(exp_max=0), lambda q: q.update(tasks=q["tasks"][:5]),
                       lambda q: q.update(exp_max=True)):
            candidate = copy.deepcopy(p)
            mutate(candidate)
            with self.assertRaises(ValueError):
                halo._checked_policy(candidate)
        from lanyue_taskbook_runner import _tables
        task_table, reward_table, helper_table = _tables(
            "GrowthChallengeTask.json", "Reward.json", "GrowthHelper.json")
        tampered = copy.deepcopy(task_table)
        tampered["831029"]["targetNum"] = "2"
        with self.assertRaises(RuntimeError):
            halo._policy(tampered, reward_table, helper_table)
        tampered = copy.deepcopy(reward_table)
        tampered["12630"]["count"] = "6,1000"
        with self.assertRaises(RuntimeError):
            halo._policy(task_table, tampered, helper_table)


class HaloBehaviorTests(unittest.TestCase):
    def test_ready_claim_first_then_one_real_fixture_battle_and_coin_check(self):
        f = FakeHaloFlow(tickets=1, exp=600)
        f.set_task(831029, 2)
        f.set_task(831030, 1, 0)
        f.set_task(831031, 1, 1)
        f.drop = {"999998": (2, 0)}
        result, sleeps = run_fake(f)
        self.assertEqual(result, {"status": "no_reward_slots", "battles": 1,
                                  "tasks_claimed": (831029,),
                                  "gains": {"growthExp": 5, "haloMoney": 1120, "999998": 2},
                                  "exp_gained": 5, "halo_money_gained": 1120})
        self.assertEqual((f.tickets, f.exp, f.money), (0, 605, 4420))
        self.assertEqual(f.rows[831029]["status"], 3)
        self.assertEqual(f.rows[831030]["progress"]["0"], 1)
        self.assertEqual(f.rows[831031]["progress"]["0"], 2)
        self.assertEqual(f.counts["commit"], 1)
        self.assertEqual(f.counts["create"], 1)
        self.assertEqual(f.counts["reward"], 1)
        self.assertEqual(f.counts["exit"], 1)
        self.assertEqual(f.disconnects, 1)
        self.assertEqual(len(f.team_connect_calls), 1)
        self.assertEqual(f.team_connect_calls[0], ("fixture-team.invalid", 30120, {}))
        self.assertEqual(f.team_requests[0], ("enter", {
            "instId": "fixture-instance", "playerId": f.uid, "password": "fixture-pass",
            "abnormalFrameNum": 0, "cg": "cg1"}))
        self.assertEqual(f.team_requests[1][0], "battle_exit")
        self.assertEqual(sleeps, [1.2, 1.2])
        self.assertLess(f.calls.index("commit"), f.calls.index("create"))
        self.assertEqual(f.wallet, {"ticket": 88, "yuanbao": 77})

    def test_all_remaining_tickets_are_bounded_and_each_battle_refreshes(self):
        f = FakeHaloFlow(tickets=3)
        f.set_task(831031, 1, 0)
        result, sleeps = run_fake(f)
        self.assertEqual(result["status"], "no_reward_slots")
        self.assertEqual(result["battles"], 3)
        self.assertEqual(result["tasks_claimed"], ())
        self.assertEqual(result["gains"], {"haloMoney": 360})
        self.assertEqual(f.rows[831031]["progress"]["0"], 3)
        self.assertEqual((f.tickets, f.money), (0, 3660))
        self.assertEqual([f.counts[k] for k in ("create", "reward", "exit")], [3, 3, 3])
        self.assertEqual(f.counts["dungeon"], 1)
        self.assertEqual(f.disconnects, 3)
        self.assertEqual(len(f.listeners["onCreateOnlineCopy"]), 1)
        self.assertEqual(len(f.listeners["onHaloResult"]), 1)
        self.assertEqual(sleeps, [1.2, 1.2, 1.2])

    def test_budget_stops_at_two_even_when_more_tickets_or_other_requested_limit(self):
        f = FakeHaloFlow(tickets=5)
        f.set_task(831031, 1, 0)
        result, _ = run_fake(f, rounds=2)
        self.assertEqual((result["status"], result["battles"], f.tickets), ("budget_reached", 2, 3))
        self.assertEqual(result["gains"], {"haloMoney": 240})
        g = FakeHaloFlow(tickets=2)
        g.set_task(831030, 1, 0)
        result, _ = run_fake(g, rounds=5)
        self.assertEqual((result["status"], result["battles"], g.tickets), ("no_reward_slots", 2, 0))
        self.assertEqual(g.exp, 100)
        self.assertEqual(result["tasks_claimed"], ())
        self.assertEqual(result["gains"], {"haloMoney": 240})
        self.assertEqual(g.rows[831030]["progress"]["0"], 2)

    def test_progress_completion_claims_once_after_battle(self):
        f = FakeHaloFlow(tickets=1)
        f.set_task(831029, 1, 0)
        f.result_override = {"code": 200, "score": "3000"}
        result, sleeps = run_fake(f)
        self.assertEqual(result["status"], "all_eligible_claimed")
        self.assertEqual(result["tasks_claimed"], (831029,))
        self.assertEqual(result["battles"], 1)
        self.assertEqual((f.exp, f.money, f.tickets), (105, 4420, 0))
        self.assertEqual(result["gains"], {"haloMoney": 1120, "growthExp": 5})
        self.assertEqual(f.counts["commit"], 1)
        self.assertEqual(sleeps, [1.2, 1.2])

    def test_no_candidate_no_tickets_and_unaccepted_statuses_never_write(self):
        for rows, tickets, exp, status in (
                ([(831029, 3), (831030, 3)], 2, 100, "all_eligible_claimed"),
                ([], 2, 100, "no_accepted_tasks"),
                ([(831029, 0, 0), (831030, 0, 0)], 2, 100, "no_accepted_tasks"),
                ([(831029, 1, 0)], 0, 100, "no_reward_slots"),
                ([(831029, None), (831030, 1, 2)], 0, 100, "no_reward_slots")):
            with self.subTest(rows=rows, tickets=tickets):
                f = FakeHaloFlow(tickets=tickets, exp=exp)
                f.rows.clear()
                for qid, state, *value in rows:
                    f.set_task(qid, state, value[0] if value else None)
                result, sleeps = run_fake(f)
                self.assertEqual((result["status"], result["battles"]), (status, 0))
                self.assertEqual((result["tasks_claimed"], result["gains"]), ((), {}))
                self.assertEqual(sleeps, [])
                self.assertFalse(any(f.counts[label] for label in WRITES - {"exit"}))
                self.assertFalse(f.halted)

    def test_ready_reward_cap_holds_zero_write_until_capacity_available(self):
        f = FakeHaloFlow(tickets=1, exp=630)
        f.set_task(831029, 2)
        f.set_task(831030, 1, 1)
        result, _ = run_fake(f)
        self.assertEqual(result, {"status": "exp_cap", "battles": 0, "tasks_claimed": (),
                                  "gains": {}, "exp_gained": 0, "halo_money_gained": 0})
        self.assertEqual(f.counts["commit"], 0)
        self.assertEqual(f.counts["create"], 0)
        self.assertEqual((f.exp, f.tickets, f.money), (630, 1, 3300))
        g = FakeHaloFlow(tickets=1, exp=625)
        g.set_task(831029, 2)
        result, _ = run_fake(g)
        self.assertEqual(result["tasks_claimed"], (831029,))
        self.assertEqual((g.exp, g.tickets), (630, 1))
        self.assertEqual(g.money, 4300)

    def test_invalid_arguments_and_policy_reject_before_entry(self):
        base = FakeHaloFlow()
        info = {"uid": "not-refreshed"}
        bad_calls = [(True, 0, None, None), (-1, 0, None, None), (8, 0, None, None),
                     ("0", 0, None, None), (0, 6, None, None), (0, -1, None, None),
                     (0, True, None, None), (0, "1", None, None), (0, 0, "factory", None),
                     (0, 0, None, {"online": 1}), (0, 0, None, {"online": True, "result": 1, "handshake": 1, "team": 1}),
                     (0, 0, None, {"online": -1, "result": 1, "handshake": 1, "team": 1})]
        for slot, rounds, factory, bounds in bad_calls:
            with self.subTest(slot=slot, rounds=rounds, factory=factory, bounds=bounds), self.assertRaises(ValueError):
                halo.run_growth_halo(base, info, slot, rounds, client_factory=factory, timeouts=bounds)
        for bounds in ({"online": float("nan"), "result": 1, "handshake": 1, "team": 1},
                       {"online": float("inf"), "result": 1, "handshake": 1, "team": 1}):
            with self.assertRaises(ValueError):
                halo.run_growth_halo(base, info, 0, 0, timeouts=bounds)
        with self.assertRaises(ValueError):
            halo.run_growth_halo(base, [], 0, 0)
        with self.assertRaises(ValueError):
            run_fake(base, policy={"tasks": (), "exp_max": 630})
        self.assertEqual(base.entry_calls, 0)
        self.assertEqual(sum(base.counts.values()), 0)

    def test_claim_transport_rejection_and_consume_stop_once(self):
        for mode in ("transport", "code", "error", "malformed", "consume", "badconsume", "negconsume"):
            with self.subTest(mode=mode):
                f = FakeHaloFlow(tickets=1)
                f.set_task(831029, 2)
                f.faults["commit"] = mode
                with self.assertRaises((RuntimeError, OSError)):
                    run_fake(f)
                self.assertTrue(f.halted)
                self.assertEqual(f.counts["commit"], 1)
                self.assertEqual(f.counts["create"], 0)
                self.assertEqual(f.counts["reward"], 0)
                self.assertEqual(f.rows[831029]["status"], 2)
                self.assertEqual((f.exp, f.money), (100, 3300))

    def test_zero_consume_claim_is_accepted_only_with_verified_state(self):
        f = FakeHaloFlow(tickets=1)
        f.set_task(831029, 2)
        f.faults["commit"] = "zero"
        result, _ = run_fake(f)
        self.assertEqual(result["tasks_claimed"], (831029,))
        self.assertEqual((f.exp, f.money), (105, 4300))

    def test_claim_reward_echo_must_be_absent_or_exact_official_coin_pair(self):
        good = [None]
        for give in good:
            with self.subTest(give=give):
                f = FakeHaloFlow(tickets=1)
                f.set_task(831029, 2)
                f.give_overrides[831029] = give
                result, _ = run_fake(f)
                self.assertEqual(result["tasks_claimed"], (831029,))
        bad = [[], {}, "growthExp", [{}], [{"type": "item", "subType": "999997", "count": 1}],
               [{"type": "coin", "subType": "growthExp", "count": 5}],
               [{"type": "coin", "subType": "haloMoney", "count": 1000}],
               [{"type": "coin", "subType": "growthExp", "count": 5},
                {"type": "coin", "subType": "haloMoney", "count": 999}],
               [{"type": "coin", "subType": "growthExp", "count": 6},
                {"type": "coin", "subType": "haloMoney", "count": 1000}],
               [{"type": "coin", "subType": "growthExp", "count": 5},
                {"type": "coin", "subType": "haloMoney", "count": 1000},
                {"type": "coin", "subType": "gold", "count": 1}],
               [{"type": "coin", "subType": "growthExp", "count": True},
                {"type": "coin", "subType": "haloMoney", "count": 1000}],
               [{"type": "coin", "subType": "growthExp", "count": 5},
                {"type": "coin", "subType": "haloMoney", "count": 1000},
                {"type": "coin", "subType": "growthExp", "count": 0}]]
        for give in bad:
            with self.subTest(give=give):
                f = FakeHaloFlow(tickets=1)
                f.set_task(831029, 2)
                f.give_overrides[831029] = give
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts["commit"], 1)
                self.assertEqual(f.counts["create"], 0)
                self.assertEqual(f.exp, 105)

    def test_claim_actual_refresh_effects_and_flag_are_strict(self):
        cases = {
            "still_ready": lambda f: f.rows[831029].update(status=2),
            "wrong_progress": lambda f: f.rows[831029]["progress"].update({"0": 0}),
            "other_task_changed": lambda f: f.rows[831030].update(status=1),
            "bag_removed": lambda f: f.bag_items["999997"].__setitem__(0, 1),
            "consumable_removed": lambda f: f.bag_items["999999"].__setitem__(0, 0),
            "rune_changed": lambda f: f.runes["fixture-rune"].update(count=2),
            "exp_short": lambda f: setattr(f, "exp", f.exp - 1),
            "exp_extra": lambda f: setattr(f, "exp", f.exp + 1),
            "money_short": lambda f: setattr(f, "money", f.money - 1),
            "money_extra": lambda f: setattr(f, "money", f.money + 1),
            "tickets_changed": lambda f: setattr(f, "tickets", f.tickets + 1),
            "wallet_changed": lambda f: f.wallet.update(ticket=87),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                f = FakeHaloFlow(tickets=1)
                f.set_task(831029, 2)
                f.after["commit"] = [mutate]
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertTrue(f.halted)
                self.assertEqual(f.counts["commit"], 1)
                self.assertEqual(f.counts["create"], 0)

    def test_claim_refresh_failure_stops_without_second_commit(self):
        for mode in ("raise", "empty"):
            with self.subTest(mode=mode):
                f = FakeHaloFlow(tickets=1)
                f.set_task(831029, 2)
                def break_refresh(flow):
                    flow.entry_mode = mode
                # 第一次刷新正常建带；领奖提交后的刷新故障。
                f.after["commit"] = [break_refresh]
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts["commit"], 1)
                self.assertEqual(f.counts["create"], 0)
                self.assertTrue(f.halted)

    def test_every_battle_wire_read_and_write_rejection_stops_without_retry(self):
        for label in ("dungeon", "create", "prepare", "loading", "reward"):
            for mode in ("transport", "code", "error", "malformed"):
                with self.subTest(label=label, mode=mode):
                    f = FakeHaloFlow(tickets=2)
                    f.set_task(831030, 1, 0)
                    f.faults[label] = mode
                    with self.assertRaises((RuntimeError, OSError)):
                        run_fake(f)
                    self.assertTrue(f.halted)
                    self.assertEqual(f.counts[label], 1)
                    self.assertEqual(f.counts["commit"], 0)
                    self.assertEqual(f.counts["reward"], 1 if label == "reward" else 0)
                    self.assertLessEqual(f.counts["create"], 1)
                    self.assertEqual(f.counts["exit"], 0)
                    self.assertEqual(f.rows[831030]["progress"]["0"], 0)

    def test_battle_dungeon_and_room_guard_invalid_identity_and_missing_room(self):
        for raw in (None, 0, -1, True, "abc", 1.5):
            with self.subTest(raw=raw):
                class BadDID(FakeHaloFlow):
                    def request(self, route, params):
                        if route == DID_ROUTE:
                            self.calls.append("dungeon")
                            self.counts["dungeon"] += 1
                            return {"code": 200, "dungeonId": raw}
                        return super().request(route, params)
                f = BadDID()
                f.set_task(831030, 1, 0)
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts["dungeon"], 1)
                self.assertEqual(f.counts["create"], 0)
        for room in (None, "", {}, True, 0):
            with self.subTest(room=room):
                f = FakeHaloFlow()
                f.set_task(831030, 1, 0)
                f.room_id = room
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts["create"], 1)
                self.assertEqual(f.counts["prepare"], 0)
                self.assertEqual(f.counts["exit"], 0)

    def test_positive_consume_on_room_or_reward_stops_before_progress(self):
        for label in ("create", "prepare", "loading", "reward"):
            with self.subTest(label=label):
                f = FakeHaloFlow(tickets=2)
                f.set_task(831030, 1, 0)
                f.faults[label] = "consume"
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts[label], 1)
                self.assertEqual(f.counts["reward"], 1 if label == "reward" else 0)
                self.assertEqual(f.tickets, 2)
                self.assertEqual(f.rows[831030]["progress"]["0"], 0)
                self.assertEqual(f.counts["commit"], 0)

    def test_online_instance_fields_and_listener_filter_are_strict(self):
        bad = [{"copyType": "bogus"}, {"ip": ""}, {"ip": 123}, {"port": 0}, {"port": 65536},
               {"port": True}, {"port": "abc"}, {"port": 3.5}, {"instId": ""}, {"instId": {}},
               {"instId": True}, {"password": 5}, {"cg": []}]
        for override in bad:
            with self.subTest(override=override):
                f = FakeHaloFlow()
                f.set_task(831030, 1, 0)
                f.online_override = override
                with self.assertRaises(RuntimeError):
                    run_fake(f, timeouts={"online": 0, "result": 0, "handshake": 0, "team": 0})
                self.assertEqual(f.counts["reward"], 0)
                self.assertEqual(f.team_connect_calls, [])
        f = FakeHaloFlow()
        f.set_task(831030, 1, 0)
        f.online_override = {"copyType": str(f.did), "port": "30120"}
        result, _ = run_fake(f, rounds=1, timeouts={"online": 0, "result": 0, "handshake": 0, "team": 0})
        self.assertEqual(result["battles"], 1)
        self.assertEqual(f.team_connect_calls[0][1], 30120)

    def test_battle_client_factory_connect_handshake_and_request_faults(self):
        cases = [("factory", "raise", 0), ("connect", "raise", 0), ("connect", "missing", 0),
                 ("enter", "raise", 1), ("enter", "code", 1), ("enter", "error", 1),
                 ("battle_exit", "raise", 1), ("battle_exit", "code", 1), ("battle_exit", "error", 1)]
        for where, mode, expected_enter in cases:
            with self.subTest(where=where, mode=mode):
                f = FakeHaloFlow()
                f.set_task(831030, 1, 0)
                if where == "factory":
                    f.faults["factory"] = mode
                else:
                    f.team_modes[where] = mode
                with self.assertRaises(RuntimeError):
                    run_fake(f, timeouts={"online": 0, "result": 0, "handshake": 0, "team": 0})
                self.assertTrue(f.halted)
                self.assertEqual(f.counts["enter"], expected_enter)
                self.assertEqual(f.counts["reward"], 0)
                self.assertEqual(f.rows[831030]["progress"]["0"], 0)
                self.assertLessEqual(f.counts["create"], 1)
                if where != "factory":
                    self.assertEqual(f.disconnects, 1)
        f = FakeHaloFlow()
        f.set_task(831030, 1, 0)
        f.team_modes["enter"] = "raise"
        run_fails = f.faults
        self.assertEqual(run_fails, {})

    def test_battle_result_timeout_rejection_and_unconfirmed_score_never_claim_reward(self):
        cases = [("missing", None), ("normal", {"code": 500, "score": 3000}),
                 ("normal", {"code": 200, "error": "fixture", "score": 3000}),
                 ("normal", {"code": 200, "score": 2999}), ("normal", {"code": 200}),
                 ("normal", {"code": 200, "score": True}), ("normal", {"code": 200, "score": "abc"}),
                 ("normal", {"code": 200, "score": 3000.0}), ("normal", []), ("normal", None)]
        for mode, result in cases:
            with self.subTest(mode=mode, result=result):
                f = FakeHaloFlow()
                f.set_task(831030, 1, 0)
                f.team_modes["result"] = mode
                f.result_override = result
                with self.assertRaises(RuntimeError):
                    run_fake(f, timeouts={"online": 0, "result": 0, "handshake": 0, "team": 0})
                self.assertEqual(f.counts["battle_exit"], 1)
                self.assertEqual(f.counts["reward"], 0)
                self.assertEqual((f.tickets, f.money), (2, 3300))
                self.assertEqual(f.rows[831030]["progress"]["0"], 0)
                self.assertEqual(f.disconnects, 1)

    def test_reward_reply_wallet_or_cleanup_problems_are_strict_but_cleanup_is_best_effort(self):
        for label, mode in (("reward", "consume"), ("create", "negconsume"),
                            ("reward", "badconsume")):
            with self.subTest(label=label, mode=mode):
                f = FakeHaloFlow()
                f.set_task(831030, 1, 0)
                f.faults[label] = mode
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertEqual(f.counts["reward"], 1 if label == "reward" else 0)
                self.assertEqual(f.counts["commit"], 0)
                self.assertEqual(f.counts["exit"], 0)
        f = FakeHaloFlow()
        f.set_task(831030, 1, 0)
        f.faults["exit"] = "transport"
        # 退出是清理，不是奖励成功的依据。默认退出回复异常被 finally 忽略。
        result, _ = run_fake(f, rounds=1)
        self.assertEqual(result["battles"], 1)
        self.assertEqual(f.counts["exit"], 1)
        self.assertEqual(f.disconnects, 1)
        self.assertFalse(f.halted)

    def test_battle_post_refresh_requires_real_balance_and_exact_progress_deltas(self):
        def set_value(value):
            return lambda f: f.rows[831031]["progress"].__setitem__("0", value)
        cases = {
            "tickets_not_consumed": lambda f: setattr(f, "tickets", f.tickets + 1),
            "tickets_double_consumed": lambda f: setattr(f, "tickets", f.tickets - 1),
            "experience_changed": lambda f: setattr(f, "exp", f.exp + 1),
            "rune_changed": lambda f: f.runes["fixture-rune"].update(count=2),
            "halo_coin_decreased": lambda f: setattr(f, "money", f.money - 1201),
            "existing_item_decreased": lambda f: f.bag_items["999997"].__setitem__(0, 1),
            "existing_consumable_decreased": lambda f: f.bag_items["999999"].__setitem__(0, 0),
            "wallet_changed": lambda f: f.wallet.update(ticket=87),
            "progress_not_advanced": lambda f: f.rows[831031]["progress"].__setitem__("0", 0),
            "progress_double_advanced": set_value(2),
            "wrong_ready_status": lambda f: f.rows[831031].update(status=2),
            "wrong_active_status": lambda f: f.rows[831031].update(status=3),
            "claimed_task_changed": lambda f: f.rows[831029]["progress"].__setitem__("0", 0),
            "missing_claimed_task": lambda f: f.rows.pop(831032),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                f = FakeHaloFlow(tickets=2)
                # 只保留 831031 进行中，其余均已是已领状态。
                f.set_task(831031, 1, 0)
                f.after["reward"] = [mutate]
                with self.assertRaises(RuntimeError):
                    run_fake(f)
                self.assertTrue(f.halted)
                self.assertEqual(f.counts["create"], 1)
                self.assertEqual(f.counts["reward"], 1)
                self.assertEqual(f.counts["commit"], 0)
                # 进入终止态后不再发清理请求；在 _battle_once 返回前已尽力退出的则为一次。
                self.assertIn(f.counts["exit"], (0, 1))
                self.assertEqual(f.disconnects, 1)

    def test_extra_battle_coin_is_reported_as_actual_delta_not_fixed_constant(self):
        f = FakeHaloFlow(tickets=1)
        f.set_task(831031, 1, 0)
        f.battle_gain = 777
        result, _ = run_fake(f, rounds=1)
        self.assertEqual(result["status"], "no_reward_slots")
        self.assertEqual(result["battles"], 1)
        self.assertEqual(result["gains"], {"haloMoney": 777})
        self.assertEqual(result["halo_money_gained"], 777)
        self.assertEqual((f.money, f.tickets), (4077, 0))


if __name__ == "__main__":
    unittest.main()
