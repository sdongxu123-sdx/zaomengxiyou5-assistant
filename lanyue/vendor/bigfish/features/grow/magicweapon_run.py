# -*- coding: utf-8 -*-
r"""法宝 编排层：只读状态 + 三个动作（装备 / 卸下 / 升级）。

Web 工具箱「角色养成 → 法宝」页靠这里的 __MW_*__ 标记事件渲染：
  __MW_STATE__   只读状态（已装备 + 背包里的全部法宝，含属性/成长/五行/灵符）
  __MW_RESULT__  一次动作的结果（附最新 state）
  __MW_ERROR__   执行失败
命令行默认只打几行摘要，加 --verbose 打印完整文字表格。

动作与路由（见 docs/api-analysis/系统-法宝.md）：
  装备  scene.characterHandler.putOnEquip   {entityId, type:"amulet", index:0|1}
  卸下  scene.characterHandler.takeOffEquip {part:"amulet", type:"amulet", index:0|1}
  升级  scene.magicWeaponHandler.upgrade    {entityId, password}

安全约束：
  - 每个动作最多发送一条请求，被服务器拒绝或超时都不重发。
  - 升级只在「材料/灵魂都够、且不含点券档」时发送；点券升级（type:1）本页不做，
    也不调用任何 fastBuy / buy 路由。
  - 二级密码只放进这一次请求体，不写日志、不写事件、不写结果文本。
  - 发请求前用只读存档做预检：法宝是否在存档里、角色槽位是否对、该角色身上的
    法宝是否有 CD；任一不过就直接拒绝，不发请求。
  - 写请求回包只回实体号（装备/卸下）或单个法宝节点（升级），本地按回包搬运节点，
    不再重新进档，避免多一次登录进档读取。

用法示例：
  python magicweapon_run.py
  python magicweapon_run.py --equip 123456 --role 1 --apply
  python magicweapon_run.py --unequip 123456 --apply
  python magicweapon_run.py --upgrade 123456 --password 123456 --apply
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
import magicweapon_data as mw                   # noqa: E402

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da                         # noqa: E402
import events                                   # noqa: E402
import reply as replies                         # noqa: E402
import session                                  # noqa: E402

EQUIP_ROUTE = "scene.characterHandler.putOnEquip"
UNEQUIP_ROUTE = "scene.characterHandler.takeOffEquip"
UPGRADE_ROUTE = "scene.magicWeaponHandler.upgrade"


def connect():
    return session.connect({"uid": da.UID, "username": da.USERNAME,
                            "cookies": da.COOKIES})


def entry(flow):
    return session.enter(flow, da.RECORD_INDEX)


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit(kind, payload, default=str)


# 原样回包只在「调试输出」开启时打印（webui 会给本脚本追加 --verbose）。
RAW_DUMP = False
_DUMP_KEEP = 6
_DUMP_LAST = {}


def _leaf(obj):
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
    if isinstance(obj, dict) and len(obj) > 1 and depth < 2:
        for key, value in obj.items():
            _lines("%s.%s" % (path, key), value, out, depth + 1)
        return
    out.append("%s = %s" % (path, json.dumps(
        _leaf(obj), ensure_ascii=False, default=str)))


def dump(tag, obj):
    """打印原样数据；同一次动作里内容没变就不重复刷。"""
    if not RAW_DUMP:
        return
    lines = []
    _lines(tag, obj, lines)
    if _DUMP_LAST.get(tag) == lines:
        return
    _DUMP_LAST[tag] = lines
    for line in lines:
        log("[法宝·原始] %s" % line)


def checked(reply, action):
    """服务器拒绝时抛错；调用方不重试。502 单独说是二级密码问题。"""
    if isinstance(reply, dict) and reply.get("code") == 502:
        raise RuntimeError("%s失败：二级密码错误（502）" % action)
    return replies.expect(reply, action)


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


# ---------- 本地合并回包（不重新进档） ----------

def _bag_map(info):
    bag = info.setdefault("bag", {})
    nodes = bag.get("magicWeapon")
    if not isinstance(nodes, dict):
        nodes = {}
        if isinstance(bag.get("magicWeapon"), list):
            for node in bag["magicWeapon"]:
                if isinstance(node, dict) and node.get("entityId"):
                    nodes[str(node["entityId"])] = node
        bag["magicWeapon"] = nodes
    return nodes


def _role_equipment(info, role_index):
    key = "p%d" % (int(role_index) + 1)
    return (info.get(key) or {}).get("equipments") or {}


def apply_equip(info, row, role_index, reply):
    """装备回包只给 equipEntityId/oldEntityId/index，本地把节点从背包搬到角色身上。"""
    merged = copy.deepcopy(info)
    eid = str(reply.get("equipEntityId") or row.get("entityId") or "")
    if not eid:
        return info, False
    bag = _bag_map(merged)
    node = bag.pop(eid, None)
    equips = merged.setdefault("p%d" % (int(role_index) + 1), {}).setdefault(
        "equipments", {})
    old = equips.get("amulet")
    if node is None:
        if old and str(old.get("entityId")) == eid:
            return merged, True
        return info, False
    if old and str(old.get("entityId")) != eid:
        bag[str(old.get("entityId"))] = old
    equips["amulet"] = node
    return merged, True


def apply_unequip(info, row, role_index, reply):
    """卸下回包只给 entityId/index，本地把节点从角色身上挪回背包。"""
    merged = copy.deepcopy(info)
    eid = str(reply.get("entityId") or row.get("entityId") or "")
    index = _int(reply.get("index"), role_index)
    node = _role_equipment(merged, index).get("amulet")
    if node is None or str(node.get("entityId")) != eid:
        node = None
        for candidate in range(len(mw.ROLE_KEYS)):
            item = _role_equipment(merged, candidate).get("amulet")
            if item and str(item.get("entityId")) == eid:
                node = item
                index = candidate
                break
        if node is None:
            return info, False
    equips = merged.setdefault("p%d" % (int(index) + 1), {}).setdefault(
        "equipments", {})
    equips.pop("amulet", None)
    _bag_map(merged)[eid] = node
    return merged, True


def apply_upgrade(info, reply):
    """升级回包带新的 magicWeapon 节点，原地替换已装备或背包里的那一份。"""
    node = (reply or {}).get("magicWeapon")
    if not isinstance(node, dict) or not node.get("entityId"):
        return info, False
    eid = str(node.get("entityId"))
    merged = copy.deepcopy(info)
    placed = False
    for candidate in range(len(mw.ROLE_KEYS)):
        equips = _role_equipment(merged, candidate)
        item = equips.get("amulet")
        if item and str(item.get("entityId")) == eid:
            merged["p%d" % (candidate + 1)]["equipments"]["amulet"] = node
            placed = True
    bag = _bag_map(merged)
    if eid in bag:
        bag[eid] = node
        placed = True
    return (merged if placed else info), placed


# ---------- 页面载荷 ----------

def state_payload(info, slot=None):
    return mw.state(info, slot)


def state_only(info, slot=None):
    """界面随存档预读用的形状：只算状态，不打原始日志。"""
    return state_payload(info, slot)


def print_status(payload):
    log("存档: %s（槽位 %s）｜法宝 %d 件，已装备 %d 件" % (
        payload.get("recordName") or "-", payload.get("slot"),
        (payload.get("summary") or {}).get("total", 0),
        len((payload.get("summary") or {}).get("equipped") or [])))
    for row in payload.get("amulets") or []:
        attr = " ".join("%s %s" % (a["label"], a["text"]) for a in row.get("attrs") or [])
        log("  %s Lv%s %s｜%s｜%s" % (
            row.get("name"), row.get("level"), row.get("quality", {}).get("name"),
            row.get("equippedText") or "背包",
            attr))
        up = row.get("upgrade") or {}
        if up.get("maxed"):
            log("        升级：%s" % (up.get("reason") or "已满级"))
        else:
            costs = " + ".join("%s %s/%s" % (c["name"], c["have"], c["need"])
                               for c in up.get("costs") or []) or "无"
            log("        升级 → Lv%s：%s%s" % (
                up.get("toLevel"), costs,
                "" if up.get("enough") else "（%s）" % (up.get("reason") or "不足")))


# ---------- 动作 ----------

def _role_name(info, index):
    role = next((r for r in mw.roles(info) if r["index"] == index), None)
    return role["name"] if role else ""


def _check_role(info, role_index):
    if role_index not in (0, 1):
        return "角色槽位只能是 0（角色1）或 1（角色2）"
    if not _role_name(info, role_index):
        return "存档里没有角色%d" % (role_index + 1)
    return ""


def _check_cd(info, role_index):
    node = mw.equipped_node(info, role_index)
    cd = _int((node or {}).get("cd"), 0) or 0
    if cd > 0:
        return "角色%d 身上的法宝 CD 未到（cd=%s），客户端同样不让操作" % (
            role_index + 1, cd)
    return ""


def do_equip(flow, info, entity_id, role, apply=False):
    payload = state_payload(info, da.RECORD_INDEX)
    row = mw.find(payload, entity_id)
    if row is None:
        return False, "预检停止：存档里找不到这件法宝（%s）" % entity_id, info, None
    if not row.get("canEquip"):
        return False, "预检停止：这件法宝已经穿在%s身上" % (
            row.get("equippedText") or "角色"), info, None
    if role is None:
        return False, "装备需要指定 --role 0|1（角色1 / 角色2）", info, None
    err = _check_role(info, role)
    if err:
        return False, "预检停止：%s" % err, info, None
    err = _check_cd(info, role)
    if err:
        return False, "预检停止：%s" % err, info, None
    try:
        body = mw.equip_args(row, role)
    except ValueError as exc:
        return False, "预检停止：%s" % exc, info, None
    old = mw.equipped_node(info, role)
    old_text = ("替换 %s" % old.get("name")) if old else "该角色当前空着"
    head = "%s Lv%s → 角色%d %s（%s）" % (
        row.get("name"), row.get("level"), role + 1,
        _role_name(info, role), old_text)
    if not apply:
        return False, "预演：将装备 %s，加 --apply 执行" % head, info, None
    log("[法宝] 装备 %s → 发送一次 %s" % (head, EQUIP_ROUTE))
    try:
        reply = checked(flow.request(EQUIP_ROUTE, body), "装备")
    except Exception as exc:
        return False, str(exc) + "；未重试", info, None
    dump("%s 服务器原始回复" % EQUIP_ROUTE, reply)
    latest, ok = apply_equip(info, row, role, reply)
    if not ok:
        return (True, "服务器已接受装备 %s；回包字段不全，本地没能搬动节点，请点「读取法宝」刷新"
                % head, info, reply)
    return True, "已装备 %s" % head, latest, reply


def do_unequip(flow, info, entity_id, role, apply=False):
    payload = state_payload(info, da.RECORD_INDEX)
    row = mw.find(payload, entity_id)
    if row is None:
        return False, "预检停止：存档里找不到这件法宝（%s）" % entity_id, info, None
    if row.get("equipped") is None:
        return False, "预检停止：这件法宝没有穿在身上", info, None
    equipped_role = int(row["equipped"])
    if role is not None and int(role) != equipped_role:
        return False, ("预检停止：这件法宝穿在角色%d身上，与指定的角色%d不一致"
                       % (equipped_role + 1, int(role) + 1)), info, None
    err = _check_cd(info, equipped_role)
    if err:
        return False, "预检停止：%s" % err, info, None
    try:
        body = mw.unequip_args(row, equipped_role)
    except ValueError as exc:
        return False, "预检停止：%s" % exc, info, None
    head = "%s Lv%s ← 角色%d %s" % (
        row.get("name"), row.get("level"), equipped_role + 1,
        _role_name(info, equipped_role))
    if not apply:
        return False, "预演：将从角色身上卸下 %s，加 --apply 执行" % head, info, None
    log("[法宝] 卸下 %s → 发送一次 %s" % (head, UNEQUIP_ROUTE))
    try:
        reply = checked(flow.request(UNEQUIP_ROUTE, body), "卸下")
    except Exception as exc:
        return False, str(exc) + "；未重试", info, None
    dump("%s 服务器原始回复" % UNEQUIP_ROUTE, reply)
    latest, ok = apply_unequip(info, row, equipped_role, reply)
    if not ok:
        return (True, "服务器已接受卸下 %s；回包字段不全，本地没能搬动节点，请点「读取法宝」刷新"
                % head, info, reply)
    return True, "已卸下 %s" % head, latest, reply


def do_upgrade(flow, info, entity_id, password, apply=False):
    payload = state_payload(info, da.RECORD_INDEX)
    row = mw.find(payload, entity_id)
    if row is None:
        return False, "预检停止：存档里找不到这件法宝（%s）" % entity_id, info, None
    up = row.get("upgrade") or {}
    if up.get("maxed"):
        return False, "预检停止：%s" % (up.get("reason") or "已满级"), info, None
    if up.get("paid"):
        return False, "预检停止：%s" % (up.get("reason") or "消耗含点券"), info, None
    if not up.get("enough"):
        costs = " + ".join("%s %s/%s" % (c["name"], c["have"], c["need"])
                           for c in up.get("costs") or [])
        return False, "预检停止：材料/灵魂不足（%s）" % costs, info, None
    head = "%s Lv%s → Lv%s" % (row.get("name"), row.get("level"),
                               up.get("toLevel"))
    if not apply:
        costs = " + ".join("%s %s/%s" % (c["name"], c["have"], c["need"])
                           for c in up.get("costs") or [])
        return False, "预演：将升级 %s，消耗 %s，加 --apply 执行" % (head, costs), \
            info, None
    # 二级密码只放进请求体；日志与事件里都不出现。
    body = {"entityId": row["entityId"], "password": password or ""}
    log("[法宝] 升级 %s → 发送一次 %s" % (head, UPGRADE_ROUTE))
    try:
        reply = checked(flow.request(UPGRADE_ROUTE, body), "升级")
    except Exception as exc:
        return False, str(exc) + "；未重试", info, None
    dump("%s 服务器原始回复" % UPGRADE_ROUTE, reply)
    latest, ok = apply_upgrade(info, reply)
    node = reply.get("magicWeapon") if isinstance(reply, dict) else None
    if ok and isinstance(node, dict):
        text = "已升级：%s Lv%s（成长 %s）" % (
            node.get("name") or row.get("name"), node.get("level"),
            node.get("growthRate", node.get("growth", "未下发")))
    elif ok:
        text = "服务器已接受升级 %s；回包没有新的法宝节点，请点「读取法宝」刷新" % head
    else:
        text = "服务器已接受升级 %s；本地没能定位这件法宝，请点「读取法宝」刷新" % head
    return True, text, latest, reply


def main(argv):
    global RAW_DUMP
    apply_ = "--apply" in argv
    RAW_DUMP = "--verbose" in argv
    entity = _arg(argv, "--entity") or _arg(argv, "--equip") \
        or _arg(argv, "--unequip") or _arg(argv, "--upgrade")
    raw_role = _arg(argv, "--role")
    try:
        role = int(raw_role) if raw_role is not None else None
    except (TypeError, ValueError):
        role = None
    action = ("equip" if "--equip" in argv else
              "unequip" if "--unequip" in argv else
              "upgrade" if "--upgrade" in argv else "")
    flow = connect()
    try:
        info = entry(flow)
        if action == "equip":
            ok, text, latest, _reply = do_equip(flow, info, entity, role, apply_)
        elif action == "unequip":
            ok, text, latest, _reply = do_unequip(flow, info, entity, role, apply_)
        elif action == "upgrade":
            ok, text, latest, _reply = do_upgrade(
                flow, info, entity, _arg(argv, "--password"), apply_)
        else:
            payload = state_payload(info, da.RECORD_INDEX)
            emit("MW_STATE", payload)
            print_status(payload)
            return 0
        if action:
            emit("MW_RESULT", {"action": action, "ok": bool(ok),
                               "applied": apply_, "text": text,
                               "entityId": entity})
            emit("MW_STATE", state_payload(latest, da.RECORD_INDEX))
        log("[法宝] %s" % text)
        return 0 if ok else 1
    except (Exception, SystemExit) as exc:
        log("[法宝] 执行失败：%s" % exc)
        emit("MW_ERROR", {"error": str(exc)})
        return 1
    finally:
        flow.disconnect()


def _arg(argv, flag):
    if flag in argv:
        index = argv.index(flag)
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
