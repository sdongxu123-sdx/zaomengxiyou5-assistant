"""精英副本：按云端“起点 → 目标关”的连续选择，逐关使用免费额度。

card 是推荐做法：协议通关后领取本次非经验掉落，等待结算，再请求并翻开
首张免费牌；只发免费请求，发现任何正消耗、钱包变化或结果不明就停止。
这是内置结算参数与免费翻牌协议，不是实时手操或战斗模拟。
manual 保留为明确选择的“通关但不翻牌”；sweep 是明确选择的耗能速通，
每轮消耗 10 速通能量，只对已通关关生效，绝不冒充免费翻牌。
"""
import random
import re
import time
from collections import Counter
from lanyue_reward_names import format_counts, reward_counts, stage_name

from version_adaptation import stage_ids
STAGES = stage_ids("elite")
MODES = ("card", "stone", "manual", "sweep")


def is_stone_drop(drop):
    code = str(drop.get("subType", ""))
    return (drop.get("type") == "item" and len(code) == 9 and code.startswith("101005")
            and code.isascii() and code.isdigit() and code[-3:] != "000")
MAX_ROUNDS = 2
CARD_DELAY = 25


def _fail(flow, message):
    """结果不明或出现额外消耗时，让批量保护停止后续任务。"""
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[精英] " + message)


def _ok(reply):
    return reply.get("code", 200) == 200 and not reply.get("error")


def _wallet(flow):
    reply = flow.request("connector.roleHandler.getUserInfo", {})
    if not isinstance(reply, dict) or not _ok(reply):
        _fail(flow, "无法核对点券和元宝，停止")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    out = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        out[name] = value
    return out


def _round_record(info, mid):
    dungeons = info.get("dungeon") if isinstance(info, dict) else None
    rec = dungeons.get(str(mid)) if isinstance(dungeons, dict) else None
    if not isinstance(rec, dict):
        return None
    passed = rec.get("passNum", 0)
    used = rec.get("dailyCount")
    if type(passed) is not int or passed < 0 or type(used) is not int or used < 0:
        _fail(None, "关卡记录格式异常，停止")
    return {"passNum": passed, "dailyCount": used}


def _no_consume(flow, reply, message):
    """免费请求应没有正消耗；兼容 []、缺失或 count=0 的服务端元数据。"""
    consumed = reply.get("consume") or []
    if not isinstance(consumed, list):
        _fail(flow, "消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, "消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, message)


def _choose_stage(info, mid, end, times, spent):
    """自动取最高可打关；显式起点→目标关按关卡号升序逐关补齐。

    每关最多尝试 times 轮，服务器每日上限仍为 2；未通关、无记录或次数
    已满的关只跳过，不发开局请求。0 表示没有可执行目标。
    """
    if mid:
        candidates = (s for s in STAGES if mid<=s<=(end or mid))
    else:
        candidates = reversed(STAGES)
    for candidate in candidates:
        if spent.get(candidate, 0) >= times:
            continue
        rec = _round_record(info, candidate)
        if rec is not None and rec["passNum"] > 0 and rec["dailyCount"] < MAX_ROUNDS:
            return candidate, rec
    return 0, None


def _confirmed_full_bag(info):
    # The official inventory divides ordinary and consumable item slots.
    # Only label a category full when its capacity AND positive occupied
    # slots are known. A sparse/unknown snapshot is not evidence of fullness.
    bag = info.get("bag") if isinstance(info, dict) else None
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        return ()
    maximum = [bag.get("itemBagMax"), bag.get("consumablesBagMax")]
    if any(type(v) is not int or v <= 0 for v in maximum):
        return ()
    counts = [0, 0]
    props = None
    for key, row in bag["item"].items():
        if not isinstance(row, dict) or type(row.get("count")) is not int or row["count"] < 0:
            return ()
        if not row["count"]:
            continue
        kind = row.get("isConsume")
        if kind is None:
            if props is None:
                try:
                    from game_version import config_table_path
                    import json
                    props = json.loads(config_table_path("Prop").read_text(encoding="utf-8-sig"))
                except (OSError, ValueError, TypeError):
                    return ()
            pid = str(row.get("id", key))
            item = props.get(pid) if isinstance(props, dict) else None
            kind = item.get("isConsume") if isinstance(item, dict) else None
        if type(kind) is not int or kind not in (0, 1):
            return ()
        counts[kind] += 1
    if any(used > cap for used, cap in zip(counts, maximum)):
        return ()
    return tuple(name for name, used, cap in zip(("普通物品", "消耗品"), counts, maximum) if used == cap)


class _ConfirmedFlipRefusal(RuntimeError):
    pass


def _confirmed_flip_refusal(reply):
    # Accept only exact, known business rejections with no reward/consumption
    # indicated. A generic failure, timeout, malformed reply or unexpected
    # payment is not a safe local-stop signal.
    if not isinstance(reply, dict) or type(reply.get("code")) is not int or reply["code"] == 200:
        return None
    error = reply.get("error")
    if not isinstance(error, str):
        return None
    error = error.strip()
    if not (re.fullmatch(r"(?:普通物品|普通|物品|消耗品|道具)?背包(?:空间不足|空位不足|已满|不足)[！!。]?", error)
            or error in ("免费翻牌次数不足", "免费翻牌次数已用完", "免费翻牌次数已用尽", "今日免费翻牌次数已用完", "今日免费翻牌次数已用尽")):
        return None
    if reply.get("consume") not in (None, []) or reply.get("give") not in (None, []) or reply.get("drops") not in (None, []):
        return None
    return error


def _stop_local(flow, message):
    deny = getattr(flow, "deny_task", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[精英] " + message)


def _unknown_reward_rows(rows):
    if not isinstance(rows, list):
        return int(rows is not None)
    return sum(1 for row in rows if not (isinstance(row, dict) and row.get("type") == "coin" and row.get("subType") == "exp") and not reward_counts([row]))


def _reward_summary(rows):
    details = format_counts(reward_counts(rows))
    unknown = _unknown_reward_rows(rows)
    if unknown:
        details += ("；" if details else "") + "%d项名称或数量明细暂缺" % unknown
    return details or "非经验奖励明细暂缺（操作已确认）"


def _claim_free_card(flow):
    """读取服务器本次牌面并只翻首张免费牌；不买牌、不续翻。"""
    cards = flow.request("scene.copyHandler.getCard", {})
    if not isinstance(cards, dict):
        _fail(flow, "牌面回包格式异常，停止翻牌")
    if not _ok(cards):
        _fail(flow, "牌面读取未成功，停止翻牌")
    items = cards.get("items")
    if not isinstance(items, (list, dict)) or not items:
        _fail(flow, "服务器没有返回可翻牌面，停止翻牌")
    turned = flow.request("scene.copyHandler.turnCard", {})
    if not isinstance(turned, dict):
        _fail(flow, "翻牌回包格式异常，停止且不重发")
    if not _ok(turned):
        refusal = _confirmed_flip_refusal(turned)
        if refusal:
            raise _ConfirmedFlipRefusal(refusal)
        code = turned.get("code")
        detail = "（服务端状态码%s，拒绝原因未确认）" % code if type(code) is int else "（缺少有效状态码）"
        _fail(flow, "免费翻牌未成功" + detail + "，停止后续轮次且不重发")
    _no_consume(flow, turned, "翻牌出现非预期消耗，停止后续轮次")
    give = turned.get("give")
    if give is None:
        give = []
    if not isinstance(give, list) or any(not isinstance(row, dict) for row in give):
        _fail(flow, "翻牌奖励字段格式异常，停止后续轮次")
    return give


def run_rounds(flow, info, record_index, mid, mode, times, *, end=0, sleep=time.sleep):
    """执行单关、自动或起点→目标连续范围，返回已完整核对的轮数。

    mid=0,end=0：自动选定仍有次数的最高已通关单关，后续不切关。
    mid=关卡,end=0或end=mid：只打该关；end 为更大关卡时包含两端，
    按关卡号升序，每关最多 times 轮（1或2）。只选已通关的关。
    """
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("精英副本：存档槽位无效")
    if type(mid) is not int or (mid != 0 and mid not in STAGES):
        raise ValueError("精英副本：关卡不在支持列表")
    if type(end) is not int or (end != 0 and end not in STAGES):
        raise ValueError("精英副本：目标关卡不在支持列表")
    if mid == 0 and end != 0:
        raise ValueError("精英副本：自动起点不能指定目标关卡")
    if mid and end and end < mid:
        raise ValueError("精英副本：目标关卡不能早于起始关卡")
    if mode == "universal":
        if mid or end:
            raise ValueError("万能强化石由独立翻牌器选择可用精英关")
        from lanyue_elite_stone_runner import run as free_flips
        return free_flips(flow, info, record_index, times, sleep=sleep)["rounds"]
    if mode not in MODES:
        raise ValueError("精英副本：本轮做法无效")
    if type(times) is not int or not 1 <= times <= MAX_ROUNDS:
        raise ValueError("精英副本：本次次数只能为1或2")
    if not isinstance(info, dict):
        raise ValueError("精英副本：存档资料无效")
    try:
        return _run_checked(flow, info, record_index, mid, mode, times, end, sleep)
    except Exception:
        # The outer daily task wrapper catches ordinary exceptions. Mark
        # the batch halted before control returns to it, even on read errors.
        if not getattr(flow, "halted", False) and callable(getattr(flow, "deny", None)):
            flow.deny("精英副本核对中断，结果不明；停止后续任务，请先检查次数和背包")
        raise


def _run_checked(flow, info, record_index, mid, mode, times, end, sleep):
    from teacher_trial import enter

    def fresh_info():
        fresh = enter(flow, record_index)
        if not isinstance(fresh, dict):
            _fail(flow, "刷新存档资料失败，停止")
        info.clear()
        info.update(fresh)
        return info

    current = fresh_info()
    wallet = _wallet(flow)
    completed = 0
    spent = {}
    # Auto means one map, not a descending range. Bind once on the fresh
    # save; a subsequent refresh may exhaust it but must not broaden consent.
    if not mid:
        mid, _ = _choose_stage(current, 0, 0, times, spent)
        if not mid:
            print("[精英] 没有已通关且仍有免费次数的关，跳过，不发送开局请求")
            return 0
    stage_count = sum(mid<=s<=(end or mid) for s in STAGES)
    for _ in range(times * stage_count):
        chosen, rec = _choose_stage(current, mid, end, times, spent)
        if not chosen or rec is None:
            if not completed:
                print("[精英] 所选范围没有已通关且仍有免费次数的关，跳过，不发送开局请求")
            break
        tag = "精英·%s" % stage_name(chosen)
        if mode in ("card", "stone"):
            full = _confirmed_full_bag(current)
            if full:
                reason = "%s背包空间不足，至少预留1格再翻牌；未发送本轮开局请求" % "、".join(full)
                if completed:
                    _stop_local(flow, "已核对完成%d轮；%s，停止剩余轮次" % (completed, reason))
                print("[%s] %s，跳过" % (tag, reason))
                return 0
        # 仅显式范围可以切换关卡；ticket/元宝基线跨步骤保持不变。
        if mode == "sweep":
            energy = current.get("sweepEnergy")
            if type(energy) is not int or energy < 0:
                _fail(flow, "无法确认速通能量，停止")
            if energy < 10:
                print("[%s] 速通能量不足10，停止，不购买" % tag)
                break
            reply = flow.request("scene.copyHandler.sweep",
                                 {"mid": chosen, "type": 0, "passNum": rec["passNum"]})
            if not isinstance(reply, dict):
                _fail(flow, "扫荡回包格式异常，停止")
            if not _ok(reply):
                print("[精英] 扫荡未成功，停止且不重试")
                break
            consumes = reply.get("consume") or []
            if not isinstance(consumes, list) or any(
                    not isinstance(item, dict) or item.get("subType") != "sweepEnergy"
                    for item in consumes):
                _fail(flow, "扫荡回包出现速通能量以外的消耗，已停止")
            if _wallet(flow) != wallet:
                _fail(flow, "扫荡后点券或元宝变化，已停止")
            updated = fresh_info()
            now = _round_record(updated, chosen)
            left = updated.get("sweepEnergy")
            if now is None or now["dailyCount"] != rec["dailyCount"] + 1:
                _fail(flow, "扫荡后免费次数变化不符，停止且不重发")
            if type(left) is not int or left != energy - 10:
                _fail(flow, "扫荡后能量扣除与预期不符，停止且不重发")
            action = "耗能扫荡完成，剩余速通能量%d；扫荡奖励：%s" % (left, _reward_summary(reply.get("give")))
            settle_sleep = 1.2
        else:
            # card 与 manual 都只提交协议通关参数，由服务器判定胜负与掉落。
            rnd = random.randint(0, 9999)
            created = flow.request("scene.copyHandler.createSinglePlayerCopy",
                                   {"mid": chosen, "rnd": rnd})
            if not isinstance(created, dict):
                _fail(flow, "开局回包格式异常，停止且不结算")
            if not _ok(created):
                print("[精英] 开局未成功，停止且不重试")
                break
            server_rnd = created.get("rnd")
            if type(server_rnd) is not int:
                _fail(flow, "开局回包缺少有效随机数，停止且不结算")
            xor = server_rnd ^ rnd
            if _wallet(flow) != wallet:
                _fail(flow, "开局后点券或元宝变化，已停止")
            scene_gains, scene_listed = Counter(), Counter()
            scene_unknown = 0
            scene_detail = ""
            if mode in ("card", "stone"):
                drops = created.get("drops")
                if drops is None:
                    drops = []
                if not isinstance(drops, list) or any(not isinstance(row, dict) for row in drops):
                    _fail(flow, "场景掉落列表格式异常，停止且不继续领取")
                sleep(CARD_DELAY)
                # 原版仅 sync 真实返回的非经验掉落，不虚构或补齐奖励。
                for ordinal, drop in enumerate(drops):
                    if mode == "stone" and not is_stone_drop(drop):
                        continue
                    if drop.get("type") == "coin" and drop.get("subType") == "exp":
                        continue
                    salt = random.randint(1, 10000)
                    picked = flow.request("scene.copyHandler.syncDropInfo", {
                        "index": (ordinal + salt) ^ xor,
                        "key": salt ^ rnd,
                    })
                    if not isinstance(picked, dict):
                        _fail(flow, "场景掉落回包格式异常，停止且不重发")
                    if not _ok(picked):
                        _fail(flow, "场景掉落领取未成功，停止结算且不重发")
                    _no_consume(flow, picked, "场景掉落领取出现非预期消耗，停止结算")
                    if _wallet(flow) != wallet:
                        _fail(flow, "领取场景掉落后点券或元宝变化，已停止")
                    if picked.get("filtered"):
                        continue
                    rows = picked.get("give")
                    confirmed = reward_counts(rows)
                    if confirmed:
                        scene_gains.update(confirmed)
                        scene_unknown += _unknown_reward_rows(rows)
                    elif rows is None:
                        listed = reward_counts([drop])
                        if listed:
                            scene_listed.update(listed)
                        else:
                            scene_unknown += 1
                    else:
                        scene_unknown += _unknown_reward_rows(rows) or 1
                label = "场景拾取（只捡强化石）" if mode == "stone" else "场景拾取"
                details = []
                if scene_gains:
                    details.append(format_counts(scene_gains))
                if scene_listed:
                    details.append("成功领取，场景列表明细：" + format_counts(scene_listed))
                if scene_unknown:
                    details.append("%d项领取回执名称或数量明细暂缺" % scene_unknown)
                scene_detail = label + "：" + ("；".join(details) or "无可拾取奖励")
                finish_params = {
                    "win": 1, "rnd": xor, "star": 3, "starInfo": 7,
                    "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
                    "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
                }
            else:
                sleep(2)
                finish_params = {"win": 1, "rnd": xor, "star": 3, "starInfo": 7}
            finished = flow.request("scene.copyHandler.finishSingleCopy", finish_params)
            if not isinstance(finished, dict):
                _fail(flow, "结算回包格式异常，停止且不重试")
            if not _ok(finished):
                print("[精英] 结算未成功，停止且不重试")
                break
            if _wallet(flow) != wallet:
                _fail(flow, "结算后点券或元宝变化，已停止")
            flipped = False
            if mode in ("card", "stone"):
                identity = (current.get("uid"), current.get("_id") or current.get("rid"))
                daily = current.get("everyDaySetting")
                reset = daily.get("resetTime") if isinstance(daily, dict) else None
                energy = current.get("sweepEnergy")
                try:
                    card_rows = _claim_free_card(flow)
                except _ConfirmedFlipRefusal as exc:
                    # The boss settlement succeeded, but the card request
                    # explicitly rejected an unmodified reward. Re-read the
                    # current save rather than retrying any battle or card.
                    updated = fresh_info()
                    now = _round_record(updated, chosen)
                    daily = updated.get("everyDaySetting")
                    after_reset = daily.get("resetTime") if isinstance(daily, dict) else None
                    if (not all(identity) or (updated.get("uid"), updated.get("_id") or updated.get("rid")) != identity
                            or type(reset) is not int or reset <= 0 or after_reset != reset
                            or now is None or now["dailyCount"] != rec["dailyCount"]+1
                            or now["passNum"] < rec["passNum"]
                            or type(energy) is not int or energy < 0 or updated.get("sweepEnergy") != energy
                            or _wallet(flow) != wallet):
                        _fail(flow, "免费翻牌明确拒绝（%s），但存档、次数、速通能量或钱包未确认，停止且不重发" % exc)
                    if scene_detail:
                        print("[%s] %s" % (tag, scene_detail), flush=True)
                    _stop_local(flow, "免费翻牌明确拒绝：%s；本关已结算、次数及点券元宝已核对，保留已获得奖励，不重发，停止剩余精英轮次" % exc)
                if _wallet(flow) != wallet:
                    _fail(flow, "翻牌后点券或元宝变化，已停止")
                flipped = True
            updated = fresh_info()
            now = _round_record(updated, chosen)
            if now is None or now["dailyCount"] != rec["dailyCount"] + 1:
                _fail(flow, "结算后免费次数变化不符，停止且不重发")
            details = [scene_detail] if scene_detail else []
            if finished.get("give"):
                details.append("通关奖励：" + _reward_summary(finished.get("give")))
            if flipped:
                details.append("免费首翻：" + _reward_summary(card_rows))
                action = "协议通关与首张免费翻牌已核对"
            else:
                action = "协议通关已核对，未翻牌"
            if details:
                action += "；" + "；".join(details)
            settle_sleep = 1.2
        current = updated
        spent[chosen] = spent.get(chosen, 0) + 1
        completed += 1
        print("[%s] 第%d次%s" % (tag, completed, action))
        sleep(settle_sleep)
    if completed:
        print("[精英] 已核对完成%d轮；点券和元宝未变化，未购买次数或能量" % completed)
    return completed
