# -*- coding: utf-8 -*-
r"""角色面板属性汇总：把进档回包里的 p1/p2 还原成客户端 UserVO 的 all* 面板值。

一、为什么要本地汇总
  进档回包只给服务器侧的基础值（atk/phyDef/hpMax/hit/dodge/reHP/reMP），暴击、幸运、
  韧性、守护和八系抗性要靠身上的装备、宝石、注入、萃取、重铸、器灵、秘技、阵法、光环
  在客户端累加出来；世界 Boss 的伤害公式（BattleModelManager.as:750-849、722-747）
  直接吃这些 all* 值。累加口径完全照抄客户端：
    models/managers/UserModelManager.as:1054-1075  BuildUserVoByObject 的调用顺序
    models/vo/UserVO.as:282-291                    initEquipment（时装外观除外，属性走 addItem）
    models/vo/UserVO.as:293-389                    updateItemHandler，面板累加的唯一入口
    models/vo/players/Equipment.as:130-227         addItem + checkPartChangeAtt（pet/fairy 不计属性）
    models/vo/players/ItemVo.as:314-397            all* = 本体 + 等级成长 (+ 时装宝珠乘区)
    modules/utils/AttributeValue.as:252-274        宝石的属性名与数值（Prop.attributeV1/attributeV2）
    modules/utils/AttributeValue.as:421-440        注入 EquInject / 萃取 EquExtract 的加成
    models/vo/UserVO.as:459-475                    updateProperty：等级成长 + 角色基础抗性
    models/vo/UserVO.as:529-590                    all* 取值时的 Math.round
  顺序也照抄：装备先累加，再补等级成长，然后阵法、光环、秘技。

二、取整细节
  AS3 的 Math.round 是 floor(x+0.5)，ItemVo.getNumber() 会额外 +0.0001，而 getLevelAdd()
  传参时又加了一次 0.0001，所以等级成长实际是 round(level*add + 0.0002)。宝珠乘区走
  Unify.round()，等价于同一个 floor(x+0.5)。这些逐处照搬，不做「四舍五入」的想当然。

三、算不出来的一律标「未知」，不猜值
  - EquExtract 快照只剩 1 行，装备萃取的加成读不到；
  - 宝石 id 在 Prop 表里查不到时，那颗宝石的注入/萃取加成算不出（宝石本体属性仍按回包算）；
  - 时装宝珠/套装乘区要看 FashionExtract.basicAtt、suitAtt 与 FashionSuit，缺行就标未知。
  unknown 列表会带着「哪一件装备、哪一项」的中文说明，方便和游戏内属性面板逐条核对。
"""
import math
import os
import sys

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from game_config import table  # noqa: E402

# UserVO.as:312-333 里 updateItemHandler 实际累加的属性，顺序也按它排
ATTRS = ("hpMax", "mpMax", "atk", "phyDef", "hit", "dodge", "critical",
         "toughness", "lucky", "guardian", "reHP", "reMP", "soar", "sprint",
         "lightResist", "darkResist", "waterResist", "fireResist",
         "woodResist", "soilResist", "windResist", "rayResist")
ATTR_LABELS = {
    "hpMax": "生命", "mpMax": "魔法", "atk": "攻击", "phyDef": "防御",
    "hit": "命中", "dodge": "闪避", "critical": "暴击", "toughness": "韧性",
    "lucky": "幸运", "guardian": "守护", "reHP": "回血", "reMP": "回魔",
    "soar": "腾空", "sprint": "疾行",
    "lightResist": "光抗", "darkResist": "暗抗", "waterResist": "水抗",
    "fireResist": "火抗", "woodResist": "木抗", "soilResist": "土抗",
    "windResist": "风抗", "rayResist": "雷抗",
}
RESIST_ATTRS = ATTRS[-8:]
# ItemPart.as:208-221：只有这三格吃宝珠乘区
FASHION_BAOZHU_PARTS = ("fashionWeapon", "fashionArmor", "fashionHelmet")
# Equipment.as:216-227：这两格上身但不加面板属性
SKIP_PARTS = ("pet", "fairy")
# ItemVoManager.as:488-558：id 前两位 → 配置表；9 位或 11 位 id 才认
TABLE_BY_PREFIX = {
    10: "Prop", 11: "Equipment", 12: "Fashion", 13: "Magicweapon", 14: "Title",
    15: "Wing", 16: "Feather", 17: "Pet", 18: "Card", 19: "Fairy",
    20: "MonsterCard", 21: "Rune", 22: "FormationFlag", 24: "PetElf",
}
_TABLES = {}


def _rows(name):
    """按表名取快照，缓存一次；缺表返回空 dict。"""
    if name not in _TABLES:
        try:
            _TABLES[name] = table(name) or {}
        except Exception:  # noqa: BLE001  缺表按「读不到」处理，不中断汇总
            _TABLES[name] = {}
    return _TABLES[name]


def _num(value, default=0.0):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_round(value):
    """AS3 Math.round：floor(x+0.5)。"""
    return float(math.floor(_num(value) + 0.5))


def _get_number(value):
    """ItemVo.getNumber()：Math.round(x + 0.0001)。"""
    return float(math.floor(_num(value) + 0.0001 + 0.5))


def config_vo(item_id):
    """ItemVo.configVo：按 id 前两位找配置表行，查不到给空 dict（客户端是 {}）。"""
    text = str(item_id if item_id is not None else "").strip()
    if len(text) not in (9, 11):
        return {}
    name = TABLE_BY_PREFIX.get(int(_num(text[:2], -1)))
    if not name:
        return {}
    return _rows(name).get(text) or {}


def gem_attr(gem_id):
    """AttributeValue.getPropVoConfigValues()：宝石的属性名 + 数值；认不出返回空 dict。"""
    row = config_vo(gem_id)
    if not row:
        return {}
    attr = str(row.get("attributeV1") or "")
    if attr not in ATTRS:
        return {}
    return {"attributeName": attr, "num": _num(row.get("attributeV2")),
            "name": ATTR_LABELS[attr]}


def item_name(node):
    """物品显示名：回包自带优先，其次查配置表（秘技宝石只在 SecretSkill 里）。"""
    name = str((node or {}).get("name") or "").strip()
    if name:
        return name
    item_id = str((node or {}).get("id") or "").strip()
    if not item_id:
        return ""
    name = str(config_vo(item_id).get("name") or "").strip()
    if name:
        return name
    return str((_rows("SecretSkill").get(item_id) or {}).get("name") or "").strip()


class Panel:
    """累加器：base 是回包原值，groups 按来源分组记增量。"""

    def __init__(self):
        self.base = {attr: _num(0) for attr in ATTRS}
        self.groups = {}
        self.unknown = []

    def set_base(self, attr, value):
        self.base[attr] = _num(value)

    def add(self, attr, value, group):
        value = _num(value)
        if not value or attr not in ATTRS:
            return
        bucket = self.groups.setdefault(group, {a: 0.0 for a in ATTRS})
        bucket[attr] += value

    def raw(self, attr):
        return self.base[attr] + sum(b.get(attr, 0.0) for b in self.groups.values())

    def panel(self, attr):
        """UserVO.as:529-590 的 all* 取值：只有血/蓝/攻/防过一层 round。"""
        value = self.raw(attr)
        if attr in ("hpMax", "mpMax", "atk", "phyDef"):
            return _as_round(value)
        return value

    def note(self, text):
        if text not in self.unknown:
            self.unknown.append(text)


class ItemView:
    """回包里的一个物品节点，按 ItemVo 的语义算 all*。"""

    def __init__(self, node, server_time=0, group=""):
        node = node if isinstance(node, dict) else {}
        self.node = node
        self.group = group
        self.issues = []
        self.id = str(node.get("id") or "").strip()
        self.part = str(node.get("part") or "").strip()
        self.type = str(node.get("type") or "").strip()
        self.level = int(_num(node.get("level")))
        self.inject_level = int(_num(node.get("injectLevel")))
        self.bao_zhu_lv = int(_num(node.get("baoZhuLv")))
        self.expired_time = node.get("expiredTime", -1)
        self.name = item_name(node)
        # ItemVo.updateStartTime()：startTime 取的是当时的服务器时间
        self.start_time = _num(node.get("startTime"), server_time)
        self.server_time = _num(server_time)
        self.extract = node.get("extract") if isinstance(node.get("extract"), dict) else {}
        self.recast = node.get("recast") if isinstance(node.get("recast"), dict) else {}
        self.inlay_soul = node.get("inlaySoul") if isinstance(node.get("inlaySoul"), dict) else {}
        elf = node.get("petElfAtt")
        self.pet_elf_att = elf if isinstance(elf, dict) else {}
        self.inlay = self._build_inlay(node.get("inlay"), server_time)

    @staticmethod
    def _build_inlay(inlay, server_time):
        """ItemVo.as:245-278：整数是宝石 id，对象直接当节点。"""
        out = []
        if not isinstance(inlay, dict):
            return out
        for pos, value in inlay.items():
            gem_id = int(_num(value, -1))
            if gem_id > 0:
                info = gem_attr(gem_id)
                node = {"id": str(gem_id), "pos": pos}
                if info:
                    node[info["attributeName"]] = int(info["num"])
                else:
                    node["_missingGem"] = True
                out.append(ItemView(node, server_time, "宝石"))
            elif isinstance(value, dict):
                node = dict(value)
                node["pos"] = pos
                out.append(ItemView(node, server_time, "宝石"))
        return out

    @property
    def has_time(self):
        """ItemVo.as:384-387：-1 永久，否则看有没有过期。"""
        expired = _num(self.expired_time, -1)
        return expired == -1 or self.start_time < expired

    def _add_vo(self):
        """ItemVo.as:280-291 的 addVo；petElf 走 PetElfAtt[baseId]。"""
        cfg = config_vo(self.id)
        if self.part == "petElf":
            return _rows("PetElfAtt").get(str(cfg.get("baseId") or "")) or {}
        return cfg

    def _level_add(self, attr):
        """ItemVo.as:314-337 getLevelAdd()：护身符不计等级成长。"""
        if self.part == "amulet":
            return 0.0
        add_vo = self._add_vo()
        key = attr + "Add"
        if key not in add_vo:
            return 0.0
        if self.part == "petElf" and _num(self.node.get(attr)) <= 0:
            return 0.0
        level = self.level
        if self.type == "fashion":
            level = level % 6
        return _get_number(level * _num(add_vo[key]) + 0.0001)

    def _bao_zhu(self, value):
        """ItemVo.as:349-358 getBaozhu()：只有三件时装有宝珠乘区。"""
        if value <= 0 or self.part not in FASHION_BAOZHU_PARTS:
            return 0.0
        row = _rows("FashionExtract").get("1") or {}
        parts = str(row.get("basicAtt") or "").split(";")
        if not (0 <= self.bao_zhu_lv < len(parts)):
            self.issues.append("%s 宝珠 %d 级读不到乘区" % (self.name, self.bao_zhu_lv))
            return 0.0
        return _as_round(value * _num(parts[self.bao_zhu_lv]))

    def all(self, attr):
        """ItemVo.as:389-397 getBasicAndLevelAdd()。"""
        total = _get_number(self.node.get(attr)) + self._level_add(attr)
        if self.part in FASHION_BAOZHU_PARTS:
            total += self._bao_zhu(total)
        return total


def _inject_number(host, gem_info, panel):
    """AttributeValue.as:421-426 getEquInjectNumber()：注入按宝石那条属性再乘一档。"""
    row = _rows("EquInject").get("%s_%d" % (host.id, host.inject_level))
    if not row:
        panel.note("%s 的注入 %d 级在 EquInject 里查不到" % (host.name, host.inject_level))
        return 0.0
    attr = gem_info["attributeName"]
    if attr not in row:
        # 客户端这里取到 undefined，乘法变 NaN，Math.round(NaN) = 0，即真的不加
        return 0.0
    return _as_round(_num(row[attr]) * gem_info["num"])


def _extract_number(host, gem_info, panel):
    """AttributeValue.as:428-440 getEquExtractNumber()：萃取槽位 + 等级查 EquExtract。"""
    cfg = config_vo(host.id)
    extract_id = str(cfg.get("equExtractId") or "")
    level = int(_num(host.extract.get("level")))
    if not extract_id or extract_id == "0" or level <= 0:
        return 0.0
    row = _rows("EquExtract").get(extract_id)
    attr = gem_info["attributeName"]
    if not row or attr not in row:
        panel.note("%s 的萃取 %d 级读不到（EquExtract %s/%s）" % (host.name, level, extract_id, attr))
        return 0.0
    # EquExtractVo 把这些字段声明成 Array，VoBasic.buildField 按分号切串（VoBasic.as:94-119）
    tiers = str(row[attr]).split(";")
    if not (0 <= level < len(tiers)):
        panel.note("%s 的萃取 %d 级超出 EquExtract 的 %d 档" % (host.name, level, len(tiers)))
        return 0.0
    return _as_round(_num(tiers[level]) * gem_info["num"])


def _apply_item(panel, item, group):
    """UserVO.as:293-389 updateItemHandler()：进档时 param2 恒为 +1。"""
    if item.type == "fashion" and not item.has_time:
        return
    label = "·".join(x for x in (group, item.name) if x) or "未知物品"
    for attr in ATTRS:
        panel.add(attr, item.all(attr), label)
    for gem in item.inlay:
        _apply_item(panel, gem, label)
        info = gem_attr(gem.id)
        if not info:
            if gem.node.get("_missingGem"):
                panel.note("%s 上的宝石 %s 在 Prop 里不是属性宝石" % (label, gem.id))
            continue
        if item.inject_level > 0:
            panel.add(info["attributeName"], _inject_number(item, info, panel),
                      "%s·注入" % label)
        if int(_num(item.extract.get("level"))) > 0:
            panel.add(info["attributeName"], _extract_number(item, info, panel),
                      "%s·萃取" % label)
    if item.recast:
        # UserVO.as:360-375 用孔位号建 ItemVo，取不到属性键，等于不重复计入面板
        node = {k: v.get("add") for k, v in item.recast.items() if isinstance(v, dict)}
        _apply_item(panel, ItemView(node, item.server_time), "%s·重铸" % label)
    special = item.pet_elf_att.get("special")
    if isinstance(special, dict) and special:
        _apply_item(panel, ItemView(special, item.server_time), "%s·宠物精灵" % label)
    if item.inlay_soul.get("entityId"):
        _apply_item(panel, ItemView(item.inlay_soul, item.server_time), "%s·器灵" % label)


def _apply_formation(panel, formation, server_time):
    """FormationsManager.as:45-68：所有阵眼旗子的数字字段并进一件无配置物品。"""
    if not isinstance(formation, dict):
        return
    node = {}
    for slot in formation.values():
        if not isinstance(slot, dict):
            continue
        for key, value in slot.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if key in ATTRS:
                node[key] = _num(node.get(key)) + _num(value)
    _apply_item(panel, ItemView(node, server_time), "阵法")


def _apply_halo(panel, halo, server_time):
    """HaloManager.as:123-143 getHaloAllAttribute()：光环背包各层的数字字段并进一件。"""
    bag = (halo or {}).get("bag") if isinstance(halo, dict) else None
    if not isinstance(bag, dict):
        return
    node = {}
    for entry in bag.values():
        if not isinstance(entry, dict):
            continue
        for key, value in entry.items():
            if key == "train" or key not in ATTRS:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            node[key] = _num(node.get(key)) + _num(value)
    _apply_item(panel, ItemView(node, server_time), "光环")


def _apply_secret_skill(panel, secret_skill, server_time):
    """UserVO.as:1778-1797：只带 equip==1 的秘技宝石进面板。"""
    if not isinstance(secret_skill, dict):
        return
    for node in secret_skill.values():
        if not isinstance(node, dict):
            continue
        for gem in node.values():
            if isinstance(gem, dict) and _num(gem.get("equip")) == 1:
                _apply_item(panel, ItemView(gem, server_time), "秘技")


def _fashion_suit_node(fashions, bao_zhu_lv):
    """FashionSuitProperty.as:54-135 + 238-251：两件以上同套时装才出的套装属性。"""
    if len(fashions) < 2:
        return None
    suit_ids = []
    for item in fashions:
        cfg = config_vo(item.id)
        suit_ids.append(str(cfg.get("fashionSuitId") or ""))
    row = _rows("FashionExtract").get("1") or {}
    tiers = str(row.get("suitAtt") or "").split(";")
    if not (0 <= bao_zhu_lv < len(tiers)):
        return None
    multiplier = _num(tiers[bao_zhu_lv])
    for index, item in enumerate(fashions):
        suit_id = suit_ids[index]
        if not suit_id or suit_id == "0":
            continue
        count = suit_ids.count(suit_id)
        if count < 2:
            continue
        suit_row = _rows("FashionSuit").get(suit_id)
        if not suit_row:
            return None
        need = str(suit_row.get("fashionNum") or "").split(";")
        names = str(suit_row.get("attr") or "").split(";")
        values = str(suit_row.get("value") or "").split(";")
        if not names or not values:
            return None
        picked = [0] if (need and count == int(_num(need[0]))) else [0, 1]
        node = {}
        for tier in picked:
            if tier >= len(names) or tier >= len(values):
                continue
            for name, raw in zip(names[tier].split(","), values[tier].split(",")):
                if name not in ATTRS:
                    continue
                base = _num(raw)
                node[name] = base + _as_round(base * multiplier)
        return node
    return None


def summarize(info, role_key="p1"):
    """把 entry 回包里的一个角色还原成客户端面板值。"""
    role = (info or {}).get(role_key) or {}
    server_time = _num((info or {}).get("serverTime"))
    panel = Panel()
    for attr in ATTRS:
        panel.set_base(attr, role.get(attr))
    equipments = role.get("equipments")
    worn = {}
    if isinstance(equipments, dict):
        for part_key, node in equipments.items():
            if not isinstance(node, dict) or not node.get("id"):
                continue
            item = ItemView(node, server_time)
            part = item.part or part_key
            if part in SKIP_PARTS:
                continue
            _apply_item(panel, item, _part_label(part))
            worn[part] = item
    # UserVO.as:459-475 updateProperty()：等级成长 + 角色基础抗性
    level = int(_num(role.get("level")))
    cfg = _rows("Role").get(str(int(_num(role.get("charId"))))) or {}
    if not cfg:
        panel.note("charId %s 在 Role 表里查不到，等级成长和基础抗性算不出"
                   % role.get("charId"))
    else:
        for attr in ("hpMax", "mpMax", "atk", "phyDef"):
            panel.add(attr, (level - 1) * _num(cfg.get(attr + "Add")), "等级成长")
        for attr in RESIST_ATTRS:
            panel.add(attr, _num(cfg.get(attr)), "抗性基础")
    formation = role.get("formation") or (info or {}).get("formation")
    _apply_formation(panel, formation, server_time)
    halo = role.get("halo")
    if not isinstance(halo, dict) or not halo.get("bag"):
        halo = (info or {}).get("halo")
    _apply_halo(panel, halo, server_time)
    _apply_secret_skill(panel, role.get("secretSkill"), server_time)
    suit = _fashion_suit_node([worn[p] for p in FASHION_BAOZHU_PARTS if p in worn],
                              int(_num((role.get("baoZhu") or {}).get("lv"))))
    if suit:
        _apply_item(panel, ItemView(suit, server_time), "时装套装")
    return {
        "roleKey": role_key,
        "name": str(role.get("name") or ""),
        "charId": int(_num(role.get("charId"))),
        "level": level,
        "base": dict(panel.base),
        "groups": panel.groups,
        "unknown": panel.unknown,
        "attrs": {attr: panel.panel(attr) for attr in ATTRS},
        "raw": {attr: panel.raw(attr) for attr in ATTRS},
    }


def panel_attrs(info, role_key="p1"):
    """给伤害模拟用的最终面板值：与客户端 UserVO.all* 同口径。"""
    return summarize(info, role_key)["attrs"]


PART_LABELS = {
    "weapon": "武器", "helmet": "头盔", "armor": "防具", "amulet": "护身符",
    "ornament": "首饰", "title": "称号", "wing": "翅膀", "suit": "套装",
    "fashionWeapon": "时装武器", "fashionArmor": "时装防具",
    "fashionHelmet": "时装头盔", "petElf": "宠物精灵", "weaponSpirit": "器魂",
    "armet": "宠物头", "armour": "宠物甲", "glove": "宠物爪", "caliga": "宠物靴",
}


def _part_label(part):
    return PART_LABELS.get(str(part), str(part) or "其他")


def _text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _main():
    """离线核对用：python grow/panel_attrs.py 回包.json [p1|p2]，和游戏内面板逐条对。"""
    import json
    if len(sys.argv) < 2:
        print("用法：python grow/panel_attrs.py 回包.json [p1|p2]")
        return
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        info = json.load(fh)
    result = summarize(info, sys.argv[2] if len(sys.argv) > 2 else "p1")
    print("%s（%s）%d 级" % (result["name"] or "未命名",
                             result["charId"], result["level"]))
    print("面板值：")
    for attr in ATTRS:
        print("  %s\t回包 %s + 汇总 %s = %s" % (
            ATTR_LABELS[attr], _text(result["base"][attr]),
            _text(round(result["raw"][attr] - result["base"][attr], 2)),
            _text(result["attrs"][attr])))
    detail = {g: {a: v for a, v in b.items() if v}
              for g, b in result["groups"].items()}
    print("来源明细：")
    for group, values in sorted(detail.items(), key=lambda kv: -abs(kv[1].get("atk", 0))):
        if not values:
            continue
        print("  %s：%s" % (group, "、".join(
            "%s %s" % (ATTR_LABELS[a], _text(round(v, 2))) for a, v in values.items())))
    if result["unknown"]:
        print("读不到：")
        for note in result["unknown"]:
            print("  " + note)
    growth = result["groups"].get("等级成长") or {}
    if growth:
        print("核对：等级成长是客户端在回包之上另加的（UserVO.as:459-475）。"
              "游戏内面板若显示 %s，说明回包不含成长，本汇总口径正确；"
              "若显示 %s，说明服务器已经把成长算进回包，要去掉这一项。" % (
                  _text(result["attrs"]["atk"]),
                  _text(_as_round(result["raw"]["atk"] - growth.get("atk", 0.0)))))


if __name__ == "__main__":
    _main()
