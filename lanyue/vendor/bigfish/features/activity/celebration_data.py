# -*- coding: utf-8 -*-
"""庆典档位（holidayWelfare）数据：只读存档回包与配置表，不发游戏请求。

口径抄自 4.77 客户端：
- HWManager.updateLevel  —— 积分每满 oneHolidayMoney 升一档，封顶 levelMax。
- GetRewardCommand.setData(type==1) —— 档位请求 id = levelType*1000+档位，
  只对 open 里已解锁的轨领取，rewardHistory 里有该 id 就算已领。
"""
from game_config import table
from item_labels import reward_name

TRACKS = (1, 2)
TRACK_NAMES = {1: "免费轨", 2: "高级轨"}


def helper():
    """庆典全局参数（每档积分、档位上限、高级轨解锁点券）。"""
    rows = table("HolidayWelfareHelper")
    for node in rows.values():
        if isinstance(node, dict) and node.get("oneHolidayMoney"):
            return node
    return {}


def _keys(node):
    """服务器回包里的对象键都是字符串，客户端用 hasOwnProperty 判断，这里统一成集合。"""
    if isinstance(node, dict):
        return {str(key) for key in node}
    if isinstance(node, (list, tuple)):
        return {str(item) for item in node}
    return set()


def state(info):
    """把 info.holidayWelfare 翻译成积分/档位/可领/已领；缺字段一律当读不到，不当 0。"""
    node = (info or {}).get("holidayWelfare")
    if not isinstance(node, dict):
        return None
    help_vo = helper()
    per_level = int(help_vo.get("oneHolidayMoney") or 100)
    level_max = int(help_vo.get("levelMax") or 70)
    tiers = table("HolidayWelfare")
    money = int(node.get("holidayMoney") or 0)
    level = min(money // per_level + 1, level_max)
    open_tracks = _keys(node.get("open")) or {str(TRACKS[0])}
    claimed = _keys(node.get("rewardHistory"))
    rows = []
    for tier in range(1, level + 1):
        for track in TRACKS:
            reward = tiers.get(str(track * 1000 + tier))
            if not isinstance(reward, dict):
                continue
            if str(reward.get("subType")) == "-1":
                continue
            if str(track) not in open_tracks:
                continue
            rows.append({
                "id": int(reward.get("id") or track * 1000 + tier),
                "track": track,
                "tier": tier,
                "need": int(reward.get("holidayMoney") or (tier - 1) * per_level),
                "text": "%s×%s" % (reward_name(reward.get("subType")),
                                   reward.get("count")),
                "claimed": str(track * 1000 + tier) in claimed,
            })
    return {
        "money": money,
        "level": level,
        "level_max": level_max,
        "per_level": per_level,
        "open_tracks": sorted(open_tracks),
        "rows": rows,
        "ready": [row for row in rows if not row["claimed"]],
        "claimed_count": sum(1 for row in rows if row["claimed"]),
        "locked_tracks": [TRACK_NAMES[track] for track in TRACKS
                          if str(track) not in open_tracks],
    }


def summary(info):
    """一行可读概况，供日志开头使用；存档里没有庆典数据时如实说明。"""
    current = state(info)
    if current is None:
        return "存档没有庆典数据（当期未开放或回包缺 holidayWelfare）"
    text = "庆典积分%s，当前%d/%d档（每档%d分）；已达档位可领%d项、已领%d项" % (
        current["money"], current["level"], current["level_max"],
        current["per_level"], len(current["ready"]), current["claimed_count"])
    if current["locked_tracks"]:
        text += "；未解锁：%s（不代买）" % "、".join(current["locked_tracks"])
    return text
