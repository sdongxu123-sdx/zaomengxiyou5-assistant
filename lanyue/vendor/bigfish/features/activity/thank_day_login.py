# -*- coding: utf-8 -*-
"""感恩节-5天登录（Activity posName=thank_day，奖励表 LandingRewardOther）。

路由（48.21 客户端 modules/loginReward/model/LoginRewardProxy.as）：
- scene.activityHandler.getLandingRewardOther，参数 {}——查询与领取是同一条路由：
  服务器按当天档自动发放，客户端打开面板和点「领取」按钮发的都是这个请求。
  所以本模块全程只发一次：调用即领取，响应用的 landingReward 里带回
  day（已领天数）与 lastGetTime（上次领取毫秒时间戳），用它核对结果，
  绝不重发第二次，避免重复领奖。

不做花费点券的内容——客户端面板上有两条付费路径，一律不碰：
- getLandingRewardOther_ticket：花点券提前领取未到的天数；
- scene.activityHandler.buyShop（buyItem(shopId)）：花点券购买奖励档位。
本模块只发免费版请求，并在执行前后核对点券余额，任何变化都视为异常停止。

奖励配置 LandingRewardOther.json：activityId=本期活动行 id，id 1..5 各一天，
subType 与 count 逗号分隔且同序对齐（type 为 item / feather 组合）。
"""
from datetime import datetime, timezone, timedelta

from game_config import table
from item_labels import reward_name

ZONE = timezone(timedelta(hours=8))
ROUTE = 'scene.activityHandler.getLandingRewardOther'


def _ticket(flow):
    return (flow.request('connector.roleHandler.getUserInfo', {}).get('user') or {}).get('ticket')


def _activity_row(now=None):
    """本期感恩节登录活动行：posName 含 thank_day、今天在期内、id 最大。"""
    now = now or datetime.now(ZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZONE)
    best = None
    for row in table('Activity').values():
        if not isinstance(row, dict) or 'thank_day' not in str(row.get('posName') or ''):
            continue
        start = _time(row.get('shelfTime'))
        end = _time(row.get('underTime'))
        if not start or not end or not (start <= now <= end):
            continue
        if best is None or int(row.get('id') or 0) > int(best.get('id') or 0):
            best = row
    return best


def _time(raw):
    try:
        return datetime.strptime(str(raw), '%Y/%m/%d-%H:%M:%S').replace(tzinfo=ZONE)
    except (TypeError, ValueError):
        return None


def _rewards_text(activity_id):
    """本期 5 天奖励一览（读不到配置时返回空串，不影响领取）。"""
    rows = []
    for node in table('LandingRewardOther').values():
        if not isinstance(node, dict) or int(node.get('activityId') or 0) != activity_id:
            continue
        try:
            rows.append((int(node.get('id') or 0), node))
        except (TypeError, ValueError):
            continue
    if not rows:
        return ''
    rows.sort()
    parts = []
    for day, node in rows:
        sub_types = str(node.get('subType') or '').replace(';', ',').split(',')
        counts = str(node.get('count') or '').replace(';', ',').split(',')
        items = []
        for prop_id, count in zip(sub_types, counts):
            try:
                items.append('%sx%s' % (reward_name(prop_id.strip()) or prop_id.strip(), count.strip()))
            except Exception:
                continue
        parts.append('第%d天:%s' % (day, '、'.join(items)))
    return '；'.join(parts)


def execute(flow, now=None):
    """发送一次领取请求并核对响应；不重发。"""
    now = now or datetime.now(ZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZONE)
    row = _activity_row(now)
    if row is None:
        print('[感恩节登录礼] 配置表里没有今天在期内的 thank_day 活动；未发送请求', flush=True)
        return {'available': False}
    activity_id = int(row.get('id') or 0)
    text = _rewards_text(activity_id)
    if text:
        print('[感恩节登录礼] %s（id=%s，%s~%s）奖励：%s'
              % (row.get('name'), activity_id, row.get('shelfTime'), row.get('underTime'),
                 text), flush=True)
    before = _ticket(flow)
    reply = flow.request(ROUTE, {})
    if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
        detail = (reply.get('error') or reply.get('code')) if isinstance(reply, dict) else reply
        raise RuntimeError('领取请求失败：%s；只发过一次，未重发' % detail)
    after = _ticket(flow)
    if after != before:
        # 免费领取不该动点券：变化说明服务器对本次请求做了扣费（口径异常），立即报错
        raise RuntimeError('本活动不该花点券，但点券 %s→%s；立即停止，请游戏内核对' % (before, after))
    print('[感恩节登录礼] 点券 %s→%s（未变化，本次为免费领取）' % (before, after), flush=True)
    landing = reply.get('landingReward')
    if not isinstance(landing, dict):
        raise RuntimeError('回复里没有 landingReward 状态（%s）；只发过一次，未重发，请游戏内核对'
                           % sorted(reply.keys()))
    day = int(landing.get('day') or 0)
    give = reply.get('give')
    if isinstance(give, list):
        try:
            from item_labels import give_text as _give_text
            print('[感恩节登录礼] 本次发放：%s' % _give_text(give), flush=True)
        except Exception:
            print('[感恩节登录礼] 本次发放（原始）：%s' % give, flush=True)
    last = landing.get('lastGetTime')
    last_date = None
    if last not in (None, '', 0, '0'):
        try:
            last_date = datetime.fromtimestamp(float(last) / 1000, ZONE).date().isoformat()
        except (ValueError, TypeError, OSError):
            raise RuntimeError('lastGetTime=%s 无法解析；只发过一次，未重发，请游戏内核对' % last)
    today = now.date().isoformat()
    result = {'available': True, 'activity_id': activity_id, 'day': day,
              'last_date': last_date}
    if day >= 5:
        print('[感恩节登录礼] 5 天已全部领完（day=%d），无需再领' % day, flush=True)
        result['state'] = 'done'
    elif last_date == today:
        print('[感恩节登录礼] 已领 %d/5 天（今日已领，含本次请求）；明天再来' % day, flush=True)
        result['state'] = 'claimed'
    else:
        print('[感恩节登录礼] 请求已回复但 day=%d、lastGetTime=%s 不是今天；'
              '服务器未按今天档发放，请游戏内核对（未重发）' % (day, last), flush=True)
        result['state'] = 'uncertain'
    return result


def run(flow, now=None):
    """日常执行入口：窗口关闭时只报不请求。"""
    import activity_availability
    reason = activity_availability.disabled_reason('RUN_THANK_DAY_LOGIN')
    if reason:
        print('[感恩节登录礼] %s；未发送请求' % reason, flush=True)
        return
    execute(flow, now)
