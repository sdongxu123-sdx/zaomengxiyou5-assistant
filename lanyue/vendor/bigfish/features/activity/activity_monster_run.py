# -*- coding: utf-8 -*-
"""副本偶遇活动怪：通用执行器 + 每期活动只覆盖配置钩子的子类。

活动怪的 monsterID 每期换号段（玉兔期 906605–906627，2026 万圣节 901653–901687），
「这期活动怪掉什么道具」才是稳定判据，所以由子类给出判据：
按产物道具 id（新活动推荐）或按 monsterID（玉兔旧清单）。

掉落是全捡的——和日常副本一样把这一关列出的掉落包逐个领走，活动怪那一包只出活动产物，
同场的灵魂/材料/装备不会丢；matches 只决定「哪些算夺回」并据此计数、判断服务器有没有推进计数。

上限、可打关、出现率全部来自配置表；读不到就只报不刷，不拿旧期数值凑。

卡上限：服务器只在进关时判当日上限，9 个时再进一场拿 2 个能到 11（公告口径
「运气好最多可夺回 11 个」）。每场固定掉 2 个时计数永远是偶数，所以正好会顶到
常规上限的那一场（8+2）只捡 1 个落到 9，留一次 9→11 的机会。
因此调用方必须把本项排在精英关等日常副本之前：那些副本也会刷出活动怪并一键全捡，
8 个时捡满 2 个就把当天钉死在 10，再补也补不回来。
"""
import math
import random
import time
from collections import defaultdict

from item_labels import reward_name
from main_farm import _create, _finish
from teacher_trial import enter

PICKUP_WAIT = 5   # 掉落进包后等一会儿再结算，结算太快服务器不计数（玉兔实测口径）
VERIFY_EVERY = 3    # 每 3 场才全量回读存档校验一次计数，其余场次本地推进（见 run 内注释）
MAX_RUNS = 40       # 单轮最多进关场数：回读降频后每场约 10 秒，再多就是空跑烧时间
COUNT_KEY = "dungeonActivityCnt"


def monster_matcher(monster_ids):
    """按 monsterID 认活动怪自己那一包：旧配置（rabbit_activity.json）的口径。"""
    wanted = {str(m) for m in monster_ids}
    return lambda drop: str(drop.get("monsterId")) in wanted


def count(info, key=COUNT_KEY):
    """今日已夺回数量；everyDaySetting 是稀疏字典，缺键 = 今日 0 次。"""
    return int((info.get("everyDaySetting") or {}).get(key) or 0)


def _ticket(flow):
    return (flow.request("connector.roleHandler.getUserInfo", {}).get("user") or {}).get("ticket")


def _cleared(info, mid):
    from daily_auto import _dungeon_rec
    rec = _dungeon_rec(info, mid)
    return bool(rec) and int(rec.get("passNum") or 0) > 0


def _side_text(bag, limit=3):
    """同场顺手捡到的普通掉落，压缩成一行；只用于日志，不参与夺回计数。"""
    items = sorted(bag.items(), key=lambda pair: -pair[1])
    if not items:
        return ""
    text = "、".join("%s×%d" % pair for pair in items[:limit])
    if len(items) > limit:
        text += " 等%d项" % len(items)
    return "（顺带 %s）" % text


class ActivityMonster:
    """通用执行器：领取协议固定在这里，子类只覆盖这一期活动的配置钩子。

    stages：候选关 [{mid, name, chance, probability}]，第一个是首选；
    daily_max：今日上限，None 表示配置表读不到，此时只报不刷；
    matches：地面 drops 里哪些算本期活动产物；
    lucky_tail：服务器只在进关时判上限，是否在顶到常规上限的那一场少捡一个。
    """

    label = "活动怪"
    unit = "个"
    lucky_tail = False

    def __init__(self, info, max_runs=None):
        self.info = info
        self.max_runs = max_runs

    def stages(self):
        return []

    def daily_max(self):
        return None

    def matches(self, drop):
        return False

    def display_name(self, drop):
        return reward_name(drop.get("subType")) or str(drop.get("subType"))

    def skip_reason(self):
        return None

    def run(self, flow, slot):
        """刷到今日上限为止；info 逐场用服务器回读的存档覆盖。"""
        info = self.info
        label, unit = self.label, self.unit
        from daily_auto import _agg_drops
        daily_max = self.daily_max()
        used = count(info)
        reason = self.skip_reason()
        if reason:
            print("[%s] %s" % (label, reason), flush=True)
            return
        if daily_max is None:
            print("[%s] 今日已夺回 %d %s，但配置表读不到每日上限，不自动补刷" % (label, used, unit),
                  flush=True)
            return
        if used >= daily_max:
            print("[%s] 今日 %d/%d 已达上限，跳过" % (label, used, daily_max), flush=True)
            return
        stage = next((s for s in self.stages() if _cleared(info, s["mid"])), None)
        if not stage:
            print("[%s] 没有已通关且会刷活动怪的关卡，跳过" % label, flush=True)
            return
        need = daily_max - used
        # 旧清单（玉兔）只有掉率、没有出现率，此时按掉率估场次，不当成 0
        chance = stage.get("chance")
        chance = 1.0 if chance is None else float(chance)
        probability = float(stage.get("probability") or 0)
        per_run = chance * probability
        if per_run <= 0:
            print("[%s] %s 的出现率或掉率是 0，跳过" % (label, stage["name"]), flush=True)
            return
        budget = min(self.max_runs or MAX_RUNS, max(1, int(math.ceil(need / per_run * 3))))
        odds = ("出现率 %s%%、掉率 %s%%" % (round(chance * 100, 1), round(probability * 100, 1))
                if stage.get("chance") is not None else "掉率 %s%%" % round(probability * 100, 1))
        print("[%s] 今日 %d/%d，还差 %d %s；打 %s（%s），最多尝试 %d 场（每 %d 场回读校验一次计数）"
              % (label, used, daily_max, need, unit, stage["name"], odds, budget, VERIFY_EVERY),
              flush=True)

        attempts = gained = 0
        side_total = defaultdict(int)
        while used < daily_max and attempts < budget:
            attempts += 1
            points = _ticket(flow)
            created = client_rnd = None
            picked = {}
            other = defaultdict(int)
            pickup_error = None
            left = 0
            need_verify = False
            try:
                client_rnd, created = _create(flow, stage["mid"])
                server_rnd = int(created["rnd"])
                # 这一关所有怪的掉落都按日常副本的口径捡走：活动包本身只出产物
                # （本期 dropId 5016/5017 的 spirit=0），只捡活动怪等于把同场的灵魂、
                # 材料、装备全丢在原地。matches 只决定「哪些算夺回活动产物」并计数。
                drops = created.get("drops") or []
                matched = [drop for drop in drops if self.matches(drop)]
                claim_quota = len(matched)
                if self.lucky_tail and claim_quota >= 2 and used + claim_quota == daily_max:
                    claim_quota = daily_max - 1 - used
                left = len(matched) - claim_quota
                for index, drop in enumerate(drops):
                    mine = self.matches(drop)
                    if mine and claim_quota <= 0:
                        continue  # 故意留一个在场上，换下一场 9→11
                    salt = random.randint(1, 10000)
                    reply = flow.request("scene.copyHandler.syncDropInfo", {
                        "index": (int(drop.get("dropIndex", index)) + salt) ^ (server_rnd ^ client_rnd),
                        "key": salt ^ client_rnd})
                    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
                        if mine:
                            # 活动产物没领到 = 这一场白打，且计数口径可疑，停
                            pickup_error = ((reply.get("error") if isinstance(reply, dict) else reply)
                                            or "无回复")
                            break
                        continue  # 普通掉落失败（背包满一类）只跳过，不影响夺回计数
                    if mine:
                        claim_quota -= 1
                        name = self.display_name(drop)
                        picked[name] = picked.get(name, 0) + int(drop.get("count") or 1)
                    else:
                        _agg_drops(other, reply.get("give"))
                time.sleep(PICKUP_WAIT)
                _finish(flow, created, client_rnd, win=True, mid=stage["mid"])
                created = None
            finally:
                if created is not None:
                    try:
                        _finish(flow, created, client_rnd, win=False)
                    except Exception:
                        pass
                # 计数回读降频：全量回读存档（enter）是每场最大的耗时，原来每场都
                # 回读，节奏 30 秒上下；改成每 VERIFY_EVERY 场、卡上限场、或本地
                # 已到上限时才回读，其余场次本地推进 used，每场约 10 秒。
                # 点券防护轻量（getUserInfo），每场保留。
                hit_now = sum(picked.values())
                need_verify = (pickup_error or left > 0
                               or attempts % VERIFY_EVERY == 0
                               or used + hit_now >= daily_max)
                # 本地推进：本场夺回数直接累加，等下次回读再用服务器值校准
                now = used + hit_now
                after_points = _ticket(flow)
                if after_points != points:
                    print("[%s] 第%d场 点券变化 %s→%s，停止本轮（本活动不该花点券）"
                          % (label, attempts, points, after_points), flush=True)
                    return
                if need_verify:
                    try:
                        after = enter(flow, slot)
                    except Exception as exc:
                        print("[%s] 第%d场 回读存档失败：%s；停止本轮"
                              % (label, attempts, exc), flush=True)
                        return
                    info.clear()
                    info.update(after)
                    now = count(info)
            if pickup_error:
                print("[%s] 第%d场 领取失败（不重试）：%s；停止本轮"
                      % (label, attempts, pickup_error), flush=True)
                return
            hit = sum(picked.values())
            loot = "、".join("%s×%d" % pair for pair in sorted(picked.items())) or "活动产物"
            side = _side_text(other)
            for name, num in other.items():
                side_total[name] += num
            if hit:
                if now <= used:
                    print("[%s] 第%d场 拾到 %s，但服务器今日计数仍是 %d，停止本轮"
                          "（计数口径与预期不符，继续跑只是白耗时间）"
                          % (label, attempts, loot, now), flush=True)
                    return
                gained += hit
                if left:
                    print("[%s] 第%d场 %s：本场刷出 %d 个，卡上限只捡 %d 个 → 今日 %d/%d，"
                          "下一场冲 %d%s"
                          % (label, attempts, stage["name"], len(matched), hit,
                             now, daily_max, daily_max + 1, side), flush=True)
                    if now != daily_max - 1:
                        print("[%s] 卡上限没生效：只捡 %d 个后计数是 %d（预期 %d），按常规上限收尾"
                              % (label, hit, now, daily_max - 1), flush=True)
                else:
                    mark = "" if need_verify else "（本地计数，下场校验）"
                    print("[%s] 第%d场 %s：夺回 %s → 今日 %d/%d%s%s"
                          % (label, attempts, stage["name"], loot, now, daily_max, mark, side),
                          flush=True)
            else:
                print("[%s] 第%d场 %s：本场未刷出活动怪，今日仍 %d/%d%s"
                      % (label, attempts, stage["name"], now, daily_max, side), flush=True)
            used = now
            time.sleep(2)
        tail = _side_text(side_total)
        if used >= daily_max:
            extra = "（卡到上限+1）" if used > daily_max else ""
            print("[%s] 本轮结束：尝试 %d 场、夺回 %d %s，今日 %d/%d 已刷满%s%s"
                  % (label, attempts, gained, unit, used, daily_max, extra, tail), flush=True)
        else:
            print("[%s] 本轮结束：尝试 %d 场、夺回 %d %s，今日 %d/%d 未刷满"
                  "（已达本场尝试上限，可稍后再刷）%s"
                  % (label, attempts, gained, unit, used, daily_max, tail), flush=True)
