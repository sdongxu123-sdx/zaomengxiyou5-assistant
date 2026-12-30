"""角色新手活动：补做未完成的日常任务，只用免费副本次数。"""
import random
import time
from celebration_daily import ALGAE, WOOD_MATERIALS
from item_labels import name_of
from new_player_rewards import config, run as claim_rewards

DAILY_IDS = range(8440001, 8440009)


def run(flow, info, slot):
    from teacher_trial import enter
    from main_farm import _create, _finish, _pickup_all
    from daily_auto import (clear_dungeon, quota_remain, _NINE_POOL,
                            NINE_TOWER_MAX, combat_stats, bag_reserve_state,
                            ensure_activity_bag_space)
    from union_warehouse import quantity
    if not (info.get('whiteDragon') or {}).get('enable'):
        print('[角色日常] 当前存档无活动，跳过'); return
    points = flow.request('connector.roleHandler.getUserInfo', {}).get('user', {}).get('ticket')
    if points is None: raise RuntimeError('角色日常无法核对点券')
    quests = {}

    def checked(reply):
        if reply.get('code') != 200 or reply.get('error'):
            raise RuntimeError(str(reply.get('error') or reply.get('code')))
        if any(x.get('subType') == 'ticket' for x in reply.get('consume') or []):
            raise RuntimeError('角色日常出现点券消耗，停止')
        return reply

    def refresh():
        fresh = enter(flow, slot); info.clear(); info.update(fresh)
        end = flow.request('connector.roleHandler.getUserInfo', {}).get('user', {}).get('ticket')
        if end != points: raise RuntimeError('角色日常点券发生变化，停止')
        claim_rewards(flow, info, slot, 'dragon', only_claim_ids=DAILY_IDS)
        reply = checked(flow.request('scene.questHandler.getQuestList', {}))
        quests.clear(); quests.update({str(q['id']): q for q in reply.get('quest') or []})

    def remaining(qid, target):
        q = quests.get(str(qid))
        if not q or int(q.get('state', q.get('status', 0))) != 1: return 0
        return max(0, target - max([int(v) for v in (q.get('progress') or {}).values()] or [0]))

    def battle(mid, use=0, fortune=False, loot=False):
        rnd, created = _create(flow, mid); active = True
        try:
            if loot: _pickup_all(flow, created, rnd)
            for _ in range(use):
                checked(flow.request('scene.itemHandler.useItem', {'index': 0, 'count': 1, 'id': '101009001'}))
                time.sleep(1)
            time.sleep(25)
            if fortune:
                finish_args = {'win': 1, 'rnd': int(created['rnd']) ^ rnd,
                               'star': 3, 'sceneBuffScore': 120}
                finish_args.update(combat_stats(mid, drops=created.get('drops')))
                checked(flow.request('scene.copyHandler.finishSingleCopy', finish_args))
            else: _finish(flow, created, rnd, True, mid=mid)
            active = False
        finally:
            if active:
                try: _finish(flow, created, rnd, False)
                except Exception: pass
        time.sleep(5)

    def attempt(label, action):
        try: action()
        except RuntimeError as exc: print('[角色日常] %s：%s' % (label, exc))
        refresh()  # 即便操作失败也核对点券，再读取真实任务进度。

    refresh()
    def compose():
        needed = remaining(8440004, 3)
        want = needed * 2
        have = quantity(info, ALGAE)
        if have < want:
            lack = want - have
            wood = next((wid for wid in WOOD_MATERIALS
                         if quantity(info, wid) >= lack), None)
            if not wood:
                print('[角色日常] 背包没有%d个高级木类材料，炼丹任务留待下次' % lack); return
            checked(flow.request('scene.itemHandler.propExchange',
                                 {'tId': ALGAE, 'sId': wood, 'num': lack}))
            print('[角色日常] 用%s×%d兑换嗜血藻×%d' % (name_of(wood), lack, lack))
            refresh()
        for _ in range(needed):
            if quantity(info, ALGAE) < 2: break
            checked(flow.request('scene.itemHandler.compose', {'composeId': 2}))
            fresh = enter(flow, slot); info.clear(); info.update(fresh); time.sleep(2)
    if remaining(8440004, 3): attempt('炼丹3次', compose)

    def medicine():
        needed = remaining(8440003, 2)
        missing = max(0, needed - quantity(info, 101009001))
        if missing:
            if int(info.get('spirit') or 0) < missing * 800: raise RuntimeError('一品回元露和灵魂不足')
            print('[角色日常] 补购一品回元露%s瓶，消耗%s灵魂' % (missing, missing * 800))
            checked(flow.request('scene.shopHandler.buy', {'shopId': 2, 'count': missing}))
        battle(1, use=needed)
    if remaining(8440003, 2): attempt('关卡内用药', medicine)

    if remaining(8440002, 1):
        limit = 2 if int((info.get('vip') or {}).get('level') or 0) >= 3 else 1
        if quota_remain(info, [200101], limit) > 0:
            attempt('福星挑战', lambda: battle(200101, fortune=True))
        else: print('[角色日常] 福星免费次数已用尽')
    if remaining(8440005, 1) and quota_remain(info, _NINE_POOL, NINE_TOWER_MAX) > 0:
        attempt('九宫玄塔', lambda: clear_dungeon(flow, info, 100011, '角色日常-九宫', max_runs=1))

    # 速通放在精英挑战之前。选「还有今日次数的最高精英关」：精英多选等
    # 任务可能已把最高关打满。服务器按掉落清单的种类数预留背包空格
    # （已拥有的种类也占预留），背包未满也会拒，入场前先留够格子。
    def sweep_free():
        need = remaining(8440006, 2)
        best = None
        for row in sorted(config('Sweep').values(), key=lambda x: int(x['id']), reverse=True):
            if row.get('type') != 0: continue
            mid = int(row['id'])
            if not 30010 <= mid <= 30800: continue
            rec = (info.get('dungeon') or {}).get(str(mid)) or {}
            opening = (info.get('dungeon') or {}).get(str(row.get('openSweepDungeonId'))) or {}
            if not rec.get('passNum') or not opening.get('passNum'): continue
            if int(rec.get('star') or 0) < int(row.get('star') or 0): continue
            if int(info.get('power') or 0) < int(row.get('powerMin') or 0): continue
            if quota_remain(info, [mid], 2) <= 0: continue
            best = (row, mid); break
        if not best:
            print('[角色日常] 没有剩余速通次数的精英关，免费速通跳过'); return
        row, mid = best
        kinds = [config('Prop').get(i) or {} for i in str(row.get('showItem') or '').split(';') if i]
        reserve = max(sum(1 for p in kinds if str(p.get('isConsume')) != '1'),
                      sum(1 for p in kinds if str(p.get('isConsume')) == '1'), 1)
        ok, _ = ensure_activity_bag_space(flow, info, '角色日常-免费速通', slot, reserve=reserve)
        if not ok:
            print('[角色日常] 背包空格不够速通掉落预留，免费速通跳过'); return
        rec = (info.get('dungeon') or {}).get(str(mid)) or {}
        energy = int(info.get('sweepEnergy') or 0)
        for _ in range(min(need, quota_remain(info, [mid], 2))):
            if energy < 10:
                print('[角色日常] 速通能量不足10，免费速通停止'); return
            reply = flow.request('scene.copyHandler.sweep', {
                'mid': mid, 'type': 0, 'passNum': rec['passNum']})
            if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
                err = str(reply.get('error') if isinstance(reply, dict) else reply)
                if '背包空间不足' in err:
                    print('[角色日常] 免费速通停止：服务器判定道具背包空间不足（按掉落种类预留空格，背包未满也会拒）')
                    bag_reserve_state(info, '角色日常-免费速通', reserve=0)
                    return
                raise RuntimeError(err or str(reply))
            if any(x.get('subType') == 'ticket' for x in reply.get('consume') or []):
                raise RuntimeError('免费速通出现点券消耗，停止')
            server_rec = reply.get('dungeon') or {}
            if server_rec.get('id') == mid: rec.update(server_rec)
            left = next((x.get('remian') for x in reply.get('consume') or []
                         if isinstance(x, dict) and x.get('subType') == 'sweepEnergy'
                         and x.get('remian') is not None), None)
            energy = int(left) if left is not None else energy - 10
            info['sweepEnergy'] = energy
            need -= 1
            time.sleep(5)
    if remaining(8440006, 2): attempt('免费速通', sweep_free)

    # 优先已有通关记录的精英关；新档仅尝试第一关，不自动推进整条主线。
    candidates = [int(k) for k,v in (info.get('dungeon') or {}).items()
                  if str(k).isdigit() and 30010 <= int(k) <= 30800 and v.get('passNum')]
    def elite(mid, count):
        for _ in range(count):
            battle(mid, loot=True)
            refresh()
            if not remaining(8440007, 2): break
    for mid in sorted(candidates, reverse=True) or [30010]:
        needed = remaining(8440007, 2)
        if not needed: break
        free = quota_remain(info, [mid], 2)
        if free > 0:
            attempt('精英挑战', lambda mid=mid, n=min(needed, free): elite(mid, n))

    def arena():
        if int((info.get('p1') or {}).get('level') or 0) < 30: raise RuntimeError('竞技场需要30级')
        for _ in range(remaining(8440008, 3)):
            a = checked(flow.request('scene.arenaHandler.getArenaInfo', {}))
            recs = a.get('recommend') or []
            if not recs: raise RuntimeError('无推荐对手')
            rid = random.choice(recs)['rid']
            checked(flow.request('scene.arenaHandler.beginArenaBattle', {'targetId': rid})); time.sleep(3)
            checked(flow.request('scene.arenaHandler.endArenaBattle', {'targetId': rid, 'win': 1})); time.sleep(5)
    if remaining(8440008, 3): attempt('竞技场3次（仅免费）', arena)
    for qid in DAILY_IDS:
        q = quests.get(str(qid)) or {}
        if q.get('status') == 1:
            print('[角色日常] 尚未完成：%s；进度%s；条件/材料/免费次数不足时跳过' % (
                config('WhiteDragonTask')[str(qid)]['name'], q.get('progress') or {}))
