# -*- coding: utf-8 -*-
"""调度配置与运行记录的本地存取。

配置文件：DATA_DIR/scheduler_data/config.json
运行记录：DATA_DIR/scheduler_data/runs.json（只保留最近 RUN_KEEP 条）
运行日志：DATA_DIR/scheduler_data/logs/<runId>.jsonl

单独放在 scheduler_data 下，避免和代码包 scheduler/ 目录同名混在一起。
写入统一走“临时文件 + os.replace”，避免界面/服务同时写时留下半个 JSON。
"""
import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone

from runtime_paths import data_path

SCHEMA_VERSION = "scheduler.config.v1"
RUN_KEEP = 200
# Asia/Shanghai 没有夏令时，固定 +08:00 比依赖本机时区更稳
TZ = timezone(timedelta(hours=8))
TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

DEFAULT_SETTINGS = {
    "masterEnabled": True,
    "autoRunEnabled": True,
    "timezone": "Asia/Shanghai",
    "catchupGraceSeconds": 600,
    "maxConcurrentRuns": 1,
    "logRetentionDays": 30,
    "syncEnabled": False,
}


class Conflict(Exception):
    """revision 与预期不一致。"""


class Invalid(Exception):
    """配置结构不合法。"""


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def default_config():
    return {
        "schemaVersion": SCHEMA_VERSION,
        "revision": 1,
        "updatedAt": now_iso(),
        "updatedByDeviceId": "local",
        "settings": dict(DEFAULT_SETTINGS),
        "queues": [],
    }


def etag_of(revision):
    return '"%d"' % int(revision)


class Store:
    def __init__(self, base=None):
        self.base = base or data_path("scheduler_data")
        self.config_path = os.path.join(self.base, "config.json")
        self.runs_path = os.path.join(self.base, "runs.json")
        self.state_path = os.path.join(self.base, "schedule_state.json")
        self.log_dir = os.path.join(self.base, "logs")
        self._lock = threading.RLock()

    # ---------- 通用读写 ----------

    def _read_json(self, path, fallback):
        try:
            with open(path, encoding="utf-8") as stream:
                return json.load(stream)
        except (OSError, ValueError):
            return fallback

    def _write_json(self, path, payload):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    # ---------- 配置 ----------

    def load_config(self):
        with self._lock:
            doc = self._read_json(self.config_path, None)
            if not isinstance(doc, dict) or doc.get("schemaVersion") != SCHEMA_VERSION:
                doc = default_config()
                self._write_json(self.config_path, doc)
                return doc
            doc.setdefault("revision", 1)
            doc.setdefault("settings", dict(DEFAULT_SETTINGS))
            doc.setdefault("queues", [])
            return doc

    def save_config(self, doc, expected_revision, device_id="local"):
        """整体替换配置；expected_revision 必须等于当前 revision。"""
        with self._lock:
            current = self.load_config()
            if int(expected_revision) != int(current["revision"]):
                raise Conflict(current)
            saved = dict(doc)
            saved["schemaVersion"] = SCHEMA_VERSION
            saved["revision"] = int(current["revision"]) + 1
            saved["updatedAt"] = now_iso()
            saved["updatedByDeviceId"] = str(device_id or "local")
            self._write_json(self.config_path, saved)
            return saved

    # ---------- 运行记录 ----------

    def load_runs(self):
        runs = self._read_json(self.runs_path, [])
        return runs if isinstance(runs, list) else []

    def save_runs(self, runs):
        with self._lock:
            self._write_json(self.runs_path, runs[-RUN_KEEP:])

    # ---------- 到点触发状态 ----------

    def load_state(self):
        data = self._read_json(self.state_path, {})
        if not isinstance(data, dict):
            return {"lastRun": {}, "skipped": {}}
        data.setdefault("lastRun", {})
        data.setdefault("skipped", {})
        return data

    def save_state(self, state):
        with self._lock:
            self._write_json(self.state_path, state)

    # ---------- 日志 ----------

    def log_path(self, run_id):
        return os.path.join(self.log_dir, "%s.jsonl" % run_id)

    def append_log(self, run_id, entry):
        os.makedirs(self.log_dir, exist_ok=True)
        with self._lock:
            with open(self.log_path(run_id), "a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def read_logs(self, run_id, cursor=0, limit=100):
        entries = []
        try:
            with open(self.log_path(run_id), encoding="utf-8") as stream:
                for line in stream:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if int(entry.get("seq", 0)) <= int(cursor):
                        continue
                    entries.append(entry)
                    if len(entries) >= int(limit):
                        break
        except OSError:
            return [], None
        next_cursor = entries[-1]["seq"] if entries else cursor
        return entries, str(next_cursor)


def validate_config(doc, task_types):
    """校验配置结构，返回 {valid, issues[]}。"""
    issues = []

    def add(path, code, message, severity="error"):
        issues.append({"path": path, "code": code, "severity": severity, "message": message})

    if not isinstance(doc, dict):
        add("$", "INVALID_TYPE", "配置必须是 JSON 对象")
        return {"valid": False, "issues": issues}
    if doc.get("schemaVersion") != SCHEMA_VERSION:
        add("schemaVersion", "INVALID_SCHEMA", "schemaVersion 必须是 " + SCHEMA_VERSION)
    settings = doc.get("settings")
    if not isinstance(settings, dict):
        add("settings", "INVALID_TYPE", "settings 必须是对象")
    else:
        for key in ("masterEnabled", "autoRunEnabled", "timezone"):
            if key not in settings:
                add("settings." + key, "MISSING_FIELD", "缺少必填字段 " + key)
        try:
            if not 1 <= int(settings.get("maxConcurrentRuns", 1)) <= 8:
                add("settings.maxConcurrentRuns", "OUT_OF_RANGE", "maxConcurrentRuns 须在 1～8")
        except (TypeError, ValueError):
            add("settings.maxConcurrentRuns", "INVALID_TYPE", "maxConcurrentRuns 必须是整数")

    queues = doc.get("queues")
    if not isinstance(queues, list):
        add("queues", "INVALID_TYPE", "queues 必须是数组")
        return {"valid": False, "issues": issues}

    queue_ids = set()
    item_ids = set()
    for qi, queue in enumerate(queues):
        qpath = "queues[%d]" % qi
        if not isinstance(queue, dict):
            add(qpath, "INVALID_TYPE", "队列必须是对象")
            continue
        qid = str(queue.get("id") or "")
        if not qid:
            add(qpath + ".id", "MISSING_FIELD", "缺少队列 id")
        elif qid in queue_ids:
            add(qpath + ".id", "DUPLICATE_ID", "队列 id 重复：" + qid)
        queue_ids.add(qid)
        for key in ("name", "enabled", "order", "items"):
            if key not in queue:
                add(qpath + "." + key, "MISSING_FIELD", "缺少必填字段 " + key)
        items = queue.get("items")
        if not isinstance(items, list):
            add(qpath + ".items", "INVALID_TYPE", "items 必须是数组")
            continue
        for ii, item in enumerate(items):
            ipath = "%s.items[%d]" % (qpath, ii)
            if not isinstance(item, dict):
                add(ipath, "INVALID_TYPE", "任务项必须是对象")
                continue
            iid = str(item.get("id") or "")
            if not iid:
                add(ipath + ".id", "MISSING_FIELD", "缺少任务项 id")
            elif iid in item_ids:
                add(ipath + ".id", "DUPLICATE_ID", "任务项 id 重复：" + iid)
            item_ids.add(iid)
            task_type = str(item.get("taskType") or "")
            spec = task_types.get(task_type)
            if spec is None:
                add(ipath + ".taskType", "UNKNOWN_TASK_TYPE", "未知任务类型：" + task_type)
            if not isinstance(item.get("params", {}), dict):
                add(ipath + ".params", "INVALID_TYPE", "params 必须是对象")
            schedule = item.get("schedule")
            if not isinstance(schedule, dict):
                add(ipath + ".schedule", "INVALID_TYPE", "schedule 必须是对象")
                continue
            if schedule.get("repeat") not in ("daily", "weekly", "custom"):
                add(ipath + ".schedule.repeat", "OUT_OF_RANGE", "repeat 须为 daily/weekly/custom")
            if not TIME_RE.match(str(schedule.get("time") or "")):
                add(ipath + ".schedule.time", "INVALID_TIME", "time 必须是 HH:MM")
            days = schedule.get("daysOfWeek")
            if not isinstance(days, list) or not days:
                add(ipath + ".schedule.daysOfWeek", "MISSING_FIELD", "daysOfWeek 不能为空")
            else:
                for day in days:
                    if not isinstance(day, int) or not 0 <= day <= 6:
                        add(ipath + ".schedule.daysOfWeek", "OUT_OF_RANGE", "daysOfWeek 取值须为 0～6")
                        break
            if task_type == "teacher_trial":
                params = item.get("params") or {}
                if params.get("role") not in ("teacher", "student"):
                    add(ipath + ".params.role", "OUT_OF_RANGE",
                        "teacher_trial 的 params.role 须为 teacher 或 student")
            accounts = item.get("accounts")
            if spec:
                if not isinstance(accounts, dict):
                    add(ipath + ".accounts", "INVALID_TYPE", "accounts 必须是对象")
                else:
                    roles = spec.get("accountRoles") or []
                    # 单账号玩法允许多选存档（slots 数组），双账号玩法每角色固定一个槽
                    single_role = len(roles) <= 1
                    for role in roles:
                        ref = accounts.get(role)
                        if not isinstance(ref, dict) or not ref.get("accountId"):
                            add("%s.accounts.%s" % (ipath, role), "MISSING_ACCOUNT",
                                "任务需要绑定账号角色 %s" % role)
                            continue
                        slots = ref.get("slots")
                        if slots is not None:
                            if not isinstance(slots, list) or not slots:
                                add("%s.accounts.%s.slots" % (ipath, role), "INVALID_TYPE",
                                    "slots 必须是非空数组")
                                continue
                            for s in slots:
                                if not isinstance(s, int) or not 0 <= s <= 7:
                                    add("%s.accounts.%s.slots" % (ipath, role), "OUT_OF_RANGE",
                                        "slots 取值须为 0～7 的整数")
                                    break
                            if not single_role and len(slots) != 1:
                                add("%s.accounts.%s.slots" % (ipath, role), "OUT_OF_RANGE",
                                    "双账号任务每个角色只能选一个存档")
                        elif not isinstance(ref.get("slot"), int) or not 0 <= ref.get("slot") <= 7:
                            add("%s.accounts.%s.slot" % (ipath, role), "OUT_OF_RANGE",
                                "slot 取值须为 0～7 的整数")

    return {"valid": not any(i["severity"] == "error" for i in issues), "issues": issues}
