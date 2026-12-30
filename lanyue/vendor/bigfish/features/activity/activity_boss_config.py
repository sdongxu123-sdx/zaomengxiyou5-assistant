"""ActivityAlone 双难度首领：官方活动、关卡与共享次数配置。"""
from datetime import datetime

import game_config


BOSSES = {
    "RUN_ACT_XINGTIAN": ("xingTian", "刑天", 10),
    "RUN_ACT_MONKIAN": ("bullKing", "牛魔王", 9),
    "RUN_ACT_DRAGON": ("moLong", "魔龙", 7),
    "RUN_ACT_GM": ("fightGm", "挑战GM", 12),
    "RUN_ACT_GM2": ("fightGm2", "GM切磋", 20),
    "RUN_ACT_CHRISTMAS": ("christmas", "圣诞魔人", 23),
    "RUN_ACT_ZHONGYUAN": ("zhongYuanJie", "黑白无常", 24),
    "RUN_ACT_XWUKONG": ("xieWukong", "邪·悟空", 14),
    "RUN_ACT_XYAOYAO": ("xieYaoyao", "邪·瑶瑶", 26),
    "RUN_ACT_XTANG": ("xieTangSeng", "邪·唐僧", 15),
    "RUN_ACT_XLONG": ("xieLongnv", "邪·龙女", 16),
    "RUN_ACT_XYANGJIAN": ("xieYangjian", "邪·二郎神", 17),
    "RUN_ACT_XBAJIE": ("xieBajie", "邪·八戒", 18),
    "RUN_ACT_XSHASENG": ("xieShaseng", "邪·沙僧", 19),
    "RUN_ACT_XBAILONG": ("xieBaiLong", "邪·白龙", 22),
}
CASE_KEYS = {case: key for key, (case, _, _) in BOSSES.items()}


def _ids(value):
    return [int(part) for part in str(value or "").split(";") if part]


def catalog(activity_table=None):
    if activity_table is None:
        from activity_config_source import load_table
        activity_table = load_table()
    dungeons = game_config.table("Dungeon")
    helpers = game_config.table("DungeonHelper")
    result = {}
    for key, (case, name, helper_type) in BOSSES.items():
        boss = {"key": key, "name": name, "case": case, "window": None, "error": ""}
        result[key] = boss
        group = sorted((row for row in helpers.values()
                        if row.get("type") == helper_type), key=lambda row: int(row["id"]))
        # 圣诞活动的 posName 为 -1，活动行需从关卡的 activityId 关联，不能只匹配入口名。
        activity_ids = {str(dungeons.get(str(row["id"]), {}).get("activityId"))
                        for row in group}
        candidates = []
        for row in activity_table.values():
            if not isinstance(row, dict):
                continue
            row_case = str(row.get("posName") or "").split(";")[-1].removeprefix("activityAlone_")
            if row_case != case and str(row.get("id")) not in activity_ids:
                continue
            try:
                start, end = (datetime.strptime(str(row.get(field)), "%Y/%m/%d-%H:%M:%S")
                              for field in ("shelfTime", "underTime"))
            except ValueError:
                continue
            candidates.append((end, start, row))
        if not candidates:
            boss["error"] = "活动配置缺失，请刷新游戏配置"
            continue
        end, start, activity = max(candidates, key=lambda item: (item[0], item[1]))
        boss["window"] = (start.isoformat(), end.isoformat())
        try:
            mids = _ids(activity.get("dungeonId"))
            if len(mids) != 2 or not group:
                raise ValueError
            first = group[0]
            shared = _ids(first.get("shareDailyDungeonId"))
            cap = int(first["challengeNumMax"] if int(first["resetType"]) == 1
                      else dungeons[str(first["id"])]["dailyCountMax"])
            if cap < 0 or not shared or not set(mids).issubset(shared):
                raise ValueError
            if any(str(mid) not in dungeons for mid in shared):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            boss["error"] = "关卡或共享免费次数配置不完整，请刷新游戏配置"
            continue
        boss.update(normal=mids[0], hard=mids[1], shared=shared, max=cap)
    return result
