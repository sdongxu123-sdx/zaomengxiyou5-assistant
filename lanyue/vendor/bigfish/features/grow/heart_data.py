r"""心法 数据层：只解析存档 info 与本地配表，不发任何请求。

数据来源：
  初阶心法  角色节点 info.p1/p2.heart  {heartId: 等级}
            升级消耗与每级加成 → HeartLev["{heartId}_{等级}"]；上限 → Heart.maxLevel
  高阶心法  角色节点 info.p1/p2.medical  {丹药id: 已服颗数}，上限 → Medical.numMax
            丹药按 heartId 分组，一品~十品每个心法各三格
  丹药库存  info.bag.item（与背包/仓库一致，仓库不算；页面会写明）
  十殿阎罗  推荐关卡按「下一阶丹药材料」或「心法未满 5 级时的灵魂缺口」算：
            第 N 品丹药材料稳定掉落在 400101 + (N-1)*100 的十殿阎罗关，
            每关必掉 4 种对应品阶材料（Drop 里 itemProbability=100 的那一行）。

推荐口径（算法）：
  1) 先看高阶心法：某系心法已到 5 级（Medical.heartLev）时，按品阶从低到高
     找还有空格、且「背包丹药也不够补」的品阶 → 推荐该品阶对应的十殿阎罗关；
  2) 若该品阶关卡还没解锁（Dungeon.needLevel > 角色等级）→ 改推当前等级可进的
     最高十殿阎罗关，并注明目标品阶与所需等级；
  3) 若没有待服丹药、但有心的等级没到 5 级 → 推当前最高可进关，理由写灵魂缺口
     （十殿阎罗同时稳定产灵魂）；灵魂已够升下一级时改提示先点升级，不推关卡；
  4) 全部满 → 不推荐。
"""
import time

from game_config import table
from runtime_paths import static_table
import item_labels

ROLE_KEYS = ("p1", "p2")
ATTR_LABELS = {
    "hpMax": "生命", "mpMax": "魔法", "atk": "攻击",
    "phyDef": "防御", "reHP": "回血", "reMP": "回魔",
}
GRADE_LABELS = ("一品", "二品", "三品", "四品", "五品",
                "六品", "七品", "八品", "九品", "十品")
TEN_FIRST_MID = 400101
TEN_STEP = 100
_TEN_STAGES = None
_STAGE_NAMES = None


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _table(name):
    return table(name) or {}


def _stage_names(group):
    global _STAGE_NAMES
    if _STAGE_NAMES is None:
        try:
            import json
            with open(static_table("stage_names.json"), encoding="utf-8") as stream:
                _STAGE_NAMES = json.load(stream) or {}
        except (OSError, ValueError):
            _STAGE_NAMES = {}
    return {int(mid): str(name) for mid, name in (_STAGE_NAMES.get(group) or [])}


def _bag_counts(info):
    items = ((info or {}).get("bag") or {}).get("item")
    counts = {}
    if isinstance(items, dict):
        for key, node in items.items():
            if not isinstance(node, dict):
                continue
            item_id = str(node.get("id") or key)
            counts[item_id] = counts.get(item_id, 0) + (_int(node.get("count"), 0) or 0)
    return counts


def _spirit(info):
    info = info or {}
    value = info.get("spirit")
    if value is None:
        # 兼容旧角色节点，但两名角色余额不一致时不能推断共享余额。
        values = {_int(node["spirit"]) for key in ROLE_KEYS
                  if isinstance(node := info.get(key), dict) and node.get("spirit") is not None}
        value = values.pop() if len(values) == 1 else None
    balance = _int(value)
    return balance if balance is not None and balance >= 0 else None


def _role_dict(value):
    out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            number = _int(key)
            if number is not None:
                out[number] = _int(item, 0) or 0
    return out


def _school_rows():
    """六个心法：等级加成、升级消耗、十品丹药。"""
    heart = _table("Heart")
    lev = _table("HeartLev")
    medical = _table("Medical")
    rows = []
    for heart_id, cfg in sorted(heart.items(), key=lambda kv: _int(kv[0], 0) or 0):
        hid = _int(cfg.get("id") or heart_id, 0) or 0
        if not hid:
            continue
        max_level = _int(cfg.get("maxLevel"), 5) or 5
        bonuses, costs = [], []
        for level in range(1, max_level + 1):
            row = lev.get("%s_%s" % (hid, level)) or {}
            bonus, cost = _int(row.get("attributeV")), _int(row.get("consume_count"))
            if (row.get("consume_type") != "coin" or row.get("consume_subType") != "spirit"
                    or bonus is None or cost is None or cost < 0):
                raise ValueError("心法等级表缺失或消耗类型不匹配，请检查 HeartLev 配表")
            bonuses.append(bonus)
            costs.append(cost)
        attr = str(cfg.get("attributeT") or "")
        grades = []
        for mid, med in sorted(medical.items(),
                               key=lambda kv: (_int(kv[1].get("grade"), 0) or 0)):
            if (_int(med.get("heartId"), 0) or 0) != hid:
                continue
            grade = _int(med.get("grade"), 0) or 0
            if grade < 1 or grade > len(GRADE_LABELS):
                continue
            grades.append({
                "grade": grade,
                "label": GRADE_LABELS[grade - 1],
                "id": _int(med.get("id") or mid, 0) or 0,
                "name": med.get("name") or "",
                "per": _int(med.get("attributeV1"), 0) or 0,
                "numMax": _int(med.get("numMax"), 0) or 0,
                "heartLev": _int(med.get("heartLev"), 0) or 0,
            })
        rows.append({
            "id": hid,
            "name": str(cfg.get("name") or hid),
            "attr": attr,
            "attrLabel": ATTR_LABELS.get(attr, str(cfg.get("attribute") or attr)),
            "maxLevel": max_level,
            "bonuses": bonuses,
            "costs": costs,
            "grades": grades,
        })
    return rows


def _roles(info):
    """存档里实际存在的角色；index 0=p1、1=p2。"""
    out = []
    for index, key in enumerate(ROLE_KEYS):
        node = (info or {}).get(key) or {}
        name = str(node.get("name") or "").strip()
        if not name:
            continue
        out.append({
            "index": index,
            "key": key,
            "name": name,
            "level": _int(node.get("level"), 0) or 0,
            "heart": _role_dict(node.get("heart")),
            "medical": _role_dict(node.get("medical")),
        })
    return out


def _schools_for_role(schools, role, counts):
    out = []
    for school in schools:
        level = min(max(role["heart"].get(school["id"], 0), 0), school["maxLevel"])
        low = sum(school["bonuses"][:level])
        next_cost = school["costs"][level] if level < school["maxLevel"] else None
        next_bonus = school["bonuses"][level] if level < school["maxLevel"] else None
        grades, high = [], 0
        for grade in school["grades"]:
            own = min(max(role["medical"].get(grade["id"], 0), 0), grade["numMax"])
            bag = counts.get(str(grade["id"]), 0)
            missing = max(0, grade["numMax"] - own - bag)
            bonus = grade["per"] * own
            high += bonus
            grades.append(dict(grade, own=own, bag=bag, missing=missing, bonus=bonus,
                               locked=level < grade["heartLev"]))
        out.append(dict(school, level=level, low=low, high=high, total=low + high,
                        nextCost=next_cost, nextBonus=next_bonus, grades=grades))
    return out


def _ten_stages():
    """十殿阎罗前 10 关：品阶、关卡名、等级门槛、必掉材料、每轮灵魂。"""
    global _TEN_STAGES
    if _TEN_STAGES is not None:
        return _TEN_STAGES
    dungeons = _table("Dungeon")
    drops = _table("Drop")
    names = _stage_names("ten")
    stages = {}
    for grade in range(1, 11):
        mid = TEN_FIRST_MID + (grade - 1) * TEN_STEP
        row = dungeons.get(str(mid)) or {}
        items, spirit = [], 0
        ids = [x.strip() for x in str(row.get("dropId") or "").replace(",", ";").split(";")
               if x.strip() not in ("", "-1")]
        for drop_id in ids:
            drop = drops.get(drop_id) or {}
            parts_ids = [x.strip() for x in str(drop.get("itemId") or "").split(";")]
            parts_prob = [x.strip() for x in str(drop.get("itemProbability") or "").split(";")]
            if not parts_ids:
                continue
            if not all(prob in ("100", "100.0", "1") for prob in parts_prob):
                continue
            own_spirit = _int(drop.get("spirit"), 0) or 0
            if own_spirit:
                spirit = max(spirit, own_spirit)
            for item_id in parts_ids:
                if item_id.startswith("101025") and item_id not in items:
                    items.append(item_id)
        if not items:
            # 配表缺 Drop 时按 4 种材料 id 的顺序兜底（一阶从 101025001 起，每阶 4 种）
            items = [str(101025001 + (grade - 1) * 4 + i) for i in range(4)]
        stages[grade] = {
            "grade": grade,
            "mid": mid,
            "name": names.get(mid) or str(row.get("name") or mid),
            "needLevel": _int(row.get("needLevel"), 0) or 0,
            "items": [{"id": item_id, "name": item_labels.name_of(item_id) or item_id}
                      for item_id in items],
            "spirit": spirit,
        }
    _TEN_STAGES = stages
    return stages


def _recommend_ten(role_schools, level, spirit, counts):
    """给单个角色算十殿阎罗推荐关。"""
    stages = _ten_stages()
    max_grade = max((grade for grade, stage in stages.items()
                     if stage["needLevel"] <= level), default=1)

    pending = {}
    frontier_blocked = []
    for school in role_schools:
        if school["level"] < 5:
            continue
        for grade in school["grades"]:
            if grade["locked"]:
                break  # heartLev 随品阶单调递增，后面更高级也解不开
            if grade["own"] >= grade["numMax"]:
                continue  # 这品已服满，看下一品
            # 品阶前线：只有第一个未服满的品阶可以进推荐，防止低品没满就打下一级
            if grade["missing"] > 0:
                pending.setdefault(grade["grade"], []).append({
                    "schoolName": school["name"],
                    "attrLabel": school["attrLabel"],
                    "pillName": grade["name"],
                    "own": grade["own"],
                    "bag": grade["bag"],
                    "max": grade["numMax"],
                    "missing": grade["missing"],
                })
            else:
                frontier_blocked.append("%s·%s（背包已有 %d 颗，服满后自动刷新推荐）"
                                        % (school["name"], grade["label"], grade["bag"]))
            break

    spirit_need = 0
    locked_schools = []
    for school in role_schools:
        if school["level"] >= school["maxLevel"]:
            continue
        need = sum(school["costs"][school["level"]:])
        spirit_need += need
        if school["level"] < 5:
            locked_schools.append({"name": school["name"], "level": school["level"],
                                   "need": need})

    base = {"stageId": "", "stageName": "", "needLevel": 0, "levelOk": True,
            "grade": 0, "gradeLabel": "", "mode": "none", "reason": "",
            "missing": [], "reagents": [], "spiritPerRun": 0,
            "spiritNeed": None if spirit is None else max(0, spirit_need - spirit), "spiritOwn": spirit}

    if pending:
        target = min(pending)
        stage = stages[target]
        if target <= max_grade:
            chosen = stage
            note = ""
        else:
            chosen = stages[max_grade]
            note = ("目标%s材料需要角色 Lv.%d 才能进%s，当前先刷可达的最高关"
                    % (GRADE_LABELS[target - 1], stage["needLevel"], stage["name"]))
        rows = pending[target]
        missing_text = "、".join("%s ×%d" % (row["pillName"], row["missing"]) for row in rows)
        reason = ("%s丹药还差 %s，%s稳定掉落对应品阶材料"
                  % (GRADE_LABELS[target - 1], missing_text, chosen["name"]))
        if note:
            reason = note + "；" + reason
        base.update({
            "stageId": str(chosen["mid"]),
            "stageName": chosen["name"],
            "needLevel": chosen["needLevel"],
            "levelOk": chosen["needLevel"] <= level,
            "grade": target,
            "gradeLabel": GRADE_LABELS[target - 1],
            "mode": "pill",
            "reason": reason,
            "missing": rows,
            "reagents": [row["name"] for row in chosen["items"]],
            "spiritPerRun": chosen["spirit"],
        })
        return base

    if locked_schools and spirit is None:
        base.update(reason="未读取到灵魂余额，暂不估算升级缺口。", lockedSchools=locked_schools)
        return base

    if locked_schools and base["spiritNeed"] > 0:
        chosen = stages[max_grade]
        need_level = (locked_schools[0]["level"] + 1)
        base.update({
            "stageId": str(chosen["mid"]),
            "stageName": chosen["name"],
            "needLevel": chosen["needLevel"],
            "levelOk": chosen["needLevel"] <= level,
            "mode": "spirit",
            "reason": ("%s 心法未到 5 级，丹药暂时不能服；本角色所有心法升满"
                       "（还需灵魂 %d），%s 每轮配表灵魂 %d"
                       % ("、".join(row["name"] for row in locked_schools),
                          base["spiritNeed"], chosen["name"], chosen["spirit"])),
            "lockedSchools": locked_schools,
            "reagents": [row["name"] for row in chosen["items"]],
            "spiritPerRun": chosen["spirit"],
        })
        return base

    if locked_schools:
        base.update({
            "mode": "spirit",
            "reason": ("%s 心法未到 5 级，但当前灵魂已够升下一级，先在各系点升级；"
                       "丹药材料暂不需要刷"
                       % "、".join(row["name"] for row in locked_schools)),
            "lockedSchools": locked_schools,
        })
        return base

    if frontier_blocked:
        base.update({
            "mode": "bag",
            "reason": ("先服用背包里的丹药把低品补满（%s）；低品没服满之前不打下一级材料。"
                       % "、".join(frontier_blocked)),
        })
        return base

    base["reason"] = "六系心法都已 5 级，可服用的丹药也装满了，暂时不用刷十殿阎罗。"
    return base


def state(info, slot=None):
    """页面载荷：六系心法 + 两个角色的丹药进度 + 十殿阎罗推荐。"""
    info = info or {}
    schools = _school_rows()
    counts = _bag_counts(info)
    spirit = _spirit(info)
    ten = _ten_stages()
    roles = []
    for role in _roles(info):
        role_schools = _schools_for_role(schools, role, counts)
        low = sum(school["low"] for school in role_schools)
        high = sum(school["high"] for school in role_schools)
        used = sum(grade["own"] for school in role_schools for grade in school["grades"])
        cap = sum(grade["numMax"] for school in role_schools for grade in school["grades"])
        roles.append(dict(
            role,
            schools=role_schools,
            summary={
                "low": low, "high": high, "total": low + high,
                "pillsUsed": used, "pillsMax": cap,
                "heartMaxed": len([s for s in role_schools
                                   if s["level"] >= s["maxLevel"]]),
                "schoolCount": len(role_schools),
            },
            recommendTen=_recommend_ten(role_schools, role["level"], spirit, counts),
        ))
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "readAt": int(time.time() * 1000),
        "wallet": {"spirit": spirit},
        "schools": schools,
        "roles": roles,
        "tenStages": [dict(ten[grade]) for grade in sorted(ten)],
        "hasRoles": bool(roles),
    }
