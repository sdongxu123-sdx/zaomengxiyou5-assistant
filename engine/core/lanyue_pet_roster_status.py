# -*- coding: utf-8 -*-
"""Product-owned read-only pet roster.

One save entry request, no extra game requests. Pet rows follow the bundled
reference's read-only merge rule: the pet equipped on either character comes
first, then the bag; the same entity is counted once. Only display fields are
emitted. Entity IDs, item IDs, account fields, raw records and transport errors
never leave this process.
"""
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SLOTS = (("armet", "护盔"), ("armour", "护甲"), ("glove", "爪套"), ("caliga", "战靴"))
TALENTS = (("physical", "physicalProgress", "体质"), ("bone", "boneProgress", "根骨"), ("capacity", "capacityProgress", "潜力"))
QUALS = (("hpQualification", "生命"), ("reHpQualification", "回血"), ("atkQualification", "攻击"), ("defQualification", "防御"))
CARRIED = (("p1", "主角色"), ("p2", "副角色"))
MAX_PETS = 80


def _integer(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _bounded(value, high=10**9):
    number = _integer(value)
    return number if number is not None and 0 <= number <= high else None


def _plain(value, limit=42):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"[\x00-\x1f\x7f<>]+", " ", value)
    return " ".join(value.split())[:limit]


def _personalities():
    for folder in sorted(ROOT.glob("cg_config_out_cg1_*"), reverse=True):
        path = folder / "PetCharacter.json"
        if not path.is_file():
            continue
        try:
            table = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(table, dict):
                continue
            result = {}
            for key, row in table.items():
                if isinstance(row, dict):
                    name = _plain(row.get("name"), 20)
                    if name:
                        result[str(_integer(key))] = name
            return result
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
    return {}


def _pets_map(info):
    """Return entity -> (pet, carried labels), preferring a carried record."""
    merged = {}
    for key, role in CARRIED:
        node = ((info.get(key) or {}).get("equipments") or {}).get("pet")
        if isinstance(node, dict):
            entity = node.get("entityId")
            if entity not in (None, ""):
                merged.setdefault(str(entity), [node, []])[1].append(role)
    bag = (info.get("bag") or {}).get("pet")
    entries = []
    if isinstance(bag, dict):
        entries = [(value, key) for key, value in bag.items() if isinstance(value, dict)]
    elif isinstance(bag, list):
        entries = [(value, None) for value in bag if isinstance(value, dict)]
    for value, fallback in entries:
        entity = value.get("entityId") or fallback
        if entity not in (None, ""):
            merged.setdefault(str(entity), [value, []])
    return merged


def _pet_row(pet, roles, team_entities, personalities):
    display = _plain(pet.get("nickName")) or _plain(pet.get("name")) or "未命名灵宠"
    character_id = _integer(pet.get("character"))
    character = personalities.get(str(character_id), "未识别") if character_id is not None else "未提供"
    talents = []
    for raw_key, progress_key, label in TALENTS:
        total = _integer(pet.get(raw_key))
        progress = pet.get(progress_key) if isinstance(pet.get(progress_key), dict) else {}
        foster = max(0, _bounded(progress.get("level"), 10**6) or 0)
        value = max(0, total - foster) if total is not None else None
        talents.append({"label": label, "value": value, "foster": foster})
    quals = [{"label": label, "value": _bounded(pet.get(key))} for key, label in QUALS]
    raw_equipment = pet.get("equipments") if isinstance(pet.get("equipments"), dict) else {}
    equipment = []
    for key, label in SLOTS:
        gear = raw_equipment.get(key)
        if not isinstance(gear, dict):
            equipment.append({"slot": label, "name": "", "level": None})
        else:
            equipment.append({"slot": label, "name": _plain(gear.get("name")) or "未命名装备", "level": _bounded(gear.get("level"), 10**6)})
    entity = str(pet.get("entityId") or "")
    return {
        "name": display,
        "level": _bounded(pet.get("level"), 10**6),
        "fightPower": _bounded(pet.get("fightPower")),
        "team": bool(entity and entity in team_entities),
        "carried": "、".join(roles),
        "character": character,
        "talent": talents,
        "quals": quals,
        "equipment": equipment,
    }


def payload():
    import teacher_trial

    account = json.loads((ROOT / "account.local.json").read_text(encoding="utf-8-sig"))
    slot = account.get("record_index", 0)
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
        raise ValueError("invalid local slot")
    flow, info = teacher_trial.connect(account, slot)
    try:
        if not isinstance(info, dict):
            raise ValueError("invalid entry payload")
        merged = _pets_map(info)
        raw_team = info.get("petTeam")
        team = {str(value) for value in raw_team if isinstance(value, (str, int)) and str(value) not in ("", "-1")} if isinstance(raw_team, list) else set()
        personalities = _personalities()
        pets = []
        for entity in list(merged)[:MAX_PETS]:
            pet, roles = merged[entity]
            pets.append(_pet_row(pet, roles, team, personalities))
        pets.sort(key=lambda row: (row["fightPower"] is None, -(row["fightPower"] or 0), row["name"]))
        return {"slot": slot, "pets": pets, "personalities_loaded": bool(personalities), "truncated": len(merged) > MAX_PETS}
    finally:
        flow.disconnect()


def main(argv=None):
    if sys.argv[1:] if argv is None else argv:
        return 2
    try:
        data = payload()
    except Exception:
        # Transport and parse exceptions can include private paths or credentials.
        return 1
    sys.stdout.write("__PET_ROSTER_STATE__" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
