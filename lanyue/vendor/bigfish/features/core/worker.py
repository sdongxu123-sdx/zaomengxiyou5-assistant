# -*- coding: utf-8 -*-
"""长驻工作进程：唯一持有游戏 TLS 连接，界面通过 stdin/stdout 的 JSON 指令驱动。

指令（每行一个 JSON）：
  {"id":1,"cmd":"login","account":{...},"slot":3}
  {"id":2,"cmd":"enter","slot":3}
  {"id":3,"cmd":"request","route":"...","data":{...}}
  {"id":4,"cmd":"run","script":"...","args":[...],"env":{...},"slot":3,"reuse":true}
  {"id":5,"cmd":"ping"}
  {"id":6,"cmd":"shutdown"}

回复行以 \\x1eZM5W 开头（与普通日志分流）；脚本自己的 print 原样输出，界面按日志显示。
"""
import json
import io
import os
import runpy
import sys
import threading
import time
import traceback
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))   # runtime_paths / bootstrap_paths 在项目根
if not getattr(sys, "frozen", False):
    for _path in (_HERE, _ROOT):
        if _path not in sys.path:
            sys.path.insert(0, _path)

import bootstrap_paths  # noqa: E402,F401  各功能域目录（含 license_gate）进 sys.path
import attach  # noqa: E402
import session  # noqa: E402
import license_gate  # noqa: E402

MARK = "\x1eZM5W "
_write_lock = threading.Lock()


def _write(text):
    with _write_lock:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()


def log(text):
    _write(str(text))


def emit(obj):
    _write(MARK + json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def event(kind, reason=""):
    emit({"ev": kind, "reason": reason})


def _utf8_stdio():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", line_buffering=True)
        except AttributeError:
            pass


def _roles(info):
    if not isinstance(info, dict):
        return ""
    names = []
    for key in ("p1", "p2"):
        role = info.get(key)
        if isinstance(role, dict) and role.get("name"):
            names.append(str(role["name"]))
    return "、".join(names)


class State:
    def __init__(self):
        self.flow = None
        self.slot = None
        self.uid = ""
        self.task_id = None

    def alive(self):
        game = getattr(self.flow, "game", None) if self.flow else None
        try:
            return bool(game and game.is_alive())
        except Exception:
            return False

    def drop(self):
        flow, self.flow = self.flow, None
        attach.unbind()
        self.slot = None
        self.uid = ""
        self.task_id = None
        if flow is None:
            return
        game = getattr(flow, "game", None)
        if game is not None:
            # 自己拆连接，不要误报「被顶号」
            game.set_close_callback(None)
            game.set_kicked_callback(None)
        try:
            flow.disconnect()
        except Exception:
            pass


def _client_snapshot(game):
    if game is None:
        return None
    return {
        "push": {key: list(value) for key,
                 value in getattr(game, "_push_handlers", {}).items()},
        "close": getattr(game, "_close_cb", None),
        "kicked": getattr(game, "_kicked_cb", None),
    }


def _client_restore(game, snap):
    """脚本跑完后收回它注册的推送/断线回调，别让长连接被上一轮任务影响。"""
    if game is None or snap is None:
        return
    game._push_handlers = snap["push"]
    game._close_cb = snap["close"]
    game._kicked_cb = snap["kicked"]


def cmd_login(state, cmd):
    account = dict(cmd.get("account") or {})
    slot = int(cmd.get("slot"))
    state.drop()
    log("[*] 工作进程开始登录存档槽%d（只此一次，之后动作复用这条连接）" % slot)
    started = time.time()
    flow, reply = session.open_session(account, slot, raw=True,
                                       fail_message="连接游戏服失败")
    info = reply.get("info") if isinstance(reply, dict) else None
    if not isinstance(info, dict):
        try:
            flow.disconnect()
        except Exception:
            pass
        raise RuntimeError("进入存档失败：回包没有 info")
    state.flow = flow
    state.slot = slot
    state.uid = str(account.get("uid") or "")
    attach.bind(flow, slot, state.uid)
    game = getattr(flow, "game", None)
    if game is not None:
        game.set_kicked_callback(
            lambda: event("kicked", "这个存档被别的客户端登进去了（顶号）"))
        game.set_close_callback(lambda: event("closed", "网络中断"))
    elapsed = round(time.time() - started, 2)
    log("[*] 长连接已挂住存档槽%d%s（登录用时 %.2f 秒，之后动作免登录）"
        % (slot, "（%s）" % _roles(info) if _roles(info) else "", elapsed))
    return {"ok": True, "slot": slot, "uid": state.uid,
            "roles": _roles(info), "elapsed": elapsed,
            "userAgent": getattr(flow, "user_agent", "")}


def cmd_enter(state, cmd):
    slot = int(cmd.get("slot"))
    if state.flow is None:
        raise RuntimeError("连接已断开")
    if state.slot != slot:
        raise RuntimeError("长连接在存档槽%d，不是 %d" % (state.slot, slot))
    reply = session.enter(state.flow, slot, raw=True, dump=False)
    return {"ok": True, "reply": reply}


def cmd_request(state, cmd):
    if state.flow is None:
        raise RuntimeError("连接已断开")
    data = cmd.get("data") or {}
    route = cmd.get("route")
    if route == session.ENTRY_ROUTE and isinstance(data, dict):
        # 任务经由 cmd_request 进档绕过了 attach 的槽位校验，这里补同一条铁律
        index = data.get("index")
        if index is not None and int(index) != state.slot:
            raise RuntimeError(
                "[存档校验] 长连接在存档槽 %d，不能再进槽 %s；"
                "已停止该槽，避免操作错存档。" % (state.slot, index))
    reply = state.flow.request(route, data, timeout=int(cmd.get("timeout") or 15))
    return {"ok": True, "reply": reply}


def cmd_run(state, cmd):
    script = str(cmd.get("script") or "")
    args = [str(item) for item in (cmd.get("args") or [])]
    slot = cmd.get("slot")
    slot = None if slot is None else int(slot)
    reuse = bool(cmd.get("reuse"))
    if reuse:
        if state.flow is None or state.slot != slot:
            raise RuntimeError("没有可复用的长连接")
        attach.bind(state.flow, slot, state.uid)
    else:
        state.drop()

    env = {str(key): str(value) for key, value in (cmd.get("env") or {}).items()}
    before_env = dict(os.environ)
    before_argv = list(sys.argv)
    before_stdin = sys.stdin
    before_modules = set(sys.modules)
    game = getattr(state.flow, "game", None) if reuse else None
    snap = _client_snapshot(game)
    code = 0
    started = time.time()
    try:
        os.environ.update(env)
        # 脚本里的 input() 不能吃掉工作进程的指令流：给它一个空输入，缺配置就直接报错
        sys.stdin = io.StringIO("")
        sys.argv = [script] + args
        runpy.run_path(script, run_name="__main__")
    except SystemExit as exc:
        if isinstance(exc.code, int):
            code = exc.code
        elif exc.code is None:
            code = 0
        else:
            log(str(exc.code))
            code = 1
    except BaseException:
        traceback.print_exc()
        code = 1
    finally:
        sys.argv = before_argv
        sys.stdin = before_stdin
        os.environ.clear()
        os.environ.update(before_env)
        _client_restore(game, snap)
        # 同一进程连跑多个脚本：删掉本轮新导入的模块，模拟新进程的干净上下文
        for name in [name for name in sys.modules if name not in before_modules]:
            sys.modules.pop(name, None)
    log("[*] 本次任务结束（返回码 %d，用时 %.2f 秒）" % (code, time.time() - started))
    return {"ok": True, "code": code}


def dispatch(state, cmd):
    name = cmd.get("cmd")
    if name in ("login", "enter", "request", "run", "begin_task"):
        task_id = cmd.get("taskId")
        if name in ("enter", "request") and task_id is not None:
            if not state.task_id or task_id != state.task_id:
                raise RuntimeError("任务已结束或不属于当前连接")
        else:
            license_gate.require_active()
        if state.task_id and name in ("login", "run", "begin_task"):
            raise RuntimeError("已有任务正在使用长连接，请等本项结束")
    if name == "begin_task":
        if str(cmd.get("uid") or "") != state.uid:
            raise RuntimeError("任务账号与长连接不一致")
        result = cmd_enter(state, cmd)
        # 只给已开始的任务保留跨到期收尾权限，结束或断连即失效。
        state.task_id = uuid.uuid4().hex
        return dict(result, taskId=state.task_id)
    if name == "end_task":
        if not state.task_id or cmd.get("taskId") != state.task_id:
            raise RuntimeError("任务已结束或不属于当前连接")
        state.task_id = None
        return {"ok": True}
    if name == "login":
        return cmd_login(state, cmd)
    if name == "enter":
        return cmd_enter(state, cmd)
    if name == "request":
        return cmd_request(state, cmd)
    if name == "run":
        return cmd_run(state, cmd)
    if name == "ping":
        return {"ok": True, "alive": state.alive()}
    if name == "shutdown":
        state.drop()
        return {"ok": True}
    raise RuntimeError("未知指令：%s" % name)


def main():
    _utf8_stdio()
    emit({"ev": "ready", "pid": os.getpid()})
    state = State()
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
        except ValueError:
            continue
        rid = cmd.get("id")
        try:
            result = dispatch(state, cmd)
        except license_gate.LicenseError as exc:
            result = {"ok": False, "code": "LICENSE_REQUIRED",
                      "error": str(exc), "license": exc.license}
        except BaseException as exc:
            result = {"ok": False, "error": str(exc) or type(exc).__name__}
        emit({"id": rid, **result})
        if cmd.get("cmd") == "shutdown":
            return 0
    state.drop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
