"""DSH-owned PetLab bridge tests. No game account or game network is used."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from lanyue import petlab
from lanyue.service import ConflictError, ValidationError, Workbench


FAKE_WORKER = r'''
import json, os, sys, time
prefix = "@@DSPET@@"
job = json.loads(sys.stdin.readline())
def emit(obj):
    print(prefix + json.dumps(obj), flush=True)
mode = os.environ.get("LANYUE_TEST_DSH_PET_MODE", "done")
if job["kind"] == "capture" and job["argv"][0] == "--apply":
    emit({"progress": "隔离演练：原版自选抓宠流程"})
if mode == "slow":
    time.sleep(12)
elif mode == "incomplete":
    emit({"terminal": {"code": 1, "reason": "演练：抓宠流程异常退出"}})
elif mode == "crash":
    os._exit(3)
else:
    emit({"terminal": {"code": 0, "reason": ""}})
'''

CAPTURE = {"stage": 10001, "gourd": 101017001, "total": 20, "per_stage": 10,
           "keep_total": 5, "max_attempts": "", "ranges": {k: [v[1], v[2]] for k, v in petlab.RANGES.items()}}


class JobMappingTests(unittest.TestCase):
    def test_capture_uses_real_apply_and_original_options(self):
        argv, summary = petlab.build_job("capture", CAPTURE)
        self.assertEqual(argv[:9], ["--apply", "--stage", "10001", "--gourd", "101017001", "--total", "20", "--per-stage", "10"])
        self.assertIn("--keep-total", argv)
        self.assertNotIn("--max-attempts", argv)
        self.assertNotIn("--include-existing", argv)
        self.assertEqual(len(argv), 38)
        self.assertEqual(summary["stage"], "御马监 · 天马")
        self.assertEqual(summary["gourd"], "木灵葫芦")
        self.assertEqual(summary["ranges"]["hp"], [400, 560])

    def test_removed_training_kind_is_rejected(self):
        self.assertEqual(set(petlab.LABELS), {"capture"})
        with self.assertRaisesRegex(ValidationError, "不支持的灵宠操作"):
            petlab.build_job("train", {"count": 10})

    def test_invalid_options_rejected_before_launch(self):
        for kind, change in [("capture", {"stage": 99}), ("capture", {"gourd": 99}), ("capture", {"total": 0}),
                             ("capture", {"total": 5, "per_stage": 6}), ("capture", {"ranges": {}}),
                             ("capture", {"keep_total": "abc"}), ("train", {}), ("unknown", {})]:
            with self.subTest(kind=kind, change=change):
                with self.assertRaises(ValidationError):
                    petlab.build_job(kind, {**CAPTURE, **change})
    def test_capture_range_order_is_rejected(self):
        bad = {**CAPTURE["ranges"], "hp": [600, 500]}
        with self.assertRaises(ValidationError):
            petlab.build_job("capture", {**CAPTURE, "ranges": bad})

    def test_worker_allowlist_and_filtering_static(self):
        self.assertEqual(petlab.WORKER.name, "petlab_worker.py")
        self.assertEqual(petlab.WORKER.parent, Path(petlab.__file__).resolve().parent)
        from lanyue import petlab_worker
        self.assertEqual(set(petlab_worker.SCRIPTS), set(petlab.LABELS))
        self.assertEqual(petlab_worker.SCRIPTS, {"capture": "pet_catch_filter.py"})
        core = Path(petlab.__file__).resolve().parent.parent / "engine" / "core"
        for name in petlab_worker.SCRIPTS.values():
            self.assertTrue((core / name).is_file(), name)


class _Engine:
    def __init__(self, core):
        self.app_dir = Path(core)
        self.deps_dir = Path(core)
        self.python_exe = sys.executable
        self.ready_flag = True
    def status(self):
        return {"id": "dsh-petlab-test", "ready": self.ready_flag, "issues": [], "real_tasks": [],
                "read_only_tools": [], "controlled_actions": []}


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dsh-petlab-tests-")
        root = Path(self.tmp.name)
        core = root / "core"
        (core / "accounts").mkdir(parents=True)
        data = {"uid": "1000000000001", "username": "fixture-petlab-dsh", "record_index": 0,
                "cookies": {k: "fixture-not-a-real-cookie" for k in ("USESSIONID", "Uauth", "Pauth", "Xauth")}}
        text = json.dumps(data)
        (core / "accounts" / "fixture.json").write_text(text, encoding="utf-8")
        (core / "account.local.json").write_text(text, encoding="utf-8")
        self.old = {k: os.environ.get(k) for k in ("LANYUE_REAL_ONLY", "LANYUE_TEST_DSH_PET_MODE")}
        os.environ["LANYUE_REAL_ONLY"] = "1"
        self.bench = Workbench(root / "data", engine=_Engine(core))
        self.scope = self.bench.accounts.active_scope()
        self.fake = root / "fake_pet_worker.py"
        self.fake.write_text(FAKE_WORKER, encoding="utf-8")
        self.patch = patch.object(petlab, "WORKER", self.fake)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        for k, v in self.old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.tmp.cleanup()

    def _mode(self, mode): os.environ["LANYUE_TEST_DSH_PET_MODE"] = mode
    def _start(self, kind="capture", **extra):
        return petlab.dispatch(self.bench, {"cmd": "start", "scope": self.scope, "kind": kind, "params": CAPTURE, "confirm": True, **extra})
    def _wait(self, timeout=6):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = petlab.dispatch(self.bench, {"cmd": "poll"})["record"]
            if r is not None and not r["busy"]: return r
            time.sleep(.03)
        self.fail("isolated pet worker did not finish")

    def test_explicit_confirmation_scope_and_password_not_accepted(self):
        for req in ({"cmd":"start", "scope":self.scope, "kind":"capture", "params":CAPTURE, "confirm":False},
                    {"cmd":"start", "scope":"wrong", "kind":"capture", "params":CAPTURE, "confirm":True},
                    {"cmd":"start", "scope":self.scope, "kind":"capture", "params":CAPTURE, "confirm":True, "password":"secret-value"},
                    {"cmd":"start", "scope":self.scope, "kind":"train", "params":CAPTURE, "confirm":True},
                    {"cmd":"delete"}):
            with self.assertRaises((ValidationError, ConflictError)): petlab.dispatch(self.bench, req)
            self.assertIsNone(self.bench._action_ctx)
        self._mode("done")
        accepted = self._start()
        self.assertEqual(accepted["record"]["label"], "快捷抓宠")
        final = self._wait()
        self.assertEqual(final["status"], "done")
        self.assertIn("实际捕捉、放生与葫芦消耗结果以游戏内", final["message"])
        self.assertIsNone(self.bench._action_ctx)
        self.assertIn("以游戏内", final["message"])

    def test_running_job_stop_and_never_automatically_restarts(self):
        self._mode("slow")
        accepted = self._start()
        token = accepted["record"]["id"]
        end = time.monotonic() + 4
        while time.monotonic() < end:
            s = petlab.dispatch(self.bench, {"cmd":"poll"})
            if s["record"]["status"] == "running": break
            time.sleep(.03)
        self.assertIn("隔离演练", s["record"]["message"])
        with self.assertRaises(ConflictError): self._start("capture")
        stopped = petlab.dispatch(self.bench, {"cmd":"stop", "id":token})
        self.assertEqual(stopped["record"]["id"], token)
        final = self._wait()
        self.assertEqual(final["status"], "stopped")
        self.assertIn("可能仍然生效", final["message"])
        self.assertIn("不会自动重开", final["message"])
        time.sleep(.1)
        self.assertEqual(petlab.dispatch(self.bench, {"cmd":"state"})["record"]["id"], token)
        self.assertIsNone(self.bench._action_ctx)

    def test_incomplete_needs_ack_and_crash_is_not_success(self):
        self._mode("incomplete")
        self._start()
        first = self._wait()
        self.assertEqual(first["status"], "incomplete")
        self.assertIn("以游戏内记录为准", first["message"])
        self.assertIn("核对前不会自动重发", first["message"])
        for ack in (None, False, "yes", 1):
            extra = {"acknowledge_unknown": ack} if ack is not None else {}
            with self.assertRaises((ConflictError, ValidationError)): self._start(acknowledge_unknown=ack) if ack is not None else self._start()
            self.assertEqual(petlab.dispatch(self.bench, {"cmd":"state"})["record"]["id"], first["id"])
        self._mode("crash")
        self._start(acknowledge_unknown=True)
        second = self._wait()
        self.assertEqual(second["status"], "incomplete")
        self.assertNotEqual(first["id"], second["id"])
        self.assertIn("未确认完整结束", second["message"])
        self.assertIsNone(self.bench._action_ctx)

    def test_unready_engine_cannot_start(self):
        self.bench.engine.ready_flag = False
        with self.assertRaises(ConflictError): self._start()
        self.assertIsNone(petlab.dispatch(self.bench, {"cmd":"state"})["record"])


if __name__ == "__main__":
    unittest.main()
