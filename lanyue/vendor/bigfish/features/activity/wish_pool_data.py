# -*- coding: utf-8 -*-
"""许愿池 数据整理模块（独立、不改动工具箱已有文件）。

从官方配置 Wish.json 提取客户端许愿面板用到的八个池：
  世界页（unionType=0，始终显示）：明目池(1010)、清心池(1020)、彻悟池(1030)、无量池(1040)
  阵营页（unionType 11-14，有联盟阵营时显示）：因缘池(1051)、善果池(1061)、轮回池(1071)、圆满池(1081)

运行本文件会把整理结果落地为 wish_pool_stages.json，供协议/界面模块直接读取。
"""
import json
import os

import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from runtime_paths import res_roots, static_table, static_tables_dir, table_dirs

# 配置源（生成数据时使用；集成进工具箱后改用落地的 wish_pool_stages.json）
# feature_config 里没有导出 Wish.json / WishCommon.json，所以按顺序找第一个存在的目录。
CONFIG_DIRS = table_dirs("feature_config") + tuple(
    res_roots("附件", "配置表_20261012_1"))
DEFAULT_CONFIG_DIR = next((d for d in CONFIG_DIRS if os.path.isdir(d)), CONFIG_DIRS[0])
# 落地文件：读取按 数据目录 → 打包资源 顺序；生成/写入永远落数据目录。
STAGES_FILE = os.path.join(static_tables_dir(), "wish_pool_stages.json")

# id 前缀 -> 归类
WORLD_PREFIXES = {"1010": "明目池", "1020": "清心池",
                  "1030": "彻悟池", "1040": "无量池"}
CAMP_PREFIXES = {"1051": "因缘池", "1061": "善果池",
                 "1071": "轮回池", "1081": "圆满池"}

# 始终显示的无阵营池（顺序即展示顺序）
WORLD_POOL_ORDER = ["明目池", "清心池", "彻悟池", "无量池"]
# 有阵营联盟时额外显示的阵营池
CAMP_POOL_ORDER = ["因缘池", "善果池", "轮回池", "圆满池"]

# WishCommon.json 缺字段时的兜底值
FALLBACK_WISH_MAX = 3
FALLBACK_MAX_LEVEL = 10


def _find_config(name, config_dir=None):
    """在候选配置目录里找一张表，返回第一个存在的路径。"""
    dirs = ([config_dir] if config_dir else []) + list(CONFIG_DIRS)
    for folder in dirs:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return None


def slot_cap(player_level, wish_count, max_level=FALLBACK_MAX_LEVEL):
    """单个格子的许愿次数上限（复刻客户端 WPItem.setData）。

    客户端：clamp(ceil(playerLevel / Wish.wishCount) - 2, 1, WishCommon.maxLevel)。
    注意 Wish.wishCount(=10) 在这里只是等级除数，不是次数上限。
    """
    try:
        player_level = int(player_level)
        wish_count = int(wish_count)
        max_level = int(max_level)
    except (TypeError, ValueError):
        return None
    if player_level <= 0 or wish_count <= 0:
        return None
    cap = -(-(player_level) // wish_count) - 2      # ceil 除法
    cap = max(1, cap)
    return min(cap, max_level)


def next_cost(item, used):
    """该格子第 used+1 次许愿要扣多少灵魂（取 consume_count 第 used 项）。
    超出配置长度返回 None——服务器才是最终权威。"""
    costs = (item or {}).get("consumeCosts") or []
    try:
        used = int(used)
    except (TypeError, ValueError):
        return None
    return costs[used] if 0 <= used < len(costs) else None


def _to_int_list(s):
    if isinstance(s, (int, float)):
        return [int(s)]
    out = []
    for part in str(s).split(","):
        part = part.strip()
        if part:
            out.append(int(float(part)))
    return out


def normalize_entry(raw):
    """把 Wish.json 一条原始配置整理成精简结构。"""
    union_type = int(raw.get("unionType", 0))
    return {
        "id": int(raw["id"]),
        "pool": raw.get("name", ""),
        "unionType": union_type,
        "camp": (union_type - 10) if union_type > 0 else 0,
        "pos": int(raw.get("wishPos", 0)),
        "consumeType": raw.get("consume_type", "coin"),
        "consumeSub": raw.get("consume_subType", "spirit"),
        "consumeCosts": _to_int_list(raw.get("consume_count", 0)),
        "base": {
            "type": raw.get("base_type", ""),
            "subType": raw.get("base_subType", 0),
            "count": raw.get("base_count", 0),
            "des": raw.get("des", ""),
        },
        "reward": {
            "type": raw.get("reward_type", ""),
            "subType": raw.get("reward_subType", 0),
            "count": raw.get("reward_count", 0),
        },
        "weight": int(raw.get("weight", 0)),
        "wishCount": int(raw.get("wishCount", 0)),
        "countAdd": raw.get("countAdd", 0),
        "icon": raw.get("icon", ""),
    }


def build_stages(config_dir=None):
    """读取 Wish.json，归类整理客户端面板用到的八个池。

    返回：{
      "wishMax": 本期可占用的格子数上限（WishCommon.wishMax）,
      "maxLevel": 单格许愿次数上限的封顶值（WishCommon.maxLevel）,
      "rollTime": 客户端开奖滚动秒数（仅展示用）,
      "world": {池名: [条目,...]},      # 明目/清心/彻悟/无量
      "camp":  {池名: {camp1:[...], camp2:[...], camp3:[...], camp4:[...]}},
    }
    """
    wish_path = _find_config("Wish.json", config_dir)
    if not wish_path:
        raise RuntimeError("找不到 Wish.json（已找 %s）" % "、".join(CONFIG_DIRS))
    with open(wish_path, encoding="utf-8-sig") as f:
        wish = json.load(f)
    common = {"wishMax": FALLBACK_WISH_MAX, "maxLevel": FALLBACK_MAX_LEVEL,
              "rollTime": 0}
    common_path = _find_config("WishCommon.json", config_dir)
    if common_path:
        try:
            with open(common_path, encoding="utf-8-sig") as f:
                node = next(iter(json.load(f).values()), {})
            for key in ("wishMax", "maxLevel", "rollTime"):
                if node.get(key) is not None:
                    common[key] = int(node[key])
        except (OSError, ValueError, TypeError):
            pass

    world = {name: [] for name in WORLD_POOL_ORDER}
    camp = {name: {c: [] for c in range(1, 5)} for name in CAMP_POOL_ORDER}

    for key, raw in wish.items():
        prefix = str(key)[:4]
        item = normalize_entry(raw)
        if prefix in WORLD_PREFIXES:
            pool = WORLD_PREFIXES[prefix]
            world[pool].append(item)
        elif prefix in CAMP_PREFIXES:
            pool = CAMP_PREFIXES[prefix]
            c = item["camp"]
            if 1 <= c <= 4:
                camp[pool][c].append(item)

    for pool in world:
        world[pool].sort(key=lambda x: x["pos"])
    for pool in camp:
        for c in camp[pool]:
            camp[pool][c].sort(key=lambda x: x["pos"])

    return {"wishMax": common["wishMax"], "maxLevel": common["maxLevel"],
            "rollTime": common["rollTime"], "world": world, "camp": camp}


def save_stages(config_dir=None, out_path=STAGES_FILE):
    data = build_stages(config_dir)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def load_stages(path=None):
    """优先读落地数据（数据目录 → 打包资源）；都没有则现场生成并落数据目录。"""
    target = path or static_table("wish_pool_stages.json")
    if os.path.exists(target):
        with open(target, encoding="utf-8") as f:
            return json.load(f)
    return save_stages(out_path=target)


if __name__ == "__main__":
    d = save_stages()
    print("wishMax = %s  maxLevel = %s  rollTime = %s" %
          (d["wishMax"], d["maxLevel"], d["rollTime"]))
    for pool in WORLD_POOL_ORDER:
        print("无阵营 %s: %d 项" % (pool, len(d["world"][pool])))
    for pool in CAMP_POOL_ORDER:
        counts = {c: len(d["camp"][pool][c]) for c in range(1, 5)}
        print("阵营 %s: 各阵营条目 %s" % (pool, counts))
    print("落地文件:", STAGES_FILE)
