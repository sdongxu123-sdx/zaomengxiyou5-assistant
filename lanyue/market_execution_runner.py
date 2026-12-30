"""Isolated worker for one explicitly confirmed, single strict market action.

It connects once, permits only exact reads and one armed write through the
boundary, and exposes no raw replies, credentials, or arbitrary RPC route.
Any uncertainty after the write boundary is terminal; this process never retries.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


PREFIX = "@@LANYUE_MARKET@@"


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
            clean = "受控黑市进程输出了一段内容，已省略。"
        if clean:
            self.session.emit({"type": "log", "text": clean})

    def __getattr__(self, name):
        return getattr(self.session.raw_out, name)


class _Boundary:
    """Allow the fixed read routes plus one armed, exact market write."""

    def __init__(self, raw, slot, policy, session):
        self.raw, self.slot, self.policy, self.session = raw, slot, policy, session
        self.user_agent = getattr(raw, "user_agent", None)
        self.suffix = policy["suffix"]
        self.halted = False
        self.authorized = False
        self.armed = False
        self.attempted = False
        self._write = None

    def authorize(self, action, shop_id=None):
        if self.authorized or self.armed:
            raise PermissionError("本次黑市确认只能授权一次。")
        if action == "buy":
            if type(shop_id) is not str or not shop_id.isascii() or not shop_id.isdigit():
                raise ValueError("商品编号必须是本次查询获得的数字字符串。")
            write = ("scene.shopHandler.buyBlackMarket" + self.suffix, {"shopId": int(shop_id)})
        elif action == "free_refresh" and shop_id is None:
            write = ("scene.shopHandler.freeForceRefreshBlackMarket" + self.suffix, {})
        else:
            raise PermissionError("黑市边界只接受确认过的购买或免费刷新。")
        self._write = write
        self.authorized = True

    def arm(self):
        if not self.authorized or self.attempted or self.armed:
            raise PermissionError("黑市写入尚未被本次确认授权或已经使用。")
        self.armed = True

    def deny(self):
        self.halted = True
        raise RuntimeError("受控黑市边界拒绝了未授权、重复或参数不一致的请求。")

    def request(self, route, payload):
        if self.halted or getattr(self.raw, "halted", False):
            raise RuntimeError("受控黑市边界已停止，拒绝继续请求。")
        if route == "connector.roleHandler.getUserInfo" and type(payload) is dict and not payload:
            return self.raw.request(route, payload)
        if (route == "connector.entryHandler.entry" and type(payload) is dict
                and set(payload) == {"index", "userAgent"} and type(payload["index"]) is int
                and payload["index"] == self.slot and payload["userAgent"] == self.user_agent):
            return self.raw.request(route, payload)
        if (route == "scene.shopHandler.getBlackMarket" + self.suffix
                and type(payload) is dict and not payload):
            return self.raw.request(route, payload)
        if (self.armed and not self.attempted and self._write is not None
                and route == self._write[0] and type(payload) is dict
                and payload == self._write[1]
                and all(type(payload.get(key)) is int for key in payload)
                and all(type(value) is int for value in self._write[1].values())):
            # The allowance and attempted marker are consumed before the raw
            # call. Even an exception or timeout must never re-arm this write.
            self.armed = False
            self.attempted = True
            self.session.emit({"type": "stage", "stage": "submitting",
                               "text": "正在提交已确认的唯一黑市请求；不会重发或改用点券。"})
            reply = self.raw.request(route, payload)
            self.session.emit({"type": "stage", "stage": "verifying",
                               "text": "已收到回包，等待原有黑市严格回读核对实际结果。"})
            return reply
        self.deny()

    def __getattr__(self, name):
        if name == "user_agent":
            return self.user_agent
        raise AttributeError(name)


def _plain_error(error, redact):
    text = str(error).replace("\r", " ").replace("\n", " ").strip()
    return redact(text, 220) if text else "受控黑市子进程异常"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    raw_out = sys.stdout
    session = _Session(raw_out)
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from lanyue.engine import redact_text
    from lanyue.market_terms import completion_receipt, public_projection, same_projection

    writer = _Writer(session, redact_text)
    sys.stdout, sys.stderr = writer, writer
    boundary = None
    try:
        if len(args) != 1:
            raise ValueError("受控黑市操作缺少运行请求。")
        request_path = Path(args[0]).resolve()
        request = json.loads(request_path.read_text(encoding="utf-8"))
        if type(request) is not dict or request.get("schema") != 1 or not request.get("token"):
            raise ValueError("受控黑市请求格式无效。")
        if os.environ.get("LANYUE_MARKET_CHILD_CAPABILITY") != request["token"]:
            raise PermissionError("此黑市请求未由已确认的父进程授予。")
        runtime_dir, app_dir = Path(request["runtime_dir"]).resolve(), Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(project_root / ".deps"))).resolve()
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("黑市隔离目录或内置引擎目录不存在。")
        if (app_dir / "account.enc").exists():
            raise RuntimeError("检测到加密账号；本入口尚未接入密码输入。")
        account = json.loads((app_dir / "account.local.json").read_text(encoding="utf-8-sig"))
        slot, scope = request.get("slot"), request.get("scope")
        if not isinstance(account, dict) or not account.get("uid") or type(slot) is not int or not 0 <= slot <= 7:
            raise ValueError("本机账号或存档槽位无效。")
        if type(scope) is not str or not scope:
            raise ValueError("存档范围未绑定。")
        action, shop_id, expected = request.get("action"), request.get("shop_id"), request.get("expected")
        if action == "buy":
            if type(shop_id) is not str or not shop_id.isascii() or not shop_id.isdigit():
                raise ValueError("购买确认缺少一件有效商品。")
        elif action == "free_refresh":
            if shop_id is not None:
                raise PermissionError("免费刷新确认不能携带商品编号。")
        else:
            raise PermissionError("仅支持确认过的单件灵魂商品购买或一次免费刷新。")
        if type(request.get("policy_id")) is not str or type(expected) is not dict:
            raise ValueError("黑市确认快照未绑定。")
        for entry in (str(app_dir), str(deps_dir), str(project_root), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(project_root), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)
        import lanyue_black_market_runner as market
        import teacher_trial

        policy = market.load_policy()
        if policy["fingerprint"][:16] != request["policy_id"]:
            raise RuntimeError("本机黑市官方配置已变化，请重新只读查询后确认。")
        boundary = _Boundary(raw=None, slot=slot, policy=policy, session=session)

        session.emit({"type": "stage", "stage": "connecting",
                      "text": "正在连接已绑定的游戏账号，准备核对当前黑市快照。"})
        raw_flow, info = teacher_trial.connect(account, slot)
        if not isinstance(info, dict) or not info.get("uid"):
            raise RuntimeError("登录后没有取得角色资料。")
        boundary.raw = raw_flow
        boundary.user_agent = getattr(raw_flow, "user_agent", None)
        session.emit({"type": "stage", "stage": "checking",
                      "text": "先重读钱包、黑市、背包与每日计数，核对已确认快照。"})
        before = market.read_state(boundary, info, slot, policy, initial=True)
        try:
            fresh = public_projection(before)
        except ValueError:
            raise RuntimeError("本次只读快照字段不完整，未提交黑市请求。") from None
        if not same_projection(fresh, expected) or before["policy_id"] != request["policy_id"]:
            raise RuntimeError("黑市行情、钱包、背包或配额与确认时不同；本次未提交，请重新只读查询。")
        if action == "buy":
            proposal = market.authorize_buy(before, shop_id)
        else:
            proposal = market.authorize_refresh(before)
        confirmed = False

        def confirm(got_fp, got_slot, got_before, got_proposal):
            nonlocal confirmed
            if confirmed or got_fp != policy["fingerprint"] or got_slot != slot:
                return False
            if (got_proposal.get("action") != action or got_proposal.get("shop_id") != shop_id
                    or got_before["policy_id"] != request["policy_id"]):
                return False
            if not same_projection(public_projection(got_before), expected):
                return False
            boundary.authorize(action, shop_id)
            confirmed = True
            boundary.arm()
            return True

        if action == "buy":
            result = market.run_buy(boundary, info, slot, policy, shop_id, confirm=confirm, sleep=None)
        else:
            result = market.run_refresh(boundary, info, slot, policy, confirm=confirm, sleep=None)
        if action == "buy":
            actual = {key: result.get(key) for key in (
                "action", "status", "shop_id", "name", "count", "price", "spirit_before",
                "spirit_after", "inventory_before", "inventory_after", "policy_id")}
        else:
            actual = {key: result.get(key) for key in (
                "action", "status", "free_used_before", "free_used_after", "free_limit",
                "free_remaining", "policy_id")}
        # Re-derive the expected receipt from the immutable confirmed terms.
        # The actual result is a new, separately observed state, never its echo.
        expected_terms = {
            "action": action, "shop_id": shop_id, "policy_id": request["policy_id"],
            "name": proposal.get("name"), "count": proposal.get("count"), "price": proposal.get("price"),
            "spirit_before": proposal.get("spirit", before["spirit"]),
            "inventory_before": next((offer["inventory"] for offer in before["offers"]
                                      if offer["id"] == shop_id), 0),
            "free_used_before": before["free_used"], "free_remaining_before": before["free_remaining"],
            "free_limit": before["free_limit"],
        }
        expected_receipt = completion_receipt(expected_terms)
        if (not confirmed or not boundary.authorized or boundary.armed or not boundary.attempted
                or not same_projection(actual, expected_receipt)):
            raise RuntimeError("黑市操作的实测回执与确认内容不一致，不能视为完成。")
        if action == "buy":
            summary = f"已核对一件「{actual['name']}」灵魂商品：灵魂 {actual['spirit_before']} → {actual['spirit_after']}，对应库存 {actual['inventory_before']} → {actual['inventory_after']}；点券与元宝未变。"
        else:
            summary = f"已核对一次免费刷新：今日已用 {actual['free_used_before']} → {actual['free_used_after']}，剩余 {actual['free_remaining']}；灵魂、点券与元宝未变。"
        writer.flush()
        session.emit({"type": "result", "status": "done", "receipt": actual, "summary": summary})
        return 0
    except BaseException as error:
        try:
            writer.flush()
        except Exception:
            pass
        message = _plain_error(error, redact_text)
        if boundary is not None and boundary.attempted:
            session.emit({"type": "error", "status": "unknown", "message": "已到过黑市提交边界，之后发生异常；结果未确认，不重发。请先到游戏核对灵魂、已购标记、背包对应库存或今日免费刷新次数。"})
        else:
            session.emit({"type": "error", "status": "failed", "message": "尚未提交黑市请求：" + message})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
