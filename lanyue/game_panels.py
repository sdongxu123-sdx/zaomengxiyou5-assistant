"""Public fields for the three toolbox pages. Never return a raw game reply."""
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import re
import subprocess

CORE=Path(__file__).resolve().parents[1]/'engine'/'core'
PANELS=(
    ('boss_status','BOSS 挑战','读取角色战力、世界 BOSS 计数和推荐档位；不入房、不提交伤害。'),
    ('river_status','通天河','读取战力、船档、报名及每日次数；不发船、不刷新船档。'),
    ('cup_status','擂台竞猜','只读取公开对阵及本轮竞猜记录；不读取隐藏阵容、不提交竞猜。'),
)
PANEL_IDS={key for key,_,_ in PANELS}


def require(ok):
    if not ok:
        raise ValueError('invalid panel')


def amount(n):
    require(n is None or type(n) is int and 0<=n<=10**15)
    return '未下发' if n is None else f'{n:,}'


def river_open():
    now=datetime.now(timezone(timedelta(hours=8)))
    return now.weekday()>=5 and 12<=now.hour<15


def when(ms):
    amount(ms)
    if not ms or not 10**12<=ms<=4102444800000:
        return ''
    return datetime.fromtimestamp(ms/1000,timezone(timedelta(hours=8))).strftime('%m-%d %H:%M')


def normalize(result,key,raw):
    scope,d=raw['scope'],raw['data']
    require(isinstance(scope,str) and re.fullmatch(r'[0-9a-f]{16}:[0-7]',scope) and isinstance(d,dict))
    facts,rows,choices=[],[],[]
    def fact(label,value):
        facts.append(dict(label=label,value=str(value)))
    def row(title,detail):
        rows.append(dict(title=title,detail=detail))
    if key in ('boss_status','river_status'):
        fact('角色等级',amount(d['level']))
        fact('角色战力',amount(d['power']))
    if key=='boss_status':
        fact('合成战力',amount(d['panel']))
        fact('世界 BOSS 计数',amount(d['count']))
        fact('世界币',amount(d['coins']))
        stages=json.loads((CORE/'world_boss_stages.json').read_text('utf-8-sig'))
        union=json.loads((CORE/'boss_catalog.json').read_text('utf8'))['union']
        power=d['panel']
        suitable=[s for s in stages if power and s['highPower']<=power*1.2]
        target=suitable[-1] if suitable else None
        summary='推荐档位：'+target['name'] if target else ('当前合成战力未达首档参考值' if power else '合成面板未返回，未作推荐')
        for i,s in enumerate(stages,1):
            row('世界 · '+s['name'],f"第 {i} 档 · 参考战力 {s['highPower']:,}"+(' · 推荐' if s==target else ''))
        for s in union:
            row('联盟 · 九灵元圣',f"第 {s['level']} 阶 · 最大生命 {s['hpMax']:,}")
        note='按合成战力的 1.2 倍选档。联盟数据来自本地档位表，不表示联盟已开启挑战。未发起战斗。'
    elif key=='river_status':
        for k in ('hired','cargo','ship','end','escort','refresh','rob'):
            amount(d[k])
        require(d['active'] is None or type(d['active']) is bool)
        require(type(d['can_hire']) is bool)
        fact('今日报名','未下发' if d['hired'] is None else '已报名' if d['hired'] else '未报名')
        fact('护送记录',{None:'未知',False:'无',True:'有'}[d['active']])
        ship={1:'木舟',2:'宝船',3:'银帆',4:'海舰'}.get(d['ship'],'档位未确认')
        summary=f"当前船档：{ship} · 材料组 {amount(d['cargo'])}"
        for field,label,limit in [('escort','发船',3),('refresh','免费刷新',5),('rob','抢船',4)]:
            used=d[field]
            row(label,(f'已用 {used} · 剩余 {limit-used}/{limit}' if used is not None and used<=limit else f'已用次数未核实 · 日上限 {limit}'))
        if d['active'] and when(d['end']):
            row('护送记录','预计结束 '+when(d['end'])+'（北京时间）')
        available=river_open()
        fact('报名时段','开放中' if available else '周末 12:00–15:00')
        if available and d['can_hire'] and not d['hired'] and (d['level'] or 0)>=40 and d['power']:
            choices.append({'label':'通天河 · 报名雇佣一次','type':'hire'})
        if available and (d['level'] or 0)>=40 and d['power']:
            base=dict(ship=d['ship'],refresh=d['refresh'],escort=d['escort'],end=d['end'])
            if d['active'] and when(d['end']):
                choices.append(dict(base,type="reward",label="领取已到达的护送奖励"))
            if d['active'] is False and d['ship'] in (1,2,3,4) and d['refresh'] in range(6) and d['escort'] in range(3):
                for action,label in [('escort','直接发船'),('free','发船 · 前两船保宝船，第三船冲海舰'),('spirit_buyer','发船 · 第二船尝试银帆，第三船冲海舰')]:
                    choices.append(dict(base,type=action,label=label))
                if d["ship"]<4 and d["refresh"]<5:
                    choices.extend([dict(base,type="refresh",label="免费刷新一次"),dict(base,type="upgrade",label="免费刷到海舰或次数用完")])
        suggestion=d.get('suggested') or {}
        alt,level=suggestion.get('slot'),suggestion.get('level')
        if type(alt) is int and 0<=alt<=7 and type(level) is int and level>=40:
            fact('最低达标存档',f'存档 {alt+1} · Lv.{level}')
            if available and alt!=int(scope.split(':')[1]):
                for kind,title in [('refresh','免费刷新一次'),('upgrade','免费刷到海舰'),('escort','直接发船'),('free','发船 · 保宝船'),('spirit_buyer','发船 · 尝试银帆')]:
                    choices.append(dict(type=kind,alternate=alt,level=level,label=f'存档 {alt+1} · Lv.{level} · {title}'))
        note="周末 12:00–15:00 · 40 级起。每天发船 3 次、免费刷新 5 次、抢船 4 次。次数未下发时不推算余额。"
    elif key=='cup_status':
        for k in ('area','period','phase','group','current','history'):
            amount(d[k])
        area=d['area']
        require(area is not None and area<=16 and d['phase'] in (0,1) and d['current'] is not None and d['group'] is not None and d['period'])
        require(d['chosen'] is None or type(d['chosen']) is bool)
        history=d['history']
        require(history is None or (history<4 and d['current']>=4))
        pairs=d['pairs']
        round_id=d['current'] if history is None else history
        require(isinstance(pairs,list) and len(pairs)<=((8,4,2,1)[round_id] if round_id<4 else 0))
        title=f'分擂台 {area} 区' if area else '总擂台'
        summary=f"第 {d['period']} 期 · {title} · "+('上轮公开对阵' if history is not None else '当前对阵')+f' {len(pairs)} 场'
        fact('赛段','总擂台' if d['phase'] else '分擂台')
        fact('当前轮次编号',d['group'])
        fact('本轮竞猜',{True:'已提交',False:'无记录',None:'未下发'}[d['chosen']])
        if history is not None:
            fact('历史轮次编号',history)
        def team(team):
            require(isinstance(team,list) and len(team)<=3)
            values=[amount(x) for x in team]
            return ' / '.join(values) if values else '阵容未公开'
        for i,pair in enumerate(pairs,1):
            token=pair['token']
            row(f'第 {i} 场',f"主场 {team(pair['home'])}　·　客场 {team(pair['away'])}")
            if token is not None:
                require(history is None and d['chosen'] is False and d['phase']==int(not area) and d['group']==round_id and
                        isinstance(token,str) and re.fullmatch('[0-9a-f]{64}',token))
                for side,side_label in enumerate(('主场','客场')):
                    choices.append(dict(type='guess',area=area,token=token,side=side,label=f"{title} · 第 {i} 场 · {side_label}"))
        if not pairs:
            row('暂无对阵','该轮暂无公开名单，未开启提交。')
        note='按主场和客场列出公开灵宠战力。历史名单不能竞猜。同一账号每阶段每轮共用一次机会；实际开放以服务器为准。'
    else:
        raise ValueError('unlisted')
    return result(key,summary,facts,rows,note,panel_scope=scope,choices=choices,area=d.get('area') if key=='cup_status' else None)


def send_once(engine,job):
    script=engine.app_dir/'lanyue_game_choice.py'
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('ZM5_','ACCOUNT_PASSWORD'))}
    env.update(PYTHONPATH=str(engine.deps_dir)+os.pathsep+str(engine.app_dir),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    proc=subprocess.run([engine.python_exe,'-u',str(script)],cwd=engine.app_dir,env=env,
                        input=json.dumps(job).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                        timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode==0 and proc.stdout.strip()==b'__CHOICE__done':
        return 'done'
    if proc.returncode==0 and proc.stdout.strip()==b'__CHOICE__changed':
        return 'changed'
    return 'unknown'
