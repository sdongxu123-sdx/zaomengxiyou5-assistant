# -*- coding: utf-8 -*-
"""懒月工作台：只读取账号的八个角色存档槽，不进入存档、不创建或删除角色。

固定无参。输出只含槽位号、状态、角色展示名和等级，不含账号、令牌、Cookie、
原始服务器响应或角色/实体编号。所有异常静默为非零退出码。
"""
from __future__ import annotations

import json
import sys

MARKER = "__ROLE_RECORDS_STATE__"


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _level(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 100000 else None


def _member(value):
    if not isinstance(value, dict):
        return None
    name = _text(value.get("name"), 40)
    if not name:
        return None
    member={"name": name, "level": _level(value.get("level"))}
    # Only export the locally verified official activity name, not the
    # raw character ID, private entity identifiers or unrelated record data.
    try:
        from lanyue_xianjing_runner import title_for_role_id
        title=title_for_role_id(value.get("charId"))
        if title and title!="仙晶任务":member["activity_name"]=title
    except (ImportError, OSError, ValueError, TypeError):pass
    return member


def collect(raw):
    if not isinstance(raw, dict) or raw.get("error") or raw.get("code") != 200:
        raise ValueError("record listing was not confirmed")
    user = raw.get("user")
    if not isinstance(user, dict):
        raise ValueError("missing account record list")
    records = user.get("records")
    if not isinstance(records, list) or not 1 <= len(records) <= 8:
        raise ValueError("invalid record list")
    rows = []
    seen = set()
    for raw_row in records:
        if not isinstance(raw_row, dict):
            raise ValueError("invalid record")
        index = raw_row.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 7 or index in seen:
            raise ValueError("invalid slot index")
        status = raw_row.get("status")
        if status is not None and (isinstance(status, bool) or not isinstance(status, int)):
            raise ValueError("invalid slot status")
        seen.add(index)
        rows.append({"index": index, "status": status, "p1": _member(raw_row.get("p1")), "p2": _member(raw_row.get("p2"))})
    return sorted(rows, key=lambda row: row["index"])


def payload():
    import main_farm
    from daily_auto import RECORD_INDEX
    flow = main_farm._connect()
    try:
        raw = flow.request("connector.roleHandler.getUserInfo", {})
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass
    return {"active_slot": int(RECORD_INDEX), "slots": collect(raw)}


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv):
        return 2
    try:
        value = payload()
    except Exception:
        return 1
    sys.stdout.write(MARKER + json.dumps(value, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
