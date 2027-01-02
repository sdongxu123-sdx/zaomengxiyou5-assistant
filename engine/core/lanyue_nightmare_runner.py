"""噩梦副本：只使用已通关关卡的每日共享免费宝箱，逐轮核对后结算。

这条适配路径不扫荡、不购买次数、不使用翡翠钥匙或其它付费翻牌。
协议通关提交内置结算参数，由服务器判定，不是实时手操或战斗模拟。
"""
import random
import time
from collections import Counter

from lanyue_reward_names import format_counts, reward_counts, stage_name

from version_adaptation import stage_ids
STAGES = stage_ids("nightmare")
FLIP_CHOICES = ("free", "none")
MAX_ROUNDS = 99
TREASURE_ID = 1400200
SETTLE_DELAY = 25
ROUND_DELAY = 1.2


def _fail(flow, message):
    """结果不明或出现额外消耗时，让批量保护停止后续任务。"""
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError("[噩梦] " + message)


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
    if type(passed) is not int or passed < 0:
        _fail(None, "关卡记录格式异常，停止")
    return {"passNum": passed}


def _treasure_remaining(flow, info):
    treasures = info.get("dungeonTreasure") if isinstance(info, dict) else None
    rec = treasures.get(str(TREASURE_ID)) if isinstance(treasures, dict) else None
    if not isinstance(rec, dict):
        _fail(flow, "缺少噩梦共享宝箱次数记录，停止")
    remain = rec.get("remainCnt")
    if type(remain) is not int or remain < 0:
        _fail(flow, "噩梦共享宝箱次数格式异常，停止")
    return remain


def _choose_stage(info, mid):
    """0 表示自动：只选有通关记录的最高噩梦关；不会越级尝试未解锁关。"""
    if mid:
        return mid, _round_record(info, mid)
    for candidate in reversed(STAGES):
        rec = _round_record(info, candidate)
        if rec is not None and rec["passNum"] > 0:
            return candidate, rec
    return 0, None


def _is_exp(drop):
    return drop.get("type") == "coin" and drop.get("subType") == "exp"


def _drop_index(flow, drop, ordinal):
    index = drop.get("dropIndex", ordinal)
    if type(index) is not int or index < 0:
        _fail(flow, "掉落索引格式异常，停止且不继续领取")
    return index


def _no_consume(flow, reply, message):
    consumed = reply.get("consume") or []
    if not isinstance(consumed, list):
        _fail(flow, "回包消耗字段格式异常，停止")
    for row in consumed:
        if not isinstance(row, dict):
            _fail(flow, "回包消耗字段格式异常，停止")
        count = row.get("count", 0)
        if type(count) is not int or count < 0:
            _fail(flow, "回包消耗数量格式异常，停止")
        if count > 0:
            _fail(flow, message)


def _claim_free_card(flow):
    """只翻首张免费牌；任何正消耗、字段不符或拒绝均停止后续轮次。"""
    cards = flow.request("scene.copyHandler.getCard", {})
    if not isinstance(cards, dict):
        _fail(flow, "牌面回包格式异常，停止翻牌")
    if not _ok(cards):
        _fail(flow, "牌面读取未成功，停止翻牌")
    items = cards.get("items")
    if not isinstance(items, list) or len(items) != 4:
        _fail(flow, "牌面不是四张，停止翻牌")
    replied = flow.request("scene.copyHandler.turnCard", {})
    if not isinstance(replied, dict):
        _fail(flow, "翻牌回包格式异常，停止且不重发")
    if not _ok(replied):
        _fail(flow, "免费首翻未成功，停止后续轮次且不重发")
    _no_consume(flow, replied, "免费首翻出现或疑似出现钥匙/付费消耗，停止")
    return replied


def run_rounds(flow, info, record_index, mid, flip, times, *, sleep=time.sleep):
    """按显式选择或自动最高噩梦关执行，最多两轮；返回核对成功的轮数。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("噩梦副本：存档槽位无效")
    if type(mid) is not int or (mid != 0 and mid not in STAGES):
        raise ValueError("噩梦副本：关卡不在支持列表")
    if flip not in FLIP_CHOICES:
        raise ValueError("噩梦副本：翻牌做法无效")
    if type(times) is not int or not 1 <= times <= MAX_ROUNDS:
        raise ValueError("噩梦副本：本次次数为1至99")
    if not isinstance(info, dict):
        raise ValueError("噩梦副本：存档资料无效")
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
    for _ in range(times):
        chosen, rec = _choose_stage(current, mid)
        if not chosen or rec is None:
            print("[噩梦] 所选关没有通关记录，跳过，不发送开局请求")
            break
        tag = "噩梦·%s" % stage_name(chosen)
        if rec["passNum"] <= 0:
            print("[%s] 尚未通关，不能使用免费重复路线，跳过" % tag)
            break
        remain = _treasure_remaining(flow, current)
        if remain <= 0:
            from game_version import quota_notice
            quota_notice("RUN_NIGHTMARE_FREE", times-completed, wallet["ticket"], TREASURE_ID, current)
            print("[%s] 次数不足，当前共享宝箱已用完，停止本轮" % tag)
            break

        rnd = random.randint(0, 9999)
        created = flow.request("scene.copyHandler.createSinglePlayerCopy",
                               {"mid": chosen, "rnd": rnd})
        if not isinstance(created, dict):
            _fail(flow, "开局回包格式异常，停止且不结算")
        if not _ok(created):
            print("[噩梦] 开局未成功，停止且不重试")
            break
        server_rnd = created.get("rnd")
        if type(server_rnd) is not int:
            _fail(flow, "开局回包缺少有效随机数，停止且不结算")
        xor = server_rnd ^ rnd
        if _wallet(flow) != wallet:
            _fail(flow, "开局后点券或元宝变化，已停止")
        drops = created.get("drops")
        if drops is None:
            drops = []
        if not isinstance(drops, list):
            _fail(flow, "场景掉落列表格式异常，停止且不继续领取")

        scene_gains = Counter()
        # 拾取本次创建实际返回的场景掉落；经验不领取，不凭空补掉落。
        for ordinal, drop in enumerate(drops):
            if not isinstance(drop, dict):
                _fail(flow, "场景掉落项格式异常，停止")
            if _is_exp(drop):
                continue
            salt = random.randint(1, 10000)
            picked = flow.request("scene.copyHandler.syncDropInfo", {
                "index": (_drop_index(flow, drop, ordinal) + salt) ^ xor,
                "key": salt ^ rnd,
            })
            if not isinstance(picked, dict):
                _fail(flow, "场景掉落回包格式异常，停止且不重发")
            if not _ok(picked):
                _fail(flow, "场景掉落领取未成功，停止且不重发")
            if not picked.get("filtered"):
                scene_gains.update(reward_counts(picked.get("give")))

        # 读取并逐件领取本次噩梦共享宝箱；经验跳过，任何消耗都停止。
        chest = flow.request("scene.copyHandler.getDungeonTreasureDrop", {})
        if not isinstance(chest, dict):
            _fail(flow, "共享宝箱回包格式异常，停止且不重发")
        if not _ok(chest):
            _fail(flow, "共享宝箱读取未成功，停止且不重发")
        _no_consume(flow, chest, "共享宝箱读取出现消耗，停止")
        rewards = chest.get("drop")
        if not isinstance(rewards, list) or not rewards:
            _fail(flow, "共享宝箱没有可核对的奖励列表，停止")
        claimed_count = 0
        unidentified_count = 0
        chest_gains = Counter()
        chest_listed = Counter()
        for ordinal, drop in enumerate(rewards):
            if not isinstance(drop, dict):
                _fail(flow, "共享宝箱奖励项格式异常，停止")
            if _is_exp(drop):
                continue
            index = _drop_index(flow, drop, ordinal)
            reward = flow.request("scene.copyHandler.getDungeonTreasureReward", {"i": index})
            if not isinstance(reward, dict):
                _fail(flow, "共享宝箱领取回包格式异常，停止且不重发")
            if not _ok(reward):
                _fail(flow, "共享宝箱奖励领取未成功，停止且不重发")
            _no_consume(flow, reward, "共享宝箱领取出现消耗，停止")
            claimed_count += 1
            confirmed = reward_counts(reward.get("give"))
            if confirmed:
                chest_gains.update(confirmed)
            elif reward.get("give") is None:
                # 有成功领奖回执且原列表明示奖励；与实际发放回包分开显示。
                listed = reward_counts([drop])
                if listed:
                    chest_listed.update(listed)
                else:
                    unidentified_count += 1
            else:
                unidentified_count += 1

        sleep(SETTLE_DELAY)
        finished = flow.request("scene.copyHandler.finishSingleCopy", {
            "win": 1, "rnd": xor, "star": 3, "starInfo": 7,
            "sceneBuffScore": 0, "maxCombo": 0, "killMonsterCnt": 0,
            "useMagicWeaponCnt": 0, "useBossCardCnt": 0,
        })
        if not isinstance(finished, dict):
            _fail(flow, "结算回包格式异常，停止且不重发")
        if not _ok(finished):
            print("[噩梦] 结算未成功，停止且不重试")
            break
        if _wallet(flow) != wallet:
            _fail(flow, "结算后点券或元宝变化，已停止")

        card_reply = None
        if flip == "free":
            card_reply = _claim_free_card(flow)
            if _wallet(flow) != wallet:
                _fail(flow, "翻牌后点券或元宝变化，已停止")

        updated = fresh_info()
        left = _treasure_remaining(flow, updated)
        if left != remain - 1:
            _fail(flow, "结算后共享免费次数变化不符，停止且不重发")
        current = updated
        completed += 1
        details = []
        if chest_gains:
            details.append("宝箱奖励：" + format_counts(chest_gains))
        if chest_listed:
            details.append("宝箱列表确认领取：" + format_counts(chest_listed))
        if unidentified_count:
            details.append("%d项奖励未下发可核对名称或数量" % unidentified_count)
        if scene_gains:
            details.append("场景拾取：" + format_counts(scene_gains))
        if card_reply is not None:
            card_gains = reward_counts(card_reply.get("give"))
            details.append("免费首翻：" + (format_counts(card_gains) or "已核对，未下发奖励明细"))
        else:
            details.append("未翻牌")
        print("[%s] 第%d次协议通关已核对；宝箱领取%d项；%s；剩余共享次数%d"
              % (tag, completed, claimed_count, "；".join(details), left))
        sleep(ROUND_DELAY)
    if completed:
        print("[噩梦] 已核对完成%d轮；本段只用已有共享次数，未使用翡翠钥匙" % completed)
    return completed
