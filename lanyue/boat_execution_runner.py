"""Isolated worker for one human-confirmed, pre-priced Boat exchange batch.

The parent supplies an inherited, one-run request.  This process connects
once, passes every request through a narrow write boundary, and reports only
sanitized stage/terminal events.  It never retries a submitted exchange.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


PREFIX = "@@LANYUE_BOAT@@"


class _Session:
    def __init__(self, raw_out):
        self.raw_out, self.serial = raw_out, 0

    def emit(self, payload):
        self.serial += 1
        self.raw_out.write(PREFIX + json.dumps({"seq": self.serial, **payload}, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.raw_out.flush()


class _Writer:
    def __init__(self, session, redact):
        self.session, self.redact, self.buffer, self.encoding, self.errors = session, redact, "", "utf-8", "replace"

    def write(self, value):
        text = value if isinstance(value, str) else str(value)
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self._line(line)
        if len(self.buffer) > 8000:
            self._line(self.buffer)
            self.buffer = ""
        return len(text)

    def flush(self):
        if self.buffer.strip():
            self._line(self.buffer)
        self.buffer = ""

    def isatty(self):
        return False

    def _line(self, value):
        try:
            clean = self.redact(value, 1800).strip()
        except Exception:
            clean = "工作进程输出了一段内容，已省略。"
        if clean:
            self.session.emit({"type": "log", "text": clean})

    def __getattr__(self, name):
        return getattr(self.session.raw_out, name)


class _Boundary:
    """Allow wallet reads, exact slot refresh, and only pre-authorized writes."""

    def __init__(self, raw, slot, policy, single, session):
        self.raw, self.slot, self.policy, self.single, self.session = raw, slot, policy, single, session
        self.user_agent = getattr(raw, "user_agent", None)
        self.halted, self.authorized, self.attempted, self.remaining, self.allowed_targets = False, False, False, {}, {}

    def authorize(self, steps, budget):
        if self.authorized or not steps:
            raise PermissionError("逐项兑换确认明细无效")
        rows = {row["id"]: row for row in self.policy["rows"]}
        counts = {}
        for rid, key, cost in steps:
            row = rows.get(rid)
            if row is None or type(rid) is not int or cost != row["cost"]:
                raise ValueError("官方项目与已确认明细不一致")
            counts[rid] = counts.get(rid, 0) + 1
            if cost <= 0 or cost > budget:
                raise ValueError("本次确认项目成本异常")
        allowed, spent = {}, 0
        for rid, key, cost in steps:
            row = rows[rid]
            if row["type"] == 0:
                if (type(key) is not tuple or len(key) != 2 or key[0] != "stage"
                        or type(key[1]) is not int or key[1] not in row["dungeons"]):
                    raise ValueError("兑奖目标关卡与确认明细不一致")
                allowed.setdefault(rid, set()).add(key[1])
            elif key != ("row", rid):
                raise ValueError("兑奖项目标识与确认明细不一致")
            spent += cost
            if counts[rid] > row["weekly_max"]:
                raise ValueError("本次笔数超过该项目的周上限")
        if spent > budget:
            raise ValueError("本次确认超出本次确认的能量")
        self.remaining, self.allowed_targets = counts, allowed
        self.authorized = True

    def deny(self, message):
        self.halted = True

    def request(self, route, payload):
        if self.halted or getattr(self.raw, "halted", False):
            raise RuntimeError("逐项兑换边界已停止，拒绝继续请求。")
        if route == "connector.roleHandler.getUserInfo" and type(payload) is dict and not payload:
            return self.raw.request(route, payload)
        if (route == "connector.entryHandler.entry" and type(payload) is dict
                and set(payload) == {"index", "userAgent"} and type(payload["index"]) is int
                and payload["index"] == self.slot and payload["userAgent"] == self.user_agent):
            return self.raw.request(route, payload)
        row = None
        if type(payload) is dict and type(payload.get("energyId")) is int:
            rid = payload["energyId"]
            for candidate in self.policy["rows"]:
                if candidate["id"] == rid and self.single.ROUTES[candidate["type"]] == route:
                    row = candidate
                    break
        if row is not None and self.authorized and self.remaining.get(row["id"], 0) > 0:
            rid = row["id"]
            if row["type"] == 0:
                valid = (set(payload) == {"energyId", "dungeonId"} and type(payload["dungeonId"]) is int
                         and payload["dungeonId"] in self.allowed_targets.get(rid, ()))
            else:
                valid = set(payload) == {"energyId"}
            if valid:
                # Consume the local allowance BEFORE the RPC can reach the
                # game. Any failed/ambiguous call still consumes it.
                self.remaining[rid] -= 1
                self.attempted = True
                self.session.emit({"type": "stage", "stage": "submitting",
                                   "text": "正在提交已确认的一笔时光能量兑换；未重发。"})
                reply = self.raw.request(route, payload)
                self.session.emit({"type": "stage", "stage": "verifying",
                                   "text": "该笔请求已有回包，等待原有严格回读核对。"})
                return reply
        self.deny("未列入本次确认或超出笔数的路由")
        raise RuntimeError("逐项兑换边界拒绝了未授权的路由、参数或超额请求。")

    def __getattr__(self, name):
        if name == "user_agent":
            return self.user_agent
        raise AttributeError(name)


def _plain_error(error):
    text = str(error).replace("\r", " ").replace("\n", " ").strip()
    return (text[:220] or "受控兑换子进程异常") if text else "受控兑换子进程异常"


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
    boundary = None
    try:
        if len(args) != 1:
            raise ValueError("逐项兑换缺少运行请求。")
        request_path = Path(args[0]).resolve()
        request = json.loads(request_path.read_text(encoding="utf-8"))
        if request.get("schema") != 1 or not request.get("token"):
            raise ValueError("逐项兑换请求格式无效。")
        if os.environ.get("LANYUE_BOAT_CHILD_CAPABILITY") != request["token"]:
            raise PermissionError("此逐项兑换请求未由已确认的父进程授予。")
        runtime_dir, app_dir = Path(request["runtime_dir"]).resolve(), Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(project_root / ".deps"))).resolve()
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("逐项兑换隔离目录或内置引擎目录不存在。")
        if (app_dir / "account.enc").exists():
            raise RuntimeError("检测到加密账号；本入口尚未接入密码输入。")
        account = json.loads((app_dir / "account.local.json").read_text(encoding="utf-8-sig"))
        slot = request.get("slot")
        boat = request.get("boat")
        if not isinstance(account, dict) or not account.get("uid") or type(slot) is not int or not 0 <= slot <= 7:
            raise ValueError("本机账号或存档槽位无效。")
        if not isinstance(boat, dict) or boat.get("scope") != request.get("scope") or not boat.get("scope"):
            raise ValueError("存档范围未绑定。")
        for entry in (str(app_dir), str(deps_dir), str(project_root), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(project_root), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)
        import boat_batch
        import lanyue_time_energy_runner as single
        import teacher_trial

        session.emit({"type": "stage", "stage": "connecting", "text": "正在连接已绑定的游戏账号，准备读取当前存档。"})
        raw_flow, info = teacher_trial.connect(account, slot)
        if not isinstance(info, dict):
            raise RuntimeError("登录后没有取得角色资料。")
        policy = single._checked_policy(single._policy_default())
        expected = boat_batch.snapshot(info, policy)
        allowed_dungeons = {key[1] for key in expected["daily"] if key[0] == "stage"}
        boundary = _Boundary(raw_flow, slot, policy, single, session)
        confirmed = False

        def confirm(scope, got_slot, snapshot_id, steps, budget):
            nonlocal confirmed
            if confirmed or scope != boat["scope"] or got_slot != slot or snapshot_id != boat["snapshot"]:
                return False
            if type(steps) is not tuple or not steps or budget != boat.get("saved", {}).get("budget"):
                return False
            boundary.authorize(steps, boat.get("saved", {}).get("budget"))
            confirmed = True
            return True

        def scope_unchanged():
            return (boat["scope"], slot)

        result = boat_batch.run(boundary, info, slot, boat, current_scope=scope_unchanged, confirm=confirm)
        approved = boat["saved"]
        expected_steps = sum(approved["counts"].values())
        if (not confirmed or not boundary.authorized or not boundary.attempted
                or any(boundary.remaining.values())
                or result.get("confirmed") != expected_steps
                or result.get("spent") != approved["spent"]
                or result.get("remaining") != approved["remaining"]):
            raise RuntimeError("逐项兑换回执与已确认明细不一致，不能视为整批完成。")
        spent = result["spent"]
        done = result["confirmed"]
        facts = [
            {"label": "确认完成", "value": f"{done} 笔"},
            {"label": "消耗时光能量", "value": f"{spent} 点"},
            {"label": "读取到的剩余能量", "value": f"{result['remaining']} 点"},
            {"label": "钱包复核", "value": "点券与元宝未变"},
        ]
        writer.flush()
        session.emit({"type": "result", "status": "done", "confirmed": done, "spent": spent,
                      "remaining": result["remaining"],
                      "summary": f"已核对 {done} 笔逐项兑换的状态变化，共消耗 {spent} 点时光能量。",
                      "facts": facts, "rows": [],
                      "note": "逐笔使用游戏原有兑换路径，提交前后严格核对余额、周次数与今日次数。实际资源以游戏内为准；不双倍、不点券补买、不自动重发。"})
        return 0
    except BaseException as error:
        try:
            writer.flush()
        except Exception:
            pass
        message = _plain_error(error)
        if boundary is not None and boundary.attempted:
            session.emit({"type": "error", "status": "unknown", "message": "已到过提交边界，之后发生异常；结果未确认，不重发。请先到游戏核对时光能量、项目周次数与今日消耗。"})
        else:
            session.emit({"type": "error", "status": "failed", "message": "未到提交边界，兑换未开始：" + message})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
