"""Read current profile only. No battle, signup, guess, or snapshot requests here."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
MARK = "__LANYUE_GAME_STATUS__"


def number(v):
    return v if type(v) is int and 0 <= v <= 10**15 else None


def profile():
    raw = json.loads((ROOT/'account.local.json').read_text('utf-8-sig'))
    slot = int(raw.get('record_index', 0))
    if not raw.get('uid') or not 0 <= slot <= 7:
        raise ValueError('slot')
    return raw, slot, hashlib.sha256(str(raw['uid']).encode()).hexdigest()[:16]+':'+str(slot)


def river(info):
    player = info.get('p1') or {}
    day, ship = info.get('everyDaySetting'), info.get('tongtianRiver')
    if not isinstance(day, dict) or not isinstance(ship, dict):
        raise ValueError('missing river')
    escort = ship.get('escortData')
    if isinstance(escort, str) and escort:
        escort = json.loads(escort)
    active = bool(escort.get('uid')) if isinstance(escort, dict) else (False if not escort else None)
    hired = day.get('tongtianHireApply')
    if isinstance(hired,bool):
        hired=int(hired)
    return dict(level=number(player.get('level')),power=number(player.get('fightPower')),
                hired=number(hired),can_hire=(hired is None or number(hired)==0) and
                (number(player.get('level')) or 0)>=40 and bool(number(player.get('fightPower'))),
                ship=number(ship.get('goodId')),cargo=number(ship.get('goodType')),active=active,
                end=number(escort.get('endTime')) if active else None,
                escort=number(day.get('tongtianRiverEscortNum')),
                refresh=number(day.get('tongtianRiverEscortRefreshNum')),
                rob=number(day.get('tongtianRiverRobNum')))


def boss(info):
    import world_boss
    player = info.get('p1') or {}
    power = None
    try:
        _, _, calculated = world_boss.pick_boss(info)
        power = number(int(calculated)) if calculated > 0 else None
    except (ValueError, OSError, TypeError, KeyError, IndexError, ArithmeticError):
        pass
    return dict(panel=power, power=number(player.get('fightPower')), level=number(player.get('level')),
                count=number((info.get('worldBoss') or {}).get('count')), coins=number(info.get('worldBossMoney')))


def public_team(user):
    # No account names, player identifiers, equipment, or internal snapshots.
    pets = (user.get('data') or {}).get('pets') or []
    return [number(p.get('fightPower')) for p in pets[:3]] if isinstance(pets,list) else []


def binding(period,match):
    fields=[period,match['isFinal'],match['group'],match['area'],match['groupId'],
            [str(u['rid']) for u in match['users']]]
    return hashlib.sha256(json.dumps(fields,separators=(',',':')).encode()).hexdigest()


def cup(flow,area):
    import pet_worldcup as wc
    if type(area) is not int or not 0 <= area <= 16:
        raise ValueError('area')
    final=area==0
    config,reply,rows=wc.read_lineups(flow,final,max(0,area-1),False)
    data=config['data']
    if not final and number(reply.get('area'))!=area-1:
        raise ValueError('area mismatch')
    phase,group,period=number(data['area']),number(data['group']),number(data['id'])
    current=number(reply['group'])
    if None in (phase,group,period,current) or phase not in (0,1):
        raise ValueError('missing phase')
    personal=config.get('petWorldCupData')
    guess=personal.get('guess') if isinstance(personal,dict) else None
    chosen=bool(guess.get(f'{phase}_{group}')) if isinstance(guess,dict) else None
    eligible=chosen is False and group==current and phase==int(final) and current<4 and period>0
    # A round after the finals has no live matches. Display the last published
    # bracket as history only, without fetching hidden data.
    history=None
    if not rows and current>=4:
        for previous in range(3,-1,-1):
            old=wc.matches(dict(reply,group=previous),final)
            if old:
                rows,history=old,previous
                break
    if history is not None:
        eligible=False
    pairs=[]
    for m in rows:
        home,away=m['users']
        if str(home['rid'])==str(away['rid']):
            continue
        pairs.append(dict(home=public_team(home),away=public_team(away),
                          token=binding(period,m) if eligible and history is None else None))
    return dict(area=area,period=period,phase=phase,group=group,current=current,
                history=history,chosen=chosen,pairs=pairs),rows


def main(argv):
    if len(argv)!=2 or argv[0] not in ('boss_status','river_status','cup_status'):
        return 2
    try:
        area=int(argv[1])
        if not 0<=area<=16 or (argv[0]!='cup_status' and area!=0):
            return 2
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from teacher_trial import connect
            account,slot,scope=profile()
            flow,info=connect(account,slot)
            try:
                data=cup(flow,area)[0] if argv[0]=='cup_status' else (river(info) if argv[0]=='river_status' else boss(info))
                if argv[0]=='river_status':
                    try:
                        from tongtian_auto_slot import select
                        home=flow.request("connector.roleHandler.getUserInfo",{})
                        candidate,level=select(home["user"]["records"])
                        data["suggested"]=dict(slot=candidate,level=level)
                    except (ImportError,OSError,KeyError,ValueError,TypeError,AttributeError):
                        pass
            finally:
                flow.disconnect()
        print(MARK+json.dumps(dict(scope=scope,data=data),separators=(',',':')))
        return 0
    except Exception:
        return 1


if __name__=='__main__':
    raise SystemExit(main(sys.argv[1:]))
