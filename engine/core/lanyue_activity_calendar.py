# -*- coding: utf-8 -*-
"""Lanyue's local limited-event calendar, read only from bundled official tables.

No account, socket, game transport or write routine is imported here. Dates
come from the newest complete local cg1 package; the snapshot is not a saved
schedule of event dates. A time window is not proof that this account is
eligible or has rewards. Raw config rows and internal error messages never
leave this process.
"""
import json
import re
import sys
from datetime import datetime, timedelta

STATUSES = ("open", "weekday_closed", "future", "expired", "unknown")
ENAME = re.compile(r"^[A-Z0-9_]{3,64}$")


def _plain(value, limit=60):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"[\x00-\x1f\x7f<>]+", " ", value)
    value = " ".join(value.split())[:limit]
    return re.sub(r"(?i)(token|password|cookie)\s*[=:]\s*\S+", r"\1=[已隐藏]", value)


def _iso(value):
    if not isinstance(value, str) or len(value) > 40:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() != timedelta(hours=8):
            return ""
        return value
    except ValueError:
        return ""


def payload(now=None):
    from activity_availability import availability_snapshot, RULES
    from game_version import beijing_now

    current = beijing_now(now)
    states = availability_snapshot(current)
    activities = []
    source = ""
    for key in sorted(RULES):
        row = states.get(key)
        if key not in RULES or not isinstance(row, dict):
            continue
        status = row.get("status")
        start, end = _iso(row.get("start")), _iso(row.get("end"))
        name = _plain(row.get("name")) or "未识别限时活动"
        if status not in STATUSES:
            status = "unknown"
        if status != "unknown" and (not start or not end):
            status = "unknown"
        if status != "unknown" and datetime.fromisoformat(start) > datetime.fromisoformat(end):
            status = "unknown"
        if status == "unknown":
            name = name or "未识别限时活动"
        activities.append({"key": key, "status": status, "name": name, "start": start, "end": end})
        candidate = row.get("source")
        if not source and isinstance(candidate, str) and re.fullmatch(r"cg_config_out_cg1_[0-9]{8}_[0-9]+", candidate):
            source = candidate
    return {
        "observed_at": current.isoformat(timespec="seconds"),
        "source": source,
        "activities": activities,
    }


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv):
        return 2
    try:
        data = payload()
    except Exception:
        return 1
    sys.stdout.write("__ACTIVITY_CALENDAR_STATE__" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
