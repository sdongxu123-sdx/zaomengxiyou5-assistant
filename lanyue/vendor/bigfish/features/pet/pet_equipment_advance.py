# -*- coding: utf-8 -*-
"""前三只灵宠最低阶装备：材料足够时自动进阶，返回服务器确认后的最新存档。

只走普通材料进阶，不走 advanceWithTicket、不花点券。网络异常直接交给调用方停止
本项，绝不自动重发：请求可能已到达服务器，重发会重复消耗材料。
"""
import copy
import time

import bootstrap_paths  # noqa: E402,F401
import pet_overview_data as pod

ADVANCE_ROUTE = "scene.equipHandler.advance"
PET_INDEX = 0
ADVANCE_GAP = 1.2
_MAX_STEPS = 32


def _int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _take(info, item_id, count):
    items = ((info.get("bag") or {}).get("item"))
    if not isinstance(items, dict):
        return
    for key, node in items.items():
        if not isinstance(node, dict) or str(node.get("id") or key) != str(item_id):
            continue
        left = max(0, _int(node.get("count")) - count)
        node["count"] = left
        return


def _consume(info, reply, expected):
    """优先按服务器 consume 扣材料；缺字段时只扣本地预检的固定需求。"""
    consumed = []
    for item in reply.get("consume") or []:
        if not isinstance(item, dict) or str(item.get("type") or "item") != "item":
            continue
        item_id = str(item.get("subType") or item.get("id") or "")
        count = _int(item.get("count"))
        if item_id and count > 0:
            _take(info, item_id, count)
            consumed.append((item_id, count))
    if not consumed:
        for mat in expected:
            _take(info, mat["id"], mat["count"])
            consumed.append((mat["id"], mat["count"]))
    return consumed


def _replace_equipment(info, pet_id, slot, node):
    for key, pet in pod.pcd.pets_map(info).items():
        if key != str(pet_id):
            continue
        equipments = pet.get("equipments")
        if isinstance(equipments, dict):
            node = dict(node)
            if not node.get("entityId") and node.get("_id"):
                node["entityId"] = str(node["_id"])  # 客户端 ItemVo 的 _id 映射
            equipments[slot] = node
            return True
    return False


def _confirmed_info(info, target, reply):
    node = reply.get("equip")
    if not isinstance(node, dict) or str(node.get("id") or "") != str(target["targetId"]):
        raise RuntimeError("进阶回包没有确认目标装备，停止本项并重新进档核对")
    latest = copy.deepcopy(info)
    if not _replace_equipment(latest, target["petEntityId"], target["slot"], node):
        raise RuntimeError("进阶成功但找不到原宠物装备位置，停止本项并重新进档核对")
    return latest, _consume(latest, reply, target["materials"])


def _current_target(info, target):
    pets = {pet["entityId"]: pet for pet in pod.pet_rows(info)}
    pet = pets.get(str(target["petEntityId"]))
    item = next((row for row in (pet or {}).get("equipments") or []
                 if row.get("slot") == target["slot"]), None)
    return bool(item and not item.get("empty")
                and str(item.get("id")) == str(target["equipmentId"])
                and str(item.get("entityId") or "") == str(target["entityId"]))


def auto_advance_ready(flow, info, sleep=time.sleep):
    """逐个进阶就绪目标，直到最低阶缺材料或满阶；返回 (最新info, 结果)。"""
    latest = info
    done, failed = [], []
    attempted = set()  # 同一原装备实体最多发一次，拒绝后绝不靠换目标绕过。
    stopped = False
    for _step in range(_MAX_STEPS):  # 正常 3 只×4 部位远小于此上限。
        _top, targets = pod.advance_targets(latest)
        target = targets[0] if targets and targets[0].get("ready") else None
        if target is None:
            break
        label = "%s·%s %s" % (target["petName"], target["slotLabel"],
                             target["equipmentName"])
        if not _current_target(latest, target):
            failed.append(label + "：装备已变化，未发送进阶")
            stopped = True
            break
        if target["entityId"] in attempted:
            failed.append(label + "：本次已尝试过，停止以避免重复消耗")
            stopped = True
            break
        attempted.add(target["entityId"])
        print("[灵宠进阶] %s → %s，材料已齐，发送一次普通进阶（不使用点券）"
              % (label, target["targetName"] or target["targetId"]), flush=True)
        reply = flow.request(ADVANCE_ROUTE, {"entityId": target["entityId"],
                                            "index": PET_INDEX})
        if not isinstance(reply, dict) or reply.get("code", 200) != 200 or reply.get("error"):
            reason = reply.get("error") if isinstance(reply, dict) and reply.get("error") \
                else (reply.get("code") if isinstance(reply, dict) else type(reply).__name__)
            failed.append(label + "：服务器拒绝（%s），未重试" % reason)
            print("[灵宠进阶] " + failed[-1], flush=True)
            stopped = True
            break
        latest, consumed = _confirmed_info(latest, target, reply)
        text = "%s → %s（消耗 %s）" % (
            label, reply["equip"].get("name") or target["targetName"] or target["targetId"],
            "、".join("%s×%d" % (mat["name"], mat["count"])
                      for mat in target["materials"]))
        done.append(text)
        print("[灵宠进阶] 已进阶 " + text, flush=True)
        if sleep:
            sleep(ADVANCE_GAP)
    else:
        failed.append("达到单次进阶上限，停止本项以防配置循环")
        stopped = True
    return latest, {"advanced": done, "failed": failed, "stopped": stopped}
