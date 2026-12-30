# -*- coding: utf-8 -*-
r"""宠物采集：只读解析存档里的 collectData，并给出「领取」「再来一次」的前置判断。

状态全在 connector.entryHandler.entry 的 info 里，读一次零额外请求
（客户端同款：4.77\\controllers\\scene\\EnterRecordCmd.as:157 把 info
交给 CollectManager.initData，见 4.77\\com\\ywxgame\\models\\manager\\CollectManager.as:29-38）。

格子字段表：4.77\\com\\ywxgame\\models\\vo\\CollectServerVo.as:9-22
  info.collectData["0"|"1"|"2"] = {collectId, createTime, finishTime, gear,
                                  outputCount, petEntityId, reward, pet}
档位固定 3 个（4.77\\modules\\collect\\CollectModule.as:16 `total:int = 3`）。

判定逐条对齐客户端 CollectModule.as:263-281：
  reward == 0 且 finishTime - serverTime > 0  → 采集中（客户端只给 召回 / 立即完成）
  reward == 0 且 已经到期                      → 可领取（btn_get / btn_double）
  reward != 0                                  → 材料已领取（btn_reGo 再采一次）
本页只做「领取」和「再来一次」两条：
  领取     = reward == 0 且已到期
  再来一次 = reward != 0，且这只宠物没占着别的未领取档位
            （客户端同款 tips 605：CollectManager.as:56-80 checkPet）
            宠物是否还在，只读背包不算：客户端 PetHorseManager 的宠物列表 =
            info.bag.pet + p1/p2 的 equipments.pet（PetHorseManager.as:191-198、
            227-244），装备上的那只不在背包里。这里两处都读，仍然读到时也只当参考、
            不当闸门——拦下来会比游戏更严格，交给服务器裁定（tips 607）。
时间一律用存档下发的 serverTime（毫秒），不用本机时钟；拿不到就标 unknown，
不当成「已到期」，也不当成「还能领」。
"""
import json
from pathlib import Path

from runtime_paths import res_roots, table_dirs
import item_labels

SLOT_COUNT = 3
CONFIG_DIRS = tuple(Path(p) for p in table_dirs("feature_config")) + tuple(
    Path(p) for p in res_roots("附件", "配置表_20261012_1"))
# 档位时长（小时）：客户端把三个页签写死成 3/6/12
# （4.77\modules\collect\view\CollectSelectPetView.as:76），配表 collectGear 同值
DEFAULT_GEAR_HOURS = (3, 6, 12)
STATE_LABELS = {"idle": "空档位", "running": "采集中", "claimable": "可领取",
                "claimed": "已领取", "unknown": "无法确认"}
_CATALOG = None


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def catalog():
    """Collect.json → {collectId: 材料配置}；读不到返回空表，只影响名称显示。"""
    global _CATALOG
    if _CATALOG is not None:
        return _CATALOG
    for folder in CONFIG_DIRS:
        path = folder / "Collect.json"
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            continue
        rows = list(data.values()) if isinstance(data, dict) else (
            data if isinstance(data, list) else [])
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            cid = _int(row.get("id"))
            if cid is None:
                continue
            result[str(cid)] = {
                "id": cid,
                "name": str(row.get("name") or ""),
                "propType": _int(row.get("propType"), 0),
                "propTypeName": str(row.get("propTypeName") or ""),
                "dungeonId": _int(row.get("dungeonId"), 0),
                "gearHours": [_int(x) for x in str(row.get("collectGear") or ""
                                    .replace(";", ",")).split(",") if _int(x)],
                "cdTicket": _int(row.get("cdTicket"), 0),
                "mustTicket": _int(row.get("mustTicket"), 0),
                "doubleReceive": str(row.get("doubleReceive") or ""),
            }
        _CATALOG = result
        return _CATALOG
    _CATALOG = {}
    return _CATALOG


def gear_hours(collect_id=None):
    row = catalog().get(str(collect_id)) if collect_id is not None else None
    hours = (row or {}).get("gearHours") or list(DEFAULT_GEAR_HOURS)
    return hours


def gear_text(gear, collect_id=None):
    index = _int(gear)
    hours = gear_hours(collect_id)
    if index is None or index < 0 or index >= len(hours):
        return "档位未知"
    return "%d 小时" % hours[index]


def server_time(info):
    value = _int((info or {}).get("serverTime"))
    return value if value is not None and value > 0 else None


def equip_pet_nodes(info):
    """角色身上装备的宠物节点（p1 / p2 的 equipments.pet）。"""
    nodes = []
    for key in ("p1", "p2"):
        node = (((info or {}).get(key) or {}).get("equipments") or {}).get("pet")
        if isinstance(node, dict):
            nodes.append(node)
        elif isinstance(node, (list, tuple)):
            nodes.extend(v for v in node if isinstance(v, dict))
    return nodes


def pets_map(info):
    """存档里所有宠物：角色身上装备的 + 背包里的，{entityId: 宠物对象}。

    客户端 PetHorseManager 就是这两处合起来的：initData 读 `info.bag.pet`
    （PetHorseManager.as:60-66，`for each` 所以数组和对象都吃），
    initEquipmentPet 再把 p1/p2 的 `equipments.pet` 补进同一个列表
    （PetHorseManager.as:191-198 → addItemByEquipment:227-244）。
    宠物一旦装备就不在背包里了，只读背包会「读不到」——幻兽那边踩过同样的坑
    （fairy_data.fairy_nodes）。身上那份优先，同一 entityId 不覆盖。
    """
    info = info or {}
    entries = [(n, n.get("entityId")) for n in equip_pet_nodes(info)]
    bag = (info.get("bag") or {}).get("pet")
    if isinstance(bag, dict):
        entries.extend((v, key) for key, v in bag.items())
    elif isinstance(bag, (list, tuple)):
        entries.extend((v, None) for v in bag)
    result = {}
    for value, key in entries:
        if not isinstance(value, dict):
            continue
        entity_id = str(value.get("entityId") or key or "")
        if entity_id:
            result.setdefault(entity_id, value)
    return result


def pet_in_bag(info, entity_id):
    """这只宠物在存档里能不能读到（身上装备的也算读到）。"""
    if entity_id in (None, "", "-1"):
        return False
    return str(entity_id) in pets_map(info)


def pet_equipped(info, entity_id):
    """是否戴在角色身上（用于区分「身上那份」和「背包那份」）。"""
    if entity_id in (None, "", "-1"):
        return False
    return any(str(n.get("entityId")) == str(entity_id) for n in equip_pet_nodes(info))


def pet_busy_pos(info, pos, entity_id):
    """这只宠物是否还占着别的档位且材料没领（客户端 tips 605 的同款判定）。

    只看 collectData，不依赖宠物背包字段，所以不会因为读数字段形态而误判。
    """
    if entity_id in (None, "", "-1"):
        return None
    slots = collect_map(info)
    if not slots:
        return None
    for other, record in slots.items():
        if other == _int(pos) or not isinstance(record, dict):
            continue
        if str(record.get("petEntityId") or
               (record.get("pet") or {}).get("entityId") or "") != str(entity_id):
            continue
        if _int(record.get("reward")) == 0:
            return other
    return None


def pet_owned(info, entity_id):
    """兼容旧调用名：背包里是否读到这只宠物（不再作为发送闸门）。"""
    return pet_in_bag(info, entity_id)


def pet_view(pet):
    """宠物名与等级：优先用采集记录里带的 pet 对象，缺名字时按 id 查配表。"""
    if not isinstance(pet, dict):
        return "", None
    name = str(pet.get("name") or "").strip()
    pet_id = _int(pet.get("id"))
    if not name and pet_id is not None:
        name = item_labels.name_of(pet_id)
    return name, _int(pet.get("level"))


def material_name(collect_id):
    row = catalog().get(str(collect_id))
    if row and row.get("name"):
        return row["name"]
    return item_labels.name_of(collect_id) or ("材料%s" % collect_id)


def _remain(ms):
    if ms is None:
        return ""
    if ms <= 0:
        return "已到期"
    secs = int(ms // 1000)
    hours, rem = divmod(secs, 3600)
    minutes, seconds = divmod(rem, 60)
    return "%d小时%02d分%02d秒" % (hours, minutes, seconds)


def _row(pos, state, headline, detail, **extra):
    row = {
        "pos": pos,
        "state": state,
        "stateLabel": STATE_LABELS.get(state, "无法确认"),
        "headline": headline,
        "detail": detail,
        "collectId": None, "collectName": "", "propTypeName": "",
        "gear": None, "gearText": "", "outputCount": None,
        "petEntityId": "", "petName": "", "petLevel": None,
        "createTime": None, "finishTime": None, "remainMs": None,
        "remainText": "", "reward": None,
        "petInBag": None, "petEquipped": None, "busyPos": None,
        "canClaim": False, "canReGo": False, "stopText": "",
    }
    row.update(extra)
    return row


def slot_row(pos, record, info):
    """单个档位的只读判定；record 是 info.collectData[pos]，可能缺失。"""
    if record is None:
        return _row(pos, "idle", "空档位",
                    "这个档位没有在采集；游戏里先选材料与宠物派出后，这里才会出现记录。")
    if not isinstance(record, dict):
        return _row(pos, "unknown", "无法确认",
                    "服务器给的 collectData[%d] 不是对象（%s），本次不做判断。"
                    % (pos, type(record).__name__))
    collect_id = _int(record.get("collectId"))
    gear = _int(record.get("gear"))
    reward = _int(record.get("reward"))
    finish = _int(record.get("finishTime"))
    pet = record.get("pet") if isinstance(record.get("pet"), dict) else {}
    pet_name, pet_level = pet_view(pet)
    pet_id = str(record.get("petEntityId") or pet.get("entityId") or "")
    base = {
        "collectId": collect_id,
        "collectName": material_name(collect_id) if collect_id is not None else "",
        "propTypeName": (catalog().get(str(collect_id)) or {}).get("propTypeName") or "",
        "gear": gear,
        "gearText": gear_text(gear, collect_id),
        "outputCount": _int(record.get("outputCount")),
        "petEntityId": pet_id,
        "petName": pet_name,
        "petLevel": pet_level,
        "createTime": _int(record.get("createTime")),
        "finishTime": finish,
        "reward": reward,
    }
    title = "%s · %s" % (base["collectName"] or "材料未知", base["gearText"])
    if reward is None:
        return _row(pos, "unknown", title,
                    "存档没下发 reward 字段，无法确认这份采集是否已经领过材料。", **base)
    if reward != 0:
        in_bag = pet_in_bag(info, pet_id)
        busy = pet_busy_pos(info, pos, pet_id)
        row = _row(pos, "claimed", title,
                   "材料已领取（reward=%s）；「再来一次」会沿用同一份材料与档位，"
                   "用原来那只宠物重新派出 %s。" % (reward, base["gearText"]),
                   canReGo=busy is None, petInBag=in_bag,
                   petEquipped=pet_equipped(info, pet_id), busyPos=busy, **base)
        if busy is not None:
            row["stopText"] = ("这只宠物还在档位 %d 采集中（材料还没领），"
                               "游戏里这一步也会提示「当前灵宠已在采集中」。" % (busy + 1))
            row["detail"] += " " + row["stopText"]
        elif not in_bag:
            # 背包和身上装备都读不到，不等于游戏里没有（形态差异），发一次让服务器裁定
            row["detail"] += (" 存档里（背包 / 角色身上）没读到这只（%s），"
                              "工具箱不比游戏更严格，仍会发一次让服务器判断。"
                              % (pet_name or pet_id or "未知"))
        return row
    now = server_time(info)
    if finish is None or now is None:
        return _row(pos, "unknown", title,
                    "采集中，但%s，无法判断是否到期；到期后点「刷新采集」再看。"
                    % ("存档没下发 finishTime" if finish is None
                       else "这次没读到 serverTime"), **base)
    remain = finish - now
    row = _row(pos, "running" if remain > 0 else "claimable", title, "", **base)
    row["remainMs"] = remain
    row["remainText"] = _remain(remain)
    if remain > 0:
        row["headline"] = "%s · 剩 %s" % (title, row["remainText"])
        row["detail"] = ("还在倒计时，页面上只有「领取」和「再来一次」两个动作，"
                         "所以现在能做的只有等；游戏里的召回 / 立即完成要消耗点券，"
                         "本页不提供。")
        row["stopText"] = "还有 %s 才到期" % row["remainText"]
        return row
    row["headline"] = "%s · 可领取" % title
    row["detail"] = ("采集已结束（产量 %s），点「领取」发一条 getCollectReward"
                     "（double=0、must=0，不花点券、不双倍）。"
                     % (row["outputCount"] if row["outputCount"] is not None else "未知"))
    row["canClaim"] = True
    return row


def collect_map(info):
    """info.collectData 归一化成 {0|1|2: 记录或 None}；字段缺失或形态异常返回 None。"""
    if not isinstance(info, dict) or "collectData" not in info:
        return None
    raw = info.get("collectData")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        return None
    result = {}
    for pos in range(SLOT_COUNT):
        record = raw.get(str(pos))
        if record is None:
            record = raw.get(pos)
        if record is not None and not isinstance(record, dict):
            # 服务器偶尔用 [] 代表空档位，其余形态一律不当成有效记录
            record = None
        result[pos] = record
    return result


def status(info, slot=None):
    """只读状态：3 个档位 + 汇总，供页面表格与消息提醒共用。"""
    info = info if isinstance(info, dict) else {}
    slots = collect_map(info)
    rows = []
    if slots is None:
        for pos in range(SLOT_COUNT):
            rows.append(_row(pos, "unknown", "无法确认",
                             "存档里没有 collectData 字段：可能是这次读取没带上，"
                             "也可能是采集功能还没解锁。"))
    else:
        rows = [slot_row(pos, slots.get(pos), info) for pos in range(SLOT_COUNT)]
    claimable = [r["pos"] for r in rows if r["canClaim"]]
    running = [r["pos"] for r in rows if r["state"] == "running"]
    re_go = [r["pos"] for r in rows if r["canReGo"]]
    return {
        "recordName": info.get("name"),
        "slot": _int(slot),
        "serverTime": server_time(info),
        "hasField": slots is not None,
        "slotCount": SLOT_COUNT,
        "rows": rows,
        "summary": {
            "claimable": claimable,
            "running": running,
            "reGo": re_go,
            "claimed": [r["pos"] for r in rows if r["state"] == "claimed"],
            "idle": [r["pos"] for r in rows if r["state"] == "idle"],
            "unknown": [r["pos"] for r in rows if r["state"] == "unknown"],
        },
        # 测试阶段用：抽屉与运行日志都能对回游戏面板
        "raw": (info.get("collectData")
                if isinstance(info.get("collectData"), dict) else None),
    }


def re_go_args(info, pos):
    """「再来一次」的请求体：沿用该档位原材料与档位，重新派出原宠物。

    对齐客户端 btn_reGo → setDataOld → btn_go 那条链：
    CollectMediator.as:70-81 → CollectSelectPetView.as:133-144（entityId / gear
    从旧记录回填）→ CollectSelectPetMediator.as:47-52（collectId / entityId /
    gear / pos）。
    """
    slots = collect_map(info)
    if slots is None:
        raise ValueError("存档里没有 collectData，无法确定这一档原来采的是什么")
    record = slots.get(_int(pos))
    if not isinstance(record, dict):
        raise ValueError("档位 %s 没有采集记录，不能再来一次" % pos)
    reward = _int(record.get("reward"))
    if reward == 0:
        raise ValueError("档位 %s 的材料还没领取，先点「领取」" % pos)
    collect_id = _int(record.get("collectId"))
    gear = _int(record.get("gear"))
    pet_id = str(record.get("petEntityId") or
                 (record.get("pet") or {}).get("entityId") or "")
    if collect_id is None or gear is None:
        raise ValueError("档位 %s 缺少 collectId / gear，无法沿用原配置" % pos)
    busy = pet_busy_pos(info, _int(pos), pet_id)
    if busy is not None:
        raise ValueError("这只宠物还在档位 %d 采集中，游戏里同样不让派（tips 605）"
                         % (busy + 1))
    return {"collectId": collect_id, "entityId": pet_id, "gear": gear,
            "pos": int(pos)}
