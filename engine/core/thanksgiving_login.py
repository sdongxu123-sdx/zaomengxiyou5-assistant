"""节日登录有礼（元旦/感恩节等）：按当期官方配置每日领一档免费奖励。

官方客户端（LoginRewardProxy.as / EnterRecordCmd.as）协议：
- entry 全量信息里的进度在 info.landingRewardOther（{day, lastGetTime}）；
- scene.activityHandler.getLandingRewardOther 参数 {}，打开面板与点领取同一路由，
  因此本模块绝不用它预检，全程最多发送一次，结果用回包 landingReward 和 entry 回读核对。
"""
import json
from datetime import datetime

from activity_availability import availability_snapshot
from game_version import BEIJING, beijing_now, config_table_path
from teacher_trial import checked, enter

TASK = 'RUN_THANKSGIVING_LOGIN'
ROUTE = 'scene.activityHandler.getLandingRewardOther'


def _load_table(name):
    with config_table_path(name).open(encoding='utf-8-sig') as stream:
        rows = json.load(stream)
    if not isinstance(rows, dict) or not rows:
        raise ValueError(name + ' 配置为空或格式异常')
    return rows


def load_days(activity_id):
    """读取当期登录活动的全部档位；不写死名称、天数或奖励数量。"""
    rows = _load_table('LandingRewardOther')
    days = {}
    for row in rows.values():
        if not isinstance(row, dict):
            raise ValueError('节日登录奖励配置格式异常')
        if str(row.get('activityId')) != str(activity_id):
            continue
        day = int(row.get('id') or 0)
        items = [part.strip() for part in str(row.get('subType') or '').replace(';', ',').split(',') if part.strip()]
        counts = [part.strip() for part in str(row.get('count') or '').replace(';', ',').split(',') if part.strip()]
        if day <= 0 or day in days or not items or len(items) != len(counts):
            raise ValueError('节日登录档位配置异常')
        for item, count in zip(items, counts):
            if not item.isdigit() or int(item) <= 0 or not count.isdigit() or int(count) <= 0:
                raise ValueError('节日登录奖励数量异常')
        days[day] = {'day': day, 'items': items, 'counts': [int(x) for x in counts]}
    if not days or sorted(days) != list(range(1, len(days) + 1)):
        raise ValueError('节日登录档位不连续或为空')
    return [days[day] for day in range(1, len(days) + 1)]


def status(info, now=None, days=None):
    state = info.get('landingRewardOther') or {}
    if not isinstance(state, dict):
        raise RuntimeError('服务器返回的节日登录进度格式异常')
    claimed = int(state.get('day') or 0)
    stamp = state.get('lastGetTime')
    if stamp in (None, '', 0, '0'):
        last = None
    else:
        last = datetime.fromtimestamp(float(stamp) / 1000, BEIJING)
    today = (now or beijing_now()).astimezone(BEIJING).date()
    total = len(days) if days is not None else None
    if claimed < 0 or (total is not None and claimed > total):
        raise RuntimeError('服务器返回的节日登录天数异常')
    return {'day': claimed, 'total': total, 'last_date': last.date().isoformat() if last else None,
            'can_claim': total is not None and claimed < total and (last is None or last.date() < today)}


def _gate_allows(info, activity):
    """按当期 activityId 与 Activity.posName 核对 FunctionOpen 等级/前置关卡门槛。"""
    path = config_table_path('FunctionOpen')
    if not path.is_file():
        return False, '入口配置缺失，无法确认开放条件'
    table = _load_table('FunctionOpen')
    act_path = config_table_path('Activity')
    if not act_path.is_file():
        return False, '活动配置缺失，无法确认开放条件'
    # Config JSON keys are not always activity IDs; use the row's official id.
    aid=str(activity.get('id'))
    activity_rows=[row for row in _load_table('Activity').values()
                   if isinstance(row,dict) and str(row.get('id'))==aid]
    if len(activity_rows)!=1:
        return False, '当前活动入口配置无法唯一核实'
    pos=str(activity_rows[0].get('posName') or '')
    matched = [row for row in table.values()
               if isinstance(row, dict) and str(row.get('activityId')) == aid]
    if not matched:
        return False, '当前活动无可核对的入口门槛，未领取' 
    named = [row for row in matched if row.get('name') and pos and str(row['name']) in pos]
    gates = named or matched
    level = max(int((info.get(role) or {}).get('level') or 0) for role in ('p1', 'p2'))
    history = info.get('dungeon') or {}
    for gate in gates:
        need_level = int(gate.get('level') or 0)
        mids = [m.strip() for m in str(gate.get('dungeonId') or '').split(';')
                if m.strip().lstrip('-').isdigit() and int(m) > 0]
        passed = all(int((history.get(m) or {}).get('passNum') or 0) > 0 for m in mids)
        if level < need_level or not passed:
            return False, '未满足入口等级/前置关卡条件（等级 %s/%s，前置关卡%s）' % (
                level, need_level, '已通过' if passed else '未通过')
    return True, ''


def _wallet_of(info):
    pair = []
    for key in ('ticket', 'yuanbao'):
        value = info.get(key)
        if type(value) is not int or value < 0:
            raise RuntimeError('存档钱包字段缺失或格式异常')
        pair.append(value)
    return tuple(pair)


def _no_consume(reply):
    consumed = reply.get('consume')
    if consumed in (None, ''):
        return
    if not isinstance(consumed, list):
        raise RuntimeError('节日登录回包消耗字段格式异常，停止且不重发')
    for row in consumed:
        if not isinstance(row, dict) or int(row.get('count') or 0) > 0:
            raise RuntimeError('节日登录出现非预期消耗，停止且不重发')


def claim(flow, slot, now=None, *, preview=False):
    activity = availability_snapshot(now=now)[TASK]
    if activity['status'] != 'open' or not activity.get('id'):
        print('[节日登录] 当前未开放，跳过')
        return None
    days = load_days(activity['id'])
    info = enter(flow, slot)
    before = status(info, now=now, days=days)
    print('[节日登录] %s：已领取 %s/%s 天；上次领取 %s' % (
        activity.get('name') or '当期活动', before['day'], before['total'], before['last_date'] or '无'), flush=True)
    if preview:
        allowed, reason = _gate_allows(info, activity)
        if before['can_claim'] and allowed:
            row=days[before['day']]
            print('[节日登录] 今日可领第%d档：%s（仅预览）' % (row['day'],'、'.join(f'{i} × {n}' for i,n in zip(row['items'],row['counts']))))
        else:
            print('[节日登录] 仅预览：'+(reason if not allowed else '今日不可领取'))
        return before
    if not before['can_claim']:
        print('[节日登录] 今日已领取或全部档位已领完，跳过', flush=True)
        return None
    allowed, reason = _gate_allows(info, activity)
    if not allowed:
        print('[节日登录] %s，跳过且未发送请求' % reason, flush=True)
        return None
    before_wallet = _wallet_of(info)

    reply = checked(flow.request(ROUTE, {}), '节日登录领奖')
    _no_consume(reply)
    claimed = reply.get('landingReward')
    if not isinstance(claimed, dict) or int(claimed.get('day') or 0) != before['day'] + 1:
        raise RuntimeError('节日登录回包档位未按预期加一，请核对进度且勿重发')

    after_info = enter(flow, slot)
    after = status(after_info, now=now, days=days)
    today = (now or beijing_now()).astimezone(BEIJING).date().isoformat()
    if after['day'] != before['day'] + 1 or after['last_date'] != today:
        raise RuntimeError('节日登录刷新后天数/领取日期未按预期变化，请核对进度且勿重发')
    if _wallet_of(after_info) != before_wallet:
        raise RuntimeError('节日登录后点券/元宝发生变化，停止且请核对')
    print('[节日登录] 已领取第%s天奖励（当期共%s天）；今日不再重复领取' % (
        after['day'], after['total']), flush=True)
    return {'before': before, 'after': after, 'reply': reply}
