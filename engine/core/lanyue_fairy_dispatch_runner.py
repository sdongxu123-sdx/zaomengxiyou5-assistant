# -*- coding: utf-8 -*-
"""幻兽派遣：只领已完成奖励，用已有幻兽派满，必要时只用每日免费刷新。

不发送点券刷新、提前召回、立即完成或购买次数。每次写入后重新进入存档，
逐项对照官方任务/奖励表、派遣槽位、每日次数、钱包和背包；异常立即停止。
"""
from lanyue_reward_names import format_items
from collections import Counter
from lanyue_fairy_preference_policy import normalize, rank, positions as preference_positions
import copy
import time

from lanyue_taskbook_runner import _no_consume, _same_wallet, _inventory, _refresh as _tb_refresh, _tables, _wallet

LABEL = "[幻兽派遣]"
SLEEP = 1.2
ROUTE_REFRESH = "scene.fairyHandler.refreshCollectTask"
ROUTE_COLLECT = "scene.fairyHandler.collect"
ROUTE_REWARD = "scene.fairyHandler.getCollectReward"
POSITIONS = (0, 1, 2)
FIELDS = ("fairyRefreshDayNum", "fairyRefreshTicketDayNum", "fairySendDayNum")


def _fail(flow, message):
    if flow is not None and hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError(LABEL + message)


def _int(value, low=0, high=None):
    if type(value) is not int or value < low or (high is not None and value > high):
        raise ValueError
    return value


def _positive_ids(text):
    if not isinstance(text, str) or not text:
        raise ValueError
    parts = text.split(",")
    if any(not x.isascii() or not x.isdigit() or str(int(x)) != x or int(x) <= 0 for x in parts):
        raise ValueError
    return tuple(int(x) for x in parts)


def _policy_from(help_table, task_table, reward_table, prop_table):
    try:
        if not all(isinstance(x, dict) for x in (help_table, task_table, reward_table, prop_table)):
            raise ValueError
        if set(help_table) != {"1"} or not isinstance(help_table["1"], dict):
            raise ValueError
        help_row = help_table["1"]
        stalls = _int(help_row["stallNum"], 1)
        free = _int(help_row["refreshDayNum"], 0)
        ticket_max = _int(help_row["refreshTicketMaxNum"], 0)
        sends = _int(help_row["sendDayNum"], 0)
        for field in ("refreshTicket", "sendTicket", "completeTicket"):
            _int(help_row[field], 1)
        if stalls != len(POSITIONS) or free < 0 or sends < 0:
            raise ValueError
        # Only read the nine dispatch reward definitions actually referenced below.
        raw_tasks, raw_rewards, raw_props = {}, {}, {}
        tasks = {}
        if len(task_table) != 24:
            raise ValueError
        for key, row in task_table.items():
            if not isinstance(row, dict) or not str(key).isdigit() or str(row.get("id")) != str(key):
                raise ValueError
            task_id = int(key)
            if not 1 <= task_id <= 24 or not isinstance(row.get("name"), str) or not row["name"]:
                raise ValueError
            if not isinstance(row.get("miaoshu"), str) or not row["miaoshu"]:
                raise ValueError
            level = _int(row.get("level"), 1, 4)
            cd = _int(row.get("cd"), 1)
            if row.get("activityId") != 1965 or row.get("numScale") != 2:
                raise ValueError
            parts = row.get("condition_1")
            if not isinstance(parts, str) or not parts:
                raise ValueError
            primary = []
            for part in parts.split(";"):
                bits = part.split("_")
                if len(bits) != 2 or any(not x.isascii() or not x.isdigit() or int(x) <= 0 for x in bits):
                    raise ValueError
                primary.append((int(bits[0]), int(bits[1])))
            if len(set(primary)) != len(primary) or len({x[0] for x in primary}) != 1:
                raise ValueError
            secondary = _int(row.get("condition_2"), 1)
            reward_ids = []
            for text in str(row.get("rewardId", "")).split(";"):
                if not text.isdigit() or int(text) <= 0:
                    raise ValueError
                reward_ids.append(int(text))
            if not reward_ids or len(set(reward_ids)) != len(reward_ids):
                raise ValueError
            raw_tasks[task_id] = {"name": row["name"], "boss": row["miaoshu"], "level": level,
                                   "cd_ms": cd * 60000, "primary": tuple(primary), "secondary": secondary,
                                   "reward_ids": tuple(reward_ids)}
        # Load every referenced reward strictly; no default count of one.
        for ids in (r["reward_ids"] for r in raw_tasks.values()):
            for rid in ids:
                if rid not in raw_rewards:
                    row = reward_table.get(str(rid))
                    if (not isinstance(row, dict) or row.get("id") != rid or row.get("type") != "item"
                            or not isinstance(row.get("describe"), str) or not row["describe"]):
                        raise ValueError
                    pids = _positive_ids(row.get("subType"))
                    counts = _positive_ids(row.get("count"))
                    if len(pids) != len(counts) or len(set(pids)) != len(pids):
                        raise ValueError
                    items = tuple((str(pid), count) for pid, count in zip(pids, counts))
                    raw_rewards[rid] = {"items": items, "name": row["describe"]}
                    for pid, _count in items:
                        p = prop_table.get(pid)
                        if not isinstance(p, dict) or str(p.get("id")) != pid or p.get("type") != "item":
                            raise ValueError
                        if type(p.get("isConsume")) is not int or p["isConsume"] not in (0, 1):
                            raise ValueError
                        raw_props[pid] = p["isConsume"]
        for task_id, task in raw_tasks.items():
            rewards = []
            for rid in task["reward_ids"]:
                items = raw_rewards[rid]["items"]
                if tuple(sorted(items)) not in rewards:
                    rewards.append(tuple(sorted(items)))
            tasks[task_id] = {"name": task["name"], "boss": task["boss"], "level": task["level"],
                              "cd_ms": task["cd_ms"], "primary": task["primary"], "secondary": task["secondary"],
                              "rewards": tuple(rewards)}
        if len(raw_rewards) != 9 or set(raw_rewards) != set(range(8001, 8010)):
            raise ValueError
        return {"help": {"stalls": stalls, "free_refresh": free, "ticket_refresh_max": ticket_max, "send": sends},
                "tasks": tasks, "prop_classes": raw_props}
    except (KeyError, TypeError, ValueError, AttributeError):
        _fail(None, "官方派遣表或道具分类校验失败，停止")
        raise AssertionError


def _policy_default():
    return _policy_from(*_tables("FairySendHelp.json", "FairySend.json", "Reward.json", "Prop.json"))


def _checked_policy(policy):
    try:
        if not isinstance(policy, dict) or set(policy) != {"help", "tasks", "prop_classes"}:
            raise ValueError
        help_ = policy["help"]
        if not isinstance(help_, dict) or set(help_) != {"stalls", "free_refresh", "ticket_refresh_max", "send"}:
            raise ValueError
        if help_["stalls"] != 3:
            raise ValueError
        for key in ("free_refresh", "ticket_refresh_max", "send"):
            _int(help_[key], 0)
        tasks, classes = policy["tasks"], policy["prop_classes"]
        if not isinstance(tasks, dict) or set(tasks) != set(range(1, 25)) or not isinstance(classes, dict):
            raise ValueError
        for tid, t in tasks.items():
            if not isinstance(tid, int) or not isinstance(t, dict):
                raise ValueError
            if set(t) != {"name", "boss", "level", "cd_ms", "primary", "secondary", "rewards"}:
                raise ValueError
            if not isinstance(t["name"], str) or not t["name"] or not isinstance(t["boss"], str) or not t["boss"]:
                raise ValueError
            _int(t["level"], 1, 4); _int(t["cd_ms"], 1); _int(t["secondary"], 1)
            if not isinstance(t["primary"], tuple) or not t["primary"]:
                raise ValueError
            for pair in t["primary"]:
                if not isinstance(pair, tuple) or len(pair) != 2 or any(type(x) is not int or x <= 0 for x in pair):
                    raise ValueError
            if not isinstance(t["rewards"], tuple) or not t["rewards"]:
                raise ValueError
            for reward in t["rewards"]:
                if not isinstance(reward, tuple) or not reward:
                    raise ValueError
                for pair in reward:
                    if not isinstance(pair, tuple) or len(pair) != 2:
                        raise ValueError
                    pid, count = pair
                    if not isinstance(pid, str) or not pid.isdigit() or type(count) is not int or count <= 0:
                        raise ValueError
                    if classes.get(pid) not in (0, 1):
                        raise ValueError
        return policy
    except (KeyError, TypeError, ValueError):
        _fail(None, "内置派遣策略格式异常，停止")
        raise AssertionError


def _wire(flow, route, params, stage):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, stage + "请求异常，停止且不重发")
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        _fail(flow, stage + "未成功，停止且不重发")
    return reply


def _item_rows(flow, rows, stage):
    if not isinstance(rows, list):
        _fail(flow, stage + "奖励明细格式异常，停止")
    out = Counter()
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "item":
            _fail(flow, stage + "奖励明细格式异常，停止")
        pid, count = row.get("subType"), row.get("count")
        if not isinstance(pid, str) or not pid.isascii() or not pid.isdigit() or type(count) is not int or count <= 0:
            _fail(flow, stage + "奖励明细格式异常，停止")
        out[pid] += count
    return out


def _reply_rewards(flow, reply, task, stage):
    """核对回包内可选的 give/reward 明细；最终净增仍以重新进入的存档为准。"""
    allowed = {tuple(sorted(pairs)) for pairs in task["rewards"]}
    checked = False
    for field in ("give", "reward"):
        rows = reply.get(field)
        if rows is None or rows == []:
            continue
        got = _item_rows(flow, rows, stage)
        if tuple(sorted(got.items())) not in allowed:
            _fail(flow, stage + "回包奖励与官方任务不符，停止")
        checked = True
    return checked


def _no_give(flow, reply, stage):
    for field in ("give", "reward"):
        rows = reply.get(field)
        if rows is not None and rows != []:
            _fail(flow, stage + "回包出现意外发奖，停止且不重发")


def _entities(flow, info, policy):
    bag = info.get("bag")
    if not isinstance(bag, dict):
        _fail(flow, "幻兽背包资料缺失，停止")
    raw = bag.get("fairy")
    candidates = []
    if isinstance(raw, dict):
        candidates.extend(raw.values())
    elif isinstance(raw, list):
        candidates.extend(raw)
    else:
        _fail(flow, "幻兽背包格式异常，停止")
    for key in ("p1", "p2"):
        role = info.get(key)
        # Single-player saves may omit the second role. An existing role may
        # also have no fairy equipped, but malformed records remain forbidden.
        if key == "p2" and (role is None or role == {}):
            continue
        label = "主角色" if key == "p1" else "副角色"
        if not isinstance(role, dict) or not role:
            _fail(flow, label + "幻兽资料缺失，停止")
        equips = role.get("equipments")
        if not isinstance(equips, dict):
            _fail(flow, label + "装备资料格式异常，停止")
        body = equips.get("fairy")
        if body is None or body == {}:
            continue
        if not isinstance(body, dict) or "entityId" not in body:
            _fail(flow, label + "幻兽记录格式异常，停止")
        candidates.append(body)
    out, seen = [], set()
    for node in candidates:
        if not isinstance(node, dict):
            _fail(flow, "幻兽记录格式异常，停止")
        from lanyue_wire_values import wire_uint
        eid, fid, step, name = node.get("entityId"), wire_uint(node.get("id"),1), node.get("step"), node.get("name")
        if not isinstance(eid, str) or not eid or not isinstance(name, str) or not name or type(step) is not int or step < 1:
            _fail(flow, "幻兽编号或品阶异常，停止")
        parts = eid.split("_")
        if len(parts) < 4 or not parts[-2].isdigit() or fid is None or parts[-2] != str(fid):
            _fail(flow, "幻兽种类与编号不一致，停止")
        if eid in seen:
            _fail(flow, "幻兽记录重复，停止")
        seen.add(eid)
        out.append({"entityId": eid, "classId": int(fid), "step": step, "name": name})
    return tuple(out)


def _snapshot(flow, info, policy):
    now = _int(info.get("serverTime"), 1)
    raw = info.get("fairyCollectData")
    if not isinstance(raw, dict) or set(raw) != {"0", "1", "2"}:
        _fail(flow, "派遣档位资料异常，停止")
    slots = {}
    for pos in POSITIONS:
        row = raw[str(pos)]
        if not isinstance(row, dict):
            _fail(flow, "派遣档位资料异常，停止")
        from lanyue_wire_values import wire_uint
        tid, expired, created, fairies = wire_uint(row.get("id"),1), row.get("expiredTime"), row.get("createTime"), row.get("fairy")
        if type(tid) is not int or tid not in policy["tasks"] or type(expired) is not int or expired < 0:
            _fail(flow, "派遣任务编号或到期时间异常，停止")
        if type(created) is not int or created < 0 or not isinstance(fairies, list) or not isinstance(row.get("reward"), list):
            _fail(flow, "派遣任务存档格式异常，停止")
        rewards = _item_rows(flow, row["reward"], "派遣任务")
        if tuple(sorted(rewards.items())) not in policy["tasks"][tid]["rewards"]:
            _fail(flow, "派遣任务奖励与官方配置不符，停止")
        if len(fairies) == 0:
            state = "idle"
        elif len(fairies) == 2 and all(isinstance(x, str) and x for x in fairies) and len(set(fairies)) == 2 and expired > 0:
            state = "claimable" if expired <= now else "running"
        else:
            _fail(flow, "派遣幻兽记录异常，停止")
        slots[pos] = {"raw": copy.deepcopy(row), "state": state, "id": tid, "name": policy["tasks"][tid]["name"],
                      "level": policy["tasks"][tid]["level"], "reward": rewards, "fairy": list(fairies), "expired": expired}
    eds = info.get("everyDaySetting")
    if not isinstance(eds, dict):
        _fail(flow, "每日派遣次数资料缺失，停止")
    used = [_int(eds.get(field, 0), 0) for field in FIELDS]
    h = policy["help"]
    if used[0] > h["free_refresh"] or used[1] > h["ticket_refresh_max"] or used[2] > h["send"]:
        _fail(flow, "每日派遣次数超过官方上限，停止")
    totals, free, runes = _inventory(info, flow)
    entities = _entities(flow, info, policy)
    known = {f["entityId"] for f in entities}
    occupied = set()
    for pos, slot in slots.items():
        if slot["state"] != "idle":
            if any(fid not in known for fid in slot["fairy"]):
                _fail(flow, "在途幻兽与可用幻兽名单不符，停止")
            occupied.update(slot["fairy"])
    return {"now": now, "slots": slots, "quota": used, "totals": totals, "free": free, "runes": runes,
            "entities": entities, "occupied": occupied}


def _choose(flow, state, policy, positions=POSITIONS, preferences=None):
    preferences = normalize(preferences)
    mode = preferences["mode"]
    free_left = state["quota"][0] < policy["help"]["free_refresh"]
    top = next((i for i,g in enumerate(preferences["groups"]) if g),0)
    available = [f for f in state["entities"] if f["entityId"] not in state["occupied"]]
    candidates = []
    for pos in positions:
        slot = state["slots"][pos]
        if slot["state"] != "idle":
            continue
        task = policy["tasks"][slot["id"]]
        pairs = []
        for primary in available:
            requirements = [step for cls, step in task["primary"] if primary["classId"] == cls and primary["step"] >= step]
            if not requirements:
                continue
            for second in available:
                if second["entityId"] == primary["entityId"] or second["step"] < task["secondary"]:
                    continue
                key = (primary["step"] + second["step"], primary["step"], second["step"], primary["entityId"], second["entityId"])
                pairs.append((key, [primary["entityId"], second["entityId"]]))
        if pairs:
            _key, ids = min(pairs, key=lambda item: item[0])
            order = (-slot["level"], pos)
            if mode != "default":
                matched = rank(slot["reward"], preferences)
                if matched is None and (free_left or not (mode=="fill" or preferences["fallback"])):
                    continue
                if free_left and mode in ("top","fill") and (matched is None or matched[0]!=top):
                    continue
                order = (*(matched if matched is not None else (3,0)), -slot["level"], pos)
            candidates.append((order, pos, ids))
    return min(candidates, key=lambda item: item[0]) if candidates else None


def _optional_sleep(callback):
    if callback:
        callback(SLEEP)


def _claim(flow, info, idx, policy, before, pos, sleep):
    slot = before["slots"][pos]
    stage = "领取派遣奖励"
    expected = slot["reward"]
    for pid, _count in expected.items():
        if pid not in policy["prop_classes"]:
            _fail(flow, "奖励物品缺少官方分类，停止")
        if before["totals"][pid] > 0 and (before["totals"][pid] and _positive_cls(flow, info, pid) != {policy["prop_classes"][pid]}):
            _fail(flow, "已有奖励物品与官方背包分类不符，停止")
    missing = Counter(policy["prop_classes"][pid] for pid in expected if before["totals"][pid] == 0)
    if any(missing[kind] > before["free"][kind] for kind in (0, 1)):
        return False, None
    wallet = _wallet(flow)
    reply = _wire(flow, ROUTE_REWARD, {"pos": pos}, stage)
    _no_consume(flow, reply, stage)
    _reply_rewards(flow, reply, policy["tasks"][slot["id"]], stage)
    _same_wallet(flow, wallet, stage)
    _optional_sleep(sleep)
    _tb_refresh(flow, info, idx)
    after = _snapshot(flow, info, policy)
    if after["now"] < before["now"] or after["quota"] != before["quota"]:
        _fail(flow, "领奖后时间或每日次数异常，停止")
    for other in POSITIONS:
        if other != pos and after["slots"][other]["raw"] != before["slots"][other]["raw"]:
            _fail(flow, "领奖后其它派遣档位发生变化，停止")
    if after["slots"][pos]["state"] != "idle":
        _fail(flow, "领奖后目标档位未回到空闲，停止")
    if after["runes"] != before["runes"] or any(after["totals"][pid] < count for pid, count in before["totals"].items()):
        _fail(flow, "领奖后符石或已有物品异常减少，停止")
    delta = after["totals"] - before["totals"]
    if delta != expected:
        _fail(flow, "领奖后背包实际净增与该档奖励不符，停止")
    expected_free = before["free"].copy()
    for pid in expected:
        if before["totals"][pid] == 0:
            expected_free[policy["prop_classes"][pid]] -= 1
        if _positive_cls(flow, info, pid) != {policy["prop_classes"][pid]}:
            _fail(flow, "领奖后物品分类异常，停止")
    if after["free"] != expected_free:
        _fail(flow, "领奖后背包空格变化不符，停止")
    _same_wallet(flow, wallet, stage + "刷新存档")
    return True, after


def _positive_cls(flow, info, pid):
    classes = set()
    for key, row in info["bag"]["item"].items():
        if not isinstance(row, dict) or str(row.get("id", key)) != pid:
            continue
        count, kind = row.get("count"), row.get("isConsume")
        if type(count) is not int or count < 0 or type(kind) is not int or kind not in (0, 1):
            _fail(flow, "背包奖励物品记录异常，停止")
        if count > 0:
            classes.add(kind)
    return classes


def _dispatch(flow, info, idx, policy, before, pos, ids, sleep):
    stage = "派遣幻兽"
    slot = before["slots"][pos]
    wallet = _wallet(flow)
    reply = _wire(flow, ROUTE_COLLECT, {"pos": pos, "ids": ids}, stage)
    _no_consume(flow, reply, stage)
    _no_give(flow, reply, stage)
    _same_wallet(flow, wallet, stage)
    _optional_sleep(sleep)
    _tb_refresh(flow, info, idx)
    after = _snapshot(flow, info, policy)
    q0, q1 = before["quota"], after["quota"]
    if after["now"] < before["now"] or q1 != [q0[0], q0[1], q0[2] + 1]:
        _fail(flow, "派遣后时间或每日次数变化异常，停止")
    for other in POSITIONS:
        if other != pos and after["slots"][other]["raw"] != before["slots"][other]["raw"]:
            _fail(flow, "派遣后其它档位发生变化，停止")
    got = after["slots"][pos]
    if got["state"] != "running" or got["fairy"] != ids or got["id"] != slot["id"] or got["reward"] != slot["reward"]:
        _fail(flow, "派遣后目标档位、幻兽或任务与请求不符，停止")
    if after["totals"] != before["totals"] or after["free"] != before["free"] or after["runes"] != before["runes"]:
        _fail(flow, "派遣后背包发生变化，停止")
    _same_wallet(flow, wallet, stage + "刷新存档")
    return after


def _refresh_free(flow, info, idx, policy, before, sleep):
    stage = "免费刷新派遣"
    wallet = _wallet(flow)
    reply = _wire(flow, ROUTE_REFRESH, {"type": 0}, stage)
    _no_consume(flow, reply, stage)
    _no_give(flow, reply, stage)
    _same_wallet(flow, wallet, stage)
    _optional_sleep(sleep)
    _tb_refresh(flow, info, idx)
    after = _snapshot(flow, info, policy)
    q0, q1 = before["quota"], after["quota"]
    if after["now"] < before["now"] or q1 != [q0[0] + 1, q0[1], q0[2]]:
        _fail(flow, "刷新后时间、免费次数或点券次数变化异常，停止")
    for pos in POSITIONS:
        if before["slots"][pos]["state"] in ("running", "claimable") and after["slots"][pos]["raw"] != before["slots"][pos]["raw"]:
            _fail(flow, "刷新后非空闲档位发生变化，停止")
    if after["totals"] != before["totals"] or after["free"] != before["free"] or after["runes"] != before["runes"]:
        _fail(flow, "刷新后背包发生变化，停止")
    _same_wallet(flow, wallet, stage + "刷新存档")
    return after


def run_fairy_dispatch(flow, info, record_index, *, claim_first=True, sleep=time.sleep, policy=None, preferences=None):
    """只走免费路径；claim_first=False 时跳过已到期领奖，仅派空闲槽位。"""
    if type(record_index) is not int or record_index not in range(8) or not isinstance(info, dict):
        raise ValueError("幻兽派遣：存档槽或存档对象无效")
    if type(claim_first) is not bool:
        raise ValueError("幻兽派遣：先领奖开关必须为布尔值")
    preferences = normalize(preferences)
    positions = preference_positions(preferences)
    policy = _policy_default() if policy is None else _checked_policy(policy)
    _tb_refresh(flow, info, record_index)
    state = _snapshot(flow, info, policy)
    result = {"claimed": [], "dispatched": [], "refreshed": 0, "kept_for_space": [], "gains": Counter()}
    skipped_claims = set()
    for _ in range(16):
        candidate = None
        if claim_first:
            for pos in POSITIONS:
                if state["slots"][pos]["state"] == "claimable" and pos not in skipped_claims:
                    candidate = ("claim", pos)
                    break
        if candidate is None and state["quota"][2] < policy["help"]["send"] and any(state["slots"][p]["state"] == "idle" for p in positions):
            picked = _choose(flow, state, policy, positions, preferences)
            if picked is not None:
                candidate = ("dispatch", picked[1], picked[2])
            elif (state["quota"][0] < policy["help"]["free_refresh"]
                  and len(state["entities"]) - len(state["occupied"]) >= 2
                  and not any(s["state"]=="idle" for p,s in state["slots"].items() if p not in positions)):
                candidate = ("refresh",)
        if candidate is None:
            if state["quota"][2]==policy["help"]["send"] and _choose(flow,state,policy,positions,preferences) is not None:
                from game_version import extra_notice
                extra_notice("RUN_FAIRY_REWARD",flow,info)
            break
        if candidate[0] == "claim":
            pos = candidate[1]
            expected = state["slots"][pos]["reward"]
            ok, after_state = _claim(flow, info, record_index, policy, state, pos, sleep)
            if not ok:
                skipped_claims.add(pos)
                result["kept_for_space"].append(pos)
                continue
            state = after_state
            result["claimed"].append(pos)
            result["gains"].update(expected)
            print("%s已领取档位%d：%s" % (LABEL, pos, format_items("item", expected)))
        elif candidate[0] == "dispatch":
            pos, ids = candidate[1], candidate[2]
            name = state["slots"][pos]["name"]
            state = _dispatch(flow, info, record_index, policy, state, pos, ids, sleep)
            result["dispatched"].append({"pos": pos, "ids": tuple(ids), "task": name})
            print("%s档位%d已派遣：%s" % (LABEL, pos, name))
        else:
            state = _refresh_free(flow, info, record_index, policy, state, sleep)
            result["refreshed"] += 1
            print("%s已使用一次免费刷新" % LABEL)
    else:
        _fail(flow, "写入轮数超过安全上限，停止")
    result["gains"] = dict(result["gains"])
    result["sent"] = bool(result["claimed"] or result["dispatched"] or result["refreshed"])
    result["status"] = "completed" if result["sent"] else "no_action"
    if not result["sent"]:
        reasons = []
        if result["kept_for_space"]:
            reasons.append("背包空间不足，保留%d档已到期奖励" % len(result["kept_for_space"]))
        if not claim_first:
            reasons.append("已关闭先领奖设置")
        elif not any(slot["state"] == "claimable" for slot in state["slots"].values()):
            reasons.append("没有到期可领取的派遣奖励")
        if state["quota"][2] >= policy["help"]["send"]:
            reasons.append("今日派遣次数已用完")
        elif not any(state["slots"][p]["state"] == "idle" for p in positions):
            reasons.append("所选档位没有空闲位置")
        else:
            reasons.append("没有满足要求的空闲幻兽或奖励偏好")
            if state["quota"][0] >= policy["help"]["free_refresh"]:
                reasons.append("免费刷新次数已用完")
        print(LABEL + "当前没有可安全领取、派遣或免费刷新的项目：" + "；".join(reasons))
    return result
