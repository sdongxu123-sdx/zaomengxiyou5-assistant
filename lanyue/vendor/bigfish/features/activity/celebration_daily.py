"""庆典每日任务与档位奖励：复用已验证的战斗、用药、炼丹与在线领奖流程。"""
import time

import celebration_data
from item_labels import give_text, name_of
from new_player_rewards import config

IDS = tuple(str(9553000 + i) for i in range(1, 7))
DAILY_TYPES = dict(zip((27, 32, 33, 40, 34, 28), IDS))
STATUS = {1: '未完成', 2: '可领取', 3: '已领取'}
TIER_GAP = 2.0
# 连续被拒说明档位口径不对，不能照着一张表连打上百个请求。
TIER_REJECT_STOP = 5
# 嗜血藻(101002001) 与 二品回元露 配方(composeId 2)：2 个嗜血藻炼 1 次。
ALGAE = 101002001
# 材料兑换(472)只收同部位且系列不低于目标的材料，1:1 兑换。这里的「木类材料」
# 就是配置里的 nameType=木类材料（type 5 / propType 1002）整条 101002 系列，
# 取嗜血藻(301)之后的全部 26 个，按系列从低到高排，先用便宜的。
WOOD_MATERIALS = (
    101002002, 101002003, 101002004, 101002005, 101002006, 101002007,
    101002008, 101002009, 101002010, 101002011, 101002012, 101002013,
    101002014, 101002015, 101002016, 101002017, 101002018, 101002019,
    101002020, 101002021, 101002022, 101002023, 101002024, 101002025,
    101002026, 101002027,
)


def _progress_text(row, quest):
    targets = [int(x) for x in str(row.get('targetNum') or '1').split(';') if str(x).strip().isdigit()] or [1]
    progress = quest.get('progress') or {}
    values = [int(progress.get(str(index)) or 0) for index in range(len(targets))]
    return '、'.join('%d/%d' % (value, target) for value, target in zip(values, targets))


def run(flow, info, slot):
    from teacher_trial import enter
    from main_farm import _create, _finish
    from union_warehouse import quantity
    from daily_auto import combat_stats
    configured = config('HolidayWelfareTask')
    rows = {}
    # 「使用法宝」进度靠结算申报，报数不得低于任务门槛，否则当天差 1 个做不完
    magic_target = max([int(str(r.get('targetNum') or 0).split(';')[0] or 0)
                        for r in configured.values() if isinstance(r, dict)
                        and int(r.get('taskType') or 0) == 34] or [0])
    wallet = {'start': None, 'end': None}
    wallet['start'] = wallet['end'] = flow.request('connector.roleHandler.getUserInfo', {}).get('user', {}).get('ticket')
    if wallet['start'] is None: raise RuntimeError('庆典任务无法核对点券')

    def checked(r):
        if r.get('code') != 200 or r.get('error'):
            raise RuntimeError(str(r.get('error') or r.get('code')))
        if any(x.get('subType') == 'ticket' for x in r.get('consume') or []):
            raise RuntimeError('庆典任务出现点券消耗，停止')
        return r

    def refresh():
        fresh = enter(flow, slot); info.clear(); info.update(fresh)
        wallet['end'] = flow.request('connector.roleHandler.getUserInfo', {}).get('user', {}).get('ticket')
        if wallet['end'] != wallet['start']:
            raise RuntimeError('庆典点券%s→%s，停止' % (wallet['start'], wallet['end']))

    def tasks():
        result = {}
        seen = []
        for q in checked(flow.request('scene.questHandler.getQuestList', {})).get('quest') or []:
            row = configured.get(str(q['id']), {})
            if str(q['id']).startswith('95'):
                seen.append(q['id'])
            alias = DAILY_TYPES.get(int(row.get('taskType', -1)))
            if alias and row.get('resetType') == 1 and q.get('taskClass') == 95:
                if alias in result:
                    raise RuntimeError('发现多期同类庆典任务，停止以免领错')
                result[alias] = q
                rows[alias] = row
        if not result and seen:
            print('[庆典任务] 存档里有%d个95系列任务，但本地庆典任务表对不上，跳过领奖' % len(seen))
        return result

    def claim_ready(qs):
        for key, q in qs.items():
            if q.get('status') != 2:
                continue
            r = flow.request('scene.questHandler.commitQuest', {'qId': q['id']})
            if not isinstance(r, dict) or r.get('code') != 200 or r.get('error'):
                reason = (r.get('error') or r.get('code')) if isinstance(r, dict) else r
                # 任务状态可能比服务器慢一拍，已领过属于业务拒绝，不该中断整轮庆典。
                print('[庆典任务] %s WARN 未领到：%s' % (rows[key]['name'], reason))
                continue
            checked(r)
            print('[庆典任务] %s 领取：%s' % (rows[key]['name'], give_text(r.get('give'))))

    def claim_tiers():
        current = celebration_data.state(info)
        if not current:
            print('[庆典档位] %s' % celebration_data.summary(info)); return
        ready = current['ready']
        if not ready:
            print('[庆典档位] %s；已达档位没有可领的' % celebration_data.summary(info)); return
        print('[庆典档位] %s；本次尝试领取%d档' % (celebration_data.summary(info), len(ready)))
        got = rejected = streak = 0
        for row in ready:
            label = '第%d档%s(需%d分)' % (row['tier'],
                celebration_data.TRACK_NAMES[row['track']], row['need'])
            r = flow.request('scene.activityHandler.getHolidayWelfare', {'id': row['id']})
            if not isinstance(r, dict) or r.get('code') != 200 or r.get('error'):
                rejected += 1; streak += 1
                print('[庆典档位] %s WARN 未领到：%s'
                      % (label, (r.get('error') or r.get('code')) if isinstance(r, dict) else r))
                if streak >= TIER_REJECT_STOP:
                    print('[庆典档位] 连续%d次被拒，停止本次档位领取' % streak); break
            else:
                checked(r)
                streak = 0; got += 1
                welfare = r.get('holidayWelfare')
                if isinstance(welfare, dict):
                    info['holidayWelfare'] = welfare
                else:
                    (info.get('holidayWelfare') or {}).setdefault('rewardHistory', {})[str(row['id'])] = 1
                text = give_text(r.get('give')) if r.get('give') else row['text']
                print('[庆典档位] %s 领取：%s' % (label, text))
            time.sleep(TIER_GAP)
        after = celebration_data.state(info) or current
        print('[庆典档位] 本次领取%d档、被拒%d档；当前积分%s，已领%s/%s档'
              % (got, rejected, after['money'], after['claimed_count'], len(after['rows'])))

    try:
        qs = tasks()
        if not qs:
            print('[庆典任务] 当前未开放，跳过每日任务')
        claim_ready(qs); qs = tasks()
        active = None
        try:
            pending = {k for k, q in qs.items() if q.get('status') == 1}
            compose = '9553006' in pending
            needs_battle = bool(pending & set(IDS[1:5]))
            if needs_battle:
                use = 0
                if '9553002' in pending:
                    progress = qs['9553002'].get('progress') or {}
                    use = max(0, 2 - max([int(x) for x in progress.values()] or [0]))
                    missing = max(0, use - quantity(info, 101009001))
                    if missing:
                        if int(info.get('spirit') or 0) < missing * 800:
                            print('[庆典任务] 灵魂不足，跳过用药，继续其它战斗任务'); use = 0
                        else:
                            print('[庆典任务] 补购一品回元露%s瓶，消耗%s灵魂' % (missing, missing * 800))
                            checked(flow.request('scene.shopHandler.buy', {'shopId': 2, 'count': missing}))
                rnd, created = _create(flow, 1); active = created, rnd
                for _ in range(use):
                    checked(flow.request('scene.itemHandler.useItem', {'index': 0, 'count': 1, 'id': '101009001'}))
                    time.sleep(1)
                time.sleep(25)
                finish_args = {'win': 1, 'rnd': int(created['rnd']) ^ rnd, 'star': 3}
                finish_args.update(combat_stats(1, magic_min=magic_target))
                print('[庆典任务] 结算申报：连击%d、击败%d、法宝%d(任务门槛%d)'
                      % (finish_args['maxCombo'], finish_args['killMonsterCnt'],
                         finish_args['useMagicWeaponCnt'], magic_target))
                checked(flow.request('scene.copyHandler.finishSingleCopy', finish_args))
                active = None
                refresh(); claim_ready(tasks()); time.sleep(5)
            if compose:
                need = max(0, 2 - quantity(info, ALGAE))
                wood = next((wid for wid in WOOD_MATERIALS
                             if quantity(info, wid) >= need), None) if need else None
                if need and not wood:
                    print('[庆典任务] 背包没有%d个高级木类材料，炼丹任务留待下次' % need)
                else:
                    if need:
                        # 材料兑换(472)：tId 目标材料、sId 被兑换的高系列同部位材料、1:1
                        r = checked(flow.request('scene.itemHandler.propExchange',
                                                 {'tId': ALGAE, 'sId': wood, 'num': need}))
                        print('[庆典任务] 用%s×%d兑换嗜血藻×%d：%s'
                              % (name_of(wood), need, need, give_text(r.get('give'))))
                    checked(flow.request('scene.itemHandler.compose', {'composeId': 2}))
                    print('[庆典任务] 已炼制二品回元露一次'); claim_ready(tasks())

            # 服务器下发的进度只含往日已结算的在线时长，本局时长要到领奖时才计入；
            # 官方面板画的是「已存 + 本局在线」，这里按同一口径扣掉已经在线的时间。
            qs = tasks(); online = qs.get('9553001') or {}
            if online.get('status') == 1:
                target = int(rows['9553001']['targetNum'])
                stored = int((online.get('progress') or {}).get('0', 0))
                spent = getattr(flow, 'session_start', None)
                elapsed = int(time.monotonic() - spent) if spent else 0
                wait = max(0, target - stored - elapsed)
                print('[庆典任务] 在线15分钟：已存%s秒，本局已在线%s秒，需再等%s秒；窗口停止按钮可中止'
                      % (stored, elapsed, wait))
                begin = time.monotonic()

                def poll_online(deadline):
                    nonlocal online
                    while time.monotonic() < deadline:
                        time.sleep(max(0, min(30, deadline - time.monotonic())))
                        online = tasks().get('9553001') or {}
                        if online.get('status') in (2, 3):
                            return

                def claim_online():
                    r = flow.request('scene.questHandler.commitQuest',
                                     {'qId': online.get('id', 9553001)})
                    if r.get('code') == 200 and not r.get('error'):
                        checked(r); print('[庆典任务] 在线任务领奖：%s' % give_text(r.get('give')))
                        return True
                    print('[庆典任务] 在线任务暂不可领奖：%s' % (r.get('error') or r.get('code')))
                    return False

                poll_online(begin + wait)
                if online.get('status') != 3 and not claim_online():
                    # 领奖口径若不含本局在线，退回原保守等待（与旧版一致）再领一次
                    rest = max(0, target - stored - (time.monotonic() - begin))
                    print('[庆典任务] 改按保守口径再等%s秒' % rest)
                    poll_online(time.monotonic() + rest)
                    if online.get('status') != 3:
                        claim_online()
            claim_ready(tasks())
            for key, q in tasks().items():
                print('[庆典任务] %s：%s，进度%s' % (rows[key]['name'],
                    STATUS.get(q.get('status'), '未知'), _progress_text(rows[key], q)))
        finally:
            if active:
                try: _finish(flow, *active, False)
                except Exception: pass
        claim_tiers()
    finally:
        refresh()
        print('[庆典任务] 点券%s→%s（应不变）' % (wallet['start'], wallet['end']))
