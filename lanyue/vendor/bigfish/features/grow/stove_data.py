r"""炼丹炉 数据层：只解析存档 info 与本地配表，不发任何请求。

数据来源：
  炉状态    info.compose {level, exp} → ComposeLevel[level] 境界名/熟练度上限/VIP 加成
  配方      Compose.json：labelType 页签（1 消耗品 3 丹药 4 宝石 5 特殊）、label 分组、
            composeLevel 所需境界、dungeonId 前置通关关（-1 无门槛）、
            consume_subType/consume_count 材料、targetId 产物、
            succRate 成功率、composeEXP 成功加熟练度（预计按客户端口径折减：
            境界差 0 全额、差 1 减半、差 2 以上为 0，Common["1"].composeEXPindex）
  丹药缺口  Medical.numMax/heartLev + info.p1/p2.medical 已服 + info.p1/p2.heart 心法等级
            + info.bag.item 库存（复用 heart_data 的解析）
  小材料替换 propExchange(472) 同 propType 高系列 1:1、先用便宜的（庆典炼丹已验证口径）

推荐口径（两次筛选）：
  1) 材料筛：十殿材料（propType 1025）背包必须够；小材料（1002/1003/1004）不够时
     按同部位高系列算替换计划，替换后仍不够才淘汰；
  2) 缺口筛：Σ(心法已达 heartLev 角色的 numMax−已服) − 背包丹药 > 0，且境界够；
  3) 品阶从低到高、同品阶六系共享材料池顺序分配，得到本次建议与替换明细。
"""
import copy
import time

from game_config import table
import heart_data
import item_labels

TAB_NAMES = {1: "消耗品", 3: "丹药", 4: "宝石", 5: "魂魄"}
TAB_ORDER = (1, 4, 3, 5)
PILL_PROPTYPE = 1008
TEN_PROPTYPE = 1025
SMALL_PROPTYPES = (1002, 1003, 1004)
GRADE_LABELS = heart_data.GRADE_LABELS

_SERIES = None


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _prop_series():
    """propType → 同部位材料 id 升序；替换只收系列不低于目标的，1:1。

    与客户端 PropExchView 的候选集对齐：只收 PropExchange 表登记过的材料
    （propType 1002/1003/1004 ↔ PropExchange.type 5/6/7，id 序 ↔ level 序）。
    """
    global _SERIES
    if _SERIES is None:
        exchange = table("PropExchange") or {}
        series = {}
        for key, row in (table("Prop") or {}).items():
            pid = _int(key)
            ptype = _int(row.get("propType"))
            if pid is None or ptype is None or key not in exchange:
                continue
            series.setdefault(ptype, []).append(pid)
        for ids in series.values():
            ids.sort()
        _SERIES = series
    return _SERIES


def _prop_type(item_id):
    row = (table("Prop") or {}).get(str(item_id)) or {}
    return _int(row.get("propType"))


def _recipes():
    """全部配方行；丹药行带品阶/系别/服用门槛。"""
    medical = table("Medical") or {}
    hearts = table("Heart") or {}
    pills = {}
    for key, med in medical.items():
        pid = _int(med.get("id") or key)
        if pid is None:
            continue
        hid = _int(med.get("heartId"), 0) or 0
        pills[pid] = {
            "grade": _int(med.get("grade"), 0) or 0,
            "heartId": hid,
            "heartLev": _int(med.get("heartLev"), 0) or 0,
            "numMax": _int(med.get("numMax"), 0) or 0,
            "schoolName": str((hearts.get(str(hid)) or {}).get("name") or hid),
        }
    out = []
    for key, row in (table("Compose") or {}).items():
        rid = _int(row.get("id") or key)
        if rid is None:
            continue
        ids = [x.strip() for x in str(row.get("consume_subType") or "").split(",") if x.strip()]
        counts = [x.strip() for x in str(row.get("consume_count") or "").split(",") if x.strip()]
        mats = []
        for i, mid in enumerate(ids):
            need = _int(counts[i] if i < len(counts) else counts[-1], 1) or 1
            mats.append({"id": mid, "name": item_labels.name_of(mid) or mid, "need": need})
        target = _int(row.get("targetId"), 0) or 0
        pill = pills.get(target)
        out.append({
            "id": rid,
            "name": str(row.get("name") or rid),
            "tab": _int(row.get("labelType"), 0) or 0,
            "group": _int(row.get("label"), 0) or 0,
            "groupName": str(row.get("labelName") or ""),
            "order": _int(row.get("order"), 0) or 0,
            "composeLevel": _int(row.get("composeLevel"), 1) or 1,
            "dungeonId": _int(row.get("dungeonId"), -1) if row.get("dungeonId") is not None else -1,
            "targetId": target,
            "targetName": item_labels.name_of(target) or str(target),
            "succRate": float(row.get("succRate") or 0),
            "specialPropId": _int(row.get("specialPropId"), -1) or -1,
            "specialRate": float(row.get("specialRate") or 0),
            "exp": _int(row.get("composeEXP"), 0) or 0,
            "mats": mats,
            "pill": pill,
        })
    out.sort(key=lambda r: (TAB_ORDER.index(r["tab"]) if r["tab"] in TAB_ORDER else 9,
                            r["group"], r["order"]))
    return out


def _furnace(info):
    node = (info or {}).get("compose") or {}
    level = _int(node.get("level"), 0) or 0
    exp = _int(node.get("exp"), 0) or 0
    vip = _int(((info or {}).get("vip") or {}).get("level"), 0) or 0
    rows = table("ComposeLevel") or {}
    row = rows.get(str(level)) or {}
    nxt = rows.get(str(level + 1)) or {}

    def vip_at(field):
        parts = str(row.get(field) or "").split(";")
        try:
            return float(parts[vip]) if 0 <= vip < len(parts) else 0.0
        except ValueError:
            return 0.0

    return {
        "level": level,
        "levelName": str(row.get("name") or level),
        "exp": exp,
        "expNext": _int(row.get("exp"), 0) or 0,
        "desc": str(row.get("describe") or ""),
        "vip": vip,
        "vipSucc": vip_at("vipSuccRate"),
        "vipSpecial": vip_at("vipSpecialRate"),
        "nextName": str(nxt.get("name") or ""),
    }


def _exp_gain(recipe, furnace):
    """客户端 StoveMakeView 的预计熟练度：境界差 0 全额、差 1 减半、差 2 以上为 0。"""
    diff = max(0, furnace["level"] - recipe["composeLevel"])
    if diff > 1:
        return 0
    row = (table("Common") or {}).get("1") or {}
    parts = str(row.get("composeEXPindex") or "1").split(";")
    try:
        coef = float(parts[diff]) if diff < len(parts) else 0.0
    except ValueError:
        coef = 0.0
    return int(recipe["exp"] * coef)


def _lock_text(recipe, furnace, info):
    """客户端 checkOpen 的两道门槛：境界够 + 前置关卡通关（dungeonId=-1 免）；可炼返回 None。"""
    if recipe["composeLevel"] > furnace["level"]:
        return "需 %d 重" % recipe["composeLevel"]
    did = recipe["dungeonId"]
    if did != -1:
        stage = ((info or {}).get("dungeon") or {}).get(str(did)) or {}
        if (_int(stage.get("passNum"), 0) or 0) <= 0:
            return "需通关第 %d 关" % did
    return None


def _plan_for(recipe, pool, want):
    """在材料池 pool 上炼 want 颗：返回 (颗数, 消耗明细, 替换明细)；材料不够返回 None。

    十殿材料只能用背包现货；小材料不够时按同部位高系列 1:1 补，先用便宜的。
    成功才就地扣减 pool（调用方可传共享池）；失败不污染 pool。
    """
    work = dict(pool)
    consumed, exchanges = [], []
    caps = []
    for mat in recipe["mats"]:
        ptype = _prop_type(mat["id"])
        own = work.get(mat["id"], 0)
        if ptype == TEN_PROPTYPE:
            caps.append(own // mat["need"])
            continue
        total = own
        if ptype in SMALL_PROPTYPES:
            for sid in _prop_series().get(ptype, []):
                if sid > _int(mat["id"], 0):
                    total += work.get(str(sid), 0)
        caps.append(total // mat["need"])
    count = min([want] + caps)
    if count <= 0:
        return None
    for mat in recipe["mats"]:
        required = mat["need"] * count
        own = work.get(mat["id"], 0)
        from_bag = min(own, required)
        work[mat["id"]] = own - from_bag
        short = required - from_bag
        subs = []
        if short and _prop_type(mat["id"]) in SMALL_PROPTYPES:
            for sid in _prop_series().get(_prop_type(mat["id"]), []):
                if short <= 0:
                    break
                key = str(sid)
                if sid <= _int(mat["id"], 0) or work.get(key, 0) <= 0:
                    continue
                take = min(work[key], short)
                work[key] -= take
                short -= take
                ex = {"tId": mat["id"], "tName": mat["name"],
                      "sId": key, "sName": item_labels.name_of(key) or key,
                      "num": take}
                subs.append(ex)
                exchanges.append(ex)
        if short > 0:
            return None
        consumed.append(dict(mat, total=required, fromBag=from_bag, subs=subs))
    pool.clear()
    pool.update(work)
    return count, consumed, exchanges


def _frontier_grade(school, medical):
    """该系心法第一个未服满的品阶号（own<numMax 的最低品）；全部服满返回 None。

    品阶前线规则：高于前线的品阶缺口不进推荐——低品没服满不炼高品丹。
    """
    for grade in sorted(school["grades"], key=lambda g: g["grade"]):
        own = min(max(medical.get(grade["id"], 0), 0), grade["numMax"])
        if own < grade["numMax"]:
            return grade["grade"]
    return None


def _recommend(recipes, info, roles, counts, furnace):
    """两次筛选 + 共享材料池顺序分配。"""
    schools = heart_data._school_rows()
    school_by_id = {s["id"]: s for s in schools}
    bag = dict(counts)
    gap_rows, material_ok, gap_ok = [], 0, 0
    pool = dict(counts)
    for recipe in recipes:
        pill = recipe["pill"]
        if not pill or _lock_text(recipe, furnace, info):
            continue
        if _plan_for(recipe, dict(bag), 1):
            material_ok += 1
        per_role, unlocked_need = [], 0
        school = school_by_id.get(pill["heartId"])
        for role in roles:
            level = min(max(role["heart"].get(pill["heartId"], 0), 0),
                        (school or {}).get("maxLevel", 5))
            locked = level < pill["heartLev"]
            own = min(max(role["medical"].get(recipe["targetId"], 0), 0), pill["numMax"])
            miss = max(0, pill["numMax"] - own)
            per_role.append({"role": role["index"], "name": role["name"],
                             "missing": miss, "locked": locked})
            if locked:
                continue
            frontier = _frontier_grade(school, role["medical"]) if school else None
            if frontier is not None and pill["grade"] > frontier:
                continue  # 低品没服满：这品的缺口不进推荐
            unlocked_need += miss
        need = max(0, unlocked_need - bag.get(str(recipe["targetId"]), 0))
        if need <= 0:
            continue
        gap_ok += 1
        got = _plan_for(recipe, pool, need)
        if not got:
            continue
        count, consumed, exchanges = got
        gap_rows.append({
            "composeId": recipe["id"],
            "pillName": recipe["name"],
            "targetId": recipe["targetId"],
            "grade": pill["grade"],
            "gradeLabel": GRADE_LABELS[pill["grade"] - 1] if 1 <= pill["grade"] <= 10 else "",
            "schoolName": pill["schoolName"],
            "count": count,
            "need": need,
            "bag": bag.get(str(recipe["targetId"]), 0),
            "perRole": per_role,
            "mats": consumed,
            "exchanges": exchanges,
            "exp": _exp_gain(recipe, furnace) * count,
        })
    exchanges_total = {}
    for row in gap_rows:
        for ex in row["exchanges"]:
            key = (ex["tId"], ex["sId"])
            agg = exchanges_total.setdefault(key, dict(ex, num=0))
            agg["num"] += ex["num"]
    return {
        "funnel": {"materialOk": material_ok, "gapOk": gap_ok, "plan": len(gap_rows)},
        "rows": gap_rows,
        "exchanges": sorted(exchanges_total.values(), key=lambda e: (e["tId"], e["sId"])),
        "expGain": sum(row["exp"] for row in gap_rows),
        "pillCount": sum(row["count"] for row in gap_rows),
    }


def state(info, slot=None):
    """页面载荷：炉状态 + 三页签配方浏览 + 两次筛选推荐。"""
    info = info or {}
    recipes = _recipes()
    counts = heart_data._bag_counts(info)
    furnace = _furnace(info)
    roles = heart_data._roles(info)
    tabs = []
    for tab in TAB_ORDER:
        groups = []
        for recipe in recipes:
            if recipe["tab"] != tab:
                continue
            row = dict(recipe)
            row["exp"] = _exp_gain(recipe, furnace)
            lock = _lock_text(recipe, furnace, info)
            row["locked"] = bool(lock)
            row["lockText"] = lock or ""
            row["mats"] = [dict(m, own=counts.get(m["id"], 0),
                                short=max(0, m["need"] - counts.get(m["id"], 0)))
                           for m in recipe["mats"]]
            got = None if row["locked"] else _plan_for(recipe, dict(counts), 1)
            row["single"] = ({"count": got[0], "mats": got[1], "exchanges": got[2]}
                             if got else None)
            capacity = _plan_for(recipe, dict(counts), 99) if got and recipe["mats"] else None
            row["maxCount"] = capacity[0] if capacity else 0
            row["batchMats"] = capacity[1] if capacity else []
            if not groups or groups[-1]["group"] != recipe["group"]:
                groups.append({"group": recipe["group"],
                               "name": recipe["groupName"], "recipes": []})
            groups[-1]["recipes"].append(row)
        if groups:
            tabs.append({"tab": tab, "name": TAB_NAMES.get(tab, str(tab)), "groups": groups})
    recommend = _recommend(recipes, info, roles, counts, furnace)
    if not recommend["rows"]:
        pill_recipes = [r for r in recipes if r["pill"]]
        unlocked = [r for r in pill_recipes if not _lock_text(r, furnace, info)]
        if not roles:
            recommend["reason"] = "存档里没有角色，先载入存档。"
        elif not recipes:
            recommend["reason"] = "Compose 配置表没读到（等配置表联网同步完成后再看）。"
        elif pill_recipes and not unlocked:
            recommend["reason"] = "丹药配方都还没解锁（境界或前置关卡不够），先提升炼丹炉熟练度。"
        elif recommend["funnel"]["gapOk"] == 0:
            recommend["reason"] = "没有待补的心法丹药缺口（已满、背包够补，或该系心法未到 5 级）。"
        else:
            recommend["reason"] = "有缺口但十殿材料不够（小材料可替换，十殿材料只能刷十殿阎罗）。"
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "readAt": int(time.time() * 1000),
        "furnace": furnace,
        "wallet": {"spirit": heart_data._spirit(info)},
        "tabs": tabs,
        "roles": [{"index": r["index"], "name": r["name"], "level": r["level"]} for r in roles],
        "recommend": recommend,
        "hasRoles": bool(roles),
        "hasRecipes": bool(recipes),
    }


def recommend_plan(info):
    """执行层用：按当前存档重算智能推荐，返回 (items, 推荐明细)。

    items = [{"composeId", "count", "name"}]，可直接交给 plan_for_items 再核一遍；
    账号级逐个存档执行时，每个存档都要用自己的背包/境界重算，不能沿用别的存档的计划。
    """
    info = info or {}
    rec = _recommend(_recipes(), info, heart_data._roles(info),
                     heart_data._bag_counts(info), _furnace(info))
    items = [{"composeId": row["composeId"], "count": row["count"], "name": row["pillName"]}
             for row in rec["rows"]]
    return items, rec


def plan_for_items(info, items):
    """执行层用：按指定 (composeId, count) 在最新背包上重算消耗与替换；不够返回 (None, 原因)。"""
    recipes = {r["id"]: r for r in _recipes()}
    pool = heart_data._bag_counts(info)
    furnace = _furnace(info)
    plan, exchanges = [], []
    for item in items:
        rid = _int(item.get("composeId"))
        want = _int(item.get("count"), 0) or 0
        recipe = recipes.get(rid)
        if recipe is None or want <= 0:
            return None, "配方 %s 不存在或数量无效" % rid
        lock = _lock_text(recipe, furnace, info)
        if lock:
            return None, "%s %s，当前不能炼" % (recipe["name"], lock)
        got = _plan_for(recipe, pool, want)
        if not got or got[0] < want:
            return None, "%s 材料不足，无法炼制 %d 次（含替换），请回页面重新确认" % (recipe["name"], want)
        count, consumed, exs = got
        plan.append({"composeId": rid, "name": recipe["name"], "count": count,
                     "targetId": recipe["targetId"], "mats": consumed,
                     "exp": _exp_gain(recipe, furnace) * count})
        exchanges.extend(exs)
    total = {}
    for ex in exchanges:
        key = (ex["tId"], ex["sId"])
        agg = total.setdefault(key, dict(ex, num=0))
        agg["num"] += ex["num"]
    return {"items": plan, "exchanges": sorted(total.values(), key=lambda e: (e["tId"], e["sId"]))}, None