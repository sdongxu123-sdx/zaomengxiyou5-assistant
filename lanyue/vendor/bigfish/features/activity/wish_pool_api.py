# -*- coding: utf-8 -*-
"""许愿池 协议层 API（独立模块，不改动工具箱已有文件）。

路由（scene.activityHandler）：
  getWishPoolInfo  {}            取本期/上期许愿池（20 个许愿格子）
  wish             {"wishId":id} 在某格子许愿（服务器按次递增扣灵魂）
  getWishReward    {}            领取上一期奖励（中奖拿 reward，未中拿 base 保底）

显示规则（复刻客户端 WishPoolProxy.setData + WishServerVo）：
  服务器 cur/last 是以 pos 为键的 20 个格子，每格 id 指向 Wish.json 物品：
    无阵营 pos: 1明目 2清心 3彻悟 4无量
    阵营   pos: 十位=camp(1-4)，个位= 1因缘 2善果 3轮回 4圆满
  客户端按配置 unionType 分两摞（不是只看后两个）：
    unionType == 0        -> 世界页 4 个池（明目/清心/彻悟/无量）
    unionType - 10 == camp -> 阵营页 4 个池（因缘/善果/轮回/圆满），camp 无联盟时按 0 算
  每个 pos 是一个独立格子：我在该格的许愿次数决定下次消耗（consume_count 递增表）。
"""

ROUTE_GET_INFO = "scene.activityHandler.getWishPoolInfo"
ROUTE_WISH = "scene.activityHandler.wish"
ROUTE_GET_REWARD = "scene.activityHandler.getWishReward"

# id 前缀 -> 池名
PREFIX_POOL = {
    "1010": "明目池", "1020": "清心池", "1030": "彻悟池", "1040": "无量池",
    "1051": "因缘池", "1061": "善果池", "1071": "轮回池", "1081": "圆满池",
}
# 需要显示的池（客户端两个页签各 4 个），顺序即展示顺序
WORLD_POOLS = ("明目池", "清心池", "彻悟池", "无量池")
CAMP_POOLS = ("因缘池", "善果池", "轮回池", "圆满池")
POOL_TAB = dict([(name, "world") for name in WORLD_POOLS] +
                [(name, "camp") for name in CAMP_POOLS])
POOL_ORDER = {name: i for i, name in enumerate(WORLD_POOLS + CAMP_POOLS)}


def _ok(result):
    return isinstance(result, dict) and not result.get("error") \
        and result.get("code", 200) == 200


def _err(result):
    if isinstance(result, dict):
        return result.get("error") or result.get("msg") or result
    return result


def build_item_index(stages):
    """把 wish_pool_data 的结构拍平成 id->物品详情。"""
    idx = {}
    for item in stages["world"].values():
        for it in item:
            idx[it["id"]] = it
    for pool in stages["camp"].values():
        for rows in pool.values():
            for it in rows:
                idx[it["id"]] = it
    return idx


def get_my_camp(entry_info):
    """从 entry info 取我的阵营与是否有联盟。返回 (camp, has_union, league)。

    客户端 WishServerVo.isMyCamp 用的是 `hasUnion ? camp : 0`：
    没有联盟阵营时，阵营页的 4 个池（因缘/善果/轮回/圆满）一律不显示，所以这里同样把 camp 归零。
    """
    league = entry_info.get("league") or {}
    has_union = bool(league.get("leagueId"))
    camp = int(league.get("camp") or 0) if has_union else 0
    return camp, has_union, league


def pool_of_id(wish_id):
    return PREFIX_POOL.get(str(wish_id)[:4], "未知池")


def decorate_cell(pos, cell, item_index):
    """给一个服务器格子附上池名/奖励/消耗等详情。"""
    wish_id = int(cell["id"])
    item = item_index.get(wish_id, {})
    return {
        "pos": int(pos),
        "wishId": wish_id,
        "pool": pool_of_id(wish_id),
        "poscnt": int(cell.get("poscnt") or 0),
        "rewardUsers": cell.get("reward") or [],
        "bakUsers": cell.get("bak") or [],
        "rewardUser": cell.get("rewardUser") or {},
        "item": item,
    }


def cell_tab(cell, my_camp):
    """复刻客户端的分组判断：先看配置 unionType，取不到时退回 pos 十位。

    返回 "world" / "camp" / ""（不属于我的可见池）。
    """
    union_type = int((cell.get("item") or {}).get("unionType") or 0)
    if not cell.get("item"):
        # 配置表里查不到这一行时，只能按 pos 编码兜底：个位 1-4 是池，十位 0 是世界池
        pool = POOL_TAB.get(cell["pool"])
        if pool is None:
            return ""
        union_type = 0 if cell["pos"] // 10 == 0 else cell["pos"] // 10 + 10
    if union_type == 0:
        return "world"
    return "camp" if my_camp and union_type - 10 == my_camp else ""


def select_visible_cells(period, my_camp, item_index):
    """从一期的 20 格中筛出要显示的格子（世界 4 池 + 我的阵营 4 池）。"""
    out = []
    for pos, cell in period.items():
        d = decorate_cell(pos, cell, item_index)
        d["tab"] = cell_tab(d, my_camp)
        if d["tab"]:
            out.append(d)
    out.sort(key=lambda x: (POOL_ORDER.get(x["pool"], 99), x["pos"]))
    return out


def get_pool_info(flow):
    """请求许愿池信息，返回原始 dict（含 code/curKey/lastKey/cur/last）。"""
    r = flow.request(ROUTE_GET_INFO, {})
    if not _ok(r):
        raise RuntimeError("getWishPoolInfo 失败: %s" % _err(r))
    return r


def do_wish(flow, wish_id):
    """在指定格子许愿，返回服务器结果（含 wishData、everyWeekSetting、消耗）。"""
    r = flow.request(ROUTE_WISH, {"wishId": int(wish_id)})
    if not _ok(r):
        raise RuntimeError("许愿失败: %s" % _err(r))
    return r


def claim_prev_reward(flow):
    """领取上一期奖励（空参，服务器按上期记录结算）。"""
    r = flow.request(ROUTE_GET_REWARD, {})
    if not _ok(r):
        raise RuntimeError("领取上期奖励失败: %s" % _err(r))
    return r


def my_wish_state(ews_wish, key):
    """我在某一期的许愿状态（数据来自 everyWeekSetting.wish[key].pos）。
    返回 {slots: 占用不同格子数, total: 许愿总次数, pos: {pos:count}}。
    官方 wishCount/hasWishMax 以占用格子数为准（上限 wishMax）。"""
    pos = {}
    node = (ews_wish or {}).get(key)
    if isinstance(node, dict) and isinstance(node.get("pos"), dict):
        pos = {int(k): int(v) for k, v in node["pos"].items()}
    return {"slots": len(pos), "total": sum(pos.values()), "pos": pos}


def wallet_spirit(entry_info):
    """当前灵魂余额（许愿按次递增扣灵魂，用于发请求前的预检）。"""
    try:
        return int((entry_info or {}).get("spirit"))
    except (TypeError, ValueError):
        return None


def can_claim_prev(ews_wish, last_key):
    """复刻官方 hasMyPrevReward：上期在>=1格许愿，且记录尚无 'reward' 字段（未领）。"""
    node = (ews_wish or {}).get(last_key)
    if not isinstance(node, dict):
        return False
    pos = node.get("pos")
    slots = len(pos) if isinstance(pos, dict) else 0
    return slots > 0 and "reward" not in node


def my_prev_result(last_period, ews_wish, last_key, my_record_id):
    """我上期各许愿格子的结果：pos -> ('reward',item)中奖 / ('bak',item)保底。
    以 last 格子 rewardUser 中是否存在 我的 record _id 判定中奖。"""
    state = my_wish_state(ews_wish, last_key)
    out = {}
    for pos in state["pos"]:
        cell = last_period.get(str(pos)) or last_period.get(pos) or {}
        wish_id = int(cell.get("id"))
        reward_user = cell.get("rewardUser") or {}
        won = str(my_record_id) in reward_user
        out[pos] = ("reward" if won else "bak", wish_id)
    return out
