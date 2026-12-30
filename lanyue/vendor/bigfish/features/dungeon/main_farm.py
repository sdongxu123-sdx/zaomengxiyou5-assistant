"""Main-story farming from the toolbox's dedicated 一键刷图 page."""

import argparse
import json
import random
import time
from collections import Counter
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import daily_auto as da
import item_labels
import main_progress
from game_config import table as config_table
from pypomelo.flow import GameLoginFlow
from pypomelo.login4399 import fetch_game_token
from runtime_paths import static_table
from session import PROTO_CACHE_FILE

import attach

ROUTES = json.loads(Path(static_table("main_boss_routes.json")).read_text(encoding="utf-8"))
STAGES = {int(row["mid"]): row["name"] for row in
          json.loads(Path(static_table("main_custom_stages.json")).read_text(encoding="utf-8"))}

MAX_TIMES = 25      # 一批最多刷多少次
SAFE_SECONDS = 10   # 低于此等待时间会提示封号风险
# 回复道具（萝卜、蟠桃、蓝瓶、蓝壶）：可拾取，但不计入道具汇总
SUPPLY_IDS = ("101014001", "101014002", "101014003", "101014004")


def use_slot(slot):
    """按命令行传入的槽位覆盖环境值，避免账号文件/打包资源里的旧 record_index 决定刷哪个存档。"""
    if slot is None:
        return
    if int(slot) != da.RECORD_INDEX:
        print("[一键刷图] 槽位以界面选择为准：%d（环境/账号文件原为 %d）"
              % (int(slot), da.RECORD_INDEX), flush=True)
    da.RECORD_INDEX = int(slot)


def _response(flow, route, payload):
    result = flow.request(route, payload)
    if not isinstance(result, dict) or result.get("error") or result.get("code") != 200:
        error = result.get("error") if isinstance(result, dict) else str(result)
        raise RuntimeError("%s: %s" % (route, error or result))
    return result


def _connect():
    flow = attach.resident_flow(da.UID)
    if flow is not None:
        print("[*] 复用已挂连接", flush=True)
        return flow
    token = fetch_game_token(da.UID, da.USERNAME, da.COOKIES)
    last_error = None
    for ip in da.GATE_IPS:
        flow = GameLoginFlow(uid=da.UID, token=token, proto_cache_path=PROTO_CACHE_FILE)
        try:
            host, port = flow.query_entry(ip, da.PORT)
            auth = flow.auth(host, port)
            if not isinstance(auth, dict) or auth.get("error") or auth.get("code") != 200:
                raise RuntimeError("账号验证失败: %s" % auth)
            return flow
        except Exception as exc:
            last_error = exc
            flow.disconnect()
    raise RuntimeError("无法连接游戏服: %s" % last_error)


def _slot_status(flow):
    result = _response(flow, "connector.roleHandler.getUserInfo", {})
    rows = (result.get("user") or result).get("records") or []
    return next((row for row in rows if row.get("index") == da.RECORD_INDEX), None)


def _entry(flow):
    result = _response(flow, "connector.entryHandler.entry", {
        "index": da.RECORD_INDEX, "userAgent": flow.user_agent})
    info = result.get("info")
    if not isinstance(info, dict):
        raise RuntimeError("服务器没有返回存档数据")
    return info


def _stage(info, mid):
    return (info.get("dungeon") or {}).get(str(mid)) or {}


def _create(flow, mid):
    client_rnd = random.randint(0, 9999)
    result = _response(flow, "scene.copyHandler.createSinglePlayerCopy", {
        "mid": mid, "rnd": client_rnd})
    if result.get("rnd") is None:
        raise RuntimeError("副本 %s 未返回结算随机数" % mid)
    return client_rnd, result


def _pickup_all(flow, created, client_rnd, loot="all", pickup_supplies=True):
    drops = created.get("drops") or []
    gained = Counter()
    skipped = Counter()
    slots = 0
    picked = 0
    exp_slots = 0
    server_rnd = int(created["rnd"])
    for ordinal, drop in enumerate(drops):
        if not isinstance(drop, dict):
            raise RuntimeError("掉落数据格式错误")
        # 原客户端对经验仅本地显示；其余掉落通过 syncDropInfo 入包。
        if drop.get("type") == "exp":
            exp_slots += 1
            continue
        sub_type = str(drop.get("subType"))
        is_supply = drop.get("type") == "item" and sub_type in SUPPLY_IDS
        # 经验/灵魂/宠物经验、回复道具都不计入道具格
        is_item_slot = drop.get("type") not in ("coin", "petAttr") and not is_supply
        if is_item_slot:
            slots += 1
        if not pickup_supplies and is_supply:
            continue
        if loot == "currency" and not (
            (drop.get("type") == "coin" and drop.get("subType") in ("exp", "spirit"))
            or (drop.get("type") == "petAttr" and drop.get("subType") == "petEXP")
        ):
            continue
        drop_index = int(drop.get("dropIndex", ordinal))
        salt = random.randint(1, 10000)
        result = flow.request("scene.copyHandler.syncDropInfo", {
            "index": (drop_index + salt) ^ (server_rnd ^ client_rnd),
            "key": salt ^ client_rnd})
        if not isinstance(result, dict) or result.get("error") or result.get("code") != 200:
            error = result.get("error") if isinstance(result, dict) else str(result)
            if error and "背包空间不足" in str(error):
                skipped[(str(drop.get("type")), sub_type)] += 1
                continue
            raise RuntimeError("掉落拾取失败 (%s): %s" % (drop_index, error or result))
        if is_item_slot:
            picked += 1
            # 道具数量以地面掉落单据的 count 为准；syncDropInfo 的 give 会夹带回复道具，数量也对不上
            gained[(str(drop.get("type")), sub_type)] += int(drop.get("count") or 1)
            continue
        for item in result.get("give") or []:
            if isinstance(item, dict) and item.get("type") in ("coin", "petAttr"):
                gained[(item.get("type"), str(item.get("subType")))] += int(item.get("count") or 0)
    return slots, picked, exp_slots, gained, skipped


def _finish(flow, created, client_rnd, win, mid=None):
    payload = {"win": int(win), "rnd": int(created["rnd"]) ^ client_rnd,
               "star": 3 if win else 0}
    if win:
        # 7 = 通关1|限时2|血量4；界面按 starInfo 位掩码亮星，缺了会被记成 0 星
        payload["starInfo"] = 7
        if mid:
            payload.update(da.combat_stats(mid, drops=created.get("drops")))
    return _response(flow, "scene.copyHandler.finishSingleCopy", payload)


def _target(mid, loot):
    if loot in ("small", "currency"):
        return None
    route = ROUTES.get(str(mid)) or {}
    key = "hidden" if loot == "hidden" else "normal"
    if key not in route:
        label = "隐藏饰品 Boss" if key == "hidden" else "普通 Boss"
        raise ValueError("%s 没有配置%s房间" % (STAGES[mid], label))
    return int(route[key])


def _via_rooms(mid):
    """进 Boss 房前必经的中间房（48 关：主图→地宫 1057→Boss 1058）。

    服务器按 comefromId 校验进入来源，跳过中间房直接进 Boss 房会被判「非法进入关卡」。
    只在要进 Boss 房时走；仅小材料/仅经验模式不进 Boss 房，也就不走这里。
    """
    route = ROUTES.get(str(mid)) or {}
    dungeon = config_table("Dungeon") or {}
    rooms = []
    for room in route.get("via") or []:
        row = dungeon.get(str(room)) or {}
        rooms.append((int(room), str(row.get("name") or ("第%d房" % int(room)))))
    return rooms


def _loot_parts(gained):
    """拾取结果拆成「道具」和「经验/灵魂」两栏：货币类数量动辄上万，与道具混排会让人以为掉了一大包道具。"""
    goods, money = [], []
    for (typ, sub), amount in sorted(gained.items()):
        text = "%s×%s" % (item_labels.drop_label(sub), amount)
        (money if typ in ("coin", "petAttr") else goods).append(text)
    return "、".join(goods) or "无道具", "、".join(money) or "无"


def _emit_state(info):
    """把已读到的存档进度回传界面：界面按「已通关 + 3」截取关卡列表，不再多发一条请求。"""
    try:
        payload = main_progress.state(info, da.RECORD_INDEX)
    except Exception:
        return
    print("__FM_STATE__" + json.dumps(payload, ensure_ascii=False), flush=True)


def run(mids, times, progress, loot, base_seconds, boss_seconds, round_seconds, pickup_supplies=True):
    mids = [int(mid) for mid in mids]
    if not mids:
        raise ValueError("请至少选择一关")
    for mid in mids:
        if mid not in STAGES:
            raise ValueError("无效主线关卡: %s" % mid)
    if not 1 <= times <= MAX_TIMES:
        raise ValueError("每批次数须为 1–%d" % MAX_TIMES)
    if progress not in ("increase", "keep") or loot not in ("small", "boss", "hidden", "currency"):
        raise ValueError("无效模式")
    if min(base_seconds, boss_seconds, round_seconds) < 0:
        raise ValueError("等待时间不能为负数")
    if min(base_seconds, boss_seconds, round_seconds) < SAFE_SECONDS:
        print("[一键刷图] 提示：等待时间低于 %d 秒，请求过快有封号风险，不建议这样设置"
              % SAFE_SECONDS, flush=True)
    # 每关的 Boss 房配置先验完：选了三关、跑到第三关才发现没有隐藏房，前面就白打了
    targets = {mid: _target(mid, loot) for mid in mids}
    flow = _connect()
    info = None
    try:
        slot = _slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        info = _entry(flow)
        for order, mid in enumerate(mids, 1):
            stage_label = "第%d/%d关 " % (order, len(mids)) if len(mids) > 1 else ""
            # 解锁校验逐关现算：上一关本次刚通关时，下一关在这之后才成立
            if mid == 64 and progress == "increase" and not main_progress.pass_num(info, 64):
                raise RuntimeError("穹顶宫首次通关曾在测试槽触发封禁，已阻止自动首次通关")
            if mid > 1 and not main_progress.pass_num(info, mid - 1):
                raise RuntimeError("前一主线关尚未通关，当前关卡未确认解锁（槽%d · 第%d关 %s 未通关）"
                                   % (da.RECORD_INDEX, mid - 1, STAGES.get(mid - 1, "?")))
            target = targets[mid]
            via_rooms = _via_rooms(mid) if target is not None else []
            was_cleared = main_progress.pass_num(info, mid) > 0
            print("[一键刷图] %s槽%d · %s(%d) · %d次 · %s · %s" %
                  (stage_label, da.RECORD_INDEX, STAGES[mid], mid, times,
                   "通关计数增加" if progress == "increase" else "失败结算不增加",
                   {"small": "小材料", "boss": "小材料+普通Boss",
                    "hidden": "小材料+隐藏Boss", "currency": "角色/宠物经验和灵魂"}[loot]),
                  flush=True)
            for attempt in range(1, times + 1):
                before = int(_stage(info, mid).get("passNum") or 0)
                info_before_spirit = info.get("spirit")
                info_before_exp = (info.get("p1") or {}).get("exp")
                base_rnd, base = _create(flow, mid)
                active = (base, base_rnd)
                try:
                    base_slots, base_picked, base_exp, base_give, base_skipped = _pickup_all(
                        flow, base, base_rnd,
                        "currency" if loot == "currency" else "all",
                        pickup_supplies=pickup_supplies)
                    time.sleep(base_seconds)
                    boss_slots = boss_picked = boss_exp = 0
                    boss_give, boss_skipped = Counter(), Counter()
                    via_slots = via_picked = 0
                    via_give, via_skipped = Counter(), Counter()
                    if target is not None:
                        # 必经中间房逐间进、全捡（48 关地宫），来源对上才进得了 Boss 房
                        for via_mid, _via_name in via_rooms:
                            via_rnd, via_copy = _create(flow, via_mid)
                            active = (via_copy, via_rnd)
                            v_slots, v_picked, _v_exp, v_give, v_skipped = _pickup_all(
                                flow, via_copy, via_rnd, pickup_supplies=pickup_supplies)
                            via_slots += v_slots
                            via_picked += v_picked
                            via_give += v_give
                            via_skipped += v_skipped
                            time.sleep(base_seconds)
                        boss_rnd, boss = _create(flow, target)
                        active = (boss, boss_rnd)
                        boss_slots, boss_picked, boss_exp, boss_give, boss_skipped = _pickup_all(
                            flow, boss, boss_rnd, pickup_supplies=pickup_supplies)
                        time.sleep(boss_seconds)
                    _finish(flow, *active, win=(progress == "increase"),
                            mid=target if target is not None else mid)
                    active = None
                except Exception:
                    if active is not None:
                        try:
                            _finish(flow, *active, win=False)
                        except Exception as cleanup_error:
                            print("[一键刷图] 关闭当前副本失败：%s" % cleanup_error, flush=True)
                    raise
                info = _entry(flow)
                after = int(_stage(info, mid).get("passNum") or 0)
                if progress == "increase" and after <= before:
                    raise RuntimeError("第%d次结算后通关次数未增加 (%d→%d)" % (attempt, before, after))
                if progress == "keep" and after != before:
                    raise RuntimeError("第%d次失败结算后通关次数意外变化 (%d→%d)" % (attempt, before, after))
                gained = base_give + via_give + boss_give
                goods, money = _loot_parts(gained)
                if loot == "currency":
                    print("[一键刷图] 实际灵魂 %s→%s；经验 %s→%s" %
                          (info_before_spirit, info.get("spirit"), info_before_exp,
                           (info.get("p1") or {}).get("exp")), flush=True)
                ground = "主图道具%d格·入包%d格" % (base_slots, base_picked)
                if via_rooms:
                    ground += "；%s道具%d格·入包%d格" % (
                        "、".join(name for _, name in via_rooms), via_slots, via_picked)
                if target is not None:
                    ground += "；Boss房道具%d格·入包%d格" % (boss_slots, boss_picked)
                print("[一键刷图] %s%d/%d 完成：%s；passNum %d→%d；道具 %s；经验/灵魂 %s" %
                      (stage_label, attempt, times, ground, before, after, goods, money), flush=True)
                skipped = base_skipped + via_skipped + boss_skipped
                if skipped:
                    print("[一键刷图] 背包空间不足，%d件掉落未入包：%s" %
                          (sum(skipped.values()), ", ".join(
                              "%s×%d" % (item_labels.drop_label(sub), amount)
                              for (_, sub), amount in sorted(skipped.items()))), flush=True)
                # 未通关的关打穿一次就够：剩下几次留给下一关，免得在已通关的同一关上空转
                if not was_cleared and progress == "increase" and after > 0:
                    remaining = times - attempt
                    if remaining > 0:
                        print("[一键刷图] %s%s 首次通关，跳过剩余 %d 次，接着打下一关" %
                              (stage_label, STAGES[mid], remaining), flush=True)
                    break
                if attempt % 5 == 0:
                    status = _slot_status(flow)
                    if not status or status.get("status") != 1:
                        raise RuntimeError("服务器显示存档状态异常，已停止")
                if attempt < times:
                    time.sleep(round_seconds)
        print("[一键刷图] 本批完成", flush=True)
    finally:
        # 中途停下也把已读到的进度回传，界面按最新的已通关数截取列表
        if info is not None:
            _emit_state(info)
        flow.disconnect()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mids", required=True,
                        help="主线关卡 mid，逗号分隔；按给定顺序逐关刷，每关各刷 --times 次")
    parser.add_argument("--slot", type=int, choices=range(8), default=None,
                        help="存档槽位(0-7)；不传则用环境/账号文件里的槽位")
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--progress", choices=("increase", "keep"), default="keep")
    parser.add_argument("--loot", choices=("small", "boss", "hidden", "currency"), default="small")
    parser.add_argument("--base-seconds", type=float, default=SAFE_SECONDS)
    parser.add_argument("--boss-seconds", type=float, default=SAFE_SECONDS)
    parser.add_argument("--round-seconds", type=float, default=SAFE_SECONDS)
    parser.add_argument("--skip-supplies", action="store_true", help="不领取萝卜、蟠桃、蓝瓶、蓝壶")
    args = parser.parse_args()
    try:
        mids = [int(part) for part in args.mids.split(",") if part.strip()]
    except ValueError:
        parser.error("--mids 需要逗号分隔的关卡编号，如 12,13")
    use_slot(args.slot)
    run(mids, args.times, args.progress, args.loot,
        args.base_seconds, args.boss_seconds, args.round_seconds, not args.skip_supplies)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("[一键刷图] 已停止：%s" % exc, flush=True)
        raise SystemExit(1)
