# -*- coding: utf-8 -*-
"""法宝 数据层：只解析存档与配置表，不发任何请求。

数据来源（见 docs/api-analysis/系统-法宝.md）：
  背包里的法宝   info.bag.magicWeapon（客户端 BagModelManager.initData 读的就是这个键）
  穿在身上的那件 info.p1.equipments.amulet / info.p2.equipments.amulet
  属性数值      服务器已经算好写在法宝节点上（hpMax/mpMax/atk/phyDef/reHP/reMP/
                growthRate/fiveElements/level/srValue），本地不重算；
                战力例外，按 PowerAttribute[1] 权重本地乘加（与客户端同算法）
  升级消耗      MagicweaponLev["{法宝id}_{当前等级}"]，查不到即满级
  灵符孔位      Magicweapon.hole + 节点里的 inlay
  九宫玄塔推荐  先锁定已拥有的最高层法宝：下一级材料够就虚拟扣掉往后看，
                推荐第一个缺材料的级（同层）；满级后查下一层 Dungeon.prevId
                的主线关是否通关，没解锁向下兼容旧法宝，解锁了按
                MagicweaponLev["{id}_0"] 合成消耗推荐新法宝缺口；
                该法宝 item 等级 ≥ 7 时精英第 N 层可进
                （DungeonHelper.magicweaponLevel 17 = order 1 的 7 级）

刻意不做的事：不按 1 级配表兜底成假属性（缺字段就显示未下发），
不碰点券档（材料/灵魂不够一律判为不能升级），不把未拥有的法宝塞进列表。
"""
import math
import re

import game_config
import item_labels

QUALITY_NAMES = ("普通", "优秀", "精良", "史诗", "传说", "神器", "上古",
                 "圣器", "邪灵", "深渊")
# 与客户端 PropColor.COLORS 同值（modules/utils/prop/PropColor.as:26）
QUALITY_COLORS = ("#ffffff", "#00ff00", "#1e63ff", "#bc00d2", "#f6ff00",
                  "#ea0000", "#ff7300", "#f34b7d", "#646464", "#96000c")

# 五行编号 -> 名称/颜色（ItemVo.fiveElementNames / fiveElementColors）
ELEMENTS = {
    1: ("白虎", "#ffffff"),
    2: ("青龙", "#006600"),
    3: ("玄武", "#0000ff"),
    4: ("朱雀", "#ff0000"),
    5: ("黄麟", "#ffff00"),
}
ELEMENT_ORDER = (1, 2, 3, 4, 5)

ATTR_FIELDS = (
    ("hpMax", "生命"), ("mpMax", "魔法"), ("atk", "攻击"),
    ("phyDef", "防御"), ("reHP", "回血"), ("reMP", "回魔"),
)

# 升级消耗里出现这些货币时一律视为点券档，页面与脚本都不发请求
PAID_CURRENCIES = ("ticket", "rechargeMoney", "rechargeMoney2", "baoquan")

ROLE_KEYS = ("p1", "p2")

# 战力权重字段，与 FightPowerManager.getFightPowerByItemVo 的求和项同序
COMBAT_FIELDS = ("hpMax", "mpMax", "atk", "phyDef", "hit", "dodge",
                 "critical", "toughness", "lucky", "guardian", "reHP", "reMP")


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _num(value, default=None):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _table(name):
    return game_config.table(name) or {}


# ---------- 角色 ----------

def roles(info):
    """存档里真实存在的角色；index 就是装备接口里的 index（0=p1，1=p2）。"""
    out = []
    for index, key in enumerate(ROLE_KEYS):
        node = (info or {}).get(key) or {}
        name = str(node.get("name") or "").strip()
        if not name:
            continue
        out.append({"index": index, "key": key, "name": name,
                    "level": _int(node.get("level"), 0)})
    return out


def equipped_node(info, index):
    key = ROLE_KEYS[index] if 0 <= index < len(ROLE_KEYS) else None
    if key is None:
        return None
    node = (((info or {}).get(key) or {}).get("equipments") or {}).get("amulet")
    return node if isinstance(node, dict) and node.get("entityId") else None


def _bag_nodes(info):
    bag = ((info or {}).get("bag") or {})
    nodes = bag.get("magicWeapon")
    if not isinstance(nodes, dict) or not nodes:
        nodes = bag.get("amulet")
    if isinstance(nodes, dict):
        return [n for n in nodes.values() if isinstance(n, dict)]
    if isinstance(nodes, list):
        return [n for n in nodes if isinstance(n, dict)]
    return []


def _spirit(info):
    value = (info or {}).get("spirit")
    if value is None:
        for key in ROLE_KEYS:
            node = (info or {}).get(key) or {}
            if node.get("spirit") is not None:
                value = node.get("spirit")
                break
    return _int(value)


def _ticket(info):
    value = (info or {}).get("pointTicket")
    if value is None:
        for key in ROLE_KEYS:
            node = (info or {}).get(key) or {}
            if node.get("pointTicket") is not None:
                value = node.get("pointTicket")
                break
    return _int(value)


def wallet(info):
    return {"spirit": _spirit(info), "ticket": _ticket(info)}


# ---------- 展示字段 ----------

def quality_of(value):
    if value is None:
        return {"value": -1, "name": "未知", "color": "#8b98ad"}
    q = _int(value, -1)
    if q is None or q < 0 or q >= len(QUALITY_NAMES):
        return {"value": -1, "name": "未知", "color": "#8b98ad"}
    return {"value": q, "name": QUALITY_NAMES[q], "color": QUALITY_COLORS[q]}


def elements_of(value):
    """服务器下发的是数组（如 [1]、[1,3]），配表里是字符串（如 "1,2,3,4,5"），两种都收。"""
    if isinstance(value, (list, tuple, set)):
        bits = value
    elif isinstance(value, str):
        bits = value.replace(";", ",").split(",")
    elif value is None:
        bits = ()
    else:
        bits = (value,)
    out = []
    for bit in bits:
        code = _int(bit)
        if code in ELEMENTS:
            name, color = ELEMENTS[code]
            out.append({"code": code, "name": name, "color": color})
    order = {code: i for i, code in enumerate(ELEMENT_ORDER)}
    out.sort(key=lambda row: order.get(row["code"], 99))
    return out


def _config(node):
    return _table("Magicweapon").get(str(node.get("id"))) or {}


def growth_of(node, cfg):
    """成长值 + 配表区间（"32;65"）；区间只用于画进度条，不参与数值计算。"""
    growth = _num(node.get("growthRate"))
    if growth is None:
        growth = _num(node.get("growth"))
    parts = str(cfg.get("growthRate") or "").split(";")
    low = _num(parts[0]) if len(parts) > 0 else None
    high = _num(parts[1]) if len(parts) > 1 else None
    return {"value": growth, "min": low, "max": high}


def runes_of(node, cfg, info=None):
    """灵符孔位：hole 来自配置，已镶嵌项来自节点的 inlay。

    inlay 可能是 {pos: id} 或 {pos: {id, name, ...}}，两种都收。
    """
    hole = _int(cfg.get("hole"), 0) or 0
    raw = node.get("inlay")
    items = []
    if isinstance(raw, dict):
        pairs = raw.items()
    elif isinstance(raw, list):
        pairs = enumerate(raw)
    else:
        pairs = []
    rune_names = {}
    bag_rune = ((info or {}).get("bag") or {}).get("rune")
    if isinstance(bag_rune, dict):
        for key, value in bag_rune.items():
            if isinstance(value, dict) and value.get("entityId"):
                rune_names[str(value.get("entityId"))] = value.get("name")
    for pos, value in pairs:
        if isinstance(value, dict):
            rid = value.get("id")
            name = value.get("name")
        else:
            rid = value
            name = None
        rid = _int(rid)
        if not rid:
            continue
        if not name:
            name = item_labels.name_of(rid) or rune_names.get(str(rid)) or ("灵符 %s" % rid)
        items.append({"pos": str(pos), "id": rid, "name": name})
    items.sort(key=lambda row: str(row["pos"]))
    return {"hole": hole, "filled": len(items), "items": items}


def _attrs(node):
    rows = []
    for field, label in ATTR_FIELDS:
        value = node.get(field)
        if value is None:
            text = "未下发"
        else:
            number = _num(value)
            text = ("%d" % round(number)) if number is not None else "未下发"
        rows.append({"field": field, "label": label, "text": text})
    return rows


def combat_of(node):
    """战力：与客户端 FightPowerManager.getFightPowerByItemVo 同算法。

    权重取 PowerAttribute 第 1 行，乘加后 Math.round（AS3 对正数是四舍五入）。
    缺权重配表时不猜数值，返回 None，页面显示「未下发」。
    """
    cfg = _table("PowerAttribute").get("1")
    if not isinstance(cfg, dict):
        return None
    total = 0.0
    for field in COMBAT_FIELDS:
        value = _num(node.get(field))
        weight = _num(cfg.get(field))
        if value is None or weight is None:
            continue
        total += value * weight
    return int(math.floor(total + 0.5))


# ---------- 升级 ----------

def _cost_name(kind, sub_type):
    if kind == "coin":
        return item_labels.resource_name(sub_type) or sub_type
    return item_labels.name_of(sub_type) or sub_type


def upgrade_of(node, info=None):
    """当前等级的下一级消耗；查不到消耗行 = 已满级。

    返回 {"maxed", "costs":[{kind,type,name,need,have,enough}],
          "enough", "paid", "reason"}。
    """
    level = _int(node.get("level"), 0) or 0
    row = _table("MagicweaponLev").get("%s_%s" % (node.get("id"), level))
    if not isinstance(row, dict):
        return {"maxed": True, "costs": [], "enough": False, "paid": False,
                "reason": "已满级或配表没有 %s_%s" % (node.get("id"), level)}
    types = str(row.get("consume_type") or "").split(";")
    subs = str(row.get("consume_subType") or "").split(";")
    counts = str(row.get("consume_count") or "").split(";")
    bag = ((info or {}).get("bag") or {}).get("item") or {}
    coins = wallet(info or {})
    costs, paid = [], False
    for kind, sub, count in zip(types, subs, counts):
        kind = kind.strip()
        sub = sub.strip()
        if not kind or not sub:
            continue
        if kind == "coin":
            need = _int(count, 0) or 0
            have = coins.get(sub)
            if have is None:
                coins.update({"spirit": _spirit(info), "ticket": _ticket(info)})
                have = coins.get(sub)
            if sub in PAID_CURRENCIES:
                paid = True
            costs.append({"kind": "coin", "type": sub, "name": _cost_name(kind, sub),
                          "need": need, "have": have,
                          "enough": have is not None and have >= need})
            continue
        ids = [bit.strip() for bit in sub.split(",") if bit.strip()]
        needs = [bit.strip() for bit in count.split(",") if bit.strip()]
        for index, item_id in enumerate(ids):
            need = _int(needs[index] if index < len(needs) else needs[-1], 0) or 0
            node_item = bag.get(str(item_id)) or {}
            have = _int(node_item.get("count"), 0) or 0
            costs.append({"kind": "item", "type": item_id,
                          "name": _cost_name(kind, item_id),
                          "need": need, "have": have, "enough": have >= need})
    enough = bool(costs) and all(row["enough"] for row in costs)
    reason = ""
    if paid:
        reason = "消耗里含点券类货币，本页不升级"
    elif not costs:
        reason = "配表没有可读的消耗"
    elif not enough:
        reason = "材料/灵魂不足"
    return {"maxed": False, "costs": costs, "enough": enough and not paid,
            "paid": paid, "reason": reason,
            "toLevel": level + 1}


# ---------- 九宫玄塔推荐 ----------

NINE_NORMAL_FIRST = 100011
NINE_ELITE_FIRST = 100101
_NINE_STAGES = None


def _dungeon_passed(info, mid):
    record = (((info or {}).get("dungeon") or {}).get(str(mid)) or {})
    return (_int(record.get("passNum"), 0) or 0) > 0


def _power_of(text):
    hit = re.search(r"推荐战力[：:]\s*(\d+)", str(text or ""))
    return _int(hit.group(1), 0) if hit else 0


def nine_stages():
    """九宫玄塔 1~9 层：普通/精英关卡、对应法宝、材料与精英门槛。"""
    global _NINE_STAGES
    if _NINE_STAGES is not None:
        return _NINE_STAGES
    dungeons = _table("Dungeon")
    helpers = _table("DungeonHelper")
    drops = _table("Drop")
    configs = _table("Magicweapon")
    stages = {}
    for elite_id, helper in helpers.items():
        if not isinstance(helper, dict):
            continue
        if str(helper.get("openModule") or "") != "nineTower":
            continue
        if (_int(helper.get("type"), 0) or 0) != 8:
            continue
        elite_mid = _int(helper.get("id") or elite_id, 0) or 0
        layer = elite_mid - (NINE_ELITE_FIRST - 1)
        if layer < 1 or layer > 9:
            continue
        normal_mid = NINE_NORMAL_FIRST + (layer - 1) * 10
        elite_row = dungeons.get(str(elite_mid)) or {}
        normal_row = dungeons.get(str(normal_mid)) or {}

        material_id, per_run = None, 2
        ids = [x.strip() for x in str(elite_row.get("dropId") or "")
                .replace(",", ";").split(";") if x.strip() not in ("", "-1")]
        for drop_id in ids:
            drop = drops.get(drop_id) or {}
            parts_ids = [x.strip() for x in str(drop.get("itemId") or "").split(";")]
            parts_prob = [x.strip() for x in str(drop.get("itemProbability") or "").split(";")]
            if not parts_ids or not parts_prob:
                continue
            if not all(prob in ("1", "100", "100.0") for prob in parts_prob):
                continue
            for item_id in parts_ids:
                if item_id.startswith("1013010") and material_id is None:
                    material_id = item_id
                    per_run = _int(str(drop.get("itemMaxNum") or "2").split(";")[0], 2) or 2
        if not material_id:
            continue

        elite_weapon_id = _int(helper.get("magicweaponId"), 0) or 0
        order = _int((configs.get(str(elite_weapon_id)) or {}).get("order"), 1) or 1
        elite_absolute = _int(helper.get("magicweaponLevel"), 0) or 0
        elite_item_level = max(0, elite_absolute - order * 10)
        stages[layer] = {
            "layer": layer,
            "normalId": str(normal_mid),
            "normalName": str(normal_row.get("name") or ""),
            "normalNeedLevel": _int(normal_row.get("needLevel"), 0) or 0,
            "eliteId": str(elite_mid),
            "eliteName": str(elite_row.get("name") or ""),
            "eliteWeaponId": elite_weapon_id,
            "eliteWeaponName": str((configs.get(str(elite_weapon_id)) or {}).get("name") or ""),
            "eliteItemLevel": elite_item_level,
            "materialId": material_id,
            "materialName": item_labels.name_of(material_id) or material_id,
            "perRun": per_run,
            "power": _power_of(helper.get("describe")),
        }
    _NINE_STAGES = stages
    return stages


def _stock_of(info):
    bag = ((info or {}).get("bag") or {}).get("item") or {}
    return {str(key): _int(node.get("count"), 0) or 0
            for key, node in bag.items() if isinstance(node, dict)}


def _cost_have(cost, stock):
    if cost.get("kind") == "item":
        return stock.get(str(cost.get("type")), 0)
    return cost.get("have")


def _walk_levels(row, info, stock, by_material):
    """从当前等级往后走：材料够的级虚拟扣掉继续看，停在第一个缺材料的级。

    返回 (status, level, upgrade, covered)：
      gap     该级缺九宫玄塔材料，刷塔能补（level 是扣完够升的级之后停下的等级）
      maxed   一路够升到满级（covered = 可连升的级数）
      blocked 该级缺的是灵魂/非塔材料或含点券，刷塔帮不上
    """
    level = _int(row.get("level"), 0) or 0
    spirit = _spirit(info)
    covered = 0
    while True:
        upgrade = upgrade_of({"id": row.get("id"), "level": level}, info)
        if upgrade.get("maxed"):
            return "maxed", level, upgrade, covered
        costs = upgrade.get("costs") or []
        if upgrade.get("paid"):
            return "blocked", level, upgrade, covered
        enough = True
        for cost in costs:
            have = spirit if cost.get("type") == "spirit" else _cost_have(cost, stock)
            if have is None or have < (cost.get("need") or 0):
                enough = False
                break
        if not enough:
            tower_short = any(
                c.get("kind") == "item" and str(c.get("type")) in by_material
                and stock.get(str(c.get("type")), 0) < (c.get("need") or 0)
                for c in costs)
            return ("gap" if tower_short else "blocked"), level, upgrade, covered
        for cost in costs:
            need = cost.get("need") or 0
            if cost.get("kind") == "item":
                key = str(cost.get("type"))
                stock[key] = stock.get(key, 0) - need
            elif cost.get("type") == "spirit" and spirit is not None:
                spirit -= need
        covered += 1
        level += 1


def _upgrade_gap(row, level, upgrade, covered, stock, info, by_material):
    """停在 level 的升级缺口；精英门槛按升完够升的级之后的等级判。"""
    costs = [c for c in (upgrade.get("costs") or [])
             if c.get("kind") == "item" and str(c.get("type")) in by_material
             and stock.get(str(c.get("type")), 0) < (c.get("need") or 0)]
    cost = max(costs, key=lambda c: (c.get("need") or 0) - stock.get(str(c.get("type")), 0))
    material_id = str(cost.get("type"))
    stage = by_material[material_id]
    need = _int(cost.get("need"), 0) or 0
    own = stock.get(material_id, 0)
    short = max(0, need - own)
    same_weapon = (_int(row.get("id"), 0) or 0) == stage["eliteWeaponId"]
    level_ok = same_weapon and level >= stage["eliteItemLevel"]
    normal_cleared = _dungeon_passed(info, stage["normalId"])
    elite_ready = level_ok and normal_cleared
    to_level = level + 1
    prefix = ("%s 材料够可先升到 Lv.%d；" % (row.get("name"), level)) if covered else ""
    if elite_ready:
        reason = ("%s%s Lv.%d 升 Lv.%d 还缺 %d 个%s；精英第%d层每次必掉 %d 个"
                  % (prefix, row.get("name"), level, to_level,
                     short, stage["materialName"], stage["layer"], stage["perRun"]))
    elif same_weapon and not level_ok:
        reason = ("%s%s Lv.%d 还缺 %d 个%s；升到 %d 级后打精英第%d层每次必掉 %d 个，"
                  "现在先刷普通第%d层"
                  % (prefix, row.get("name"), level, short,
                     stage["materialName"], stage["eliteItemLevel"], stage["layer"],
                     stage["perRun"], stage["layer"]))
    elif not normal_cleared:
        reason = ("%s精英第%d层要求先通关普通第%d层；当前先刷普通第%d层补 %d 个%s"
                  % (prefix, stage["layer"], stage["layer"], stage["layer"],
                     short, stage["materialName"]))
    else:
        reason = ("%s%s 升 Lv.%d 还缺 %d 个%s；对应普通第%d层"
                  % (prefix, row.get("name"), to_level,
                     short, stage["materialName"], stage["layer"]))
    return {
        "entityId": row.get("entityId"),
        "weaponId": row.get("id"),
        "weaponName": row.get("name"),
        "weaponLevel": row.get("level"),
        "toLevel": to_level,
        "equipped": row.get("equipped"),
        "layer": stage["layer"],
        "stageId": stage["eliteId"] if elite_ready else stage["normalId"],
        "stageName": stage["eliteName"] if elite_ready else stage["normalName"],
        "elite": elite_ready,
        "eliteReady": elite_ready,
        "levelOk": bool(level_ok),
        "normalCleared": bool(normal_cleared),
        "eliteRequireLevel": stage["eliteItemLevel"],
        "materialId": material_id,
        "materialName": stage["materialName"],
        "need": need,
        "own": own,
        "short": short,
        "perRun": stage["perRun"],
        "runs": int(math.ceil(short / float(stage["perRun"]))) if elite_ready else None,
        "power": stage["power"],
        "reason": reason,
    }


def _layer_unlock_blocker(info, stage):
    """下一层解锁 = prevId 里的主线关（和上一层塔）都通关；返回第一个没通的关名。"""
    dungeons = _table("Dungeon")
    row = dungeons.get(str(stage["normalId"])) or {}
    prev = [x.strip() for x in str(row.get("prevId") or "").replace(",", ";").split(";")
            if x.strip() and x.strip() != "-1"]
    for mid in prev:
        if not _dungeon_passed(info, mid):
            return str((dungeons.get(mid) or {}).get("name") or mid)
    return None


def _compose_gap(stage, rows, info, stock, by_material):
    """未拥有的下一层法宝：按 MagicweaponLev["{id}_0"] 合成消耗找塔材料缺口。

    返回 (gap, reason)：gap 为 None 时 reason 说明为什么不用刷塔
    （材料已够可直接合成 / 缺的是非塔材料）。
    """
    weapon_id = stage["eliteWeaponId"]
    name = stage["eliteWeaponName"] or str(weapon_id)
    upgrade = upgrade_of({"id": weapon_id, "level": 0}, info)
    if upgrade.get("maxed"):
        return None, "配表没有「%s」的合成消耗。" % name
    shorts = []
    for cost in upgrade.get("costs") or []:
        have = _cost_have(cost, stock)
        need = cost.get("need") or 0
        if have is None or have < need:
            shorts.append((cost, need - (have or 0)))
    tower_shorts = [(c, s) for c, s in shorts
                    if c.get("kind") == "item" and str(c.get("type")) in by_material]
    if not tower_shorts:
        if shorts:
            missing = "、".join("%s×%d" % (c.get("name"), s) for c, s in shorts)
            return None, ("第%d层法宝「%s」合成还缺 %s，不在九宫玄塔掉落范围。"
                          % (stage["layer"], name, missing))
        return None, ("第%d层法宝「%s」合成材料已够，可直接在法宝页合成。"
                      % (stage["layer"], name))
    cost, short = max(tower_shorts,
                      key=lambda cs: (by_material[str(cs[0].get("type"))]["layer"], cs[1]))
    material_id = str(cost.get("type"))
    mstage = by_material[material_id]
    need = _int(cost.get("need"), 0) or 0
    own = stock.get(material_id, 0)
    owner = next((r for r in rows or []
                  if (_int(r.get("id"), 0) or 0) == mstage["eliteWeaponId"]), None)
    level_ok = owner is not None and (owner.get("level") or 0) >= mstage["eliteItemLevel"]
    normal_cleared = _dungeon_passed(info, mstage["normalId"])
    elite_ready = level_ok and normal_cleared
    others = "、".join("%s×%d" % (c.get("name"), s) for c, s in shorts if c is not cost)
    reason = ("第%d层已解锁，合成「%s」缺 %d 个%s%s；刷%s第%d层%s"
              % (stage["layer"], name, short, mstage["materialName"],
                 ("（另缺 " + others + "）") if others else "",
                 "精英" if elite_ready else "普通", mstage["layer"],
                 ("每次必掉 %d 个" % mstage["perRun"]) if elite_ready else ""))
    gap = {
        "entityId": None,
        "weaponId": weapon_id,
        "weaponName": name,
        "weaponLevel": 0,
        "toLevel": None,
        "equipped": None,
        "layer": mstage["layer"],
        "stageId": mstage["eliteId"] if elite_ready else mstage["normalId"],
        "stageName": mstage["eliteName"] if elite_ready else mstage["normalName"],
        "elite": elite_ready,
        "eliteReady": elite_ready,
        "levelOk": bool(level_ok),
        "normalCleared": bool(normal_cleared),
        "eliteRequireLevel": mstage["eliteItemLevel"],
        "materialId": material_id,
        "materialName": mstage["materialName"],
        "need": need,
        "own": own,
        "short": short,
        "perRun": mstage["perRun"],
        "runs": int(math.ceil(short / float(mstage["perRun"]))) if elite_ready else None,
        "power": mstage["power"],
        "reason": reason,
    }
    return gap, ""


def _legacy_gaps(rows, info, by_material):
    """旧口径：逐件法宝看当前等级下一级里缺的塔材料（向下兼容用）。"""
    gaps = []
    for row in rows or []:
        upgrade = row.get("upgrade") or {}
        if upgrade.get("maxed"):
            continue
        costs = [c for c in (upgrade.get("costs") or []) if c.get("kind") == "item"]
        seen = set()
        for cost in costs:
            material_id = str(cost.get("type") or "")
            stage = by_material.get(material_id)
            if not stage or material_id in seen:
                continue
            seen.add(material_id)
            need = _int(cost.get("need"), 0) or 0
            own = _int(cost.get("have"), 0) or 0
            short = max(0, need - own)
            if short <= 0:
                continue
            same_weapon = (_int(row.get("id"), 0) or 0) == stage["eliteWeaponId"]
            level_ok = same_weapon and (row.get("level") or 0) >= stage["eliteItemLevel"]
            normal_cleared = _dungeon_passed(info, stage["normalId"])
            elite_ready = level_ok and normal_cleared
            if elite_ready:
                reason = ("%s Lv.%d 升 Lv.%d 还缺 %d 个%s；精英第%d层每次必掉 %d 个"
                          % (row.get("name"), row.get("level"), upgrade.get("toLevel"),
                             short, stage["materialName"], stage["layer"], stage["perRun"]))
            elif same_weapon and not level_ok:
                reason = ("%s Lv.%d 还缺 %d 个%s；升到 %d 级后打精英第%d层每次必掉 %d 个，"
                          "现在先刷普通第%d层"
                          % (row.get("name"), row.get("level"), short,
                             stage["materialName"], stage["eliteItemLevel"], stage["layer"],
                             stage["perRun"], stage["layer"]))
            elif not normal_cleared:
                reason = ("精英第%d层要求先通关普通第%d层；当前先刷普通第%d层补 %d 个%s"
                          % (stage["layer"], stage["layer"], stage["layer"],
                             short, stage["materialName"]))
            else:
                reason = ("%s 升 Lv.%d 还缺 %d 个%s；对应普通第%d层"
                          % (row.get("name"), upgrade.get("toLevel"),
                             short, stage["materialName"], stage["layer"]))
            gaps.append({
                "entityId": row.get("entityId"),
                "weaponId": row.get("id"),
                "weaponName": row.get("name"),
                "weaponLevel": row.get("level"),
                "toLevel": upgrade.get("toLevel"),
                "equipped": row.get("equipped"),
                "layer": stage["layer"],
                "stageId": stage["eliteId"] if elite_ready else stage["normalId"],
                "stageName": stage["eliteName"] if elite_ready else stage["normalName"],
                "elite": elite_ready,
                "eliteReady": elite_ready,
                "levelOk": bool(level_ok),
                "normalCleared": bool(normal_cleared),
                "eliteRequireLevel": stage["eliteItemLevel"],
                "materialId": material_id,
                "materialName": stage["materialName"],
                "need": need,
                "own": own,
                "short": short,
                "perRun": stage["perRun"],
                "runs": int(math.ceil(short / float(stage["perRun"]))) if elite_ready else None,
                "power": stage["power"],
                "reason": reason,
            })
    return gaps


def nine_recommend(rows, info):
    """九宫玄塔推荐：先锁定最高层法宝，材料够就往后看更高等级；
    满级后查下一层主线解锁（Dungeon.prevId），没解锁向下兼容旧法宝，
    解锁了推荐新法宝的合成缺口。"""
    stages = nine_stages()
    by_material = {stage["materialId"]: stage for stage in stages.values()}
    by_weapon = {stage["eliteWeaponId"]: stage for stage in stages.values()}
    stock = _stock_of(info)
    rows = rows or []
    if not rows:
        return {"hasAmulets": False, "gaps": [], "primary": None,
                "reason": "存档里没读到法宝，先载入存档或点「读取法宝」。"}

    tower_rows = [r for r in rows if (_int(r.get("id"), 0) or 0) in by_weapon]
    tower_rows.sort(key=lambda r: (-by_weapon[r["id"]]["layer"],
                                   -(r.get("level") or 0), r.get("equipped") is None))
    primary, note = None, ""
    if tower_rows:
        top = tower_rows[0]
        stage = by_weapon[top["id"]]
        status, level, upgrade, covered = _walk_levels(top, info, stock, by_material)
        if status == "gap":
            primary = _upgrade_gap(top, level, upgrade, covered, stock, info, by_material)
        elif status == "blocked":
            if upgrade.get("paid"):
                note = "%s 升级含点券消耗，不推荐；" % top.get("name")
            else:
                missing = []
                for cost in upgrade.get("costs") or []:
                    have = _cost_have(cost, stock)
                    need = cost.get("need") or 0
                    if have is None or have < need:
                        missing.append("%s×%d" % (cost.get("name"), need - (have or 0)))
                note = ("%s 升 Lv.%d 还缺%s，九宫玄塔掉不了；"
                        % (top.get("name"), level + 1, "、".join(missing)))
        else:
            max_note = "材料够可连升到满级" if covered else "已满级"
            nxt = stages.get(stage["layer"] + 1)
            if nxt is None:
                note = "%s%s，九宫玄塔已到顶层；" % (top.get("name"), max_note)
            else:
                blocker = _layer_unlock_blocker(info, nxt)
                if blocker:
                    note = ("%s%s；第%d层要先通关「%s」，解锁前先看下面的法宝；"
                            % (top.get("name"), max_note, nxt["layer"], blocker))
                else:
                    gap, why = _compose_gap(nxt, rows, info, stock, by_material)
                    if gap:
                        gap["reason"] = ("%s%s；%s"
                                         % (top.get("name"), max_note, gap["reason"]))
                        primary = gap
                    else:
                        note = "%s%s；%s" % (top.get("name"), max_note, why)
                        return {"hasAmulets": True, "gaps": [], "primary": None,
                                "reason": note}
    else:
        nxt = stages.get(1)
        if nxt:
            blocker = _layer_unlock_blocker(info, nxt)
            if blocker:
                note = "第1层要先通关「%s」；" % blocker
            else:
                gap, why = _compose_gap(nxt, rows, info, stock, by_material)
                if gap:
                    primary = gap
                else:
                    return {"hasAmulets": True, "gaps": [], "primary": None,
                            "reason": why}

    gaps = _legacy_gaps(rows, info, by_material)
    if primary is not None:
        gaps = [g for g in gaps if g.get("entityId") != primary.get("entityId")]
    gaps.sort(key=lambda row: (
        -row["layer"],
        -(row.get("weaponLevel") or 0),
        0 if row["eliteReady"] else 1,
        0 if row["equipped"] is not None else 1,
        -row["short"],
        row["materialId"],
    ))
    if primary is None and gaps:
        primary = gaps[0]
    elif primary is not None:
        gaps = [primary] + gaps
    for index, row in enumerate(gaps, 1):
        row["rank"] = index

    if primary is not None:
        reason = note + primary["reason"] if note else primary["reason"]
    elif note:
        reason = note.rstrip("；") + "。"
    else:
        reason = "当前法宝下一级材料不缺，或材料不在九宫玄塔掉落范围。"
    return {
        "hasAmulets": True,
        "gaps": gaps[:6],
        "primary": primary,
        "reason": reason,
    }



# ---------- 行 / 状态 ----------

def _row(node, info, cfg, equipped_role):
    runes = runes_of(node, cfg, info)
    row = {
        "entityId": str(node.get("entityId") or ""),
        "id": _int(node.get("id"), 0),
        "name": node.get("name") or cfg.get("name") or "法宝",
        "level": _int(node.get("level"), 0),
        "quality": quality_of(node.get("quality") if node.get("quality") is not None
                              else cfg.get("quality")),
        "equipped": equipped_role,
        "equippedText": "",
        "combat": combat_of(node),
        "attrs": _attrs(node),
        "growth": growth_of(node, cfg),
        "elements": elements_of(node.get("fiveElements")),
        "runes": runes,
        "upgrade": upgrade_of(node, info),
        "part": node.get("part") or cfg.get("part") or "amulet",
        "cd": _int(node.get("cd"), 0),
    }
    if equipped_role is not None:
        role = next((r for r in roles(info) if r["index"] == equipped_role), None)
        row["equippedText"] = ("角色%d %s" % (equipped_role + 1, role["name"])
                               if role else "角色%d" % (equipped_role + 1))
    row["canUnequip"] = equipped_role is not None
    row["canEquip"] = equipped_role is None
    return row


def state(info, slot=None):
    """页面可用的完整状态；读不到背包时 amulets 里仍保留已装备项。"""
    info = info or {}
    rows = []
    seen = set()
    for index in range(len(ROLE_KEYS)):
        node = equipped_node(info, index)
        if node is None:
            continue
        eid = str(node.get("entityId"))
        if eid in seen:
            continue
        seen.add(eid)
        node = dict(node)
        rows.append(_row(node, info, _config(node), index))
    for node in _bag_nodes(info):
        eid = str(node.get("entityId") or "")
        if not eid or eid in seen:
            continue
        seen.add(eid)
        node = dict(node)
        rows.append(_row(node, info, _config(node), None))
    rows.sort(key=lambda row: (row["equipped"] is None,
                               -(row["level"] or 0), -(row["quality"]["value"] or 0),
                               row["id"]))
    equipped_rows = [row for row in rows if row["equipped"] is not None]
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "roles": roles(info),
        "wallet": wallet(info),
        "hasBag": bool(_bag_nodes(info)),
        "amulets": rows,
        "summary": {
            "total": len(rows),
            "equipped": [row["entityId"] for row in equipped_rows],
            "upgradable": [row["entityId"] for row in rows
                           if not row["upgrade"]["maxed"] and row["upgrade"]["enough"]],
        },
        "nineRecommend": nine_recommend(rows, info),
    }


def find(state_payload, entity_id):
    eid = str(entity_id or "")
    for row in (state_payload or {}).get("amulets") or []:
        if row.get("entityId") == eid:
            return row
    return None


# ---------- 请求体 ----------

def equip_args(row, role_index):
    if not row.get("entityId"):
        raise ValueError("法宝 entityId 为空")
    if not row.get("canEquip"):
        raise ValueError("这件法宝已经穿在角色%d身上" % (int(row.get("equipped")) + 1))
    return {"entityId": row["entityId"], "type": "amulet", "index": int(role_index)}


def unequip_args(row, role_index):
    if not row.get("entityId"):
        raise ValueError("法宝 entityId 为空")
    if row.get("equipped") is None:
        raise ValueError("这件法宝没有穿在身上")
    return {"part": row.get("part") or "amulet", "type": "amulet",
            "index": int(role_index)}
