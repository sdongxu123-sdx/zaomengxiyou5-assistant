# -*- coding: utf-8 -*-
"""洗练 数据整理模块（独立，不改动工具箱已有文件）。

五个系统的免费洗练（路由与参数均已实测确认）：

| 系统 | 路由 | 免费参数 | 免费额度（VIP 表） | 用掉的计数器 |
|---|---|---|---|---|
| 法宝 | scene.magicWeaponHandler.tryResetAttrFree | {entityId, lock?} | amuletResetNum | amuletResetCnt |
| 灵符 | scene.magicWeaponHandler.tryResetRuneAttr | {entityId, type:2, lock?} | runeResetNum | runeResetNum |
| 羽毛 | scene.wingHandler.featherVIPRest          | {entityId} | featherResetNum | featherResetNum |
| 精魄 | scene.formationHandler.formationFlagRest  | {entityId, index:2} | formationResetNum | formationResetNum |
| 阵眼 | scene.formationHandler.formationFlagRest  | {entityId, index:2} | formationResetNum | formationResetNum |

实测（账号 3922097053 / 槽0 / VIP8）：
  羽毛 featherVIPRest {entityId}                      -> code 200，featherResetNum 0->1
  灵符 tryResetRuneAttr {entityId, type:2}            -> code 200，runeResetNum 0->1
  精魄 formationFlagRest {entityId, index:2}          -> code 200，formationResetNum 0->1
  阵眼 formationFlagRest {entityId, index:2}          -> code 200，formationResetNum 0->1 （同一计数器）
  法宝 tryResetAttrFree {entityId}                    -> code 500 "道具数量不足"（5星法宝仍需材料）

【重要】绝不消耗点券：
  客户端在材料不足时会 fastBuyItem 弹窗用点券买材料；本模块一律不调用任何
  fastBuy / buy 路由，且在动手前先检查"免费额度"或"材料是否足够"，不足就直接拒绝。
  index=0/1 与 type=0/1 都是材料/点券档（灵符 0=符魂 1=神纹，精魄/阵眼 0=魄心
  1=点券材料），本模块永不使用。
"""
import json
import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import magicweapon_data as mwd  # noqa: E402
import game_config  # noqa: E402
from runtime_paths import find_table, table_dir, table_dirs  # noqa: E402


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_CONFIG_DIR = table_dir("feature_config")

# 各系统免费洗练所需的二级密码保护（SecondPassword.json 用路由名的 MD5 做键）
# 说明：服务端要求请求体里带 password 字段，否则返回 code=502 二级密码错误。

SYSTEMS = {
    "magic": "法宝洗练",
    "rune": "灵符洗练",
    "feather": "羽毛洗练",
    "jingpo": "精魄洗练",
    "zhenyan": "阵眼洗练",
}

# 材料（付费/道具档用；本模块只用于"检查是否足够"，绝不自动购买）
MATERIALS = {
    "magic_1": (101301001, "法宝洗炼石"),
    "magic_2": (101301002, "祝福洗炼石"),
    "rune": (101026012, "神纹"),
    "rune_soul": (101026006, "符魂"),
    "feather": (101026010, "凤绒"),
    "jingpo": (101026011, "魄晶"),
    "zhenyan": (101026014, "魄玉"),
    "po_soul": (101026004, "魄心"),
    "equ": (101026008, "装备洗炼石"),
    "pet_equ": (101026009, "灵宠装备洗炼石"),
}

# 免费洗练的调用定义（实测确认）
# lockKey: 洗练请求里"锁定词条"的字段名（BasicViewWash.param 里就是 "lock"，值是属性名数组）
# confirmRoute/confirmArgs: 洗出结果后的"保存/替换"确认请求；None 表示服务器已直接落袋
#
# 【法宝有两套，别搞混】
#   A. tryResetAttrFreeVIP  —— 真正的"免费洗练"（btnFree -> resetVip）
#        实测：零材料消耗、扣 VIP.amuletResetNum 额度、回包直接给 newMagicWeapon，
#              【无法选择保存、直接替换】。客户端按钮只发 entityId；
#              这里按 BasicViewWash 的同名字段补 lock（服务端是否认锁待实测，
#              不锁时不带该字段，行为与客户端一致）。
#   B. tryResetAttrFree     —— 选择框里的"按钮2"（MagicResetSelectMediator.btn2）
#        受 _has2 = ConsumeManager.checkNodeEnough(MagicweaponReset[item]) 约束，
#        即"不消耗法宝洗炼石但仍需其它材料"，材料不足就报"道具数量不足"。
#        不是真正的零消耗免费档，故本模块不用它。
FREE_CALLS = {
    "magic": {
        "route": "scene.magicWeaponHandler.tryResetAttrFreeVIP",
        "args": lambda eid: {"entityId": eid},
        # 客户端免费档请求体只有 entityId；锁定时补 "lock": [属性名...]。
        # 该路由的 lock 支持未经客户端验证，UI 与文档都标注「待实测」。
        "lockKey": "lock",
        "canLock": True,
        "autoReplace": True,
        "confirmRoute": None,
        "confirmArgs": None,
    },
    "rune": {
        "route": "scene.magicWeaponHandler.tryResetRuneAttr",
        "args": lambda eid: {"entityId": eid, "type": 2},   # 2 = 免费档（非点券）
        # 客户端 RuneWashView（extends BasicView）只发 {entityId, type}；
        # 这里同样按 "lock": [属性名...] 补锁定，服务端是否认锁待实测。
        "lockKey": "lock",
        "canLock": True,
        # 面板实测：免费档洗出直接覆盖，没有保存/回退这一步。
        "autoReplace": True,
        "confirmRoute": None,
        "confirmArgs": None,
    },
    "feather": {
        "route": "scene.wingHandler.featherVIPRest",
        "args": lambda eid: {"entityId": eid},
        # WashFeatherView.itemValue 是 BasicViewWash 子类 -> param 含 lock 数组
        "lockKey": "lock",
        "canLock": True,
        # FeatherSureMediator: {entityId, replace: true/false}
        # 只有 VIP 配表 isFeatherResetKeep=1（V8 起）才会弹这个框；
        # 低 VIP 免费档直接覆盖，见 can_keep()。
        "confirmRoute": "scene.wingHandler.featherSureRest",
        "confirmArgs": lambda eid: {"entityId": eid, "replace": True},
    },
    "jingpo": {
        "route": "scene.formationHandler.formationFlagRest",
        "args": lambda eid: {"entityId": eid, "index": 2},  # 2 = 免费档（0 是点券）
        "lockKey": "lock",
        "canLock": True,
        # ForSureWashMediator: {entityId, replace: true/false}
        "confirmRoute": "scene.formationHandler.formationFlagSureRest",
        "confirmArgs": lambda eid: {"entityId": eid, "replace": True},
    },
    "zhenyan": {
        "route": "scene.formationHandler.formationFlagRest",
        "args": lambda eid: {"entityId": eid, "index": 2},
        "lockKey": "lock",
        "canLock": True,
        "confirmRoute": "scene.formationHandler.formationFlagSureRest",
        "confirmArgs": lambda eid: {"entityId": eid, "replace": True},
    },
}

# 洗练出属性后，需要"保存/替换"确认的系统（其余是服务器直接落袋）
NEEDS_CONFIRM = {k for k, v in FREE_CALLS.items() if v.get("confirmRoute")}

# 各对象的"可洗词条"字段（用于锁定/展示）。实测取属性名。
# 注意：成长率 growthRate、五行 fiveElements、洗练值 srValue 是法宝洗练的核心结果，
#       必须展示，不能排除（之前误排除过，属 bug）。
ELEMENT_NAMES = {1: "白虎", 2: "青龙", 3: "玄武", 4: "朱雀", 5: "黄麟"}

ATTR_SKIP = {
    "entityId", "id", "index", "type", "name", "part", "lock", "createTime",
    "updateTime", "isConsume", "quality", "classType", "resourceId",
    "showFace", "wingFacade", "hole", "inlay", "power", "skills",
    "atkAdd", "hpMaxAdd", "mpMaxAdd", "phyDefAdd", "hitAdd", "dodgeAdd",
    "criticalAdd", "luckyAdd", "guardianAdd", "toughnessAdd",
}

# 洗练展示时要保留的"列表型"字段
LIST_ATTRS = ("fiveElements",)

# 客户端 PropColor：属性值按 QualityColor 表的阈值取色，不取物品品质色
ATTR_COLOR_HEX = ("#FFFFFF", "#00FF00", "#1E63FF", "#BC00D2",
                  "#F6FF00", "#EA0000", "#FF7300")
ATTR_COLOR_NAMES = ("普通", "优秀", "精良", "史诗", "传说", "神器", "上古")


def five_elements_text(value):
    """五行 -> 可读文本。支持 [1,3,4] / "1,3,4" / "1;3" 等形态。"""
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raw = str(value).replace(";", ",")
        items = [x for x in raw.split(",") if x != ""]
    names = []
    for x in items:
        try:
            names.append(ELEMENT_NAMES.get(int(x), str(x)))
        except (TypeError, ValueError):
            names.append(str(x))
    names.sort()
    return "/".join(names)


def current_attrs(item):
    """取对象当前会被洗练的词条名（属性名）。

    实测：极水血魄 洗出属性是 hpMax/dodge/reHP，配表 attributes=hpMax;reHP;dodge；
    所以"锁定"用的就是这些属性字段名。
    法宝的成长率/五行也在其中（它们是法宝洗练的核心结果）。
    """
    if not isinstance(item, dict):
        return []
    return sorted(k for k, v in item.items()
                  if k not in ATTR_SKIP
                  and (not isinstance(v, (dict, list)) or k in LIST_ATTRS))


# 与客户端 AttrManager.attributeToName（modules/abc/AttrManager.as:76-186）同口径
ATTR_LABELS = {
    "hpMax": "生命", "mpMax": "魔法", "atk": "攻击", "phyDef": "防御",
    "magRes": "魔抗", "reduceMagDef": "破魔", "hit": "命中", "dodge": "闪避",
    "critical": "暴击", "toughness": "韧性", "lucky": "幸运", "guardian": "守护",
    "reHP": "回血", "reMP": "回魔", "soar": "腾空", "sprint": "疾行",
    "xMove": "速度", "fatigueMax": "疲劳", "reFatigue": "恢复",
    "lightResist": "光抗", "darkResist": "暗抗", "waterResist": "水抗",
    "fireResist": "火抗", "woodResist": "木抗", "soilResist": "土抗",
    "windResist": "风抗", "rayResist": "雷抗",
    # 法宝洗练的核心结果，不在 AttrManager 的通用表里
    "growthRate": "成长率", "srValue": "洗练值", "fiveElements": "五行",
}

# 灵符三个孔位（客户端 RuneWashView.names = 天市/紫微/太微）
RUNE_PARTS = {0: "天市", 1: "紫微", 2: "太微"}

# 等级单独展示，不当成洗练词条
NON_ATTR_KEYS = {"level"}


def _text_of(key, value):
    if key == "fiveElements":
        return five_elements_text(value)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def attr_color(key, value):
    """与客户端 PropColor.getColorByQuality 同阈值的取色。"""
    v = _float(value)
    cfg = (game_config.table("QualityColor") or {}).get(key)
    if v is None or not isinstance(cfg, dict) or not cfg:
        return None, ""
    for index in range(6):
        limit = _float(cfg.get("v%d" % (index + 1)))
        if limit is None:
            return None, ""
        if v < limit:
            return ATTR_COLOR_HEX[index], ATTR_COLOR_NAMES[index]
    return ATTR_COLOR_HEX[6], ATTR_COLOR_NAMES[6]


def attr_range(cfg_row, key):
    """配表里的取值范围（"min;max"）；取不到就返回空串。"""
    if not isinstance(cfg_row, dict):
        return ""
    raw = cfg_row.get(key)
    if not isinstance(raw, str) or ";" not in raw:
        return ""
    low, high = raw.split(";")[:2]
    return "%s~%s" % (low.strip(), high.strip())


def feather_config(node):
    """羽毛的配表行（Feather 表按 id 索引），用于显示范围。"""
    if not isinstance(node, dict):
        return None
    cfg = (game_config.table("Feather") or {}).get(str(node.get("id")))
    return cfg if isinstance(cfg, dict) else None


def item_power(node):
    """与客户端 FightPowerManager.getFightPowerByItemVo 同一公式。"""
    if not isinstance(node, dict):
        return None
    stored = _float(node.get("power"))
    if stored is not None and stored > 0:
        return int(round(stored))
    coeff = (game_config.table("PowerAttribute") or {}).get("1") or {}
    total = 0.0
    for key in ("hpMax", "mpMax", "atk", "phyDef", "hit", "dodge",
                "critical", "toughness", "lucky", "guardian", "reHP", "reMP"):
        value = _float(node.get(key))
        weight = _float(coeff.get(key))
        if value is not None and weight is not None:
            total += value * weight
    return int(round(total))


def attr_rows(node, cfg_row=None):
    """把节点上的词条整理成 [{key,label,value,text}]，供界面直接渲染。

    传 cfg_row（羽毛配表行）时额外给出 color/tier/range：
    颜色取 QualityColor 阈值，范围取配表 "min;max"。
    """
    rows = []
    for key in current_attrs(node):
        if key in NON_ATTR_KEYS:
            continue
        value = node.get(key)
        if isinstance(value, (dict, list)) and key not in LIST_ATTRS:
            continue
        text = _text_of(key, value)
        if not text:
            continue
        row = {"key": key, "label": ATTR_LABELS.get(key, key),
               "value": value, "text": text}
        if cfg_row is not None:
            color, tier = attr_color(key, value)
            if color:
                row["color"] = color
                row["tier"] = tier
                span = attr_range(cfg_row, key)
                if span:
                    row["range"] = span
        rows.append(row)
    return rows


def _attr_keys(node):
    return [row["key"] for row in attr_rows(node)]


def rune_part_text(part):
    try:
        return RUNE_PARTS.get(int(part), "孔位%s" % part)
    except (TypeError, ValueError):
        return "孔位%s" % part if part not in (None, "") else ""


def free_call(key, entity_id, lock=None):
    """取某系统的免费调用 (route, args)。args 不含 password。

    lock: 要锁定的词条名列表（不参与洗练、保持原值）。
          免费 VIP 档锁定不额外消耗：客户端 BasicViewWash.updateText 只在
          材料/点券档按 (1+lock.length) 倍显示消耗，param1==0 的免费档只扣 VIP 次数。
    """
    spec = FREE_CALLS.get(key)
    if not spec:
        return None, None
    args = spec["args"](entity_id)
    lock_key = spec.get("lockKey")
    if lock and lock_key:
        args[lock_key] = list(lock)
    return spec["route"], args


def can_lock(key):
    """该系统能否锁词条（显式标志，不靠推断）。

    羽毛/精魄/阵眼：客户端 BasicViewWash 本身就发 lock 数组。
    法宝/灵符：客户端免费档 UI 没有锁定入口，本工具按同名字段补 lock；
              服务端是否认锁待实测（见 docs/api-analysis/系统-洗练.md）。
    """
    spec = FREE_CALLS.get(key) or {}
    return bool(spec.get("canLock"))


def no_lock_reason(key):
    """不能锁定时给出具体原因。"""
    spec = FREE_CALLS.get(key) or {}
    return spec.get("noLockReason") or "该系统不支持锁定词条"


def auto_replace(key):
    """该系统是否"免费档直接替换、无法选择保存"。"""
    spec = FREE_CALLS.get(key) or {}
    return bool(spec.get("autoReplace"))


def can_keep(key, info, vip_table=None, config_dir=DEFAULT_CONFIG_DIR):
    """免费档洗出后能否选「保留旧词条」。

    面板实测：阵法（精魄/阵眼，V7 起有免费档）可以保留；羽毛从 V8 起
    （VIP.isFeatherResetKeep=1）才弹保留框，V7 及以下直接覆盖；
    法宝、灵符免费档直接覆盖。
    """
    if key in ("jingpo", "zhenyan"):
        return True
    if key == "feather":
        if vip_table is None:
            vip_table = load_vip(config_dir)
        row = vip_table.get(vip_level(info)) or {}
        return bool(_int(row, "isFeatherResetKeep"))
    return False


def confirm_call(key, entity_id, replace=True):
    """取某系统的"保存/替换"确认调用 (route, args)；不需要确认则返回 (None, None)。

    replace=True  保存新词条；replace=False 保留旧词条（回退）。
    """
    spec = FREE_CALLS.get(key) or {}
    route = spec.get("confirmRoute")
    if not route:
        return None, None
    args = spec["confirmArgs"](entity_id)
    if "replace" in args:
        args["replace"] = bool(replace)
    return route, args


def _load(config_dir, name):
    with open(find_table("feature_config", name, prefer=config_dir), encoding="utf-8") as f:
        return json.load(f)


def _int(node, key, default=0):
    try:
        return int(node.get(key, default))
    except (TypeError, ValueError):
        return default


def load_vip(config_dir=DEFAULT_CONFIG_DIR):
    try:
        table = _load(config_dir, "VIP.json")
    except Exception:
        return {}
    out = {}
    for key, v in (table or {}).items():
        if isinstance(v, dict):
            try:
                out[int(v.get("id", key))] = v
            except (TypeError, ValueError):
                continue
    return out


def vip_level(info):
    return _int(((info or {}).get("vip") or {}), "level", 0)


def _used(info, field):
    eds = (info or {}).get("everyDaySetting") or {}
    try:
        return int(eds.get(field) or 0)
    except (TypeError, ValueError):
        return 0


def wash_quota(info, vip_table=None, config_dir=DEFAULT_CONFIG_DIR):
    """五个系统的今日免费洗练额度（已用/可用）。

    精魄与阵眼共用 formationResetNum 这一个计数器（实测确认）。
    """
    if vip_table is None:
        vip_table = load_vip(config_dir)
    lvl = vip_level(info)
    v = vip_table.get(lvl) or {}

    def row(key, total_key, used_field):
        total = _int(v, total_key)
        used = _used(info, used_field)
        return {
            "name": SYSTEMS[key],
            "vip": lvl,
            "freeTotal": total,
            "freeUsed": used,
            "freeLeft": max(0, total - used),
            "usedField": used_field,
            "route": FREE_CALLS[key]["route"],
        }

    q = {
        "magic": row("magic", "amuletResetNum", "amuletResetCnt"),
        "rune": row("rune", "runeResetNum", "runeResetNum"),
        "feather": row("feather", "featherResetNum", "featherResetNum"),
        "jingpo": row("jingpo", "formationResetNum", "formationResetNum"),
        "zhenyan": row("zhenyan", "formationResetNum", "formationResetNum"),
    }
    # 精魄/阵眼共享同一计数器，标注出来免得误判成两份额度
    q["jingpo"]["sharedWith"] = "zhenyan"
    q["zhenyan"]["sharedWith"] = "jingpo"
    return q


def materials(info, config_dir=DEFAULT_CONFIG_DIR):
    bag = ((info or {}).get("bag") or {}).get("item") or {}
    try:
        props = _load(config_dir, "Prop.json")
    except Exception:
        props = {}
    out = {}
    for key, (iid, fallback) in MATERIALS.items():
        node = bag.get(str(iid))
        count = _int(node, "count") if isinstance(node, dict) else 0
        name = (props.get(str(iid)) or {}).get("name") or fallback
        out[key] = {"id": iid, "name": name, "count": count}
    return out


# ---------- 可洗对象 ----------

def _entity(node):
    return node.get("entityId") if isinstance(node, dict) else None


def _inlay_items(host):
    """宿主的 inlay -> [(pos, node)]；只收带 entityId 的节点。

    存档里的 inlay 是「位置 -> 节点」字典（翅膀/法宝同构），
    兼容 list 形态只为容错，正常不会出现。
    """
    inlay = host.get("inlay") if isinstance(host, dict) else None
    if isinstance(inlay, dict):
        items = list(inlay.items())
    elif isinstance(inlay, list):
        items = list(enumerate(inlay))
    else:
        return []
    return [(pos, node) for pos, node in items
            if isinstance(node, dict) and node.get("entityId")]


def _role_nodes(info, part):
    """两个角色身上对应部位的节点（p1/p2.equipments.<part>）。"""
    out = []
    for key in mwd.ROLE_KEYS:
        node = (((info or {}).get(key) or {}).get("equipments") or {}).get(part)
        if isinstance(node, dict) and node.get("entityId"):
            out.append(node)
    return out


def _hosts(info, bag_key, equip_part):
    """所有可能承载镶嵌物的宿主：身上装备的 + 背包里的。"""
    hosts, seen = [], set()
    for node in _role_nodes(info, equip_part):
        eid = str(node.get("entityId"))
        if eid not in seen:
            seen.add(eid)
            hosts.append(node)
    bag = ((info or {}).get("bag") or {}).get(bag_key) or {}
    if isinstance(bag, dict):
        for node in bag.values():
            if not isinstance(node, dict) or not node.get("entityId"):
                continue
            eid = str(node.get("entityId"))
            if eid not in seen:
                seen.add(eid)
                hosts.append(node)
    return hosts


def _slot_text(pos):
    if pos in (None, ""):
        return ""
    try:
        return "孔位 %d" % (int(pos) + 1)
    except (TypeError, ValueError):
        return "孔位 %s" % pos


# 法宝由独立按钮控制的核心结果，不作为可锁词条
MAGIC_CORE_KEYS = {"growthRate", "fiveElements", "srValue"}


def list_amulets(info):
    bag = ((info or {}).get("bag") or {}).get("magicWeapon") or {}
    equipped = {}
    nodes = list(bag.values())
    for index, key in enumerate(mwd.ROLE_KEYS):
        node = (((info or {}).get(key) or {}).get("equipments") or {}).get("amulet")
        if isinstance(node, dict) and node.get("entityId"):
            equipped[str(node.get("entityId"))] = index
            nodes.append(node)
    rows, seen = [], set()
    for node in nodes:
        eid = _entity(node)
        if not eid:
            continue
        eid = str(eid)
        if eid in seen:
            continue
        seen.add(eid)
        attrs = attr_rows(node)
        rows.append({
            "entityId": eid,
            "name": node.get("name", ""),
            "level": node.get("level"),
            "quality": mwd.quality_of(node.get("quality")),
            "equippedRole": equipped.get(eid),
            "attrs": attrs,
            "lockable": [a["key"] for a in attrs
                         if a["key"] not in MAGIC_CORE_KEYS],
        })
    rows.sort(key=lambda r: (r["equippedRole"] is None,
                             -(r["level"] or 0), r["entityId"]))
    return rows


def list_runes(info):
    """灵符：背包 + 已镶嵌在法宝里的（身上装备的法宝优先）。

    客户端洗练界面显示的是所选法宝 inlay 里的灵符，背包里的灵符不在洗练列表里；
    这里两边都收，镶在法宝上的标「佩戴中 / 镶嵌于 X」。
    """
    bag = ((info or {}).get("bag") or {})
    equipped_ids = {str(n.get("entityId")) for n in _role_nodes(info, "amulet")}
    rows, seen = [], set()
    for host in _hosts(info, "magicWeapon", "amulet"):
        hid = str(host.get("entityId"))
        host_equipped = hid in equipped_ids
        for pos, node in _inlay_items(host):
            eid = str(node.get("entityId"))
            if eid in seen:
                continue
            seen.add(eid)
            rows.append({
                "entityId": eid, "id": node.get("id"),
                "name": node.get("name", ""), "part": node.get("part"),
                "partText": rune_part_text(node.get("part")),
                "lock": node.get("lock"),
                "attrs": attr_rows(node),
                "lockable": _attr_keys(node),
                "power": item_power(node),
                "source": "inlay",
                "hostName": host.get("name", ""),
                "hostEntityId": hid,
                "hostEquipped": host_equipped,
                "pos": pos,
                "posText": _slot_text(pos),
            })
    for node in ((bag.get("rune") or {}).values()):
        eid = _entity(node)
        if not eid:
            continue
        eid = str(eid)
        if eid in seen:
            continue
        seen.add(eid)
        rows.append({
            "entityId": eid, "id": node.get("id"),
            "name": node.get("name", ""), "part": node.get("part"),
            "partText": rune_part_text(node.get("part")),
            "lock": node.get("lock"),
            "attrs": attr_rows(node),
            "lockable": _attr_keys(node),
            "power": item_power(node),
            "source": "bag",
            "hostName": "",
            "hostEntityId": "",
            "hostEquipped": False,
            "pos": None,
            "posText": "",
        })

    def sort_key(r):
        if r["source"] == "inlay":
            return (0 if r["hostEquipped"] else 1, str(r.get("hostName")),
                    _int(r, "part", 9), str(r["entityId"]))
        return (2, "", _int(r, "part", 9), str(r["entityId"]))

    rows.sort(key=sort_key)
    return rows


def list_feathers(info):
    """羽毛：背包 + 已镶嵌在翅膀里的（身上装备的翅膀优先）。"""
    bag = ((info or {}).get("bag") or {})
    equipped_ids = {str(n.get("entityId")) for n in _role_nodes(info, "wing")}
    rows, seen = [], set()
    for host in _hosts(info, "wing", "wing"):
        hid = str(host.get("entityId"))
        host_equipped = hid in equipped_ids
        for pos, node in _inlay_items(host):
            eid = str(node.get("entityId"))
            if eid in seen:
                continue
            seen.add(eid)
            rows.append({
                "entityId": eid, "id": node.get("id"),
                "name": node.get("name", ""),
                "attrs": attr_rows(node, feather_config(node)),
                "lockable": _attr_keys(node),
                "source": "inlay",
                "hostName": host.get("name", ""),
                "hostEntityId": hid,
                "hostEquipped": host_equipped,
                "pos": pos,
                "posText": _slot_text(pos),
            })
    for node in ((bag.get("feather") or {}).values()):
        eid = _entity(node)
        if not eid:
            continue
        eid = str(eid)
        if eid in seen:
            continue
        seen.add(eid)
        rows.append({
            "entityId": eid, "id": node.get("id"),
            "name": node.get("name", ""),
            "attrs": attr_rows(node, feather_config(node)),
            "lockable": _attr_keys(node),
            "source": "bag",
            "hostName": "",
            "hostEntityId": "",
            "hostEquipped": False,
            "pos": None,
            "posText": "",
        })

    def sort_key(r):
        if r["source"] == "inlay":
            return (0 if r["hostEquipped"] else 1, str(r.get("hostName")),
                    _int(r, "pos", 99), str(r["entityId"]))
        return (2, "", 0, str(r["entityId"]))

    rows.sort(key=sort_key)
    return rows


# 阵眼属性（part）在配表里体现为 partName：血魄·极金阵眼 / 极金阵眼·阴
# part 1..12 依次是 金木水火土风雨雷电天气空间时间；这里从 partName 解析，
# 配表以后加新属性也不用改代码。
FORMATION_SLOTS = {1: "血魄", 2: "智魄", 3: "力魄", 4: "骨魄", 5: "阴", 6: "阳"}


def formation_element(cfg):
    """从 partName 取属性名（金/木/水/火/土/风/雨/雷/电/天气/空间/时间）。"""
    name = str(cfg.get("partName") or "")
    head = name.split("阵眼")[0]
    if "·" in head:
        head = head.split("·")[-1]
    if head.startswith("极"):
        head = head[1:]
    return head or ("属性%s" % cfg.get("part", ""))


def washed_count(entity_id, info=None, form=None):
    """从配表反查该对象已洗练次数（formationFlag.washNum 就是已洗次数）。

    实测：极水血魄(220030301) washNum=108，洗一次后仍是原值，
    说明 washNum 是【当前灵魄等级对应的累计洗练数】，不是剩余次数。
    这里只做展示，不用它做限额判断。
    """
    return None


def list_formation_items(info, config_dir=DEFAULT_CONFIG_DIR):
    """佩戴中的精魄 / 阵眼（在 info.formation 里，按位置码索引）。

    位置码 3-4 位：RCCS = 阵容(1-4) + 列(0) + 槽位(S)
      槽位 1-4 = 血/智/力/骨魄（精魄），5 = 阵眼·阴，6 = 阵眼·阳
    返回 {"jingpo": [...], "zhenyan": [...]}，只含 isWash != 0 的可洗项。
    """
    form = (info or {}).get("formation") or {}
    try:
        ff = _load(config_dir, "FormationFlag.json")
    except Exception:
        ff = {}
    try:
        props = _load(config_dir, "Prop.json")
    except Exception:
        props = {}

    out = {"jingpo": [], "zhenyan": []}
    for pos, node in form.items():
        if not isinstance(node, dict):
            continue
        cfg = ff.get(str(node.get("id"))) or {}
        is_wash = cfg.get("isWash")
        if is_wash not in (1, 2):
            continue
        mat = None
        item_wash = cfg.get("itemWash")
        if isinstance(item_wash, str) and item_wash.startswith("item,"):
            bits = item_wash.split(",")
            mat = {"id": int(bits[1]), "count": int(bits[2]),
                   "name": (props.get(bits[1]) or {}).get("name", bits[1])}
        lockable = [a for a in str(cfg.get("attributes", "")).split(";") if a]
        part_type = cfg.get("partType")
        try:
            part_type = int(part_type)
        except (TypeError, ValueError):
            part_type = 0
        row = {
            "pos": pos,
            "entityId": node.get("entityId"),
            "id": node.get("id"),
            "name": node.get("name", ""),
            "part": cfg.get("part"),
            "partType": part_type,
            "partName": cfg.get("partName", ""),
            "element": formation_element(cfg),
            "slotLabel": FORMATION_SLOTS.get(part_type, ""),
            "attributes": cfg.get("attributes", ""),
            "attrs": attr_rows(node),
            # 可锁词条 = 配表 attributes 用 ; 分隔的属性名（精魄/阵眼就是这些）
            "lockable": lockable,
            "lockableLabels": [ATTR_LABELS.get(a, a) for a in lockable],
            "washNum": cfg.get("washNum"),
            "grade": "精魄" if is_wash == 1 else "阵眼",
            "material": mat,
        }
        out["jingpo" if is_wash == 1 else "zhenyan"].append(row)
    for key in ("jingpo", "zhenyan"):
        out[key].sort(key=lambda r: (_int(r, "part", 0),
                                     _int(r, "partType", 0)))
    return out


def candidates(info, system, config_dir=DEFAULT_CONFIG_DIR):
    """某系统的可洗对象列表。"""
    if system == "magic":
        return list_amulets(info)
    if system == "rune":
        return list_runes(info)
    if system == "feather":
        return list_feathers(info)
    if system in ("jingpo", "zhenyan"):
        return list_formation_items(info, config_dir)[system]
    return []


def state(info, slot=None, config_dir=DEFAULT_CONFIG_DIR):
    """五个系统的页面状态；只解析存档，不发任何请求。"""
    quota = wash_quota(info, None, config_dir)
    vip_table = load_vip(config_dir)
    systems = {}
    for key, label in SYSTEMS.items():
        q = dict(quota[key])
        shared = q.get("sharedWith")
        keep = can_keep(key, info, vip_table)
        systems[key] = {
            "label": label,
            "quota": q,
            "sharedLabel": SYSTEMS.get(shared, "") if shared else "",
            "canLock": can_lock(key),
            "noLockReason": no_lock_reason(key),
            "canKeep": keep,
            "autoReplace": auto_replace(key) or not keep,
            "needsConfirm": key in NEEDS_CONFIRM,
            "candidates": candidates(info, key, config_dir),
        }
    return {
        "recordName": (info or {}).get("name"),
        "slot": int(slot or 0),
        "vip": vip_level(info),
        "systems": systems,
        "materials": materials(info, config_dir),
    }


if __name__ == "__main__":
    vip = load_vip()
    print("VIP 免费洗练额度（精魄/阵眼共用 formationResetNum）:")
    print("  %-4s %-6s %-6s %-6s %-8s %-6s %s"
          % ("VIP", "法宝", "灵符", "羽毛", "精魄+阵眼", "点券档", "开关"))
    for lv in sorted(vip):
        v = vip[lv]
        print("  %-4d %-6s %-6s %-6s %-8s %-6s isEquReset=%s"
              % (lv, v.get("amuletResetNum"), v.get("runeResetNum"),
                 v.get("featherResetNum"), v.get("formationResetNum"),
                 v.get("isFeatherWash"), v.get("isEquReset")))
    print("\n免费调用:")
    for k, spec in FREE_CALLS.items():
        print("  %-8s %-44s %s" % (SYSTEMS[k], spec["route"],
                                   spec["args"]("<entityId>")))
