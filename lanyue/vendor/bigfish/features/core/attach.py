# -*- coding: utf-8 -*-
"""任务脚本复用长驻连接。

长驻工作进程（core/worker.py）持有唯一一条已登录的连接；运行脚本前用 bind()
登记「这条连接属于哪个账号、哪个存档槽」，脚本里的登录入口通过
resident_flow() 拿到 ResidentFlow，跳过换票、gate 与两次握手。

安全性：ResidentFlow 只允许进登记的存档槽；请求其它槽会直接抛错并停止该槽，
避免拿旧连接操作错存档。
"""
import threading

from pypomelo.flow import GameLoginFlow

ENTRY_ROUTE = "connector.entryHandler.entry"

# 连接注册表：uid -> {flow, slot}。支持多账号并行（zm5-next SessionPool），
# 老调用约定不变：bind 仍带 uid 登记，unbind() 无参时清空全部。
_lock = threading.RLock()
_bound = {}


def bind(flow, slot, uid):
    """登记长连接（worker 登录成功后调用）；同 uid 重复 bind = 换槽 rebind。"""
    with _lock:
        _bound[str(uid or "")] = {"flow": flow, "slot": int(slot)}


def unbind(uid=None):
    """解绑：不带 uid 清空全部（兼容老调用），带 uid 只解绑该账号。"""
    with _lock:
        if uid is None:
            _bound.clear()
        else:
            _bound.pop(str(uid), None)


def resident_flow(uid):
    """账号对得上就返回可复用的连接；没有或账号不同返回 None。"""
    with _lock:
        entry = _bound.get(str(uid or ""))
        if entry is None:
            return None
        return ResidentFlow(entry["flow"], entry["slot"])


class ResidentFlow:
    """GameLoginFlow 的替身：握手阶段直接成功，所有请求打到已挂连接上。"""

    is_resident = True

    def __init__(self, real, slot):
        self._real = real
        self.slot = int(slot)
        self.uid = real.uid
        self.token = getattr(real, "token", None)
        self.user_agent = real.user_agent
        self.proto_cache_path = getattr(real, "proto_cache_path", None)
        self.gate = None
        self.game = getattr(real, "game", None)
        self.session_start = 0.0

    def __getattr__(self, name):
        return getattr(self._real, name)

    # 登录阶段：连接已经建好，这两步不再碰网络
    def query_entry(self, gate_host, gate_port, timeout=15):
        return gate_host, gate_port

    def auth(self, host, port, timeout=15):
        return {"code": 200}

    def request(self, route, data=None, timeout=15):
        if route == ENTRY_ROUTE and isinstance(data, dict):
            index = data.get("index")
            if index is not None and int(index) != self.slot:
                raise RuntimeError(
                    "[存档校验] 已挂连接在存档槽 %d，不能再进槽 %s；"
                    "已停止该槽，避免操作错存档。" % (self.slot, index))
        return self._real.request(route, data, timeout=timeout)

    def disconnect(self):
        """任务结束时保留共享连接；真正的断开由界面「断开」按钮负责。"""
