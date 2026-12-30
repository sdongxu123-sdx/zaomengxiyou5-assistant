r"""炼丹炉 执行层：按确认弹窗的计划先替换小材料、再逐颗炼制。

单存档流程（一次登录）：
  进档 → 用最新背包重算计划（stove_data.plan_for_items，材料不够直接停、不消耗）→
  逐条 propExchange(472) 把高系列小材料 1:1 换成配方小材料 →
  逐颗 compose(470)（单请求、间隔 1 秒，被拒只记一行 WARN 停该丹药）→
  重进档核对丹药到账、熟练度变化与点券不变。

账号级流程（--recommend 配 --slots/--all-slots）：
  一次登录，按服务器「有角色」的存档逐个进档；每个存档用自己的背包/境界重算智能推荐，
  再走与单存档完全相同的替换 + 逐颗炼制 + 到账核对；存档之间等 10 秒，
  单个存档失败只记一行并继续下一个，最后按存档汇总 __STOVE_RESULT__。

安全约束：
  - 不用 composeAll(471)（参数无调用样本），批量 = 逐条单请求。
  - 每条请求核对 consume 不含点券；点券前后不一致立即停止。
  - 替换被拒 = 计划前提不成立，整轮停止（此时还没炼，材料只发生 1:1 转换）。
  - 网络异常上抛停止本轮（可能已生效，重发会再吃一份材料）。

事件：__STOVE_STATE__（页面载荷）、__STOVE_RESULT__（本批摘要）、__STOVE_ERROR__。
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bootstrap_paths  # noqa: E402,F401

import daily_auto as da  # noqa: E402
import events  # noqa: E402
import heart_data  # noqa: E402
import item_labels  # noqa: E402
import main_farm as mf  # noqa: E402
import stop_control  # noqa: E402
import stove_data as sd  # noqa: E402

COMPOSE_GAP = 1
EXCHANGE_GAP = 1
MAX_PILLS = 99
SLOT_GAP_SECONDS = 10


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit(kind, payload, default=str)


def _checked(reply, action):
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError("%s失败：%s" % (action, reply))
    if any(x.get("subType") == "ticket" for x in reply.get("consume") or []):
        raise RuntimeError("%s出现点券消耗，停止" % action)
    return reply


def _ticket(flow):
    user = _checked(flow.request("connector.roleHandler.getUserInfo", {}), "读取点券").get("user") or {}
    if user.get("ticket") is None:
        raise RuntimeError("无法确认点券余额")
    return int(user["ticket"])


def _check_total(items):
    total = sum(int(i.get("count") or 0) for i in items)
    if not items or total <= 0:
        raise ValueError("没有要炼制的丹药")
    if total > MAX_PILLS:
        raise ValueError("单次最多炼 %d 颗" % MAX_PILLS)
    return total


# ---------- 账号级：存档列表 ----------

def _records(flow):
    """读服务器存档列表（不进档）；返回按槽位升序的 records。"""
    reply = mf._response(flow, "connector.roleHandler.getUserInfo", {})
    user = (reply.get("user") or reply) if isinstance(reply, dict) else {}
    rows = user.get("records") or []
    return sorted(rows, key=lambda row: int(row.get("index") or 0))


def role_slots(flow):
    """有角色（status=1）的存档槽号，升序。"""
    slots = []
    for row in _records(flow):
        try:
            index = int(row.get("index"))
        except (TypeError, ValueError):
            continue
        if int(row.get("status") or 0) == 1:
            slots.append(index)
    return slots


def parse_slots(raw):
    """界面多选存档 → 去重排序的 0~7 整数列表；空值返回 None。"""
    if not raw:
        return None
    try:
        values = sorted({int(part) for part in str(raw).split(",") if part.strip()})
    except ValueError:
        raise SystemExit("--slots 格式错误，应为 0,2,5")
    if not values or any(not 0 <= value <= 7 for value in values):
        raise SystemExit("--slots 槽位须为 0～7")
    return values


def _wait_gap(seconds):
    """存档之间等待；收到「做完本项停」就提前结束等待。"""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if stop_control.requested():
            return False
        time.sleep(0.5)
    return True


# ---------- 炼制核心 ----------

def _forge(flow, info, items):
    """在已进档的 info 上执行一批计划；返回 (本批结果, 执行后最新 info)。"""
    before_ticket = _ticket(flow)
    plan, err = sd.plan_for_items(info, items)
    if err:
        raise RuntimeError(err)
    bag = heart_data._bag_counts(info)
    recipes = {r["id"]: r for r in sd._recipes()}
    log("[炼丹炉] 本次计划：%s；替换 %d 组" % (
        "、".join("%s×%d" % (i["name"], i["count"]) for i in plan["items"]),
        len(plan["exchanges"])))
    for ex in plan["exchanges"]:
        if bag.get(ex["sId"], 0) < ex["num"]:
            raise RuntimeError("%s 存量 %d 不够替换 %d，停止" % (
                ex["sName"], bag.get(ex["sId"], 0), ex["num"]))
        reply = _checked(flow.request("scene.itemHandler.propExchange",
                                      {"tId": ex["tId"], "sId": ex["sId"], "num": ex["num"]}),
                         "材料兑换")
        bag[ex["sId"]] = bag.get(ex["sId"], 0) - ex["num"]
        bag[ex["tId"]] = bag.get(ex["tId"], 0) + ex["num"]
        log("[炼丹炉] 替换：%s×%d → %s×%d：%s" % (
            ex["sName"], ex["num"], ex["tName"], ex["num"],
            item_labels.give_text(reply.get("give"))))
        time.sleep(EXCHANGE_GAP)
    done, failed = [], []
    for item in plan["items"]:
        recipe = recipes[item["composeId"]]
        ok = 0
        for _ in range(item["count"]):
            lack = [m["name"] for m in recipe["mats"] if bag.get(m["id"], 0) < m["need"]]
            if lack:
                log("[炼丹炉] %s WARN 材料不足（%s），停该丹药" % (item["name"], "、".join(lack)))
                break
            reply = flow.request("scene.itemHandler.compose", {"composeId": item["composeId"]})
            if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                reason = (reply.get("error") or reply.get("code")) if isinstance(reply, dict) else reply
                log("[炼丹炉] %s WARN 炼制被拒：%s，停该丹药" % (item["name"], reason))
                break
            _checked(reply, "炼制")
            for m in recipe["mats"]:
                bag[m["id"]] = bag.get(m["id"], 0) - m["need"]
            bag[str(item["targetId"])] = bag.get(str(item["targetId"]), 0) + 1
            ok += 1
            time.sleep(COMPOSE_GAP)
        if ok:
            log("[炼丹炉] %s 炼制成功 %d 颗" % (item["name"], ok))
            done.append(dict(item, ok=ok))
        if ok < item["count"]:
            failed.append("%s差%d颗" % (item["name"], item["count"] - ok))
    after = mf._entry(flow)
    after_ticket = _ticket(flow)
    if after_ticket != before_ticket:
        raise RuntimeError("点券%s→%s，停止" % (before_ticket, after_ticket))
    after_bag = heart_data._bag_counts(after)
    for item in done:
        # bag 在炼制后已本地加过 ok 颗，减回去得到进档前的真值，再与重进档核对
        key = str(item["targetId"])
        real = after_bag.get(key, 0) - (bag.get(key, 0) - item["ok"])
        if real != item["ok"]:
            raise RuntimeError("%s 到账核对异常：应+%d 实+%d" % (item["name"], item["ok"], real))
    furnace_before = (info.get("compose") or {})
    furnace_after = (after.get("compose") or {})
    log("[炼丹炉] 熟练度 %s→%s（境界 %s→%s）；点券 %s→%s（应不变）" % (
        furnace_before.get("exp"), furnace_after.get("exp"),
        furnace_before.get("level"), furnace_after.get("level"),
        before_ticket, after_ticket))
    text = "炼制 %d 颗%s" % (sum(i["ok"] for i in done),
                           ("；未完成：" + "、".join(failed)) if failed else "")
    return {"ok": True, "text": text, "done": done, "failed": failed,
            "exchanges": plan["exchanges"]}, after


def run(items, recommend=False):
    """单存档：按给定计划（或当前存档的智能推荐）炼制一批。"""
    flow = mf._connect()
    slot = mf._slot_status(flow)
    if not slot or slot.get("status") != 1:
        raise RuntimeError("所选存档槽不可用或已被限制")
    info = mf._entry(flow)
    emit("STOVE_STATE", sd.state(info, da.RECORD_INDEX))
    if recommend:
        items, rec = sd.recommend_plan(info)
        if not items:
            raise RuntimeError("当前存档没有可执行的推荐：%s"
                               % (rec.get("reason") or "没有待补的心法丹药缺口"))
        log("[炼丹炉] 按推荐炼制：%s" % "、".join(
            "%s×%d" % (item["name"], item["count"]) for item in items))
    _check_total(items)
    result, after = _forge(flow, info, items)
    emit("STOVE_STATE", sd.state(after, da.RECORD_INDEX))
    return result


def run_account(picked=None, gap=SLOT_GAP_SECONDS):
    """账号级：对勾选存档逐个进档，各自按自己的推荐炼制；单档失败不影响其他存档。"""
    current = int(da.RECORD_INDEX)
    flow = mf._connect()
    available = role_slots(flow)
    if not available:
        raise RuntimeError("账号没有有角色的存档槽")
    slots = available
    if picked:
        missing = [index for index in picked if index not in available]
        if missing:
            log("[炼丹炉] [!] 存档 %s 没有角色，已跳过"
                % "、".join(str(index) for index in missing))
        slots = [index for index in picked if index in available]
    if not slots:
        raise RuntimeError("勾选的存档槽均无角色")
    log("[炼丹炉] 账号级推荐炼制：处理存档 %s" % "、".join(str(index) for index in slots))

    rows, total_pills, total_exp = [], 0, 0
    stopped = False
    for order, slot in enumerate(slots):
        if stop_control.requested():
            # 「做完本项停」：当前存档已炼完，后面的存档不再进档
            log("[炼丹炉] 已按「做完本项停」结束：剩余 %d 个存档不再执行" % (len(slots) - order))
            stopped = True
            break
        if order and gap:
            log("[炼丹炉] 存档之间等待 %d 秒..." % gap)
            if not _wait_gap(gap):
                log("[炼丹炉] 已按「做完本项停」结束：剩余 %d 个存档不再执行"
                    % (len(slots) - order))
                stopped = True
                break
        log("\n[炼丹炉] ===== 存档槽 %d 开始 %s =====" % (slot, time.strftime("%H:%M:%S")))
        try:
            da.RECORD_INDEX = int(slot)
            info = mf._entry(flow)
            emit("STOVE_STATE", sd.state(info, slot))
            items, rec = sd.recommend_plan(info)
            if not items:
                reason = rec.get("reason") or "没有待补的心法丹药缺口"
                log("[炼丹炉] 槽位 %d 无推荐：%s" % (slot, reason))
                rows.append({"slot": slot, "ok": True, "skipped": True,
                             "pills": 0, "text": reason})
                continue
            total = _check_total(items)
            log("[炼丹炉] 槽位 %d 推荐：%s（%d 颗）" % (
                slot, "、".join("%s×%d" % (item["name"], item["count"]) for item in items), total))
            result, after = _forge(flow, info, items)
            pills = sum(item["ok"] for item in result["done"])
            before_f = info.get("compose") or {}
            after_f = after.get("compose") or {}
            # 只有境界没变时 exp 差才是本次炼制的真实熟练度；升了境界就留空，不猜
            exp = (int(after_f.get("exp") or 0) - int(before_f.get("exp") or 0)
                   if after_f.get("level") == before_f.get("level") else None)
            rows.append({"slot": slot, "ok": not result["failed"], "skipped": False,
                         "pills": pills, "plan": total, "text": result["text"],
                         "done": result["done"], "failed": result["failed"],
                         "exchanges": result["exchanges"], "exp": exp})
            total_pills += pills
            if exp:
                total_exp += exp
            emit("STOVE_STATE", sd.state(after, slot))
            log("[炼丹炉] 槽位 %d 完成：%s" % (slot, result["text"]))
        except Exception as exc:
            rows.append({"slot": slot, "ok": False, "skipped": False,
                         "pills": 0, "error": str(exc)})
            log("[炼丹炉] 槽位 %d 失败：%s" % (slot, exc))

    parts = []
    for row in rows:
        if row.get("error"):
            parts.append("槽%s 失败" % row["slot"])
        elif row.get("skipped"):
            parts.append("槽%s 无推荐" % row["slot"])
        else:
            parts.append("槽%s %d 颗" % (row["slot"], row.get("pills") or 0))
    text = "账号级推荐炼制：共 %d 颗%s" % (
        total_pills, ("（" + "；".join(parts) + "）") if parts else "")
    if stopped:
        text += "；已按「做完本项停」结束，剩余 %d 个存档未执行" % (
            len(slots) - len(rows))
    ok = not any(row.get("error") for row in rows)
    return {"ok": ok, "text": text, "rows": rows, "pillCount": total_pills,
            "expGain": total_exp, "stopped": stopped, "slot": current}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", type=int, choices=range(8), default=None)
    parser.add_argument("--plan",
                        help='JSON：{"items":[{"composeId":3001,"count":2},...]}')
    parser.add_argument("--recommend", action="store_true",
                        help="按智能推荐炼制（单存档）；配 --slots/--all-slots 则为账号级")
    parser.add_argument("--slots", help="账号级：勾选的存档槽，如 0,2,5")
    parser.add_argument("--all-slots", action="store_true",
                        help="账号级：处理当前账号全部有角色的存档")
    args = parser.parse_args()
    if args.slots is not None and args.all_slots:
        parser.error("--slots 与 --all-slots 只能选一个")
    account_mode = args.all_slots or args.slots is not None
    if account_mode and not args.recommend:
        parser.error("账号级执行需要 --recommend（每个存档按自己的推荐炼制）")
    if not account_mode and args.plan is None and not args.recommend:
        parser.error("单存档执行需要 --plan，或加 --recommend 按推荐炼制")
    mf.use_slot(args.slot)
    try:
        if account_mode:
            picked = parse_slots(args.slots)
            result = run_account(picked)
            emit("STOVE_RESULT", result)
            return 0 if result["ok"] else 1
        items = []
        if not args.recommend:
            try:
                items = (json.loads(args.plan or "") or {}).get("items") or []
            except ValueError as exc:
                parser.error("计划 JSON 无效：%s" % exc)
        result = run(items, recommend=args.recommend)
    except Exception as exc:
        log("[炼丹炉] 已停止：%s" % exc)
        emit("STOVE_ERROR", {"error": str(exc)})
        raise SystemExit(1)
    emit("STOVE_RESULT", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
