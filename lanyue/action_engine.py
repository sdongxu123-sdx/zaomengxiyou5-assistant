"""受控单步写入的父进程适配器。

只允许登记过的动作：五日登录领奖、轮回试炼阶段领奖、上期许愿奖励；
每次只处理一个动作、最多一次提交。
子进程实时报告是否已到达“提交一次领奖请求”的边界。边界之前的错误是
未提交失败；边界之后的错误、超时、停止或失联一律保守归为结果未知。
本模块不保存账号 Cookie，也不把原脚本的原始回包或连接对象交给界面。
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


PREFIX = "@@LANYUE_ACTION@@"
ACTION_ID = "old_login_reward"
RUNNER_SCRIPT = Path(__file__).with_name("action_runner.py")
REQUIRED_APP_FILES = (
    "old_login_reward.py",
    "rebirth_trial.py",
    "activity_availability.py",
    "teacher_trial.py",
    "halo_solo.py",
    "game_version.py",
)
_BASE_FILES = ("teacher_trial.py", "halo_solo.py", "game_version.py")
ACTIONS = (
    {
        "id": ACTION_ID,
        "label": "五日登录奖励 · 领取 1 次",
        "eyebrow": "限时福利 · 受控单次写入",
        "description": "先核对本机奖励档位、今日领取记录与点券、元宝余额；只有到达提交边界才发送一次免费领奖请求，收到回包后再核对天数与实际到账。",
        "boundary": "固定调用 old_login_reward 的单次领奖路径；不自动重发，不领取其他奖励，不展示令牌或原始回包。",
        "script": "old_login_reward.py",
        "required": ("old_login_reward.py",) + _BASE_FILES,
    },
    {
        "id": "rebirth_reward",
        "label": "轮回试炼阶段奖励 · 领取 1 份",
        "eyebrow": "常驻挑战 · 受控单次写入",
        "description": "先核对活动窗口、服务器层数、期次及阶段奖励标记；只挑出已解锁且标记为可领取的最低一层，最多领取一份免费阶段奖励。",
        "boundary": "固定调用 scene.rebirthTowerHandler.getReward 一次并指定一个阶段编号；不创建挑战、不提交战斗、不连续领完，不展示令牌或原始回包。",
        "script": "rebirth_trial.py",
        "required": ("rebirth_trial.py", "activity_availability.py") + _BASE_FILES,
    },
    {
        "id": "wish_prev_reward",
        "label": "上期许愿奖励 · 领取 1 次",
        "eyebrow": "许愿池 · 受控单次写入",
        "description": "先核对上期是否至少许愿一格且尚无领奖记录、预览中奖与保底格位；只有原脚本确认可领才提交一次空参上期结算，再刷新资料核对 reward 标记与钱包。",
        "boundary": "固定调用 wish_pool_run.claim_prev 的成熟领奖路径，只提交一次 scene.activityHandler.getWishReward {}；不参与本期许愿、不选格、不购买次数、不消耗灵魂或点券。",
        "script": "wish_pool_run.py",
        "required": ("wish_pool_run.py", "wish_pool_api.py", "wish_pool_data.py", "rebirth_trial.py") + _BASE_FILES,
    },
)
VOTE_ACTION = {
    "id":"rebirth_vote","label":"轮回试炼 · 下期妖王投票","eyebrow":"明确确认 · 独立单次投票",
    "description":"确认候选后只提交一次，回读已投票标记与总票数。",
    "boundary":"不自动投票或重发，不影响日常战斗，不消耗点券与元宝。",
    "script":"lanyue_rebirth_vote.py","required":("lanyue_rebirth_vote.py","lanyue_rebirth_policy.py","rebirth_trial.py","activity_availability.py")+_BASE_FILES,
}
ACTIONS_BY_ID = {row["id"]: row for row in (*ACTIONS,VOTE_ACTION)}


class ControlledActionRunner:
    """启动并守护本工作台自己的受控领奖子进程。"""

    def __init__(self, legacy, timeout=90.0, runner_script=None):
        self.legacy = legacy
        self.timeout = max(1.0, min(float(timeout), 300.0))
        self.runner_script = Path(runner_script) if runner_script else RUNNER_SCRIPT
        self._processes = {}
        self._lock = threading.RLock()

    def definitions(self, status=None, *, include_vote=False):
        app_dir = getattr(self.legacy, "app_dir", None)
        common = []
        if app_dir is None or not Path(app_dir).is_dir():
            common.append("未找到工作台的内置执行组件，无法准备受控领奖。")
        else:
            root = Path(app_dir)
            if (root / "account.enc").exists():
                common.append("当前使用加密账号；受控动作尚未接入密码输入。")
            elif not (root / "account.local.json").is_file():
                common.append("内置引擎缺少本地账号文件，请先完成登录。")
        if status is not None and not status.get("ready"):
            common.append("工作台的执行环境尚未就绪。")
        if not self.runner_script.is_file():
            common.append("工作台受控领奖适配器缺失。")
        rows = []
        for action in (*ACTIONS,VOTE_ACTION) if include_vote else ACTIONS:
            problems = list(common)
            if app_dir is not None and Path(app_dir).is_dir():
                root = Path(app_dir)
                missing = [name for name in action["required"] if not (root / name).is_file()]
                if missing:
                    problems.append("内置引擎缺少这项受控动作所需文件：" + "、".join(missing))
            rows.append({
                "id": action["id"],
                "label": action["label"],
                "eyebrow": action["eyebrow"],
                "description": action["description"],
                "boundary": action["boundary"],
                "script": action["script"],
                "available": not problems,
                "issue": "；".join(problems),
            })
        return rows

    def run(self, action_id, token, emit, cancel, *, vote=None):
        """Run the fixed action and return its terminal protocol facts.

        ``emit`` receives ordinary log and stage events in real time. The
        returned dictionary always has ``terminal``, ``cancelled`` and
        ``timed_out`` keys. Callers must inspect both the terminal event and
        ``submitted`` before deciding whether an error is a safe pre-submit
        failure or an unknown outcome.
        """

        action = ACTIONS_BY_ID.get(action_id)
        if action is None:
            return {
                "terminal": {"type": "error", "message": "未知的受控领奖动作。"},
                "submitted": False, "cancelled": False, "timed_out": False,
            }
        if cancel.is_set():
            return {"terminal": None, "submitted": False, "cancelled": True, "timed_out": False}

        runtime = self.legacy.root / "actions" / token / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        request_path = runtime / "request.json"
        request = {
            "schema": 1,
            "action_id": action["id"],
            "token": token,
            "app_dir": str(self.legacy.app_dir),
            "runtime_dir": str(runtime),
        }
        if action_id=="rebirth_vote":
            if not isinstance(vote,dict):
                return {"terminal":{"type":"error","message":"投票确认资料缺失"},"submitted":False,"cancelled":False,"timed_out":False}
            request["vote"]=vote
        request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        env = os.environ.copy()
        for name in list(env):
            if name.upper() in ("ACCOUNT_PASSWORD", "ZM5_CATEGORY_SPEND_CONTEXT"):
                env.pop(name, None)
        project_root = Path(__file__).resolve().parent.parent
        env.update({
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": os.pathsep.join(
                [str(project_root), str(self.legacy.deps_dir), str(self.legacy.app_dir)]
            ),
        })
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            process = subprocess.Popen(
                [self.legacy.python_exe, "-u", str(self.runner_script), str(request_path)],
                cwd=str(runtime),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except OSError:
            return {
                "terminal": {"type": "error", "message": "无法启动工作台的受控领奖进程。"},
                "submitted": False, "cancelled": False, "timed_out": False,
            }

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
                            events.put({"type": "log", "text": "受控适配器返回了无法识别的事件，已忽略。"})
                    elif line.strip():
                        events.put({"type": "log", "text": redact_text(line, 1500)})
            except (OSError, ValueError):
                pass
            finally:
                events.put({"type": "_eof"})

        reader = threading.Thread(target=pump, name=f"lanyue-{token}-io", daemon=True)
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
            return {"terminal": None, "submitted": False, "cancelled": True, "timed_out": False}
        reader.start()
        terminal = None
        submitted = False
        cancelled = False
        timed_out = False
        deadline = time.monotonic() + self.timeout
        try:
            while True:
                if terminal is None:
                    # stop() may already have terminated the process after the
                    # caller set cancel. Attribute that exit to the original
                    # reason even when poll() is no longer None.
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
                    submitted = True
                if kind in ("result", "error"):
                    terminal = event
                    # The action already has a terminal result. Give the child
                    # a short grace period for disconnect/exit; never replay it.
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        self.legacy._terminate(process)
                    continue
                if kind in ("log", "stage"):
                    try:
                        emit(event)
                    except Exception:
                        # UI/state callbacks must not turn a submitted action
                        # into a retry or hide the child's terminal protocol.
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
            # The reader can report EOF just before the next loop iteration.
            # Preserve the original stop/timeout reason even on that path.
            if cancel.is_set():
                cancelled = True
            elif time.monotonic() > deadline:
                timed_out = True
        return {
            "terminal": terminal,
            "submitted": submitted,
            "cancelled": cancelled,
            "timed_out": timed_out,
        }

    def stop(self, token):
        with self._lock:
            process = self._processes.get(token)
        if process is not None and process.poll() is None:
            self.legacy._terminate(process)
