"""Offline tests of server acknowledgement and conservative stop behavior."""
import contextlib
import importlib.util
import io
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine" / "core"))


def world_module():
    spec = importlib.util.spec_from_file_location("world_boss_ack_offline", ROOT / "engine/core/world_boss.py")
    w = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"main_farm": types.SimpleNamespace(_connect=None, _entry=None), "daily_auto": types.SimpleNamespace()}):
        spec.loader.exec_module(w)
    return w


class Flow:
    def __init__(self, response, *, join_events=(), finish=False):
        self.response = response
        self.join_events = join_events
        self.finish = finish
        self.events = {}
        self.submissions = 0
        self.game = types.SimpleNamespace(_running=True, set_kicked_callback=lambda _: None)

    def on(self, event, callback):
        self.events[event] = callback

    def disconnect(self):
        pass

    def push(self, event, body):
        self.events[event]({"type": event, "message": body})

    def request(self, route, args):
        if route.endswith("getWorldBossRoomList"):
            return {"code": 200, "rooms": [{"roomId": 1, "boss": {"hp": 80, "hpMax": 100}}]}
        if route.endswith("joinWorldBossCopy"):
            for event, body in self.join_events:
                self.push(event, body)
            return {"code": 200, "roomId": 1, "endTime": (time.time() + 10) * 1000}
        if route.endswith(".attack"):
            self.submissions += 1
            if isinstance(self.response, Exception):
                raise self.response
            if self.finish:
                self.push("onWorldBossSelfHit", {"hit": "6"})
                self.push("onWorldBossHpChange", {"Boss": {"hp": "0"}})
                self.push("onFinishWorldBossCopy", {"success": True})
            return self.response
        if route.endswith("exitWorldBossCopy"):
            return {"code": 200}
        raise AssertionError(route)


class AckTests(unittest.TestCase):
    def run_offline(self, flow, real=False, **kwargs):
        w = world_module()
        model = types.SimpleNamespace(summary=lambda: "test", skill_lines=lambda: [], alive_seconds=lambda: 10,
                                      REPORT_INTERVAL=0.01, choose=lambda _: 1, cast=lambda *_: (1, 0.05))
        log = io.StringIO()
        patches = []
        w.telemetry.set_sink(patches.append)
        try:
            with patch.object(w, "_connect", return_value=flow), patch.object(w, "_entry", return_value={"uid": 1, "worldBoss": {"count": 1}}), patch.object(w, "WorldBossModel", return_value=model), patch.object(w, "sample_expected_hurt", return_value=1), patch.object(w, "sample_hurt", return_value=1), contextlib.redirect_stdout(log):
                ok = w.run(real_damage=real, expected_dps=1, **kwargs)
        finally:
            w.telemetry.set_sink(None)
        return ok, log.getvalue(), patches

    def test_uncertain_and_rejected_never_retry(self):
        for response in (TimeoutError("not confirmed"), {"code": 502}, None, {"code": 200, "error": True}):
            with self.subTest(response=response):
                f = Flow(response)
                ok, log, _ = self.run_offline(f, max_seconds=3)
                self.assertFalse(ok)
                self.assertEqual(f.submissions, 1)
                self.assertIn("停止上报且不重发", log)

    def test_failed_pending_not_flushed_again(self):
        f = Flow(TimeoutError("not confirmed"))
        ok, log, _ = self.run_offline(f, real=True, max_seconds=3)
        self.assertFalse(ok)
        self.assertEqual(f.submissions, 1)
        self.assertIn("停止上报且不重发", log)

    def test_wrapped_confirmed_result_and_damage_telemetry(self):
        f = Flow({"code": "200"}, finish=True)
        ok, log, patches = self.run_offline(f, max_seconds=3)
        self.assertTrue(ok)
        self.assertEqual(f.submissions, 1)
        self.assertIn("已计伤害 6.00", log)
        self.assertTrue(any(x.get("self_hit") == 6 for x in patches))
        self.assertTrue(any(x.get("hp") == 0 for x in patches))

    def test_wrapped_hit_triggers_existing_target_stop(self):
        f = Flow({"code": 200}, finish=True, join_events=(("onWorldBossSelfHit", {"hit": "6"}),))
        ok, log, _ = self.run_offline(f, max_seconds=3, target_percent=5, idle_mode=True)
        self.assertTrue(ok)
        self.assertIn("已达目标，进入挂机模式", log)

    def test_wrapped_zero_hp_prevents_further_submissions(self):
        f = Flow({"code": 200}, join_events=(("onWorldBossHpChange", {"Boss": {"hp": 0}}),))
        ok, _, _ = self.run_offline(f, max_seconds=0.05)
        self.assertFalse(ok)
        self.assertEqual(f.submissions, 0)

    def test_worker_explains_unconfirmed_response(self):
        from lanyue.pvp_original import _friendly
        progress, reason = _friendly("world", "[世界Boss] 伤害回包未确认，停止上报且不重发")
        self.assertIn("未自动重发", progress)
        self.assertIn("未重发", reason)
