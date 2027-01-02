"""Static task catalog for 懒月工作台 v0.3.

The complete 88-switch matrix and its six original task pages are extracted
statically from the public zm5-toolbox desktop assistant.  Sixteen switches
also carry the detailed, sectioned policy editor introduced in v0.2.
"""
from __future__ import annotations

import copy
from functools import lru_cache
import json
from pathlib import Path

VERSION = "1.0"
_STAGE_DATA = json.loads(
    (Path(__file__).with_name("data") / "stages.json").read_text(encoding="utf-8")
)
_ELITE_DAILY_ROWS = json.loads(
    (Path(__file__).with_name("data") / "elite_daily_tasks.json").read_text(encoding="utf-8")
)
# 来自内置最新官方 Dungeon.json（cg1_20261214_1）。这些是服务器关卡 ID，
# 与旧版固定“最高已通关关 / 最高已通关层”的自动入口共用同一组池子。
_TEN_STAGE_ROWS = (
    ("400101", "玄冥宫"), ("400201", "普明宫"), ("400301", "纣绝宫"),
    ("400401", "太和宫"), ("400501", "纠纶宫"), ("400601", "明晨宫"),
    ("400701", "神华宫"), ("400801", "碧真宫"), ("400901", "七非宫"),
    ("401001", "肃英宫"), ("401101", "蛇之炼狱"), ("401201", "蝎之炼狱"),
    ("401301", "蟾之炼狱"), ("401401", "蛛之炼狱"), ("401501", "蚣之炼狱"),
)
_NINE_STAGE_ROWS = (
    ("100011", "九宫玄塔一层"), ("100021", "九宫玄塔二层"),
    ("100031", "九宫玄塔三层"), ("100041", "九宫玄塔四层"),
    ("100051", "九宫玄塔五层"), ("100061", "九宫玄塔六层"),
    ("100071", "九宫玄塔七层"), ("100081", "九宫玄塔八层"),
    ("100091", "九宫玄塔九层"),
    ("100101", "精英九宫玄塔-第1层"), ("100102", "精英九宫玄塔-第2层"),
    ("100103", "精英九宫玄塔-第3层"), ("100104", "精英九宫玄塔-第4层"),
    ("100105", "精英九宫玄塔-第5层"), ("100106", "精英九宫玄塔-第6层"),
    ("100107", "精英九宫玄塔-第7层"), ("100108", "精英九宫玄塔-第8层"),
    ("100109", "精英九宫玄塔-第9层"),
    ("100201", "四象宝塔-持国天王"), ("100202", "四象宝塔-增长天王"),
    ("100203", "四象宝塔-广目天王"), ("100204", "四象宝塔-多闻天王"),
    ("100301", "七宝玲珑塔-托塔天王·一"),
    ("100302", "七宝玲珑塔-托塔天王·二"),
    ("100303", "七宝玲珑塔-托塔天王·三"),
)


def _selectable_stages(rows):
    return [{"value": value, "label": value + " " + name, "description": ""}
            for value, name in rows]


def _choices(*items):
    """Build choice objects from (value, label, description[, badge])."""
    out = []
    for item in items:
        value, label, description, *badge = item
        row = {"value": value, "label": label, "description": description}
        if badge:
            row["badge"] = badge[0]
        out.append(row)
    return out


def _staged_choices(rows, descriptions=False):
    if not descriptions:
        return [{"value": r["value"], "label": r["label"], "description": ""} for r in rows]
    return [dict(r) for r in rows]


def _choice(key, label, default, choices, help_text, *, kind="choice", visible_if=None):
    return {
        "key": key, "label": label, "type": kind, "default": default,
        "choices": choices, "help": help_text, "visible_if": visible_if or [],
    }


def _toggle(key, label, default, help_text, visible_if=None):
    return {
        "key": key, "label": label, "type": "toggle", "default": default,
        "help": help_text, "visible_if": visible_if or [],
    }


def _number(key, label, default, minimum, maximum, step, unit, help_text, visible_if=None):
    return {
        "key": key, "label": label, "type": "number", "default": default,
        "min": minimum, "max": maximum, "step": step, "unit": unit,
        "help": help_text, "visible_if": visible_if or [],
    }


def _text(key, label, default, help_text, *, placeholder="", max_length=2000,
          visible_if=None):
    return {
        "key": key, "label": label, "type": "text", "default": default,
        "placeholder": placeholder, "max_length": max_length,
        "help": help_text, "visible_if": visible_if or [],
    }


_TASKS = [
    # ── 每日福利 ────────────────────────────────────────────────
    {
        "key": "vip-gift", "label": "VIP 礼包", "note": "领取今日免费礼包",
        "short_summary": "免费礼包 · 不花点券",
        "rules": ["仅领取当前账号今日可领的免费礼包", "不会购买、续费或消耗点券"],
        "options": [],
    },
    {
        "key": "monthcard", "label": "每日月卡", "note": "月卡奖励只领当前存档",
        "short_summary": "已开通才领 · 不续费",
        "rules": ["只领取当前存档已开通月卡的每日奖励", "未开通月卡时自动跳过", "不会额外购买或续费月卡"],
        "options": [],
    },
    {
        "key": "fulushou", "label": "福禄寿", "note": "三个福神分别计算免费次数",
        "rules": [
            "福、禄、寿分别计次，本周解锁的战斗也计入一次",
            "免费次数用尽后跳过，不花点券补次数",
        ],
        "options": [
            _choice("mode", "执行次数", "all", _choices(
                ("all", "用完剩余免费次数", "福、禄、寿各自把当天的免费次数全部打完", "默认"),
                ("once", "每项只打 1 次", "每个福神各完成 1 次后停止，剩余免费次数保留"),
            ), "选择如何消耗今天剩余的免费次数。"),
        ],
        "summary": lambda o: "每项用完免费次数" if o["mode"] == "all" else "每项只打 1 次",
    },
    {
        "key": "shanfa-like", "label": "善法堂点赞", "note": "每天免费点赞 1 次",
        "short_summary": "免费点赞 1 次",
        "rules": ["每天仅点赞 1 次", "只使用免费次数"],
        "options": [],
    },

    # ── 成长养成 ────────────────────────────────────────────────
    {
        "key": "alliance", "label": "联盟贡献", "note": "需已加入联盟",
        "short_summary": "日常贡献 · 未入盟跳过",
        "rules": ["需已加入联盟，未加入时自动跳过", "仅执行每日贡献，不消耗点券"],
        "options": [],
    },
    {
        "key": "learn", "label": "学艺", "note": "有师父时每天免费 1 次",
        "short_summary": "有师父才执行 · 免费 1 次",
        "rules": ["需有师父，没有师父时自动跳过", "只使用当天免费学艺次数"],
        "options": [],
    },
    {
        "key": "teach", "label": "授课", "note": "有徒弟时每天免费 1 次",
        "short_summary": "有徒弟才执行 · 免费 1 次",
        "rules": ["需有徒弟，没有徒弟时自动跳过", "只使用当天免费授课次数"],
        "options": [],
    },
    {
        "key": "stove", "label": "聚灵池", "note": "VIP6 及以上每日免费 1 次",
        "short_summary": "VIP6+ 免费 1 次 · 不投石",
        "rules": ["仅 VIP6 及以上使用每日免费 1 次", "只聚灵，不投入聚灵石，不花点券"],
        "options": [],
    },
    {
        "key": "fairy", "label": "幻兽派遣", "note": "先领已完成奖励，再安排派遣",
        "rules": ["只使用当前已有的派遣槽位，不额外购买", "领取奖励和重新派遣的顺序由下方开关控制"],
        "options": [
            _toggle("claim_first", "先领奖，再重新派遣", True,
                    "开启时先领取已完成奖励，再安排新一轮；关闭时跳过领奖，直接重新派遣。"),
        ],
        "summary": lambda o: "先领奖再重派" if o["claim_first"] else "跳过领奖直接重派",
    },

    # ── 副本挑战 ────────────────────────────────────────────────
    {
        "key": "forest", "label": "神兽森林", "note": "速通、手打或只看材料",
        "rules": [
            "自动选关：按角色等级取最高已开启关；明确提示战力不足时回退一关，仍不足就停止",
            "自动扫荡若目标未通关，会先尝试挑战 1 次并占用共享次数。仅已通关关卡能扫荡，指定关卡不会自动降关",
            "每天共享最多 4 次；每次扫荡按 10 点速通能量预检，不足即停，不花点券补扫",
            "预览只看本轮怪物与材料，不进入副本、不消耗次数",
        ],
        "options": [
            _choice("mode", "本轮做法", "sweep", _choices(
                ("sweep", "速通扫荡", "每次消耗 10 点速通能量；会使用剩余次数，不补扫", "耗能"),
                ("manual", "固定关卡手打", "只打选定的那一关，具体次数看下方上限，不消耗速通能量"),
                ("preview", "只看本轮怪物和材料", "不进入副本、不出手、不消耗任何次数"),
            ), "自动扫荡可能先挑战一次；只查看材料不进入副本。"),
            _choice("stage", "手打哪一关", "auto", [
                {"value": "auto", "label": "自动选最高已开启关", "description": "按角色等级判断；战力不足时回退一关", "badge": "默认"},
                *_staged_choices(_STAGE_DATA["forest"], descriptions=True),
            ], "只在「固定关卡手打」时生效。", visible_if=[{"key": "mode", "in": ["manual"]}]),
            _number("manual_limit", "手打计划次数", 4, 1, 2147483647, 1, "次",
                    "只限制手打或未通关补打，不影响扫荡次数。",
                    visible_if=[{"key": "mode", "in": ["manual"]}]),
            _number("sweep_limit", "扫荡计划次数", 4, 1, 2147483647, 1, "次",
                    "未通关时的补打也计入计划次数，按剩余可用次数执行。",
                    visible_if=[{"key":"mode","in":["sweep"]},{"key":"sweep_use_all","in":[True]}]),
            _toggle("sweep_use_all", "扫荡时使用计划次数", True,
                    "关闭时每轮只扫荡 1 次，保留其余次数下次再用。",
                    visible_if=[{"key": "mode", "in": ["sweep"]}]),
        ],
        "summary": lambda o: {
            "sweep": lambda: "自动扫荡（每次耗10能量） · " + ("未通关先挑战 · 共享最多%d次" % min(4,o.get("sweep_limit",4)) if o.get("sweep_use_all", True) else "只扫 1 次"),
            "manual": lambda: "手打 · " + o.get("stage_display", "自动选关") + " · 最多 " + str(o.get("manual_limit", 4)) + " 次",
            "preview": lambda: "只看怪物和材料 · 不消耗次数",
        }[o["mode"]](),
    },
    {
        "key": "pet-trial", "label": "灵宠试炼", "note": "自动判断扫荡或手打",
        "rules": [
            "未通关的关卡不会直接扫荡，先手打一次再继续所选做法",
            "只使用剩余免费挑战或扫荡次数，不购买次数",
        ],
        "options": [
            _choice("mode", "本轮做法", "auto", _choices(
                ("auto", "自动判断", "未通关先手打；能扫荡则扫荡，否则手打", "默认"),
                ("sweep", "只扫荡", "只使用剩余免费扫荡次数，不能扫荡时跳过，不强行手打"),
                ("manual", "只手打", "只使用挑战次数，不消耗扫荡次数"),
            ), "不确定选哪个时，自动判断最省心。"),
            _number("manual_limit", "手打次数上限", 4, 1, 12, 1, "次",
                    "只限制手打；扫荡不受这个数字影响。",
                    visible_if=[{"key": "mode", "in": ["auto", "manual"]}]),
            _toggle("sweep_use_all", "扫荡时用完剩余免费次数", True,
                    "关闭时只扫荡 1 次，把其余次数保留下来。",
                    visible_if=[{"key": "mode", "in": ["auto", "sweep"]}]),
        ],
        "summary": lambda o: (
            ("只扫荡 · " if o["mode"] == "sweep" else ("自动判断 · " if o["mode"] == "auto" else "只手打 · "))
            + ("扫荡 1 次" if (o["mode"] != "manual" and not o["sweep_use_all"]) else
               ("扫荡用完免费次数" if o["mode"] == "sweep" else "手打最多 " + str(o["manual_limit"]) + " 次"))
        ),
    },
    {
        "key": "elite", "label": "精英副本", "note": "从第 1 关推进，可调起点和体力线",
        "rules": [
            "已满 2 次每日奖励的关卡自动跳过，不浪费体力",
            "仅使用现有体力，不购买体力",
            "遇到未解锁或无法通过的关卡立即停止本轮推进",
        ],
        "options": [
            _choice("start", "从哪一关开始", "30010",
                    _staged_choices(_STAGE_DATA["elite"]),
                    "按列表顺序逐关向后推进，不会倒回前面的关卡。", kind="select"),
            _number("max_stages", "本次最多推进", 10, 1, 80, 1, "关",
                    "包含起点关卡；达到这个数量就结束，哪怕体力还有剩余。"),
            _choice("stamina_stop", "体力剩多少时停", "below20", _choices(
                ("below20", "低于 20 就停", "每关开始前若体力低于 20，保留剩余体力并结束本轮", "推荐"),
                ("below10", "低于 10 就停", "每关开始前若体力低于 10，再结束本轮，适合想多推一关时"),
                ("never", "不设体力门槛", "只要开始前够打当前关就继续，不额外预留体力"),
            ), "这是每一关开始前的检查条件，不会把体力刷到负数。", kind="select"),
        ],
        "summary": lambda o: (
            o.get("start_display", "") + " 起 · ≤" + str(o["max_stages"]) + " 关 · " +
            {"below20": "体力<20停", "below10": "体力<10停", "never": "不设体力线"}[o["stamina_stop"]]
        ),
    },
    {
        "key": "nightmare", "label": "噩梦副本", "note": "可选关卡、次数和扫荡前的留币线",
        "rules": [
            "只处理所选关卡，不会临时改打其他关",
            "优先使用剩余免费次数；是否改手打由下方开关决定",
            "扫荡前先检查噩梦币余额，低于留币线就停止扫荡，不花点券补币",
        ],
        "options": [
            _choice("stage", "选择关卡", "40270", _staged_choices(_STAGE_DATA["nightmare"]),
                    "这里只打一关；想刷多关，可以另建一次演练或改选其他关卡。", kind="select"),
            _number("runs", "本次最多完成", 3, 1, 20, 1, "次",
                    "只统计成功完成挑战或扫荡的次数，失败不计入。"),
            _choice("mode", "战斗方式", "sweep", _choices(
                ("sweep", "优先扫荡", "有剩余免费扫荡次数就扫荡；没有时再看是否改手打", "推荐"),
                ("manual", "只手打", "不消耗扫荡次数，最多打上面设置的次数"),
            ), "先定方式；只有扫荡才会用到下面的留币线。"),
            _toggle("fallback_manual", "扫荡次数用完后改手打", False,
                    "开启后还有挑战次数就继续手打；关闭时直接结束这个任务。",
                    visible_if=[{"key": "mode", "in": ["sweep"]}]),
            _number("coin_floor", "扫荡后至少保留噩梦币", 0, 0, 50, 1, "枚",
                    "扫荡前预扣本次费用：余额若会低于这个数就不扫荡。填 0 表示不预留。",
                    visible_if=[{"key": "mode", "in": ["sweep"]}]),
        ],
        "summary": lambda o: (
            o.get("stage_display", "") + " · " + str(o["runs"]) + " 次 · " +
            ("扫荡" + ("→手打" if o["fallback_manual"] else "") + " · 留币≥" + str(o["coin_floor"])
             if o["mode"] == "sweep" else "只手打")
        ),
    },
    {
        "key": "halo", "label": "光环副本", "note": "点亮水晶后怎么翻牌",
        "rules": ["仅使用剩余免费次数，不额外购买次数", "每次先点亮水晶，再按下方策略翻牌"],
        "options": [
            _number("runs", "本次最多完成", 3, 1, 20, 1, "次", "按成功点亮的轮次计数。"),
            _choice("flip", "点亮后怎么翻牌", "all", _choices(
                ("all", "全部翻开", "翻完本轮所有牌，适合不想逐张判断时", "默认"),
                ("free", "只翻免费牌", "只翻免费次数，付费牌保持原样"),
                ("none", "不翻牌", "只点亮水晶并领取基础奖励，一张牌也不翻"),
            ), "翻牌方式只影响本轮领取的奖励，不会购买翻牌次数。"),
        ],
        "summary": lambda o: str(o["runs"]) + " 次 · " + {"all": "全翻", "free": "只翻免费牌", "none": "不翻牌"}[o["flip"]],
    },
    {
        "key": "tower", "label": "玲珑宝塔", "note": "自动选最高层，也可指定连续五层",
        "rules": [
            "每段包含连续 5 层，按当前选择的区间从上往下打",
            "只使用现有免费次数，不购买挑战次数",
        ],
        "options": [
            _choice("range", "打哪一段", "auto", [
                {"value": "auto", "label": "自动：最高已解锁的那 5 层", "description": "不用记层数，按当前进度判断", "badge": "默认"},
                *_staged_choices(_STAGE_DATA["tower"], descriptions=True),
            ], "自动最省心；想补前面的层，也可以直接指定区间。", kind="select"),
            _number("rounds", "本次最多打几轮", 1, 1, 5, 1, "轮", "每轮处理所选区间的 5 层。"),
            _choice("on_fail", "某层失败后", "stop", _choices(
                ("stop", "结束本轮", "不在同一处反复尝试，保留剩余次数下次再打", "默认"),
                ("skip", "跳过这一层继续", "继续尝试后面的层，已经通过的层不会重打"),
            ), "失败不会消耗免费通关次数，但可能用掉本次尝试机会。"),
        ],
        "summary": lambda o: (
            ("自动选层" if o["range"] == "auto" else o["range"]) + " · " +
            str(o["rounds"]) + " 轮 · " + ("失败即停" if o["on_fail"] == "stop" else "失败跳层")
        ),
    },
    {
        "key": "manhuang", "label": "蛮荒副本", "note": "可选关卡、队伍方式和共享宝箱",
        "rules": [
            "仅使用现有免费次数，不额外购买",
            "选择邀请队友：若当前无法邀请，会跳过该任务，不会强行单人进入",
            "共享宝箱最多累积 10 次，领取策略由下方选择",
        ],
        "options": [
            _choice("stage", "打哪一关", "auto", [
                {"value": "auto", "label": "自动：最高已开放关卡", "description": "按当前进度选择，不固定到某关", "badge": "默认"},
                *_staged_choices(_STAGE_DATA["manhuang"], descriptions=True),
            ], "自动按已开放的最高关处理；固定关卡只打所选那一关。", kind="select"),
            _choice("team", "队伍方式", "solo", _choices(
                ("solo", "单人挑战", "不需要队友，自己进入", "默认"),
                ("invite", "邀请队友", "优先邀请在线队友；无法邀请时跳过，不改单人"),
            ), "拿不准时选单人，不依赖好友在线。", kind="select"),
            _choice("chest", "共享宝箱怎么处理", "keep", _choices(
                ("keep", "保留，不打开", "把共享宝箱留到需要时再领，不影响每日累积", "推荐"),
                ("claim", "本轮结束后领取", "副本完成后，把当前可领取的共享宝箱领掉"),
            ), "这里只决定共享宝箱，不影响通关奖励。", kind="select"),
            _number("runs", "本次最多挑战", 1, 1, 10, 1, "次", "只计成功完成的次数，不额外购买机会。"),
        ],
        "summary": lambda o: (
            ("自动选关" if o["stage"] == "auto" else o.get("stage_display", "")) + " · " +
            str(o["runs"]) + " 次 · " + ("单人" if o["team"] == "solo" else "邀队友") + " · " +
            ("留箱" if o["chest"] == "keep" else "领箱")
        ),
    },
]

_GROUPS = [
    {"id": "daily-benefits", "title": "每日福利", "icon": "gift",
     "tasks": ["vip-gift", "monthcard", "fulushou", "shanfa-like"]},
    {"id": "growth", "title": "成长养成", "icon": "sprout",
     "tasks": ["alliance", "learn", "teach", "stove", "fairy"]},
    {"id": "dungeon", "title": "副本挑战", "icon": "shield",
     "tasks": ["forest", "pet-trial", "elite", "nightmare", "halo", "tower", "manhuang"]},
]

TASKS = {}
for _task in _TASKS:
    TASKS[_task["key"]] = _task
for _group in _GROUPS:
    for _key in _group["tasks"]:
        TASKS[_key]["group"] = _group["title"]
        TASKS[_key]["group_id"] = _group["id"]

# Map the short v0.2 demo keys to the real switch names used by the original.
_LEGACY_KEYS = {
    "vip-gift": "RUN_VIP_GIFT",
    "monthcard": "RUN_MONTHCARD_REWARD",
    "fulushou": "RUN_FLUSHOU",
    "shanfa-like": "RUN_SHANFA_LIKE",
    "alliance": "RUN_DEVOTE",
    "learn": "RUN_APPRENTICE_LEARN",
    "teach": "RUN_APPRENTICE_TEACH",
    "stove": "RUN_STOVE",
    "fairy": "RUN_FAIRY_REWARD",
    "forest": "RUN_FOREST",
    "pet-trial": "RUN_PET_TOWER",
    "elite": "RUN_ELITE",
    "nightmare": "RUN_DEMON_TOWER",
    "halo": "RUN_HALO",
    "tower": "RUN_DEMON_TOWER2",
    "manhuang": "RUN_MANHUANG",
}
ALIASES = {old: new for old, new in _LEGACY_KEYS.items()}
_SOURCE = json.loads((Path(__file__).with_name("catalog.json")).read_text(encoding="utf-8"))
_PAGE_IDS = {
    "日常任务1": "daily-1",
    "日常任务2": "daily-2",
    "新手任务": "growth-tasks",
    "日常副本": "daily-dungeons",
    "活动副本": "limited-events",
    "周常副本／领奖": "weekly",
}
_SOURCE_PAGE = {}
for _page_title, _keys in _SOURCE["pages"].items():
    for _key in _keys:
        _SOURCE_PAGE[_key] = _page_title
# The original UI includes this switch through its union assertion rather than
# inside TASK_PAGES; it is presented with the first daily page there.
_SOURCE_PAGE.setdefault("RUN_ACCEPT_DAILY_TASKS", "日常任务1")

for _task in _TASKS:
    _old_key = _task["key"]
    _new_key = _LEGACY_KEYS.get(_old_key, _old_key)
    _task["key"] = _new_key
    _page_title = _SOURCE_PAGE.get(_new_key)
    if _page_title:
        _task["group"] = _page_title
        _task["group_id"] = _PAGE_IDS[_page_title]

TASKS = {_task["key"]: _task for _task in _TASKS}
for _source_task in _SOURCE["tasks"]:
    _key = _source_task["key"]
    _task = TASKS.get(_key)
    if _task is None:
        _page_title = _SOURCE_PAGE[_key]
        _task = {
            "key": _key,
            "label": _source_task["name"],
            "note": _source_task["note"],
            "short_summary": _source_task["note"],
            "rules": [_source_task["note"]],
            "options": [],
            "group": _page_title,
            "group_id": _PAGE_IDS[_page_title],
        }
        _TASKS.append(_task)
        TASKS[_key] = _task
    _task["original_name"] = _source_task["name"]
    _task["original_note"] = _source_task["note"]
    _task["original_default"] = _source_task["default"]
    _task["paid"] = _source_task["paid"]
    # The catalog keeps the original names visible to users.  A few earlier
    # design notes used friendlier aliases; those stay internal only.
    _task["label"] = _source_task["name"]

_GROUPS = [
    {
        "id": _PAGE_IDS[title],
        "title": title.replace("／", " / ").replace("日常任务", "任务 ").replace("新手任务", "成长任务"),
        "original_title": title,
        "tasks": list(keys),
    }
    for title, keys in _SOURCE["pages"].items()
]
for _group in _GROUPS:
    for _task in _TASKS:
        if _task["group_id"] == _group["id"] and _task["key"] not in _group["tasks"]:
            _group["tasks"].append(_task["key"])

# v0.30：把已经核对过免费保护的原版副本入口开放为真实任务。这里覆盖的是
# 用户可见的说明，避免旧目录里“可调策略/手打”等文字与实际固定入口不符。
_REAL_DUNGEON_GUIDES = {
    "RUN_WANXIANG": {
        "note": "丹熏山万象古树 · 免费挑战并领取共享宝箱",
        "short_summary": "免费2次 · 逐次核对点券与次数",
        "rules": [
            "固定进入丹熏山（300113）万象古树，不切换其它关卡。",
            "每次重新读取免费共享宝箱剩余次数；只挑战免费次数，最多2次，不购买。",
            "逐件领取掉落与共享宝箱，结算后核对点券余额不变、免费次数恰好减1；不符即停止。",
            "仅执行已核对的协议流程，不保证战力、奖励种类或掉率；异常不当作成功。",
        ],
        "summary": lambda o: "免费共享宝箱 · 最多2次 · 核对点券与次数",
    },
    "RUN_NINE_TOWER": {
        "note": "九宫玄塔、四象宝塔、七宝玲珑塔 · 可选关 · 免费共享额度",
        "short_summary": "自选层数/宝塔 · 通关或扫荡 · 不购买次数",
        "rules": [
            "可选九宫玄塔一至九层、精英九宫玄塔第1至9层、四象宝塔四位天王、七宝玲珑塔三层，或自动选最高已通关层。各层共享免费次数，每日免费3次；次数为0或未开放时不进入。",
            "通关：仅九宫玄塔一至九层优先走内置法宝材料宝箱房路线；其他宝塔走通用协议通关。宝箱路线不等于每次必掉法宝或心法材料，奖励与掉率以服务器结算为准。",
            "耗能扫荡：仅对当前存档已通关且服务器返回通关记录的所选层开放，每次需要10速通能量；不会购买能量、次数或花点券。未通关或能量不足时正常跳过。",
            "通过内置协议完成创建、拾取与结算，不是实时手操；不保证解锁资格、战力、通关或掉落。异常不算成功，不自动重试。",
        ],
        "summary": lambda o: (
            o.get("stage_display", "自动选关") + " · " +
            ("速通扫荡（每次耗10能量）" if o["mode"] == "sweep" else "协议通关") +
            " · 同一目标 · 免费共享≤3次"
        ),
    },
    "RUN_TEN": {
        "note": "十殿阎罗与五毒炼狱 · 15关可选 · 每日共享免费额度",
        "short_summary": "自选十殿或炼狱关 · 通关或扫荡 · 不购买次数",
        "rules": [
            "可选玄冥宫等十殿、蛇／蝎／蟾／蛛／蚣五毒炼狱共15关，或自动选当前存档已通关最高关；所选关须已开放，每日共享免费次数为3次，次数为0则不进入。",
            "协议通关使用创建、领取掉落与结算流程，不是实时手操；不保证战力、解锁资格、奖励种类或掉率。",
            "耗能扫荡：仅对当前存档已有通关记录的所选关开放，每次需要10速通能量；只走免费共享额度，不购买能量或次数、不花点券。未通关或能量不足时正常跳过。",
            "异常不算成功，停止后续并如实记录；不自动重试或把失败当完成。",
        ],
        "summary": lambda o: (
            o.get("stage_display", "自动选关") + " · " +
            ("速通扫荡（每次耗10能量）" if o["mode"] == "sweep" else "协议通关") +
            " · 同一目标 · 免费共享≤3次"
        ),
    },
    "RUN_STAR_MAZE": {
        "note": "星斗幻境 · 免费灵玉宝箱 · 参考协议走图（可能多次等待）",
        "short_summary": "仅免费奖励与普通重置 · 可能耗时较长",
        "rules": [
            "先核对并领取最高档灵玉宝箱；领取次数受服务器周计数与库存约束。周箱已领满则不重置走图。",
            "按参考协议读取地图、走节点、完成战斗/宝箱事件并结算，最多打通三大层；不是实时手操。",
            "商店只允许购买经服务器商品列表确认的星币馒头，点券/宝石消耗出现在回包即停止；不用点券领奖、复活或加体力。",
            "只使用免费领奖与普通重置；换图有次数与冷却限制，网络异常不触发重置。流程可能等待数分钟，且不保证通关/掉率。",
        ],
        "summary": lambda o: "免费灵玉宝箱 · 协议走图三大层 · 可能等待与冷却",
    },
    "RUN_NIGHTMARE_SKY": {
        "note": "每周两次免费额度 · 服务器指定本周关卡 · 可选本次尝试1或2次",
        "short_summary": "每周免费≤2次 · 仅打服务器指定关卡 · 逐次核对奖励",
        "rules": [
            "只打服务器本周指定的噩梦天树王关卡，不更换关卡、不用点券购买次数。",
            "先只读核对已通关700301且出战角色战力≥50万的解锁门槛；无法确认或不足时跳过。",
            "每次开始前重新读取周次数、点券和背包；只使用免费次数，本周最多合计2次。",
            "通过专用开始、宝箱拾取、专用结算并核对奖励入包与次数减一；异常或未确认不算成功，不自动重试。",
        ],
        "summary": lambda o: f"本周服务器指定关卡 · 本次最多{o['times']}次 · 免费额度最多2次",
    },
    "RUN_CLOUD_LADDER": {
        "label": "登云梯 · 免费投掷与档位领奖",
        "original_name": "登云梯 · 免费投掷与档位领奖",
        "note": "当期开放的限时活动 · 只领已达档位 · 只用每日免费与格内赠送投掷",
        "short_summary": "仅免费次数 · 逐次核对钱包与进度 · 不购买投掷",
        "rules": [
            "启动时及每次写请求前读取最新活动配置，仅当登云梯仍在开放期才执行。",
            "只领取服务器进度已达到且已领记录中没有的档位；逐档刷新核对，进度异常或未确认已领就停止，不重发。",
            "仅使用每日1次免费投掷，以及当前格事件为赠送投掷时继续；按计划投掷，次数耗尽或到达120进度即停，不用点券补次数、买积分或再次挑战。",
            "每次领奖或投掷前后核对点券、元宝、消耗字段与最终活动进度；异常立即停止。投掷落点和奖励以服务器为准，不保证收益，不是实时手操。",
        ],
        "summary": lambda o: (
            "只领已达档位 · 不投掷" if o.get("mode", "claim") == "claim"
            else f"先领奖再免费投掷 · 最多{o.get('rolls', '12')}次"
        ),
    },
}
TASKS["RUN_ANCIENT_FORMULA"].update({
        "key": "RUN_ANCIENT_FORMULA",
        "label": "炼制丹方 · 免费炼制与任务领奖",
        "original_name": "炼制丹方 · 免费炼制与任务领奖",
        "group": "活动副本",
        "group_id": "limited-events",
        "note": "当期开放的限时活动 · 只领已完成丹方任务 · 可选免费材料炼制一次",
        "short_summary": "只领已完成任务 · 可选免费材料炼制一次 · 不升炉不购买不出售",
        "paid": False,
        "rules": [
            "启动时及每次写请求前读取最新活动配置，仅当炼制丹方仍在开放期才执行；不沿用旧脚本的全炼、升炉、售丹流程。",
            "只领取服务器任务列表标记为可领的丹方任务；每项核对钱包与无正消耗，领取后重新读取任务确认为已领，未确认即停且不重发。",
            "可选炼制最多一次：炉阶、火候、六种配比和15个配方均来自最新官方表；只选当前炉与火候未完成且四种免费材料足额的配方，冷却中或条件不符不发炼制请求。",
            "炼制只按官方配比投入现有材料，不升炉、不清冷却、不花点券元宝、不购买材料、不自动出售；先按官方物品分类检查成品与药渣的背包格，数量不足就跳过，再核对材料扣减、成品或失败药渣及丹方完成记录，合法未成也不重试，结果不明立即停止。",
        ],
        "options": [
            _choice("mode", "本轮做法", "claim", _choices(
                ("claim", "只领已完成任务", "仅领取服务器标记为已完成的丹方任务奖励，不炼制，不改炉阶或冷却。", "默认"),
                ("refine", "领奖后炼制一次", "领奖后按官方配方投入现有材料最多炼制一次；不升炉、不购买、不出售，未成或异常不重试。"),
            ), "默认只领已完成任务；炼制一次是单独选择，不等同于旧脚本的连续全炼。"),
            _choice("recipe", "炼制哪个丹方", "auto", [
                {"value": "auto", "label": "自动选一个可炼配方",
                 "description": "按官方配方编号，选当前炉阶与火候匹配、本重火未完成且四种材料足额的第一项。"},
                *[{"value": rid, "label": name + "（%d阶）" % level,
                    "description": "官方配方 %s，成品 %s；实际只用当前炉阶与火候对应的材料配比。" % (rid, product)}
                  for rid, name, level, product in (
                      ("9001001", "明目丹方", 1, "101048106"), ("9001002", "镇毒丹方", 1, "101048107"),
                      ("9001003", "回元丹方", 1, "101048108"), ("9001004", "增气丹方", 1, "101048109"),
                      ("9001005", "安神丹方", 1, "101048110"), ("9001006", "培元丹方", 2, "101048111"),
                      ("9001007", "养魂丹方", 2, "101048112"), ("9001008", "驻颜丹方", 2, "101048113"),
                      ("9001009", "护脉丹方", 2, "101048114"), ("9001010", "破厄丹方", 2, "101048115"),
                      ("9001011", "菩提丹方", 2, "101048116"), ("9001012", "不灭仙凰丹方", 3, "101048117"),
                      ("9001013", "九炼归元丹方", 3, "101048118"), ("9001014", "九天蕴仙丹方", 3, "101048119"),
                      ("9001015", "极帝丹方", 4, "101048120"),
                  )],
            ], "指定配方若不在当前炉阶或火候、已完成或材料不足，会跳过，不换配方、不购买材料。", visible_if=[{"key": "mode", "in": ["refine"]}]),
        ],
        "summary": lambda o: (
            "只领已完成任务 · 不炼制" if o.get("mode", "claim") == "claim"
            else "领奖后 → " + o.get("recipe_display", "自动选可炼配方") + " · 最多炼制1次"
        ),
    })

# v0.41：官方 cg1_20261214_1 本期凶兽入侵可遇到活动怪的普通主线。
# 每项为（关卡 ID，名称，出现率，出现后掉落率）；只给已通关候选使用。
_BEAST_STAGE_ROWS = (
    ("13", "灵蕴境", 15, 30), ("14", "施雨台", 15, 30), ("15", "雷鼓台", 15, 30),
    ("16", "灭劫天", 16, 36), ("17", "分界廊", 8, 18), ("18", "化世桥", 16, 36),
    ("19", "雷城官道", 17, 42), ("20", "天雷门", 17, 42), ("21", "雷罚殿", 17, 42),
    ("22", "暴风海", 9, 48), ("23", "听风崖", 18, 48), ("24", "神霄府", 18, 48),
    ("25", "汤谷", 9, 54), ("26", "虞渊", 19, 54), ("27", "云上界", 19, 54),
    ("28", "晓春园", 20, 60), ("29", "秋枫林", 20, 60), ("30", "积雪泉", 20, 60),
    ("31", "繁星海", 21, 66), ("32", "永月榭", 21, 66), ("33", "重日殿", 21, 66),
    ("34", "天宫口", 22, 72), ("35", "驱邪院", 22, 72), ("36", "紫微宫", 22, 72),
    ("37", "血湖莲池", 23, 78), ("38", "引魂路", 23, 78), ("39", "千诵梵音殿", 11, 26),
    ("40", "大千甘露门", 12, 28), ("41", "四方净土", 12, 28), ("42", "瑞光圣泉", 24, 84),
    ("43", "万里垂云", 25, 90), ("44", "七宝鹏首", 25, 90), ("45", "鲲腹莲池", 12, 30),
    ("46", "紫雾霞光顶", 26, 96), ("47", "琅环宝籍院", 26, 96), ("48", "东极妙严宫", 13, 32),
    ("51", "玄洲", 14, 34), ("54", "方丈岛", 14, 34),
)
TASKS["RUN_BEAST_INVASION"].update({
    "key": "RUN_BEAST_INVASION",
    "label": "凶兽入侵 · 免费主线寻宝箱",
    "original_name": "凶兽入侵 · 免费主线寻宝箱",
    "group": "活动副本",
    "group_id": "limited-events",
    "note": "当期开放的限时活动 · 免费普通主线寻活动怪 · 只拾取凶兽宝箱 · 可自选关卡与尝试场数",
    "short_summary": "官方当期候选38关可选 · 只捡活动宝箱 · 逐场回读计数",
    "paid": False,
    "rules": [
        "启动时读取最新官方活动与公共配置；仅当凶兽入侵处于开放期，且怪物号段、奖励道具与候选关映射有效时才执行，不沿用旧期活动。",
        "只选择当前官方普通主线候选且当前存档已通关的关卡；自动按出现率×掉落率择优，指定关卡未通关则跳过。每日上限取官方 dungeonActivityMax，今日计数已达上限不发开局请求。",
        "每场只走免费普通主线创建与结算，最多尝试所选场数；只拾取服务器本次下发、道具类型和编号与本期凶兽宝箱匹配的掉落，普通经验、材料、装备不拾取，不开启宝箱、不购买次数或道具。",
        "开局、拾取和结算逐场核对点券元宝、回包及无正消耗；结算后重新进档，活动计数必须恰好增加实际拾取的宝箱数量，否则或回包不明即停止且不重试、不补发失败结算。实际出现、奖励入包和结算以服务器为准，协议非实时手操，不保证场场遇到活动怪。",
    ],
    "options": [
        _choice("stage", "寻宝关卡", "auto", [
            {"value": "auto", "label": "自动选关（在已通关候选里择优）",
             "description": "按官方出现率×掉落率择优；不被旧脚本固定关卡限制，未通关的候选不会尝试。"},
            *[{"value": mid, "label": "%s %s（出现%s%% · 掉率%s%%）" % (mid, name, chance, prob),
               "description": "官方普通主线 %s；每场估算遇到活动宝箱机会为%s%%×%s%%=%s%%。" % (
                   name, chance, prob, ("%.4f" % (chance * prob / 100)).rstrip("0").rstrip("."))}
              for mid, name, chance, prob in _BEAST_STAGE_ROWS],
        ], "候选来自最新官方配置的本期活动怪出现表，仅列出普通主线；没有已通关候选或每日上限已满时不进入。"),
        _choice("attempts", "本次最多尝试几场", "6", _choices(*[
            (str(n), "最多%d场" % n, "最多尝试%d场免费普通主线；遇到活动宝箱并拾取结算后，达到今日上限即提前停止。" % n,
             "默认" if n == 6 else None) for n in range(1, 13)
        ]), "场数是本次免费尝试上限，不是购买次数；每场都会核对计数，不故意漏捡或卡上限。"),
    ],
    "summary": lambda o: (
        ("自动择优" if o.get("stage", "auto") == "auto"
         else str(o.get("stage_display", o.get("stage"))).split("（", 1)[0]) +
        " · 最多" + str(o.get("attempts", "6")) + "场 · 只捡凶兽宝箱"
    ),
})
# v0.42：把旧灵宠试炼目录转成独立可执行入口，不再沿用旧自动/手打/扫荡选项。
# 真实模式只清当前周天今日剩余；可选免费重置后再打一轮，计数不明不猜测、不付费。
TASKS["RUN_PET_TOWER"].update({
    "key": "RUN_PET_TOWER",
    "label": "灵宠试炼 · 每日六关与免费重置",
    "original_name": "灵宠试炼 · 每日六关与免费重置",
    "note": "当前周天六关 · 逐关协议通关并回读 · 可选核实免费重置后再打一轮 · 不升层不购买",
    "short_summary": "只打当前周天今日剩余 · 可选免费重置再一轮 · 不升层不购买",
    "paid": False,
    "rules": [
        "周天与六关来自当前官方配置。只处理服务器所在周天的今日剩余关卡，已有可用出战阵容才开局；今日已达六关上限则跳过，不切层、不改阵容。",
        "每关使用内置开局及结算协议，等待后提交胜场参数，并非实时手操；成功后必须重新进档看到该关次数达到当日上限，试炼石不回退、点券元宝不变才继续。奖励数量以服务器实际结果为准。",
        "选择「免费重置再一轮」时先清完当前六关；每日重置计数未达官方免费上限且仍有可用阵容（参考客户端，字段缺省或 null 视为 0），才免费重置一次并核对计数加一、六关清零、试炼石不变，再清一轮。计数畸形、已用尽或不明即不重置，不花点券或元宝购买。",
        "每次回包检查成功、错误、消耗及余额；出现正消耗、次数或进度不符、跨日、异常回包或请求结果不明即停止且不重试、不补发结算。",
    ],
    "options": [
        _choice("rounds", "本轮做法", "2", _choices(
            ("2", "今日剩余 + 免费重置再打一轮",
             "先清当前周天今日剩余六关；只在官方免费重置额度未用尽时重置一次，再清新一轮；回读确认计数加一。计数畸形或已用尽时只完成自然剩余，不付费。", "默认"),
            ("1", "只打今日剩余六关",
             "只补当前周天今天尚未通关的关卡，保留免费重置机会，不发送重置请求。"),
        ), "两种做法都只打当前周天，不切层；免费重置是可选上限，不是购买次数。"),
    ],
    "summary": lambda o: ("今日剩余 → 可核实免费重置再一轮" if o.get("rounds", "2") == "2"
                           else "只打今日剩余六关"),
})
# v0.43：旧强化石工具只保留强化石并自动出售其余奖励；真实入口改为
# 免费首翻、保留全部物品，按服务器实际结果逐项核对入包。
TASKS["RUN_ELITE_STONE"].update({
    "key": "RUN_ELITE_STONE",
    "label": "精英翻牌 · 每日免费首翻与奖励保留",
    "original_name": "精英翻牌 · 每日免费首翻与奖励保留",
    "note": "只用每日免费翻牌机会 · 保留全部物品不自动出售 · 逐次核对次数、钱包与实际入包",
    "short_summary": "最多4次免费首翻 · 保留全部奖励 · 不拾取、不出售、不购买",
    "paid": False,
    "rules": [
        "只从当前官方配置的80个精英关中，选择已通关、单关今日未达上限且免费首翻条件成立的关卡；不会为未通关关开局，也不会购买次数。",
        "每日免费翻牌机会以服务器已用计数和官方上限4为准，可从1至4次中选择本次最多尝试次数；用完、计数不明或背包预留格不足时跳过。强化石库存不等于今日次数，实际奖励以服务器发放为准，不保证每次都获得强化石。",
        "沿用内置开局、结算和翻首张免费牌协议，不拾取场景掉落、不续翻。所有物品奖励保留在背包，不自动出售，也不使用二级密码；两类背包须为剩余轮次预留格位。",
        "每步核对成功回包、消耗、点券元宝、每日重置时间、全局与单关次数及全部奖励的实际入包数量；出现正消耗、数量不符、未核对奖励或结果不明即停止，不重试、不补发、不盲记次数。",
    ],
    "options": [
        _choice("rounds", "本次最多免费翻牌次数", "4", _choices(
            ("4", "最多4次免费首翻", "按服务器剩余免费机会最多翻4次；实际次数不足或机会用完即停止。", "默认"),
            ("3", "最多3次免费首翻", "按服务器剩余免费机会最多翻3次，保留其余机会。"),
            ("2", "最多2次免费首翻", "按服务器剩余免费机会最多翻2次，保留其余机会。"),
            ("1", "只翻1次免费首牌", "只使用1次免费机会并核对奖励，保留其余机会。"),
        ), "仅使用服务器已有的免费首翻机会；不购买，不续翻。"),
    ],
    "summary": lambda o: "最多" + str(o.get("rounds", "4")) + "次免费首翻 · 保留全部奖励",
})
# v0.43：GM切磋。旧活动调度会挑难度并本地记次数；真实入口只运行独立
# 免费适配器，允许自选普通/噩梦，所有活动物品入包保留，不碰经验掉落。
TASKS["RUN_ACT_GM"].update({
    "key": "RUN_ACT_GM",
    "label": "GM切磋 · 免费挑战与活动道具",
    "original_name": "GM切磋 · 免费挑战与活动道具",
    "note": "当期限时活动 · 普通或噩梦自选 · 共享免费次数 · 拾取并保留全部活动道具",
    "short_summary": "自选普通或噩梦 · 共享每日免费2次 · 只拾取活动道具 · 不购买",
    "paid": False,
    "rules": [
        "仅在当期官方活动配置标记开放时执行；按最新配置核对活动映射、普通与噩梦关卡、共享每日上限及允许掉落的三种活动道具。",
        "两档共用每日免费次数（当前配置为2次）；可从1至2次中选择本次最多尝试次数，服务器已用完或可确认的剩余不足即停，不花点券或元宝补次数。",
        "沿用内置开局、拾取和结算协议；跳过经验掉落，仅拾取本期配置允许的活动道具并全部保留在普通背包，不自动出售或兑换。背包没有足够格位时不开始。",
        "每场核对成功回包与无消耗、钱包不变、每日标记与共享/单档次数、全部奖励实际入包；未出现活动道具也须计数恰增1。出现陌生掉落、奖励或计数不符、结果不明即停，不重试、不补结算。",
    ],
    "options": [
        _choice("difficulty", "选择切磋难度", "normal", _choices(
            ("normal", "普通 · GM切磋（普通）", "普通难度活动关；与噩梦共享每日免费次数。", "默认"),
            ("hard", "噩梦 · GM切磋（噩梦）", "官方配置中的噩梦难度；是否可战及奖励仍以服务器实际结果为准。"),
        ), "两档只影响开局关卡；每日免费上限由两档共享，不购买次数。"),
        _choice("rounds", "本次最多挑战几场", "2", _choices(
            ("2", "最多2场 · 用可确认的免费额度", "最多两场，实际以共享免费次数剩余为准；每次重新回读后再继续。", "默认"),
            ("1", "只挑战1场", "完成一场并核对次数与入包后停止，保留其余免费机会。"),
        ), "不是购买次数；当前官方共享免费上限为2次。"),
    ],
    "summary": lambda o: (
        ("普通" if o.get("difficulty", "normal") == "normal" else "噩梦")
        + " · 最多" + str(o.get("rounds", "2")) + "场 · 只拾取活动道具并保留"
    ),
})
# v0.45：按排期开放的同构镜像首领。只复用旧目录键与官方配置，
# 每次仍只走新的严格适配器；不沿用旧通用活动的全拾取和本地计数。
for _mirror_key, _mirror_title, _mirror_reward in (
    ("RUN_ACT_XTANG", "邪·唐僧", "邪僧宝箱、幻之精华"),
    ("RUN_ACT_XLONG", "邪·龙女", "邪龙宝箱、万能强化石"),
    ("RUN_ACT_XBAILONG", "邪·白龙", "邪白龙宝箱、速通水晶"),
    ("RUN_ACT_XBAJIE", "邪·八戒", "邪猪宝箱、流心草"),
    ("RUN_ACT_XWUKONG", "邪·悟空", "邪猴宝箱、万能强化石"),
    ("RUN_ACT_XYAOYAO", "邪·瑶瑶", "邪狐宝箱、幻之精华"),
    ("RUN_ACT_XYANGJIAN", "邪·二郎神", "邪犬宝箱、魄心"),
    ("RUN_ACT_XSHASENG", "邪·沙僧", "邪沙宝箱、羽枝"),
):
    TASKS[_mirror_key].update({
        "key": _mirror_key,
        "label": _mirror_title + " · 镜像首领免费挑战",
        "original_name": _mirror_title + " · 镜像首领免费挑战",
        "note": "当期开放 · 普通或噩梦自选 · 两档共享每日免费1次 · 只拾取并保留活动掉落",
        "short_summary": "自选普通或噩梦 · 每日共享免费1次 · 只拾取活动掉落 · 不购买",
        "paid": False,
        "rules": [
            "仅在该首领当期官方活动配置开放时执行；每次运行按最新 Activity/Dungeon/DropSvr 表核对当期活动编号、普通与噩梦关卡、共享每日上限，以及掉落物品类型和背包栏位，适配轮换后的新一期活动。",
            "普通与噩梦共享每日免费次数（当前官方上限为1次）；每轮最多挑战1场，服务器已用完或剩余不足即停，不花点券或元宝补次数。",
            "沿用内置开局、拾取和结算协议；跳过经验，只拾取当前难度配置允许的" + _mirror_reward + "并全部保留，不自动开箱、出售或兑换。按当期掉落核对对应栏位，格位不足不开局。",
            "逐场核对回包无消耗、钱包不变、跨日标记与共享/单档次数、全部奖励实际入双栏背包；出现陌生掉落或奖励、数量不符、结果不明即停，不重试、不补结算。",
        ],
        "options": [
            _choice("difficulty", "选择挑战难度", "normal", _choices(
                ("normal", "普通 · " + _mirror_title + "（普通）", "普通难度的当期镜像首领；与噩梦共享每日免费次数。", "默认"),
                ("hard", "噩梦 · " + _mirror_title + "（噩梦）", "官方配置中的噩梦难度；是否可战及奖励仍以服务器实际结果为准。"),
            ), "两档只影响开局关卡；每日免费上限由两档共享，不购买次数。"),
        ],
        "summary": lambda o: (
            ("普通" if o.get("difficulty", "normal") == "normal" else "噩梦")
            + " · 每日共享次数按官方配置 · 每次运行最多1场 · 只拾取活动掉落并保留"
        ),
    })
# 其余按同一官方字段核对的当期双难度活动：魔龙、挑战GM、圣诞魔人。
for _dual_key, _dual_title, _dual_reward, _dual_note in (
    ("RUN_ACT_DRAGON", "魔龙", "龙魂与宝石结晶", "活动首领免费挑战"),
    ("RUN_ACT_FIGHT_GM", "挑战GM", "活动道具（汪汪拼图/铃铛、萌哥的假发）", "活动首领免费挑战"),
):
    TASKS[_dual_key].update({
        "key": _dual_key,
        "label": _dual_title + " · " + _dual_note,
        "original_name": _dual_title + " · " + _dual_note,
        "note": "当期开放 · 普通或噩梦自选 · 只打服务器剩余免费次数 · 只拾取并保留活动掉落",
        "short_summary": "自选普通或噩梦 · 每次运行最多1场 · 只拾取活动掉落 · 不购买",
        "paid": False,
        "rules": [
            "仅在当期官方活动配置开放时执行；每次运行按最新 Activity/Dungeon/DropSvr 表重新核对活动编号、普通/噩梦关卡、共享免费上限及掉落物品类型，适配后续轮换，不写死活动编号。",
            "普通与噩梦共享每日免费次数，最多执行1场；服务器次数已用尽或剩余不足即零写跳过，不购买次数、不花点券或元宝。",
            "沿用开工、逐件拾取与胜利结算协议；跳过经验，只拾取当前难度配置允许的" + _dual_reward + "并全部保留；出现未识别掉落即停且不拾取，不自动出售或兑换。",
            "每场核对回包无消耗、钱包不变、跨日标记、共享次数恰增1、实际入包与拾取一致；异常、数量不符或结果不明即停，不重试、不补结算。",
        ],
        "options": [
            _choice("difficulty", "选择挑战难度", "normal", _choices(
                ("normal", "普通 · " + _dual_title + "（普通）", "普通难度；与噩梦共享每日免费次数。", "默认"),
                ("hard", "噩梦 · " + _dual_title + "（噩梦）", "官方配置中的噩梦难度；是否可战及奖励以服务器实际结果为准。"),
            ), "两档只影响开局关卡；每日免费上限由两档共享，不购买次数。"),
        ],
        "summary": lambda o: (
            ("普通" if o.get("difficulty", "normal") == "normal" else "噩梦")
            + " · 每日共享次数按官方配置 · 每次运行最多1场 · 只拾取活动掉落并保留"
        ),
    })
_EVENT_CHRISTMAS = {
    "key": "RUN_ACT_CHRISTMAS",
    "label": "圣诞魔人 · 活动首领免费挑战",
    "original_name": "圣诞魔人 · 活动首领免费挑战",
    "note": "当期开放 · 普通或噩梦自选 · 只打剩余免费次数 · 只拾取并保留圣诞活动物品",
    "short_summary": "自选普通或噩梦 · 每次运行最多1场 · 只拾取活动掉落 · 不购买",
    "paid": False,
    "rules": [
        "仅在圣诞活动当期开放时执行；按最新 Activity 的圣诞活动字段、ActivityCommon、Dungeon 与掉落表核对普通/噩梦关卡与奖励配置，官方活动编号变化后自动按新表适配。",
        "普通与噩梦共享每日免费次数；每次最多执行1场，次数已用尽或剩余不足即零写跳过，不花点券或元宝补次数。",
        "沿用开工、逐件拾取与胜利结算协议；跳过经验，只拾取当期配置允许的圣诞袜子、圣诞贺卡等活动物品并保留，出现陌生掉落或奖励即停且不拾取。",
        "每场核对回包无消耗、钱包不变、跨日标记、共享次数恰增1、双栏实际入包与拾取一致；异常、数量不符或结果不明即停，不重试、不补结算。",
    ],
    "options": [
        _choice("difficulty", "选择挑战难度", "normal", _choices(
            ("normal", "普通 · 圣诞魔人（普通）", "普通难度；与噩梦共享每日免费次数。", "默认"),
            ("hard", "噩梦 · 圣诞魔人（噩梦）", "官方配置中的噩梦难度；是否可战及奖励以服务器实际结果为准。"),
        ), "两档只影响开局关卡；每日免费上限由两档共享，不购买次数。"),
    ],
    "summary": lambda o: (
        ("普通" if o.get("difficulty", "normal") == "normal" else "噩梦")
        + " · 每日共享次数按官方配置 · 每次运行最多1场 · 只拾取活动掉落并保留"
    ),
    "group": "活动副本", "group_id": "limited-events", "original_default": False,
}
TASKS["RUN_ACT_CHRISTMAS"] = _EVENT_CHRISTMAS
# 节日登录：具体天数、活动编号与奖励全部读取最新官方 LandingRewardOther 表。
TASKS["RUN_THANKSGIVING_LOGIN"].update({
    "key": "RUN_THANKSGIVING_LOGIN",
    "label": "节日登录有礼 · 每日一档免费领奖",
    "original_name": "节日登录有礼 · 每日一档免费领奖",
    "note": "当期登录活动（如元旦/感恩节）· 只领当天一档免费奖励 · 天数与奖励按最新官方配置 · 不补签不购买",
    "short_summary": "每天只领当前一档免费登录奖励 · 动态读取当期档位 · 不补签不购买",
    "paid": False,
    "rules": [
        "仅在当期配置绑定的登录活动开放时执行；活动编号来自 Common.landingRewardOther，档位与奖励逐次读取最新 LandingRewardOther 表，不写死活动名、天数或奖励内容。",
        "只检查并领取当天尚未领取的下一档；已领完、今日已领或窗口关闭时零写跳过，不补签、不购买、不领其他充值或礼包奖励。",
        "领取前核对服务器返回的已领天数、上次领取日期与档位数量一致；仅发送一次官方登录领奖请求，核对无消耗、回包档位与刷新后的天数恰好加一。",
        "回包异常、消耗非空、天数未按预期变化或跨日异常时立即停止且不重发；实际奖励内容与到账以服务器为准。",
    ],
    "options": [],
})
_EVENT_REBIRTH = {
    "key": "RUN_REBIRTH_TRIAL",
    "label": "轮回试炼 · 免费逐层挑战与阶段领奖",
    "original_name": "轮回试炼 · 免费逐层挑战与阶段领奖",
    "note": "轮回试炼 · 目标层数和阶段奖励来自官方配置 · 遇新机制即停止 · 不购买",
    "short_summary": "按官方配置逐层免费挑战 · 只领已达成阶段奖励 · 不购买",
    "paid": False,
    "rules": [
        "按最新 CyclicTrial.activityId 直接绑定官方活动，而非仅依赖活动名称；挑战和领奖采用各自开放窗口。挑战期结束后仅处理已达标免费奖励，不改已保存的方案。",
        "从服务器当前层数继续，按官方配置核对下一层战力门槛；战力不足、需战报或联机、遇未核实机制或到达目标即停止，不伪造战报、不切期次、不购买次数。",
        "每层只发一次开局与一次结算并等待协议间隙；核对无消耗、钱包不变、期次不变且层数与总分按要求推进，异常、未推进或结果不明立即停止且不重发。",
        "结束后只对服务器标记为可领取且已达到的阶段奖励逐层领取一次，核对阶段标记消失与无消耗；不领未达标奖励。当前版本仅离线验证，未真号写验收。",
    ],
    "options": [],
    "group": "活动副本", "group_id": "limited-events", "original_default": False,
}
TASKS["RUN_REBIRTH_TRIAL"] = _EVENT_REBIRTH
# v0.46：周常免费 PvE 批。两把旧伞的自动选层/组队/吞错不再开放；只保留
# 可核对的免费额度与领取，默认各1轮，玩家可自选本次最多1至5轮。
_weekly_round_choices = tuple(
    (str(_number),
     ("只挑战1轮" if _number == 1 else "最多%d轮" % _number),
     ("完成一轮后停止；每轮内的固定场次与逐场核对仍全部执行。", "默认")
     if _number == 1 else "仍受服务器当前可用次数、背包空位与对齐条件约束；达到本次轮数即停。")
    for _number in range(1, 6)
)
TASKS["RUN_DEMON_TOWER2"].update({
    "key": "RUN_DEMON_TOWER2", "label": "镇妖塔 · 免费挑战与灵符符魂领取",
    "original_name": "镇妖塔 · 免费挑战与灵符符魂领取",
    "note": "每周常驻 · 最高已通关层段 · 每轮固定5场 · 只用免费次数逐场领奖",
    "short_summary": "最高已通关层段 · 每轮5场 · 领奖并保留灵符和符魂 · 不切层不购买",
    "paid": False,
    "rules": [
        "按官方镇妖塔16个层段配置核对每层五场及当前普通/VIP掉落；只选服务器最高纪录层段。当前进度必须已在层段起点，需切层或中途进度不清则跳过，不自动切层或丢弃进度，也不购买次数。",
        "只使用服务器已下发的免费挑战次数，本次最多可选1至5轮，每轮固定进行五场内置协议挑战。每场结算后逐项领取回包列出的掉落；不扫荡、不使用付费购买分支。",
        "只接受官方该层段配置的灵符与符魂，全部保留、不自动出售。开局前为整轮预留灵符空位，并为尚未拥有的符魂预留普通物品格；不足即跳过。符魂库存与灵符数量以实际入包核对。",
        "每步核对成功回包、消耗、点券元宝不变，整轮回读每日重置标记、免费次数恰减1、物品与灵符实际入包及新增数量；异常或结果不明即停，不重试、不补结算。",
    ],
    "options": [_choice("rounds", "本次最多挑战轮数", "1", _choices(*_weekly_round_choices),
                         "仅用服务器已有的免费次数；每轮五场逐场核对，不购买次数。")],
    "summary": lambda o: "最高已解锁层段 · 最多" + str(o.get("rounds", "1")) + "轮 · 每轮5层免费挑战",
})
_mh_names = "九江穴 瑶碧山 太山 鹿吴之山 谯明之河 小次之山 极渊 北极柜山 荒域 圭阝山 钩吾山谷 洪蒙金山 北冥".split()
TASKS["RUN_MANHUANG"].update({
    "key": "RUN_MANHUANG", "label": "上古蛮荒 · 自选关卡免费宝箱",
    "original_name": "上古蛮荒 · 自选关卡免费宝箱",
    "note": "周常 · 单账号免费宝箱；组队报名与多人领奖在独立工具",
    "short_summary": "自选已通关关卡 · 最多5轮 · 共享宝箱逐项核对",
    "paid": False,
    "rules": [
        "按官方DungeonTreasureShare、Dungeon、DungeonGrade及掉落表，核对官方1410101至1410113全部关卡。自动选最高已通关；手动选关后只对所选关卡的官方单人协议入口领取共享宝箱，不会偷偷切到更高关卡。所选关卡必须已有官方通关记录，否则跳过且不建立副本。",
        "共享宝箱与多人版共用同一个服务器池，不额外假设每日2次；只领取本次服务器已存剩余次数，本次最多可选1至5轮，次数为0即停，不购买宝箱次数或资格。",
        "单账号流程沿用内置单人开局、查看共享宝箱、逐项领奖、结算；只接受所选关卡官方配置的材料并全部保留，不自动出售。普通背包须为尚未拥有的配置材料预留格位，不足即跳过。若想真正双人/三人共同战斗并各自领取，请到「蛮荒组队」独立工具选择已保存账号。",
        "每步核对成功回包、无消耗及钱包不变；整轮回读共享宝箱剩余次数恰减1、重置标记不变、全部材料实际入包恰等于回包奖励。出现不符、异常或结果不明即停，不重试、不补结算。",
    ],
    "options": [_choice("rounds", "本次最多挑战轮数", "1", _choices(*_weekly_round_choices),
                         "只用已有共享次数，不购买；选关后仍按此上限执行。"),
                _choice("goal", "蛮荒选关", "auto", _choices(("auto","自动 · 最高已通关",""),
                        *((str(1410100+i), name, "") for i,name in enumerate(_mh_names,1))),
                        "指定后只执行所选已通关关卡；未通关将跳过，不自动切换。", kind="select")],
    "summary": lambda o: ("单人版最高已通关 · 最多" + str(o.get("rounds", "1")) + "轮 · 只领共享宝箱材料"
                          if o.get("goal","auto") == "auto" else "自选 " + o["goal_display"] + " · 最多" + str(o.get("rounds", "1")) + "轮 · 只领所选关共享宝箱"),
})
for _real_key, _guide in _REAL_DUNGEON_GUIDES.items():
    _task = TASKS[_real_key]
    _task.update(_guide)
    _task["options"] = []

_DUNGEON_AUTO_STAGE = {
    "value": "auto", "label": "自动选关（当前已通关最高关）",
    "description": "沿用内置最高已通关选择；没有可打记录时不会凭空指定一关。",
}
TASKS["RUN_TEN"]["options"] = [
    _choice("stage", "选择十殿／炼狱关卡", "auto",
            [_DUNGEON_AUTO_STAGE, *_selectable_stages(_TEN_STAGE_ROWS)],
            "15 个关卡来自内置官方表。扫荡只能选已有通关记录的关；协议通关也须服务器允许进入。", kind="select"),
    _choice("mode", "本轮做法", "manual", _choices(
        ("manual", "协议通关", "按内置流程创建、领取与结算；不保证关卡资格、战力或奖励。", "默认"),
        ("sweep", "耗能扫荡", "只对已通关的所选关生效，每次消耗10速通能量和1次免费额度；不购买。"),
    ), "自动选关仍然生效；选择具体关只影响这一任务。", kind="select"),
]
TASKS["RUN_NINE_TOWER"]["options"] = [
    _choice("stage", "选择宝塔与层数", "auto",
            [_DUNGEON_AUTO_STAGE, *_selectable_stages(_NINE_STAGE_ROWS)],
            "九宫玄塔普通九层、精英九层、四象宝塔四位天王与七宝玲珑塔三层均来自内置官方表。", kind="select"),
    _choice("mode", "本轮做法", "manual", _choices(
        ("manual", "协议通关", "九宫普通层优先法宝材料宝箱路线；其他塔走通用流程。不保证必掉材料。", "默认"),
        ("sweep", "耗能扫荡", "只对已通关的所选层生效，每次消耗10速通能量和1次免费额度；不购买。"),
    ), "每日共享免费次数为3次；与十殿各自独立计数，具体以服务器为准。", kind="select"),
]
TASKS["RUN_NIGHTMARE_SKY"]["options"] = [
    _choice("times", "本次尝试次数", "2", _choices(
        ("1", "本次只打 1 次", "打完一次就停止，保留本周其余免费次数。"),
        ("2", "本次最多打 2 次", "仍受服务器本周剩余次数约束；剩余为0时跳过，不购买。", "默认"),
    ), "不是购买次数；服务器次数不足时只打剩余免费次数。"),
]

# v0.33：新增独立的真实周常入口；保留旧 RUN_HALO 目录项用于历史配置兼容，
# 不将它误当作已经开放的新版十绝阵协议。
TASKS["RUN_HALO_SOLO"] = {
    "key": "RUN_HALO_SOLO",
    "label": "十绝阵 · 单账号协议领奖",
    "note": "服务器当前关卡 · 1000或3000分档 · 单账号协议结算领取奖励",
    "short_summary": "单账号协议结算 · 自选档位与局数 · 不购买次数",
    "rules": [
        "使用服务器当前指定的十绝阵关卡，不切换账号或存档，不虚构其他玩家。",
        "内置单人协议进入联机副本、提交服务器要求的结算数据并领取奖励；这是协议自动化，不是实时手操或真实多人组队。",
        "奖励档位可选1000或3000分；仍以服务器实际结算分数与奖励资格为准，不保证达标、到账或掉落。",
        "每局重新读取服务器剩余奖励次数；本次最多1至5局，次数为0即停，不购买。每局最多扣一次奖励次数并核对背包新增，失败即停不自动重试。",
    ],
    "options": [
        _choice("score", "奖励档位", "3000", _choices(
            ("3000", "3000分档", "使用适配器内置的三位置结算方案，仍以服务器实际判定为准。", "默认"),
            ("1000", "1000分档", "使用适配器内置的单位置方案；实际收益以服务器为准。"),
        ), "仅影响本任务的协议结算档位，不购买翻倍或额外奖励。"),
        _choice("attempts", "本次最多领奖几局", "1", _choices(
            ("1", "1 局", "完成一局后立即停止，保留其余已存奖励次数。", "默认"),
            ("2", "最多 2 局", "每局前重新核对服务器剩余次数；不足时自然停止。"),
            ("3", "最多 3 局", "每局前重新核对服务器剩余次数；不足时自然停止。"),
            ("4", "最多 4 局", "每局前重新核对服务器剩余次数；不足时自然停止。"),
            ("5", "最多 5 局", "适配器上限；仍受服务器当前剩余次数约束。"),
        ), "不是购买次数；用完已存免费次数即停。"),
    ],
    "summary": lambda o: "单人协议结算 · " + o["score"] + "分档 · 本次最多" + o["attempts"] + "局",
    "group": "周常副本 / 领奖",
    "group_id": "weekly",
    "original_name": "十绝阵 · 单账号协议领奖",
    "original_default": False,
    "paid": False,
}
_TASKS.append(TASKS["RUN_HALO_SOLO"])
for _group in _GROUPS:
    if _group["id"] == "weekly":
        _group["tasks"].append("RUN_HALO_SOLO")

# v0.34：万兽秘境本来就在原任务目录中，但以前只算可勾选的旧目录项。
# 复用已经内置的两条真实适配器路径，开放前再次限定免费分支及策略。
TASKS["RUN_PET_PVE_FIRST"].update({
    "note": "只补当前存档尚未首通的关卡（至第6关）；首通不占每日免费次数",
    "short_summary": "从未通关卡开始 · 仅首通 · 不购买次数",
    "rules": [
        "按服务器顺序从未首通的关卡开始，已首通的自动跳过；最多到第6关。",
        "首通不占日常免费次数；每次进入前检查前置通关、钱包不变，并在战斗后重新核对进度恰好增加一场。",
        "由内置协议适配器提交结算参数，不是实时手操；不保证战力足够、获胜或掉落，失败即停。",
    ],
    "summary": lambda o: "未首通关卡至第6关 · 首通免次数",
})
TASKS["RUN_PET_PVE_DAILY"].update({
    "label":"万兽秘境",
    "original_name":"万兽秘境",
    "note":"自选6关或自动选关 · 首通、协议挑战或耗能扫荡 · 每日免费重复2次共享",
    "short_summary":"自选关卡 · 首通或重复挑战 / 扫荡 · 不购买",
    "rules":[
        "当前官方万兽秘境共有六关，按挑战顺序排列。自动普通挑战/扫荡选最高已通关关卡；自选只执行该关。六关每日重复挑战共享免费2次，绝不购买。",
        "协议挑战通过内置万兽秘境流程提交并核对通关与钱包，不是实时手操；重复挑战只选已首通关卡。",
        "首通从未完成的前置关开始，自动至第6关或选定目标；已通关跳过，首通不占每日重复免费次数。也可选首通后继续重复挑战或扫荡。",
        "能量扫荡只选已通关关，每次5点速通能量，重新核对每日共享次数和实际能量扣除，不购买或重发。"
    ],
    "options":[
        _choice("mode","本轮做法","manual",_choices(
            ("manual","协议挑战","使用现有共享免费次数"),
            ("sweep","耗能扫荡","每轮5点能量，使用已有免费次数"),
            ("first","首次挑战（首通）","只补至目标的尚未通关关卡，不消耗重复次数"),
            ("first_then_manual","首通后协议挑战","先补首通，再执行重复挑战"),
            ("first_then_sweep","首通后耗能扫荡","先补首通，再耗能扫荡")
        ),"按选定关卡及执行方式进行，不购买。"),
        _choice("stage","目标关卡","auto",_choices(
            ("auto","自动选关","重复执行最高已通关，首次挑战补至最后一关"),
            *[(str(2200100+i),f"第{i}关 · {name}","按该关执行；首通会先补前置关")
              for i,name in enumerate(("灵兽初鸣","霜牙逐影","花火生息","雷钟镇魂","竹影剑啸","龙渊镇海"),1)]
        ),"首通目标以前置通关为准，重复仅执行所选关。",kind="select")
    ],
    "summary":lambda o: ("自动选关" if o.get("stage","auto")=="auto" else "第"+str(int(o["stage"])-2200100)+"关")+" · "+
        {"manual":"协议挑战","sweep":"耗能扫荡（5能量/次）","first":"首次挑战（首通）","first_then_manual":"首通后协议挑战","first_then_sweep":"首通后耗能扫荡"}[o.get("mode","manual")]
})

# v0.35：当前开放的限时活动。原目录项只有一句说明，原执行器也早已存在；
# 仅开放其中的“领取已完成任务”，不把旧版直接提交胜利的寻宝流程一并接入。
TASKS["RUN_RELIC_TREASURE"].update({
    "label": "遗迹寻宝 · 每日任务领奖",
    "original_name": "遗迹寻宝 · 每日任务领奖",
    "note": "只领取本期已完成任务奖励 · 不进入寻宝、不消耗残页、不花点券",
    "short_summary": "本期四项日常 · 只领已完成 · 不挖图不耗残页",
    "rules": [
        "按内置最新活动配置读取本期活动及四项任务；配置缺失或活动不在开放期时停止。",
        "每项任务重新读取任务列表，只领取服务器标记为已完成且未领取的奖励；未完成或已领取的自动跳过。",
        "每次领奖前后核对点券与元宝余额不变、回包没有消耗、任务状态变为已领取；不确定时不重发。",
        "只领取任务奖励，不进入寻宝节点、不提交挖图胜利、不消耗藏宝图残页，也不购买或自动重试。",
    ],
    "options": [],
    "summary": lambda o: "只领已完成任务 · 不进入寻宝 · 不耗残页",
})

# v0.36：旧 RUN_ELITE 仍留在兼容目录中，不开放它的领取/出售/接日常分支。
# 新的独立入口只对已通关精英关用每关每日两次免费额度，逐轮核对钱包与次数。
def _elite_stage_choices():
    rows = []
    for row in _STAGE_DATA["elite"]:
        value = str(row["value"])
        label = row["label"]
        parts = label.split(" ", 1)
        name = parts[1] if len(parts) == 2 and parts[0].isdigit() else label
        rows.append({"value": value, "label": value + " " + name, "description": ""})
    return rows


TASKS["RUN_ELITE_FREE"] = {
    "key": "RUN_ELITE_FREE",
    "label": "精英副本 · 自选逐关或范围挑战",
    "note": "通关默认只翻首张免费牌，不续翻。扫荡每次消耗 10 点速通能量，不翻牌。自动选关只打最高可挑战的一关。",
    "short_summary": "已通关精英关 · 可选逐关清单或旧范围 · 首张免费翻牌 · 不购买",
    "rules": [
        "自动选关只打最高已通关且有次数的一关，不向下补打；显式起点到目标关含两端，按关卡号升序逐关执行。每关最多执行所选轮数，并受每日免费2次和服务器实际进度限制。",
        "默认做法是“协议通关 + 首张免费翻牌”：提交内置通关结算参数，领取本次服务器返回的非经验掉落，按设定时间等待后结算，再读取牌面并只发一次免费翻牌请求。不是实时手操或直播战斗，不保证胜利、战力、掉率或到账。",
        "只翻首次免费牌，不购买翻牌次数、不续翻、不使用翡翠钥匙或点券；翻牌回包出现任何正消耗、点券或元宝变化立即停止。若只想通关后由服务器发共享宝箱，可明确选择不翻牌。",
        "速通扫荡是单独选项：每轮消耗10速通能量，是耗能速通，不等同于免费翻牌。能量不足即停，不改用点券。",
        "未通关、无记录或免费次数已满的关会跳过；每轮核对点券、元宝和次数增加恰好1，异常或结果不明即停且不重发。不接取或领取精英日常，不自动出售或购买材料。",
        "逐关耗能清单仅在做法选‘速通能量扫荡’且文本非空时启用：严格按清单顺序逐关执行，次数可分别填0、1、2，总预算足够才启动，不足整单拒绝，不再按旧范围补齐或静默截断。可用真实速通能量和官方每日剩余次数逐轮重新核对；每轮耗10能量，不购买次数、不翻牌，点券或元宝变化或结果不明立即停止。",
    ],
    "options": [
        _choice("stage", "选择精英副本起始关卡", "auto",
                [{"value": "auto", "label": "自动选关（最高已通关且仍有次数）",
                  "description": "只从已通关且今日次数未满的精英关中选择；没有可重复挑战的关就跳过。"},
                 *_elite_stage_choices()],
                "全部精英关来自内置关卡表；未通关的所选关会被跳过，不发开局请求。选择自动时不扩展范围。", kind="select"),
        _choice("end", "目标关卡（范围终点）", "same",
                [{"value": "same", "label": "同起始关（只打所选一关）",
                  "description": "自动选关也采用此设置；显式起始关只执行这一关。"},
                 *_elite_stage_choices()],
                "选择比起始关更后的关卡，即从起点连续到目标关（含两端），逐关执行已通关且尚有免费次数的关；不能早于起始关。", kind="select"),
        _choice("mode", "本轮做法", "card", _choices(
            ("card", "通关并翻首张免费牌", "通关并领取本次非经验掉落，结算后读取牌面并翻首张免费牌；任何正消耗或异常即停。", "默认"),
            ("stone", "只捡强化石 ＋ 免费首翻", "只拾取场景中编号为 101005 系列的强化石，放弃其他场景掉落。结算与首张免费牌奖励全部保留，不出售。"),
            ("manual", "只通关（不翻牌）", "提交内置通关参数，不领取场景掉落，不请求抽牌或翻牌；适合只拿通关或共享奖励。"),
            ("sweep", "能量扫荡（不翻牌）", "每轮消耗10速通能量和1次每日免费额度；这是耗能速通，不翻牌，不购买。"),
        ), "默认不消耗速通能量、不购买翻牌；收费翻牌和其它消耗不会自动继续。", kind="select"),
        _choice("times", "每关最多几轮", "1", _choices(
            ("1", "每关最多 1 轮", "每关完成所选轮数后转到范围内下一关。", "默认"),
            ("2", "每关最多 2 轮", "每关最多两轮，每轮重新读取每日次数与能量；服务器剩余不足时自动跳过或停止。"),
        ), "不是购买次数；每关每日免费上限2次，范围中的未通关关会跳过。", kind="select"),
        _text("sweep_list", "逐关耗能清单", "",
              "选‘速通能量扫荡’时填写，格式为 关卡:次数，多个关卡用逗号分隔，例如 30010:1,30040:2。顺序就是执行顺序，每关填1或2次；填0会保留该关记录但不执行。留空时沿用上面的旧范围设置。",
              placeholder="例如 30010:1,30040:2",
              visible_if=[{"key": "mode", "in": ["sweep"]}]),
        _number("sweep_budget", "清单总能量预算", 0, 0, 1000, 10, "点",
                "仅用于逐关耗能清单。预算必须足够支付清单全部次数（每轮10点），不足会整单拒绝，不会自动少打几轮；填0且清单非空不能保存。",
                visible_if=[{"key": "mode", "in": ["sweep"]}]),
    ],
    "summary": lambda o: (
        ("逐关耗能清单 · 按填写顺序 · 预算" + str(o.get("sweep_budget", 0))
         + "点 · 每轮消耗10点速通能量 · 不购买")
        if o["mode"] == "sweep" and str(o.get("sweep_list", "")).strip() else
        (("自动选关（有次数的最高已通关单关）" if o["stage"] == "auto" else
          o["stage_display"] + ("" if o["end"] == "same" else " → " + o["end_display"]))
         + " · " + {"stone": "只捡强化石 + 免费首翻（翻牌奖励全留）", "card": "协议通关 + 免费首翻", "manual": "协议通关不翻牌", "sweep": "速通扫荡（每次耗10能量）· 不主动翻牌"}[o["mode"]]
         + " · 每关最多" + str(min(2,int(o["times"]))) + "轮")
    ),
    "group": "日常副本",
    "group_id": "daily-dungeons",
    "original_name": "精英副本 · 自选逐关或范围挑战",
    "original_default": False,
    "paid": False,
}
_TASKS.append(TASKS["RUN_ELITE_FREE"])
for _group in _GROUPS:
    if _group["id"] == "daily-dungeons":
        _group["tasks"].append("RUN_ELITE_FREE")

# 2026-12-28 新绝煞：独立共享宝箱，不是普通精英每日2次。
_ADVANCED_ELITE = {
    "key":"RUN_ADVANCED_ELITE", "label":"绝煞副本",
    "original_name":"绝煞副本", "group":"日常副本", "group_id":"daily-dungeons",
    "original_default":False, "paid":False,
    "note":"麒麟崖 · 每日共享宝箱上限6次 · 已通关方可挑战或耗能扫荡 · 不购买",
    "short_summary":"绝煞麒麟崖 · 独立共享宝箱 · 不购买",
    "rules":[
        "官方麒麟崖编号30810、绝煞宝箱1400700；每天共享免费上限6次，逐轮读取实际剩余次数。与普通精英各关每日2次独立，不购买或使用零宝箱挑战。",
        "仅在主线麒麟崖81、精英七星殿30800与绝煞麒麟崖已有通关记录时执行；普通挑战核对战力2433000。只捡强化石模式只拾取场景强化石，共享宝箱照常领取，不出售。",
        "按所选方式逐轮操作：协议通关并免费首翻、只捡强化石并免费首翻、只通关不翻牌或能量扫荡。协议通关沿用共享宝箱的内置协议参数，非实时手操；每次核对钱包、当前共享次数和实际奖励，异常即停不重发。",
        "扫荡按官方Sweep表核对三星、战力2212000、精英30060已通关和10速通能量；每次只提交一次并核对能量恰扣10、共享宝箱恰减1、物品增量及钱包不变。不购买次数、能量或翻牌。",
        "当前仅依据最新官方配置与离线模拟完成接入，尚未使用真实账号写入验证。若服务器返回新格式或拒绝，停止并保留待核对记录。"
    ],
    "options":[
        _choice("stage","选择绝煞副本关卡","30810",_choices(("30810","30810 麒麟崖","对应新主线麒麟崖")),"当前官方配置仅一关。",kind="select"),
        _choice("end","目标关卡（范围终点）","same",_choices(("same","同起始关（只打所选一关）","当前绝煞仅一关")),"当前只有麒麟崖，不扩大范围。",kind="select"),
        _choice("mode","本轮做法","card",_choices(
            ("card","通关并翻首张免费牌","通关并领取共享宝箱和场景奖励，结算后只翻首张免费牌"),
            ("stone","只捡强化石 ＋ 免费首翻","只拾取场景强化石，共享宝箱及免费首翻奖励保留"),
            ("manual","只通关（不翻牌）","只领取共享宝箱，跳过场景拾取，不翻牌"),
            ("sweep","能量扫荡（不翻牌）","每次10速通能量及1次共享宝箱；需已三星通关")
        ),"不购买、不续翻、不消耗点券。",kind="select"),
        _choice("times","本次执行次数","1",_choices(("all","全部可用","最多使用实际免费共享宝箱6次"),*[(str(n),str(n)+"次","按实际剩余免费次数执行") for n in range(1,7)]),"每轮重新核对共享次数与能量，最多6次。",kind="select")
    ],
    "summary":lambda o:o.get("stage_display","麒麟崖")+" · "+{"card":"通关＋免费首翻","stone":"只捡强化石＋免费首翻","manual":"通关不翻牌","sweep":"能量扫荡（每次10能量）"}[o.get("mode","card")]+(" · 全部共享免费次数" if o.get("times")=="all" else " · 最多"+o.get("times","1")+"次")
}
TASKS["RUN_ADVANCED_ELITE"]=_ADVANCED_ELITE
_TASKS.append(_ADVANCED_ELITE)
next(g for g in _GROUPS if g["id"]=="daily-dungeons")["tasks"].append("RUN_ADVANCED_ELITE")

# v0.37：旧 RUN_DEMON_TOWER 保留在兼容目录中，不开放它的扫荡或动态钥匙策略。
# 新入口只处理已通关噩梦关的每日共享免费宝箱，可选不翻牌或免费首翻。
TASKS["RUN_NIGHTMARE_FREE"] = {
    "key": "RUN_NIGHTMARE_FREE",
    "label": "噩梦副本 · 免费共享宝箱",
    "note": "只打已通关噩梦关 · 每日共享免费宝箱 · 自选27关、首翻和次数",
    "short_summary": "已通关噩梦关 · 免费共享宝箱 · 可选免费首翻 · 不扫荡",
    "rules": [
        "仅处理已有通关记录的噩梦关，可自选27个内置关卡之一；自动选关取最高已通关关。未通关的所选关直接跳过，不发开局请求。",
        "每批最多99轮，先用现有共享次数。用完后如已开启点券提示，可单独确认购买缺少的次数，核对到账后续跑。",
        "每轮创建、拾取本次实际掉落的非经验物品、逐件领取共享宝箱奖励并提交内置协议结算参数；这是协议自动化，不是实时手操或战斗模拟，不保证战力、胜利、掉落或到账。",
        "翻牌默认只翻首张免费牌，也可选不翻牌；任何正消耗都会停止，不使用翡翠钥匙、不继续后续翻牌。每轮核对点券与元宝不变、共享次数恰减1，异常或结果不明即停且不重发。",
    ],
    "options": [
        _choice("stage", "选择噩梦副本关卡", "auto",
                [{"value": "auto", "label": "自动选关（最高已通关）",
                  "description": "只从已有通关记录的噩梦关里取最高关；没有记录就不进入副本。"},
                 *_selectable_stages([(row["value"], row["label"].split(" ", 1)[1])
                                      for row in _STAGE_DATA["nightmare"]])],
                "27个噩梦关卡来自内置关卡表；未通关的所选关会被跳过，不发开局请求。", kind="select"),
        _choice("flip", "翻牌做法", "free", _choices(
            ("free", "只翻首张免费牌", "通关后读取四张牌面并翻首张；出现任何正消耗立即停止，不再翻后续牌。", "默认"),
            ("none", "不翻牌", "通关后不请求牌面或翻牌，奖励以服务器共享宝箱结算为准。"),
        ), "只影响本任务的噩梦翻牌；不会使用翡翠钥匙或购买额外翻牌机会。", kind="select"),
        _choice("times", "本次最多几轮", "1", _choices(
            ("1", "最多 1 轮", "完成一轮后停止，保留剩余共享次数。", "默认"),
            ("2", "最多 2 轮", "每轮重新核对共享次数与钱包；次数不足时自然停止。"),
        ), "填写任务轮数不会自动扣费，补次需要另行确认。", kind="select"),
    ],
    "summary": lambda o: (
        ("自动选关（最高已通关）" if o["stage"] == "auto" else o["stage_display"])
        + " · " + ("免费首翻" if o["flip"] == "free" else "不翻牌")
        + " · 最多" + o["times"] + "次"
    ),
    "group": "日常副本",
    "group_id": "daily-dungeons",
    "original_name": "噩梦副本 · 免费共享宝箱",
    "original_default": False,
    "paid": False,
}
_TASKS.append(TASKS["RUN_NIGHTMARE_FREE"])
for _group in _GROUPS:
    if _group["id"] == "daily-dungeons":
        _group["tasks"].append("RUN_NIGHTMARE_FREE")

TASKS["RUN_CLOUD_LADDER"]["options"] = [
    _choice("mode", "本轮做法", "claim", _choices(
        ("claim", "只领档位奖励", "仅领取进度已达到且未领的档位，不发送投掷请求。"),
        ("roll", "领奖后免费投掷", "先领已达档位，再用每日免费与格内赠送次数；任何非预期消耗立即停止。"),
    ), "默认只领奖，不改变活动进度。"),
    _choice("rolls", "最多免费投掷几轮", "12", _choices(*[
        (str(value), f"最多 {value} 轮", "包含每日免费和格内赠送次数；实际免费次数用尽或进度到顶会提前停止。")
        for value in range(1, 13)
    ]), "不是购买次数；每日免费额度仍为1次。", visible_if=[{"key": "mode", "in": ["roll"]}]),
]

# v0.44：三种相近的纯领奖入口复用原目录键，不把它们报名、对战、抽奖的旧
# 自动流程一起开放。无策略选项，真实模式只发送对应的领奖请求。
for _reward_key, _reward_label, _reward_summary, _reward_rules in [
    (
        "RUN_ARENA_REWARD", "竞技场 · 仅领上届奖励",
        "只领上届奖励 · 不报名不挑战",
        [
            "只读取当前存档的每周竞技场记录；上届领奖时间明确为0才领取，已经为正跳过，字段缺失或异常则不发送请求。",
            "只发一次竞技场上届领奖，不报名、不挑战、不购买次数，不参与本期任何赛程。",
            "领奖后刷新，核对领奖时间、点券和元宝不变、回包无消耗；逐项核对竞技币及回包列出的道具，未确认成功或结果不明即停且不重发。",
            "旧工具的全流程策略不沿用；不自动出售或转移任何奖励。",
        ],
    ),
    (
        "RUN_PET_ARENA_REWARD", "斗宠大会 · 仅领上届奖励",
        "只领上届奖励 · 不报名不挑战",
        [
            "只读取当前存档的每周斗宠记录；上届领奖时间明确为0才领取，已经为正跳过，字段缺失或异常则不发送请求。",
            "只发一次斗宠大会上届领奖，不报名、不布阵、不挑战、不购买次数。",
            "领奖后刷新，核对领奖时间、点券和元宝不变、回包无消耗；逐项核对斗宠币及回包列出的道具，未确认成功或结果不明即停且不重发。",
            "旧工具的全流程策略不沿用；不自动出售、不自动使用奖励或宠物道具。",
        ],
    ),
    (
        "RUN_WISH_POOL_REWARD", "许愿池 · 仅领上期奖励",
        "只领上期奖励 · 不参与本期许愿",
        [
            "先核对服务端返回的上期期次及当前存档的往期记录；未参与、没有已许愿格位或记录已有领奖字段时直接跳过。",
            "只发一次上期领奖，不许愿、不参与本期、不购买或使用任何许愿道具。",
            "领奖后核对回包无消耗、点券和元宝不变，并刷新存档确认上期记录出现领奖字段；任何异常或未确认即停且不重发。",
            "目前只确认领奖记录，未核实真实回包中具体奖品和到账结构；不把标记成功写成逐项到账验收。",
        ],
    ),
]:
    TASKS[_reward_key].update({
        "label": _reward_label,
        "original_name": _reward_label,
        "note": _reward_summary,
        "short_summary": _reward_summary,
        "rules": _reward_rules,
        "options": [],
        "paid": False,
        "summary": (lambda o, text=_reward_summary: text),
    })

# 许愿池：保留历史任务键和原方案只领奖默认，显式选许愿策略才消耗灵魂。
TASKS["RUN_WISH_POOL_REWARD"].update({
    "label": "许愿池", "original_name": "许愿池",
    "note": "读取并领取上期结果；选中许愿模式才按官方价格消耗已有灵魂，不购买点券",
    "short_summary": "上期领奖；可选下期许愿（消耗已有灵魂）",
    "rules": [
        "读取上期结果和当前期次、已经许愿的池位；只在服务器明确可领奖时提交领奖并回读。已领或没有奖励时不重领。",
        "默认仅领上期奖励，旧方案不会自动改成许愿。选择排序或随机模式时，才按现有灵魂和官方配置价格许愿。",
        "每次许愿花费根据已许愿次数翻倍；每池最多1次为默认许愿次数，选按等级上限时可能明显消耗灵魂。禁止点券、元宝购买，不重开或重复提交同一请求。",
        "每次核对当前期次、池位、灵魂变化和点券元宝余额；明确拒绝停止本项，无法安全核对不重发。",
    ],
    "options": [
        _choice("mode", "执行方式", "claim", _choices(
            ("claim","仅领取上期奖励","不许愿，不消耗灵魂。","默认"),
            ("ranked","领奖后按奖励价值许愿","按已核实的奖励排序，使用已有灵魂。"),
            ("random","领奖后随机许愿","优先已有布局，最多3个池，消耗已有灵魂。"),
        ), "仅选后两项时才许愿，灵魂价格随次数翻倍。"),
        _choice("wish_count", "每池许愿次数", "1", _choices(
            ("1","每池最多1次","按官方当次价格消耗灵魂。","默认"),
            ("max","按等级上限","可能消耗较多已有灵魂，实际可用次数和余额以服务器为准。"),
        ), "许愿不是免费操作，请核对灵魂消耗。", visible_if=[{"key":"mode","in":["ranked","random"]}]),
    ],
    "summary": lambda o: ("只领取上期奖励" if o.get("mode","claim")=="claim" else
                           ("领奖后按奖励价值许愿" if o.get("mode")=="ranked" else "领奖后随机许愿")
                           + (" · 每池最多1次" if o.get("wish_count","1")=="1" else " · 按等级上限") + " · 消耗灵魂"),
})

TASKS["RUN_WHITE_DRAGON"].update({
    "label": "八部天龙 · 已达标单物品任务领奖", "original_name": "八部天龙 · 已达标单物品任务领奖",
    "note": "官方当期开放的八项单物品任务 · 仅领服务器标记已达标 · 逐项核对奖励实际入包 · 不补做不购买",
    "short_summary": "仅领已达标单物品任务 · 不接取不补打不买次数",
    "paid": False,
    "rules": [
        "仅处理官方 WhiteDragonTask 中当期已开放的八项任务（8440001–8440008）：奖励回包须为单一 item，且官方 Prop 标记为可独立核对的普通或消耗物品。装备、buff、未知奖励及其余任务不自动领取。",
        "只领取当前存档中服务器已标记可领（status=2）的任务；不接取、不补做在线时长或副本、不访问排行榜、不补购次数、不替代白龙密码登录。当前仅离线合约，未真写验证实际领奖到账。",
        "逐项提交官方 commitQuest；严格检查回包无消耗、无错误，可选奖励清单须恰为官方物品与数量，钱包、灵符及其它任务标记不变。刷新后目标须完成，背包增量恰为官方奖励且占格与容量一致；异常即停且不重领、不重试。",
        "部分奖励可能进入消耗品袋或新增堆叠；容量不足或无法独立核对的奖励保留不领。免费真实可用性仅由手动未执行只读预检说明，不把离线 fake 或只读候选当成实测到账。",
    ],
})

# The clean first-run plan matches the six recommendations shown in v0.2.
# v0.47：复用旧键，只走两条独立的免费 PvE 适配器。
TASKS["RUN_SKY"].update({
    "label": "天树王 · 每日免费手打与物品入包",
    "original_name": "天树王 · 每日免费手打与物品入包",
    "note": "三档天树王每日共享2次 · 轻/重物品逐件核对入包 · 不拾取资源、不出售、不购买",
    "short_summary": "三档共享免费2次 · 只拾取物品入包 · 不购买",
    "rules": [
        "只处理当期官方配置的天树王三档（青鸾、金曜孔雀王、金翅大鹏雕）及各自首领房；每日共享免费额度以服务器三入口次数合计和上限2为准，不购买次数。",
        "按协议创建入口与首领房、逐件拾取白名单物品、等待并提交内置胜利结算；不是实时手操或直播战斗，不保证胜利、掉率或到账。只自动选择或使用所选且已有通关记录的档位，未通关不发开局。",
        "只拾取官方配置列出的背包物品，跳过经验、灵力、宠物经验等非物品；出现未知掉落、未知奖励或未确认的结构即停。结算中服务器直接记账的资源只校验并报告回包，不宣称已核对资源余额。",
        "只保留物品，不自动出售、开箱、兑换或购买。开打前为可能新增的普通/消耗品堆叠预留两类空格，不足则跳过；每场确认无消耗、点券和元宝不变、共享计数恰增1、跨日标记不变、实际入包与逐件回包一致。异常或结果不明即停且不重发。",
    ],
    "options": [
        _choice("stage", "选择天树王档位", "auto", _choices(
            ("auto", "自动选最高已通关档位", "从服务器已有通关记录的档位中选最高一档；三档共享每日免费次数。", "默认"),
            ("700101", "天树王 · 青鸾", "第一档；仅当该档已有服务器通关记录时进入。"),
            ("700201", "天树王 · 金曜孔雀王", "第二档；仅当该档已有服务器通关记录时进入。"),
            ("700301", "天树王 · 金翅大鹏雕", "第三档；仅当该档已有服务器通关记录时进入。"),
        ), "不会为未通关档位代打找路；所选档未通关会零写跳过。", kind="select"),
        _choice("rounds", "本次最多免费挑战几次", "1", _choices(
            ("1", "最多 1 次", "完成一场后停止，保留剩余免费次数。", "默认"),
            ("2", "最多 2 次", "最多两场，每场逐次回读共享次数；不足则自然停止，不购买。"),
        ), "不是购买次数；三档共享每日免费上限2次，实际以服务器计数和免费规则为准。", kind="select"),
    ],
    "summary": lambda o: (
        ("自动选最高已通关档位" if o["stage"] == "auto" else o["stage_display"])
        + " · 最多" + o["rounds"] + "次 · 只拾取物品入包"
    ),
    "paid": False,
})
TASKS["RUN_FREE_MAZE"].update({
    "label": "造梦迷宫 · 高通过率自由挑战与任务领奖",
    "original_name": "造梦迷宫 · 高通过率自由挑战与任务领奖",
    "note": "公开榜高通关率其他玩家迷宫 · 每日最多3次协议通关 · 满3次仅领一次任务奖",
    "short_summary": "公开高通过率迷宫 · 最多3次 · 满3次仅领一次任务奖",
    "rules": [
        "只从服务器公开自由迷宫榜（type 100）选其他玩家的迷宫：样本至少100次且历史通关率严格高于95%，按通过率与样本量择优；每次进图前重新核对详情仍符合条件，找不到就跳过，不使用旧工具固定迷宫或低通过率名单。",
        "只做协议开局、按设定时间等待、提交内置通关结算；不是实时手操或保证真实通关。每日任务目标为官方配置的通关3次，本次最多结算1至3次，已领则跳过。每局后必须回读进度恰好增加1；异常、未增加或不明即停且不重发。",
        "只领取任务990020的官方活跃/斗宠点数奖励，任务确实可领时只发一次领奖；回读状态转为已领取是核心确认，回包点数仅校验并报告，当前未真号写验证实际点数到账，不宣称余额已核实。",
        "全程核对无消耗、点券和元宝、跨日标记不变；不购买、不报名PvP、不使用固定样本、不打印或写入其他玩家身份资料。领奖前若服务器已判已领则零写跳过，任何异常不重试。",
    ],
    "options": [
        _choice("rounds", "本次最多挑战几次", "3", _choices(
            ("3", "最多 3 次", "以每日任务通关3次为目标；每局回读进度，完成后只领一次奖。", "默认"),
            ("2", "最多 2 次", "最多完成两次结算；若尚未达标则保留进度，不领奖。"),
            ("1", "最多 1 次", "只完成一次结算；未达到目标不领奖。"),
        ), "不是购买次数；若今日已有进度会先扣除，已达标可领时只领奖、不再进图。", kind="select"),
    ],
    "summary": lambda o: "公开高通关率迷宫 · 最多" + o["rounds"] + "次 · 满3次仅领一次任务奖",
    "paid": False,
})
TASKS["RUN_ARENA_SIGNUP"].update({
    "label": "竞技场 · 每周报名确认",
    "original_name": "竞技场 · 每周报名确认",
    "note": "仅确认本周报名 · 时段内且未报名才发一次 · 不对战不购买",
    "short_summary": "仅确认本周报名 · 不布阵不对战不领奖",
    "rules": [
        "只处理竞技场本周报名。报名时段沿用现有参考：北京时间周五16:00至周日22:00；时段外未报名零写跳过，实际资格以服务器判定为准。",
        "刷新存档后已有正报名时间或首页排名非负即视为已报名，零写跳过；时间标记缺失或为0时，仅在首页排名明确为-1且处于参考时段内才发送一次 applyFor(index=0)。",
        "报名必须无消耗、钱包点券与元宝和背包均与基线一致；唯一建立的动作是刷新后本周报名时间变为正数。回包报错、结果不明或回读未确认即停，不重发、不对战、不领奖、不购买。",
    ],
    "options": [],
    "paid": False,
})
TASKS["RUN_PET_ARENA_SIGNUP"].update({
    "label": "斗宠大会 · 每周报名确认",
    "original_name": "斗宠大会 · 每周报名确认",
    "note": "仅确认本周斗宠报名 · 阵容已设置且时段内未报名才发一次 · 不布阵不对战不购买",
    "short_summary": "仅确认本周斗宠报名 · 不布阵不对战不领奖",
    "rules": [
        "只处理斗宠大会本周报名。报名时段沿用现有参考：北京时间周五16:00至周日22:00；时段外未报名零写跳过。游戏内斗宠阵容为空时零写跳过，本任务绝不修改阵容。",
        "刷新存档后已有正报名时间或首页排名非负即视为已报名，零写跳过；时间标记缺失或为0时，仅在首页排名明确为-1且处于参考时段内才发送一次 applyFor(index=0)。",
        "报名必须无消耗、钱包点券与元宝和背包均与基线一致；唯一建立的动作是刷新后本周报名时间变为正数。回包报错、结果不明或回读未确认即停，不重发、不对战、不领奖、不购买。",
    ],
    "options": [],
    "paid": False,
})

# v0.49：任务册只做免费接取或领取已达标奖励，不复用旧工具吞错继续的分支。
TASKS["RUN_GROWTH_ACCEPTALL"].update({
    "label": "成长挑战 · 免费PvE任务接取",
    "original_name": "成长挑战 · 免费PvE任务接取",
    "note": "仅接取官方免费PvE成长任务 · 祖巫挑战等12项世界首领任务不接取 · 不战斗不领奖",
    "short_summary": "只接免费PvE任务 · 世界首领不接取 · 不战斗不领奖不购买",
    "rules": [
        "只处理官方成长挑战中的35项免费PvE任务：通关主线、十绝阵、单人蛮荒与炼丹；每日祝福及12项祖巫世界首领任务不接取，不进入世界/联盟Boss，也不把接取说成完成。",
        "先刷新存档和任务清单，已在服务端的任务不再接取；只对缺失或状态0的任务逐项发送接取。每次仅接一个，不批量盲发、不因失败换任务重试。",
        "每次接取必须回包成功、无消耗、无额外奖励且点券、元宝、背包不变；刷新后仅该任务变为进行中，其它记录不变，否则停止后续请求，不重试。",
        "只接取，不完成、不提交领奖、不购买至尊特权；没有待接任务时零写跳过。当前真号只完成配置与只读核对，接取写入未真号验收。",
    ],
    "options": [],
    "paid": False,
})
TASKS["RUN_NOVICE_GIFT"].update({
    "label": "新手有礼 · 已达标任务与礼包领取",
    "original_name": "新手有礼 · 已达标任务与礼包领取",
    "note": "只领服务器标为可领的新手任务和当天礼包 · 不接取不补做不购买 · 核对物品入包",
    "short_summary": "只领已达标任务与当天礼包 · 核对标记和物品入包 · 不补做不购买",
    "rules": [
        "只处理官方新手有礼清单：排除官方标为作废的7项后，仅处理36项有效任务与六天礼包；只领取服务器任务列表明确标为可领的项，无任务、进行中或已领取均跳过，不自动接取、不代为完成。",
        "逐项提交前核对背包空位能否容纳官方奖励物品，空位不足保留该项不提交；只领有明确奖励配置的项，不点选未知礼包、不购买、不补签。",
        "每次领取必须回包成功、无消耗且钱包不变；刷新后仅该项变为已领取，回包与官方奖励清单一致时核对数量，所有物品按官方数量实际入包且容量、灵符栏不变。",
        "羽毛等非物品资源单列回包报告，不冒充已核对余额；任何失败、未知回包、跨项变化或到账不符即停，不重发。当前真号未下发可领新手项，领取仅离线验证，尚未真写验收。",
    ],
    "options": [],
    "paid": False,
})

# v0.50：成长挑战的免费战斗任务。只打官方主线指定关卡或单人版蛮荒，
# 逐场回读进度，再领该任务的官方成长经验与物品；不执行旧宽松吞错分支。
_GROWTH_MAIN_TASKS = (
    ("831001", "昆仑宫"), ("831002", "天墉城"), ("831003", "玉英宫"), ("831004", "瑶池宫"),
    ("831005", "雷鼓台"), ("831006", "化世桥"), ("831007", "雷罚殿"), ("831008", "神雷御府"),
    ("831009", "云上界"), ("831010", "积雪泉"), ("831011", "重日殿"), ("831012", "紫微宫"),
    ("831013", "千诵梵音殿"), ("831014", "瑞光圣泉"), ("831015", "鲲腹莲池"), ("831016", "东极妙严宫"),
)
_GROWTH_MANHUANG_TASKS = (
    ("831035", "蛮荒·九江穴"), ("831036", "蛮荒·瑶碧山"),
    ("831037", "蛮荒·太山"), ("831038", "蛮荒·鹿吴之山"),
)
TASKS["RUN_GROWTH_DUNGEON"].update({
    "label": "成长挑战 · 主线免费通关与领奖",
    "original_name": "成长挑战 · 主线免费通关与领奖",
    "note": "官方16项可接取的主线战斗任务 · 免费协议通关至目标并领官方成长经验与物品 · 不接世界首领不购买",
    "short_summary": "官方主线16项 · 最多16场 · 逐次核对进度并领官方奖励",
    "rules": [
        "只处理官方成长挑战831001–831016共16项主线战斗任务，逐项核对任务职业、目标关卡与官方成长经验／物品奖励；不接世界首领、联盟Boss、十绝阵、蛮荒或炼丹任务，不购买特权。",
        "可处理全部可推进任务或指定其中一项；全部时按官方顺序，已领取跳过、可领取的仅提交一次领奖、进行中的沿用服务器进度。默认本次最多16场，可输入计划场数；场数用尽保留剩余进度，下次继续。",
        "每场先核对背包和成长经验上限，再按官方单人主线开局；结算不拾取场景掉落，只接受可核对的非物品资源回显并报告，不把它们说成已核对余额。刷新后仅目标任务进度恰好加一；领奖前必先核对有足够普通物品空位。",
        "每次开局、结算、接取或领奖均必须成功、无消耗且钱包不变；领奖后须任务已领、官方物品实际入包且成长经验按官方数额增加，其它任务不变。任何异常、跨项变化或结果不明即停，不重试、不出售、不购买。当前为离线与只读契约，未真写验收。",
    ],
    "options": [
        _choice("task", "本次处理哪些主线任务", "all", _choices(*[
            ("all", "全部可推进主线任务", "按官方顺序处理16项：已领取跳过，进行中继续，未接取且达到官方门槛的才接取；达到场数预算即停。", "默认"),
        ] + [(qid, name, "只处理该项官方主线任务；保留已有进度，完成后仅领取一次官方奖励。") for qid, name in _GROWTH_MAIN_TASKS]),
                "全部时最多为16场；选定单项时只打所选任务至领取。接取与否、可打场次均以服务器最新进度为准。", kind="select"),
        _choice("battles", "本次最多通关场数", "16", _choices(
            ("16", "最多16场", "默认：足够顺序推进全部16项主线；达到预算或全部处理完即停。", "默认"),
            ("8", "最多8场", "最多成功结算8场；未完成的任务保留服务器进度，下次继续。"),
            ("4", "最多4场", "最多成功结算4场；未完成的任务保留服务器进度，下次继续。"),
            ("1", "最多1场", "只结算1场；若恰好达成目标，仅领取该任务一次官方奖励。"),
        ), "只计算本次成功核对结算的免费战斗；接取与领奖不占场数，不会购买次数、扫荡或重试失败战斗。"),
    ],
    "summary": lambda values: (("全部可推进主线任务" if values.get("task", "all") == "all" else
                                dict(_GROWTH_MAIN_TASKS).get(values.get("task"), "所选主线任务")) +
                               " · 最多%s场 · 逐次免费挑战并领官方奖励" % values.get("battles", "16")),
    "paid": False,
})
TASKS["RUN_GROWTH_MANHUANG"].update({
    "label": "成长挑战 · 蛮荒单人免费5次与领奖",
    "original_name": "成长挑战 · 蛮荒单人免费5次与领奖",
    "note": "官方蛮荒4项成长任务 · 只打单人版每关至多5次并领官方材料箱与成长经验 · 不领共享宝箱不邀队友",
    "short_summary": "官方蛮荒4项 · 每关最多5次 · 只打单人版并领官方奖励",
    "rules": [
        "只处理官方成长挑战831035–831038四项单人蛮荒战斗任务，逐项核对目标 1400101–1400104、累计目标5次及官方成长经验20与材料箱奖励；不处理世界或联盟Boss、十绝阵或炼丹。",
        "固定走对应的1410101–1410104单人副本，不邀队友、不组队、不领共享宝箱、不结算任何旧蛮荒宝箱；沿用服务器已有进度。默认全部可推进任务、本次最多20场，可输入计划场数，场数用尽保留进度。",
        "先核对消耗品空位与成长经验上限再战斗；每场按官方单人结算且不拾取场景掉落，非物品资源只报告。达到5次且服务器标为可领后，仅领取该关一次官方成长经验与材料箱；领奖核对任务标记、成长经验增量、消耗栏实际入包及其它栏不变。",
        "每次开局、结算、接取或领奖均须成功、无消耗且钱包不变；跨项变化、到账不足或超额、未知回包即停并阻断后续，不重试、不出售、不购买、不自动开箱。当前四关奖励配置来自官方表并仅有离线及只读证据，未真写验收。",
    ],
    "options": [
        _choice("task", "本次处理哪些蛮荒成长任务", "all", _choices(*[
            ("all", "全部4项蛮荒成长任务", "按官方顺序逐关推进：已领取跳过，进行中继续，未接取且达到官方门槛的才接取；达到场数预算即停。", "默认"),
        ] + [(qid, name, "只处理该关官方单人蛮荒成长任务；每关累计至5次并领取一次官方奖励。") for qid, name in _GROWTH_MANHUANG_TASKS]),
                "全部时最多为20场（4关×5次）；选定单项时只打所选关卡剩余次数。不会领取共享宝箱次数或消耗其他资源。", kind="select"),
        _choice("battles", "本次最多通关场数", "20", _choices(
            ("20", "最多20场", "默认：四关各最多5次；达到预算、全部处理完或无法安全继续时即停。", "默认"),
            ("10", "最多10场", "最多成功结算10场；未满5次的任务保留服务器进度，下次继续。"),
            ("5", "最多5场", "最多成功结算5场，恰好可完成一关的累计目标；保留其他关进度。"),
            ("1", "最多1场", "只结算1场并核对累计进度；若达到5次可领，只领取该关一次官方奖励。"),
        ), "只计算本次成功核对结算的单人战斗；接取与领奖不占场数，不使用共享宝箱，不购买次数、不扫荡、不重试失败战斗。"),
    ],
    "summary": lambda values: (("全部4项蛮荒成长任务" if values.get("task", "all") == "all" else
                                dict(_GROWTH_MANHUANG_TASKS).get(values.get("task"), "所选蛮荒成长任务")) +
                               " · 最多%s场 · 只打单人版并领官方奖励" % values.get("battles", "20")),
    "paid": False,
})

_ARENA_ROUND_CHOICES = (
    ("all", "全部剩余免费次数", "默认：当日还剩几次免费机会就最多打几场；实际以每场服务器刷新计数为准。", "默认"),
    ("1", "最多1场", "只尝试一场免费对战并核对结算、次数和竞技币变化。"),
    ("2", "最多2场", "最多成功结算两场；用尽免费次数即停。"),
    ("3", "最多3场", "最多成功结算三场；用尽免费次数即停。"),
    ("5", "最多5场", "最多成功结算五场；用尽免费次数即停。"),
    ("10", "最多10场", "最多成功结算十场；仍不得超过服务器当日免费剩余。"),
)
_ARENA_MODE_CHOICES = (
    ("lowest", "优先挑战低战力对手", "按首页推荐行中可核验的显示战力升序选择；不保证胜利，也不刷新对手。", "默认"),
    ("highest", "优先较高显示战力", "按首页推荐行可核验的显示战力降序选择；不保证胜利，也不刷新对手。"),
    ("first", "按首页推荐顺序", "直接选择首页第一条非本人且编号有效的推荐对手，不计算战力。"),
)

for _arena_key, _arena_kind, _arena_label, _arena_note, _arena_short in (
    ("RUN_ARENA", "arena", "竞技场 · 每日免费对战与结算",
     "服务器仍有今日免费次数 · 从现成推荐中选对手 · 不花点券续战",
     "仅免费次数 · 优先挑战低战力对手 · 不花点券续战"),
    ("RUN_PET_ARENA", "petArena", "斗宠大会 · 每日免费对战与结算",
     "已有斗宠阵容且仍有今日免费次数 · 从现成推荐中选对手 · 不花点券续战",
     "有阵容即可执行 · 仅免费次数 · 不花点券续战"),
):
    TASKS[_arena_key].update({
        "label": _arena_label, "original_name": _arena_label, "note": _arena_note,
        "short_summary": _arena_short, "paid": False,
        "rules": [
            "只从 scene.%sHandler.getArenaInfo 的现成推荐中选择非本人、编号有效的对手；斗宠阵容为空、无推荐或免费次数用尽均零写跳过；未报名仍可使用免费次数，不自动报名、不刷新对手、不布阵、不出售、不领奖。" % _arena_kind,
            "每日免费额度来自 Challenge.json 与服务器首页的七日额度，按北京时间当日读取已用计数；默认打完全部剩余免费次数，也可输入计划场数，绝不超过剩余额度。对手可按可核验的显示战力较低、较高或首页首项选择，显示战力不保证胜负或排名。",
            "每场依次检查创建战斗与胜利结算均成功、无消耗且点券、元宝不变；回包须确认实际对手与所选一致。等待后刷新存档与首页，必须当日计数恰增一次、基础钱包不变；已报名须实际增加竞技币或斗宠币，未报名允许币不变但不宣称奖励到账，否则停止不重试。",
            "本版只含离线隔离测试与结构只读，未真写验证实际开战、胜负、功勋或排名、奖励到账；不发送付费续战或扫荡。开战等待较长（斗宠较短），每场两个写请求，结算异常不会用第二次提交猜测结果。",
        ],
        "options": [
            _choice("rounds", "本次最多对战几场", "all", _choices(*_ARENA_ROUND_CHOICES), "只计算本次实际成功核对结算的免费场次；不购买次数、不扫荡、不重试失败或不明战斗。", kind="select"),
            _choice("opponent", "对手选择方式", "lowest", _choices(*_ARENA_MODE_CHOICES), "只在首页当前推荐内选择，不保证胜利；每场重新读取最新免费计数，推荐缺失即零写停止。", kind="select"),
        ],
        "summary": lambda values, _lab=_arena_kind: (
            ("全部剩余免费次数" if values.get("rounds", "all") == "all" else "最多%s场" % values.get("rounds")) +
            " · " + {row[0]: row[1] for row in _ARENA_MODE_CHOICES}.get(values.get("opponent", "lowest"), "优先挑战低战力对手") +
            (" · 斗宠需有阵容" if _lab == "petArena" else " · 不花点券续战")),
    })

_DAILY_ACCEPT_NAMES = {str(row["id"]): row["name"] for row in _ELITE_DAILY_ROWS}
_DAILY_ACCEPT_LIMITS = (
    ("all", "用尽剩余接取额度", "默认：只在当前服务器剩余免费接取额度内逐项接取，不会购买次数或超出上限。", "默认"),
    ("1", "最多接取1项", "最多成功接取并回读确认一项，保留其余接取机会。"),
    ("2", "最多接取2项", "最多成功接取并回读确认两项，不超过服务器剩余额度。"),
    ("3", "最多接取3项", "最多成功接取并回读确认三项，不超过服务器剩余额度。"),
    ("4", "最多接取4项", "最多成功接取并回读确认四项，不超过服务器剩余额度。"),
    ("5", "最多接取5项", "最多成功接取并回读确认五项，不超过服务器剩余额度。"),
)
TASKS["RUN_ACCEPT_DAILY_TASKS"].update({
    "label": "精英每日任务 · 可选接取", "original_name": "精英每日任务 · 可选接取",
    "note": "官方77项精英关卡日常白名单 · 只接取免费任务并回读次数 · 不战斗不领奖不购买",
    "short_summary": "只接取官方精英日常 · 逐项核对次数与回读 · 不战斗不领奖不购买",
    "paid": False,
    "rules": [
        "从内置最新官方 TaskType.json 投影77项精英每日任务（任务ID 3001–3077，taskClass=2、taskType=0、每日重置的独立精英关卡）；默认按编号顺序接取全部待接项，也可手动选择单个官方任务，并设本次最多1–5项或全部剩余。",
        "接取额度按官方 VIP.json 的 dailyTaskAccNum 与当前存档 VIP 等级、everyDaySetting.dailyQuestCnt 核对；已有接取/进行中/可领/已领任务跳过，今日额度为0直接零写结束。只发送 scene.questHandler.acceptQuest，不战斗、不领取、不购买、不刷新任务。",
        "每次须严格确认成功、无实际消耗、无范围外奖励且目标任务回包为进行中；刷新后钱包点券元宝与物品/灵符背包不变、每日重置标记和额度不变、计数恰增一次、仅目标任务新增或由待接变进行中，其它任务逐字段不变。异常立即停止且不重试。",
        "本版只完成零网络合约测试与真号只读预检，未真写验收实际接取；接取会占用每日机会且不保证完成或奖励到账。本入口绝不代为通关、领奖或补购次数。",
    ],
    "options": [
        _choice("task", "选择方式", "all", _choices(
            ("all", "全部可接取的精英日常（按编号顺序）", "默认：遍历官方77项白名单，只尝试尚未接取的任务；已有进行中或已领任务跳过。", "默认"),
            ("custom", "自选多个精英日常（可多选）", "可勾选任意多个官方精英日常；实际接取数量仍受当前VIP每日额度和今日剩余额度限制，不购买次数。"),
            *[(str(row["id"]), "%d · %s" % (row["id"], row["name"]), "仅尝试此官方精英关卡日常；若已接取或已领则零写跳过。") for row in _ELITE_DAILY_ROWS],
        ), "只接取不代打；全部、自选多个或单个任务均受当前VIP每日免费接取额度与今日剩余额度约束。", kind="select"),
        _choice("tasks", "自选要接取的精英日常（可多选）", [], _choices(*[
            (str(row["id"]), "%d · %s" % (row["id"], row["name"]), "官方对应关卡 %s" % row.get("dungeonId", "见配置"))
            for row in _ELITE_DAILY_ROWS
        ]), "可勾选多个；按列表顺序逐项核对回包和刷新结果。已接取、进行中或已领任务跳过，成功数不会超过当前VIP额度对应的免费次数。", kind="multi",
            visible_if=[{"key": "task", "in": ["custom"]}]),
        _choice("count", "本次最多接取几项", "all", _choices(*_DAILY_ACCEPT_LIMITS),
                "只计算本次经刷新确认成功的接取；自选列表或单个任务也不会超过实际勾选/选择数量。当前VIP免费额度与今日剩余额度优先限制；额度用尽、无候选或异常即停。", kind="select"),
    ],
    "summary": lambda values: (
        ("只接取 " + _DAILY_ACCEPT_NAMES[values["task"]] if values.get("task", "all") in _DAILY_ACCEPT_NAMES
         else ("自选精英日常 " + str(len(values.get("tasks") or [])) + " 项（按勾选顺序）" if values.get("task", "all") == "custom"
               else "全部可接取的精英日常（按编号顺序）")) +
        (" · 只接取所选1项" if values.get("task", "all") in _DAILY_ACCEPT_NAMES
         else (" · 需至少勾选1项" if values.get("task", "all") == "custom" and not values.get("tasks")
               else " · " + ({row[0]: row[1] for row in _DAILY_ACCEPT_LIMITS}.get(values.get("count", "all"), "用尽剩余接取额度"))))) ,
})

_GROWTH_DAN_NAMES = {
    "831039": "炼制1品丹药", "831040": "炼制2品丹药", "831041": "炼制3品丹药",
    "831042": "炼制4品丹药", "831043": "炼制5品丹药", "831044": "炼制6品丹药",
    "831045": "炼制7品丹药", "831046": "炼制8品丹药", "831047": "炼制9品丹药",
}
_GROWTH_DAN_MATERIALS = (
    ("exchange", "仅用已有高阶材料置换缺口", "默认：仅用背包已有且官方可置换的高阶材料补足缺口；不购买、不升炉。", "默认"),
    ("held", "只用已有材料，不置换", "不使用任何置换；已有材料齐全才炼制，缺口任务保留为零写跳过。"),
)
TASKS["RUN_GROWTH_DAN"].update({
    "label": "成长挑战 · 免费炼丹与领奖", "original_name": "成长挑战 · 免费炼丹与领奖",
    "note": "官方九项炼丹成长任务 · 仅用已有丹引与可置换高阶材料 · 不购买不升炉不出售",
    "short_summary": "官方九项炼丹成长任务 · 仅用已有材料与置换 · 不购买不升炉不出售",
    "paid": False,
    "rules": [
        "只处理官方成长挑战的九项炼丹任务（炼制1至9品丹药），从最新动态配置核对六种丹引配方、成功概率、消耗材料、产物、成长经验与物品奖励；概率或配方不明确的项不炼制。",
        "可从官方已开放的属性置换中，使用背包已有的同属性高阶木、矿或布置换所缺丹引；默认置换，也可选只用已有材料不置换。先完整模拟缺口与背包空位，无可行配方时零写跳过。不购买、不升炉、不出售、不碰至尊特权。",
        "需要接取时只发一次免费接取；逐次核对钱包、回包无消耗及范围外奖励、任务分类、丹引与配方进度。每步刷新存档，实际核对材料、产物、背包空位、成长经验与官方奖励入包；异常或不明回包即停且不重试。",
        "任务可完成但奖励会超出成长经验上限或物品栏无空位时，保留可领状态不提交领奖。当前仅完成离线合约与真号只读预检，未真写验收实际接取、置换、炼制或奖励到账。",
    ],
    "options": [
        _choice("task", "选择要推进的炼丹任务", "all", _choices(
            ("all", "全部可安全完成的炼丹任务", "默认：按1至9品顺序，只推进丹引或已有材料可支持且能完整核对的免费任务。", "默认"),
            *[(qid, "%s · %s" % (qid, name), "只推进该项官方炼丹成长任务；不满足配方、丹引、空间或经验条件时不写。") for qid, name in _GROWTH_DAN_NAMES.items()],
        ), "仅从官方九项成长炼丹任务选择；不购买配方或材料，不升炉。", kind="select"),
        _choice("material", "缺口材料策略", "exchange", _choices(*_GROWTH_DAN_MATERIALS),
                "只使用背包已有材料；置换也先完整模拟，不产生点券或元宝支出。", kind="select"),
    ],
    "summary": lambda values: (
        ("全部可安全完成的炼丹任务" if values.get("task", "all") not in _GROWTH_DAN_NAMES
         else _GROWTH_DAN_NAMES[values["task"]]) + " · " +
        ("仅用已有高阶材料置换缺口" if values.get("material", "exchange") == "exchange"
         else "只用已有材料不置换") + " · 不购买不升炉"),
})

_GROWTH_HALO_ROUND_CHOICES = (
    ("all", "全部可用奖励次数", "默认：在当前存档的十绝阵奖励次数内逐场推进，次数耗尽或达到本次上限即停。", "默认"),
    ("1", "最多1场", "本次最多完成1场有效战斗；之后刷新并核对，未用完的免费次数留待下次。"),
    ("2", "最多2场", "本次最多完成2场有效战斗；逐场校验奖励次数与成长进度，不把失败或不明回包计为已完成。"),
    ("3", "最多3场", "本次最多完成3场有效战斗；达到上限立即停止，不补购次数。"),
    ("5", "最多5场", "本次最多完成5场有效战斗；仍受当前存档的奖励次数约束，不把配置上限当作可打次数。"),
)
TASKS["RUN_GROWTH_HALO"].update({
    "label": "成长挑战 · 十绝阵免费补打与领奖", "original_name": "成长挑战 · 十绝阵免费补打与领奖",
    "note": "官方六项十绝阵成长任务 · 只打已有奖励次数 · 逐场核对进度和奖励 · 不花点券不补购",
    "short_summary": "全部可用奖励次数 · 只推进已接取成长任务 · 不花点券不补购",
    "paid": False,
    "rules": [
        "只推进官方成长挑战的六项十绝阵任务（831029–831034，目标累计进度1、3、7、15、30、60，奖励为官方成长经验与十绝阵币）。不接取任务、不花点券购买或补购奖励次数、不碰至尊特权。",
        "只从当前存档消费已有十绝阵奖励次数。先领取已达标任务的奖励；任务需继续推进时，按官方十绝阵副本流程逐场提交，达到胜利结算分数后仅领一次对应奖励并刷新；可用奖励次数为0、已达本次场数上限或没有可推进任务即停。",
        "每场严格核对服务器副本与结算回包、握手与回调超时，拒绝点券或元宝消耗；刷新后奖励次数恰减1，成长经验不变，任务进度按回包推进，物品和灵符不减少，十绝阵币不少于战前。达标领奖另核对标记、官方物品与币入包及经验增量；异常即停且不重试。",
        "进度累计、奖励次数、结算币增量和领奖到账均由存档差异核验；旧宽松入口已隔离。当前仅离线合约，未真写验证实际战斗、进度、结算或奖励到账，不保证胜利或收益。",
    ],
    "options": [
        _choice("rounds", "本次最多完成几场", "all", _choices(*_GROWTH_HALO_ROUND_CHOICES),
                "只计算实际完成并核对成功的场次；每场前刷新任务与奖励次数，失败或不明即停。", kind="select"),
    ],
    "summary": lambda values: (
        {row[0]: row[1] for row in _GROWTH_HALO_ROUND_CHOICES}.get(values.get("rounds", "all"), "全部可用奖励次数") +
        " · 只推进已接取成长任务 · 不花点券不补购"
    ),
})

_CELEBRATION_SCOPE_CHOICES = (
    ("all", "全部可领取（先任务，再免费普通档）", "默认：先领取服务器标记已完成的盛典任务积分，再用累计积分领取所有已解锁的免费普通档奖励；不碰高级档。", "默认"),
    ("tasks", "只领已完成任务积分", "只领取服务器已标记可领的盛典任务；不领取任何档位奖励，也不做任务。"),
    ("levels", "只领已解锁免费普通档", "只按当前盛典积分领取未领的免费普通档；不领取任务、不补积分、不碰高级档。"),
)
_CELEBRATION_SCOPE_TEXT = {row[0]: row[1] for row in _CELEBRATION_SCOPE_CHOICES}
TASKS["RUN_CELEBRATION"].update({
    "label": "限时盛典 · 已完成任务与免费普通档领奖",
    "original_name": "限时盛典 · 已完成任务与免费普通档领奖",
    "note": "只领已完成盛典任务积分与已解锁免费普通档 · 不接取不补做不碰高级档不购买",
    "short_summary": "先领任务积分，再领已解锁免费普通档 · 不补做不购买",
    "paid": False,
    "rules": [
        "只处理最新官方盛典配置中的盛典任务（taskClass 95，官方396项）和免费普通档（70档）。是否开放以刷新后的真实存档为准；即使配置日历已过期，服务器未开放也直接零写跳过。",
        "任务只领服务器状态为可领且官方奖励为盛典积分的项，每日积分10、每周积分30；不接取、不补做在线或战斗、不参加收费档。默认先领任务，再用累计积分从低到高领取已解锁且未领的免费普通档；可选只领任务或只领普通档，从不领取高级档。",
        "每项只发一次对应领取请求，核对成功、无消耗、无范围外奖励回包及点券元宝不变。刷新后任务仅目标任务变为已领、盛典积分恰增官方额度、档位记录与背包灵符钱包不变；档位仅新增本档领取记录、积分不扣、奖励道具实际入包且占格正确。没有物品空位则保留该档，不购买扩容。",
        "异常、结果不明或任一账目不符立即停止且不重试。当前仅离线合约与真号只读预检，未真写验证实际任务领奖、积分或档位物品到账。",
    ],
    "options": [
        _choice("scope", "本次领取范围", "all", _choices(*_CELEBRATION_SCOPE_CHOICES),
                "所有范围都只领取当前已达标或已解锁的免费奖励；不代做任务、不购买积分或高级档。", kind="select"),
    ],
    "summary": lambda values: (
        ("先领已完成任务积分 · 再领已解锁免费普通档" if values.get("scope", "all") == "all"
         else ("只领已完成任务积分" if values.get("scope", "all") == "tasks" else "只领已解锁免费普通档"))
        + " · 不补做不碰高级档"
    ),
})

_TIME_ENERGY_TARGETS = (
    ("auto", "自动：优先可补次数最多的项目", "按今日已消耗、本周剩余额度和现有能量重算，可安全兑换次数最多者优先，同次数按官方顺序。"),
    ("1", "挑战福星（每次2能量）", "只补当前已消耗的挑战福星副本次数，每次扣2时光能量。"),
    ("8", "挑战禄星（每次2能量）", "只补当前已消耗的挑战禄星副本次数，每次扣2时光能量。"),
    ("9", "挑战寿星（每次2能量）", "只补当前已消耗的挑战寿星副本次数，每次扣2时光能量。"),
    ("3", "九宫玄塔（每次1能量）", "只补当前已消耗的九宫玄塔副本次数，每次扣1时光能量。"),
    ("2", "神兽森林（每次1能量）", "只补当前已消耗的神兽森林副本次数，每次扣1时光能量。"),
    ("4", "噩梦关卡共享宝箱（每次3能量）", "只补噩梦关卡今日已消耗的共享宝箱次数，每次扣3时光能量。"),
    ("5", "十殿阎罗（每次2能量）", "只补当前已消耗的十殿阎罗副本次数，每次扣2时光能量。"),
    ("6", "藏宝洞（每次1能量）", "只补藏宝洞今日已消耗次数，每次扣1时光能量。"),
    ("7", "天树王（每次3能量）", "只补当前已消耗的天树王副本次数，每次扣3时光能量。"),
    ("10", "镇妖塔（每次5能量）", "只补镇妖塔今日已消耗次数，每次扣5时光能量。"),
    ("11", "万象古树共享宝箱（每次2能量）", "只补万象古树今日已消耗的共享宝箱次数，每次扣2时光能量。"),
)
_TIME_ENERGY_COUNTS = (
    ("all", "全部安全次数（每次最多15次）", "逐次回读，额度、能量或已消耗次数不足即提前停止。"),
    ("1", "仅补1次", "本次只兑换一次，成功核对后即停止。"),
    ("2", "最多补2次", "最多尝试两次，每次成功核对后才进入下一次。"),
    ("3", "最多补3次", "最多尝试三次，每次成功核对后才进入下一次。"),
    ("5", "最多补5次", "最多尝试五次，每次成功核对后才进入下一次。"),
)
_TIME_ENERGY = {
    "key": "RUN_TIME_ENERGY",
    "label": "时光之舟 · 免费寻回与能量补次数",
    "original_name": "时光之舟 · 免费寻回与能量补次数",
    "note": "免费普通寻回已有离线能量，或用已有时光能量补回今日已消耗次数 · 不双倍不购买",
    "short_summary": "免费普通寻回，或只用已有能量补已消耗次数 · 不双倍不购买",
    "rules": [
        "只处理官方 TimeEnergy 的11个项目与 Common、TimeGift 的已核对参数。普通寻回固定发送 double=0 的免费请求；兑换仅在今日确已消耗、周额度未满且现有能量足够时进行，绝不购买能量、点券或双倍寻回。",
        "默认仅普通寻回已有离线天数对应的免费时光能量；离线寻回天数为0时零写跳过。选择能量补次数后，可自动挑选当前可补次数最多的项目或指定项目，并限制全部安全次数或自定次数；每轮最多15次，逐次刷新重算。",
        "每次兑换核对回包仅扣官方数量能量且无其它发放，钱包与离线天数不变，刷新后能量恰扣一次、仅目标任务本周已用次数恰增一次且对应今日已消耗次数减少。数量、目标未知或已购买未消耗时不买；任何异常立即停止且不重试、不补发。",
        "普通寻回与能量补回的是可继续游玩的次数，不自动进入或扫荡副本，不保证掉落。当前仅官方离线配置、零网络合约与真号只读预检，未真写验证实际扣费、次数恢复或能量到账。",
    ],
    "options": [
        _choice("action", "本次操作", "gift",
                _choices(("gift", "免费普通寻回", "只领取已有离线天数对应的普通时光能量，不带双倍、不花点券"),
                         ("exchange", "能量补回已消耗次数", "用当前已有的时光能量补回今日已消耗的副本次数，不购买能量")),
                "默认只做免费普通寻回；能量补次数需明确选择，仅用已有能量。", kind="select"),
        _choice("target", "要补回的项目", "auto", _choices(*_TIME_ENERGY_TARGETS),
                "自动按当前可安全兑换次数优先；也可指定一个官方项目。",
                kind="select", visible_if=[{"key": "action", "in": ["exchange"]}]),
        _choice("count", "本次补回上限", "all", _choices(*_TIME_ENERGY_COUNTS),
                "只限制兑换次数；每次成功回读核对，额度、能量或已消耗次数不足即停。",
                kind="select", visible_if=[{"key": "action", "in": ["exchange"]}]),
    ],
    "summary": lambda values: (
        "免费普通寻回时光能量 · 不双倍不花点券"
        if values.get("action", "gift") == "gift" else
        values.get("target_display", "优先可补次数最多的项目") + " · "
        + values.get("count_display", "全部安全次数（每次最多15次）") + " · 只用已有能量不购买"
    ),
    "group": "日常副本",
    "group_id": "daily-dungeons",
    "original_note": "只做免费寻回与已有能量补回已消耗次数",
    "original_default": False,
    "paid": False,
}
TASKS["RUN_TIME_ENERGY"] = _TIME_ENERGY
_TASKS.append(_TIME_ENERGY)
for _group in _GROUPS:
    if _group["id"] == "daily-dungeons":
        _group["tasks"].append("RUN_TIME_ENERGY")
        break

# v0.58：激活原“新版登录有礼”键，只按新版活动 1840 的服务器进度领当天一档。
TASKS["RUN_LANDING_NEW"].update({
    "label": "新成长登录有礼 · 每日免费一档领奖",
    "original_name": "新成长登录有礼 · 每日免费一档领奖",
    "note": "新版活动1840 · 按存档进度只领当前下一档 · 逐项核对入包 · 羽毛日暂不领取",
    "short_summary": "每日仅领当前一档 · 逐项核对物品入包 · 羽毛日暂不领",
    "rules": [
        "只处理新版活动 1840 的八个连续日档（101–108）；以刷新后的真实存档为准，每次最多领取当前进度的下一档，不跳档、不补签、不切换老版无 loginAct 路由、不购买。",
        "前七档可按天领取，第八档领完即止；第二档奖励同时含羽毛，当前无法独立核对羽毛袋结构，整档保留不领取。其余纯背包物品日逐项核对官方编号、数量和普通／消耗品分类。",
        "只发一次带 loginAct=1840 的新版领奖请求，核对成功、无错误、无消耗、无额外奖励回包且点券元宝不变；刷新后已领天数恰增一、领取时间推进、指定物品净增且其他物品和灵符不减、普通／消耗品空位按新堆叠准确占用。",
        "关闭、进度完成、羽毛日、空位不足时零写保留；任何异常或结果不明立即停止且不重试。当前仅官方离线配置、零网络合约与真号只读预检，未真写验证实际领奖、天数推进或物品到账。",
    ],
    "options": [],
    "summary": lambda values: "每日仅领当前一档 · 逐项核对物品入包 · 羽毛日暂不领",
    "paid": False,
})

# v0.59：幻兽派遣升级为严格领奖、免费刷新匹配与现有幻兽重派；旧宽松分支隔离。
TASKS["RUN_FAIRY_REWARD"].update({
    "label": "幻兽派遣 · 自动领奖与免费派领",
    "original_name": "幻兽派遣 · 自动领奖与免费派领",
    "note": "领已达标派遣奖励 · 仅用现有幻兽与每日免费次数刷新、重派 · 不花点券",
    "short_summary": "先领已达标奖励 · 用现有幻兽免费刷新与派遣 · 不花点券",
    "rules": [
        "只使用当前账号已有的幻兽与官方三个派遣槽位，依据 FairySendHelp、FairySend、Reward、Prop 的已核对规则匹配主副幻兽和奖励；只用每日免费刷新与免费派遣次数，不购买次数、不花点券或元宝。",
        "服务器标记已到期可领的奖励逐档领取，按官方物品编号、数量、普通／消耗品分类核对实际入包；已有同编号堆叠必须分类一致，新堆叠所需空位不足则保留该档并跳过。剩余空位可派时，优先派当前直接满足条件的任务，否则才用剩余免费刷新寻找可派任务；无可用主副搭配不刷新。关闭先领奖后只跳过领奖，仍只做免费派领。",
        "每次仅发一次对应的领取、免费刷新或派遣请求，核对成功、无错误、无消耗、无范围外奖励回包且钱包不变。逐写刷新核对服务器时间不倒退、各次数与槽位变化、主副幻兽与到期时间、任务官方奖励，以及背包、灵符和已有物品不减少；任一不符立即停止，不重试、不补发。",
        "刷新后非空闲档位不得变化；无匹配或额度用尽时零写停止。当前仅官方离线配置、零网络合约与真号只读预检，未真写验证实际领奖、刷新、派遣、次数扣减或物品到账，不保证一定匹配到任务。",
    ],
    "options": [
        _toggle("claim_first", "先领已完成奖励，再免费刷新与派遣", True,
                "开启时先领取服务器已到期的奖励，再派空闲槽位；关闭时跳过领奖，只做免费派领。"),
        _choice("dispatch_scope", "派遣位置", "all", _choices(
            ("all", "全部档位", "向可用的全部空闲档位派遣"),
            ("1", "第1档", "仅第1档派遣"), ("2", "第2档", "仅第2档派遣"),
            ("3", "第3档", "仅第3档派遣")
        ), "领奖范围仍是全部已完成档位；免费刷新不会影响其他空闲档位。"),
        _choice("reward_mode", "奖励偏好", "default", _choices(
            ("default", "原有自动派遣", "保持当前优先高阶、能派即派的策略"),
            ("top", "优先最高档偏好", "免费刷新时优先最高已填写档，刷新用尽后考虑低档"),
            ("fill", "尽量派满", "同最高档优先，免费刷新用尽后允许非偏好补位"),
            ("any", "命中任一偏好", "按填写顺序优先匹配任一偏好")
        ), "可按原工具箱分档和档内顺序选择任务，仅消耗免费刷新次数。"),
        *[_text("reward_tier_"+str(i), "第"+str(i)+"档奖励（从高到低）",
                "幻之精华" if i==1 else "",
                "按名称排序，用顿号分隔。可选：1级宝石盒、幻之精华、妖元、天清气、地浊气、土灵参、火灵参、风灵参、水灵参；同一奖励只填一次。",
                placeholder="例如 妖元、幻之精华", max_length=100,
                visible_if=[{"key":"reward_mode","in":["top","fill","any"]}])
          for i in range(1,4)],
        _toggle("reward_fallback","免费刷新用尽后允许非偏好补位",False,
                "关闭时没有偏好奖励就保留次数；尽量派满模式始终允许补位。",
                visible_if=[{"key":"reward_mode","in":["top","any"]}]),
    ],
    "summary": lambda values: (
        ("先领已达标奖励 · 用现有幻兽免费刷新与派遣 · 不花点券"
         if values.get("claim_first", True) is True else
         "跳过领奖 · 只用现有幻兽免费刷新与派遣 · 不花点券")
        + ((" · "+values.get("reward_mode_display", "奖励偏好")) if values.get("reward_mode","default")!="default" else "")
        + ((" · 第"+values["dispatch_scope"]+"档") if values.get("dispatch_scope","all")!="all" else "")
    ),
    "paid": False,
})

# v0.60：幻兽灵魂喂养。新建独立键，只喂当前出战幻兽，旧辅助自由喂养入口不参与。
_FAIRY_FEED_SCOPES = (
    ("both", "主副角色都喂养", "先喂主角色当前出战幻兽，再喂副角色当前出战幻兽；每个角色分别受本次次数上限与每日额度约束。", "默认"),
    ("main", "仅主角色", "只检查并喂养主角色当前出战幻兽，不操作副角色。"),
    ("secondary", "仅副角色", "只检查并喂养副角色当前出战幻兽，不操作主角色。"),
)
_FAIRY_FEED_COUNTS = (
    ("all", "全部可用次数", "按当前官方每日额度、VIP 免费次数余额及现有灵魂逐次喂养，直到额度、等级、灵魂或次数上限停止。", "默认"),
    ("1", "最多1次", "每个选中的角色最多喂养一次，回读核对成功后才结束。"),
    ("2", "最多2次", "每个选中的角色最多喂养两次，每次成功回读后才继续。"),
    ("3", "最多3次", "每个选中的角色最多喂养三次，每次成功回读后才继续。"),
    ("5", "最多5次", "每个选中的角色最多喂养五次，每次成功回读后才继续。"),
)
_FAIRY_FEED = {
    "key": "RUN_FAIRY_FEED",
    "label": "幻兽灵魂喂养 · 当前出战宠升级",
    "original_name": "幻兽灵魂喂养 · 当前出战宠升级",
    "note": "给当前出战幻兽消耗已有灵魂升级 · 按等级与每日免费额度逐次喂养 · 不喂妖元不花点券",
    "short_summary": "仅给当前出战幻兽消耗灵魂升级 · 不喂妖元不花点券",
    "rules": [
        "只处理官方 FairyFeed 的1–200级灵魂档、FairyExp、VIP 与活动1965：消耗类型须为游戏内灵魂，绝不使用妖元物品档99999，不购买、不花点券、不去背包找幻兽。",
        "只选择存档中当前已在主角色或副角色身上的幻兽，默认先主后副；每个角色分别限制全部可用次数或自定次数。活动开放时按活动每日上限，否则按普通上限，再加当前 VIP 免费次数；已喂次数达到额度、出战幻兽达到角色等级或灵魂不足即零写停止。",
        "每次写前重新读取存档和当前等级官方价格，只发一次对应角色、幻兽与当前等级的升级请求；要求成功、无错误、仅扣准确灵魂、无额外物品回包。写后核对点券元宝不变、目标实际总经验与回包经验一致、刷新等级经验一致，灵魂恰扣一次、仅目标角色当日喂养计数恰增一，VIP、幻兽背包、非目标角色与非目标幻兽不变；异常立即停止且不重试。",
        "达到角色等级、当日额度、本次次数上限或灵魂不足时保留余额并停止；不保证升级到指定等级，不将回包暴击未出现视为失败。当前仅有官方离线配置、零网络合约与真号只读预检，尚未真写验证实际扣灵魂、升级或每日计数到账。",
    ],
    "options": [
        _choice("scope", "本次喂养范围", "both", _choices(*_FAIRY_FEED_SCOPES),
                "只读取并处理所选角色的当前出战幻兽；角色不存在或没有出战幻兽时跳过，不去背包找其他幻兽。", kind="select"),
        _choice("count", "每个角色本次最多喂养", "all", _choices(*_FAIRY_FEED_COUNTS),
                "选择全部由官方额度决定；也可每个角色自定次数。每次写前重算价格、额度与余额。", kind="select"),
    ],
    "summary": lambda values: (
        values.get("scope_display", "主副角色都喂养") + " · "
        + values.get("count_display", "全部可用次数") + " · 仅用灵魂不花点券"
    ),
    "group": "日常副本",
    "group_id": "daily-dungeons",
    "original_note": "仅给当前出战幻兽消耗已有灵魂升级，不购买、不使用妖元物品",
    "original_default": False,
    "paid": False,
}
TASKS["RUN_FAIRY_FEED"] = _FAIRY_FEED
_TASKS.append(_FAIRY_FEED)
for _group in _GROUPS:
    if _group["id"] == "daily-dungeons":
        _group["tasks"].append("RUN_FAIRY_FEED")
        break

_PET_COLLECT = {
    "key": "RUN_PET_COLLECT",
    "label": "灵宠采集 · 到期材料免费领取",
    "original_name": "灵宠采集 · 到期材料免费领取",
    "note": "三档到期材料免费领取 · 可选择按原配置续采 · 不双倍不花点券",
    "short_summary": "免费领取三档到期材料，可选领取后继续采集",
    "rules": [
        "只处理当前版本 Collect 配置中的采集材料（木、矿、布）与 Prop 中对应的普通物品；存档必须提供有效服务器时间及三个档位的材料、产量、时长档、宠物、创建和完成时间，字段异常即停。",
        "只领取 reward=0 且 finishTime 不晚于服务器时间的到期档位；可选全部或仅档位1、2、3。另两档无论状态都保留，不召回、不点券立即完成、不双倍、不领取图鉴奖励，不新开空档。",
        "每档写前核对普通背包空位，只发一次 getCollectReward（该档 pos、double=0、must=0）；要求成功无消耗，若有 give 则只能含该档材料且数量恰为存档产量。写后核对目标 reward 已变为正整数且材料、宠物、时长档、产量、创建与完成时间及另两档完全不变，实际背包恰增该材料与产量、容量与灵符及钱包不变；异常立即停止且不重领。",
        "默认仅领取，仍在采集、空档或已领取时零写跳过。选择续采后，先领完，再对所选已领取档位按原材料、原时长、原灵宠重新派出一次；仅在确认可免费续采且原灵宠存在、未占用时执行。异常不重发；未真写验证续采。",
    ],
    "options": [
        _choice("mode", "执行方式", "claim", _choices(
            ("claim", "仅领取奖励", "仅免费领取已到期材料，不安排新的采集。", "默认"),
            ("renew", "领取后继续采集", "免费领奖后，对已领取的所选档位沿用原材料、原时长、原灵宠续采一次；不花点券。"),
        ), "不会召回、加速、双倍领取，也不会为从未采集的空档新派灵宠。", kind="select"),
        _choice("position", "本次领取档位", "all", _choices(
            ("all", "全部到期档位", "检查全部档位；正在采集和空档保留，已领取档位仅在续采模式下再次派出。", "默认"),
            ("1", "仅档位1", "只检查并领取第一个采集档位，其它两个档位保持原样。"),
            ("2", "仅档位2", "只检查并领取第二个采集档位，其它两个档位保持原样。"),
            ("3", "仅档位3", "只检查并领取第三个采集档位，其它两个档位保持原样。"),
        ), "档位保持游戏里的3、6、12小时分类；这里不更改材料、时长档或灵宠。", kind="select"),
    ],
    "summary": lambda values: (
        values.get("position_display", "全部到期档位") + (" · 领取后继续采集" if values.get("mode") == "renew" else " · 免费领取不双倍不重派")
    ),
    "group": "日常副本",
    "group_id": "daily-dungeons",
    "original_note": "免费领取已到期材料，可选原配置续采一次，不双倍、不花点券",
    "original_default": False,
    "paid": False,
}
TASKS["RUN_PET_COLLECT"] = _PET_COLLECT
_TASKS.append(_PET_COLLECT)
for _group in _GROUPS:
    if _group["id"] == "daily-dungeons":
        _group["tasks"].append("RUN_PET_COLLECT")
        break

# The clean first-run plan matches the six recommendations shown in v0.2.
# The original 51-switch selection remains available as a one-click preset.
_ORIGINAL_DEFAULT_PLAN = tuple(
    task["key"] for task in _SOURCE["tasks"] if task["default"]
)
DEFAULT_PLAN = (
    "RUN_VIP_GIFT", "RUN_MONTHCARD_REWARD", "RUN_FLUSHOU", "RUN_DEVOTE",
    "RUN_FOREST", "RUN_PET_TOWER",
)
_extras = {
    "RUN_FUN_BLACK_MARKET": ("黑市灵魂日常", "消耗灵魂购买灵魂商品，使用剩余 VIP 免费刷新，不使用点券。"),
    "RUN_FUN_MONSTER_CARD": ("妖王帖免费抽取", "只抽今日剩余免费次数，逐次核对。"),
}
for _key, (_label, _note) in _extras.items():
    _task = dict(key=_key,label=_label,note=_note,short_summary=_note,rules=[_note],options=[],
                 group="日常补充",group_id="extras",original_default=False,paid=False)
    TASKS[_key]=_task
    _TASKS.append(_task)
_GROUPS.append(dict(id="extras",title="日常补充",tasks=list(_extras)))

# 原版「我的日常」本来就有藏宝洞免费挑战；托管它的现有协议执行器，只使用
# 每日剩余免费次数。每局先 beginBattle，等待后 endBattle 上报胜利，再刷新
# 存档核对次数、钱包与到账。不再展示/运行无关的已发布收益任务。
_CAVE_DAILY = {
    "key": "RUN_FUN_CARD_CAVE",
    "label": "藏宝洞 · 每日五次免费挑战",
    "original_name": "藏宝洞免费挑战",
    "note": "使用每日剩余免费次数，最多五局；每局结束上报胜利，并逐局核对次数与奖励",
    "short_summary": "每日最多五局 · 只打免费次数 · 上报胜利并核对奖励",
    "rules": [
        "只运行藏宝洞原版免费挑战：每局从当前推荐中选守备强度最高的目标，或向指定挑战码发起一次挑战；仅使用每日剩余免费次数，最多五局，用尽立即停止。",
        "每局依次查询存档与余额、读取目标、发送一次开局请求、等待结算间隔、上报一次胜利结算，再刷新存档核对。胜利由游戏结算接口直接上报，不是实时手操或保证胜率。",
        "逐局核对已用次数恰增一、点券元宝不变、无额外消耗、回包奖励实际入包；异常停止且不自动重发。请求结果不明时请先核对游戏内次数、乾金玉与记录。",
    ],
    "options": [
        _choice("mode", "对手选择", "recommend", _choices(
            ("recommend", "每局推荐最高守备", "每局刷新推荐列表，选当前守备强度最高的对手。", "默认"),
            ("specified", "指定挑战码", "向填写的已发布藏宝洞发起挑战；开局前读取其当前布局，不存在或格式错误则停止。"),
        ), "每日免费挑战不购买次数。推荐方式会自动跟随当前服务器给出的推荐列表。", kind="select"),
        _text("code", "指定挑战码", "", "形如 UID_r编号_展位编号；仅在选择指定挑战码时使用。",
              placeholder="例如 123456_r1_1", max_length=80,
              visible_if=[{"key": "mode", "in": ["specified"]}]),
        _choice("times", "本次最多挑战", "5", _choices(
            ("5", "最多五局", "按每日剩余免费次数执行，最多五局；次数已用尽则停止。", "默认"),
            ("1", "最多一局", "只尝试一局，仍受每日免费剩余次数限制。"),
            ("2", "最多两局", "最多两局，仍受每日免费剩余次数限制。"),
            ("3", "最多三局", "最多三局，仍受每日免费剩余次数限制。"),
            ("4", "最多四局", "最多四局，仍受每日免费剩余次数限制。"),
        ), "这里只限制本次局数，游戏中的每日免费剩余次数始终优先。", kind="select"),
        _number("wait", "结算间隔", 2, 0, 3600, 1, "秒",
                "开局后等待这一时间再上报结算；也会作为两局之间的间隔。"),
    ],
    "summary": lambda values: (
        ("推荐最高守备" if values.get("mode", "recommend") == "recommend"
         else "指定挑战码")
        + " · " + values.get("times_display", "最多五局")
        + " · 间隔" + str(values.get("wait", 2)) + "秒 · 只用免费次数"
    ),
    "group": "任务 1",
    "group_id": "daily-1",
    "original_note": "使用每日剩余免费次数，每局上报胜利并核对次数与奖励",
    "original_default": False,
    "paid": False,
}
TASKS["RUN_FUN_CARD_CAVE"] = _CAVE_DAILY
_TASKS.append(_CAVE_DAILY)
for _group in _GROUPS:
    if _group["id"] == "daily-1":
        _group["tasks"].insert(0, "RUN_FUN_CARD_CAVE")
        break
# 日常页的“日常任务”列表沿用目录顺序；藏宝洞固定排第一行。
_TASKS.remove(_CAVE_DAILY)
_TASKS.insert(0, _CAVE_DAILY)
# 只修改展示与选项；不改旧方案中的勾选和次数。
def _strategy(key, title, choices, hint):
    return _choice(key, title, choices[0][0], _choices(*choices), hint, kind="select")

_tower = TASKS["RUN_DEMON_TOWER2"]
_tower.update(label="镇妖塔", note="每轮 5 场，只用免费次数", short_summary="选择已解锁层段，逐场领取灵符和符魂",
    rules=["按官方镇妖塔16个层段配置核对每层五场及当前普通/VIP掉落；默认只选服务器最高纪录层段（不跨层），指定层段时会逐段切换。五场已完成时核实免费次数与背包不变后允许同层重新选组；指定其他已解锁层段可在重新选组后逐段切换；中途进度不丢弃，未解锁则跳过，不购买或重置次数。",
           "只使用服务器已下发的免费挑战次数，本次最多可选1至5轮，每轮固定进行五场内置协议挑战。每场结算后逐项领取回包列出的掉落；不扫荡、不使用付费购买分支。",
           "只接受官方该层段配置的灵符与符魂，全部保留、不自动出售。开局前为整轮预留灵符空位，并为尚未拥有的符魂预留普通物品格；不足即跳过。符魂库存与灵符数量以实际入包核对。",
           "每步核对成功回包、消耗、点券元宝不变，整轮回读每日重置标记、免费次数恰减1、物品与灵符实际入包及新增数量；异常或结果不明即停，不重试、不补结算。"],
    summary=lambda o: dict(_tower_labels).get(o.get("layer","best"),"当前层段")+" · 最多 "+o.get("rounds","1")+" 轮")
_tower_labels=[("best","最高纪录层段（不切层）"),("current","当前层段")]+[
    (str(i),f"第 {(i-1)*10+1}–{(i-1)*10+5} 层") for i in range(1,17)]
_tower["options"].insert(0,_strategy("layer","挑战层段",[(k,label,"从层段起点挑战；已完成的整轮可重新选组。") for k,label in _tower_labels],
    "指定层段时会切换到对应起点，不清除未完成的进度。"))
_maze=TASKS["RUN_FREE_MAZE"]
_maze.update(label="造梦迷宫",note="公开迷宫榜 · 每日任务通关3次可领奖 · 支持继续挑战",short_summary="选图、挑战与领奖",
    rules=["只从服务器公开自由迷宫榜（type 100）选择其他玩家发布、挑战不少于100次且历史通关率严格高于95%的迷宫，按通关率与样本量择优；每次进图前重新核对详情仍符合条件，找不到就跳过，不使用固定迷宫或低通过率名单。",
           "按所选执行内容行动：探索做协议开局、等待与内置通关结算（不是实时手操或保证真实通关），仅领奖不进入新地图；每日任务目标为官方配置通关3次，并非每日挑战上限；本次可自定1至99次（工作台单批保护上限），默认3次补足任务。只挑战或明确设置超过3次时，可在达标后继续；达标前逐局核对任务进度增加1，达标后核对明确结算成功、任务状态与钱包不变，异常即停不重发。",
           "只领取任务990020的官方活跃/斗宠点数奖励，确实可领时只发一次领奖；回读状态转为已领取是核心确认，回包点数仅校验并报告，未真号写验证实际点数到账，不宣称余额已核实。",
           "全程核对无消耗、点券和元宝、跨日标记不变；不购买次数、不报名PvP、不使用固定样本、不打印或写入其他玩家身份资料。领奖前若服务器已判已领则不重复领奖，任何异常不重试。"],
    summary=lambda o: "仅领已完成奖励" if o.get("action")=="claim" else
      ("优先挑战次数多" if o.get("rank")=="popular" else "优先高通关率")+" · 最多 "+o.get("rounds","3")+" 次"+(" · 不领奖" if o.get("action")=="play" else " · 达标领奖"))
_maze["options"]=[
    _strategy("action","执行内容",[("auto","挑战并领奖","达标后领取每日奖励。"),("play","只挑战","保留奖励，稍后领取。"),("claim","只领奖","不进入迷宫。")],"每日通关 3 次可领奖。"),
    _strategy("rank","选图偏好",[("rate","通关率优先","通关率相同再比较挑战次数。"),("popular","挑战次数优先","优先选择样本较多的迷宫。")],"只从公开榜选择。"),
    _choice("rounds","本次挑战次数","3",_choices(*[(str(i),f"{i} 次","按设置和可用条件执行。") for i in range(1,100)]),"3次只是每日任务目标；可自定1至99次，99为单批保护限制，不代表游戏每日上限。",kind="select")]
for _field in _maze["options"][1:]:
    _field["visible_if"]=[{"key":"action","in":["play","auto"]}]
_star=TASKS["RUN_STAR_MAZE"]
_star.update(label="星斗幻境",note="通关或补领灵玉宝箱",short_summary="通关并领取灵玉宝箱或仅补领",
    rules=["只补领时不进入新地图、不重置；探索时可能触发普通重置，需自行确认。",
           "探索按参考协议读取地图、走节点、完成战斗/宝箱事件并结算，最多打通三大层；不是实时手操，可能等待数分钟。",
           "商店只允许购买经服务器商品列表确认的星币馒头，星币不足或限购即跳过；点券/宝石消耗出现在回包即停止；不用点券领奖、复活或加体力。",
           "只使用免费领奖与普通重置；换图有次数与冷却限制，网络异常不触发重置，不保证通关或掉率。"],
    summary=lambda o:"仅补领灵玉宝箱" if o.get("mode")=="claim" else "通关并领取灵玉宝箱")
_star["options"]=[_strategy("mode","执行内容",[("explore","通关并领取灵玉宝箱","完成本次三大层。"),("claim","仅补领灵玉宝箱","不挑战、不重置。")],"受每周领奖额度限制。")]
_river=dict(key="RUN_RIVER_ROB",label="通天河 · 抢船",group="任务 1",group_id="daily-1",paid=False,
    note="周末 12:00–15:00 · 每日最多 4 次",short_summary="只抢船，不发船或领取护送奖励",
    rules=["按当前存档筛选目标。没有符合条件的船时等待至搜索时限，不购买次数。",
           "海舰可优先再抢一次，两次都占每日额度。发船、护航与领奖在通天河页操作。"],
    options=[
      _strategy("target","抢船目标",[("sea","只抢海舰","最高船档。"),("all","所有船档","不限制船档。"),("qi","两种灵气海舰","天清气或地浊气。"),("heaven","天清气海舰","只选天清气。"),("earth","地浊气海舰","只选地浊气。")],"按船档和货物筛选。"),
      _choice("rounds","抢船上限","1",_choices(*[(str(i),f"{i} 次","以今日剩余次数为限。") for i in range(1,5)]),"每日最多 4 次。"),
      _toggle("full","只选满额奖励目标",True,"按角色等级过滤奖励打折的目标。"),
      _toggle("chain","优先连抢海舰",False,"同一艘海舰最多连续抢两次。"),
      _number("search","搜索时限（秒）",120,10,600,1,"秒","超时后不再寻找新的目标。"),
      _number("wait","战斗等待（秒）",25,1,30,1,"秒","单次进入战斗后的等待时间。")],
    summary=lambda o: next(x["label"] for x in _river["options"][0]["choices"] if x["value"]==o.get("target","sea"))+" · 最多 "+o.get("rounds","1")+" 次")
TASKS[_river["key"]]=_river
_TASKS.append(_river)
next(g for g in _GROUPS if g["id"]=="daily-1")["tasks"].append(_river["key"])
_TASKS.append(_EVENT_CHRISTMAS)
_TASKS.append(_EVENT_REBIRTH)
for _new_key in ("RUN_ACT_CHRISTMAS", "RUN_REBIRTH_TRIAL"):
    next(g for g in _GROUPS if g["id"]=="limited-events")["tasks"].append(_new_key)
_XIANJING = {
    "key": "RUN_XIANJING_CLAIM", "label": "仙晶任务", "original_name": "仙晶任务",
    "note": "按当前角色活动名称识别，只领已完成普通任务与可领奖励",
    "short_summary": "只领已完成任务和已解锁普通奖励，不购买",
    "rules": [
        "使用当前官方 WhiteDragonHelper、Role 与 Activity 表核对对应角色活动，当前存档须确认开放。角色不明确时显示仙晶任务；不同双角色共用存档只领取共同任务。",
        "依 WhiteDragonTask 表，仅领取服务端已标记可领的每日完成任务、等级、主线星数、战力普通奖励，按官方清单核对物品与装备实际入包。每日任务按服务器重置，不补做、不接取。",
        "背包或装备栏空间不足时保留不领；领取前后检查钱包与活动状态，异常停止不重发。至尊和特殊奖励如未确认解锁或无法独立核对则保留，不进入超值折扣、商店，不购买或解锁。",
    ],
    "group": "日常任务2", "group_id": "daily-2", "paid": False,
    "options": [], "summary": lambda values: "领取已完成普通任务与可领奖励",
    "original_note": "按当前角色领取仙晶任务", "original_default": False,
}
TASKS[_XIANJING["key"]] = _XIANJING
_TASKS.append(_XIANJING)
_group = next(g for g in _GROUPS if g["id"]=="daily-2")
if "RUN_LIVENESS" in _group["tasks"]:
    _group["tasks"].insert(_group["tasks"].index("RUN_LIVENESS"), _XIANJING["key"])
else:
    _group["tasks"].append(_XIANJING["key"])
TASK_IDS = tuple(TASKS)


def canonical_key(key):
    """Accept saved v0.2 keys while keeping v0.3 state on original switch IDs."""
    return ALIASES.get(key, key)


def _is_visible(option, values):
    for condition in option.get("visible_if", []):
        if values.get(condition["key"]) not in condition.get("in", []):
            return False
    return True


# Plans store the requested number, not a dropdown index. Keep old choice
# values readable and "all" distinct. A finite window only limits a single
# execution, never the saved plan; live quota checks still run at each step.
# Count successful stages, not resets, in the pet trial. "all" retains the
# previous behavior for plans made before these fields existed.
DUNGEON_COUNTS = {
    "RUN_NINE_TOWER": "NINE_PLAN_TIMES", "RUN_TEN": "TEN_PLAN_TIMES",
    "RUN_WANXIANG": "WANXIANG_PLAN_TIMES", "RUN_PET_PVE_DAILY": "PET_PVE_PLAN_TIMES",
    "RUN_PET_TOWER": "PET_TOWER_STAGES",
}
for _key in DUNGEON_COUNTS:
    _unit = "关" if _key == "RUN_PET_TOWER" else "次"
    TASKS[_key]["options"].append(_choice(
        "times", "本次通关数" if _unit == "关" else "执行次数", "all",
        _choices(("all", "全部可用", "按当前免费剩余次数执行，不购买。", "默认")),
        "填写正整数或选择全部。"+("每过一关计一次，达到填写数量后不再重置。" if _unit=="关" else "免费次数或能量用完即停，不自动补次。"),
        visible_if=[{"key":"mode","in":["manual","sweep","first_then_manual","first_then_sweep"]}] if _key=="RUN_PET_PVE_DAILY" else None))
COUNT_MAX = 2_147_483_647
_COUNT_WINDOWS = {
    "RUN_RIVER_ROB":4,
    **dict.fromkeys(DUNGEON_COUNTS),
    "RUN_DEMON_TOWER2":5, "RUN_MANHUANG":5, "RUN_NIGHTMARE_SKY":2,
    "RUN_ACCEPT_DAILY_TASKS":5, "RUN_ARENA":10, "RUN_PET_ARENA":10,
    "RUN_ACT_GM":2, "RUN_SKY":2, "RUN_ELITE_STONE":4, "RUN_FREE_MAZE":99,
    "RUN_GROWTH_DUNGEON":16, "RUN_GROWTH_MANHUANG":20,
    "RUN_GROWTH_HALO":5, "RUN_HALO_SOLO":5, "RUN_ELITE_FREE":2, "RUN_ADVANCED_ELITE":6,
    "RUN_NIGHTMARE_FREE":99, "RUN_TIME_ENERGY":15,
    "RUN_CLOUD_LADDER":None, "RUN_BEAST_INVASION":None, "RUN_FAIRY_FEED":None,
}


def is_count(value):
    return (isinstance(value,str) and 1 <= len(value) <= 10 and value.isascii()
            and value.isdecimal() and not value.startswith("0") and int(value) <= COUNT_MAX)


for _field in TASKS["RUN_FOREST"]["options"]:
    if _field["key"] in ("manual_limit","sweep_limit"):
        _field.update(manual_count=True,batch_window=4)


for _key, _window in _COUNT_WINDOWS.items():
    for _opt in TASKS[_key]["options"]:
        if _key in DUNGEON_COUNTS and _opt["key"] != "times":
            continue
        if _opt["key"] in {"rounds","count","attempts","battles","rolls","times"}:
            _opt.update(manual_count=True, batch_window=_window)


# Numeric replacements for historical all-count selections. These are the
# currently supported free quota ceilings (not the current account's balance).
# Every worker still rechecks actual remaining quota and resources before acting.
DAILY_ALL_COUNTS = {
    "RUN_ACCEPT_DAILY_TASKS": ("count", 5), "RUN_ARENA": ("rounds", 10),
    "RUN_PET_ARENA": ("rounds", 10), "RUN_NINE_TOWER": ("times", 3),
    "RUN_TEN": ("times", 3), "RUN_WANXIANG": ("times", 2),
    "RUN_PET_PVE_DAILY": ("times", 2), "RUN_PET_TOWER": ("times", 12),
    "RUN_ADVANCED_ELITE": ("times", 6), "RUN_FAIRY_FEED": ("count", 30),
    "RUN_GROWTH_HALO": ("rounds", 5),
}
DAILY_COMPLETE_COUNTS = frozenset(("RUN_ARENA","RUN_PET_ARENA","RUN_PET_TOWER","RUN_ACCEPT_DAILY_TASKS","RUN_FAIRY_FEED"))
for _key, (_field, _count) in DAILY_ALL_COUNTS.items():
    for _opt in TASKS[_key]["options"]:
        if _opt["key"] == _field:
            _opt["daily_numeric_default"] = _count
            if _key in DAILY_COMPLETE_COUNTS:
                _opt["daily_complete_mode"] = True

def numeric_daily_options(key, options, *, restore_previous_full=False):
    """Whole-quota tasks retain all; other repeatable dungeons use numeric counts."""
    item = DAILY_ALL_COUNTS.get(key)
    if not item or not isinstance(options, dict):
        return options
    field, count = item
    if key == "RUN_PET_TOWER" and options.get("rounds") == "1":
        count = 6
    if key in DAILY_COMPLETE_COUNTS:
        # One-time compatibility correction for the previous numeric-only release.
        # Future explicit numeric values, even the quota ceiling, remain unchanged.
        if restore_previous_full and options.get(field) == str(count):
            return {**options, field: "all"}
        return options
    if options.get(field) == "all":
        return {**options, field: str(count)}
    return options

from .task_timing import TIMINGS

_timing_visible = {
    'RUN_CLOUD_LADDER': [{'key':'mode','in':['roll']}],
    'RUN_STAR_MAZE': [{'key':'mode','in':['explore']}],
    'RUN_FREE_MAZE': [{'key':'action','in':['auto','play']}],
    'RUN_ELITE_FREE': [{'key':'mode','in':['card','stone']}],
}
# Field-specific visibility: the unified Beast Realm view offers first-clear,
# repeat challenge and sweep; only show waiting controls for the selected path.
_dungeon_timing_visible = {
    ('RUN_PET_PVE_DAILY','round_seconds'): [{'key':'mode','in':['manual','first','first_then_manual','first_then_sweep']}],
    ('RUN_PET_PVE_DAILY','sweep_round_seconds'): [{'key':'mode','in':['sweep','first_then_sweep']}],
}
for _key, _timings in TIMINGS.items():
    for _field, _title, _default, _minimum, _, _attr in _timings:
        _ms = _field.endswith('_ms')
        _unit = '毫秒' if _ms else '秒'
        _hint = f'默认 {_default} {_unit}。只调整工作台等待时间，不改变游戏限制。'
        if _field == 'layer_limit':
            _hint = '游戏冷却按服务器计时。剩余时间超过上限就保留进度并停止；填 0 表示遇到冷却不等待。'
        _visible = _dungeon_timing_visible.get((_key,_field), _timing_visible.get(_key))
        if _field == 'round_ms' and _key in ('RUN_ELITE_FREE','RUN_ADVANCED_ELITE'):
            _visible = None
            _hint = '默认 1200 毫秒（1.2 秒）。只调整已核对完成后的轮次节奏，保留原有结算与回读等待。'
        if _field == 'settle_extra_seconds':
            if _key == 'RUN_ADVANCED_ELITE':
                _visible = [{'key':'mode','in':['manual','card','stone']}]
                _hint = '仅通关固定等待 25 秒，拾取/翻牌固定结算等待 1.2 秒。此项为额外等待，默认 0 秒，保留原有等待和核对。'
            elif _key == 'RUN_ELITE_FREE':
                _visible = [{'key':'mode','in':['manual']}]
                _hint = '仅通关固定等待 2 秒。此项为额外等待，默认 0 秒，保留原有等待和核对。'
        TASKS[_key]['options'].append(_number(_field, _title, _default, _minimum,
            60000 if _ms else 600, 1, _unit, _hint, visible_if=_visible))


BOSS_KEYS = frozenset(k for k in TASKS if k.startswith("RUN_ACT_X") and k!="RUN_ACT_XINGTIAN") | {"RUN_ACT_DRAGON","RUN_ACT_FIGHT_GM","RUN_ACT_CHRISTMAS"}
for _key in BOSS_KEYS:
    _task = TASKS[_key]
    _opt = _choice("rounds", "本次最多挑战几场", "1",
                   _choices(("1", "1场", "最多执行1场，保留其余免费机会。")),
                   "按官方共享免费次数选择，实际剩余不足即停，不购买。")
    _opt.update(manual_count=True, boss_count=True, max=1, batch_window=1)
    _task["options"].append(_opt)
    _task["short_summary"] = _task["short_summary"].replace("每次运行最多1场", "可选挑战次数")
    _task["rules"] = [r.replace("每轮最多挑战1场", "按所选挑战次数执行")
                       .replace("最多执行1场", "按所选挑战次数执行") for r in _task["rules"]]

_event_visible=[{"key":"mode","in":["run_only","run_claim"]}]
def _rebirth_label(layer, official_name=""):
    """Keep values numeric and sorted while labeling official difficulty tiers."""
    if official_name:
        rank=official_name
    elif 1<=layer<=30:
        rank=("人阶","地阶","天阶")[(layer-1)//10]+"壹贰叁肆伍陆柒捌玖拾"[(layer-1)%10]+"重"
    else:
        return f"第{layer}层"
    return f"{rank}（第{layer}层）"

TASKS["RUN_REBIRTH_TRIAL"].update(options=[
    _strategy("mode","本轮执行方式",[("run_claim","挑战并领取阶段奖励","挑战结束后领取"),("claim_only","仅领取已达标奖励","不挑战"),("run_only","只挑战不领奖","保留奖励")],"仅免费操作"),
    _choice("target_layer","目标层数","",_choices(("","请选择目标层数","挑战前必须选择"),*[(str(i),_rebirth_label(i),"战力或机制不满足时提前停止") for i in range(1,31)]),"保留已选目标；实际按最新官方配置安全上限执行",kind="select"),
    {**_number("wait","每层结算等待（秒）",10,0,174,1," 秒","输入 0–174 秒；0 表示不额外等待，单层限时 180 秒"),"legacy_numeric_string":True}],
    note="按所选方式执行，战力不足时不再开新层。", summary=lambda o: "仅领取已达标奖励" if o.get("mode")=="claim_only" else
        ("只挑战" if o.get("mode")=="run_only" else "挑战并领奖")+(f" · 至第 {o['target_layer']} 层" if o.get("target_layer") else " · 请选择目标层数")+f" · 等待 {o.get('wait','10')} 秒")
for _o in TASKS["RUN_REBIRTH_TRIAL"]["options"][2:]:
    _o["visible_if"]=_event_visible
TASKS["RUN_THANKSGIVING_LOGIN"].update(options=[
    _strategy("mode","执行方式",[("claim","领取今日可领档位","每日最多一档"),("preview","仅预览今日奖励","不发送领取请求")],"不补签、不购买")],
    note="每日最多领取一档，预览不会领奖。", summary=lambda o:"仅预览 · 不领取" if o.get("mode")=="preview" else "领取今日可领档位 · 不补签")

def _event_limits():
    try:
        from . import updater
        version,_=updater._modules()
        folder=version.latest_config_folder(updater.CORE_DIR)
        return _read_limits(folder,tuple((folder/name).stat().st_mtime_ns for name in ("Dungeon.json","DungeonHelper.json")))
    except (OSError,TypeError,ValueError,ImportError,AttributeError,RuntimeError):
        return {}

@lru_cache(maxsize=3)
def _read_limits(folder,stamp):
    from lanyue_mirror_boss_runner import BOSSES
    rows=json.loads((folder/"Dungeon.json").read_text(encoding="utf-8-sig"))
    helpers=json.loads((folder/"DungeonHelper.json").read_text(encoding="utf-8-sig"))
    out={}
    for spec in BOSSES.values():
        pair=spec["mids"]
        def matches(mid):
            helper=helpers.get(str(mid)) or {}
            ids=str(helper.get("shareDailyDungeonId","")).split(";")
            return (helper.get("id")==mid and len(ids)==2 and set(ids)==set(map(str,pair))
                    and helper.get("dungeonTreasureShareId")==-1)
        if not all(matches(mid) for mid in pair):
            continue
        a,b=(rows.get(str(n)) or {} for n in spec["mids"])
        if any(row.get("treasureShareId") not in (None,-1) for row in (a,b)):
            continue
        n=a.get("dailyCountMax")
        if (a.get("id"),b.get("id"))!=spec["mids"] or not a.get("activityId") or a.get("activityId")!=b.get("activityId"):
            continue
        if type(n) is int and n>0 and b.get("dailyCountMax")==n:
            out[spec["key"]]={"free":n,"prices":{mode:r["consume_count"] for mode,r in zip(("normal","hard"),(a,b))
                if r.get("consume_type")=="coin" and r.get("consume_subType")=="ticket" and type(r.get("consume_count")) is int and r["consume_count"]>0}}
    return out


def execution_options(key, values):
    window = _COUNT_WINDOWS.get(key)
    if key in BOSS_KEYS:
        window = next(o["batch_window"] for o in task_view(key)["options"] if o["key"] == "rounds")
    if window:
        for option in TASKS[key]["options"]:
            name = option["key"]
            if option.get("manual_count") and is_count(values.get(name)) and int(values[name]) > window:
                return {**values, name: str(window)}
    return values


def task_view(task_key):
    task=TASKS[task_key]
    if task_key=="RUN_REBIRTH_TRIAL":
        from engine.core.lanyue_rebirth_policy import public_limits
        limits=public_limits()
        if not limits.get("configured"):
            return task
        data=copy.deepcopy(task)
        data["rebirth_limits"]=copy.deepcopy(limits)
        maximum,cap=limits["official_max"],limits["challenge_max"]
        rewards="、".join(map(str,limits["reward_layers"]))
        data["note"]=f"当前官方{maximum}层，自动挑战最多{cap}层，奖励档位{rewards}；遇未知机制停止。"
        data["rules"][1]=f"当前官方上限{maximum}层，按已核实的免费协议与战力自动挑战最多{cap}层；投票是选择下期妖王，不影响当期通关，本任务不投票。目标超过安全上限时仅运行到安全上限。"
        data["rules"][3]=f"当前阶段奖励档位：{rewards}层。只领服务器标记为可领取且已达到的奖励，核对奖励入包与无消耗。"
        option=next(o for o in data["options"] if o["key"]=="target_layer")
        existing={c["value"]:c for c in option["choices"]}
        # Never remove any old valid target on a configuration refresh: the
        # persisted choice survives even when a new period's cap is lower.
        for i in range(1,max(30,maximum)+1):
            key=str(i)
            row=existing.get(key,{"value":key,"label":f"到第 {i} 层","description":""})
            row["label"]=_rebirth_label(i,limits.get("floor_names",{}).get(key,""))+("（遇机制停止）" if i>cap else "")
            row["description"]=("本期安全执行上限%d层，保存目标不变"%cap if i>cap else "战力不足时提前停止")
            existing[key]=row
        option["choices"]=[existing[""]]+[existing[str(i)] for i in range(1,max(30,maximum)+1)]
        option["help"]=f"当前官方{maximum}层；最多自动挑战{cap}层。已保存目标不随配置刷新改变。"
        return data
    if task_key in BOSS_KEYS:
        cap = _event_limits().get(task_key, {}).get("free", 1)
        if type(cap) is not int or not 1 <= cap <= COUNT_MAX:
            cap = 1
        data = copy.deepcopy(task)
        option = next(o for o in data["options"] if o["key"] == "rounds")
        option.update(max=cap, batch_window=cap)
        return data
    kinds={"RUN_ELITE_FREE":"elite","RUN_ADVANCED_ELITE":"advanced","RUN_NIGHTMARE_FREE":"nightmare"}
    kind=kinds.get(task_key)
    if not kind:return task
    from engine.core.version_adaptation import scan
    try:
        rows=scan()[kind]
    except (OSError,ValueError,TypeError,KeyError):
        return task
    data=copy.deepcopy(task)
    for opt in data["options"]:
        if opt["key"] not in ("stage","end"):continue
        if kind=="advanced" and opt["key"]=="end":
            opt["choices"][0]["description"]="只执行所选关卡，共享免费宝箱。";opt["help"]="只执行所选关卡，不扩大范围。"
            continue
        existing={c["value"]:c for c in opt["choices"]}
        special=[c for c in opt["choices"] if c["value"] in ("auto","same")]
        opt["choices"]=special+[{**existing.get(str(r["mid"]),{"value":str(r["mid"]),"description":"官方配置适配"}),"label":f'{r["mid"]} {r["name"]}'} for r in rows]
        if kind=="advanced" and rows:
            opt["help"]="按最新官方配置选择已核验的绝煞关卡；共享免费次数不变。"
    if kind=="advanced" and rows:
        data["note"]="绝煞副本 · 每日共享宝箱上限6次 · 已通关方可挑战或耗能扫荡 · 不购买"
        data["short_summary"]="绝煞 · 独立共享宝箱 · 不购买"
        data["rules"][0]="按最新官方配置确定绝煞关卡，每天共享免费宝箱上限6次；与普通精英各关每日2次独立。逐轮核对实际剩余次数，不购买。";data["rules"][1]="仅对已通关且满足官方前置关卡和战力条件的目标执行；共享宝箱正常领取，不出售。";data["rules"][3]="扫荡核对官方三星、战力、解锁条件与10速通能量；每轮核对共享次数、能量、入包和钱包，不购买。";
    return data

def default_options(task_key):
    task = task_view(task_key)
    return {option["key"]: copy.deepcopy(option["default"]) for option in task["options"]}


def normalize_options(task_key, incoming=None):
    """Validate and fill a task's options, accepting only visible fields."""
    task = task_view(task_key)
    incoming = incoming or {}
    if not isinstance(incoming, dict):
        raise ValueError("任务选项必须是一个对象")
    values = default_options(task_key)
    for option in task["options"]:
        key = option["key"]
        if key in incoming and _is_visible(option, values):
            values[key] = _validate_value(option, incoming[key])
    # A dependent value can refer to a controller that appears later in the
    # schema; run a second pass so unknown parent order never matters.
    for option in task["options"]:
        key = option["key"]
        if key in incoming and _is_visible(option, values):
            values[key] = _validate_value(option, incoming[key])
    return {option["key"]: values[option["key"]] for option in task["options"] if _is_visible(option, values)}


def _validate_value(option, value):
    kind = option["type"]
    key = option["key"]
    label = option["label"]
    if kind in {"choice", "select"}:
        if option.get("manual_count") and is_count(value):
            return value
        allowed = [choice["value"] for choice in option["choices"]]
        if value not in allowed:
            raise ValueError(f"「{label}」的取值不在可选范围内")
        return value
    if kind == "toggle":
        if not isinstance(value, bool):
            raise ValueError(f"「{label}」必须是开启或关闭")
        return value
    if kind == "number":
        # Older rebirth presets stored select values as decimal strings.
        if option.get("legacy_numeric_string") and isinstance(value,str) and value.isascii() and value.isdecimal() and len(value)<=3:
            value=int(value)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"「{label}」必须是数字")
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(f"「{label}」必须是整数")
        value = int(value)
        if value < option["min"] or value > option["max"]:
            raise ValueError(f"「{label}」需要在 {option['min']}–{option['max']} 之间")
        return value
    if kind == "text":
        if not isinstance(value, str):
            raise ValueError(f"「{label}」必须是文本")
        limit = option.get("max_length", 2000)
        if len(value) > limit:
            raise ValueError(f"「{label}」不能超过 {limit} 个字符")
        return value.strip()
    if kind == "multi":
        allowed = {choice["value"] for choice in option["choices"]}
        if not isinstance(value, list) or any(v not in allowed for v in value):
            raise ValueError(f"「{label}」包含不可选的取值")
        return list(dict.fromkeys(value))
    raise ValueError(f"不支持的选项类型：{kind}")


def _display_label(task, key, value):
    """Resolve a choice value to its short display label."""
    option = next(o for o in task["options"] if o["key"] == key)
    choice = next((c for c in option["choices"] if c["value"] == value), None)
    if choice is None:
        return str(value)
    label = choice["label"]
    # Keep long status lines readable: "自动：最高已解锁的那 5 层" → "最高已解锁的5层".
    if label.startswith("自动："):
        return label.removeprefix("自动：").replace(" ", "")
    if key == "stage" and label.startswith("自动选关（"):
        return "自动选关"
    # Stage labels begin with a numeric key; show the Chinese name in summaries.
    if key in {"stage", "start", "end"} and " " in label:
        return label.split(" ", 1)[1]
    return label


def summarize_options(task, options):
    """Return a plain-language one-line policy summary for a task."""
    task=task_view(task["key"]) if task.get("key") in TASKS else task
    if "summary" in task:
        # Fill private lookups used by the small lambdas without exposing them
        # through the JSON catalog.
        resolved = dict(options)
        for option in task["options"]:
            key = option["key"]
            if key in options and option["type"] in {"choice", "select"}:
                resolved[key + "_display"] = _display_label(task, key, options[key])
        text = task["summary"](resolved)
    else:
        text = task["short_summary"]
    if task.get("key") in DUNGEON_COUNTS and not (task.get("key")=="RUN_PET_PVE_DAILY" and options.get("mode")=="first"):
        n = options.get("times","all")
        text += " · 全部可用" if n=="all" else f" · 本次最多{n}"+("关" if task["key"]=="RUN_PET_TOWER" else "次")
    if task.get("key") in BOSS_KEYS:
        text = text.replace("每次运行最多1场", "每次运行最多" + str(options.get("rounds", "1")) + "场")
    return text


@lru_cache(maxsize=2)
def _mh_guide(folder):
    # Local configuration only. No save, credentials or transport.
    from lanyue_weekly_pve_runner import _policy_from_manhuang
    share, dungeon, grades, drops, props = (
        json.loads((folder / (name + ".json")).read_text("utf-8-sig"))
        for name in ("DungeonTreasureShare","Dungeon","DungeonGrade","DropSvr","Prop"))
    policy = _policy_from_manhuang(share, dungeon, grades, drops, props)
    stages = {}
    for index, name in enumerate(_mh_names):
        mid = 1410101 + index
        record = mid - 10000
        row = dungeon[str(mid)]
        prev = 48 if index == 0 else record - 1
        if (row["name"] != name or row["finishBId"] != record or row["prevId"] != str(prev)
                or dungeon[str(prev)]["id"] != prev):
            raise ValueError("蛮荒前置关配置已变化")
        materials = [props[k]["name"] for k in policy["stages"][str(record)]["classes"]]
        if not all(isinstance(x,str) and x.strip() for x in materials):
            raise ValueError("材料名称缺失")
        stages[str(mid)] = {"prev":dungeon[str(prev)]["name"], "materials":list(dict.fromkeys(materials))}
    return {"stages":stages, "limit":policy["max"]}


def _local_mh_guide():
    try:
        from . import updater
        version, _ = updater._modules()
        folder = version.latest_config_folder(updater.CORE_DIR)
        return copy.deepcopy(_mh_guide(folder)) if folder else {}
    except Exception:
        # A missing or incompatible table must not block the rest of the catalog.
        return {}


def public_catalog(allowed_keys=None):
    """Catalog sent to the browser; callables stay on the server.

    The standalone product passes its real-execution whitelist here, so a
    rehearsal-only task never appears as a selectable product feature.  The
    original suite keeps using the complete catalog for compatibility tests.
    """
    allowed = None if allowed_keys is None else set(allowed_keys)
    def visible(key):
        return allowed is None or key in allowed
    groups = []
    for group in _GROUPS:
        keys = [key for key in group["tasks"] if visible(key)]
        if not keys:
            continue
        groups.append({
            "id": group["id"], "title": group["title"],
            "original_title": group.get("original_title", group["title"]),
            "icon": group.get("icon", "list"),
            "tasks": [TASKS[key]["key"] for key in keys],
        })
    limits = _event_limits()
    tasks = []
    for task in _TASKS:
        if not visible(task["key"]):
            continue
        task=task_view(task["key"])
        tasks.append({
            "key": task["key"], "label": task["label"], "note": task["note"],
            "group": task["group"], "group_id": task["group_id"],
            "original_name": task.get("original_name", task["label"]),
            "original_default": task.get("original_default", False),
            "paid": task.get("paid", False),
            "short_summary": task.get("short_summary", "可调整下方策略"),
            "rules": list(task["rules"]),
            **({"boss_limit": copy.deepcopy(limits[task["key"]])} if task["key"] in limits else {}),
            **({"guide": _local_mh_guide()} if task["key"] == "RUN_MANHUANG" else {}),
            **({"rebirth_limits": copy.deepcopy(task.get("rebirth_limits",{}))} if task["key"] == "RUN_REBIRTH_TRIAL" else {}),
            "options": copy.deepcopy(task["options"]),
        })
    return {"version": VERSION, "groups": groups, "tasks": tasks,
            "default_plan": [key for key in DEFAULT_PLAN if visible(key)],
            "original_default_plan": [key for key in _ORIGINAL_DEFAULT_PLAN if visible(key)],
            "real_only": allowed is not None,
            "source_task_count": len(_SOURCE["tasks"])}
