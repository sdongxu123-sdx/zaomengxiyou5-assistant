# -*- coding: utf-8 -*-
"""产品独立灵宠试炼适配器：只打当前周天当日剩余关卡，可选一次经核实的免费重置。

不切层、不改阵容、不购买重置。每场协议通关后重新进档核对；每日计数遵循原参考工具箱与真实存档相符的稀疏字段语义：未下发或 null 表示 0；
畸形值或结算结果不明时不猜测、不补发，由外层日常守卫停止后续任务。
"""
from lanyue_reward_names import pet_trial_stage_name, reward_name
import json
import time

ROUND_CHOICES = (1, 2)
SETTLE_DELAY = 2
POST_DELAY = 1.2
_MISSING = object()


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[灵宠试炼] " + message)


def _read(flow, route, params, message):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, message)
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        _fail(flow, message)
    return reply


def _no_consume(flow, reply, message):
    consumed = reply.get("consume")
    if consumed is None:
        return
    if not isinstance(consumed, list):
        _fail(flow, message)
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, message)
        count = row.get("count", 0)
        if type(count) is not int or count < 0 or count > 0:
            _fail(flow, message)


def _wallet(flow):
    user = _read(flow, "connector.roleHandler.getUserInfo", {},
                 "无法核对点券和元宝，停止").get("user")
    if not isinstance(user, dict):
        _fail(flow, "点券元宝字段缺失，停止")
    wallet = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "点券或元宝字段无效，停止")
        wallet[name] = value
    return wallet


def _same_wallet(flow, baseline, when):
    if _wallet(flow) != baseline:
        _fail(flow, "点券或元宝在%s后变化，停止后续请求" % when)


def _rules():
    """从当前官方表取每层六关、每日次数上限和免费重置上限。"""
    from game_version import config_table_path
    layers = json.loads(config_table_path("PetChallengeLayer").read_text(encoding="utf-8-sig"))
    dungeons = json.loads(config_table_path("PetChallengDungeon").read_text(encoding="utf-8-sig"))
    if not isinstance(layers, dict) or not isinstance(dungeons, dict):
        raise RuntimeError("灵宠试炼官方配置格式无效")
    rules = {}
    for layer, row in layers.items():
        if not isinstance(row, dict):
            raise RuntimeError("灵宠试炼周天配置无效")
        lid, start, end, limit = (row.get(k) for k in ("id", "startId", "passId", "resetNumber"))
        if any(type(v) is not int for v in (lid, start, end, limit)) or str(lid) != str(layer) or limit < 0:
            raise RuntimeError("灵宠试炼周天配置字段无效")
        stages = []
        for sid in range(start, end + 1):
            stage = dungeons.get(str(sid))
            if not isinstance(stage, dict) or stage.get("id") != sid or stage.get("layerId") != lid:
                raise RuntimeError("灵宠试炼关卡配置与周天不匹配")
            maximum = stage.get("dailyCountMax")
            if type(maximum) is not int or maximum < 1 or not isinstance(stage.get("name"), str):
                raise RuntimeError("灵宠试炼关卡次数配置无效")
            stages.append((sid, maximum))
        if len(stages) != 6:
            raise RuntimeError("灵宠试炼当前周天不是六关，停止")
        rules[lid] = {"stages": stages, "reset_limit": limit}
    if not rules:
        raise RuntimeError("灵宠试炼周天配置为空")
    return rules


def _parse(flow, info, rules):
    pds, eds = info.get("petDungeonSetting"), info.get("everyDaySetting")
    if not isinstance(pds, dict) or not isinstance(eds, dict):
        raise RuntimeError("灵宠试炼资料缺少场景或每日设置")
    layer = pds.get("layerId")
    if type(layer) is not int or layer not in rules:
        _fail(flow, "当前周天不在官方配置中，停止")
    stone = pds.get("trialStone", 0)
    if type(stone) is not int or stone < 0:
        _fail(flow, "试炼石字段无效，停止")
    history = pds.get("dungeonHistory")
    if not isinstance(history, dict):
        _fail(flow, "灵宠试炼通关记录缺失，停止")
    day_reset = eds.get("resetTime", _MISSING)
    if day_reset is _MISSING or isinstance(day_reset, (dict, list, bool)) or day_reset is None or day_reset == "":
        _fail(flow, "每日重置标记缺失，停止")
    raw_used = eds.get("petDungeonResetCnt", _MISSING)
    # EveryDaySetting 每日计数初始化时可以省略/null，参考工具箱读取为 0。
    # 非空的畸形计数仍禁止执行；重置后必须回读为明确的 +1。
    if raw_used is _MISSING or raw_used is None:
        reset_used = 0
    elif type(raw_used) is int and raw_used >= 0:
        reset_used = raw_used
    else:
        _fail(flow, "每日重置次数格式异常，停止")
    stages = []
    for sid, maximum in rules[layer]["stages"]:
        raw = history.get(str(sid))
        if raw is None:
            count = 0
        elif isinstance(raw, dict):
            count = raw.get("dailyCnt", 0)
            if type(count) is not int or count < 0 or count > maximum:
                _fail(flow, "第%s关每日次数异常，停止" % sid)
        else:
            _fail(flow, "第%s关通关记录格式异常，停止" % sid)
        stages.append({"id": sid, "count": count, "limit": maximum, "passed": count >= maximum})
    return {"layer": layer, "stone": stone, "day_reset": day_reset,
            "reset_used": reset_used, "reset_limit": rules[layer]["reset_limit"], "stages": stages}


def _has_team(info):
    team = info.get("petDungeonTeam")
    return isinstance(team, list) and any(isinstance(v, str) and v and v != "-1" for v in team)


def run(flow, info, record_index, rounds, *, sleep=time.sleep, max_stages=None):
    """清当前周天自然剩余；rounds=2 时在可证实时免费重置一次再清一轮。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("灵宠试炼：存档槽位无效")
    if type(rounds) is not int or rounds not in ROUND_CHOICES:
        raise ValueError("灵宠试炼：本轮只能选择自然剩余或加一次免费重置")
    if not isinstance(info, dict):
        raise ValueError("灵宠试炼：存档资料无效")
    rules = _rules()
    import teacher_trial

    def refresh():
        try:
            fresh = teacher_trial.enter(flow, record_index)
        except Exception:
            if getattr(flow, "halted", False):
                raise
            _fail(flow, "重新进入存档失败，停止后续请求")
        if not isinstance(fresh, dict):
            _fail(flow, "刷新后的存档资料无效，停止")
        info.clear()
        info.update(fresh)
        return _parse(flow, info, rules)

    state = refresh()
    wallet = _wallet(flow)
    layer, day_reset, used = state["layer"], state["day_reset"], state["reset_used"]
    completed = 0
    print("[灵宠试炼] 第%d周天，今日已通过%d/6关，免费重置已用%d/%d。" % (
        layer, sum(stage["passed"] for stage in state["stages"]), used, state["reset_limit"]), flush=True)

    def verify_live(current, expected_used, stone_floor):
        _same_wallet(flow, wallet, "回读存档")
        if current["layer"] != layer or current["day_reset"] != day_reset:
            _fail(flow, "周天或每日重置标记在核对期间变化，停止后续请求")
        if current["reset_used"] != expected_used:
            _fail(flow, "每日重置次数在核对期间变化，停止后续请求")
        if current["stone"] < stone_floor:
            _fail(flow, "试炼石数量回退，停止后续请求")

    def begin(stage_id):
        return _read(flow, "scene.petHandler.beginChallengeDungeon", {"petDungeonId": stage_id},
                     "第%s关开局未确认成功，停止且不重试" % stage_id)

    def clear(current, expected_used, completed_count):
        for original in current["stages"]:
            if max_stages is not None and completed_count >= max_stages:
                break
            current = refresh()
            verify_live(current, expected_used, state["stone"])
            stage = next(s for s in current["stages"] if s["id"] == original["id"])
            if stage["passed"]:
                continue
            if not _has_team(info):
                _fail(flow, "当前没有可用灵宠阵容，未开局")
            _same_wallet(flow, wallet, "开局前")
            reply = begin(stage["id"])
            _no_consume(flow, reply, "第%s关开局出现非预期消耗，停止后续请求" % stage["id"])
            _same_wallet(flow, wallet, "开局回包后")
            sleep(SETTLE_DELAY)
            reply = _read(flow, "scene.petHandler.endChallengeDugeon", {"win": 1},
                          "第%s关结算未确认成功，停止且不重试" % stage["id"])
            _no_consume(flow, reply, "第%s关结算出现非预期消耗，停止后续请求" % stage["id"])
            fresh = refresh()
            verify_live(fresh, expected_used, current["stone"])
            passed = next(s for s in fresh["stages"] if s["id"] == stage["id"])
            if not passed["passed"]:
                _fail(flow, "服务器未确认第%s关通关，停止且不重试" % stage["id"])
            stone_gain = fresh["stone"] - current["stone"]
            current = fresh
            completed_count += 1
            print("[灵宠试炼·第%d周天·%s] 已通关，存档进度已核对；%s +%d。" % (layer, pet_trial_stage_name(stage["id"]), reward_name("coin", "trialStone"), stone_gain), flush=True)
            sleep(POST_DELAY)
        return current, completed_count

    state, completed = clear(state, used, completed)

    if max_stages is not None and completed >= max_stages:
        return completed
    if rounds == 2 and state["reset_used"] < state["reset_limit"]:
        # 只有官方配置允许、每日计数明确尚有免费额度时才发送重置。
        if not all(stage["passed"] for stage in state["stages"]):
            _fail(flow, "当前六关尚未全部通关，不发送重置")
        if not _has_team(info):
            _fail(flow, "当前没有可用灵宠阵容，未重置")
        _same_wallet(flow, wallet, "免费重置前")
        stone = state["stone"]
        reply = _read(flow, "scene.petHandler.resetPetChallengeDungeon",
                      {"petDungeonId": state["stages"][0]["id"]}, "免费重置未确认成功，停止且不重试")
        _no_consume(flow, reply, "免费重置出现非预期消耗，停止后续请求")
        fresh = refresh()
        _same_wallet(flow, wallet, "免费重置后")
        if (fresh["layer"] != layer or fresh["day_reset"] != day_reset
                or fresh["reset_used"] != state["reset_used"] + 1
                or fresh["stone"] != stone or any(stage["count"] != 0 for stage in fresh["stages"])):
            _fail(flow, "免费重置后的次数、进度或试炼石不符合预期，停止后续请求")
        print("[灵宠试炼] 免费重置已回读核对（%d/%d），继续今日六关。" % (fresh["reset_used"], fresh["reset_limit"]), flush=True)
        state, completed = clear(fresh, fresh["reset_used"], completed)
    elif rounds == 2:
        print("[灵宠试炼] 今日免费重置已用尽，不购买重置。", flush=True)
    if completed == 0:
        print("[灵宠试炼] 当前六关已完成，本次无可执行关卡。", flush=True)
    return completed
