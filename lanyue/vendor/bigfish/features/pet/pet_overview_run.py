# -*- coding: utf-8 -*-
r"""灵宠一览 编排层：读一次存档，展示灵宠（含身上携带的）与前三只的进阶材料缺口。

零写请求、零额外请求：入口 info 里已经有 bag.pet、p1/p2.equipments.pet、
pet.equipments、petTeam、bag.item、dungeon 次数，客户端自己也是这么算的。
Web 页面靠 __PL_STATE__ 标记渲染；命令行只打几行摘要，--verbose 打完整表格。

用法示例：
  python pet_overview_run.py                连接账号读一次存档
  python pet_overview_run.py --info F.json  离线解析一份 info（回包或存档副本）

--info 文件可以是 entry 回包 {"info": {...}}，也可以直接是 info 本体；
纯离线路径不加载 pypomelo，避免测试时碰账号和网络。
"""
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path
import events                                   # noqa: E402
import pet_overview_data as pod                 # noqa: E402


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit(kind, payload)


def state_only(info, slot=None):
    """界面随存档预读用的形状：只算状态，不连接、不打原始日志。"""
    return pod.state(info, slot)


def _pct(value):
    if value is None:
        return "掉率未知"
    return "单次 %.1f%%" % (value * 100.0)


def _equip_text(pet):
    parts = []
    for item in pet["equipments"]:
        if item.get("empty"):
            parts.append("%s空" % item["slotLabel"])
        else:
            parts.append("%s %s Lv%s" % (item["slotLabel"], item["name"],
                                         item["level"] if item["level"] is not None else "-"))
    return "｜".join(parts)


def _badge(pet):
    badges = []
    if pet["team"]:
        badges.append("上阵")
    if pet["carried"]:
        badges.append("携带·%s" % pet["carried"])
    return "（%s）" % "、".join(badges) if badges else ""


def print_status(status):
    plan = status["plan"]
    log("存档: %s（槽位 %s）｜灵宠 %d 只｜今日神兽森林剩余 %d/%d" % (
        status["recordName"] or "-", status["slot"], len(plan["pets"]),
        plan["todayLeft"], plan["dailyMax"]))
    for pet in plan["pets"]:
        character = pet["character"]["name"] or "性格未知"
        log("  %s Lv%s 战力 %s%s 性格 %s" % (
            pet["name"], pet["level"] if pet["level"] is not None else "-",
            pet["fightPower"] if pet["fightPower"] is not None else "-",
            _badge(pet), character))
        log("        %s" % _equip_text(pet))
        talent = "｜".join("%s %s(+%s)" % (
            row["label"], row["value"] if row["value"] is not None else "-", row["foster"])
            for row in pet["talent"])
        quals = "｜".join("%s %s/%s" % (
            row["label"], row["value"] if row["value"] is not None else "-",
            row["max"] if row["max"] is not None else "-")
            for row in pet["quals"])
        log("        天赋 %s" % talent)
        log("        资质 %s" % quals)

    log("前三只最低材料装备（逐只推进，只算下一阶和背包）：")
    for row in plan.get("advanceTargets") or []:
        log("  [自动进阶] %s·%s %s → %s" % (
            row["petName"], row["slotLabel"], row["equipmentName"], row["targetName"])
            if row["ready"] else "  [待刷材料] %s·%s %s → %s" % (
                row["petName"], row["slotLabel"], row["equipmentName"], row["targetName"]))
    if not plan["materials"]:
        log("  没有可进阶的装备（EquAdvance 查不到，或装备四格为空）")
    for row in plan["materials"]:
        log("  %s 需 %d｜有 %d｜缺 %d｜%s %s" % (
            row["materialName"], row["need"], row["own"], row["short"],
            row["stageName"] or "关卡未知", _pct(row["probability"])))
    if plan["recommend"]:
        log("推荐关卡：")
        for row in plan["recommend"][:3]:
            runs = ("约 %d 次" % row["runs"]) if row["runs"] is not None else "次数未知"
            if row.get("kind") == "equipment":
                detail = "、".join("%s缺%d（背包%d）" % (
                    p["slotLabel"], p["short"], p["own"]) for p in row.get("parts") or [])
                log("  %d. %s（%s 级%s）：装备缺口 %s｜执行前核对今日选中部位" % (
                    row["rank"], row["stageName"], row["needLevel"],
                    "" if row["levelOk"] else "，等级不够", detail))
                continue
            log("  %d. %s（%s 级%s）：%d 件 / %d 个 / %s" % (
                row["rank"], row["stageName"], row["needLevel"],
                "" if row["levelOk"] else "，等级不够",
                row["pieces"], row["items"], runs))
    for line in status["warn"]:
        log("[提示] %s" % line)


def _load_info(path):
    with open(path, encoding="utf-8") as stream:
        payload = json.load(stream)
    if isinstance(payload, dict) and isinstance(payload.get("info"), dict) \
            and not isinstance(payload.get("bag"), dict):
        return payload["info"]
    if not isinstance(payload, dict):
        raise ValueError("--info 文件不是 JSON 对象")
    return payload


def main(argv):
    verbose = "--verbose" in argv
    raw_info = _arg(argv, "--info")
    raw_slot = _arg(argv, "--slot")
    try:
        slot = int(raw_slot) if raw_slot is not None else None
    except (TypeError, ValueError):
        slot = None

    flow = None
    try:
        if raw_info:
            info = _load_info(raw_info)
        else:
            import daily_auto as da
            import session
            if slot is None:
                slot = da.RECORD_INDEX
            flow = session.connect({"uid": da.UID, "username": da.USERNAME,
                                    "cookies": da.COOKIES})
            info = session.enter(flow, slot)
        status = pod.state(info, slot)
        emit("PL_STATE", status)
        if verbose or raw_info:
            print_status(status)
        else:
            plan = status["plan"]
            log("[灵宠一览] %d 只灵宠｜前三只需 %d 种材料｜推荐 %s" % (
                len(plan["pets"]), len(plan["materials"]),
                plan["recommend"][0]["stageName"] if plan["recommend"] else "无"))
        return 0
    except (Exception, SystemExit) as exc:
        log("[灵宠一览] 执行失败：%s" % exc)
        emit("PL_ERROR", {"error": str(exc)})
        return 1
    finally:
        if flow is not None:
            flow.disconnect()


def _arg(argv, flag):
    if flag in argv:
        index = argv.index(flag)
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
