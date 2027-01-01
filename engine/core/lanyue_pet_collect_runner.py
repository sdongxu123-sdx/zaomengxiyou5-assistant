"""灵宠采集：免费领取到期材料，可选按服务器原配置续采一次。"""
from collections import Counter
import copy
import time

import lanyue_taskbook_runner as taskbook


LABEL = "[灵宠采集]"
SLEEP = 1.2
SLOTS = ("0", "1", "2")
POSITIONS = ("all", "1", "2", "3")
ROUTE = "scene.petHandler.getCollectReward"
RENEW_ROUTE = "scene.petHandler.collect"
MODES = ("claim", "renew")


def _fail(flow, message):
    taskbook._fail(flow, LABEL + message)


def _checked_int(value):
    return type(value) is int


def _policy(collect_table, prop_table):
    """核对已验证版本的全部官方采集材料，只用于确认编号、名称、时长档与普通物品分类。"""
    if not isinstance(collect_table, dict) or not isinstance(prop_table, dict):
        _fail(None, "官方采集表或物品表格式异常")
    rows = {}
    for key, row in collect_table.items():
        cid = row.get("id") if isinstance(row, dict) else None
        if (not _checked_int(cid) or cid <= 0 or str(key) != str(cid)
                or cid in rows):
            _fail(None, "官方采集材料编号异常")
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            _fail(None, "官方采集材料名称异常")
        if row.get("collectGear") != "3;6;12":
            _fail(None, "官方采集时长档不是预期的3、6、12小时")
        prop = prop_table.get(str(cid))
        if (not isinstance(prop, dict) or prop.get("type") != "item"
                or type(prop.get("isConsume")) is not int
                or prop.get("isConsume") != 0
                or not isinstance(prop.get("name"), str)
                or not prop["name"].strip()):
            _fail(None, "采集材料不是可核对的普通物品")
        rows[cid] = {"id": cid, "name": name, "item_class": 0,
                     "hours": (3, 6, 12)}
    # 2026-12-14 和 2026-12-21；仅凭数量无法排除 ID 替换或同款材料变化。
    import hashlib
    import json
    approved = {
        82: "488929bba7f778b9ebc136fb3560577ed832a505859a5441515dcb6e0006878e",
        85: "061e0fcdaa62142321afab4ad8a1b95bb14cf990082ed9d08ba4802e0f563d61",
    }
    signature = hashlib.sha256(json.dumps(collect_table, sort_keys=True).encode()).hexdigest()
    if approved.get(len(rows)) != signature:
        _fail(None, "官方采集材料与已验证配置不一致")
    return {"rows": rows}


def _policy_default():
    return _policy(*taskbook._tables("Collect.json", "Prop.json"))


def _checked_policy(policy):
    if not isinstance(policy, dict) or not isinstance(policy.get("rows"), dict):
        _fail(None, "采集策略格式异常")
    rows = {}
    for cid, row in policy["rows"].items():
        if (not _checked_int(cid) or cid <= 0 or cid in rows
                or not isinstance(row, dict)
                or row.get("id") != cid
                or not isinstance(row.get("name"), str)
                or not row["name"].strip()
                or set(row) != {"id", "name", "item_class", "hours"}
                or row.get("item_class") != 0
                or row.get("hours") != (3, 6, 12)):
            _fail(None, "采集策略行格式异常")
        rows[cid] = dict(row)
    if not rows:
        _fail(None, "采集策略为空")
    return {"rows": rows}


def _collect_state(flow, info, policy):
    """读取三个槽位的原始记录；未知字段保留，只有 reward 允许在领取后改变。"""
    stamp = info.get("serverTime")
    if not _checked_int(stamp) or stamp <= 0:
        _fail(flow, "服务器时间缺失或格式异常，停止")
    raw = info.get("collectData")
    if not isinstance(raw, dict):
        _fail(flow, "采集存档字段缺失或格式异常，停止")
    if any(key not in SLOTS for key in raw):
        _fail(flow, "采集存档出现未知档位，停止")
    slots = {}
    for pos in SLOTS:
        record = raw.get(pos)
        if record == []:
            record = None
        if record is None:
            slots[pos] = None
            continue
        if not isinstance(record, dict):
            _fail(flow, "采集档位记录格式异常，停止")
        cid, output = record.get("collectId"), record.get("outputCount")
        gear, reward = record.get("gear"), record.get("reward")
        created, finish = record.get("createTime"), record.get("finishTime")
        pet_id = record.get("petEntityId")
        if (not _checked_int(cid) or cid not in policy["rows"]
                or not _checked_int(output) or output <= 0
                or not _checked_int(gear) or gear not in (0, 1, 2)
                or not _checked_int(reward) or reward < 0
                or not _checked_int(created) or created <= 0
                or not _checked_int(finish) or finish <= 0
                or not isinstance(pet_id, str) or not pet_id):
            _fail(flow, "采集档位字段异常，停止")
        slots[pos] = copy.deepcopy(record)
    return {"server_time": stamp, "slots": slots}


def _is_due(state, pos):
    record = state["slots"][pos]
    return (record is not None and record["reward"] == 0
            and record["finishTime"] <= state["server_time"])


def _check_give(flow, reply, cid, quantity):
    """若有 give，则必须只有本次材料且数量等于该档产量；无 give 时依刷新入包核对。"""
    give = reply.get("give")
    if give is None:
        return
    if not isinstance(give, list) or not give:
        _fail(flow, "奖励回包格式异常，停止且不重领")
    actual = Counter()
    for row in give:
        if (not isinstance(row, dict) or row.get("type") != "item"
                or not isinstance(row.get("subType"), str)
                or not row["subType"].isdigit()
                or not _checked_int(row.get("count")) or row["count"] <= 0):
            _fail(flow, "奖励回包含非物品或数量格式异常，停止且不重领")
        actual[(row["type"], row["subType"])] += row["count"]
    if actual != Counter({("item", str(cid)): quantity}):
        _fail(flow, "奖励回包与当前档位的采集材料或产量不符，停止且不重领")


def _after_record(flow, before, after, pos, next_reward):
    old, new = before["slots"][pos], after["slots"][pos]
    if not isinstance(new, dict) or not _checked_int(new.get("reward")) or new["reward"] <= 0:
        _fail(flow, "领取后档位未标记为已领取，停止且不重领")
    if new["reward"] == next_reward:
        return
    stable_old, stable_new = dict(old), dict(new)
    stable_old["reward"] = stable_new["reward"] = 0
    if stable_new != stable_old:
        _fail(flow, "领取后目标档位除领奖标记外发生意外变化，停止且不重领")


def _owned_pet(info, eid):
    """Client roster includes equipped p1/p2 pets and bag.pet (map/list)."""
    if eid in ("", "-1"):
        return False
    bag = info.get("bag") or {}
    nodes = bag.get("pet")
    if isinstance(nodes, dict):
        if any(isinstance(row, dict) and (row.get("entityId") or key) == eid
               for key, row in nodes.items()):
            return True
    elif isinstance(nodes, (list, tuple)):
        if any(isinstance(row, dict) and row.get("entityId") == eid for row in nodes):
            return True
    for side in ("p1", "p2"):
        role = info.get(side)
        equip = role.get("equipments") if isinstance(role, dict) else None
        node = equip.get("pet") if isinstance(equip, dict) else None
        for row in node if isinstance(node, (list, tuple)) else (node,):
            if isinstance(row, dict) and row.get("entityId") == eid:
                return True
    return False


def _renew_wallet(flow, info):
    """Compare all known currency fields as well as the paid balances."""
    reply = taskbook._read(flow, "connector.roleHandler.getUserInfo", {}, "续采读取钱包失败，停止且不重发")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "续采钱包回包格式异常，停止")
    checks = {}
    for key in ("ticket", "yuanbao", "spirit"):
        if key not in user and key == "spirit":
            continue
        value = user.get(key)
        if type(value) is not int or value < 0:
            _fail(flow, "续采钱包字段格式异常，停止")
        checks[key] = value
    if "fairyMoney" in info:
        value = info["fairyMoney"]
        if type(value) is not int or value < 0:
            _fail(flow, "续采仙魄字段格式异常，停止")
        checks["fairyMoney"] = value
    return checks


def _renew_slots(flow, info, record_index, selected, policy, state, *, sleep):
    """Match the official '再来一次' operation, never choose a new pet or config."""
    renewed = []
    for pos in selected:
        old = state["slots"][pos]
        if old is None or old["reward"] == 0:
            continue
        pet = old["petEntityId"]
        # The client disallows dispatch while the pet occupies any unclaimed slot.
        if any(r is not None and other != pos and r["petEntityId"] == pet and r["reward"] == 0
               for other, r in state["slots"].items()):
            print(LABEL + "档位%d的原灵宠仍在其它档位采集，保留已领记录" % (int(pos)+1))
            continue
        if not _owned_pet(info, pet):
            print(LABEL + "档位%d的原灵宠未在当前名册中，保留已领记录" % (int(pos)+1))
            continue
        # 3/6/12-hour accessibility also depends on the current VIP table.
        # Gear 0 is universally free; never try to buy or unlock a higher gear.
        if old["gear"]:
            vip = info.get("vip")
            level = vip.get("level") if isinstance(vip, dict) else None
            if isinstance(level, str) and level.isascii() and level.isdigit() and str(int(level)) == level:
                level = int(level)
            try:
                vip_table, = taskbook._tables("VIP.json")
                maximum = int(vip_table.get(str(level), {}).get("collectGear", -1))
            except (ValueError, TypeError, OSError, RuntimeError, AttributeError, KeyError):
                maximum = -1
            if type(level) is not int or old["gear"] > min(2, maximum):
                print(LABEL + "档位%d的原时长档当前不能确认免费开放，保留已领记录" % (int(pos)+1))
                continue
        wallet = _renew_wallet(flow, info)
        inventory = copy.deepcopy(taskbook._inventory(info, flow))
        params = {"pos": int(pos), "collectId": old["collectId"], "entityId": pet,
                  "gear": old["gear"]}
        try:
            reply = flow.request(RENEW_ROUTE, params)
        except Exception as exc:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "续采请求异常，停止且不重发：" + str(exc))
        if not taskbook._ok(reply):
            _fail(flow, "续采未获服务器确认，停止且不重发")
        taskbook._no_consume(flow, reply, "灵宠续采")
        if reply.get("give") not in (None, []):
            _fail(flow, "续采回包出现意外奖励，停止且不重发")
        sleep(SLEEP)
        taskbook._refresh(flow, info, record_index)
        after = _collect_state(flow, info, policy)
        new = after["slots"][pos]
        if (new is None or new["reward"] != 0
                or any(new[key] != old[key] for key in ("collectId", "petEntityId", "gear"))
                or new["createTime"] <= old["createTime"]
                or new["finishTime"] <= max(after["server_time"], new["createTime"])):
            _fail(flow, "续采后档位未确认按原配置重新开始，停止且不重发")
        if any(after["slots"][other] != state["slots"][other] for other in SLOTS if other != pos):
            _fail(flow, "续采后其它档位发生变化，停止且不重发")
        if taskbook._inventory(info, flow) != inventory:
            _fail(flow, "续采后背包、容量或灵符发生变化，停止且不重发")
        if _renew_wallet(flow, info) != wallet:
            _fail(flow, "续采后钱包余额发生变化，停止且不重发")
        renewed.append(pos)
        state = after
        print(LABEL + "已继续采集档位%d：%s · %d小时 · 原灵宠" %
              (int(pos)+1, policy["rows"][old["collectId"]]["name"],
               policy["rows"][old["collectId"]]["hours"][old["gear"]]))
    return renewed


def run_pet_collect(flow, info, record_index, position="all", mode="claim", *,
                    sleep=time.sleep, policy=None):
    """逐档单写领取到期材料；每档写后独立回读奖励、槽位、背包与钱包。"""
    if not _checked_int(record_index) or not 0 <= record_index <= 7:
        raise ValueError("采集存档槽位非法")
    if not isinstance(info, dict):
        raise ValueError("采集存档资料非法")
    if not isinstance(position, str) or position not in POSITIONS:
        raise ValueError("采集档位选项非法")
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("采集执行方式非法")
    position = str(position)
    checked = _policy_default() if policy is None else _checked_policy(policy)
    taskbook._refresh(flow, info, record_index)
    before = _collect_state(flow, info, checked)
    selected = tuple(SLOTS) if position == "all" else (str(int(position) - 1),)
    totals, free, runes = taskbook._inventory(info, flow)
    claimed, kept, gains = [], [], {}
    counters = {"already_claimed": 0, "running": 0, "idle": 0}
    for pos in selected:
        record = before["slots"][pos]
        if record is None:
            counters["idle"] += 1
            continue
        if record["reward"] != 0:
            counters["already_claimed"] += 1
            continue
        if not _is_due(before, pos):
            counters["running"] += 1
            continue
        cid, quantity = record["collectId"], record["outputCount"]
        row = checked["rows"][cid]
        cls = row["item_class"]
        if totals[str(cid)] == 0 and free[cls] <= 0:
            kept.append(pos)
            print(LABEL + "档位%s已到期，但普通背包无空位，保留未领" % (int(pos) + 1))
            continue
        wallet = taskbook._wallet(flow)
        try:
            reply = flow.request(ROUTE, {"pos": int(pos), "double": 0, "must": 0})
        except Exception as exc:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "领取请求异常，停止且不重领：" + str(exc))
        if not taskbook._ok(reply):
            _fail(flow, "领取未获服务器确认，停止且不重领")
        taskbook._no_consume(flow, reply, "灵宠采集领取")
        _check_give(flow, reply, cid, quantity)
        taskbook._same_wallet(flow, wallet, "灵宠采集领取")
        sleep(SLEEP)
        taskbook._refresh(flow, info, record_index)
        after = _collect_state(flow, info, checked)
        _after_record(flow, before, after, pos, record["reward"])
        for other in SLOTS:
            if other != pos and after["slots"][other] != before["slots"][other]:
                _fail(flow, "领取后其它采集档位发生变化，停止且不重领")
        fresh_totals, fresh_free, fresh_runes = taskbook._inventory(info, flow)
        expected_free = dict(free)
        if totals[str(cid)] == 0:
            expected_free[cls] -= 1
        if (fresh_free != expected_free or fresh_runes != runes
                or fresh_totals - totals != Counter({str(cid): quantity})
                or any(fresh_totals[key] < count for key, count in totals.items())
                or fresh_totals[str(cid)] != totals[str(cid)] + quantity):
            _fail(flow, "领取后的材料入包、容量或灵符未获确认，停止且不重领")
        taskbook._same_wallet(flow, wallet, "灵宠采集到账核对")
        claimed.append(pos)
        gains[str(cid)] = gains.get(str(cid), 0) + quantity
        totals, free, runes, before = fresh_totals, expected_free, fresh_runes, after
        print(LABEL + "已免费领取档位%s：%s ×%d" % (int(pos) + 1, row["name"], quantity))
    renewed = _renew_slots(flow, info, record_index, selected, checked, before, sleep=sleep) if mode == "renew" else []
    if not claimed and not renewed:
        reasons = []
        for n, reason in ((counters["already_claimed"], "档奖励已领取"),
                          (counters["running"], "档采集尚未到期"),
                          (counters["idle"], "档尚未派遣采集"),
                          (len(kept), "档背包空间不足")):
            if n:
                reasons.append(str(n) + reason)
        print(LABEL + "没有可领取的采集奖励：" + "；".join(reasons) + "，本次零写")
    result = {"status": "claimed" if claimed else "nothing_to_claim",
              "claimed_slots": tuple(claimed), "gains": gains,
              "kept_for_space": tuple(kept),
              "skipped": dict(counters), "position": position,
              "paid_double_requests": 0, "restart_requests": len(renewed)}
    if mode == "renew":
        result.update(status="renewed" if renewed else result["status"], renewed_slots=tuple(renewed))
    return result
