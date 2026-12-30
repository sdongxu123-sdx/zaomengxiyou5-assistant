"""World Boss protocol run: pick a killable room, paced attacks, settlement check.

与客户端 controllers/battle/union/WorldBossSendDamageCmd.as 对齐：
- 每 2 秒上报一次伤害；Boss 血量低于 1% 时立即追加一次；
- Boss 血量 <= 0 后不再上报；
- 挑战次数按账号共享（所有存档同一份），入口 info.worldBoss.count；
- 不填每秒伤害时按「5% 目标 ×1.2」与「战力 ×20%」取小自动估算，避免填出不可能的数值。
- 每笔伤害按窗口级 ±20% 随机、逐笔不同（单击 ±5% 浮动 BattleModelManager.as:814
  与暴击逐段掷点的折算）；发送时机按客户端命中触发模型：距上次上报 >2 秒后的
  下一次命中才发（[2.0, 2.35) 秒），Boss 血量 ≤1% 时每命中必发。
- --use-curve：按进档面板用 boss_dps 引擎生成 120 秒伤害时间轴（含无双与被动），
  每个上报窗口取落在该窗口里的时间轴行合计，无双爆发行落在它真实的窗口里，
  与客户端窗口累计口径一致；时间轴走完后按平均秒伤平摊。
- 半血秒杀：Boss 血量第一次跨过 50% 时按客户端复活倒计时休眠（默认 30 秒，可关），
  死亡期间客户端不产生命中、一次都不上报（WorldBossSendDamageCmd 只在命中时触发），
  倒计时到 0 客户端自动免费复活（ResurrectionUnionBossView.updatetime → toFreeRevive）；
  进场时 Boss 已低于半血则不触发（秒杀发生在进房之前）。
- 等待复活（--wait-rebirth）：房间列表行顶层带 rebirthTime（客户端 WBRoomView.as:91-99
  按 remainTime 分「复活中」页签，点击即 joinWorldBossCopy，不禁止进复活房），
  先选血量最多的存活房；最好的存活房低于 30% 或没有存活房时，改选复活中房间
  进房等待不打，收到 hp 转正的推送（onWorldBossHpChange）后再开始上报。
"""
import argparse
import json
import random
import re
import sys
import threading
import time
import os
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from main_farm import _connect, _entry
import daily_auto as da
import item_labels
import boss_dps
from runtime_paths import static_table

ATTACK_INTERVAL = 2.0
ATTACK_TIMEOUT = 8
LOW_HP_RATIO = 0.01
WAIT_REBIRTH_RATIO = 0.30  # 等待复活模式：存活房血量低于此比例时改进复活中房间
MISS_LIMIT = 2
HIT_GAP = 0.35  # 命中间隔，与秒伤引擎普攻间隔同口径（boss_dps.DEFAULT_NORMAL_SECONDS）

# 随机口径全部来自反编译客户端，不是拍脑袋：
# - 单击伤害本身有 ±5% 浮动：calPhysicalDamage 里 `0.95 + 0.1 * getRandom(...)`
#   （BattleModelManager.as:814，物理/魔法同走这一条公式，暴击分支也调它）
# - 一个 2 秒窗口是 6~10 段的累计，±5% 被平均掉大半；窗口之间的差主要来自
#   每段按暴击率翻倍/不翻倍的随机（calDamage 里 getRandom("baojiRatio") 掷点，
#   约 22% 概率翻倍），折算成窗口级 ±20% 均匀抖动
# - 客户端不是定时器到点就发，而是每次命中时看「距上次上报是否超过 2 秒」
#   （WorldBossSendDamageCmd.as:31-53）。命中按普攻间隔一跳一跳来，所以上报间隔
#   = 2 秒边界之后的下一次命中，即 [2.0, 2.35) 均匀；Boss 血量 ≤1% 时客户端
#   每命中必发，间隔就是命中间隔
WINDOW_JITTER = 0.20


def sample_hurt(lower=100000, upper=500000):
    if lower < 0 or upper < lower:
        raise ValueError('伤害范围无效')
    return random.uniform(lower, upper)


def sample_expected_hurt(expected_dps, seconds=1.0):
    """一段上报覆盖 seconds 秒：均值 dps×seconds，按窗口级 ±20% 抖动采样。"""
    if expected_dps <= 0:
        raise ValueError('每秒期望伤害须大于0')
    mean = expected_dps * seconds
    return mean * random.uniform(1 - WINDOW_JITTER, 1 + WINDOW_JITTER)


def sample_curve_hurt(rows, start, seconds, avg_dps, state):
    """start 起 seconds 秒窗口的伤害合计（boss_dps 时间轴行按 at 升序），再乘窗口级 ±20% 抖动。

    state['idx'] 是已消费行数；无双爆发行落进它真实所在的窗口，客户端本来就是
    窗口累计上报。行耗尽（时间轴走完）后按平均秒伤平摊。
    """
    end = start + seconds
    total = 0.0
    while state['idx'] < len(rows) and rows[state['idx']]['at'] < end:
        total += rows[state['idx']]['damage']
        state['idx'] += 1
    if total <= 0:
        total = avg_dps * seconds
    return total * random.uniform(1 - WINDOW_JITTER, 1 + WINDOW_JITTER)


def send_gap():
    """上报间隔：客户端在「距上次上报 >2 秒」后的下一次命中发送。

    命中按 HIT_GAP 一跳一跳来，2 秒边界到下一次命中之间均匀落在 [0, HIT_GAP)，
    所以间隔 = ATTACK_INTERVAL + uniform(0, HIT_GAP)，即 2.0~2.35 秒。
    """
    return ATTACK_INTERVAL + random.uniform(0, HIT_GAP)


def _inner(body):
    """世界 Boss 推送有两种形状：{type, message:{...}} 或字段直接平铺。"""
    if isinstance(body, dict):
        message = body.get('message')
        if isinstance(message, dict):
            return message
        return body
    return {}


def _fmt_num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number) >= 100000000:
        return '%.1f亿' % (number / 100000000)
    if abs(number) >= 10000:
        return '%.1f万' % (number / 10000)
    return '%.0f' % number


def _reward_text(reward):
    """joinReward/rankReward 的 subType 与 count 是逗号(排名奖是分号)并列的字符串。"""
    if not isinstance(reward, dict):
        return str(reward)
    subs = [x for x in re.split(r'[,;]', str(reward.get('subType') or '')) if x]
    counts = [x for x in re.split(r'[,;]', str(reward.get('count') or '')) if x]
    items = []
    for index, sub_type in enumerate(subs):
        if index < len(counts):
            count = counts[index]
        elif len(counts) == 1:
            count = counts[0]
        else:
            count = '?'
        items.append({'type': reward.get('type'), 'subType': sub_type, 'count': count})
    return item_labels.give_text(items)


def _count(info):
    world_boss = info.get('worldBoss') if isinstance(info, dict) else None
    if not isinstance(world_boss, dict) or world_boss.get('count') is None:
        return None
    return int(world_boss['count'])


def _boss_catalog(boss_id):
    try:
        with open(static_table('boss_catalog.json'), encoding='utf-8-sig') as stream:
            rows = (json.load(stream) or {}).get('world') or []
    except (OSError, ValueError):
        return None
    return next((row for row in rows if int(row.get('id') or 0) == int(boss_id)), None)


def _room_index(room_id):
    try:
        return int(str(room_id).split('_')[1]) + 1
    except (IndexError, TypeError, ValueError):
        return None


def _print_settlement(message, state):
    if not bool(message.get('success')):
        print('[世界Boss] 结算：未成功，本次没有奖励', flush=True)
        return
    hit = float(message.get('hit') or state.get('hit') or 0)
    hp_max = float(message.get('hpMax') or state.get('hp_max') or 0)
    percent = (hit / hp_max * 100) if hp_max else 0
    rank = message.get('rank')
    rank_text = '，排名第 %s' % rank if rank else ''
    print('[世界Boss] 结算成功：伤害 %s（%.2f%%）%s' %
          (_fmt_num(hit), percent, rank_text), flush=True)
    got = False
    for key, label in (('joinReward', '参与奖'), ('rankReward', '排名奖'),
                       ('defeatReward', '击杀奖')):
        reward = message.get(key)
        if reward:
            got = True
            print('[世界Boss] %s：%s' % (label, _reward_text(reward)), flush=True)
    if not got:
        print('[世界Boss] 结算成功，但回包里没有奖励字段', flush=True)


def run(boss_id=960101, hurt_min=None, hurt_max=None,
        target_percent=5.05, max_seconds=0,
        keepalive_min=0, keepalive_max=10000,
        room_override=None, expected_dps=None, idle_only=False,
        attack_to_target=True, idle_mode=False, curve=None,
        half_hp_pause=30.0, wait_rebirth=False):
    if (hurt_min is None) != (hurt_max is None):
        raise ValueError('伤害范围须同时提供下限和上限')
    if hurt_min is not None and (hurt_min < 0 or hurt_max < hurt_min):
        raise ValueError('伤害范围无效')
    if keepalive_min < 0 or keepalive_max < keepalive_min:
        raise ValueError('达标后伤害范围无效')
    if expected_dps is not None and expected_dps <= 0:
        raise ValueError('每秒期望伤害须大于0')
    if half_hp_pause < 0:
        raise ValueError('半血秒杀休眠秒数不能为负')
    if not 0 < target_percent <= 100:
        raise ValueError('目标伤害占比须在0–100%之间')
    flow = _connect()
    state = {'hit': 0.0, 'finished': None, 'hp': None, 'hp_max': None,
             'room_id': None, 'closed': False}
    done = threading.Event()

    def same_room(message):
        room_id = message.get('roomId')
        return (room_id is None or state['room_id'] is None
                or str(room_id) == str(state['room_id']))

    def on_hit(data):
        message = _inner(data)
        if not same_room(message) or message.get('hit') is None:
            return
        hit = float(message['hit'])
        if hit == state['hit']:
            return
        state['hit'] = hit
        percent = hit / state['hp_max'] * 100 if state['hp_max'] else 0
        print('[世界Boss] 服务器计伤 %s（%.2f%%）' % (_fmt_num(hit), percent), flush=True)

    def on_hp(data):
        message = _inner(data)
        if not same_room(message):
            return
        if message.get('hpMax') is not None:
            state['hp_max'] = float(message['hpMax'])
        if message.get('hp') is not None:
            state['hp'] = float(message['hp'])
        if message.get('rebirthTime'):
            # 客户端 ServerBossVo.remainTime = rebirthTime - serverTime，非 0 即已倒下等待重生
            state['hp'] = 0.0

    def on_finish(data):
        state['finished'] = _inner(data)
        _print_settlement(state['finished'], state)
        done.set()

    def on_exit(data):
        message = _inner(data)
        if same_room(message):
            print('[世界Boss] 服务器结束本场（离房推送）', flush=True)

    def on_kick():
        print('[世界Boss] 服务器踢出连接', flush=True)
        done.set()

    def on_close():
        state['closed'] = True
        done.set()

    try:
        flow.on('onWorldBossSelfHit', on_hit)
        flow.on('onWorldBossHpChange', on_hp)
        flow.on('onFinishWorldBossCopy', on_finish)
        flow.on('onExitWorldBossCopy', on_exit)
        flow.game.set_kicked_callback(on_kick)
        flow.game.set_close_callback(on_close)

        before = _entry(flow)
        count_before = _count(before)
        if count_before is None:
            print('[世界Boss] 账号剩余挑战次数：未知（入口回包未带 worldBoss.count）', flush=True)
        else:
            print('[世界Boss] 账号剩余挑战次数 %d（所有存档共享）' % count_before, flush=True)
            if count_before <= 0:
                raise RuntimeError('今日挑战次数已用完（所有存档共享）')

        curve_rows = None
        curve_dps = None
        if curve:
            params = dict(curve)
            params.setdefault('seconds', boss_dps.WORLD_BOSS_SECONDS)
            try:
                curve_result = boss_dps.simulate(before, params.pop('role', 'p1'), boss_id, **params)
                curve_rows = curve_result['timeline']
                curve_dps = curve_result['dps']
                wush = curve_result.get('wushuang')
                wush_text = ('无双 %s Lv%s ×%d 次' % (wush['name'], wush['level'], wush['casts'])
                             if wush else '无无双')
                print('[世界Boss] 已按进档面板生成伤害曲线：预计 %s/秒（%s）' %
                      (_fmt_num(curve_dps), wush_text), flush=True)
            except Exception as exc:
                print('[世界Boss] 生成伤害曲线失败（%s），退回按每秒伤害平摊上报' % exc, flush=True)
                curve_rows = None
                curve_dps = None

        meta = _boss_catalog(boss_id)
        player = before.get('p1') or {}
        power = float(player.get('fightPower') or 0)
        if meta:
            need = float(meta.get('highPower') or 0)
            print('[世界Boss] 目标 %s Lv%s（高战门槛 %s）；角色 Lv%s 战力 %s' %
                  (meta.get('name') or boss_id, meta.get('level') or '?',
                   _fmt_num(need) if need else '?', player.get('level') or '?',
                   _fmt_num(power) if power else '?'), flush=True)
            if power and need and power < need:
                print('[世界Boss] 提示：战力低于该 Boss 高战门槛；进场被秒或打不满 5% 时可换更低等级',
                      flush=True)

        listed = flow.request('scene.worldBossHandler.getWorldBossRoomList',
                              {'bossId': boss_id, 'type': 0})
        if listed.get('code') != 200 or listed.get('error'):
            raise RuntimeError('查询房间失败: %s' % listed)
        rooms = [row for row in listed.get('rooms') or [] if isinstance(row, dict)]

        def room_hp(row):
            return float((row.get('boss') or {}).get('hp') or 0)

        def room_hp_max(row):
            boss = row.get('boss') or {}
            return float(boss.get('hpMax') or 0) or room_hp(row)

        def room_rebirth(row):
            return float(row.get('rebirthTime') or 0)

        alive = [row for row in rooms if room_hp(row) > 0 and room_hp_max(row) > 0]
        rebirthing = [row for row in rooms
                      if room_hp(row) <= 0 and room_rebirth(row) > 0
                      and room_hp_max(row) > 0]
        if room_override:
            room = next((row for row in rooms
                         if str(row.get('roomId')) == str(room_override)), None)
            if room is None:
                raise RuntimeError('指定房间不存在: %s' % room_override)
            if room_hp(room) <= 0 and not wait_rebirth:
                raise RuntimeError('指定房间已无存活 Boss: %s' % room_override)
        elif wait_rebirth:
            room = max(alive, key=room_hp) if alive else None
            if room is None or room_hp(room) / room_hp_max(room) < WAIT_REBIRTH_RATIO:
                spawn = min(rebirthing, key=room_rebirth) if rebirthing else None
                room = spawn or room
        else:
            if not alive:
                raise RuntimeError('当前没有存活的 Boss 房间')
            reference_goal = room_hp_max(alive[0]) * target_percent / 100
            # 剩余血量最少 = 最快结算；已低于目标伤害的房间打不满 5%，只在别无选择时用
            reachable = [row for row in alive if room_hp(row) >= reference_goal]
            room = min(reachable or alive, key=room_hp)
        if room is None:
            raise RuntimeError('当前没有可加入的 Boss 房间')

        room_id = room['roomId']
        hp_max = room_hp_max(room)
        goal = hp_max * target_percent / 100
        state['room_id'] = room_id
        state['hp'] = room_hp(room)
        state['hp_max'] = hp_max
        join_hp_ratio = state['hp'] / hp_max if hp_max > 0 else None
        index = _room_index(room_id)
        room_label = '第%d房' % index if index else room_id
        if room_hp(room) <= 0:
            print('[世界Boss] 选择%s：Boss 复活中，先进房等待不打；目标伤害 %s（%.2f%%）' %
                  (room_label, _fmt_num(goal), target_percent), flush=True)
        else:
            print('[世界Boss] 选择%s：剩余 %s/%s（%.1f%%），参战 %s 人；目标伤害 %s（%.2f%%）' %
                  (room_label, _fmt_num(room_hp(room)), _fmt_num(hp_max),
                   room_hp(room) / hp_max * 100, room.get('userCnt', '?'),
                   _fmt_num(goal), target_percent), flush=True)
            if wait_rebirth:
                print('[世界Boss] 等待复活模式：优先血量最多的房；最好的一间低于 %.0f%% 时改进复活中房间'
                      % (WAIT_REBIRTH_RATIO * 100), flush=True)

        joined = flow.request('scene.worldBossHandler.joinWorldBossCopy',
                              {'bossId': boss_id, 'roomId': room_id, 'type': 0})
        if joined.get('code') != 200 or joined.get('error'):
            raise RuntimeError('加入房间失败: %s' % joined)
        joined_room = joined.get('roomId') or room_id
        if str(joined_room) != str(room_id):
            raise RuntimeError('加入房间回包不一致: %s' % joined)
        try:
            remaining = (float(joined.get('endTime')) - float(joined.get('serverTime'))) / 1000
        except (TypeError, ValueError):
            remaining = 120.0
        remaining = max(1.0, remaining)
        print('[世界Boss] 已加入，本场剩余 %.0f 秒' % remaining, flush=True)

        if expected_dps is None and hurt_min is None and curve_dps is None:
            need_dps = goal / remaining
            cap = power * 0.2 if power else 1000.0
            expected_dps = max(1000.0, min(need_dps * 1.2, cap))
            print('[世界Boss] 未填每秒伤害：5%% 目标约需 %s/秒，按角色战力 %s 估算为 %s/秒' %
                  (_fmt_num(need_dps), _fmt_num(power) if power else '?',
                   _fmt_num(expected_dps)), flush=True)
        elif expected_dps is not None and curve_dps is not None:
            print('[世界Boss] 已按伤害曲线逐窗口上报，填写的每秒伤害 %s 不再使用' %
                  _fmt_num(expected_dps), flush=True)
        dps_check = curve_dps if curve_dps is not None else expected_dps
        if dps_check is not None and power and dps_check > power:
            print('[世界Boss] 警告：推算每秒伤害 %s 高于角色战力 %s，明显不合理，容易触发封号' %
                  (_fmt_num(dps_check), _fmt_num(power)), flush=True)

        start = time.monotonic()
        attack_deadline = start + (max_seconds if max_seconds > 0 else remaining)
        settle_deadline = attack_deadline + (60 if max_seconds > 0 else 30)

        if wait_rebirth and state['hp'] is not None and state['hp'] <= 0:
            estimate = ''
            try:
                rebirth_at = (room_rebirth(room) - float(joined.get('serverTime'))) / 1000
                if rebirth_at > 0:
                    estimate = '，预计 %.0f 秒后复活' % rebirth_at
            except (TypeError, ValueError):
                pass
            print('[世界Boss] 已进复活中房间，先不打%s' % estimate, flush=True)
            while time.monotonic() < attack_deadline and not done.is_set():
                if state['closed'] or not flow.game._running:
                    print('[世界Boss] 连接已断开，停止等待', flush=True)
                    break
                if state['hp'] is not None and state['hp'] > 0:
                    join_hp_ratio = (state['hp'] / state['hp_max']
                                     if state['hp_max'] else None)
                    print('[世界Boss] Boss 已复活，开始上报', flush=True)
                    break
                done.wait(1.0)

        ready = not wait_rebirth or (state['hp'] is not None and state['hp'] > 0)
        if not ready:
            print('[世界Boss] Boss 直到本场结束都没复活，本次没有上报伤害', flush=True)

        idle = idle_only or (idle_mode and not attack_to_target)
        if not idle_only:
            dps_est = curve_dps if curve_dps is not None \
                else (expected_dps if expected_dps is not None else (hurt_min + hurt_max) / 2)
            if dps_est * remaining < goal:
                print('[世界Boss] 提示：按每秒 %s、最多 %.0f 秒，约能造成 %s，低于目标 %s；'
                      '可能拿不到排名奖励，建议换更低等级 Boss（仍会照常上报）' %
                      (_fmt_num(dps_est), remaining, _fmt_num(dps_est * remaining),
                       _fmt_num(goal)), flush=True)

        sent = 0
        misses = 0
        target_reached = False
        half_pause_done = False
        curve_state = {'clock': 0.0, 'idx': 0}
        while ready and time.monotonic() < attack_deadline and not done.is_set():
            if state['closed'] or not flow.game._running:
                print('[世界Boss] 连接已断开，停止上报', flush=True)
                break
            if state['hp'] is not None and state['hp'] <= 0:
                print('[世界Boss] Boss 已倒下，停止上报，等待结算', flush=True)
                break
            if attack_to_target and not target_reached and state['hit'] >= goal:
                target_reached = True
                if idle_mode:
                    idle = True
                    print('[世界Boss] 已达目标，进入挂机上报', flush=True)
                else:
                    print('[世界Boss] 已达目标，继续按期望伤害上报', flush=True)
            if (half_hp_pause > 0 and not half_pause_done and join_hp_ratio is not None
                    and join_hp_ratio > 0.5 and state['hp'] is not None
                    and state['hp_max'] and state['hp'] / state['hp_max'] <= 0.5):
                half_pause_done = True
                print('[世界Boss] Boss 血量过半被秒杀，按客户端复活倒计时休眠 %.0f 秒（死亡期间客户端不上报）'
                      % half_hp_pause, flush=True)
                deadline = time.monotonic() + half_hp_pause
                while time.monotonic() < deadline and not done.is_set():
                    if state['closed'] or not flow.game._running:
                        break
                    done.wait(min(1.0, max(0.0, deadline - time.monotonic())))
                continue
            low_hp = (state['hp_max'] and state['hp'] is not None
                      and state['hp'] / state['hp_max'] <= LOW_HP_RATIO)
            gap = HIT_GAP if low_hp else send_gap()
            if idle:
                hurt = sample_hurt(keepalive_min, keepalive_max)
            elif curve_rows is not None:
                hurt = sample_curve_hurt(curve_rows, curve_state['clock'], gap,
                                         curve_dps or 1.0, curve_state)
                curve_state['clock'] += gap
            elif expected_dps is not None:
                hurt = sample_expected_hurt(expected_dps, gap)
            else:
                hurt = sample_hurt(hurt_min, hurt_max)
            try:
                result = flow.request('scene.worldBossHandler.attack',
                                      {'roomId': room_id, 'hurt': hurt, 'bossId': boss_id},
                                      timeout=ATTACK_TIMEOUT)
            except (TimeoutError, OSError) as exc:
                misses += 1
                print('[世界Boss] 伤害上报无回包（第 %d 次）：%s' % (misses, exc), flush=True)
                if misses >= MISS_LIMIT:
                    print('[世界Boss] 连续 %d 次无回包，停止上报，继续等待结算' % misses,
                          flush=True)
                    break
                done.wait(gap)
                continue
            misses = 0
            if result.get('code') != 200 or result.get('error'):
                print('[世界Boss] 伤害上报被拒绝：%s' % result, flush=True)
                break
            sent += 1
            print('[世界Boss] 第 %d 次上报 %s' % (sent, _fmt_num(hurt)), flush=True)
            done.wait(min(gap, max(0.0, attack_deadline - time.monotonic())))

        print('[世界Boss] 本场共上报 %d 次，服务器计伤 %s；等待本场结算' %
              (sent, _fmt_num(state['hit'])), flush=True)
        if not done.is_set():
            done.wait(max(0.0, settle_deadline - time.monotonic()))
        if not done.is_set():
            print('[世界Boss] 等待超时，本次未收到结算推送', flush=True)

        finished = state['finished']
        success = bool(isinstance(finished, dict) and finished.get('success'))
        if isinstance(finished, dict) and flow.game._running:
            try:
                exited = flow.request('scene.worldBossHandler.exitWorldBossCopy', {},
                                      timeout=ATTACK_TIMEOUT)
                print('[世界Boss] 结算后退出：%s' % exited.get('code'), flush=True)
            except (TimeoutError, OSError) as exc:
                print('[世界Boss] 退出请求无回包：%s' % exc, flush=True)

        count_after = _count(finished) if isinstance(finished, dict) else None
        if count_before is not None:
            if count_after is None:
                print('[世界Boss] 账号剩余挑战次数 %d→未知（未收到结算，以游戏内面板为准）' %
                      count_before, flush=True)
            else:
                print('[世界Boss] 账号剩余挑战次数 %d→%d（所有存档共享）' %
                      (count_before, count_after), flush=True)
        return success
    finally:
        flow.disconnect()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--slot', type=int, help='存档槽位；不指定则使用账号配置')
    parser.add_argument('--boss-id', type=int, default=960101)
    parser.add_argument('--hurt-min', type=float, default=None,
                        help='固定伤害范围下限；不填则按战力和5%目标自动估算')
    parser.add_argument('--hurt-max', type=float, default=None,
                        help='固定伤害范围上限；要和 --hurt-min 一起填')
    parser.add_argument('--target-percent', type=float, default=5.05)
    parser.add_argument('--max-seconds', type=int, default=0,
                        help='0=按服务器下发的本场剩余时间')
    parser.add_argument('--keepalive-min', type=float, default=0)
    parser.add_argument('--keepalive-max', type=float, default=10000)
    parser.add_argument('--room-id')
    parser.add_argument('--expected-dps', type=float, default=None,
                        help='每秒期望伤害；不填则按5%%目标和角色战力自动估算')
    parser.add_argument('--use-curve', action='store_true',
                        help='按进档面板生成伤害时间轴（含无双/被动），逐窗口按曲线积分上报')
    parser.add_argument('--role', default='p1', choices=('p1', 'p2'),
                        help='伤害曲线用哪个存档的面板（配合 --use-curve）')
    parser.add_argument('--cast', type=float, default=boss_dps.DEFAULT_CAST_SECONDS,
                        help='技能施放占用秒数（配合 --use-curve）')
    parser.add_argument('--normal', type=float, default=boss_dps.DEFAULT_NORMAL_SECONDS,
                        help='普攻每段间隔秒数（配合 --use-curve）')
    parser.add_argument('--cd-ratio', type=float, default=boss_dps.DEFAULT_CD_RATIO,
                        help='世界 Boss 的 CD 倍率（配合 --use-curve）')
    parser.add_argument('--resist', type=float, default=0.0,
                        help='Boss 对技能元素的抗性值（配合 --use-curve）')
    parser.add_argument('--charge', type=float, default=boss_dps.DEFAULT_CHARGE_SECONDS,
                        help='无双攒满 10000 点所需的连续攻击秒数，估算参数（配合 --use-curve）')
    parser.add_argument('--lost-hp', type=float, default=boss_dps.DEFAULT_LOST_HP_PCT,
                        help='狂血/怒血/泰山压顶按的累计损血百分比（配合 --use-curve）')
    parser.add_argument('--wushuang-slot', default=None,
                        help='指定无双槽技能 id，留空自动选伤害槽（配合 --use-curve）')
    parser.add_argument('--passive-slot', default=None,
                        help='指定被动技能 id，留空按职业系默认（配合 --use-curve）')
    parser.add_argument('--no-wushuang', action='store_true',
                        help='伤害曲线里不放无双（配合 --use-curve）')
    parser.add_argument('--half-hp-pause', type=float, default=30.0,
                        help='Boss 血量过半被秒杀后按复活倒计时休眠的秒数，0 表示不休眠')
    parser.add_argument('--wait-rebirth', action='store_true',
                        help='优先血量最多的存活房；低于30%%或无存活房时进复活中房间等待不打')
    parser.add_argument('--idle-only', action='store_true',
                        help='进房后直接挂机，每次上报0–10000伤害')
    parser.add_argument('--no-target', action='store_true',
                        help='不以目标占比作为切换点')
    parser.add_argument('--idle-mode', action='store_true',
                        help='开启挂机伤害；有目标时达标后切换，否则立即挂机')
    args = parser.parse_args()
    if args.slot is not None:
        da.RECORD_INDEX = args.slot
    curve = None
    if args.use_curve:
        curve = {'role': args.role, 'cast_seconds': args.cast,
                 'normal_seconds': args.normal, 'cd_ratio': args.cd_ratio,
                 'resist': args.resist, 'charge_seconds': args.charge,
                 'lost_hp_pct': args.lost_hp, 'wushuang': not args.no_wushuang,
                 'wushuang_skid': args.wushuang_slot,
                 'passive_skid': args.passive_slot}
    try:
        ok = run(args.boss_id, args.hurt_min, args.hurt_max,
                 args.target_percent, args.max_seconds,
                 args.keepalive_min, args.keepalive_max, args.room_id,
                 args.expected_dps, args.idle_only,
                 not args.no_target, args.idle_mode, curve,
                 args.half_hp_pause, args.wait_rebirth)
    except (RuntimeError, TimeoutError, OSError) as exc:
        print('[世界Boss] 未完成：%s' % exc, flush=True)
        sys.exit(1)
    sys.exit(0 if ok else 1)
