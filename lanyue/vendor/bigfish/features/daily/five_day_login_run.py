"""旧五日登录：查询服务器状态，或明确点击后领取一次宝券。

入口由 activity_welfare_data.LOGIN_FEATURE_ENABLED 控制；当前服务器返回空状态，界面中已隐藏。
"""

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import activity_welfare_data as data
from runtime_paths import config_path

ROOT = Path(__file__).resolve().parents[2]
ROUTE = 'scene.activityHandler.getRechargeLandingReward'
ZONE = timezone(timedelta(hours=8))


def rewards():
    try:
        values = [row['count'] for row in data.login_rewards()]
    except (OSError, ValueError, KeyError):
        values = list(data.DEFAULT_LOGIN_REWARDS)
    if len(values) != 5:
        raise RuntimeError('五日登录奖励配置不是5天')
    return tuple(values)


def status(info, now=None):
    state = info.get('rechargeLandingReward')
    if not isinstance(state, dict):
        return {'available': False,
                'reason': '服务器未下发五日登录状态（缺少 rechargeLandingReward 字段）'}
    if not state:
        return {'available': False,
                'reason': '服务器返回的五日登录状态为空（活动未开放、已结束，或当前账号未满足开启条件）'}
    if 'day' not in state:
        return {'available': False,
                'reason': '服务器返回的五日登录状态缺少 day 字段'}
    day = int(state.get('day') or 0)
    if not 0 <= day <= 5:
        raise RuntimeError('服务器返回的领取天数异常')
    currency = info.get('baoquan')
    if not isinstance(currency, dict) or 'cnt' not in currency:
        raise RuntimeError('未下发宝券余额，不能核对奖励')
    stamp = state.get('lastGetTime')
    last = None
    if stamp not in (None, '', 0, '0'):
        try:
            last = datetime.fromtimestamp(float(stamp) / 1000, ZONE)
        except (ValueError, TypeError, OSError):
            raise RuntimeError('服务器返回的上次领取时间异常')
    today = now or datetime.now(ZONE)
    if today.tzinfo is None:
        today = today.replace(tzinfo=ZONE)
    else:
        today = today.astimezone(ZONE)
    today = today.date()
    return {'available': True, 'day': day, 'baoquan': int(currency['cnt']),
            'last_date': last.date().isoformat() if last else None,
            'can_claim': day < 5 and (last is None or last.date() < today)}


def print_status(state):
    if not state.get('available'):
        print('[五日登录] %s；未发送领奖请求'
              % state.get('reason', '无法读取活动状态'), flush=True)
        return
    print('[五日登录] 已领取 %d/5 天；宝券 %d；上次领取 %s'
          % (state['day'], state['baoquan'], state['last_date'] or '无'), flush=True)
    print('[五日登录] ' + ('可尝试领取下一天奖励' if state['can_claim']
                          else '今日已领取或五天已领完'), flush=True)


def execute(flow, info, claim=False, refresh=None, now=None):
    before = status(info, now)
    print_status(before)
    if not before.get('available'):
        return {'available': False, 'before': before}
    amounts = rewards()
    print('[五日登录] 奖励配置：' + '、'.join(
        '第%d天%d' % (day, count) for day, count in enumerate(amounts, 1))
        + '；合计%d宝券' % sum(amounts), flush=True)
    if not claim:
        return {'available': True, 'before': before}
    if not before['can_claim']:
        print('[五日登录] 今日已领取或五天已领完，未发送领奖请求', flush=True)
        return {'available': True, 'before': before, 'skipped': True}
    if refresh is None:
        raise ValueError('领取必须提供状态刷新函数')
    wallet = flow.request('connector.roleHandler.getUserInfo', {})
    if (not isinstance(wallet, dict) or wallet.get('code') != 200 or wallet.get('error')
            or (wallet.get('user') or {}).get('ticket') is None):
        raise RuntimeError('无法确认点券余额，未发送领奖请求')
    ticket = wallet['user']['ticket']
    # 只发送一次。响应超时或核对异常时不自动重发，避免重复领奖。
    reply = flow.request(ROUTE, {})
    if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
        detail = (reply.get('error') or reply.get('code')) if isinstance(reply, dict) else reply
        raise RuntimeError('领取失败：' + str(detail))
    after = status(refresh(), now)
    if not after.get('available'):
        raise RuntimeError('领奖已回复，但刷新后读不到五日登录状态；未重发请求')
    latest = flow.request('connector.roleHandler.getUserInfo', {})
    if (not isinstance(latest, dict) or latest.get('code') != 200 or latest.get('error')
            or (latest.get('user') or {}).get('ticket') is None):
        raise RuntimeError('领奖已回复成功，但点券核对失败；未重发请求，请查询状态')
    actual = after['baoquan'] - before['baoquan']
    expected = amounts[before['day']]
    if (after['day'] != before['day'] + 1 or actual != expected
            or latest['user']['ticket'] != ticket):
        raise RuntimeError(
            '领奖核对异常：天数%d→%d，宝券变化%d（期望+%d），点券%s→%s；未自动重领'
            % (before['day'], after['day'], actual, expected, ticket, latest['user']['ticket']))
    print('[五日登录] 第%d天领取成功：宝券 %d→%d（+%d）；点券 %s→%s'
          % (after['day'], before['baoquan'], after['baoquan'], actual,
             ticket, latest['user']['ticket']), flush=True)
    return {'available': True, 'before': before, 'after': after, 'reply': reply}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--claim', action='store_true', help='明确领取今日奖励；默认只查询')
    args = parser.parse_args()
    from teacher_trial import connect, enter
    account = json.loads(Path(config_path('account.local.json')).read_text(encoding='utf-8-sig'))
    slot = int(account.get('record_index', 0))
    flow = None
    try:
        print('[五日登录] 使用工具箱当前账号，存档槽%d' % slot, flush=True)
        flow, info = connect(account, slot)
        execute(flow, info, claim=args.claim, refresh=lambda: enter(flow, slot))
    except Exception as exc:
        print('[五日登录] ' + str(exc) + '；未自动重发领奖请求', flush=True)
        raise
    finally:
        if flow is not None:
            flow.disconnect()


if __name__ == '__main__':
    main()
