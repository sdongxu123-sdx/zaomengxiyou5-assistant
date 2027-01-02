"""Standalone execution labels use the workbench's actual NAV_TREE hierarchy.

Legacy records are normalized for display only; source history is not rewritten.
"""
from .engine import redact_text

DAILY, MUST, GROWTH, OTHER_GROWTH = "日常刷取", "每日必做", "角色养成", "其他养成"
INVENTORY, PVP, RESOURCES, NEWBIE = "背包整理", "挂机对战", "资源玩法", "新手福利"
ACCOUNT, MAIL = "账号与存档", "邮件"


def path(parent, child):
    return parent + " · " + child


GROWTH_PATHS = {
    "petOverview": path(OTHER_GROWTH, "宠物一览"),
    "gearAdvance": path(GROWTH, "一键打造"),
    "heartOverview": path(GROWTH, "心法"),
    "magicWeapon": path(GROWTH, "法宝"),
    "stove": path(GROWTH, "炼丹炉"),
    "monthlyCard": path(MUST, "月卡 / 善法堂"),
    "activityWelfare": path(DAILY, "活动副本") + " · 活动福利",
    "featherBag": path(INVENTORY, "羽毛背包"),
    "runeBag": path(INVENTORY, "灵符背包"),
}
ORIGINAL_PATHS = {
    "fashion": path(NEWBIE, "永久时装") + " · 玉珠商店",
    "collect": path(OTHER_GROWTH, "灵宠采集"),
    "dispatch": path(OTHER_GROWTH, "幻兽派遣"),
    "caveShop": path(RESOURCES, "藏宝仙魄商店"),
    "market": path(MUST, "黑市"),
    "bag": path(INVENTORY, "背包 / 仓库"),
    "union": path("联盟", "联盟仓库"),
    "crystal": path(RESOURCES, "时光之舟") + " · 补充能量",
    "boss": path(PVP, "世界BOSS"),
    "brawl": path(PVP, "灵宠乱斗") + " · 商店",
    "wish": path(MUST, "许愿池"),
    "feed": path(OTHER_GROWTH, "幻兽喂养"),
}
PVP_PATHS = {"world": path(PVP, "世界BOSS"), "union": path(PVP, "联盟BOSS"),
             "duel": path(PVP, "斗神大会"), "brawl": path(PVP, "灵宠乱斗")}
PET_PATHS = {"capture": path(OTHER_GROWTH, "宠物捕捉")}
FARM_PATH = path(DAILY, "一键刷图")
BOAT_PATH = path(RESOURCES, "时光之舟")
BAG_PATH = path(INVENTORY, "背包 / 仓库")
MARKET_PATH = path(MUST, "黑市")
MANHUANG_PATH = path(DAILY, "周常副本 / 领奖") + " · 上古蛮荒组队"
STATION_PATHS = {
    "mail_list": MAIL,
    "wash_free": path(MUST, "免费洗练"),
    "stove_recipes": path(GROWTH, "炼丹炉"),
    "material_exchange": path(GROWTH, "一键打造") + " · 材料置换",
}
QUERY_PATHS = {
    "wish_pool": ORIGINAL_PATHS["wish"],
    "time_crystal": BOAT_PATH,
    "time_energy_exchange": BOAT_PATH,
    "elite_stone_status": FARM_PATH,
    "black_market_status": MARKET_PATH,
    "cave_progress": path(DAILY, "日常任务") + " · 藏宝洞",
    "bag_warehouse": BAG_PATH,
    "fairy_dispatch": ORIGINAL_PATHS["dispatch"],
    "fairy_feed": ORIGINAL_PATHS["feed"],
    "pet_collect_status": ORIGINAL_PATHS["collect"],
    "rebirth_trial": path(GROWTH, "轮回试炼"),
    "relic_explore": path(DAILY, "活动副本"),
    "fashion_online": path(NEWBIE, "永久时装"),
    "union_warehouse": ORIGINAL_PATHS["union"],
    "main_stage_status": FARM_PATH,
    "role_records": ACCOUNT,
    "pet_roster_status": GROWTH_PATHS["petOverview"],
    "activity_calendar": path(DAILY, "活动副本"),
    "pvp_status": PVP_PATHS["duel"],
    "liveness_status": path(DAILY, "日常任务 2"),
    "boss_status": PVP_PATHS["world"],
    "river_status": path(RESOURCES, "通天河"),
    "cup_status": path(PVP, "擂台竞猜"),
    **STATION_PATHS,
}
ACTION_PATHS = {
    "old_login_reward": path(DAILY, "活动副本") + " · 五日登录奖励",
    "rebirth_reward": QUERY_PATHS["rebirth_trial"],
    "rebirth_vote": QUERY_PATHS["rebirth_trial"],
    "wish_prev_reward": ORIGINAL_PATHS["wish"],
    "river_status": QUERY_PATHS["river_status"],
    "cup_status": QUERY_PATHS["cup_status"],
    **STATION_PATHS,
}


def growth_log_label(feature):
    return GROWTH_PATHS[feature]


def query_log_label(query_id, label=""):
    return QUERY_PATHS.get(query_id, label or "只读查询")


def action_log_label(action_id, label=""):
    return ACTION_PATHS.get(action_id, label or "单次操作")


def station_log_label(kind):
    return STATION_PATHS[kind]


def inventory_log_label(action):
    return BOAT_PATH + " · 补充能量" if action == "use_time_crystal" else BAG_PATH


OLD_GROWTH = {"灵宠一览":"petOverview", "宠物一览":"petOverview", "一键打造":"gearAdvance",
              "心法总览":"heartOverview", "心法":"heartOverview", "法宝":"magicWeapon",
              "月卡 / 善法堂":"monthlyCard", "活动福利":"activityWelfare",
              "羽毛背包":"featherBag", "灵符背包":"runeBag", "炼丹炉":"stove"}
OLD_ORIGINAL = {"玉珠商店":"fashion", "灵宠采集":"collect", "幻兽派遣":"dispatch",
                "藏宝仙魄商店":"caveShop", "黑市":"market", "背包和仓库":"bag",
                "联盟仓库":"union", "时光之舟 · 补充能量":"crystal", "世界BOSS":"boss",
                "灵宠乱斗商店":"brawl", "许愿池":"wish", "幻兽喂养":"feed"}
OLD_LABELS = {**{k: ORIGINAL_PATHS[v] for k,v in OLD_ORIGINAL.items()},
              **{"成长助手 · "+k:GROWTH_PATHS[v] for k,v in OLD_GROWTH.items()},
              "快捷抓宠":PET_PATHS["capture"], "斗神大会":PVP_PATHS["duel"],
              "灵宠乱斗":PVP_PATHS["brawl"], "联盟BOSS":PVP_PATHS["union"],
              "世界BOSS":PVP_PATHS["world"], "[真实·刷图]":FARM_PATH}
OLD_TAGS = {"[时光之舟]": BOAT_PATH, "[逐项兑换]":BOAT_PATH+" · 逐项兑换",
            "[背包]":BAG_PATH, "[蛮荒组队]":MANHUANG_PATH, "[受控黑市]":MARKET_PATH,
            "[账号]":ACCOUNT, "[一键通关]":FARM_PATH+" · 一键通关"}


def normalize_legacy_message(text, receipt=None, queries=None):
    """Normalize only known obsolete prefixes; never replace names inside details."""
    for old in sorted(OLD_LABELS, key=len, reverse=True):
        if text.startswith(old + " · "):
            return OLD_LABELS[old] + text[len(old):]
    if text.startswith("[真实·刷图] "):
        return FARM_PATH + " · " + text[len("[真实·刷图] "):]
    for tag, label in OLD_TAGS.items():
        if text.startswith(tag+" "):
            return label+" · "+text[len(tag)+1:]
    if receipt:
        if text.startswith("[受控] "):
            return receipt+" · "+text[len("[受控] "):]
        if text.startswith("[库存材料] "):
            return receipt+" · "+text[len("[库存材料] "):]
    if queries and text.startswith("[实查] "):
        body = text[len("[实查] "):]
        for prefix in ("开始本地日程读取：","开始只读查询：","已停止：","未完成：","已完成："):
            if body.startswith(prefix):
                tail=body[len(prefix):]
                for original,label in queries.items():
                    if tail==original or tail.startswith(original+"。") or tail.startswith(original+"｜"):
                        return label + " · " + body
    return text


def display_log_rows(rows, state=None, queries=None):
    """Copies displayed rows; receipt context resolves ambiguous legacy prefixes."""
    receipts, station_receipts = {}, {}
    def bind(target, rec, label):
        key=(rec.get("scope"),rec.get("id"))
        if not all(isinstance(v,str) and v for v in key):
            return  # No reliable save ownership.
        if key in target and target[key]!=label:
            target[key]=None
        else:
            target[key]=label
    for rec in (state or {}).get("actions",[]):
        if rec.get("action_id") in ACTION_PATHS:
            bind(receipts,rec,ACTION_PATHS[rec["action_id"]])
        if rec.get("action_id") in STATION_PATHS and isinstance(rec.get("label"),str):
            bind(station_receipts,rec,(STATION_PATHS[rec["action_id"]],rec["label"]))
    for rec in (state or {}).get("inventory_executions",[]):
        action=rec.get("action") or rec.get("kind")
        if action in ("use_time_crystal","use_pack","sell_material","use_potion"):
            bind(receipts,rec,inventory_log_label(action))
    result=[]
    for entry in rows:
        old=entry["message"]
        key=(entry.get("scope"),entry.get("run_id"))
        message=normalize_legacy_message(old, receipts.get(key), queries)
        station=station_receipts.get(key)
        if old==message and station and old.startswith(station[1]+" · "):
            message=station[0]+" · "+old
        kind=entry.get("task_kind")
        if not kind and old!=message and old.startswith(("[受控] ","[时光之舟] ","[逐项兑换] ","[库存材料] ","[蛮荒组队] ","[受控黑市] ")):
            body=old.split("] ",1)[1]
            if body.startswith(("结果未知：","结果未确认：","结果未完全确认：","操作被拒绝","未提交：")):
                kind="failed"
            elif body.startswith("本次无需领取："):
                kind="skipped"
            elif body.startswith("已取消，") and ("未提交" in body or "未到提交边界" in body):
                kind="pending"
        result.append({**entry,"message":message,"task_kind":kind})
    return result


def log_operation(storage, record, label, text, *, level="info", task_kind=None):
    message = redact_text(text, 3900)
    if not message:
        return
    try:
        label = OLD_LABELS.get(label,label)
        line = str(label) + " · " + message
        try:
            storage.append_log(level, line, record.get("id"),
                               scope=record.get("scope"), task_kind=task_kind)
        except TypeError as exc:
            # Lightweight storage doubles used by embedders/tests implement the
            # original two-argument append_log. Logging is observational and
            # must never turn a completed in-game action into a failed batch.
            if "unexpected keyword argument" not in str(exc):
                raise
            storage.append_log(level, line)
    except (OSError, TypeError):
        return
