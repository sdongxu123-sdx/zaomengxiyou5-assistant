# -*- coding: utf-8 -*-
"""洗练 编排层（五系统免费洗练，绝不消耗点券）。

用法（默认只读，真正洗练必须显式加 --apply）：
  （无参）                          只读：各系统今日免费额度 + 可洗对象 + 材料
  --list                            同上（显式）
  --system feather                  只看某系统
  --system feather --apply          对该系统第一个可洗对象执行一次免费洗练
  --system jingpo --target 312 --apply  指定对象（pos 或 entityId 前几位/名字）
  --all-free --apply                把所有系统的免费次数都用掉（各一次）
  --password 123456                 二级密码（洗练必需）
  --ui                              以 __WASH_*__ 事件回传界面（供 Web 面板用）

点券保护：只走免费档（灵符 type=2 / 阵眼精魄 index=2），材料不足直接拒绝，
          永不调用 fastBuy / 购买路由。免费档锁定词条不额外消耗。
"""
import copy
import json
import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import wash_api as api    # noqa: E402
import wash_data as wd    # noqa: E402

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da  # noqa: E402
import events  # noqa: E402
import session  # noqa: E402
from runtime_paths import config_path

# 可选：用 --account <名> 指定 config/ 下的 account_<名>.local.json，
# 不改动工具箱的 account.local.json。
_ACCT = {
    "uid": da.UID,
    "username": da.USERNAME,
    "record_index": da.RECORD_INDEX,
    "cookies": da.COOKIES,
}


def use_account(name):
    """加载本目录下的 account_<name>.local.json 覆盖默认账号。"""
    path = config_path("account_%s.local.json" % name)
    if not os.path.exists(path):
        raise RuntimeError("找不到账号文件 %s" % path)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    _ACCT.update({
        "uid": data["uid"],
        "username": data["username"],
        "record_index": int(data.get("record_index", 0)),
        "cookies": data["cookies"],
    })
    return _ACCT


def use_slot(slot):
    """覆盖存档槽位。"""
    _ACCT["record_index"] = int(slot)
    return _ACCT


def connect():
    return session.connect(_ACCT)


def entry(flow):
    return session.enter(flow, _ACCT["record_index"])


def candidates(info, system, config_dir=wd.DEFAULT_CONFIG_DIR):
    """某系统的可洗对象列表。"""
    return wd.candidates(info, system, config_dir)


def get_status(info, config_dir=wd.DEFAULT_CONFIG_DIR):
    """CLI 用的汇总；形状沿用旧版（quota / candidates 两个字典）。"""
    st = wd.state(info, None, config_dir)
    st["name"] = st["recordName"]
    st["quota"] = {key: row["quota"] for key, row in st["systems"].items()}
    st["candidates"] = {key: row["candidates"] for key, row in st["systems"].items()}
    return st


def state_payload(info, slot=None, config_dir=wd.DEFAULT_CONFIG_DIR):
    """Web 面板状态：五个系统的配额、能力与候选对象；零额外请求。"""
    return wd.state(info, slot, config_dir)


def state_only(info, slot=None):
    return state_payload(info, slot)


def emit(kind, payload):
    events.emit("WASH_%s" % kind, payload)


def _print_status(st, only=None):
    print("存档: %s  VIP%s" % (st["name"], st["vip"]))
    print("\n=== 今日免费洗练额度 ===")
    print("  %-10s %-8s %-8s %-8s %s" % ("系统", "总额", "已用", "可用", "路由"))
    for key, label in wd.SYSTEMS.items():
        if only and key != only:
            continue
        q = st["quota"][key]
        shared = "（与%s共用）" % wd.SYSTEMS[q["sharedWith"]] if q.get("sharedWith") else ""
        print("  %-10s %-8s %-8s %-8s %s%s"
              % (label, q["freeTotal"], q["freeUsed"], q["freeLeft"], q["route"], shared))

    if not only:
        print("\n=== 洗练材料 ===")
        for key, m in sorted(st["materials"].items()):
            print("  %-12s %-16s = %s" % (key, m["name"], m["count"]))

    print("\n=== 可洗对象 ===")
    for key, label in wd.SYSTEMS.items():
        if only and key != only:
            continue
        rows = st["candidates"][key]
        print("  %s: %d 个" % (label, len(rows)))
        for r in rows[:10]:
            extra = ""
            if r.get("source") == "inlay":
                extra = " [%s%s%s]" % (
                    "佩戴中·" if r.get("hostEquipped") else "",
                    r.get("hostName", ""),
                    ("·" + r["posText"]) if r.get("posText") else "")
            if r.get("material"):
                extra += " 材料=%s×%s" % (r["material"]["name"], r["material"]["count"])
            print("     %-8s %-16s %s%s"
                  % (r.get("pos", ""), r.get("name", ""), r["entityId"], extra))
        if len(rows) > 10:
            print("     ... 还有 %d 个" % (len(rows) - 10))


def pick_target(info, system, target=None, config_dir=wd.DEFAULT_CONFIG_DIR):
    """挑一个目标对象。target 可以是位置码/entityId 片段/名字片段。"""
    rows = candidates(info, system, config_dir)
    if not rows:
        return None, "没有可洗对象"
    if not target:
        return rows[0], ""
    t = str(target)
    # entityId 精确匹配优先：阵位码和短 eid 可能都是几位数字，先认准唯一键
    for r in rows:
        if t == str(r.get("entityId")):
            return r, ""
    for r in rows:
        if t == str(r.get("pos")) or t in str(r.get("entityId")) or t in str(r.get("name")):
            return r, ""
    return None, "找不到匹配 %r 的可洗对象（共 %d 个）" % (target, len(rows))


def _merge_counters(info, *replies):
    """把回包里的 everyDaySetting 计数并回本地存档，避免再进一次档。"""
    merged = {}
    for raw in replies:
        if isinstance(raw, dict) and isinstance(raw.get("everyDaySetting"), dict):
            merged.update(raw["everyDaySetting"])
    if not merged:
        return info
    latest = copy.deepcopy(info)
    current = dict(latest.get("everyDaySetting") or {})
    current.update(merged)
    latest["everyDaySetting"] = current
    return latest


def _put_node(container, eid, node):
    if isinstance(container, dict):
        if eid in container:
            container[eid] = node
            return True
        return False
    if isinstance(container, list):
        for index, item in enumerate(container):
            if isinstance(item, dict) and str(item.get("entityId")) == eid:
                container[index] = node
                return True
    return False


def _put_inlay(host, eid, node):
    """在宿主的 inlay 里替换同一 entityId 的节点。"""
    inlay = host.get("inlay") if isinstance(host, dict) else None
    if isinstance(inlay, dict):
        for pos, item in list(inlay.items()):
            if isinstance(item, dict) and str(item.get("entityId")) == eid:
                inlay[pos] = node
                return True
    elif isinstance(inlay, list):
        for index, item in enumerate(inlay):
            if isinstance(item, dict) and str(item.get("entityId")) == eid:
                inlay[index] = node
                return True
    return False


def _inlay_hosts(info, bag_key, equip_part):
    """身上装备的 + 背包里可能承载镶嵌物的宿主（翅膀/法宝同构）。"""
    for key in ("p1", "p2"):
        host = (((info.get(key) or {}).get("equipments") or {})).get(equip_part)
        if isinstance(host, dict):
            yield host
    bag = (info.get("bag") or {}).get(bag_key)
    hosts = bag.values() if isinstance(bag, dict) else (bag or [])
    for host in hosts:
        if isinstance(host, dict):
            yield host


def _apply_node(info, system, entity_id, node):
    """把新洗出的节点写回背包/装备位/inlay/阵位；定位不到就原样返回。"""
    eid = str(entity_id)
    latest = copy.deepcopy(info)
    bag = latest.get("bag") or {}
    if system == "magic":
        placed = False
        for key in ("p1", "p2"):
            equipments = ((latest.get(key) or {}).get("equipments") or {})
            item = equipments.get("amulet")
            if isinstance(item, dict) and str(item.get("entityId")) == eid:
                equipments["amulet"] = node
                placed = True
        placed = _put_node(bag.get("magicWeapon"), eid, node) or placed
        return latest if placed else info
    if system == "rune":
        placed = False
        for host in _inlay_hosts(latest, "magicWeapon", "amulet"):
            if _put_inlay(host, eid, node):
                placed = True
                break
        placed = _put_node(bag.get("rune"), eid, node) or placed
        return latest if placed else info
    if system == "feather":
        placed = False
        for host in _inlay_hosts(latest, "wing", "wing"):
            if _put_inlay(host, eid, node):
                placed = True
                break
        placed = _put_node(bag.get("feather"), eid, node) or placed
        return latest if placed else info
    for pos, item in list((latest.get("formation") or {}).items()):
        if isinstance(item, dict) and str(item.get("entityId")) == eid:
            latest["formation"][pos] = node
            return latest
    return info


def _washed_rows(system, node):
    """洗出的词条；羽毛额外带颜色与配表范围，供结果卡片直接渲染。"""
    if not isinstance(node, dict):
        return []
    cfg = wd.feather_config(node) if system == "feather" else None
    return wd.attr_rows(node, cfg)


def do_free(flow, info, system, target=None, password=None, lock=None,
            replace=True, config_dir=wd.DEFAULT_CONFIG_DIR):
    """对一个系统执行一次免费洗练 + 保存/替换确认。

    lock:    要锁定的词条名列表（锁住的词条不重洗、保持原值；免费档不额外消耗）
    replace: True=保存新词条；False=保留旧词条（回退）
    返回 (ok, message, raw, latest_info, extra)
    """
    # 未设置二级密码的账号发送空字符串，由服务器判断是否需要密码。
    password = password or ""
    # 先校验"锁定"能力，再查额度，这样能给出更准确的报错
    if lock and not wd.can_lock(system):
        return False, ("%s 不能锁定词条：%s，请去掉 --lock"
                       % (wd.SYSTEMS.get(system, system),
                          wd.no_lock_reason(system))), None, info, {}
    vip_table = wd.load_vip(config_dir)
    keep_ok = wd.can_keep(system, info, vip_table)
    auto = wd.auto_replace(system) or not keep_ok
    quota = wd.wash_quota(info, vip_table, config_dir)
    q = quota.get(system) or {}
    if q.get("freeTotal", 0) <= 0:
        return False, "%s 当前VIP%d未开放免费额度，跳过" % (
            wd.SYSTEMS[system], wd.vip_level(info)), None, info, {}
    if q.get("freeLeft", 0) <= 0:
        return False, ("%s 今日免费次数已用完（%d/%d），不执行"
                       % (q.get("name", system), q.get("freeUsed", 0),
                          q.get("freeTotal", 0))), None, info, {}
    row, err = pick_target(info, system, target, config_dir)
    if row is None:
        return False, err, None, info, {}

    # 1) 洗练
    ok, msg, raw = api.free_wash(flow, system, row["entityId"], password,
                                 quota, lock=lock)
    if not ok:
        return False, msg, raw, info, {"system": system,
                                       "name": row.get("name"),
                                       "entityId": row["entityId"]}
    new_node = api.new_item(raw)
    detail = api.attr_text(new_node) if new_node else ""
    head = "%s：%s %s" % (q.get("name", system), row.get("name", ""),
                          row["entityId"])
    lines = [head]
    if lock:
        lines.append("  锁定词条: %s（免费档不额外消耗）" % "/".join(lock))
    if detail:
        lines.append("  洗出: %s" % detail)

    latest = _merge_counters(info, raw)
    mode = "auto" if auto else ("save" if replace else "keep")
    need_replace = (raw or {}).get("needReplace") if isinstance(raw, dict) else None
    final_node = None
    if not replace and not keep_ok:
        lines.append("  %s 免费档直接覆盖，不能保留旧词条" % wd.SYSTEMS.get(system, system))

    # 2) 保存 / 替换
    if auto:
        lines.append("  免费档直接替换，无保存/回退")
        final_node = new_node
    elif need_replace is False:
        mode = "auto"
        lines.append("  服务器已直接替换（needReplace=false）")
        final_node = new_node
    else:
        cok, cmsg, craw = api.confirm_wash(flow, system, row["entityId"],
                                           password, replace=replace)
        lines.append("  %s" % cmsg)
        latest = _merge_counters(latest, craw)
        if not cok:
            return False, "\n".join(lines), raw, latest, {
                "system": system, "name": row.get("name"),
                "entityId": row["entityId"], "mode": mode,
                "washed": _washed_rows(system, new_node)}
        if replace:
            final_node = api.new_item(craw) if isinstance(craw, dict) else None
            final_node = final_node or new_node

    if not replace and keep_ok:
        final_node = None
    if isinstance(final_node, dict):
        latest = _apply_node(latest, system, row["entityId"], final_node)
        mode_text = {"auto": "已自动替换",
                     "save": "已保存新词条",
                     "keep": "已保留旧词条"}.get(mode, "已处理")
    elif mode == "keep":
        mode_text = "已保留旧词条（未改动物件）"
    else:
        mode_text = "服务器已接受，但回包没有新词条，请刷新确认"
    lines.append("  结果: %s" % mode_text)

    extra = {"system": system, "name": row.get("name"),
             "entityId": row["entityId"], "mode": mode,
             "needReplace": need_replace,
             "washed": _washed_rows(system, new_node)}
    return True, "\n".join(lines), raw, latest, extra


def plan(flow, info, system, target=None, lock=None, replace=True,
         config_dir=wd.DEFAULT_CONFIG_DIR):
    """只读：打印该系统这次会发哪些请求（不发），便于核对锁定与保存逻辑。"""
    row, err = pick_target(info, system, target, config_dir)
    if row is None:
        return err
    route, args = wd.free_call(system, row["entityId"], lock=lock)
    c_route, c_args = wd.confirm_call(system, row["entityId"], replace)
    auto = wd.auto_replace(system) or not wd.can_keep(system, info)
    lines = ["%s 目标: %s %s" % (wd.SYSTEMS.get(system, system),
                                row.get("name", ""), row["entityId"])]
    lockable = row.get("lockable") or []
    if lockable:
        lines.append("  可锁词条: %s" % "/".join(
            wd.ATTR_LABELS.get(a, a) for a in lockable))
    lines.append("  ① 洗练 %s" % route)
    lines.append("     参数 %s  (+password)" % json.dumps(args, ensure_ascii=False))
    if not wd.can_lock(system):
        lines.append("     注意：该系统不能锁定词条 —— %s" % wd.no_lock_reason(system))
    elif lock:
        lines.append("     锁定 %s（免费档不额外消耗材料/点券）" % "/".join(lock))
    if auto:
        lines.append("  ② 免费档直接替换，无保存/回退选项")
    elif c_route:
        lines.append("  ② %s %s" % ("保存新词条" if replace else "保留旧词条", c_route))
        lines.append("     参数 %s  (+password)" % json.dumps(c_args, ensure_ascii=False))
    else:
        lines.append("  ② 无需确认（服务端洗练时已直接落袋）")
    return "\n".join(lines)


def _get_arg(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main(argv):
    apply_ = "--apply" in argv
    ui = "--ui" in argv
    password = _get_arg(argv, "--password")
    only = _get_arg(argv, "--system")
    target = _get_arg(argv, "--target")
    account = _get_arg(argv, "--account")
    slot = _get_arg(argv, "--slot")
    lock_arg = _get_arg(argv, "--lock")
    keep = "--keep" in argv            # 保留旧词条（回退），默认保存新词条
    lock = [x.strip() for x in lock_arg.split(",")] if lock_arg else None
    if account:
        use_account(account)
    if slot is not None:
        use_slot(slot)

    flow = None
    try:
        flow = connect()
        info = entry(flow)
        current_slot = _ACCT["record_index"]
        if not apply_:
            if ui:
                emit("STATE", state_payload(info, current_slot))
            _print_status(get_status(info), only)
            if only:
                print("\n=== 这次会发的请求（只读预演，不会执行）===")
                print(plan(flow, info, only, target, lock=lock, replace=not keep))
            print("\n（只读模式；确认后加 --apply，并带 --password <二级密码>）")
            print("提示：绝不会消耗点券 —— 只走免费档，材料不足直接拒绝。")
            print("      锁定词条用 --lock 属性名1,属性名2（免费档锁定不额外消耗）")
            print("      保存新词条=默认；保留旧词条加 --keep（仅羽毛 V8+ / 精魄 / 阵眼有效）")
            return 0
        systems = [only] if only else list(wd.SYSTEMS)
        if only and only not in wd.SYSTEMS:
            print("未知系统 %s，可选: %s" % (only, list(wd.SYSTEMS)))
            return 0
        all_ok = True
        for sys_key in systems:
            if only is None and "--all-free" not in argv:
                break
            ok, msg, raw, latest, extra = do_free(
                flow, info, sys_key, target, password, lock=lock,
                replace=not keep)
            print(("[OK] " if ok else "[--] ") + msg)
            all_ok = all_ok and ok
            info = latest
            if ui:
                payload = dict(extra or {})
                payload.update({"action": "free", "ok": bool(ok),
                                "applied": bool(ok), "slot": current_slot,
                                "text": msg})
                emit("RESULT", payload)
                emit("STATE", state_payload(info, current_slot))
        return 0 if all_ok else 1
    except (Exception, SystemExit) as exc:
        if ui:
            emit("ERROR", {"error": str(exc), "slot": _ACCT["record_index"]})
        print("[洗练] 执行失败：%s" % exc)
        return 1
    finally:
        if flow is not None:
            flow.disconnect()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
