"""World Boss protocol run: join, paced attacks, and reward verification."""
import argparse
import json
import random
import sys
import threading
import time
from pathlib import Path
from main_farm import _connect, _entry
import daily_auto as da


from world_boss_damage import sample_hurt, sample_expected_hurt
from world_boss_model import ModelFailure, ModelUnavailable, WorldBossModel, build_panel, model_failure
import lanyue_boss_telemetry as telemetry
from lanyue_boss_live_control import LiveControl


def pick_boss(info, fallback=960101, ratio=1.2):
    """按合成面板战力选档：取门槛不超过战力 ratio 倍的最高 Boss。"""
    stages = json.loads((Path(__file__).with_name('world_boss_stages.json')
                         ).read_text(encoding='utf-8-sig'))
    try:
        panel = build_panel(info) or {}
    except ModelUnavailable:
        # Auto-selection can use its fallback boss; the actual model decision
        # is made separately and only known missing inputs may use random data.
        panel = {}
    except Exception as exc:
        raise model_failure(exc, '选档') from exc
    power = float(panel.get('_power') or 0)
    if power <= 0:
        return int(fallback), stages[0], 0.0
    fits = [row for row in stages
            if float(row.get('highPower') or 0) <= power * ratio]
    row = fits[-1] if fits else stages[0]
    return int(row['id']), row, power


def room_list(flow, boss_id):
    listed = flow.request('scene.worldBossHandler.getWorldBossRoomList',
                          {'bossId': boss_id, 'type': 0})
    if not isinstance(listed, dict) or listed.get('code') != 200 or listed.get('error'):
        raise RuntimeError('查询房间失败')
    return listed


def settlement_summary(result, before_count, after_count, reward_threshold=None):
    """Only describe confirmed server fields and the official eligibility rule."""
    hit = telemetry.finite(result.get("hit"))
    maximum = telemetry.finite(result.get("hpMax"))
    ratio = hit / maximum if hit is not None and maximum and hit <= maximum else None
    details = ["挑战已成功结算并退出"]
    if ratio is not None:
        details.append(f"贡献 {ratio * 100:.2f}%")
    rank = telemetry.rank_number(result.get("rank"))
    if rank is not None:
        details.append(f"排名第 {rank} 名")

    def reward_confirmed(value):
        if not isinstance(value, dict) or not all(k in value for k in ("type", "subType", "count")):
            return False
        if any(type(value[k]) not in (str, int) or not str(value[k]).strip() for k in ("type", "subType", "count")):
            return False
        counts = str(value["count"]).replace(";", ",").split(",")
        ids = str(value["subType"]).replace(";", ",").split(",")
        return bool(len(ids) == len(counts) and all(x.strip() for x in ids) and
                    all(telemetry.finite(n) is not None and telemetry.finite(n) > 0 and int(telemetry.finite(n)) == telemetry.finite(n) for n in counts))

    received = [name for key, name in (("joinReward", "参与奖励"), ("rankReward", "排行奖励"), ("defeatReward", "击败奖励"))
                if reward_confirmed(result.get(key))]
    if received:
        details.append("服务器下发" + "、".join(received) + "记录")
    threshold = telemetry.finite(reward_threshold, 1)
    if "排行奖励" not in received:
        if result.get("rankReward") is None and ratio is not None and threshold and ratio < threshold:
            details.append(f"未达 {threshold * 100:g}% 门槛，回包无排行奖励")
        else:
            details.append("排行奖励未确认")

    def count(value):
        value = telemetry.finite(value, 1000000)
        return int(value) if value is not None and int(value) == value else None
    old, new = count(before_count), count(after_count)
    if old is not None and new is not None:
        details.append(f"剩余奖励次数 {old}→{new}")
    else:
        details.append("奖励次数前后值未核实")
    return "；".join(details)


def run(boss_id=960101, hurt_min=100000, hurt_max=500000,
        target_percent=5.05, max_seconds=0,
        keepalive_min=0, keepalive_max=10000,
        room_override=None, expected_dps=None, idle_only=False,
        attack_to_target=True, idle_mode=False, real_damage=True,
        auto_boss=False, cap_wait=False, fixed_damage=None):
    if hurt_min < 0 or hurt_max < hurt_min:
        raise ValueError('伤害范围无效')
    if fixed_damage is not None and (type(fixed_damage) is not int or fixed_damage < 1):
        raise ValueError('固定伤害须为不小于 1 的整数')
    if keepalive_min < 0 or keepalive_max < keepalive_min:
        raise ValueError('达标后伤害范围无效')
    if expected_dps is not None and expected_dps <= 0:
        raise ValueError('每秒期望伤害须大于0')
    if not 0 < target_percent <= 100:
        raise ValueError('目标伤害占比须在0–100%之间')
    flow = _connect()
    state = {'hit': 0, 'finished': None, 'hp': None, 'exited': False, 'kicked': False, 'attack_failed': False}
    done = threading.Event()
    try:
        current_uid=None
        hp_push_seen=False
        roster=None
        def on_hit(data):
            telemetry.self_hit(data,"onWorldBossSelfHit")
            body = telemetry.push_body(data, "onWorldBossSelfHit")
            hit = telemetry.finite(body.get('hit')) if isinstance(body, dict) else None
            if hit is not None:
                state['hit'] = hit
                print('[世界Boss] 已计伤害 %.2f' % state['hit'], flush=True)

        def on_hp(data):
            nonlocal hp_push_seen
            body=telemetry.push_body(data,"onWorldBossHpChange")
            if isinstance(body,dict):
                source=body.get("Boss") or body.get("boss") or body
                hp = telemetry.finite(source.get("hp")) if isinstance(source, dict) else None
                if hp is not None:
                    hp_push_seen = True
                    state['hp'] = hp
            telemetry.health(data,"onWorldBossHpChange")

        def on_finish(data):
            body = telemetry.push_body(data, "onFinishWorldBossCopy")
            if not isinstance(body, dict):
                return
            state['finished'] = body
            print('[世界Boss] 结算推送：%s' % json.dumps(body, ensure_ascii=False, default=str)[:2200], flush=True)
            done.set()

        def on_exit(data):
            if isinstance(data, dict):
                print('[世界Boss] 离房推送：%s' % str(data)[:400], flush=True)
                state['exited'] = True

        def on_kick():
            state['kicked'] = True
            print('[世界Boss] 服务器踢出连接', flush=True)
            done.set()

        flow.on('onWorldBossSelfHit', on_hit)
        flow.on('onWorldBossHpChange', on_hp)
        flow.on('onWorldBossCopyKillRank',lambda data:telemetry.rankings('world',data,current_uid))
        flow.on('onFinishWorldBossCopy', on_finish)
        flow.on('onExitWorldBossCopy', on_exit)
        flow.on('onJoinWorldBossCopy',lambda data:roster.joined(data) if roster else None)
        flow.on('onExitWorldBossCopy',lambda data:roster.exited(data) if roster else None)
        flow.game.set_kicked_callback(on_kick)
        before = _entry(flow)
        current_uid=before.get("uid")
        roster=telemetry.Roster("world",current_uid)
        count_before = int((before.get('worldBoss') or {}).get('count') or 0)
        if count_before <= 0:
            raise RuntimeError('没有世界 Boss 挑战次数')
        if auto_boss:
            picked, stage, power = pick_boss(before, boss_id)
            if power > 0:
                print('[世界Boss] 面板战力 %.0f，自动选择 %s %s（门槛 %s）' % (
                    power, picked, stage.get('name'), stage.get('highPower')), flush=True)
            else:
                print('[世界Boss] 面板战力不可用，沿用 Boss %s' % boss_id, flush=True)
            boss_id = picked
        listed = room_list(flow, boss_id)
        candidates = [r for r in listed.get('rooms') or []
                      if float((r.get('boss') or {}).get('hp') or 0) > 0]
        if not candidates:
            raise RuntimeError('当前没有存活的 Boss 房间')
        if room_override:
            room = next((r for r in candidates if r.get('roomId') == room_override), None)
            if room is None:
                raise RuntimeError('指定房间已无存活 Boss: %s' % room_override)
        else:
            room = max(candidates, key=lambda r: float(r['boss'].get('hp') or 0))
        room_id = room['roomId']
        hp_max = float(room['boss']['hpMax'])
        goal = hp_max * target_percent / 100
        print('[世界Boss] 房间 %s，当前血量 %.0f/%.0f，参战 %s 人；目标伤害 %.0f' %
              (room_id, room['boss']['hp'], hp_max, room.get('userCnt'), goal), flush=True)
        joined = flow.request('scene.worldBossHandler.joinWorldBossCopy',
                              {'bossId': boss_id, 'roomId': room_id, 'type': 0})
        if joined.get('code') != 200 or joined.get('error') or joined.get('roomId') != room_id:
            raise RuntimeError('加入房间失败: %s' % joined)
        roster.confirm()
        telemetry.health({'hpMax':hp_max})
        if not hp_push_seen:telemetry.health(joined)
        print('[世界Boss] 已加入，挑战次数原为 %s' % count_before, flush=True)
        end_seconds = max(0, (float(joined.get('endTime') or 0) / 1000) - time.time())
        wait_seconds = max_seconds if max_seconds > 0 else end_seconds + 60
        if cap_wait and max_seconds > 0: wait_seconds = min(wait_seconds,end_seconds+60)
        deadline = time.monotonic() + wait_seconds
        sent = 0
        idle = idle_only or (idle_mode and not attack_to_target)
        target_reached = False
        model = None
        if real_damage and not idle and fixed_damage is None:
            try:
                model = WorldBossModel(before, boss_id)
            except ModelUnavailable as exc:
                print('[世界Boss] 面板估算模型缺少必要数据（%s）；本次使用随机期望兜底，其他模型异常会停止上报' % exc, flush=True)
            except Exception as exc:
                raise model_failure(exc, '初始化') from exc
            if model is not None:
                try:
                    print('[世界Boss] 面板估算伤害：%s' % model.summary(), flush=True)
                    for line in model.skill_lines():
                        print('[世界Boss]   %s' % line, flush=True)
                    print('[世界Boss] 预计存活 %.0f 秒；每 %.0f 秒累计上报' %
                          (model.alive_seconds(), model.REPORT_INTERVAL), flush=True)
                except Exception as exc:
                    raise model_failure(exc, '初始化检查') from exc
        real = model is not None
        live=LiveControl(expected_dps,target_percent,mode="fixed_range" if fixed_damage is not None else "idle" if idle else "model" if real else "expected" if expected_dps is not None else "fixed_range",target_enabled=attack_to_target and idle_mode and not idle and fixed_damage is None)
        pending = 0.0
        next_report = time.monotonic()
        revive_at = 0.0
        alive_until = time.monotonic() + model.alive_seconds() if model else 0.0

        def send(amount):
            nonlocal sent
            if state['attack_failed'] or done.is_set() or not flow.game._running:
                return False
            if amount <= 0:
                return True
            try:
                result = flow.request('scene.worldBossHandler.attack',
                                      {'roomId': room_id,
                                       'hurt': int(round(amount)),
                                       'bossId': boss_id})
            except Exception:
                state['attack_failed'] = True
                done.set()
                print('[世界Boss] 伤害回包未确认，停止上报且不重发', flush=True)
                return False
            if not isinstance(result, dict) or str(result.get('code')) != '200' or result.get('error'):
                state['attack_failed'] = True
                done.set()
                print('[世界Boss] 伤害回包未确认，停止上报且不重发', flush=True)
                return False
            sent += 1
            return True

        while time.monotonic() < deadline and not done.is_set():
            if not flow.game._running:
                print('[世界Boss] 连接已断开，停止上报', flush=True)
                break
            expected_dps,target_percent=live.update(expected_dps,target_percent)
            goal=hp_max*target_percent/100
            if attack_to_target and not target_reached and state['hit'] >= goal:
                target_reached = True
                if idle_mode and fixed_damage is None:
                    idle = True
                    real = False
                    live.lock_idle()
                    if pending > 0:
                        amount, pending = pending, 0.0
                        if not send(amount):
                            break
                    print('[世界Boss] 已达目标，进入挂机模式', flush=True)
                else:
                    print('[世界Boss] 已达目标，继续按面板估算伤害上报', flush=True)
            if state['hp'] is not None and state['hp'] <= 0:
                done.wait(min(1, max(0, deadline - time.monotonic())))
                continue
            if fixed_damage is not None:
                if not send(fixed_damage):
                    break
                done.wait(1)
                continue
            now = time.monotonic()
            if real:
                if now >= next_report:
                    if pending > 0 and not send(pending):
                        break
                    pending = 0.0
                    next_report = now + model.REPORT_INTERVAL
                if revive_at and now < revive_at:
                    done.wait(min(1.0, revive_at - now))
                    continue
                if revive_at:
                    revive_at = 0.0
                    try:
                        model.reset_after_revive()
                        alive_until = now + model.alive_seconds()
                    except Exception as exc:
                        raise model_failure(exc, '复活阶段') from exc
                    print('[世界Boss] 复活，满蓝继续输出', flush=True)
                if now >= alive_until:
                    if pending > 0 and not send(pending):
                        break
                    pending = 0.0
                    revive_at = now + random.uniform(30, 33)
                    print('[世界Boss] 模拟死亡，%.0f 秒后满蓝复活' %
                          (revive_at - now), flush=True)
                    continue
                try:
                    skill_id = model.choose(now)
                except Exception as exc:
                    raise model_failure(exc, '运行') from exc
                if skill_id is None:
                    done.wait(0.15)
                    continue
                try:
                    damage, gap = model.cast(skill_id, now)
                except Exception as exc:
                    raise model_failure(exc, '运行') from exc
                pending += damage
                wait = min(gap, 0.6)
                if next_report > now:
                    wait = min(wait, next_report - now)
                done.wait(max(0.05, wait))
                continue
            hurt = sample_hurt(keepalive_min, keepalive_max) if idle else (
                sample_expected_hurt(expected_dps) if expected_dps is not None
                else sample_hurt(hurt_min, hurt_max))
            if not send(hurt):
                break
            done.wait(1)
        if pending > 0 and not done.is_set() and not state['attack_failed'] and flow.game._running and (
                state['hp'] is None or state['hp'] > 0):
            amount, pending = pending, 0.0
            send(amount)
        print('[世界Boss] 共发送 %s 次，服务器计伤 %.2f；等待本场结算' %
              (sent, state['hit']), flush=True)
        if not done.is_set():
            done.wait(max(0, deadline - time.monotonic()))
        if not done.is_set():
            print('[世界Boss] 等待超时，本次未收到结算推送', flush=True)
        exit_confirmed = False
        if state['finished'] is not None:
            if flow.game._running:
                try:
                    exited = flow.request('scene.worldBossHandler.exitWorldBossCopy', {})
                    exit_confirmed = isinstance(exited, dict) and str(exited.get('code')) == '200' and not exited.get('error')
                except Exception:
                    pass
            if exit_confirmed:
                print('[世界Boss] 结算后退出：200', flush=True)
            else:
                print('[世界Boss] 退出回包未确认，不重发，请核对实际结算', flush=True)
        success = state['finished'].get('success') if isinstance(state['finished'], dict) else None
        if state['finished'] is not None and not (success is True or type(success) is int and success == 1):
            print('[世界Boss] 结算成功标志未确认，请核对实际奖励', flush=True)
        after = _entry(flow)
        after_count = (after.get('worldBoss') or {}).get('count')
        print('[世界Boss] 次数 %s→%s' % (count_before, after_count), flush=True)
        confirmed = bool(not state['attack_failed'] and exit_confirmed and (success is True or type(success) is int and success == 1))
        if confirmed:
            try:
                from world_boss_model import _table
                threshold = (_table("WorldBossHelper").get("1") or {}).get("damage")
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                threshold = None
            print("[世界Boss] 结算核对：" + settlement_summary(state["finished"], count_before, after_count, threshold), flush=True)
        return confirmed
    finally:
        flow.disconnect()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--slot', type=int, help='存档槽位；不指定则使用账号配置')
    parser.add_argument('--boss-id', type=int, default=960101)
    parser.add_argument('--hurt-min', type=float, default=100000)
    parser.add_argument('--hurt-max', type=float, default=500000)
    parser.add_argument('--target-percent', type=float, default=5.05)
    parser.add_argument('--max-seconds', type=int, default=0,
                        help='0=等待到服务器结束时间后60秒')
    parser.add_argument('--cap-wait', action='store_true', help='仅缩短服务器原等待上限')
    parser.add_argument('--keepalive-min', type=float, default=0)
    parser.add_argument('--keepalive-max', type=float, default=10000)
    parser.add_argument('--room-id')
    parser.add_argument('--expected-dps', type=float, default=None,
                        help='每秒期望伤害；每秒在1/4到7/4倍之间均匀取值')
    parser.add_argument('--idle-only', action='store_true',
                        help='进房后直接挂机，每秒上报0–10000伤害')
    parser.add_argument('--no-target', action='store_true',
                        help='不以目标占比作为切换点')
    parser.add_argument('--idle-mode', action='store_true',
                        help='开启挂机伤害；有目标时达标后切换，否则立即挂机')
    parser.add_argument('--mock-damage', action='store_true',
                        help='不启用面板/技能估算模型，沿用旧随机伤害')
    parser.add_argument('--fixed-damage', type=int, default=None,
                        help='固定模式：每个上报包发送同一正整数伤害，不用模型或随机倍率')
    parser.add_argument('--auto-boss', action='store_true',
                        help='按面板战力自动选择档位（1.2倍门槛内最高档）')
    args = parser.parse_args()
    if args.slot is not None:
        da.RECORD_INDEX = args.slot
    try:
        ok = run(args.boss_id, args.hurt_min, args.hurt_max,
                 args.target_percent, args.max_seconds,
                 args.keepalive_min, args.keepalive_max, args.room_id,
                 args.expected_dps, args.idle_only,
                 not args.no_target, args.idle_mode,
                 not args.mock_damage, args.auto_boss, cap_wait=args.cap_wait,
                 fixed_damage=args.fixed_damage)
    except ModelFailure as exc:
        print('[世界Boss] 已停止：%s' % exc, flush=True)
        sys.exit(1)
    sys.exit(0 if ok else 1)
