"""Main-story farming from the toolbox's dedicated 一键刷图 page."""

import argparse
import json
import random
import threading
import time
from collections import Counter
from pathlib import Path

import daily_auto as da
from pypomelo.flow import GameLoginFlow
from pypomelo.login4399 import fetch_game_token
from lanyue_first_clear import ensure_win_settlement_allowed, stage_state
from lanyue_main_first_clear import (
    CONFIRMED, LABELS as FIRST_CLEAR_LABELS, SKIPPED,
    call_create, call_finish, run_first_clear,
)


HERE = Path(__file__).parent
from lanyue_main_catalog import load_catalog
_STAGE_ROWS, ROUTES = load_catalog(HERE)
STAGES = {int(row["mid"]): row["name"] for row in _STAGE_ROWS}
_DUNGEON = None


def dungeon_config():
    """惰性读取 Dungeon.json，避免缺配置时连模块都无法导入。"""
    global _DUNGEON
    if _DUNGEON is None:
        from game_version import config_table_path
        _DUNGEON = json.loads(config_table_path("Dungeon").read_text(encoding="utf-8"))
    return _DUNGEON


def _response(flow, route, payload):
    result = flow.request(route, payload)
    if not isinstance(result, dict) or result.get("error") or result.get("code") != 200:
        error = result.get("error") if isinstance(result, dict) else str(result)
        raise RuntimeError("%s: %s" % (route, error or result))
    return result


def _connect():
    token = fetch_game_token(da.UID, da.USERNAME, da.COOKIES)
    last_error = None
    for ip in da.GATE_IPS:
        flow = GameLoginFlow(uid=da.UID, token=token)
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


def pickup_tables():
    import game_version
    import re
    folder=game_version.latest_config_folder()
    names={}
    events={"101005001"}
    if folder:
        for name in ("Prop","Drop_activity","Drop_actWeek"):
            path=folder/(name+".json")
            if not path.is_file():
                continue
            rows=json.loads(path.read_text(encoding="utf-8-sig"))
            for key,row in rows.items():
                if name=="Prop":
                    names[str(key)]=row.get("name") or str(key)
                    if "活动道具" in str(row.get("describe","")):
                        events.add(str(key))
                else:
                    events.update(re.findall(r"(?<![0-9])[0-9]{9}(?![0-9])",str(row.get("itemId",""))))
    return names,events


def wants_drop(rule,drop,events):
    kind,sub=drop.get("type"),str(drop.get("subType"))
    if kind=="exp":return False
    if kind=="coin" and sub=="exp":return rule["hero"]
    if kind=="petAttr" and sub=="petEXP":return rule["pet"]
    if kind=="coin" and sub=="spirit":return rule["spirit"]
    if not rule["drops"]:return False
    if rule["mode"]=="all":return True
    return kind=="item" and sub in (events if rule["mode"]=="event" else rule["ids"])


def _pickup_all(flow, created, client_rnd, loot="all", pickup_supplies=True,rule=None,events=()):
    drops = created.get("drops") or []
    gained = Counter()
    skipped = Counter()
    server_rnd = int(created["rnd"])
    from supply_filter import before
    jobs = []
    for ordinal, drop in enumerate(drops):
        if not isinstance(drop, dict):
            raise RuntimeError("掉落数据格式错误")
        # 原客户端对经验仅本地显示；其余掉落通过 syncDropInfo 入包。
        if drop.get("type") == "exp":
            continue
        if not pickup_supplies and drop.get("type") == "item" and str(drop.get("subType")) in (
                "101014001", "101014002", "101014003", "101014004"):
            continue
        if rule and not wants_drop(rule,drop,events):continue
        if loot == "spiritPet" and not (
                (drop.get("type") == "coin" and drop.get("subType") == "spirit")
                or (drop.get("type") == "petAttr" and drop.get("subType") == "petEXP")):
            continue
        if loot == "currency" and not (
            (drop.get("type") == "coin" and drop.get("subType") in ("exp", "spirit"))
            or (drop.get("type") == "petAttr" and drop.get("subType") == "petEXP")
        ):
            continue
        drop_index = int(drop.get("dropIndex", ordinal))
        salt = random.randint(1, 10000)
        data = {"index": (drop_index + salt) ^ (server_rnd ^ client_rnd),
                "key": salt ^ client_rnd}
        if before(flow, "scene.copyHandler.syncDropInfo", data) is not None:
            continue
        jobs.append((drop_index, data, (str(drop.get("type")), str(drop.get("subType")))))
    # 流水线拾取：官方客户端逐条排队，服务端实测可并发处理同一副本的多个请求。
    replies = {}
    lock = threading.Lock()
    for start in range(0, len(jobs), 50):
        chunk = jobs[start:start + 50]
        state = {"left": len(chunk)}
        ready = threading.Event()

        def callback(body, key, state=state, ready=ready):
            replies[key] = body
            with lock:
                state["left"] -= 1
                if state["left"] == 0:
                    ready.set()

        for offset, (_, data, _) in enumerate(chunk):
            flow.game.request("scene.copyHandler.syncDropInfo", data,
                              lambda body, key=start + offset: callback(body, key))
        if not ready.wait(15):
            raise TimeoutError("掉落拾取回包超时")
    for key, (drop_index, _, kind) in enumerate(jobs):
        result = replies.get(key)
        if not isinstance(result, dict) or result.get("error") or result.get("code") != 200:
            error = result.get("error") if isinstance(result, dict) else str(result)
            if error and "背包空间不足" in str(error):
                skipped[kind] += 1
                continue
            raise RuntimeError("掉落拾取失败 (%s): %s" % (drop_index, error or result))
        for item in result.get("give") or []:
            if isinstance(item, dict) and item.get("type") in ("item", "equipment", "coin", "petAttr"):
                gained[(item.get("type"), str(item.get("subType")))] += int(item.get("count") or 0)
    return len(drops), gained, skipped


def _finish(flow, created, client_rnd, win):
    payload = {"win": int(win), "rnd": int(created["rnd"]) ^ client_rnd,
               "star": 3 if win else 0}
    if win:
        # 不传 starInfo 会被服务器按 0 星评价覆盖，主线关卡界面显示 0 星
        payload.update({"starInfo": 7, "sceneBuffScore": 0, "maxCombo": 0,
                        "killMonsterCnt": 0, "useMagicWeaponCnt": 0, "useBossCardCnt": 0})
    return _response(flow, "scene.copyHandler.finishSingleCopy", payload)


def _target(mid, loot):
    if loot in ("small", "currency", "spiritPet"):
        return None
    route = ROUTES.get(str(mid)) or {}
    key = "hidden" if loot == "hidden" else "normal"
    if key not in route:
        label = "隐藏饰品 Boss" if key == "hidden" else "普通 Boss"
        raise ValueError("%s 没有配置%s房间" % (STAGES[mid], label))
    value = route[key]
    return [int(x) for x in (value if isinstance(value, list) else [value])]


def run(mid, times, progress, loot, base_seconds, boss_seconds, round_seconds, pickup_supplies=True, pickup=None,
        first_clear=False, sync_attempts=3, sync_interval=1.5):
    names,events=pickup_tables()
    if mid not in STAGES:
        raise ValueError("无效主线关卡: %s" % mid)
    if first_clear:
        # 首通 1 场单独计数；times 是首通确认后的重复场数，可为 0（只首通）。
        if type(times) is not int or not 0 <= times <= 2_147_483_647:
            raise ValueError("首通后重复次数须为非负整数")
        if progress != "increase":
            raise ValueError("首次挑战按通关结算执行")
        if type(sync_attempts) is not int or not 1 <= sync_attempts <= 10:
            raise ValueError("同步复查次数须为 1 至 10")
        if isinstance(sync_interval, bool) or not isinstance(sync_interval, (int, float)) or not 0 <= float(sync_interval) <= 60:
            raise ValueError("同步复查间隔须在 0 至 60 秒")
    elif type(times) is not int or not 1 <= times <= 2_147_483_647:
        raise ValueError("计划次数须为正整数")
    if progress not in ("increase", "keep") or loot not in ("small", "boss", "hidden", "currency", "spiritPet"):
        raise ValueError("无效模式")
    if min(base_seconds, boss_seconds, round_seconds) < 0:
        raise ValueError("等待时间不能为负数")
    target = _target(mid, loot)
    pick_mode = loot if not pickup and loot in ("currency", "spiritPet") else "all"
    flow = _connect()
    try:
        slot = _slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        info = _entry(flow)
        if first_clear:
            # 显式首次挑战：真实创建副本 → 等待挑战时长 → 提交胜利结算 → 回读同一存档。
            def _notify(state, text):
                print("[首通] %s：%s" % (FIRST_CLEAR_LABELS.get(state, state), text), flush=True)

            def _pick_room(room, created, client_rnd):
                if room == mid and pickup and not pickup["base"]:
                    return
                _pickup_all(flow, created, client_rnd, pick_mode,
                            pickup_supplies=pickup_supplies, rule=pickup, events=events)

            outcome = run_first_clear(
                flow, mid, stage_name=STAGES.get(mid, str(mid)),
                entry=lambda: _entry(flow),
                create=lambda room: call_create(flow, room),
                finish=lambda created, client_rnd, win: call_finish(flow, created, client_rnd, win),
                pick=_pick_room, target_rooms=target or (),
                base_seconds=base_seconds, boss_seconds=boss_seconds,
                sync_attempts=sync_attempts, sync_interval=float(sync_interval),
                protected=(), notify=_notify)
            if outcome["state"] not in (CONFIRMED, SKIPPED):
                raise RuntimeError("首次挑战未确认（%s）：%s；未继续重复挑战"
                                   % (outcome["label"], outcome["reason"]))
            info = _entry(flow)
        else:
            # 普通重复刷图：无记录关卡不得用 win=1 的预设结算冒充首通。
            ensure_win_settlement_allowed(progress, stage_state(info.get("dungeon"), mid), mid)
        if (first_clear or times > 0) and mid > 1 and not int(_stage(info, mid - 1).get("passNum") or 0):
            raise RuntimeError("前一主线关尚未通关，当前关卡未确认解锁")
        plan = ("首通 1 场 + 重复 %d 场" % times) if first_clear else (
            "通关计数增加" if progress == "increase" else "失败结算不增加")
        print("[一键刷图] 槽%d · %s(%d) · %s · %s" %
              (da.RECORD_INDEX, STAGES[mid], mid, plan,
               {"small": "小材料", "boss": "小材料+普通Boss",
                "hidden": "小材料+隐藏Boss", "currency": "角色/宠物经验和灵魂",
                "spiritPet": "灵魂+宠物经验"}[loot]), flush=True)
        for attempt in range(1, times + 1):
            # 每一轮重复前都重新确认该关已有通关记录，避免状态回退后仍提交胜利结算。
            ensure_win_settlement_allowed(progress, stage_state(info.get("dungeon"), mid), mid)
            before = int(_stage(info, mid).get("passNum") or 0)
            info_before_spirit = info.get("spirit")
            info_before_exp = (info.get("p1") or {}).get("exp")
            base_rnd, base = _create(flow, mid)
            active = (base, base_rnd)
            try:
                if pickup and not pickup["base"]:
                    base_count,base_give,base_skipped=0,Counter(),Counter()
                else:
                    base_count,base_give,base_skipped=_pickup_all(flow,base,base_rnd,pick_mode,pickup_supplies,pickup,events)
                time.sleep(base_seconds)
                boss_count, boss_give, boss_skipped = 0, Counter(), Counter()
                for room in target or []:
                    boss_rnd, boss = _create(flow, room)
                    active = (boss, boss_rnd)
                    cnt, give, skipped = _pickup_all(flow, boss, boss_rnd,
                                                     pickup_supplies=pickup_supplies,rule=pickup,events=events)
                    boss_count += cnt
                    boss_give += give
                    boss_skipped += skipped
                    time.sleep(boss_seconds)
                _finish(flow, *active, win=(progress == "increase"))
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
                last_room = target[-1] if target else mid
                settles = int((dungeon_config().get(str(last_room)) or {}).get("finishBId") or 0)
                if settles:
                    raise RuntimeError("第%d次结算后通关次数未增加 (%d→%d)" % (attempt, before, after))
                print("[一键刷图] %s 的 finishBId=0，官方也不记主线通关，本次仅结算掉落" % last_room, flush=True)
            if progress == "keep" and after != before:
                raise RuntimeError("第%d次失败结算后通关次数意外变化 (%d→%d)" % (attempt, before, after))
            gained = base_give + boss_give
            labels={"spirit":"灵魂","exp":"人物经验","petEXP":"宠物经验"}
            items = "、".join("%s × %d" % (names.get(sub,labels.get(sub,kind+":"+sub)), amount)
                              for (kind, sub), amount in sorted(gained.items())) or "无道具"
            if loot in ("currency", "spiritPet"):
                print("[一键刷图] 实际灵魂 %s→%s；经验 %s→%s" %
                      (info_before_spirit, info.get("spirit"), info_before_exp,
                       (info.get("p1") or {}).get("exp")), flush=True)
            print("[一键刷图] %d/%d 完成：地面掉落%d件，Boss房%d件；passNum %d→%d；领取 %s" %
                  (attempt, times, base_count, boss_count, before, after, items), flush=True)
            skipped = base_skipped + boss_skipped
            if skipped:
                print("[一键刷图] 背包空间不足，%d件掉落未入包：%s" %
                      (sum(skipped.values()), ", ".join("%s:%s×%d" % (kind, sub, amount)
                          for (kind, sub), amount in sorted(skipped.items()))), flush=True)
            if attempt % 5 == 0:
                status = _slot_status(flow)
                if not status or status.get("status") != 1:
                    raise RuntimeError("服务器显示存档状态异常，已停止")
            if attempt < times:
                time.sleep(round_seconds)
        print("[一键刷图] 本批完成", flush=True)
    finally:
        flow.disconnect()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mid", type=int, required=True)
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--progress", choices=("increase", "keep"), default=None)
    parser.add_argument("--loot", choices=("small", "boss", "hidden", "currency", "spiritPet"), default="small")
    parser.add_argument("--base-seconds", type=float, default=40)
    parser.add_argument("--boss-seconds", type=float, default=10)
    parser.add_argument("--round-seconds", type=float, default=5)
    parser.add_argument("--skip-supplies", action="store_true", help="不领取萝卜、蟠桃、蓝瓶、蓝壶")
    parser.add_argument("--pickup",type=json.loads)
    parser.add_argument("--first-clear", action="store_true", help="先执行首次挑战，确认通关记录后再重复挑战")
    parser.add_argument("--sync-attempts", type=int, default=3, help="首通后记录同步的只读复查次数（1–10）")
    parser.add_argument("--sync-interval", type=float, default=1.5, help="首通记录同步复查间隔秒（0–60）")
    args = parser.parse_args()
    progress = args.progress or ("increase" if args.first_clear else "keep")
    run(args.mid, args.times, progress, args.loot,
        args.base_seconds, args.boss_seconds, args.round_seconds, not args.skip_supplies, args.pickup,
        args.first_clear, args.sync_attempts, args.sync_interval)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("[一键刷图] 已停止：%s" % exc, flush=True)
        raise SystemExit(1)
