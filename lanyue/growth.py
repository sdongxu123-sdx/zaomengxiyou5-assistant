# -*- coding: utf-8 -*-
"""DSH 扩展：大肥鱼原版成长数据与法宝操作，单独状态空间。

只读直接调用原版数据层；法宝装备/卸下/普通材料升级在原版预检后各提交一次。
不接管或改写 Codex 的 original、任务或花园接口；不自动重复提交。
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import threading
import time
import uuid
import weakref
from datetime import datetime
from pathlib import Path

from .service import ConflictError, ValidationError, _ActiveAction
from .engine import redact_text
from .operation_logs import growth_log_label

PREFIX = "@@DSGROW@@"
WORKER = Path(__file__).resolve().with_name("bigfish_grow_worker.py")
FEATURES = {"petOverview": "灵宠一览", "gearAdvance": "一键打造", "heartOverview": "心法总览", "magicWeapon": "法宝",
            "monthlyCard": "月卡 / 善法堂", "activityWelfare": "活动福利",
            "featherBag": "羽毛背包", "runeBag": "灵符背包", "stove": "炼丹炉"}
_CONTROLLERS = weakref.WeakKeyDictionary()


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class _Controller:
    def __init__(self, bench):
        self.bench = bench
        self.record = None
        self.ctx = None
        self.cache = {}
        self.cache_scope = ""

    def _scope(self):
        try:
            return self.bench.accounts.active_scope()
        except Exception:
            return ""

    def state(self):
        scope = self._scope()
        rec = self.record if self.record is not None and self.record.get("scope") == scope else None
        public = copy.deepcopy(rec) if rec is not None else None
        if public is not None:
            public.pop("scope", None)
        cache = copy.deepcopy(self.cache) if scope and scope == self.cache_scope else {}
        return {"record": public, "cache": cache, "features": dict(FEATURES)}

    def _clear_ctx(self, ctx):
        b = self.bench
        if self.ctx is ctx:
            self.ctx = None
        if b._action_ctx is ctx:
            b._action_ctx = None

    def dispatch(self, req):
        b = self.bench
        if not isinstance(req, dict):
            raise ValidationError("请检查请求。")
        cmd = req.get("cmd")
        if cmd not in {"state", "poll", "read", "start", "stop"}:
            raise ValidationError("不支持的操作。")
        with b._lock:
            scope = self._scope()
            if cmd in {"state", "poll"}:
                return self.state()
            if cmd == "stop":
                rec = self.record
                if rec is None or rec.get("scope") != scope or req.get("id") != rec.get("id"):
                    raise ConflictError("没有找到当前存档的本次操作，请刷新后再试。")
                if rec.get("busy") and self.ctx is not None and self.ctx.token == rec["id"]:
                    self.ctx.cancel.set()
                    proc = getattr(self.ctx, "process", None)
                    if proc is not None and proc.poll() is None:
                        try:
                            proc.terminate()
                        except OSError:
                            pass
                return self.state()
            if not b.real_only or not scope:
                raise ConflictError("角色已切换，请重新连接当前账号与存档。")
            if req.get("scope") != scope:
                raise ConflictError("当前账号或存档已变化，请重新读取后再操作。")
            if self.record is not None and self.record.get("busy"):
                # 切换账号后，旧存档的只读查询不再属于眼前页面。取消它，
                # 避免旧进程占着唯一的读取位让新账号一直无法载入。
                if (self.record.get("scope") != scope and self.record.get("kind") == "read"
                        and self.ctx is not None and self.ctx.token == self.record.get("id")):
                    self.ctx.cancel.set()
                    old_proc = getattr(self.ctx, "process", None)
                    if old_proc is not None and old_proc.poll() is None:
                        try:
                            old_proc.terminate()
                        except OSError:
                            pass
                    raise ConflictError("账号或存档已切换，正在取消上一存档的读取；请稍候重新读取当前存档。")
                raise ConflictError("当前存档仍有查询或操作在执行，请等待完成或先停止。")
            feature = req.get("feature")
            if feature not in FEATURES:
                raise ValidationError("尚未接入这个养成项目。")
            if cmd == "read":
                params = {}
                action = ""
                label = "读取" + FEATURES[feature]
            else:
                if feature not in {"magicWeapon", "stove", "gearAdvance", "petOverview", "featherBag"}:
                    raise ValidationError("这个养成项目目前只提供真实存档查询，没有可提交的写操作。")
                if req.get("confirm") is not True:
                    raise ValidationError("请先核对并勾选确认本次真实操作。")
                if "acknowledge_unknown" in req and type(req.get("acknowledge_unknown")) is not bool:
                    raise ValidationError("请重新核对上次结果后再确认。")
                if self.record is not None and self.record.get("status") == "incomplete" and self.record.get("kind") == "action":
                    if req.get("acknowledge_unknown") is not True:
                        raise ConflictError("上次真实操作结果未确认，可能已经生效。请先重新读取或到游戏内核对；再次提交须明确确认。")
                raw = req.get("params")
                if not isinstance(raw, dict):
                    raise ValidationError("操作参数无效。")
                if feature in ("petOverview", "gearAdvance", "featherBag"):
                    from .forge import validate
                    try:
                        params = validate(feature, raw)
                    except ValueError as exc:
                        raise ValidationError(str(exc)) from exc
                    action = params["action"]
                    label = {"discard":"分解羽毛", "fight":"灵宠出战", "rest":"灵宠休息", "wash":"装备洗练", "advance":"装备进阶"}[action]
                    cache = self.cache.get(feature, {}).get("state", {})
                    if feature == "featherBag":
                        rows = cache.get("rows", [])
                    elif feature == "petOverview":
                        rows = cache.get("plan", {}).get("pets", [])
                    else:
                        rows = [x.get("forge", {}) for r in cache.get("roles", []) for x in r.get("parts", [])]
                    if self.cache_scope != scope or not any(x.get("stamp") == params["stamp"] for x in rows):
                        raise ConflictError("请重新读取当前存档并核对目标。")
                elif feature == "stove":
                    if set(raw) != {"action", "composeId", "count"}:
                        raise ValidationError("炼丹炉操作只接受配方、数量与操作类型，不接受其他字段。")
                    if raw.get("action") != "craft" or type(raw.get("count")) is not int or not 1 <= raw["count"] <= 99:
                        raise ValidationError("炼制次数应为 1 至 99 的整数。")
                    cid = raw.get("composeId")
                    if type(cid) is not int or not 0 < cid <= 999999999:
                        raise ValidationError("请从当前存档配方中选择一种丹药。")
                    action = "craft"
                    params = {"action": "craft", "composeId": cid, "count": raw["count"]}
                    label = "炼制 %d 次" % raw["count"]
                else:
                    action = raw.get("action")
                    if action not in {"equip", "unequip", "upgrade"}:
                        raise ValidationError("只支持装备、卸下与普通材料升级。")
                    entity = raw.get("entityId")
                    if not isinstance(entity, str) or not re.fullmatch(r"[0-9A-Za-z:_-]{1,64}", entity):
                        raise ValidationError("请先从当前存档选择一件法宝。")
                    params = {"action": action, "entityId": entity}
                    if action == "equip":
                        role = raw.get("role")
                        if type(role) is not int or role not in (0, 1):
                            raise ValidationError("请选择角色 1 或角色 2。")
                        params["role"] = role
                        label = "装备法宝到角色" + str(role + 1)
                    elif action == "unequip":
                        label = "卸下已装备法宝"
                    else:
                        password = raw.get("password", "")
                        if not isinstance(password, str) or len(password) > 128:
                            raise ValidationError("二级密码格式无效。")
                        params["password"] = password
                        label = "普通材料升级法宝"
            b._account_idle_locked("读取或操作角色养成")
            if not b._engine_status().get("ready"):
                raise ConflictError("游戏环境尚未就绪，请先核对当前账号和配置。")
            if cmd == "start" and action in {"advance", "wash", "discard", "upgrade"}:
                # Read the existing per-account protected vault only after a user's
                # explicit action confirmation; manual input takes precedence.
                # Never place the secret into the status record, plan or logs.
                from .secondary import for_action
                if not params.get("password"):
                    params["password"] = for_action(b, scope)
            token = "growth-" + uuid.uuid4().hex
            rec = {"id": token, "kind": "action" if cmd == "start" else "read", "feature": feature,
                   "label": FEATURES[feature] + (" · " + label if cmd == "start" else ""),
                   "action_label": label if cmd == "start" else "读取",
                   "scope": scope, "busy": True, "status": "starting",
                   "message": "正在准备连接游戏服务器…", "progress": "尚未连接。",
                   "options": {"action": action, "entityId": params.get("entityId"), "role": params.get("role"),
                               "composeId": params.get("composeId"), "count": params.get("count")},
                   "started_at": _now(), "ended_at": None}
            ctx = _ActiveAction(record={"id": token, "message": rec["message"]}, token=token)
            self.ctx = ctx
            self.record = rec
            if self.cache_scope and self.cache_scope != scope:
                self.cache.clear()
            self.cache_scope = scope
            b._action_ctx = ctx
            payload = {"slot": int(scope.rsplit(":", 1)[-1]), "feature": feature}
            if cmd == "start":
                if feature in ("petOverview", "gearAdvance", "featherBag"):
                    payload["verified"] = params
                payload.update(action=action)
                if "entityId" in params:
                    payload["entityId"] = params["entityId"]
                if "composeId" in params:
                    payload["composeId"] = params["composeId"]
                    payload["count"] = params["count"]
                if "role" in params:
                    payload["role"] = params["role"]
                if "password" in params and feature == "magicWeapon":
                    payload["password"] = params["password"]
            try:
                ctx.thread = threading.Thread(target=self._work, args=(ctx, payload, cmd == "start"), daemon=True)
                ctx.thread.start()
            except Exception:
                rec.update(busy=False, status="incomplete" if cmd == "start" else "failed", ended_at=_now(),
                           message="工作线程未能启动；没有发送游戏请求。")
                self._clear_ctx(ctx)
                raise
            return self.state()

    def _work(self, ctx, payload, is_action):
        b = self.bench
        rec = self.record
        proc = None
        result, error, saw_result = None, None, False
        try:
            engine = b.engine
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ZM5_", "ACCOUNT_"))}
            env.update(PYTHONPATH=os.pathsep.join([str(engine.app_dir), str(engine.deps_dir)]),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            proc = subprocess.Popen([engine.python_exe, "-u", str(WORKER)], env=env, cwd=str(b.storage.root),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            with b._lock:
                ctx.process = proc
                if ctx.cancel.is_set():
                    proc.terminate()
            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=False))
                proc.stdin.close()
            except OSError:
                pass
            for raw in proc.stdout:
                if not raw.startswith(PREFIX):
                    continue
                try:
                    message = json.loads(raw[len(PREFIX):])
                except Exception:
                    continue
                if not isinstance(message, dict):
                    continue
                if isinstance(message.get("progress"), str):
                    with b._lock:
                        progress = redact_text(message["progress"], 180)
                        if is_action and progress != rec["progress"]:
                            try:
                                b.storage.append_log("info", growth_log_label(rec["feature"]) + " · " +
                                                     rec["action_label"] + " · " + progress,
                                                     rec["id"], scope=rec["scope"], task_kind="other")
                            except Exception:
                                pass
                        rec["progress"] = progress
                        if rec["status"] == "starting":
                            rec["status"] = "running"
                            rec["message"] = "正在处理当前存档。"
                elif isinstance(message.get("result"), dict):
                    result = message["result"]
                    saw_result = True
                elif isinstance(message.get("error"), dict):
                    error = message["error"]
            proc.wait()
        except Exception as exc:
            error = {"message": "执行失败：" + str(exc)[:120], "uncertain": bool(is_action)}
        finally:
            if proc is not None:
                try:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                finally:
                    for stream in (proc.stdin, proc.stdout):
                        if stream is not None:
                            try:
                                stream.close()
                            except OSError:
                                pass
            with b._lock:
                now = _now()
                rec["ended_at"] = now
                rec["busy"] = False
                self._clear_ctx(ctx)
                current_scope = self._scope()
                # Preserve/rebuild data only when the worker actually verified the
                # result against the still-active save. Unknown or interrupted
                # writes invalidate old data but never get submitted again.
                if is_action:
                    self.cache.pop(rec["feature"], None)
                if ctx.cancel.is_set():
                    if is_action:
                        rec["status"] = "incomplete"
                        rec["message"] = "已请求停止本次真实操作。若请求或材料替换已提交，改动仍可能生效；请重新读取或到游戏核对，本入口不会自动重发。"
                    else:
                        rec["status"] = "stopped"
                        rec["message"] = "已停止本次只读查询，没有提交任何写操作。"
                elif is_action and not ctx.cancel.is_set():
                    if result is not None and result.get("ok") is True:
                        state = result.get("state")
                        if isinstance(state, dict) and current_scope == rec["scope"]:
                            rec["status"] = "done"
                            rec["message"] = str(result.get("message") or "游戏已接受操作，已回读核对。")[:240]
                            self.cache[rec["feature"]] = {"state": state, "at": now}
                        else:
                            rec["status"] = "incomplete"
                            rec["message"] = str(result.get("message") or "游戏接受了请求，但未取得当前存档的完整回读。")[:240]
                            if "不会自动重" not in rec["message"]:
                                rec["message"] += " 请重新读取核对，不会自动重发。"
                    elif result is not None and result.get("confirmed") is True:
                        rec["status"] = "failed"
                        rec["message"] = str(result.get("message") or "游戏明确拒绝本次操作。")[:240]
                        if isinstance(result.get("state"), dict) and current_scope == rec["scope"]:
                            self.cache[rec["feature"]] = {"state": result["state"], "at": now}
                    elif (error is not None and error.get("uncertain")) or (error is None and result is None):
                        rec["status"] = "incomplete"
                        rec["message"] = str((error or {}).get("message") or "操作结果未确认。").rstrip("。 ") + "。请重新读取或到游戏核对；不会自动重试。"
                    else:
                        rec["status"] = "failed"
                        rec["message"] = str((error or {}).get("message") or "本次执行未确认正常结束；没有证据表明已生效，请重新读取。")[:240]
                        fresh_state = (error or {}).get("state")
                        if isinstance(fresh_state, dict) and current_scope == rec["scope"]:
                            self.cache[rec["feature"]] = {"state": fresh_state, "at": now}
                            rec["message"] += " 已保留自动核对后的最新资料，可继续选择其他操作。"
                        rec["message"] += " 不会自动重发。"
                elif not is_action:
                    if (result is not None and result.get("ok") is True and isinstance(result.get("state"), dict)
                            and current_scope == rec["scope"]):
                        rec["status"] = "done"
                        rec["message"] = "已读取当前存档并整理最新进度。"
                        self.cache[rec["feature"]] = {"state": result["state"], "at": now}
                    else:
                        rec["status"] = "failed"
                        rec["message"] = str((error or {}).get("message") or "只读查询未取得完整结果，请重试。")[:240]
                try:
                    b.storage.append_log("info" if rec["status"] == "done" else "warn",
                                         growth_log_label(rec["feature"]) + " · " + rec["action_label"] +
                                         " · " + redact_text(rec["message"], 300),
                                         rec["id"], scope=rec["scope"],
                                         task_kind="failed" if rec["status"] in ("failed", "incomplete") else
                                         "pending" if rec["status"] == "stopped" else "other")
                except Exception:
                    pass


def dispatch(bench, req):
    controller = _CONTROLLERS.get(bench)
    if controller is None:
        controller = _Controller(bench)
        _CONTROLLERS[bench] = controller
    return controller.dispatch(req)
