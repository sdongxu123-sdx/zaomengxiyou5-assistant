# -*- coding: utf-8 -*-
"""Read-only status for the three pet collection workstations.

Derived from the game's collectData contract and the supplied reference's
read-only state rules. This product-owned adapter takes no arguments. It signs
in only to read the save with the fixed entry request, classifies using the
server-supplied millisecond timestamp, and emits a small whitelisted payload.
It never calls a reward, restart, recall, finish, recruit or shop request and
never emits raw save records, entity ids, account fields or transport errors.
"""
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SLOT_COUNT = 3
DEFAULT_GEAR_HOURS = (3, 6, 12)


def _integer(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _plain_name(value, limit=80):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _catalog():
    """Names and duration tabs come only from the bundled latest game table."""
    for folder in sorted(ROOT.glob("cg_config_out_cg1_*"), reverse=True):
        path = folder / "Collect.json"
        if not path.is_file():
            continue
        try:
            table = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(table, dict):
            continue
        result = {}
        for row in table.values():
            if not isinstance(row, dict):
                continue
            key = _integer(row.get("id"))
            if key is None:
                continue
            raw_hours = str(row.get("collectGear") or "")
            hours = []
            for part in raw_hours.replace(";", ",").split(","):
                item = _integer(part)
                if item is None or item <= 0 or item > 24 * 30:
                    hours = []
                    break
                hours.append(item)
            result[str(key)] = {
                "name": _plain_name(row.get("name")),
                "hours": hours or list(DEFAULT_GEAR_HOURS),
            }
        return result
    return {}


def _slot(pos, record, has_field, server_time, catalog):
    if not has_field:
        return {"pos": pos, "state": "unknown", "material": "", "gear_text": "",
                "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None}
    if record is None:
        return {"pos": pos, "state": "idle", "material": "", "gear_text": "",
                "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None}
    if not isinstance(record, dict):
        return {"pos": pos, "state": "unknown", "material": "", "gear_text": "",
                "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None}
    collect_id = _integer(record.get("collectId"))
    config = catalog.get(str(collect_id)) if collect_id is not None else None
    material = (config or {}).get("name") or ("未识别材料" if collect_id is not None else "")
    gear = _integer(record.get("gear"))
    hours = (config or {}).get("hours") or list(DEFAULT_GEAR_HOURS)
    gear_text = f"{hours[gear]} 小时" if gear is not None and 0 <= gear < len(hours) else "时长档位未知"
    pet = record.get("pet") if isinstance(record.get("pet"), dict) else {}
    pet_name = _plain_name(pet.get("name") or pet.get("nickName"), 42)
    pet_level = _integer(pet.get("level"))
    if pet_level is None or pet_level < 0 or pet_level > 100000:
        pet_level = None
    output_count = _integer(record.get("outputCount"))
    if output_count is None or output_count < 0:
        output_count = None
    reward = _integer(record.get("reward"))
    finish = _integer(record.get("finishTime"))
    if reward is None:
        state, remain = "unknown", None
    elif reward != 0:
        state, remain = "claimed", None
    elif server_time is None or finish is None:
        state, remain = "unknown", None
    elif finish > server_time:
        state, remain = "running", finish - server_time
    else:
        state, remain = "claimable", 0
    return {"pos": pos, "state": state, "material": material, "gear_text": gear_text,
            "pet_name": pet_name, "pet_level": pet_level, "remain_ms": remain,
            "output_count": output_count}


def payload():
    import teacher_trial

    account = json.loads((ROOT / "account.local.json").read_text(encoding="utf-8-sig"))
    slot = account.get("record_index", 0)
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
        raise ValueError("invalid local slot")
    flow, info = teacher_trial.connect(account, slot)
    try:
        server_time = _integer(info.get("serverTime"))
        if server_time is not None and server_time <= 0:
            server_time = None
        records = info.get("collectData")
        has_field = isinstance(records, dict)
        catalog = _catalog()
        slots = [_slot(pos, records.get(str(pos)) if has_field else None, has_field,
                       server_time, catalog) for pos in range(SLOT_COUNT)]
        return {"server_time": server_time, "has_field": has_field, "slots": slots,
                "config_loaded": bool(catalog)}
    finally:
        flow.disconnect()


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv):
        return 2
    try:
        data = payload()
    except Exception:
        # Transport/login exceptions can include private paths or credentials.
        return 1
    sys.stdout.write("__PET_COLLECT_STATE__" + json.dumps(data, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
