# -*- coding: utf-8 -*-
"""15天登录领奖（「登录15天领好礼」，Activity posName=landingReward15）。

路由（4.78 客户端 modules/landingReward15/model/LR15Proxy.as）：
- 一键领取：scene.activityHandler.getSummerLoginRewards，参数 {}，服务器按可领天数发放
- 单天领取：scene.activityHandler.getSummerLoginReward，参数 {id: LandingReward15 配置行id}
- 激活高级档：scene.activityHandler.openSummerHighLvLogin，参数 {}，扣 open_ticket 点券
  ——本模块不调用：不自动花点券激活高级档；高级奖励只在游戏内已激活时随一键领取

状态来自进档 info.summerLogin[activityId]：days 已登录天数、zhizun 高级档是否激活、
endTime 结束时间戳、totalReward 配置行id->已领标记（0=未领）。
只发一次一键领取；领取后重新进档核对 totalReward 变化，不自动重发。
"""
import json
import os
import sys

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from datetime import datetime, timezone, timedelta

from game_config import table
from item_labels import reward_name, give_text

ZONE = timezone(timedelta(hours=8))
CLAIM_ALL = 'scene.activityHandler.getSummerLoginRewards'
CLAIM_ONE = 'scene.activityHandler.getSummerLoginReward'
EXALT_ROUTE = 'scene.activityHandler.openSummerHighLvLogin'
# 调试开关：开启后把服务器 summerLogin 状态与领奖回复原样打到日志，方便和游戏内面板核对。
RAW_DUMP = False


def _helper():
    rows = table('LandingReward15Helper')
    row = rows.get('1')
    if not isinstance(row, dict):
        for candidate in rows.values():
            if isinstance(candidate, dict):
                row = candidate
                break
    if not isinstance(row, dict):
        raise RuntimeError('读不到 LandingReward15Helper 配置表')
    return row


def _reward_rows():
    rows = table('LandingReward15')
    out = {}
    for key, node in rows.items():
        if not isinstance(node, dict):
            continue
        try:
            out[int(key)] = {
                'id': int(key),
                'day': int(node.get('day') or 0),
                'levelType': int(node.get('levelType') or 1),
                'subType': str(node.get('subType') or ''),
                'count': int(node.get('count') or 0),
            }
        except (TypeError, ValueError):
            continue
    return out


def _read_state(info, helper):
    summer = info.get('summerLogin') if isinstance(info, dict) else None
    if not isinstance(summer, dict) or not summer:
        return None, '服务器未下发15天登录状态（活动未开放或已结束）'
    aid = helper.get('activityId')
    if aid is None:
        return None, 'LandingReward15Helper 缺少 activityId'
    state = summer.get(str(aid))
    if not isinstance(state, dict):
        try:
            state = summer.get(int(aid))
        except (TypeError, ValueError):
            state = None
    if not isinstance(state, dict):
        return None, 'summerLogin 里没有 activityId=%s 的本期状态' % aid
    return state, ''


def _parse(state):
    try:
        days = int(state.get('days') or 0)
    except (TypeError, ValueError):
        days = 0
    zhizun = bool(state.get('zhizun'))
    claimed = {}
    reward = state.get('totalReward')
    if isinstance(reward, dict):
        for key, value in reward.items():
            try:
                claimed[int(key)] = int(value or 0) != 0
            except (TypeError, ValueError):
                continue
    end_time = state.get('endTime')
    end_text, end_dt = '', None
    if end_time not in (None, '', 0, '0'):
        try:
            end_dt = datetime.fromtimestamp(float(end_time) / 1000, ZONE)
            end_text = end_dt.strftime('%Y-%m-%d')
        except (ValueError, TypeError, OSError):
            end_text = str(end_time)
    return days, zhizun, claimed, end_text, end_dt


def _now_at(now=None):
    value = now or datetime.now(ZONE)
    if value.tzinfo is None:
        return value.replace(tzinfo=ZONE)
    return value.astimezone(ZONE)


def state_window(info, now=None):
    """服务器实况窗口：summerLogin[2042] 已下发时按 endTime 判 open/expired；未下发返回 None。

    调用方规则：有下发用服务器的，没下发回落活动配置包窗口。
    """
    try:
        helper = _helper()
        state, _reason = _read_state(info, helper)
    except RuntimeError:
        return None
    if state is None:
        return None
    _days, _zhizun, _claimed, end_text, end_dt = _parse(state)
    if end_dt is None:
        return None
    return {'state': 'expired' if _now_at(now) > end_dt else 'open', 'end': end_text}


def status(info, now=None):
    try:
        helper = _helper()
        rows = _reward_rows()
    except RuntimeError as exc:
        return {'available': False, 'reason': str(exc)}
    state, reason = _read_state(info, helper)
    if state is None:
        return {'available': False, 'reason': reason}
    days, zhizun, claimed, end_text, end_dt = _parse(state)
    if end_dt is not None and _now_at(now) > end_dt:
        return {'available': False,
                'reason': '本期已结束（服务器截止%s）' % end_text}
    if not rows:
        return {'available': False, 'reason': 'LandingReward15 配置表为空'}
    claimable, high_locked, done = [], [], []
    for row in sorted(rows.values(), key=lambda r: (r['day'], r['levelType'])):
        if row['day'] > days:
            continue
        if claimed.get(row['id']):
            done.append(row)
        elif row['levelType'] == 2 and not zhizun:
            high_locked.append(row)
        else:
            claimable.append(row)
    return {'available': True, 'helper': helper, 'rows': rows,
            'days': days, 'total_days': int(helper.get('day') or 15),
            'zhizun': zhizun, 'claimed': claimed, 'end_text': end_text,
            'claimable': claimable, 'high_locked': high_locked, 'done': done,
            'open_ticket': helper.get('open_ticket')}


def _row_text(row):
    return '第%d天 %s×%s' % (row['day'], reward_name(row['subType']), row['count'])


def _dump_state(info):
    summer = info.get('summerLogin') if isinstance(info, dict) else None
    print('[15天登录] summerLogin 原样：' + json.dumps(summer, ensure_ascii=False), flush=True)


def print_status(state):
    if not state.get('available'):
        print('[15天登录] %s；未发送领奖请求'
              % state.get('reason', '无法读取活动状态'), flush=True)
        return
    end = ('，%s结束' % state['end_text']) if state.get('end_text') else ''
    high = ('已激活' if state['zhizun']
            else '未激活（%s点券，助手不自动激活）' % state['open_ticket'])
    print('[15天登录] 已登录 %d/%d 天%s；已领 %d 项，高级档%s'
          % (state['days'], state['total_days'], end, len(state['done']), high), flush=True)
    if state['claimable']:
        print('[15天登录] 可领取：' + '、'.join(_row_text(r) for r in state['claimable']),
              flush=True)
    if state['high_locked']:
        print('[15天登录] 高级档 %d 项已达标但未激活，暂不可领' % len(state['high_locked']),
              flush=True)


def execute(flow, info, claim=False, refresh=None, now=None):
    before = status(info, now)
    print_status(before)
    if not before.get('available'):
        return {'available': False, 'before': before}
    if RAW_DUMP:
        _dump_state(info)
    if not claim:
        return {'available': True, 'before': before}
    if not before['claimable']:
        print('[15天登录] 没有可领取的天数，未发送领奖请求', flush=True)
        return {'available': True, 'before': before, 'skipped': True}
    reply = flow.request(CLAIM_ALL, {})
    if RAW_DUMP:
        print('[15天登录] 服务器原样回复：' + json.dumps(reply, ensure_ascii=False), flush=True)
    if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
        detail = (reply.get('error') or reply.get('code')) if isinstance(reply, dict) else reply
        print('[15天登录] 领取被拒绝：%s；未重发' % detail, flush=True)
        return {'available': True, 'before': before, 'rejected': str(detail)}
    if refresh is None:
        raise ValueError('领取必须提供状态刷新函数')
    fresh_info = refresh()
    if not isinstance(fresh_info, dict):
        raise RuntimeError('领取已回复，但刷新后读不到存档信息；未重发请求')
    after = status(fresh_info, now)
    if not after.get('available'):
        raise RuntimeError('领取已回复，但刷新后读不到15天登录状态；未重发请求')
    expected = {row['id'] for row in before['claimable']}
    got = {row['id'] for row in after['claimable']}
    newly = expected - got
    if newly:
        print('[15天登录] 核对异常：%s 领取后仍未到账；未重发，请对照游戏内面板'
              % '、'.join(_row_text(before['rows'][i]) for i in sorted(newly)), flush=True)
    gain = [before['rows'][i] for i in sorted(expected) if i not in newly]
    give = give_text(reply.get('give') or []) if isinstance(reply, dict) else ''
    print('[15天登录] 领取成功 %d 项：%s%s'
          % (len(gain),
             '、'.join(_row_text(r) for r in gain) or '无',
             ('；服务器下发 %s' % give) if give and give != '无' else ''), flush=True)
    return {'available': True, 'before': before, 'after': after, 'reply': reply}
