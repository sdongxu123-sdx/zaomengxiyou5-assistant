"""Explicit, single user choice. No batch, resource purchase or retry."""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import sys
from lanyue_game_status import profile, river, cup, binding

RESULT = '__CHOICE__'


def weekend():
    now=datetime.now(timezone(timedelta(hours=8)))
    return now.weekday()>=5 and 12<=now.hour<15


def _peer(job):
    from lanyue_game_status import ROOT, hashlib
    for path in (ROOT/'accounts').glob('*.json'):
        try:
            obj=json.loads(path.read_text('utf-8-sig'))
            if (hashlib.sha256(str(obj['uid']).encode()).hexdigest()[:16]==job['peer']
                    and int(obj.get('record_index',0))==job['slot']):
                return obj
        except (OSError,KeyError,TypeError,ValueError):
            continue
    raise ValueError('peer')


def voyage(flow,info,job,mark):
    from teacher_trial import enter
    from tongtian_escort_strategy import decision
    from tongtian_duo_escort import find_hire, hire_cost
    action=job['type']
    slot=int(job['scope'].split(':')[1])
    if 'alternate' in job:
        from tongtian_auto_slot import select
        reply=flow.request("connector.roleHandler.getUserInfo",{})
        best,level=select(reply['user']['records'])
        if (best,level)!=(job['alternate'],job['level']) or action not in ('refresh','upgrade','escort','free','spirit_buyer'):
            return 'changed'
        slot=best
        info=enter(flow,slot)
        snap=river(info)
        if snap['level']!=level:return 'changed'
        job=dict(job,**{k:snap[k] for k in ('ship','refresh','escort','end')})
    d=river(info)
    if not weekend() or (d['level'] or 0)<40 or not d['power'] or any(
            d[k]!=job.get(k) for k in ('ship','refresh','escort','end')):
        return 'changed'
    started=False
    def send(f,name,params=None):
        nonlocal started
        if not weekend():
            raise ValueError('closed')
        if not started:
            mark()
            started=True
        reply=f.request('scene.tongtianHandler.'+name,params or {})
        if not isinstance(reply,dict) or reply.get('code')!=200 or reply.get('error') or reply.get('consume'):
            raise RuntimeError('unconfirmed')
        return reply
    if action=='reward':
        if not d['active'] or not d['end']:
            return 'changed'
        clock=flow.request('scene.tongtianHandler.getEscortList',{})
        if clock.get('error') or not 10**12<=d['end']<=int(clock.get('serverTime') or 0):
            return 'changed'
        send(flow,'getReward')
        return 'done' if river(enter(flow,slot))['active'] is False else 'unknown'
    def ready(r):
        return (r['active'] is False and r['escort'] in range(3) and r['ship'] in range(1,5)
                and r['refresh'] in range(6) and (r['level'] or 0)>=40 and r['power'])
    if not ready(d):
        return 'changed'
    def sail(f,index,before,params=None):
        send(f,'escort',params)
        after=river(enter(f,index))
        return 'done' if after['active'] and after['escort']==before['escort']+1 else 'unknown'
    if action=='duo':
        from teacher_trial import connect
        peer=_peer(job)
        other,oi=connect(peer,job['slot'])
        try:
            od=river(oi)
            if not od['power'] or (od['level'] or 0)<40 or not oi.get('uid') or str(oi['uid'])==str(info.get('uid')):
                return 'changed'
            a,b=(flow,slot,d,info),(other,job['slot'],od,oi)
            if od['power']>d['power']:
                a,b=b,a
            if not ready(a[2]) or not b[3].get('uid'):
                return 'changed'
            if not b[2]['hired']:
                if not b[2]['can_hire']:
                    return 'changed'
                send(b[0],'hireApply')
            raw,hire=find_hire(a[0],b[3]['uid'])
            if not raw or not hire.get('fightPower') or hire_cost(hire['fightPower'],a[2]['power'])>0:
                return 'unknown' if started else 'changed'
            return sail(a[0],a[1],a[2],{'hire':raw})
        finally:
            other.disconnect()
    if action not in ('escort','free','spirit_buyer','refresh','upgrade'):
        return 'changed'
    phase='ensure'
    while d['refresh']<5 and d['ship']<4 and action!='escort':
        if action in ('free','spirit_buyer'):
            again,phase=decision(action,d['escort']+1,d['ship'],5-d['refresh'],phase)
            if not again:break
        send(flow,'freshEscortGood')
        fresh=river(enter(flow,slot))
        if not ready(fresh) or fresh['refresh']!=d['refresh']+1 or fresh['escort']!=d['escort']:
            return 'unknown'
        d=fresh
        if action=='refresh':break
    if action in ('refresh','upgrade'):
        return 'done' if started else 'changed'
    return sail(flow,slot,d)


def execute(flow,info,job,mark):
    if job['kind']=='river_status':
        if job.get('type','hire')!='hire':
            return voyage(flow,info,job,mark)
        if not weekend() or not river(info)['can_hire']:
            return 'changed'
        # Same single signup as tongtian_signup.run(apply=True); not escort.
        mark()
        reply=flow.request('scene.tongtianHandler.hireApply',{})
        if isinstance(reply,dict) and reply.get('code')==200 and not reply.get('error'):
            flag=(reply.get('everyDaySetting') or {}).get('tongtianHireApply')
            if type(flag) is int and flag>0:
                return 'done'
        return 'unknown'
    if job['kind']!='cup_status' or type(job.get('side')) is not int or job['side'] not in (0,1):
        return 'changed'
    from pet_worldcup import submit_guess
    data,rows=cup(flow,job['area'])
    token=job['token']
    if not token or not any(p['token']==token for p in data['pairs']):
        return 'changed'
    matches=[m for m in rows if binding(data['period'],m)==token]
    if len(matches)!=1:
        return 'changed'
    mark()
    selected=submit_guess(flow,matches[0],job['side'],data['period'])
    return 'done' if selected==matches[0]['users'][job['side']]['rid'] else 'unknown'


def main():
    crossed=False
    def boundary():
        nonlocal crossed
        if crossed:
            raise RuntimeError('duplicate')
        crossed=True
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            job=json.load(sys.stdin)
            if job.get('kind')=='river_status' and not weekend():
                return 'changed'
            from teacher_trial import connect
            account,slot,scope=profile()
            if not scope or scope!=job['scope'] or job.get('confirmed') is not True:
                return 'changed'
            flow,info=connect(account,slot)
            try:
                return execute(flow,info,job,boundary)
            finally:
                flow.disconnect()
    except Exception:
        return 'unknown' if crossed else 'changed'


if __name__=='__main__':
    print(RESULT+main())
