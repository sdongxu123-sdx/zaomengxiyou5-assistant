"""DSH module: real quick pet capture through the original toolbox script.

The bridge validates a small, fixed set of options, starts a dedicated child
process and reports its lifecycle.  It does not simulate pets, rewards or
game replies.  An abnormal exit may have already changed the real account.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import uuid
import weakref
from datetime import datetime

from .service import ConflictError, ValidationError, _ActiveAction

PREFIX = "@@DSPET@@"
WORKER = Path(__file__).resolve().with_name("petlab_worker.py")
LABELS = {"capture": "快捷抓宠"}
STAGES = {10001: "御马监 · 天马", 10002: "御花园 · 灵花", 10003: "阆风幽境 · 白虎", 10004: "翠竹径 · 熊猫"}
GOURDS = {101017001: "木灵葫芦", 101017002: "火灵葫芦", 101017003: "紫金葫芦", 101017004: "灵金葫芦", 101017005: "青篁葫芦"}
RANGES = {
    "hp": ("生命资质", 400, 560, 0, 100000),
    "atk": ("攻击资质", 400, 470, 0, 100000),
    "def": ("防御资质", 400, 490, 0, 100000),
    "rehp": ("回血资质", 400, 540, 0, 100000),
    "phy": ("体质", 2, 4, 0, 100),
    "bone": ("根骨", 2, 4, 0, 100),
    "cap": ("潜力", 2, 4, 0, 100),
    "star": ("星级", 1, 6, 1, 6),
    "sex": ("性别（1公 2母）", 1, 2, 1, 2),
}
_CONTROLLERS = weakref.WeakKeyDictionary()


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _int(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValidationError("请填写整数%s。" % label)
    try:
        number = int(value)
        if isinstance(value, str) and str(number) != value.strip():
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise ValidationError("请填写整数%s。" % label) from None
    if not low <= number <= high:
        raise ValidationError("%s须在 %s～%s 之间。" % (label, low, high))
    return number


def build_job(kind, params):
    """Return (argv, safe_summary) for an explicit original-tool operation."""
    if kind not in LABELS or not isinstance(params, dict):
        raise ValidationError("不支持的灵宠操作。")
    if kind == "capture":
        expected = {"stage", "gourd", "total", "per_stage", "keep_total", "max_attempts", "ranges"}
        if set(params) != expected or not isinstance(params["ranges"], dict):
            raise ValidationError("抓宠选项字段不完整或包含未知项。")
        stage = _int(params["stage"], "目标副本", 0, 2**31 - 1)
        gourd = _int(params["gourd"], "捕捉葫芦", 0, 2**31 - 1)
        if stage not in STAGES or gourd not in GOURDS:
            raise ValidationError("目标副本或捕捉葫芦不在原版清单中。")
        total = _int(params["total"], "共抓数量", 1, 500)
        per_stage = _int(params["per_stage"], "每关数量", 1, 500)
        if per_stage > total:
            raise ValidationError("每关数量不能大于共抓数量。")
        keep_total = params["keep_total"]
        if keep_total not in (None, ""):
            keep_total = _int(keep_total, "目标保留数量", 1, 999)
        else:
            keep_total = None
        max_attempts = params["max_attempts"]
        if max_attempts not in (None, ""):
            max_attempts = _int(max_attempts, "最大尝试次数", 1, 9999)
        else:
            max_attempts = None
        if set(params["ranges"]) != set(RANGES):
            raise ValidationError("资质、天赋和星级筛选范围不完整。")
        argv = ["--apply", "--stage", str(stage), "--gourd", str(gourd), "--total", str(total), "--per-stage", str(per_stage)]
        if keep_total is not None:
            argv += ["--keep-total", str(keep_total)]
        if max_attempts is not None:
            argv += ["--max-attempts", str(max_attempts)]
        summary_ranges = {}
        for key, (label, default_low, default_high, floor, ceiling) in RANGES.items():
            pair = params["ranges"][key]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValidationError("%s须填写最低值和最高值。" % label)
            low = _int(pair[0], label + "下限", floor, ceiling)
            high = _int(pair[1], label + "上限", floor, ceiling)
            if low > high:
                raise ValidationError("%s下限不能高于上限。" % label)
            argv += ["--" + key, str(low), str(high)]
            summary_ranges[key] = [low, high]
        summary = {"stage": STAGES[stage], "gourd": GOURDS[gourd], "total": total, "per_stage": per_stage,
                   "keep_total": keep_total, "max_attempts": max_attempts, "ranges": summary_ranges}
        return argv, summary
    raise ValidationError("不支持的灵宠操作。")


from .operation_logs import log_operation


class _Controller:
    def __init__(self, bench):
        self.bench = bench
        self.record = None
        self.ctx = None

    def state(self, scope):
        record = copy.deepcopy(self.record) if self.record and self.record.get("scope") == scope else None
        if record:
            record.pop("scope", None)
        return {"record": record, "labels": LABELS}

    def dispatch(self, req):
        if not isinstance(req, dict) or req.get("cmd") not in ("state", "poll", "start", "stop"):
            raise ValidationError("不支持的灵宠运行请求。")
        bench = self.bench
        with bench._lock:
            scope = bench.accounts.active_scope()
            cmd = req["cmd"]
            if cmd in ("state", "poll"):
                return self.state(scope)
            if cmd == "stop":
                if self.record and self.record.get("id") == req.get("id") and self.record.get("scope") == scope:
                    if self.ctx is not None:
                        self.ctx.cancel.set()
                        if self.ctx.process is not None:
                            self.ctx.process.terminate()
                return self.state(scope)
            if not bench.real_only or req.get("scope") != scope:
                raise ConflictError("当前账号或存档已变化，请重新读取。")
            if req.get("confirm") is not True:
                raise ValidationError("请先核对并明确确认本次真实执行。")
            if not set(req) <= {"cmd", "scope", "kind", "params", "confirm", "acknowledge_unknown"}:
                raise ValidationError("请求包含不支持的操作字段，本次没有启动。")
            if "acknowledge_unknown" in req and type(req.get("acknowledge_unknown")) is not bool:
                raise ValidationError("请重新核对上次结果后再确认。")
            kind = req.get("kind")
            if kind not in LABELS:
                raise ValidationError("不支持的灵宠操作。")
            if self.record and self.record.get("busy"):
                raise ConflictError("上一项真实灵宠操作仍在运行，请等待或先停止。")
            if self.record and self.record.get("status") == "incomplete" and req.get("acknowledge_unknown") is not True:
                raise ConflictError("上次操作未确认完成，可能已有捕捉、放生或消耗生效。请先到游戏内核对；再次提交须明确确认。")
            argv, summary = build_job(kind, req.get("params"))
            bench._account_idle_locked("运行原版灵宠工具")
            if not bench._engine_status().get("ready"):
                raise ConflictError("内置引擎尚未就绪，未启动灵宠操作。")
            from .secondary import for_action
            pin = for_action(bench, scope)
            token = "pet-" + uuid.uuid4().hex
            record = {"id": token, "kind": kind, "label": LABELS[kind], "scope": scope, "busy": True,
                      "status": "starting", "message": "正在准备连接游戏服务器…", "progress": "尚未连接。",
                      "options": summary, "started_at": _now(), "ended_at": None}
            self.record = record
            ctx = _ActiveAction(record={"id": token, "message": record["message"]}, token=token)
            ctx.petlab = {"kind": kind}
            self.ctx = ctx
            bench._action_ctx = ctx
            log_operation(bench.storage, record, record["label"], "开始处理本次已确认操作。")
            thread = threading.Thread(target=self._work, args=(ctx, kind, argv, pin), daemon=True)
            ctx.thread = thread
            thread.start()
            return self.state(scope)

    def _work(self, ctx, kind, argv, pin=""):
        bench = self.bench
        engine = bench.engine
        record = self.record
        proc = None
        terminal = None
        last = ""
        try:
            env = os.environ.copy()
            for key in list(env):
                if key.startswith("ZM5_") or key.startswith("ACCOUNT_"):
                    env.pop(key, None)
            env.pop("ZM5_PET_CAPTURE_PASSWORD", None)
            env["PYTHONPATH"] = os.pathsep.join([str(engine.app_dir), str(engine.deps_dir)])
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            with tempfile.TemporaryDirectory(prefix="ds-pet-", dir=str(bench.storage.root)) as cwd:
                proc = subprocess.Popen(
                    [engine.python_exe, "-u", str(WORKER)], cwd=cwd, env=env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                    bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                with bench._lock:
                    ctx.process = proc
                    if ctx.cancel.is_set():
                        proc.terminate()
                assert proc.stdin is not None and proc.stdout is not None
                try:
                    proc.stdin.write(json.dumps({"kind": kind, "argv": argv, **({"secondary": pin} if pin else {})}, ensure_ascii=False) + "\n")
                    proc.stdin.close()
                except OSError:
                    pass
                for raw in proc.stdout:
                    line = raw.rstrip("\r\n")
                    if not line.startswith(PREFIX):
                        continue
                    try:
                        event = json.loads(line[len(PREFIX):])
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if isinstance(event.get("progress"), str):
                        text = event["progress"][:180]
                        with bench._lock:
                            if last != text:
                                log_operation(bench.storage, record, record["label"], text)
                            last = text
                            record["progress"] = text
                            record["message"] = text
                            record["status"] = "running"
                    elif isinstance(event.get("terminal"), dict):
                        terminal = event["terminal"]
                proc.wait()
                if proc.stdout is not None:
                    proc.stdout.close()
        except Exception:
            terminal = None
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    pass
            with bench._lock:
                if ctx.cancel.is_set():
                    record.update(status="stopped", message="已请求停止原版进程；已发生的捕捉、放生或葫芦消耗可能仍然生效，请到游戏内核对，不会自动重开。")
                elif isinstance(terminal, dict) and terminal.get("code") == 0:
                    record.update(status="done", message="原版脚本已正常退出；实际捕捉、放生与葫芦消耗结果以游戏内背包和记录为准。")
                else:
                    reason = terminal.get("reason") if isinstance(terminal, dict) else ""
                    hint = str(reason or "").strip()[:160]
                    message = "原版流程未确认完整结束。可能已有捕捉、放生或葫芦消耗生效；实际结果以游戏内记录为准。"
                    if hint:
                        message = hint + "。" + message
                    record.update(status="incomplete", message=message + "已保留本次结果供核对；核对前不会自动重发。")
                record.update(busy=False, ended_at=_now())
                if self.ctx is ctx:
                    self.ctx = None
                if getattr(bench, "_action_ctx", None) is ctx:
                    bench._action_ctx = None
                try:
                    log_operation(bench.storage, record, record["label"], record["message"],
                                  level="info" if record["status"]=="done" else "warn",
                                  task_kind="other" if record["status"]=="done" else "failed")
                except Exception:
                    pass


def dispatch(bench, req):
    controller = _CONTROLLERS.get(bench)
    if controller is None:
        controller = _Controller(bench)
        _CONTROLLERS[bench] = controller
    return controller.dispatch(req)
