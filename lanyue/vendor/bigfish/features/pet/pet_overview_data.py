# -*- coding: utf-8 -*-
r"""灵宠一览：只读解析存档里的灵宠（含角色身上携带的）与装备，算出战力前三只的进阶材料缺口。

数据全部来自 connector.entryHandler.entry 的 info，读一次零额外请求：
  宠物列表 = info.bag.pet + p1/p2 的 equipments.pet（客户端同款合并方式，
  4.78\com\ywxgame\models\manager\PetHorseManager.as:191-244，装备上的那只不在背包里）；
  宠物装备在 pet.equipments 的 armet / armour / glove / caliga 四格
  （4.78\models\vo\players\Equipment.as:524-541、PetEquipModule.as:66 的左页签顺序）。

字段与判定：
  资质 = hpQualification / reHpQualification / atkQualification / defQualification，
        上限取 feature_config\Pet.json 里同名字段 "a;b" 的 b
        （4.78\models\vo\PetConfigVO.as:123-135）；
  天赋 = 体质 / 根骨 / 潜力 = physical / bone / capacity，培养值在 *_Progress.level，
        展示口径同 PHAttributeView.updateGenius（基础值 + 培养）；
  性格 = character → feature_config\PetCharacter.json；
  进阶 = EquAdvance.json 按装备 id 查 targetId / consume_subType / consume_count
        （4.78\modules\petEquip\view\AdvanceView.as:95-191）；查不到就是客户端那句
        「该宠物装备当前版本不能进阶」；
  材料来源 = config_tables\forest_rewards.json（300101~300112 每关每位置的材料），
        单次掉率取 feature_config\Drop.json 里该材料的 itemProbability
        （忽略「装备材料奖励」那种一包多件的行）。

消耗只算背包 info.bag.item：客户端 ConsumeManager 取数走
BagModelManager.getUseItemNumById（ConsumeManager.as:88、BagModelManager.as:569-577），
仓库里的材料不算，页面提示里会写明。

推荐口径（算法）：
  装备优先：前三只宠物有部位空着，且背包（info.bag.equip 里 equType=1 的普通
  宠物装备）也没有同部位备件时，先推荐神兽森林第一关（300101）：只有第一关的
  前四个奖励位置掉基础装备，第二关起只掉进阶材料。执行前还要用
  getSelectMonster 核对今日选中部位，见 selected_parts()。
  材料次之：按战力顺序逐只处理，每只比较四件装备各自的下一阶材料，选材料所在
  森林关卡最低的一件（不是强化 level）。背包够这一件就标记可自动进阶，成功后
  重算下一阶；仍不足才生成该宠物的材料关推荐，保证先补低阶、再补高阶。背包库存
  按前三只的候选顺序预留，不能让多件装备重复使用同一份材料。
  轮次 = max(ceil(缺口 / 掉率))（一关四个位置同场各滚一次，所以取最大）；
  装备行固定第一，材料行按宠物战力顺序排列；等级不够的关只标注不推荐。
"""
import json
import math
import time

import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from game_config import table
from runtime_paths import static_table
import item_labels
import pet_collect_data as pcd

SLOT_ORDER = ("armet", "armour", "glove", "caliga")
SLOT_LABELS = {"armet": "护盔", "armour": "护甲", "glove": "爪套", "caliga": "战靴"}
# 神兽森林奖励位置（1~4）→ 宠物装备部位；第 5 个「完全体」不掉装备。
_POSITION_PARTS = (("头部", "armet"), ("背部", "armour"),
                   ("前爪", "glove"), ("后肢", "caliga"))
QUAL_FIELDS = (
    ("hp", "生命", "hpQualification"),
    ("reHp", "回血", "reHpQualification"),
    ("atk", "攻击", "atkQualification"),
    ("def", "防御", "defQualification"),
)
TALENT_FIELDS = (
    ("physical", "体质", "physicalProgress"),
    ("bone", "根骨", "boneProgress"),
    ("capacity", "潜力", "capacityProgress"),
)
TALENT_TIPS = {"体质": "影响耐力消耗和耐力恢复",
               "根骨": "影响潜能效果",
               "潜力": "影响潜能的最大数量"}
TOP_N = 3
_FOREST = None
_DROP_PROB = None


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


def _pair_max(text):
    try:
        return int(str(text or "").split(";")[1])
    except (IndexError, ValueError):
        return None


def forest_stages():
    """神兽森林 12 关：{stageId: {"name", "materials": {...}, "positions": [...]}}。"""
    global _FOREST
    if _FOREST is not None:
        return _FOREST
    try:
        with open(static_table("forest_rewards.json"), encoding="utf-8") as stream:
            raw = json.load(stream)
    except (OSError, ValueError):
        raw = {}
    stages = {}
    for stage_id, row in (raw or {}).items():
        if not isinstance(row, dict):
            continue
        mats = {}
        for pos in row.get("positions") or []:
            for mat in (pos or {}).get("materials") or []:
                mid = str((mat or {}).get("id") or "")
                if mid and mid not in mats:
                    mats[mid] = {"id": mid,
                                 "name": str(mat.get("name") or item_labels.name_of(mid)),
                                 "position": str(pos.get("position") or "")}
        stages[str(stage_id)] = {"name": str(row.get("name") or ""),
                                 "materials": mats,
                                 "positions": row.get("positions") or []}
    _FOREST = stages
    return _FOREST


def drop_probability(material_id):
    """材料单次掉率：取 Drop 里「-进阶材料」那一行；读不到返回 None。"""
    global _DROP_PROB
    if _DROP_PROB is None:
        prob = {}
        for row in (table("Drop") or {}).values():
            if not isinstance(row, dict):
                continue
            ids = [x for x in str(row.get("itemId") or "").split(";") if x.strip()]
            if len(ids) != 1:
                continue
            value = _num(row.get("itemProbability"))
            if value is None or value <= 0:
                continue
            describe = str(row.get("describe") or "")
            strong = "进阶材料" in describe or "洗练材料" in describe
            old = prob.get(ids[0])
            if old is None or (strong and not old[1]):
                prob[ids[0]] = (value, strong)
        _DROP_PROB = {k: v[0] for k, v in prob.items()}
    return _DROP_PROB.get(str(material_id))


def bag_counts(info):
    items = ((info or {}).get("bag") or {}).get("item")
    counts = {}
    if isinstance(items, dict):
        for key, node in items.items():
            if not isinstance(node, dict):
                continue
            item_id = str(node.get("id") or key)
            count = _int(node.get("count"), 0) or 0
            counts[item_id] = counts.get(item_id, 0) + count
    return counts


def bag_pet_equipment(info):
    """背包里的普通宠物装备（info.bag.equip，equType=1），逐件返回。

    客户端 BagModelManager.initData 把 `param1.equip` 装进 equipsBag，
    宠物装备和人物装备同在这个包里，靠配表 part（armet/armour/glove/caliga）
    区分；equType=2 是特定宠物的「魂装」，不能当通用备件，所以只认 equType=1。
    """
    raw = ((info or {}).get("bag") or {}).get("equip")
    if isinstance(raw, dict):
        nodes = list(raw.values())
    elif isinstance(raw, (list, tuple)):
        nodes = list(raw)
    else:
        nodes = []
    equips = table("Equipment") or {}
    rows = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        item_id = str(node.get("id") or "")
        config = (equips or {}).get(item_id) if isinstance(equips, dict) else None
        part = str(node.get("part") or (config or {}).get("part") or "")
        if part not in SLOT_ORDER:
            continue
        equ_type = _int(node.get("equType"))
        if equ_type is None:
            equ_type = _int((config or {}).get("equType"))
        if equ_type != 1:
            continue
        rows.append({"id": item_id, "part": part,
                     "name": str(node.get("name") or item_labels.name_of(item_id) or item_id),
                     "level": _int(node.get("level"), 0)})
    return rows


def equipment_gaps(info, pets):
    """前三只宠物的空部位 vs 背包备件，返回每个部位明细（只列有空部位的）。

    need = 空着该部位的件数；own = 背包同部位备件数；short = max(0, need-own)。
    背包备件只认 bag.equip，穿在别的宠物身上或放仓库的不算——与材料「只算背包」同口径。
    """
    spares = {}
    for row in bag_pet_equipment(info):
        spares[row["part"]] = spares.get(row["part"], 0) + 1
    need, owners = {}, {}
    for pet in pets:
        for item in pet.get("equipments") or []:
            if not item.get("empty"):
                continue
            slot = item["slot"]
            need[slot] = need.get(slot, 0) + 1
            owners.setdefault(slot, []).append(pet["name"])
    gaps = []
    for slot in SLOT_ORDER:
        count = need.get(slot, 0)
        if not count:
            continue
        own = spares.get(slot, 0)
        gaps.append({"slot": slot,
                     "slotLabel": SLOT_LABELS[slot],
                     "need": count,
                     "own": own,
                     "short": max(0, count - own),
                     "pets": owners.get(slot, [])})
    return gaps


def selected_parts(selected, stage_id=None):
    """getSelectMonster 回包 → 今日该关选中位置对应的装备部位集合。

    selected 形如 {"300101": {"700101": ...}}；位置顺序取 forest_rewards.json 的
    positions，头部/背部/前爪/后肢对应护盔/护甲/爪套/战靴，第 5 个「完全体」
    不掉装备，所以返回空集。读不到就返回空集（执行侧按材料关回落）。
    """
    if not isinstance(selected, dict):
        return set()
    stages = forest_stages()
    stage_id = str(stage_id or (min(stages, key=lambda sid: int(sid)) if stages else ""))
    chosen = selected.get(stage_id)
    if chosen is None:
        chosen = selected.get(_int(stage_id))
    if not isinstance(chosen, dict):
        chosen = {}
    chosen_ids = {str(key) for key in chosen}
    positions = (stages.get(stage_id) or {}).get("positions") or []
    result = set()
    for index, pos in enumerate(positions):
        if index >= len(_POSITION_PARTS):
            break
        if str((pos or {}).get("monster_id")) not in chosen_ids:
            continue
        label = str((pos or {}).get("position") or "")
        for key, slot in _POSITION_PARTS:
            if key in label:
                result.add(slot)
                break
    return result


def equipment_recommend(info, pets, stages, dungeons, player_level):
    """空部位（背包也无同部位备件）→ 推荐神兽森林第一关。

    返回 (推荐行或 None, 全部空部位明细)；执行前还要核对今日选中部位。
    """
    gaps = equipment_gaps(info, pets)
    short = [g for g in gaps if g["short"] > 0]
    if not short or not stages:
        return None, gaps
    stage_id = min(stages, key=lambda sid: int(sid))
    stage = stages[stage_id]
    need_level = _int(((dungeons or {}).get(stage_id) or {}).get("needLevel"), 0) or 0
    total = sum(g["short"] for g in short)
    return {
        "stageId": stage_id,
        "stageName": stage["name"],
        "needLevel": need_level,
        "levelOk": need_level <= player_level,
        "kind": "equipment",
        "conditional": True,  # 执行前用 getSelectMonster 核对今日选中部位
        "pieces": total,
        "items": total,
        "materials": [g["slotLabel"] for g in short],
        "gaps": [{"materialName": g["slotLabel"], "short": g["short"],
                  "own": g["own"], "need": g["need"], "runs": None}
                 for g in short],
        "parts": short,
        "runs": None,
        "days": None,
    }, gaps


def _carried(info):
    """entityId → "p1"/"p2"：角色身上携带的宠物。"""
    carried = {}
    for key in ("p1", "p2"):
        node = ((info or {}).get(key) or {}).get("equipments") or {}
        pet = node.get("pet") if isinstance(node, dict) else None
        if isinstance(pet, dict) and pet.get("entityId"):
            carried.setdefault(str(pet["entityId"]), key)
    return carried


def _equipment_advance(item_id):
    row = (table("EquAdvance") or {}).get(str(item_id))
    if not isinstance(row, dict):
        return None
    if str(row.get("consume_type") or "item") != "item":
        return None
    ids = [x for x in str(row.get("consume_subType") or "").replace(";", ",").split(",")
           if x.strip()]
    counts = [x for x in str(row.get("consume_count") or "").replace(";", ",").split(",")
              if x.strip()]
    materials = []
    for index, mat_id in enumerate(ids):
        count = _int(counts[index]) if index < len(counts) else None
        if count is None:
            count = _int(counts[0]) if len(counts) == 1 else 1
        materials.append({"id": mat_id,
                          "name": item_labels.name_of(mat_id),
                          "count": count})
    return {
        "targetId": str(row.get("targetId") or ""),
        "targetName": item_labels.name_of(row.get("targetId")) or "",
        "materials": materials,
        "ticket": _int(row.get("equAdvanceTicket"), -1),
    }


def _equipment_rows(pet):
    equipments = pet.get("equipments") if isinstance(pet.get("equipments"), dict) else {}
    rows = []
    for slot in SLOT_ORDER:
        item = equipments.get(slot)
        if not isinstance(item, dict):
            rows.append({"slot": slot, "slotLabel": SLOT_LABELS[slot], "empty": True})
            continue
        item_id = str(item.get("id") or "")
        advance = _equipment_advance(item_id)
        rows.append({
            "slot": slot,
            "slotLabel": SLOT_LABELS[slot],
            "empty": False,
            "entityId": str(item.get("entityId") or item.get("_id") or ""),
            "id": item_id,
            "name": str(item.get("name") or item_labels.name_of(item_id) or item_id),
            "level": _int(item.get("level"), 0),
            "quality": _int(item.get("quality"), 0),
            "advanceable": advance is not None,
            "targetId": (advance or {}).get("targetId", ""),
            "targetName": (advance or {}).get("targetName", ""),
            "materials": (advance or {}).get("materials", []),
            "ticket": (advance or {}).get("ticket", -1),
        })
    return rows


def _character(pet):
    cid = _int(pet.get("character"))
    row = (table("PetCharacter") or {}).get(str(cid)) if cid is not None else None
    if not isinstance(row, dict):
        return {"id": cid, "name": "", "describe": ""}
    return {"id": cid,
            "name": str(row.get("name") or ""),
            "describe": str(row.get("describe") or "")}


def _talent(pet):
    rows = []
    for key, label, progress_key in TALENT_FIELDS:
        total = _int(pet.get(key))
        progress = pet.get(progress_key) if isinstance(pet.get(progress_key), dict) else {}
        foster = _int(progress.get("level"), 0) or 0
        rows.append({"key": key, "label": label,
                     "value": (total - foster) if total is not None else None,
                     "foster": foster, "tip": TALENT_TIPS[label]})
    return rows


def _quals(pet, config):
    rows = []
    for key, label, field in QUAL_FIELDS:
        rows.append({"key": key, "label": label,
                     "value": _int(pet.get(field)),
                     "max": _pair_max((config or {}).get(field))})
    return rows


def pet_rows(info):
    """灵宠列表：背包 + 身上携带，战力降序。"""
    info = info if isinstance(info, dict) else {}
    carried = _carried(info)
    team = {str(x) for x in (info.get("petTeam") or []) if x not in (None, "", "-1")}
    pets_cfg = table("Pet")
    rows = []
    for entity_id, pet in pcd.pets_map(info).items():
        if not isinstance(pet, dict):
            continue
        pet_id = str(pet.get("id") or "")
        config = (pets_cfg or {}).get(pet_id) if isinstance(pets_cfg, dict) else None
        equipments = _equipment_rows(pet)
        rows.append({
            "entityId": str(entity_id),
            "id": pet_id,
            "name": str(pet.get("nickName") or pet.get("name")
                        or item_labels.name_of(pet_id) or pet_id),
            "level": _int(pet.get("level")),
            "quality": _int(pet.get("quality"), 0),
            "fightPower": _int(pet.get("fightPower")),
            "team": str(entity_id) in team,
            "carried": carried.get(str(entity_id), ""),
            "character": _character(pet),
            "talent": _talent(pet),
            "quals": _quals(pet, config),
            "equipments": equipments,
        })
    rows.sort(key=lambda r: (r["fightPower"] is None, -(r["fightPower"] or 0), r["name"]))
    return rows


def _material_stages():
    """材料 id -> 森林来源；setdefault 保留较低关卡。"""
    sources = {}
    for stage_id, stage in forest_stages().items():
        for mat_id, mat in stage["materials"].items():
            sources.setdefault(mat_id, {"stageId": stage_id,
                                       "stageName": stage["name"],
                                       "position": mat["position"]})
    return sources


def _lowest_advance_item(pet, remaining, sources):
    """四件装备分别只看下一阶，按材料来源关卡选最低；同关按固定部位顺序。"""
    candidates = []
    for item in pet["equipments"]:
        if item.get("empty") or not item.get("advanceable"):
            continue
        advance = _equipment_advance(item["id"])
        if not advance or not advance.get("targetId") or not advance.get("materials"):
            continue
        config = (table("Equipment") or {}).get(item["id"]) or {}
        if _int(config.get("isAdvance"), 0) < 1:
            continue
        materials = []
        for mat in advance["materials"]:
            own = remaining.get(mat["id"], 0)
            source = sources.get(mat["id"]) or {}
            materials.append(dict(mat, own=own, short=max(0, mat["count"] - own),
                                  stageId=source.get("stageId"),
                                  stageName=source.get("stageName", "")))
        # 同阶需要多种材料时，以最高材料关作为这件装备的补齐关卡。
        order = max((_int(mat.get("stageId"), 999999) or 999999 for mat in materials),
                    default=999999)
        candidates.append((order, SLOT_ORDER.index(item["slot"]), item, advance, materials))
    if not candidates:
        return None
    _order, _slot, item, advance, materials = min(candidates, key=lambda row: row[:2])
    ready = bool(item.get("entityId") and all(mat["short"] <= 0 for mat in materials))
    return {
        "petEntityId": pet["entityId"], "petName": pet["name"],
        "fightPower": pet["fightPower"], "slot": item["slot"],
        "slotLabel": item["slotLabel"], "entityId": item.get("entityId", ""),
        "equipmentId": item["id"], "equipmentName": item["name"],
        "targetId": advance.get("targetId", ""),
        "targetName": advance.get("targetName", ""),
        "materials": materials, "ready": ready,
        "order": _order,
        "status": "ready" if ready else "farm",
    }


def advance_targets(info, top_n=TOP_N):
    """按战力取前三只各自的最低材料装备，按材料关深浅全局排序后串行预留。

    均衡进阶：缺材料的宠物不再挡住后面的宠物——三只的低阶装备先一起进阶完
    （材料关浅、往往同一种材料），再轮到深关，保证三只保持同一品质，
    多余的低阶材料不会被某一只独占，可以出售腾背包格。
    就绪的目标预留材料（执行层会真消耗），未就绪的只做农场计划不占用库存。
    执行层成功进阶一只后必须重算，同一只可以继续补它的下一阶。
    """
    info = info if isinstance(info, dict) else {}
    top = pet_rows(info)[:top_n]
    remaining = bag_counts(info)
    sources = _material_stages()
    # 先各自按全量背包算一次初始目标，用它的材料关深浅决定处理顺序
    ranked = []
    for index, pet in enumerate(top):
        target = _lowest_advance_item(pet, remaining, sources)
        if target is None:
            continue
        ranked.append((target["order"], index, pet))
    ranked.sort(key=lambda row: (row[0], row[1]))
    targets = []
    for _order, index, pet in ranked:
        target = _lowest_advance_item(pet, remaining, sources)
        if target is None:
            continue
        target["petRank"] = index + 1
        targets.append(target)
        if target["ready"]:
            for mat in target["materials"]:
                remaining[mat["id"]] = max(0, remaining.get(mat["id"], 0) - mat["count"])
    return top, targets


def advance_plan(info, top_n=TOP_N):
    """前三只各自最低阶装备的材料缺口与关卡推荐。"""
    info = info if isinstance(info, dict) else {}
    pets = pet_rows(info)
    top, targets = advance_targets(info, top_n)
    stages = forest_stages()

    material_stage = _material_stages()

    pieces = []
    demand = {}
    for order, target in enumerate(targets):
        for mat in target["materials"]:
            mat_id = mat["id"]
            source = material_stage.get(mat_id) or {}
            if mat["short"] <= 0:
                continue  # 已预留给前一件的材料不能再给后面的缺口重复抵扣。
            demand.setdefault(mat_id, {"materialId": mat_id,
                                       "materialName": mat["name"],
                                       "need": 0, "short": 0, "own": mat["own"],
                                       "pieces": 0, "order": order,
                                       "stageId": source.get("stageId"),
                                       "stageName": source.get("stageName", ""),
                                       "probability": drop_probability(mat_id)})
            demand[mat_id]["need"] += mat["count"]
            demand[mat_id]["short"] += mat["short"]
            demand[mat_id]["own"] = max(mat["own"], demand[mat_id]["own"])
            demand[mat_id]["pieces"] += 1
            demand[mat_id]["order"] = min(order, demand[mat_id]["order"])
            pieces.append({
                "petName": target["petName"], "petEntityId": target["petEntityId"],
                "fightPower": target["fightPower"], "slot": target["slot"],
                "slotLabel": target["slotLabel"],
                "equipmentName": target["equipmentName"],
                "targetName": target["targetName"], "materialId": mat_id,
                "materialName": mat["name"], "count": mat["count"],
                "own": mat["own"], "short": mat["short"],
            })

    materials = []
    for row in demand.values():
        prob = row["probability"]
        runs = int(math.ceil(row["short"] / prob)) if prob else None
        materials.append(dict(row, runs=runs))
    materials.sort(key=lambda r: (r["order"], r["stageId"] or "999999", r["materialId"]))

    player_level = max(_int(((info.get(k) or {}).get("level")), 0) or 0
                       for k in ("p1", "p2"))
    dungeons = table("Dungeon")
    daily_max = 4  # 神兽森林 12 关共享每日次数（DungeonHelper type25）
    for stage_id in stages:
        cap = _int(((dungeons or {}).get(stage_id) or {}).get("dailyCountMax"))
        if cap:
            daily_max = cap
            break
    recommend = []
    for stage_id, stage in stages.items():
        rows = [m for m in materials if m["stageId"] == stage_id and m["short"] > 0]
        if not rows:
            continue
        runs = 0
        known = True
        for row in rows:
            if row["runs"] is None:
                known = False
            else:
                runs = max(runs, row["runs"])
        need_level = _int(((dungeons or {}).get(stage_id) or {}).get("needLevel"), 0) or 0
        recommend.append({
            "stageId": stage_id, "stageName": stage["name"], "needLevel": need_level,
            "levelOk": need_level <= player_level, "kind": "advance",
            "order": min(r["order"] for r in rows),
            "petNames": list(dict.fromkeys(p["petName"] for p in pieces
                                           if p["materialId"] in {r["materialId"] for r in rows})),
            "pieces": sum(r["pieces"] for r in rows),
            "items": sum(r["short"] for r in rows),
            "materials": [r["materialName"] for r in rows],
            "gaps": [{"materialName": r["materialName"], "short": r["short"],
                      "own": r["own"], "need": r["need"], "runs": r["runs"]}
                     for r in rows],
            "runs": runs if known else None,
            "days": (int((runs + daily_max - 1) // daily_max) if known else None),
        })
    recommend.sort(key=lambda r: (not r["levelOk"], r["order"], r["needLevel"], r["stageId"]))
    equipment, equip_gaps = equipment_recommend(info, top, stages, dungeons, player_level)
    if equipment:
        recommend.insert(0, equipment)
    for index, row in enumerate(recommend, 1):
        row["rank"] = index

    used = 0
    records = info.get("dungeon") if isinstance(info.get("dungeon"), dict) else {}
    for stage_id in stages:
        used += _int((records.get(stage_id) or {}).get("dailyCount"), 0) or 0

    return {
        "pets": pets, "top": top, "pieces": pieces, "materials": materials,
        "advanceTargets": targets, "recommend": recommend,
        "readyCount": sum(1 for row in targets if row["ready"]), "equipment": equipment,
        "equipmentGaps": equip_gaps, "playerLevel": player_level,
        "todayLeft": max(0, daily_max - used), "dailyMax": daily_max,
    }


def state(info, slot=None):
    """页面载荷：灵宠表 + 前三只进阶材料 + 神兽森林推荐。"""
    info = info if isinstance(info, dict) else {}
    plan = advance_plan(info)
    pets = plan["pets"]
    warn = []
    if not pets:
        warn.append("存档里没读到灵宠（bag.pet 与 p1/p2 身上都没有）："
                    "先确认这次进档是否带上了宠物数据。")
    else:
        equipment = plan.get("equipment")
        if equipment:
            detail = "、".join("%s缺%d件" % (g["slotLabel"], g["short"])
                              for g in equipment["parts"])
            warn.append("前三只宠物有部位没装备、背包也没有同部位备件（%s）："
                        "优先打神兽森林第一关，执行前会核对今日选中部位。" % detail)
        if not (plan["recommend"] or plan["materials"]):
            warn.append("前三只宠物没有可进阶的装备，暂时没有推荐关卡。")
        elif not plan["recommend"]:
            warn.append("前三只最低阶装备的进阶材料已齐；执行森林自动推荐时会自动进阶，"
                        "只读查看不会消耗材料。")
        if not forest_stages():
            warn.append("没读到 config_tables/forest_rewards.json，"
                        "无法把材料映射到神兽森林关卡。")
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "hasPets": bool(pets),
        "topCount": len(plan["top"]),
        "readAt": int(time.time() * 1000),
        "plan": plan,
        "warn": warn,
    }
