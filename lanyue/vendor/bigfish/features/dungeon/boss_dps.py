# -*- coding: utf-8 -*-
r"""世界 Boss 秒伤模拟：按角色面板 + 技能等级算单击伤害，再按 CD 排一条时间轴。

一、单击伤害（全部照抄客户端战斗公式，不做简化）
  物理伤害  BattleModelManager.as:750-849 calPhysicalDamage
      单击 = max(我方 allatk − Boss allphyDef, 1) × (0.95+0.1×随机) × 系数 + 固伤
      · 防御是纯减法，固伤不吃防御；随机项取中值 1.0 算期望
      · 系数/固伤在客户端是 skillDefault + skillAdd×(等级−1) 与 skillCountAdd[等级−1]，
        本地 Skill 快照只有 1 条技能，读不到这两项，所以直接用玩家技能表里
        每级的「单段系数」「单段固伤」（config_tables/skill_tables.json）
  五行减伤  BattleModelManager.as:649-672
      抗性 r>0 时乘 (1 − r/(r+100))，r<0 时乘 (1 − r/100)；
      技能表没给技能元素，默认按不减免算（Notes 里会提示可以手工补）；
      15 个世界 Boss 的 Monster 表抗性全是 0，世界 Boss 场景默认不减免
  暴击率    BattleModelManager.as:144-167 calBaoJiRate
      暴击率 = 我方 allcritical / EXP[Boss等级].criticalMax
               − Boss all toughness / EXP[我方等级].toughnessMax，再夹到 [0,1]
      注意分母的归属：暴击用 Boss 等级的上限，韧性用我方等级的上限。
  命中      BattleModelManager.as:106-142 calHitRate
      差值 = 我方 allhit / EXP[Boss等级].hitAttribute − Boss alldodge / EXP[我方等级].dodgeAttribute
      命中率 = 1 + 差值/(|差值|+1)，夹到 [0,1]；未命中按 0 伤害计入期望
  暴击伤害  BattleModelManager.as:722-748 calBaoJiDamage
      倍率 = 1 + 我方 alllucky / EXP[Boss等级].luckyMax − Boss allguardian / EXP[我方等级].guardianMax，
      夹到 [0,2]；最终伤害 = int(单击 × (1+倍率))
  单击上限  prefabs/controls/DamageControl.as:1557-1564
      只有 charId 2023 / 2093，且目标是公会/世界 Boss（isUnionBoss || isWorldBoss）时封顶：
      min(单击, max(allatk×倍率, EXP[等级].atkMax×50))；
      CommonConfig.lvDamageMaxRotio 客户端里没赋值，所以按代码的 || 100 取 100。
      其他 charId 没有这一层封顶，本模块也不加。

二、时间轴（技能与普攻）
  技能一好就放，放完进 CD；CD 期间按普攻段数补伤害。
  不指定循环时，默认把该角色所有已学的伤害技能都排进去，顺序是技能表页里的出现顺序
  （同一时刻多个技能都转好时，排在前面的先放）；界面和命令行都能传自己的循环顺序。
  施放占用时长与普攻每段间隔是默认值（0.6 秒 / 0.35 秒），界面和命令行都能改，
  等有真实一场日志再反推校准；CD 先用技能表里的值，另给一个「世界 Boss CD 倍率」，
  因为世界 Boss 场内走另一套 CD（UserVO.as:624-643 updateSkillcd → SkillConfigVO.as:572-600
  getworldBossCDPer），读的是 worldBossCD[等级]；这份数组建 VO 时直接抄普通 cd
  （UserVO.as:1060-1062），服务器没另发就是 0 → 不缩短，
  但每技能每级的具体值本地读不到，先按 1.0 算并在 Notes 里标出来。

三、无双与被动（末表公式 + Buff.json 客户端口径）
  攒气 → 施放 → 15 秒无双状态，循环：
  · 攒气：无双槽 xpMax=10000（UserVOBase.as:686 updateXP），开场是 0；每击给的无双值
    addXP 在二进制技能配置里，本地读不到，默认按连续攻击 15 秒攒满估（--charge 可改）；
    无双状态期间不攒气（UserVOBase.as:680 updateXP 提前返回）。
  · 施放：满气就放（ManEntity.as:6206-6275 toWushuan：xp>=xpMax → isUsingWuShuan）。
    槽位先取存档 skillXp（GoToBattleCmd.as:1138），读不到再按「打伤害的优先」挑
    已学的 210>110>010，加属性的 010 只当兜底（用户口径）；命令行可 --wushuang-slot。
    爆发型按末表部件公式逐段算（skill_tables.json 的 roles[角色].wushuang.slots，
    部件公式 a+b×等级，单段系数/固伤逐段加，回血与总系数不参与）；
    变身型（魔猿出击）之后 15 秒普攻按「无双普攻系数 3.7 + 60% 增伤」；
    扑天战鹰按 15 秒每秒 2 段 + 4% 易伤（末表「全程 30 段」口径）；
    泰山压顶另吃「目标每损 1% 血 +2.6% 无双伤害，上限 130%」（末表 PVE 行）。
  · 无双状态 15 秒：伤害 ×1.3 + 面板加成，都是 Buff.json 里的 buff：
    23000101「无双-伤害」type 23 → atkDmgRate+30，GetAtkDmgRate 负差分支 = 1+R/100
    （BattleModelManagerBase.as:2031-2043），对 Boss（dmgRate=0）就是 ×1.3；
    猴/瑶瑶 8000201/8099301 暴击、二郎 8001401 命中、白龙 8086501 幸运，type 8 按
    「0.2×属性+72」直加（ManEntity.as:2799-2845，getter 自引用解出 ≈ 1.25×属性+90）。
    状态从施放瞬间生效，无双技能自己的伤害也吃 ×1.3（buff 挂在技能释放上，伤害段在其后）。
  · 被动：存档 passiveSkill（GoToBattleCmd.as:1137）优先，其次职业系默认：
    1 狂血 2 皈依 3 连击 4 风灵 5 怒血 6 毒斩 7 剑魂 8 云伞；命令行可 --passive-slot。
    狂血/怒血按累计损血百分比算（--lost-hp，默认 50），连击按每 1.5 秒 ×0.65 衰减动态算，
    风灵按 10 点能量循环，重击普攻末段必暴，背刺只加双龙绞，毒斩按 12 层真伤、
    剑魂每 5 秒 4.43×攻击另挂 12% 易伤；每条公式的客户端出处写进被动 note。

四、上报口径
  scene.worldBossHandler.attack 的 hurt 是「距上次上报这段时间里的累计伤害」，
  客户端每 2 秒发一次（WorldBossSendDamageCmd，dungeon/world_boss.py:27 ATTACK_INTERVAL）；
  单场 120 秒，发奖门槛是造成伤害达到 Boss 血量的 5%（WorldBossHelper.damage = 0.05）。

五、当前没算进去的乘区（都会让真实伤害比这里高或低，边界收在这里）
  秘技加成 getCheatValue（atk/lucky/phyDef 等，BattleModelManager.as:760、826）、
  buff 与光环 getBuffProperty、skillDefaultRatio、技能元素对应的五行减免
  （世界 Boss 抗性全 0，仅手工 --resist 补其他场景）、回魔与嗑药（蓝耗只报数不卡循环）、
  狂血/怒血当前血量随时间变化的细节（用静态 --lost-hp 估）、暗袭被动（秒杀与 15% 双倍，
  已排除并注明）、圣光球蓄满 +100%（皈依只按光系 20% 算）、暴风雪按 Boss 体型浮动段数、
  无双攒气真实速率（addXP 在二进制配置里读不到，--charge 估）。
  这些要等一场真实日志的 hit÷时长 对上以后，再决定哪一项值得补进公式。
"""
import json
import math
import os
import re
import sys

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from game_config import table  # noqa: E402
from runtime_paths import static_table  # noqa: E402
import panel_attrs as pa  # noqa: E402

WORLD_BOSS_SECONDS = 120
ATTACK_INTERVAL = 2.0
REWARD_RATIO = 0.05
DEFAULT_CAST_SECONDS = 0.6
DEFAULT_NORMAL_SECONDS = 0.35
DEFAULT_CD_RATIO = 1.0
# prefabs/controls/DamageControl.as:1557：只有这两个 charId 打工会/世界 Boss 有单击封顶
CAPPED_CHAR_IDS = (2023, 2093)
_SKILLS = None

# ---------- 无双与被动（三、）的常数，出处见模块 docstring ----------
XP_MAX = 10000.0
WUSH_STATE_SECONDS = 15.0
DEFAULT_CHARGE_SECONDS = 15.0
DEFAULT_LOST_HP_PCT = 50.0
WUSH_STATE_RATE = 30.0
# 基础无双面板加成：职业系 → (属性, 比例, 直加)。Buff.json type 8：0.2×属性+72 直加
STATE_PANEL_BONUS = {1: ("critical", 0.2, 72.0), 8: ("critical", 0.2, 72.0),
                     4: ("hit", 0.2, 72.0), 7: ("lucky", 0.2, 72.0)}
TRANSFORM_COEF_DEFAULT = 3.7
TRANSFORM_RATE_DEFAULT = 60.0
HAWK_SECONDS = 15.0
HAWK_HITS_PER_SECOND = 2.0
HAWK_DEBUFF = 0.04
WUSH_HITS_FALLBACK = {"1202110": 15, "1204210": 30}
SWORD_COEF = 4.43
SWORD_CHARGE_SECONDS = 5.0
SWORD_DEBUFF = 0.12
SWORD_DEBUFF_SECONDS = 5.0
POISON_STACK_MAX = 12
POISON_BASE = 0.036
POISON_PER_LEVEL = 0.0005
COMBO_DECAY_SECONDS = 1.5
COMBO_DECAY_RATIO = 0.65
FENGLING_POWER_MAX = 10.0
FENGLING_BUFF_SECONDS = 10.0
FENGLING_RATE = 25.0
PASSIVE_FALLBACK = {1: "1301110", 2: "1302210", 3: "1303110", 4: "1304110",
                    5: "1305210", 6: "1306110", 7: "1307110", 8: "1308110"}
SLOT_NOTES = {
    "1205210": "客户端 Buff.json 62000501：天崩地裂释放消耗当前 50% 生命，另有 3 秒 50% 减伤"
               "与 15 秒回血；这里没模拟扣血（损血会喂怒血被动，只按 --lost-hp 估）",
}
STATE_BONUS_TEXT = {1: "、暴击×1.2+72", 4: "、命中×1.2+72",
                    7: "、幸运×1.2+72", 8: "、暴击×1.2+72"}


def _num(value, default=0.0):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _clamp(value, low, high):
    return max(low, min(high, value))


def skill_tables():
    """玩家整理的角色技能表（tools/export_skill_tables.py 生成）。"""
    global _SKILLS
    if _SKILLS is None:
        with open(static_table("skill_tables.json"), "r", encoding="utf-8") as fh:
            _SKILLS = json.load(fh)
    return _SKILLS


def exp_row(level):
    rows = pa._rows("EXP")
    return rows.get(str(int(_clamp(_num(level), 1, 220)))) or {}


def role_family(char_id):
    """charId 末位是职业系：1悟空 2唐僧 3小龙女 4二郎神 5八戒 6沙僧 7小白龙 8瑶瑶。"""
    return int(_num(char_id)) % 10


def role_skills(info, role_key="p1"):
    """把技能表里的伤害块和存档里的技能等级对上，出可选的输出技能。

    同一个技能 id 在表里可能带多个「形态块」——沙悟净的凝速箭有平射/上射/蓄力四块，
    木魔舞有普通和异秘籍两块。它们共用一个 CD 和一个蓝耗，一场里不可能同时各放一次，
    所以这里按 id 归并成一个候选，默认取总系数最低的形态：算出来的秒伤是下限，
    其余形态的差距放进 forms，由 simulate 写进 Notes。
    无双块（血魔咆哮/魔影法相）经 _variant_skid 落到 120X060/120X600，
    存档技能等级里没有这种键，不会混进循环。
    """
    role = (info or {}).get(role_key) or {}
    family = role_family(role.get("charId"))
    levels = role.get("skill") or {}
    grouped = {}
    for entry in (skill_tables().get("roles", {}).get(_role_label(family)) or {}).get("skills", []):
        for block in entry.get("blocks") or []:
            if block.get("kind") != "damage":
                continue
            skid = _variant_skid(str(entry.get("skid") or ""), block)
            level = int(_num(levels.get(skid)))
            if level <= 0:
                continue
            row = _level_row(block.get("rows"), level)
            if not row:
                continue
            hits = int(_num(block.get("hits"), 1)) or 1
            coef = _num(row.get("单段系数"), _num(row.get("总系数")) / hits)
            flat = _num(row.get("单段固伤"), _num(row.get("总固伤")) / hits)
            form = {"name": block.get("label") or entry.get("name"),
                    "hits": hits, "coef": coef, "flat": flat,
                    "cd": _num(row.get("CD")), "cost": _num(row.get("蓝耗")),
                    "total_coef": coef * hits, "total_flat": flat * hits}
            skill = grouped.get(skid)
            if skill is None:
                grouped[skid] = {"skid": skid, "level": level,
                                 "names": [str(entry.get("name") or "")] + [form["name"]],
                                 "wushuang": block.get("phase") == "wushuang",
                                 "forms": [form]}
            else:
                skill["forms"].append(form)
    out = []
    for skill in grouped.values():
        forms = skill["forms"]
        base = min(forms, key=lambda f: (f["total_coef"], f["total_flat"]))
        skill["skill_name"] = _base_name(skill.pop("names"))
        for key in ("name", "hits", "coef", "flat", "cd", "cost"):
            skill[key] = base[key]
        out.append(skill)
    return out


def normal_sequence(info, role_key="p1"):
    """普攻每段的系数；技能表按「普攻1…普攻5/跑攻/跳攻/重击」给。"""
    role = (info or {}).get(role_key) or {}
    family = role_family(role.get("charId"))
    coefs = (skill_tables().get("roles", {}).get(_role_label(family)) or {}) \
        .get("normal_attack", {}).get("coefs") or {}
    steps = [coefs.get("普攻%d" % i) for i in range(1, 6)]
    steps = [s for s in steps if s]
    if steps:
        return steps
    return [coefs.get("普攻") or 1.0] if coefs else [1.0]


def boss_profile(boss_id):
    """Boss 面板：等级/防御/闪避/韧性/守护来自 Monster 表，血量和门槛来自 boss_catalog。"""
    monster = pa._rows("Monster").get(str(boss_id)) or {}
    catalog = _catalog_row(boss_id) or {}
    if not monster:
        return {"bossId": str(boss_id), "known": False,
                "notes": ["Monster 表里查不到 Boss %s，防御/韧性等按 0 算，结果只当上限看" % boss_id]}
    return {
        "bossId": str(boss_id),
        "known": True,
        "name": str(monster.get("name") or catalog.get("name") or boss_id),
        "level": int(_num(monster.get("level"))),
        "hpMax": _num(catalog.get("hpMax"), _num(monster.get("hpMax"))),
        "phyDef": _num(monster.get("phyDef")),
        "dodge": _num(monster.get("dodge")),
        "hit": _num(monster.get("hit")),
        "toughness": _num(monster.get("toughness")),
        "guardian": _num(monster.get("guardian")),
        "lucky": _num(monster.get("lucky")),
        "highPower": _num(catalog.get("highPower")),
    }


def _catalog_row(boss_id):
    try:
        with open(static_table("boss_catalog.json"), "r", encoding="utf-8-sig") as fh:
            rows = (json.load(fh) or {}).get("world") or []
    except (OSError, ValueError):
        return None
    return next((row for row in rows if int(_num(row.get("id"))) == int(_num(boss_id))), None)


_ROLE_LABELS = {1: "孙悟空", 2: "唐三藏", 3: "小龙女", 4: "二郎神",
               5: "猪八戒", 6: "沙悟净", 7: "小白龙", 8: "瑶瑶"}


def _role_label(family):
    return _ROLE_LABELS.get(int(family), "")


def _base_name(labels):
    """形态块的名字是「凝速箭（上射（蓄力））」这种，取公共前缀当技能本名。"""
    names = [str(x or "") for x in labels if x]
    if not names:
        return ""
    prefix = os.path.commonprefix(names).split("（")[0].strip()
    return prefix or names[0]


def _variant_skid(skid, block):
    """无双块对应 120X0Y0：把主动技能 id 的开头 11 换成 12。"""
    if block.get("phase") == "wushuang" and skid.startswith("11"):
        return "12" + skid[2:]
    return skid


def _level_row(rows, level):
    for row in rows or []:
        if int(_num(row.get("技能等级"))) == int(level):
            return row
    return None


def hit_chance(panel, boss):
    """BattleModelManager.as:106-142：命中率。"""
    boss_exp = exp_row(boss.get("level"))
    my_exp = exp_row(panel.get("level"))
    denom_hit = _num(boss_exp.get("hitAttribute"))
    denom_dodge = _num(my_exp.get("dodgeAttribute"))
    if denom_hit <= 0 or denom_dodge <= 0:
        return None
    diff = _num(panel["attrs"]["hit"]) / denom_hit - _num(boss.get("dodge")) / denom_dodge
    return _clamp(1 + diff / (abs(diff) + 1), 0, 1)


def crit_chance(panel, boss):
    """BattleModelManager.as:144-167：暴击率。"""
    boss_exp = exp_row(boss.get("level"))
    my_exp = exp_row(panel.get("level"))
    denom = _num(boss_exp.get("criticalMax"))
    tough = _num(my_exp.get("toughnessMax"))
    if denom <= 0 or tough <= 0:
        return None
    return _clamp(_num(panel["attrs"]["critical"]) / denom
                  - _num(boss.get("toughness")) / tough, 0, 1)


def crit_ratio(panel, boss):
    """BattleModelManager.as:722-748：暴击额外倍率（0 表示没有这项加成）。"""
    boss_exp = exp_row(boss.get("level"))
    my_exp = exp_row(panel.get("level"))
    lucky_max = _num(boss_exp.get("luckyMax"))
    guard_max = _num(my_exp.get("guardianMax"))
    if lucky_max <= 0 or guard_max <= 0:
        return None
    return _clamp(1 + _num(panel["attrs"]["lucky"]) / lucky_max
                  - _num(boss.get("guardian")) / guard_max, 0, 2)


def single_hit(panel, boss, coef, flat, resist=0.0, extra_crit=0.0, force_crit=False):
    """一次命中的期望伤害：先算单击，再按暴击率合成期望。

    extra_crit/force_crit 给被动用（狂血加暴击率、重击末段必暴，BattleModelManager.as:538-573）。
    """
    attrs = panel["attrs"]
    damage = max(_num(attrs["atk"]) - _num(boss.get("phyDef")), 1) * coef + _num(flat)
    if resist:
        ratio = resist / (resist + 100) if resist > 0 else resist / 100
        damage *= 1 - ratio
    damage = float(int(damage))
    cap = None
    if panel.get("charId") in CAPPED_CHAR_IDS:
        my_exp = exp_row(panel.get("level"))
        cap = max(_num(attrs["atk"]) * 100, _num(my_exp.get("atkMax")) * 50)
        if damage >= cap:
            damage = cap
    rate = crit_chance(panel, boss)
    ratio = crit_ratio(panel, boss)
    if rate is None or ratio is None:
        expected = damage
    else:
        rate = 1.0 if force_crit else _clamp(rate + extra_crit, 0.0, 1.0)
        expected = (1 - rate) * damage + rate * float(int(damage * (1 + ratio)))
    return {"damage": damage, "critRate": rate, "critRatio": ratio,
            "expected": expected, "cap": cap}


# ---------- 无双与被动：槽位/被动选择与一次施放的伤害 ----------

def wushuang_table(info, role_key="p1"):
    """末表解析出来的无双与被动数据（skill_tables.json 的 roles[角色].wushuang）。"""
    role = (info or {}).get(role_key) or {}
    family = role_family(role.get("charId"))
    return (skill_tables().get("roles", {}).get(_role_label(family)) or {}) \
        .get("wushuang") or {}


def _learned_slots(info, role_key, prefix):
    role = (info or {}).get(role_key) or {}
    levels = role.get("skill") or {}
    return sorted((str(k) for k in levels
                   if str(k).startswith(prefix) and int(_num(levels.get(k))) > 0),
                  key=lambda x: int(x), reverse=True)


def wushuang_choice(info, role_key="p1", prefer=None):
    """挑本场用的无双槽：存档 skillXp 优先，再指定 id，再已学的 210>110>010 里
    「打伤害的」（burst/transform）优先，加属性的 010 只当兜底（用户口径）。"""
    learned = _learned_slots(info, role_key, "12")
    if not learned:
        return None
    slots = wushuang_table(info, role_key).get("slots") or {}
    role = (info or {}).get(role_key) or {}
    saved = str(role.get("skillXp") or "").strip()
    order = []
    if saved and saved in learned:
        order.append(saved)
    if prefer and str(prefer) in learned:
        order.append(str(prefer))
    order += [s for s in learned
              if (slots.get(s) or {}).get("kind") in ("burst", "transform")]
    order += [s for s in learned]
    for skid in order:
        return skid
    return None


def passive_choice(info, role_key="p1", prefer=None):
    """挑本场用的被动：存档 passiveSkill 优先，再指定 id，再职业系默认，最后最高阶已学。"""
    learned = _learned_slots(info, role_key, "13")
    if not learned:
        return None
    role = (info or {}).get(role_key) or {}
    saved = str(role.get("passiveSkill") or "").strip()
    order = []
    if saved and saved in learned:
        order.append(saved)
    if prefer and str(prefer) in learned:
        order.append(str(prefer))
    default = PASSIVE_FALLBACK.get(role_family(role.get("charId")))
    if default and default in learned:
        order.append(default)
    order += [s for s in learned]
    for skid in order:
        return skid
    return None


def _state_panel(panel, family):
    """无双状态期间的面板：type 8 buff 按 0.2×属性+72 直加。

    buff 属性是 add = ratio×(base+add)+flat 的自引用（ManEntity.as:2799-2845 加一次），
    解出 add = (ratio×base+flat)/(1−ratio)。
    """
    bonus = STATE_PANEL_BONUS.get(family)
    if not bonus:
        return panel
    attr, ratio, flat = bonus
    attrs = dict(panel["attrs"])
    base = _num(attrs.get(attr))
    attrs[attr] = base + (ratio * base + flat) / (1.0 - ratio)
    out = dict(panel)
    out["attrs"] = attrs
    return out


def _transform_params(slot):
    """魔猿出击：无双普攻/跑攻系数与增伤百分比，从末表 notes 里抓，抓不到用默认。"""
    text = " ".join(str(x) for x in (slot.get("notes") or []))
    coef = TRANSFORM_COEF_DEFAULT
    match = re.search(r"系数\s*([\d.]+)", text)
    if match:
        coef = _num(match.group(1), TRANSFORM_COEF_DEFAULT)
    rate = TRANSFORM_RATE_DEFAULT
    match = re.search(r"([\d.]+)\s*%\s*增伤", text)
    if match:
        rate = _num(match.group(1), TRANSFORM_RATE_DEFAULT)
    return coef, rate


def _part_coef(part, level):
    return _num(part.get("a")) + _num(part.get("b")) * _num(level)


def wushuang_cast(slot, skid, panel, boss, level, resist=0.0, lost_hp_pct=DEFAULT_LOST_HP_PCT):
    """无双槽一次施放的伤害结构（命中/暴击已折进每段期望，乘区留给 simulate）：

    burst     → {kind, damage(命中折算后的总期望), hits, lostMult}
    transform → {kind, coef, rate}
    hawk      → {kind, perHit, hits, seconds, debuff}
    buff      → {kind}（只有 15 秒状态，没有技能伤害）
    """
    kind = slot.get("kind")
    if kind == "transform":
        coef, rate = _transform_params(slot)
        return {"kind": "transform", "coef": coef, "rate": rate}
    parts = slot.get("parts") or []
    if kind == "buff" or not parts:
        return {"kind": "buff"}
    base_coef = next((_part_coef(p, level) for p in parts
                      if p.get("tag") == "coef" and not p.get("rel")), 0.0)
    damage_parts = []
    for part in parts:
        if part.get("rel"):
            coef, flat = base_coef * _num(part.get("rel")), 0.0
        elif part.get("tag") == "coef":
            coef, flat = _part_coef(part, level), 0.0
        elif part.get("tag") == "flat":
            coef, flat = 0.0, _part_coef(part, level)
        else:
            continue
        damage_parts.append((coef, flat, int(_num(part.get("hits"), 0)) or 0))
    counts = [count for _, _, count in damage_parts]
    total_hits = sum(counts)
    fallback = WUSH_HITS_FALLBACK.get(skid)
    if total_hits <= 0 and fallback and len(damage_parts) == 1:
        counts = [fallback]
        total_hits = fallback
    elif any(count <= 0 for count in counts):
        # 段数没写的部分按 1 段算（七十二斩本体段）；只有单段且表里给了总段数时才用 fallback
        counts = [count or 1 for count in counts]
        total_hits = sum(counts)
    if skid == "1204210":  # 扑天战鹰：15 秒每秒 2 段，末表「全程 30 段」
        seg_hits = [count or 1 for _, _, count in damage_parts]
        per_hit = sum(single_hit(panel, boss, coef, flat, resist)["expected"] * count
                      for (coef, flat, _), count in zip(damage_parts, seg_hits)) \
            / max(sum(seg_hits), 1)
        return {"kind": "hawk", "perHit": per_hit * 1.0,
                "hits": int(fallback or 30), "seconds": HAWK_SECONDS,
                "debuff": HAWK_DEBUFF}
    total = sum(single_hit(panel, boss, coef, flat, resist)["expected"] * count
                for (coef, flat, _), count in zip(damage_parts, counts))
    lost_mult = 1.0
    buff = slot.get("lost_hp_buff") or {}
    if buff:
        gain = _num(buff.get("gain_pct"))
        cap = _num(buff.get("cap_pct"))
        per = max(_num(buff.get("per_lost_pct"), 1.0), 1e-9)
        lost_mult = 1.0 + min(lost_hp_pct / per * gain, cap) / 100.0
    return {"kind": "burst", "damage": total, "hits": total_hits,
            "lostMult": lost_mult}


def passive_effect(skid, name, plevel, role_level, lost_hp_pct):
    """被动对时间轴的影响；kind 决定 simulate 怎么用，note 写客户端出处。"""
    lost = lost_hp_pct / 100.0
    if skid == "1301010":
        return {"kind": "last_crit", "name": name, "level": plevel,
                "note": "普攻最后一段必定暴击（BattleModelManager.as:538-543，技能 1001050）"}
    if skid == "1301110":
        mult = min(lost / 1.4 * 0.2, 0.2) * (1 - lost) / (2 - lost) + 0.05
        crit = min(0.8 * lost / (4 + lost) + 0.05, 0.35)
        return {"kind": "kuangxue", "name": name, "level": plevel,
                "mult": 1.0 + mult, "critAdd": crit,
                "note": "按累计损血 %.0f%% 估增伤 ×%.3f、暴击率额外 +%.1f%%"
                        "（BattleModelManager.as:546-573，满层 15%%/19%%）"
                        % (lost_hp_pct, 1.0 + mult, crit * 100)}
    if skid == "1302210":
        return {"kind": "mult", "name": name, "level": plevel, "mult": 1.2,
                "note": "光系技能 ×1.2（Ts.as:995-1006 getFixedAdditional；"
                        "圣光球蓄满 +100%% 未算）"}
    if skid == "1303010":
        return {"kind": "beici", "name": name, "level": plevel, "mult": 1.2,
                "note": "双龙绞按背后攻击 ×1.2（DamageControl.as:768-774，技能 3103202）"}
    if skid == "1303110":
        return {"kind": "combo", "name": name, "level": plevel,
                "note": "增伤随连击数动态（25 连吃满 +25%%，每 1.5 秒连击数 ×0.65、"
                        "低于 9 清 0；BattleModelManager.as:598-610 与 HitCombox.as:95-117）"}
    if skid == "1304110":
        return {"kind": "fengling", "name": name, "level": plevel,
                "note": "10 点能量进入 10 秒增伤 ×1.25，充能循环动态算"
                        "（YuFeng.as、Buff.json 230008 风灵激活）"}
    if skid == "1305210":
        rate = min(lost_hp_pct * 0.5, 40.0)
        return {"kind": "nuxue", "name": name, "level": plevel, "rate": rate,
                "note": "按累计损血 %.0f%% 估伤害 ×%.3f（每损 2%% 血 +1%% 伤害、上限 40%%；"
                        "MengGong.as:47-62）" % (lost_hp_pct, 1.0 + rate / 100.0)}
    if skid == "1306110":
        per_stack = POISON_BASE + POISON_PER_LEVEL * max(role_level - 1, 0)
        return {"kind": "poison", "name": name, "level": plevel, "perStack": per_stack,
                "note": "毒层叠满后每秒 12×(0.036+0.0005×(等级−1))×攻击 = %.2f×攻击 真伤"
                        "（无视防御免伤，不吃命中和乘区；叠满后木抗 −6 未算）"
                        % (POISON_STACK_MAX * per_stack)}
    if skid == "1307110":
        return {"kind": "sword", "name": name, "level": plevel,
                "note": "每 5 秒消耗 1 剑魂打出 4.43×攻击，并挂 5 秒 12%% 易伤"
                        "（Bl.as:728-737 与末表）"}
    if skid == "1308110":
        return {"kind": "rate", "name": name, "level": plevel, "rate": 25.0,
                "note": "按三把伞停留 ×1.25（需旋伞遁影/玉轮逐风/风刃天舞铺伞，"
                        "Yy.as:1185-1195 addAtkDmgRate）"}
    return None


def _combo_bonus(combo):
    """连击被动：BattleModelManager.as:600-610。"""
    if combo <= 0:
        return 0.0
    value = (math.sqrt(combo * 25) - (25 - combo) / 10.0) / 100.0
    return _clamp(value, 0.0, 0.25)


def simulate(info, role_key="p1", boss_id=960101, seconds=WORLD_BOSS_SECONDS,
             rotation=None, cast_seconds=DEFAULT_CAST_SECONDS,
             normal_seconds=DEFAULT_NORMAL_SECONDS, cd_ratio=DEFAULT_CD_RATIO,
             resist=0.0, wushuang=True, charge_seconds=DEFAULT_CHARGE_SECONDS,
             lost_hp_pct=DEFAULT_LOST_HP_PCT, wushuang_skid=None, passive_skid=None):
    """排一条 seconds 的时间轴：技能一好就放，满气放无双，CD/无双空隙按普攻补段。"""
    panel = pa.summarize(info, role_key)
    boss = boss_profile(boss_id)
    notes = list(panel["unknown"])
    if not boss["known"]:
        notes.extend(boss.get("notes") or [])
    family = role_family(panel.get("charId"))
    role_level = panel.get("level")
    available = {skill["skid"]: skill for skill in role_skills(info, role_key)}
    if rotation is None:
        chosen = list(available.values())
    else:
        chosen = [available[str(skid)] for skid in rotation if str(skid) in available]
        missing = [str(skid) for skid in rotation if str(skid) not in available]
        if missing:
            notes.append("技能 %s 没学或表里没有伤害数据，已从循环里去掉" % "、".join(missing))
    if not chosen:
        notes.append("没读到可用技能，只按普攻算（秒伤是下限）")
    for skill in chosen:
        forms = skill.get("forms") or []
        if len(forms) < 2:
            continue
        top = max(forms, key=lambda f: (f["total_coef"], f["total_flat"]))
        base_total = skill["coef"] * skill["hits"]
        notes.append("%s 有 %d 个形态（%s），共用一个 CD；默认按总系数最低的「%s %d 段·%.2f」算，"
                     "最高的「%s %d 段·%.2f」是它的 %.1f 倍，实际秒伤还能往上走" % (
                         skill["skill_name"], len(forms),
                         "、".join("%d 段·总系数 %.2f" % (f["hits"], f["total_coef"])
                                  for f in forms),
                         skill["name"], skill["hits"], base_total,
                         top["name"], top["hits"], top["total_coef"],
                         top["total_coef"] / base_total if base_total else 0.0))
    chance = hit_chance(panel, boss)
    if chance is None:
        notes.append("EXP 表读不到命中/暴击的分母，命中率与暴击率按 1 计算")
    hit_rate = 1.0 if chance is None else chance
    steps = normal_sequence(info, role_key)

    # ---- 无双槽与被动 ----
    state_panel = _state_panel(panel, family)
    state_chance = hit_chance(state_panel, boss)
    state_hit_rate = 1.0 if state_chance is None else state_chance
    wush = None
    if wushuang:
        skid = wushuang_choice(info, role_key, wushuang_skid)
        if not skid:
            notes.append("存档读不到已学的无双槽（skillXp 与技能等级里都没有 12X 数据），"
                         "本场按不放无双算")
        else:
            slots = wushuang_table(info, role_key).get("slots") or {}
            slot = slots.get(skid) or {}
            if not slot:
                slot = {"name": skid, "kind": "buff"}
                notes.append("技能表里没有 %s 的公式，本次只当加状态的无双算"
                             "（放一次给 15 秒 ×1.3）" % skid)
            wlevel = int(_num((((info or {}).get(role_key) or {}).get("skill") or {}).get(skid)))
            cast = wushuang_cast(slot, skid, state_panel, boss, role_level,
                                 resist, lost_hp_pct)
            wush = {"skid": skid, "name": slot.get("name") or skid,
                    "kind": cast["kind"], "level": wlevel, "cast": cast}
            for line in slot.get("notes") or []:
                notes.append("%s：%s" % (wush["name"], line))
            extra = SLOT_NOTES.get(skid)
            if extra:
                notes.append(extra)
    else:
        notes.append("已按 --no-wushuang 跳过无双与无双状态")
    pass_skid = passive_choice(info, role_key, passive_skid)
    passive = None
    if pass_skid:
        pname = (wushuang_table(info, role_key).get("passives") or {}) \
            .get(pass_skid, {}).get("name") or pass_skid
        plevel = int(_num((((info or {}).get(role_key) or {}).get("skill") or {}).get(pass_skid)))
        passive = passive_effect(pass_skid, pname, plevel, role_level, lost_hp_pct)
        if passive is None:
            notes.append("被动 %s 表里没有公式，本场按无被动算" % pname)
    else:
        notes.append("存档读不到已学被动（passiveSkill 与技能等级里都没有 13X 数据），"
                     "按无被动算")

    # ---- 时间轴 ----
    ready = {skill["skid"]: 0.0 for skill in chosen}
    total = 0.0
    timeline = []
    casts = {}
    normal_count = 0
    transform_swings = 0
    xp = 0.0
    charge_per_second = XP_MAX / charge_seconds if charge_seconds > 0 else 0.0
    state_until = -1.0
    transform = None
    hawk = None
    sword_charge = 0.0
    sword_until = -1.0
    poison_stacks = 0
    combo = 0
    combo_tick = 0.0
    feng_power = 0.0
    feng_until = -1.0
    wush_casts = 0
    wush_damage = 0.0
    state_seconds = 0.0
    clock = 0.0

    def step_mult(now, skip_sword=False):
        """当前时点的总乘区：无双状态/变身/风灵 atkDmgRate（1+R/100）与易伤直乘。"""
        rate = 0.0
        if now < state_until:
            rate += WUSH_STATE_RATE
        if transform and now < transform["until"]:
            rate += transform["rate"]
        if now < feng_until:
            rate += FENGLING_RATE
        mult = 1.0 + rate / 100.0
        if hawk and now < hawk["until"]:
            mult *= 1.0 + hawk["debuff"]
        if not skip_sword and now < sword_until:
            mult *= 1.0 + SWORD_DEBUFF
        return mult

    def passive_mult(now, is_attack_action):
        """被动给一击的直接乘区（combo/风灵动态，皈依只给技能与无双）。"""
        if not passive:
            return 1.0
        kind = passive["kind"]
        if kind == "mult":
            return passive["mult"] if is_attack_action else 1.0
        if kind == "kuangxue":
            return passive["mult"]
        if kind == "combo":
            return 1.0 + _combo_bonus(combo)
        if kind == "nuxue":
            return 1.0 + passive["rate"] / 100.0
        if kind == "rate":
            return 1.0 + passive["rate"] / 100.0
        if kind == "fengling":
            return 1.0 + FENGLING_RATE / 100.0 if now < feng_until else 1.0
        return 1.0

    def crit_add():
        if passive and passive["kind"] == "kuangxue":
            return passive["critAdd"]
        return 0.0

    while clock < seconds:
        # 1) 满气放无双（变身期间不放；状态开启从施放瞬间算，无双自己的伤害也吃 ×1.3）
        if wush and xp >= XP_MAX - 1e-9 and not transform:
            cast = wush["cast"]
            state_until = clock + WUSH_STATE_SECONDS
            state_seconds += max(0.0, min(WUSH_STATE_SECONDS, seconds - clock))
            xp = 0.0
            clock += cast_seconds
            wush_casts += 1
            mult = step_mult(clock)
            pmult = passive_mult(clock, True)
            if cast["kind"] == "burst":
                damage = cast["damage"] * state_hit_rate * mult * pmult \
                    * cast.get("lostMult", 1.0)
                if passive and passive["kind"] == "beici" and wush["skid"] == "1203210":
                    damage *= passive["mult"]
                wush_damage += damage
                total += damage
                timeline.append({"at": clock,
                                 "skill": "无双-" + wush["name"],
                                 "hits": cast.get("hits") or 0,
                                 "damage": damage})
            elif cast["kind"] == "transform":
                transform = {"until": clock + WUSH_STATE_SECONDS,
                             "coef": cast["coef"], "rate": cast["rate"]}
                timeline.append({"at": clock,
                                 "skill": "无双-" + wush["name"] + "（变身15秒）",
                                 "hits": 0, "damage": 0.0})
            elif cast["kind"] == "hawk":
                hawk = {"until": clock + cast["seconds"], "perHit": cast["perHit"],
                        "debuff": cast["debuff"], "damage": 0.0}
                timeline.append({"at": clock,
                                 "skill": "无双-" + wush["name"] + "（15秒自动攻击）",
                                 "hits": cast.get("hits") or 0, "damage": 0.0})
            else:
                timeline.append({"at": clock,
                                 "skill": "无双-" + wush["name"] + "（状态）",
                                 "hits": 0, "damage": 0.0})
            continue

        # 2) 主动技能 / 变身普攻 / 普攻
        in_state = clock < state_until
        active_panel = state_panel if in_state else panel
        hr = state_hit_rate if in_state else hit_rate
        if transform and clock < transform["until"]:
            one = single_hit(active_panel, boss, transform["coef"], 0.0, resist,
                             crit_add())
            damage = one["expected"] * hr * step_mult(clock) * passive_mult(clock, False)
            clock += normal_seconds
            transform_swings += 1
            step_hits = 1
            label = "无双普攻"
        else:
            skill = next((s for s in chosen if ready[s["skid"]] <= clock), None)
            if skill:
                one = single_hit(active_panel, boss, skill["coef"], skill["flat"], resist,
                                 crit_add())
                damage = one["expected"] * hr * skill["hits"] * step_mult(clock) \
                    * passive_mult(clock, True)
                clock += cast_seconds
                ready[skill["skid"]] = clock + skill["cd"] * cd_ratio
                casts[skill["skid"]] = casts.get(skill["skid"], 0) + 1
                step_hits = skill["hits"]
                label = skill["name"]
            else:
                index = normal_count % len(steps)
                force = bool(passive and passive["kind"] == "last_crit"
                             and index == len(steps) - 1)
                one = single_hit(active_panel, boss, steps[index], 0.0, resist,
                                 crit_add(), force)
                damage = one["expected"] * hr * step_mult(clock) * passive_mult(clock, False)
                clock += normal_seconds
                normal_count += 1
                step_hits = 1
                label = "普攻%d" % (index + 1)
        total += damage
        timeline.append({"at": clock, "skill": label,
                         "hits": step_hits, "damage": damage})

        # 3) 每步结算：攒气、连击衰减、剑魂、毒斩、风灵、战鹰自动段
        step = clock - timeline[-2]["at"] if len(timeline) > 1 else clock
        step = max(step, 1e-9)
        if clock >= state_until:
            xp = min(XP_MAX, xp + step * charge_per_second)
        combo += step_hits
        combo_tick += step
        if combo_tick >= COMBO_DECAY_SECONDS:
            combo_tick -= COMBO_DECAY_SECONDS
            combo = round(combo * COMBO_DECAY_RATIO) if combo >= 9 else 0
        if passive and passive["kind"] == "sword":
            sword_charge += step
            if sword_charge >= SWORD_CHARGE_SECONDS:
                sword_charge -= SWORD_CHARGE_SECONDS
                one = single_hit(active_panel, boss, SWORD_COEF, 0.0, resist, crit_add())
                sword_damage = one["expected"] * hr * step_mult(clock, skip_sword=True) \
                    * passive_mult(clock, True)
                total += sword_damage
                timeline[-1]["damage"] += sword_damage
                sword_until = clock + SWORD_DEBUFF_SECONDS
        if passive and passive["kind"] == "poison":
            poison_stacks = min(POISON_STACK_MAX, poison_stacks + step_hits)
            poison_damage = step * poison_stacks * passive["perStack"] \
                * _num(panel["attrs"]["atk"])
            total += poison_damage
            timeline[-1]["damage"] += poison_damage
        if passive and passive["kind"] == "fengling" and clock >= feng_until:
            feng_power += 1
            if feng_power >= FENGLING_POWER_MAX:
                feng_power = 0.0
                feng_until = clock + FENGLING_BUFF_SECONDS
        if hawk and clock < hawk["until"]:
            hawk_damage = step * HAWK_HITS_PER_SECOND * hawk["perHit"] \
                * state_hit_rate * step_mult(clock) * passive_mult(clock, True)
            hawk["damage"] += hawk_damage
            total += hawk_damage
            timeline[-1]["damage"] += hawk_damage
    if hawk:
        wush_damage += hawk["damage"]
    if transform:
        wush_damage += sum(row["damage"] for row in timeline
                           if row["skill"] == "无双普攻")
    dps = total / seconds if seconds else 0.0
    goal = _num(boss.get("hpMax")) * REWARD_RATIO
    mp_cost = sum(casts.get(s["skid"], 0) * s["cost"] for s in chosen)
    if mp_cost > _num(panel["attrs"]["mpMax"]):
        notes.append("按这个循环一场要 %s 蓝，超过法力上限 %s；这里没算回魔和嗑药，"
                     "实际会打不满，秒伤只能当上限看" % (
                         _wan(mp_cost), _wan(panel["attrs"]["mpMax"])))
    if wush:
        wush = {"skid": wush["skid"], "name": wush["name"], "kind": wush["kind"],
                "level": wush["level"], "casts": wush_casts,
                "damage": wush_damage, "stateSeconds": round(state_seconds, 1),
                "chargeSeconds": charge_seconds,
                "transformSwings": transform_swings}
    if passive:
        passive = {"skid": pass_skid, "name": passive["name"], "level": passive["level"],
                   "note": passive["note"]}
    return {
        "roleKey": role_key,
        "roleName": panel["name"],
        "charId": panel["charId"],
        "level": panel["level"],
        "boss": boss,
        "atk": panel["attrs"]["atk"],
        "myPhyDef": panel["attrs"]["phyDef"],
        "rotation": [{"skid": s["skid"], "name": s["name"], "level": s["level"],
                      "hits": s["hits"], "coef": s["coef"], "flat": s["flat"],
                      "cd": s["cd"], "cost": s["cost"],
                      "forms": [{"name": f["name"], "hits": f["hits"],
                                 "total_coef": f["total_coef"],
                                 "total_flat": f["total_flat"],
                                 "cd": f["cd"], "cost": f["cost"]}
                                for f in s.get("forms") or []]}
                     for s in chosen],
        "casts": casts,
        "normalSwings": normal_count,
        "hitRate": chance,
        "critRate": crit_chance(panel, boss),
        "critRatio": crit_ratio(panel, boss),
        "totalDamage": total,
        "dps": dps,
        "window": dps * ATTACK_INTERVAL,
        "goal": goal,
        "goalReach": bool(goal and total >= goal),
        "mpCost": mp_cost,
        "mpMax": panel["attrs"]["mpMax"],
        "wushuang": wush,
        "passive": passive,
        "notes": notes,
        "timeline": timeline,
    }


def _wan(value):
    number = _num(value)
    if abs(number) >= 100000000:
        return "%.1f亿" % (number / 100000000)
    if abs(number) >= 10000:
        return "%.1f万" % (number / 10000)
    return "%.0f" % number


def _percent(value):
    if value is None:
        return "未知"
    return "%.1f%%" % (value * 100)


def summary_lines(result):
    """一行一条中文说明，界面和命令行共用。"""
    boss = result["boss"]
    lines = []
    lines.append("%s Lv%d 打 %s Lv%s（血量 %s）：预计秒伤 %s" % (
        result["roleName"] or "未命名角色", result["level"],
        boss.get("name") or boss["bossId"], boss.get("level", "?"),
        _wan(boss.get("hpMax")), _wan(result["dps"])))
    lines.append("每 2 秒上报一次，单次约 %s；本场 120 秒累计约 %s" % (
        _wan(result["window"]), _wan(result["totalDamage"])))
    if boss.get("hpMax"):
        if result["goalReach"]:
            lines.append("发奖门槛 5%% = %s，能打满（约需 %.0f 秒）" % (
                _wan(result["goal"]),
                result["goal"] / result["dps"] if result["dps"] else 0))
        else:
            lines.append("发奖门槛 5%% = %s，打不满（还差 %s）" % (
                _wan(result["goal"]), _wan(result["goal"] - result["totalDamage"])))
    lines.append("命中 %s，暴击 %s，暴击倍率 %s；我方攻击 %s，Boss 防御 %s" % (
        _percent(result["hitRate"]), _percent(result["critRate"]),
        "%.2f" % result["critRatio"] if result["critRatio"] is not None else "未知",
        _wan(result["atk"]), _wan(boss.get("phyDef"))))
    if result["rotation"]:
        detail = "、".join("%s Lv%d×%d 次" % (row["name"], row["level"],
                                             result["casts"].get(row["skid"], 0))
                           for row in result["rotation"])
        lines.append("技能循环：%s；普攻补 %d 段" % (detail, result["normalSwings"]))
        lines.append("这一场蓝耗约 %s / 法力上限 %s" % (
            _wan(result["mpCost"]), _wan(result["mpMax"])))
    wush = result.get("wushuang")
    if wush:
        bonus = STATE_BONUS_TEXT.get(role_family(result.get("charId")), "")
        lines.append("无双：%s Lv%d ×%d 次，合计约 %s；每次施放进入 15 秒无双状态"
                     "（伤害 ×1.3%s），无双状态共 %.0f 秒，攒气按连续攻击 %.0f 秒估" % (
                         wush["name"], wush["level"], wush["casts"],
                         _wan(wush["damage"]), bonus,
                         wush["stateSeconds"], wush["chargeSeconds"]))
        if wush.get("transformSwings"):
            lines.append("无双普攻（变身）%d 段" % wush["transformSwings"])
    passive = result.get("passive")
    if passive:
        lines.append("被动：%s Lv%d —— %s" % (passive["name"], passive["level"],
                                             passive["note"]))
    for note in result["notes"]:
        lines.append("注意：" + note)
    lines.append("注意：施放占用时长、普攻每段间隔、世界 Boss 的 CD 缩短与无双攒气速率"
                 "都是估算参数，要和真实一场日志对过才算准")
    return lines


def _main():
    """离线核对：python dungeon/boss_dps.py 回包.json [--boss 960101 --role p1]"""
    import argparse
    parser = argparse.ArgumentParser(description="按角色面板模拟世界 Boss 秒伤")
    parser.add_argument("info", help="进档回包 json（含 p1/p2）")
    parser.add_argument("--role", default="p1", choices=("p1", "p2"))
    parser.add_argument("--boss", type=int, default=960101)
    parser.add_argument("--seconds", type=float, default=WORLD_BOSS_SECONDS)
    parser.add_argument("--cast", type=float, default=DEFAULT_CAST_SECONDS,
                        help="技能施放占用秒数")
    parser.add_argument("--normal", type=float, default=DEFAULT_NORMAL_SECONDS,
                        help="普攻每段间隔秒数")
    parser.add_argument("--cd-ratio", type=float, default=DEFAULT_CD_RATIO,
                        help="世界 Boss 的 CD 倍率，小于 1 表示 CD 被缩短")
    parser.add_argument("--resist", type=float, default=0.0,
                        help="Boss 对本技能元素的抗性值，0 表示不减免")
    parser.add_argument("--rotation", default="", help="逗号分隔的技能 id，留空用全部已学技能")
    parser.add_argument("--no-wushuang", action="store_true", help="不放无双，只按普攻+技能算")
    parser.add_argument("--charge", type=float, default=DEFAULT_CHARGE_SECONDS,
                        help="无双槽攒满所需连续攻击秒数（估算）")
    parser.add_argument("--lost-hp", type=float, default=DEFAULT_LOST_HP_PCT,
                        help="狂血/怒血/泰山压顶用的累计损血百分比")
    parser.add_argument("--wushuang-slot", default="",
                        help="指定无双槽 id，留空按存档 skillXp / 伤害槽优先")
    parser.add_argument("--passive-slot", default="",
                        help="指定被动 id，留空按存档 passiveSkill / 职业系默认")
    parser.add_argument("--timeline", action="store_true", help="打印逐段伤害")
    args = parser.parse_args()
    with open(args.info, "r", encoding="utf-8") as fh:
        info = json.load(fh)
    rotation = [x.strip() for x in args.rotation.split(",") if x.strip()] or None
    result = simulate(info, args.role, args.boss, args.seconds, rotation,
                      args.cast, args.normal, args.cd_ratio, args.resist,
                      not args.no_wushuang, args.charge, args.lost_hp,
                      args.wushuang_slot or None, args.passive_slot or None)
    for line in summary_lines(result):
        print(line, flush=True)
    if args.timeline:
        print("逐段：", flush=True)
        for row in result["timeline"]:
            if row["hits"]:
                print("  %5.2f 秒 %s %d 段：%s" % (row["at"], row["skill"],
                                                   row["hits"], _wan(row["damage"])),
                      flush=True)
            else:
                print("  %5.2f 秒 %s：%s" % (row["at"], row["skill"],
                                            _wan(row["damage"])), flush=True)


if __name__ == "__main__":
    _main()
