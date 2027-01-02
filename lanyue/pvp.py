"""DSH 模块：把原版工具箱的竞技战斗接到蓝白工作台。

只增加本模块自己的接口状态；不改动原版脚本、刷图、日常或 Codex 的
original 桥。真实写操作只由原版脚本向游戏服务器提交所选伤害策略，
不把「请求被接受或脚本正常退出」说成奖励到账。
"""
from __future__ import annotations

import copy
import json
import math
import os
import subprocess
import tempfile
import threading
import time
import uuid
import weakref
from datetime import datetime
from pathlib import Path

from .service import ConflictError, ValidationError, _ActiveAction
from .engine import LegacyEngine
from engine.core.lanyue_boss_telemetry import empty as empty_telemetry, clean_patch as clean_telemetry
from engine.core.lanyue_boss_live_control import FILE_ENV,TOKEN_ENV,FIELDS as LIVE_FIELDS,clean_state as clean_live,numeric as live_number

PREFIX = "@@DSPVP@@"
WORKER = Path(__file__).resolve().with_name("pvp_original.py")
LABELS = {"world": "世界BOSS", "union": "联盟BOSS", "duel": "斗神大会", "brawl": "灵宠乱斗"}
KINDS = tuple(LABELS)
_CONTROLLERS = weakref.WeakKeyDictionary()


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _meta():
    path = Path(__file__).resolve().parent.parent / "engine" / "core" / "boss_catalog.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        world = [{"id": int(x["id"]), "name": str(x["name"])[:40]} for x in raw["world"]]
        union = [{"level": int(x["level"]), "hp": int(x["hpMax"])} for x in raw["union"]]
        if not world or not union:
            raise ValueError
        return {"world": world, "union": union}
    except (OSError, ValueError, KeyError, TypeError):
        # The UI can still accept a numeric world boss id; it never invents a roster.
        return {"world": [], "union": []}


def _number(value, label, *, integer=False, low=None, high=None, allow_empty=False):
    if value in (None, "") and allow_empty:
        return None
    if isinstance(value, bool):
        raise ValidationError("请填写有效的%s。" % label)
    try:
        number = int(value) if integer else float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValidationError("请填写有效的%s。" % label) from None
    if integer and isinstance(value, float):
        raise ValidationError("请填写有效的%s。" % label)
    if isinstance(value, str) and integer:
        try:
            if str(int(value)) != value.strip():
                raise ValueError
        except ValueError:
            raise ValidationError("请填写整数%s。" % label) from None
    if not integer and not math.isfinite(number):
        raise ValidationError("%s须为有限数值。" % label)
    if low is not None and number < low:
        raise ValidationError("%s不能小于%s。" % (label, low))
    if high is not None and number > high:
        raise ValidationError("%s不能大于%s。" % (label, high))
    return number


def _flag(params, key, default):
    value = params.get(key, default)
    if type(value) is not bool:
        raise ValidationError("选项格式无效：%s。" % key)
    return value


def _choice(params, key, choices, default):
    value = params.get(key, default)
    if not isinstance(value,str) or value not in choices:
        raise ValidationError("请选择有效的%s。" % key)
    return value


def _max_seconds(params):
    seconds = _number(params.get("max_seconds",0), "最长等待秒数", integer=True, low=0, high=1800)
    if seconds and seconds<60:
        raise ValidationError("最长等待至少 60 秒；0 表示自动。")
    return seconds

def _fmt(number):
    return format(number, ".15g")


def build_job(kind, params):
    """Translate validated UI options into the original desktop GUI's argv.

    No caller-controlled command, module name, account path or slot is accepted.
    Defaults mirror the existing toolbox instead of inventing new strategies.
    """
    if not isinstance(params, dict):
        raise ValidationError("请检查战斗选项。")
    if kind == "world":
        boss = _number(params.get("boss_id", 0), "目标 BOSS", integer=True, low=0, high=2147483647)
        mode = _choice(params, "damage_mode", {"model", "custom", "fixed"}, "model")
        dps = _number(params.get("expected_dps", 300000), "每秒期望伤害", low=0.000001, high=1e15)
        fixed = _number(params.get("fixed_damage"), "每包固定伤害", integer=True, low=1, high=2147483647) if mode == "fixed" else None
        target = _number(params.get("target_percent", 5.05), "目标占比", low=0.000001, high=100)
        auto = _flag(params, "auto_boss", True)
        attack = _flag(params, "attack_target", True)
        idle = _flag(params, "idle_mode", False)
        argv = ["--boss-id", str(boss), "--target-percent", _fmt(target)]
        if mode != "fixed":
            argv[2:2] = ["--expected-dps", _fmt(dps)]
        max_seconds = _max_seconds(params)
        if max_seconds:
            argv += ["--max-seconds", str(max_seconds), "--cap-wait"]
        if mode == "custom":
            argv.append("--mock-damage")
        if mode == "fixed":
            argv += ["--mock-damage", "--fixed-damage", str(fixed)]
        if auto:
            argv.append("--auto-boss")
        if not attack:
            argv.append("--no-target")
        if idle:
            argv.append("--idle-mode")
        summary = {"boss_id": boss, "damage_mode": mode, "expected_dps": dps, "fixed_damage": fixed, "target_percent": target,
                   "auto_boss": auto, "attack_target": attack, "idle_mode": idle, "max_seconds":max_seconds}
    elif kind == "union":
        mode = _choice(params, "damage_mode", {"model", "custom", "fixed"}, "model")
        dps = _number(params.get("expected_dps"), "每秒期望伤害", low=0.000001, high=1e15, allow_empty=True)
        fixed = _number(params.get("fixed_damage"), "每包固定伤害", integer=True, low=1, high=2147483647) if mode == "fixed" else None
        target = _number(params.get("target_percent", 0.2), "目标占比", low=0.000001, high=100)
        attack = _flag(params, "attack_target", True)
        idle = _flag(params, "idle_mode", False)
        # The desktop GUI always lets the game detect the current union tier.
        argv = ["--level", "0", "--target-percent", _fmt(target)]
        if dps is not None:
            argv += ["--expected-dps", _fmt(dps)]
        max_seconds = _max_seconds(params)
        if max_seconds:
            argv += ["--max-seconds", str(max_seconds), "--cap-wait"]
        if mode == "custom":
            argv.append("--mock-damage")
        if mode == "fixed":
            argv += ["--mock-damage", "--fixed-damage", str(fixed)]
        if not attack:
            argv.append("--no-target")
        if idle:
            argv.append("--idle-mode")
        summary = {"damage_mode": mode, "expected_dps": dps, "fixed_damage": fixed, "target_percent": target,
                   "attack_target": attack, "idle_mode": idle, "max_seconds":max_seconds}
    elif kind == "duel":
        matches = _number(params.get("matches", 7), "匹配场数", integer=True, low=1, high=200)
        human = _choice(params, "human", {"surrender", "wait", "instant", "hybrid"}, "surrender")
        robot = _choice(params, "robot", {"lose", "win"}, "lose")
        argv = ["--matches", str(matches)]
        argv += {"surrender": ["--surrender"], "wait": [], "instant": ["--instant-fail"],
                 "hybrid": ["--model-fail"]}[human]
        robot_streak = _number(params.get("robot_streak",7),"机器人连败停止场数",integer=True,low=1,high=7)
        if robot == "lose":
            argv += ["--robot-fail", "--robot-streak", str(robot_streak)]
        summary = {"matches": matches, "human": human, "robot": robot, "robot_streak":robot_streak}
    elif kind == "brawl":
        matches = _number(params.get("matches", 4), "匹配场数", integer=True, low=1, high=200)
        human = _choice(params, "human", {"escape_load", "escape_match", "robot_only", "normal"}, "escape_load")
        robot = _choice(params, "robot", {"lose", "win"}, "lose")
        argv = ["--matches", str(matches)]
        escape_limit = _number(params.get("escape_limit",3),"停止前逃跑上限",integer=True,low=1,high=3)
        robot_fail_streak = _number(params.get("robot_fail_streak",4),"机器人连败停止场数",integer=True,low=1,high=4)
        if human == "escape_load":
            argv += ["--human-escape-load", "--escape-limit", str(escape_limit)]
        elif human == "escape_match":
            argv += ["--human-escape", "--escape-limit", str(escape_limit)]
        elif human == "robot_only":
            argv += ["--robot-only"]
        if robot == "lose":
            argv += ["--robot-fail", "--robot-fail-streak", str(robot_fail_streak)]
        elif robot == "win":
            argv += ["--robot-win"]
        summary = {"matches": matches, "human": human, "robot": robot, "escape_limit":escape_limit, "robot_fail_streak":robot_fail_streak}
    else:
        raise ValidationError("暂不支持这种战斗。")
    return argv, summary


from .operation_logs import log_operation


class _Controller:
    def __init__(self, bench):
        self.bench = bench
        self.record = None
        self.ctx = None
        self.meta = None

    def state(self, scope):
        rec = self.record
        if rec is not None and scope and rec.get("scope") == scope:
            public = copy.deepcopy(rec)
        else:
            public = None
        if public is not None:
            public.pop("scope", None)
        return {"record": public, "labels": dict(LABELS), "meta": self.controller_meta(),
                "scope":scope if scope==self.bench.storage.current_scope() else None,
                "configs":self.bench.storage.pvp_preferences(scope)}

    def controller_meta(self):
        if self.meta is None:
            self.meta = _meta()
        return self.meta

    def dispatch(self, req):
        b = self.bench
        if not isinstance(req, dict):
            raise ValidationError("请检查请求。")
        cmd = req.get("cmd")
        if cmd not in {"state", "poll", "start", "stop", "save", "adjust"}:
            raise ValidationError("不支持的操作。")
        with b._lock:
            try:
                scope = b.accounts.active_scope()
            except Exception:
                scope = ""
            if cmd in {"state", "poll"}:
                return self.state(scope)
            if cmd == "stop":
                rec = self.record
                if rec is None or rec.get("scope") != scope or req.get("id") != rec.get("id"):
                    raise ConflictError("没有找到当前存档的这次战斗，请刷新后再试。")
                if rec.get("busy") and self.ctx is not None and self.ctx.token == rec["id"] and not self.ctx.cancel.is_set():
                    self.ctx.cancel.set()
                    rec.update(stop_requested=True,message="已请求停止，正在结束原版战斗进程。")
                    proc = getattr(self.ctx, "process", None)
                    if proc is not None and proc.poll() is None:
                        threading.Thread(target=LegacyEngine._terminate,args=(proc,),daemon=True).start()
                return self.state(scope)
            if cmd=="adjust":
                rec=self.record;ctx=self.ctx
                control=(rec or {}).get("live_control") or {}
                if (not rec or rec.get("kind") not in ("world","union") or not rec.get("busy") or not ctx
                        or ctx.cancel.is_set() or not scope or scope!=b.storage.current_scope()
                        or rec.get("scope")!=scope or req.get("scope")!=scope or req.get("id")!=rec.get("id")):
                    raise ConflictError("本次房间执行已结束或存档变化，不能调整。")
                if req.get("confirm") is not True:
                    raise ValidationError("请先明确应用本次输出调整。")
                if not getattr(ctx,"live_control_path",None) or not getattr(ctx,"process",None) or ctx.process.poll() is not None:
                    raise ConflictError("本次运行尚未进入可调整状态。")
                revision=req.get("revision")
                if type(revision) is not int or revision!=control.get("revision") or control.get("pending"):
                    raise ConflictError("输出设置已变化或仍等待引擎回执，请刷新后再调整。")
                params=req.get("params");available=control.get("available") or {}
                if not isinstance(params,dict) or not params or not set(params)<=set(LIVE_FIELDS):
                    raise ValidationError("请填写本次可实时调整的参数。")
                for key,value in params.items():
                    field=available.get(key)
                    if not isinstance(field,dict) or not live_number(value,field["max"]):
                        raise ValidationError("该参数当前不能调整或超过本次已确认范围。")
                next_revision=revision+1
                path=ctx.live_control_path
                temp=path.with_suffix(".tmp")
                try:
                    temp.write_text(json.dumps({"token":ctx.token,"revision":next_revision,"params":params},allow_nan=False),encoding="utf8")
                    os.replace(temp,path)
                except OSError:
                    raise ConflictError("本次调整未交给引擎，请稍后重新核对。") from None
                control.update(pending=True,status="pending",message="调整已交给当前执行，等待引擎确认生效。")
                ctx.live_pending_revision=next_revision
                return self.state(scope)
            if cmd=="save":
                if not scope or scope!=b.storage.current_scope() or req.get("scope")!=scope:
                    raise ConflictError("当前账号或存档已变化，请重新读取设置。")
                if self.record is not None and self.record.get("busy"):
                    raise ConflictError("执行期间不能修改本次设置。")
                b._account_idle_locked("保存挂机对战设置")
                kind=req.get("kind")
                _,summary=build_job(kind,req.get("params"))
                b.storage.save_pvp_preferences(scope,kind,summary)
                return self.state(scope)
            # ---- start: real write, only after normal workbench guards ----
            if not b.real_only or not scope or scope != b.storage.current_scope():
                raise ConflictError("角色已切换，请重新读取后再确认。")
            if req.get("scope") != scope:
                raise ConflictError("当前账号或存档已变化，请重新打开确认。")
            if self.record is not None and self.record.get("busy"):
                raise ConflictError("原版战斗仍在进行，请等待结束或先停止。")
            if req.get("confirm") is not True:
                raise ValidationError("请先核对并确认本次真实执行。")
            kind = req.get("kind")
            if kind not in LABELS:
                raise ValidationError("暂不支持这种战斗。")
            if "acknowledge_unknown" in req and type(req.get("acknowledge_unknown")) is not bool:
                raise ValidationError("请重新核对上次结果后再确认。")
            if self.record is not None and self.record.get("status") == "incomplete":
                if req.get("acknowledge_unknown") is not True:
                    raise ConflictError("上次执行未确认完成，可能已有部分操作生效。请先到游戏内核对；再次提交须明确确认。")
            argv, summary = build_job(kind, req.get("params"))
            b._account_idle_locked("运行原版组队战斗")
            if not b._engine_status().get("ready"):
                raise ConflictError("游戏环境尚未就绪，请先核对当前账号和配置。")
            b.storage.save_pvp_preferences(scope,kind,summary)
            token = "pvp-" + uuid.uuid4().hex
            rec = {"id": token, "kind": kind, "label": LABELS[kind], "scope": scope,
                   "busy": True, "status": "starting", "message": "正在准备连接游戏服务器…",
                   "progress": "尚未连接。", "options": summary, "started_at": _now(), "ended_at": None}
            if kind in {"world","union"}:
                rec["telemetry"]=empty_telemetry()
                rec["live_control"]={"available":{k:None for k in LIVE_FIELDS},"current":{k:None for k in LIVE_FIELDS},"revision":0,"pending":False,"mode":"unavailable","status":"waiting","message":"等待进入房间并确认当前实际输出方式。","updated_at":None}
            ctx = _ActiveAction(record={"id": token, "message": rec["message"]}, token=token)
            self.ctx = ctx
            self.record = rec
            b._action_ctx = ctx
            log_operation(b.storage, rec, LABELS[kind], "开始处理本次已确认战斗。")
            try:
                ctx.thread = threading.Thread(target=self._work, args=(ctx, kind, argv), daemon=True)
                ctx.thread.start()
            except Exception:
                rec.update(busy=False, status="incomplete", ended_at=_now(),
                           message="工作线程未能启动；没有发送战斗请求。")
                log_operation(b.storage, rec, LABELS[kind], rec["message"], level="warn", task_kind="pending")
                self.ctx = None
                if b._action_ctx is ctx:
                    b._action_ctx = None
                raise
            return self.state(scope)

    def _work(self, ctx, kind, argv):
        b = self.bench
        rec = self.record
        proc = None
        terminal = None
        command_sent = False
        try:
            engine = b.engine
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ZM5_", "ACCOUNT_")) and k.upper() not in (FILE_ENV,TOKEN_ENV)}
            env.update(PYTHONPATH=os.pathsep.join([str(engine.app_dir), str(engine.deps_dir)]),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            with tempfile.TemporaryDirectory(prefix="ds-pvp-", dir=b.storage.root) as folder:
                if kind in {"world","union"}:
                    with b._lock:
                        ctx.live_control_path=Path(folder)/"live-boss-control.json"
                        env.update({FILE_ENV:str(ctx.live_control_path),TOKEN_ENV:ctx.token})
                if ctx.cancel.is_set():
                    return
                proc = subprocess.Popen(
                    [engine.python_exe, "-u", str(WORKER)],
                    env=env, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                with b._lock:
                    ctx.process = proc
                    if ctx.cancel.is_set():
                        return  # The worker has not received any battle command.
                    with proc.stdin:
                        command_sent = True  # A partially written command may still have taken effect.
                        proc.stdin.write(json.dumps({"kind": kind, "argv": argv}, ensure_ascii=True) + "\n")
                with proc.stdout:
                    for line in proc.stdout:
                        if not line.startswith(PREFIX):
                            continue
                        try:
                            msg = json.loads(line[len(PREFIX):])
                        except (ValueError, TypeError):
                            continue
                        if not isinstance(msg, dict):
                            continue
                        if isinstance(msg.get("progress"), str):
                            with b._lock:
                                text = msg["progress"][:160]
                                if rec["progress"]!=text:
                                    log_operation(b.storage, rec, LABELS[kind], text)
                                rec["progress"] = text
                                if not ctx.cancel.is_set():rec["message"] = rec["progress"]
                                if rec["status"] == "starting":
                                    rec["status"] = "running"
                        elif kind in {"world","union"} and isinstance(msg.get("telemetry"),dict):
                            patch=clean_telemetry(msg["telemetry"])
                            if patch:
                                with b._lock:
                                    tm=rec["telemetry"];now=_now()
                                    # Invalid/missing snapshots are ignored. Never invent zero HP.
                                    hp=patch.get("hp",tm["hp"]);mx=patch.get("hp_max",tm["hp_max"])
                                    if hp is not None and mx is not None and hp>mx:
                                        patch.pop("hp",None);patch.pop("hp_max",None)
                                    if tm.get("self_percent_source")=="self" and patch.get("self_percent_source")=="rank":
                                        patch.pop("self_percent",None);patch.pop("self_percent_source",None)
                                    if patch:
                                        tm.update(patch,updated_at=now)
                                        if "hp" in patch or "hp_max" in patch:tm["health_at"]=now
                                        if "self_hit" in patch:tm["self_at"]=now
                                        if "self_percent" in patch:tm["self_percent_at"]=now
                                        if "player_count" in patch:tm["count_at"]=now
                                        if "rankings" in patch:tm["rankings_at"]=now
                        elif kind in {"world","union"} and isinstance(msg.get("live_control"),dict):
                            live=clean_live(msg["live_control"])
                            if live is not None:
                                with b._lock:
                                    old=rec["live_control"];rev=live["revision"]
                                    pending=getattr(ctx,"live_pending_revision",None)
                                    bounds=live["available"];opts=rec["options"]
                                    valid=True
                                    for key in LIVE_FIELDS:
                                        field=bounds[key];limit=opts.get(key)
                                        if field is not None and ((limit is not None and field["max"]>limit)
                                                or (key=="target_percent" and (not opts.get("attack_target") or not opts.get("idle_mode")))):
                                            valid=False
                                    if valid and rev>=old["revision"] and (rev==old["revision"] or rev==pending):
                                        # A same-revision lock update may arrive just as a new
                                        # instruction is queued. Keep it pending until exact ACK.
                                        awaiting=pending is not None and rev!=pending
                                        if pending==rev:ctx.live_pending_revision=None
                                        reason=live.pop("reason")
                                        description={"initial":"已确认本次实际输出方式。可调参数不得超过开始时确认的上限。",
                                            "applied":"当前执行已确认生效；不影响已保存设置。",
                                            "idle":"当前已进入挂机，不能恢复主动攻击。",
                                            "invalid":"引擎未应用本次调整，保留原设置。",
                                            "no_live_fields":"当前输出方式没有可即时修改的参数。",
                                            "target_closed":"当前目标已结束，不能恢复攻击。"}[reason]
                                        if awaiting:description="调整已交给当前执行，等待引擎确认生效。"
                                        old.update(live,pending=awaiting,message=description,updated_at=_now())
                                        if awaiting:old["status"]="pending"
                        elif isinstance(msg.get("terminal"), dict):
                            terminal = msg["terminal"]
                proc.wait()
        except Exception:
            terminal = None
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:
                    pass
            if proc is not None:
                for stream in (proc.stdin, proc.stdout):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass
            with b._lock:
                code = terminal.get("code") if isinstance(terminal, dict) else None
                hint = terminal.get("reason") if isinstance(terminal, dict) and isinstance(terminal.get("reason"), str) else ""
                hint = hint[:160]
                if ctx.cancel.is_set():
                    status = "stopped"
                    message = ("已停止原版进程。已产生的场次、伤害或奖励可能仍然生效，请到游戏内核对；不会自动重开。"
                               if command_sent else "已在发送战斗命令前停止；本次没有启动游戏对战，不会自动重开。")
                elif code == 0:
                    status = "done"
                    if kind in {"world", "union"}:
                        message = "原版脚本报告本次结算成功并已退出；奖励与次数以游戏内记录为准。"
                    else:
                        message = "原版脚本流程已正常结束；实际匹配场次、失败结算与奖励以游戏内记录为准。"
                    if hint:
                        message = hint + " 实际结果以游戏内记录为准。"
                else:
                    status = "incomplete"
                    message = ((hint.rstrip("。 ") + "。可能已有部分场次、伤害或奖励生效，实际结果以游戏内记录为准。")
                               if hint else "原版脚本未确认正常结束，可能没有完成，也可能已有场次或伤害生效。请到游戏内核对。")
                    message += " 已保留本次结果供核对；核对前不会自动重发。"
                rec.update(busy=False, status=status, message=message, ended_at=_now())
                if kind in {"world","union"}:
                    live=rec["live_control"];was_pending=live.get("pending")
                    live.update(available={k:None for k in LIVE_FIELDS},pending=False,status="closed",
                                message="执行已结束；未收到确认的调整不视为已生效。" if was_pending else "执行已结束，不能继续调整。")
                    ctx.live_control_path=None;ctx.live_pending_revision=None
                if self.ctx is ctx:
                    self.ctx = None
                if b._action_ctx is ctx:
                    b._action_ctx = None
                try:
                    log_operation(b.storage, rec, LABELS[kind], message,
                                  level="info" if status=="done" else "warn",
                                  task_kind="other" if status=="done" else "failed")
                except Exception:
                    pass


def dispatch(bench, req):
    controller = _CONTROLLERS.get(bench)
    if controller is None:
        controller = _Controller(bench)
        _CONTROLLERS[bench] = controller
    return controller.dispatch(req)
