"""Isolated checks for newly enabled real dungeon workers and their guards."""
from __future__ import annotations

from collections import defaultdict
import copy
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue.catalog import TASKS, default_options
from lanyue.engine import REAL_TASK_KEYS


def _load(name):
    spec = importlib.util.spec_from_file_location("test_lanyue_exec_" + name, CORE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DungeonCatalogTests(unittest.TestCase):
    def test_four_workers_are_real_options_free_and_last_claim_remains(self):
        new = ("RUN_WANXIANG", "RUN_TEN", "RUN_NINE_TOWER", "RUN_STAR_MAZE")
        # 万象/十殿/九宫新增「本次执行次数」times（默认全部可用）；星斗幻境新增探索/仅补领 mode。
        expected_defaults = {
            "RUN_WANXIANG": {"times": "all"},
            "RUN_TEN": {"stage": "auto", "mode": "manual", "times": "all"},
            "RUN_NINE_TOWER": {"stage": "auto", "mode": "manual", "times": "all"},
            "RUN_STAR_MAZE": {"mode": "explore", "layer_limit": 180, "layer_buffer": 2, "step_seconds": 1},
        }
        expected_option_keys = {
            "RUN_WANXIANG": ["times"],
            "RUN_TEN": ["stage", "mode", "times"],
            "RUN_NINE_TOWER": ["stage", "mode", "times"],
            "RUN_STAR_MAZE": ["mode", "layer_limit", "layer_buffer", "step_seconds"],
        }
        self.assertEqual(REAL_TASK_KEYS[-43:-9], (*new, "RUN_NIGHTMARE_SKY", "RUN_HALO_SOLO",
                                                  "RUN_PET_PVE_FIRST", "RUN_PET_PVE_DAILY",
                                                  "RUN_ELITE_FREE", "RUN_ADVANCED_ELITE", "RUN_NIGHTMARE_FREE", "RUN_ELITE_STONE", "RUN_ACT_GM", "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG",
                                                  "RUN_RELIC_TREASURE", "RUN_CLOUD_LADDER", "RUN_ANCIENT_FORMULA", "RUN_BEAST_INVASION", "RUN_PET_TOWER", "RUN_LIVENESS", "RUN_ARENA", "RUN_PET_ARENA", "RUN_ACCEPT_DAILY_TASKS", "RUN_GROWTH_DAN", "RUN_GROWTH_HALO", "RUN_WHITE_DRAGON", "RUN_CELEBRATION", "RUN_TIME_ENERGY", "RUN_LANDING_NEW", "RUN_FAIRY_FEED", "RUN_PET_COLLECT"))
        for key in new:
            with self.subTest(key=key):
                self.assertIn(key, TASKS)
                self.assertTrue(TASKS[key]["paid"] is False)
                self.assertEqual(default_options(key), expected_defaults[key])
                self.assertEqual([o["key"] for o in TASKS[key]["options"]], expected_option_keys[key])
        self.assertIn("不购买", " ".join(TASKS["RUN_TEN"]["rules"]))
        self.assertIn("星币", " ".join(TASKS["RUN_STAR_MAZE"]["rules"]))
        self.assertIn("点券", " ".join(TASKS["RUN_WANXIANG"]["rules"]))
        self.assertIn("免费", " ".join(TASKS["RUN_NINE_TOWER"]["rules"]))

    def test_policy_enables_only_checked_in_worker_flags(self):
        policy = _load("my_daily_policy")
        rows = [(k, k, [], False) for k in REAL_TASK_KEYS] + [("x", "RUN_PAID_ONLY", [], True)]
        for key in ("RUN_WANXIANG", "RUN_TEN", "RUN_NINE_TOWER", "RUN_STAR_MAZE"):
            with self.subTest(key=key):
                mod = types.SimpleNamespace(RUN_WANXIANG=True, RUN_TEN=True, RUN_NINE_TOWER=True,
                                            RUN_STAR_MAZE=True, RUN_FAIRY=True,
                                            ARENA_PAID_EXTRA=True, PAID_CONFIRM_BITS="111",
                                            NIGHTMARE_CARD_STRATEGY="paid")
                selected = policy.configure(mod, [key], rows)
                self.assertEqual(selected, {key})
                self.assertTrue(getattr(mod, key))
                self.assertFalse(any(getattr(mod, flag) for flag in ("RUN_FAIRY", "ARENA_PAID_EXTRA")))
                self.assertFalse(mod.PAID_CONFIRM_BITS != "000")
                self.assertEqual(mod.ARENA_PAID_EXTRA_TIMES, 0)
                self.assertNotEqual(mod.NIGHTMARE_CARD_STRATEGY, "paid")
        with self.assertRaises(ValueError):
            policy.configure(types.SimpleNamespace(), ["RUN_PAID_ONLY"], rows)


class _InnerFlow:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def request(self, route, params=None, *args, **kwargs):
        self.calls.append((route, copy.deepcopy(params)))
        reply = self.replies[route]
        return copy.deepcopy(reply.pop(0) if isinstance(reply, list) else reply)


SHOP = {
    "code": 200,
    "shop": [
        {"id": 5001, "name": "体力馒头"},
        {"id": 9999, "name": "其它商品"},
        {"id": "5003", "name": "一堆体力馒头"},
    ],
}
BREAD_OK = {"code": 200, "give": [{"subType": "starCoin", "count": -30}], "consume": [{"subType": "starCoin", "count": 30}]}


class MazePurchasePolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = _load("my_daily_policy")

    def test_star_maze_helper_can_buy_only_confirmed_bread_with_star_coin(self):
        star = _load("star_maze")
        inner = _InnerFlow({"scene.mazeHandler.getShopData": [{"code": 200, "shop": copy.deepcopy(SHOP["shop"])}],
                            "scene.mazeHandler.buy": [copy.deepcopy(BREAD_OK), dict(BREAD_OK)]})
        flow = self.policy.FreeDailyFlow(inner, {})
        bag = defaultdict(int)
        logs = []
        with patch.object(star.time, "sleep"):
            status, shop = star._shop_buy_bread(flow, bag, logs.append)
        self.assertEqual(status, "ok")
        self.assertEqual(shop["code"], 200)
        self.assertEqual([c for c in inner.calls if c[0].endswith(".buy")],
                         [("scene.mazeHandler.buy", {"index": 0}), ("scene.mazeHandler.buy", {"index": 2})])
        self.assertFalse(flow.halted)

    def test_unlisted_or_repeated_or_extra_argument_maze_buy_is_denied_without_purchase(self):
        for params in ({"index": 1}, {"index": 0, "costTicket": 1}, {"index": True}, {"index": 0, "shopId": 5001}):
            with self.subTest(params=params):
                inner = _InnerFlow({"scene.mazeHandler.getShopData": {"code": 200, "shop": copy.deepcopy(SHOP["shop"])},
                                    "scene.mazeHandler.buy": copy.deepcopy(BREAD_OK)})
                flow = self.policy.FreeDailyFlow(inner, {})
                flow.request("scene.mazeHandler.getShopData", {})
                with self.assertRaisesRegex(RuntimeError, "星币馒头|已拦截付费参数"):
                    flow.request("scene.mazeHandler.buy", params)
                self.assertTrue(flow.halted)
                self.assertEqual([c[0] for c in inner.calls], ["scene.mazeHandler.getShopData"])
        flow = self.policy.FreeDailyFlow(_InnerFlow({"scene.mazeHandler.getShopData": {"code": 200, "shop": copy.deepcopy(SHOP["shop"])},
                                                   "scene.mazeHandler.buy": [copy.deepcopy(BREAD_OK), copy.deepcopy(BREAD_OK)]}), {})
        flow.request("scene.mazeHandler.getShopData", {})
        flow.request("scene.mazeHandler.buy", {"index": 0})
        with self.assertRaisesRegex(RuntimeError, "星币馒头"):
            flow.request("scene.mazeHandler.buy", {"index": 0})
        flow = self.policy.FreeDailyFlow(_InnerFlow({"scene.mazeHandler.getShopData": {"code": 200, "shop": []},
                                                   "scene.mazeHandler.buy": copy.deepcopy(BREAD_OK)}), {})
        flow.request("scene.mazeHandler.getShopData", {})
        with self.assertRaisesRegex(RuntimeError, "星币馒头"):
            flow.request("scene.mazeHandler.buy", {"index": 0})

    def test_ticket_charge_is_stopped_and_failed_refresh_leaves_no_permission(self):
        charged = copy.deepcopy(BREAD_OK)
        charged["consume"] = [{"subType": "ticket", "count": 10}]
        flow = self.policy.FreeDailyFlow(_InnerFlow({"scene.mazeHandler.getShopData": {"code": 200, "shop": copy.deepcopy(SHOP["shop"])},
                                                   "scene.mazeHandler.buy": charged}), {})
        flow.request("scene.mazeHandler.getShopData", {})
        with self.assertRaisesRegex(RuntimeError, "非预期点券消耗"):
            flow.request("scene.mazeHandler.buy", {"index": 0})
        self.assertTrue(flow.halted)
        # Even a successful new list does not bypass a halt.
        with self.assertRaisesRegex(RuntimeError, "禁止继续"):
            flow.request("scene.mazeHandler.getShopData", {})
        flow = self.policy.FreeDailyFlow(_InnerFlow({"scene.mazeHandler.getShopData": {"code": 500, "error": "not confirmed", "shop": copy.deepcopy(SHOP["shop"])},
                                                   "scene.mazeHandler.buy": copy.deepcopy(BREAD_OK)}), {})
        flow.request("scene.mazeHandler.getShopData", {})
        with self.assertRaisesRegex(RuntimeError, "星币馒头"):
            flow.request("scene.mazeHandler.buy", {"index": 0})


if __name__ == "__main__":
    unittest.main()
