# -*- coding: utf-8 -*-
"""活动配置表读取：tables/game（线上同步的完整表）优先，tables/baseline 兜底。

活动截止日期与客户端版本同源：config_sync 把最新 cg1 配置包整目录落到
tables/game/，这里只负责从 Activity.json 取活动窗口。界面与执行子进程只读
本地表，刷新由 refresh() / refresh_async() 显式触发，导入本模块不会联网。
"""
import io
import json
import os
import sys
import threading
from datetime import datetime

_os = os
_sys = sys
_root = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
if _root not in _sys.path:
    _sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import config_sync  # noqa: E402  线上配置包全量同步
from runtime_paths import table_dirs  # noqa: E402
from activity_boss_config import CASE_KEYS as BOSS_CASE_KEYS, catalog as boss_catalog

ACTIVITY_FILE = "Activity.json"

# posName 最后一段（模块 case）-> activity_availability.WINDOWS 的键
CASE_KEYS = {
    **BOSS_CASE_KEYS,
    "cloudLadder": "RUN_CLOUD_LADDER",
    "gameHighJump": "RUN_CLIMB_HIGH",
    "hallowmas": "RUN_HALLOWMAS_WITCH",
    "cyclicTrial": "RUN_CYCLIC_TRIAL",
    "relicTreasure": "RUN_RELIC_TREASURE",
    "thank_day": "RUN_THANK_DAY_LOGIN",
    "relicTreasure": "RUN_RELIC_TREASURE",
    "midAutFight": "RUN_MID_AUTUMN",
    "redPacket__2": "RUN_JIN_QIU",
    "landingReward15": "RUN_LANDING15_REWARD",
    "game45": "RUN_DRAGON_TREASURE_TASKS",
}

_lock = threading.Lock()


def latest_file():
    """Activity.json 的本地路径：tables/game 优先，其次 tables/baseline。"""
    for folder in table_dirs("activity_config"):
        path = os.path.join(folder, ACTIVITY_FILE)
        if os.path.isfile(path):
            return path
    return None


_cache = {"key": None, "table": {}}


def load_table(path=None):
    paper = path or latest_file()
    if not paper:
        return {}
    try:
        stat = os.stat(paper)
    except OSError:
        return {}
    key = (paper, stat.st_mtime_ns, stat.st_size)
    if _cache["key"] == key:
        return _cache["table"]
    try:
        with io.open(paper, encoding="utf-8-sig") as stream:
            table = json.load(stream)
    except (OSError, ValueError):
        table = {}
    if not isinstance(table, dict):
        table = {}
    _cache["key"] = key
    _cache["table"] = table
    return table


def _iso(raw):
    try:
        return datetime.strptime(str(raw), "%Y/%m/%d-%H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return ""


def activity_windows(table=None):
    """Activity 表 -> {WINDOWS 键: (开始, 结束)}；同一 case 取结束最晚的一行。"""
    table = load_table() if table is None else table
    best = {}
    for row in table.values():
        if not isinstance(row, dict):
            continue
        parts = str(row.get("posName") or "").split(";")
        case = parts[-1].strip().removeprefix("activityAlone_")
        key = CASE_KEYS.get(case)
        if not key:
            continue
        start, end = _iso(row.get("shelfTime")), _iso(row.get("underTime"))
        if not start or not end:
            continue
        if key not in best or end > best[key][1]:
            best[key] = (start, end)
    for key, boss in boss_catalog(table).items():
        if boss["window"]:
            best[key] = boss["window"]
    # 副本偶遇活动怪（火鸡烤盘/魔法水晶球…每期换皮）：窗口不靠 posName case 映射
    # （case 每期都换），改用「活动行 itemId 含本期产物道具 id」关联，自动跟随配置。
    try:
        window = monster_window(table)
        if window:
            best["RUN_ACTIVITY_MONSTER"] = window
    except Exception:
        pass
    return best


def monster_window(table=None):
    """本期「副本偶遇活动怪」的开放窗口（火鸡烤盘/魔法水晶球…每期换皮）。

    活动行 posName case 每期都换（hallowmas / midAutFight / catch_chick…），
    手写映射下一期就失效；改用稳定关联：DungeonActivity 点亮行的 dropId 推出
    本期产物道具 id，Activity.json 里 itemId 含这个 id 的那一行就是本期活动行。
    今天在期内的行优先，没有则取结束最晚的一行（新一期未开始时仍能显示 pending）。
    返回 ISO (开始, 结束)；配置表读不到产物时返回 None。

    注意：本函数只依赖 game_config（轻量），不能引 activity_monster_config——
    那条链会经 activity_monster_run -> main_farm 拉起 daily_auto，而 daily_auto
    顶层 `from activity_availability import …`，在导入期形成循环。
    """
    import game_config
    rows = list(game_config.table("DungeonActivity").values())
    lit = [row for row in rows if isinstance(row, dict)
           and str(row.get("isDungeonActivity")) == "1"
           and float(row.get("dungeonActivityChance") or 0) > 0]
    if not lit:
        return None
    drops = game_config.table("Drop")
    items = set()
    for row in lit:
        for part in str(row.get("dropId") or "").replace(";", ",").split(","):
            node = drops.get(part.strip())
            if isinstance(node, dict):
                item_id = str(node.get("itemId") or "")
                if item_id.isdigit():
                    items.add(item_id)
    if not items:
        return None
    table = load_table() if table is None else table
    candidates = []
    for row in table.values():
        if not isinstance(row, dict):
            continue
        ids = {part.strip() for part in str(row.get("itemId") or "").replace(";", ",").split(",")
               if part.strip().isdigit()}
        if not ids & items:
            continue
        start, end = _iso(row.get("shelfTime")), _iso(row.get("underTime"))
        if start and end:
            candidates.append((start, end))
    if not candidates:
        return None
    now = datetime.now()
    for start, end in candidates:
        if datetime.fromisoformat(start) <= now <= datetime.fromisoformat(end):
            return start, end
    start, end = max(candidates, key=lambda pair: datetime.fromisoformat(pair[1]))
    return start, end


def current_activities(table=None, now=None):
    """当前在期/即将开始的活动清单（供前端通用活动卡展示）。

    数据源与 activity_windows 一致：CASE_KEYS 行匹配 + 双难度首领 catalog +
    活动怪 itemId 关联；已过期的不返回，state 为 open/pending。
    邪角色键排除：挑战镜像行窗口长达数月，真实开关由游戏版本轮换决定，
    窗口在期内不代表可挑战，放进来会误导。
    返回 [{key, name, start, end, state}]，按截止时间升序。
    """
    now = now or datetime.now()
    activity_table = load_table() if table is None else table
    windows = activity_windows(activity_table)
    try:
        from game_version import XIE_ROLE_SWITCHES
    except Exception:
        XIE_ROLE_SWITCHES = frozenset()
    names = {}
    try:
        from activity_boss_config import catalog as boss_catalog
        for key, boss in boss_catalog(activity_table).items():
            names[key] = boss.get("name") or ""
    except Exception:
        pass
    out = []
    for key, (start, end) in windows.items():
        if key in XIE_ROLE_SWITCHES:
            continue
        try:
            begin, finish = datetime.fromisoformat(start), datetime.fromisoformat(end)
        except ValueError:
            continue
        if now > finish:
            continue
        out.append({"key": key, "name": names.get(key) or key,
                    "start": start, "end": end,
                    "state": "pending" if now < begin else "open"})
    out.sort(key=lambda item: item["end"])
    return out


def refresh(force=False, days=None):
    """联网同步最新配置包（全量表），再返回 Activity.json 的落地位置。"""
    kwargs = {"force": bool(force)}
    if days:
        kwargs["days"] = days
    with _lock:
        result = dict(config_sync.sync(**kwargs))
    paper = latest_file()
    result.setdefault("config", result.get("version"))
    if paper:
        result["path"] = paper
        result.setdefault("rows", len(load_table(paper)))
    return result


def refresh_async(force=False):
    """后台同步（界面启动/点版本胶囊时调用），失败只记状态不抛异常。"""
    return config_sync.refresh_async(force)


def main():
    force = "--force" in sys.argv
    try:
        result = refresh(force)
    except Exception as exc:
        result = {"ok": False, "error": str(exc)[:120]}
    print(json.dumps(result, ensure_ascii=False,
                     indent=2 if "--json" in sys.argv else None))
    windows = activity_windows()
    for key in sorted(windows):
        print("%-18s %s -> %s" % (key, windows[key][0], windows[key][1]))


if __name__ == "__main__":
    main()
