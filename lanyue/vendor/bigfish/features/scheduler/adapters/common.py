# -*- coding: utf-8 -*-
"""适配器公用：账号引用、登录，以及把脚本的 print 收进运行日志。

调度只认配置里的 accountId（账号库文件名）与 slot，不读界面当前账号。
"""
import io
import sys

_MARKERS = ("__UNION_BATCH__", "__TT_")


def ref(item, role="player"):
    entry = (item.get("accounts") or {}).get(role) or {}
    account_id = str(entry.get("accountId") or "").strip()
    if not account_id:
        raise ValueError("任务没有绑定%s账号" % role)
    return account_id, int(entry.get("slot") or 0)


def login(ctx, item, role="player"):
    """登录一个账号并进档，返回 (flow, info, accountId, slot)。"""
    from scheduler.adapters.teacher_trial import load_account, _teacher_module
    account_id, slot = ref(item, role)
    account = load_account(account_id)
    module = _teacher_module()
    flow, info = module.connect(account, slot)
    ctx.log("已登录 %s（存档槽 %d）" % (account_id, slot))
    return flow, info, account_id, slot


def login_held(ctx, item, role="player"):
    """任务走长驻连接登录，返回 (flow, info, accountId, slot, release_after)。

    holder 可用时：复用界面挂住的同账号同槽连接（release_after=False），
    或在工作进程里新挂一条（任务结束按 release_after=True 释放）；
    界面挂着别的账号时不动它，任务独立登录（不同账号服务器上互不顶号）。
    holder 未注入（测试/无界面）时退回普通登录。
    """
    from scheduler.adapters.teacher_trial import load_account, _teacher_module
    account_id, slot = ref(item, role)
    account = load_account(account_id)
    holder = getattr(ctx.runner, "holder", None)
    if holder is not None:
        acquired = holder.acquire_for_task(account, slot)
        if acquired is not None:
            flow, entered, release_after = acquired
            try:
                info = (entered or {}).get("info") if isinstance(entered, dict) else None
                if not isinstance(info, dict) or not info.get("uid"):
                    raise RuntimeError("存档未创建或缺少角色资料")
                ctx.log("已登录 %s（存档槽 %d，%s）" % (
                    account_id, slot,
                    "复用已挂连接" if not release_after else "新挂长连接（任务结束后释放）"))
                return flow, info, account_id, slot, release_after
            except BaseException:
                try:
                    flow.disconnect()
                finally:
                    if release_after:
                        holder.release_task(flow, "进档失败")
                raise
        ctx.log("界面挂着别的账号，%s 任务单独登录" % account_id)
    module = _teacher_module()
    flow, info = module.connect(account, slot)
    ctx.log("已登录 %s（存档槽 %d）" % (account_id, slot))
    return flow, info, account_id, slot, None


class _LogTee(io.TextIOBase):
    """把脚本输出按行转成运行日志，同时保留原 stdout（调试时还能看到）。"""

    def __init__(self, ctx, real):
        self._ctx = ctx
        self._real = real
        self._buf = ""

    def writable(self):
        return True

    def write(self, text):
        text = str(text)
        try:
            self._real.write(text)
        except Exception:
            pass
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._emit(line)
        return len(text)

    def flush(self):
        if self._buf.strip():
            self._emit(self._buf)
            self._buf = ""
        try:
            self._real.flush()
        except Exception:
            pass

    def _emit(self, line):
        line = line.rstrip()
        if not line or line.startswith(_MARKERS):
            return
        self._ctx.log(line)


class capture_logs:
    """with capture_logs(ctx): 期间脚本的 print 会写进本次运行的日志。"""

    def __init__(self, ctx):
        self._ctx = ctx
        self._old = None
        self._tee = None

    def __enter__(self):
        self._old = sys.stdout
        self._tee = _LogTee(self._ctx, self._old)
        sys.stdout = self._tee
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self._tee.flush()
        finally:
            sys.stdout = self._old
        return False
