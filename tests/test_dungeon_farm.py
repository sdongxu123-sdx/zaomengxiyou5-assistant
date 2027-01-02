"""一键副本刷图：先首通后重复、跳过首通与失败不重发（离线假传输）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests", ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import lanyue_dungeon_farm as farm  # noqa: E402
from test_dungeon_first_clear import (  # noqa: E402
    CREATE, ENTRY, FINISH, FakeFlow, base_info, make_entry,
)


def run(flow, times, *, first_clear=True, mid=30010):
    progress = []
    out = farm.run_dungeon_farm(
        flow, "elite", mid, times, first_clear=first_clear, entry=make_entry(flow),
        sleep=lambda _: None, sync_interval=0,
        progress=lambda done, total, one: progress.append((done, total)),
    )
    return out, progress


class DungeonFarmTests(unittest.TestCase):
    def test_first_clear_then_repeat_each_round_confirmed_by_readback(self):
        f = FakeFlow()
        f.queue(ENTRY, *[base_info({"1": {"passNum": 1}, "30010": {"passNum": n}})
                          for n in (0, 1, 1, 2, 2, 3)])
        f.queue(CREATE, *[{"code": 200, "rnd": n} for n in (31, 32, 33)])
        f.queue(FINISH, *[{"code": 200} for _ in range(3)])
        out, progress = run(f, 2)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("confirmed", 2, 2))
        self.assertEqual(progress, [(1, 2), (2, 2)])
        self.assertEqual(len(f.calls(CREATE)), 3)
        self.assertEqual(len(f.calls(FINISH)), 3)
        self.assertTrue(all(p["mid"] == 30010 for p in f.calls(CREATE)))
        self.assertEqual([p["win"] for p in f.calls(FINISH)], [1, 1, 1])
        self.assertEqual(f.routes().count(ENTRY), 6)

    def test_first_clear_only_never_starts_extra_battle(self):
        f = FakeFlow()
        f.queue(ENTRY, base_info({"1": {"passNum": 1}}),
                base_info({"1": {"passNum": 1}, "30010": {"passNum": 1}}))
        f.queue(CREATE, {"code": 200, "rnd": 31})
        f.queue(FINISH, {"code": 200})
        out, progress = run(f, 0)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("confirmed", 0, 0))
        self.assertEqual(progress, [])
        self.assertEqual(len(f.calls(CREATE)), 1)
        self.assertEqual(len(f.calls(FINISH)), 1)

    def test_existing_clear_can_run_repeats_without_first_clear(self):
        f = FakeFlow()
        f.queue(ENTRY, *[base_info({"1": {"passNum": 1}, "30010": {"passNum": n}})
                          for n in (1, 2, 2, 3)])
        f.queue(CREATE, {"code": 200, "rnd": 31}, {"code": 200, "rnd": 32})
        f.queue(FINISH, {"code": 200}, {"code": 200})
        out, progress = run(f, 2, first_clear=False)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("confirmed", 2, 2))
        self.assertEqual(progress, [(1, 2), (2, 2)])
        self.assertEqual(len(f.calls(CREATE)), 2)

    def test_first_cleared_then_skips_first_phase_and_repeats(self):
        f = FakeFlow()
        # Initial read sees an existing clear; the first phase emits SKIPPED,
        # then each actual repeat must advance the authoritative pass count.
        f.queue(ENTRY, *[base_info({"1": {"passNum": 1}, "30010": {"passNum": n}})
                          for n in (1, 1, 1, 2, 2, 3)])
        f.queue(CREATE, {"code": 200, "rnd": 31}, {"code": 200, "rnd": 32})
        f.queue(FINISH, {"code": 200}, {"code": 200})
        out, progress = run(f, 2)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("skipped", 2, 2))
        self.assertEqual(progress, [(1, 2), (2, 2)])
        self.assertEqual(len(f.calls(CREATE)), 2)

    def test_missing_clear_cannot_be_repeated_without_first_clear(self):
        f = FakeFlow()
        f.queue(ENTRY, base_info({"1": {"passNum": 1}}))
        out, progress = run(f, 2, first_clear=False)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("failed", 0, 2))
        self.assertIn("尚无通关记录", out["reason"])
        self.assertEqual(progress, [])
        self.assertEqual(f.routes(), [ENTRY])

    def test_unconfirmed_round_stops_without_resending_write(self):
        f = FakeFlow()
        f.queue(ENTRY, *[base_info({"1": {"passNum": 1}, "30010": {"passNum": n}})
                          for n in (0, 1, 1, 2, 2, 2, 2, 2)])
        f.queue(CREATE, *[{"code": 200, "rnd": n} for n in (31, 32, 33)])
        f.queue(FINISH, *[{"code": 200} for _ in range(3)])
        out, progress = run(f, 3)
        self.assertEqual((out["state"], out["completed"], out["total"]), ("unverified", 1, 3))
        self.assertEqual(progress, [(1, 3)])
        self.assertEqual(len(f.calls(CREATE)), 3)
        self.assertEqual(len(f.calls(FINISH)), 3)
        self.assertIn("重复第 2/3 场未确认", out["reason"])

    def test_rejected_first_clear_does_not_start_repeat(self):
        f = FakeFlow()
        f.queue(ENTRY, base_info({"1": {"passNum": 1}}))
        f.queue(CREATE, {"code": 403, "error": "未解锁"})
        out, progress = run(f, 2)
        self.assertEqual((out["state"], out["completed"], out["phase"]), ("failed", 0, "first"))
        self.assertEqual(progress, [])
        self.assertEqual(f.routes(), [ENTRY, CREATE])

    def test_invalid_combinations_fail_before_any_request(self):
        f = FakeFlow()
        for times, first_clear in ((-1, True), (True, True), (0, False), (1, 1)):
            with self.subTest(times=times, first_clear=first_clear):
                with self.assertRaises(ValueError):
                    run(f, times, first_clear=first_clear)
        self.assertEqual(f.requests, [])


if __name__ == "__main__":
    unittest.main()
