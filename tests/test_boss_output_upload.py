"""世界/联盟 BOSS 的自定义期望输出确实进入 attack 请求并被回执确认。

全部是离线协议测试：假 flow 返回成功/拒绝，并模拟服务器推送。不登录、
不读取账号、不联系服务器；这里不声称正式服的伤害、排名或奖励已入库。
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import union_boss  # noqa: E402
import world_boss  # noqa: E402
import world_boss_model  # noqa: E402


class _Game:
    def __init__(self):
        self._running = True
        self.kick = None

    def set_kicked_callback(self, callback):
        self.kick = callback


class _Flow:
    """Captures wire parameters and can push the server's own result event."""
    def __init__(self, kind, *, attack_code=200, accept=True):
        self.kind = kind
        self.attack_code = attack_code
        self.accept = accept
        self.game = _Game()
        self.handlers = {}
        self.sent = []
        self.cumulative = 0
        self.exit_calls = 0
        self.disconnected = 0
        self._entry_count = 0

    def on(self, name, callback):
        self.handlers.setdefault(name, []).append(callback)

    def emit(self, name, data):
        for callback in self.handlers.get(name, ()):
            callback(data)

    def request(self, route, params):
        if route == "scene.worldBossHandler.getWorldBossRoomList":
            return {"code": 200, "rooms": [{
                "roomId": 11, "userCnt": 3,
                "boss": {"hp": 100000, "hpMax": 1000000},
            }]}
        if route == "scene.worldBossHandler.joinWorldBossCopy":
            return {"code": 200, "roomId": params["roomId"]}
        if route == "scene.worldBossHandler.attack":
            self.sent.append(("世界", dict(params)))
            if str(self.attack_code) == "200":
                self.cumulative += params["hurt"]
                self.emit("onWorldBossSelfHit", {"hit": self.cumulative})
                if self.accept:
                    self.emit("onFinishWorldBossCopy", {"success": 1})
            return {"code": self.attack_code}
        if route == "scene.worldBossHandler.exitWorldBossCopy":
            self.exit_calls += 1
            return {"code": 200}
        if route == "league.leagueHandler.challengeBoss":
            return {"code": 200, "dungeonId": 800101,
                    "Boss": {"hpMax": 152000000}}
        if route == "scene.leagueHandler.attackBossCopy":
            self.sent.append(("联盟", dict(params)))
            if str(self.attack_code) == "200":
                self.cumulative += params["hurt"]
                self.emit("onBossCopySelfHit", {"hit": self.cumulative})
                if self.accept:
                    self.emit("onFinishLeagueBossCopy", {"success": 1})
            return {"code": self.attack_code}
        if route == "scene.leagueHandler.exitLeagueCopy":
            self.exit_calls += 1
            return {"code": 200}
        raise AssertionError("unexpected request: %s" % route)

    def entry(self, flow=None):
        self._entry_count += 1
        if self.kind == "世界":
            return {"uid": "fixture", "worldBoss": {"count": 5}}
        return {"uid": "fixture", "league": {"leagueId": "fixture-league", "leagueName": "测试联盟"},
                "dungeon": self.available, "p1": {"level": 1}}

    def disconnect(self):
        self.disconnected += 1


class BossOutputUploadTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def _world(self, dps, *, attack_code=200, accept=True):
        flow = _Flow("世界", attack_code=attack_code, accept=accept)
        with patch.object(world_boss, "_connect", return_value=flow), \
             patch.object(world_boss, "_entry", side_effect=flow.entry), \
             patch.object(world_boss.random, "uniform", side_effect=lambda a, b: b):
            ok = world_boss.run(boss_id=960101, expected_dps=dps,
                                real_damage=False, max_seconds=10)
        return ok, flow

    def _union(self, dps, *, attack_code=200, accept=True):
        flow = _Flow("联盟", attack_code=attack_code, accept=accept)
        hp_max = union_boss.LEVELS[1]["hpMax"]
        flow.available = {"800101": {"passNum": 1}}
        def entry_wrapper(_):
            return {"uid": "fixture", "league": {"leagueId": "fixture-league", "leagueName": "测试联盟"},
                    "info": {"p1": {"level": 1}, "power": 2500000}}
        with patch.object(union_boss, "_connect", return_value=flow), \
             patch.object(union_boss.random, "uniform", side_effect=lambda a, b: b):
            ok = union_boss.run(level=0, expected_dps=dps, real_damage=False,
                                max_seconds=10, connector=lambda: flow,
                                entry=entry_wrapper)
        return ok, flow

    def test_world_custom_expected_dps_changes_uploaded_payload(self):
        ok1, f1 = self._world(12000)
        ok2, f2 = self._world(20000)
        self.assertTrue(ok1)
        self.assertTrue(ok2)
        self.assertEqual([p for _, p in f1.sent],
                         [{"roomId": 11, "hurt": 21000, "bossId": 960101}])
        self.assertEqual([p for _, p in f2.sent],
                         [{"roomId": 11, "hurt": 35000, "bossId": 960101}])
        self.assertIsInstance(f1.sent[0][1]["hurt"], int)
        self.assertEqual(f1.cumulative, 21000)
        self.assertEqual(f1.exit_calls, 1)

    def test_union_custom_expected_dps_changes_uploaded_payload(self):
        ok1, f1 = self._union(12000)
        ok2, f2 = self._union(20000)
        self.assertTrue(ok1)
        self.assertTrue(ok2)
        self.assertEqual([p for _, p in f1.sent], [{"hurt": 21000.0}])
        self.assertEqual([p for _, p in f2.sent], [{"hurt": 35000.0}])
        self.assertEqual(f1.cumulative, 21000.0)
        self.assertEqual(f1.exit_calls, 1)

    def test_world_rejected_attack_stops_without_retry_or_success_claim(self):
        ok, flow = self._world(12000, attack_code=400,
                               accept=False)
        self.assertFalse(ok)
        self.assertEqual(len(flow.sent), 1)
        self.assertEqual(flow.exit_calls, 0)
        self.assertEqual(flow.disconnected, 1)

    def test_union_rejected_attack_stops_without_retry_or_success_claim(self):
        ok, flow = self._union(12000, attack_code=400, accept=False)
        self.assertFalse(ok)
        self.assertEqual(len(flow.sent), 1)
        # 被拒后不再攻击；联盟 finally 清理时仍可请求一次退出已有房间。
        self.assertEqual(flow.exit_calls, 1)
        self.assertEqual(flow.cumulative, 0.0)
        self.assertEqual(flow.disconnected, 1)

    def test_acknowledged_request_without_server_settlement_is_not_success(self):
        ok, flow = self._world(12000, accept=False)
        self.assertFalse(ok)
        # 回执只确认收到请求；未收到结算前其余时间继续按设置上报，不提前宣称完成。
        self.assertEqual(len(flow.sent), 10)
        self.assertEqual(flow.cumulative, 210000)
        self.assertEqual(flow.exit_calls, 0)

    def test_world_fixed_damage_is_exact_and_overrides_model_and_random(self):
        flow = _Flow("世界")
        with patch.object(world_boss, "_connect", return_value=flow), \
             patch.object(world_boss, "_entry", side_effect=flow.entry), \
             patch.object(world_boss, "WorldBossModel", side_effect=AssertionError("固定模式不应构造模型")), \
             patch.object(world_boss.random, "uniform", side_effect=AssertionError("固定模式不应随机采样")):
            ok = world_boss.run(boss_id=960101, expected_dps=12000, real_damage=True,
                                max_seconds=2, fixed_damage=123456789)
        self.assertTrue(ok)
        self.assertEqual(flow.sent, [("世界", {"roomId": 11, "hurt": 123456789, "bossId": 960101})])
        self.assertEqual(flow.cumulative, 123456789)
        self.assertEqual(flow.exit_calls, 1)

    def test_union_fixed_damage_is_same_integer_for_every_packet(self):
        flow = _Flow("联盟", accept=False)
        flow.available = {"800101": {"passNum": 1}}
        def entry_wrapper(_):
            return {"uid": "fixture", "league": {"leagueId": "fixture-league", "leagueName": "测试联盟"},
                    "info": {"p1": {"level": 1}, "power": 2500000}}
        with patch.object(union_boss, "_connect", return_value=flow), \
             patch.object(world_boss_model, "WorldBossModel") as model_cls, \
             patch.object(union_boss, "sample_expected_hurt", side_effect=AssertionError("固定模式不应随机采样")):
            ok = union_boss.run(level=0, expected_dps=12000, real_damage=True,
                                max_seconds=2, connector=lambda: flow, entry=entry_wrapper,
                                fixed_damage=87654321)
            model_cls.assert_not_called()
        self.assertFalse(ok)  # 两包已获接受，但未收到结算，不能宣称完成。
        self.assertGreaterEqual(len(flow.sent), 2)
        self.assertTrue(all(p == {"hurt": 87654321} for _, p in flow.sent))
        self.assertTrue(all(isinstance(p["hurt"], int) for _, p in flow.sent))
        self.assertEqual(flow.cumulative, 87654321 * len(flow.sent))

    def test_invalid_fixed_damage_is_rejected_before_connecting(self):
        for bad in (0, -1, True, 1.5, float("inf"), float("nan")):
            with self.subTest(bad=bad):
                with patch.object(world_boss, "_connect", side_effect=AssertionError("验证失败前不可连接")):
                    with self.assertRaises(ValueError):
                        world_boss.run(fixed_damage=bad)
                with patch.object(union_boss, "_connect", side_effect=AssertionError("验证失败前不可连接")):
                    with self.assertRaises(ValueError):
                        union_boss.run(level=0, fixed_damage=bad)
        with self.assertRaises(ValueError):
            union_boss.run(level=0, fixed_damage=100, finish_at_end=True)


if __name__ == "__main__":
    unittest.main()
