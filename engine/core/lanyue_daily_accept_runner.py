"""精英每日任务接取：只占用当日接取次数，不战斗、不领奖、不购买。

本模块以官方 TaskType/VIP 配置构造白名单与额度，逐项刷新核对。
当前只有离线假传输和真号只读证据，尚无真实 acceptQuest 写入验收。
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import time

from game_version import latest_config_folder

MIN_ID, MAX_ID, TOTAL = 3001, 3077, 77


def _fail(flow, message):
    if hasattr(flow, "deny"):
        flow.deny(message)
    raise RuntimeError("[每日任务] " + message)


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params):
    try:
        reply = flow.request(route, params)
    except Exception as exc:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "%s 请求异常，结果不明，不重试：%s" % (route, str(exc)[:100]))
    if not _ok(reply):
        _fail(flow, "%s 未成功，结果不明，不重试：%s" % (route, str(reply.get("error", "无成功码"))[:100] if isinstance(reply, dict) else "非对象回包"))
    return reply


def _no_consume(flow, reply, where):
    consume = reply.get("consume")
    if consume is None:
        return
    if not isinstance(consume, list):
        _fail(flow, where + " 消耗字段不是列表")
    for row in consume:
        if not isinstance(row, dict) or type(row.get("count")) is not int or row["count"] != 0:
            _fail(flow, where + " 出现消耗或畸形消耗记录，停止且不重试")


def _wallet(flow):
    user = _read(flow, "connector.roleHandler.getUserInfo", {}).get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包回包缺少 user")
    for key in ("ticket", "yuanbao"):
        if type(user.get(key)) is not int or user[key] < 0:
            _fail(flow, "钱包 " + key + " 不是非负整数")
    return user["ticket"], user["yuanbao"]


def _bag(flow, info):
    bag = info.get("bag") if isinstance(info, dict) else None
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict) or not isinstance(bag.get("rune"), dict):
        _fail(flow, "存档缺少可核对的物品或灵符背包")
    return deepcopy({"item": bag["item"], "rune": bag["rune"]})


def _policy():
    config = latest_config_folder()
    if config is None:
        raise RuntimeError("每日任务：没有完整的官方配置表")
    rows = json.loads((config / "TaskType.json").read_text(encoding="utf-8"))
    vips = json.loads((config / "VIP.json").read_text(encoding="utf-8"))
    if not isinstance(rows, dict) or not isinstance(vips, dict):
        raise RuntimeError("每日任务：官方任务或 VIP 配置无效")
    tasks = []
    for value in sorted((v for v in rows.values() if isinstance(v, dict)), key=lambda row: int(row.get("id", 0)) if str(row.get("id", "")).isdecimal() else 0):
        if (type(value.get("taskClass")) is int and value["taskClass"] == 2
                and type(value.get("taskType")) is int and value["taskType"] == 0
                and type(value.get("activityId")) is int and value["activityId"] == -1
                and str(value.get("openModule")) == "-1" and str(value.get("targetNum")) == "1"
                and type(value.get("resetType")) is int and value["resetType"] == 1
                and str(value.get("id", "")).isdecimal() and MIN_ID <= int(value["id"]) <= MAX_ID):
            qid, mid = int(value["id"]), value.get("dungeonId")
            if (not isinstance(value.get("name"), str) or not value["name"].strip()
                    or type(mid) is not int or mid <= 0 or type(value.get("rewardId")) is not int):
                raise RuntimeError("每日任务：官方精英日常行字段无效")
            tasks.append({"id": qid, "mid": mid, "name": value["name"], "reward_id": value["rewardId"]})
    if tuple(t["id"] for t in tasks) != tuple(range(MIN_ID, MAX_ID + 1)):
        raise RuntimeError("每日任务：官方精英日常白名单不是连续的 3001–3077 共77项")
    quotas = []
    for level in range(len(vips)):
        row = vips.get(str(level))
        if not isinstance(row, dict) or str(row.get("id")) != str(level):
            raise RuntimeError("每日任务：官方 VIP 行身份不符")
        count = row.get("dailyTaskAccNum")
        if type(count) is not int or not 0 < count <= 10 or (quotas and count < quotas[-1]):
            raise RuntimeError("每日任务：官方 VIP 接取额度无效")
        quotas.append(count)
    if not quotas:
        raise RuntimeError("每日任务：官方 VIP 额度表为空")
    return {"tasks": tuple(tasks), "quotas": tuple(quotas)}


def _checked_policy(policy):
    if policy is None:
        return _policy()
    tasks = policy.get("tasks") if isinstance(policy, dict) else None
    quotas = policy.get("quotas") if isinstance(policy, dict) else None
    if (not isinstance(tasks, tuple) or len(tasks) != TOTAL
            or any(not isinstance(t, dict) or type(t.get("id")) is not int or not MIN_ID <= t["id"] <= MAX_ID for t in tasks)
            or tuple(t["id"] for t in tasks) != tuple(range(MIN_ID, MAX_ID + 1))
            or not isinstance(quotas, tuple) or not quotas or any(type(v) is not int or not 0 < v <= 10 for v in quotas)):
        raise ValueError("每日任务：接取策略无效")
    return policy


def _quota(flow, info, policy):
    vip = info.get("vip")
    level = vip.get("level") if isinstance(vip, dict) else None
    if type(level) is not int or not 0 <= level < len(policy["quotas"]):
        _fail(flow, "存档 VIP 等级无效")
    day = info.get("everyDaySetting")
    if not isinstance(day, dict) or type(day.get("resetTime")) is not int or day["resetTime"] <= 0:
        _fail(flow, "存档缺少有效每日重置标记")
    used, limit = day.get("dailyQuestCnt"), policy["quotas"][level]
    if type(used) is not int or used < 0 or used > limit:
        _fail(flow, "每日任务已用次数不是有效非负整数或超过官方额度")
    return {"level": level, "limit": limit, "used": used, "remaining": limit - used, "reset": day["resetTime"]}


def _refresh(flow, info, record_index):
    from teacher_trial import enter
    try:
        fresh = enter(flow, record_index)
    except Exception as exc:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, "刷新存档异常，结果不明，不重试：" + str(exc)[:100])
    if not isinstance(fresh, dict) or not fresh.get("uid"):
        _fail(flow, "刷新未返回有效存档")
    info.clear()
    info.update(deepcopy(fresh))
    return fresh


def _quests(flow):
    reply = _read(flow, "scene.questHandler.getQuestList", {})
    rows = reply.get("quest")
    if not isinstance(rows, list):
        _fail(flow, "任务清单缺少 quest 列表")
    out = {}
    for row in rows:
        if not isinstance(row, dict):
            _fail(flow, "任务清单含非对象行")
        raw_id = row.get("id")
        if type(raw_id) is int and raw_id >= 0:
            qid = raw_id
        elif isinstance(raw_id, str) and raw_id.isascii() and raw_id.isdigit():
            qid = int(raw_id)
        else:
            _fail(flow, "任务清单含无效编号")
        cls, status = row.get("taskClass"), row.get("status", row.get("state"))
        if type(cls) is not int or type(status) is not int or not 0 <= status <= 3:
            _fail(flow, "任务清单含无效分类或状态")
        if "status" in row and "state" in row and row["status"] != row["state"]:
            _fail(flow, "任务清单 status 与 state 矛盾")
        if qid in out:
            _fail(flow, "任务清单含重复编号")
        out[qid] = {"row": deepcopy(row), "taskClass": cls, "status": status}
    return out


def run(flow, info, record_index, task_choice="all", limit=0, *, sleep=time.sleep, policy=None):
    """按 choices 接取 0..limit 个任务；limit=0 表示用尽本次确认的剩余额度。

    task_choice 可为 ``"all"``、一个官方编号，或自选编号列表（也接受
    逗号分隔的非空字符串，便于旧任务配置传递）。自选列表保持用户顺序，
    真正可接数量始终取官方 VIP 日额度、服务器今日剩余和本次上限的交集；
    不会因为选了超过额度就扩容或购买次数。已有任务仍逐项跳过。
    """
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("每日任务：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("每日任务：存档信息无效")
    if type(limit) is not int or not 0 <= limit <= 5:
        raise ValueError("每日任务：本次接取上限只能选全部或1至5项")
    cfg = _checked_policy(policy)
    ids = [t["id"] for t in cfg["tasks"]]
    if task_choice == "all":
        targets = ids
    elif isinstance(task_choice, str) and task_choice.isascii() and task_choice.isdigit() and int(task_choice) in ids:
        targets = [int(task_choice)]
    elif isinstance(task_choice, str) and "," in task_choice:
        parts = task_choice.split(",")
        if (not parts or len(parts) > TOTAL or any(not p.isascii() or not p.isdigit() or int(p) not in ids for p in parts)
                or len(set(int(p) for p in parts)) != len(parts)):
            raise ValueError("每日任务：自选清单含白名单外、空或重复的任务")
        targets = [int(p) for p in parts]
    elif isinstance(task_choice, (list, tuple)):
        if not task_choice or len(task_choice) > TOTAL:
            raise ValueError("每日任务：自选清单需勾选1至77项官方任务")
        parsed = []
        for value in task_choice:
            if isinstance(value, str) and value.isascii() and value.isdigit() and int(value) in ids:
                parsed.append(int(value))
            else:
                raise ValueError("每日任务：自选清单含白名单外、空或类型无效的任务")
        if len(set(parsed)) != len(parsed):
            raise ValueError("每日任务：自选清单不能包含重复任务")
        targets = parsed
    else:
        raise ValueError("每日任务：所选任务不在官方精英日常白名单内")
    fresh = _refresh(flow, info, record_index)
    wallet = _wallet(flow)
    bag = _bag(flow, fresh)
    before = _quests(flow)
    quota = _quota(flow, fresh, cfg)
    if quota["remaining"] <= 0:
        print("[每日任务] 今日接取次数已用尽，不购买、不接取。", flush=True)
        return {"accepted": (), "count": 0, "status": "no_quota"}
    budget = quota["remaining"] if limit == 0 else min(limit, quota["remaining"])
    pending = [qid for qid in targets if qid not in before or before[qid]["status"] == 0]
    if not pending:
        print("[每日任务] 所选任务均已接取、进行中或已领取，无可接取项。", flush=True)
        return {"accepted": (), "count": 0, "status": "no_candidate"}
    accepted = []
    while pending and len(accepted) < budget:
        qid = pending.pop(0)
        old = before.get(qid)
        if old is not None and (old["status"] != 0 or old["taskClass"] != 2):
            _fail(flow, "待接任务状态或分类变化，停止")
        q = _quota(flow, info, cfg)
        if q["reset"] != quota["reset"] or q["limit"] != quota["limit"] or q["level"] != quota["level"]:
            _fail(flow, "每日重置标记、VIP 或额度发生变化，停止")
        if q["remaining"] <= 0:
            break
        wallet_now = _wallet(flow)
        if wallet_now != wallet:
            _fail(flow, "接取前钱包与基线不符，停止")
        reply = _read(flow, "scene.questHandler.acceptQuest", {"qId": qid})
        _no_consume(flow, reply, "接取回包")
        give = reply.get("give")
        if give not in (None, []):
            _fail(flow, "接取回包出现未预期奖励，停止")
        returned = reply.get("quest")
        rid = returned.get("id") if isinstance(returned, dict) else None
        if not ((type(rid) is int and rid == qid) or (isinstance(rid, str) and rid.isascii() and rid.isdigit() and int(rid) == qid)):
            _fail(flow, "接取回包未确认目标任务")
        if (type(returned.get("taskClass")) is not int or returned["taskClass"] != 2
                or type(returned.get("status")) is not int or returned["status"] != 1):
            _fail(flow, "接取回包未确认精英任务已在进行中")
        if _wallet(flow) != wallet:
            _fail(flow, "接取回包后钱包变化，停止")
        sleep(0.5)
        fresh = _refresh(flow, info, record_index)
        if _wallet(flow) != wallet:
            _fail(flow, "刷新后钱包变化，停止")
        after_bag = _bag(flow, fresh)
        if after_bag != bag:
            _fail(flow, "接取后背包物品或灵符变化，停止")
        after = _quests(flow)
        expected_keys = set(before) | {qid}
        if set(after) != expected_keys:
            _fail(flow, "接取后任务集合出现超出目标任务的增删，停止")
        for other, record in before.items():
            if other != qid and after[other]["row"] != record["row"]:
                _fail(flow, "接取后其它任务记录变化，停止")
        done = after.get(qid)
        if done is None or done["status"] != 1 or done["taskClass"] != 2:
            _fail(flow, "刷新后目标任务不是已接取进行中状态，停止")
        qa = _quota(flow, fresh, cfg)
        if qa["reset"] != q["reset"] or qa["limit"] != q["limit"] or qa["level"] != q["level"]:
            _fail(flow, "刷新后每日重置标记、VIP 或额度发生变化，停止")
        if qa["used"] != q["used"] + 1 or qa["remaining"] != q["remaining"] - 1:
            _fail(flow, "刷新后每日接取计数未恰好增加一次，停止")
        accepted.append(qid)
        before, bag, quota = after, after_bag, qa
        print("[每日任务] 已由刷新确认接取精英任务 %d；今日接取 %d/%d。" % (qid, qa["used"], qa["limit"]), flush=True)
        if pending and len(accepted) < budget:
            sleep(0.5)
    print("[每日任务] 本次确认接取 %d 项；只接取不战斗不领奖不购买%s。" % (len(accepted), "；额度已用尽" if quota["remaining"] == 0 else ""), flush=True)
    return {"accepted": tuple(accepted), "count": len(accepted), "status": "accepted" if accepted else "no_candidate"}
