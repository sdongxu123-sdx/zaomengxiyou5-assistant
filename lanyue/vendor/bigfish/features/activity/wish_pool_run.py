# -*- coding: utf-8 -*-
"""许愿池 编排层：状态查询 / 单格许愿 / 领取上期奖励，全部带预检。

Web 工具箱页面靠这里的 __WP_*__ 标记事件渲染格子表：
  __WP_STATE__   只读状态（本期格子 + 我的次数 + 下次消耗 + 上期结果）
  __WP_RESULT__  一次动作的结果（附最新 state）
  __WP_ERROR__   执行失败
命令行默认只打两行摘要，加 --verbose 打印完整文字表格。

测试期开关 RAW_DUMP=True：把 getWishPoolInfo / wish / getWishReward 的服务器
原样回复（以及存档里的 everyWeekSetting.wish）打进运行日志窗口，
长集合（中奖名单）只保留前 3 项，其余键值原样输出；核对完改成 False 即可。

期号：官方帮助文案（Tips 538/540）写明「每天可选择3个不同的许愿池许愿」
「许愿池奖励将在每天的24点整公布」「奖励只保留一天」，即一天一期、
curKey/lastKey 就是今天/昨天的期号；具体格式以日志里打印的原样数据为准。

路由与显示规则见 wish_pool_api 顶部注释；接口的请求/回复细节见
docs/api-analysis/活动-许愿池.md。

安全约束：许愿一次只发一条 wish 请求，失败或被拒绝都不重发；
发请求前先用只读的 getWishPoolInfo + 存档做三道预检（单格次数上限、
本期占格上限 wishMax、灵魂余额是否够下一次消耗），任一不过就直接拒绝。

用法示例：
  python wish_pool_run.py
  python wish_pool_run.py --wish 10300001 --apply
  python wish_pool_run.py --claim --apply
"""
import json
import os
import sys
import time
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
import wish_pool_api as api
import wish_pool_data as wpd

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da                      # noqa: E402
import events                                # noqa: E402
import item_labels                           # noqa: E402
import session  # noqa: E402


def connect():
    return session.connect({"uid": da.UID, "username": da.USERNAME,
                            "cookies": da.COOKIES})


def entry(flow, slot=None):
    return session.enter(flow, da.RECORD_INDEX if slot is None else int(slot))


def _player_level(info):
    try:
        return int((info.get("p1") or {}).get("level"))
    except (TypeError, ValueError):
        return None


def _item_text(node_type, sub_type, count):
    """把 reward/base 整理成"名字×数量"；非道具类型（如 feather）名字里带上类型与 id。"""
    node_type = str(node_type or "")
    if not sub_type:
        return {"type": node_type, "id": None, "count": 0, "name": "未知",
                "known": False}
    name = item_labels.name_of(sub_type) if node_type == "item" else ""
    if not name:
        name = "%s%s" % (sub_type, "(%s)" % node_type if node_type else "")
    return {"type": node_type, "id": sub_type, "count": count or 0,
            "name": name, "known": bool(name)}


def _cell_row(d, used, cap, spirit, wish_max, used_slots):
    """一个格子的展示与可许判断（复刻客户端 WPItem.setData 的置灰规则）。"""
    item = d.get("item") or {}
    cost = wpd.next_cost(item, used)
    at_cap = cap is not None and used >= cap
    mine = used > 0
    full_slots = used_slots >= wish_max and not mine
    if not item:
        stop = "配置表里没有 wishId=%s 这一行，无法判断消耗与奖励" % d["wishId"]
    elif at_cap:
        stop = "该格本期已许 %d 次，达到角色等级允许的上限 %d 次" % (used, cap)
    elif full_slots:
        stop = "本期已占用 %d 个格子（上限 %d），只能继续许已经许过的格子" % (
            used_slots, wish_max)
    elif cost is None:
        stop = "消耗表只有 %d 档，第 %d 次的消耗未知" % (
            len(item.get("consumeCosts") or []), used + 1)
    elif spirit is not None and cost is not None and spirit < cost:
        stop = "灵魂不足：本次需要 %s，当前 %s" % (
            "{:,}".format(cost), "{:,}".format(spirit))
    else:
        stop = ""
    count_add = int(item.get("countAdd") or 0)
    poscnt = int(d.get("poscnt") or 0)
    winners = d.get("rewardUser") or {}
    row = {
        "pos": d["pos"], "pool": d["pool"], "wishId": d["wishId"],
        "tab": d.get("tab", ""),
        "isCamp": d.get("tab") == "camp", "camp": d["pos"] // 10,
        "poscnt": poscnt, "countAdd": count_add,
        "poolLevel": (poscnt // count_add) if count_add else 0,
        "poolProgress": "%d/%d" % (poscnt % count_add, count_add) if count_add else "",
        "winnerCount": len(winners) if isinstance(winners, dict) else 0,
        "reward": _item_text(item.get("reward", {}).get("type"),
                             item.get("reward", {}).get("subType"),
                             item.get("reward", {}).get("count")),
        "base": _item_text(item.get("base", {}).get("type"),
                           item.get("base", {}).get("subType"),
                           item.get("base", {}).get("count")),
        "consumeCosts": item.get("consumeCosts") or [],
        "used": used, "cap": cap, "cost": cost, "mine": mine,
        "canWish": not stop, "stopText": stop,
    }
    # 顺带算出本格还能连许几次，页面直接用这个数字，不再在前端复刻一遍递增表逻辑
    row["until"] = plan_until(row, spirit)
    return row


# 测试期开关：把服务器原样返回的数据打进运行日志窗口（Web 日志面板逐行显示）。
# 只截断中奖名单这类长集合，其余键名/键值原样保留，方便核对期号格式与格子内容。
RAW_DUMP = False
_DUMP_KEEP = 6          # 字典最多原样打印几个键（多余的只列键名）
_DUMP_LAST = {}


def _leaf(obj):
    """压缩叶子值：字典最多留 6 个键、数组最多留 3 项，避免中奖名单把日志刷爆。"""
    if isinstance(obj, dict):
        keys = list(obj.keys())
        out = {k: _leaf(obj[k]) for k in keys[:_DUMP_KEEP]}
        if len(keys) > _DUMP_KEEP:
            rest = [str(k) for k in keys[_DUMP_KEEP:]]
            out["…"] = "另有 %d 项：%s%s" % (
                len(rest), "、".join(rest[:5]), "…" if len(rest) > 5 else "")
        return out
    if isinstance(obj, (list, tuple)):
        out = [_leaf(v) for v in list(obj)[:3]]
        if len(obj) > 3:
            out.append("…共 %d 项" % len(obj))
        return out
    return obj


def _lines(path, obj, out, depth=0):
    """按路径展开成一行一条，格子这类同层键各自成行，方便在日志窗口逐行看。"""
    if isinstance(obj, dict) and len(obj) > 1 and depth < 2:
        for key, value in obj.items():
            _lines("%s.%s" % (path, key), value, out, depth + 1)
        return
    out.append("%s = %s" % (path, json.dumps(
        _leaf(obj), ensure_ascii=False, default=str)))


def dump(tag, obj):
    """打印服务器原样回复；同一次动作里内容没变就不重复刷。"""
    if not RAW_DUMP:
        return
    lines = []
    _lines(tag, obj, lines)
    if _DUMP_LAST.get(tag) == lines:
        return
    _DUMP_LAST[tag] = lines
    for line in lines:
        log("[许愿池·原始] %s" % line)


def get_status(flow, info):
    """只读状态：本期可见格子 + 我的次数/上限 + 上期可领判断与结果。"""
    camp, has_union, league = api.get_my_camp(info)
    stages = wpd.load_stages()
    idx = api.build_item_index(stages)
    w = api.get_pool_info(flow)
    ews_wish = (info.get("everyWeekSetting") or {}).get("wish") or {}
    dump("getWishPoolInfo 服务器原始回复", w)
    dump("存档里的 everyWeekSetting.wish（我的各期记录）", ews_wish)
    player_level = _player_level(info)
    spirit = api.wallet_spirit(info)
    cur = api.my_wish_state(ews_wish, w["curKey"])
    wish_max = stages["wishMax"]
    max_level = stages.get("maxLevel", wpd.FALLBACK_MAX_LEVEL)

    cells = []
    for d in api.select_visible_cells(w["cur"], camp, idx):
        used = cur["pos"].get(int(d["pos"]), 0)
        cap = wpd.slot_cap(player_level,
                           (d.get("item") or {}).get("wishCount"), max_level)
        cells.append(_cell_row(d, used, cap, spirit, wish_max, cur["slots"]))

    prev_rows = []
    for pos, (kind, wish_id) in sorted(api.my_prev_result(
            w["last"], ews_wish, w["lastKey"], info.get("_id")).items()):
        item = idx.get(int(wish_id)) or {}
        got = item.get("reward") if kind == "reward" else item.get("base")
        got = got or {}
        prev_rows.append({
            "pos": pos, "pool": api.pool_of_id(wish_id), "wishId": int(wish_id),
            "won": kind == "reward",
            "item": _item_text(got.get("type"), got.get("subType"),
                               got.get("count")),
        })

    return {
        "recordName": info.get("name"),
        "hasUnion": has_union, "camp": camp,
        "leagueName": league.get("leagueName", ""),
        "playerLevel": player_level, "spirit": spirit,
        "curKey": w["curKey"], "lastKey": w["lastKey"],
        "wishMax": wish_max, "maxLevel": max_level,
        "usedSlots": cur["slots"], "totalWishes": cur["total"],
        "remainingSlots": max(0, wish_max - cur["slots"]),
        "cells": cells,
        "canClaimPrev": api.can_claim_prev(ews_wish, w["lastKey"]),
        "prevRows": prev_rows,
    }


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    """kind 是完整事件名（WP_STATE/WP_RESULT/WP_ERROR），标记形如 __WP_STATE__{json}。"""
    events.emit(kind, payload)


def state_payload(st):
    """把 get_status 的结果整理成页面表格直接可用的样子。"""
    return {
        "recordName": st["recordName"],
        "curKey": st["curKey"], "lastKey": st["lastKey"],
        "camp": st["camp"], "hasUnion": st["hasUnion"],
        "leagueName": st["leagueName"],
        "playerLevel": st["playerLevel"], "spirit": st["spirit"],
        "wishMax": st["wishMax"], "usedSlots": st["usedSlots"],
        "remainingSlots": st["remainingSlots"],
        "totalWishes": st["totalWishes"],
        "cells": st["cells"],
        "canClaimPrev": st["canClaimPrev"], "prevRows": st["prevRows"],
    }


def emit_state(flow):
    st = get_status(flow, entry(flow))
    emit("WP_STATE", state_payload(st))
    return st


def wish_one(flow, info, wish_id, apply=True, st=None):
    """预检后在指定格子许愿一次。返回 (ok, message, raw)。

    三道闸（全部基于只读数据，不过就不发请求）：
      ① 单格次数：已许次数不得超过角色等级算出的上限（客户端 WPItem 同款公式）；
      ② 本期占格：未占过的格子不得超过 wishMax；
      ③ 灵魂余额：不得少于该格下一次许愿的消耗。

    st 可以传入刚刚读好的本期状态，连续许愿时省掉一次重复读取；不传就自己读。
    """
    st = get_status(flow, info) if st is None else st
    cell = next((c for c in st["cells"] if c["wishId"] == int(wish_id)), None)
    if cell is None:
        return False, ("wishId=%s 不在本期可见的格子中（服务器每期换池，"
                       "请先重新读取）" % wish_id), None
    if not cell["canWish"]:
        return False, "%s：%s（未发送请求）" % (cell["pool"], cell["stopText"]), None
    cost = _fmt(cell["cost"])
    if not apply:
        return False, ("预演：%s 第 %d 次许愿将消耗 %s 灵魂（未加 --apply，未发送请求）"
                       % (cell["pool"], cell["used"] + 1, cost)), None
    try:
        raw = api.do_wish(flow, wish_id)
    except Exception as e:
        return False, str(e), None
    dump("wish 服务器原始回复", raw)
    return True, ("许愿成功：pos%d %s 第 %d 次，本次消耗 %s 灵魂"
                  % (cell["pos"], cell["pool"], cell["used"] + 1, cost)), raw


def plan_until(cell, spirit):
    """按本格的递增消耗表估算「还能连许几次、总共多少灵魂」。

    只做本地估算，服务器才是最终权威：消耗表走完、单格次数到上限、或灵魂不够
    下一次，任一条件命中就停；消耗表走完时剩余次数按未知处理，不写进估算里。
    """
    costs = cell.get("consumeCosts") or []
    used = int(cell.get("used") or 0)
    cap = cell.get("cap")
    times, total = 0, 0
    reason = ""
    while True:
        index = used + times
        if cap is not None and index >= cap:
            reason = "已达角色等级允许的单格上限 %d 次" % cap
            break
        if index >= len(costs):
            reason = "递增表只有 %d 档，第 %d 次起消耗未知，按已知的 %d 次估算" % (
                len(costs), index + 1, times)
            break
        cost = costs[index]
        if spirit is not None and total + cost > spirit:
            reason = "灵魂只够再许 %d 次（当前 %s，已算入 %s）" % (
                times, _fmt(spirit), _fmt(total))
            break
        total += cost
        times += 1
    if not cell.get("canWish") and not times:
        reason = cell.get("stopText") or reason
    return {"times": times, "total": total,
            "costs": costs[used:used + times], "reason": reason}


def wish_until(flow, wish_id, apply=True, pace=2.0, slot=None):
    """对指定格子连续许愿到不能再许。返回 (ok, message, rounds)。

    每轮重新进档 + 重读本期状态，把刚读到的格子直接交给 wish_one 的三道预检，
    不再重复读一次；预检不过就正常收尾，服务器拒绝或请求异常立即停止且不重发
    那一条，两轮之间留 pace 秒。传入 slot 时对该存档执行，否则用当前存档。
    """
    rounds = []
    while True:
        info = entry(flow, slot)
        st = get_status(flow, info)
        cell = next((c for c in st["cells"] if c["wishId"] == int(wish_id)), None)
        if cell is None:
            return False, ("wishId=%s 不在本期可见的格子中（服务器每期换池，"
                           "请先重新读取）" % wish_id), rounds
        if not apply:
            p = cell.get("until") or plan_until(cell, st.get("spirit"))
            return False, ("预演：%s 已许 %d 次，最多还能连许 %d 次，约 %s 灵魂（递增表 %s）%s"
                           % (cell["pool"], cell["used"], p["times"], _fmt(p["total"]),
                              " + ".join(_fmt(c) for c in p["costs"]) or "无",
                              ("；%s" % p["reason"]) if p["reason"] else "")), rounds
        if not cell["canWish"]:
            return bool(rounds), "已连许 %d 次后停止：%s" % (
                len(rounds), cell["stopText"] or "该格当前不能继续许愿"), rounds
        ok, msg, raw = wish_one(flow, info, wish_id, apply=True, st=st)
        rounds.append({"ok": ok, "text": msg, "sent": raw is not None})
        if not ok:
            return False, ("第 %d 轮许愿失败，已停止且不重发这一条（此前成功 %d 次）：%s"
                           % (len(rounds), len(rounds) - 1, msg)), rounds
        log("[许愿池] 第 %d 次：%s" % (len(rounds), msg))
        if pace:
            time.sleep(pace)


SLOT_GAP_SECONDS = 10


def parse_slots(raw):
    """界面多选存档 → 去重排序的 0~7 整数列表；空值返回 None。"""
    if not raw:
        return None
    try:
        values = sorted({int(part) for part in str(raw).split(',') if part.strip()})
    except ValueError:
        raise SystemExit('--slots 格式错误，应为 0,2,5')
    if not values or any(not 0 <= value <= 7 for value in values):
        raise SystemExit('--slots 槽位须为 0～7')
    return values


def account_role_slots(flow):
    """读取账号存档列表，返回有角色的存档槽号。"""
    from black_market_run import records_map, has_role
    reply = flow.request("connector.roleHandler.getUserInfo", {})
    user = (reply.get("user") or reply) if isinstance(reply, dict) else {}
    return sorted(index for index, rec in records_map(user).items() if has_role(rec))


def wish_cell_all_slots(flow, wish_id, picked=None, apply=True, pace=2.0,
                        slot_gap=SLOT_GAP_SECONDS, label=None):
    """账号级：对勾选存档把同一个格子许到没次数；单档失败不影响其他存档。"""
    role_slots = account_role_slots(flow)
    if not role_slots:
        raise RuntimeError("账号没有有角色的存档槽")
    slots = role_slots
    if picked:
        missing = [index for index in picked if index not in role_slots]
        if missing:
            log("[许愿池] [!] 存档 %s 没有角色，已跳过"
                % "、".join(str(index) for index in missing))
        slots = [index for index in picked if index in role_slots]
    if not slots:
        raise RuntimeError("勾选的存档槽均无角色")
    log("[许愿池] 账号级许愿：%s，处理存档 %s"
        % (label or ("wishId=%s" % wish_id), "、".join(str(index) for index in slots)))
    rows, total = [], 0
    for order, slot in enumerate(slots):
        if order and apply:
            log("[许愿池] 存档之间等待 %d 秒..." % slot_gap)
            time.sleep(slot_gap)
        try:
            ok, msg, rounds = wish_until(flow, wish_id, apply=apply, pace=pace, slot=slot)
            rows.append({"slot": slot, "ok": bool(ok), "rounds": len(rounds), "text": msg})
            total += len(rounds)
            log("[许愿池] 槽位 %d：%s" % (slot, msg))
        except Exception as exc:
            rows.append({"slot": slot, "ok": False, "rounds": 0, "error": str(exc)})
            log("[许愿池] 槽位 %d 失败：%s" % (slot, exc))
    completed = [row for row in rows if not row.get("error")]
    # 预演时 wish_until 一律返回 False（没真发请求），所以只有实跑才按"有存档成功"判定
    ok = any(row.get("ok") for row in completed) if apply else bool(rows)
    if apply:
        parts = [("槽%s 失败" % row["slot"]) if row.get("error")
                 else ("槽%s %d 次" % (row["slot"], row["rounds"])) for row in rows]
        text = "账号级许愿「%s」完成：共 %d 次（%s）" % (
            label or ("wishId=%s" % wish_id), total, "；".join(parts))
    else:
        text = "预演「%s」：%s（未发送请求）" % (
            label or ("wishId=%s" % wish_id),
            "；".join("槽%s：%s" % (row["slot"], row.get("text", "失败"))
                     for row in rows))
    return ok, text, rows, total


def claim_prev(flow, info, apply=True):
    """预检后领取上一期奖励。返回 (ok, message, raw)。"""
    st = get_status(flow, info)
    if not st["canClaimPrev"]:
        return False, "上一期没有可领取的许愿奖励（未参与或已领取）", None
    if not apply:
        return False, "预演：将领取上期许愿奖励（未加 --apply，未发送请求）", None
    try:
        raw = api.claim_prev_reward(flow)
    except Exception as e:
        return False, str(e), None
    dump("getWishReward 服务器原始回复", raw)
    return True, "已领取上期许愿奖励", raw


def _fmt(n):
    return "{:,}".format(n) if isinstance(n, int) else str(n)


def print_summary(st):
    can = [c for c in st["cells"] if c["canWish"]]
    log("[许愿池] %s 本期 %s：可许 %d 格，占格 %d/%d，上期可领 %s" %
        (st["recordName"] or "?", st["curKey"], len(can),
         st["usedSlots"], st["wishMax"], "是" if st["canClaimPrev"] else "否"))


def _print_status(st):
    print("存档: %s | 等级 %s | 灵魂 %s | 联盟=%s camp=%d %s" %
          (st["recordName"], st["playerLevel"], _fmt(st["spirit"]),
           st["hasUnion"], st["camp"], st["leagueName"]))
    print("本期 %s / 上期 %s" % (st["curKey"], st["lastKey"]))
    print("占格 %d / 上限 %d（剩 %d），累计许愿 %d 次" %
          (st["usedSlots"], st["wishMax"], st["remainingSlots"], st["totalWishes"]))
    for c in st["cells"]:
        print("  pos%-2d %-4s wishId=%-9d 全服%s级(%s) 中奖%-3s 保底%-3s 我已许 %s/%s 下次消耗 %s %s"
              % (c["pos"], c["pool"], c["wishId"], c["poolLevel"],
                 c["poolProgress"],
                 "%s×%s" % (c["reward"]["name"], c["reward"]["count"]),
                 "%s×%s" % (c["base"]["name"], c["base"]["count"]),
                 c["used"], c["cap"] if c["cap"] is not None else "?",
                 _fmt(c["cost"]),
                 "" if c["canWish"] else "← " + c["stopText"]))
    print("上期可领: %s" % ("是" if st["canClaimPrev"] else "否"))
    for r in st["prevRows"]:
        print("  pos%-2d %-4s -> %s %s×%s" %
              (r["pos"], r["pool"], "中奖" if r["won"] else "保底",
               r["item"]["name"], r["item"]["count"]))


def _get_arg(argv, name):
    return argv[argv.index(name) + 1] if name in argv and \
        argv.index(name) + 1 < len(argv) else None


def main(argv):
    apply_ = "--apply" in argv
    verbose = "--verbose" in argv
    flow = connect()
    try:
        if "--wish-until" in argv and ("--slots" in argv or "--all-slots" in argv):
            # 账号级：同一条命令只会处理「--wish-until 指定的那一个格子」，
            # 对勾选存档各许到没次数；不带 --slots/--all-slots 时仍走下面的单存档分支。
            wish = _get_arg(argv, "--wish-until")
            if not wish:
                raise SystemExit("--wish-until 需要 wishId")
            picked = parse_slots(_get_arg(argv, "--slots"))
            label = _get_arg(argv, "--label")
            ok, msg, rows, total = wish_cell_all_slots(
                flow, wish, picked, apply=apply_, label=label)
            log("[许愿池] %s" % msg)
            emit("WP_RESULT", {"action": "wish-until-account", "ok": bool(ok),
                               "applied": apply_, "text": str(msg),
                               "rounds": total})
            if apply_ and da.RECORD_INDEX in [
                    row["slot"] for row in rows if not row.get("error")]:
                emit_state(flow)
            return 0 if ok else 1
        info = entry(flow)
        wish = _get_arg(argv, "--wish")
        until = _get_arg(argv, "--wish-until")
        if wish is not None:
            action = "wish"
            ok, msg, _ = wish_one(flow, info, wish, apply=apply_)
        elif until is not None:
            action = "wish-until"
            ok, msg, rounds = wish_until(flow, until, apply=apply_)
            log("[许愿池] %s" % msg)
            emit("WP_RESULT", {"action": action, "ok": bool(ok), "applied": apply_,
                               "text": str(msg), "rounds": len(rounds)})
            emit_state(flow)
            return 0
        elif "--claim" in argv:
            action = "claim"
            ok, msg, _ = claim_prev(flow, info, apply=apply_)
        else:
            st = get_status(flow, info)
            emit("WP_STATE", state_payload(st))
            if verbose:
                _print_status(st)
            else:
                print_summary(st)
            return 0
        log("[许愿池] %s" % msg)
        emit("WP_RESULT", {"action": action, "ok": bool(ok),
                           "applied": apply_, "text": str(msg)})
        emit_state(flow)
        return 0
    except (Exception, SystemExit) as exc:
        log("[许愿池] 执行失败：%s" % exc)
        emit("WP_ERROR", {"error": str(exc)})
        return 1
    finally:
        flow.disconnect()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
