"""Isolated, one-use inventory material worker.

Only one previously confirmed inventory action may cross the write
boundary. The bundled core routine performs the submission and strict
inventory/energy verification; this wrapper forbids every other route.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PREFIX = "@@LANYUE_INVENTORY@@"
CRYSTAL_ID = "101027001"


class _SafeSaleError(RuntimeError):
    """Fixed messages or a bounded numeric response code; never raw server data."""


def _sale_reply_code(reply):
    code=reply.get("code") if isinstance(reply,dict) else None
    if type(code) is int and 100<=code<=999:return code
    if isinstance(code,str) and len(code)==3 and code.isascii() and code.isdigit():return int(code)
    return None


def _require_sale_reply(reply):
    code=_sale_reply_code(reply)
    if code==502:
        raise _SafeSaleError("服务器返回码 502：出售需要有效的游戏二级密码。请在游戏与配置中自行保存并启用正确密码；本次未重发，请先核对背包。")
    if code!=200 or reply.get("error"):
        detail=f"服务器返回码 {code}" if code is not None else "服务器未返回可识别的状态码"
        raise _SafeSaleError(detail+"，出售未得到明确成功确认。请先重新读取背包并核对数量和灵魂；本次不会重发。")


def _sale_requires_password(info,user):
    for data in (info,user):
        state=data.get("secondPassword") if isinstance(data,dict) else None
        if isinstance(state,dict):
            value=state.get("havePwd")
            if value is True or (type(value) is int and value==1) or (isinstance(value,str) and value.lower() in ("true","1")):
                return True
    return False


class _SafeReceiptError(RuntimeError):
    """Fixed verification messages safe even when a password was supplied."""


def _entry_inventory(reply, before_info):
    # teacher_trial.enter returns the inner info when the server sends {code,info}.
    # A post-operation read uses the same official response envelope.
    if (_sale_reply_code(reply)!=200 or reply.get("error")
            or not isinstance(reply.get("info"),dict)):
        raise _SafeReceiptError("操作后重新进入存档失败或未返回角色资料；没有重发，请重新读取背包。")
    info=reply["info"]
    if (not isinstance(info.get("bag"),dict) or not isinstance(info["bag"].get("item"),dict)
            or type(info.get("spirit")) is not int or info["spirit"]<0):
        raise _SafeReceiptError("操作后背包或灵魂数据缺失，无法核对结果；未重发。")
    if not info.get("uid") or (before_info.get("uid") and str(info["uid"])!=str(before_info["uid"])):
        raise _SafeReceiptError("操作后返回角色与确认存档不一致或缺失，未重发。")
    return info


class _Session:
    def __init__(self, raw_out):
        self.raw_out, self.serial = raw_out, 0

    def emit(self, payload):
        self.serial += 1
        self.raw_out.write(PREFIX + json.dumps({"seq": self.serial, **payload}, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.raw_out.flush()


class _Writer:
    def __init__(self, session, redact):
        self.session, self.redact, self.buffer = session, redact, ""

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
        if getattr(self.session, "private", False):
            return
        try:
            clean = self.redact(value, 1800).strip()
        except Exception:
            clean = "库存工作进程输出了一段内容，已省略。"
        if clean:
            self.session.emit({"type": "log", "text": clean})

    def __getattr__(self, name):
        return getattr(self.session.raw_out, name)


class _Boundary:
    """Permit the exact confirmed useItem once; deny every other RPC."""

    def __init__(self, raw, slot, expected, session, action="use_time_crystal", item_id=None, price=None, secondary=""):
        self.secondary = secondary
        self.raw, self.slot, self.expected, self.session = raw, slot, expected, session
        self.action, self.item_id, self.price = action, item_id, price
        self.user_agent = getattr(raw, "user_agent", None)
        self.attempted = False
        self.halted = False

    def _submit(self, route, payload):
        # Only the two exact, one-shot write branches below reach this method.
        if not self.secondary:
            return self.raw.request(route, payload)
        reply = self.raw.request(route, {**payload, "password": self.secondary})
        if self.action=="sell_material":
            _require_sale_reply(reply)
            return {"code":200}
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            raise RuntimeError("库存操作未通过校验")
        return {"code": 200}

    def request(self, route, payload):
        if self.halted or getattr(self.raw, "halted", False):
            raise RuntimeError("库存操作边界已停止，拒绝继续请求。")
        if route == "connector.roleHandler.getUserInfo" and type(payload) is dict and not payload:
            return self.raw.request(route, payload)
        if (route == "connector.entryHandler.entry" and type(payload) is dict
                and set(payload) == {"index", "userAgent"} and type(payload["index"]) is int
                and payload["index"] == self.slot and payload["userAgent"] == self.user_agent):
            return self.raw.request(route, payload)
        if self.action in ("use_potion","use_pack") and route=="scene.itemHandler.useItem" and not self.attempted:
            from lanyue.inventory_sale import POTIONS
            allowed=self.item_id in POTIONS if self.action=="use_potion" else bool(self.expected.get("pack"))
            if (allowed and self.item_id==self.expected["item_id"] and type(payload) is dict
                    and payload=={"index":0,"count":self.expected.get("count",1),"id":self.item_id}
                    and type(payload["index"]) is int and type(payload["count"]) is int):
                self.attempted=True
                self.session.emit({"type":"stage","stage":"submitting","text":"正在提交已确认数量"})
                result=self._submit(route,payload)
                self.session.emit({"type":"stage","stage":"verifying","text":"核对背包和灵魂"})
                return result
        if (self.action == "use_time_crystal" and route == "scene.itemHandler.useItem" and not self.attempted
                and type(payload) is dict
                and set(payload) == {"index", "id", "count"}
                and type(payload["index"]) is int and payload["index"] == 0
                and payload["id"] == CRYSTAL_ID and type(payload["count"]) is int
                and payload["count"] == 1):
            self.attempted = True
            self.session.emit({"type": "stage", "stage": "submitting",
                               "text": "正在提交已确认的一个时光水晶；未重发。"})
            reply = self._submit(route, payload)
            self.session.emit({"type": "stage", "stage": "verifying",
                               "text": "请求已有回包，正在核对水晶、时光能量与其他钱包。"})
            return reply
        if (self.action == "sell_material" and route == "scene.itemHandler.sellObject" and not self.attempted
                and type(payload) is dict and set(payload) == {"type", "id", "count", "password"}
                and payload["type"] == "item" and payload["id"] == self.item_id
                and type(payload["count"]) is int and 1 <= payload["count"] <= 2147483647
                and payload["count"] == self.expected.get("count",1) and payload["password"] == ""):
            self.attempted = True
            self.session.emit({"type": "stage", "stage": "submitting", "text": "正在提交已确认数量的物品出售；不重发。"})
            reply = self._submit(route, payload)
            self.session.emit({"type": "stage", "stage": "verifying", "text": "出售已有回包，正在重新读取背包、仓库和钱包。"})
            return reply
        self.halted = True
        raise RuntimeError("库存操作边界拒绝了未列入本次确认的路由、参数或重复请求。")

    def __getattr__(self, name):
        if name == "user_agent":
            return self.user_agent
        raise AttributeError(name)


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
    pin = ""
    boundary, flow = None, None
    try:
        if len(args) != 1:
            raise ValueError("库存操作缺少运行请求。")
        request = json.loads(Path(args[0]).resolve().read_text(encoding="utf-8"))
        if request.get("schema") != 1 or not request.get("token"):
            raise ValueError("库存操作请求格式无效。")
        if os.environ.get("LANYUE_INVENTORY_CHILD_CAPABILITY") != request["token"]:
            raise PermissionError("此库存操作未由已确认的父进程授予一次性权限。")
        runtime_dir, app_dir = Path(request["runtime_dir"]).resolve(), Path(request["app_dir"]).resolve()
        deps_dir = Path(os.environ.get("LANYUE_DEPS_DIR", str(project_root / ".deps"))).resolve()
        if not runtime_dir.is_dir() or not app_dir.is_dir() or not deps_dir.is_dir():
            raise RuntimeError("库存操作隔离目录或内置引擎目录不存在。")
        if (app_dir / "account.enc").exists():
            raise RuntimeError("检测到加密账号；库存入口尚未接入加密凭据。")
        account = json.loads((app_dir / "account.local.json").read_text(encoding="utf-8-sig"))
        slot, job = request.get("slot"), request.get("job")
        if not isinstance(account, dict) or not account.get("uid") or type(slot) is not int or not 0 <= slot <= 7:
            raise ValueError("本机账号或存档槽位无效。")
        import hashlib
        profile = hashlib.sha256(str(account["uid"]).encode()).hexdigest()[:16]
        if request.get("scope") != f"{profile}:{slot}" or int(account.get("record_index",0)) != slot:
            raise ValueError("当前账号或存档发生变化")
        if request.get("with_secondary"):
            session.private = True
            pin = json.loads(sys.stdin.readline(2048))
            if not isinstance(pin, str) or not pin:
                raise ValueError("未取得二级密码")
        action = job.get("action") if isinstance(job, dict) else None
        if (not isinstance(job, dict) or action not in ("use_time_crystal", "sell_material","use_potion","use_pack")
                or job.get("scope") != request.get("scope") or not job.get("scope")):
            raise ValueError("库存动作或存档范围无效。")
        if action in ("sell_material","use_potion","use_pack"):
            exp = job.get("expected")
            if (type(job.get("item_id")) is not str or not job["item_id"].isdigit()
                    or (action!="use_pack" and (type(job.get("price")) is not int or job["price"] <= 0))
                    or type(exp) is not dict or set(exp) != ({"item_id", "count", "bag_before", "ticket_before"} | ({"pack"} if action=="use_pack" else set()))
                    or exp["item_id"] != job["item_id"] or type(exp["count"]) is not int or not 1<=exp["count"]<=2147483647
                    or type(exp["bag_before"]) is not int or exp["bag_before"] < exp["count"]
                    or type(exp["ticket_before"]) is not int or exp["ticket_before"] < 0):
                raise ValueError("库存操作确认绑定无效；未提交。")
        for entry in (str(app_dir), str(deps_dir), str(project_root), str(runtime_dir)):
            while entry in sys.path:
                sys.path.remove(entry)
        sys.path[:0] = [str(runtime_dir), str(project_root), str(deps_dir), str(app_dir)]
        os.chdir(runtime_dir)
        import teacher_trial
        import time_crystal
        session.emit({"type": "stage", "stage": "connecting", "text": "正在连接已绑定的账号，准备核对当前存档。"})
        flow, _info = teacher_trial.connect(account, slot)
        expected = job.get("expected")
        if action in ("sell_material","use_potion","use_pack"):
            import bag_warehouse
            from lanyue.inventory_sale import verify_sale
            wallet = boundary_wallet = None
            # Bind reads through the same strict boundary before any write.
            boundary = _Boundary(flow, slot, expected, session, secondary=pin, action=action, item_id=job["item_id"], price=job.get("price"))
            wallet = boundary.request("connector.roleHandler.getUserInfo", {})
            if not isinstance(wallet, dict) or wallet.get("code") != 200 or wallet.get("error") or not isinstance(wallet.get("user"), dict):
                raise RuntimeError("读取当前钱包失败；未提交。")
            user = wallet["user"]
            # The installed official SecondPassword table marks sellObject as protected.
            # Detect a configured game password before submitting instead of sending a blank value.
            if action=="sell_material" and not pin and _sale_requires_password(_info,user):
                raise _SafeSaleError("游戏账号已设置二级密码，但工作台没有启用密码。请在游戏与配置中自行保存并启用；本次没有提交出售。")
            before = bag_warehouse.state(_info, user)
            rows_before = before.get("rows")
            if not isinstance(rows_before, list):
                raise RuntimeError("读取当前背包明细失败；未提交。")
            config = {str(row["id"]): {"isSell": "1" if row.get("sellable") is True else "0", "price": row.get("price")}
                      for row in rows_before if isinstance(row, dict) and row.get("location") == "bag"}
            # Re-evaluate strict locks and official flag using the actual live read.
            from lanyue.inventory_sale import quote
            _c, eligible = quote(rows_before, config, user.get("ticket"), job["scope"])
            if type(_info.get("spirit")) is not int or _info["spirit"]<0:
                raise ValueError("灵魂余额不明确，未提交。")
            if action=="use_potion":
                from lanyue.inventory_sale import potion_quotes
                eligible=potion_quotes(rows_before,user.get("ticket"),job["scope"])
            if action=="use_pack":
                from lanyue.inventory_sale import pack_quotes,check_pack_room,pack_receipt
                eligible=pack_quotes(rows_before,user.get("ticket"),job["scope"])
            from lanyue.inventory_sale import with_quantity,currency_check
            n=expected["count"]
            eligible=[with_quantity(x,n) for x in eligible if x["expected"]["item_id"]==job["item_id"]]
            match=[x for x in eligible if x["action"]==action and x["expected"]==expected and x.get("price")==job.get("price")]
            if len(match) != 1 or user.get("ticket") != expected["ticket_before"]:
                raise ValueError("实时背包、明确锁定状态、配置售价或点券与确认不同；本次未提交。")
            session.emit({"type": "stage", "stage": "checking", "text": "当前背包、锁定、配置价格与点券匹配；即将只提交一次库存操作。"})
            if action=="use_pack":
                check_pack_room(before,expected["pack"],n)
                currency_check(expected["pack"],n,_info,user)
            if action in ("use_potion","use_pack"):
                reply=boundary.request("scene.itemHandler.useItem",{"index":0,"count":n,"id":job["item_id"]})
            else:
                reply = boundary.request("scene.itemHandler.sellObject", {"type": "item", "id": job["item_id"], "count": n, "password": ""})
            if action=="sell_material":
                _require_sale_reply(reply)
            elif not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                raise RuntimeError("服务器拒绝或未明确确认库存操作；未重发，请核对游戏内状态。")
            # Refresh through the exact same bound account/slot, then read wallet.
            after_reply = boundary.request("connector.entryHandler.entry", {"index": slot, "userAgent": boundary.user_agent})
            after_info = _entry_inventory(after_reply,_info)
            after_wallet_reply = boundary.request("connector.roleHandler.getUserInfo", {})
            if not isinstance(after_wallet_reply, dict) or after_wallet_reply.get("code") != 200 or after_wallet_reply.get("error") or not isinstance(after_wallet_reply.get("user"), dict):
                raise _SafeReceiptError("库存操作回包已收到，但刷新钱包失败；结果未确认，不重发。")
            after_user = after_wallet_reply["user"]
            after_state = bag_warehouse.state(after_info, after_user)
            wb = {k: user.get(k) for k in ("ticket", "yuanbao", "spirit", "sweepEnergy")}
            wa = {k: after_user.get(k) for k in ("ticket", "yuanbao", "spirit", "sweepEnergy")}
            wb["spirit"]=_info["spirit"]
            wa["spirit"]=after_info.get("spirit")
            if before.get("equipment")!=after_state.get("equipment"):
                raise _SafeReceiptError("操作后检测到装备变化，无法确认库存回执；未重发。")
            if action=="use_pack":
                delta=currency_check(expected["pack"],n,_info,user,after_info,after_user)
                key=expected["pack"].get("currency")
                if key and key in user and key in wa:
                    wa[key]-=delta
                gained=pack_receipt(rows_before,after_state["rows"],expected,wb,wa,delta)
                if not gained:
                    raise RuntimeError("礼包已提交，但物品或余额变化与配表不符。请核对背包，不自动重发。")
                session.emit(dict(type="result",status="done",before=dict(count=expected["bag_before"],ticket=wb["ticket"]),
                                  after=dict(count=expected["bag_before"]-n,ticket=wa["ticket"],gained=gained)))
                return 0
            if verify_sale(rows_before, after_state.get("rows"), expected, wb, wa, job["price"],potion=action=="use_potion"):
                session.emit({"type": "result", "status": "done",
                              "before": {"count": expected["bag_before"], "ticket": wb["ticket"],"spirit":wb["spirit"]},
                              "after": {"count": expected["bag_before"] - n, "ticket": wa["ticket"],"spirit":wa["spirit"]}})
            else:
                raise _SafeReceiptError("库存操作已提交，但扣料、其他物品、仓库或灵魂到账未通过严格核验；结果未确认，不重发。")
            return 0
        before = time_crystal.read(flow, slot)
        if (expected != {"crystals_before": before["crystals"], "energy_before": before["energy"]}
                or before["crystals"] < 1):
            raise ValueError("当前水晶数量或时光能量已与确认时不同；请重新只读核对，本次未提交。")
        session.emit({"type": "stage", "stage": "checking", "text": "当前水晶与能量匹配已确认快照；即将只提交一次使用。"})
        boundary = _Boundary(flow, slot, expected, session, secondary=pin)
        ok, message, report = time_crystal.use(boundary, slot, count=1, password="", report_dir=runtime_dir / "reports")
        after = report.get("after") if isinstance(report, dict) else None
        if (ok is True and report.get("phase") == "verified" and isinstance(after, dict)
                and after.get("crystals") == before["crystals"] - 1
                and after.get("energy") == before["energy"] + 1):
            session.emit({"type": "result", "status": "done", "before": before, "after": after})
        elif boundary.attempted:
            session.emit({"type": "error", "status": "failed" if report.get("phase") == "rejected" else "unknown",
                          "message": "本次使用已有提交，但没有取得严格的核验完成结果；不会重发。"})
        else:
            session.emit({"type": "error", "status": "failed", "message": "使用前核对未通过，本次没有提交。"})
    except Exception as exc:
        attempted = bool(boundary is not None and boundary.attempted)
        if isinstance(exc,(_SafeSaleError,_SafeReceiptError)):
            message=str(exc)
        else:
            message = "请核对二级密码和游戏内结果，未重发。" if getattr(session, "private", False) else str(exc).replace("\r", " ").replace("\n", " ").strip()[:260] or "库存操作子进程异常"
        session.emit({"type": "error", "status": "unknown" if attempted else "failed", "message": message})
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
