"""原工具箱进阶只读查询的受控子进程适配。

这里只允许固定白名单只读查询，不接受前端传入的命令或参数。每次调用原脚本的
“查询”分支，不调用领取、使用、挑战或写入报告的函数；原始 stdout 不进入
工作台状态，只保留按字段白名单整理的摘要。
"""

from __future__ import annotations

import html
import copy
import json
import math
import os
import re
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .engine import redact_text
from . import station
from .game_panels import PANELS, PANEL_IDS, normalize as normalize_panel
from .slot_display import display_slot, slot_label


REFERENCE_PVP_TARGET = 3


class ReadOnlyQueryError(RuntimeError):
    """适合直接展示给用户的、已脱敏的查询错误。"""


DEFINITIONS = (
    {
        "id": "wish_pool",
        "label": "本期许愿池",
        "eyebrow": "活动进度 · 只读",
        "description": "读取当前期数、已参与池位与可补许目标。",
        "boundary": "只用 --query；不指定许愿方式、不发送许愿请求。",
        "script": "wish_pool_modes.py",
        "marker": "__WISH_POOL_STATE__",
    },
    {
        "id": "time_crystal",
        "label": "时光水晶与能量",
        "eyebrow": "时光之舟 · 只读",
        "description": "读取背包持有的时光水晶、时光之舟能量、神兽森林速通能量与相关余额。",
        "boundary": "不带 --use 或密码；不消耗、不购买、不兑换次数。",
        "script": "time_crystal.py",
        "marker": "__TIME_CRYSTAL_STATE__",
    },
    {
        "id": "time_energy_exchange",
        "label": "时光能量兑换额度",
        "eyebrow": "时光之舟 · 只读",
        "description": "读取当前存档的时光能量，以及挑战福星、神兽森林等 11 项兑换的耗能、周剩余额度和目标状态。",
        "boundary": "只带原版 --slot（本机存档）与 --status；不传 --energy-id、--times、--run-after 或 --cave-plan，不兑换、不执行副本。",
        "script": "time_energy.py",
        "marker": None,
    },
    {
        "id": "elite_stone_status",
        "label": "万能强化石今日进度与库存",
        "eyebrow": "精英副本 · 只读",
        "description": "分别读取今日精英免费翻牌的强化石获取进度与背包当前库存。",
        "boundary": "只带 --status；原脚本不带此参数会进入刷图、结算、翻牌和出售路径，本适配固定只读，不传 --wait 或任何其它参数。",
        "script": "elite_stone_tool.py",
        "marker": None,
    },
    {
        "id": "black_market_status",
        "label": "黑市行情、余额与今日刷新额度",
        "eyebrow": "黑市 · 严格只读",
        "description": "读取当前存档的灵魂、点券、元宝、VIP 免费刷新计数，以及官方配置内的黑市商品、价格、限购标记和持有量。",
        "boundary": "只调用固定 --status；不购买、不免费刷新、不付费刷新、不出售或使用物品。点券商品仅展示；存档未返回的计数保持未知。",
        "script": "lanyue_black_market_runner.py",
        "marker": "__LANYUE_BLACK_MARKET__",
    },
    {
        "id": "mail_list",
        "label": "邮件收件清单",
        "eyebrow": "邮件 · 只读",
        "description": "查看邮件标题、发件人和到期时间。",
        "boundary": "不带 --claim；不领取附件、不删除邮件，也不展示邮件正文。",
        "script": "mail_center.py",
        "marker": "__MAIL_STATE__",
    },
    {
        "id": "cave_progress",
        "label": "藏宝洞 · 每日挑战",
        "eyebrow": "藏宝洞 · 进度",
        "description": "每日目标 5 次，查看今天还差几次及背包乾金玉数量。",
        "boundary": "只读取今日进度，挑战请在游戏内完成。",
        "script": "lanyue_cave_progress.py",
        "marker": "__CAVE_PROGRESS__",
    },
    {
        "id": "bag_warehouse",
        "label": "背包与仓库存量",
        "eyebrow": "资产盘点 · 只读",
        "description": "查看三处容量，按位置、物品名称筛选已返回的明细；仅当存档明确返回时标注锁定。",
        "boundary": "无参启动；不传 --sell、--sell-rune 或存取参数，不移动、不出售、不读取二级密码。存档未返回的锁定状态显示未知，不视为未加锁。",
        "script": "bag_warehouse.py",
        "marker": "__BAG_STATE__",
    },
    {
        "id": "fairy_dispatch",
        "label": "幻兽派遣 · 档位与今日配额",
        "eyebrow": "幻兽试炼 · 只读",
        "description": "读取三个派遣档位的任务、查询时剩余时间、已派幻兽、可领取标记及今日免费刷新、派遣配额。",
        "boundary": "内置无参只读适配器，只调用原版状态读取后断开；不刷新、不派遣、不召回、不立即完成、不领奖、不购买次数。自动配对仅是本地候选提示。",
        "script": "lanyue_fairy_dispatch_status.py",
        "marker": "__FAIRY_DISPATCH_STATE__",
    },
    {
        "id": "fairy_feed",
        "label": "幻兽与喂养配额",
        "eyebrow": "幻兽养成 · 只读",
        "description": "读取持有幻兽、等级、所在位置与主副角色今日喂养额度。",
        "boundary": "无参启动；不加 --feed 或 --apply，不喂养、不消耗灵魂或妖元。",
        "script": "fairy_feed_run.py",
        "marker": "__FAIRY_FEED_STATE__",
    },
    {
        "id": "pet_collect_status",
        "label": "灵宠采集 · 三档工位",
        "eyebrow": "灵宠采集 · 只读",
        "description": "读取三个灵宠采集工位的空档、采集中、可领取或已领取状态、材料、时长档位、宠物与查询时剩余时间。",
        "boundary": "内置无参只读适配器，仅进入本机存档读取 collectData 后断开；按服务器下发时间分类。不领取、不双倍领取、不点券必得、不重派、不召回、不立即完成、不抽妖王帖、不购买限购商品。",
        "script": "lanyue_pet_collect_status.py",
        "marker": "__PET_COLLECT_STATE__",
    },
    {
        "id": "wash_free",
        "label": "免费洗练额度",
        "eyebrow": "装备洗练 · 只读",
        "description": "读取五类系统的免费洗练次数、材料与可洗对象数量。",
        "boundary": "无参启动；不加 --apply、--all-free、密码或目标，不洗练、不消耗材料或点券。",
        "script": "wash_run.py",
        "marker": "__WASH_FREE_STATE__",
    },
    {
        "id": "rebirth_trial",
        "label": "轮回试炼进度",
        "eyebrow": "轮回试炼 · 只读",
        "description": "读取服务器当前层数、累计总分、参考战力与投票状态。",
        "boundary": "只用 --action query；不开启挑战、不结算、不领取阶段奖励。",
        "script": "rebirth_trial.py",
        "marker": "__REBIRTH_STATE__",
    },
    {
        "id": "relic_explore",
        "label": "遗迹节点与残页",
        "eyebrow": "遗迹寻宝 · 只读",
        "description": "读取当期节点的解锁、已探索状态、奖励与持有藏宝图残页。",
        "boundary": "只用 --action query；不指定节点或期次，不开始寻宝、不结算、不领奖。",
        "script": "relic_explore.py",
        "marker": "__RELIC_EXPLORE_STATE__",
    },
    {
        "id": "stove_recipes",
        "label": "炼丹炉配方与材料",
        "eyebrow": "炼丹炉 · 只读",
        "description": "读取服务器炼丹炉等级、炉经验，以及已解锁配方的材料持有量和缺口。",
        "boundary": "无参启动；不传 --compose-id、账号或槽位，不炼制、不提交配方、不消耗材料或点券。",
        "script": "stove_tool.py",
        "marker": "__STOVE_STATE__",
    },
    {
        "id": "material_exchange",
        "label": "可置换装备与材料",
        "eyebrow": "材料置换 · 只读",
        "description": "盘点可向同组低阶置换的防具、头盔、武器、木矿布与进阶材料，并读取点券与灵魂余额。",
        "boundary": "无参启动；不传 --source、--target 或 --count，不发送置换请求、不扣材料或货币。",
        "script": "material_exchange.py",
        "marker": "__MATERIAL_EXCHANGE_STATE__",
    },
    {
        "id": "fashion_online",
        "label": "永久时装在线进度",
        "eyebrow": "在线任务 · 只读",
        "description": "读取永久时装在线任务的本日目标、服务器已存秒数、任务标记与活动窗口。",
        "boundary": "只带 --action query；不等待、不提交任务、不领取奖励，不把本次会话估算或连接时长写成到账进度。",
        "script": "fashion_online.py",
        "marker": "__FASHION_ONLINE_STATE__",
    },
    {
        "id": "union_warehouse",
        "label": "联盟仓库库存与限购",
        "eyebrow": "联盟仓库 · 只读",
        "description": "分别查看联盟库存、参考价格、今日限购进度，以及个人魂石、魂玉、贡献和可捐献材料。",
        "boundary": "只带 --action status；不传捐献、购买、自动补足、密码、槽位或账号文件参数，不交易、不移动或消耗物资。",
        "script": "union_warehouse.py",
        "marker": "__UNION_STATUS__",
    },
    {
        "id": "main_stage_status",
        "label": "主线关卡进度",
        "eyebrow": "主线刷图 · 只读",
        "description": "读取当前存档 全部主线关卡的已有通关记录（passNum），并核对蛮荒 13 关进度。",
        "boundary": "内置无参只读适配器，只调用 getUserInfo 与 entry 后断开；不创建副本、不战斗、不拾取、不结算。进度是查询时快照，不是收益或必胜承诺。",
        "script": "lanyue_main_stage_status.py",
        "marker": "__MAIN_STAGE_STATUS__",
    },
    {
        "id": "role_records",
        "label": "账号存档槽位一览",
        "eyebrow": "账号存档 · 只读",
        "description": "只读取账号的八个存档槽，展示哪些槽已有角色、空槽位置和本机当前选择的槽位。",
        "boundary": "内置无参只读适配器，只调用 getUserInfo 后断开；不进入存档、不创建角色、不切换或删除，不读取角色背包与存档内容。",
        "script": "lanyue_role_records.py",
        "marker": "__ROLE_RECORDS_STATE__",
    },
    {
        "id": "pet_roster_status",
        "label": "灵宠一览 · 战力与养成",
        "eyebrow": "灵宠队伍 · 只读",
        "description": "读取主副角色携带和背包中的灵宠，去重展示等级、战力、性格、天赋、资质与四件装备。",
        "boundary": "内置无参只读适配器，只读取一次当前存档并断开；不喂养、不洗练、不穿戴、不替换、不锁定，也不评价实际战斗表现。",
        "script": "lanyue_pet_roster_status.py",
        "marker": "__PET_ROSTER_STATE__",
    },
    {
        "id": "activity_calendar",
        "label": "限时活动开放日程",
        "eyebrow": "限时活动 · 本地官方配置",
        "description": "按本机最新完整官方配置，列出限时活动的开放、未开始、非开放星期和过期窗口，优先显示当前可参与排期。",
        "boundary": "只读内置官方 Activity 与关联配置，不登录账号、不发游戏请求、不查询角色资格，不参加、挑战、领奖或自动化任何活动。",
        "script": "lanyue_activity_calendar.py",
        "marker": "__ACTIVITY_CALENDAR_STATE__",
        "local_only": True,
    },
    {
        "id": "pvp_status",
        "label": "对战状态 · 斗神大会与灵宠乱斗",
        "eyebrow": "竞技对战 · 只读",
        "description": "读取斗神大会今日任务记录、共享乱斗币计数与赛季摘要，以及灵宠乱斗段位、积分、战绩和乱斗币余额。",
        "boundary": "内置无参只读适配器，只进入当前存档并调用 getPetPVPInfo；不匹配、不准备、不入房、不发技能、不提前结束、不提交胜负、不逃跑、不领奖或购买。",
        "script": "lanyue_pvp_status.py",
        "marker": "__PVP_STATUS_STATE__",
    },
    {
        "id": "liveness_status",
        "label": "成长活跃 · 积分、任务与里程碑",
        "eyebrow": "成长之路 · 只读",
        "description": "读取当前存档今日与本周活跃积分、各里程碑领取标记，以及官方 Liveness 配置对应任务在登录快照里的状态。",
        "boundary": "内置只读适配器只登录并读取当前存档，不刷新任务列表、不接取、不提交任务、不领取任务或里程碑奖励；快照可能滞后，实际领取以服务器当前回包为准。",
        "script": "lanyue_liveness_status.py",
        "marker": "__LIVENESS_STATE__",
    },
    *(dict(id=key,label=label,eyebrow=label+' · 只读',description=tip,boundary=tip,
            script='lanyue_game_status.py',marker='__LANYUE_GAME_STATUS__') for key,label,tip in PANELS),
)
BY_ID = {item["id"]: item for item in DEFINITIONS}


def _int(value, default=None):
    try:
        if isinstance(value, bool):
            return int(value)
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value, limit=80):
    text = html.unescape(str(value if value is not None else ""))
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _clock(value):
    expiry = _int(value, 0)
    if expiry <= 0:
        return "到期时间未提供"
    zone = timezone(timedelta(hours=8))
    try:
        return datetime.fromtimestamp(expiry / 1000, zone).strftime("%Y-%m-%d %H:%M") + " 到期"
    except (OverflowError, OSError, ValueError):
        return "到期时间无法识别"


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return f"{number:,.2f}".rstrip("0").rstrip(".")


def _quota(data, total_key="total", used_key="used", left_key="left"):
    if not isinstance(data, dict):
        return None
    values = {name: _int(data.get(source)) for name, source in (("total", total_key), ("used", used_key), ("left", left_key))}
    if any(value is None or value < 0 for value in values.values()):
        return None
    if values["used"] > values["total"] or values["left"] != values["total"] - values["used"]:
        return None
    return values


WASH_LABELS = (
    ("magic", "法宝洗练"),
    ("rune", "灵符洗练"),
    ("feather", "羽毛洗练"),
    ("jingpo", "精魄洗练"),
    ("zhenyan", "阵眼洗练"),
)

# 原工具箱 time_energy_catalog.json 的展示顺序、耗能与周上限。
# 这里只用于核对文本输出，不发送请求；实际额度仍逐次读取原版 --status。
TIME_ENERGY_ITEMS = (
    (1, "挑战福星", 2, 6),
    (8, "挑战禄星", 2, 6),
    (9, "挑战寿星", 2, 6),
    (3, "九宫玄塔", 1, 9),
    (2, "神兽森林", 1, 12),
    (4, "噩梦关卡", 3, 6),
    (5, "十殿阎罗", 2, 9),
    (6, "藏宝洞", 1, 15),
    (7, "天树王", 3, 6),
    (10, "镇妖塔", 5, 3),
    (11, "万象古树", 2, 6),
)
_TIME_ENERGY_HEADER = re.compile(r"^\[槽(\d+) 时光之舟\] 当前时光能量：(\d+)$")
_TIME_ENERGY_ROW = re.compile(
    r"^\s+(\d{1,2})\s+(\S+)\s+每次(\d+)能量\s+周剩余(\d+)/(\d+)\s+(.+?)(（当前无须兑换）)?$"
)


def _boat_line(item_id, name, cost, left, maximum, state, no_need, energy):
    """One independent upper bound. Never add estimates across a shared balance."""
    today = None
    limit = {6: 5, 10: 5, 4: 2, 11: 2}.get(item_id)
    if limit:
        match = re.fullmatch(r"剩余([0-9]+)/([0-9]+)次", state)
        if match and int(match[2]) == limit and int(match[1]) <= limit:
            today = limit - int(match[1])
    elif state == "该组关卡尚无已用次数":
        today = 0
    else:
        match = re.fullmatch(r"关卡[0-9]+已用([0-9]+)次", state)
        if match:
            today = int(match[1])
    if today is not None and (today == 0) != no_need:
        today = None
    cap = None if today is None else min(today, left, energy // cost)
    reason = ("今日状态待核对" if today is None else "今日未消耗" if not today else
              "周额度已用完" if not left else "能量不足" if not cap else "可试算")
    return dict(name=name, cost=cost, week_used=maximum-left, week_max=maximum,
                today=today, cap=cap, reason=reason)


def _parse_time_energy_status(output, slot):
    """只从原版 --status 文本取能量与固定 11 行，不保留登录过程输出。"""
    lines = (output or "").splitlines()
    headers = [(index, match) for index, line in enumerate(lines)
               if (match := _TIME_ENERGY_HEADER.fullmatch(line))]
    if len(headers) != 1:
        raise ReadOnlyQueryError("原脚本没有返回唯一的时光能量状态，结果未采用。")
    index, header = headers[0]
    if int(header.group(1)) != slot:
        raise ReadOnlyQueryError("原脚本返回的存档槽位与请求不一致，结果未采用。")
    energy = int(header.group(2))
    rows = [line for line in lines[index + 1:] if line.strip()]
    if len(rows) != len(TIME_ENERGY_ITEMS):
        raise ReadOnlyQueryError("时光能量兑换额度行数不完整，结果未采用。")
    items = []
    for line, (expected_id, expected_name, expected_cost, expected_max) in zip(rows, TIME_ENERGY_ITEMS):
        match = _TIME_ENERGY_ROW.fullmatch(line)
        if not match:
            raise ReadOnlyQueryError("时光能量兑换额度格式无法识别，结果未采用。")
        item_id, name, cost, left, weekly_max = (
            int(match.group(1)), match.group(2), int(match.group(3)),
            int(match.group(4)), int(match.group(5)),
        )
        target_state = match.group(6).strip()
        no_need = bool(match.group(7))
        if ((item_id, name, cost, weekly_max) != (expected_id, expected_name, expected_cost, expected_max)
                or not 0 <= left <= weekly_max or not target_state):
            raise ReadOnlyQueryError("时光能量兑换额度与固定目录不一致，结果未采用。")
        items.append({
            "id": item_id, "name": name, "energy_cost": cost, "left": left,
            "week_max": weekly_max, "target_state": target_state, "no_need": no_need,
        })
    result = {"slot": slot, "energy": energy, "items": items}
    stock = [m[1] for ln in lines[:index] if (m := re.fullmatch(r"__BOAT_CRYSTALS__([0-9]{1,10})", ln))]
    if len(stock) == 1:
        result["crystals"] = int(stock[0])
    return result


_ELITE_STONE_STATUS = re.compile(
    r"^\[万能强化石\] 槽(\d+)，今日已获取(\d+)/4；背包库存(\d+)（库存不代表今日数量）$"
)


def _parse_elite_stone_status(output, slot):
    """只在原版 --status 的固定单行中取三个整数；不留下其它输出。"""
    matches = [(match.group(1), match.group(2), match.group(3)) for line in (output or "").splitlines()
               if (match := _ELITE_STONE_STATUS.fullmatch(line))]
    if len(matches) != 1:
        raise ReadOnlyQueryError("原脚本没有返回唯一的万能强化石状态，结果未采用。")
    out_slot, today, stock = (int(part) for part in matches[0])
    if out_slot != slot or not 0 <= today <= 4:
        raise ReadOnlyQueryError("万能强化石状态与请求存档或每日上限不一致，结果未采用。")
    return {"slot": out_slot, "today": today, "stock": stock}


class ReadOnlyQueryRunner:
    """固定白名单、短生命周期、可停止的原脚本只读进程。"""

    def __init__(self, legacy, timeout=45.0):
        self.legacy = legacy
        self.timeout = max(1.0, min(float(timeout), 300.0))
        self._processes = {}
        self._lock = threading.RLock()

    def definitions(self):
        rows = []
        for item in DEFINITIONS:
            script = self.legacy.app_dir / item["script"]
            available = script.is_file()
            rows.append({
                "id": item["id"],
                "label": item["label"],
                "eyebrow": item["eyebrow"],
                "description": item["description"],
                "boundary": item["boundary"],
                "script": item["script"],
                "available": available,
                "issue": "" if available else f"内置引擎缺少查询脚本：{item['script']}",
                "local_only": bool(item.get("local_only")),
            })
            if item["id"] == "time_energy_exchange":
                rows[-1]["rates"] = [{"name": name, "cost": cost, "weekly": weekly}
                                     for _, name, cost, weekly in TIME_ENERGY_ITEMS]
        return rows

    def _identity(self):
        local = self.legacy.app_dir / "account.local.json"
        if (self.legacy.app_dir / "account.enc").exists():
            raise ReadOnlyQueryError("当前使用加密账号，只读查询尚未接入密码输入。")
        try:
            account = json.loads(local.read_text(encoding="utf-8-sig"))
            slot = int(account.get("record_index", 0))
            uid = str(account.get("uid") or "")
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            raise ReadOnlyQueryError("读取本机账号摘要失败，请先检查工作台的账号登录。") from None
        if not uid or not 0 <= slot <= 7:
            raise ReadOnlyQueryError("本机账号或存档无效，无法查询。")
        return uid, slot

    def _command(self, item, area=None):
        prefix = [self.legacy.python_exe, "-u", str(self.legacy.app_dir / item["script"])]
        # The calendar reads bundled tables only. It needs neither credentials
        # nor an account slot, and its child imports no game transport.
        if item["id"] == "activity_calendar":
            return prefix
        uid, slot = self._identity()
        if item['id'] in PANEL_IDS:
            if area is None:
                area=1 if item['id']=='cup_status' else 0
            if type(area) is not int or not 0<=area<=16 or (item['id']!='cup_status' and area!=0):
                raise ReadOnlyQueryError('分区无效。')
            return prefix+[item['id'],str(area)]
        if item["id"] == "wish_pool":
            return prefix + ["--query", "--uid", uid, "--slot", str(slot)]
        if item["id"] == "time_crystal":
            return prefix + ["--uid", uid, "--slot", str(slot)]
        if item["id"] == "time_energy_exchange":
            return prefix + ["--slot", str(slot), "--status"]
        if item["id"] == "black_market_status":
            return prefix + ["--status"]
        if item["id"] == "elite_stone_status":
            return prefix + ["--status"]
        if item["id"] == "mail_list":
            return prefix
        if item["id"] == "cave_progress":
            return prefix
        if item["id"] in ("bag_warehouse", "fairy_dispatch", "fairy_feed", "pet_collect_status", "pet_roster_status", "pvp_status", "liveness_status", "wash_free", "stove_recipes", "material_exchange", "main_stage_status", "role_records"):
            return prefix
        if item["id"] == "rebirth_trial":
            return prefix + ["--action", "query"]
        if item["id"] == "relic_explore":
            return prefix + ["--action", "query"]
        if item["id"] == "union_warehouse":
            return prefix + ["--action", "status"]
        if item["id"] == "fashion_online":
            return prefix + ["--action", "query"]
        raise ReadOnlyQueryError("未知的只读查询。")

    def run(self, query_id, token, cancel, *, area=None):
        item = BY_ID.get(query_id)
        if item is None:
            raise ReadOnlyQueryError("未知的只读查询。")
        if cancel.is_set():
            return None
        if not (self.legacy.app_dir / item["script"]).is_file():
            raise ReadOnlyQueryError("内置引擎缺少这次查询需要的脚本。")
        command = self._command(item,area)
        helper = self.legacy.app_dir / "lanyue_station_read.py"
        if query_id in station.TOOLS and helper.is_file():
            # Keep the original slot/encrypted-profile checks above. Packed older engines
            # without this read-only adapter keep their previous list-only interface.
            command = [self.legacy.python_exe,"-u",str(helper),query_id]
            item = dict(item,marker=station.VIEW_MARK)
        runtime = self.legacy.root / "queries" / token
        runtime.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        # 只读子进程不得继承口令、请求正文或消费上下文；账号只来自本机已保存的本地槽位。
        for name in list(env):
            upper = name.upper()
            if upper == "ACCOUNT_PASSWORD" or upper.startswith("ZM5_"):
                env.pop(name, None)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONPATH"] = str(self.legacy.deps_dir) + os.pathsep + str(self.legacy.app_dir)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            process = subprocess.Popen(
                command,
                cwd=str(runtime),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
        except OSError:
            raise ReadOnlyQueryError("无法启动工作台的内置只读组件。") from None
        with self._lock:
            self._processes[token] = process
            cancelled_before_register = cancel.is_set()
        if cancelled_before_register:
            self.legacy._terminate(process)
        try:
            try:
                output, _ = process.communicate(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                self.legacy._terminate(process)
                raise ReadOnlyQueryError("只读查询超时，原查询进程已结束；没有重试。") from None
        finally:
            with self._lock:
                self._processes.pop(token, None)
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass
        if cancel.is_set():
            return None
        if item.get("marker") is None:
            if process.returncode != 0:
                raise ReadOnlyQueryError(f"原查询进程未正常结束（退出码 {process.returncode}），未采用输出，未重试。")
            try:
                if query_id == "time_energy_exchange":
                    slot = int(command[command.index("--slot") + 1])
                    raw = _parse_time_energy_status(output, slot)
                elif query_id == "elite_stone_status":
                    raw = _parse_elite_stone_status(output, int(self._identity()[1]))
                else:
                    raise ReadOnlyQueryError("该只读查询没有受支持的文本解析器。")
                return self._normalize(query_id, raw)
            except ReadOnlyQueryError:
                raise
            except Exception:
                raise ReadOnlyQueryError("原查询返回了无法识别的结果格式，未保存原始输出。") from None
        lines = [line for line in (output or "").splitlines() if line.startswith(item["marker"])]
        if not lines:
            code = process.returncode
            raise ReadOnlyQueryError(f"原查询进程没有返回结果标记（退出码 {code}），未重试。")
        try:
            raw = json.loads(lines[-1][len(item["marker"]):])
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            if item["marker"]==station.VIEW_MARK:
                if process.returncode!=0 or len(lines)!=1:
                    raise ValueError("incomplete station result")
                return station.normalize(query_id,raw,self._result)
            return self._normalize(query_id, raw)
        except ReadOnlyQueryError:
            raise
        except Exception:
            raise ReadOnlyQueryError("原查询返回了无法识别的结果格式，未保存原始输出。") from None

    def stop(self, token):
        with self._lock:
            process = self._processes.get(token)
        if process is not None and process.poll() is None:
            self.legacy._terminate(process)

    def _normalize(self, query_id, raw):
        if query_id in PANEL_IDS:
            try:
                return normalize_panel(self._result,query_id,raw)
            except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError):
                raise ReadOnlyQueryError("查询字段不完整，未采用原始结果。") from None
        if query_id == "wish_pool":
            key = _text(raw.get("key"), 32) or "未知"
            positions = raw.get("positions") if isinstance(raw.get("positions"), dict) else {}
            cells = raw.get("cells") if isinstance(raw.get("cells"), list) else []
            maximum = _int(raw.get("maximum"), 0) or 0
            active = sum(1 for value in positions.values() if (_int(value, 0) or 0) > 0)
            rows = []
            for cell in cells[:30]:
                if not isinstance(cell, dict):
                    continue
                pos = _int(cell.get("pos"), 0) or 0
                used = _int(positions.get(pos, positions.get(str(pos), 0)), 0) or 0
                target = _int(cell.get("target"), 0) or 0
                item = cell.get("item") if isinstance(cell.get("item"), dict) else {}
                name = _text(cell.get("pool") or cell.get("name") or item.get("name") or f"池位 {pos}", 42)
                rows.append({"title": name, "detail": f"已许 {used} 次 · 参考目标 {target} 次"})
            summary = f"第 {key} 期 · 已参与 {active} 个池" + (f"（上限 {maximum}）" if maximum else "")
            facts = [{"label": "当前期数", "value": key}, {"label": "已参与池位", "value": str(active)}, {"label": "最多参与", "value": str(maximum) if maximum else "以服务器为准"}]
            balances = [("灵魂", raw.get("spirit")), ("点券", raw.get("ticket")), ("元宝", raw.get("yuanbao"))]
            balance_text = " · ".join(f"{label} {_int(value)}" for label, value in balances if _int(value) is not None)
            if balance_text:
                facts.append({"label": "当前余额", "value": balance_text})
            return self._result(query_id, summary, facts, rows, "仅查询；未设置目标，也未发送任何许愿请求。")
        if query_id == "time_crystal":
            values = {name: _int(raw.get(name)) for name in ("crystals", "energy", "sweepEnergy", "spirit", "ticket", "yuanbao")}
            if values["crystals"] is None or values["energy"] is None:
                raise ReadOnlyQueryError("时光水晶或时光能量字段缺失，结果未采用。")
            facts = [{"label": "时光水晶", "value": f"{values['crystals']} 个"}, {"label": "时光能量", "value": str(values["energy"])}]
            for name, label in (("sweepEnergy", "速通能量"), ("spirit", "灵魂"), ("ticket", "点券"), ("yuanbao", "元宝")):
                if values[name] is not None:
                    facts.append({"label": label, "value": str(values[name])})
            result = self._result(query_id, f"持有 {values['crystals']} 个时光水晶 · 当前时光能量 {values['energy']}", facts, [], "仅盘点；时光能量用于时光之舟，速通能量用于神兽森林扫荡，两者分别列示。没有使用水晶、输入二级密码或兑换次数。")
            # Private, already-normalized numbers used only to bind a later
            # explicit confirmation. No raw account payload is retained.
            if values["crystals"] >= 0 and values["energy"] >= 0:
                result["crystal"] = {"crystals": values["crystals"], "energy": values["energy"]}
            return result
        if query_id == "mail_list":
            mails = raw.get("mails") if isinstance(raw.get("mails"), list) else []
            rows = []
            for mail in mails[:50]:
                if not isinstance(mail, dict):
                    continue
                title = _text(mail.get("title"), 60) or "无标题邮件"
                sender = _text(mail.get("sender"), 24)
                detail = " · ".join(part for part in (sender, _clock(mail.get("expireTime"))) if part)
                rows.append({"title": title, "detail": detail})
            summary = f"收件箱共 {len(mails)} 封邮件"
            if len(mails) > 50:
                summary += " · 仅显示前 50 封"
            return self._result(query_id, summary, [{"label": "邮件数量", "value": f"{len(mails)} 封"}], rows, "仅列清单；没有领取或删除邮件，也没有展开正文和附件。")
        if query_id == "cave_progress":
            used, owned = raw.get("used"), raw.get("owned")
            if any(type(n) is not int or n < 0 for n in (used,owned)):
                raise ReadOnlyQueryError("藏宝洞进度不完整。")
            left=max(0,5-used)
            return self._result(query_id, f"今日还差 {left} 次" if left else "今日 5 次挑战已完成",
                [{"label":"今日已挑战","value":f"{used} 次"},{"label":"距离 5 次","value":f"{left} 次"},
                 {"label":"背包乾金玉","value":str(owned)}],
                [{"title":f"第 {i} 次","detail":"已完成" if used>=i else "待挑战"} for i in range(1,6)],
                "乾金玉为当前库存，不是今日获得量。请在游戏内挑战后刷新。")
        if query_id == "bag_warehouse":
            from .stock_policy import BLOCKED
            raw_rows = raw.get("rows")
            capacity = raw.get("capacity")
            if not isinstance(raw_rows, list) or not isinstance(capacity, dict):
                raise ReadOnlyQueryError("背包或仓库字段缺失，结果未采用。")
            locations = (("bag", "背包"), ("warehouse", "个人仓库"), ("super", "超级仓库"))
            labels = dict(locations)
            counts = {key: 0 for key, _ in locations}
            quantities = {key: 0 for key, _ in locations}
            rows = []
            for row in raw_rows:
                if not isinstance(row, dict):
                    continue
                location = str(row.get("location") or "")
                count = _int(row.get("count"))
                if location not in labels or count is None or count <= 0:
                    continue
                counts[location] += 1
                quantities[location] += count
                name = _text(row.get("name"), 42)
                if not name or name == _text(row.get("id"), 42):
                    name = "未命名道具"
                kind = _text(row.get("kind"), 10)
                if kind not in ("材料", "消耗品"):
                    kind = "道具"
                lock = row.get("locked")
                lock_note = " · 已锁定" if lock is True else (" · 锁定状态未知" if lock is not False else "")
                detail = f"{kind} · 持有 {count}" + lock_note
                rows.append({"title": f"{labels[location]} · {name} ×{count}", "detail": detail})
            facts = []
            for location, label in locations:
                group = capacity.get(location) if isinstance(capacity.get(location), dict) else {}
                parts = []
                for kind in ("材料", "消耗品"):
                    cell = group.get(kind) if isinstance(group.get(kind), dict) else {}
                    used = _int(cell.get("used"))
                    maximum = _int(cell.get("max"))
                    if used is not None and used >= 0:
                        parts.append(f"{kind} {used}/" + (str(maximum) if maximum is not None and maximum >= 0 else "?"))
                if parts:
                    facts.append({"label": label, "value": " · ".join(parts)})
            rune_group = capacity.get("rune") if isinstance(capacity.get("rune"), dict) else {}
            rune_cell = rune_group.get("灵符") if isinstance(rune_group.get("灵符"), dict) else {}
            rune_used, rune_max = _int(rune_cell.get("used")), _int(rune_cell.get("max"))
            if rune_used is not None and rune_used >= 0:
                facts.append({"label": "灵符格", "value": f"{rune_used} / {rune_max if rune_max is not None and rune_max >= 0 else '?'}"})
            ticket = _int(raw.get("ticket"))
            if ticket is not None and ticket >= 0:
                facts.append({"label": "当前点券", "value": str(ticket)})
            if not facts:
                raise ReadOnlyQueryError("背包与仓库缺少可用的容量字段，结果未采用。")
            total = sum(counts.values())
            if raw_rows and not total:
                raise ReadOnlyQueryError("没有可核对的物品记录，不能认定仓库为空。")
            if len(raw_rows) != total:
                facts.append({"label":"未列入明细","value":f"{len(raw_rows)-total} 条（空项或字段不完整）"})
            facts.append({"label":"堆叠明细 / 件数","value":" · ".join(f"{label} {counts[k]} 条 / {quantities[k]} 件" for k,label in locations)})
            missing = [label for k,label in locations if not isinstance(capacity.get(k),dict) or any(
                not isinstance(capacity[k].get(t),dict) or any(_int(capacity[k][t].get(x)) is None for x in ("max","used"))
                for t in ("材料","消耗品"))]
            if missing:
                facts.append({"label":"占格或容量不完整","value":"、".join(missing)})
            if ticket is None:
                facts.append({"label":"当前点券","value":"未返回"})
            from .inventory_intel import inventory_facts
            facts.extend(inventory_facts(raw_rows))
            summary = f"共 {total} 项持有物资 · " + " · ".join(f"{labels[key]} {counts[key]}" for key, _ in locations)
            from .inventory_sale import quote as sale_quote
            sale_rows = []
            for row in raw_rows:
                if not isinstance(row, dict) or _int(row.get("count")) is None or _int(row.get("count")) <= 0:
                    continue
                pid = str(row.get("id") or "")
                sale_rows.append({"location": row.get("location") if row.get("location") in ("bag", "warehouse", "super") else "invalid",
                                  "id": pid if pid.isdigit() else "invalid", "name": redact_text(_text(row.get("name"), 42), 42),
                                  "kind": row.get("kind") if row.get("kind") in ("材料", "消耗品") else "其他",
                                  "spirit_gain":row.get("spirit_gain") if type(row.get("spirit_gain")) is int else None,
                                  "count": _int(row.get("count")), "sellable": row.get("sellable") is True,
                                  "price": row.get("price") if type(row.get("price")) is int else None,
                                  "locked": row.get("locked") if row.get("locked") in (True, False) else None,
                                  "extracted": row.get("extracted") is True, "bound": row.get("bound") is True})
            # Derive the reward list from local tables; never trust arbitrary query data as an offer.
            try:
                from . import updater
                updater._modules()
                import bag_warehouse
                props=bag_warehouse.props()
                for entry in sale_rows:
                    if entry["location"]=="bag" and entry["kind"]=="消耗品":
                        entry["batch"]=props.get(entry["id"],{}).get("isBatch")==1
                        entry["pack"]=bag_warehouse.pack_terms(entry["id"],props)
            except (ImportError,AttributeError,ValueError,TypeError,RuntimeError,OSError):
                for entry in sale_rows:
                    entry.pop("pack",None)
            sale_props = {row["id"]: {"name": row["name"], "isSell": "1" if row["sellable"] else "0", "price": row["price"]}
                          for row in sale_rows if row["location"] == "bag" and row["id"].isdigit()}
            candidates, eligible = sale_quote(sale_rows, sale_props, ticket, None)
            equipment=raw.get("equipment")
            safe_equipment=[{"name":redact_text(_text(x.get("name"),42),42),"locked":x.get("locked") if type(x.get("locked")) is bool else None, **({"kind":"仙装"} if x.get("kind")=="仙装" else {})}
                            for x in equipment if isinstance(x,dict) and x.get("name")] if isinstance(equipment,list) else None
            sale = {"equipment":safe_equipment,"equip_max":_int(raw.get("equip_max")),"spirit":_int(raw.get("spirit")),"candidates": candidates, "eligible": eligible, "rows": copy.deepcopy(sale_rows), "props": sale_props, "ticket": ticket}
            return self._result(query_id, summary, facts, rows, f"{BLOCKED} 仅列本次返回的有效堆叠，不合并同名物品。锁定状态未知表示存档未返回可判定字段，不代表未加锁；不据此执行任何写入。灵符只统计格数。搜索和翻页不重新查询，不移动或出售物品。", len(rows) < total, inventory_sale=sale)
        if query_id == "rebirth_trial":
            current = _int(raw.get("cur"))
            total_score = _number(raw.get("total_score"))
            if current is None or current < 0 or total_score is None:
                raise ReadOnlyQueryError("轮回试炼层数或总分缺失，结果未采用。")
            legacy_maximum = 13
            facts = [
                {"label": "服务器当前层数", "value": f"{current} 层"},
                {"label": "本轮总分", "value": total_score},
            ]
            actor = raw.get("combat_power")
            if isinstance(actor, dict):
                power = _number(actor.get("value"))
                index = _int(actor.get("index"))
                if power is not None and index in (0, 1):
                    facts.append({"label": "出战参考战力", "value": f"{power}（{index + 1}P）"})
            official, cap, vote = (_int(raw.get(field)) for field in ("official_max", "challenge_max", "vote_floor"))
            levels = raw.get("reward_layers")
            if (official is not None and 1<=official<=99 and cap is not None and 0<=cap<=official
                    and isinstance(levels,list) and all(type(x) is int and 1<=x<=official for x in levels)
                    and (vote is None or 1<=vote<=official)):
                facts.extend([{"label":"官方最大层数","value":f"{official} 层"},
                              {"label":"安全自动挑战上限","value":f"{cap} 层"},
                              {"label":"阶段奖励","value":"、".join(map(str,levels))}])
                if vote is not None:
                    facts.append({"label":"下期妖王投票","value":f"通关第 {vote} 层后开放，不影响当期通关"})
                next_power = _number(raw.get("next_power"))
                if current < official and next_power is not None:
                    facts.append({"label":"下一层参考战力","value":next_power})
                flags=raw.get("reward")
                period=_int(raw.get("actId"))
                rows=[]
                if isinstance(flags,dict):
                    for layer in sorted(set(levels)):
                        flag=flags.get(str(1800100+layer))
                        status=("未达标" if current<layer else
                                "可领取" if type(flag) is int and flag==1 else
                                "已领取或无可领" if type(flag) is int and flag in (0,2) else "待核对")
                        rows.append({"title":f"第 {layer} 层奖励","detail":status})
                vote_info=raw.get("rebirth_vote")
                normalized_vote={"status":"unknown"}
                if isinstance(vote_info,dict):
                    names=vote_info.get("names");counts=vote_info.get("counts");limit=vote_info.get("max")
                    fp=vote_info.get("fingerprint");kind=vote_info.get("status")
                    if (type(period) is int and vote_info.get("period")==period and vote_info.get("floor")==vote
                            and kind in ("ready","voted","locked","closed","unknown") and isinstance(names,list)
                            and 1<=len(names)<=30 and all(isinstance(n,str) and 1<=len(n)<=40 and n.isprintable() for n in names)
                            and len(set(names))==len(names) and type(limit) is int and 1<=limit<=min(3,len(names))
                            and isinstance(fp,str) and re.fullmatch(r"[0-9a-f]{64}",fp)
                            and isinstance(counts,list) and ((kind in ("locked","closed","unknown") and not counts) or
                                (kind in ("ready","voted","locked") and len(counts)==len(names) and all(type(c) is int and 0<=c<=10**9 for c in counts)))):
                        normalized_vote={"status":kind,"period":period,"floor":vote,"names":list(names),
                                         "max":limit,"fingerprint":fp,"counts":list(counts)}
                        if vote_info.get("issue") in ("server_refused","marker_missing","marker_invalid","vote_shape","index_invalid","count_invalid","consume_invalid","read_failed"):
                            normalized_vote["issue"]=vote_info["issue"]
                return self._result(query_id, f"服务器记录第 {current} 层 · 总分 {total_score}",facts,rows,
                    "按当前官方配置显示；需录像或联机即停止。未开启挑战、提交结算或领取奖励。",
                    rebirth={"period":period,"current":current,"total_score":total_score,"vote":normalized_vote})
            if current < legacy_maximum:
                needed = 140000 if current + 1 <= 10 else 560000
                facts.append({"label": "下一层参考战力", "value": f"{needed:,}"})
            return self._result(query_id, f"服务器记录第 {current} 层 · 总分 {total_score}", facts, [], "仅展示服务器真实进度；配置未核实时不推断可挑战或可领奖状态。未开启挑战、结算或领取奖励。")
        if query_id == "relic_explore":
            pages = _int(raw.get("pages"))
            raw_nodes = raw.get("nodes")
            if pages is None or pages < 0 or not isinstance(raw_nodes, list):
                raise ReadOnlyQueryError("遗迹节点或残页字段缺失，结果未采用。")
            valid_nodes = [node for node in raw_nodes if isinstance(node, dict)]
            unlocked = sum(1 for node in valid_nodes if node.get("unlocked") is True)
            current_id = _int(raw.get("curId"))
            current_name = ""
            rows = []
            for index, node in enumerate(valid_nodes):
                name = _text(node.get("name"), 42) or "未命名节点"
                if _int(node.get("id")) == current_id:
                    current_name = name
                if index >= 12:
                    continue
                status = _text(node.get("status"), 20) or ("已解锁" if node.get("unlocked") is True else "未解锁")
                cost = _int(node.get("cost"))
                if cost is None or cost < 0:
                    cost = 0
                rewards = node.get("rewards") if isinstance(node.get("rewards"), list) else []
                reward_names = [name for name in (_text(value, 24) for value in rewards[:3]) if name]
                detail = f"消耗残页 {cost} 张" + (f" · 奖励 {'、'.join(reward_names)}" if reward_names else " · 奖励以游戏为准")
                rows.append({"title": f"{name} · {status}", "detail": detail})
            explored = sum(1 for node in valid_nodes if node.get("limited") is True or node.get("status") == "已探索")
            facts = [{"label": "藏宝图残页", "value": f"{pages} 张"}, {"label": "已解锁节点", "value": f"{unlocked} / {len(valid_nodes)}"}, {"label": "已探索节点", "value": f"{explored} / {len(valid_nodes)}"}]
            if current_name:
                facts.append({"label": "最近完成节点", "value": current_name})
            summary = f"已解锁 {unlocked} / {len(valid_nodes)} · 已探索 {explored} / {len(valid_nodes)} 个节点 · 藏宝图残页 {pages} 张"
            return self._result(query_id, summary, facts, rows, "仅读取当期遗迹节点、奖励名与残页；“已解锁”表示可前往，不表示已经探索或次数未用完。没有开始寻宝、提交战斗或领取奖励。", len(valid_nodes) > 12)
        if query_id == "fairy_dispatch":
            # This is the dispatch/status path verified against the supplied reference.
            # Feeding is a separate original feature (fairy_feed below); no mating,
            # album, shop scroll or collect workstations are inferred here.
            raw_quota, raw_help, raw_slots = raw.get("quota"), raw.get("help"), raw.get("slots")
            if not isinstance(raw_quota, dict) or not isinstance(raw_help, dict) or not isinstance(raw_slots, list):
                raise ReadOnlyQueryError("幻兽派遣状态字段缺失，结果未采用。")
            def count(value):
                return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1000000000
            if not count(raw.get("fairy_count")) or not count(raw.get("on_role_count")) or raw["on_role_count"] > raw["fairy_count"]:
                raise ReadOnlyQueryError("幻兽持有数量无法核对，结果未采用。")
            stall_total = raw_help.get("stallNum")
            if not count(stall_total) or not 1 <= stall_total <= 10 or len(raw_slots) != stall_total:
                raise ReadOnlyQueryError("派遣档位数量与配表不一致，结果未采用。")
            quota = {}
            for key in ("refreshFreeUsed", "refreshFreeTotal", "refreshFreeLeft", "refreshTicketUsed", "refreshTicketTotal", "sendUsed", "sendTotal", "sendLeft"):
                if not count(raw_quota.get(key)):
                    raise ReadOnlyQueryError("派遣配额字段无效，结果未采用。")
                quota[key] = raw_quota[key]
            for prefix in ("refreshFree", "send"):
                if quota[prefix + "Used"] + quota[prefix + "Left"] != quota[prefix + "Total"]:
                    raise ReadOnlyQueryError("派遣配额计数不一致，结果未采用。")
            if quota["sendUsed"] > quota["sendTotal"]:
                raise ReadOnlyQueryError("今日派遣次数超出上限，结果未采用。")
            states = {"idle": "未派遣", "running": "派遣中", "claimable": "可领取", "empty": "空档位"}
            seen, rows, grouped = set(), [], {key: [] for key in states}
            for slot in raw_slots:
                if not isinstance(slot, dict):
                    raise ReadOnlyQueryError("派遣档位记录无效，结果未采用。")
                pos, state, remain = slot.get("pos"), slot.get("state"), slot.get("remain_ms")
                if not count(pos) or pos >= stall_total or pos in seen or state not in states or not count(remain):
                    raise ReadOnlyQueryError("派遣档位编号或状态无效，结果未采用。")
                seen.add(pos)
                grouped[state].append(pos + 1)
                task = slot.get("task")
                task_text = "任务：未识别（保留档位现状，不推算奖励）"
                if task is not None:
                    if not isinstance(task, dict) or task.get("grade") not in ("S", "A", "B", "C"):
                        raise ReadOnlyQueryError("派遣任务评级无效，结果未采用。")
                    task_name, boss, cd_text = (_text(task.get(key), 64) for key in ("name", "boss", "cd_text"))
                    if not task_name or not boss or not cd_text:
                        raise ReadOnlyQueryError("派遣任务名称、目标或时长缺失，结果未采用。")
                    task_text = f"任务：[{task['grade']}] {task_name} · {boss} · {cd_text}"
                extras = []
                if state == "running" and remain > 0:
                    seconds = remain // 1000
                    extras.append(f"查询时剩余 {seconds // 3600} 小时 {seconds % 3600 // 60} 分 {seconds % 60} 秒")
                if state == "claimable":
                    extras.append("已到查询时可领时间，需原界面确认领奖条件")
                assigned = slot.get("assigned")
                if not isinstance(assigned, list) or len(assigned) > 16:
                    raise ReadOnlyQueryError("已派幻兽记录无效，结果未采用。")
                if assigned:
                    names = []
                    for fairy in assigned:
                        if not isinstance(fairy, dict):
                            raise ReadOnlyQueryError("已派幻兽记录无效，结果未采用。")
                        name, step = _text(fairy.get("name"), 42), fairy.get("step")
                        if not name:
                            raise ReadOnlyQueryError("已派幻兽名称无效，结果未采用。")
                        names.append(name + (f"（{step} 阶）" if count(step) else ""))
                    extras.append("已派：" + "、".join(names))
                reward_names = []
                raw_rewards = slot.get("server_reward")
                if not isinstance(raw_rewards, list) or len(raw_rewards) > 20:
                    raise ReadOnlyQueryError("档位奖励记录无效，结果未采用。")
                for reward in raw_rewards:
                    if not isinstance(reward, dict) or not _text(reward.get("name"), 64) or not count(reward.get("count")):
                        raise ReadOnlyQueryError("档位奖励记录无效，结果未采用。")
                    reward_names.append(f"{_text(reward['name'], 64)} ×{reward['count']}")
                if reward_names:
                    extras.append("档位奖励（服务器字段）：" + "、".join(reward_names))
                if state in ("idle", "empty"):
                    choice = slot.get("choice")
                    if not isinstance(choice, dict) or not isinstance(choice.get("ok"), bool):
                        raise ReadOnlyQueryError("派遣候选记录无效，结果未采用。")
                    if choice["ok"]:
                        pair = []
                        for key in ("first", "second"):
                            fairy = choice.get(key)
                            if not isinstance(fairy, dict) or not _text(fairy.get("name"), 42) or not count(fairy.get("step")):
                                raise ReadOnlyQueryError("自动配对候选缺失，结果未采用。")
                            pair.append(f"{_text(fairy['name'], 42)}（{fairy['step']} 阶）")
                        extras.append("本地自动配对候选：" + " + ".join(pair) + "（仅提示，未派遣）")
                    else:
                        reason = _text(choice.get("reason"), 160)
                        if not reason:
                            raise ReadOnlyQueryError("自动配对未给出可核对原因，结果未采用。")
                        extras.append("本地自动配对候选：无（仅评估自动候选，不表示无法手动派遣）")
                elif state == "running" and not assigned:
                    raise ReadOnlyQueryError("派遣中的档位缺少幻兽记录，结果未采用。")
                rows.append({"title": f"档位 {pos + 1} · {states[state]}", "detail": task_text + ("；" + "；".join(extras) if extras else "")})
            facts = [
                {"label": "今日派遣次数", "value": f"已用 {quota['sendUsed']} / {quota['sendTotal']} · 剩 {quota['sendLeft']} 次"},
                {"label": "免费刷新次数", "value": f"已用 {quota['refreshFreeUsed']} / {quota['refreshFreeTotal']} · 剩 {quota['refreshFreeLeft']} 次"},
                {"label": "持有幻兽", "value": f"{raw['fairy_count']} 只，其中出战 {raw['on_role_count']} 只"},
                {"label": "领取标记", "value": f"可领取 {len(grouped['claimable'])} 档 · 派遣中 {len(grouped['running'])} 档 · 未派遣 {len(grouped['idle'])} 档"},
            ]
            summary = f"派遣中 {len(grouped['running'])} 档 · 可领取 {len(grouped['claimable'])} 档 · 今日派遣剩 {quota['sendLeft']} 次 · 持有 {raw['fairy_count']} 只幻兽"
            return self._result(query_id, summary, facts, rows, "仅读取幻兽试炼的派遣/喂养体系中的派遣三档状态：可领取来自时间与已派记录，不等于已确认领奖资格；本地自动配对不等于执行结果。没有刷新、派遣、召回、立即完成、购买次数或领取；本查询不展示喂养详情，也不含繁育、画册、妖王帖、仙魄商店或采集工位。", False)
        if query_id == "pet_collect_status":
            server_time, raw_slots = raw.get("server_time"), raw.get("slots")
            if (not isinstance(raw.get("has_field"), bool) or raw.get("config_loaded") is not True
                    or not isinstance(raw_slots, list) or len(raw_slots) != 3):
                raise ReadOnlyQueryError("灵宠采集记录或游戏配表缺失，结果未采用。")
            def whole(value, low, high):
                return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
            if server_time is not None and not whole(server_time, 1, 10**15):
                raise ReadOnlyQueryError("灵宠采集的服务器时间无效，结果未采用。")
            labels = {"idle": "空档位", "running": "采集中", "claimable": "可领取",
                      "claimed": "已领取", "unknown": "无法确认"}
            grouped = {key: [] for key in labels}
            seen, rows = set(), []
            for slot in raw_slots:
                if not isinstance(slot, dict):
                    raise ReadOnlyQueryError("灵宠采集工位记录无效，结果未采用。")
                pos, state = slot.get("pos"), slot.get("state")
                if not whole(pos, 0, 2) or pos in seen or state not in labels:
                    raise ReadOnlyQueryError("灵宠采集工位编号或状态无效，结果未采用。")
                seen.add(pos)
                material, gear_text, pet_name = (slot.get(key) for key in ("material", "gear_text", "pet_name"))
                pet_level, remain, output_count = slot.get("pet_level"), slot.get("remain_ms"), slot.get("output_count")
                if (not isinstance(material, str) or not isinstance(gear_text, str) or not isinstance(pet_name, str)
                        or len(material) > 80 or len(gear_text) > 24 or len(pet_name) > 42
                        or not (pet_level is None or whole(pet_level, 0, 100000))
                        or not (output_count is None or whole(output_count, 0, 10**9))):
                    raise ReadOnlyQueryError("灵宠采集展示字段无效，结果未采用。")
                if state == "running":
                    if not whole(remain, 1, 10**15) or server_time is None:
                        raise ReadOnlyQueryError("采集中的服务器剩余时间无效，结果未采用。")
                elif state == "claimable":
                    if remain != 0 or server_time is None:
                        raise ReadOnlyQueryError("可领取工位的时间标记无效，结果未采用。")
                elif remain is not None:
                    raise ReadOnlyQueryError("灵宠采集工位的剩余时间与状态不一致，结果未采用。")
                grouped[state].append(pos + 1)
                pieces = []
                if material:
                    pieces.append(_text(material, 44))
                if gear_text:
                    pieces.append(_text(gear_text, 24))
                if pet_name:
                    pieces.append("宠物 " + _text(pet_name, 28) + (f" Lv.{pet_level}" if pet_level is not None else ""))
                identity = " · ".join(pieces)
                if state == "idle":
                    body = "该工位当前没有采集记录。"
                elif state == "unknown":
                    body = "存档记录或服务器时间不足，无法确认是否到期；不推算为已领取或可领取。"
                elif state == "running":
                    seconds = remain // 1000
                    body = (identity + " · " if identity else "") + f"查询时剩余 {seconds // 3600} 小时 {seconds % 3600 // 60} 分 {seconds % 60} 秒"
                elif state == "claimable":
                    body = (identity + " · " if identity else "") + "按服务器时间已到期；仅表示可领取标记，尚未领取。"
                else:
                    body = (identity + " · " if identity else "") + "材料已领取（reward 非零）；不代表可立即再次派出。"
                rows.append({"title": f"工位 {pos + 1} · {labels[state]}", "detail": body})
            facts = []
            for state in ("claimable", "running", "claimed", "idle", "unknown"):
                places = grouped[state]
                if state == "unknown" and not places:
                    continue
                facts.append({"label": labels[state], "value": f"{len(places)} 档" + ("（档位 " + "、".join(map(str, places)) + "）" if places else "")})
            summary = " · ".join(f"{labels[state]} {len(grouped[state])} 档" for state in ("claimable", "running", "claimed", "idle"))
            if grouped["unknown"]:
                summary += f" · 无法确认 {len(grouped['unknown'])} 档"
            note = "仅进入本机存档读取 collectData：reward 为零且服务器下发时间早于 finishTime 为采集中，到或越过 finishTime 标为可领取，reward 非零标为已领取；缺失或畸形字段标为无法确认。时间只比较服务器的毫秒时间戳，不使用本机时钟；剩余时间是查询时快照。可领取标记不等于已到账，也不保证服务器最终准许领取。没有领取、双倍领取、点券必得、再来一次、召回、立即完成、妖王帖招募、仙魄购买或图鉴领奖请求，不展示宠物 entityId、账号或原始记录。"
            return self._result(query_id, summary, facts, rows, note, False)
        if query_id == "fairy_feed":
            raw_fairies = raw.get("fairies")
            raw_quotas = raw.get("quotas")
            if not isinstance(raw_fairies, list) or not isinstance(raw_quotas, dict):
                raise ReadOnlyQueryError("幻兽或喂养配额字段缺失，结果未采用。")
            fairies = [row for row in raw_fairies if isinstance(row, dict)]
            main = _quota(raw_quotas.get("0", raw_quotas.get(0)))
            secondary = _quota(raw_quotas.get("1", raw_quotas.get(1)))
            if main is None and secondary is None:
                raise ReadOnlyQueryError("未取得有效的幻兽喂养配额，结果未采用。")
            rows = []
            for fairy in fairies[:30]:
                name = _text(fairy.get("name"), 42) or "未命名幻兽"
                level = _int(fairy.get("level"))
                if level is None or level < 0:
                    level = 0
                source = _text(fairy.get("source"), 18) or "持有中"
                rows.append({"title": f"{name} · Lv.{level}", "detail": source})
            facts = []
            if main is not None:
                facts.append({"label": "主角色配额", "value": f"已用 {main['used']} / {main['total']} · 剩 {main['left']} 次"})
            if secondary is not None:
                facts.append({"label": "副角色配额", "value": f"已用 {secondary['used']} / {secondary['total']} · 剩 {secondary['left']} 次"})
            summary = f"持有 {len(fairies)} 只幻兽"
            if main is not None:
                summary += f" · 主角色今日还剩 {main['left']} 次"
            return self._result(query_id, summary, facts, rows, "仅读取持有幻兽与今日配额；没有添加 --feed 或 --apply，不喂养、不消耗灵魂或妖元。", len(fairies) > 30)
        if query_id == "wash_free":
            status = raw.get("status")
            if not isinstance(status, dict) or not isinstance(status.get("quota"), dict):
                raise ReadOnlyQueryError("洗练额度字段缺失，结果未采用。")
            quotas = status["quota"]
            candidates = status.get("candidates") if isinstance(status.get("candidates"), dict) else {}
            facts = []
            left_total, candidate_total = 0, 0
            for key, label in WASH_LABELS:
                quota = _quota(quotas.get(key), "freeTotal", "freeUsed", "freeLeft")
                if quota is None:
                    continue
                left_total += quota["left"]
                candidate_rows = candidates.get(key) if isinstance(candidates.get(key), list) else []
                candidate_total += len(candidate_rows)
                facts.append({"label": label, "value": f"已用 {quota['used']} / {quota['total']} · 剩 {quota['left']} 次"})
            if not facts:
                raise ReadOnlyQueryError("未取得有效的免费洗练额度，结果未采用。")
            materials = status.get("materials") if isinstance(status.get("materials"), dict) else {}
            rows = []
            positive_materials = 0
            for material in materials.values():
                if not isinstance(material, dict):
                    continue
                count = _int(material.get("count"))
                if count is None or count <= 0:
                    continue
                positive_materials += 1
                if len(rows) >= 20:
                    continue
                name = _text(material.get("name"), 36) or "未命名材料"
                rows.append({"title": f"材料 · {name}", "detail": f"持有 {count}"})
            summary = f"今日免费洗练剩 {left_total} 次 · 可洗对象 {candidate_total} 个"
            return self._result(query_id, summary, facts, rows, "仅读取免费额度、材料与可洗对象数量；没有添加 --apply、--all-free 或密码，不洗练、不消耗材料或点券。", positive_materials > 20)
        if query_id == "stove_recipes":
            level = _int(raw.get("level"))
            raw_recipes = raw.get("recipes")
            if level is None or level < 0 or not isinstance(raw_recipes, list):
                raise ReadOnlyQueryError("炼丹炉等级或配方字段缺失，结果未采用。")
            valid_total, ready = 0, 0
            rows = []
            for recipe in raw_recipes:
                if not isinstance(recipe, dict):
                    continue
                valid_total += 1
                is_ready = recipe.get("enough") is True
                ready += int(is_ready)
                if len(rows) >= 24:
                    continue
                name = _text(recipe.get("name"), 42) or "未命名配方"
                recipe_level = _int(recipe.get("level"))
                title = name + (f" · Lv.{recipe_level}" if recipe_level is not None and recipe_level >= 0 else "")
                category = _text(recipe.get("category"), 18)
                raw_materials = recipe.get("materials") if isinstance(recipe.get("materials"), list) else []
                parts = []
                materials_valid = bool(raw_materials)
                for material in raw_materials:
                    if not isinstance(material, dict):
                        materials_valid = False
                        continue
                    material_name = _text(material.get("name"), 24)
                    need, have = _int(material.get("need")), _int(material.get("have"))
                    if not material_name or need is None or need < 0 or have is None or have < 0:
                        materials_valid = False
                        continue
                    parts.append(f"{material_name} {have}/{need}")
                material_text = "持有/需求：" + "、".join(parts) if materials_valid and parts else "材料信息不完整"
                detail_parts = [f"材料齐备" if is_ready else "材料未齐", category or "炼丹配方", material_text]
                exp = _int(recipe.get("exp"))
                if exp is not None and exp >= 0:
                    detail_parts.append(f"炉经验 +{exp}")
                rows.append({"title": title, "detail": " · ".join(detail_parts)})
            facts = [
                {"label": "炼丹炉等级", "value": f"Lv.{level}"},
                {"label": "已解锁配方", "value": f"{valid_total} 个"},
                {"label": "材料齐备", "value": f"{ready} 个"},
            ]
            exp = _int(raw.get("exp"))
            if exp is not None and exp >= 0:
                facts.insert(1, {"label": "炉经验", "value": str(exp)})
            summary = f"炼丹炉 Lv.{level} · 可查看 {valid_total} 个配方 · 材料齐备 {ready} 个"
            return self._result(query_id, summary, facts, rows, "仅读取服务器炉等级、经验与本地配方表，材料数字为背包当前持有量/配方需求量；没有传 --compose-id，不炼制、不提交配方、不消耗材料或点券。", valid_total > 24)
        if query_id == "material_exchange":
            raw_sources = raw.get("sources")
            if not isinstance(raw_sources, list):
                raise ReadOnlyQueryError("可置换材料字段缺失，结果未采用。")
            ticket, spirit = _int(raw.get("ticket")), _int(raw.get("spirit"))
            if (ticket is None or ticket < 0) and (spirit is None or spirit < 0):
                raise ReadOnlyQueryError("材料置换相关余额缺失，结果未采用。")
            valid = []
            for source in raw_sources:
                if not isinstance(source, dict):
                    continue
                name = _text(source.get("name"), 42)
                count = _int(source.get("count"))
                if not name or count is None or count <= 0:
                    continue
                level = _int(source.get("level"))
                kind = _text(source.get("kind"), 12) or "材料"
                valid.append((name, count, kind, level))
            rows = []
            for name, count, kind, level in valid[:24]:
                detail = kind + (f" · 等阶 {level}" if level is not None and level >= 0 else "")
                rows.append({"title": f"{name} ×{count}", "detail": detail})
            total_count = sum(row[1] for row in valid)
            facts = [{"label": "可置换物品", "value": f"{len(valid)} 种"}, {"label": "库存总量", "value": f"{total_count} 件"}]
            if ticket is not None and ticket >= 0:
                facts.append({"label": "当前点券", "value": str(ticket)})
            if spirit is not None and spirit >= 0:
                facts.append({"label": "当前灵魂", "value": str(spirit)})
            summary = f"发现 {len(valid)} 种可置换物品 · 共 {total_count} 件"
            return self._result(query_id, summary, facts, rows, "仅盘点可向同组低阶置换的装备、木矿布与进阶材料及余额；等阶和组别来自原脚本清单。没有传 --source、--target 或 --count，不发送置换请求、不移动或消耗物品，也不变动货币。", len(valid) > 24)
        if query_id == "fashion_online":
            stored, target = _int(raw.get("stored_seconds")), _int(raw.get("target_seconds"))
            day = _text(raw.get("day"), 10)
            if not day or target is None or target <= 0 or stored is None or stored < 0:
                raise ReadOnlyQueryError("在线任务日期、目标或服务器进度缺失，结果未采用。")
            activity = _text(raw.get("activity_status"), 32)
            reason = _text(raw.get("activity_reason"), 56)
            end = _text(raw.get("activity_end"), 48)
            facts = [
                {"label": "服务器已存进度", "value": f"{stored} 秒 / 目标 {target} 秒"},
                {"label": "记录日期", "value": day},
            ]
            present = raw.get("present")
            if isinstance(present, bool):
                facts.append({"label": "任务存在", "value": "是" if present else "否"})
            if isinstance(raw.get("claimed"), bool) or isinstance(raw.get("ready"), bool):
                claimed = "是" if raw.get("claimed") is True else "否"
                ready = "是" if raw.get("ready") is True else "否"
                facts.append({"label": "领取标记", "value": f"已标记领取 {claimed} · 可领取标记 {ready}"})
            quest_status = _int(raw.get("quest_status"))
            if quest_status is not None:
                facts.append({"label": "任务状态码", "value": str(quest_status)})
            if activity:
                label = activity + (f" · {reason}" if reason else "")
                facts.append({"label": "活动状态", "value": label})
            if end:
                facts.append({"label": "活动窗口", "value": end})
            summary = f"服务器已存本日在线 {stored} / {target} 秒" + (f" · {activity}" if activity else "")
            return self._result(query_id, summary, facts, [], "仅采用原脚本最后一次快照里的服务器已存秒数、任务标记和活动信息；不展示本次连接时长、进程内估算、账号或存档标识，也不据此确认奖励到账。没有等待、提交任务、领取奖励或消耗资源。")
        if query_id == "union_warehouse":
            if raw.get("error_kind"):
                reasons={"not_member":"当前存档未加入联盟。","config":"联盟仓库配置不可用，请先同步游戏配置。","stock":"服务器联盟仓库库存格式异常，未采用。","bag":"当前背包材料资料不完整，未采用。","server":"服务器拒绝读取联盟仓库。","quota":"联盟仓库额度或贡献资料格式异常。","invalid":"联盟仓库读取结果无效。"}
                raise ReadOnlyQueryError(reasons.get(raw.get("error_kind"),reasons["invalid"])+" 没有交易或重试。")
            raw_rows, raw_bag = raw.get("rows"), raw.get("bag")
            stone, jade = _int(raw.get("stone")), _int(raw.get("jade"))
            used = {name: _int(raw.get(name)) for name in ("buyUsed", "contributionBuyUsed", "sellUsed")}
            if not isinstance(raw_rows, list) or not isinstance(raw_bag, list) or stone is None or jade is None or stone < 0 or jade < 0 or any(value is None or value < 0 for value in used.values()):
                raise ReadOnlyQueryError("联盟仓库、库存或今日额度字段缺失，结果未采用。")
            warehouse = []
            for item in raw_rows:
                if not isinstance(item, dict):
                    continue
                name = _text(item.get("name"), 34)
                stock, quantity_per, limit = _int(item.get("stock")), _int(item.get("buyCount")), _int(item.get("buyMax"))
                currency, cost = _int(item.get("currency")), _number(item.get("currentCost"))
                if not name or stock is None or quantity_per is None or limit is None or currency is None or cost is None or stock < 0 or quantity_per < 0 or limit < 0:
                    continue
                currency_label = {101026007: "魂石", 101026013: "魂玉"}.get(currency, "其他货币")
                warehouse.append((name, stock, quantity_per, limit, currency_label, cost))
            bag = []
            for item in raw_bag:
                if not isinstance(item, dict):
                    continue
                name, count = _text(item.get("name"), 34), _int(item.get("count"))
                if name and count is not None and count > 0:
                    bag.append((name, count))
            rows = []
            for name, stock, quantity_per, limit, currency_label, cost in warehouse:
                rows.append({"title": f"联盟仓库 · {name} ×{stock}", "detail": f"单次数量 {quantity_per} · 参考花费 {cost} {currency_label} · 今日限购额度 {limit} 次（全局已用 {used['buyUsed']} 次）"})
            for name, count in bag:
                rows.append({"title": f"我的材料 · {name} ×{count}", "detail": f"个人持有 {count} 件 · 可作捐献库存候选"})
            facts = [
                {"label": "当前魂石", "value": str(stone)},
                {"label": "当前魂玉", "value": str(jade)},
                {"label": "仓库在库品类", "value": f"{len(warehouse)} 种"},
                {"label": "今日购买额度已用", "value": f"材料 {used['buyUsed']} 次 · 贡献 {used['contributionBuyUsed']} 次"},
                {"label": "今日捐献额度已用", "value": f"{used['sellUsed']} 次"},
            ]
            if "materialBuyMax" in raw:
                material_limit=_int(raw.get("materialBuyMax"))
                facts.append({"label":"职务材料购买额度","value":str(material_limit) if material_limit is not None and material_limit>=0 else "未核实"})
            contribution = _int(raw.get("contribution"))
            if contribution is not None and contribution >= 0:
                facts.insert(2, {"label": "联盟贡献", "value": str(contribution)})
            bag_total = sum(count for _, count in bag)
            facts.append({"label": "个人可捐献材料", "value": f"{len(bag)} 种 · 共 {bag_total} 件"})
            summary = f"仓库在库 {len(warehouse)} 种 · 可捐献材料 {len(bag)} 种 · 魂石 {stone} / 魂玉 {jade}"
            skipped = len(raw_rows) + len(raw_bag) - len(rows)
            if skipped:
                facts.append({"label": "未列入明细", "value": f"{skipped} 条（空项或字段不完整）"})
            if not rows and skipped:
                raise ReadOnlyQueryError("联盟物品记录均无法核对，不作为空仓库。")
            truncated = False
            note = "联盟库存与个人材料分开统计，联盟容量未提供；参考花费由原脚本按今日已用购买额度估算，可能随次数变化，本快照不锁库存或价格。没有捐献、购买、自动补足、出售或移动物资，不展示角色名、联盟编号、账号、密码或内部物品编号。"
            return self._result(query_id, summary, facts, rows, note, truncated)
        if query_id == "black_market_status":
            return self._normalize_market(raw)
        if query_id == "time_energy_exchange":
            slot, energy, raw_items = _int(raw.get("slot")), _int(raw.get("energy")), raw.get("items")
            if slot is None or not 0 <= slot <= 7 or energy is None or energy < 0 or not isinstance(raw_items, list) or len(raw_items) != len(TIME_ENERGY_ITEMS):
                raise ReadOnlyQueryError("时光能量或兑换额度字段缺失，结果未采用。")
            rows = []
            budget = []
            zero_left = no_need_count = 0
            for raw_item, (expected_id, expected_name, expected_cost, expected_max) in zip(raw_items, TIME_ENERGY_ITEMS):
                if not isinstance(raw_item, dict):
                    raise ReadOnlyQueryError("时光能量兑换额度字段无效，结果未采用。")
                item_id, cost, left, weekly_max = (_int(raw_item.get("id")), _int(raw_item.get("energy_cost")),
                                                   _int(raw_item.get("left")), _int(raw_item.get("week_max")))
                name, target_state, no_need = raw_item.get("name"), _text(raw_item.get("target_state"), 60), raw_item.get("no_need")
                if (name != expected_name or item_id != expected_id or cost != expected_cost or weekly_max != expected_max
                        or left is None or not 0 <= left <= weekly_max or not target_state or not isinstance(no_need, bool)):
                    raise ReadOnlyQueryError("时光能量兑换额度与固定目录不一致，结果未采用。")
                budget.append(_boat_line(item_id, name, cost, left, weekly_max, target_state, no_need, energy))
                zero_left += int(left == 0)
                no_need_count += int(no_need)
                rows.append({
                    "title": f"{item_id} · {name}",
                    "detail": f"每次 {cost} 能量 · 周剩余 {left}/{weekly_max} · {target_state}" + ("（当前无须兑换）" if no_need else ""),
                })
            facts = [
                {"label": "当前时光能量", "value": str(energy)},
                {"label": "原版兑换项目", "value": f"{len(rows)} 项"},
                {"label": "周剩余为 0", "value": f"{zero_left} 项"},
                {"label": "当前无须兑换标记", "value": f"{no_need_count} 项"},
            ]
            summary = f"当前时光能量 {energy} · 原版提示无须兑换 {no_need_count} 项 · 周剩余为 0 共 {zero_left} 项"
            note = "按这次查询估算，各项共用同一份能量，不能直接相加。关卡组按首个有消耗的关卡计算。试算不兑换、不进入副本。"
            result = self._result(query_id, summary, facts, rows, note)
            result["boat"] = {"energy": energy, "items": budget}
            if type(raw.get("crystals")) is int and raw["crystals"] >= 0:
                result["boat"]["crystals"] = raw["crystals"]
            return result
        if query_id == "elite_stone_status":
            slot, today, stock = (_int(raw.get("slot")), _int(raw.get("today")), _int(raw.get("stock")))
            if (slot is None or not 0 <= slot <= 7 or today is None or not 0 <= today <= 4
                    or stock is None or stock < 0):
                raise ReadOnlyQueryError("万能强化石进度或库存字段无效，结果未采用。")
            gap = 4 - today
            rows = [
                {"title": "今日已获取进度", "detail": f"服务器记录今日已获取 {today}/4 · 按每日上限尚差 {gap} 次（差额不等于当前可执行次数）"},
                {"title": "背包库存", "detail": f"万能强化石 ×{stock} · 库存包含历史持有，不代表今日获取量"},
            ]
            facts = [
                {"label": "今日已获取", "value": f"{today} / 4"},
                {"label": "万能强化石库存", "value": str(stock)},
                {"label": "距每日上限差额", "value": f"{gap} 次"},
            ]
            summary = f"今日已获取 {today}/4 · 万能强化石库存 {stock} 个"
            note = "仅解析原版 --status 的固定进度行，不展示登录过程、角色名、账号、槽位或原始输出。今日已获取与背包库存是两个独立字段，库存包含历史持有；距上限差额也不代表有可用关卡、挑战资格或当天必得数量。没有传 --wait 或任何其它参数，没有创建或结算副本、翻牌、领取、出售或消耗物资。"
            return self._result(query_id, summary, facts, rows, note)
        if query_id == "activity_calendar":
            if not isinstance(raw, dict):
                raise ReadOnlyQueryError("限时活动日程格式无效，结果未采用。")
            observed_raw, source, activities = raw.get("observed_at"), raw.get("source"), raw.get("activities")
            try:
                if not isinstance(observed_raw, str) or len(observed_raw) > 40:
                    raise ValueError("observed_at")
                observed = datetime.fromisoformat(observed_raw)
                if observed.tzinfo is None or observed.utcoffset() != timedelta(hours=8):
                    raise ValueError("observed_at zone")
            except (TypeError, ValueError):
                raise ReadOnlyQueryError("限时活动日程的核对时间无效，结果未采用。") from None
            if (not isinstance(source, str) or len(source) > 80
                    or (source and not re.fullmatch(r"cg_config_out_cg1_[0-9]{8}_[0-9]+", source))
                    or not isinstance(activities, list) or not 1 <= len(activities) <= 64):
                raise ReadOnlyQueryError("限时活动日程的配置来源或清单无效，结果未采用。")
            allowed_statuses = ("open", "weekday_closed", "future", "expired", "unknown")
            clean, seen = [], set()
            for row in activities:
                if not isinstance(row, dict):
                    raise ReadOnlyQueryError("限时活动日程条目无效，结果未采用。")
                key, status, name = row.get("key"), row.get("status"), row.get("name")
                start, end = row.get("start"), row.get("end")
                if (not isinstance(key, str) or not re.fullmatch(r"RUN_[A-Z0-9_]{2,60}", key) or key in seen
                        or status not in allowed_statuses
                        or not isinstance(name, str) or not name or name.strip() != name or len(name) > 60
                        or not isinstance(start, str) or not isinstance(end, str)):
                    raise ReadOnlyQueryError("限时活动日程条目字段无效，结果未采用。")
                seen.add(key)
                if not start and not end:
                    if status != "unknown":
                        raise ReadOnlyQueryError("限时活动开放时间缺失，结果未采用。")
                    begin = finish = None
                else:
                    try:
                        if len(start) > 40 or len(end) > 40:
                            raise ValueError("range")
                        begin, finish = datetime.fromisoformat(start), datetime.fromisoformat(end)
                        if (begin.utcoffset() != timedelta(hours=8) or finish.utcoffset() != timedelta(hours=8)
                                or begin > finish):
                            raise ValueError("range")
                    except (TypeError, ValueError):
                        raise ReadOnlyQueryError("限时活动开放时间无效，结果未采用。") from None
                clean.append({"key": key, "status": status, "name": name, "start": start, "end": end,
                              "_begin": begin, "_finish": finish})
            priorities = {"open": 0, "weekday_closed": 1, "future": 2, "unknown": 3, "expired": 4}
            clean.sort(key=lambda row: (priorities[row["status"]], row["_finish"] or datetime.max.replace(tzinfo=timezone(timedelta(hours=8))), row["name"]))
            labels = {"open": "开放中", "weekday_closed": "今日非开放星期", "future": "尚未开始", "expired": "已过期", "unknown": "无法确认"}
            counts = {status: sum(row["status"] == status for row in clean) for status in allowed_statuses}
            rows = []
            for row in clean:
                if row["status"] == "expired":
                    continue
                if row["status"] == "unknown":
                    detail = "官方配置或关联表不足，本机无法确认排期；不代表活动未开放或没有资格。"
                else:
                    span = f"{row['start'][:16].replace('T', ' ')} → {row['end'][:16].replace('T', ' ')}"
                    detail = span + "（北京时间）"
                    if row["status"] == "weekday_closed":
                        detail += " · 当前处于非开放星期，本次不判断账号资格"
                rows.append({"title": f"{labels[row['status']]} · {row['name']}", "detail": detail})
            summary = f"开放中 {counts['open']} 项 · 即将开始 {counts['future']} 项 · 已过期 {counts['expired']} 项"
            if counts["weekday_closed"]:
                summary += f" · 非开放星期 {counts['weekday_closed']} 项"
            if counts["unknown"]:
                summary += f" · 无法确认 {counts['unknown']} 项"
            facts = [
                {"label": "当前开放", "value": f"{counts['open']} 项"},
                {"label": "配置收录", "value": f"{len(clean)} 项活动窗口"},
                {"label": "官方配置", "value": source.removeprefix("cg_config_out_") if source else "未识别"},
                {"label": "核对时间", "value": observed.strftime("%Y-%m-%d %H:%M") + "（北京时间）"},
            ]
            if counts["unknown"]:
                facts.append({"label": "无法确认", "value": f"{counts['unknown']} 项"})
            note = ("仅由内置只读适配器按核对时刻读取本机最新完整官方 Activity 与关联表；不读取账号存档、不登录游戏、不发送任何网络请求。"
                    "窗口来自当前本地配置，过期不代表官方已无新一期，开放也不代表本账号满足等级、次数、奖励或组队条件。"
                    "这里只提供排期，未参加、挑战、领取或自动执行任何限时活动。")
            return self._result(query_id, summary, facts, rows, note)
        if query_id == "pet_roster_status":
            if not isinstance(raw, dict):
                raise ReadOnlyQueryError("灵宠一览格式无效，结果未采用。")
            slot, pets = raw.get("slot"), raw.get("pets")
            loaded, truncated = raw.get("personalities_loaded"), raw.get("truncated")
            if (isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7
                    or not isinstance(loaded, bool) or not isinstance(truncated, bool)
                    or not isinstance(pets, list) or len(pets) > 80 or (truncated and len(pets) != 80)):
                raise ReadOnlyQueryError("灵宠一览字段无效，结果未采用。")
            clean_pets = []
            talent_specs = (("体质", "physical"), ("根骨", "bone"), ("潜力", "capacity"))
            qual_labels = ("生命", "回血", "攻击", "防御")
            slot_labels = ("护盔", "护甲", "爪套", "战靴")
            carried_labels = ("", "主角色", "副角色", "主角色、副角色")
            for pet in pets:
                if not isinstance(pet, dict):
                    raise ReadOnlyQueryError("灵宠条目无效，结果未采用。")
                name, character = pet.get("name"), pet.get("character")
                carried, team = pet.get("carried"), pet.get("team")
                level, power = pet.get("level"), pet.get("fightPower")
                if (not isinstance(name, str) or not name or name.strip() != name or len(name) > 42
                        or not isinstance(character, str) or not character or character.strip() != character or len(character) > 42
                        or carried not in carried_labels or not isinstance(team, bool)
                        or (level is not None and (isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 10**6))
                        or (power is not None and (isinstance(power, bool) or not isinstance(power, int) or not 0 <= power <= 10**9))):
                    raise ReadOnlyQueryError("灵宠条目字段无效，结果未采用。")
                talents_src, quals_src, gear_src = pet.get("talent"), pet.get("quals"), pet.get("equipment")
                if not isinstance(talents_src, list) or len(talents_src) != 3 or not isinstance(quals_src, list) or len(quals_src) != 4 or not isinstance(gear_src, list) or len(gear_src) != 4:
                    raise ReadOnlyQueryError("灵宠养成或装备字段无效，结果未采用。")
                talents = []
                for item, (label, _) in zip(talents_src, talent_specs):
                    if not isinstance(item, dict) or item.get("label") != label:
                        raise ReadOnlyQueryError("灵宠天赋字段无效，结果未采用。")
                    value, foster = item.get("value"), item.get("foster")
                    if ((value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10**9))
                            or isinstance(foster, bool) or not isinstance(foster, int) or not 0 <= foster <= 10**6):
                        raise ReadOnlyQueryError("灵宠天赋数值无效，结果未采用。")
                    talents.append({"label": label, "value": value, "foster": foster})
                quals = []
                for item, label in zip(quals_src, qual_labels):
                    if not isinstance(item, dict) or item.get("label") != label:
                        raise ReadOnlyQueryError("灵宠资质字段无效，结果未采用。")
                    value = item.get("value")
                    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10**9):
                        raise ReadOnlyQueryError("灵宠资质数值无效，结果未采用。")
                    quals.append({"label": label, "value": value})
                equipment = []
                for item, label in zip(gear_src, slot_labels):
                    if not isinstance(item, dict) or item.get("slot") != label:
                        raise ReadOnlyQueryError("灵宠装备字段无效，结果未采用。")
                    gear_name, gear_level = item.get("name"), item.get("level")
                    if (not isinstance(gear_name, str) or len(gear_name) > 42
                            or gear_name != gear_name.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in gear_name)
                            or (gear_level is not None and (isinstance(gear_level, bool) or not isinstance(gear_level, int) or not 0 <= gear_level <= 10**6))
                            or (not gear_name and gear_level is not None)):
                        raise ReadOnlyQueryError("灵宠装备字段无效，结果未采用。")
                    equipment.append({"slot": label, "name": gear_name, "level": gear_level})
                clean_pets.append({"name": name, "level": level, "fightPower": power, "team": team, "carried": carried,
                                   "character": character, "talent": talents, "quals": quals, "equipment": equipment})
            rows = []
            for pet in clean_pets:
                tags = (f" · {pet['carried']}携带" if pet["carried"] else "") + (" · 已上阵" if pet["team"] else "")
                level_text = f"Lv.{pet['level']}" if pet["level"] is not None else "等级未读取"
                power_text = f"{pet['fightPower']:,}" if pet["fightPower"] is not None else "未读取"
                talents_text = " / ".join(f"{item['label']} {item['value'] if item['value'] is not None else '未知'}" + (f"（培育 +{item['foster']}）" if item["foster"] else "") for item in pet["talent"])
                quals_text = " / ".join(f"{item['label']} {item['value'] if item['value'] is not None else '未知'}" for item in pet["quals"])
                rows.append({"title": f"{pet['name']} · {level_text}{tags}",
                             "detail": f"战力 {power_text} · 性格 {pet['character']} · 天赋 {talents_text} · 资质 {quals_text}"})
                gear_text = " / ".join(f"{item['slot']} {item['name']}" + (f" Lv.{item['level']}" if item["level"] is not None else "") if item["name"] else f"{item['slot']} 未读取到" for item in pet["equipment"])
                rows.append({"title": f"{pet['name']} · 灵宠装备", "detail": gear_text})
            rated = [pet for pet in clean_pets if pet["fightPower"] is not None]
            top = max(rated, key=lambda pet: pet["fightPower"], default=None)
            on_team = sum(pet["team"] for pet in clean_pets)
            def carried_name(role):
                return next((pet["name"] for pet in clean_pets if role in pet["carried"].split("、")), "未读取到")
            facts = [
                {"label": "持有灵宠", "value": f"{len(clean_pets)} 只"},
                {"label": "队伍标记", "value": f"{on_team} 只"},
                {"label": "主角色携带", "value": carried_name("主角色")},
                {"label": "副角色携带", "value": carried_name("副角色")},
                {"label": "最高记录战力", "value": f"{top['name']} {top['fightPower']:,}" if top else "暂无"},
            ]
            if not loaded:
                facts.append({"label": "性格配置", "value": "未加载，性格未识别"})
            summary = (f"持有 {len(clean_pets)} 只灵宠 · 上阵标记 {on_team} 只 · 最高记录战力 {top['name']} {top['fightPower']:,}" if top else f"持有 {len(clean_pets)} 只灵宠 · 暂无可用战力记录")
            note = ("仅由内置无参适配器读取当前存档：主副角色携带与背包中的同一灵宠去重，最多展示 80 只；战力按记录值降序。"
                    "性格名来自内置官方 PetCharacter 表；天赋显示扣除培育等级后的数值并单列培育，资质与装备等级为存档快照，未识别的值标为未知。"
                    "这是资料盘点，不是洗练、喂养、进阶、装备或阵容建议；没有发送任何养成、穿戴、替换、锁定或战斗请求，也未展示实体 ID、账号或原始存档。")
            return self._result(query_id, summary, facts, rows, note, truncated)
        if query_id == "role_records":
            active_slot = raw.get("active_slot")
            source = raw.get("slots")
            if isinstance(active_slot, bool) or not isinstance(active_slot, int) or not 0 <= active_slot <= 7 or not isinstance(source, list) or not 1 <= len(source) <= 8:
                raise ReadOnlyQueryError("存档槽位列表格式无效，结果未采用。")
            clean, seen = [], set()
            for row in source:
                if not isinstance(row, dict):
                    raise ReadOnlyQueryError("存档槽位记录无效，结果未采用。")
                index, status = row.get("index"), row.get("status")
                if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 7 or index in seen:
                    raise ReadOnlyQueryError("存档槽位编号无效，结果未采用。")
                if status is not None and (isinstance(status, bool) or not isinstance(status, int)):
                    raise ReadOnlyQueryError("存档槽位状态无效，结果未采用。")
                seen.add(index)
                members = {}
                for part in ("p1", "p2"):
                    member = row.get(part)
                    if member is None:
                        members[part] = None
                        continue
                    if not isinstance(member, dict):
                        raise ReadOnlyQueryError("存档角色资料无效，结果未采用。")
                    name, level = member.get("name"), member.get("level")
                    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
                        raise ReadOnlyQueryError("存档角色名无效，结果未采用。")
                    if level is not None and (isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100000):
                        raise ReadOnlyQueryError("存档角色等级无效，结果未采用。")
                    members[part] = {"name": name.strip(), "level": level}
                    title=member.get("activity_name")
                    if title in ("斗战胜佛","旃檀功德佛","瞬影天龙","显圣真君","净坛使者","金身罗汉","八部天龙","九尾圣狐"):
                        members[part]["activity_name"]=title
                clean.append({"index": index, "status": status, "p1": members["p1"], "p2": members["p2"]})
            clean.sort(key=lambda row: row["index"])
            rows = []
            for row in clean:
                members = [f"{label} {member['name']}" + (f" Lv.{member['level']}" if member["level"] is not None else "") for part, label in (("p1", "主角色"), ("p2", "副角色")) if (member := row[part]) is not None]
                if row["status"] == 1:
                    title, detail = "已有角色", " · ".join(members) if members else "服务器标记已有角色，但未返回角色摘要"
                elif row["status"] == 0:
                    title, detail = "空槽", "尚未创建角色；仅查看，未创建。"
                elif row["status"] == 3:
                    title, detail = "冻结", "角色槽位处于冻结/特殊状态；不切换、不创建。"
                else:
                    title, detail = "状态未知", f"服务器槽位状态 {row['status'] if row['status'] is not None else '未返回'}；不切换、不创建。"
                if row["index"] == active_slot:
                    detail += " · 本机当前选择的槽位"
                rows.append({"title": f"{slot_label(row['index'])} · {title}", "detail": detail})
            occupied = sum(row["status"] == 1 for row in clean)
            empty = sum(row["status"] == 0 for row in clean)
            other = len(clean) - occupied - empty
            facts = [{"label": "本机当前槽位", "value": slot_label(active_slot)}, {"label": "已有角色", "value": f"{occupied} 槽"}]
            if empty:
                facts.append({"label": "空槽位置", "value": "、".join(str(display_slot(row["index"])) for row in clean if row["status"] == 0)})
            if other:
                facts.append({"label": "其他/未知状态", "value": f"{other} 槽"})
            summary = f"{slot_label(active_slot)} 当前选中 · 已有角色 {occupied} 槽 · 空槽 {empty} 槽" + (f" · 其他 {other} 槽" if other else "")
            result = self._result(query_id, summary, facts, rows, "仅查询账号的存档槽位摘要；未进入任一存档、创建角色、切换本机槽位或发送写入。空槽是否可创建、已有角色是否可进入，以 4399 服务器实际规则为准。")
            result["structured"] = {"active_slot": active_slot, "slots": clean}
            return result
        if query_id == "main_stage_status":
            slot, slot_status = raw.get("slot"), raw.get("slot_status")
            source = getattr(getattr(self,"legacy",None), "app_dir", None)
            path = Path(source) / "main_custom_stages.json" if source and (Path(source) / "main_custom_stages.json").is_file() else Path(__file__).resolve().parents[1] / "engine/core/main_custom_stages.json"
            try:
                ids = [x["mid"] for x in json.loads(path.read_text(encoding="utf-8-sig"))]
                total = len(ids)
                if not total or ids != list(range(1,total+1)):
                    raise ValueError
            except (OSError,ValueError,KeyError,TypeError):
                raise ReadOnlyQueryError("主线清单不可用，请核对配置。")
            stages = raw.get("stages")
            if (isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7
                    or (slot_status is not None and (isinstance(slot_status, bool) or not isinstance(slot_status, int)))
                    or not isinstance(stages, list) or len(stages) != total):
                raise ReadOnlyQueryError("主线关卡进度字段无效，结果未采用。")
            clean = []
            for expected_mid, row in enumerate(stages, start=1):
                if not isinstance(row, dict):
                    raise ReadOnlyQueryError("主线关卡进度字段无效，结果未采用。")
                mid, name, passes = row.get("mid"), row.get("name"), row.get("passNum")
                if (isinstance(mid, bool) or not isinstance(mid, int) or mid != expected_mid
                        or not isinstance(name, str) or not name or name.strip() != name or len(name) > 40
                        or isinstance(passes, bool) or not isinstance(passes, int) or not 0 <= passes <= 1_000_000_000):
                    raise ReadOnlyQueryError("主线关卡进度字段无效，结果未采用。")
                clean.append({"mid": mid, "name": name, "passNum": passes})
            rows = []
            for row in clean:
                mid, passes = row["mid"], row["passNum"]
                if passes > 0:
                    check = "已有通关记录"
                elif mid == 1:
                    check = "首关无前置通关要求；是否可进入以实际战斗为准"
                elif clean[mid - 2]["passNum"] > 0:
                    check = "前一关已有记录，但本关尚无记录；实际能否进入以战斗为准"
                else:
                    check = "前一关尚无通关记录；内置刷图会阻止启动"
                rows.append({"title": f"{mid:02d} · {row['name']}", "detail": f"服务器通关记录 passNum {passes} · {check}"})
            recorded = [row["mid"] for row in clean if row["passNum"] > 0]
            missing = [row for row in clean if row["passNum"] == 0]
            cleared = len(recorded)
            farthest = clean[recorded[-1] - 1] if recorded else None
            next_missing = missing[0] if missing else None
            facts = [
                {"label": "已有通关记录", "value": f"{cleared} / {total} 关"},
                {"label": "最远有记录关卡", "value": f"{farthest['mid']} · {farthest['name']}" if farthest else "暂无记录"},
                {"label": "下一处尚无记录", "value": f"{next_missing['mid']} · {next_missing['name']}" if next_missing else f"{total} 关均已有记录"},
                {"label": f"最后关{clean[-1]['name']} passNum", "value": str(clean[-1]["passNum"])},
            ]
            summary = f"主线已有通关记录 {cleared}/{total} 关 · " + (f"下一处尚无记录：{next_missing['mid']} · {next_missing['name']}" if next_missing else f"全部 {total} 关均已有记录")
            note = (f"仅由内置无参适配器读取当前{slot_label(slot)}的通关次数快照（游戏记录状态 {slot_status if slot_status is not None else '未提供'}）。"
                    "passNum 是游戏保存的累计通关次数，不是本次刷图可挑战次数，也不能从它推算体力、门票、收益、奖励到账或必胜；"
                    "内置刷图的静态前置检查只核对前一关 passNum 是否大于 0，状态可能随游戏过程改变，实际能否进入与结算以服务器为准。"
                    "无记录且已解锁的关卡可由「首次挑战（首通）」流程真实创建副本并提交结算，回读确认 passNum 增加后才算首通；未读取或记录异常不会被当作可挑战。"
                    "本轮未创建副本、战斗、拾取或提交结算，也未展示账号、角色名、令牌或原始响应。")
            result = self._result(query_id, summary, facts, rows, note)
            # Kept alongside the display rows for the farm's read-only
            # preflight. These are the same validated, non-sensitive counts.
            groups=raw.get("first_groups")
            if isinstance(groups,list) and len(groups)<=7:
                safe=[]
                for group in groups:
                    if not isinstance(group,list) or len(group)!=2:continue
                    label,items=group
                    if label not in ("精英","绝煞","噩梦","上古蛮荒","神兽森林","天树王","万象古树") or not isinstance(items,list):continue
                    rows=[r for r in items[:500] if isinstance(r,list) and len(r)==2 and isinstance(r[0],str)
                          and 0<len(r[0])<=40 and (r[1] is None or type(r[1]) is int and 0<=r[1]<=10**9)]
                    if rows:safe.append([label,rows])
                if safe:result["first_groups"]=safe
            # Optional read-only classification: missing / zero / cleared /
            # invalid. Unknown stays invalid and is never treated as playable.
            flags=raw.get("record_states")
            if isinstance(flags,dict) and len(flags)==total:
                states={}
                ok=True
                for row in clean:
                    value=flags.get(str(row["mid"]))
                    if value not in ("missing","zero","cleared","invalid"):ok=False;break
                    states[str(row["mid"])]=value
                if ok:result["record_states"]=states
            group_flags=raw.get("first_states")
            if isinstance(group_flags,list) and result.get("first_groups"):
                by_label={group[0]:len(group[1]) for group in result["first_groups"]}
                checked={}
                for entry in group_flags:
                    if (not isinstance(entry,list) or len(entry)!=2 or entry[0] not in by_label
                            or not isinstance(entry[1],list) or len(entry[1])!=by_label[entry[0]]):continue
                    if any(v not in ("missing","zero","cleared","invalid") for v in entry[1]):continue
                    checked[entry[0]]=list(entry[1])
                if checked:result["first_states"]=checked
            counts = raw.get("manhuang")
            if isinstance(counts, list) and len(counts) == 13:
                result["manhuang"] = [n if type(n) is int and 0 <= n <= 10**9 else None for n in counts]
                extra = raw.get("mh_extra")
                if isinstance(extra,dict):
                    from .catalog import _local_mh_guide
                    limit = _local_mh_guide().get("limit")
                    remain, first = extra.get("remain"), extra.get("main48")
                    valid = type(limit) is int and type(remain) is int and 0 <= remain <= limit
                    result["mh_extra"] = {"remain": remain if valid else None,
                                          "main48": first if type(first) is int and 0 <= first <= 10**9 else None}
                    result["facts"].append({"label":"蛮荒共享宝箱", "value":f"剩余 {remain} 次" if valid else "待核对"})
                known = [n for n in result["manhuang"] if n is not None]
                result["facts"].append({"label":"蛮荒 · 已通关 / 待核对", "value":f"{sum(n > 0 for n in known)} / {13-len(known)}"})
            halo = raw.get("halo")
            if isinstance(halo, dict):
                remain = halo.get("remain")
                valid = type(remain) is int and 0 <= remain <= 10**9
                # Optional: older snapshots without halo stay readable. A
                # malformed value is shown as unknown, never guessed as zero.
                result["halo"] = {"remain": remain if valid else None}
                result["facts"].append({"label":"十绝阵奖励次数", "value":f"剩余 {remain} 次" if valid else "待核对"})
            result["structured"] = {"slot": slot, "slot_status": slot_status, "stages": clean}
            return result
        if query_id == "liveness_status":
            if not isinstance(raw, dict):
                raise ReadOnlyQueryError("成长活跃字段无效，结果未采用。")

            def count(value, maximum):
                return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum

            daily, weekly = raw.get("daily"), raw.get("weekly")
            claimed_daily, claimed_weekly = raw.get("daily_claimed"), raw.get("weekly_claimed")
            task_rows, tier_rows = raw.get("tasks"), raw.get("tiers")
            if not (count(daily, 10**7) and count(weekly, 10**7) and isinstance(claimed_daily, list) and isinstance(claimed_weekly, list)
                    and isinstance(task_rows, list) and isinstance(tier_rows, list) and tier_rows and len(task_rows) <= 80 and len(tier_rows) <= 30):
                raise ReadOnlyQueryError("成长活跃字段无效，结果未采用。")
            if any(not isinstance(value, str) or not value.isascii() or not value.isdigit() or not 0 < int(value) <= 1000 for value in claimed_daily + claimed_weekly):
                raise ReadOnlyQueryError("成长活跃领取记录无效，结果未采用。")
            tiers = []
            for row in tier_rows:
                if not isinstance(row, dict) or not count(row.get("id"), 1000) or row["id"] < 1 or not count(row.get("kind"), 1) or not count(row.get("need"), 10**7):
                    raise ReadOnlyQueryError("成长活跃里程碑无效，结果未采用。")
                tiers.append((row["id"], row["kind"], row["need"]))
            if len({item[0] for item in tiers}) != len(tiers):
                raise ReadOnlyQueryError("成长活跃里程碑无效，结果未采用。")
            tasks, seen_tasks = [], set()
            for row in task_rows:
                if (not isinstance(row, dict) or not count(row.get("id"), 10**7) or row["id"] < 1 or row["id"] in seen_tasks
                        or not isinstance(row.get("name"), str) or not row["name"].strip() or len(row["name"]) > 40
                        or not count(row.get("point"), 10000) or not count(row.get("status"), 3)
                        or not (row.get("current") is None or count(row.get("current"), 10**7))):
                    raise ReadOnlyQueryError("成长活跃任务无效，结果未采用。")
                seen_tasks.add(row["id"])
                tasks.append(row)
            daily_claimed = {int(value) for value in claimed_daily}
            weekly_claimed = {int(value) for value in claimed_weekly}
            d_claimed = sum(1 for rid, kind, _ in tiers if kind == 0 and rid in daily_claimed)
            w_claimed = sum(1 for rid, kind, _ in tiers if kind == 1 and rid in weekly_claimed)
            ready = [row for row in tasks if row["status"] == 2]
            reached = [(rid, kind, need) for rid, kind, need in sorted(tiers, key=lambda x: (x[1], x[2], x[0]))
                       if (rid in daily_claimed if kind == 0 else rid in weekly_claimed) is False and (daily if kind == 0 else weekly) >= need]
            labels = {0: "未接取（服务器状态 0）", 1: "未可领取（服务器状态 1）", 2: "可领取（服务器状态 2）", 3: "已领取（服务器状态 3）"}
            rows = []
            for row in sorted(tasks, key=lambda x: x["id"]):
                detail = "配置活跃点 +%d · %s" % (row["point"], labels[row["status"]])
                if row["current"] is not None:
                    detail += " · 回包进度值 %d" % row["current"]
                rows.append({"title": row["name"], "detail": detail})
            for rid, kind, need in sorted(tiers, key=lambda x: (x[1], x[2], x[0])):
                claimed = rid in (daily_claimed if kind == 0 else weekly_claimed)
                state_text = "已领取" if claimed else ("积分已达标，待实际领取" if (daily if kind == 0 else weekly) >= need else "当前积分未达此档")
                rows.append({"title": ("今日" if kind == 0 else "本周") + "活跃 %d 分档" % need, "detail": state_text})
            summary = "今日活跃 %d 分 · 本周活跃 %d 分 · 可领任务 %d 项 · 待领里程碑 %d 档" % (daily, weekly, len(ready), len(reached))
            facts = [
                {"label": "今日活跃度", "value": str(daily) + " 分"},
                {"label": "本周活跃度", "value": str(weekly) + " 分"},
                {"label": "今日里程碑已领", "value": "%d 档" % d_claimed},
                {"label": "本周里程碑已领", "value": "%d 档" % w_claimed},
                {"label": "任务可领取（快照）", "value": "、".join(row["name"] for row in ready) if ready else "暂无"},
                {"label": "达标未领里程碑", "value": "、".join(("今日" if kind == 0 else "本周") + str(need) + "分" for _, kind, need in reached) if reached else "暂无"},
            ]
            note = ("仅由内置无参只读适配器读取登录时的当前存档，对照本机官方 Liveness/LivenessReward 配置。状态 2 只表示该快照里服务器标记可领，"
                    "不保证现在仍可领，也不等于奖励已到账；本查询不刷新、不接取、不提交、不领取。同一请求回包里的进度值只展示数字，单位以游戏界面为准；"
                    "不展示原始回包、账号、Cookie 或令牌。真正执行可在每日任务勾选「每日活跃」，由独立写入适配器重新判断并提交。")
            return self._result(query_id, summary, facts, rows, note)
        if query_id == "pvp_status":
            pvp, pet = raw.get("pvp"), raw.get("pet")
            if not isinstance(pvp, dict):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")

            def optional_count(value, maximum):
                return value is None or (isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum)

            def flag(name):
                value = pvp.get(name)
                if not isinstance(value, bool):
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                return value

            found, reported, season_present = flag("task_found"), flag("task_progress_reported"), flag("season_present")
            status, steps = pvp.get("task_status"), pvp.get("task_progress")
            if not optional_count(status, 10_000) or (status is not None and isinstance(status, bool)) or not optional_count(steps, REFERENCE_PVP_TARGET):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            if (status is not None and isinstance(status, bool)) or (steps is not None and isinstance(steps, bool)):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            if (not found and (status is not None or steps is not None or reported)) or (found and reported and steps is None) or (found and status == REFERENCE_PVP_TARGET and steps != REFERENCE_PVP_TARGET):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            earned, limit = pvp.get("daily_earned"), pvp.get("daily_limit")
            if not optional_count(earned, 1_000_000) or (earned is not None and isinstance(earned, bool)) or isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10_000:
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            stats = {name: pvp.get(name) for name in ("matches", "wins", "losses", "escape")}
            if any(not optional_count(value, 2_000_000_000) or isinstance(value, bool) for value in stats.values()):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            if not season_present and any(value is not None for value in stats.values()):
                raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
            clean_pet = None
            if pet is not None:
                if not isinstance(pet, dict):
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                grade = pet.get("grade_name")
                if not isinstance(grade, str) or not grade or grade.strip() != grade or len(grade) > 40:
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                level, score, coins = pet.get("level"), pet.get("score"), pet.get("coins")
                if not optional_count(level, 10_000) or (level is not None and (isinstance(level, bool) or level < 1)):
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                if any(not optional_count(value, 1_000_000_000_000) or isinstance(value, bool) for value in (score, coins)):
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                pet_wins, pet_losses, pet_escape = (pet.get(name) for name in ("wins", "losses", "escape"))
                if any(not optional_count(value, 1_000_000_000) or isinstance(value, bool) for value in (pet_wins, pet_losses, pet_escape)):
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                pet_earned, pet_limit = pet.get("daily_earned"), pet.get("daily_limit")
                if not optional_count(pet_earned, 1_000_000) or (pet_earned is not None and isinstance(pet_earned, bool)) or isinstance(pet_limit, bool) or not isinstance(pet_limit, int) or not 1 <= pet_limit <= 10_000:
                    raise ReadOnlyQueryError("对战状态字段无效，结果未采用。")
                clean_pet = {"grade_name": grade, "level": level, "score": score, "wins": pet_wins, "losses": pet_losses, "escape": pet_escape, "daily_earned": pet_earned, "daily_limit": pet_limit, "coins": coins}

            rows = []
            if not found:
                task_detail = "服务器未返回这项每日任务记录；参考实现提示领取后可能不再出现，因此不据此断定已完成或可领奖。"
            elif steps is None:
                task_detail = f"服务器返回任务记录（状态 {status if status is not None else '未返回'}），但进度字段无法识别；不据此推算完成度。"
            elif status == REFERENCE_PVP_TARGET and not reported:
                task_detail = "服务器任务状态为 3，参考实现按每日目标 3 显示；仅表示任务记录，不推定奖励可领或已到账。"
            elif not reported:
                task_detail = f"服务器未返回进度计数，参考实现按 0 展示（0/{REFERENCE_PVP_TARGET}）；任务状态 {status if status is not None else '未返回'}，不据此推断已完成或可领奖。"
            else:
                task_detail = f"整理进度 {steps}/{REFERENCE_PVP_TARGET} · 服务器任务状态 {status if status is not None else '未返回'} · 目标 3 来自参考实现；仅表示任务记录，不推定奖励可领或已到账。"
            rows.append({"title": "斗神大会 · 今日任务", "detail": task_detail})
            if earned is None:
                coin_detail = f"服务器未返回今日计数；不按 0 推定，也不表示今日尚未获得乱斗币。配表参考上限 {limit}。"
            else:
                coin_detail = f"今日已获计数 {earned}/{limit}，与灵宠乱斗共享；这是计数而非持有余额，也不保证达到上限前仍可匹配或获得奖励。"
            rows.append({"title": "斗神大会 · 今日乱斗币计数", "detail": coin_detail})
            if all(value is None for value in stats.values()):
                season_detail = "服务器当前未返回胜场、负场、匹配或逃跑计数；不表示 0 胜 0 负，也不推断可参赛或可领奖。"
            else:
                season_detail = " · ".join((
                    "匹配 " + (str(stats["matches"]) if stats["matches"] is not None else "未返回") + " 场",
                    "胜 " + (str(stats["wins"]) if stats["wins"] is not None else "未返回"),
                    "负 " + (str(stats["losses"]) if stats["losses"] is not None else "未返回"),
                    "逃跑计数 " + (str(stats["escape"]) if stats["escape"] is not None else "未返回"),
                )) + "；只在服务器返回时展示，不按本机时钟推算处罚剩余时间。"
            rows.append({"title": "斗神大会 · 赛季统计", "detail": season_detail})
            if not found:
                task_display = "记录未返回"
            elif not reported and status == REFERENCE_PVP_TARGET:
                task_display = "状态标记 3/3（未返回独立进度计数）"
            elif not reported:
                task_display = f"进度未返回（状态 {status if status is not None else '未返回'}）"
            elif steps is not None:
                task_display = f"{steps}/3"
            else:
                task_display = "进度未知"
            facts = [
                {"label": "斗神今日任务记录", "value": task_display},
                {"label": "今日共享乱斗币计数", "value": f"{earned}/{limit}" if earned is not None else f"未返回（上限 {limit}）"},
                {"label": "斗神赛季统计", "value": "未返回" if all(value is None for value in stats.values()) else " · ".join(
                    label + " " + (str(value) if value is not None else "未返回")
                    for label, value in (("胜", stats["wins"]), ("负", stats["losses"]), ("场次", stats["matches"]), ("逃跑计数", stats["escape"]))
                )},
            ]
            if clean_pet is None:
                rows.append({"title": "灵宠乱斗 · 战绩未返回", "detail": "getPetPVPInfo 未返回可识别的段位战绩；不按 0 分、0 胜或未参赛推定。"})
            else:
                p = clean_pet
                rows.append({"title": "灵宠乱斗 · 段位与积分", "detail": f"段位 {p['grade_name']} · 等级档 {p['level'] if p['level'] is not None else '未返回'} · 积分 {p['score'] if p['score'] is not None else '未返回'}；段位名按内置 PvpGrade 配表映射。"})
                rows.append({"title": "灵宠乱斗 · 战绩记录", "detail": " · ".join((
                    "胜 " + (str(p["wins"]) if p["wins"] is not None else "未返回") + " 场",
                    "负 " + (str(p["losses"]) if p["losses"] is not None else "未返回") + " 场",
                    "escape 字段计数 " + (str(p["escape"]) if p["escape"] is not None else "未返回"),
                )) + "；这是服务器记录的计数快照，不把历史战果当作下一场胜负预测。"})
                pet_daily = f"今日已获计数 {p['daily_earned']}/{p['daily_limit']}" if p["daily_earned"] is not None else f"今日已获计数未返回（不按 0 推定，配表上限 {p['daily_limit']}）"
                rows.append({"title": "灵宠乱斗 · 乱斗币", "detail": f"持有余额 {p['coins'] if p['coins'] is not None else '未返回'} · {pet_daily}；余额不等于今日获得量，配表上限来自 PetBattleHelper。"})
                facts.extend([
                    {"label": "灵宠乱斗段位", "value": p["grade_name"] + (f" · {p['score']:,} 分" if p["score"] is not None else "")},
                    {"label": "灵宠乱斗胜/负", "value": "胜 " + (str(p["wins"]) if p["wins"] is not None else "未返回") + " / 负 " + (str(p["losses"]) if p["losses"] is not None else "未返回") + (" · 逃跑计数 " + str(p["escape"]) if p["escape"] is not None else "")},
                    {"label": "灵宠乱斗币余额", "value": f"{p['coins']:,}" if p["coins"] is not None else "未返回"},
                ])
            summary = ("斗神今日任务 " + task_display + " · 灵宠乱斗 " + (
                (clean_pet["grade_name"] + (f" {clean_pet['score']:,} 分" if clean_pet["score"] is not None else "")) if clean_pet is not None else "战绩未返回"
            ) + " · 乱斗币余额 " + (f"{clean_pet['coins']:,}" if clean_pet is not None and clean_pet["coins"] is not None else "未返回") + " · " + (
                f"今日共享计数 {earned}/{limit}" if earned is not None else "今日共享计数未返回"
            ))
            note = ("只读快照来自内置引擎进入当前存档取得的信息，以及一次 petPvpHandler.getPetPVPInfo 查询。"
                    "斗神每日任务参考目标 3、每日乱斗币共享配表上限与灵宠段位名称均只用于辅助阅读，不代表奖励资格、匹配资格或固定收益；"
                    "服务器未返回的字段保持“未返回”，不按 0、负数或本地时间补齐。本次未匹配、取消匹配、准备、入房、加载、发送操作或技能、结束或提交胜负、逃跑、领奖、购买或修改角色，"
                    "也不展示账号、角色名、对手、原始战报或响应。")
            return self._result(query_id, summary, facts, rows, note)
        raise ReadOnlyQueryError("未知的只读查询。")

    def _normalize_market(self, raw):
        """Whitelist the strict --status report; never surface raw replies or identity."""
        if not isinstance(raw, dict) or type(raw.get("schema")) is not int or raw.get("schema") != 1 or raw.get("ok") is not True:
            raise ReadOnlyQueryError("黑市只读回执格式无效，结果未采用。")

        def number(value, label, low=0, high=10 ** 12):
            if type(value) is not int or not low <= value <= high:
                raise ReadOnlyQueryError(f"黑市{label}字段无效，结果未采用。")
            return value

        def flag(value, label):
            if type(value) is not bool:
                raise ReadOnlyQueryError(f"黑市{label}字段无效，结果未采用。")
            return value

        name_ok = lambda value, limit: isinstance(value, str) and 0 < len(value.strip()) <= limit and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
        observed = raw.get("observed_at")
        try:
            observed_at = datetime.fromisoformat(observed) if isinstance(observed, str) and len(observed) <= 40 else None
        except ValueError:
            observed_at = None
        if observed_at is None or observed_at.utcoffset() != timedelta(hours=8):
            raise ReadOnlyQueryError("黑市观察时间无效，结果未采用。")
        policy_id, version = raw.get("policy_id"), raw.get("config_version")
        if not isinstance(policy_id, str) or not re.fullmatch(r"[0-9a-f]{16}", policy_id):
            raise ReadOnlyQueryError("黑市策略标识无效，结果未采用。")
        if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", version):
            raise ReadOnlyQueryError("黑市配置版本无效，结果未采用。")
        activity = flag(raw.get("activity"), "活动标记")
        spirit, ticket, yuanbao = (number(raw.get(key), label) for key, label in (("spirit", "灵魂余额"), ("ticket", "点券余额"), ("yuanbao", "元宝余额")))
        vip_level = number(raw.get("vip_level"), "VIP 等级", 0, 8)
        known = flag(raw.get("free_known"), "免费刷新状态")
        used, limit, remaining = (raw.get(key) for key in ("free_used", "free_limit", "free_remaining"))
        limit = number(limit, "免费刷新上限", 0, 100)
        if known:
            used = number(used, "免费刷新已用次数", 0, 1000000)
            remaining = number(remaining, "免费刷新剩余次数", 0, 100)
            if remaining != max(0, limit - used):
                raise ReadOnlyQueryError("黑市免费刷新计数不一致，结果未采用。")
        elif used is not None or remaining is not None:
            raise ReadOnlyQueryError("黑市未确认的刷新计数格式无效，结果未采用。")
        bag = raw.get("bag_limits")
        if not isinstance(bag, dict) or set(bag) != {"材料", "消耗品"}:
            raise ReadOnlyQueryError("黑市背包容量字段无效，结果未采用。")
        bag_limits = {key: number(bag[key], f"{key}背包容量", 0, 1000000) for key in bag}
        raw_offers = raw.get("offers")
        if not isinstance(raw_offers, list) or not 1 <= len(raw_offers) <= 200:
            raise ReadOnlyQueryError("黑市商品列表无效，结果未采用。")
        offers, seen = [], set()
        for item in raw_offers:
            if not isinstance(item, dict):
                raise ReadOnlyQueryError("黑市商品记录无效，结果未采用。")
            sid, pid, name = item.get("id"), item.get("product_id"), item.get("name")
            if not isinstance(sid, str) or not re.fullmatch(r"[0-9]{1,30}", sid) or sid in seen:
                raise ReadOnlyQueryError("黑市商品编号无效或重复，结果未采用。")
            if not isinstance(pid, str) or not re.fullmatch(r"[0-9]{1,30}", pid) or not name_ok(name, 120):
                raise ReadOnlyQueryError("黑市商品身份无效，结果未采用。")
            seen.add(sid)
            count, price, inventory = (number(item.get(key), key, 1 if key in ("count", "price") else 0, 1000000000) for key in ("count", "price", "inventory"))
            currency, kind = item.get("currency"), item.get("inventory_kind")
            if currency not in ("灵魂", "点券") or kind not in ("材料", "消耗品"):
                raise ReadOnlyQueryError("黑市标价或背包类型无效，结果未采用。")
            bought, buyable = flag(item.get("bought"), "已购标记"), flag(item.get("buyable"), "可购标记")
            four_fold, needs_slot, room = (flag(item.get(key), key) for key in ("four_fold_ticket", "new_slot_needed", "has_slot_room"))
            eligible = flag(item.get("eligible_now"), "当前可购标记")
            affordable = item.get("affordable")
            if currency == "点券":
                if affordable is not None or buyable or eligible:
                    raise ReadOnlyQueryError("黑市点券展示项越过了只读边界，结果未采用。")
            else:
                affordable = flag(affordable, "灵魂余额充足标记")
                if not buyable or four_fold or needs_slot != (inventory == 0):
                    raise ReadOnlyQueryError("黑市灵魂商品状态不一致，结果未采用。")
                if not needs_slot and not room:
                    raise ReadOnlyQueryError("黑市已有堆叠的格位标记不一致，结果未采用。")
                if eligible != bool(not bought and affordable and room):
                    raise ReadOnlyQueryError("黑市当前可购标记不一致，结果未采用。")
                if affordable != (spirit >= price):
                    raise ReadOnlyQueryError("黑市灵魂可负担标记不一致，结果未采用。")
            offers.append({
                "id": sid, "product_id": pid, "name": name, "count": count, "price": price,
                "currency": currency, "bought": bought, "buyable": buyable, "affordable": affordable,
                "four_fold_ticket": four_fold, "inventory": inventory, "inventory_kind": kind,
                "new_slot_needed": needs_slot, "has_slot_room": room, "eligible_now": eligible,
            })
        rows = []
        for item in offers:
            if item["currency"] == "点券":
                state = "仅展示 · 非灵魂购买"
            elif item["bought"]:
                state = "本批已购"
            elif item["eligible_now"]:
                state = "当前可购"
            else:
                state = "当前不可购"
            stock = f" · 当前持有 {item['inventory']}（{item['inventory_kind']}）"
            slot = " · 需新品格" if item["new_slot_needed"] else ""
            rows.append({
                "title": f"{state} · {item['name']}",
                "detail": f"编号 {item['id']} · {item['price']} {item['currency']} / ×{item['count']}{stock}{slot}",
            })
        soul_offers = [item for item in offers if item["currency"] == "灵魂"]
        eligible_now = sum(int(item["eligible_now"]) for item in soul_offers)
        already = sum(int(item["bought"]) for item in offers)
        free_text = f"{used}/{limit}（剩余 {remaining}）" if known else "存档未返回（保持未知）"
        facts = [
            {"label": "灵魂", "value": str(spirit)}, {"label": "点券", "value": str(ticket)},
            {"label": "元宝", "value": str(yuanbao)}, {"label": "VIP 等级", "value": str(vip_level)},
            {"label": "今日免费刷新", "value": free_text},
        ]
        summary = f"黑市 {len(offers)} 项 · 灵魂可购 {eligible_now} 项 · 已购 {already} 项 · 灵魂 {spirit}"
        note = "只读行情，不代表奖励到账；当前可购仅依据本次返回的库存、格位、余额和购买标记。不会购买、刷新或消耗物品；点券/折扣商品不开放本入口。刷新或购买后的实际变化仍须重新读取确认。"
        result = self._result("black_market_status", summary, facts, rows, note)
        result["market"] = {
            "observed_at": observed_at.isoformat(timespec="seconds"), "policy_id": policy_id,
            "config_version": version, "activity": activity, "spirit": spirit, "ticket": ticket,
            "yuanbao": yuanbao, "vip_level": vip_level, "free_known": known, "free_used": used,
            "free_limit": limit, "free_remaining": remaining, "bag_limits": bag_limits,
            "eligible_count": eligible_now, "bought_count": already, "offers": offers,
        }
        return result

    def _result(self, query_id, summary, facts, rows, note, truncated=False, **extra):
        item = BY_ID[query_id]
        clean_facts = [{"label": _text(fact["label"], 30), "value": redact_text(fact["value"], 160)} for fact in facts]
        clean_rows = [{"title": redact_text(row["title"], 90), "detail": redact_text(row["detail"], 180)} for row in rows]
        result = {
            "id": query_id,
            "label": item["label"],
            "summary": redact_text(summary, 180),
            "facts": clean_facts,
            "rows": clean_rows,
            "truncated": bool(truncated),
            "note": note,
        }
        result.update(extra)
        return result
