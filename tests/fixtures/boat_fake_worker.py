"""Subprocess fixture for the real Boat worker; game I/O is replaced by a stub.

This file is intentionally never used by BoatExchangeRunner in production.
It tests the real child entry point, strict batch and process transport
without reading any real account or contacting a game server.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "engine" / "core"), str(ROOT), str(ROOT / ".deps")]

import teacher_trial
from test_time_energy_batch import FakeTimeFlow
from lanyue import boat_execution_runner as worker


class FixtureFlow(FakeTimeFlow):
    user_agent = "offline-boat-subprocess-fixture"

    def request(self, route, params):
        if route == "connector.entryHandler.entry":
            self.calls.append((route, copy.deepcopy(params)))
            if params != {"index": 0, "userAgent": self.user_agent}:
                raise AssertionError("fixture refresh payload")
            if self.refresh_fail:
                raise ConnectionError("fixture refresh transport failure")
            return {"code": 200, "info": copy.deepcopy(self.server_info)}
        return super().request(route, params)


flow = FixtureFlow(
    energy=11, dungeon={"100011": {"dailyCount": 2}},
    everyDaySetting={"landformChallengeCnt": 1}, demonTower={"count": 4},
    dungeonTreasure={"1400200": {"remainCnt": 1}, "1400600": {"remainCnt": 2}},
)
mode = os.environ.get("LANYUE_FIXTURE_BOAT_MODE", "done")
if mode == "post_write_mismatch":
    flow.fault = "energy_wrong"
elif mode == "transport_after_submit":
    flow.fault = "transport"
elif mode == "transport_during_refresh":
    flow.refresh_fail = True
elif mode != "done":
    raise RuntimeError("unknown fixture mode")

connected = []
teacher_trial.connect = lambda account, slot: (connected.append((account, slot)) or (flow, copy.deepcopy(flow.server_info)))
try:
    result = worker.main([sys.argv[1]])
finally:
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    runtime = Path(request["runtime_dir"])
    (runtime / "fixture-calls.json").write_text(json.dumps(flow.calls, ensure_ascii=False), encoding="utf-8")
    (runtime / "fixture-connected.json").write_text(json.dumps(len(connected)), encoding="utf-8")
raise SystemExit(result)
