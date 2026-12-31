"""v0.58 新成长登录有礼：官方日档、单档领取和物品入包的零网络合约。"""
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
from lanyue.catalog import TASKS, summarize_options
from lanyue.engine import LegacyEngine, REAL_TASK_KEYS
from my_daily_catalog import PURE_TASKS
from my_daily_policy import configure
import lanyue_landing_reward_runner as landing

KEY = "RUN_LANDING_NEW"
ROUTE = "scene.activityHandler.getLandingReward"


class FakeLandingFlow:
    def __init__(self, policy, *, day=0, last=100, login_act=1840, fault=None, effect=None,
                 consume=None, give="normal", wallet_after=None, refresh_mode=None):
        self.policy, self.fault, self.effect = policy, fault, effect or {}
        self.consume, self.give = consume, give
        self.wallet_after, self.refresh_mode = wallet_after, refresh_mode
        self.writes, self.entries, self.routes, self.halted = [], 0, [], False
        self.info = {
            "uid": 1234567, "loginAct": login_act,
            "landingReward": {"day": day, "lastGetTime": last},
            "bag": {"item": {
                "999997": {"id": "999997", "count": 2, "isConsume": 0},
                "999996": {"id": "999996", "count": 4, "isConsume": 1},
                "101001001": {"id": "101001001", "count": 5, "isConsume": 1},
            }, "rune": {"777": {"count": 1}}, "itemBagMax": 10, "consumablesBagMax": 10},
            "user": {"ticket": 88, "yuanbao": 77},
        }

    def deny(self, message):
        self.halted = True
        raise RuntimeError("[任务册] " + message)

    def enter(self, index):
        self.entries += 1
        if self.refresh_mode == "raise":
            raise OSError("offline")
        return copy.deepcopy(self.info)

    def _add(self, pid, amount, cls):
        item = self.info["bag"]["item"]
        old = item.get(pid, {"id": pid, "count": 0, "isConsume": cls})
        old["count"] += amount
        if old["count"] == 0:
            del item[pid]
        else:
            item[pid] = old

    def _land(self, params):
        if self.fault == "transport":
            raise OSError("offline")
        if self.fault == "code":
            return {"code": 500}
        if self.fault == "error":
            return {"code": 200, "error": "failed"}
        if self.fault == "malformed":
            return []
        raw = self.info["landingReward"]
        if raw is None or raw["day"] >= landing.LAST_DAY:
            return {"code": 409, "error": "not available"}
        next_day = raw["day"] + 1
        reward = self.policy["days"].get(next_day)
        if reward is None:
            return {"code": 409, "error": "unsupported day"}
        normal_give = [{"type": "item", "subType": pid, "count": amount}
                       for pid, amount, _ in reward["items"]]
        for pid, amount, cls in reward["items"]:
            self._add(pid, amount, cls)
        raw["day"] = next_day
        raw["lastGetTime"] = 200 + next_day
        e = self.effect
        if e.get("login_changed"):
            self.info["loginAct"] = 1839
        if e.get("state_same"):
            raw["day"] = next_day - 1
        if e.get("last_same"):
            raw["lastGetTime"] = 100
        if e.get("state_skip"):
            raw["day"] += 1
        if e.get("state_bool"):
            raw["day"] = True
        if e.get("last_negative"):
            raw["lastGetTime"] = -1
        if e.get("wallet"):
            self.info["user"]["ticket"] += 1
        if e.get("rune"):
            self.info["bag"]["rune"] = {}
        if e.get("lost"):
            self._add("999997", -1, 0)
        if e.get("short"):
            pid, amount, cls = reward["items"][0]
            self._add(pid, -1, cls)
        if e.get("extra"):
            self._add("999998", 1, 0)
        if e.get("wrong_class"):
            pid, _, _ = reward["items"][1]
            self.info["bag"]["item"][pid]["isConsume"] = 1
        if e.get("more_capacity"):
            self.info["bag"]["itemBagMax"] += 1
        if self.give == "normal":
            give = normal_give
        else:
            give = copy.deepcopy(self.give)
        return {"code": 200, "consume": self.consume, "give": give, "landingAct": params["loginAct"]}

    def request(self, route, params):
        self.routes.append(route)
        if route == "connector.roleHandler.getUserInfo":
            value = self.wallet_after if self.wallet_after is not None and self.writes else self.info["user"]
            return {"code": 200, "user": dict(value)}
        if route == ROUTE:
            self.writes.append(copy.deepcopy(params))
            return self._land(params)
        raise AssertionError("unexpected route: " + route)


def run_fake(flow, index=0, **kwargs):
    sleeps = []
    with patch("teacher_trial.enter", lambda caller, slot: caller.enter(slot)), redirect_stdout(io.StringIO()):
        out = landing.run_landing_reward(flow, flow.info, index, sleep=sleeps.append, **kwargs)
    return out, sleeps


class LandingCatalogPolicyTests(unittest.TestCase):
    def test_catalog_validator_and_legacy_isolation(self):
        self.assertEqual(catalog.VERSION, "1.0")
        self.assertEqual(len(REAL_TASK_KEYS), 77)
        self.assertEqual(REAL_TASK_KEYS[-13:-9], ("RUN_TIME_ENERGY", KEY, "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        t = TASKS[KEY]
        self.assertEqual(t["label"], "新成长登录有礼 · 每日免费一档领奖")
        self.assertEqual(summarize_options(t, {}), "每日仅领当前一档 · 逐项核对物品入包 · 羽毛日暂不领")
        self.assertEqual(t["rules"][0].count("1840"), 1)
        self.assertEqual(len(t["rules"]), 4)
        self.assertEqual(t["options"], [])
        self.assertFalse(t["paid"])
        self.assertTrue(any(row[0] == KEY and row[2] == "登录有礼" for row in PURE_TASKS))
        module = types.SimpleNamespace(**{k: True for k in (KEY, "RUN_LANDING_LEGACY", "RUN_NOVICE_GIFT", "RUN_WHITE_DRAGON")})
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS]
        configure(module, [KEY], rows)
        self.assertTrue(module.LANDING_REWARD_ADAPTER)
        self.assertFalse(module.RUN_LANDING_NEW)
        self.assertFalse(module.RUN_LANDING_LEGACY)
        self.assertFalse(module.RUN_WHITE_DRAGON)
        configure(module, ["RUN_STOVE"], rows)
        self.assertFalse(module.LANDING_REWARD_ADAPTER)
        engine = LegacyEngine(ROOT, app_dir=ROOT, deps_dir=ROOT / ".deps", python_exe=sys.executable)
        config = engine.validate([KEY], {})
        self.assertIsInstance(config, dict)
        self.assertEqual(config["TIME_ENERGY_ACTION"], "gift")
        self.assertEqual([k for k in REAL_TASK_KEYS if k == KEY], [KEY])

    def test_official_policy_is_strict_and_tampering_is_rejected(self):
        from lanyue_taskbook_runner import _tables
        lt, pt = _tables("LandingReward.json", "Prop.json")
        p = landing._policy_from(lt, pt)
        self.assertEqual(p["activity_id"], 1840)
        self.assertEqual(tuple(p["days"]), landing.SUPPORTED_DAYS)
        self.assertEqual(p["unsupported_days"], (2,))
        self.assertEqual(p["days"][1]["name"], "还魂丹")
        self.assertEqual(len(p["days"][1]["items"]), 4)
        self.assertEqual(p["days"][8]["name"], "莲子幻珠")
        self.assertEqual(landing._policy_default(), p)
        bad_prop = copy.deepcopy(pt); bad_prop["101018001"]["isConsume"] = 2
        with self.assertRaises(ValueError):
            landing._policy_from(lt, bad_prop)
        bad_landing = copy.deepcopy(lt)
        row104 = next(v for v in bad_landing.values() if isinstance(v, dict) and v.get("activityId") == 1840 and v.get("id") == 104)
        row104["count"] = ",".join(row104["count"].split(",")[:-1])
        with self.assertRaises(ValueError):
            landing._policy_from(bad_landing, pt)
        bad = copy.deepcopy(p); bad["days"][2] = copy.deepcopy(bad["days"][1])
        with self.assertRaises(ValueError):
            landing._checked_policy(bad)
        bad = copy.deepcopy(p); bad["days"][1]["items"] = (("101018001", 0, 0),)
        with self.assertRaises(ValueError):
            landing._checked_policy(bad)

    def test_bad_arguments_are_rejected_before_entry(self):
        flow = FakeLandingFlow(landing._policy_default())
        for slot in (-1, 8, True, "0", None):
            with self.assertRaises(ValueError):
                landing.run_landing_reward(flow, flow.info, slot, sleep=lambda _: None)
        with self.assertRaises(ValueError):
            landing.run_landing_reward(flow, [], 0, sleep=lambda _: None)
        with self.assertRaises(ValueError):
            landing.run_landing_reward(flow, flow.info, 0, policy={}, sleep=lambda _: None)
        self.assertEqual((flow.entries, flow.writes), (0, []))


class LandingBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.policy = landing._policy_default()

    def test_claim_day_one_once_with_exact_items_slots_and_wallet(self):
        flow = FakeLandingFlow(self.policy)
        out, sleeps = run_fake(flow)
        self.assertEqual(out["status"], "claimed")
        self.assertEqual((out["day"], out["claimed"]), (1, 1))
        self.assertEqual(out["gains"], {"101001001": 3, "101018001": 5, "101017001": 1, "101012001": 3})
        self.assertEqual(flow.writes, [{"loginAct": 1840}])
        self.assertEqual(sleeps, [landing.SLEEP])
        self.assertEqual(flow.entries, 2)
        self.assertEqual(flow.info["landingReward"], {"day": 1, "lastGetTime": 201})
        self.assertEqual(flow.info["user"], {"ticket": 88, "yuanbao": 77})
        self.assertEqual(flow.routes.count("connector.roleHandler.getUserInfo"), 3)
        bag = flow.info["bag"]["item"]
        self.assertEqual(bag["101001001"]["count"], 8)
        self.assertEqual(bag["101018001"]["count"], 5)
        self.assertEqual(bag["101017001"]["count"], 1)
        self.assertEqual(bag["101012001"]["count"], 3)
        totals, free, _ = landing._inventory(flow.info)
        self.assertEqual(free, {0: 8, 1: 6})
        self.assertEqual(totals, Counter({"999997": 2, "999996": 4, "101001001": 8,
                                          "101018001": 5, "101017001": 1, "101012001": 3}))
        self.assertEqual(flow.info["bag"]["rune"], {"777": {"count": 1}})

    def test_every_supported_day_advances_by_one_with_its_own_official_items(self):
        for day in landing.SUPPORTED_DAYS:
            with self.subTest(day=day):
                flow = FakeLandingFlow(self.policy, day=day - 1, last=100)
                out, _ = run_fake(flow)
                self.assertEqual((out["status"], out["day"], out["claimed"]), ("claimed", day, 1))
                self.assertEqual(out["gains"], {pid: amount for pid, amount, _ in self.policy["days"][day]["items"]})
                self.assertEqual(flow.writes, [{"loginAct": 1840}])
                self.assertEqual(flow.info["landingReward"], {"day": day, "lastGetTime": 200 + day})

    def test_feather_day_and_all_terminal_states_are_zero_write(self):
        flow = FakeLandingFlow(self.policy, day=1)
        out, sleeps = run_fake(flow)
        self.assertEqual((out["status"], out["claimed"], flow.writes, sleeps), ("unsupported_reward", 0, [], []))
        flow = FakeLandingFlow(self.policy, day=8)
        out, _ = run_fake(flow)
        self.assertEqual((out["status"], out["claimed"], flow.writes), ("already_complete", 0, []))
        for act in (1839, None, "1840", True):
            flow = FakeLandingFlow(self.policy, login_act=act)
            out, _ = run_fake(flow)
            self.assertEqual((out["status"], out["claimed"], flow.writes), ("inactive", 0, []))
        flow = FakeLandingFlow(self.policy)
        flow.info["landingReward"] = None
        out, _ = run_fake(flow)
        self.assertEqual((out["status"], out["claimed"], flow.writes), ("no_progress", 0, []))

    def test_invalid_progress_fails_before_write(self):
        for state in ({"day": -1, "lastGetTime": 100}, {"day": 9, "lastGetTime": 100},
                      {"day": True, "lastGetTime": 100}, {"day": 1, "lastGetTime": -1},
                      {"day": 1, "lastGetTime": "100"}, [], "bad"):
            flow = FakeLandingFlow(self.policy)
            flow.info["landingReward"] = state
            with self.assertRaises(RuntimeError):
                run_fake(flow)
            self.assertEqual(flow.writes, [])

    def test_room_shortage_keeps_reward_for_either_bag_without_write(self):
        for key, limit in (("consumablesBagMax", 3), ("itemBagMax", 1)):
            flow = FakeLandingFlow(self.policy)
            flow.info["bag"][key] = limit
            out, _ = run_fake(flow)
            self.assertEqual((out["status"], out["claimed"], flow.writes), ("no_room", 0, []))
        # 既有堆叠不占新格；只按新物品数检查容量，不足时也不取消耗材。
        flow = FakeLandingFlow(self.policy)
        flow.info["bag"]["consumablesBagMax"] = 5
        flow.info["bag"]["itemBagMax"] = 3
        out, _ = run_fake(flow)
        self.assertEqual((out["status"], out["claimed"]), ("claimed", 1))

    def test_existing_stack_wrong_class_fails_before_write(self):
        flow = FakeLandingFlow(self.policy)
        flow.info["bag"]["item"]["101001001"]["isConsume"] = 0
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual(flow.writes, [])

    def test_wire_failures_and_positive_or_malformed_consume_stop_without_retry(self):
        for fault in ("transport", "code", "error", "malformed"):
            flow = FakeLandingFlow(self.policy, fault=fault)
            with self.assertRaises((RuntimeError, OSError)):
                run_fake(flow)
            self.assertEqual(flow.writes, [{"loginAct": 1840}])
            self.assertEqual(flow.entries, 1)
        for consumed in ([{"count": 1}], [{"count": -1}], [{"count": True}], "bad", {}, [3]):
            flow = FakeLandingFlow(self.policy, consume=consumed)
            with self.assertRaises(RuntimeError):
                run_fake(flow)
            self.assertEqual(flow.writes, [{"loginAct": 1840}])
            self.assertEqual(flow.entries, 1)
        flow = FakeLandingFlow(self.policy, consume=[{"count": 0}])
        self.assertEqual(run_fake(flow)[0]["claimed"], 1)

    def test_give_echo_absent_or_exact_is_accepted_and_other_shapes_are_rejected(self):
        exact = [{"type": "item", "subType": pid, "count": amount} for pid, amount, _ in self.policy["days"][1]["items"]]
        for give in (None, [], exact):
            flow = FakeLandingFlow(self.policy, give=give)
            self.assertEqual(run_fake(flow)[0]["claimed"], 1)
        wrong_shapes = (
            {}, "bad", [{"type": "coin", "subType": "yuanbao", "count": 1}],
            exact[:-1], exact + [{"type": "item", "subType": "999998", "count": 1}],
            [dict(exact[0], count=2)] + exact[1:], [dict(exact[0], subType="101018001")] + exact[1:],
            [dict(exact[0], count=True)] + exact[1:], [dict(exact[0], subType=101001001)] + exact[1:],
        )
        for give in wrong_shapes:
            with self.subTest(give=give):
                flow = FakeLandingFlow(self.policy, give=give)
                with self.assertRaises(RuntimeError):
                    run_fake(flow)
                self.assertEqual(flow.writes, [{"loginAct": 1840}])

    def test_wallet_change_after_write_is_rejected_without_refresh_or_retry(self):
        flow = FakeLandingFlow(self.policy, wallet_after={"ticket": 89, "yuanbao": 77})
        with self.assertRaises(RuntimeError):
            run_fake(flow)
        self.assertEqual(flow.writes, [{"loginAct": 1840}])
        self.assertEqual(flow.entries, 1)

    def test_post_refresh_dishonest_state_and_inventory_are_rejected_without_reclaim(self):
        for effect in ({"login_changed": True}, {"state_same": True}, {"last_same": True}, {"state_skip": True},
                       {"state_bool": True}, {"last_negative": True}, {"wallet": True}, {"rune": True},
                       {"lost": True}, {"short": True}, {"extra": True}, {"wrong_class": True}, {"more_capacity": True}):
            with self.subTest(effect=effect):
                flow = FakeLandingFlow(self.policy, effect=effect)
                with self.assertRaises(RuntimeError):
                    run_fake(flow)
                self.assertEqual(flow.writes, [{"loginAct": 1840}])
                self.assertEqual(flow.entries, 1 if effect.get("wallet") else 2)

    def test_post_refresh_transport_failure_keeps_unknown_result_without_second_write(self):
        flow = FakeLandingFlow(self.policy)
        original = flow.enter
        def interrupted(index):
            if flow.writes:
                raise OSError("offline")
            return original(index)
        with patch("teacher_trial.enter", lambda caller, slot: interrupted(slot)), redirect_stdout(io.StringIO()):
            with self.assertRaises((RuntimeError, OSError)):
                landing.run_landing_reward(flow, flow.info, 0, sleep=lambda _: None)
        self.assertEqual(flow.writes, [{"loginAct": 1840}])
        self.assertEqual(flow.entries, 1)


if __name__ == "__main__":
    unittest.main()
