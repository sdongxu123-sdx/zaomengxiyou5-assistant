# -*- coding: utf-8 -*-
r"""装备进阶 执行层：刷「下一阶」材料，可选把材料已齐的装备进阶。

刷材料（一次登录、一条进档）：
  读档 → gear_advance_data.state(role, parts) 出每件装备的下一阶与材料缺口 →
  按关卡从前到后逐关刷（同一关的装备合并）。p1/p2 共用背包，另一个角色同部位的
  装备也一起算；基础材料统一放到最靠后的那一关，前面的关只刷本关 BOSS 材料 →
  每次结算后重新进档，用背包真实数量重算缺口，缺口清零就停；
  前几关顺手掉到的基础材料按名字记进日志，并直接减到后面几关的缺口上；
  轮到后面那关时先按当时的背包显示还差多少，已经够了就跳过不开本。
  中途背包满或连续 3 次本批材料都没入包只停这一关。

进阶（客户端 modules\refine\model\RefineProxy.as:237-285）：
  scene.equipHandler.advance {entityId, index, password}，index 是角色序号 1/2
  （tempPos，身上装备 1/2、背包 101/102）。--advance 只进阶指定角色/装备格；
  --auto-advance 刷完材料后按「防具 > 头盔 > 武器」把材料已齐的装备各进阶一次，
  p1/p2 都算（共用背包）。每件只发一条请求，不重试；回包的 equip/consume 就地
  更新这次读到的存档（不再额外进档），下一件的判断直接看新库存。

安全约束：
  - 只刷已通关的关卡；未通关的关在数据层就标成 locked，不自动首通（穹顶宫首通曾触发封禁）。
  - 结算用失败结算（win=0），和「一键刷图」的失败结算同口径：passNum 不变，已拾取材料保留。
  - 每个副本拾取后默认等 5 秒（主图、Boss 房各一次）；单局还要逐条认领地面掉落，
    实际两次结算之间通常 20–40 秒。单关每批最多 99 次，没刷够可以再点一次。
  - 进阶只发 scene.equipHandler.advance；预检不过、服务器拒绝（含 502 二级密码）都只记
    一行「注意」，不抛栈、不重试、不退出整批；网络异常则由调用方停下整批（可能已生效，
    重发会再吃一份材料）。二级密码只放进请求体，不落日志、不写事件、不写结果文本。

事件：__GA_STATE__（页面载荷）、__GA_RESULT__（本批摘要）、__GA_ERROR__（执行失败）。
"""
import argparse
import copy
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import daily_auto as da  # noqa: E402
import events  # noqa: E402
import gear_advance_data as gad  # noqa: E402
import item_labels  # noqa: E402
import main_farm as mf  # noqa: E402

MAX_RUNS = 99
SAFE_SECONDS = 5
IDLE_LIMIT = 3          # 连续几次没有目标材料入包就停这一关
ADVANCE_ROUTE = "scene.equipHandler.advance"
ADVANCE_GAP = 2         # 两件进阶之间的间隔，单件只发一条请求


class Rejected(Exception):
    """服务器明确拒绝（回包 code/error）；只记一行注意，不抛栈、不退出整批。"""


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit(kind, payload, default=str)


def _role_row(payload, role):
    for item in payload.get("roles") or []:
        if item.get("index") == role:
            return item
    return None


def _short_map(role_row, mid):
    for task in role_row.get("tasks") or []:
        if task.get("mid") == mid:
            return {mat["id"]: mat["short"] for mat in task.get("materials") or []}
    return {}


def _task_of(role_row, mid):
    for task in role_row.get("tasks") or []:
        if int(task.get("mid")) == int(mid):
            return task
    return None


def _fresh_task(info, role, parts, mid):
    """用当前背包重算这一关还差多少；材料已经齐了就没有这条任务（返回 None）。"""
    payload = gad.state(info, da.RECORD_INDEX, role=role, parts=parts)
    return _task_of(_role_row(payload, role) or {}, mid)


def _targets(task):
    names = {mat["id"]: mat["name"] for mat in task.get("materials") or []}
    for mat in task.get("manual") or []:
        names.setdefault(mat["id"], mat["name"])
    return names


def _gained_text(before, after, names):
    parts = []
    for item_id, name in names.items():
        delta = after.get(item_id, 0) - before.get(item_id, 0)
        if delta > 0:
            parts.append("%s+%d" % (name, delta))
    return "、".join(parts) or "本批材料无入包"


def _manual_text(task):
    rows = ["%s差%d" % (mat["name"], mat["short"]) for mat in task.get("manual") or []]
    return "、".join(rows)


def _remaining_text(short, names):
    rows = ["%s还差%d" % (names.get(item_id, item_id), count)
            for item_id, count in short.items() if count > 0]
    return "、".join(rows) or "已齐"


# ---------- 进阶 ----------

def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _checked(reply, action):
    """服务器拒绝时抛 Rejected；502 是二级密码，调用方只记一行注意。"""
    if not isinstance(reply, dict):
        raise Rejected("%s回包不是对象（%s）" % (action, type(reply).__name__))
    code = reply.get("code", 200)
    if code == 502:
        raise Rejected("二级密码不对（502）")
    if code != 200 or reply.get("error"):
        detail = reply.get("error") if reply.get("error") is not None else code
        raise Rejected("%s被服务器拒绝：%s" % (action, detail))
    return reply


def _advance_block(row):
    """进阶前的本地预检；返回拦下原因，空串表示可以发请求。"""
    if row.get("empty"):
        return "这个部位没有装备"
    if row.get("maxed"):
        return "已经是最高阶"
    if not row.get("entityId"):
        return "存档里没读到这件装备的实体号"
    if not row.get("targetId"):
        return "配置里没有下一阶"
    mats = row.get("materials") or []
    if not mats:
        return "配置里没有进阶材料"
    short = [mat for mat in mats if mat["own"] < mat["need"]]
    if short:
        return "背包材料不足：" + "、".join(
            "%s %d/%d" % (mat["name"], mat["own"], mat["need"]) for mat in short)
    return ""


def _bag_take(info, item_id, count):
    bag = (info.get("bag") or {}).get("item")
    if not isinstance(bag, dict):
        return
    node = bag.get(item_id)
    if isinstance(node, dict):
        node["count"] = max(0, (_int(node.get("count"), 0) or 0) - count)


def _apply_reply(info, role, part, row, reply):
    """用回包就地更新这次读到的存档：换装备节点、扣 consume 里的材料。

    回包就是服务器确认（客户端 advanceBack 也是拿 param1.equip / consume / give 更新），
    所以不再重新进档；拿不到装备节点时只提示刷新，不猜。
    """
    node = reply.get("equip")
    if not isinstance(node, dict) or not node.get("id"):
        return info, [], [], "回包里没有新装备节点，页面数据未更新，请点「刷新装备」核对"
    node = dict(node)
    node.setdefault("entityId", row.get("entityId"))
    merged = copy.deepcopy(info)
    merged.setdefault("p%d" % (int(role) + 1), {}).setdefault(
        "equipments", {})[part] = node
    consumed, gained = [], []
    for key, sink in (("consume", consumed), ("give", gained)):
        for item in reply.get(key) or []:
            if not isinstance(item, dict) or str(item.get("type")) != "item":
                continue
            item_id = str(item.get("subType") or item.get("id") or "")
            count = _int(item.get("count"), 0) or 0
            if not item_id or count <= 0:
                continue
            sink.append("%s×%d" % (item_labels.name_of(item_id) or item_id, count))
            if key == "consume":
                _bag_take(merged, item_id, count)
    warn = ""
    if row.get("targetId") and str(node["id"]) != str(row["targetId"]):
        warn = ("回包装备是 %s，与配表下一阶 %s 不一致，请刷新核对"
                % (node["id"], row["targetId"]))
    return merged, consumed, gained, warn


def advance_piece(flow, info, row, role, password=""):
    """发一条进阶请求；返回 (ok, info, text)。

    预检不过或服务器拒绝都只返回一句注意，不抛异常、不重试；网络层异常交给调用方
    停下整批（请求可能已到服务器，重发会再吃一份材料）。
    """
    label = "角色%d·%s" % (int(role) + 1, row.get("label") or row.get("part"))
    reason = _advance_block(row)
    if reason:
        return False, info, "%s 未进阶：%s" % (label, reason)
    body = {"entityId": row["entityId"], "index": int(role) + 1,
            "password": password or ""}
    log("[装备进阶] 进阶 %s %s → %s，发送一次 %s" % (
        label, row.get("name"), row.get("targetName") or row.get("targetId"),
        ADVANCE_ROUTE))
    reply = _checked(flow.request(ADVANCE_ROUTE, body), "进阶")
    latest, consumed, gained, warn = _apply_reply(info, role, row["part"], row, reply)
    node = reply.get("equip") or {}
    text = "已进阶 %s %s → %s" % (
        label, row.get("name"),
        node.get("name") or row.get("targetName") or row.get("targetId"))
    if consumed:
        text += "（消耗 %s）" % "、".join(consumed)
    if gained:
        text += "，另获得 %s" % "、".join(gained)
    if warn:
        text += "；注意：" + warn
    return True, latest, text


def _role_part_row(info, role, part, slot=None):
    payload = gad.state(info, da.RECORD_INDEX if slot is None else slot,
                        role=role, parts=[part])
    role_row = _role_row(payload, role) or {}
    return next((row for row in role_row.get("parts") or []
                 if row.get("part") == part), None)


def _advance_one(flow, info, role, part, password, done, refused, slot=None):
    row = _role_part_row(info, role, part, slot=slot)
    if row is None:
        text = "角色%d·%s 未进阶：存档里没有这个部位" % (
            role + 1, gad.PART_LABELS.get(part, part))
        log("[装备进阶] 注意：" + text)
        refused.append(text)
        return info
    try:
        ok, latest, text = advance_piece(flow, info, row, role, password)
    except Rejected as exc:
        label = "角色%d·%s" % (role + 1, gad.PART_LABELS.get(part, part))
        text = "%s 未进阶：%s，未重试" % (label, exc)
        log("[装备进阶] 注意：" + text)
        refused.append(text)
        return info
    if not ok:
        log("[装备进阶] 注意：" + text)
        refused.append(text)
        return info
    log("[装备进阶] " + text)
    done.append(text)
    emit("GA_STATE", gad.state(latest, da.RECORD_INDEX if slot is None else slot))
    return latest


def farm_task(flow, info, task, role, parts, max_runs, seconds, pickup_supplies,
              batch_names):
    """刷一关直到缺口清零；返回 (最后一次读到的 info, 缺口, 材料名表)。

    每轮结算后都重读背包重算，前面几关顺带掉到的基础材料会直接减到后面几关的
    缺口上；batch_names 收全批材料名，日志里把顺手掉的材料也记下来。
    """
    mid = int(task["mid"])
    boss_room = task.get("bossRoom")
    via_rooms = mf._via_rooms(mid) if boss_room else []
    current = _fresh_task(info, role, parts, mid)
    if not current or not current.get("materials"):
        log("[装备进阶] %s：%s，跳过" % (
            task.get("name") or ("第%d关" % mid),
            "按当前背包已经够下一阶" if not current else "没有可刷材料"))
        return info, {}, _targets(current or task)
    names = _targets(current)
    manual = _manual_text(current)
    room_label = "只打主图"
    if boss_room:
        room_label = "+".join(
            ["主图"] + [name.rsplit("-", 1)[-1] for _, name in via_rooms] + ["普通Boss房"])
    log("[装备进阶] %s(%d) · %s · %s%s" % (
        task.get("name") or ("第%d关" % mid), mid,
        room_label,
        "、".join("%s差%d" % (mat["name"], mat["short"])
                 for mat in current.get("materials") or []) or "无可刷材料",
        ("；另有 %s（需开礼包/手动获取）" % manual) if manual else ""))
    idle = 0
    task_short = {mat["id"]: mat["short"] for mat in current.get("materials") or []}
    for attempt in range(1, max_runs + 1):
        before = gad.bag_counts(info)
        base_rnd, base = mf._create(flow, mid)
        active = (base, base_rnd)
        boss_skipped = 0
        skipped = 0
        try:
            _, _, _, _, skipped = mf._pickup_all(
                flow, base, base_rnd, pickup_supplies=pickup_supplies)
            time.sleep(seconds)
            if boss_room:
                # 必经中间房逐间进、全捡（48 关地宫），掉落并入背包后按缺口重算
                for via_mid, _via_name in via_rooms:
                    via_rnd, via_copy = mf._create(flow, via_mid)
                    active = (via_copy, via_rnd)
                    _, _, _, _, via_skipped = mf._pickup_all(
                        flow, via_copy, via_rnd, pickup_supplies=pickup_supplies)
                    skipped += via_skipped
                    time.sleep(seconds)
                boss_rnd, boss = mf._create(flow, int(boss_room))
                active = (boss, boss_rnd)
                _, _, _, _, boss_skipped = mf._pickup_all(
                    flow, boss, boss_rnd, pickup_supplies=pickup_supplies)
                time.sleep(seconds)
            mf._finish(flow, active[0], active[1], win=0)
            active = None
        except Exception:
            if active is not None:
                try:
                    mf._finish(flow, active[0], active[1], win=0)
                except Exception as cleanup_error:
                    log("[装备进阶] 关闭当前副本失败：%s" % cleanup_error)
            raise
        info = mf._entry(flow)
        after = gad.bag_counts(info)
        fresh = gad.state(info, da.RECORD_INDEX, role=role, parts=parts)
        role_row = _role_row(fresh, role) or {}
        short = _short_map(role_row, mid)
        fresh_task = _task_of(role_row, mid)
        if fresh_task:
            names = _targets(fresh_task)
        text = _gained_text(before, after, batch_names or names)
        task_short = short
        log("[装备进阶] %s 第%d/%d次完成：%s；%s" % (
            task.get("name") or ("第%d关" % mid), attempt, max_runs, text,
            _remaining_text(short, names) if short else "本关可刷材料已齐"))
        if skipped or boss_skipped:
            log("[装备进阶] 注意：背包空间不足，本轮有 %d 件掉落未入包，先停这一关"
                % (sum((skipped or {}).values()) + sum((boss_skipped or {}).values())))
            break
        if not short:
            log("[装备进阶] %s 的%s" % (
                task.get("name") or ("第%d关" % mid),
                "可刷材料已齐；另有 %s 需开礼包/手动获取" % _manual_text(fresh_task or task)
                if _manual_text(fresh_task or task) else "下一阶材料已齐"))
            break
        idle = idle + 1 if text == "本批材料无入包" else 0
        if idle >= IDLE_LIMIT:
            log("[装备进阶] 连续 %d 次本批材料都没入包，停止这一关：可能该材料只在奖励预览里，"
                "需要开材料礼包或手动获取" % idle)
            break
        if attempt % 5 == 0:
            status = mf._slot_status(flow)
            if not status or status.get("status") != 1:
                raise RuntimeError("服务器显示存档状态异常，已停止")
        if attempt < max_runs:
            time.sleep(seconds)
    return info, task_short, names


def advance_ready(flow, info, parts, password="", slot=None):
    """刷完材料后：按防具 > 头盔 > 武器把材料已齐的装备各进阶一次，p1/p2 都算。

    slot 只影响日志/状态里的存档号；批量开荒时显式传入，避免依赖 da.RECORD_INDEX。
    """
    order = [part for part, _label in gad.PARTS if part in parts]
    payload = gad.state(info, da.RECORD_INDEX if slot is None else slot, parts=order)
    roles = [int(item.get("index")) for item in payload.get("roles") or []]
    done, refused = [], []
    sent = 0
    for part in order:
        for role in roles:
            row = _role_part_row(info, role, part, slot=slot)
            if not row or not row.get("canAdvance"):
                continue
            if sent:
                time.sleep(ADVANCE_GAP)
            sent += 1
            info = _advance_one(flow, info, role, part, password, done, refused, slot=slot)
    return info, done, refused


def run_advance(parts, role, password=""):
    """手动进阶：只给指定角色的指定装备格各发一条请求，不刷材料。"""
    if role not in (0, 1):
        raise ValueError("角色只能是 0（角色1）或 1（角色2）")
    ordered = [part for part, _label in gad.PARTS if part in parts]
    if not ordered:
        raise ValueError("请至少指定一件装备（防具/头盔/武器）")
    flow = mf._connect()
    info = None
    result = {"ok": False, "text": "未执行", "done": [], "left": []}
    try:
        slot = mf._slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        info = mf._entry(flow)
        emit("GA_STATE", gad.state(info, da.RECORD_INDEX))
        done, refused = [], []
        for index, part in enumerate(ordered):
            if index:
                time.sleep(ADVANCE_GAP)
            info = _advance_one(flow, info, role, part, password, done, refused)
        result["done"] = done
        result["left"] = refused
        result["ok"] = not refused
        if done and refused:
            result["text"] = "；".join(done) + "；未进阶：" + "；".join(refused)
        elif done:
            result["text"] = "；".join(done)
        else:
            result["text"] = "没有进阶：" + ("；".join(refused) or "没有可进阶的装备")
        log("[装备进阶] " + result["text"])
        return result
    finally:
        if info is not None:
            try:
                emit("GA_STATE", gad.state(info, da.RECORD_INDEX))
            except Exception:
                pass
        flow.disconnect()


def run(parts, role, max_runs, seconds, pickup_supplies=True,
        auto_advance=False, password=""):
    if role not in (0, 1):
        raise ValueError("角色只能是 0（角色1）或 1（角色2）")
    if not 1 <= max_runs <= MAX_RUNS:
        raise ValueError("每关次数须为 1–%d" % MAX_RUNS)
    if seconds < 0:
        raise ValueError("等待时间不能为负数")
    if seconds < SAFE_SECONDS:
        log("[装备进阶] 提示：等待时间低于 %d 秒，请求过快有封号风险，不建议这样设置"
            % SAFE_SECONDS)
    ordered = [part for part, _label in gad.PARTS if part in parts]
    if not ordered:
        raise ValueError("请至少勾选一件装备（防具/头盔/武器）")

    flow = mf._connect()
    info = None
    result = {"ok": False, "text": "未执行", "done": [], "left": []}
    try:
        slot = mf._slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        info = mf._entry(flow)
        payload = gad.state(info, da.RECORD_INDEX, role=role, parts=ordered)
        # 界面用完整载荷：执行只做勾选的角色/部位，但角色页签与三部位表格要一直在
        emit("GA_STATE", gad.state(info, da.RECORD_INDEX))
        role_row = _role_row(payload, role)
        if not role_row:
            raise RuntimeError("存档里没有角色%d" % (role + 1))
        tasks = role_row.get("tasks") or []
        if not tasks:
            log("[装备进阶] 勾选的装备没有要刷的材料（已齐、无下一阶或关卡未通关）")
            if not auto_advance:
                result.update({"ok": True,
                               "text": "勾选的装备没有要刷的材料（已齐、无下一阶或关卡未通关）"})
                return result
        else:
            log("[装备进阶] 槽%d · 角色%d %s · %s · 共 %d 关" % (
                da.RECORD_INDEX, role + 1, role_row.get("name") or "",
                "、".join(gad.PART_LABELS[part] for part in ordered), len(tasks)))
        # 全批材料名：前两关顺手掉的基础材料也按名字记进日志，后一关按最新背包算缺口
        batch_names = {}
        for task in tasks:
            batch_names.update(_targets(task))
        done = []
        for task in tasks:
            mid = int(task["mid"])
            if not task.get("cleared"):
                log("[装备进阶] 跳过 %s：关卡还没通关" % (task.get("name") or mid))
                continue
            if not task.get("materials"):
                # 基础材料已并到后面那关，这里只剩开礼包/手动获取的材料
                manual = _manual_text(task)
                if manual:
                    log("[装备进阶] 跳过 %s：没有可刷材料，另有 %s"
                        % (task.get("name") or mid, manual))
                    result["left"].append("%s：可刷材料已齐，另有 %s 需手动获取"
                                          % (task.get("name") or mid, manual))
                continue
            info, short, names = farm_task(flow, info, task, role, ordered, max_runs,
                                           seconds, pickup_supplies, batch_names)
            if short:
                result["left"].append("%s：%s" % (
                    task.get("name") or mid, _remaining_text(short, names)))
            else:
                manual = _manual_text(task)
                if manual:
                    result["left"].append("%s：可刷材料已齐，另有 %s 需手动获取"
                                          % (task.get("name") or mid, manual))
                else:
                    done.append(task.get("name") or str(mid))
            emit("GA_STATE", gad.state(info, da.RECORD_INDEX))
        advanced, advance_left = [], []
        if auto_advance:
            info, advanced, advance_left = advance_ready(flow, info, ordered, password)
        result["done"] = done
        result["advanced"] = advanced
        result["ok"] = True
        lines = []
        if result["left"]:
            lines.append("本批完成；还没齐：" + "；".join(result["left"]))
        elif done:
            lines.append("材料已齐：" + "、".join(done))
        else:
            lines.append("没有可执行的关卡（勾选的装备材料已齐或关卡未通关）")
        if advanced:
            lines.append("已进阶：" + "；".join(advanced))
        if advance_left:
            lines.append("未进阶：" + "；".join(advance_left))
        result["text"] = "。".join(lines)
        log("[装备进阶] " + result["text"])
        return result
    finally:
        if info is not None:
            try:
                emit("GA_STATE", gad.state(info, da.RECORD_INDEX))
            except Exception:
                pass
        flow.disconnect()


def _parse_parts(raw):
    wanted = [bit.strip() for bit in str(raw or "").replace("，", ",").split(",")
              if bit.strip()]
    unknown = [bit for bit in wanted if bit not in gad.PART_LABELS]
    if unknown:
        raise ValueError("未知装备格：%s（可选 armor,helmet,weapon）" % "、".join(unknown))
    return [part for part, _label in gad.PARTS if part in wanted]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", required=True,
                        help="装备格，逗号分隔：armor,helmet,weapon（按防具>头盔>武器的顺序执行）")
    parser.add_argument("--role", type=int, choices=(0, 1), default=0,
                        help="角色槽位：0=角色1，1=角色2")
    parser.add_argument("--slot", type=int, choices=range(8), default=None,
                        help="存档槽位(0-7)；不传则用环境/账号文件里的槽位")
    parser.add_argument("--max-runs", type=int, default=MAX_RUNS,
                        help="每关最多刷几次（1-%d）" % MAX_RUNS)
    parser.add_argument("--seconds", type=float, default=SAFE_SECONDS,
                        help="每次拾取后的等待秒数，默认 %d" % SAFE_SECONDS)
    parser.add_argument("--skip-supplies", action="store_true",
                        help="不领取萝卜、蟠桃、蓝瓶、蓝壶")
    parser.add_argument("--advance", action="store_true",
                        help="只进阶指定角色/装备格的材料已齐装备，不刷材料")
    parser.add_argument("--auto-advance", action="store_true",
                        help="刷材料结束后，把材料已齐的装备各进阶一次（p1/p2 都算）")
    parser.add_argument("--password", default="",
                        help="二级密码，只随这一次请求发送，不写日志")
    args = parser.parse_args()
    try:
        parts = _parse_parts(args.parts)
    except ValueError as exc:
        parser.error(str(exc))
    mf.use_slot(args.slot)
    try:
        if args.advance:
            result = run_advance(parts, args.role, args.password or "")
        else:
            result = run(parts, args.role, args.max_runs, args.seconds,
                         not args.skip_supplies, auto_advance=args.auto_advance,
                         password=args.password or "")
    except Exception as exc:
        log("[装备进阶] 已停止：%s" % exc)
        emit("GA_ERROR", {"error": str(exc)})
        raise SystemExit(1)
    emit("GA_RESULT", result)


if __name__ == "__main__":
    main()
