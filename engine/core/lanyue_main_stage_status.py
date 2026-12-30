# -*- coding: utf-8 -*-
"""Lanyue built-in read-only snapshot of the current save's main stages.

This entry accepts no arguments. It uses the same saved account and the same
getUserInfo / entry reads as the built-in real farm, then disconnects. It
never creates or enters a copy, fights, picks up loot, finishes a run, or
changes local settings. Only canonical stage names and integer pass counts
are emitted; all raw account data stays inside this process.
"""
import json
import sys

from lanyue_first_clear import stage_state


def manhuang_counts(info):
    records = info.get("dungeon")
    counts = []
    for mid in range(1400101, 1400114):
        row = records.get(str(mid)) if isinstance(records, dict) else None
        n = row.get("passNum") if isinstance(row, dict) else None
        counts.append(n if type(n) is int and 0 <= n <= 10**9 else None)
    return counts


def manhuang_extra(info):
    from lanyue_weekly_pve_runner import _man_state
    try:
        remain = _man_state(info)["remain"]
    except Exception:
        remain = None
    records = info.get("dungeon")
    first = records.get("48") if isinstance(records, dict) else None
    n = first.get("passNum") if isinstance(first, dict) else None
    return {"remain": remain, "main48": n if type(n) is int and 0 <= n <= 10**9 else None}


def halo_snapshot(info):
    """Expose only the stored halo reward count, never the raw profile."""
    halo = info.get("halo") if isinstance(info, dict) else None
    count = halo.get("haloRewardCnt") if isinstance(halo, dict) else None
    return {"remain": count if type(count) is int and 0 <= count <= 10**9 else None}


def _first_group_rows(info):
    """Return (groups, states): groups keep [[name, count]], states are aligned."""
    from game_version import latest_config_folder
    folder=latest_config_folder()
    records=info.get("dungeon") or {}
    if not folder or not isinstance(records,dict):
        return [], []
    try:
        table=json.loads((folder/"Dungeon.json").read_text(encoding="utf-8-sig"))
    except (ValueError,OSError):
        return [], []
    groups=[];states=[]
    from version_adaptation import stage_ids
    for label,mids in (("精英",stage_ids("elite",folder)),("绝煞",stage_ids("advanced",folder)),("噩梦",stage_ids("nightmare",folder)),
                       ("上古蛮荒",range(1400101,1400114)),("神兽森林",range(300101,300113)),
                       ("天树王",(700101,700201,700301)),("万象古树",(300113,))):
        rows=[];flags=[]
        for mid in mids:
            name=(table.get(str(mid)) or {}).get("name")
            if not isinstance(name,str) or not name:continue
            row=records.get(str(mid))
            n=row.get("passNum") if isinstance(row,dict) else None
            rows.append([name[:40],n if type(n) is int and 0<=n<=10**9 else None])
            flags.append(stage_state(records,mid))
        if rows:
            groups.append([label,rows]);states.append([label,flags])
    return groups, states


def first_pass_groups(info):
    return _first_group_rows(info)[0]


def first_pass_states(info):
    return _first_group_rows(info)[1]


def main_record_states(info, mids=None):
    records=info.get("dungeon") if isinstance(info,dict) else None
    return {str(mid): stage_state(records,mid) for mid in (mids or range(1,82))}


def payload():
    import main_farm
    from daily_auto import RECORD_INDEX

    slot_index = int(RECORD_INDEX)
    if not 0 <= slot_index <= 7:
        raise ValueError("invalid local slot")
    flow = main_farm._connect()
    try:
        slot = main_farm._slot_status(flow)
        info = main_farm._entry(flow)
        if not isinstance(slot, dict) or not isinstance(info, dict):
            raise ValueError("invalid read result")
        status = slot.get("status")
        if isinstance(status, bool) or not isinstance(status, int):
            status = None
        stages = []
        for mid in sorted(main_farm.STAGES):
            state = main_farm._stage(info, mid)
            if not isinstance(state, dict):
                raise ValueError("invalid stage record")
            raw = state.get("passNum")
            if raw in (None, ""):
                count = 0
            elif isinstance(raw, bool):
                raise ValueError("invalid pass count")
            elif isinstance(raw, int):
                count = raw
            elif isinstance(raw, str) and raw.isascii() and raw.isdigit():
                count = int(raw)
            else:
                raise ValueError("invalid pass count")
            if not 0 <= count <= 1_000_000_000:
                raise ValueError("pass count out of range")
            stages.append({"mid": int(mid), "name": str(main_farm.STAGES[mid]), "passNum": count})
        if not stages:
            raise ValueError("no stages")
        return {"slot": slot_index, "slot_status": status, "stages": stages,
                "record_states": main_record_states(info, sorted(main_farm.STAGES)),
                "manhuang": manhuang_counts(info), "mh_extra": manhuang_extra(info),
                "halo": halo_snapshot(info),"first_groups":first_pass_groups(info),
                "first_states":first_pass_states(info)}
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        return 2
    try:
        data = payload()
    except Exception:
        # Transport/login errors may include account data or config paths.
        return 1
    sys.stdout.write("__MAIN_STAGE_STATUS__" + json.dumps(data, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
