# -*- coding: utf-8 -*-
"""联网代理：从 zm5-web 服务端领取定时任务，交给本地调度 Runner 执行。

架构：服务端只负责到点生成「待执行」记录并展示状态；
真正的游戏操作仍在本地（Cookie、账号库都不出本机）。

配置文件 scheduler_data/web_agent.json（无则用默认值）：
{
  "enabled": true,
  "serverUrl": "https://37la18o5oub7fwn8h55.traesite.cn",
  "deviceToken": "AGT-xxxx（网页「定时任务」页生成，只显示一次）",
  "pollSeconds": 15
}

生命周期：随界面调度 Runner 一起启动（webui._scheduler），
每轮做三件事：回传已完成任务 → 心跳 → 领取新任务。
领取后若同账号被本地任务占用，10 秒重试（最多 5 分钟），超时按失败回传。
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

import license_gate
from runtime_paths import data_path
from scheduler import catalog
from scheduler.runner import ApiError

DEFAULT_SETTINGS = {
    "enabled": False,
    "serverUrl": "",
    "deviceToken": "",
    "pollSeconds": 15,
}

# 本地 run 的终态（其余 queued/running 表示还在跑）
TERMINAL = ("succeeded", "failed", "skipped", "cancelled", "uncertain")
BUSY_RETRY = 30          # TASK_BUSY 重试次数 × 10 秒 = 最多等 5 分钟


def settings_path():
    return data_path("web_agent.json")


def load_settings():
    merged = dict(DEFAULT_SETTINGS)
    try:
        with open(settings_path(), encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        merged.update(data)
    try:
        merged["pollSeconds"] = max(10, min(120, int(merged["pollSeconds"])))
    except (TypeError, ValueError):
        merged["pollSeconds"] = DEFAULT_SETTINGS["pollSeconds"]
    return merged


def save_settings(settings):
    path = settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(settings, stream, ensure_ascii=False, indent=2)
    os.chmod(path, 0o600)


class WebAgent:
    """runner_getter 返回界面共用的 Runner（懒加载），领取到的任务共用账号锁与并发限制。"""

    def __init__(self, runner_getter=None):
        self.runner_getter = runner_getter
        self._stop = threading.Event()
        self._thread = None
        self._local = {}  # 服务端 runId → 本地 run dict
        self.status_text = "未启动"
        self.last_sync_at = None

    # ---------- HTTP ----------

    def _post(self, path, payload):
        settings = load_settings()
        if not settings["serverUrl"] or not settings["deviceToken"]:
            raise RuntimeError("未配置 serverUrl/deviceToken")
        url = settings["serverUrl"].rstrip("/") + path
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + str(settings["deviceToken"]),
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8") or "{}")

    # ---------- 服务端任务 → 本地 item ----------

    def build_item(self, server_run):
        spec = catalog.get(server_run.get("taskType")) or {}
        roles = spec.get("accountRoles") or ["player"]
        accounts = {}
        for role in roles:
            entry = (server_run.get("accounts") or {}).get(role)
            if entry:
                accounts[role] = {"accountId": str(entry), "slot": 0}
        return {
            "id": "web_%s" % server_run.get("runKey"),
            "taskType": str(server_run.get("taskType") or ""),
            "displayName": spec.get("displayName") or server_run.get("taskType"),
            "accounts": accounts,
            "params": server_run.get("params") or {},
            "enabled": True,
        }

    # ---------- 执行与回传 ----------

    def execute(self, server_run):
        runner = self.runner_getter() if self.runner_getter else None
        if runner is None:
            raise RuntimeError("本地调度未就绪")
        item = self.build_item(server_run)
        for _ in range(BUSY_RETRY):
            try:
                run = runner.start_run(
                    {"trigger": "web"}, device_id="web",
                    schedule_key=server_run.get("runKey"), inline_item=item)
                self._local[server_run["runId"]] = run
                return run
            except ApiError as exc:
                if exc.code == "TASK_BUSY" and not self._stop.is_set():
                    time.sleep(10)  # 同账号占用/并发满，稍后再试
                    continue
                raise
        raise ApiError("TASK_BUSY", "本地账号占用超过 5 分钟，放弃执行", 409)

    def _finish_remote(self, run_id, status, result=None, error=None):
        self._post("/api/agent/finish", {
            "runId": run_id, "status": status, "result": result, "error": error,
        })

    def _report_finished(self):
        for run_id, run in list(self._local.items()):
            status = str(run.get("status") or "")
            if status not in TERMINAL:
                continue
            try:
                self._finish_remote(run_id, status, result=run.get("result"),
                                    error=run.get("error") or run.get("stopReason"))
            finally:
                self._local.pop(run_id, None)

    # ---------- 主循环 ----------

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="web-agent")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._once()
            except Exception as exc:  # 网络抖动不致命，下一轮再试
                self.status_text = "异常：%s" % exc
            self._stop.wait(load_settings()["pollSeconds"])

    def _once(self):
        settings = load_settings()
        if not settings["enabled"]:
            self.status_text = "已停用（web_agent.json enabled=false）"
            return
        if not license_gate.is_active():
            self.status_text = "授权未激活，暂停领取"
            return
        self._report_finished()
        self._post("/api/agent/heartbeat", {})
        data = self._post("/api/agent/claim", {})
        run = data.get("run")
        if not run:
            self.status_text = "在线，无待领任务"
            self.last_sync_at = time.strftime("%H:%M:%S")
            return
        self.status_text = "执行服务端任务 #%s（%s）" % (run.get("runId"), run.get("taskType"))
        try:
            self.execute(run)
        except Exception as exc:
            self._finish_remote(run["runId"], "failed", error=str(exc))
        self.last_sync_at = time.strftime("%H:%M:%S")
