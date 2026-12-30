# -*- coding: utf-8 -*-
"""幻兽灵魂喂养 数据整理模块（独立，不改动工具箱已有文件）。

玩法（客户端 modules/fairy 反编译源码确认）：
  幻兽"喂养"= 用灵魂换经验升级，路由 scene.fairyHandler.upgrade，
  请求体 {"entityId":某只幻兽, "feedId":该幻兽当前level, "index":角色槽位}。
    feedId > 0  -> 灵魂喂养（配表 FairyFeed[level]）
    feedId = 99999 -> 妖元喂养（配表 FairyFeed[99999]，消耗妖元不消耗灵魂）

规则（均为客户端逻辑复刻）：
  1. 每日灵魂喂养次数：FairyFeed[level].getFeedDayNum() + VIP.freeFairyFeedNum
     —— getFeedDayNum() 在活动期间取 feedDayNum_Activity，否则 feedDayNum（默认 10）；
     活动窗口按 entry 下发的 serverTime 判断（客户端同款时间，不用本机时钟）。
  2. 次数计数器是 everyDaySetting["feedDayNum_" + index]，按【角色存档】计，
     不是按幻兽计 —— 两只幻兽共用同一份每日次数。
  3. 单次消耗灵魂 = FairyFeed[level].consume_count（随等级变化）。
  4. 单次加经验 = FairyFeed[level].fairyExpAdd，critRate=0.1 时有暴击（多倍）。
  5. 幻兽等级不能超过角色等级（客户端 isUpgarde）。
  6. 喂满一只要客户端循环发请求，每次成功后按新等级重新取消耗。
"""
import glob
import json
import os
import time
from datetime import datetime, timedelta, timezone
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from runtime_paths import find_table, table_dir, table_dirs

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_CONFIG_DIR = table_dir("feature_config")
ACTIVITY_DIR = table_dir("activity_config")

# 与客户端/项目其它模块一致：固定东八区
ZONE = timezone(timedelta(hours=8))

# 妖元喂养的伪 level（配表 id）
ITEM_FEED_ID = 99999

FALLBACK_FEED_DAY_NUM = 10


def _load(config_dir, name):
    with open(find_table("feature_config", name, prefer=config_dir), encoding="utf-8") as f:
        return json.load(f)


def load_feed_tiers(config_dir=DEFAULT_CONFIG_DIR):
    """FairyFeed.json -> {level: {...}}（含 99999 妖元档）。"""
    try:
        table = _load(config_dir, "FairyFeed.json")
    except Exception:
        return {}
    out = {}
    for key, v in (table or {}).items():
        if not isinstance(v, dict):
            continue
        try:
            level = int(v.get("id", key))
        except (TypeError, ValueError):
            continue
        out[level] = {
            "level": level,
            "consumeType": v.get("consume_type"),
            "consumeSubType": v.get("consume_subType"),
            "consumeCount": v.get("consume_count"),
            "feedDayNum": v.get("feedDayNum", FALLBACK_FEED_DAY_NUM),
            "feedDayNumActivity": v.get("feedDayNum_Activity"),
            "fairyExpAdd": v.get("fairyExpAdd"),
            "fairyExpAddRate": v.get("fairyExpAddRate"),
            "critRate": v.get("critRate"),
            "activityId": v.get("activityId"),
        }
    return out


def load_fairy_exp(config_dir=DEFAULT_CONFIG_DIR):
    """FairyExp.json -> {level: 升到下一级需要的经验}。"""
    try:
        table = _load(config_dir, "FairyExp.json")
    except Exception:
        return {}
    out = {}
    for key, v in (table or {}).items():
        if not isinstance(v, dict):
            continue
        try:
            level = int(v.get("id", key))
        except (TypeError, ValueError):
            continue
        out[level] = v.get("fairyExp")
    return out


def load_vip_bonus(config_dir=DEFAULT_CONFIG_DIR):
    """VIP.json -> {vipLevel: freeFairyFeedNum}。"""
    try:
        table = _load(config_dir, "VIP.json")
    except Exception:
        return {}
    out = {}
    for key, v in (table or {}).items():
        if not isinstance(v, dict):
            continue
        try:
            level = int(v.get("id", key))
        except (TypeError, ValueError):
            continue
        if v.get("freeFairyFeedNum") is not None:
            try:
                out[level] = int(v["freeFairyFeedNum"])
            except (TypeError, ValueError):
                pass
    return out


class FeedConfig(object):
    """喂养相关的配表集合。"""

    def __init__(self, config_dir=DEFAULT_CONFIG_DIR):
        self.config_dir = config_dir
        self.tiers = load_feed_tiers(config_dir)
        self.fairy_exp = load_fairy_exp(config_dir)
        self.vip_bonus = load_vip_bonus(config_dir)

    def tier(self, level):
        """取某等级的灵魂喂养档；没有就退回最近的一档（配表只到 200 级）。"""
        if level in self.tiers:
            return self.tiers[level]
        keys = sorted(k for k in self.tiers if k != ITEM_FEED_ID)
        if not keys:
            return None
        if level > keys[-1]:
            return self.tiers[keys[-1]]
        for k in keys:
            if k >= level:
                return self.tiers[k]
        return self.tiers[keys[-1]]

    def item_tier(self):
        return self.tiers.get(ITEM_FEED_ID)

    def exp_need(self, level):
        """升到下一级需要的经验（没配表就返回 None）。"""
        if level in self.fairy_exp:
            return self.fairy_exp[level]
        keys = sorted(self.fairy_exp)
        if not keys:
            return None
        if level > keys[-1]:
            return self.fairy_exp[keys[-1]]
        for k in keys:
            if k >= level:
                return self.fairy_exp[k]
        return self.fairy_exp[keys[-1]]

    def vip_free_feed(self, vip_level):
        try:
            return int(self.vip_bonus.get(int(vip_level), 0))
        except (TypeError, ValueError):
            return 0


# ---------- 幻兽 / 玩家状态 ----------

def fairy_nodes(info):
    """存档里所有幻兽节点 = 背包 bag.fairy + 角色身上 p1/p2 的 equipments.fairy。

    对应客户端 FairyManager.getAllActiveFairy()：幻兽一旦装备，节点就从
    bag.fairy 挪到 info.p1.equipments.fairy，只读背包一只也拿不到。
    返回 [(node, 归属角色 index)]——装备中的那只按 p1=0 / p2=1 标注，背包里的
    用节点自带的 index；同一 entityId 重复出现时以身上那份为准。
    """
    info = info or {}
    out = []
    seen = set()

    def add(node, owner):
        if not isinstance(node, dict):
            return
        entity_id = node.get("entityId")
        if not entity_id or entity_id in seen:
            return
        seen.add(entity_id)
        out.append((node, owner))

    for key, owner in (("p1", 0), ("p2", 1)):
        add(((info.get(key) or {}).get("equipments") or {}).get("fairy"), owner)
    bag = (info.get("bag") or {}).get("fairy") or {}
    for node in (bag.values() if isinstance(bag, dict) else
                 (bag if isinstance(bag, list) else [])):
        add(node, None)
    return out


def fairy_index(node, owner):
    """幻兽归属的角色槽位（0=p1，1=p2），即 upgrade 请求体里的 index。

    客户端 FairyMediator 发的是 ClickRoleHead.index，而 FairyManager 按
    itemVo.index == 当前角色 过滤背包幻兽——节点自带的 index 就是归属角色；
    装备中的那只按 p1/p2 兜底。
    """
    try:
        return int(node.get("index"))
    except (TypeError, ValueError):
        return owner


def char_level_for(info, index):
    """该幻兽所属角色的等级（喂养等级上限）；取不到返回 None（视为不限制）。"""
    info = info or {}
    role = info.get("p2") if index == 1 else info.get("p1")
    try:
        return int((role or {}).get("level"))
    except (TypeError, ValueError):
        return None


def list_fairies(info):
    """幻兽列表（含已装备那只）-> [{entityId,id,name,level,exp,step,expNeed,equipped,index}]，按等级降序。"""
    cfg = FeedConfig()
    rows = []
    for node, owner in fairy_nodes(info):
        entity_id = node["entityId"]
        try:
            level = int(node.get("level") or 1)
        except (TypeError, ValueError):
            level = 1
        rows.append({
            "entityId": entity_id,
            "id": node.get("id"),
            "name": node.get("name") or node.get("nickName") or "",
            "level": level,
            "exp": node.get("exp"),
            "step": node.get("step"),
            "expNeed": cfg.exp_need(level),
            "equipped": owner is not None,
            "index": fairy_index(node, owner),
        })
    rows.sort(key=lambda r: (-r["level"], str(r["entityId"])))
    return rows


def pick_fairy(info, entity_id=None, name=None, ordinal=None):
    """按 entityId / 名字 / 序号选一只幻兽。序号 1 起（按等级降序）。"""
    fairies = list_fairies(info)
    if not fairies:
        return None, "没有幻兽（背包和角色身上都没找到）"
    if entity_id:
        for f in fairies:
            if f["entityId"] == entity_id:
                return f, ""
        return None, "找不到 entityId=%s 的幻兽" % entity_id
    if name:
        hits = [f for f in fairies if name in (f["name"] or "")]
        if not hits:
            return None, "找不到名字含 %r 的幻兽" % name
        if len(hits) > 1:
            return None, ("名字含 %r 的幻兽有 %d 只，请用 --entity 指定：%s"
                          % (name, len(hits),
                             "、".join(f["entityId"] for f in hits)))
        return hits[0], ""
    if ordinal:
        try:
            idx = int(ordinal)
        except (TypeError, ValueError):
            return None, "序号必须是数字"
        if 1 <= idx <= len(fairies):
            return fairies[idx - 1], ""
        return None, "序号 %d 超出范围（1-%d）" % (idx, len(fairies))
    return fairies[0], ""


def role_index(info):
    """当前角色槽位（用于 feedDayNum_N 与请求体 index）。"""
    try:
        return int((info or {}).get("index"))
    except (TypeError, ValueError):
        return 0


def feed_used(info, index=None):
    """今日已用灵魂喂养次数（everyDaySetting.feedDayNum_{index}）。"""
    if index is None:
        index = role_index(info)
    eds = (info or {}).get("everyDaySetting") or {}
    try:
        return int(eds.get("feedDayNum_%d" % index) or 0)
    except (TypeError, ValueError):
        return 0


# ---------- 模拟客户端时间 / 活动窗口 ----------

def client_now_ms(info=None):
    """模拟客户端时间（毫秒）。

    客户端所有时间判断都用 GameData.serverTime（entry 下发的 serverTime），
    不是本机时钟；这里照做，只有拿不到 serverTime 时才退回本机时间。
    """
    try:
        value = int((info or {}).get("serverTime"))
    except (AttributeError, TypeError, ValueError):
        value = 0
    if value > 0:
        return value
    return int(time.time() * 1000)


def client_clock(info=None):
    """连续发送用的模拟客户端时钟：serverTime 为锚点，随本机单调时钟前进。"""
    base = client_now_ms(info)
    started = time.monotonic()
    return lambda: int(base + (time.monotonic() - started) * 1000)


def format_client_time(ms):
    """毫秒时间戳 -> 北京时间文案；无效值返回 None。"""
    try:
        return datetime.fromtimestamp(int(ms) / 1000, ZONE).strftime(
            "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return None


_activity_cache = {"key": None, "table": {}}


def _newest_activity_file():
    try:
        files = []
        for directory in table_dirs("activity_config"):
            files.extend(glob.glob(os.path.join(directory, "*", "Activity.json")))
    except OSError:
        return None
    if not files:
        return None
    try:
        return max(files, key=os.path.getmtime)
    except OSError:
        return None


def load_activity_table(path=None):
    """最新 activity_config/*/Activity.json -> {活动id: 配置}；异常返回 {}。

    缓存按文件 mtime/size 失效：活动配置更新后无需重启进程。
    """
    path = path or _newest_activity_file()
    if not path:
        return {}
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    if _activity_cache["key"] == key:
        return _activity_cache["table"]
    try:
        with open(path, encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, ValueError):
        table = {}
    if not isinstance(table, dict):
        table = {}
    _activity_cache["key"] = key
    _activity_cache["table"] = table
    return table


def parse_activity_time(value):
    """客户端同款活动时间解析：'2026/5/18-23:59:59' -> 北京时间 datetime。"""
    if not isinstance(value, str):
        return None
    text = value.strip()
    sep = "-" if "-" in text else (" " if " " in text else "")
    if not sep:
        return None
    date_part, _, time_part = text.partition(sep)
    try:
        parsed = datetime.strptime(date_part + " " + time_part, "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return None
    return parsed.replace(tzinfo=ZONE)


def activity_window(activity_id, table=None):
    """活动 id -> (开始毫秒, 结束毫秒, 名称)；配置缺失/格式错误返回 None。"""
    try:
        aid = int(activity_id)
    except (TypeError, ValueError):
        return None
    if aid <= 0:
        return None
    data = load_activity_table() if table is None else table
    if not isinstance(data, dict):
        return None
    record = data.get(str(aid))
    if not isinstance(record, dict):
        record = data.get(aid)
    if not isinstance(record, dict):
        return None
    start = parse_activity_time(record.get("showShelfTime") or record.get("shelfTime"))
    end = parse_activity_time(record.get("showUnderTime") or record.get("underTime"))
    if start is None or end is None or end < start:
        return None
    return (int(start.timestamp() * 1000), int(end.timestamp() * 1000),
            record.get("name") or "")


def activity_active(activity_id, now_ms=None, table=None):
    """活动是否在期内（含两端，和客户端 isTimeWithin 一致）。"""
    window = activity_window(activity_id, table)
    if window is None:
        return False
    now = client_now_ms() if now_ms is None else int(now_ms)
    return window[0] <= now <= window[1]


def quota_source_text(quota):
    """配额来源文案：活动 1965 · 基础 20 + VIP2 10 = 30。"""
    q = quota or {}
    try:
        activity_id = int(q.get("activityId"))
    except (TypeError, ValueError):
        activity_id = 0
    if q.get("baseSource") == "activity":
        prefix = "活动 %s" % activity_id
    elif q.get("activity") and activity_id > 0:
        prefix = "活动 %s 未配置次数" % activity_id
    elif activity_id > 0:
        prefix = "活动 %s 未开启" % activity_id
    elif q.get("baseSource") == "fallback":
        prefix = "配表缺失"
    else:
        prefix = "非活动"
    return "%s · 基础 %s + VIP%s %s = %s" % (
        prefix, q.get("base"), q.get("vipLevel", 0), q.get("vipBonus", 0),
        q.get("total"))


def feed_quota(info, cfg=None, index=None, now_ms=None, activity_table=None):
    """今日灵魂喂养配额。

    基础值对应客户端 FairyFeedVo.getFeedDayNum()：活动期内取
    feedDayNum_Activity，否则 feedDayNum；活动窗口用模拟客户端时间判断。
    返回 {used,total,left,base,vipBonus,vipLevel,index,
          activity,activityId,baseSource,clientTime,sourceText}
    """
    cfg = cfg or FeedConfig()
    index = role_index(info) if index is None else int(index)
    fairies = list_fairies(info)
    level = fairies[0]["level"] if fairies else 1
    tier = cfg.tier(level) or {}
    try:
        activity_id = int(tier.get("activityId"))
    except (TypeError, ValueError):
        activity_id = 0
    try:
        now_ms = client_now_ms(info) if now_ms is None else int(now_ms)
    except (TypeError, ValueError):
        now_ms = client_now_ms(info)
    active = activity_id > 0 and activity_active(
        activity_id, now_ms, activity_table)
    base = 0
    base_source = "fallback"
    if active:
        try:
            value = int(tier.get("feedDayNumActivity"))
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            base = value
            base_source = "activity"
    if base <= 0:
        try:
            value = int(tier.get("feedDayNum"))
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            base = value
            base_source = "daily"
        else:
            base = FALLBACK_FEED_DAY_NUM
            base_source = "fallback"
    try:
        vip_level = int(((info or {}).get("vip") or {}).get("level") or 0)
    except (TypeError, ValueError):
        vip_level = 0
    bonus = cfg.vip_free_feed(vip_level)
    total = base + bonus
    used = feed_used(info, index)
    result = {
        "index": index,
        "used": used,
        "total": total,
        "left": max(0, total - used),
        "base": base,
        "vipBonus": bonus,
        "vipLevel": vip_level,
        "activity": bool(active),
        "activityId": activity_id,
        "baseSource": base_source,
        "clientTime": now_ms,
    }
    result["sourceText"] = quota_source_text(result)
    return result


def plan_feeds(info, fairy, cfg=None, spirit=None):
    """算出"喂满"这只幻兽需要多少次、花多少灵魂、卡在哪。

    按客户端循环逐次模拟：每喂一次，等级可能上升 -> 消耗与经验需求都变。
    返回 {feeds, spiritCost, levelFrom, levelTo, stops, affordable}
      stops: 停止原因列表，如 ["daily"] / ["level"] / ["spirit"] / ["expTable"]
    """
    cfg = cfg or FeedConfig()
    fairy = dict(fairy or {})
    level = int(fairy.get("level") or 1)
    exp = fairy.get("exp")
    try:
        exp = int(exp or 0)
    except (TypeError, ValueError):
        exp = 0
    if spirit is None:
        try:
            spirit = int((info or {}).get("spirit") or 0)
        except (TypeError, ValueError):
            spirit = 0
    char_level = char_level_for(info, fairy.get("index"))

    quota = feed_quota(info, cfg, fairy.get("index"))
    left = quota["left"]

    feeds = 0
    cost = 0
    stops = []
    start_level = level

    while True:
        if left <= 0:
            stops.append("daily")
            break
        if char_level is not None and level >= char_level:
            stops.append("level")
            break
        tier = cfg.tier(level)
        if not tier:
            stops.append("noConfig")
            break
        need = tier.get("consumeCount")
        try:
            need = int(need)
        except (TypeError, ValueError):
            stops.append("badConfig")
            break
        if spirit < need:
            stops.append("spirit")
            break
        exp_need = cfg.exp_need(level)
        if exp_need is None:
            stops.append("expTable")
            break
        add = tier.get("fairyExpAdd")
        try:
            add = int(add or 0)
        except (TypeError, ValueError):
            add = 0
        if add <= 0:
            stops.append("badConfig")
            break

        spirit -= need
        cost += need
        feeds += 1
        left -= 1
        exp += add
        # 可能连升多级
        guard = 0
        while exp >= exp_need and guard < 1000:
            exp -= exp_need
            level += 1
            guard += 1
            if char_level is not None and level >= char_level:
                break
            exp_need = cfg.exp_need(level)
            if exp_need is None:
                break
    return {
        "feeds": feeds,
        "spiritCost": cost,
        "levelFrom": start_level,
        "levelTo": level,
        "stops": stops,
        "quota": quota,
    }


if __name__ == "__main__":
    cfg = FeedConfig()
    print("灵魂喂养档位数:", len([k for k in cfg.tiers if k != ITEM_FEED_ID]))
    print("妖元档 99999:", json.dumps(cfg.item_tier(), ensure_ascii=False))
    print("VIP 免费喂养加成:", cfg.vip_free_feed(0), cfg.vip_free_feed(2), cfg.vip_free_feed(3))
    print("\n各等级灵魂消耗 / 经验/次 / 每日次数:")
    for lv in (1, 10, 20, 30, 40, 54, 60, 80, 100, 134, 150, 200):
        t = cfg.tier(lv)
        if t:
            print("  level %-4d 灵魂%-10s +经验%-4s 每日次数%-4s 暴击率%s expNeed=%s"
                  % (lv, t["consumeCount"], t["fairyExpAdd"], t["feedDayNum"],
                     t["critRate"], cfg.exp_need(lv)))
