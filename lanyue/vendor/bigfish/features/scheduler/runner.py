# -*- coding: utf-8 -*-
"""运行调度：选任务、加锁、起线程、记日志、维护最近运行。"""
import copy
import hashlib
import itertools
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta

from runtime_paths import data_path
import license_gate
from scheduler import catalog
from scheduler.adapters import ADAPTERS
from scheduler.store import TZ, Store, now_iso, validate_config

RUN_STATUS = ("queued", "running", "succeeded", "failed", "skipped", "cancelled", "uncertain")


class ApiError(Exception):
    def __init__(self, code, message, http_status=400, details=None, retryable=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = int(http_status)
        self.details = details
        self.retryable = retryable

    def to_dict(self):
        return {"code": self.code, "message": self.message, "details": self.details,
                "requestId": None, "retryable": self.retryable}


class RunContext:
    """给适配器的运行上下文：日志、进度、取消与配额缓存。"""

    def __init__(self, runner, run, item):
        self.runner = runner
        self.run = run
        self.item = item

    def log(self, message, level="info"):
        self.runner.append_log(self.run["runId"], message, level)

    def progress(self, percent=None, roundsDone=None, roundsTotal=None, message=None):
        value = self.run.setdefault("progress", {})
        if percent is not None:
            value["percent"] = max(0, min(100, int(percent)))
        if roundsDone is not None:
            value["roundsDone"] = int(roundsDone)
        if roundsTotal is not None:
            value["roundsTotal"] = int(roundsTotal)
        if message is not None:
            value["message"] = str(message)

    def cancelled(self):
        return self.runner.cancel_event(self.run["runId"]).is_set()

    def quota(self, role, data):
        """把适配器拿到的实时配额缓存起来，供 GET /quotas 使用。"""
        data = data or {}
        if data.get("used") is None or data.get("limit") is None:
            return
        account_id = ((self.item.get("accounts") or {}).get(role) or {}).get("accountId")
        if not account_id:
            return
        self.runner.cache_quota(str(account_id), role, data)


class Runner:
    def __init__(self, store=None, adapters=None):
        self.store = store or Store()
        self.adapters = adapters or ADAPTERS
        self.holder = None  # 由 webui 注入的常驻连接 holder；任务挂接登录用
        self.runs = self.store.load_runs()
        self.config = self.store.load_config()
        self.currents = []  # 并发运行中的 Run 列表；self.current 是兼容属性
        self.paused = False
        self.mode = "embedded"
        self.auto_start = False
        self.pid = os.getpid()
        self.started_at = now_iso()
        self._lock = threading.RLock()
        self._run_locks = {}
        self._cancel = {}
        self._quota = {}
        self.state = self.store.load_state()
        self._auto_thread = None
        self._auto_stop = threading.Event()
        self._reconcile_state()

    @property
    def current(self):
        """兼容字段：最近启动的运行；并发时用 self.currents 取全部。"""
        return self.currents[-1] if self.currents else None

    @staticmethod
    def _account_refs(item):
        """任务引用的全部账号 id（去重排序）；并发锁按账号互斥。"""
        ids = set()
        for ref in (item.get("accounts") or {}).values():
            if isinstance(ref, dict) and ref.get("accountId"):
                ids.add(str(ref.get("accountId")))
        return sorted(ids)

    def _reconcile_state(self):
        """服务重启后，用已落盘的运行记录补齐 lastRun，避免同一时段重复触发。"""
        for run in self.runs:
            key = run.get("scheduleKey")
            item_id = run.get("itemId")
            if key and item_id and run.get("trigger") == "schedule":
                self.state["lastRun"][str(item_id)] = key
        self.store.save_state(self.state)

    # ---------- 配置 ----------

    def refresh_config(self):
        self.config = self.store.load_config()
        return self.config

    def get_config(self):
        return self.refresh_config()

    def put_config(self, doc, expected_revision, device_id="local"):
        report = validate_config(doc, catalog.TASK_TYPES)
        if not report["valid"]:
            raise ApiError("CONFIG_INVALID", "配置校验失败", 422,
                           details={"issues": report["issues"]})
        saved = self.store.save_config(doc, expected_revision, device_id)
        self.config = saved
        return saved

    def validate(self, doc):
        return validate_config(doc, catalog.TASK_TYPES)

    # ---------- 运行 ----------

    def _find_item(self, payload):
        mode = str(payload.get("mode") or "item")
        queue_id = str(payload.get("queueId") or "")
        item_id = str(payload.get("itemId") or "")
        if mode not in ("next", "item"):
            raise ApiError("INVALID_MODE", "mode 须为 next 或 item")
        if mode == "item" and not item_id:
            raise ApiError("MISSING_ITEM", "mode=item 时必须给 itemId")
        for queue in self.config.get("queues") or []:
            if not queue.get("enabled", True):
                continue
            if queue_id and str(queue.get("id")) != queue_id:
                continue
            for item in queue.get("items") or []:
                if not item.get("enabled", True):
                    continue
                if mode == "item" and str(item.get("id")) != item_id:
                    continue
                return item, queue
        raise ApiError("ITEM_NOT_FOUND", "没有找到可执行的任务项", 404)

    @staticmethod
    def _require_license():
        try:
            license_gate.require_active()
        except license_gate.LicenseError as exc:
            raise ApiError("LICENSE_REQUIRED", str(exc), 403,
                           details={"license": exc.license}) from None

    def start_run(self, payload, device_id="local", schedule_key=None, inline_item=None):
        self._require_license()
        self.refresh_config()
        settings = self.config.get("settings") or {}
        if not settings.get("masterEnabled", True):
            raise ApiError("SCHEDULER_DISABLED", "调度总开关已关闭", 409)
        if inline_item is not None:
            # 联网代理（web_agent）直接带来的任务，不查本地配置
            item, queue = inline_item, {}
        else:
            item, queue = self._find_item(payload)
        spec = catalog.get(item.get("taskType")) or {}
        refs = self._account_refs(item)
        if refs:
            # 锁按账号（uid）互斥：同账号的任务排队，不同账号可并发
            lock_key = "acct:" + ":".join(refs)
        else:
            lock_key = str(item.get("lockKey") or "item:" + str(item.get("id")))
        with self._lock:
            max_concurrent = max(1, int(settings.get("maxConcurrentRuns") or 1))
            if len(self.currents) >= max_concurrent:
                raise ApiError("TASK_BUSY", "并发任务已达上限（%d 个）" % max_concurrent, 409)
            lock = self._run_locks.setdefault(lock_key, threading.Lock())
            if not lock.acquire(blocking=False):
                raise ApiError("TASK_BUSY", "同一账号正在运行，等它结束后再试", 409,
                               details={"lockKey": lock_key})
            run_id = "run_" + uuid.uuid4().hex[:12]
            run = {
                "runId": run_id,
                "queueId": str(queue.get("id") or ""),
                "itemId": str(item.get("id") or ""),
                "taskType": str(item.get("taskType") or ""),
                "displayName": str(item.get("displayName") or spec.get("displayName") or ""),
                "status": "running",
                "trigger": str(payload.get("trigger") or "manual"),
                "scheduleKey": schedule_key,
                "createdAt": now_iso(),
                "startedAt": now_iso(),
                "endedAt": None,
                "deviceId": str(device_id or "local"),
                "progress": {"percent": 0, "roundsDone": 0, "roundsTotal": 0},
                "result": None,
                "error": None,
                "stopReason": None,
            }
            self.currents.append(run)
            self.runs.append(run)
            self.store.save_runs(self.runs)
            event = threading.Event()
            self._cancel[run_id] = event
        self.append_log(run_id, "开始运行：%s（%s）" % (run["displayName"], run["taskType"]))
        thread = threading.Thread(target=self._execute, args=(run, item, lock), daemon=True,
                                  name="run-" + run_id)
        thread.start()
        return run

    # ---------- 多存档展开 ----------

    @staticmethod
    def _ref_slots(ref):
        """账号引用 → 槽位列表；兼容旧配置的单槽 slot 字段。"""
        if not isinstance(ref, dict):
            return [0]
        slots = ref.get("slots")
        if isinstance(slots, list) and slots:
            out = []
            for s in slots:
                try:
                    s = int(s)
                except (TypeError, ValueError):
                    continue
                if 0 <= s <= 7 and s not in out:
                    out.append(s)
            return out or [0]
        try:
            s = int(ref.get("slot", 0))
        except (TypeError, ValueError):
            s = 0
        return [s if 0 <= s <= 7 else 0]

    @staticmethod
    def _expand_units(item):
        """多存档任务按槽位组合展开成执行单元。

        每个单元给 ref 注入单槽 slot，适配器读 slot 的老约定不用改；
        双账号任务的每个角色各一个槽，组合结果只有一个单元。
        """
        accounts = item.get("accounts") or {}
        spec = catalog.get(item.get("taskType")) or {}
        role_keys = list(spec.get("accountRoles") or []) or list(accounts.keys())
        roles, slot_lists = [], []
        for role in role_keys:
            ref = accounts.get(role)
            roles.append(role)
            slot_lists.append(
                Runner._ref_slots(ref) if isinstance(ref, dict) and ref.get("accountId") else [0])
        if not roles:
            return [copy.deepcopy(item)]
        units = []
        for combo in itertools.product(*slot_lists):
            unit = copy.deepcopy(item)
            for role, slot in zip(roles, combo):
                ref = (unit.get("accounts") or {}).get(role)
                if isinstance(ref, dict):
                    ref["slot"] = int(slot)
            units.append(unit)
        return units

    @staticmethod
    def _unit_slots(unit):
        out = {}
        for role, ref in (unit.get("accounts") or {}).items():
            if isinstance(ref, dict) and ref.get("slot") is not None:
                out[str(role)] = int(ref.get("slot"))
        return out

    @staticmethod
    def _unit_slots_text(unit):
        slots = Runner._unit_slots(unit)
        if not slots:
            return ""
        return "（槽位 %s）" % "/".join(str(v) for v in sorted(slots.values()))

    def _execute(self, run, item, lock):
        try:
            adapter = self.adapters.get(str(item.get("taskType")))
            if adapter is None:
                raise ApiError("ADAPTER_NOT_FOUND", "没有实现该任务的适配器", 501)
            units = self._expand_units(item)
            total = len(units)
            unit_outcomes = []
            final = {"status": "succeeded"}
            first_failure = None
            last_outcome = None
            for i, unit in enumerate(units):
                if self.cancel_event(run["runId"]).is_set():
                    final = {"status": "cancelled", "stopReason": "cancelled"}
                    self.append_log(run["runId"], "已取消，后续存档不再执行", "warn")
                    break
                self._require_license()
                if total > 1:
                    run["progress"] = {"percent": int(i * 100 / total),
                                       "message": "第 %d/%d 个存档%s" % (
                                           i + 1, total, self._unit_slots_text(unit))}
                    self.append_log(run["runId"], "第 %d/%d 个存档开始%s" % (
                        i + 1, total, self._unit_slots_text(unit)))
                outcome = adapter.run(RunContext(self, run, unit), unit) or {}
                status = str(outcome.get("status") or "succeeded")
                if status not in RUN_STATUS:
                    status = "failed"
                last_outcome = dict(outcome)
                last_outcome["status"] = status
                unit_outcomes.append({"status": status, "slots": self._unit_slots(unit)})
                if total > 1:
                    self.append_log(run["runId"], "第 %d/%d 个存档结束：%s" % (
                        i + 1, total, {"queued": "排队", "running": "执行中", "succeeded": "成功",
                                       "failed": "失败", "skipped": "已跳过",
                                       "cancelled": "已取消", "uncertain": "待核对"}.get(status, status)))
                if status == "cancelled":
                    final = last_outcome
                    break
                if status == "failed" and first_failure is None:
                    first_failure = last_outcome
            if total == 1:
                # 单槽任务保持原行为：结果、停止原因、错误原样透出
                if last_outcome is not None:
                    final = last_outcome
            elif final.get("status") == "succeeded":
                if first_failure is not None:
                    final = {"status": "failed", "stopReason": "slot_failed",
                             "error": first_failure.get("error")}
                elif any(o["status"] == "uncertain" for o in unit_outcomes):
                    final = {"status": "uncertain", "stopReason": "partial_uncertain"}
                elif not any(o["status"] == "succeeded" for o in unit_outcomes):
                    final = {"status": "skipped", "stopReason": "all_skipped"}
            run["status"] = final.get("status") or "failed"
            run["result"] = final.get("result")
            if run["result"] is None and len(unit_outcomes) > 1:
                run["result"] = {"units": unit_outcomes}
            run["stopReason"] = final.get("stopReason")
            run["error"] = final.get("error")
        except ApiError as exc:
            run["status"] = "failed"
            run["stopReason"] = "license_required" if exc.code == "LICENSE_REQUIRED" else "failed"
            run["error"] = exc.to_dict()
            if exc.code == "LICENSE_REQUIRED":
                self.append_log(run["runId"], "授权不可用，后续存档不再执行：" + exc.message, "warn")
        except Exception as exc:
            run["status"] = "failed"
            run["stopReason"] = "failed"
            run["error"] = {"code": "RUN_FAILED", "message": str(exc),
                            "details": None, "requestId": None, "retryable": False}
        finally:
            run["endedAt"] = now_iso()
            if run["status"] == "succeeded":
                run["progress"]["percent"] = 100
            self.append_log(run["runId"], "运行结束：%s%s" % (
                run["status"], "（%s）" % run["stopReason"] if run.get("stopReason") else ""))
            self._finish_schedule(run)
            with self._lock:
                if run in self.currents:
                    self.currents.remove(run)
                self._cancel.pop(run["runId"], None)
                self.runs = self.runs[-200:]
                self.store.save_runs(self.runs)
            lock.release()

    def cancel(self, run_id):
        with self._lock:
            run = self._find_run(run_id)
            if run.get("status") != "running":
                raise ApiError("RUN_FINISHED", "运行已结束，不能取消", 409)
            event = self._cancel.get(run_id)
            if event is not None:
                event.set()
            run["cancelRequested"] = True
            self.append_log(run_id, "收到取消请求，等待当前轮结束", "warn")
            return run

    def _find_run(self, run_id):
        for run in self.runs:
            if str(run.get("runId")) == str(run_id):
                return run
        raise ApiError("RUN_NOT_FOUND", "运行记录不存在", 404)

    def get_run(self, run_id):
        return copy.deepcopy(self._find_run(run_id))

    def list_runs(self, status=None, task_type=None, limit=30, cursor=None):
        rows = list(reversed(self.runs))
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if task_type:
            rows = [r for r in rows if r.get("taskType") == task_type]
        if cursor:
            rows = [r for r in rows if str(r.get("runId")) < str(cursor)]
        limit = max(1, min(200, int(limit or 30)))
        return [copy.deepcopy(r) for r in rows[:limit]], (rows[limit - 1]["runId"] if len(rows) > limit else None)

    # ---------- 到点自动触发 ----------

    def start_auto(self, interval=20):
        with self._lock:
            if self._auto_thread is not None and self._auto_thread.is_alive():
                return False
            self._auto_stop.clear()
            self._auto_thread = threading.Thread(
                target=self._auto_loop, args=(max(5, int(interval)),),
                daemon=True, name="scheduler-auto")
            self._auto_thread.start()
            return True

    def stop_auto(self):
        self._auto_stop.set()
        with self._lock:
            thread, self._auto_thread = self._auto_thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)

    def _auto_loop(self, interval):
        while True:
            try:
                self.tick()
            except Exception as exc:
                print("[scheduler] 到点扫描失败：%s" % exc, flush=True)
            if self._auto_stop.wait(interval):
                break

    def tick(self, now=None):
        """扫一遍配置，把到点且未执行的任务全部启动。

        按账号互斥（同账号排队）、并发上限控制；返回最后一个启动的 Run 或 None。
        """
        if not license_gate.is_active():
            return None
        self.refresh_config()
        settings = self.config.get("settings") or {}
        if (not settings.get("masterEnabled", True)
                or not settings.get("autoRunEnabled", True)
                or self.paused):
            return None
        grace = int(settings.get("catchupGraceSeconds") or 600)
        now = now or datetime.now(TZ)
        due = []
        for queue in self.config.get("queues") or []:
            if not queue.get("enabled", True):
                continue
            for item in queue.get("items") or []:
                if not item.get("enabled", True):
                    continue
                occurrence = self._occurrence(item, now)
                if occurrence is None:
                    continue
                at, key = occurrence
                item_id = str(item.get("id"))
                if self.state["lastRun"].get(item_id) == key:
                    continue
                if self.state["skipped"].get(item_id) == key:
                    continue
                late = (now - at).total_seconds()
                if late < 0:
                    continue
                if late > grace:
                    # 超过补触发窗口：记跳过，避免每次扫描都重复判断
                    self.state["skipped"][item_id] = key
                    self.store.save_state(self.state)
                    continue
                due.append((at, key, item))
        due.sort(key=lambda row: row[0])
        with self._lock:
            running_items = {str(run.get("itemId")) for run in self.currents}
        started = None
        for at, key, item in due:
            if str(item.get("id")) in running_items:
                continue  # 上一轮触发的还在跑，结束时 lastRun 会落盘，不会重复
            try:
                started = self.start_run({"mode": "item", "itemId": item.get("id"),
                                          "trigger": "schedule"}, schedule_key=key)
            except ApiError as exc:
                if exc.code == "TASK_BUSY":
                    continue  # 同账号占用或并发满，等下一轮扫描再试
                raise
        return started

    @staticmethod
    def _occurrence(item, now):
        schedule = item.get("schedule") or {}
        days = schedule.get("daysOfWeek") or []
        sunday_index = (now.weekday() + 1) % 7
        if days and sunday_index not in days:
            return None
        try:
            hour, minute = [int(part) for part in str(schedule.get("time") or "").split(":")]
        except ValueError:
            return None
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        repeat = str(schedule.get("repeat") or "daily")
        key = "%s:%s:%sT%02d:%02d" % (repeat, item.get("id"), now.date().isoformat(), hour, minute)
        return at, key

    def _finish_schedule(self, run):
        if run.get("trigger") != "schedule":
            return
        key = run.get("scheduleKey")
        item_id = run.get("itemId")
        if not key or not item_id:
            return
        with self._lock:
            self.state["lastRun"][str(item_id)] = key
            if run.get("status") == "skipped":
                self.state["skipped"][str(item_id)] = key
            self.store.save_state(self.state)

    # ---------- 日志 ----------

    def append_log(self, run_id, message, level="info"):
        entry = {"seq": time.time_ns(), "at": now_iso(), "level": level, "message": str(message)}
        self.store.append_log(run_id, entry)

    def get_logs(self, run_id, cursor="0", limit=100):
        self._find_run(run_id)
        try:
            cursor_value = int(cursor or 0)
        except (TypeError, ValueError):
            cursor_value = 0
        return self.store.read_logs(run_id, cursor_value, max(1, min(500, int(limit or 100))))

    def cancel_event(self, run_id):
        with self._lock:
            event = self._cancel.get(run_id)
            if event is None:
                event = threading.Event()
                self._cancel[run_id] = event
            return event

    # ---------- 配额缓存 ----------

    def cache_quota(self, account_id, role, data):
        limit = int(data.get("limit"))
        used = int(data.get("used"))
        money = data.get("balance")
        key = "%s:%s:%s" % ("teacher_trial", account_id, role)
        self._quota[key] = {
            "taskType": "teacher_trial",
            "accountId": str(account_id),
            "role": role,
            "period": "weekly",
            "periodStart": None,
            "periodEnd": None,
            "timezone": "Asia/Shanghai",
            "resetSource": "server_time",
            "resetConfidence": "assumed",
            "used": used,
            "limit": limit,
            "remaining": max(0, limit - used),
            "balance": int(money) if money is not None else None,
            "counter": None,
            "refreshedAt": now_iso(),
        }

    def quotas(self, task_type=None, account_id=None):
        return [dict(item) for item in self._quota.values()
                if (not task_type or item["taskType"] == task_type)
                and (not account_id or item["accountId"] == account_id)]

    # ---------- 运行时状态 ----------

    def runtime_status(self):
        self.refresh_config()
        settings = self.config.get("settings") or {}
        if not settings.get("masterEnabled", True):
            state = "stopped"
        elif self.currents:
            state = "running"
        elif self.paused:
            state = "paused"
        else:
            state = "idle"
        return {
            "state": state,
            "serverTime": now_iso(),
            "revision": int(self.config.get("revision") or 1),
            "mode": self.mode,
            "pid": self.pid,
            "heartbeatAt": now_iso(),
            "autoStart": self.auto_start,
            "next": self._next_due(),
            "currentRuns": copy.deepcopy(self.currents),
            "currentRun": copy.deepcopy(self.current),
            "queuedRunCount": 0,
        }

    def _next_due(self):
        now = datetime.now(TZ)
        best = None
        for queue in self.config.get("queues") or []:
            if not queue.get("enabled", True):
                continue
            for item in queue.get("items") or []:
                if not item.get("enabled", True):
                    continue
                schedule = item.get("schedule") or {}
                try:
                    hour, minute = [int(x) for x in str(schedule.get("time") or "").split(":")]
                except ValueError:
                    continue
                days = schedule.get("daysOfWeek") or []
                repeat = str(schedule.get("repeat") or "daily")
                for delta in range(0, 15):
                    day = now.date() + timedelta(days=delta)
                    sunday_index = (day.weekday() + 1) % 7
                    if days and sunday_index not in days:
                        continue
                    at = datetime.combine(day, datetime.min.time(), tzinfo=TZ).replace(
                        hour=hour, minute=minute)
                    if at <= now:
                        continue
                    key = "%s:%s:%sT%02d:%02d" % (repeat, item.get("id"),
                                                  day.isoformat(), hour, minute)
                    if (self.state["lastRun"].get(str(item.get("id"))) == key
                            or self.state["skipped"].get(str(item.get("id"))) == key):
                        continue
                    candidate = {"itemId": item.get("id"), "queueId": queue.get("id"),
                                 "taskType": item.get("taskType"),
                                 "displayName": item.get("displayName")
                                 or (catalog.get(item.get("taskType")) or {}).get("displayName"),
                                 "at": at.isoformat(timespec="seconds"), "lateSeconds": 0}
                    if best is None or at < best[0]:
                        best = (at, candidate)
                    break
        return best[1] if best else None

    def control(self, action, cancel_running=False):
        action = str(action or "")
        if action in ("start", "resume"):
            self._require_license()
        if action == "pause":
            self.paused = True
            if cancel_running:
                for run in list(self.currents):
                    try:
                        self.cancel(run["runId"])
                    except ApiError:
                        pass
        elif action == "resume":
            self.paused = False
            self.start_auto()
        elif action == "start":
            self.paused = False
            self.start_auto()
        elif action == "stop":
            self.paused = True
            self.stop_auto()
        else:
            raise ApiError("INVALID_ACTION", "action 须为 start/pause/resume/stop")
        return self.runtime_status()

    # ---------- 账号列表 ----------

    def accounts(self):
        base = data_path("accounts")
        rows = []
        if not os.path.isdir(base):
            return rows
        for name in sorted(os.listdir(base)):
            if not name.lower().endswith(".json"):
                continue
            path = os.path.join(base, name)
            try:
                with open(path, encoding="utf-8") as stream:
                    account = json.load(stream)
            except (OSError, ValueError):
                continue
            if not isinstance(account, dict):
                continue
            uid = str(account.get("uid") or "")
            rows.append({
                "accountId": name[:-5],
                "displayName": str(account.get("username") or name[:-5]),
                "uid": (uid[:2] + "****" + uid[-2:]) if len(uid) > 4 else uid,
                "slots": list(range(8)),
                "hasCredentials": bool(account.get("cookies")),
                "lastValidatedAt": None,
            })
        return rows

    # ---------- 导入导出 ----------

    def export_bundle(self, include_refs=True, include_secrets=False):
        if include_secrets:
            raise ApiError("ACCOUNT_SECRETS_UNSUPPORTED", "本轮只导出账号引用，不导出 Cookie", 422)
        config = copy.deepcopy(self.refresh_config())
        if not include_refs:
            for queue in config.get("queues") or []:
                for item in queue.get("items") or []:
                    item.pop("accounts", None)
        bundle = {
            "schemaVersion": "scheduler.bundle.v1",
            "exportedAt": now_iso(),
            "sourceDeviceId": str(config.get("updatedByDeviceId") or "local"),
            "sourceRevision": int(config.get("revision") or 1),
            "config": config,
            "accounts": {"mode": "refs" if include_refs else "none"},
        }
        canonical = json.dumps(bundle, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        bundle["checksum"] = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return bundle

    def import_bundle(self, payload):
        bundle = payload.get("bundle") or {}
        mode = str(payload.get("mode") or "merge")
        dry_run = bool(payload.get("dryRun"))
        mappings = payload.get("accountMappings") or {}
        if mode not in ("replace", "merge"):
            raise ApiError("INVALID_MODE", "mode 须为 replace 或 merge", 422)
        if bundle.get("schemaVersion") != "scheduler.bundle.v1":
            raise ApiError("IMPORT_INVALID", "不是 scheduler.bundle.v1 配置包", 422)
        checksum = bundle.get("checksum")
        checksum_verified = False
        if checksum:
            body = {key: value for key, value in bundle.items() if key != "checksum"}
            canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            actual = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if actual != checksum:
                raise ApiError("IMPORT_INVALID", "checksum 校验失败", 422,
                               details={"expected": checksum, "actual": actual})
            checksum_verified = True
        imported = copy.deepcopy(bundle.get("config"))
        if not isinstance(imported, dict):
            raise ApiError("IMPORT_INVALID", "配置包缺少 config", 422)
        issues = []
        unresolved = []
        for queue in imported.get("queues") or []:
            for item in queue.get("items") or []:
                for role, ref in (item.get("accounts") or {}).items():
                    if not isinstance(ref, dict):
                        continue
                    source = str(ref.get("accountId") or "")
                    mapped = str(mappings.get(source) or source)
                    ref["accountId"] = mapped
                    if mapped and not os.path.isfile(os.path.join(data_path("accounts"), mapped + ".json")):
                        unresolved.append(mapped)
                        item["enabled"] = False
                        issues.append({"path": "queues.%s.items.%s.accounts.%s" %
                                             (queue.get("id"), item.get("id"), role),
                                       "code": "ACCOUNT_UNRESOLVED", "severity": "warning",
                                       "message": "本机没有账号 %s，该项已禁用" % mapped})
        report = self.validate(imported)
        issues.extend(report["issues"])
        valid = report["valid"]
        current = self.refresh_config()
        merged, summary = self._merge_config(current, imported, mode,
                                             bool(payload.get("keepLocalSettings")))
        if dry_run:
            return {"dryRun": True, "applied": False, "revision": None,
                    "summary": summary, "issues": issues,
                    "unresolvedAccountRefs": sorted(set(unresolved)),
                    "checksumVerified": checksum_verified}
        if not valid:
            raise ApiError("IMPORT_INVALID", "导入配置校验失败", 422, details={"issues": issues})
        saved = self.store.save_config(merged, current["revision"], "import")
        self.config = saved
        return {"dryRun": False, "applied": True, "revision": saved["revision"],
                "summary": summary, "issues": issues,
                "unresolvedAccountRefs": sorted(set(unresolved)),
                "checksumVerified": checksum_verified}

    @staticmethod
    def _merge_config(current, imported, mode, keep_local_settings):
        if mode == "replace":
            if keep_local_settings:
                imported = dict(imported)
                imported["settings"] = copy.deepcopy(current.get("settings"))
            items = sum(len(q.get("items") or []) for q in imported.get("queues") or [])
            return imported, {"queuesAdded": len(imported.get("queues") or []), "queuesUpdated": 0,
                              "queuesRemoved": 0, "itemsAdded": items,
                              "itemsUpdated": 0, "itemsRemoved": 0}
        merged = copy.deepcopy(current)
        if not keep_local_settings:
            merged["settings"] = copy.deepcopy(imported.get("settings") or merged.get("settings"))
        queues = {str(q.get("id")): q for q in merged.get("queues") or []}
        added = updated = items_added = items_updated = 0
        for queue in imported.get("queues") or []:
            qid = str(queue.get("id"))
            if qid not in queues:
                queues[qid] = copy.deepcopy(queue)
                added += 1
                items_added += len(queue.get("items") or [])
                continue
            target = queues[qid]
            updated += 1
            target["name"] = queue.get("name", target.get("name"))
            target["enabled"] = queue.get("enabled", target.get("enabled"))
            target["order"] = queue.get("order", target.get("order"))
            items = {str(i.get("id")): i for i in target.get("items") or []}
            for item in queue.get("items") or []:
                iid = str(item.get("id"))
                if iid in items:
                    items[iid].update(copy.deepcopy(item))
                    items_updated += 1
                else:
                    items[iid] = copy.deepcopy(item)
                    items_added += 1
            target["items"] = list(items.values())
        merged["queues"] = list(queues.values())
        return merged, {"queuesAdded": added, "queuesUpdated": updated, "queuesRemoved": 0,
                        "itemsAdded": items_added, "itemsUpdated": items_updated,
                        "itemsRemoved": 0}
