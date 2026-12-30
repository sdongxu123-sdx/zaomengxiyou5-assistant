# -*- coding: utf-8 -*-
r"""装备进阶 数据层：只读存档 + 配置表，不算战力、不发请求。

一、材料消耗
  feature_config\EquAdvance.json 以「当前装备 id」为键，给出 targetId 与
  consume_subType/consume_count（客户端 modules\refine\view\AdvanceView.as:197-230）。
  玩家装备的本体在 Equipment.json 的 part = weapon / helmet / armor 三格
  （客户端 Equipment.as:236-247 的 addItem），宠物装备是 armet / armour / glove / caliga，
  本页不碰。EquAdvance 只有 isAdvance >= 1 的装备才有下一阶；648 条玩家装备行
  全部是 consume_type = "item"，消耗固定为「两基础材料 + 一 BOSS 材料」。

二、材料来源关卡（见 config_tables\main_boss_routes.json 的用法）
  关卡 Dungeon.dropId 用分号分房间，每个房间引用若干 Drop 掉落组；
  BOSS 房是独立 Dungeon（如东极妙严宫 48 → 1058），要进 BOSS 房才掉 BOSS 材料。
  少数 BOSS 材料（应龙爪、御风甲/妖尊冠/星斗锥、天狼纱/吞天灵枢/狼徽）没写进
  Drop，只出现在主线关卡的 showItemIds 里，所以来源索引把两处都收进来。
  一件装备的三项材料在 648 条玩家行里都能落到唯一一关；两基础材料决定关卡，
  BOSS 材料用来确认同一关。

三、单轮期望（只做「约几次」的估算，不参与停止判断）
  与客户端 LevelDropVo.dropByDropIdAndRole 同口径：每个怪把房间里的每个掉落组滚
  itemMaxNum 次；type=0 按权重抽一个（-1 空位占分母），type=1 逐项独立判定。
  一轮期望 = Σ房间 怪物数 × 该组的单次命中概率；进 BOSS 房时加上 BOSS 房的怪。
  配置只是基础掉率，账号的掉宝加成（VIP、福星祝福、周末在线等）不在表里，
  所以实际通常比配置值高，执行时以每次结算后读回的背包为准。

四、缺口口径
  材料和背包都按「同一材料所有件数合计」算：合计需求 − 背包已有，存量只扣一次。
  逐件拿整包库存比会误导——两件各要 165、背包 165，两件都显示够，实际只够一件。
  所以页面徽章、装备行状态和本批任务共用 poolShort 这一个缺口；材料行还会标出
  「本件多少 + 另件多少」。p1/p2 共用一份背包，合计也要跨角色：另一个角色同部位
  的装备一并计入，否则两边都会以为存量够。
  基础材料统一放到勾选装备里最靠后的那一关刷（同一阶的每关都掉同组基础材料），
  前面的关只刷本关 BOSS 材料，避免同一份存量被每关重复抵扣、哪个关都刷不满。
  只减 info.bag.item 的堆叠数量（与客户端 ConsumeManager 走 BagModelManager 同口径），
  仓库里的材料不算；仓库里的材料要手动取出后重新读取才会反映到缺口上。

五、能不能点「进阶」
  进阶请求按「单件」发（scene.equipHandler.advance，entityId + 角色序号），服务器只看
  这一件要的三样材料在不在背包里。所以 canAdvance 按单件的 need/own 判断，不用合计缺口：
  两件各要 110、背包 200 时合计还差 20（继续刷），但第一件已经够了，可以先把这一件进阶。
  合计缺口 poolShort 只决定刷材料何时停。
"""
import json
import math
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

# 页面与执行顺序：防具 > 头盔 > 武器（武器 BOSS 材料解锁最晚）
PARTS = (("armor", "防具"), ("helmet", "头盔"), ("weapon", "武器"))
PART_LABELS = dict(PARTS)
BOSS_PREFIX = "101006"  # 进阶材料里 101006xxx 是 BOSS 材料，101002/3/4 是基础材料
_INDEX = None


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _num(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _ids(text):
    parts = str(text or "").replace(";", ",").replace("，", ",").split(",")
    return [bit.strip() for bit in parts if bit.strip() and bit.strip() != "-1"]


def _json_table(name):
    try:
        with open(static_table(name), encoding="utf-8-sig") as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return None


def _load_index():
    """材料 → 关卡、关卡 → 房间/掉落组/BOSS 房，各表只读一次。"""
    global _INDEX
    if _INDEX is not None:
        return _INDEX

    drop = table("Drop") or {}
    dungeon = table("Dungeon") or {}
    routes = _json_table("main_boss_routes.json") or {}
    stages = _json_table("main_custom_stages.json")
    names = {}
    for row in (stages if isinstance(stages, list) else []):
        mid = _int((row or {}).get("mid"))
        if mid is not None:
            names[mid] = str(row.get("name") or "")

    groups = {}
    for gid, row in drop.items():
        if not isinstance(row, dict):
            continue
        # 客户端按 ";" 拆 itemId / itemProbability，两者一一对应；-1 是「空位」，
        # type=0 时它的权重占分母，不能像 _ids 那样过滤掉。
        ids = [bit.strip() for bit in str(row.get("itemId") or "")
               .replace(";", ",").replace("，", ",").split(",") if bit.strip()]
        probs = [bit.strip() for bit in str(row.get("itemProbability") or "")
                 .replace(";", ",").replace("，", ",").split(",") if bit.strip()]
        slots = []
        if len(ids) == len(probs):
            slots = [(iid, _num(raw)) for iid, raw in zip(ids, probs)]
        groups[str(gid)] = {
            "items": {iid for iid, _value in slots if iid != "-1"},
            "type": _int(row.get("type"), 1),
            "maxNum": max(1, _int(row.get("itemMaxNum"), 1) or 1),
            "slots": slots,
        }

    boss_to_mid = {}
    for mid, route in (routes or {}).items():
        if not isinstance(route, dict):
            continue
        room = _int(route.get("normal"))
        if room is not None:
            boss_to_mid[room] = _int(mid)

    stages_info = {}

    def stage(mid, name=""):
        return stages_info.setdefault(mid, {
            "mid": mid, "name": name or names.get(mid, ""), "rooms": [],
            "boss_rooms": [], "show": set(), "drop_items": set(), "boss_items": set()})

    for did, row in dungeon.items():
        if not isinstance(row, dict):
            continue
        did = _int(did)
        if did is None:
            continue
        is_main = 1 <= did <= 80
        mid = did if is_main else boss_to_mid.get(did)
        if mid is None:
            continue
        info = stage(mid)
        monster = [_int(bit) or 1 for bit in
                   str(row.get("monsterNum") or "").replace(";", ",").split(",")
                   if bit.strip()] or [1]
        rooms = []
        for index, segment in enumerate(str(row.get("dropId") or "").split(";")):
            gids = [gid for gid in (bit.strip() for bit in segment.split(",")) if gid]
            count = monster[index] if index < len(monster) else 1
            rooms.append((max(1, count), gids))
        for _count, gids in rooms:
            for gid in gids:
                info["drop_items"].update(groups.get(gid, {}).get("items", ()))
        if is_main:
            info["rooms"].extend(rooms)
            info["show"].update(_ids(row.get("showItemIds")))
        else:
            # 只有普通 BOSS 房会去刷；隐藏 BOSS 房的材料只算「来源关卡」，不算单轮期望
            normal = _int((routes.get(str(mid)) or {}).get("normal"))
            for count, gids in rooms:
                if did == normal:
                    info["boss_rooms"].append((count, gids))
                for gid in gids:
                    info["boss_items"].update(groups.get(gid, {}).get("items", ()))

    item_mids = {}
    for mid, info in stages_info.items():
        for iid in info["drop_items"] | info["boss_items"] | info["show"]:
            item_mids.setdefault(iid, set()).add(mid)

    _INDEX = {"stages": stages_info, "groups": groups, "routes": routes,
              "item_mids": item_mids}
    return _INDEX


def _expected_per_run(mid, item_id, loot):
    """单轮期望件数；材料不在这条拾取链路里时返回 0.0，掉率读不齐时返回 None。

    按客户端 LevelDropVo.dropByDropIdAndRole 的口径：每个怪把房间里的每个掉落组
    滚 itemMaxNum 次；type=0 是「按权重抽一个」（-1 也占权重，抽到空位就没东西），
    type=1 是「逐项独立判定」。配置只算基础值，账号的掉宝加成不在表里。
    """
    index = _load_index()
    info = index["stages"].get(int(mid)) or {}
    groups = index["groups"]
    rooms = list(info.get("rooms") or [])
    if loot == "boss":
        rooms += list(info.get("boss_rooms") or [])
    total = 0.0
    unknown = False
    for monster, gids in rooms:
        for gid in gids:
            group = groups.get(gid) or {}
            if item_id not in group.get("items", ()):
                continue
            slots = group.get("slots") or []
            if not slots or any(value is None for _iid, value in slots):
                unknown = True
                continue
            mine = sum(value for iid, value in slots if iid == item_id)
            if group.get("type") == 0:
                weight = sum(value for _iid, value in slots)
                per_roll = (mine / weight) if weight > 0 else 0.0
            else:
                per_roll = min(1.0, mine)
            total += per_roll * group.get("maxNum", 1) * monster
    if total > 0:
        return total
    if unknown:
        return None
    return 0.0


def _advance_row(item_id):
    row = (table("EquAdvance") or {}).get(str(item_id))
    if not isinstance(row, dict):
        return None
    if str(row.get("consume_type") or "item") != "item":
        return None
    ids = _ids(row.get("consume_subType"))
    counts = _ids(row.get("consume_count"))
    if not ids:
        return None
    materials = []
    for pos, mat_id in enumerate(ids):
        need = _int(counts[pos]) if pos < len(counts) else None
        materials.append({"id": mat_id, "need": max(0, need or 0)})
    return {"targetId": str(row.get("targetId") or ""),
            "materials": materials}


def bag_counts(info):
    """背包里每种道具的堆叠总数；仓库不在 info.bag.item 里，天然不计。"""
    items = ((info or {}).get("bag") or {}).get("item")
    counts = {}
    if isinstance(items, dict):
        for key, node in items.items():
            if not isinstance(node, dict):
                continue
            item_id = str(node.get("id") or key)
            counts[item_id] = counts.get(item_id, 0) + (_int(node.get("count"), 0) or 0)
    return counts


def _role_list(info):
    out = []
    for index, key in enumerate(("p1", "p2")):
        node = (info or {}).get(key) or {}
        if not str(node.get("name") or "").strip():
            continue
        out.append({"index": index, "key": key,
                    "name": str(node.get("name")),
                    "level": _int(node.get("level"), 0)})
    return out


def _resolve_stage(materials):
    """三项材料来源关卡的唯一交集；解析不了返回 (None, 候选)。"""
    index = _load_index()
    sets = [index["item_mids"].get(mat["id"]) or set() for mat in materials]
    if not sets or any(not s for s in sets):
        return None, sorted(set().union(*sets)) if sets else []
    common = set.intersection(*sets)
    if not common:
        return None, sorted(set().union(*sets))
    return max(common), sorted(common)


def _can_advance(row):
    """单件口径：背包够这一件的三样材料就能进阶，不看别的件还差多少。"""
    mats = row.get("materials") or []
    return bool(row.get("entityId") and row.get("targetId") and mats
                and all(mat["own"] >= mat["need"] for mat in mats))


def _part_row(info, counts, role_key, part):
    label = PART_LABELS[part]
    equipments = ((info.get(role_key) or {}).get("equipments") or {})
    node = equipments.get(part) if isinstance(equipments, dict) else None
    row = {"part": part, "label": label, "empty": False, "maxed": False,
           "warn": [], "materials": [], "stage": None, "entityId": "",
           "canAdvance": False,
           "short": 0, "autoShort": 0, "manualShort": 0, "runs": None}
    if not isinstance(node, dict) or not node.get("id"):
        row.update({"empty": True, "status": "empty",
                    "name": "未装备"})
        return row
    item_id = str(node.get("id"))
    config = (table("Equipment") or {}).get(item_id) or {}
    advance = _advance_row(item_id)
    row.update({
        "id": item_id,
        "entityId": str(node.get("entityId") or ""),
        "name": str(node.get("name") or config.get("name")
                    or item_labels.name_of(item_id) or item_id),
        "level": _int(node.get("level"), 0),
        "targetId": (advance or {}).get("targetId", ""),
        "targetName": item_labels.name_of((advance or {}).get("targetId", "")) or "",
    })
    if advance is None or _int(config.get("isAdvance"), 0) < 1:
        row.update({"maxed": True, "status": "maxed"})
        return row

    mid, _candidates = _resolve_stage(advance["materials"])
    if mid is None:
        missing = [item_labels.name_of(mat["id"]) or mat["id"]
                   for mat in advance["materials"]
                   if not _load_index()["item_mids"].get(mat["id"])]
        row["status"] = "unresolved"
        row["warn"].append("找不到三项材料同场掉落的关卡%s；本地配置可能还没收录这一阶"
                           % ("（缺 %s）" % "、".join(missing) if missing else ""))
        row["materials"] = [{"id": mat["id"],
                             "name": item_labels.name_of(mat["id"]) or mat["id"],
                             "need": mat["need"], "own": counts.get(mat["id"], 0),
                             "short": max(0, mat["need"] - counts.get(mat["id"], 0)),
                             "boss": mat["id"].startswith(BOSS_PREFIX),
                             "auto": False, "perRun": None, "runs": None}
                            for mat in advance["materials"]]
        row["short"] = sum(mat["short"] for mat in row["materials"])
        row["canAdvance"] = _can_advance(row)
        return row

    index = _load_index()
    stage = index["stages"][mid]
    route = (index["routes"].get(str(mid)) or {})
    loot = "boss" if _int(route.get("normal")) is not None else "small"
    cleared = pass_num(info, mid) > 0
    row["stage"] = {"mid": mid, "name": stage.get("name") or ("第%d关" % mid),
                    "loot": loot,
                    "bossRoom": _int(route.get("normal")),
                    "cleared": cleared}

    for mat in advance["materials"]:
        own = counts.get(mat["id"], 0)
        short = max(0, mat["need"] - own)
        per_run = _expected_per_run(mid, mat["id"], loot)
        auto = per_run != 0
        runs = None
        if short > 0 and per_run and per_run > 0:
            runs = int(math.ceil(short / per_run))
        row["materials"].append({
            "id": mat["id"],
            "name": item_labels.name_of(mat["id"]) or mat["id"],
            "need": mat["need"], "own": own, "short": short,
            "boss": mat["id"].startswith(BOSS_PREFIX),
            "auto": auto,
            "perRun": None if per_run is None else round(per_run, 3),
            "runs": runs,
        })
        row["short"] += short
        if short > 0:
            if auto:
                row["autoShort"] += short
            else:
                row["manualShort"] += short
                row["warn"].append(
                    "%s 不在「%s」的掉落组里（只在奖励预览），只能开材料礼包或手动获取"
                    % (item_labels.name_of(mat["id"]) or mat["id"], row["stage"]["name"]))
    known = [mat["runs"] for mat in row["materials"]
             if mat["short"] > 0 and mat["auto"] and mat["runs"] is not None]
    if known:
        row["runs"] = max(known)

    if row["short"] <= 0:
        row["status"] = "ready"
    elif not cleared:
        row["status"] = "locked"
        row["warn"].append("第%d关还没通关，刷材料要成功结算，先手动打通这一关"
                           % mid)
    elif row["autoShort"] <= 0:
        row["status"] = "manual"
    else:
        row["status"] = "farm"
    row["canAdvance"] = _can_advance(row)
    return row


def _rate(mid, item_id, stage):
    value = _expected_per_run(mid, item_id, stage["loot"])
    return value if value is None else round(value, 3)


def _pool(rows):
    """把同一材料在各件装备上的需求合计，背包存量只扣一次。

    逐件拿整包库存比会都显示「够」：两件各要 165、背包正好 165，看起来都能进阶，
    实际上只够一件。合计需求写回每件材料的 poolNeed/poolShort，徽章、装备行状态、
    本批任务统一按这个口径；share 留给页面标出「本件多少 + 另件多少」。
    """
    groups = {}
    for row in rows:
        for mat in row.get("materials") or []:
            groups.setdefault(mat["id"], []).append((row, mat))
    for items in groups.values():
        need = sum(mat["need"] for _row, mat in items)
        own = max(mat["own"] for _row, mat in items)
        short = max(0, need - own)
        share = [{"part": row["part"], "label": row.get("label") or row["part"],
                  "role": row.get("role"), "need": mat["need"]}
                 for row, mat in items]
        for _row, mat in items:
            mat["poolNeed"] = need
            mat["poolShort"] = short
            mat["share"] = share
    for row in rows:
        mats = row.get("materials") or []
        if not mats:
            continue
        for mat in mats:
            mat["runs"] = (int(math.ceil(mat["poolShort"] / mat["perRun"]))
                           if mat["poolShort"] > 0 and mat.get("perRun") else None)
        row["short"] = sum(mat["poolShort"] for mat in mats)
        row["autoShort"] = sum(mat["poolShort"] for mat in mats if mat["auto"])
        row["manualShort"] = row["short"] - row["autoShort"]
        row["runs"] = max((mat["runs"] for mat in mats if mat.get("runs")),
                          default=None)
        if row.get("status") == "unresolved":
            continue
        if row["short"] <= 0:
            row["status"] = "ready"
        elif not (row.get("stage") or {}).get("cleared"):
            row["status"] = "locked"
        elif row["autoShort"] <= 0:
            row["status"] = "manual"
        else:
            row["status"] = "farm"


def _tasks(rows):
    """按关卡合并所有角色（p1/p2 共用背包）的装备，出这批要刷的关卡。

    两件事：
    一、同一材料跨装备、跨角色先累加需求，背包存量只扣一次；逐件扣会把同一份
        存量减 N 次，看起来都齐了，实际还差一截。每件装备都要参与合计——单件
        自己的缺口为 0 不代表合计够（另一件也在抢同一份存量），不能只挑 farm 行。
    二、基础材料统一放到勾选装备里最靠后的那一关：同一阶的每关都掉同组基础材料，
        前面的关只刷本关 BOSS 材料。否则每关都拿同一份存量另算一遍，几关都刷不满。
    """
    active = [row for row in rows
              if row.get("stage") and row.get("materials")
              and row.get("status") != "unresolved"]
    if not active:
        return []
    stage_of = {}
    for row in active:
        stage_of.setdefault(int(row["stage"]["mid"]), row["stage"])
    cleared = [mid for mid, stage in stage_of.items() if stage.get("cleared")]
    final = max(cleared) if cleared else max(stage_of)

    totals = {}
    for row in active:
        mid = int(row["stage"]["mid"])
        for mat in row.get("materials") or []:
            hit = totals.setdefault(mat["id"], {
                "name": mat["name"], "need": 0, "own": mat["own"], "by_mid": {}})
            hit["need"] += mat["need"]
            hit["own"] = max(hit["own"], mat["own"])
            slot = hit["by_mid"].setdefault(mid, {"parts": [], "auto": False})
            if row["part"] not in slot["parts"]:
                slot["parts"].append(row["part"])
            slot["auto"] = slot["auto"] or bool(mat["auto"])

    tasks = {}

    def task_at(mid):
        task = tasks.get(mid)
        if task is None:
            stage = stage_of[mid]
            task = tasks[mid] = {
                "mid": mid, "name": stage["name"], "loot": stage["loot"],
                "bossRoom": stage["bossRoom"], "cleared": stage["cleared"],
                "parts": [], "materials": {}, "manual": {}, "runs": None,
            }
        return task

    for mat_id, hit in totals.items():
        short = max(0, hit["need"] - hit["own"])
        if short <= 0:
            continue
        auto_mids = [mid for mid, slot in hit["by_mid"].items() if slot["auto"]]
        if auto_mids:
            # 最后一关也掉这件材料（同一阶都掉），就把需求并到那一关一起刷
            if _rate(final, mat_id, stage_of[final]) != 0:
                target = final
            else:
                target = max(auto_mids)
            target_task = task_at(target)
            target_task["materials"][mat_id] = {
                "id": mat_id, "name": hit["name"], "need": hit["need"],
                "own": hit["own"], "short": short,
                "perRun": _rate(target, mat_id, stage_of[target])}
        else:
            target = max(hit["by_mid"])
            target_task = task_at(target)
            target_task["manual"][mat_id] = {
                "id": mat_id, "name": hit["name"], "need": hit["need"],
                "own": hit["own"], "short": short, "perRun": 0}
        for slot in hit["by_mid"].values():
            for part in slot["parts"]:
                if part not in target_task["parts"]:
                    target_task["parts"].append(part)

    order = {part: pos for pos, (part, _label) in enumerate(PARTS)}
    out = []
    for mid in sorted(tasks):
        task = tasks[mid]
        runs = None
        for mat in task["materials"].values():
            if mat["perRun"] and mat["perRun"] > 0:
                need = int(math.ceil(mat["short"] / mat["perRun"]))
                runs = need if runs is None else max(runs, need)
        task["runs"] = runs
        task["materials"] = list(task["materials"].values())
        task["manual"] = list(task["manual"].values())
        task["parts"].sort(key=lambda part: order.get(part, 9))
        out.append(task)
    return out


def state(info, slot=None, role=None, parts=None):
    """页面/执行共用的载荷。

    role 只决定返回哪个角色的装备表，parts 决定装备格；tasks 始终把存档里所有
    角色、勾选装备格的装备合在一起算，因为 p1/p2 共用一份背包，各算各的会都刷不满。
    """
    info = info if isinstance(info, dict) else {}
    wanted = [part for part, _label in PARTS if parts is None or part in parts]
    counts = bag_counts(info)
    roles_out = []
    all_rows = []
    for item in _role_list(info):
        rows = [_part_row(info, counts, item["key"], part) for part in wanted]
        for row in rows:
            row["role"] = item["index"]
        all_rows.extend(rows)
        if role is not None and item["index"] != int(role):
            continue
        roles_out.append(dict(item, parts=rows))
    _pool(all_rows)
    tasks = _tasks(all_rows)
    for item in roles_out:
        item["tasks"] = tasks
    warn = []
    if not roles_out:
        warn.append("存档里没读到角色（p1/p2），没法读取身上的装备")
    if not (table("EquAdvance") or {}):
        warn.append("没读到 feature_config/EquAdvance.json，装备进阶消耗表为空")
    if not _load_index()["item_mids"]:
        warn.append("没读到 Drop/Dungeon 配置，材料无法映射到关卡")
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "readAt": int(time.time() * 1000),
        "parts": [{"key": part, "label": label} for part, label in PARTS],
        "roles": roles_out,
        "stageRates": _stage_rates(all_rows),
        "warn": warn,
    }


def _stage_rates(rows):
    """{关卡: {材料: 单轮期望}}：页面按勾选合并时要用最靠后那关的掉率。"""
    stages = {}
    ids = set()
    for row in rows:
        if row.get("stage"):
            stages.setdefault(int(row["stage"]["mid"]), row["stage"])
        for mat in row.get("materials") or []:
            ids.add(mat["id"])
    return {str(mid): {item_id: _rate(mid, item_id, stage) for item_id in sorted(ids)}
            for mid, stage in stages.items()}
