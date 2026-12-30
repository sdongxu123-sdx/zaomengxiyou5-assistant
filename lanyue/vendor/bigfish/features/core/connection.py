# -*- coding: utf-8 -*-
"""常驻游戏连接：把「当前账号 + 当前存档槽」挂在一个长驻工作进程里。

一次动作原本要走完整登录（4399 换票 + 两次 TLS 握手 + 握手字典 + auth + 进档，
约 10 个网络往返、1.5～4 秒）；挂住之后同样的动作只剩 1 个往返。

连接由 core/worker.py 持有，界面通过 stdin/stdout 的 JSON 指令驱动它：
- 界面读动作：borrow → 在 worker 里发进档请求，结果回传；
- 任务脚本：在同一个 worker 里 run，attach 复用这条连接，不再换票握手；
- 「断开」= 关掉 worker，连接随之释放。

代价是这条连接占住该存档的在线位置——玩家本人登录同一个存档会和助手互相顶号，
所以规则是硬的：

- 只有用户在界面点「挂住这个存档」才连接；启动、载入账号、切槽、切账号都不自动连；
- 任务要换槽、切账号、关窗前一律先释放，释放后不自动重连；
- 被服务端踢下来只把状态改成「已断开 · 原因」，绝不自己偷偷重连。

命中常驻连接时进档不落盘（dump=False），否则每次点击都要重写一遍全存档。
"""
import atexit
import json
import os
import subprocess
import sys
import threading
import time

import session
import license_gate

STATE_IDLE = "idle"
STATE_CONNECTING = "connecting"
STATE_CONNECTED = "connected"
STATE_CLOSED = "closed"

MARK = "\x1eZM5W "
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _role_text(info):
    """进档 info 里的两个角色名，用于一行中文日志。"""
    if not isinstance(info, dict):
        return ""
    names = []
    for key in ("p1", "p2"):
        role = info.get(key)
        if isinstance(role, dict) and role.get("name"):
            names.append(str(role["name"]))
    return "、".join(names)


class _RemoteFlow:
    """界面侧的 flow 替身：请求发给工作进程，接口只保留界面用到的部分。"""

    is_remote = True

    def __init__(self, client, user_agent="", uid="", task_id=None):
        self._client = client
        self._task_id = task_id
        self._closed = False
        self.user_agent = user_agent
        self.uid = uid

    def request(self, route, data=None, timeout=15):
        if self._closed:
            raise RuntimeError("任务已结束，不能继续使用这条连接")
        return self._client.request(route, data or {}, timeout, task_id=self._task_id)

    def disconnect(self):
        if self._task_id is None:
            return
        task_id, self._task_id = self._task_id, None
        self._closed = True
        self._client.end_task(task_id)


class WorkerClient:
    """工作进程的通信层：JSON 指令 + 日志分流 + 存活探测。"""

    def __init__(self, log=None, on_event=None):
        self._log = log or (lambda text: None)
        self._on_event = on_event or (lambda kind, reason: None)
        self._id_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._execution_lock = threading.Lock()
        self._pending = {}
        self._next_id = 0
        self._proc = None
        self._reader = None
        self._dead = False
        self._closing = False
        self._ready = threading.Event()

    # ---------------------------------------------------------------- 进程
    @staticmethod
    def _command():
        if getattr(sys, "frozen", False):
            return [sys.executable, "--serve"]
        here = os.path.dirname(os.path.abspath(__file__))
        return [sys.executable, "-u", os.path.join(here, "worker.py")]

    def start(self, timeout=8.0):
        if self.alive():
            return True
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        cwd = os.path.dirname(os.path.abspath(__file__))
        if getattr(sys, "frozen", False):
            cwd = os.path.dirname(os.path.abspath(sys.executable))
        else:
            try:
                import runtime_paths
                cwd = runtime_paths.APP_DIR
            except Exception:
                pass
        self._proc = subprocess.Popen(
            self._command(), cwd=cwd, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            bufsize=1, creationflags=_CREATE_NO_WINDOW)
        self._dead = False
        self._closing = False
        self._ready.clear()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        if not self._ready.wait(timeout):
            return False
        return self.alive()

    def alive(self):
        return bool(self._proc is not None and self._proc.poll() is None
                    and not self._dead)

    def _write(self, payload):
        with self._write_lock:
            if self._proc is None or self._proc.stdin is None:
                raise RuntimeError("工作进程没有启动")
            self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()

    def _read_loop(self):
        proc = self._proc
        try:
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                if not line:
                    continue
                if line.startswith(MARK):
                    try:
                        message = json.loads(line[len(MARK):])
                    except ValueError:
                        continue
                    if "ev" in message and "id" not in message:
                        if message["ev"] == "ready":
                            self._ready.set()
                        elif not self._closing:
                            self._on_event(message["ev"], message.get("reason", ""))
                        continue
                    box = self._pending.pop(message.get("id"), None)
                    if box is not None:
                        box["result"] = message
                        box["event"].set()
                else:
                    self._log(line)
        finally:
            self._dead = True
            self._ready.set()
            leftover = list(self._pending.values())
            self._pending.clear()
            for box in leftover:
                box["result"] = {"ok": False, "error": "工作进程已结束"}
                box["event"].set()
            if not self._closing:
                self._on_event("closed", "工作进程已结束")

    def _request(self, payload, timeout=None):
        if not self.alive():
            raise RuntimeError("工作进程已结束")
        with self._id_lock:
            self._next_id += 1
            request_id = self._next_id
            box = {"event": threading.Event(), "result": None}
            self._pending[request_id] = box
        payload = dict(payload, id=request_id)
        try:
            self._write(payload)
        except Exception:
            self._pending.pop(request_id, None)
            raise
        if not box["event"].wait(timeout):
            self._pending.pop(request_id, None)
            raise TimeoutError("工作进程响应超时")
        result = box["result"] or {}
        if not result.get("ok", False):
            if result.get("code") == "LICENSE_REQUIRED":
                raise license_gate.LicenseError(result["license"])
            raise RuntimeError(result.get("error") or "工作进程返回失败")
        return result

    def ping(self, timeout=3.0):
        if not self.alive():
            return False
        try:
            return bool(self._request({"cmd": "ping"}, timeout).get("alive"))
        except Exception:
            return False

    def stop(self, reason="断开"):
        self._closing = True
        if self.alive():
            try:
                self._request({"cmd": "shutdown"}, timeout=0.8)
            except Exception:
                pass
        proc, self._proc = self._proc, None
        self._dead = True
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass

    def kill(self):
        """不等收尾，直接杀进程（硬停任务用）。"""
        self._closing = True
        self._dead = True
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass

    # ---------------------------------------------------------------- 指令
    def login(self, account, slot):
        return self._request({"cmd": "login", "account": account,
                              "slot": int(slot)}, timeout=None)

    def enter(self, slot):
        return self._request({"cmd": "enter", "slot": int(slot)},
                             timeout=20.0).get("reply")

    def request(self, route, data, timeout=15, task_id=None):
        return self._request({"cmd": "request", "route": route, "data": data,
                              "timeout": timeout, "taskId": task_id},
                             timeout=timeout + 5.0).get("reply")

    def begin_task(self, uid, slot):
        if not self._execution_lock.acquire(blocking=False):
            raise RuntimeError("长连接正在执行任务，请等本项结束")
        try:
            return self._request({"cmd": "begin_task", "uid": uid, "slot": int(slot)},
                                 timeout=20.0)
        except TimeoutError:
            self.kill()
            self._on_event("closed", "任务挂接超时，已释放长连接")
            raise
        finally:
            self._execution_lock.release()

    def end_task(self, task_id):
        try:
            return self._request({"cmd": "end_task", "taskId": task_id}, timeout=5.0)
        except Exception:
            self.kill()
            self._on_event("closed", "任务收尾失败，已释放长连接")
            raise

    def run(self, args, env, slot):
        if not self._execution_lock.acquire(blocking=False):
            raise RuntimeError("长连接正在执行任务，请等本项结束")
        try:
            result = self._request({"cmd": "run", "script": args[0],
                                    "args": list(args[1:]), "env": env,
                                    "slot": slot, "reuse": True}, timeout=None)
            return int(result.get("code") or 0)
        finally:
            self._execution_lock.release()


class ConnectionHolder:
    """一条常驻连接的状态机；界面线程只通过它拿连接，不自己存 flow。"""

    def __init__(self, log=None, on_change=None):
        # 状态与工作进程的换入换出都在这把锁里；断开动作可重入
        self._lock = threading.RLock()
        self._client = None
        self._state = STATE_IDLE
        self._reason = ""
        self._uid = ""
        self._name = ""
        self._slot = None
        self._roles = ""
        self._user_agent = ""
        self._at = 0.0
        # 连接是异步建立的；期间用户点了任务就会释放，靠这个令牌让在途登录作废
        self._token = 0
        self._log = log or (lambda text: None)
        self._on_change = on_change or (lambda status: None)
        atexit.register(self.release, "界面关闭")

    # ------------------------------------------------------------------ 状态
    def status(self):
        with self._lock:
            return {
                "state": self._state,
                "reason": self._reason,
                "account": self._name,
                "uid": self._uid,
                "slot": self._slot,
                "roles": self._roles,
                "since": int(time.time() - self._at) if self._state == STATE_CONNECTED else 0,
            }

    def _notify(self):
        self._on_change(self.status())

    def _emit(self, text):
        try:
            self._log(text)
        except Exception:
            pass

    # ------------------------------------------------------------------ 连接
    def connect(self, account, slot):
        """在工作进程里走一次完整登录并留驻；已在同账号同槽就原样返回。"""
        with self._lock:
            if self._state == STATE_CONNECTING:
                return self.status()
            same = (self._state == STATE_CONNECTED
                    and self._slot == int(slot)
                    and self._uid == str((account or {}).get("uid") or ""))
            if same:
                return self.status()
            if self._state == STATE_CONNECTED:
                self._release_locked("挂新的存档，旧的先让位")
            self._state = STATE_CONNECTING
            self._reason = ""
            self._name = str((account or {}).get("username") or "")
            self._slot = int(slot)
            self._roles = ""
            token = self._token
            self._notify()

        client = WorkerClient(log=self._emit,
                              on_event=lambda kind, reason: self._lost(reason, client))
        with self._lock:
            # 先把在途工作进程登记好：登录途中点「断开」要能立刻杀它，不能留着占存档
            if self._state != STATE_CONNECTING or self._token != token:
                client.kill()
                return self.status()
            self._client = client
        try:
            if not client.start():
                raise RuntimeError("工作进程启动失败")
            result = client.login(account, slot)
            if not client.alive():
                raise RuntimeError("工作进程已结束")
            roles = result.get("roles") or ""
        except Exception as exc:
            message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            client.stop("挂上失败")
            with self._lock:
                # 登录期间被释放过（比如点了任务）就别再报失败吓用户
                if self._state == STATE_CONNECTING and self._token == token:
                    self._client = None
                    self._state = STATE_CLOSED
                    self._reason = "挂上失败：" + message
                    self._notify()
                    self._emit("[!] 长连接没挂上：%s" % message)
            return self.status()

        with self._lock:
            stale = self._state != STATE_CONNECTING or self._token != token
            if not stale:
                self._client = client
                self._uid = str((account or {}).get("uid") or "")
                self._state = STATE_CONNECTED
                self._reason = ""
                self._roles = result.get("roles") or ""
                self._user_agent = str(result.get("userAgent") or "")
                self._at = time.time()
                self._notify()
        if stale:
            # 登录这几秒里用户已经启动任务/切了槽位，这条刚建好的连接不能占用存档
            client.stop("登录被取消")
            self._emit("[*] 这次挂连接赶上了别的事，已取消；要免登录请再点一次")
            return self.status()
        # 「已挂住」的成功日志由工作进程打印（带登录耗时），这里不重复
        return self.status()

    def _lost(self, reason, client):
        """服务端踢下线或 socket 报错：只记录状态，不自动重连。"""
        with self._lock:
            if self._state != STATE_CONNECTED or self._client is not client:
                return
            client, self._client = self._client, None
            self._state = STATE_CLOSED
            self._reason = reason
            self._notify()
        try:
            client.kill()
        except Exception:
            pass
        self._emit("[!] 长连接断了：%s" % reason)

    # ------------------------------------------------------------------ 释放
    def release(self, reason="你点了断开"):
        with self._lock:
            if self._state not in (STATE_CONNECTED, STATE_CONNECTING):
                return False
            changed = self._release_locked(reason)
            if changed:
                self._notify()
            return changed

    def release_task(self, flow, reason):
        with self._lock:
            if self._client is not flow._client:
                return False
            return self.release(reason)

    def _release_locked(self, reason):
        client, self._client = self._client, None
        self._token += 1
        if client is not None:
            try:
                client.stop(reason)
            except Exception:
                pass
        was_live = self._state in (STATE_CONNECTED, STATE_CONNECTING)
        self._state = STATE_CLOSED
        self._reason = reason
        self._emit("[*] 长连接已释放：%s" % reason)
        return was_live

    def abort(self, reason="任务被停止"):
        """硬停：直接杀工作进程，连接一起断。"""
        with self._lock:
            if self._state != STATE_CONNECTED or self._client is None:
                return False
            client, self._client = self._client, None
            self._token += 1
            self._state = STATE_CLOSED
            self._reason = reason
        try:
            client.kill()
        except Exception:
            pass
        self._notify()
        self._emit("[*] 长连接已释放：%s" % reason)
        return True

    # ------------------------------------------------------------------ 借用
    def can_reuse(self, slot, uid=None):
        """这个存档槽（且账号对得上）是不是正挂在工作进程里。"""
        with self._lock:
            if not (self._state == STATE_CONNECTED and self._client is not None
                    and self._slot == int(slot)):
                return False
            if uid and self._uid and str(uid) != self._uid:
                return False
            return True

    def acquire(self, account, slot, enter=True, token=None,
                fail_message="连接游戏服失败", allow_fallback=True):
        """借一条能发请求的连接，返回 (flow, 这次进档回包, 用完要调的 closer)。

        挂着且账号槽位都对得上 → 只发一条进档请求（约 0.1 秒），closer 什么都不做；
        没挂 → 走原来的完整登录，closer 负责断开，行为和从前完全一致。
        allow_fallback=False 时（任务路径）复用失败直接抛错，绝不降级到
        进程内新登录——那会再开一条会话和界面互相顶号。
        """
        uid = str((account or {}).get("uid") or "")
        with self._lock:
            client = self._client
            reusable = (self._state == STATE_CONNECTED and client is not None)
            if reusable and uid and self._uid and uid != self._uid:
                self._release_locked("要操作的账号变了")
                self._notify()
                reusable = False
            elif reusable and self._slot != int(slot):
                self._release_locked("要操作的存档槽变了")
                self._notify()
                reusable = False
        if reusable:
            try:
                if not client.ping():
                    raise RuntimeError("连接已经不通")
                entered = client.enter(slot) if enter else None
                with self._lock:
                    flow = _RemoteFlow(client, self._user_agent, self._uid)
                return flow, entered, lambda: None
            except license_gate.LicenseError:
                raise
            except Exception as exc:
                self._lost("连接不可用：%s" % str(exc), client)
                if not allow_fallback:
                    raise
                # 回落到完整登录，保证这次动作不会失败

        if not allow_fallback:
            # 快照后连接被释放（切槽/断开）也不降级：任务路径只认长连接
            raise RuntimeError("长连接已不可用，且不允许降级登录")

        flow = session.connect(account, token=token, fail_message=fail_message)
        try:
            entered = session.enter(flow, slot, raw=True) if enter else None
        except Exception:
            flow.disconnect()
            raise

        def closer():
            try:
                flow.disconnect()
            except Exception:
                pass
        return flow, entered, closer

    def acquire_for_task(self, account, slot):
        """任务专用挂接：返回 (flow, 进档回包, release_after) 或 None。

        - 挂着同账号同槽 → 复用（那是用户挂的，任务结束不释放）；
        - 挂着同账号别的槽 → 任务优先，释放旧挂，在 worker 里登录任务槽；
        - 挂着别的账号 → 返回 None，任务走独立登录（不同账号服务器上互不顶号）；
        - 空闲 → worker 里登录并挂住，任务结束由调用方释放。
        """
        uid = str((account or {}).get("uid") or "")
        slot = int(slot)
        with self._lock:
            state = self._state
            same_uid = (state == STATE_CONNECTED and bool(self._uid) and uid
                        and self._uid == uid)
            same_slot = same_uid and self._slot == slot
        if state == STATE_CONNECTING:
            raise RuntimeError("界面正在登录挂接长连接，任务稍后再试")
        if not same_slot:
            if same_uid:
                self.release("任务要用存档槽 %d，旧的先让位" % slot)
            elif state == STATE_CONNECTED:
                return None
            result = self.connect(account, slot)
            if result.get("state") != STATE_CONNECTED:
                raise RuntimeError("任务挂接长连接失败：%s" % (result.get("reason") or "未连上"))
        with self._lock:
            client = self._client
            if (self._state != STATE_CONNECTED or client is None
                    or self._uid != uid or self._slot != slot):
                raise RuntimeError("任务长连接已改变，请重新执行")
            user_agent = self._user_agent
        try:
            result = client.begin_task(uid, slot)
        except Exception:
            if not same_slot:
                with self._lock:
                    if self._client is client:
                        self._release_locked("任务挂接失败")
                        self._notify()
            raise
        flow = _RemoteFlow(client, user_agent, uid, task_id=result["taskId"])
        return flow, result.get("reply"), not same_slot

    def run_task(self, args, env, slot):
        """在挂着的工作进程里跑任务脚本（attach 复用同一条连接）。"""
        with self._lock:
            client = self._client
            if self._state != STATE_CONNECTED or client is None:
                raise RuntimeError("没有可复用的长连接")
            if self._slot != int(slot):
                raise RuntimeError("长连接在存档槽%s，不是 %s" % (self._slot, slot))
        return client.run(list(args), env, int(slot))

    @property
    def connected(self):
        with self._lock:
            return self._state == STATE_CONNECTED and self._client is not None
