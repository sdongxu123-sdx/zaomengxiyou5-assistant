"""Fixed-branch read-only queries tested only against disposable stub scripts.

The stubs below imitate the marker contract; they never contact a game server.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue.engine import LegacyEngine  # noqa: E402
from lanyue.query_engine import (  # noqa: E402
    DEFINITIONS, ReadOnlyQueryError, ReadOnlyQueryRunner, _text,
)
from lanyue.server import create_server  # noqa: E402
from lanyue.service import (  # noqa: E402
    ConflictError, EngineNotReady, ValidationError, Workbench,
)
from test_real_mode import make_fake_legacy_app, wait_until  # noqa: E402


STUB = r'''
import json
import os
import sys
import time
from pathlib import Path

name = Path(__file__).stem
with Path(__file__).with_name("query_actions.log").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"script": name, "argv": sys.argv[1:]}) + "\n")
    leaked = [key for key in ("ACCOUNT_PASSWORD", "ZM5_CATEGORY_SPEND_CONTEXT") if key in os.environ]
    if leaked:
        log.write(json.dumps({"env_leak": leaked}) + "\n")
mode = os.environ.get("LANYUE_TEST_QUERY_MODE", "normal")
if mode in ("sleep", "timeout"):
    print("fixture sleeping", flush=True)
    time.sleep(30)
    raise SystemExit(0)
if mode == "noise_fail":
    print("Cookie: TOP_SECRET_COOKIE token=abc123")
    print("password=hunter2", file=sys.stderr)
    raise SystemExit(7)

if name == "elite_stone_tool":
    print("login PRIVATE_ROLE_NAME token=STONE_ROLE_SECRET")
    slot, today, stock = 0, 2, 2305
    if mode == "elite_wrong_slot":
        slot = 1
    elif mode == "elite_over_limit":
        today = 5
    elif mode == "elite_negative":
        stock = -1
    if mode == "elite_duplicate":
        print("[万能强化石] 槽0，今日已获取2/4；背包库存2305（库存不代表今日数量）")
    if mode == "elite_malformed":
        print(f"[万能强化石] 槽{slot}，今日已获取None/4；背包库存{stock}（库存不代表今日数量）")
    else:
        print(f"[万能强化石] 槽{slot}，今日已获取{today}/4；背包库存{stock}（库存不代表今日数量）")
    raise SystemExit(0)

if name == "time_energy":
    print("slot 0 PRIVATE_ROLE_NAME token=ROLE_SECRET")
    items = [
        (1, "挑战福星", 2, 3, 6, "该组关卡尚无已用次数", True),
        (8, "挑战禄星", 2, 4, 6, "关卡200201已用2次", False),
        (9, "挑战寿星", 2, 5, 6, "该组关卡尚无已用次数", True),
        (3, "九宫玄塔", 1, 0, 9, "该组关卡尚无已用次数", True),
        (2, "神兽森林", 1, 8, 12, "关卡300101已用3次", False),
        (4, "噩梦关卡", 3, 4, 6, "剩余2/2次", False),
        (5, "十殿阎罗", 2, 7, 9, "该组关卡尚无已用次数", True),
        (6, "藏宝洞", 1, 12, 15, "剩余3/5次", False),
        (7, "天树王", 3, 5, 6, "该组关卡尚无已用次数", True),
        (10, "镇妖塔", 5, 0, 3, "剩余0/5次", False),
        (11, "万象古树", 2, 6, 6, "剩余2/2次", True),
    ]
    if mode == "time_energy_short":
        items = items[:-1]
    elif mode == "time_energy_wrong_cost":
        items[0] = (1, "挑战福星", 9, 3, 6, "该组关卡尚无已用次数", True)
    elif mode == "time_energy_negative":
        items[0] = (1, "挑战福星", 2, -1, 6, "该组关卡尚无已用次数", True)
    if mode == "time_energy_duplicate":
        print("[槽0 时光之舟] 当前时光能量：7")
    print("[槽0 时光之舟] 当前时光能量：7")
    for item_id, item_name, cost, left, maximum, state, no_need in items:
        suffix = "（当前无须兑换）" if no_need else ""
        print(f"  {item_id} {item_name} 每次{cost}能量 周剩余{left}/{maximum} {state}{suffix}")
    if mode == "time_energy_bad_tail":
        print("  12 不应出现的附加行")
    raise SystemExit(0)

payloads = {
    "wish_pool_modes": {
        "key": "2026-S1", "positions": {"1": 2, "3": 1}, "maximum": 3,
        "cells": [
            {"pos": 1, "pool": "灵火", "target": 8},
            {"pos": 4, "pool": "<b>玄冰</b>", "target": 3},
        ],
        "spirit": 1200, "ticket": 50, "yuanbao": 20,
        "cookie": "TOP_SECRET_COOKIE", "access_token": "abcDEF",
    },
    "time_crystal": {
        "crystals": 12, "energy": 340, "sweepEnergy": 5,
        "spirit": 1200, "ticket": 50, "yuanbao": 20,
        "token": "abc123", "password": "hunter2",
    },
    "mail_center": {
        "account": "fixture-private-account", "slot": 0,
        "mails": [
            {"id": 1, "title": "每日好礼", "sender": "系统", "expireTime": 1767225600000, "content": "PRIVATE_BODY"},
            {"id": 2, "title": "token=TITLE_SECRET", "sender": "活动", "expireTime": 0, "content": "<script>PRIVATE_BODY</script>"},
        ],
    },
    "lanyue_cave_progress": {
        "used": 2, "owned": 5,
        "account": "fixture-private-account", "cookie": "CAVE_SECRET",
    },
    "bag_warehouse": {
        "rows": [
            {"location": "bag", "id": "SECRET_EID", "name": "灵火 <i>碎片</i>", "kind": "材料", "count": 12, "sellable": True, "price": 999, "description": "PRIVATE_DESCRIPTION", "locked": True},
            {"location": "warehouse", "id": "SECOND_EID", "name": "token=ITEM_SECRET", "kind": "消耗品", "count": 3, "description": "PRIVATE_DESCRIPTION"},
            {"location": "super", "id": "THIRD_EID", "name": "玄冰", "kind": "装备", "count": 2},
            {"location": "discard", "id": "IGNORED", "name": "不应展示", "count": 8},
        ],
        "capacity": {
            "bag": {"材料": {"used": 12, "max": 100}, "消耗品": {"used": 3, "max": 50}},
            "warehouse": {"材料": {"used": 20, "max": 200}},
            "super": {"材料": {"used": 5, "max": 80}},
            "rune": {"灵符": {"used": 2, "max": 40}},
        },
        "ticket": 123, "account": "fixture-private-account", "secondPasswordConfigured": True,
        "spacePointUsed": 999, "runes": [{"entityId": "SECRET_RUNE_EID"}],
    },
    "lanyue_fairy_dispatch_status": {
        "slots": [
            {"pos": 0, "state": "idle", "remain_ms": 0,
             "task": {"grade": "C", "name": "击退妖猿", "boss": "参水猿", "cd_text": "30分钟", "condition2": 2},
             "server_reward": [], "assigned": [],
             "choice": {"ok": True, "reason": "PRIVATE_REASON", "first": {"name": "大力牛", "step": 3, "entityId": "SECRET_FIRST"},
                        "second": {"name": "金莲", "step": 2, "entityId": "SECRET_SECOND"}}},
            {"pos": 1, "state": "claimable", "remain_ms": 0,
             "task": {"grade": "B", "name": "龙有逆鳞", "boss": "亢金龙", "cd_text": "1小时", "condition2": 2},
             "server_reward": [{"name": "地浊气", "count": 10, "sub_type": 999}],
             "assigned": [{"name": "守护魔童", "step": 1, "entityId": "SECRET_ASSIGNED"}, {"name": "炎阳圣虎", "step": 5}],
             "choice": {"ok": False, "reason": "ignored", "first": None, "second": None}},
            {"pos": 2, "state": "running", "remain_ms": 3723000,
             "task": {"grade": "A", "name": "星斗探险", "boss": "白骨精", "cd_text": "2小时", "condition2": 3},
             "server_reward": [], "assigned": [{"name": "金莲圣子", "step": 2}],
             "choice": {"ok": False, "reason": "ignored", "first": None, "second": None}},
        ],
        "quota": {"refreshFreeUsed": 1, "refreshFreeTotal": 2, "refreshFreeLeft": 1,
                  "refreshTicketUsed": 999, "refreshTicketTotal": 999, "sendUsed": 1, "sendTotal": 4, "sendLeft": 3},
        "help": {"stallNum": 3, "refreshDayNum": 2, "refreshTicketMaxNum": 20, "sendDayNum": 4},
        "fairy_count": 9, "on_role_count": 1, "recordName": "PRIVATE_RECORD", "token": "DISPATCH_SECRET",
    },
    "lanyue_pet_collect_status": {
        "server_time": 1700000000000, "has_field": True, "config_loaded": True,
        "slots": [
            {"pos": 0, "state": "running", "material": "玄铁", "gear_text": "6 小时",
             "pet_name": "炎龙", "pet_level": 30, "remain_ms": 3723000, "output_count": 3},
            {"pos": 1, "state": "claimable", "material": "灵草", "gear_text": "3 小时",
             "pet_name": "花妖", "pet_level": 12, "remain_ms": 0, "output_count": None},
            {"pos": 2, "state": "claimed", "material": "玄晶", "gear_text": "12 小时",
             "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None},
        ],
        "recordName": "PRIVATE_RECORD", "token": "PET_COLLECT_SECRET", "entityId": "SECRET_PET_EID",
    },
    "fairy_feed_run": {
        "uid": "100000001", "slot": 0, "recordName": "PRIVATE_RECORD",
        "fairies": [
            {"entityId": "SECRET_EID", "id": 12, "name": "灵火精灵", "level": 40, "exp": 10, "source": "背包", "role": None, "spirit": 999},
            {"entityId": "SECOND_EID", "id": 13, "name": "token=FAIRY_SECRET", "level": 1, "source": "主角色身上"},
        ],
        "quota": {"index": 0, "used": 3, "total": 10, "left": 7, "vipLevel": 9},
        "quotas": {"0": {"used": 3, "total": 10, "left": 7}, "1": {"used": 5, "total": 8, "left": 3}},
        "spirit": 1200, "ticket": "FAIRY_TICKET", "password": "hunter2",
    },
    "wash_run": {
        "slot": 0,
        "status": {
            "name": "PRIVATE_RECORD", "vip": 4,
            "quota": {
                "magic": {"freeTotal": 5, "freeUsed": 2, "freeLeft": 3, "route": "SECRET_ROUTE", "name": "private"},
                "rune": {"freeTotal": 3, "freeUsed": 0, "freeLeft": 3},
                "feather": {"freeTotal": 0, "freeUsed": 0, "freeLeft": 0},
                "jingpo": {"freeTotal": 2, "freeUsed": 2, "freeLeft": 0},
                "zhenyan": {"freeTotal": 2, "freeUsed": 0, "freeLeft": 2},
            },
            "materials": {
                "m1": {"id": 1001, "name": "洗练石", "count": 12},
                "m2": {"id": 1002, "name": "token=MAT_SECRET", "count": 3},
                "m3": {"id": 1003, "name": "PRIVATE_EMPTY", "count": 0},
                "m4": {"id": 1004, "name": "private-invalid", "count": "bad"},
            },
            "candidates": {
                "magic": [{"entityId": "SECRET_EID1"}, {"entityId": "SECRET_EID2"}],
                "rune": [], "feather": [], "jingpo": [{"entityId": "SECRET_EID3"}], "zhenyan": [],
            },
        },
    },
    "rebirth_trial": {
        "cur": 3, "score": 120, "actId": 777, "reward": {"secret": True},
        "account": "fixture-private-account", "slot": 0, "score_source": "query",
        "total_score": 30120.0, "combat_power": {"value": 222000, "index": 0},
        "cookie": "TOP_SECRET_COOKIE",
    },
    "relic_explore": {
        "account": "fixture-private-account", "slot": 0, "actId": 777, "curId": 2, "pages": 7,
        "nodes": [
            {"id": 1, "name": "古树入口", "cost": 1, "next": "2", "prev": 0, "rewards": ["兽魂", "灵火", "玄冰", "隐藏第四"], "events": ["SECRET_EVENT"], "ordinary": True, "unlocked": True, "limited": False, "status": "已探索"},
            {"id": 2, "name": "石碑回廊", "cost": 0, "next": "0", "prev": "1", "rewards": [], "events": ["SECRET_EVENT"], "ordinary": True, "unlocked": True, "limited": False, "status": "已解锁"},
            {"id": 3, "name": "token=NODE_SECRET", "cost": 2, "rewards": ["奖励D"], "events": ["SECRET_EVENT"], "unlocked": False, "status": ""},
        ],
    },
    "stove_tool": {
        "level": 4, "exp": 123, "account": "fixture-private-account", "slot": 0, "secret": "STOVE_SECRET",
        "recipes": [
            {"id": 501, "name": "回血丹", "level": 3, "category": "恢复类", "materials": [{"id": 11, "name": "灵草", "need": 5, "have": 3}, {"id": 12, "name": "玄铁", "need": 2, "have": 3}], "enough": False, "exp": 20, "private": "PRIVATE_RECIPE"},
            {"id": 502, "name": "聚气散 <i>初阶</i>", "level": 4, "category": "辅助类", "materials": [{"id": 13, "name": "玄冰", "need": 1, "have": 3}], "enough": True, "exp": 30},
        ],
    },
    "material_exchange": {
        "account": "fixture-private-account", "slot": 0, "secret": "EXCHANGE_SECRET",
        "ticket": 456, "spirit": 7890,
        "sources": [
            {"id": 1, "name": "原木", "count": 15, "kind": "木", "level": 2},
            {"id": 2, "name": "token=EX_SECRET", "count": 2, "kind": "矿", "level": 3},
            {"id": 3, "name": "不应展示", "count": 0, "kind": "布", "level": 1},
        ],
    },
    "fashion_online": {
        "account": "fixture-private-account", "slot": 0, "uid": "PRIVATE_UID", "record": "PRIVATE_RECORD",
        "live": False, "stored_seconds": 1200, "target_seconds": 1800, "day": "2026-12-19",
        "present": True, "quest_status": 2, "claimed": False, "ready": False,
        "activity_status": "进行中", "activity_reason": "", "activity_end": "2026-12-31 23:59",
        "estimated_seconds": 9876, "remaining_seconds": 6543, "session": "PRIVATE_SESSION",
    },
    "union_warehouse": {
        "account": "fixture-private-account", "slot": 0, "roleName": "PRIVATE_ROLE", "unionId": "PRIVATE_UNION",
        "stone": 1000, "jade": 200, "contribution": 321, "buyUsed": 1, "contributionBuyUsed": 2, "sellUsed": 3,
        "rows": [
            {"id": "PRIVATE_ROW_ID", "name": "灵火", "stock": 9, "buyCount": 2, "buyMax": 5, "currentCost": 20.0, "currency": 101026007, "sellCount": 1, "extra": "PRIVATE"},
            {"id": "PRIVATE_ROW_ID_2", "name": "token=WARE_SECRET", "stock": 3, "buyCount": 1, "buyMax": 4, "currentCost": 15, "currency": 101026013},
            {"name": "无效物品", "stock": 2, "buyCount": 1, "buyMax": 4, "currency": 101026013},
        ],
        "bag": [
            {"id": "PRIVATE_BAG_ID", "name": "灵木", "count": 8, "quality": 2},
            {"id": "PRIVATE_BAG_ID_2", "name": "玄冰", "count": 4, "quality": 3},
            {"name": "空材料", "count": 0},
        ],
    },
    "lanyue_main_stage_status": {
        "slot": 0, "slot_status": 1,
        "stages": [
            {"mid": mid, "name": f"测试主线{mid}", "passNum": 3 if mid <= 2 else 0}
            for mid in range(1, 82)
        ],
        "account": "fixture-private-account", "roleName": "PRIVATE_ROLE", "cookie": "STAGE_SECRET",
    },
    "lanyue_role_records": {
        "active_slot": 0,
        "slots": [
            {"index": 0, "status": 1, "p1": {"name": "测试主档", "level": 168}, "p2": None},
            {"index": 1, "status": 0, "p1": None, "p2": None},
            {"index": 2, "status": 3, "p1": None, "p2": None},
            {"index": 3, "status": 1, "p1": {"name": "测试副档", "level": 30}, "p2": {"name": "同行角色", "level": 20}},
            {"index": 4, "status": None, "p1": None, "p2": None},
        ],
        "account": "fixture-private-account", "cookie": "ROLE_SECRET", "raw": {"secret": "RAW_PRIVATE"},
    },
    "lanyue_pet_roster_status": {
        "slot": 0, "personalities_loaded": True, "truncated": False,
        "pets": [
            {"name": "青竹熊猫", "level": 97, "fightPower": 181059, "team": True, "carried": "主角色", "character": "勇猛",
             "talent": [{"label": "体质", "value": 12, "foster": 2}, {"label": "根骨", "value": 9, "foster": 0}, {"label": "潜力", "value": 7, "foster": 1}],
             "quals": [{"label": "生命", "value": 31}, {"label": "回血", "value": 22}, {"label": "攻击", "value": 19}, {"label": "防御", "value": 18}],
             "equipment": [{"slot": "护盔", "name": "渊泽护盔", "level": 24}, {"slot": "护甲", "name": "穹电护甲", "level": 31}, {"slot": "爪套", "name": "穹电爪套", "level": 35}, {"slot": "战靴", "name": "渊泽战靴", "level": 24}]},
            {"name": "仙树灵花", "level": 168, "fightPower": 110597, "team": False, "carried": "副角色", "character": "灵巧",
             "talent": [{"label": "体质", "value": 6, "foster": 0}, {"label": "根骨", "value": 8, "foster": 0}, {"label": "潜力", "value": 10, "foster": 3}],
             "quals": [{"label": "生命", "value": 20}, {"label": "回血", "value": 18}, {"label": "攻击", "value": 17}, {"label": "防御", "value": 16}],
             "equipment": [{"slot": "护盔", "name": "玄藤护盔", "level": 12}, {"slot": "护甲", "name": "玄藤护甲", "level": 19}, {"slot": "爪套", "name": "噬火爪套", "level": 12}, {"slot": "战靴", "name": "玄藤战靴", "level": 12}]},
            {"name": "灵花", "level": 1, "fightPower": 2716, "team": False, "carried": "", "character": "未识别",
             "talent": [{"label": "体质", "value": 1, "foster": 0}, {"label": "根骨", "value": 1, "foster": 0}, {"label": "潜力", "value": 2, "foster": 0}],
             "quals": [{"label": "生命", "value": 3}, {"label": "回血", "value": None}, {"label": "攻击", "value": 2}, {"label": "防御", "value": 2}],
             "equipment": [{"slot": "护盔", "name": "", "level": None}, {"slot": "护甲", "name": "", "level": None}, {"slot": "爪套", "name": "", "level": None}, {"slot": "战靴", "name": "", "level": None}]},
        ],
        "recordName": "PRIVATE_RECORD", "entityId": "SECRET_PET_EID", "cookie": "ROSTER_SECRET", "raw": {"secret": "RAW_ROSTER"},
    },
    "lanyue_activity_calendar": {
        "observed_at": "2026-12-19T22:59:00+08:00", "source": "cg_config_out_cg1_20261214_1",
        "activities": [
            {"key": "RUN_GM", "status": "open", "name": "GM切磋", "start": "2026-12-01T23:59:59+08:00", "end": "2026-12-28T23:59:59+08:00"},
            {"key": "RUN_SOON", "status": "future", "name": "测试新活动", "start": "2026-12-25T00:00:00+08:00", "end": "2027-01-05T23:59:59+08:00"},
            {"key": "RUN_WEEKEND", "status": "weekday_closed", "name": "周末在线礼", "start": "2026-12-01T00:00:00+08:00", "end": "2026-12-31T23:59:59+08:00"},
            {"key": "RUN_UNKNOWN", "status": "unknown", "name": "测试未识别活动", "start": "", "end": ""},
            {"key": "RUN_OLD", "status": "expired", "name": "已结束活动", "start": "2026-10-01T00:00:00+08:00", "end": "2026-11-01T23:59:59+08:00"},
        ],
        "cookie": "CALENDAR_SECRET", "raw": {"secret": "PRIVATE_ACTIVITY_ROW"},
    },
    "lanyue_pvp_status": {
        "pvp": {"task_found": True, "task_status": 1, "task_progress_reported": True, "task_progress": 2,
                "daily_earned": 7, "daily_limit": 20, "season_present": True, "matches": 5, "wins": 3, "losses": 2, "escape": 0},
        "pet": {"grade_name": "青铜散仙3", "level": 1, "score": 300, "wins": 3, "losses": 6, "escape": 2,
                "daily_earned": 7, "daily_limit": 20, "coins": 140},
        "account": "fixture-private-account", "roleName": "PRIVATE_PVP_ROLE", "opponent": "SECRET_OPPONENT",
        "cookie": "PVP_SECRET", "raw": {"secret": "RAW_PVP_RECORD"},
    },
    "lanyue_liveness_status": {
        "daily": 150, "weekly": 460, "daily_claimed": ["1", "2"], "weekly_claimed": [],
        "tasks": [{"id": 990001, "name": "每日登录", "point": 10, "status": 3, "current": 1},
                  {"id": 990005, "name": "精英挑战", "point": 15, "status": 2, "current": None},
                  {"id": 990008, "name": "使用点券", "point": 30, "status": 1, "current": 0}],
        "tiers": [{"id": 1, "kind": 0, "need": 30}, {"id": 2, "kind": 0, "need": 60}, {"id": 3, "kind": 0, "need": 90},
                  {"id": 11, "kind": 1, "need": 450}, {"id": 12, "kind": 1, "need": 900}],
        "account": "fixture-private-account", "roleName": "PRIVATE_LIVENESS_ROLE", "cookie": "LIVENESS_SECRET",
        "raw": {"secret": "RAW_LIVENESS_RECORD"},
    },
    "lanyue_black_market_runner": {
        "schema": 1, "ok": True, "observed_at": "2026-12-20T14:40:33+08:00",
        "policy_id": "feb19823bda08dbb", "config_version": "cg_config_out_cg1_20261214_1", "activity": False,
        "spirit": 2305, "ticket": 123, "yuanbao": 45, "vip_level": 4,
        "free_known": True, "free_used": 1, "free_limit": 2, "free_remaining": 1,
        "bag_limits": {"材料": 84, "消耗品": 25},
        "offers": [
            {"id": "201012", "product_id": "101018001", "name": "仙织革", "count": 1, "price": 2000, "currency": "灵魂",
             "bought": False, "buyable": True, "affordable": True, "four_fold_ticket": False,
             "inventory": 3, "inventory_kind": "材料", "new_slot_needed": False, "has_slot_room": True, "eligible_now": True},
            {"id": "202036", "product_id": "101018002", "name": "2级幸运石", "count": 1, "price": 3000, "currency": "点券",
             "bought": False, "buyable": False, "affordable": None, "four_fold_ticket": False,
             "inventory": 0, "inventory_kind": "消耗品", "new_slot_needed": True, "has_slot_room": True, "eligible_now": False},
        ],
        "cookie": "BLACK_MARKET_SECRET", "account": "fixture-private-account", "raw": {"secret": "RAW_MARKET_REPLY"},
    },
}
markers = {
    "wish_pool_modes": "__WISH_POOL_STATE__",
    "time_crystal": "__TIME_CRYSTAL_STATE__",
    "mail_center": "__MAIL_STATE__",
    "lanyue_cave_progress": "__CAVE_PROGRESS__",
    "bag_warehouse": "__BAG_STATE__",
    "lanyue_fairy_dispatch_status": "__FAIRY_DISPATCH_STATE__",
    "lanyue_pet_collect_status": "__PET_COLLECT_STATE__",
    "fairy_feed_run": "__FAIRY_FEED_STATE__",
    "wash_run": "__WASH_FREE_STATE__",
    "rebirth_trial": "__REBIRTH_STATE__",
    "relic_explore": "__RELIC_EXPLORE_STATE__",
    "stove_tool": "__STOVE_STATE__",
    "material_exchange": "__MATERIAL_EXCHANGE_STATE__",
    "fashion_online": "__FASHION_ONLINE_STATE__",
    "union_warehouse": "__UNION_STATUS__",
    "lanyue_main_stage_status": "__MAIN_STAGE_STATUS__",
    "lanyue_role_records": "__ROLE_RECORDS_STATE__",
    "lanyue_pet_roster_status": "__PET_ROSTER_STATE__",
    "lanyue_activity_calendar": "__ACTIVITY_CALENDAR_STATE__",
    "lanyue_pvp_status": "__PVP_STATUS_STATE__",
    "lanyue_liveness_status": "__LIVENESS_STATE__",
    "lanyue_black_market_runner": "__LANYUE_BLACK_MARKET__",
}
print("fixture noise token=abc123")
print(markers[name] + json.dumps(payloads[name], ensure_ascii=False), flush=True)
'''


def make_query_engine(data_dir):
    app_dir = make_fake_legacy_app(data_dir)
    engine = LegacyEngine(data_dir, app_dir=app_dir, deps_dir=ROOT / ".deps", python_exe=sys.executable)
    for item in DEFINITIONS:
        (app_dir / item["script"]).write_text(STUB, encoding="utf-8")
    return engine


def actions(engine):
    path = engine.app_dir / "query_actions.log"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


class ReadOnlyDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-query-def-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.engine = make_query_engine(self.data)

    def test_definitions_are_available_without_affecting_daily_readiness(self):
        status = self.engine.status()
        self.assertTrue(status["ready"])
        # 藏宝洞固定排日常第一行；VIP礼包仍是首日默认方案的第一项。
        self.assertEqual(status["real_tasks"][0], "RUN_FUN_CARD_CAVE")
        self.assertIn("RUN_VIP_GIFT", status["real_tasks"])
        self.assertEqual([row["id"] for row in status["read_only_tools"]], [
            "wish_pool", "time_crystal", "time_energy_exchange", "elite_stone_status", "black_market_status", "mail_list", "cave_progress",
            "bag_warehouse", "fairy_dispatch", "fairy_feed", "pet_collect_status", "wash_free", "rebirth_trial", "relic_explore",
            "stove_recipes", "material_exchange",
            "fashion_online", "union_warehouse", "main_stage_status", "role_records", "pet_roster_status", "activity_calendar", "pvp_status", "liveness_status",
            "boss_status", "river_status", "cup_status",
        ])
        self.assertTrue(all(row["available"] for row in status["read_only_tools"]))
        self.assertTrue(all("command" not in row and "uid" not in row for row in status["read_only_tools"]))
        # Removing an optional advanced script gates only its own query.
        (self.engine.app_dir / "mail_center.py").unlink()
        after = self.engine.status()
        self.assertTrue(after["ready"])
        mail = next(row for row in after["read_only_tools"] if row["id"] == "mail_list")
        self.assertFalse(mail["available"])
        self.assertIn("mail_center.py", mail["issue"])

    def test_commands_are_fixed_and_never_accept_user_arguments(self):
        runner = ReadOnlyQueryRunner(self.engine)
        expected = {
            "wish_pool": ["--query", "--uid", "100000001", "--slot", "0"],
            "time_crystal": ["--uid", "100000001", "--slot", "0"],
            "time_energy_exchange": ["--slot", "0", "--status"],
            "elite_stone_status": ["--status"],
            "mail_list": [], "cave_progress": [], "bag_warehouse": [],
            "fairy_dispatch": [], "fairy_feed": [], "pet_collect_status": [], "wash_free": [],
            "rebirth_trial": ["--action", "query"], "relic_explore": ["--action", "query"],
            "stove_recipes": [], "material_exchange": [],
            "fashion_online": ["--action", "query"], "union_warehouse": ["--action", "status"],
            "main_stage_status": [],
            "role_records": [],
            "pet_roster_status": [],
            "activity_calendar": [],
            "pvp_status": [],
            "liveness_status": [],
            "boss_status":["boss_status","0"],"river_status":["river_status","0"],"cup_status":["cup_status","1"],
        }
        self.assertEqual(len(DEFINITIONS), 27)
        by_id = {item["id"]: item for item in DEFINITIONS}
        for query_id, argv in expected.items():
            with self.subTest(query=query_id):
                self.assertEqual(runner._command(by_id[query_id])[3:], argv)
        for forbidden in ("../mail_center.py", "--use", "wish_pool --random", "", None):
            with self.subTest(forbidden=forbidden), self.assertRaises(ReadOnlyQueryError):
                runner.run(forbidden, "bad-request", threading.Event())

    def test_normalizers_use_whitelisted_fields_and_redact_secrets(self):
        runner = ReadOnlyQueryRunner(self.engine)
        wish = runner.run("wish_pool", "normal-wish", threading.Event())
        self.assertIn("第 2026-S1 期", wish["summary"])
        self.assertIn("已参与 2 个池", wish["summary"])
        self.assertIn("上限 3", wish["summary"])
        self.assertEqual(wish["rows"][1]["title"], "玄冰")
        self.assertEqual(wish["rows"][0]["detail"], "已许 2 次 · 参考目标 8 次")
        self.assertIn({"label": "当前余额", "value": "灵魂 1200 · 点券 50 · 元宝 20"}, wish["facts"])

        crystal = runner.run("time_crystal", "normal-crystal", threading.Event())
        self.assertEqual(crystal["summary"], "持有 12 个时光水晶 · 当前时光能量 340")
        self.assertIn({"label": "时光水晶", "value": "12 个"}, crystal["facts"])
        self.assertIn({"label": "速通能量", "value": "5"}, crystal["facts"])
        self.assertNotIn("扫荡能量", json.dumps(crystal, ensure_ascii=False))
        self.assertEqual(crystal["rows"], [])
        self.assertNotIn("abc123", json.dumps(crystal, ensure_ascii=False))
        self.assertNotIn("hunter2", json.dumps(crystal, ensure_ascii=False))

        mail = runner.run("mail_list", "normal-mail", threading.Event())
        self.assertEqual(mail["summary"], "收件箱共 2 封邮件")
        self.assertEqual(mail["rows"][0], {"title": "每日好礼", "detail": "系统 · 2026-01-01 08:00 到期"})
        self.assertEqual(mail["rows"][1]["title"], "token=[已隐藏]")
        self.assertNotIn("PRIVATE_BODY", json.dumps(mail, ensure_ascii=False))
        self.assertNotIn("fixture-private-account", json.dumps(mail, ensure_ascii=False))

        cave = runner.run("cave_progress", "normal-cave", threading.Event())
        self.assertEqual(cave["summary"], "今日还差 3 次")
        self.assertEqual(cave["facts"], [
            {"label": "今日已挑战", "value": "2 次"},
            {"label": "距离 5 次", "value": "3 次"},
            {"label": "背包乾金玉", "value": "5"},
        ])
        self.assertEqual(len(cave["rows"]), 5)
        self.assertEqual(cave["rows"][2], {"title": "第 3 次", "detail": "待挑战"})
        cave_text = json.dumps(cave, ensure_ascii=False)
        for secret in ("fixture-private-account", "CAVE_SECRET"):
            self.assertNotIn(secret, cave_text)
        self.assertEqual(_text("<b>甲</b>\n&乙"), "甲 &乙")
        bag = runner.run("bag_warehouse", "normal-bag", threading.Event())
        self.assertEqual(bag["summary"], "共 3 项持有物资 · 背包 1 · 个人仓库 1 · 超级仓库 1")
        self.assertEqual(bag["rows"][1], {"title": "个人仓库 · token=[已隐藏] ×3", "detail": "消耗品 · 持有 3 · 锁定状态未知"})
        self.assertEqual(bag["rows"][2], {"title": "超级仓库 · 玄冰 ×2", "detail": "道具 · 持有 2 · 锁定状态未知"})
        self.assertIn({"label": "背包", "value": "材料 12/100 · 消耗品 3/50"}, bag["facts"])
        self.assertIn({"label": "灵符格", "value": "2 / 40"}, bag["facts"])
        self.assertFalse(bag["truncated"])
        bag_text = json.dumps(bag, ensure_ascii=False)
        for secret in ("SECRET_EID", "SECRET_RUNE_EID", "PRIVATE_DESCRIPTION", "fixture-private-account", "discard"):
            self.assertNotIn(secret, bag_text)

        fairy = runner.run("fairy_feed", "normal-fairy", threading.Event())
        self.assertEqual(fairy["summary"], "持有 2 只幻兽 · 主角色今日还剩 7 次")
        self.assertEqual(fairy["rows"], [
            {"title": "灵火精灵 · Lv.40", "detail": "背包"},
            {"title": "token=[已隐藏] · Lv.1", "detail": "主角色身上"},
        ])
        self.assertIn({"label": "主角色配额", "value": "已用 3 / 10 · 剩 7 次"}, fairy["facts"])
        self.assertIn({"label": "副角色配额", "value": "已用 5 / 8 · 剩 3 次"}, fairy["facts"])
        fairy_text = json.dumps(fairy, ensure_ascii=False)
        for secret in ("SECRET_EID", "PRIVATE_RECORD", "FAIRY_TICKET", "hunter2", "1200"):
            self.assertNotIn(secret, fairy_text)

        wash = runner.run("wash_free", "normal-wash", threading.Event())
        self.assertEqual(wash["summary"], "今日免费洗练剩 8 次 · 可洗对象 3 个")
        self.assertEqual(wash["rows"], [
            {"title": "材料 · 洗练石", "detail": "持有 12"},
            {"title": "材料 · token=[已隐藏]", "detail": "持有 3"},
        ])
        self.assertIn({"label": "法宝洗练", "value": "已用 2 / 5 · 剩 3 次"}, wash["facts"])
        self.assertIn({"label": "精魄洗练", "value": "已用 2 / 2 · 剩 0 次"}, wash["facts"])
        self.assertEqual(len(wash["facts"]), 5)
        wash_text = json.dumps(wash, ensure_ascii=False)
        for secret in ("PRIVATE_RECORD", "SECRET_ROUTE", "SECRET_EID", "private-invalid", "PRIVATE_EMPTY"):
            self.assertNotIn(secret, wash_text)

        rebirth = runner.run("rebirth_trial", "normal-rebirth", threading.Event())
        self.assertEqual(rebirth["summary"], "服务器记录第 3 层 · 总分 30,120")
        self.assertEqual(rebirth["facts"], [
            {"label": "服务器当前层数", "value": "3 层"}, {"label": "本轮总分", "value": "30,120"},
            {"label": "出战参考战力", "value": "222,000（1P）"}, {"label": "下一层参考战力", "value": "140,000"},
        ])
        self.assertEqual(rebirth["rows"], [])
        for secret in ("fixture-private-account", "TOP_SECRET_COOKIE", "777", "reward"):
            self.assertNotIn(secret, json.dumps(rebirth, ensure_ascii=False))

        relic = runner.run("relic_explore", "normal-relic", threading.Event())
        self.assertEqual(relic["summary"], "已解锁 2 / 3 · 已探索 1 / 3 个节点 · 藏宝图残页 7 张")
        self.assertEqual(relic["rows"][0], {"title": "古树入口 · 已探索", "detail": "消耗残页 1 张 · 奖励 兽魂、灵火、玄冰"})
        self.assertEqual(relic["rows"][1], {"title": "石碑回廊 · 已解锁", "detail": "消耗残页 0 张 · 奖励以游戏为准"})
        self.assertEqual(relic["rows"][2]["title"], "token=[已隐藏] · 未解锁")
        self.assertIn({"label": "已探索节点", "value": "1 / 3"}, relic["facts"])
        self.assertIn({"label": "最近完成节点", "value": "石碑回廊"}, relic["facts"])
        self.assertNotIn("当前停在", json.dumps(relic, ensure_ascii=False))
        for secret in ("SECRET_EVENT", "隐藏第四", "fixture-private-account", "777"):
            self.assertNotIn(secret, json.dumps(relic, ensure_ascii=False))

        stove = runner.run("stove_recipes", "normal-stove", threading.Event())
        self.assertEqual(stove["summary"], "炼丹炉 Lv.4 · 可查看 2 个配方 · 材料齐备 1 个")
        self.assertEqual(stove["facts"], [
            {"label": "炼丹炉等级", "value": "Lv.4"}, {"label": "炉经验", "value": "123"},
            {"label": "已解锁配方", "value": "2 个"}, {"label": "材料齐备", "value": "1 个"},
        ])
        self.assertEqual(stove["rows"][0], {
            "title": "回血丹 · Lv.3",
            "detail": "材料未齐 · 恢复类 · 持有/需求：灵草 3/5、玄铁 3/2 · 炉经验 +20",
        })
        self.assertEqual(stove["rows"][1], {
            "title": "聚气散 初阶 · Lv.4",
            "detail": "材料齐备 · 辅助类 · 持有/需求：玄冰 3/1 · 炉经验 +30",
        })
        self.assertFalse(stove["truncated"])
        for secret in ("STOVE_SECRET", "PRIVATE_RECIPE", "fixture-private-account", "501"):
            self.assertNotIn(secret, json.dumps(stove, ensure_ascii=False))

        exchange = runner.run("material_exchange", "normal-exchange", threading.Event())
        self.assertEqual(exchange["summary"], "发现 2 种可置换物品 · 共 17 件")
        self.assertEqual(exchange["facts"], [
            {"label": "可置换物品", "value": "2 种"}, {"label": "库存总量", "value": "17 件"},
            {"label": "当前点券", "value": "456"}, {"label": "当前灵魂", "value": "7890"},
        ])
        self.assertEqual(exchange["rows"], [
            {"title": "原木 ×15", "detail": "木 · 等阶 2"},
            {"title": "token=[已隐藏] ×2", "detail": "矿 · 等阶 3"},
        ])
        self.assertFalse(exchange["truncated"])
        for secret in ("EX_SECRET", "EXCHANGE_SECRET", "fixture-private-account", "不应展示"):
            self.assertNotIn(secret, json.dumps(exchange, ensure_ascii=False))

        self.assertEqual(actions(self.engine), [
            {"script": "wish_pool_modes", "argv": ["--query", "--uid", "100000001", "--slot", "0"]},
            {"script": "time_crystal", "argv": ["--uid", "100000001", "--slot", "0"]},
            {"script": "mail_center", "argv": []},
            {"script": "lanyue_cave_progress", "argv": []},
            {"script": "bag_warehouse", "argv": []},
            {"script": "fairy_feed_run", "argv": []},
            {"script": "wash_run", "argv": []},
            {"script": "rebirth_trial", "argv": ["--action", "query"]},
            {"script": "relic_explore", "argv": ["--action", "query"]},
            {"script": "stove_tool", "argv": []},
            {"script": "material_exchange", "argv": []},
        ])

    def test_time_energy_status_is_strictly_parsed_and_hides_login_output(self):
        runner = ReadOnlyQueryRunner(self.engine)
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            result = runner.run("time_energy_exchange", "energy-normal", threading.Event())
        self.assertEqual(result["summary"], "当前时光能量 7 · 原版提示无须兑换 6 项 · 周剩余为 0 共 2 项")
        self.assertEqual(result["facts"], [
            {"label": "当前时光能量", "value": "7"},
            {"label": "原版兑换项目", "value": "11 项"},
            {"label": "周剩余为 0", "value": "2 项"},
            {"label": "当前无须兑换标记", "value": "6 项"},
        ])
        self.assertEqual(len(result["rows"]), 11)
        self.assertEqual(result["rows"][0], {
            "title": "1 · 挑战福星",
            "detail": "每次 2 能量 · 周剩余 3/6 · 该组关卡尚无已用次数（当前无须兑换）",
        })
        self.assertEqual(result["rows"][1]["detail"], "每次 2 能量 · 周剩余 4/6 · 关卡200201已用2次")
        self.assertEqual(result["rows"][9], {"title": "10 · 镇妖塔", "detail": "每次 5 能量 · 周剩余 0/3 · 剩余0/5次"})
        self.assertEqual(result["rows"][10]["detail"], "每次 2 能量 · 周剩余 6/6 · 剩余2/2次（当前无须兑换）")
        self.assertFalse(result["truncated"])
        serialized = json.dumps(result, ensure_ascii=False)
        for secret in ("PRIVATE_ROLE_NAME", "ROLE_SECRET", "abc123", "fixture noise"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(actions(self.engine), [{"script": "time_energy", "argv": ["--slot", "0", "--status"]}])

    def test_time_energy_rejects_malformed_or_unexpected_output(self):
        runner = ReadOnlyQueryRunner(self.engine)
        for mode in ("time_energy_short", "time_energy_wrong_cost", "time_energy_negative",
                     "time_energy_duplicate", "time_energy_bad_tail", "noise_fail"):
            with self.subTest(mode=mode), patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": mode}):
                with self.assertRaises(ReadOnlyQueryError) as caught:
                    runner.run("time_energy_exchange", f"bad-{mode}", threading.Event())
                message = str(caught.exception)
                self.assertNotIn("ROLE_SECRET", message)
                self.assertNotIn("TOP_SECRET_COOKIE", message)
                if mode == "noise_fail":
                    self.assertIn("退出码 7", message)
        payload = {"slot": 0, "energy": 7, "items": [{"id": 1, "name": "挑战福星", "energy_cost": 2, "left": 3, "week_max": 6, "target_state": "状态", "no_need": True}]}
        for patch_value in (
            {"slot": 8}, {"energy": -1}, {"items": []},
            {"items": [dict(payload["items"][0], no_need="yes")]},
            {"items": [dict(payload["items"][0], name="被改写的名称")]},
            {"items": [dict(payload["items"][0], left=7)]},
        ):
            with self.subTest(payload=list(patch_value)):
                with self.assertRaises(ReadOnlyQueryError):
                    runner._normalize("time_energy_exchange", dict(payload, **patch_value))

    def test_elite_stone_status_is_strict_and_keeps_progress_separate_from_inventory(self):
        runner = ReadOnlyQueryRunner(self.engine)
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            result = runner.run("elite_stone_status", "elite-normal", threading.Event())
        self.assertEqual(result["summary"], "今日已获取 2/4 · 万能强化石库存 2305 个")
        self.assertEqual(result["facts"], [
            {"label": "今日已获取", "value": "2 / 4"},
            {"label": "万能强化石库存", "value": "2305"},
            {"label": "距每日上限差额", "value": "2 次"},
        ])
        self.assertEqual(len(result["rows"]), 2)
        self.assertIn("库存包含历史持有，不代表今日获取量", result["rows"][1]["detail"])
        self.assertIn("差额不等于当前可执行次数", result["rows"][0]["detail"])
        self.assertFalse(result["truncated"])
        serialized = json.dumps(result, ensure_ascii=False)
        for secret in ("PRIVATE_ROLE_NAME", "STONE_ROLE_SECRET", "TOP_SECRET_COOKIE", "fixture noise"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(actions(self.engine), [{"script": "elite_stone_tool", "argv": ["--status"]}])

    def test_elite_stone_rejects_bad_progress_or_unexpected_output(self):
        runner = ReadOnlyQueryRunner(self.engine)
        for mode in ("elite_wrong_slot", "elite_over_limit", "elite_negative", "elite_duplicate",
                     "elite_malformed", "noise_fail"):
            with self.subTest(mode=mode), patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": mode}):
                with self.assertRaises(ReadOnlyQueryError) as caught:
                    runner.run("elite_stone_status", f"bad-{mode}", threading.Event())
                for secret in ("STONE_ROLE_SECRET", "TOP_SECRET_COOKIE", "hunter2"):
                    self.assertNotIn(secret, str(caught.exception))
        for patch_value in ({"slot": 8}, {"slot": -1}, {"today": -1}, {"today": 5}, {"stock": -1},
                            {"today": None}, {"stock": None}):
            with self.subTest(payload=list(patch_value)):
                with self.assertRaises(ReadOnlyQueryError):
                    runner._normalize("elite_stone_status", dict({"slot": 0, "today": 2, "stock": 2305}, **patch_value))

    def test_pet_collect_states_are_classified_and_displayed_without_private_records(self):
        runner = ReadOnlyQueryRunner(self.engine)
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            result = runner.run("pet_collect_status", "pet-collect-normal", threading.Event())
        self.assertEqual(result["summary"], "可领取 1 档 · 采集中 1 档 · 已领取 1 档 · 空档位 0 档")
        self.assertEqual(result["facts"], [
            {"label": "可领取", "value": "1 档（档位 2）"},
            {"label": "采集中", "value": "1 档（档位 1）"},
            {"label": "已领取", "value": "1 档（档位 3）"},
            {"label": "空档位", "value": "0 档"},
        ])
        self.assertEqual(result["rows"], [
            {"title": "工位 1 · 采集中", "detail": "玄铁 · 6 小时 · 宠物 炎龙 Lv.30 · 查询时剩余 1 小时 2 分 3 秒"},
            {"title": "工位 2 · 可领取", "detail": "灵草 · 3 小时 · 宠物 花妖 Lv.12 · 按服务器时间已到期；仅表示可领取标记，尚未领取。"},
            {"title": "工位 3 · 已领取", "detail": "玄晶 · 12 小时 · 材料已领取（reward 非零）；不代表可立即再次派出。"},
        ])
        self.assertFalse(result["truncated"])
        self.assertIn("服务器的毫秒时间戳", result["note"])
        self.assertIn("没有领取", result["note"])
        serialized = json.dumps(result, ensure_ascii=False)
        for secret in ("PRIVATE_RECORD", "PET_COLLECT_SECRET", "SECRET_PET_EID", "fixture noise"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(actions(self.engine), [{"script": "lanyue_pet_collect_status", "argv": []}])

    def test_pet_collect_keeps_unknown_distinct_from_empty_or_claimable(self):
        runner = ReadOnlyQueryRunner(self.engine)
        empty = {"material": "", "gear_text": "", "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None}
        raw = {"server_time": None, "has_field": True, "config_loaded": True, "slots": [
            dict(empty, pos=0, state="idle"),
            dict(empty, pos=1, state="unknown", material="玄铁", pet_name="token=PET_NAME_SECRET"),
            dict(empty, pos=2, state="unknown"),
        ]}
        result = runner._normalize("pet_collect_status", raw)
        self.assertEqual(result["summary"], "可领取 0 档 · 采集中 0 档 · 已领取 0 档 · 空档位 1 档 · 无法确认 2 档")
        self.assertIn({"label": "无法确认", "value": "2 档（档位 2、3）"}, result["facts"])
        self.assertEqual(result["rows"][0]["detail"], "该工位当前没有采集记录。")
        self.assertEqual(result["rows"][1]["detail"], "存档记录或服务器时间不足，无法确认是否到期；不推算为已领取或可领取。")
        self.assertNotIn("PET_NAME_SECRET", json.dumps(result, ensure_ascii=False))

    def test_pet_collect_rejects_inconsistent_or_untyped_fields(self):
        runner = ReadOnlyQueryRunner(self.engine)
        base = {
            "server_time": 1700000000000, "has_field": True, "config_loaded": True,
            "slots": [
                {"pos": 0, "state": "running", "material": "玄铁", "gear_text": "6 小时",
                 "pet_name": "炎龙", "pet_level": 30, "remain_ms": 3723000, "output_count": 3},
                {"pos": 1, "state": "claimable", "material": "灵草", "gear_text": "3 小时",
                 "pet_name": "花妖", "pet_level": 12, "remain_ms": 0, "output_count": None},
                {"pos": 2, "state": "claimed", "material": "玄晶", "gear_text": "12 小时",
                 "pet_name": "", "pet_level": None, "remain_ms": None, "output_count": None},
            ],
        }
        for patch_value in (
            {"has_field": "yes"}, {"config_loaded": False}, {"slots": base["slots"][:2]},
            {"server_time": True}, {"server_time": -5},
            {"slots": [dict(base["slots"][0], pos=True), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], pos=1), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], state="finished"), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], remain_ms=0), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][1], remain_ms=1), *base["slots"][0:1], base["slots"][2]]},
            {"slots": [base["slots"][0], base["slots"][1], dict(base["slots"][2], remain_ms=5)]},
            {"server_time": None}, {"slots": [dict(base["slots"][0], pet_level=True), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], output_count=-1), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], material=["玄铁"]), *base["slots"][1:]]},
            {"slots": [dict(base["slots"][0], pet_name="甲" * 43), *base["slots"][1:]]},
        ):
            with self.subTest(payload=list(patch_value)):
                with self.assertRaises(ReadOnlyQueryError):
                    runner._normalize("pet_collect_status", dict(base, **patch_value))

    def test_empty_vs_bad_inventory(self):
        r = ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
        capacity = {"bag":{"材料":{"used":0,"max":60}}}
        self.assertEqual(r._normalize("bag_warehouse",dict(rows=[],capacity=capacity))["rows"],[])
        with self.assertRaises(ReadOnlyQueryError):
            r._normalize("bag_warehouse",dict(rows=[{}],capacity=capacity))
        u = dict(stone=0,jade=0,buyUsed=0,contributionBuyUsed=0,sellUsed=0,bag=[],rows=[])
        self.assertEqual(r._normalize("union_warehouse",u)["rows"],[])
        with self.assertRaises(ReadOnlyQueryError):
            r._normalize("union_warehouse",dict(u,rows=[{}]))

    def test_same_name_stacks_and_unknown_capacity(self):
        r = ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
        data=r._normalize("bag_warehouse",dict(rows=[dict(location="bag",name="甲",count=i) for i in [3,7]],capacity={"bag":{"材料":{"used":2}}}))
        self.assertEqual(len(data["rows"]),2)
        self.assertIn("背包 2 条 / 10 件",str(data["facts"]))
        self.assertIn("占格或容量不完整",str(data["facts"]))

    def test_inventory_late_rows_filtered_and_redacted(self):
        runner = ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
        result = runner._normalize("bag_warehouse", {
            "capacity": {"bag": {"材料": {"used": 40, "max": 100}}},
            "rows": [{"location":"bag","name":"甲","count":1} for _ in range(40)] + [
                {"location":"super","id":"PRIVATE_ID","count":2,"locked":True},
                {"location":"warehouse","name":"token=HIDE_THIS","count":1},
                {"location":"bag","name":"无库存","count":0},
                {"location":"unknown","name":"未知位置","count":4}
            ]})
        self.assertEqual(len(result["rows"]),42)
        self.assertIn("已锁定",result["rows"][40]["detail"])
        self.assertIn("锁定状态未知",result["rows"][0]["detail"])
        self.assertIn("超级仓库 · 未命名道具",result["rows"][40]["title"])
        self.assertNotIn("PRIVATE_ID",str(result))
        self.assertNotIn("HIDE_THIS",str(result))

    def test_server_progress_above_legacy_layer_cap_is_not_truncated(self):
        runner = ReadOnlyQueryRunner(self.engine)
        result = runner._normalize("rebirth_trial", {
            "cur": 22, "total_score": 228216.0, "combat_power": {"value": 2267020, "index": 0},
        })
        self.assertEqual(result["summary"], "服务器记录第 22 层 · 总分 228,216")
        self.assertIn({"label": "服务器当前层数", "value": "22 层"}, result["facts"])
        self.assertIn({"label": "出战参考战力", "value": "2,267,020（1P）"}, result["facts"])
        self.assertNotIn("下一层参考战力", [fact["label"] for fact in result["facts"]])
        self.assertIn("配置未核实时不推断可挑战或可领奖状态", result["note"])
        self.assertNotIn("22 / 13", json.dumps(result, ensure_ascii=False))

    def test_large_lists_are_bounded_and_missing_fields_fail_closed(self):
        runner = ReadOnlyQueryRunner(self.engine)
        mails = runner._normalize("mail_list", {"mails": [{"title": f"邮件{i}", "sender": "s"} for i in range(80)]})
        self.assertEqual(len(mails["rows"]), 50)
        self.assertIn("仅显示前 50 封", mails["summary"])
        # 藏宝洞进度缺字段、负数、布尔或非整数都必须拒绝，不能用默认值补齐。
        for bad in ({}, {"used": 2}, {"used": -1, "owned": 0}, {"used": 2, "owned": -1},
                    {"used": True, "owned": 0}, {"used": 2, "owned": "5"}, {"used": 2.5, "owned": 1}):
            with self.subTest(bad=bad), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("cave_progress", bad)
        bags = runner._normalize("bag_warehouse", {
            "rows": [{"location": "bag", "name": f"物品{i}", "kind": "材料", "count": 1} for i in range(45)],
            "capacity": {"bag": {"材料": {"used": 45, "max": 100}}},
        })
        self.assertEqual(len(bags["rows"]), 45)
        self.assertIn("物品44", bags["rows"][-1]["title"])
        self.assertFalse(bags["truncated"])
        self.assertIn("共 45 项", bags["summary"])
        fairies = runner._normalize("fairy_feed", {
            "fairies": [{"name": f"幻兽{i}", "level": 1, "source": "背包"} for i in range(40)],
            "quotas": {"0": {"used": 0, "total": 10, "left": 10}},
        })
        self.assertEqual(len(fairies["rows"]), 30)
        self.assertTrue(fairies["truncated"])
        self.assertEqual(fairies["summary"], "持有 40 只幻兽 · 主角色今日还剩 10 次")
        nodes = runner._normalize("relic_explore", {
            "pages": 4, "curId": 1,
            "nodes": [{"id": i + 1, "name": f"节点{i}", "cost": 0, "unlocked": i == 0, "status": "已解锁" if i == 0 else "未解锁", "rewards": []} for i in range(15)],
        })
        self.assertEqual(len(nodes["rows"]), 12)
        self.assertTrue(nodes["truncated"])
        wash = runner._normalize("wash_free", {
            "status": {"quota": {"magic": {"freeTotal": 1, "freeUsed": 0, "freeLeft": 1}}, "materials": {f"m{i}": {"name": f"材料{i}", "count": 1} for i in range(25)}},
        })
        self.assertEqual(len(wash["rows"]), 20)
        self.assertTrue(wash["truncated"])
        stoves = runner._normalize("stove_recipes", {
            "level": 5, "exp": 300,
            "recipes": [{"name": f"丹方{i}", "level": 1, "category": "测试", "materials": [{"name": "灵草", "need": i + 1, "have": i}], "enough": False, "exp": 1} for i in range(30)],
        })
        self.assertEqual(len(stoves["rows"]), 24)
        self.assertTrue(stoves["truncated"])
        self.assertEqual(len(stoves["facts"]), 4)
        materials = runner._normalize("material_exchange", {
            "ticket": 1, "spirit": 2,
            "sources": [{"name": f"材料{i}", "count": i + 1, "kind": "木", "level": 2} for i in range(30)],
        })
        self.assertEqual(len(materials["rows"]), 24)
        self.assertTrue(materials["truncated"])
        self.assertIn({"label": "库存总量", "value": "465 件"}, materials["facts"])
        late = runner._normalize("rebirth_trial", {"cur": 12, "total_score": 121000, "combat_power": None})
        self.assertIn({"label": "下一层参考战力", "value": "560,000"}, late["facts"])
        with self.assertRaises(ReadOnlyQueryError):
            runner._normalize("time_crystal", {"crystals": 1})
        with self.assertRaises(ReadOnlyQueryError):
            runner._normalize("not-a-query", {})
        for query_id, payload in (
            ("bag_warehouse", {"rows": []}),
            ("fairy_feed", {"fairies": [], "quotas": {"0": {"used": 3, "total": 1, "left": 2}}}),
            ("wash_free", {"status": {"quota": {}}}),
            ("rebirth_trial", {"cur": 3, "total_score": "NaN"}),
            ("relic_explore", {"pages": 1, "nodes": "bad"}),
            ("stove_recipes", {"level": 4, "recipes": "bad"}),
            ("material_exchange", {"sources": "bad", "ticket": 1}),
            ("material_exchange", {"sources": []}),
        ):
            with self.subTest(missing=query_id), self.assertRaises(ReadOnlyQueryError):
                runner._normalize(query_id, payload)

    def test_readonly_environment_does_not_receive_password_or_spend_context(self):
        runner = ReadOnlyQueryRunner(self.engine)
        with patch.dict(os.environ, {"ACCOUNT_PASSWORD": "DONOTLEAK_PASSWORD", "ZM5_CATEGORY_SPEND_CONTEXT": "private", "ZM5_FUTURE_FLAG": "private"}):
            result = runner.run("time_crystal", "env-sanitized", threading.Event())
        self.assertEqual(result["facts"][0]["value"], "12 个")
        self.assertNotIn("env_leak", [key for item in actions(self.engine) for key in item])

    def test_new_queries_expose_only_audited_fields(self):
        runner = ReadOnlyQueryRunner(self.engine)
        fashion = runner.run("fashion_online", "normal-fashion", threading.Event())
        self.assertEqual(fashion["summary"], "服务器已存本日在线 1200 / 1800 秒 · 进行中")
        self.assertIn({"label": "服务器已存进度", "value": "1200 秒 / 目标 1800 秒"}, fashion["facts"])
        self.assertIn({"label": "记录日期", "value": "2026-12-19"}, fashion["facts"])
        self.assertIn({"label": "领取标记", "value": "已标记领取 否 · 可领取标记 否"}, fashion["facts"])
        returned = json.dumps([fashion], ensure_ascii=False)
        for secret in ("fixture-private-account", "PRIVATE_RECORD", "PRIVATE_SESSION", "9876", "6543"):
            self.assertNotIn(secret, returned)

        union = runner.run("union_warehouse", "normal-union", threading.Event())
        self.assertEqual(union["summary"], "仓库在库 2 种 · 可捐献材料 2 种 · 魂石 1000 / 魂玉 200")
        self.assertEqual(union["rows"][0]["title"], "联盟仓库 · 灵火 ×9")
        self.assertIn("参考花费 20 魂石", union["rows"][0]["detail"])
        self.assertEqual(union["rows"][1]["title"], "联盟仓库 · token=[已隐藏] ×3")
        self.assertIn("参考花费 15 魂玉", union["rows"][1]["detail"])
        self.assertEqual(union["rows"][2], {"title": "我的材料 · 灵木 ×8", "detail": "个人持有 8 件 · 可作捐献库存候选"})
        self.assertIn({"label": "今日购买额度已用", "value": "材料 1 次 · 贡献 2 次"}, union["facts"])
        self.assertIn({"label": "今日捐献额度已用", "value": "3 次"}, union["facts"])
        self.assertIn({"label": "个人可捐献材料", "value": "2 种 · 共 12 件"}, union["facts"])
        union_text = json.dumps(union, ensure_ascii=False)
        for secret in ("fixture-private-account", "PRIVATE_ROLE", "PRIVATE_UNION", "PRIVATE_ROW_ID", "PRIVATE_BAG_ID", "WARE_SECRET", "无效物品", "空材料"):
            self.assertNotIn(secret, union_text)

        stages = runner.run("main_stage_status", "normal-main-stages", threading.Event())
        self.assertEqual(stages["summary"], "主线已有通关记录 2/81 关 · 下一处尚无记录：3 · 测试主线3")
        self.assertEqual(len(stages["rows"]), 81)
        self.assertIn({"label": "已有通关记录", "value": "2 / 81 关"}, stages["facts"])
        self.assertIn({"label": "最远有记录关卡", "value": "2 · 测试主线2"}, stages["facts"])
        self.assertIn({"label": "下一处尚无记录", "value": "3 · 测试主线3"}, stages["facts"])
        self.assertIn({"label": "最后关测试主线81 passNum", "value": "0"}, stages["facts"])
        self.assertEqual(stages["rows"][0], {"title": "01 · 测试主线1", "detail": "服务器通关记录 passNum 3 · 已有通关记录"})
        self.assertIn("前一关已有记录，但本关尚无记录", stages["rows"][2]["detail"])
        self.assertIn("前一关尚无通关记录；内置刷图会阻止启动", stages["rows"][3]["detail"])
        self.assertEqual(stages["structured"]["slot"], 0)
        self.assertEqual(len(stages["structured"]["stages"]), 81)
        text = json.dumps(stages, ensure_ascii=False)
        for secret in ("fixture-private-account", "PRIVATE_ROLE", "STAGE_SECRET", "cookie"):
            self.assertNotIn(secret, text)

    def test_main_stage_status_rejects_invalid_snapshots(self):
        runner = ReadOnlyQueryRunner(self.engine)
        good = [{"mid": mid, "name": f"测试主线{mid}", "passNum": 0} for mid in range(1, 82)]
        self.assertEqual(runner._normalize("main_stage_status", {"slot": 0, "slot_status": 1, "stages": good})["structured"]["slot_status"], 1)
        invalid = [
            {"slot": 0, "stages": good[:79]},
            {"slot": 8, "stages": good},
            {"slot": True, "stages": good},
            {"slot": 0, "stages": list(reversed(good))},
            {"slot": 0, "stages": [dict(good[0], passNum=-1)] + good[1:]},
            {"slot": 0, "stages": [dict(good[0], passNum=True)] + good[1:]},
            {"slot": 0, "stages": [dict(good[0], name="")] + good[1:]},
            {"slot": 0, "stages": [dict(good[0], name="x" * 41)] + good[1:]},
            {"slot": 0, "stages": None},
        ]
        for payload in invalid:
            with self.subTest(payload=str(payload)[:75]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("main_stage_status", payload)

    def test_role_records_are_read_only_and_reject_malformed_slots(self):
        runner = ReadOnlyQueryRunner(self.engine)
        result = runner.run("role_records", "normal-role-records", threading.Event())
        self.assertEqual(result["summary"], "存档 1 当前选中 · 已有角色 2 槽 · 空槽 1 槽 · 其他 2 槽")
        self.assertEqual(len(result["rows"]), 5)
        self.assertEqual(result["rows"][0], {"title": "存档 1 · 已有角色", "detail": "主角色 测试主档 Lv.168 · 本机当前选择的槽位"})
        self.assertEqual(result["rows"][1]["title"], "存档 2 · 空槽")
        self.assertIn("冻结", result["rows"][2]["title"])
        self.assertIn("主角色 测试副档 Lv.30 · 副角色 同行角色 Lv.20", result["rows"][3]["detail"])
        self.assertIn("状态未知", result["rows"][4]["title"])
        self.assertEqual(result["structured"]["active_slot"], 0)
        self.assertEqual(len(result["structured"]["slots"]), 5)
        # Raw fixture index 1 is the second save slot, displayed to players as 2.
        self.assertIn({"label": "空槽位置", "value": "2"}, result["facts"])
        text = json.dumps(result, ensure_ascii=False)
        for secret in ("fixture-private-account", "ROLE_SECRET", "RAW_PRIVATE"):
            self.assertNotIn(secret, text)
        with self.assertRaises(ReadOnlyQueryError):
            runner._normalize("role_records", {"active_slot": 0, "slots": []})

        good = [{"index": 0, "status": 1, "p1": {"name": "甲", "level": 1}, "p2": None}]
        role_result = runner._normalize("role_records", {"active_slot": 0, "slots": good})
        self.assertEqual(role_result["rows"][0]["title"], "存档 1 · 已有角色")
        self.assertEqual(role_result["structured"]["active_slot"], 0)
        # The read-only adapter returns only slots reported by the server;
        # normalization must not invent entries that were not received.
        self.assertEqual([row["index"] for row in role_result["structured"]["slots"]], [0])
        invalid = [
            {"active_slot": 8, "slots": good}, {"active_slot": True, "slots": good},
            {"active_slot": 0, "slots": {}}, {"active_slot": 0, "slots": []},
            {"active_slot": 0, "slots": [dict(good[0], index=i) for i in range(9)]},
            {"active_slot": 0, "slots": [good[0], good[0]]},
            {"active_slot": 0, "slots": [dict(good[0], index=True)]},
            {"active_slot": 0, "slots": [dict(good[0], status="1")]},
            {"active_slot": 0, "slots": [dict(good[0], status=True)]},
            {"active_slot": 0, "slots": [dict(good[0], p1=[])]},
            {"active_slot": 0, "slots": [dict(good[0], p1={"name": "", "level": 1})]},
            {"active_slot": 0, "slots": [dict(good[0], p1={"name": "甲" * 41, "level": 1})]},
            {"active_slot": 0, "slots": [dict(good[0], p1={"name": "甲", "level": -1})]},
            {"active_slot": 0, "slots": [dict(good[0], p1={"name": "甲", "level": True})]},
        ]
        for payload in invalid:
            with self.subTest(payload=str(payload)[:75]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("role_records", payload)

    def test_pet_roster_display_and_strict_validation(self):
        runner = ReadOnlyQueryRunner(self.engine)
        result = runner.run("pet_roster_status", "normal-pet-roster", threading.Event())
        self.assertEqual(result["summary"], "持有 3 只灵宠 · 上阵标记 1 只 · 最高记录战力 青竹熊猫 181,059")
        self.assertEqual(len(result["rows"]), 6)
        self.assertEqual(result["rows"][0], {
            "title": "青竹熊猫 · Lv.97 · 主角色携带 · 已上阵",
            "detail": "战力 181,059 · 性格 勇猛 · 天赋 体质 12（培育 +2） / 根骨 9 / 潜力 7（培育 +1） · 资质 生命 31 / 回血 22 / 攻击 19 / 防御 18",
        })
        self.assertEqual(result["rows"][1]["detail"], "护盔 渊泽护盔 Lv.24 / 护甲 穹电护甲 Lv.31 / 爪套 穹电爪套 Lv.35 / 战靴 渊泽战靴 Lv.24")
        self.assertEqual(result["rows"][2]["title"], "仙树灵花 · Lv.168 · 副角色携带")
        self.assertIn("回血 未知", result["rows"][4]["detail"])
        self.assertEqual(result["rows"][5]["detail"], "护盔 未读取到 / 护甲 未读取到 / 爪套 未读取到 / 战靴 未读取到")
        self.assertIn({"label": "持有灵宠", "value": "3 只"}, result["facts"])
        self.assertIn({"label": "主角色携带", "value": "青竹熊猫"}, result["facts"])
        self.assertIn({"label": "副角色携带", "value": "仙树灵花"}, result["facts"])
        self.assertIn({"label": "最高记录战力", "value": "青竹熊猫 181,059"}, result["facts"])
        self.assertFalse(result["truncated"])
        text = json.dumps(result, ensure_ascii=False)
        for secret in ("PRIVATE_RECORD", "SECRET_PET_EID", "ROSTER_SECRET", "RAW_ROSTER", "fixture-private-account"):
            self.assertNotIn(secret, text)

        good = {"slot": 0, "personalities_loaded": True, "truncated": False, "pets": [{
            "name": "青竹熊猫", "level": 97, "fightPower": 181059, "team": True, "carried": "主角色", "character": "勇猛",
            "talent": [{"label": "体质", "value": 12, "foster": 2}, {"label": "根骨", "value": 9, "foster": 0}, {"label": "潜力", "value": 7, "foster": 1}],
            "quals": [{"label": "生命", "value": 31}, {"label": "回血", "value": 22}, {"label": "攻击", "value": 19}, {"label": "防御", "value": 18}],
            "equipment": [{"slot": "护盔", "name": "渊泽护盔", "level": 24}, {"slot": "护甲", "name": "", "level": None}, {"slot": "爪套", "name": "", "level": None}, {"slot": "战靴", "name": "", "level": None}],
        }]}
        self.assertEqual(runner._normalize("pet_roster_status", dict(copy.deepcopy(good), pets=[], personalities_loaded=False))["summary"], "持有 0 只灵宠 · 暂无可用战力记录")
        invalid = []
        for patch_value in ({"slot": 8}, {"slot": True}, {"pets": {}}, {"personalities_loaded": 1}, {"truncated": True}, {"truncated": 1}):
            invalid.append(dict(copy.deepcopy(good), **patch_value))
        bad = copy.deepcopy(good); bad["pets"] *= 81; invalid.append(bad)
        pet_changes = ({"name": ""}, {"name": "x" * 43}, {"character": ""}, {"team": 1}, {"carried": "别人"}, {"fightPower": True}, {"fightPower": -1}, {"level": -1}, {"level": True}, {"talent": []}, {"talent": [dict(good["pets"][0]["talent"][0], label="体魄")] + good["pets"][0]["talent"][1:]}, {"talent": [dict(good["pets"][0]["talent"][0], value=-1)] + good["pets"][0]["talent"][1:]}, {"talent": [dict(good["pets"][0]["talent"][0], foster=True)] + good["pets"][0]["talent"][1:]}, {"quals": []}, {"equipment": []}, {"equipment": [dict(good["pets"][0]["equipment"][0], slot="护甲")] + good["pets"][0]["equipment"][1:]}, {"equipment": [dict(good["pets"][0]["equipment"][0], name="", level=1)] + good["pets"][0]["equipment"][1:]}, {"equipment": [dict(good["pets"][0]["equipment"][0], name="x" * 43)] + good["pets"][0]["equipment"][1:]})
        for change in pet_changes:
            bad = copy.deepcopy(good); bad["pets"][0].update(change); invalid.append(bad)
        for payload in invalid:
            with self.subTest(payload=str(payload)[:90]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("pet_roster_status", payload)

    def test_activity_calendar_is_local_official_snapshot_and_strictly_validated(self):
        runner = ReadOnlyQueryRunner(self.engine)
        by_id = {item["id"]: item for item in DEFINITIONS}
        self.assertTrue(by_id["activity_calendar"].get("local_only"))
        self.assertFalse(by_id["pet_roster_status"].get("local_only"))
        with patch.object(runner, "_identity", side_effect=AssertionError("local calendar must not read account identity")):
            self.assertEqual(runner._command(by_id["activity_calendar"])[3:], [])
        result = runner.run("activity_calendar", "normal-calendar", threading.Event())
        self.assertEqual(result["summary"], "开放中 1 项 · 即将开始 1 项 · 已过期 1 项 · 非开放星期 1 项 · 无法确认 1 项")
        self.assertEqual([row["title"] for row in result["rows"]], ["开放中 · GM切磋", "今日非开放星期 · 周末在线礼", "尚未开始 · 测试新活动", "无法确认 · 测试未识别活动"])
        self.assertEqual(result["rows"][0]["detail"], "2026-12-01 23:59 → 2026-12-28 23:59（北京时间）")
        self.assertIn("当前处于非开放星期", result["rows"][1]["detail"])
        self.assertIn("无法确认排期", result["rows"][3]["detail"])
        self.assertIn({"label": "当前开放", "value": "1 项"}, result["facts"])
        self.assertIn({"label": "配置收录", "value": "5 项活动窗口"}, result["facts"])
        self.assertIn({"label": "官方配置", "value": "cg1_20261214_1"}, result["facts"])
        self.assertIn({"label": "核对时间", "value": "2026-12-19 22:59（北京时间）"}, result["facts"])
        self.assertNotIn("已过期 · 已结束活动", json.dumps(result, ensure_ascii=False))
        for secret in ("CALENDAR_SECRET", "PRIVATE_ACTIVITY_ROW", "fixture-private-account"):
            self.assertNotIn(secret, json.dumps(result, ensure_ascii=False))

        good = {"observed_at": "2026-12-19T22:59:00+08:00", "source": "cg_config_out_cg1_20261214_1", "activities": [{"key": "RUN_GM", "status": "open", "name": "GM切磋", "start": "2026-12-01T23:59:59+08:00", "end": "2026-12-28T23:59:59+08:00"}]}
        invalid = []
        for patch_value in ({"observed_at": "2026-12-19T22:59:00"}, {"observed_at": "2026-12-19T22:59:00+00:00"}, {"observed_at": "not-a-date"}, {"source": "../secret"}, {"source": None}, {"activities": []}, {"activities": {}}, {"activities": good["activities"] * 65}):
            invalid.append(dict(copy.deepcopy(good), **patch_value))
        row_changes = ({"status": "running"}, {"key": "GM-open"}, {"key": "RUN_X" * 20}, {"name": ""}, {"name": " x"}, {"name": "x" * 61}, {"start": 123}, {"end": ""}, {"start": "2026-12-01T00:00:00Z", "end": "2026-12-02T00:00:00Z"}, {"start": "2026-12-30T00:00:00+08:00", "end": "2026-12-01T00:00:00+08:00"})
        for change in row_changes:
            bad = copy.deepcopy(good); bad["activities"][0].update(change); invalid.append(bad)
        duplicate = copy.deepcopy(good); duplicate["activities"].append(copy.deepcopy(good["activities"][0])); invalid.append(duplicate)
        for payload in invalid:
            with self.subTest(payload=str(payload)[:90]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("activity_calendar", payload)

    def test_pvp_status_separates_server_records_from_missing_fields_and_rejects_invalid(self):
        runner = ReadOnlyQueryRunner(self.engine)
        result = runner.run("pvp_status", "normal-pvp", threading.Event())
        self.assertEqual(result["summary"], "斗神今日任务 2/3 · 灵宠乱斗 青铜散仙3 300 分 · 乱斗币余额 140 · 今日共享计数 7/20")
        self.assertEqual([row["title"] for row in result["rows"]], [
            "斗神大会 · 今日任务", "斗神大会 · 今日乱斗币计数", "斗神大会 · 赛季统计",
            "灵宠乱斗 · 段位与积分", "灵宠乱斗 · 战绩记录", "灵宠乱斗 · 乱斗币",
        ])
        self.assertIn("整理进度 2/3", result["rows"][0]["detail"])
        self.assertIn("共享", result["rows"][1]["detail"])
        self.assertIn("匹配 5 场 · 胜 3 · 负 2 · 逃跑计数 0", result["rows"][2]["detail"])
        self.assertIn("段位 青铜散仙3 · 等级档 1 · 积分 300", result["rows"][3]["detail"])
        self.assertIn("胜 3 场 · 负 6 场 · escape 字段计数 2", result["rows"][4]["detail"])
        self.assertIn("持有余额 140 · 今日已获计数 7/20", result["rows"][5]["detail"])
        for fact in ({"label": "斗神今日任务记录", "value": "2/3"},
                     {"label": "今日共享乱斗币计数", "value": "7/20"},
                     {"label": "灵宠乱斗段位", "value": "青铜散仙3 · 300 分"},
                     {"label": "灵宠乱斗胜/负", "value": "胜 3 / 负 6 · 逃跑计数 2"},
                     {"label": "灵宠乱斗币余额", "value": "140"}):
            self.assertIn(fact, result["facts"])
        self.assertFalse(result["truncated"])
        for secret in ("PRIVATE_PVP_ROLE", "SECRET_OPPONENT", "PVP_SECRET", "RAW_PVP_RECORD", "fixture-private-account"):
            self.assertNotIn(secret, json.dumps(result, ensure_ascii=False))

        good = {"pvp": {"task_found": True, "task_status": 1, "task_progress_reported": False, "task_progress": 0,
                        "daily_earned": None, "daily_limit": 20, "season_present": False, "matches": None, "wins": None, "losses": None, "escape": None},
                "pet": {"grade_name": "青铜散仙3", "level": 1, "score": 300, "wins": None, "losses": None, "escape": None,
                        "daily_earned": None, "daily_limit": 20, "coins": 140}}
        missing = runner._normalize("pvp_status", good)
        self.assertEqual(missing["summary"], "斗神今日任务 进度未返回（状态 1） · 灵宠乱斗 青铜散仙3 300 分 · 乱斗币余额 140 · 今日共享计数未返回")
        self.assertIn({"label": "斗神今日任务记录", "value": "进度未返回（状态 1）"}, missing["facts"])
        self.assertNotIn("0/3", missing["summary"])
        self.assertIn("未返回进度计数", missing["rows"][0]["detail"])
        self.assertIn("不按 0 推定", missing["rows"][1]["detail"])
        self.assertIn("不表示 0 胜 0 负", missing["rows"][2]["detail"])
        self.assertIn("今日已获计数未返回", missing["rows"][5]["detail"])
        absent = copy.deepcopy(good); absent["pet"] = None
        absent["pvp"].update(task_found=False, task_status=None, task_progress=None, task_progress_reported=False)
        no_pet = runner._normalize("pvp_status", absent)
        self.assertIn("斗神今日任务 记录未返回", no_pet["summary"])
        self.assertIn("战绩未返回", no_pet["summary"])
        self.assertIn("不按 0 分、0 胜或未参赛推定", no_pet["rows"][3]["detail"])

        invalid = []
        for patch_value in ({"pvp": None}, {"pet": []}, {"pvp": dict(good["pvp"], task_found=1)},
                            {"pvp": dict(good["pvp"], task_progress_reported=1)}, {"pvp": dict(good["pvp"], season_present=0)},
                            {"pvp": dict(good["pvp"], task_status=True)}, {"pvp": dict(good["pvp"], task_progress=-1)},
                            {"pvp": dict(good["pvp"], task_progress=4)}, {"pvp": dict(good["pvp"], task_progress=True)}):
            invalid.append(dict(copy.deepcopy(good), **patch_value))
        for changes in ({"task_found": False, "task_status": 1}, {"task_found": False, "task_progress": 0},
                        {"task_status": 3, "task_progress_reported": True, "task_progress": 2},
                        {"daily_earned": -1}, {"daily_earned": True}, {"daily_limit": 0}, {"daily_limit": True},
                        {"wins": -1}, {"wins": True}, {"season_present": False, "wins": 3}):
            bad = copy.deepcopy(good); bad["pvp"].update(changes); invalid.append(bad)
        for changes in ({"grade_name": ""}, {"grade_name": " 青铜"}, {"grade_name": "x" * 41}, {"level": 0}, {"level": True},
                        {"score": -1}, {"score": True}, {"wins": -1}, {"coins": True}, {"coins": -1},
                        {"daily_earned": -1}, {"daily_limit": 0}, {"daily_limit": True}):
            bad = copy.deepcopy(good); bad["pet"].update(changes); invalid.append(bad)
        for payload in invalid:
            with self.subTest(payload=str(payload)[:100]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("pvp_status", payload)

    def test_liveness_status_preserves_snapshot_and_rejects_malformed_values(self):
        runner = ReadOnlyQueryRunner(self.engine)
        good = {
            "daily": 150, "weekly": 460, "daily_claimed": ["1", "2"], "weekly_claimed": [],
            "tasks": [{"id": 990001, "name": "每日登录", "point": 10, "status": 3, "current": 1},
                      {"id": 990005, "name": "精英挑战", "point": 15, "status": 2, "current": None},
                      {"id": 990008, "name": "使用点券", "point": 30, "status": 1, "current": 0}],
            "tiers": [{"id": 1, "kind": 0, "need": 30}, {"id": 2, "kind": 0, "need": 60}, {"id": 3, "kind": 0, "need": 90},
                      {"id": 11, "kind": 1, "need": 450}, {"id": 12, "kind": 1, "need": 900}],
            "account": "fixture-private-account", "cookie": "LIVENESS_SECRET", "raw": {"secret": "RAW_LIVENESS_RECORD"},
        }
        result = runner._normalize("liveness_status", good)
        self.assertIn("今日活跃 150 分 · 本周活跃 460 分 · 可领任务 1 项 · 待领里程碑 2 档", result["summary"])
        self.assertIn("精英挑战", result["facts"][4]["value"])
        self.assertIn("今日90分、本周450分", result["facts"][5]["value"])
        self.assertIn("配置活跃点 +15 · 可领取（服务器状态 2）", "\n".join(row["detail"] for row in result["rows"]))
        self.assertIn("本周活跃 450 分档", [row["title"] for row in result["rows"]])
        rendered = json.dumps(result, ensure_ascii=False)
        for secret in ("LIVENESS_SECRET", "fixture-private-account", "PRIVATE_LIVENESS_ROLE", "RAW_LIVENESS_RECORD"):
            self.assertNotIn(secret, rendered)
        invalid = []
        for key, value in (("daily", -1), ("weekly", True), ("daily_claimed", "1"), ("daily_claimed", ["１"]),
                           ("tiers", []), ("tasks", {})):
            bad = copy.deepcopy(good); bad[key] = value; invalid.append(bad)
        for key, value in (("kind", 2), ("need", True), ("id", 0)):
            bad = copy.deepcopy(good); bad["tiers"][0][key] = value; invalid.append(bad)
        for key, value in (("status", 4), ("status", True), ("point", -1), ("name", " "), ("current", -1), ("id", 1.5)):
            bad = copy.deepcopy(good); bad["tasks"][0][key] = value; invalid.append(bad)
        bad = copy.deepcopy(good); bad["tasks"].append(copy.deepcopy(good["tasks"][0])); invalid.append(bad)
        for payload in invalid:
            with self.subTest(payload=str(payload)[:110]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("liveness_status", payload)

    def test_new_queries_bound_lists_and_reject_inconsistent_snapshots(self):
        runner = ReadOnlyQueryRunner(self.engine)
        union = runner._normalize("union_warehouse", {
            "stone": 1, "jade": 2, "buyUsed": 0, "contributionBuyUsed": 0, "sellUsed": 0,
            "rows": [{"name": f"仓库{i}", "stock": 1, "buyCount": 1, "buyMax": 5, "currentCost": 1, "currency": 101026007} for i in range(25)],
            "bag": [{"name": f"材料{i}", "count": 1} for i in range(15)],
        })
        self.assertEqual(len(union["rows"]), 40)
        self.assertIn("仓库24",union["rows"][24]["title"])
        self.assertIn("材料14",union["rows"][-1]["title"])
        self.assertFalse(union["truncated"])
        for query_id, payload in (
            ("fashion_online", {"stored_seconds": 1, "target_seconds": 0, "day": "2026-12-19"}),
            ("fashion_online", {"stored_seconds": -1, "target_seconds": 10, "day": "2026-12-19"}),
            ("union_warehouse", {"stone": 1, "jade": 1, "buyUsed": 0, "contributionBuyUsed": 0, "sellUsed": 0, "rows": {}, "bag": []}),
            ("union_warehouse", {"stone": 1, "jade": 1, "buyUsed": -1, "contributionBuyUsed": 0, "sellUsed": 0, "rows": [], "bag": []}),
        ):
            with self.subTest(query_id=query_id, payload=str(payload)[:45]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize(query_id, payload)


class QueryProcessTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-query-proc-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.engine = make_query_engine(self.data)
        self.bench = Workbench(self.data, engine=self.engine)

    def test_all_readonly_queries_return_in_session_state_without_creating_runs(self):
        self.assertEqual(self.bench.bootstrap()["query"], None)
        expected = {
            "wish_pool": "第 2026-S1 期", "time_crystal": "持有 12 个时光水晶",
            "time_energy_exchange": "当前时光能量 7 · 原版提示无须兑换 6 项 · 周剩余为 0 共 2 项",
            "elite_stone_status": "今日已获取 2/4 · 万能强化石库存 2305 个",
            "pet_collect_status": "可领取 1 档 · 采集中 1 档 · 已领取 1 档 · 空档位 0 档",
            "mail_list": "收件箱共 2 封邮件", "cave_progress": "今日还差 3 次",
            "bag_warehouse": "共 3 项持有物资", "fairy_dispatch": "派遣中 1 档 · 可领取 1 档 · 今日派遣剩 3 次 · 持有 9 只幻兽",
            "fairy_feed": "持有 2 只幻兽", "wash_free": "今日免费洗练剩 8 次",
            "rebirth_trial": "服务器记录第 3 层", "relic_explore": "已解锁 2 / 3 · 已探索 1 / 3 个节点",
            "stove_recipes": "炼丹炉 Lv.4 · 可查看 2 个配方", "material_exchange": "发现 2 种可置换物品 · 共 17 件",
            "fashion_online": "服务器已存本日在线 1200 / 1800 秒", "union_warehouse": "仓库在库 2 种 · 可捐献材料 2 种",
            "main_stage_status": "主线已有通关记录 2/81 关 · 下一处尚无记录：3 · 测试主线3",
            "role_records": "存档 1 当前选中 · 已有角色 2 槽 · 空槽 1 槽 · 其他 2 槽",
            "pet_roster_status": "持有 3 只灵宠 · 上阵标记 1 只 · 最高记录战力 青竹熊猫 181,059",
            "activity_calendar": "开放中 1 项 · 即将开始 1 项 · 已过期 1 项 · 非开放星期 1 项 · 无法确认 1 项",
            "pvp_status": "斗神今日任务 2/3 · 灵宠乱斗 青铜散仙3 300 分 · 乱斗币余额 140 · 今日共享计数 7/20",
            "liveness_status": "今日活跃 150 分 · 本周活跃 460 分 · 可领任务 1 项 · 待领里程碑 2 档",
            "black_market_status": "黑市 2 项 · 灵魂可购 1 项 · 已购 0 项 · 灵魂 2305",
        }
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            for query_id in expected:
                with self.subTest(query=query_id):
                    self.bench.start_query(query_id)
                    state = wait_until(lambda: (lambda q: q if q and q["status"] != "running" else None)(self.bench.bootstrap()["query"]))
                    self.assertEqual(state["status"], "done")
                    self.assertEqual(state["mode"], "legacy_read_only")
                    self.assertIn(expected[query_id], state["summary"])
                    self.assertIsNotNone(state["ended_at"])
                    self.assertIn("truncated", state)
                    self.assertFalse(state["truncated"])
                    if query_id == "black_market_status":
                        self.assertEqual(len(state["market"]["offers"]), 2)
                        self.assertTrue(state["market"]["free_known"])
                        self.assertEqual(state["market"]["bag_limits"], {"材料": 84, "消耗品": 25})
                    boot = self.bench.bootstrap()
                    self.assertEqual(boot["runs"], [])
                    self.assertIsNone(boot["active_run"])
                    self.assertIsNone(self.bench._query_ctx)
            self.bench.clear_logs()
            self.assertIn("只读", "\n".join(entry["message"] for entry in self.bench.bootstrap()["logs"]) or "只读")
        self.assertEqual(len(actions(self.engine)), 24)

    def test_failed_child_output_never_reaches_ui_or_logs(self):
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "noise_fail"}):
            self.bench.start_query("mail_list")
            state = wait_until(lambda: (lambda q: q if q and q["status"] != "running" else None)(self.bench.bootstrap()["query"]))
        self.assertEqual(state["status"], "failed")
        self.assertIn("退出码 7", state["message"])
        self.assertEqual(state["rows"], [])
        everything = json.dumps(self.bench.bootstrap(), ensure_ascii=False)
        for secret in ("TOP_SECRET_COOKIE", "abc123", "hunter2", "fixture noise"):
            self.assertNotIn(secret, everything)
        self.assertIsNone(self.bench._query_ctx)

    def test_stop_terminates_owned_process_and_prevents_a_task_start(self):
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "sleep"}):
            self.bench.start_query("wish_pool")
            wait_until(lambda: actions(self.engine))
            with self.assertRaisesRegex(ConflictError, "只读查询"):
                self.bench.start_run()
            with self.assertRaisesRegex(ConflictError, "只读查询"):
                self.bench.start_query("mail_list")
            stopped = self.bench.stop_query()
            self.assertEqual(stopped["query"]["status"], "stopped")
            self.assertIn("已手动停止", stopped["query"]["summary"])
            self.assertIsNone(self.bench._query_ctx)
            self.assertEqual(self.bench.query_runner._processes, {})
            time.sleep(0.15)  # A late child event must not overwrite the stopped result.
            self.assertEqual(self.bench.bootstrap()["query"]["status"], "stopped")
            self.assertEqual(self.bench.stop_query()["query"]["status"], "stopped")

    def test_timeout_and_unknown_query_are_bounded_failures(self):
        runner = ReadOnlyQueryRunner(self.engine, timeout=1.0)
        started = time.monotonic()
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "timeout"}):
            with self.assertRaisesRegex(ReadOnlyQueryError, "超时"):
                runner.run("time_crystal", "timeout-probe", threading.Event())
        self.assertLess(time.monotonic() - started, 6.0)
        self.assertEqual(runner._processes, {})
        with self.assertRaisesRegex(ValidationError, "未知"):
            self.bench.start_query("../../run")
        self.assertIsNone(self.bench.bootstrap()["query"])
        with self.engine.app_dir.joinpath("mail_center.py").open("w") as stream:
            stream.write("pass\n")
        self.engine.app_dir.joinpath("mail_center.py").unlink()
        with self.assertRaisesRegex(EngineNotReady, "缺少查询脚本"):
            self.bench.start_query("mail_list")


    def test_fairy_dispatch_status_is_bounded_and_rejects_malformed_states(self):
        runner = ReadOnlyQueryRunner(self.engine)
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            result = runner.run("fairy_dispatch", "dispatch-normal", threading.Event())
            self.assertEqual(result["summary"], "派遣中 1 档 · 可领取 1 档 · 今日派遣剩 3 次 · 持有 9 只幻兽")
            self.assertEqual(len(result["rows"]), 3)
            self.assertEqual(result["rows"][1]["title"], "档位 2 · 可领取")
            self.assertIn("守护魔童（1 阶）", result["rows"][1]["detail"])
            self.assertIn("地浊气 ×10", result["rows"][1]["detail"])
            self.assertIn("查询时剩余 1 小时 2 分 3 秒", result["rows"][2]["detail"])
            self.assertFalse(result["truncated"])
            serialized = json.dumps(result, ensure_ascii=False)
            for secret in ("PRIVATE_REASON", "SECRET_FIRST", "SECRET_ASSIGNED", "DISPATCH_SECRET", "PRIVATE_RECORD"):
                self.assertNotIn(secret, serialized)
            self.assertEqual(actions(self.engine)[-1], {"script": "lanyue_fairy_dispatch_status", "argv": []})
        for bad in ({}, {"slots": "bad"}, {"slots": [], "quota": {}, "help": {}},
                    {"slots": [], "quota": {"refreshFreeUsed": 1}, "help": {"stallNum": 0}}):
            with self.subTest(bad=str(bad)[:50]), self.assertRaises(ReadOnlyQueryError):
                runner._normalize("fairy_dispatch", bad)


class QueryHttpTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix="lanyue-query-http-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        engine = make_query_engine(self.data)
        self.server = create_server(host="127.0.0.1", port=0, data_dir=self.data, pace_seconds={"fast": 0.01}, engine=engine)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def call(self, path, method="GET", body=None):
        raw = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=raw, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=4) as reply:
                return reply.status, json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_http_query_roundtrip_and_validation(self):
        code, bad = self.call("/api/queries", "POST", {"id": "not-supported"})
        self.assertEqual(code, 400)
        self.assertEqual(bad["error"]["code"], "validation_error")
        with patch.dict(os.environ, {"LANYUE_TEST_QUERY_MODE": "normal"}):
            code, started = self.call("/api/queries", "POST", {"id": "time_crystal"})
            self.assertEqual(code, 200)
            self.assertIn(started["query"]["status"], {"running", "done"})
            state = wait_until(lambda: (lambda q: q if q and q["status"] == "done" else None)(self.call("/api/bootstrap")[1]["query"]))
            self.assertIn("持有 12 个时光水晶", state["summary"])
            self.assertEqual(self.call("/api/queries/stop", "POST", {})[0], 200)
            self.assertEqual(self.call("/api/queries", "POST", {"id": 3})[0], 400)


if __name__ == "__main__":
    unittest.main()
