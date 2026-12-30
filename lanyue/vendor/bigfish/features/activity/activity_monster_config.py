# -*- coding: utf-8 -*-
"""本期「副本偶遇活动怪」的配置与两个活动子类。

子类只提供这一期活动的钩子（关卡、上限、拾取判据），进关/拾取/计数/结算全部由
activity_monster_run.ActivityMonster 承担：

  HallowmasWitch  2026 万圣节小魔女（兼容别名，行为同 CurrentMonster）
  MagicRabbit     魔玉兔：官方表已被本期覆盖，只能按随包清单 rabbit_activity.json
  CurrentMonster  本期活动怪通用子类：标签/判据/上限/窗口全表驱动，每期零改动

三张官方配置表就够，不需要人工维护活动清单：
  Common.json        dungeonActivityMax（今日上限）、dungeonActivityMonsterIDs（本期号段）
  DungeonActivity.json 每关 isDungeonActivity（本期是否点亮）、dungeonActivityChance（出现率）、
                     probability（出现后掉率）、dropId（可多值）、rolelevel
  Drop.json          dropId -> itemId，即活动怪到底掉哪个道具

DungeonActivity 的 id 是活动表自己的编号（同一关还有 30xxx 的隐藏房行），
主线关卡号按 name 对 main_custom_stages.json 取，隐藏房行的出现率是 0，会被过滤掉。

另外随包一份 activity_monster_drops.json，固化历期活动的产出道具：官方表每期整表覆盖，
往期行一夜之间就查不到了，精英关「只捡强化石」靠它认出活动怪掉的东西（见 keep_in_elite）。
"""
import json
from pathlib import Path

import game_config
from activity_monster_run import ActivityMonster, count, monster_matcher
from item_labels import reward_name
from runtime_paths import static_table

STAGES_TABLE = Path(static_table("main_custom_stages.json"))
DROPS_CATALOG = Path(static_table("activity_monster_drops.json"))


def _common():
    table = game_config.table("Common")
    rows = list(table.values()) if isinstance(table, dict) else table
    for row in rows:
        if isinstance(row, dict) and "dungeonActivityMax" in row:
            return row
    return {}


def activity_max():
    """今日可夺回上限；表里读不到（缺字段/空串）返回 None，调用方按「未知」处理。"""
    value = _common().get("dungeonActivityMax")
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def daily_max():
    """可信的今日上限：上限和活动怪是同一批表配的，必须同期。

    两张表分开导入时会出现「Common 还是上一期上限 2、活动怪已经是本期号段」这种混档，
    拿它算剩余会显示成「已夺回 3/2」。所以号段与 DungeonActivity 点亮的 monsterID
    对不上、或一行都没点亮时，一律按读不到处理。
    """
    rows = _activity_rows()
    if not rows:
        return None
    cap = activity_max()
    if cap is None:
        return None
    ids = monster_ids()
    if ids and not ids & {str(row.get("monsterID")) for row in rows}:
        return None
    return cap


def monster_ids():
    """本期活动怪 monsterID 号段（每期换号，只用于日志核对，不作为拾取判据）。"""
    raw = str(_common().get("dungeonActivityMonsterIDs") or "")
    return {part for part in raw.split(";") if part.strip("-").isdigit()}


def _activity_rows():
    table = game_config.table("DungeonActivity")
    rows = list(table.values()) if isinstance(table, dict) else table
    return [row for row in rows if isinstance(row, dict)
            and str(row.get("isDungeonActivity")) == "1"
            and float(row.get("dungeonActivityChance") or 0) > 0]


def _main_stage_ids():
    names = json.loads(STAGES_TABLE.read_text(encoding="utf-8-sig"))
    return {str(row["name"]): int(row["mid"]) for row in names}


def drop_items():
    """活动怪掉落的道具 id -> 中文名。dropId 可以是多值（本期 5016,5017 都掉水晶球）。"""
    drops = game_config.table("Drop")
    items = {}
    for row in _activity_rows():
        for drop_id in str(row.get("dropId") or "").split(";"):
            for part in drop_id.split(","):
                node = drops.get(part.strip())
                if not isinstance(node, dict):
                    continue
                item_id = str(node.get("itemId") or "")
                if item_id.isdigit():
                    items[item_id] = reward_name(item_id) or item_id
    return items


_catalog = None


def catalog():
    """随包的历期活动掉落一览：itemId -> {name, drops}。"""
    global _catalog
    if _catalog is None:
        _catalog = json.loads(DROPS_CATALOG.read_text(encoding="utf-8-sig"))["items"]
    return _catalog


def elite_keep_items():
    """精英关里必须保留的道具：本期 Drop 推出的产物 + 随包一览里的历期活动道具。

    一览里的羽枝、幻之精华、速通水晶等虽然普通副本也会掉，但它们不在精英关的
    普通掉落表里，按 id 保留只对活动怪那一包生效，不会把「只捡强化石」变成全捡。
    """
    return set(drop_items()) | set(catalog())


_elite_keep = None


def keep_in_elite(drop):
    """精英关只捡强化石时，活动怪那一包仍要保留。

    判据是本期 Drop 推出的产物、随包一览里的历期活动道具，加上本期活动怪号段——
    官方表还没跟上本期时，掉落包里仍带着 monsterId，照样认得出是活动怪掉的东西。
    三样都认不出时返回 False，精英过滤按原样执行（和读不到配置就不刷是同一种处理）。
    """
    global _elite_keep
    if _elite_keep is None:
        _elite_keep = (frozenset(elite_keep_items()), frozenset(monster_ids()))
    items, monsters = _elite_keep
    return str(drop.get("subType")) in items or str(drop.get("monsterId")) in monsters


def stages(role_level=0):
    """会刷活动怪、且出现率>0 的主线关，按关卡号降序（越靠后出现率越高）。

    role_level>0 时按表里的 rolelevel 过滤掉角色等级不够的关。
    """
    ids = _main_stage_ids()
    best = {}
    for row in _activity_rows():
        mid = ids.get(str(row.get("name")))
        if mid is None:
            continue
        chance = float(row.get("dungeonActivityChance") or 0)
        current = best.get(mid)
        if current is None or chance > current["chance"]:
            best[mid] = {"mid": mid, "name": str(row.get("name")),
                         "chance": chance,
                         "probability": float(row.get("probability") or 0),
                         "rolelevel": int(float(row.get("rolelevel") or 0)),
                         "monsterId": str(row.get("monsterID"))}
    plan = [row for row in best.values()
            if not role_level or row["rolelevel"] <= role_level]
    return sorted(plan, key=lambda row: -row["mid"])


# 与 ActivityMonster 的钩子同名，子类方法体内用别名指向本模块的配置函数
_table_stages = stages
_table_daily_max = daily_max


def current_label():
    """本期活动怪在界面上的名字：本期产物道具名（火鸡烤盘/魔法水晶球…）。

    每期活动怪都会换皮，但「Drop 表推出的产物」是稳定锚点，拿道具名当标签
    就不用每期改代码。读不到产物时回落「活动怪」。
    """
    for name in drop_items().values():
        return str(name)
    return "活动怪"


def monster_window():
    """本期活动怪的开放窗口。

    实现收在 activity_config_source.monster_window（那里只依赖轻量
    game_config，可在 activity_availability 导入期安全调用；本模块顶层
    引 activity_monster_run -> main_farm -> daily_auto，导入期会成环）。
    这里只做转发，供运行期调用方使用。
    """
    from activity_config_source import monster_window as _window
    return _window()


class CurrentMonster(ActivityMonster):
    """本期活动怪：全表驱动的通用子类，每期活动不需要再写新类。

    标签取本期产物道具名（本期「火鸡烤盘」→ 界面显示「活动怪·火鸡烤盘」），
    拾取判据按产物道具 id 认，上限/可打关/出现率全读官方三张表；官方表没跟上
    本期活动（读不到产物或上限）时只报不刷。万圣节小魔女那期就是这套口径，
    只是当时把标签写死成了「小魔女」——现在标签也跟表走。
    """

    unit = "个"
    lucky_tail = True

    def __init__(self, info, level=0, max_runs=None):
        super().__init__(info, max_runs)
        self.level = level
        self._items = drop_items()

    @property
    def label(self):
        return current_label()

    def stages(self):
        return _table_stages(self.level)

    def daily_max(self):
        return _table_daily_max()

    def matches(self, drop):
        return drop.get("type") == "item" and str(drop.get("subType")) in self._items

    def skip_reason(self):
        if self._items:
            return None
        return ("活动怪掉落的道具在读到的 Drop/Prop 表里找不到（配置表没跟上本期活动），"
                "拾取判据为空，不自动补刷")


class HallowmasWitch(CurrentMonster):
    """2026 万圣节小魔女：官方表驱动，按 8→9→11 卡上限。

    已由 CurrentMonster 全表驱动覆盖，保留这个别名子类兼容旧调用
    （daily_auto 旧引用与外部脚本）。"""

    def __init__(self, info, level=0, max_runs=None):
        super().__init__(info, level=level, max_runs=max_runs)


class MagicRabbit(ActivityMonster):
    """魔玉兔：往期活动的官方表已经被本期覆盖，只能退回随包清单。

    判据按 monsterID 认活动怪自己那一包，上限用清单里的 dailyMax，不读 Common，
    否则两期活动共用一个 `dungeonActivityCnt` 时会拿本期上限去刷往期已关的活动。
    """

    label = "魔玉兔"
    unit = "次"

    def __init__(self, info, filename="rabbit_activity.json"):
        manifest = json.loads(Path(static_table(filename)).read_text(encoding="utf-8-sig"))
        self._limit = int(manifest["dailyMax"])
        self._stages = [{"mid": int(row["mid"]), "name": str(row["name"]),
                         "probability": float(row["probability"]),
                         "monsterId": row["monsterId"]} for row in manifest["stages"]]
        self._matches = monster_matcher(row["monsterId"] for row in manifest["stages"])
        # 旧清单只有掉率、没有出现率，所以按「还差几次就打几场」收口，
        # 未刷出时不当场退出，而是把这几场打完。
        super().__init__(info, max_runs=max(0, self._limit - count(info)))

    def stages(self):
        return self._stages

    def daily_max(self):
        return self._limit

    def matches(self, drop):
        return self._matches(drop)
