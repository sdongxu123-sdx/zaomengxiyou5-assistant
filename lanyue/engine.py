"""懒月工作台内置引擎管理端。

执行器源码、协议包、账号配置与游戏表均位于工作台自己的 ``engine/core``。
运行时不再查找、启动或写入外部原工具箱目录。账号 Cookie 不进入状态接口。
"""

from __future__ import annotations

import ast
import copy
from functools import lru_cache
import json
import os
import pprint
import re
import subprocess
import sys
import threading
from pathlib import Path

from .catalog import BOSS_KEYS, TASKS, is_count, DUNGEON_COUNTS, task_view

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_SCRIPT = Path(__file__).resolve().parent / "bridge.py"
CORE_DIR = PROJECT_ROOT / "engine" / "core"
# 仅用于开发对照；正式启动不设置此变量，始终使用随项目维护的内部引擎。
DEFAULT_APP_DIR = Path(os.environ.get("LANYUE_CORE_DIR", str(CORE_DIR)))
DEFAULT_DEPS_DIR = Path(os.environ.get("LANYUE_DEPS_DIR", str(PROJECT_ROOT / ".deps")))

# 执行默认值优先沿用内嵌工具箱的原版定义，懒月只保留自己的适配补丁。
# 不导入该模块（导入会加载工具箱 GUI），只读取顶层字面量赋值。
_TOOLBOX_RUNTIME_KEYS = frozenset("""
FLUSHOU_MODE NIGHTMARE_CARD_PAID ARENA_PAID_EXTRA_TIMES PET_ARENA_PAID_EXTRA_TIMES
FOREST_AUTO_CRYSTAL FOREST_MODE TEN_MODE NINE_MODE NIGHTMARE_SKY_TIMES
HALO_TEAM_MODE HALO_TARGET_SCORE HALO_SOLO_TIMES PET_PVE_MODE
ELITE_TARGET_END ELITE_SWEEP_ROWS ELITE_SWEEP_BUDGET
NIGHTMARE_FREE_MID NIGHTMARE_FREE_FLIP NIGHTMARE_FREE_TIMES
CLOUD_LADDER_MODE CLOUD_LADDER_MAX_ROLLS FORMULA_MODE FORMULA_RECIPE_ID
BEAST_TARGET_MID BEAST_ATTEMPTS PET_TOWER_ROUNDS ELITE_STONE_ROUNDS
GM_MODE GM_ROUNDS XTANG_MODE XLONG_MODE XBAJIE_MODE XBAILONG_MODE TOWER_FREE_ROUNDS
MANHUANG_SOLO_ROUNDS MANHUANG_MANUAL_GOAL SKY_STAGE SKY_ROUNDS MAZE_ROUNDS
ARENA_FREE_ROUNDS ARENA_FREE_MODE PET_ARENA_FREE_ROUNDS PET_ARENA_FREE_MODE
DAILY_ACCEPT_TASK DAILY_ACCEPT_LIMIT GROWTH_DAN_TASK GROWTH_DAN_MATERIAL
GROWTH_HALO_ROUNDS CELEBRATION_CLAIM_SCOPE TIME_ENERGY_ACTION
TIME_ENERGY_TARGET TIME_ENERGY_COUNT FAIRY_FEED_SCOPE FAIRY_FEED_COUNT
PET_COLLECT_POSITION PET_COLLECT_MODE FAIRY_DISPATCH_CLAIM_FIRST
""".split())

# 旧版工具箱没有这些隔离运行字段，或懒月有意使用更保守的覆盖值。
_LANYUE_RUNTIME_PATCHES = {
    "ELITE_TARGET_MID": 0,
    "ELITE_FREE_MODE": "card",
    "ELITE_FREE_TIMES": 1,
    "GROWTH_DUNGEON_TASK": "all",
    "GROWTH_DUNGEON_BATTLES": 16,
    "GROWTH_MANHUANG_TASK": "all",
    "GROWTH_MANHUANG_BATTLES": 20,
    "STAGE_OVERRIDE": {"forest": None, "ten": None, "nine": None},
    # 当期双难度活动补充的难度默认值；轮换后活动编号与掉落由配置动态核对。
    "XWUKONG_MODE": "normal",
    "XYAOYAO_MODE": "normal",
    "XYANGJIAN_MODE": "normal",
    "XSHASENG_MODE": "normal",
    "DRAGON_MODE": "normal",
    "FIGHT_GM_MODE": "normal",
    "CHRISTMAS_MODE": "normal",
    **{key.removeprefix("RUN_ACT_") + "_ROUNDS": 1 for key in BOSS_KEYS},
}

# 即使日后同步了另一版工具箱默认值，也不能改变这些免费/非付费分支。
_LANYUE_FREE_GUARDS = {
    "NIGHTMARE_CARD_PAID": False,
    "ARENA_PAID_EXTRA_TIMES": 0,
    "PET_ARENA_PAID_EXTRA_TIMES": 0,
    "FOREST_AUTO_CRYSTAL": False,
    "FOREST_MODE": "sweep",
    "TEN_MODE": "manual",
    "NINE_MODE": "manual",
    "PET_PVE_MODE": "manual",
    "HALO_TEAM_MODE": "single",
    "HALO_TARGET_SCORE": 3000,
    "HALO_SOLO_TIMES": 1,
    "CLOUD_LADDER_MODE": "claim",
    "FORMULA_MODE": "claim",
    "TIME_ENERGY_ACTION": "gift",
    "FAIRY_DISPATCH_CLAIM_FIRST": True,
}


@lru_cache(maxsize=4)
def _read_toolbox_runtime_defaults(source_text):
    tree = ast.parse(source_text, filename="daily_auto.py")
    defaults = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in _TOOLBOX_RUNTIME_KEYS:
            continue
        try:
            defaults[target.id] = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            continue
    missing = sorted(_TOOLBOX_RUNTIME_KEYS - defaults.keys())
    if missing:
        raise ValueError("内嵌工具箱执行默认值不完整：" + "、".join(missing))
    return defaults


def _toolbox_runtime_defaults(app_dir=None):
    """从随项目的内嵌工具箱源码取默认值，再叠加懒月的隔离补丁。"""
    source = Path(app_dir or DEFAULT_APP_DIR) / "daily_auto.py"
    defaults = copy.deepcopy(_read_toolbox_runtime_defaults(source.read_text(encoding="utf-8")))
    defaults.update(copy.deepcopy(_LANYUE_RUNTIME_PATCHES))
    defaults.update(_LANYUE_FREE_GUARDS)
    return defaults

# 只开放行为已逐项核对、且选项能原样表达的免费任务。新增项目均沿用
# 原工具箱的日常入口、免费保护与结果报告；没有真实账号实跑的项目仍须
# 单独验收，不能把静态核对或隔离测试当作真实游戏测试。
REAL_STARTER_PLAN = (
    "RUN_VIP_GIFT",
    "RUN_MONTHCARD_REWARD",
    "RUN_FLUSHOU",
    "RUN_DEVOTE",
    "RUN_FOREST",
)
REAL_TASK_KEYS = (
    "RUN_FUN_CARD_CAVE", "RUN_FUN_BLACK_MARKET", "RUN_FUN_MONSTER_CARD",
    "RUN_VIP_GIFT",
    "RUN_MONTHCARD_REWARD",
    "RUN_FLUSHOU",
    "RUN_SHANFA_LIKE",
    "RUN_DEVOTE",
    "RUN_APPRENTICE_LEARN",
    "RUN_APPRENTICE_TEACH",
    "RUN_STOVE",
    "RUN_FAIRY_REWARD",
    "RUN_FOREST",
    # v0.44：三项纯领奖。复用旧键但只走严格适配器，不报名、不挑战、
    # 不许愿、不购买；旧工具的吞错、重试和私有报告流程不执行。
    "RUN_ARENA_REWARD",
    "RUN_PET_ARENA_REWARD",
    "RUN_WISH_POOL_REWARD",
    "RUN_XIANJING_CLAIM",
    # v0.46：周常免费 PvE 批。旧镇妖塔和蛮荒的执行器只作协议参考，
    # 产品入口固定为独立的逐次回读适配器，不购买、不切层、不邀请队友。
    "RUN_DEMON_TOWER2",
    "RUN_MANHUANG",
    # v0.47：天树王手打与公开高通过率造梦迷宫。旧工具的本地次数、
    # 固定迷宫、低通过率降级和屯异常分支均不开放。
    "RUN_SKY",
    "RUN_FREE_MAZE",
    "RUN_RIVER_ROB",
    # v0.48：PvP 入口首先只做每周报名确认。两个旧键改走零重试适配器：
    # 只设置本周报名标志，不挑战、不布阵、不领奖、不购买。
    "RUN_ARENA_SIGNUP",
    "RUN_PET_ARENA_SIGNUP",
    # v0.49：任务册只接免费PvE成长任务或领取已达标新手奖励。旧入口
    # 的宽松回包、盲重试和本地计数分支关闭，固定策略不接世界首领任务。
    "RUN_GROWTH_ACCEPTALL",
    "RUN_NOVICE_GIFT",
    # v0.50：成长战斗只推进官方免费主线或四关单人蛮荒，逐场回读后
    # 只领对应任务的官方成长经验与物品；旧宽松、吞错分支不执行。
    "RUN_GROWTH_DUNGEON",
    "RUN_GROWTH_MANHUANG",
    # Second batch: only routines with free-only behavior and adequate
    # return-value/wallet checks in the original executor.
    "RUN_GROWTH_BUFF",
    "RUN_GROWTH_CLAIM_ONLY",
    "RUN_GROWTH_POINT",
    "RUN_WEEKEND_BUFF",
    "RUN_WEEKEND_ONLINE",
    "RUN_PERMANENT_FASHION",
    "RUN_FASHION_ONLINE",
    # v0.30：原版已经实现、且这里固定使用免费分支的副本入口。选项仍只
    # 开放实际已核验的值；不是把原版所有 RUN_* 开关直接放给真实模式。
    "RUN_WANXIANG",
    "RUN_TEN",
    "RUN_NINE_TOWER",
    "RUN_STAR_MAZE",
    # v0.32：周常 PVE。参考新版新增解锁门槛与“本次次数”选择；仅使用每周
    # 免费次数，逐次等待掉落、核对入包/周次数/点券，失败不自动重复。
    "RUN_NIGHTMARE_SKY",
    # v0.33：十绝阵单账号协议流程。独立新键，避免把旧模拟目录项误开放。
    "RUN_HALO_SOLO",
    # v0.34：万兽秘境。首通只补未通层；第6关日常可选择协议挑战或
    # 免费扫荡，二者都在适配器内逐步核对钱包和次数，不购买次数。
    "RUN_PET_PVE_FIRST",
    "RUN_PET_PVE_DAILY",
    # v0.36：独立免费精英入口，避开旧 RUN_ELITE 的日常接取/拾取/出售分支。
    "RUN_ELITE_FREE",
    "RUN_ADVANCED_ELITE",
    # v0.37：独立噩梦免费共享宝箱入口，避开旧 RUN_DEMON_TOWER 的扫荡与动态钥匙策略。
    "RUN_NIGHTMARE_FREE",
    # v0.43：精英免费翻牌与万能强化石。独立适配器保留全部奖励，
    # 不沿用旧工具的自动出售、吞异常继续或本地补计次数。
    "RUN_ELITE_STONE",
    # v0.43：GM切磋免费活动。仅普通/噩梦共享免费次数与全部活动道具入包。
    "RUN_ACT_GM",
    # v0.45：按排期开放的镜像首领。各自独立走共享严格适配器，不复用
    # 旧通用活动的宽松拾取和本地计数。
    "RUN_ACT_XTANG",
    "RUN_ACT_XLONG",
    "RUN_ACT_XBAJIE",
    "RUN_ACT_XBAILONG",
    # v0.35：当前开放的遗迹寻宝限时活动，只领已完成任务奖励，不进入挖图。
    "RUN_RELIC_TREASURE",
    # v0.39：登云梯限时活动。复用旧键，但真实模式只走独立严格适配器，
    # 默认只领已达且未领奖励，投掷仅限每日免费与格内赠送次数。
    "RUN_CLOUD_LADDER",
    # v0.40：上古丹方。复用旧键但只走独立适配器：只领已完成任务，可选
    # 按官方配比用现有材料炼制一次；不运行旧全炼、升炉、售丹。
    "RUN_ANCIENT_FORMULA",
    # v0.41：凶兽入侵。只走独立适配器，在官方当期普通主线候选里免费寻宝，
    # 只拾取本期凶兽宝箱，逐场回读活动计数；不开启宝箱或拾取普通掉落。
    "RUN_BEAST_INVASION",
    # v0.42：灵宠试炼每日六关。只走独立适配器清当前周天今日剩余；可选一次
    # 经服务器计数证实可用的免费重置，不执行旧本地记账、切层或购买分支。
    "RUN_PET_TOWER",
    # 成长之路：只领取服务器标记为可领的任务和已达标的活跃里程碑；
    # 新的适配器重新拉取任务/存档做判定，不在缺失配置时盲扫 ID。
    "RUN_LIVENESS",
    # v0.51：PvP 免费实际对战。仅已报名且仍有余量的存档，从现成推荐里
    # 选对手，逐场核对结算、次数与竞技币；付费续战、刷新与重试均关闭。
    "RUN_ARENA",
    "RUN_PET_ARENA",
    # v0.52：精英每日任务接取。只从官方白名单接取并核对每日额度，
    # 不代为战斗、领奖或购买次数。
    "RUN_ACCEPT_DAILY_TASKS",
    # v0.53：成长挑战炼丹。仅处理已有丹引配方和可核对材料，逐写回读。
    "RUN_GROWTH_DAN",
    # v0.54：成长挑战十绝阵。只用已有奖励次数补打已接取任务，
    # 逐场核对次数、进度与奖励；旧宽松链路隔离。
    "RUN_GROWTH_HALO",
    # v0.55：八部天龙。只领已达标且奖励可独立核对的单物品任务。
    "RUN_WHITE_DRAGON",
    # v0.56：服务器仍开放的盛典福利。只领已完成任务的积分和已解锁免费普通档。
    "RUN_CELEBRATION",
    # v0.57：时光之舟独立新入口。只做免费普通寻回，或已有能量补回已消耗次数。
    "RUN_TIME_ENERGY",
    # v0.58：新成长登录有礼。只领当前下一档并核对入包；旧版路由与宽松分支隔离。
    "RUN_LANDING_NEW",
    # v0.60：幻兽灵魂喂养。只给当前出战幻兽消耗已有灵魂，独立严格入口。
    "RUN_FAIRY_FEED",
    # v0.61：灵宠采集。只免费领取到期材料，不双倍、不重派。
    "RUN_PET_COLLECT",
    # 当期双难度活动与轮换活动：按最新官方配置核对活动/关卡/掉落后只打免费次数。
    "RUN_ACT_XWUKONG",
    "RUN_ACT_XYAOYAO",
    "RUN_ACT_XYANGJIAN",
    "RUN_ACT_XSHASENG",
    "RUN_ACT_DRAGON",
    "RUN_ACT_FIGHT_GM",
    "RUN_ACT_CHRISTMAS",
    # 节日登录有奖（元旦/感恩节等）：动态读取当期档位，每日只领一档。
    "RUN_THANKSGIVING_LOGIN",
    # 轮回试炼：免费逐层挑战至多13层并领取已达标的阶段奖励。
    "RUN_REBIRTH_TRIAL",
)
# 与 my_daily_execution.PREPARE / FINISH 的白名单子集保持一致。
_REAL_PREPARE = ("RUN_FLUSHOU", "RUN_GROWTH_BUFF", "RUN_WEEKEND_BUFF", "RUN_GROWTH_ACCEPTALL", "RUN_ACCEPT_DAILY_TASKS")
_REAL_FINISH = ("RUN_CELEBRATION", "RUN_WEEKEND_ONLINE", "RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE",
                "RUN_RELIC_TREASURE", "RUN_XIANJING_CLAIM", "RUN_LIVENESS")
# 组合入口与拆分入口重叠时，真实模式要求用户显式保留其中一种。
_REAL_EXCLUSIVE = (
    ("RUN_GROWTH_CLAIM_ONLY", "RUN_GROWTH_POINT", "一键领取已经包含积分档位领奖"),
    ("RUN_PERMANENT_FASHION", "RUN_FASHION_ONLINE", "永久时装一键领奖已经包含在线任务领奖"),
)
_REQUIRED_LEGACY_FILES = (
    "daily_auto.py",
    "my_daily_runner.py",
    "my_daily_execution.py",
    "my_daily_policy.py",
    "my_daily_catalog.py",
    "activity_availability.py",
)
_SECRET_PATTERNS = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [已隐藏]"),
    (re.compile(r"(?i)\b(USESSIONID|Uauth|Pauth|Xauth|Puser|SESSION|sessionid|authorization|access_token|refresh_token|accessToken|refreshToken|token)\b['\"]?(\s*[:=：]\s*)['\"]?[^\s,;\"'}]+"), r"\1\2[已隐藏]"),
    (re.compile(r"(?i)(password|passwd|cookie|密码)(\s*[:=：]\s*)\S+"), r"\1\2[已隐藏]"),
)


def redact_text(value, limit=500):
    """隐藏日志里可能被原脚本打印出来的凭据片段。"""

    text = str(value).replace("\r", "").strip()
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text[:limit]


def _mask_uid(value):
    text = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(text) >= 7:
        return f"{text[:3]}••••{text[-4:]}"
    return "已配置" if text else "未知"


class EngineUnavailable(RuntimeError):
    pass


class LegacyEngine:
    """真实执行引擎的父进程管理端。

    ``run`` 是阻塞方法，由 Workbench 的工作线程调用；事件通过 ``emit`` 推送。
    """

    engine_id = "lanyue-builtin"
    display_name = "懒月内置引擎 · 真实账号执行"

    def __init__(self, data_dir, app_dir=None, deps_dir=None, python_exe=None, bridge_script=None):
        self.root = Path(data_dir) / "engine"
        self.app_dir = Path(app_dir) if app_dir is not None else DEFAULT_APP_DIR
        self.deps_dir = Path(deps_dir) if deps_dir is not None else DEFAULT_DEPS_DIR
        self.python_exe = python_exe or self._find_python()
        self.bridge_script = Path(bridge_script) if bridge_script else BRIDGE_SCRIPT
        self._processes = {}
        self._lock = threading.RLock()

    @staticmethod
    def _find_python():
        override = os.environ.get("LANYUE_ENGINE_PYTHON")
        if override:
            return override
        executable = Path(sys.executable)
        if executable.name.lower() == "pythonw.exe":
            console = executable.with_name("python.exe")
            if console.exists():
                return str(console)
        return str(executable)

    def _read_account(self):
        """只返回可展示的账号摘要，绝不把 cookies 返回给调用方。"""

        encrypted = self.app_dir / "account.enc"
        local = self.app_dir / "account.local.json"
        if encrypted.exists():
            return None, "本机启用了加密账号文件；本版尚未接入密码输入，请先在账号来源中处理。"
        if not local.is_file():
            return None, "尚未保存本机账号（缺少 account.local.json）。"
        try:
            account = json.loads(local.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None, "本机账号文件无法读取，请检查登录状态。"
        if not isinstance(account, dict):
            return None, "本机账号格式无法识别。"
        uid, cookies = account.get("uid"), account.get("cookies")
        if not uid or not isinstance(cookies, dict) or not cookies:
            return None, "本机账号缺少登录信息，请重新登录。"
        try:
            slot = int(account.get("record_index", 0))
        except (TypeError, ValueError):
            return None, "存档槽位无效，请先检查。"
        if not 0 <= slot <= 7:
            return None, "存档槽位超出范围，请先检查。"
        try:
            profiles = len(list((self.app_dir / "accounts").glob("*.json")))
        except OSError:
            profiles = 0
        from .slot_display import slot_label
        return {"label": f"{_mask_uid(uid)} · {slot_label(slot)}", "slot": slot, "profiles": profiles}, None

    def status(self):
        issues = []
        if not self.app_dir.is_dir():
            issues.append("未找到内置执行模块目录。")
        else:
            missing = [name for name in _REQUIRED_LEGACY_FILES if not (self.app_dir / name).is_file()]
            if missing:
                issues.append("内置执行模块文件不完整：" + "、".join(missing))
        if not (self.deps_dir / "requests").is_dir() or not (self.deps_dir / "Crypto").is_dir():
            issues.append("隔离依赖不完整：缺少 requests 或 pycryptodome。")
        if not self.bridge_script.is_file():
            issues.append("工作台桥接脚本缺失。")
        if not Path(self.python_exe).is_file():
            issues.append("找不到可用的执行 Python。")
        account = None
        if self.app_dir.is_dir():
            account, issue = self._read_account()
            if issue:
                issues.append(issue)
        result = {
            "id": self.engine_id,
            "name": self.display_name,
            "ready": not issues,
            "issues": issues,
            "account": account,
            "real_tasks": list(REAL_TASK_KEYS),
            "starter_plan": list(REAL_STARTER_PLAN),
            "execution_order": {
                "prepare": list(_REAL_PREPARE),
                "finish": list(_REAL_FINISH),
            },
            "exclusive_groups": [
                {"keys": [combined, granular], "note": note}
                for combined, granular, note in _REAL_EXCLUSIVE
            ],
            "safety": ["不保存或展示账号 Cookie", "保留免费保护与请求拦截", "仅启动并终止本工作台创建的进程"],
        }
        # 只读进阶查询独立检查各自的原脚本，不把一个缺失的可选脚本误报成
        # 每日任务执行器无法启动。返回内容只含固定说明，不含命令或凭据。
        from .query_engine import ReadOnlyQueryRunner
        result["read_only_tools"] = ReadOnlyQueryRunner(self).definitions()
        from .action_engine import ControlledActionRunner
        result["controlled_actions"] = ControlledActionRunner(self).definitions(result)
        return result

    def validate(self, plan, task_options):
        """校验真实执行范围并返回写入隔离 gui_config 的覆盖项。"""

        problems = []
        unknown = [key for key in plan if key not in TASKS]
        if unknown:
            raise ValueError("任务计划中包含未知项目。")
        unsupported = [TASKS[key]["label"] for key in plan if key not in REAL_TASK_KEYS]
        if unsupported:
            preview = "、".join(unsupported[:5])
            more = f" 等 {len(unsupported)} 项" if len(unsupported) > 5 else ""
            problems.append(f"真实执行尚未接入：{preview}{more}。请改用真实执行上手组合，或切回本地演练。")
        selected = set(plan)
        for combined, granular, note in _REAL_EXCLUSIVE:
            if combined in selected and granular in selected:
                problems.append(
                    f"{TASKS[combined]['label']} 与 {TASKS[granular]['label']} 不要同时选择：{note}，保留其中一项即可。"
                )
        config = _toolbox_runtime_defaults()
        for key in plan:
            if key not in REAL_TASK_KEYS:
                continue
            options = task_options.get(key) or {}
            if key in DUNGEON_COUNTS:
                times = options.get("times", "all")
                if times != "all" and not is_count(times):
                    problems.append(TASKS[key]["label"]+"：次数请填正整数或选择全部。")
                else:
                    config[DUNGEON_COUNTS[key]] = None if times == "all" else int(times)
            if key == "RUN_FLUSHOU":
                config["FLUSHOU_MODE"] = options["mode"]
            elif key == "RUN_FAIRY_REWARD":
                claim_first = options.get("claim_first", True)
                if type(claim_first) is not bool:
                    problems.append("幻兽派遣：先领奖开关必须为布尔值。")
                else:
                    config["FAIRY_DISPATCH_CLAIM_FIRST"] = claim_first
                from engine.core.lanyue_fairy_preference_policy import from_options
                try:
                    config["FAIRY_DISPATCH_PREFERENCES"] = from_options(options)
                except ValueError as exc:
                    problems.append(str(exc))
            elif key == "RUN_FOREST":
                mode = options["mode"]
                config["FOREST_MODE"] = mode
                if mode in ("manual", "sweep"):
                    count=options.get("manual_limit" if mode=="manual" else "sweep_limit",4)
                    if type(count) is not int or not 1<=count<=2147483647:
                        problems.append("神兽森林：计划次数须为正整数。")
                    else:
                        config["FOREST_PLAN_TIMES"]=min(count,4)
                if mode == "manual":
                    stage = options.get("stage", "auto")
                    allowed = next(o for o in TASKS[key]["options"] if o["key"] == "stage")
                    if not isinstance(stage, str) or stage not in {c["value"] for c in allowed["choices"]}:
                        problems.append("神兽森林：指定关卡不在可选列表中。")
                    else:
                        config["STAGE_OVERRIDE"]["forest"] = None if stage == "auto" else int(stage)
                elif mode == "sweep" and options.get("sweep_use_all") is not True:
                    problems.append("神兽森林：原版扫荡分支只支持用完剩余免费次数，请打开「用完剩余免费次数」。")
            elif key in {"RUN_TEN", "RUN_NINE_TOWER"}:
                # 两个任务共用原版副本内核，但选项与执行开关各自独立。
                # 服务层已按目录校验；这里再次以目录中真实的服务器关卡 ID
                # 白名单复核，确保直接构造的配置也不能注入任意关卡。
                name = TASKS[key]["label"]
                stage_option = next(o for o in TASKS[key]["options"] if o["key"] == "stage")
                allowed_stages = {c["value"] for c in stage_option["choices"] if c["value"] != "auto"}
                mode = options.get("mode", "manual")
                stage = options.get("stage", "auto")
                if mode not in {"manual", "sweep"}:
                    problems.append(f"{name}：本轮做法只能是协议通关或耗能扫荡。")
                if stage != "auto" and (not isinstance(stage, str) or stage not in allowed_stages):
                    problems.append(f"{name}：所选关卡不在该任务的真实关卡列表中。")
                if mode in {"manual", "sweep"}:
                    dungeon = "ten" if key == "RUN_TEN" else "nine"
                    config["TEN_MODE" if key == "RUN_TEN" else "NINE_MODE"] = mode
                    config["STAGE_OVERRIDE"][dungeon] = (
                        None if stage == "auto" else (int(stage) if isinstance(stage, str) and stage in allowed_stages else None)
                    )
            elif key == "RUN_NIGHTMARE_SKY":
                times = options.get("times", "2")
                if times not in {"1", "2"}:
                    problems.append("噩梦天树王：本次尝试次数只能选 1 次或最多 2 次。")
                else:
                    config["NIGHTMARE_SKY_TIMES"] = int(times)
            elif key == "RUN_HALO_SOLO":
                score = options.get("score", "3000")
                attempts = options.get("attempts", "1")
                if score not in {"1000", "3000"}:
                    problems.append("十绝阵：奖励档位只能选1000分或3000分。")
                elif attempts not in {"1", "2", "3", "4", "5"}:
                    problems.append("十绝阵：本次局数只能选1至5局。")
                else:
                    config["HALO_TARGET_SCORE"] = int(score)
                    config["HALO_SOLO_TIMES"] = int(attempts)
            elif key == "RUN_PET_PVE_DAILY":
                mode = options.get("mode", "manual")
                stage = options.get("stage","auto")
                if mode not in {"manual","sweep","first","first_then_manual","first_then_sweep"} or stage not in {"auto",*(str(x) for x in range(2200101,2200107))}:
                    problems.append("万兽秘境：关卡或执行方式无效。")
                else:
                    config["PET_PVE_MODE"] = mode
                    config["PET_PVE_TARGET"] = 0 if stage=="auto" else int(stage)
            elif key == "RUN_ELITE_FREE":
                # 万能强化石只通过本次单独确认传入，不能成为旧日常方案的隐式动作。
                if options.get("mode") == "universal":
                    limit = options.get("rounds")
                    if (len(plan) != 1 or set(options) != {"mode", "rounds"}
                            or type(limit) is not int or not 1 <= limit <= 4):
                        raise ValueError("万能强化石仅限单独执行，每次 1 至 4 轮。")
                    config.update(ELITE_FREE_MODE="universal", ELITE_FREE_TIMES=limit,
                                  ELITE_TARGET_MID=0, ELITE_TARGET_END=0)
                    continue
                name = "精英副本"
                stage_option = next(o for o in task_view(key)["options"] if o["key"] == "stage")
                allowed_stages = {c["value"] for c in stage_option["choices"] if c["value"] != "auto"}
                stage = options.get("stage", "auto")
                end = options.get("end", "same")
                mode = options.get("mode", "card")
                times = options.get("times", "1")
                start_valid = stage == "auto" or (isinstance(stage, str) and stage in allowed_stages)
                end_valid = end == "same" or (isinstance(end, str) and end in allowed_stages)
                if not start_valid:
                    problems.append(name + "：所选关卡不在真实的精英副本列表中。")
                if not end_valid:
                    problems.append(name + "：目标关卡不在真实的精英副本列表中。")
                if stage == "auto" and end != "same":
                    problems.append(name + "：自动选关不能指定范围终点，请选择具体起始关卡。")
                if (start_valid and end_valid and isinstance(stage, str) and stage in allowed_stages
                        and end != "same" and isinstance(end, str) and end in allowed_stages
                        and int(end) < int(stage)):
                    problems.append(name + "：目标关卡不能早于起始关卡。")
                if mode not in {"card", "stone", "manual", "sweep"}:
                    problems.append(name + "：本轮做法只能是协议通关并免费首翻、只捡强化石并免费首翻、只协议通关或速通能量扫荡。")
                if times not in {"1", "2"}:
                    problems.append(name + "：每关只能选最多1轮或2轮。")
                if (start_valid and end_valid and mode in {"card", "stone", "manual", "sweep"}
                        and times in {"1", "2"} and not (stage == "auto" and end != "same")):
                    config["ELITE_TARGET_MID"] = int(stage) if isinstance(stage, str) and stage in allowed_stages else 0
                    config["ELITE_TARGET_END"] = int(end) if isinstance(end, str) and end in allowed_stages else 0
                    config["ELITE_FREE_MODE"] = mode
                    config["ELITE_FREE_TIMES"] = int(times)
                raw_list = options.get("sweep_list", "")
                if not isinstance(raw_list, str):
                    problems.append(name + "：逐关耗能清单必须是文本。")
                elif mode == "sweep" and raw_list.strip():
                    rows, seen, parse_ok = [], set(), True
                    parts = re.split(r"[,，;；\r\n]+", raw_list.strip())
                    for part in parts:
                        match = re.fullmatch(r"(\d{5})\s*[:：]\s*(\d+)", part.strip())
                        if match is None:
                            problems.append(name + "：逐关清单格式应为 关卡:次数（例如 30010:1,30040:2）。")
                            parse_ok = False
                            break
                        mid, count = int(match.group(1)), int(match.group(2))
                        if str(mid) not in allowed_stages:
                            problems.append(name + "：逐关清单含不支持的精英关卡 " + match.group(1) + "。")
                            parse_ok = False
                            break
                        if mid in seen:
                            problems.append(name + "：逐关清单中关卡 " + match.group(1) + " 重复。")
                            parse_ok = False
                            break
                        if count > 2:
                            problems.append(name + "：逐关清单中每关次数不能超过已核实的上限 2。")
                            parse_ok = False
                            break
                        seen.add(mid)
                        rows.append((mid, count))
                    budget = options.get("sweep_budget", 0)
                    if not rows or not any(count > 0 for _, count in rows):
                        problems.append(name + "：逐关清单至少需要一关正次数。")
                        parse_ok = False
                    if (type(budget) is not int or budget <= 0 or budget > 1000
                            or budget % 10):
                        problems.append(name + "：清单总能量预算必须是 10 至 1000 之间的整十数。")
                        parse_ok = False
                    elif parse_ok and sum(count for _, count in rows) * 10 > budget:
                        need = sum(count for _, count in rows) * 10
                        problems.append(name + "：清单总能量预算不足，至少需要 " + str(need) + " 点。")
                        parse_ok = False
                    if parse_ok:
                        config["ELITE_FREE_MODE"] = "sweep"
                        config["ELITE_SWEEP_ROWS"] = [[mid, count] for mid, count in rows]
                        config["ELITE_SWEEP_BUDGET"] = budget
            elif key == "RUN_ADVANCED_ELITE":
                stage, mode, times = options.get("stage","30810"), options.get("mode","card"), options.get("times","1")
                allowed={c["value"] for c in next(o for o in task_view(key)["options"] if o["key"]=="stage")["choices"]}
                if not isinstance(stage,str) or stage not in allowed or options.get("end","same")!="same" or mode not in ("card","stone","manual","sweep") or times not in ("all","1","2","3","4","5","6"):
                    problems.append("绝煞副本：须选择官方已核验的关卡及执行方式，次数为1至6或全部。")
                else:
                    config.update(ADVANCED_ELITE_MID=int(stage), ADVANCED_ELITE_MODE=mode,
                                  ADVANCED_ELITE_TIMES=6 if times=="all" else int(times))
            elif key == "RUN_NIGHTMARE_FREE":
                name = "噩梦副本"
                stage_option = next(o for o in task_view(key)["options"] if o["key"] == "stage")
                allowed_stages = {c["value"] for c in stage_option["choices"] if c["value"] != "auto"}
                stage = options.get("stage", "auto")
                flip = options.get("flip", "free")
                times = options.get("times", "1")
                if stage != "auto" and (not isinstance(stage, str) or stage not in allowed_stages):
                    problems.append(name + "：所选关卡不在真实的噩梦副本列表中。")
                if flip not in {"free", "none"}:
                    problems.append(name + "：翻牌做法只能是只翻首张免费牌或不翻牌。")
                if times not in {str(n) for n in range(1,100)}:
                    problems.append(name + "：每批最多99轮。")
                if (flip in {"free", "none"} and times in {str(n) for n in range(1,100)}
                        and (stage == "auto" or isinstance(stage, str) and stage in allowed_stages)):
                    config["NIGHTMARE_FREE_MID"] = int(stage) if isinstance(stage, str) and stage in allowed_stages else 0
                    config["NIGHTMARE_FREE_FLIP"] = flip
                    config["NIGHTMARE_FREE_TIMES"] = int(times)
            elif key == "RUN_CLOUD_LADDER":
                mode = options.get("mode", "claim")
                rolls = options.get("rolls", "12")
                if mode not in {"claim", "roll"}:
                    problems.append("登云梯：本轮做法只能是只领档位奖励或领奖后免费投掷。")
                if not isinstance(rolls, str) or not is_count(rolls):
                    problems.append("登云梯：本次最多免费投掷次数须为正整数。")
                if mode in {"claim", "roll"} and isinstance(rolls, str) and is_count(rolls):
                    config["CLOUD_LADDER_MODE"] = mode
                    config["CLOUD_LADDER_MAX_ROLLS"] = int(rolls)
            elif key == "RUN_ANCIENT_FORMULA":
                mode = options.get("mode", "claim")
                recipe = options.get("recipe", "auto")
                recipe_option = next(o for o in TASKS[key]["options"] if o["key"] == "recipe")
                allowed_recipes = {c["value"] for c in recipe_option["choices"]}
                if mode not in {"claim", "refine"}:
                    problems.append("上古丹方：本轮做法只能是只领已完成任务或领奖后炼制一次。")
                if not isinstance(recipe, str) or recipe not in allowed_recipes:
                    problems.append("上古丹方：所选配方不在最新官方配方列表中。")
                elif mode == "claim" and recipe != "auto":
                    problems.append("上古丹方：只领奖做法不指定炼制配方，请把配方恢复为自动。")
                if mode in {"claim", "refine"} and isinstance(recipe, str) and recipe in allowed_recipes and not (mode == "claim" and recipe != "auto"):
                    config["FORMULA_MODE"] = mode
                    config["FORMULA_RECIPE_ID"] = int(recipe) if recipe != "auto" else 0
            elif key == "RUN_BEAST_INVASION":
                name = "凶兽入侵"
                stage_option = next(o for o in TASKS[key]["options"] if o["key"] == "stage")
                allowed_stages = {c["value"] for c in stage_option["choices"] if c["value"] != "auto"}
                stage = options.get("stage", "auto")
                attempts = options.get("attempts", "6")
                stage_valid = stage == "auto" or (isinstance(stage, str) and stage in allowed_stages)
                if not stage_valid:
                    problems.append(name + "：所选关卡不在本期官方普通主线候选列表中。")
                if not isinstance(attempts, str) or not is_count(attempts):
                    problems.append(name + "：本次最多尝试场数须为正整数。")
                if stage_valid and isinstance(attempts, str) and is_count(attempts):
                    config["BEAST_TARGET_MID"] = int(stage) if isinstance(stage, str) and stage in allowed_stages else 0
                    config["BEAST_ATTEMPTS"] = int(attempts)
            elif key == "RUN_PET_TOWER":
                rounds = options.get("rounds", "2")
                if rounds not in {"1", "2"}:
                    problems.append("灵宠试炼：本轮做法只能是今日剩余或加一次经核实的免费重置。")
                else:
                    config["PET_TOWER_ROUNDS"] = int(rounds)
            elif key == "RUN_ELITE_STONE":
                rounds = options.get("rounds", "4")
                if not isinstance(rounds, str) or rounds not in {str(i) for i in range(1, 5)}:
                    problems.append("精英翻牌：本次最多免费翻牌次数只能选1至4次。")
                else:
                    config["ELITE_STONE_ROUNDS"] = int(rounds)
            elif key == "RUN_ACT_GM":
                difficulty = options.get("difficulty", "normal")
                rounds = options.get("rounds", "2")
                if difficulty not in {"normal", "hard"}:
                    problems.append("GM切磋：难度只能选普通或噩梦。")
                if not isinstance(rounds, str) or rounds not in {"1", "2"}:
                    problems.append("GM切磋：本次最多挑战场数只能选1至2场。")
                if difficulty in {"normal", "hard"} and isinstance(rounds, str) and rounds in {"1", "2"}:
                    config["GM_MODE"] = difficulty
                    config["GM_ROUNDS"] = int(rounds)
            elif key in {
                "RUN_ACT_XTANG", "RUN_ACT_XLONG", "RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG",
                "RUN_ACT_XWUKONG", "RUN_ACT_XYAOYAO", "RUN_ACT_XYANGJIAN", "RUN_ACT_XSHASENG",
                "RUN_ACT_DRAGON", "RUN_ACT_FIGHT_GM", "RUN_ACT_CHRISTMAS",
            }:
                title = TASKS[key]["label"].split(" · ")[0]
                difficulty = options.get("difficulty", "normal")
                if difficulty not in {"normal", "hard"}:
                    problems.append(title + "：难度只能选普通或噩梦。")
                else:
                    config[key.removeprefix("RUN_ACT_") + "_MODE"] = difficulty
                rounds = options.get("rounds", "1")
                if not is_count(rounds):
                    problems.append(title + "：挑战次数请填正整数。")
                else:
                    config[key.removeprefix("RUN_ACT_") + "_ROUNDS"] = int(rounds)
            elif key in {"RUN_DEMON_TOWER2", "RUN_MANHUANG"}:
                if key == "RUN_DEMON_TOWER2":
                    layer = options.get("layer","best")
                    if not isinstance(layer,str) or layer not in {"best","current",*(str(i) for i in range(1,17))}:
                        problems.append("镇妖塔：请选择已解锁的层段。")
                    else:
                        config["TOWER_LAYER"] = layer
                if key == "RUN_MANHUANG":
                    goal = options.get("goal", "auto")
                    if not isinstance(goal, str) or goal not in {"auto", *(str(i) for i in range(1410101,1410114))}:
                        problems.append("蛮荒：请选择有效关卡。")
                    elif goal != "auto":
                        config["MANHUANG_MANUAL_GOAL"] = int(goal)
                rounds = options.get("rounds", "1")
                if not isinstance(rounds, str) or rounds not in {str(i) for i in range(1, 6)}:
                    name = "镇妖塔" if key == "RUN_DEMON_TOWER2" else "蛮荒"
                    problems.append(name + "：本次最多挑战轮数只能选1至5轮。")
                else:
                    config["TOWER_FREE_ROUNDS" if key == "RUN_DEMON_TOWER2" else "MANHUANG_SOLO_ROUNDS"] = int(rounds)
            elif key == "RUN_SKY":
                stage, rounds = options.get("stage", "auto"), options.get("rounds", "1")
                if not isinstance(stage, str) or stage not in {"auto", "700101", "700201", "700301"}:
                    problems.append("天树王：所选档位不在官方三档列表中。")
                if not isinstance(rounds, str) or rounds not in {"1", "2"}:
                    problems.append("天树王：本次最多免费挑战次数只能选1或2次。")
                if isinstance(stage, str) and stage in {"auto", "700101", "700201", "700301"} and isinstance(rounds, str) and rounds in {"1", "2"}:
                    config["SKY_STAGE"] = stage
                    config["SKY_ROUNDS"] = int(rounds)
            elif key == "RUN_RIVER_ROB":
                from .catalog import normalize_options
                river = normalize_options(key, options)
                if river["rounds"] not in ("1","2","3","4"):
                    problems.append("通天河：最多抢船 4 次。")
                config["RIVER_PLAN"] = river
            elif key=="RUN_REBIRTH_TRIAL":
                mode=options.get("mode","run_claim")
                layer=options.get("target_layer","")
                wait=options.get("wait",10)
                if isinstance(wait,str) and wait.isascii() and wait.isdecimal() and len(wait)<=3:
                    wait=int(wait)
                if mode not in ("run_claim","run_only","claim_only") or (mode!="claim_only" and layer not in tuple(map(str,range(1,100)))) or (mode=="claim_only" and layer not in ("",*map(str,range(1,100)))) or type(wait) is not int or not 0<=wait<=174:
                    problems.append("轮回试炼：执行方式、目标层数或等待无效。")
                else:
                    config.update(REBIRTH_TRIAL_MODE=mode,REBIRTH_TRIAL_MAX_LAYER=int(layer) if layer else None,REBIRTH_TRIAL_WAIT=int(wait))
            elif key=="RUN_THANKSGIVING_LOGIN":
                if options.get("mode","claim") not in ("claim","preview"):
                    problems.append("节日登录：请选择领取或预览。")
                config["LANDING_PREVIEW"]=options.get("mode")=="preview"
            elif key == "RUN_STAR_MAZE":
                if options.get("mode","explore") not in ("explore","claim"):
                    problems.append("星斗幻境：请选择探索或补领。")
                config["STAR_CLAIM_ONLY"] = options.get("mode")=="claim"
            elif key == "RUN_FREE_MAZE":
                if options.get("action","auto") not in ("auto","play","claim") or options.get("rank","rate") not in ("rate","popular"):
                    problems.append("造梦迷宫：选图或领奖方式不正确。")
                config["MAZE_ACTION"] = options.get("action","auto")
                config["MAZE_RANK"] = options.get("rank","rate")
                rounds = options.get("rounds", "3")
                if not isinstance(rounds,str) or not is_count(rounds) or not 1<=int(rounds)<=99:
                    problems.append("造梦迷宫：单批挑战次数为1至99次，非游戏每日上限。")
                else:
                    config["MAZE_ROUNDS"] = int(rounds)
            elif key in {"RUN_GROWTH_DUNGEON", "RUN_GROWTH_MANHUANG"}:
                main = key == "RUN_GROWTH_DUNGEON"
                label = "成长主线" if main else "成长蛮荒"
                ids = ({str(i) for i in range(831001, 831017)} if main
                       else {str(i) for i in range(831035, 831039)})
                allowed_battles = {str(i) for i in range(1, 17 if main else 21)}
                task = options.get("task", "all")
                battles = options.get("battles", "16" if main else "20")
                if not isinstance(task, str) or task not in ids | {"all"}:
                    problems.append(label + "：所选任务不在对应的官方免费战斗任务列表中。")
                if not isinstance(battles, str) or battles not in allowed_battles:
                    problems.append(label + "：本次最多通关场数不在允许档位内。")
                if (isinstance(task, str) and task in ids | {"all"}
                        and isinstance(battles, str) and battles in allowed_battles):
                    prefix = "GROWTH_DUNGEON_" if main else "GROWTH_MANHUANG_"
                    config[prefix + "TASK"] = task
                    config[prefix + "BATTLES"] = int(battles)
            elif key in {"RUN_ARENA", "RUN_PET_ARENA"}:
                label = "竞技场" if key == "RUN_ARENA" else "斗宠大会"
                rounds = options.get("rounds", "all")
                opponent = options.get("opponent", "lowest")
                if not isinstance(rounds, str) or rounds not in ({"all"} | {str(i) for i in range(1,11)}):
                    problems.append(label + "：本次免费对战次数只能选全部剩余或1 至 10 场。")
                if not isinstance(opponent, str) or opponent not in {"lowest", "highest", "first"}:
                    problems.append(label + "：对手选择方式不在允许的推荐策略内。")
                if isinstance(rounds, str) and rounds in ({"all"} | {str(i) for i in range(1,11)}) and isinstance(opponent, str) and opponent in {"lowest", "highest", "first"}:
                    prefix = "ARENA_FREE_" if key == "RUN_ARENA" else "PET_ARENA_FREE_"
                    config[prefix + "ROUNDS"] = 0 if rounds == "all" else int(rounds)
                    config[prefix + "MODE"] = opponent
            elif key == "RUN_ACCEPT_DAILY_TASKS":
                task, count = options.get("task", "all"), options.get("count", "all")
                ids = {str(i) for i in range(3001, 3078)}
                if not isinstance(task, str) or task not in ids | {"all", "custom"}:
                    problems.append("精英每日任务：所选任务不在官方77项精英日常白名单内。")
                picked = options.get("tasks", [])
                if task == "custom":
                    # Keep selection order, reject anything outside the official
                    # elite daily whitelist, and allow the server to cap the
                    # actual count by the account's VIP quota and remaining uses.
                    if (not isinstance(picked, list) or not picked
                            or any(not isinstance(value, str) or value not in ids for value in picked)
                            or len(set(picked)) != len(picked)):
                        problems.append("精英每日任务：自选模式需勾选至少1项且仅能选官方77项，不可重复。")
                if not isinstance(count, str) or count not in {"all", "1", "2", "3", "4", "5"}:
                    problems.append("精英每日任务：本次最多接取次数只能选全部剩余或1至5项。")
                if (isinstance(task, str) and task in ids | {"all", "custom"}
                        and (task != "custom" or (isinstance(picked, list) and len(picked) > 0 and len(set(picked)) == len(picked) and all(isinstance(value, str) and value in ids for value in picked)))
                        and isinstance(count, str) and count in {"all", "1", "2", "3", "4", "5"}):
                    config["DAILY_ACCEPT_TASK"] = picked if task == "custom" else task
                    config["DAILY_ACCEPT_LIMIT"] = 0 if count == "all" else int(count)
            elif key == "RUN_GROWTH_DAN":
                task, material = options.get("task", "all"), options.get("material", "exchange")
                ids = {str(i) for i in range(831039, 831048)}
                if not isinstance(task, str) or task not in ids | {"all"}:
                    problems.append("成长炼丹：所选任务不在官方九项炼丹任务中。")
                if not isinstance(material, str) or material not in {"exchange", "held"}:
                    problems.append("成长炼丹：材料策略只能选置换已有高阶材料或只用已有材料。")
                if (isinstance(task, str) and task in ids | {"all"}
                        and isinstance(material, str) and material in {"exchange", "held"}):
                    config["GROWTH_DAN_TASK"] = task
                    config["GROWTH_DAN_MATERIAL"] = material
            elif key == "RUN_GROWTH_HALO":
                rounds = options.get("rounds", "all")
                if not isinstance(rounds, str) or rounds not in {"all", "1", "2", "3", "4", "5"}:
                    problems.append("成长十绝阵：本次最多场数只能选全部可用奖励次数或1 至 5 场。")
                else:
                    config["GROWTH_HALO_ROUNDS"] = 0 if rounds == "all" else int(rounds)
            elif key == "RUN_WISH_POOL_REWARD":
                mode=options.get("mode","claim")
                count=options.get("wish_count","1")
                if mode not in ("claim","ranked","random") or count not in ("1","max"):
                    problems.append("许愿池：执行方式或许愿次数无效。")
                else:
                    config["WISH_POOL_DAILY_MODE"]=mode
                    config["WISH_POOL_DAILY_COUNT"]=count if mode!="claim" else "1"
            elif key == "RUN_CELEBRATION":
                scope = options.get("scope", "all")
                if not isinstance(scope, str) or scope not in {"all", "tasks", "levels"}:
                    problems.append("盛典福利：领取范围只能选全部免费可领、只领任务或只领免费普通档。")
                else:
                    config["CELEBRATION_CLAIM_SCOPE"] = scope
            elif key == "RUN_TIME_ENERGY":
                action = options.get("action", "gift")
                if not isinstance(action, str) or action not in {"gift", "exchange"}:
                    problems.append("时光之舟：本次操作只能选免费普通寻回或能量补回已消耗次数。")
                else:
                    config["TIME_ENERGY_ACTION"] = action
                if action == "exchange":
                    target = options.get("target", "auto")
                    if not isinstance(target, str) or target not in {"auto", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11"}:
                        problems.append("时光之舟：补回项目只能选自动或官方 TimeEnergy 表中的项目。")
                    else:
                        config["TIME_ENERGY_TARGET"] = target
                    count = options.get("count", "all")
                    if not isinstance(count, str) or (count != "all" and (not is_count(count) or int(count)>15)):
                        problems.append("时光之舟：补回上限只能选全部安全次数或正整数。")
                    else:
                        config["TIME_ENERGY_COUNT"] = count
            elif key == "RUN_FAIRY_FEED":
                scope, count = options.get("scope", "both"), options.get("count", "all")
                if not isinstance(scope, str) or scope not in {"both", "main", "secondary"}:
                    problems.append("幻兽灵魂喂养：范围只能选主副角色、仅主角色或仅副角色。")
                if not isinstance(count, str) or count != "all" and not is_count(count):
                    problems.append("幻兽灵魂喂养：每个角色最多喂养次数只能选全部或正整数。")
                if (isinstance(scope, str) and scope in {"both", "main", "secondary"}
                        and isinstance(count, str) and (count == "all" or is_count(count))):
                    config["FAIRY_FEED_SCOPE"] = scope
                    config["FAIRY_FEED_COUNT"] = count
            elif key == "RUN_PET_COLLECT":
                position = options.get("position", "all")
                if not isinstance(position, str) or position not in {"all", "1", "2", "3"}:
                    problems.append("灵宠采集：领取档位只能选全部到期档位或仅档位1、2、3。")
                else:
                    config["PET_COLLECT_POSITION"] = position
                mode = options.get("mode", "claim")
                if not isinstance(mode, str) or mode not in {"claim", "renew"}:
                    problems.append("灵宠采集：执行方式只能选择仅领取奖励或领取后继续采集。")
                else:
                    config["PET_COLLECT_MODE"] = mode
            elif key == "RUN_FUN_CARD_CAVE":
                mode = options.get("mode", "recommend")
                times = options.get("times", "5")
                wait = options.get("wait", 2)
                code = options.get("code", "")
                if not isinstance(mode, str) or mode not in {"recommend", "specified"}:
                    problems.append("藏宝洞：对手选择只能是推荐最高守备或指定挑战码。")
                if not isinstance(times, str) or times not in {"1", "2", "3", "4", "5"}:
                    problems.append("藏宝洞：本次最多只能选择一至五局。")
                if type(wait) is not int or not 0 <= wait <= 3600:
                    problems.append("藏宝洞：结算间隔须为 0 至 3600 的整数秒。")
                if mode == "specified" and not (
                        isinstance(code, str) and re.fullmatch(r"\d+_r\d+_\d+", code)):
                    problems.append("藏宝洞：指定挑战码格式应为 UID_r编号_展位编号。")
        if problems:
            raise ValueError("\n".join(problems))
        return config

    def execution_order(self, plan):
        """按原批量执行器的 PREPARE → 普通项 → FINISH 顺序执行。"""

        keys = list(dict.fromkeys(plan))
        present = set(keys)
        front = [key for key in _REAL_PREPARE if key in present]
        back = [key for key in _REAL_FINISH if key in present]
        pinned = set(front) | set(back)
        return front + [key for key in keys if key not in pinned] + back

    def _prepare_run(self, run_id, plan, task_options, config):
        if "RUN_ELITE_STONE" in plan:
            raise ValueError("翻牌已并入精英副本，请重新选择精英副本的通关方式。")
        if "RUN_TIME_ENERGY" in plan and config.get("TIME_ENERGY_ACTION") != "gift":
            raise ValueError("日常不自动兑换，请改为免费寻回或移出今日任务")
        run_dir = self.root / "runs" / run_id
        reports_dir = self.root / "reports" / run_id
        runtime_dir = run_dir / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        reports_dir.mkdir(parents=True, exist_ok=True)
        # 只包含我们核对过的免费策略，不读取或复制原 gui_config.py。
        config_text = "# 懒月工作台隔离运行配置；仅本次运行有效。\n" + pprint.pformat(config, width=100, sort_dicts=True)
        # daily_auto imports uppercase module attributes. A bare dict is
        # evaluated then discarded. Export only validated literal overrides.
        import ast
        if not config or any(not isinstance(k, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", k)
                             or k == "RECORD_INDEX" for k in config):
            raise ValueError("运行配置键异常，已停止")
        if ast.literal_eval(config_text) != config:
            raise ValueError("运行配置与保存方案不一致，已停止")
        config_text = config_text.replace("\n", "\n_settings = ", 1) + "\nglobals().update(_settings)"
        (runtime_dir / "gui_config.py").write_text(config_text + "\n", encoding="utf-8")
        request = {
            "schema": 1,
            "run_id": run_id,
            "app_dir": str(self.app_dir),
            "reports_dir": str(reports_dir),
            "runtime_dir": str(runtime_dir),
            "keys": list(plan),
            "task_options": task_options,
        }
        request_path = run_dir / "request.json"
        request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        return request_path

    def run(self, run_id, plan, task_options, emit, cancel, *, purchase=None, secondary_password=""):
        if cancel.is_set():
            emit({"type": "finished", "report": {"status": "stopped", "tasks": [], "unexecuted": []}})
            return
        try:
            config = self.validate(plan, task_options)
            request_path = self._prepare_run(run_id, plan, task_options, config)
        except Exception as exc:
            emit({"type": "failed", "code": "invalid_plan", "message": redact_text(exc)})
            return

        if cancel.is_set():
            emit({"type": "finished", "report": {"status": "stopped", "tasks": [], "unexecuted": list(plan)}})
            return
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env.pop("PYTHONPATH", None)
        env["LANYUE_STOP_FILE"]=str((request_path.parent/"stop.request").resolve())
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        command = [self.python_exe, "-u", str(self.bridge_script), str(request_path)]
        if purchase:
            command.append("--confirmed-quota")
        try:
            process = subprocess.Popen(
                command,
                cwd=str(request_path.parent / "runtime"),
                env=env,
                stdin=subprocess.PIPE if purchase else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except OSError as exc:
            emit({"type": "failed", "code": "launch_failed", "message": "无法启动真实执行进程：" + redact_text(exc)})
            return
        with self._lock:
            self._processes[run_id] = process
        exited = threading.Event()
        # Independently of the HTTP response and stdout (which can block),
        # watch the per-run cancellation event. This also closes the race
        # where a stop was requested during preparation or Popen startup.
        def stop_watchdog():
            while not exited.wait(.05):
                if not cancel.is_set():
                    continue
                try:
                    graceful = self.request_stop(run_id)
                except OSError:
                    graceful = False
                if graceful and exited.wait(5):
                    return
                self.stop(run_id)
                return
        threading.Thread(target=stop_watchdog, name=f"lanyue-cancel-{run_id}", daemon=True).start()
        finished = False
        saw_hello = False
        try:
            if purchase:
                with process.stdin as pipe:
                    if not cancel.is_set():
                        pipe.write(json.dumps({**purchase, **({"_secondary": secondary_password} if secondary_password else {})})+"\n")
            assert process.stdout is not None
            for raw_line in process.stdout:
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                if not line.startswith("@@LANYUE@@"):
                    # 子进程在接管 stdout 前的原生错误；只作为脱敏诊断。
                    emit({"type": "log", "text": redact_text(line)})
                    continue
                try:
                    event = json.loads(line[len("@@LANYUE@@"):])
                except json.JSONDecodeError:
                    emit({"type": "log", "text": "执行器返回了无法解析的事件。"})
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("type")
                if kind == "hello":
                    saw_hello = True
                elif kind == "quota":
                    if (event.get("key") not in BOSS_KEYS | {"RUN_NIGHTMARE_FREE","RUN_MANHUANG","RUN_ARENA","RUN_PET_ARENA","RUN_DEMON_TOWER2","RUN_WANXIANG","RUN_FOREST","RUN_NIGHTMARE_SKY","RUN_HALO_SOLO","RUN_FAIRY_REWARD"}
                            or type(event.get("missing")) is not int or not 1 <= event["missing"] <= 99
                            or any(v is not None and (type(v) is not int or v < 0) for v in (event.get("price"),event.get("balance")))):
                        continue
                    event = {k:event.get(k) for k in ("type","key","missing","price","balance","actor","stamp")}
                elif kind == "xianjing_title":
                    title=event.get("title")
                    if title not in ("斗战胜佛","旃檀功德佛","瞬影天龙","显圣真君","净坛使者","金身罗汉","八部天龙","九尾圣狐","仙晶任务"):continue
                    event={"type":"xianjing_title","title":title}
                elif kind == "log":
                    event = {"type": "log", "text": redact_text(event.get("text", ""))}
                elif kind == "report":
                    report = self._clean_report(event.get("report"))
                    if report is not None:
                        event = {"type": "report", "report": report}
                    else:
                        continue
                elif kind == "finished":
                    report = self._clean_report(event.get("report")) or {"status": "complete_with_failures", "tasks": [], "unexecuted": []}
                    event = {"type": "finished", "report": report}
                    finished = True
                elif kind == "failed":
                    finished = True
                    event = {"type": "failed", "code": str(event.get("code", "engine_error"))[:60], "message": redact_text(event.get("message", "真实执行器未能启动。"))}
                else:
                    continue
                emit(event)
            returncode = process.wait()
            if cancel.is_set() and not finished:
                emit({"type": "failed", "code":"stop_timeout","message":"停止时未收到最终回执，请核对进度，不要重复提交。"})
            elif not finished:
                if returncode and not saw_hello:
                    message = "真实执行器异常退出，未建立执行通道。"
                elif returncode:
                    message = f"真实执行器异常退出（退出码 {returncode}），本轮结果以日志为准。"
                else:
                    message = "真实执行器未返回完整汇总，本轮结果以日志为准。"
                emit({"type": "failed", "code": "engine_exited", "message": message})
        except Exception as exc:
            emit({"type": "failed", "code": "engine_io", "message": "真实执行通道异常：" + redact_text(exc)})
        finally:
            exited.set()
            if process.poll() is None:
                self._terminate(process)
            with self._lock:
                self._processes.pop(run_id, None)
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass

    @staticmethod
    def _clean_report(report):
        if not isinstance(report, dict):
            return None
        rows = []
        for item in report.get("tasks") or []:
            if not isinstance(item, dict):
                continue
            rows.append({
                "key": str(item.get("key", ""))[:100],
                "status": str(item.get("status", ""))[:30],
                "message": redact_text(item.get("message", ""), 400),
            })
        return {
            "status": str(report.get("status", "running"))[:40],
            "tasks": rows,
            "unexecuted": [str(k)[:100] for k in report.get("unexecuted") or []][:200],
        }

    def request_stop(self, run_id):
        path=self.root/"runs"/run_id/"stop.request"
        if not path.parent.is_dir():
            return False
        path.touch()
        ready = path.with_name("stop.ready").is_file()
        # The run-owned watchdog handles a bounded fallback if the child
        # is sleeping or blocked in the transport. No detached 90s timer.
        return ready

    def stop(self, run_id):
        with self._lock:
            process = self._processes.get(run_id)
        if process is not None and process.poll() is None:
            self._terminate(process)

    @staticmethod
    def _terminate(process):
        try:
            process.terminate()
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except Exception:
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=2)
            except Exception:
                pass
