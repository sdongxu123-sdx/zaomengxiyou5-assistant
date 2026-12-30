# -*- coding: utf-8 -*-
"""懒月工作台：在明确指定的空存档槽创建角色（真实游戏写入）。

协议依据：大肥鱼助手 features/account/new_record_run.py 的 create_role。
只允许显式 --confirm-create；一次进程只发一次 createRecord，绝不自动重试、
不刷级、不领奖、不消费货币。失败不打印账号、Cookie、令牌或原始响应。
退出码 0 表示服务器返回创建成功且带新角色记录；其他退出码均不证明未创建。
"""
from __future__ import annotations

import json
import sys

ROLES = {2001: "孙悟空", 2002: "唐三藏", 2003: "小龙女", 2004: "二郎神", 2005: "猪八戒", 2006: "沙悟净", 2007: "小白龙", 2008: "瑶瑶"}
MARKER = "__ROLE_CREATE_STATE__"


def _arguments(argv):
    if len(argv) != 5 or argv[0] != "--slot" or argv[2] != "--role" or argv[4] != "--confirm-create":
        raise ValueError("fixed arguments required")
    if len(argv[1]) != 1 or argv[1] not in "01234567" or not argv[3].isdigit():
        raise ValueError("invalid slot or role")
    slot, role = int(argv[1]), int(argv[3])
    if role not in ROLES:
        raise ValueError("unknown role")
    return slot, role


def create(flow, slot, role):
    reply = flow.request("connector.roleHandler.createRecord", {"index": slot, "isNewPlayer": True, "roleId1": role})
    if not isinstance(reply, dict) or reply.get("error") or reply.get("code") != 200:
        raise RuntimeError("creation not confirmed")
    if not isinstance(reply.get("record"), dict):
        raise RuntimeError("missing created record")
    return {"created": True, "slot": slot, "role_id": role, "role_name": ROLES[role]}


def payload(slot, role):
    import main_farm
    flow = main_farm._connect()
    try:
        return create(flow, slot, role)
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass


def main(argv=None):
    try:
        slot, role = _arguments(list(sys.argv[1:] if argv is None else argv))
        result = payload(slot, role)
    except Exception:
        return 1
    sys.stdout.write(MARKER + json.dumps(result, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
