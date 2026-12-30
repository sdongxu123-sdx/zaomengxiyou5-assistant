"""Consume an explicitly confirmed Boat purchase by playing the matching fight.

This is the child side of the separate ``exchange_run`` action.  It reuses
the bundled toolbox's original time-energy battle recipes (``time_energy_run``)
and its free-action guards.  The parent starts this process only after a fresh,
human-confirmed snapshot has been consumed.  A submitted action is never
retried here: a partial batch is reported as unconfirmed for manual checking.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:  # imported by tests as a package, or started directly as a child script
    from .boat_execution_runner import PREFIX, _Session, _Writer, _plain_error
except ImportError:
    from boat_execution_runner import PREFIX, _Session, _Writer, _plain_error


class _FlowBridge:
    """Forward the original flow while exposing the real write boundary."""

    def __init__(self, raw, session, write_routes):
        self.raw, self.session, self.write_routes = raw, session, set(write_routes)
        self.attempted = False
        self.user_agent = getattr(raw, "user_agent", None)

    def request(self, route, payload=None, *args, **kwargs):
        if route not in self.write_routes:
            return self.raw.request(route, payload, *args, **kwargs)
        self.attempted = True
        self.session.emit({"type": "stage", "stage": "submitting",
                           "text": "正在提交一次已确认的时光能量兑换；未自动重发。"})
        reply = self.raw.request(route, payload, *args, **kwargs)
        self.session.emit({"type": "stage", "stage": "verifying",
                           "text": "兑换请求已有回包；正在核对次数并执行本轮副本。"})
        return reply

    def __getattr__(self, name):
        if name == "user_agent":
            return self.user_agent
        return getattr(self.raw, name)


def _selected_job(boat, catalog):
    """Return the one positive saved project; multi-project play is ambiguous."""
    saved = boat.get("saved")
    if not isinstance(saved, dict) or not isinstance(saved.get("counts"), dict):
        raise ValueError("未找到已确认的逐项明细。")
    items = [(name, n) for name, n in saved["counts"].items() if type(n) is int and n > 0]
    if len(items) != 1:
        raise ValueError("兑换并执行每次只支持一个项目；请只保留一个项目的正次数。")
    name, times = items[0]
    if not 1 <= times <= 15:
        raise ValueError("兑换并执行每次支持 1～15 轮。")
    rows = [(int(rid), row) for rid, row in catalog.items() if row.get("name") == name]
    if len(rows) != 1:
        raise ValueError("所选项目不在官方时光之舟表中。")
    rid, row = rows[0]
    cost = int(row["consume_count"])
    if saved.get("spent") != times * cost:
        raise ValueError("已确认消耗与官方单价不一致。")
    return rid, name, times, cost


def _terminal_numbers(done, times, cost, saved, final_info):
    """Require exact post-run evidence before reporting the whole batch done."""
    remaining = final_info.get("energy")
    if (type(done) is not int or done != times
            or type(remaining) is not int or remaining < 0
            or remaining != saved.get("remaining")
            or done * cost != saved.get("spent")):
        raise RuntimeError("执行后的能量或轮数与确认明细不一致，批次不能视为已核对完成。")
    return done, done * cost, remaining


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    raw_out = sys.stdout
    session = _Session(raw_out)
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from lanyue.engine import redact_text

    writer = _Writer(session, redact_text)
    sys.stdout, sys.stderr = writer, writer
    bridge, flow = None, None
    try:
        if len(args) != 1:
            raise ValueError("兑换并执行缺少运行请求。")
        request = json.loads(Path(args[0]).resolve().read_text(encoding="utf-8"))
        if request.get("schema") != 1 or not request.get("token") or request.get("mode") != "exchange_run":
            raise ValueError("兑换并执行请求格式无效。")
        if os.environ.get("LANYUE_BOAT_CHILD_CAPABILITY") != request["token"]:
            raise PermissionError("此兑换并执行请求未由已确认的父进程授予。")
        runtime_dir, app_dir = Path(request["runtime_dir"]).resolve(), Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(project_root / ".deps"))).resolve()
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("兑换并执行的隔离目录或内置引擎目录不存在。")
        if (app_dir / "account.enc").exists():
            raise RuntimeError("检测到加密账号；本入口尚未接入密码输入。")
        account = json.loads((app_dir / "account.local.json").read_text(encoding="utf-8-sig"))
        slot, boat = request.get("slot"), request.get("boat")
        if not isinstance(account, dict) or not account.get("uid") or type(slot) is not int or not 0 <= slot <= 7:
            raise ValueError("本机账号或存档槽位无效。")
        if not isinstance(boat, dict) or not boat.get("scope") or boat.get("scope") != request.get("scope"):
            raise ValueError("存档范围未绑定。")
        for entry in (str(app_dir), str(deps_dir), str(project_root), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(project_root), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)

        import teacher_trial
        import time_energy_run
        from time_energy import CATALOG, ROUTES

        rid, name, times, cost = _selected_job(boat, CATALOG)
        session.emit({"type": "stage", "stage": "connecting",
                      "text": "正在连接已绑定的游戏账号，准备读取当前存档。"})
        flow, info = teacher_trial.connect(account, slot)
        if not isinstance(info, dict):
            raise RuntimeError("登录后没有取得角色资料。")
        bridge = _FlowBridge(flow, session, ROUTES.values())
        # The original assistant uses the selected record slot while running
        # its battle recipes.  It is a dedicated child process, so these
        # module-level options cannot leak into another account or the UI.
        import daily_auto
        daily_auto.RECORD_INDEX = slot
        daily_auto.MAX_TIMES = 1
        session.emit({"type": "stage", "stage": "checking",
                      "text": f"已确认项目：{name}，共 {times} 轮；每轮兑换 1 次后按现有原配置执行 1 次。"})
        try:
            done = time_energy_run.run(bridge, info, slot, rid, times)
        finally:
            writer.flush()
        final_info = time_energy_run.refresh(flow, slot)
        done, spent, remaining = _terminal_numbers(done, times, cost, boat["saved"], final_info)
        facts = [
            {"label": "完成轮次", "value": f"{done} 轮"},
            {"label": "逐轮兑换", "value": f"{done} 次"},
            {"label": "消耗时光能量", "value": f"{spent} 点"},
            {"label": "读取到的剩余能量", "value": f"{remaining} 点"},
        ]
        writer.flush()
        session.emit({"type": "result", "status": "done", "confirmed": done, "executed": done,
                      "spent": spent, "remaining": remaining,
                      "summary": f"已执行并核对 {done} 轮：每轮兑换 1 次、使用 1 次，共消耗 {spent} 点时光能量。",
                      "facts": facts, "rows": [],
                      "note": "复用已有工具箱的兑换与副本执行路径；按本机原配置从当前存档读取关卡。实际次数、奖励与到账以游戏内为准；中途异常不会自动重发。"})
        return 0
    except BaseException as error:
        try:
            writer.flush()
        except Exception:
            pass
        message = _plain_error(error)
        if bridge is not None and bridge.attempted:
            session.emit({"type": "error", "status": "unknown",
                          "message": "已经提交过兑换或进入执行阶段，之后发生异常；结果未确认，不重发。请先到游戏核对时光能量、项目周次数、今日消耗与副本奖励。"})
        else:
            session.emit({"type": "error", "status": "failed", "message": "尚未提交兑换或开始执行：" + message})
        return 1
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
