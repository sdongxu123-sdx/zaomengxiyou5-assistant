"""Parent-side process guard for one explicitly confirmed strict Manhuang multiplayer reward action.

Only sanitized protocol events and redacted output leave the child.  The
``attempted`` flag rises before the one permitted write RPC; after that an
error, timeout, cancellation or lost process is never reported as a rollback.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from .engine import redact_text


PREFIX = "@@LANYUE_MH_TEAM@@"
RUNNER_SCRIPT = Path(__file__).with_name("manhuang_team_runner.py")
REQUIRED_FILES = ("teacher_trial.py", "halo_solo.py", "game_version.py")


class ManhuangTeamRunner:
    def __init__(self, legacy, timeout=120.0, runner_script=None):
        self.legacy = legacy
        self.timeout = max(1.0, min(float(timeout), 300.0))
        self.runner_script = Path(runner_script) if runner_script else RUNNER_SCRIPT
        self._processes = {}
        self._lock = threading.RLock()

    def available(self, status=None):
        app_dir = getattr(self.legacy, "app_dir", None)
        if app_dir is None or not Path(app_dir).is_dir():
            return False, "未找到内置引擎目录。"
        if not self.runner_script.is_file():
            return False, "缺少受控蛮荒组队工作进程。"
        if any(not (Path(app_dir) / name).is_file() for name in REQUIRED_FILES):
            return False, "内置引擎缺少登录或刷新模块。"
        account = Path(app_dir) / "account.local.json"
        if not account.is_file():
            return False, "当前没有可用的本机账号绑定。"
        if (Path(app_dir) / "account.enc").exists():
            return False, "检测到加密账号输入，本入口尚未接入加密凭据。"
        return True, ""

    def run(self, token, request, emit, cancel):
        runtime = self.legacy.root / "manhuang-team-executions" / token / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        request_path = runtime / "request.json"
        request = dict(request)
        request.update(schema=1, token=token, app_dir=str(self.legacy.app_dir), runtime_dir=str(runtime))
        request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        env = os.environ.copy()
        for name in list(env):
            if name.upper() in ("ACCOUNT_PASSWORD", "ZM5_CATEGORY_SPEND_CONTEXT"):
                env.pop(name, None)
        project_root = Path(__file__).resolve().parent.parent
        env.update({
            "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": os.pathsep.join([str(project_root), str(self.legacy.deps_dir), str(self.legacy.app_dir)]),
            "LANYUE_MH_TEAM_CHILD_CAPABILITY": token,
        })
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            process = subprocess.Popen(
                [self.legacy.python_exe, "-u", str(self.runner_script), str(request_path)],
                cwd=str(runtime), env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
            )
        except OSError:
            return {"terminal": None, "attempted": False, "cancelled": False, "timed_out": False}
        events = queue.Queue()

        def pump():
            try:
                for raw_line in process.stdout:
                    line = raw_line.rstrip("\r\n")
                    if line.startswith(PREFIX):
                        try:
                            event = json.loads(line[len(PREFIX):])
                            if isinstance(event, dict):
                                events.put(event)
                        except (ValueError, TypeError):
                            events.put({"type": "log", "text": "蛮荒组队适配器返回了无法识别的事件，已忽略。"})
                    elif line.strip():
                        events.put({"type": "log", "text": redact_text(line, 1500)})
            except (OSError, ValueError):
                pass
            finally:
                events.put({"type": "_eof"})

        reader = threading.Thread(target=pump, name=f"lanyue-mh-team-{token}-io", daemon=True)
        with self._lock:
            self._processes[token] = process
            cancelled_before_register = cancel.is_set()
        if cancelled_before_register:
            self.legacy._terminate(process)
            with self._lock:
                self._processes.pop(token, None)
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass
            return {"terminal": None, "attempted": False, "cancelled": True, "timed_out": False}
        reader.start()
        terminal = None
        attempted = False
        cancelled = False
        timed_out = False
        deadline = time.monotonic() + self.timeout
        try:
            while True:
                if terminal is None:
                    if cancel.is_set():
                        cancelled = True
                        if process.poll() is None:
                            self.legacy._terminate(process)
                    elif time.monotonic() > deadline:
                        timed_out = True
                        if process.poll() is None:
                            self.legacy._terminate(process)
                try:
                    event = events.get(timeout=0.06)
                except queue.Empty:
                    if process.poll() is not None and not reader.is_alive():
                        break
                    continue
                kind = event.get("type")
                if kind == "_eof":
                    break
                if kind == "stage" and event.get("stage") == "submitting":
                    attempted = True
                if kind in ("result", "error"):
                    terminal = event
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        self.legacy._terminate(process)
                    continue
                if kind in ("log", "stage"):
                    try:
                        emit(event)
                    except Exception:
                        pass
        finally:
            if process.poll() is None:
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.legacy._terminate(process)
            if reader.is_alive():
                reader.join(timeout=1.0)
            with self._lock:
                self._processes.pop(token, None)
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass
        if terminal is None:
            if cancel.is_set():
                cancelled = True
            elif time.monotonic() > deadline:
                timed_out = True
        return {"terminal": terminal, "attempted": attempted, "cancelled": cancelled, "timed_out": timed_out}

    def stop(self, token):
        with self._lock:
            process = self._processes.get(token)
        if process is not None and process.poll() is None:
            self.legacy._terminate(process)
