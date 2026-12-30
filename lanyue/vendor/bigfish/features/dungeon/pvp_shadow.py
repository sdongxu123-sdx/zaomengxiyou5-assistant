# -*- coding: utf-8 -*-
"""斗神大会影子位置推演（阶段1）：从战斗帧按键流推演双方 x 坐标。

帧同步协议不传坐标与血量，位置只能由双方按键流推演，参数全部来自实测：

- 地图 ``pvp_06.tmx``（焚天境，dungeonId=50090）：地板矩形 x∈[0,1500]（y=480），
  左墙 [-40,0]、右墙 [1500,1540]，天花板 [-64,0]，纯平地无平台；
  出生点 prefabs.birth x=380（座位0，lookAt 750→朝右）、otherPlayerX=1120
  （座位1，朝左）。
- 速度：``Role.json`` 玩家角色 2001~2008 统一 ``walkSpeed=210``/``runSpeed=300``
  px/s（覆盖 UserVOBase.as:429 的默认 80；CharEntity.as:1877 每帧速度=速度×方向）。
- 帧率：服务器 30fps（onSendFrame ≈33ms/帧）→ 步行 7.0 px/帧、疾跑 10.0 px/帧。
- 按键：按下=键码、松开=键码+300；``playerOper[].playerIdIndex`` 标明归属，
  服务器转发双方操作（抓包实测双方各 1300+ 条），按下即持续到收到松开帧。
- 疾跑：双击同方向触发（客户端 _iskeyDirDouble），帧窗口按 10 帧近似；
  我方走位不主动双击，保持步行可控。
- 断线帧 ``status.battlePos`` 实测恒为 0，不能当坐标锚点；推演误差靠
  墙壁钳制与帧数上限兜底。

阶段2（血量/伤害引擎）在同文件追加，参数全部钉死于 48.11 反编译源码：

- 技能表：zm5-wiki/assets/tables/Skill.json（skillDefault/skillAdd/skillType/
  atkMax/stiff/pkCD/atkRange/skillCountAdd/param.s 各段及 next/next2 链）；
  EXP 表：dafeiyu/tables/game/EXP.json（hitAttribute 等六项同值，如 lv91=26718.75）。
- 伤害：BattleModelManager.calPhysicalDamage L754 —— PVP 下 skillType==3 的
  等级加成归零（L771-783）；P=int(max(atk−def,1)×j×base+固伤+适用防御附加)，
  j=0.95+0.1×rnd；暴击 C=int(P×(1+m))，m=clamp(1+lucky/luckyMax−
  guardian/guardianMax,0,2)；抗性后 R=int(C×(1−resistRatio))；技能增伤后
  value=max(R×(1+skillDefaultRatio),1)，最后一步不取整（L493-696/L726-853）。
  未建模 Buff/被动/护盾不在此处虚构，calDamage 之后的 DamageControl 乘区另计。
- 确定性 RNG：MathUtils.getRandom (s*29+37)%1000/1000，init RandSeed=1000
  （BattleModelManagerBase L254；PVP 不吃 randomSeed.seed1），每个服务器确认帧
  推进一次（QCOnServerFrame L55/60），同帧全部随机共用 —— 可完全镜像。
- 命中判定：BattleModelManagerBase.checkInRance L1232，朝右 [x+rx,+w]、
  朝左 [x−rx−w, x−rx]；受击身体 ±40px 近似；纯平地忽略 y。
- 状态机：攻击中移动键无效（ManEntity L1151）、不可打断（CharEntity L2188），
  受击僵直 stiff 秒；PVP 冷却用 pkCD。

消费时序边界（48.11 SkillControl/DamageControl）：

- 控制器按 shootFrame 激活；接触持续时每帧检查，实际接触才更新 atkMax 与
  atkInterval 计数，键为 gameObject.Id + skillConfig.id + 目标；共享段/父链
  复用同一 ID，不能在出招时把 atkMax 展开成预定伤害。
- attackedNext(2)=true 走首次碰撞，否则走销毁；next 可绑定 subSkillID，
  next2 不换配置。Yy 的 skill4_1 销毁会派生 1108041。
- shootTime>0 仅按激活帧 + ceil(shootTime×30) 近似销毁；动画结束、子弹碰撞
  销毁及轨迹未建模。静态 atkRange 与链段继承范围只是简化重叠判定，不是
  客户端真实刚体/子弹位置，不能据此宣称完整命中复刻。
"""

import copy
import json
import os
import xml.etree.ElementTree as ET
from collections import Counter, deque

import panel_attrs

FRAME_DT = 1.0 / 30.0      # 服务器 30fps 帧同步
WALK_SPEED = 210.0         # Role.json 玩家角色 walkSpeed
RUN_SPEED = 300.0          # Role.json 玩家角色 runSpeed
RUN_TAP_FRAMES = 10        # 双击同方向触发疾跑的帧窗口（≈0.33s 近似）
MAX_STEP_FRAMES = 30       # 帧间隙补偿上限，防止重连/丢帧后位置跳变
KEY_LEFT = 65              # A
KEY_RIGHT = 68             # D
RELEASE_OFFSET = 300       # 松开 = 键码 + 300
MOVE_KEYS = (KEY_LEFT, KEY_RIGHT)

# pvp_06.tmx 缺失时的兜底值（与实测解析结果一致）
DEFAULT_BOUNDS = (0.0, 1500.0)
DEFAULT_SPAWNS = (380.0, 1120.0)
DIAGNOSTIC_EVENT_LIMIT = 2048       # 只保留最近接触/伤害事件；统计不因环形覆盖丢失

# 事件只允许这些伤害相关面板值，禁止复制 equipments、secretSkill 或完整 playerInfos。
SNAPSHOT_ATTRS = (
    "level", "atk", "phyDef", "hit", "dodge", "critical", "toughness",
    "lucky", "guardian", "lightResist", "darkResist", "waterResist",
    "fireResist", "woodResist", "soilResist", "windResist", "rayResist")

_ARENA_CACHE = None


class Arena(object):
    """竞技场几何：可行走边界与双方出生点。"""

    def __init__(self, bounds=None, spawns=None):
        self.min_x, self.max_x = bounds or DEFAULT_BOUNDS
        self.spawn_x0, self.spawn_x1 = spawns or DEFAULT_SPAWNS

    @classmethod
    def from_tmx(cls, path):
        """解析 TMX：ground 最宽矩形为可行走范围，prefabs.birth 为出生点。"""
        root = ET.parse(path).getroot()
        bounds = None
        spawns = None
        for group in root.findall("objectgroup"):
            kind = group.get("name")
            if kind == "ground" and bounds is None:
                best = None
                for obj in group.findall("object"):
                    tag = obj.find("./properties/property[@name='tag']")
                    if tag is None or tag.get("value") != "ground":
                        continue
                    width = float(obj.get("width") or 0)
                    if best is None or width > best[1]:
                        best = (float(obj.get("x") or 0), width)
                if best:
                    bounds = (best[0], best[0] + best[1])
            elif kind == "prefabs":
                for obj in group.findall("object"):
                    if obj.get("type") != "birth":
                        continue
                    x0 = float(obj.get("x") or 0)
                    other = obj.find("./properties/property[@name='otherPlayerX']")
                    x1 = float(other.get("value")) if other is not None \
                        else DEFAULT_SPAWNS[1]
                    spawns = (x0, x1)
        return cls(bounds, spawns)

    @classmethod
    def load(cls, path=None):
        """加载斗神竞技场（默认 pvp_06.tmx，随模块同目录），结果缓存。"""
        global _ARENA_CACHE
        if path is None:
            if _ARENA_CACHE is not None:
                return _ARENA_CACHE
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "pvp_06.tmx")
            cache = True
        else:
            cache = False
        arena = cls.from_tmx(path) if os.path.exists(path) else cls()
        if cache:
            _ARENA_CACHE = arena
        return arena


class FighterTrack(object):
    """单方位置状态机：按键流 → x 坐标（30fps 逐帧积分 + 墙壁钳制）。"""

    def __init__(self, arena, spawn_x, facing):
        self.arena = arena
        self.x = float(spawn_x)
        self.facing = facing
        self.down = set()
        self.last_tap = (0, -10 ** 9)  # (方向键, 帧号)
        self.running = False

    def feed_keys(self, keys, frame):
        for key in keys or []:
            if not isinstance(key, int) or key <= 0:
                continue
            if key >= RELEASE_OFFSET:
                self.release(key - RELEASE_OFFSET)
            else:
                self.press(key, frame)

    def press(self, key, frame):
        if key not in MOVE_KEYS:
            return
        if self.last_tap[0] == key and frame - self.last_tap[1] <= RUN_TAP_FRAMES:
            self.running = True
        self.last_tap = (key, frame)
        self.down.add(key)
        self.facing = 1 if key == KEY_RIGHT else -1

    def release(self, key):
        if key in MOVE_KEYS:
            self.running = False
        self.down.discard(key)

    def step(self):
        direction = 0
        if KEY_RIGHT in self.down:
            direction += 1
        if KEY_LEFT in self.down:
            direction -= 1
        if direction == 0:
            self.running = False
            return
        speed = RUN_SPEED if self.running else WALK_SPEED
        self.x += direction * speed * FRAME_DT
        self.x = min(max(self.x, self.arena.min_x), self.arena.max_x)


class ShadowTracker(object):
    """双方位置推演器：BattleKeepalive 每收到一帧喂一行，同线程访问无需加锁。

    帧行含重复/迟到时直接跳过（防操作重复累计）；帧间隙按上限补偿步进，
    保证长批次推送（断线续传等）不把位置推飞。
    """

    def __init__(self, arena, my_seat):
        self.arena = arena
        self.my_seat = my_seat if my_seat in (0, 1) else 0
        self.fighters = {
            0: FighterTrack(arena, arena.spawn_x0, 1),
            1: FighterTrack(arena, arena.spawn_x1, -1),
        }
        self.last_frame = -1
        self.rows = 0

    def feed_row(self, row):
        if not isinstance(row, dict):
            return
        frame = row.get("currFrame")
        if not isinstance(frame, int) or frame <= self.last_frame:
            return
        for op in row.get("playerOper") or []:
            if not isinstance(op, dict):
                continue
            fighter = self.fighters.get(op.get("playerIdIndex"))
            if fighter is not None:
                fighter.feed_keys(op.get("keys"), frame)
        gap = min(frame - self.last_frame, MAX_STEP_FRAMES)
        steps = gap if self.last_frame >= 0 else min(gap, 1)
        for _ in range(steps):
            for fighter in self.fighters.values():
                fighter.step()
        self.last_frame = frame
        self.rows += 1

    def ready(self):
        """是否已收到过战斗帧（未收到时走位退回盲打）。"""
        return self.rows > 0

    def me_x(self):
        return self.fighters[self.my_seat].x

    def enemy_x(self):
        return self.fighters[1 - self.my_seat].x

    def distance(self):
        return abs(self.enemy_x() - self.me_x())


# ---------------------------------------------------------------------------
# 阶段2：技能目录 / 伤害模型 / 战斗推演（BattleShadow）
# ---------------------------------------------------------------------------

KEY_ATTACK = 74                  # J：普攻连段 attack1~5
SKILL_KEY_ACTIONS = {89: "skill1", 85: "skill2", 73: "skill3",
                     79: "skill4", 76: "skill5"}   # Y U I O L
BODY_HALF_WIDTH = 40.0           # 受击身体半宽近似（checkInRance 身体矩形）
BUSY_TAIL_FRAMES = 10            # 攻击动作 shootFrame 之后的收招帧近似
COMBO_WINDOW_FRAMES = 30         # J 连段链窗口（1s 内继续连段，否则回到 attack1）
EXP_DEFAULT = 156.25             # EXP.json lv1 六项常量（同值），缺表时兜底

_ROOT = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
SKILL_TABLE_PATH = os.path.join(_ROOT, "zm5-wiki", "assets", "tables", "Skill.json")
ROLE_TABLE_PATH = os.path.join(_ROOT, "zm5-wiki", "assets", "tables", "Role.json")
EXP_TABLE_PATH = os.path.join(_ROOT, "dafeiyu", "tables", "game", "EXP.json")

_CATALOG_CACHE = None
_ROLE_CATALOG_CACHE = None

# ---------------------------------------------------------------------------
# PVP 战力平衡（GoToBattleCmd.as isPvP 分支 L517-706，2026-11-22 移植）
# ---------------------------------------------------------------------------

PVP_POWER_TABLE_PATH = os.path.join(_ROOT, "dafeiyu", "tables", "game", "PvpPowerAttribute.json")
COMMON_TABLE_PATH = os.path.join(_ROOT, "dafeiyu", "tables", "game", "Common.json")
# 以下常量运行时从 Common.json["1"] 读取（GoToBattleCmd CommonConfig.*），这里只是缺表兜底值
PVP_CORRECTION = 0.9                                # PVPcorrection
BAL_C, BAL_V, BAL_W, BAL_F = 5.4, 0.09, 0.09, 9.0   # PVPcorrectionConfig C/V/W/F
HP_BASE_INDEX = 14.4                                # pkBaseHpMaxQualificationIndex
HP_LV_INDEX = 0.072                                 # pkLvHpMaxQualificationIndex
MP_MAX_INDEX = 1.0                                  # PVPmpMaxQualificationIndex

_COMMON_CACHE = None


def _common_config():
    """Common.json["1"]（GoToBattleCmd 的 CommonConfig 数据源），缺表返回 {}。"""
    global _COMMON_CACHE
    if _COMMON_CACHE is None:
        table = {}
        if os.path.exists(COMMON_TABLE_PATH):
            try:
                with open(COMMON_TABLE_PATH, "r", encoding="utf-8") as handle:
                    table = json.load(handle)
            except (OSError, ValueError):
                table = {}
        cfg = table.get("1") if isinstance(table, dict) else None
        _COMMON_CACHE = cfg if isinstance(cfg, dict) else {}
    return _COMMON_CACHE


def _common_num(name, default):
    try:
        value = float(_common_config().get(name))
    except (TypeError, ValueError):
        return default
    return value
_BAL_KEYS = ["hpMax", "mpMax", "atk", "phyDef", "hit", "dodge",
             "critical", "toughness", "lucky", "guardian", "reHP", "reMP"]
_BAL_KEYS_S = ("hpMax", "mpMax", "atk", "phyDef", "reHP", "reMP")  # propertyS，其余为 propertyP
_BAL_BASE_ID = "1"    # 修正分母
_BAL_WEIGHT_ID = "3"  # getPropertyTotal2 / getCorrMin 权重
_BAL_CAP_ID = "31"    # checkMax 封顶倍率

_PVP_POWER_CACHE = None


def _pvp_power_table():
    global _PVP_POWER_CACHE
    if _PVP_POWER_CACHE is None:
        table = {}
        if os.path.exists(PVP_POWER_TABLE_PATH):
            try:
                with open(PVP_POWER_TABLE_PATH, "r", encoding="utf-8") as handle:
                    table = json.load(handle)
            except (OSError, ValueError):
                table = {}
        _PVP_POWER_CACHE = table
    return _PVP_POWER_CACHE


def _raw_char_id(char_id):
    """UserModelManager.getRawCharId：角色系 2001~2008（charId 个位即系号）。"""
    return 2000 + (int(char_id) - 2000) % 10


def _property_total2(info, cfg3):
    """getPropertyTotal2：12项属性×id3权重降序，前8项和/后4项和。"""
    values = []
    for key in _BAL_KEYS:
        try:
            values.append(float(info.get(key) or 0) * float(cfg3.get(key) or 0))
        except (TypeError, ValueError):
            values.append(0.0)
    values.sort(reverse=True)
    return sum(values[:8]), sum(values[8:])


def _corr_cap(total_a, info, cfg1, cfg_role, ratio_s, ratio_p, key):
    """checkCorr/getCorrMin 共用上限：A/id1×idRole×比例SP；比例SP 缺失 → NaN。"""
    ratio = ratio_s if key in _BAL_KEYS_S else ratio_p
    base = float(cfg1.get(key) or 0)
    role = float(cfg_role.get(key) or 0)
    value = float(info.get(key) or 0)
    cap = total_a / base * role * ratio if base else float("nan")
    return cap, value


def _prop_total0(total_a, info, cfg1, cfg3, cfg_role, ratio_s, ratio_p):
    """getCorrMin：Σ max(0, value − cap)×权重；NaN cap 不累加（B≤C 时恒为0）。"""
    total = 0.0
    for key in _BAL_KEYS:
        cap, value = _corr_cap(total_a, info, cfg1, cfg_role, ratio_s, ratio_p, key)
        if cap == cap and value > cap:
            total += (value - cap) * float(cfg3.get(key) or 0)
    return total


def _check_corr(total_a, info, cfg1, cfg_role, ratio_s, ratio_p, key,
                n_value, max_fp, min_fp, prop_total0):
    """checkCorr：value≥cap 不变；否则 f=value×(maxFP×N−PropTotal0)/(minFP−PropTotal0)。"""
    cap, value = _corr_cap(total_a, info, cfg1, cfg_role, ratio_s, ratio_p, key)
    if cap == cap and value >= cap:
        return value
    denom = min_fp - prop_total0
    if denom <= 0:
        return value
    f = value * (max_fp * n_value - prop_total0) / denom
    if cap == cap and f > cap:
        f = cap
    return f if f > value else value


def _check_max(info, own, rival, cfg31):
    """checkMax：每属性封顶 max(id31×高战方原始值，弱方修正前值)。"""
    for key in _BAL_KEYS:
        limit = float(cfg31.get(key) or 0) * float(rival.get(key) or 0)
        if limit < float(own.get(key) or 0):
            limit = float(own.get(key) or 0)
        if float(info.get(key) or 0) > limit:
            info[key] = limit


def _new_correction(b_value):
    """getNewCorrection（GoToBattleCmd L881-916）：B>C 时返回 (N,S,P)，否则 None。

    客户端在 `if B>C` 块内改写类成员 PVPcorrection=N、correctionRatioS=S、
    correctionRatioP=P；B≤C 时什么都不写——下一位玩家看到的是残留值。
    """
    if not b_value > BAL_C:
        return None
    n_value = PVP_CORRECTION - min(BAL_V, BAL_V * (b_value - BAL_C) / BAL_F)
    k = min(BAL_W, BAL_W * (b_value - BAL_C) / BAL_F)
    return n_value, n_value / PVP_CORRECTION, (PVP_CORRECTION - k) / PVP_CORRECTION


def apply_pvp_balance(player_infos):
    """GoToBattleCmd isPvP 战力平衡：弱方属性拉高 + 双方血量放大 + 等级拉平。

    实力接近（minFP/maxFP > PVPcorrection）只做血量放大与等级拉平；
    fightPower 缺失或非双人场时原样返回。返回新列表，原列表不动。
    """
    global PVP_CORRECTION, BAL_C, BAL_V, BAL_W, BAL_F, HP_BASE_INDEX, HP_LV_INDEX
    # 常量每次调用时从 Common.json 刷新（客户端 CommonConfig 同源，改表即生效）
    PVP_CORRECTION = _common_num("PVPcorrection", PVP_CORRECTION)
    cfg_bal = _common_config().get("PVPcorrectionConfig")
    if isinstance(cfg_bal, str) and cfg_bal.strip():
        # Common.json 里是 JSON 字符串（客户端 CommonConfig 同样解析字符串）
        try:
            cfg_bal = json.loads(cfg_bal)
        except ValueError:
            cfg_bal = {}
    if isinstance(cfg_bal, dict) and cfg_bal:
        BAL_C = float(cfg_bal.get("C") or BAL_C)
        BAL_V = float(cfg_bal.get("V") or BAL_V)
        BAL_W = float(cfg_bal.get("W") or BAL_W)
        BAL_F = float(cfg_bal.get("F") or BAL_F)
    HP_BASE_INDEX = _common_num("pkBaseHpMaxQualificationIndex", HP_BASE_INDEX)
    HP_LV_INDEX = _common_num("pkLvHpMaxQualificationIndex", HP_LV_INDEX)
    mp_index = _common_num("PVPmpMaxQualificationIndex", MP_MAX_INDEX)
    infos = [dict(row) for row in (player_infos or []) if isinstance(row, dict)]
    if len(infos) != 2:
        return player_infos
    powers = []
    for row in infos:
        try:
            powers.append(float(row.get("fightPower") or 0))
        except (TypeError, ValueError):
            return player_infos
    max_fp, min_fp = max(powers), min(powers)
    if min_fp <= 0 or max_fp <= 0:
        return player_infos
    max_idx = powers.index(max_fp)
    min_idx = 1 - max_idx
    strong, weak = infos[max_idx], infos[min_idx]
    strong_level = int(strong.get("level") or 1)

    # 弱方逐属性修正（仅 minFP/maxFP ≤ PVPcorrection 时，L664-693）
    if min_fp / max_fp <= PVP_CORRECTION:
        table = _pvp_power_table()
        cfg1 = table.get(_BAL_BASE_ID, {})
        cfg3 = table.get(_BAL_WEIGHT_ID, {})
        cfg31 = table.get(_BAL_CAP_ID, {})
        try:
            role_id = _raw_char_id(weak.get("charId")) - 2000 + 10
            cfg_role = table.get(str(role_id), {})
        except (TypeError, ValueError):
            cfg_role = {}
        total_a = max_fp / 12.0
        # 客户端按 playerInfos 下标顺序对双方各跑一遍 getNewCorrection（L664-668），
        # 类成员 PVPcorrection/S/P 是残留状态：弱方 checkCorr 用"轮到弱方那一刻"的值——
        # 弱方自己的 B>C 则用自己的 N/S/P，否则沿用强方跑完后的残留值。
        n_value, ratio_s, ratio_p = PVP_CORRECTION, float("nan"), float("nan")
        for idx in range(2):
            row = infos[idx]
            top8, rest = _property_total2(row, cfg3)
            b = top8 / rest if rest > 0 else float("inf")
            result = _new_correction(b)
            if result is not None:
                n_value, ratio_s, ratio_p = result
            if idx == min_idx:
                break  # 弱方之后再无 checkCorr 调用，状态不再需要
        prop_total0 = _prop_total0(total_a, weak, cfg1, cfg3, cfg_role, ratio_s, ratio_p)
        own = {key: float(weak.get(key) or 0) for key in _BAL_KEYS}
        for key in _BAL_KEYS:
            weak[key] = _check_corr(total_a, weak, cfg1, cfg_role, ratio_s, ratio_p,
                                    key, n_value, max_fp, min_fp, prop_total0)
        _check_max(weak, own, strong, cfg31)

    # 双方血量放大（L694-699）+ 弱方等级拉平（L703），无条件执行
    factor = HP_BASE_INDEX + HP_LV_INDEX * strong_level
    for row in infos:
        row["hpMax"] = int(float(row.get("hpMax") or 0) * factor + 0.5)  # AS3 Math.round
        row["mpMax"] = int(float(row.get("mpMax") or 0) * mp_index + 0.5)
        row["hp"] = row["hpMax"]
        row["mp"] = row["mpMax"]
    weak["level"] = strong_level
    return infos


def rebuild_pvp_static_attrs(player_infos):
    """GoToBattleCmd 斗神入口：逐玩家 BuildUserVoByObject 后再战力平衡。

    原始抓包不接收任何写入；只有独立副本上的称号/三件时装按入口永久化。
    完整汇总必须走 panel_attrs.summarize：攻防取 all* 的 round，其他属性取 raw。
    """
    if not isinstance(player_infos, list):
        return player_infos
    rebuilt = []
    for index, original in enumerate(player_infos):
        if not isinstance(original, dict):
            raise ValueError("playerInfos[%d] 不是对象，无法重建静态属性" % index)
        info = copy.deepcopy(original)
        equipments = info.get("equipments")
        if not isinstance(equipments, dict):
            raise ValueError("playerInfos[%d].equipments 缺失或不是对象" % index)
        for key in ("charId", "level"):
            if key not in info:
                raise ValueError("playerInfos[%d].%s 缺失，不能伪造完整静态属性"
                                 % (index, key))
        for part in ("title", "fashionArmor", "fashionHelmet", "fashionWeapon"):
            node = equipments.get(part)
            if isinstance(node, dict):
                node["expiredTime"] = -1
        summary = panel_attrs.summarize({"p1": info}, "p1")
        for attr in panel_attrs.ATTRS:
            info[attr] = summary["raw"][attr]
        for attr in ("hpMax", "mpMax", "atk", "phyDef"):
            info[attr] = summary["attrs"][attr]
        info["_panelRaw"] = summary["raw"]
        info["_panelUnknown"] = summary["unknown"]
        info["_panelRebuildCount"] = 1
        rebuilt.append(info)
    return apply_pvp_balance(rebuilt)


def _parse_range(text):
    """atkRange "x;y;w;h" → (rx, ry, w, h)，缺失时用普攻矩形兜底。"""
    try:
        parts = [float(x) for x in str(text).split(";")]
        if len(parts) >= 4:
            return (parts[0], parts[1], parts[2], parts[3])
    except (TypeError, ValueError):
        pass
    return (0.0, -200.0, 130.0, 300.0)


def _to_floats(text):
    """逗号/分号分隔数字串 → list[float]（skillCountAdd / cd）。"""
    if isinstance(text, (list, tuple)):
        return [float(x) for x in text]
    try:
        return [float(x) for x in str(text).replace(",", ";").split(";") if x]
    except (TypeError, ValueError):
        return []


class SkillCatalog(object):
    """Skill.json 惰性加载与归一化：get() 返回引擎直接消费的配置 dict。"""

    def __init__(self, skills=None, exps=None, roles=None):
        self.skills = skills if skills is not None else {}
        self.exps = exps if exps is not None else {}
        self.roles = roles if roles is not None else self._load_roles()

    @staticmethod
    def _load_roles():
        global _ROLE_CATALOG_CACHE
        if _ROLE_CATALOG_CACHE is None:
            roles = {}
            if os.path.exists(ROLE_TABLE_PATH):
                try:
                    with open(ROLE_TABLE_PATH, "r", encoding="utf-8") as handle:
                        roles = json.load(handle)
                except (OSError, ValueError):
                    roles = {}
            _ROLE_CATALOG_CACHE = roles if isinstance(roles, dict) else {}
        return _ROLE_CATALOG_CACHE

    @classmethod
    def load(cls):
        global _CATALOG_CACHE
        if _CATALOG_CACHE is not None:
            return _CATALOG_CACHE
        skills = {}
        if os.path.exists(SKILL_TABLE_PATH):
            try:
                with open(SKILL_TABLE_PATH, "r", encoding="utf-8") as handle:
                    skills = json.load(handle)
            except (OSError, ValueError):
                skills = {}
        exps = {}
        if os.path.exists(EXP_TABLE_PATH):
            try:
                with open(EXP_TABLE_PATH, "r", encoding="utf-8") as handle:
                    exps = json.load(handle)
            except (OSError, ValueError):
                exps = {}
        _CATALOG_CACHE = cls(skills, exps)
        return _CATALOG_CACHE

    def exp_constants(self, level):
        """ExpConfigVO 六项等级常量（实测六项同值），缺行时用 lv1 兜底。"""
        row = self.exps.get(str(int(level))) or {}
        value = row.get("hitAttribute")
        return float(value) if value else EXP_DEFAULT

    def _normalize(self, skill_id, level, segment=None, inherited_range=None):
        """按 BuildSKillParam 归一化一个 SkillParam，segment 只覆盖本段字段。"""
        raw = self.skills.get(str(int(skill_id))) or {}
        segment = segment or {}
        count_add = _to_floats(raw.get("skillCountAdd"))
        level = max(1, int(level))
        cd_list = _to_floats(raw.get("pkCD")) or _to_floats(raw.get("cd"))
        cd = cd_list[0] if cd_list else 0.0
        skill_add = float(raw.get("skillAdd") or 0)
        lv_add = 0 if int(raw.get("skillType") or 0) == 3 else min(
            level - 1, int(raw.get("skillAddLevelMax") or 0) or level - 1)
        add = count_add[min(level, len(count_add)) - 1] if count_add else 0.0
        try:
            skill_type = int(segment.get("type", raw.get("type")) or 0)
        except (TypeError, ValueError):
            skill_type = 0
        # SkillProxy 将 custom JSON 的 s 对象挂到 SkillConfigVO.custom。
        custom = raw.get("custom")
        if isinstance(custom, str):
            try:
                custom = json.loads(custom)
            except (TypeError, ValueError):
                custom = {}
        if isinstance(custom, dict) and isinstance(custom.get("s"), dict):
            custom = custom["s"]
        if not isinstance(custom, dict):
            custom = {}
        try:
            raw_ratio = custom.get("damageRatio", 0.425)
            damage_ratio = 0.0 if raw_ratio is None else float(raw_ratio)
        except (TypeError, ValueError):
            damage_ratio = 0.425
        # CharEntity.getDamageControl：位移/选择/召唤段没有 DamageControl。
        damage_control = skill_type not in (5, 8, 9, 10, 11, 14)
        return {
            "id": int(skill_id),
            "name": raw.get("name") or str(skill_id),
            "base": float(raw.get("skillDefault") or 0) + skill_add * lv_add,
            # SkillProxy 初始化该值为 0；仅 ManEntity.addSkillDefault 的实时
            # Buff 会增加它。这里不虚构运行时状态，由后续上下文接口注入。
            "skill_default_ratio": 0.0,
            "damage_ratio": damage_ratio,
            "type": int(raw.get("type") or 0),
            "level": level,
            "range": inherited_range if inherited_range is not None
                     else _parse_range(raw.get("atkRange")),
            "hits": max(1, int(segment.get("atkMax", raw.get("atkMax")) or 1))
                    if damage_control else 0,
            "interval": float(segment.get("atkInterval", raw.get("atkInterval")) or 0),
            "stiff": float(segment.get("stiff", raw.get("stiff")) or 0),
            "cd": float(cd),
            "count_add": add,
            "shoot_frame": int(segment.get("shootFrame") or 0),
            "has_damage": damage_control and segment.get("hasDamage", True) is not False,
            # SkillControl 消费字段；atkRange 仍只是静态重叠近似，不推演弹体轨迹。
            "shoot_time": float(segment.get("shootTime") or 0),
            "shoot_asset_link": segment.get("shootAssetLink") or "",
            "next": segment.get("next") if isinstance(segment.get("next"), dict) else None,
            "next2": segment.get("next2") if isinstance(segment.get("next2"), dict) else None,
            "attacked_next": bool(segment.get("attackedNext", False)),
            "attacked_next2": bool(segment.get("attackedNext2", False)),
            "share": bool(segment.get("attackedNumShare", False)),
            "share_group": int(segment.get("attackedNumShareGroup") or 0),
            "share_parent": bool(segment.get("attackedNumShareParent", False)),
        }

    def get(self, skill_id, level=1):
        """兼容单段查询：返回主技能 param.s[0] 的归一化配置。"""
        raw = self.skills.get(str(int(skill_id))) or {}
        param = self._skill_param(raw)
        s0 = {}
        if isinstance(param, dict) and isinstance(param.get("s"), list) and param["s"]:
            s0 = param["s"][0] if isinstance(param["s"][0], dict) else {}
        return self._normalize(skill_id, level, s0)

    def _skill_param(self, raw):
        """SkillProxy.getConfigById：param 可能是已解析对象或 JSON 字符串。"""
        param = raw.get("param")
        if isinstance(param, str) and param.strip():
            try:
                param = json.loads(param)
            except ValueError:
                param = None
        return param if isinstance(param, dict) else None

    def _declared_sub_id(self, raw, skill_id):
        """派生绑定仅承认主技能 subSkillID，0 表示沿用当前配置。"""
        try:
            skill_id = int(skill_id or 0)
        except (TypeError, ValueError):
            return None
        if skill_id <= 0:
            return None
        declared = raw.get("subSkillID")
        if not isinstance(declared, (list, tuple)):
            declared = str(declared or "").replace(",", ";").split(";")
        for value in declared:
            try:
                if int(value) == skill_id:
                    return skill_id
            except (TypeError, ValueError):
                continue
        return None

    def root_segments(self, skill_id, level=1):
        """BuildSKillParam 的 param.s 根段；next/next2 由 SkillControl 后续释放。"""
        raw = self.skills.get(str(int(skill_id))) or {}
        param = self._skill_param(raw)
        params = param.get("s") if isinstance(param, dict) else []
        segments = []
        for node in params if isinstance(params, list) else []:
            if not isinstance(node, dict):
                continue
            config_id = self._declared_sub_id(raw, node.get("skillid")) or int(skill_id)
            segments.append(self._normalize(config_id, level, node))
        return segments

    def cast_segments(self, skill_id, level=1):
        """展开 param.s 与 next/next2 链；派生及后续节点继承主技能有效等级。

        与 SkillProxy.BuildSKillParam/SkillParam.buildFromObject 一致，skillid=0
        表示沿用当前配置；未知或未声明的派生 id 不切换配置，避免意外递归。
        """
        raw = self.skills.get(str(int(skill_id))) or {}
        param = self._skill_param(raw)
        params = param.get("s") if isinstance(param, dict) else []
        segments = []

        def append(config_id, config_raw, node, bind_derived=True):
            if not isinstance(node, dict):
                return
            derived_id = self._declared_sub_id(config_raw, node.get("skillid")) \
                if bind_derived else None
            if derived_id is not None:
                config_id = derived_id
                config_raw = self.skills.get(str(config_id)) or {}
            segments.append(self._normalize(config_id, level, node))
            append(config_id, config_raw, node.get("next"))
            # SkillParam.next2 只继承当前配置，不执行 next 的 skillid 重绑定。
            append(config_id, config_raw, node.get("next2"), False)

        for node in params if isinstance(params, list) else []:
            append(int(skill_id), raw, node)
        return segments

    def role_tail(self, char_id, keyboard=None):
        """charId 决定角色系；keyboard 仅携带技能，不能改变普攻角色。"""
        try:
            char_id = int(char_id)
        except (TypeError, ValueError):
            return None
        tail = (char_id - 2000) % 10
        return tail if 2000 < char_id < 2100 and 1 <= tail <= 8 else None

    def attack_ids(self, char_id):
        """Role.json 的实际普攻链；资料不全时不借其他角色的普攻。"""
        tail = self.role_tail(char_id)
        row = self.roles.get(str(2000 + tail)) if tail is not None else None
        if isinstance(row, dict):
            attacks = []
            for index in range(1, 6):
                value = row.get("attack%d" % index)
                if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                    attacks.append(value)
            if attacks:
                return attacks
        # 角色表缺失时，已验证的编号规律只作普攻降级，不推导任何技能语义。
        if tail is not None and not self.roles:
            return self.role_skill_ids(tail)[0][:5]
        return []

    def role_skill_ids(self, tail):
        """角色尾号 → (普攻1-7, 技能1-5) 技能ID（100{n}0k0 / 110{n}0k0 规律）。"""
        attacks = [1000000 + tail * 1000 + k * 10 for k in range(1, 8)]
        skills = [1100000 + tail * 1000 + k * 10 for k in range(1, 6)]
        return attacks, skills

    def keyboard_to_skills(self, keyboard, char_id=None):
        """实际 keyboard 键位 → 技能ID；生产路径的 J 只由 charId 决定。

        第二参数保留旧调用方传角色尾号的兼容；新代码不得传 keyboard.skill1。
        """
        if char_id is not None:
            try:
                if 1 <= int(char_id) <= 8:
                    char_id = 2000 + int(char_id)
            except (TypeError, ValueError):
                pass
        mapping = {}
        attacks = self.attack_ids(char_id)
        if attacks:
            mapping[KEY_ATTACK] = attacks[0]
        for code, action in SKILL_KEY_ACTIONS.items():
            skill_id = (keyboard or {}).get(action)
            if isinstance(skill_id, int) and not isinstance(skill_id, bool) and skill_id > 0:
                mapping[code] = skill_id
        return mapping

    def skill_choice(self, skill_id, level=1, facing=1):
        """择招元数据，不是角色 AI：只承认配表显式伤害段与静态水平范围。

        位移/选择/召唤等无 DamageControl 段及 hasDamage=false 段不作为输出证据；
        混合技能仅在根片段有显式直接伤害时可选，不否定同技能的其他根伤害段，
        也不推断位移、派生或召唤物的后续轨迹。
        返回 range=0 表示证据不足或当前分支不可用，调用方应降级而非猜测。
        """
        try:
            raw = self.skills.get(str(int(skill_id)))
        except (TypeError, ValueError):
            raw = None
        if not isinstance(raw, dict) or not raw.get("atkRange"):
            return {"effect": "unknown", "range": 0.0, "reason": "技能或atkRange缺表"}
        level = max(1, int(level))
        segments = self.cast_segments(skill_id, level)
        if not segments:
            return {"effect": "unknown", "range": 0.0, "reason": "技能片段缺失"}
        # 只把根片段的直接伤害作为主动输出资格：next/next2、位移追伤害、
        # 召唤物后续输出都可能存在，但当前择招不假装知道其真实轨迹。
        damaging = [segment for segment in self.root_segments(skill_id, level)
                    if segment.get("has_damage") and segment.get("hits", 0) > 0]
        if not damaging:
            control = any(segment.get("stiff", 0) > 0 for segment in segments)
            return {"effect": "control_only" if control else "non_damage",
                    "range": 0.0, "reason": "无根片段直接伤害；派生/位移/召唤输出不猜测"}
        rx, _, width, _ = _parse_range(raw.get("atkRange"))
        far = rx + width if facing >= 0 else -rx
        return {"effect": "damage", "range": max(0.0, far) + BODY_HALF_WIDTH,
                "reason": "显式伤害段；静态atkRange水平近似（含受击半宽）",
                "damage_segments": len(damaging)}


class RandChain(object):
    """确定性随机链镜像：MathUtils.getRandom / createRandom（48.11 实证规则）。

    - LCG：seed = (seed*29+37)%1000，返回 seed/1000；战斗初始化 seed=1000
      （BattleModelManagerBase L254）。
    - 每个服务器帧包推进 2 次：客户端每包构造 BU 补帧 + 当前帧两个 rand=true
      模拟帧（QCOnServerFrame L50-60），消费时各推进一次（BattleMapBase L4201）。
      实证：每包恰好 1 行、currFrame 每包 +1（20261123 日志 6122 包全样本）。
    - 帧内 getRandom(key)（默认）读缓存不推进；getRandom(key,false) 额外推进
      1 次 —— 伤害路径仅暴击判定 baojiRatio（BattleModelManager L590）。
    - calDamage 单次伤害的掷骰顺序：命中读缓存 → 未 miss 才推进并判暴击 →
      普通分支抖动读暴击后的缓存；暴击内再次调用 calPhysicalDamage，抖动读下一缓存
      （L513/L529/L590/L598/L726/L750/L818）。
    """

    def __init__(self, seed=1000):
        self.seed = int(seed)
        self.current = 0.0

    def advance(self):
        self.seed = (self.seed * 29 + 37) % 1000
        self.current = self.seed / 1000.0
        return self.current

    def frame_advance(self):
        """每个服务器帧包：BU 补帧 + 当前帧各推进一次。"""
        self.advance()
        return self.advance()


class DamageModel(object):
    """48.11 确定性伤害链；未建模 Buff/被动/秘籍修正不在这里补零冒充。"""

    RESISTS = (None, "lightResist", "darkResist", "waterResist",
               "fireResist", "woodResist", "soilResist", "windResist", "rayResist")

    def __init__(self, catalog=None):
        self.catalog = catalog or SkillCatalog.load()

    def physical_damage(self, att, dfn, skill, random_value=0.5):
        """calPhysicalDamage L754-853；返回函数 int 截断后的物理基础值。

        j=0.95+0.1*rnd；P0=max(atk-def,1)*j*base+count_add；random_value=.5
        是中值 j=1，不是 rnd=1。两类技能的
        防御附加在 P0 之后执行，故不吃 j。getCheatValue(atk/phyDef) 不在当前
        输入模型内，此处的 atk/phyDef 只能是已知 all* 静态面板值。
        """
        atk = float(att.get("atk") or 0)
        defense = float(dfn.get("phyDef") or 0)
        base = float(skill.get("base") or 0) or 1.0
        count_add = float(skill.get("count_add") or 0)
        jitter = 0.95 + 0.10000000000000009 * float(random_value)
        value = max(atk - defense, 1.0) * jitter * base + count_add
        skill_id = skill.get("id")
        own_def = float(att.get("phyDef") or 0)
        if skill_id in (1105101, 3105408):
            ratio = skill.get("damage_ratio")
            value += own_def * (0.425 if ratio is None else float(ratio))
        elif skill_id in (1105060, 1105061, 1105062):
            secret = att.get("secretSkill") or {}
            group = secret.get("1105060") if isinstance(secret, dict) else None
            item = group.get("15061001") if isinstance(group, dict) else None
            if isinstance(item, dict) and item.get("equip") == 1:
                value += own_def * 0.8
        return int(value)

    def resistance(self, dfn, skill):
        """技能元素类型对应的防守方面板抗性，以及 calDamage 的归一化比例。"""
        skill_type = int(skill.get("type") or 0)
        if not 0 < skill_type < len(self.RESISTS):
            return 0.0, 0.0
        try:
            resist = float(dfn.get(self.RESISTS[skill_type]) or 0)
        except (TypeError, ValueError):
            resist = 0.0
        if resist > 0:
            return resist, resist / (resist + 100.0)
        return resist, resist / 100.0

    def postprocess_damage(self, physical, dfn, skill, crit_multiplier=None):
        """calDamage 主链：暴击 → 基础抗性 → int → skillDefaultRatio → 下限。

        m=clamp(1+lucky/luckyMax-guardian/guardianMax,0,2)；暴击用 1+m，
        不是 m。skillDefaultRatio 后也乘 1+r，且 DamageInfoParam.value 是
        Number，此阶段客户端没有 int，不能提前取整。抗性仅取静态基础字段；
        客户端 all*Resist 还包含 getBuffProperty，留给实时 Buff 接口补齐。
        """
        value = int(physical)
        if crit_multiplier is not None:
            value = int(value * (1.0 + float(crit_multiplier)))
        _, resist = self.resistance(dfn, skill)
        value *= 1.0 - resist
        value = int(value)
        value *= 1.0 + float(skill.get("skill_default_ratio") or 0)
        return max(value, 1)

    def hit_rate(self, att, dfn):
        """calHitRate：同属性量纲时 ≈1；miss 概率 = 1 - rate。"""
        level_a = int(att.get("level") or 1)
        level_d = int(dfn.get("level") or 1)
        const_a = self.catalog.exp_constants(level_a)
        const_d = self.catalog.exp_constants(level_d)
        x = float(att.get("hit") or 0) / const_a - float(dfn.get("dodge") or 0) / const_d
        value = 1.0 + x / (abs(x) + 1.0)
        return min(max(value, 0.0), 1.0)

    def crit_rate(self, att, dfn):
        """calBaoJiRate：暴击率 = critical/criticalMax − toughness/toughnessMax。"""
        const_a = self.catalog.exp_constants(int(att.get("level") or 1))
        const_d = self.catalog.exp_constants(int(dfn.get("level") or 1))
        rate = float(att.get("critical") or 0) / const_a \
            - float(dfn.get("toughness") or 0) / const_d
        return min(max(rate, 0.0), 1.0)

    def crit_multiplier(self, att, dfn):
        """calBaoJiDamage 倍率 m：1 + lucky/luckyMax − guardian/guardianMax（0~2）。"""
        const_a = self.catalog.exp_constants(int(att.get("level") or 1))
        const_d = self.catalog.exp_constants(int(dfn.get("level") or 1))
        value = 1.0 + float(att.get("lucky") or 0) / const_a \
            - float(dfn.get("guardian") or 0) / const_d
        return min(max(value, 0.0), 2.0)

    def expected_damage(self, att, dfn, skill):
        """rnd=.5（j=1）的普通/暴击逐条后处理，再按命中率和暴击率加权。

        客户端没有期望伤害函数；本方法仅供展示。必须先各取整再加权，不能
        在合并的浮点值上 int，否则与逐击 calDamage 的阶段顺序不同。
        """
        if not skill.get("has_damage", True):
            return 0
        phys = self.physical_damage(att, dfn, skill)
        normal = self.postprocess_damage(phys, dfn, skill)
        critical = self.postprocess_damage(phys, dfn, skill,
                                           self.crit_multiplier(att, dfn))
        hit = self.hit_rate(att, dfn)
        return hit * ((1.0 - self.crit_rate(att, dfn)) * normal
                      + self.crit_rate(att, dfn) * critical)


def _attrs(info):
    """playerInfos → 伤害公式属性 dict（嵌套 critical/toughness/lucky 缺省 0）。"""
    attrs = {
        "level": int(info.get("level") or 1),
        "atk": float(info.get("atk") or 0),
        "phyDef": float(info.get("phyDef") or 0),
        "hit": float(info.get("hit") or 0),
        "dodge": float(info.get("dodge") or 0),
        "critical": float(info.get("critical") or 0),
        "toughness": float(info.get("toughness") or 0),
        "lucky": float(info.get("lucky") or 0),
        "guardian": float(info.get("guardian") or 0),
        # 静态装备秘籍仅供明确的 1105060~62 分支读取，不推导 getCheatValue。
        "secretSkill": info.get("secretSkill") or {},
    }
    for name in DamageModel.RESISTS[1:]:
        attrs[name] = float(info.get(name) or 0)
    return attrs


class _Combatant(object):
    """战斗推演的单方状态：位置轨迹 + 血量 + 技能CD + 僵直/出招窗口。"""

    def __init__(self, track, info, catalog, seat=0):
        self.track = track
        self.info = info or {}
        self.catalog = catalog
        self.seat = seat
        self.hp = float(self.info.get("hpMax") or 0)
        self.attrs = _attrs(self.info)
        levels = {}
        for key, value in (self.info.get("skill") or {}).items():
            try:
                levels[int(key)] = int(value)
            except (TypeError, ValueError):
                continue
        self.levels = levels
        self.attack_ids = catalog.attack_ids(self.info.get("charId"))
        self.keymap = catalog.keyboard_to_skills(self.info.get("keyboard"),
                                                self.info.get("charId"))
        self.busy_until = -1
        self.stun_until = -1
        self.cd_until = {}
        self.combo_idx = 0
        self.combo_last = -10 ** 9
        self.last_skill = None

    def skill_config(self, skill_id):
        return self.catalog.get(skill_id, self.levels.get(int(skill_id), 1))


class _SkillController(object):
    """静态矩形中的 SkillControl 生命周期与 DamageControl 接触状态。

    ``end_frame`` 仅来自配置的 shootTime；shootTime=0 的动画结束时刻没有足够
    证据，控制器保持活动（不按 BUSY_TAIL_FRAMES 猜销毁）。位置仍使用攻击者
    当前位置近似，不模拟 shootSpeed、重力或实际碰撞框动画。
    """

    def __init__(self, attacker, skill, frame, count_id, reason=None):
        self.attacker = attacker
        self.skill = skill
        self.controller_id = None
        self.start_frame = frame
        self.count_id = count_id
        self.reason = reason
        self.end_frame = None
        self.destroyed = False
        if skill["shoot_time"] > 0:
            self.end_frame = frame + int(skill["shoot_time"] / FRAME_DT + 0.999999)
        self.contacts = []
        self.hit_triggered = False


class _CombatDiagnostics(object):
    """有界内存诊断；完整计数独立于最近事件环，不输出逐帧日志。"""

    def __init__(self, limit):
        self.events = deque(maxlen=limit)
        self.counts = Counter()
        self.damage_by_seat = Counter()
        self.dropped = 0
        self.sequence = 0

    @staticmethod
    def _attrs(combatant):
        return {key: combatant.attrs.get(key, 0) for key in SNAPSHOT_ATTRS}

    def record(self, shadow, attacker, target, skill, controller, outcome, **values):
        self.sequence += 1
        self.counts[outcome] += 1
        if len(self.events) == self.events.maxlen:
            self.dropped += 1
        resistance = values.pop("resistance", 0.0)
        event = {
            "sequence": self.sequence,
            "frame": shadow.last_frame,
            "outcome": outcome,  # hit / miss / no_damage（无伤害接触不是 miss）
            "attacker_seat": attacker.seat,
            "attacker_charId": attacker.info.get("charId"),
            "defender_seat": target.seat,
            "defender_charId": target.info.get("charId"),
            "skillId": skill["id"],
            "controller_id": controller.controller_id,
            "segment": skill.get("shoot_asset_link") or "root",
            "segment_shoot_frame": skill.get("shoot_frame"),
            "effective_level": skill["level"],
            "attacker_skill_level": attacker.levels.get(int(skill["id"]), 1),
            "defender_skill_level": target.levels.get(int(skill["id"]), 1),
            "attacker_attrs": self._attrs(attacker),
            "defender_attrs": self._attrs(target),
            "hit": True if outcome == "hit" else (False if outcome == "miss" else None),
            "dodge": outcome == "miss",
            "random": None,             # calDamage 命中判定缓存
            "critical_random": None,    # baojiRatio 暴击判定缓存
            "physical_random": None,    # 本次 calPhysicalDamage 抖动缓存
            "physical_base": None,
            "critical": False,
            "crit_multiplier": 1.0,
            "resistance": resistance,
            "resistance_ratio": values.pop("resistance_ratio", 0.0),
            "final_damage": 0.0,
            "target_hp": target.hp,
        }
        event.update(values)
        if outcome == "hit":
            self.damage_by_seat[attacker.seat] += event["final_damage"]
        self.events.append(event)
        return event

    def summary(self):
        return {
            "events": self.sequence,
            "retained": len(self.events),
            "dropped": self.dropped,
            "capacity": self.events.maxlen,
            "by_outcome": dict(self.counts),
            "damage_by_attacker_seat": dict(self.damage_by_seat),
        }


class BattleShadow(ShadowTracker):
    """双方按键流 → 位置 + 技能释放 + 命中伤害 + 血量/CD/僵直的完整推演。

    feed_row 语义与 ShadowTracker 一致（逐帧消费，重复/迟到帧跳过），额外在
    每个推进帧上执行技能登记与命中结算。伤害随机数走 RandChain 确定性镜像
    （每包推进 2 次 + 暴击额外推进，见 RandChain 文档），与客户端逐帧一致。
    """

    def __init__(self, arena, my_seat, player_infos, diagnostic_limit=DIAGNOSTIC_EVENT_LIMIT):
        super(BattleShadow, self).__init__(arena, my_seat)
        self.diagnostics = _CombatDiagnostics(max(0, int(diagnostic_limit)))
        self.catalog = SkillCatalog.load()
        self.damage = DamageModel(self.catalog)
        self.rand = RandChain()  # 战斗初始化 seed=1000（BattleModelManagerBase L254）
        # GoToBattleCmd：先为各玩家独立副本重建 all*，再进入 isPvP 平衡。
        player_infos = rebuild_pvp_static_attrs(player_infos)
        infos = {int(row.get("playerIdIndex")): row for row in (player_infos or [])
                 if isinstance(row, dict) and int(row.get("playerIdIndex") or 0) in (0, 1)}
        self.combatants = {
            seat: _Combatant(self.fighters[seat], infos.get(seat), self.catalog, seat)
            for seat in (0, 1)
        }
        self.pending = []  # [(激活帧, 控制器)]
        self.controllers = []  # 已激活历史（含已销毁），仅供诊断/测试
        self._active_controllers = []  # 持续参与碰撞的活动控制器
        self._next_controller_id = 1
        self._next_segment_id = 1
        self._hit_counts = {}  # (gameObject.Id, skillConfig.id, target) -> (次数, 时刻)
        self.total_damage = 0

    # -- 按键分流 -----------------------------------------------------------
    def feed_row(self, row):
        if not isinstance(row, dict):
            return
        frame = row.get("currFrame")
        if not isinstance(frame, int) or frame <= self.last_frame:
            return
        self.rand.frame_advance()  # 每包 2 个 rand=true 模拟帧 → 推进 2 次
        for op in row.get("playerOper") or []:
            if not isinstance(op, dict):
                continue
            combatant = self.combatants.get(op.get("playerIdIndex"))
            if combatant is not None:
                self._feed_keys(combatant, op.get("keys"), frame)
        gap = min(frame - self.last_frame, MAX_STEP_FRAMES)
        steps = gap if self.last_frame >= 0 else min(gap, 1)
        for _ in range(steps):
            self.last_frame += 1
            self._resolve_due(self.last_frame)
            for fighter in self.fighters.values():
                fighter.step()
        self.rows += 1

    def _feed_keys(self, combatant, keys, frame):
        for key in keys or []:
            if not isinstance(key, int) or key <= 0:
                continue
            if key >= RELEASE_OFFSET:
                combatant.track.release(key - RELEASE_OFFSET)
            elif combatant.hp > 0 and frame >= combatant.busy_until \
                    and frame >= combatant.stun_until:
                if key in combatant.keymap:
                    self._press(combatant, key, frame)
                else:
                    combatant.track.press(key, frame)

    def _press(self, combatant, key, frame):
        # 僵直/出招中一切操作键无效（ManEntity L1151 / CharEntity L2188）；死亡后无操作
        if combatant.hp <= 0:
            return
        if frame < combatant.busy_until or frame < combatant.stun_until:
            return
        skill_id = combatant.keymap.get(key)
        if skill_id is None:
            return  # 移动键等交给 FighterTrack
        if key == KEY_ATTACK:
            attacks = combatant.attack_ids
            if not attacks:
                return
            if frame - combatant.combo_last <= COMBO_WINDOW_FRAMES:
                combatant.combo_idx = (combatant.combo_idx + 1) % len(attacks)
            else:
                combatant.combo_idx = 0
            combatant.combo_last = frame
            skill_id = attacks[combatant.combo_idx]
        elif frame < combatant.cd_until.get(skill_id, -1):
            return  # pkCD 未好
        self._cast(combatant, skill_id, frame)

    def _cast(self, combatant, skill_id, frame):
        skill = combatant.skill_config(skill_id)
        combatant.busy_until = frame + skill["shoot_frame"] + BUSY_TAIL_FRAMES
        combatant.track.down.clear()      # 攻击期间移动键无效
        combatant.track.running = False
        combatant.last_skill = skill
        if skill["cd"] > 0:
            combatant.cd_until[skill_id] = frame + int(round(skill["cd"] / FRAME_DT))
        shared_id = None
        group_ids = {}
        # CharEntity.RelaseSkill：一次出招内 attackedNumShare/Group 共用计数 ID。
        # 真实样本 3113014 的根段同时显式带 group=10；不要从 share_parent
        # 擅自推导未声明的共享关系，父→子的 ID 继承只由 SkillControl 处理。
        root_segments = self.catalog.root_segments(skill_id, skill["level"])
        for segment in root_segments:
            if segment["share"]:
                if shared_id is None:
                    shared_id = self._new_count_id()
                count_id = shared_id
            elif segment["share_group"]:
                count_id = group_ids.setdefault(segment["share_group"],
                                                 self._new_count_id())
            else:
                count_id = self._new_count_id()
            self._schedule(combatant, segment, frame, count_id)

    def _new_count_id(self):
        value = self._next_controller_id
        self._next_controller_id += 1
        return value

    def _schedule(self, attacker, skill, frame, count_id=None, reason=None):
        """SkillEntity.start(shootFrame/FPS)：只排控制器，不预排伤害。"""
        if skill["hits"] <= 0:
            return
        if count_id is None:
            count_id = self._new_count_id()
        active_frame = frame + skill["shoot_frame"]
        controller = _SkillController(attacker, skill, active_frame, count_id, reason)
        controller.controller_id = self._next_segment_id
        self._next_segment_id += 1
        self.pending.append((active_frame, controller))
        self.pending.sort(key=lambda item: item[0])
        return controller

    def _normalize_child(self, parent, link):
        """SkillParam.buildFromObject：next 可换已声明子配置，next2 不换。"""
        raw = self.catalog.skills.get(str(parent["id"])) or {}
        config_id, config_raw = parent["id"], raw
        if link == "next":
            derived = self.catalog._declared_sub_id(config_raw,
                                                    parent[link].get("skillid"))
            if derived is not None:
                config_id = derived
                config_raw = self.catalog.skills.get(str(config_id)) or {}
        # 沿用父节点的静态范围近似；这是简化模型约束，不冒充 SkillParam 有
        # atkRange 字段，也不把 130px 兜底误用于真实链。
        return self.catalog._normalize(config_id, parent["level"], parent[link],
                                       inherited_range=parent["range"])

    def _release_segment(self, attacker, skill, frame, count_id=None, reason=None):
        """releaseSkillParam：零延迟子控制器可加入当前帧的激活列表。"""
        controller = self._schedule(attacker, skill, frame, count_id, reason)
        if controller is not None and controller.start_frame <= frame:
            for index, item in enumerate(self.pending):
                if item[1] is controller:
                    self.pending.pop(index)
                    self.controllers.append(controller)
                    self._active_controllers.append(controller)
                    break
        return controller

    def _child(self, controller, link, frame, reason):
        skill = controller.skill
        child = self._normalize_child(skill, link)
        # attackedNumShareParent 继承父 gameObject.Id，而不是重新生成 ID。
        count_id = controller.count_id if child["share_parent"] else self._new_count_id()
        self._release_segment(controller.attacker, child, frame, count_id, reason)

    def _trigger_links(self, controller, frame, reason):
        """SkillControl.Destroy1/toNext：命中和销毁各触发对应的一条链。"""
        hit = reason == "hit"
        for link, attacked in (("next", "attacked_next"),
                               ("next2", "attacked_next2")):
            if controller.skill.get(link) and controller.skill[attacked] == hit:
                self._child(controller, link, frame, reason)

    def _destroy(self, controller, frame):
        self._trigger_links(controller, frame, "destroy")
        # Yy.OnSkillControlBaseDestroy：skill4_1 销毁时释放停留子弹 1108041。
        if controller.skill["id"] == 1108040 and \
                controller.skill.get("shoot_asset_link") == "skill4_1":
            for segment in self.catalog.root_segments(1108041,
                                                       controller.skill["level"]):
                self._release_segment(controller.attacker, segment, frame)

    # -- 接触与命中结算 -----------------------------------------------------
    def _resolve_due(self, frame):
        # 激活与碰撞事件可继续派生同帧控制器；但由下一帧才到期的 shootTime
        # 不能在本帧提前销毁。记录激活次数，避免意外配置形成无限同帧递归。
        while self.pending and self.pending[0][0] <= frame:
            _, controller = self.pending.pop(0)
            self.controllers.append(controller)
            self._active_controllers.append(controller)
        index = 0
        activations = 0
        while index < len(self._active_controllers):
            controller = self._active_controllers[index]
            activations += 1
            if activations > 10000:
                raise RuntimeError("技能派生同帧递归超过上限")
            if controller.attacker.hp > 0:
                self._resolve_contact(controller, frame)
            if controller.end_frame is not None and frame >= controller.end_frame:
                controller.destroyed = True
                self._destroy(controller, frame)
                self._active_controllers.pop(index)
                # 销毁释放的零延迟子控制器追加到列表尾，本帧随后处理。
                continue
            index += 1

    def _overlaps(self, attacker, target, skill):
        """沿用阶段1静态 atkRange 近似；不代表实际动画框或子弹轨迹。"""
        atk_x = attacker.track.x
        rx, _, width, _ = skill["range"]
        facing = attacker.track.facing
        if facing >= 0:
            lo, hi = atk_x + rx, atk_x + rx + width
        else:
            lo, hi = atk_x - rx - width, atk_x - rx
        return target.track.x + BODY_HALF_WIDTH >= lo and \
            target.track.x - BODY_HALF_WIDTH <= hi

    def _resolve_contact(self, controller, frame):
        attacker = controller.attacker
        target = self.combatants[1 - attacker.seat]
        if target.hp <= 0 or not self._overlaps(attacker, target, controller.skill):
            return
        skill = controller.skill
        key = (controller.count_id, skill["id"], target.seat)
        count, last = self._hit_counts.get(key, (0, None))
        if count >= skill["hits"]:
            return
        # 客户端比较秒数；只在接触成立时才推进计数/接触时刻。
        seconds = frame * FRAME_DT
        if last is not None and round(seconds - last, 4) < round(skill["interval"], 4):
            return
        self._hit_counts[key] = (count + 1, seconds)
        controller.contacts.append((frame, target.seat))
        if not controller.hit_triggered:
            controller.hit_triggered = True
            self._trigger_links(controller, frame, "hit")
        if not skill.get("has_damage", True):
            self._apply_no_damage(target, skill)
            self.diagnostics.record(self, attacker, target, skill, controller, "no_damage")
        else:
            self._settle_damage(attacker, skill, controller)

    def _resolve_hit(self, attacker, skill):
        # 直接调用此兼容入口时也必须遵守 DamageControl 的接触节流，不能绕过计数。
        controller = _SkillController(attacker, skill, self.last_frame,
                                      self._new_count_id())
        controller.controller_id = self._next_segment_id
        self._next_segment_id += 1
        self._resolve_contact(controller, self.last_frame)

    def _settle_damage(self, attacker, skill, controller=None):
        target = self.combatants[1 - attacker.seat]
        if controller is None:  # 旧单元入口兼容；生产接触始终携带控制器。
            skill = dict(skill)
            skill.setdefault("shoot_time", 0.0)
            skill.setdefault("level", attacker.levels.get(int(skill["id"]), 1))
            skill.setdefault("shoot_asset_link", "root")
            controller = _SkillController(attacker, skill, self.last_frame, 0)
            controller.controller_id = self._next_segment_id
            self._next_segment_id += 1
        # calDamage 确定性掷骰（BattleModelManager L513-600）：命中读缓存 →
        # 未 miss 才推进判暴击；暴击内再次 calPhysicalDamage 时读取下一缓存。
        chain = self.rand
        hit = self.damage.hit_rate(attacker.attrs, target.attrs)
        hit_random = chain.current
        if hit < 1.0 and hit_random > hit:
            self.diagnostics.record(
                self, attacker, target, skill, controller, "miss",
                random=hit_random, hit_rate=hit)
            return  # miss：仍是一次接触，但不能触发 Stiff（客户端 L570-599 提前返回）
        crit_roll = chain.advance()
        crit_multiplier = None
        if crit_roll < self.damage.crit_rate(attacker.attrs, target.attrs):
            crit_multiplier = self.damage.crit_multiplier(attacker.attrs, target.attrs)
            # 48.11 calBaoJiDamage 内再次调用 calPhysicalDamage；普通分支只调用
            # 一次。多人 getRandom 默认读缓存，故两条分支使用不同的抖动缓存。
            chain.advance()
        damage_random = chain.current
        physical = self.damage.physical_damage(
            attacker.attrs, target.attrs, skill, damage_random)
        resistance, resistance_ratio = self.damage.resistance(target.attrs, skill)
        dmg = self.damage.postprocess_damage(
            physical, target.attrs, skill, crit_multiplier)
        target.hp = max(0.0, target.hp - dmg)
        self.diagnostics.record(
            self, attacker, target, skill, controller, "hit",
            random=hit_random, hit_rate=hit, critical_random=crit_roll,
            physical_random=damage_random, critical=crit_multiplier is not None,
            crit_multiplier=1.0 + (crit_multiplier or 0.0),
            physical_base=physical, resistance=resistance,
            resistance_ratio=resistance_ratio, final_damage=dmg,
            target_hp=target.hp)
        self.total_damage += dmg
        if skill["stiff"] > 0:
            target.stun_until = self.last_frame + int(round(skill["stiff"] / FRAME_DT))
        if target.hp <= 0:
            # 死亡后不再消费后续接触；不猜测未到期对象的销毁时刻。
            self.pending = [item for item in self.pending
                            if item[1].attacker is not target]

    def _apply_no_damage(self, target, skill):
        # hasDamage=false 不掷伤害随机，但接触计数、僵直及链触发仍执行。
        if skill["stiff"] > 0:
            target.stun_until = self.last_frame + int(round(skill["stiff"] / FRAME_DT))

    # -- 查询接口 -----------------------------------------------------------
    def _me(self):
        return self.combatants[self.my_seat]

    def _enemy(self):
        return self.combatants[1 - self.my_seat]

    def me_hp(self):
        return self._me().hp

    def enemy_hp(self):
        return self._enemy().hp

    def hp_status(self):
        """(我方血量, 我方上限, 敌方血量, 敌方上限)。"""
        me, enemy = self._me(), self._enemy()
        me_max = float(me.info.get("hpMax") or 0)
        enemy_max = float(enemy.info.get("hpMax") or 0)
        return (me.hp, me_max, enemy.hp, enemy_max)

    def enemy_stunned(self):
        return self.last_frame < self._enemy().stun_until

    def my_busy(self):
        return self.last_frame < self._me().busy_until

    def skills_ready(self):
        """我方当前不在 CD 的技能键码集合（攻击连段键 74 恒可用）。"""
        me = self._me()
        return {code for code, skill_id in me.keymap.items()
                if code != KEY_ATTACK and self.last_frame >= me.cd_until.get(skill_id, -1)}

    def has_basic_attack(self):
        return bool(self._me().attack_ids)

    def my_skill_range(self, code):
        """当前朝向的水平有效射程近似；不含受击半宽，供旧调用方兼容。"""
        me = self._me()
        skill_id = me.keymap.get(code)
        if skill_id is None:
            return 0.0
        if code == KEY_ATTACK:
            # 普攻只取 Role 的首段静态范围；没有片段证据时由择招层保守降级。
            raw = self.catalog.skills.get(str(skill_id))
            if not isinstance(raw, dict) or not raw.get("atkRange"):
                return 130.0
        choice = self.catalog.skill_choice(skill_id, me.levels.get(int(skill_id), 1),
                                           1 if self.enemy_x() >= self.me_x() else -1)
        return max(0.0, choice["range"] - BODY_HALF_WIDTH)

    def my_skill_catalog(self):
        """我方实际按键、角色与当前CD驱动的择招列表（不串座位/对手资料）。"""
        me = self._me()
        options = []
        for code, skill_id in sorted(me.keymap.items()):
            if code == KEY_ATTACK:
                continue
            level = me.levels.get(int(skill_id), 1)
            config = me.skill_config(skill_id)
            choice = self.catalog.skill_choice(
                skill_id, level, 1 if self.enemy_x() >= self.me_x() else -1)
            ready = self.last_frame >= me.cd_until.get(skill_id, -1)
            choice.update({"key": code, "id": skill_id, "name": config["name"],
                           "cd": config["cd"], "ready": ready,
                           "reason": ("CD未就绪；" if not ready else "") + choice["reason"],
                           "attack_id": me.attack_ids[0] if me.attack_ids else None,
                           "enemy_attack_id": self._enemy().attack_ids[0]
                           if self._enemy().attack_ids else None})
            options.append(choice)
        return options
