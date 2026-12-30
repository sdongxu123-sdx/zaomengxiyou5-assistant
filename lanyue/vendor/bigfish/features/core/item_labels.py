# -*- coding: utf-8 -*-
"""日志物品标注：把 9 位物品 id 显示为 id(中文名)，把资源 subType 显示为中文名。"""
import json
import os
import re
import threading

from game_config import CONFIG_DIRS
NAME_TABLES = ("Prop.json", "Equipment.json", "Pet.json", "FairyId.json",
               "Feather.json", "Rune.json")
# 服务器回包里掉落与消耗用的是英文 subType（spirit/exp/petEXP...），
# 中文名以客户端同用的 ObjectType 配置为准，不在代码里手抄一份。
RESOURCE_TABLE = "ObjectType.json"
ID_PATTERN = re.compile(r"(?<!\d)(\d{9})(?!\d)")
# Python 字典原样打印出来的资源键与 subType 取值（单引号），例如 'spirit': 2901
# 与 {'type': 'coin', 'subType': 'spirit', ...}。
RESOURCE_KEY_PATTERN = re.compile(r"'([A-Za-z][A-Za-z0-9_]{1,24})':")
RESOURCE_VALUE_PATTERN = re.compile(
    r"((?:sell_|consume_)?sub_?[tT]ype': ')([A-Za-z][A-Za-z0-9_]{1,24})(')")

_names = None
_resources = None
_lock = threading.Lock()


def _load_names():
    """合并道具、装备、宠物、幻兽配置里的 id -> name。"""
    names = {}
    for folder in CONFIG_DIRS:
        for table in NAME_TABLES:
            path = os.path.join(folder, table)
            try:
                with open(path, encoding="utf-8-sig") as stream:
                    data = json.load(stream)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            for item_id, node in data.items():
                if not isinstance(node, dict) or not str(item_id).isdigit():
                    continue
                name = str(node.get("name") or "").strip()
                if name:
                    names.setdefault(str(item_id), name)
    return names


def _ensure_names():
    global _names
    if _names is None:
        with _lock:
            if _names is None:
                _names = _load_names()
    return _names


def name_of(item_id):
    """返回物品中文名；配置中不存在时返回空字符串。"""
    return (_ensure_names() or {}).get(str(item_id), "")


def _load_resources():
    """读 ObjectType 配置里的 subType -> 中文名。"""
    names = {}
    for folder in CONFIG_DIRS:
        try:
            with open(os.path.join(folder, RESOURCE_TABLE), encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for node in data.values():
            if not isinstance(node, dict):
                continue
            sub_type = str(node.get("subType") or "").strip()
            describe = str(node.get("describe") or "").strip()
            if sub_type and describe:
                names.setdefault(sub_type, describe)
    return names


def _ensure_resources():
    global _resources
    if _resources is None:
        with _lock:
            if _resources is None:
                _resources = _load_resources()
    return _resources


# 表里个别行的 describe 写的是界面按钮文案而不是币种名，按客户端实际叫法修正。
# 服务器对今日/本周活跃度用的是同一个 "coin"，ObjectType 里两行 describe 都写「活跃度」，
# 照原样打印会分不出领的是哪一档，所以这里按 EveryDaySetting / EveryWeekSetting 拆开。
RESOURCE_NAME_OVERRIDES = {
    "rechargeMoney2": "充值赠送点券",
    "activePoint": "今日活跃度",
    "duelPoint": "本周活跃度",
}
# 配置表还没收录、但 4.80 起结算会下发的资源；只做兜底，官方 describe 到位后自动让位。
RESOURCE_NAME_FALLBACK = {
    "petLockerPveEXP": "灵宠库经验",
}


def resource_name(sub_type):
    """返回资源 subType 的中文名；配置里没有时返回空字符串。"""
    if sub_type in RESOURCE_NAME_OVERRIDES:
        return RESOURCE_NAME_OVERRIDES[sub_type]
    return ((_ensure_resources() or {}).get(str(sub_type), "")
            or RESOURCE_NAME_FALLBACK.get(str(sub_type), ""))


def drop_label(key):
    """掉落/消耗的 key 写成给人看的样子。

    数字物品 id 原样返回，交给 label_ids 在日志里标注成 id(中文名)；
    资源 subType 换成配置里的中文名；两者都不到的保持原样。
    """
    text = str(key)
    if text.isdigit():
        return text
    return resource_name(text) or text


def reward_name(sub_type):
    """奖励项的显示名：物品走 Prop，资源走 ObjectType，两者都认不出时保持原样。"""
    text = str(sub_type)
    if text.isdigit():
        return name_of(text) or text
    return resource_name(text) or text


def give_text(items):
    """把回包里的 give/consume 列表写成「名称×数量、…」，空列表写「无」。

    直接打印服务器原样回复里的 {'type': 'item', 'subType': 101026001, ...} 对使用者
    没有信息量，领奖类日志一律走这里。
    """
    parts = []
    for item in items or []:
        if not isinstance(item, dict):
            parts.append(str(item))
            continue
        parts.append("%s×%s" % (reward_name(item.get("subType", item.get("id"))),
                                item.get("count")))
    return "、".join(parts) or "无"


def label_ids(text):
    """把日志文本里的物品 id 标注成 id(中文名)，英文资源键换成中文名。

    只改 Python 字典原样打印出来的写法（单引号键），所以 spirit/exp/petEXP 这类
    聚合结果会显示成 灵魂/经验/宠物经验；用 json.dumps 打出来的「服务器原样回复」
    是双引号，保持原样，方便和游戏内面板逐字核对。
    """
    if not text:
        return text
    result = str(text)
    resources = _ensure_resources()
    if resources:
        result = RESOURCE_KEY_PATTERN.sub(
            lambda m: "'%s':" % (resources.get(m.group(1)) or m.group(1)), result)
        result = RESOURCE_VALUE_PATTERN.sub(
            lambda m: "%s%s%s" % (m.group(1), resources.get(m.group(2)) or m.group(2),
                                  m.group(3)), result)
    names = _ensure_names()
    if not names:
        return result

    def replace(match):
        item_id = match.group(1)
        name = names.get(item_id)
        return "%s(%s)" % (item_id, name) if name else item_id

    return ID_PATTERN.sub(replace, result)
