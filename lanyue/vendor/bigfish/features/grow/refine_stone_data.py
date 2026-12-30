# -*- coding: utf-8 -*-
r"""按装备强化等级推算要刷的强化石关卡（只读存档 + 配置表，不发请求）。

一、当前需要哪一阶强化石
  EquRefine.json 每行是一次强化的消耗，按 (series, refineLev) 索引；
  第 N 行是从 N-1 强化到 N 的消耗，所以「下一次强化」要读 level + 1 那一行。
  行里 consume_subType 的 101005xxx 就是该阶强化石，101005001 是万能强化石，
  哪种强化石都能当它用、但它不在精英关掉落，所以不参与选关。
  装备的 series / refineMax 在 Equipment.json；存档 equipments 节点的 level
  就是当前强化等级，level 达到 refineMax 视为已满级。满级件不再消耗强化石，
  但它当前所在的阶仍作为起点，用来预刷更高阶的强化石。

二、需要哪些阶
  取 p1/p2 防具、头盔、武器里最低的一阶作为起点，再把这一阶及更高的阶全部
  纳入；未装备的部位不参与。满级部位虽然不再消耗，但它的当前阶同样算进起点，
  这样满级后仍会继续预刷更高阶。高等级迟早要强，越往后单次消耗越大，提前
  在已经解锁的关卡里攒着；更高阶的关卡没通关前只记进 locked，不勾选。

三、映射到精英关
  精英关 Dungeon.showItemIds 里带着本关掉落的强化石；拿不到时再退回
  dropId 引用的 Drop 掉落组。只保留 passNum > 0 的关卡，即已经通关、可以
  直接刷取的关；还没解锁的阶只记进 locked，不勾选。
"""
import json
import os
import sys
import time

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import item_labels  # noqa: E402
from game_config import table  # noqa: E402
from main_progress import pass_num  # noqa: E402
from runtime_paths import static_table  # noqa: E402

# 页面与说明顺序：防具 > 头盔 > 武器
PARTS = (("armor", "防具"), ("helmet", "头盔"), ("weapon", "武器"))
STONE_PREFIX = "101005"
STONE_MIN_TIER = 2
STONE_MAX_TIER = 29


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _ids(text):
    text = str(text or "").replace(";", ",").replace("，", ",").replace("+", ",")
    return [bit.strip() for bit in text.split(",")
            if bit.strip() and bit.strip() != "-1"]


def _tier(stone_id):
    """101005009 -> 9；不是这个区间的强化石返回 None。"""
    text = str(stone_id or "")
    if not text.startswith(STONE_PREFIX) or len(text) != 9:
        return None
    value = _int(text[6:])
    if value is None or not STONE_MIN_TIER <= value <= STONE_MAX_TIER:
        return None
    return value


def _stone_name(stone_id):
    return item_labels.name_of(stone_id) or stone_id


def _refine_index():
    """(series, refineLev) -> 该次强化消耗的阶强化石 id。"""
    index = {}
    for row in (table("EquRefine") or {}).values():
        if not isinstance(row, dict):
            continue
        series = _int(row.get("series"))
        level = _int(row.get("refineLev"))
        if series is None or level is None:
            continue
        stone = next((iid for iid in _ids(row.get("consume_subType"))
                      if _tier(iid) is not None), None)
        index[(series, level)] = stone
    return index


def _stage_stones():
    """强化石 -> 掉落它的精英关；优先奖励预览，缺失时退回 Drop 掉落组。"""
    stages = []
    try:
        with open(static_table("elite_stages.json"), encoding="utf-8-sig") as stream:
            loaded = json.load(stream)
        if isinstance(loaded, list):
            stages = loaded
    except (OSError, ValueError):
        stages = []
    dungeon = table("Dungeon") or {}
    drop = table("Drop") or {}
    mapping = {}
    for item in stages:
        if not isinstance(item, dict):
            continue
        mid = _int(item.get("mid"))
        if mid is None:
            continue
        row = dungeon.get(str(mid)) or {}
        stones = {iid for iid in _ids(row.get("showItemIds"))
                  if _tier(iid) is not None}
        if not stones:
            for segment in str(row.get("dropId") or "").split(";"):
                for gid in (bit.strip() for bit in segment.split(",")):
                    group = drop.get(gid) or {}
                    stones.update(iid for iid in _ids(group.get("itemId"))
                                  if _tier(iid) is not None)
        for stone in stones:
            mapping.setdefault(stone, []).append(mid)
    return {stone: sorted(set(mids)) for stone, mids in mapping.items()}


def _role_rows(info):
    out = []
    for index, key in ((0, "p1"), (1, "p2")):
        node = (info or {}).get(key) or {}
        name = str(node.get("name") or "").strip()
        if not name:
            continue
        out.append((index, key, name, node))
    return out


def _part_row(role_name, role_index, role_key, part, label, node):
    row = {"role": role_index, "roleKey": role_key, "roleName": role_name,
           "part": part, "label": label, "empty": False, "maxed": False,
           "name": "", "id": "", "series": None, "level": 0, "refineMax": 0,
           "nextLevel": None, "stoneId": "", "stoneName": "", "tier": None}
    if not isinstance(node, dict) or not node.get("id"):
        row.update({"empty": True, "name": "未装备"})
        return row
    item_id = str(node.get("id"))
    config = (table("Equipment") or {}).get(item_id) or {}
    level = _int(node.get("level"), 0) or 0
    refine_max = _int(config.get("refineMax"), 0) or 0
    row.update({"id": item_id,
                "name": str(node.get("name") or config.get("name")
                            or item_labels.name_of(item_id) or item_id),
                "series": _int(config.get("series")),
                "level": level, "refineMax": refine_max})
    if refine_max and level >= refine_max:
        row["maxed"] = True
    else:
        row["nextLevel"] = level + 1
    return row


def state(info, slot=None):
    """返回页面/执行共用的强化石选关报告；所有异常都收在 warn 里，不中断读档。"""
    info = info if isinstance(info, dict) else {}
    warn = []
    refine = _refine_index()
    if not refine:
        warn.append("没读到 feature_config/EquRefine.json，无法按装备强化等级推算强化石")
    mapping = _stage_stones()
    if not mapping:
        warn.append("没读到 Dungeon/Drop 里的精英关强化石掉落配置")

    parts = []
    roles = _role_rows(info)
    if not roles:
        warn.append("存档里没读到角色（p1/p2），没法读取身上的装备")
    for role_index, role_key, role_name, node in roles:
        equips = node.get("equipments") or {}
        if not isinstance(equips, dict):
            equips = {}
        for part, label in PARTS:
            row = _part_row(role_name, role_index, role_key, part, label,
                            equips.get(part))
            if row["empty"]:
                parts.append(row)
                continue
            if row["maxed"]:
                # 满级件不再消耗，但当前阶仍代表进度，作为预刷更高阶的起点
                if row["series"] is not None:
                    stone = refine.get((row["series"], row["level"]))
                    if stone:
                        row.update({"stoneId": stone, "stoneName": _stone_name(stone),
                                    "tier": _tier(stone)})
                parts.append(row)
                continue
            if row["series"] is None:
                row["warn"] = "配置里没有 series，无法推算强化石"
                warn.append("%s %s %s" % (row["label"], row["name"], row["warn"]))
                parts.append(row)
                continue
            stone = refine.get((row["series"], row["nextLevel"]))
            if not stone:
                row["warn"] = "第%d级没有强化消耗配置" % row["nextLevel"]
                warn.append("%s %s %s" % (row["label"], row["name"], row["warn"]))
                parts.append(row)
                continue
            row.update({"stoneId": stone, "stoneName": _stone_name(stone),
                        "tier": _tier(stone)})
            parts.append(row)

    needed = [row for row in parts if row.get("tier") is not None]
    floor = min(needed, key=lambda row: row["tier"]) if needed else None
    selected = []
    locked = []
    mids = []
    stage_stones = {}
    if floor is not None and mapping:
        for tier in range(floor["tier"], STONE_MAX_TIER + 1):
            stone = "%s%03d" % (STONE_PREFIX, tier)
            stage_mids = mapping.get(stone) or []
            if not stage_mids:
                warn.append("%s 没有对应的精英关掉落配置" % _stone_name(stone))
                continue
            unlocked = [mid for mid in stage_mids if pass_num(info, mid) > 0]
            entry = {"id": stone, "name": _stone_name(stone), "tier": tier,
                     "mids": unlocked,
                     "lockedMids": [mid for mid in stage_mids if mid not in unlocked]}
            if unlocked:
                selected.append(entry)
                mids.extend(unlocked)
                for mid in unlocked:
                    stage_stones[str(mid)] = {"id": stone, "name": entry["name"],
                                              "tier": tier}
            else:
                locked.append(entry)

    mids = sorted(set(mids))
    reason = ""
    if not roles:
        reason = "存档里没读到角色"
    elif not refine:
        reason = "没读到强化消耗配置，无法推算强化石"
    elif not needed:
        if parts and all(row["empty"] for row in parts):
            reason = "没有读到已装备的防具、头盔或武器"
        elif any(not row["empty"] and row["maxed"] for row in parts):
            reason = "已装备的防具、头盔、武器都已满级，没有需要继续强化的强化石"
        else:
            reason = "现有装备无法推算出强化石（见下方警告）"
    elif not mapping:
        reason = "没有读到精英关强化石掉落配置"
    elif not mids:
        reason = "当前需要的强化石对应的精英关都还没通关"

    return {
        "slot": _int(slot),
        "readAt": int(time.time() * 1000),
        "parts": parts,
        "floor": floor,
        "stones": selected,
        "locked": locked,
        "mids": mids,
        "stageStones": stage_stones,
        "reason": reason,
        "warn": warn,
    }
