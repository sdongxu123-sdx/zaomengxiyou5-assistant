"""Tests-only stand-in for run_tasks/run_selected; emits comparable reports."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fake_scenarios import FakeGuardStop, prepare, scenario


def run_tasks(ordered_keys, execute, *, halted=lambda: False, save=lambda report: None, log=print):
    report = {"status": "running", "tasks": [], "unexecuted": []}
    if scenario() in ("cooperative_cancel", "stuck_cancel"):
        Path(os.environ["LANYUE_STOP_FILE"]).with_name("stop.ready").touch()
    for position, key in enumerate(ordered_keys):
        if halted():
            report["status"] = "stopped"
            report["unexecuted"] = list(ordered_keys[position:])
            save(report)
            return report
        row = {"key": key, "status": "running", "message": ""}
        report["tasks"].append(row)
        save(report)
        log("模拟原版输出：" + key)
        try:
            execute(key, row)
        except FakeGuardStop as exc:
            if row["status"] != "stopped":
                row["status"] = "fatal"
                row["message"] = str(exc)
            report["status"] = "stopped"
            report["unexecuted"] = list(ordered_keys[position + 1:])
            save(report)
            return report
        except RuntimeError as exc:
            row["status"] = "failed"
            row["message"] = str(exc)
        else:
            if row["status"] == "running":
                if scenario() == "skip" and key == "RUN_DEVOTE":
                    row["status"] = "skipped"
                    row["message"] = "未加入联盟"
                else:
                    row["status"] = "complete"
        save(report)
    report["status"] = "complete"
    save(report)
    return report


def run_selected(da, keys, tasks, jobs=(), *, login=None, report_dir=None, plan_errors=None):
    prepare(keys)
    report_dir = Path(report_dir) if report_dir else None

    def execute(key, row):
        mode = scenario()
        if mode in ("fail", "mixed") and key == "RUN_FOREST":
            raise RuntimeError("模拟：网络暂时中断 token=abc123")
        if mode == "halt" and key == "RUN_DEVOTE":
            raise FakeGuardStop("模拟：保护层阻止继续")
        if mode in ("slow", "cancel"):
            time.sleep(5)
        if mode == "cooperative_cancel":
            flag = Path(os.environ["LANYUE_STOP_FILE"])
            while not flag.is_file():
                time.sleep(.02)
            row["status"] = "stopped"
            row["message"] = "手动停止本项"
            raise FakeGuardStop("fixture: manual stop observed")
        if mode == "stuck_cancel":
            time.sleep(30)
        print('{"not":"protocol"} raw native text')

    def save(report):
        if report_dir:
            (report_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

    ordered = list(keys)
    if scenario() == "reverse" and len(ordered) > 1:
        ordered = ordered[-1:] + ordered[:-1]
    return run_tasks(ordered, execute, save=save, log=print)
