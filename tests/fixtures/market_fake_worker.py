"""Offline subprocess fixture for the real controlled market worker.

Only the game transport and policy are local fixtures. This file is never
used by production and never reads real account data or opens a socket.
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
from test_black_market_strict import FakeMarketFlow, ready_flow
from lanyue import market_execution_runner as worker
import lanyue_black_market_runner as market


_, policy = ready_flow()
flow = FakeMarketFlow(policy, free=0)
mode = os.environ.get("LANYUE_FIXTURE_MARKET_MODE", "done")
if mode == "transport_after_submit":
    flow.fault = "request_raise"
elif mode == "reply_error_after_mutate":
    flow.fault = "reply_error_after_mutate"
elif mode == "post_write_mismatch":
    flow.fault = "spirit"
elif mode == "refresh_after_submit":
    flow.fault = "enter_fail"
elif mode == "read_before_write":
    flow.fault = "market_read_fail"
elif mode != "done":
    raise RuntimeError("unknown fixture mode")

connected = []
market.load_policy = lambda: policy
teacher_trial.connect = lambda account, slot: (connected.append(slot) or (flow, copy.deepcopy(flow.info)))
try:
    result = worker.main([sys.argv[1]])
finally:
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    runtime = Path(request["runtime_dir"])
    (runtime / "fixture-calls.json").write_text(json.dumps(flow.calls, ensure_ascii=False), encoding="utf-8")
    (runtime / "fixture-connected.json").write_text(json.dumps(len(connected)), encoding="utf-8")
raise SystemExit(result)
