# -*- coding: utf-8 -*-
"""Read-only growth activity snapshot; never refreshes, accepts or claims."""

import json
import sys


def _integer(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _snapshot(flow, info):
    from lanyue_liveness_claim import _state, _tables
    tasks, tiers = _tables()
    state = _state(info)
    rows = info.get("quest")
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise RuntimeError("任务记录格式不明")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        qid = _integer(row.get("id"))
        if qid in tasks and qid not in by_id:
            status = _integer(row.get("status"))
            if status not in (0, 1, 2, 3):
                raise RuntimeError("任务状态不明")
            current = None
            progress = row.get("progress")
            if isinstance(progress, dict) and len(progress) == 1:
                value = next(iter(progress.values()))
                if isinstance(value, (str, int)) and not isinstance(value, bool):
                    try:
                        value = int(value)
                    except ValueError:
                        value = None
                    if value is not None and 0 <= value <= 10**7:
                        current = value
            by_id[qid] = {"id": qid, "name": tasks[qid]["name"], "point": tasks[qid]["point"],
                           "status": status, "current": current}
    return {
        "daily": state["daily"], "weekly": state["weekly"],
        "daily_claimed": sorted(state["daily_claimed"]),
        "weekly_claimed": sorted(state["weekly_claimed"]),
        "tasks": [by_id[qid] for qid in sorted(by_id)],
        "tiers": [{"id": rid, "kind": kind, "need": need} for rid, kind, need in tiers],
    }


def main(argv=None):
    if argv if argv is not None else sys.argv[1:]:
        return 2
    try:
        import daily_auto as da
        import teacher_trial as tt
        flow = info = None
        try:
            account = {"uid": da.UID, "username": da.USERNAME,
                       "cookies": da.COOKIES, "record_index": int(da.RECORD_INDEX)}
            flow, info = tt.connect(account, int(da.RECORD_INDEX))
            payload = _snapshot(flow, info)
        finally:
            if flow is not None:
                try:
                    flow.disconnect()
                except Exception:
                    pass
        sys.stdout.write("__LIVENESS_STATE__" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
