# -*- coding: utf-8 -*-
"""普通黑市查询与购买。

安全约定：
  - 只使用普通黑市路由，不碰 _activity 路由，不自动刷新。
  - 自动模式只买 consume_subType == "spirit" 的商品，绝不花点券。
  - 手动点券购买必须显式传 --allow-ticket（页面会先弹确认）。
  - 每件商品最多发送一次 buyBlackMarket 请求，失败/超时都不自动重试。
  - 购买后重新进入存档并读取 getUserInfo / getBlackMarket，核对货币、
    背包数量与商品状态；核对异常只提示，不再发送请求。
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = Path(__file__).resolve().parents[2]
from runtime_paths import DATA_DIR, config_path
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pypomelo.flow import GameLoginFlow
from pypomelo.endpoints import GATE_IPS as GATES, GATE_PORT as PORT
from pypomelo.login4399 import fetch_game_token
from session import PROTO_CACHE_FILE

import attach

import black_market_data as data
import events
import reply as replies

ACCOUNT_FILE = Path(config_path('account.local.json'))
ACCOUNTS_DIR = Path(DATA_DIR) / 'accounts'
SLOT_MIN, SLOT_MAX = 0, 7
SLOT_GAP_SECONDS = 2


def log(message):
    print(message, flush=True)


_config_logged = False


def log_config_once():
    """每次运行只打一次配置来源：打包后若读到了本机旧配置，这一行能直接看出来。"""
    global _config_logged
    if _config_logged:
        return
    _config_logged = True
    try:
        source = data.config_source()
    except (OSError, ValueError) as exc:
        source = '读取失败：%s' % exc
    log('[黑市] 商品配置：%s' % source)


def _pace_slot(first):
    """多存档操作时，除第一个存档外都先停 2 秒，模拟人手切换。"""
    if not first:
        log('[黑市] 存档之间休眠 %d 秒，模拟人手操作...' % SLOT_GAP_SECONDS)
        time.sleep(SLOT_GAP_SECONDS)
    return False


def emit(kind, payload):
    events.emit('BM_%s' % kind, payload)


def checked(reply, action):
    return replies.expect(reply, action)


def _slot(value):
    slot = int(value)
    if not SLOT_MIN <= slot <= SLOT_MAX:
        raise ValueError('存档槽位须为 0～7')
    return slot


def _account_name(account, fallback='当前账号'):
    name = str((account or {}).get('username') or '').strip()
    return name or fallback


def load_local_account():
    if not ACCOUNT_FILE.is_file():
        return None
    with ACCOUNT_FILE.open(encoding='utf-8') as stream:
        account = json.load(stream)
    if not isinstance(account, dict) or not account.get('uid') or not account.get('cookies'):
        raise ValueError('account.local.json 缺少 uid 或 cookies')
    return account


def load_saved_accounts():
    """返回 [(文件名stem, account)]，跳过损坏文件。"""
    result = []
    if not ACCOUNTS_DIR.is_dir():
        return result
    for path in sorted(ACCOUNTS_DIR.glob('*.json')):
        try:
            with path.open(encoding='utf-8') as stream:
                account = json.load(stream)
            if not isinstance(account, dict) or not account.get('uid') or not account.get('cookies'):
                log('[黑市] 跳过账号文件 %s：缺少 uid 或 cookies' % path.name)
                continue
            result.append((path.stem, account))
        except (OSError, ValueError) as exc:
            log('[黑市] 跳过账号文件 %s：%s' % (path.name, exc))
    return result


def resolve_account(name=None):
    """按显示名查找账号；当前账号优先。返回 (显示名, account)。"""
    local = load_local_account()
    if local is not None:
        local_name = _account_name(local)
        if name in (None, '', 'current', local_name, str(local.get('username') or '')):
            return local_name, local
    for stem, account in load_saved_accounts():
        if name in (stem, str(account.get('username') or '')):
            return stem, account
    if local is not None and name in (None, ''):
        return _account_name(local), local
    raise ValueError('找不到账号：%s' % (name or '当前账号'))


def all_accounts():
    """所有账号 × 各自当前存档。当前账号使用 account.local.json 的槽位。"""
    result = []
    seen = set()
    local = None
    try:
        local = load_local_account()
    except (OSError, ValueError) as exc:
        log('[黑市] 读取当前账号失败：%s' % exc)
    if local is not None:
        name = _account_name(local)
        result.append((name, local, True))
        seen.add((str(local.get('uid')), str(local.get('username') or '')))
    for stem, account in load_saved_accounts():
        key = (str(account.get('uid')), str(account.get('username') or ''))
        if key in seen:
            continue
        seen.add(key)
        result.append((stem, account, False))
    return result


def connect_account(account):
    cookies = account.get('cookies') or {}
    for key in ('Pauth', 'Uauth', 'Xauth', 'USESSIONID'):
        if not cookies.get(key):
            raise ValueError('账号 Cookie 缺少 ' + key)
    flow = attach.resident_flow(account['uid'])
    if flow is not None:
        print('[*] 复用已挂连接', flush=True)
        return flow, read_user(flow)
    token = fetch_game_token(account['uid'], account['username'], cookies)
    flow = GameLoginFlow(uid=account['uid'], token=token,
                         proto_cache_path=PROTO_CACHE_FILE)
    last = None
    for gate in GATES:
        try:
            host, port = flow.query_entry(gate, PORT)
            checked(flow.auth(host, port), '游戏服认证')
            user = read_user(flow)
            return flow, user
        except Exception as exc:
            last = exc
            flow.disconnect()
            flow = GameLoginFlow(uid=account['uid'], token=token,
                                 proto_cache_path=PROTO_CACHE_FILE)
    raise RuntimeError('登录游戏服失败：%s' % last)


def read_user(flow):
    reply = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取账号资料')
    user = reply.get('user') or reply
    if not isinstance(user, dict) or not user.get('uid'):
        raise RuntimeError('账号资料缺少 uid')
    return user


def records_map(user):
    result = {}
    for rec in (user or {}).get('records') or []:
        if not isinstance(rec, dict):
            continue
        try:
            index = int(rec.get('index'))
        except (TypeError, ValueError):
            continue
        result[index] = rec
    return result


def has_role(rec):
    try:
        return int((rec or {}).get('status')) == 1
    except (TypeError, ValueError):
        return False


def role_identity(role):
    if not isinstance(role, dict) or not role.get('name'):
        return None
    return (str(role['name']), str(role.get('level', '')))


def same_role(expected, entered):
    if expected is None or entered is None or expected[0] != entered[0]:
        return False
    return not expected[1] or not entered[1] or expected[1] == entered[1]


def role_text(role):
    if not isinstance(role, dict) or not role.get('name'):
        return ''
    return '%s Lv%s' % (role['name'], role.get('level', '?'))


def records_text(rec):
    parts = [text for text in (role_text(rec.get('p1')), role_text(rec.get('p2'))) if text]
    return ' / '.join(parts) or '无角色'


def enter_verified(flow, slot, records):
    """进入存档并核对槽位身份；不一致时抛错，避免操作错存档。"""
    _slot(slot)
    reply = checked(flow.request('connector.entryHandler.entry',
                                 {'index': slot, 'userAgent': flow.user_agent}),
                    '进入存档槽位 %d' % slot)
    info = reply.get('info')
    if not isinstance(info, dict) or not info.get('uid'):
        raise RuntimeError('存档槽位 %d 未创建或缺少角色资料' % slot)
    rec = records.get(slot)
    if not rec:
        raise RuntimeError('[存档校验] 存档列表缺少槽位 %d，已停止' % slot)
    if not has_role(rec):
        raise RuntimeError('[存档校验] 槽位 %d 状态不是“有角色”(status=%s)，已停止'
                           % (slot, rec.get('status')))
    expected_ids = {role_identity(rec.get('p1')), role_identity(rec.get('p2'))} - {None}
    entered_ids = {role_identity(info.get('p1')), role_identity(info.get('p2'))} - {None}
    if expected_ids and entered_ids:
        if not any(same_role(want, got) for want in expected_ids for got in entered_ids):
            raise RuntimeError('[存档校验] 槽位 %d 身份不一致：期望 %s，实际 %s，已停止'
                               % (slot, records_text(rec),
                                  ' / '.join('%s Lv%s' % row for row in sorted(entered_ids))))
        log('[黑市] [存档校验] 槽位 %d 角色一致：%s' % (slot, records_text(rec)))
        return info
    expected_names = {str(rec.get('p1', {}).get('name') or ''),
                      str(rec.get('p2', {}).get('name') or '')} - {''}
    entered_name = str(info.get('name') or '')
    if expected_names and entered_name and entered_name in expected_names:
        log('[黑市] [存档校验] 槽位 %d 存档名 %s 与列表一致（缺少等级，仅按名字核对）'
            % (slot, entered_name))
        return info
    raise RuntimeError('[存档校验] 槽位 %d 缺少可比对角色信息，无法确认存档，已停止' % slot)


def inventory(info):
    """按物品 id 汇总背包数量，兼容 dict/list 两种背包结构。"""
    result = {}

    def walk(bag):
        if isinstance(bag, dict):
            for key, value in bag.items():
                if isinstance(value, dict) and ('id' in value or 'count' in value):
                    prop_id = value.get('id', key)
                    count = value.get('count', 1)
                    if isinstance(count, (int, float)):
                        result[str(prop_id)] = result.get(str(prop_id), 0) + count
                else:
                    walk(value)
        elif isinstance(bag, list):
            for value in bag:
                if isinstance(value, dict):
                    prop_id = value.get('id')
                    count = value.get('count', 1)
                    if prop_id is not None and isinstance(count, (int, float)):
                        result[str(prop_id)] = result.get(str(prop_id), 0) + count
                    elif isinstance(value, (dict, list)):
                        walk(value)

    walk((info or {}).get('bag') or {})
    return result


def get_state(flow):
    reply = flow.request(data.GET_ROUTE, {})
    return data.parse_state(reply), reply


def _target(account_name, account, slot, rec, info, user, state):
    wallet = data.wallet_from_info(info, user)
    roles = [text for text in (role_text(info.get('p1')), role_text(info.get('p2')))
             if text]
    target = {
        'account': account_name,
        'uid': str(account.get('uid') or ''),
        'slot': int(slot),
        'roles': roles,
        'role': ' / '.join(roles) or rec.get('name') or '',
        'spirit': wallet['spirit'],
        'ticket': wallet['ticket'],
        'ticketSource': wallet['ticketSource'],
        'ok': True,
        'error': None,
        'items': state['items'],
        'spiritItems': [item['shopId'] for item in state['spiritItems']],
        'ticketItems': [item['shopId'] for item in state['ticketItems']],
        'hasSpirit': bool(data.available(state['spiritItems'])),
        'scannedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    return target


def error_target(account_name, slot, message):
    return {
        'account': account_name, 'uid': '', 'slot': int(slot), 'roles': [], 'role': '',
        'spirit': None, 'ticket': None, 'ticketSource': None, 'ok': False,
        'error': str(message), 'items': [], 'spiritItems': [], 'ticketItems': [],
        'hasSpirit': False, 'scannedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }


def log_target(target):
    title = '账号 %s｜槽位 %d%s' % (
        target['account'], target['slot'],
        ('｜' + target['role']) if target.get('role') else '')
    if not target.get('ok'):
        log('[黑市] %s 读取失败：%s' % (title, target.get('error') or '未知错误'))
        return
    ticket_note = '（角色 pointTicket）' if target.get('ticketSource') == 'role.pointTicket' \
        else ('（账号 ticket）' if target.get('ticketSource') == 'user.ticket' else '')
    log('[黑市] %s' % title)
    log('[黑市]   余额：灵魂 %s｜点券 %s%s' % (
        target.get('spirit'), target.get('ticket'), ticket_note))
    if not target['items']:
        log('[黑市]   服务器未返回商品')
    for index, item in enumerate(target['items']):
        state = '可购买' if item.get('available') else '已购买/售出'
        if not item.get('known'):
            log('[黑市]   %d. 未知商品 shopId=%s（配置缺失，禁止购买）｜%s'
                % (index + 1, item.get('shopId'), state))
            continue
        content = item['sell']['count'] if item.get('sell') else '?'
        log('[黑市]   %d. [%s] %s｜%s×%s｜%s %s｜%s' % (
            index + 1, item['currencyName'], item['name'], item['name'], content,
            item['currencyName'], item.get('price'), state))
    spirit_ready = data.available([item for item in target['items']
                                   if item.get('currency') == 'spirit'])
    if spirit_ready:
        log('[黑市]   可买灵魂商品：' + '、'.join(
            '%s（%s %s）' % (item['name'], item['currencyName'], item.get('price'))
            for item in spirit_ready))
    else:
        log('[黑市]   当前没有可购买的灵魂商品')


def _scope_label(scope):
    return {'current': '当前存档', 'account': '当前账号所有存档',
            'all': '所有账号当前存档', 'target': '指定存档'}.get(scope, scope)


def resolve_plans(scope, slot=None, account_name=None):
    """返回 [{'name', 'account', 'slots': [int] 或 None, 'all_slots': bool}]。"""
    if scope == 'all':
        accounts = all_accounts()
        if not accounts:
            raise RuntimeError('accounts 目录和 account.local.json 都没有可用账号')
        plans = []
        for name, account, is_local in accounts:
            plans.append({'name': name, 'account': account,
                          'slot': _slot(account.get('record_index', 0)),
                          'all_slots': False, 'local': is_local})
        return plans
    name, account = resolve_account(account_name if scope == 'target' else None)
    if scope == 'account':
        return [{'name': name, 'account': account, 'slot': None,
                 'all_slots': True, 'local': name == _account_name(account)}]
    chosen = _slot(slot if slot is not None else account.get('record_index', 0))
    return [{'name': name, 'account': account, 'slot': chosen,
             'all_slots': False, 'local': name == _account_name(account)}]


def scan_plans(plans, target_slots=None):
    """逐账号登录、逐存档读取；单个存档失败不影响其他存档。"""
    targets = []
    first_slot = True
    for plan in plans:
        flow = None
        try:
            log('[黑市] 登录账号 %s（uid=%s）...' % (plan['name'], plan['account'].get('uid')))
            flow, user = connect_account(plan['account'])
            records = records_map(user)
            if plan['all_slots']:
                slots = sorted(index for index, rec in records.items() if has_role(rec))
                if not slots:
                    log('[黑市] 账号 %s 没有有角色的存档槽' % plan['name'])
                    targets.append(error_target(plan['name'], plan.get('slot') or 0,
                                                '该账号没有有角色的存档槽'))
                    continue
                log('[黑市] 账号 %s 有角色存档槽：%s'
                    % (plan['name'], '、'.join(str(index) for index in slots)))
            else:
                slots = [plan['slot']]
            for slot in slots:
                first_slot = _pace_slot(first_slot)
                try:
                    info = enter_verified(flow, slot, records)
                    state, _reply = get_state(flow)
                    target = _target(plan['name'], plan['account'], slot,
                                     records.get(slot) or {}, info, user, state)
                    targets.append(target)
                    log_target(target)
                except Exception as exc:
                    log('[黑市] 账号 %s 槽位 %d 失败：%s' % (plan['name'], slot, exc))
                    targets.append(error_target(plan['name'], slot, exc))
        except Exception as exc:
            log('[黑市] 账号 %s 登录/读取失败：%s' % (plan['name'], exc))
            targets.append(error_target(plan['name'], plan.get('slot') or 0, exc))
        finally:
            if flow is not None:
                try:
                    flow.disconnect()
                except Exception:
                    pass
    return targets


def build_scan_payload(scope, targets):
    """把已读到的 targets 组装成页面用的扫描结果。"""
    ok = any(target.get('ok') for target in targets)
    return {
        'ok': ok,
        'scope': scope,
        'scopeLabel': _scope_label(scope),
        'generated': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'refreshHours': data.refresh_hours(),
        'nextRefresh': data.next_refresh().strftime('%Y-%m-%d %H:%M:%S'),
        'stalls': data.stall_layout(),
        'targets': targets,
        'error': None if ok else '没有读取到任何存档',
    }


def scan_current(flow, info, account_name, account, slot):
    """在已进档的连接上只读一次黑市；供界面载入存档时预取，形状与 scan() 一致。

    这里不重新进档，所以沿用调用方刚读到的 info；余额取 info 里的角色字段，
    点券缺失时才没有 user 可回退，target 会写明 ticketSource。
    """
    state, _reply = get_state(flow)
    target = _target(account_name, account, slot, {}, info, {}, state)
    return build_scan_payload('current', [target])


def scan(scope='current', slot=None, account_name=None):
    log('[黑市] 开始加载：%s；%s' % (_scope_label(scope), data.refresh_text()))
    log_config_once()
    plans = resolve_plans(scope, slot, account_name)
    targets = scan_plans(plans)
    payload = build_scan_payload(scope, targets)
    ok = [target for target in targets if target.get('ok')]
    with_spirit = [target for target in ok if target.get('hasSpirit')]
    log('[黑市] 加载完成：%d 个存档成功，%d 个失败；%d 个存档有可买灵魂商品'
        % (len(ok), len(targets) - len(ok), len(with_spirit)))
    emit('SCAN', payload)
    return payload


def _find_item(state, shop_id):
    for item in state.get('items') or []:
        if int(item.get('shopId')) == int(shop_id):
            return item
    return None


def _coin_breakdown(reply, key):
    """回包里按币种汇总 {spirit: 24000, ticket: 40} 这类扣费。"""
    result = {}
    rows = reply.get(key) if isinstance(reply, dict) else None
    for row in rows or []:
        if not isinstance(row, dict) or row.get('type') != 'coin':
            continue
        sub = str(row.get('subType'))
        try:
            result[sub] = result.get(sub, 0) + int(row.get('count'))
        except (TypeError, ValueError):
            continue
    return result


def _coin_count(reply, key, currency):
    return _coin_breakdown(reply, key).get(currency, 0)


def _give_counts(reply):
    result = {}
    for row in (reply.get('give') if isinstance(reply, dict) else None) or []:
        if not isinstance(row, dict):
            continue
        if row.get('type') == 'coin':
            continue
        prop_id = row.get('subType', row.get('id'))
        if prop_id is None:
            continue
        try:
            result[str(prop_id)] = result.get(str(prop_id), 0) + int(row.get('count', 1))
        except (TypeError, ValueError):
            continue
    return result


def purchase(flow, slot, records, state, item, info, user, allow_ticket):
    """购买一件商品；最多发送一次请求。返回最新状态与核对结果。"""
    shop_id = item.get('shopId')
    if not item.get('known'):
        raise RuntimeError('商品 %s 配置缺失，已停止' % shop_id)
    if not item.get('available'):
        raise RuntimeError('商品 %s 当前不可购买（num=%s）' % (shop_id, item.get('num')))
    currency = item.get('currency')
    price = item.get('price')
    if currency not in ('spirit', 'ticket'):
        raise RuntimeError('商品 %s 的货币类型不支持：%s' % (shop_id, currency))
    if price is None or price < 0:
        raise RuntimeError('商品 %s 价格配置无效' % shop_id)
    sell = item.get('sell') or {}
    if not sell.get('id') or not sell.get('count'):
        raise RuntimeError('商品 %s 的售卖内容配置缺失' % shop_id)
    if currency == 'ticket' and not allow_ticket:
        raise RuntimeError('点券商品需要显式确认（--allow-ticket），已停止')
    wallet_before = data.wallet_from_info(info, user)
    balance = wallet_before['spirit'] if currency == 'spirit' else wallet_before['ticket']
    if balance is None:
        raise RuntimeError('服务器资料缺少%s余额，已停止'
                           % ('灵魂' if currency == 'spirit' else '点券'))
    if balance < price:
        raise RuntimeError('%s不足：需要 %s，当前 %s，已停止'
                           % (item['currencyName'], price, balance))
    bag_before = inventory(info)
    log('[黑市] 购买 %s %s：%s %s（余额 %s）→ 发送一次请求'
        % (shop_id, item['name'], item['currencyName'], price, balance))
    try:
        reply = flow.request(data.BUY_ROUTE, {'shopId': int(shop_id)})
    except Exception as exc:
        log('[!] 商品 %s 购买请求异常：%s；结果未知，未重试，请手动核对' % (shop_id, exc))
        raise RuntimeError('购买请求异常，结果未知，未重试') from exc
    if not isinstance(reply, dict) or reply.get('code', 200) != 200 or reply.get('error'):
        detail = reply.get('error') if isinstance(reply, dict) else reply
        if isinstance(reply, dict) and detail is None:
            detail = reply.get('code')
        log('[!] 商品 %s 购买被服务器拒绝：%s；未重试' % (shop_id, detail))
        raise RuntimeError('购买失败：%s' % detail)
    consume_rows = _coin_breakdown(reply, 'consume')
    consume = consume_rows.get(currency, 0)
    give = _give_counts(reply)
    log('[黑市] 服务器回包：consume %s；give=%s'
        % (('、'.join('%s=%s' % (data.CURRENCY_NAMES.get(sub, sub), count)
                      for sub, count in sorted(consume_rows.items()))
            if consume_rows else '未下发'), give or '未下发'))

    fresh_info = enter_verified(flow, slot, records)
    fresh_user = read_user(flow)
    fresh_state, _fresh_reply = get_state(flow)
    wallet_after = data.wallet_from_info(fresh_info, fresh_user)
    after_balance = wallet_after['spirit'] if currency == 'spirit' \
        else wallet_after['ticket']
    # 自动购买只该扣一种货币；点券被顺手扣掉也要当场报出来
    other = 'ticket' if currency == 'spirit' else 'spirit'
    other_name = '点券' if other == 'ticket' else '灵魂'
    other_before = wallet_before.get(other)
    other_after = wallet_after.get(other)
    problems = []
    delta = None if balance is None or after_balance is None else after_balance - balance
    if delta != -price:
        problems.append('%s变化异常：%s→%s（期望 -%s）'
                        % (item['currencyName'], balance, after_balance, price))
    if consume and consume != price:
        problems.append('回包扣除 %s 与价格 %s 不一致' % (consume, price))
    unexpected = {sub: count for sub, count in consume_rows.items()
                  if sub != currency and count}
    if unexpected:
        problems.append('回包出现意外扣费：' + '、'.join(
            '%s %s' % (data.CURRENCY_NAMES.get(sub, sub), count)
            for sub, count in sorted(unexpected.items())))
    if other_before is not None and other_after is not None and other_after != other_before:
        problems.append('%s被意外扣除：%s→%s（本次只应扣%s）'
                        % (other_name, other_before, other_after, item['currencyName']))
    bag_after = inventory(fresh_info)
    actual = int(bag_after.get(str(sell['id']), 0) - bag_before.get(str(sell['id']), 0))
    if actual < int(sell['count']):
        problems.append('背包物品 %s 增加 %s，期望 +%s'
                        % (sell['id'], actual, sell['count']))
    if give and give.get(str(sell['id']), 0) < int(sell['count']):
        problems.append('回包 give 中 %s 数量不足' % sell['id'])
    fresh_item = _find_item(fresh_state, shop_id)
    if fresh_item is None:
        problems.append('刷新后未再返回该商品，无法确认状态')
    elif fresh_item.get('available'):
        problems.append('刷新后商品仍显示可购买')
    if problems:
        log('[!] 购买核对异常（不重试）：' + '；'.join(problems))
    else:
        other_note = ''
        if other_before is not None and other_after is not None:
            other_note = '；%s %s 未动' % (other_name, other_after)
        log('[黑市] 购买核对通过：%s %s→%s%s；物品 %s +%s；商品状态已售出'
            % (item['currencyName'], balance, after_balance, other_note,
               sell['id'], actual))
    return {
        'shopId': int(shop_id), 'name': item['name'], 'currency': currency,
        'price': price, 'sent': True, 'verified': not problems,
        'balanceBefore': balance, 'balanceAfter': after_balance,
        'itemBefore': bag_before.get(str(sell['id']), 0),
        'itemAfter': bag_after.get(str(sell['id']), 0),
        'consume': consume, 'give': give, 'problems': problems,
        'info': fresh_info, 'user': fresh_user, 'state': fresh_state,
    }


def _buy_candidates(state, currency):
    return [item for item in state.get('items') or []
            if item.get('known') and item.get('currency') == currency
            and item.get('available')]


def buy_spirit_target(flow, user, records, slot, account_name, account):
    info = enter_verified(flow, slot, records)
    state, _reply = get_state(flow)
    target = _target(account_name, account, slot, records.get(slot) or {}, info, user, state)
    log_target(target)
    candidates = _buy_candidates(state, 'spirit')
    if not candidates:
        log('[黑市] 槽位 %d 没有可购买的灵魂商品，跳过' % slot)
        return target, [], 0
    purchases = []
    skipped = 0
    latest_info, latest_user, latest_state = info, user, state
    for candidate in candidates:
        # 每次购买前都用上一件核对后的最新状态重新确认
        current = _find_item(latest_state, candidate['shopId'])
        if current is None or not current.get('available'):
            log('[黑市] 商品 %s 已不可购买，跳过' % candidate['shopId'])
            skipped += 1
            continue
        balance = data.wallet_from_info(latest_info, latest_user)['spirit']
        if balance is None or balance < (current.get('price') or 0):
            log('[黑市] 灵魂不足（当前 %s，需要 %s），跳过 %s'
                % (balance, current.get('price'), current['name']))
            skipped += 1
            continue
        try:
            result = purchase(flow, slot, records, latest_state, current,
                              latest_info, latest_user, allow_ticket=False)
        except Exception as exc:
            log('[黑市] 商品 %s 购买停止：%s' % (candidate['shopId'], exc))
            purchases.append({'shopId': candidate['shopId'], 'name': candidate['name'],
                              'sent': False, 'error': str(exc)})
            break
        purchases.append({key: value for key, value in result.items()
                          if key not in ('info', 'user', 'state')})
        latest_info, latest_user, latest_state = \
            result['info'], result['user'], result['state']
        if not result['verified']:
            log('[黑市] 核对未通过，停止本存档后续购买（不重试）')
            break
    latest_target = _target(account_name, account, slot, records.get(slot) or {},
                            latest_info, latest_user, latest_state)
    return latest_target, purchases, skipped


def buy_spirit(scope='current', slot=None, account_name=None):
    log('[黑市] 自动购买灵魂商品：%s；只买灵魂，不花点券，不刷新'
        % _scope_label(scope))
    log_config_once()
    plans = resolve_plans(scope, slot, account_name)
    purchased = 0
    failed = 0
    skipped = 0
    ran = 0
    first_slot = True
    for plan in plans:
        flow = None
        try:
            flow, user = connect_account(plan['account'])
            records = records_map(user)
            slots = sorted(index for index, rec in records.items()
                           if has_role(rec)) if plan['all_slots'] else [plan['slot']]
            for target_slot in slots:
                first_slot = _pace_slot(first_slot)
                try:
                    target, rows, slot_skipped = buy_spirit_target(
                        flow, user, records, target_slot, plan['name'], plan['account'])
                    ran += 1
                    purchased += sum(1 for row in rows if row.get('verified'))
                    failed += sum(1 for row in rows if not row.get('verified'))
                    skipped += slot_skipped
                    payload = {'scope': scope, 'account': plan['name'],
                               'slot': target_slot, 'target': target, 'purchases': rows}
                    emit('TARGET', payload)
                except Exception as exc:
                    log('[黑市] 账号 %s 槽位 %s 自动购买失败：%s'
                        % (plan['name'], target_slot, exc))
                    failed += 1
        except Exception as exc:
            log('[黑市] 账号 %s 登录/读取失败：%s' % (plan['name'], exc))
            failed += 1
        finally:
            if flow is not None:
                try:
                    flow.disconnect()
                except Exception:
                    pass
    log('[黑市] 自动购买完成：处理 %d 个存档，成功 %d 件，失败 %d 件，跳过 %d 件'
        % (ran, purchased, failed, skipped))
    return purchased, failed


def buy_shop(account_name, slot, shop_id, allow_ticket=False):
    log('[黑市] 手动购买 shopId=%s；%s' % (shop_id, data.refresh_text()))
    log_config_once()
    plan = resolve_plans('target', slot, account_name)[0]
    flow = None
    try:
        flow, user = connect_account(plan['account'])
        records = records_map(user)
        info = enter_verified(flow, plan['slot'], records)
        state, _reply = get_state(flow)
        item = _find_item(state, shop_id)
        if item is None:
            raise RuntimeError('服务器当前未返回商品 %s' % shop_id)
        result = purchase(flow, plan['slot'], records, state, item, info, user,
                          allow_ticket=allow_ticket)
        target = _target(plan['name'], plan['account'], plan['slot'],
                         records.get(plan['slot']) or {}, result['info'],
                         result['user'], result['state'])
        payload = {'scope': 'target', 'account': plan['name'], 'slot': plan['slot'],
                   'target': target,
                   'purchases': [{key: value for key, value in result.items()
                                  if key not in ('info', 'user', 'state')}]}
        emit('TARGET', payload)
        log('[黑市] 手动购买%s' % ('完成' if result['verified'] else '已发送但核对异常，请查看上方日志'))
        return 0 if result['verified'] else 1
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass


def buy_spirit_for_current(flow, slot, user=None):
    """日常任务入口：复用已登录的 flow，只买当前存档的灵魂商品。"""
    log_config_once()
    user = user or read_user(flow)
    records = records_map(user)
    info = enter_verified(flow, slot, records)
    state, _reply = get_state(flow)
    target = _target('当前账号', {'uid': user.get('uid')}, slot,
                     records.get(slot) or {}, info, user, state)
    log_target(target)
    candidates = _buy_candidates(state, 'spirit')
    if not candidates:
        return {'purchased': 0, 'failed': 0, 'skipped': 0}
    purchases = []
    latest_info, latest_user, latest_state = info, user, state
    skipped = 0
    for candidate in candidates:
        current = _find_item(latest_state, candidate['shopId'])
        if current is None or not current.get('available'):
            skipped += 1
            continue
        balance = data.wallet_from_info(latest_info, latest_user)['spirit']
        if balance is None or balance < (current.get('price') or 0):
            log('[黑市] 灵魂不足（当前 %s，需要 %s），跳过 %s'
                % (balance, current.get('price'), current['name']))
            skipped += 1
            continue
        try:
            result = purchase(flow, slot, records, latest_state, current,
                              latest_info, latest_user, allow_ticket=False)
        except Exception as exc:
            log('[黑市] 灵魂商品购买停止：%s' % exc)
            return {'purchased': sum(1 for row in purchases if row.get('verified')),
                    'failed': 1, 'skipped': skipped}
        purchases.append(result)
        latest_info, latest_user, latest_state = \
            result['info'], result['user'], result['state']
        if not result['verified']:
            break
    return {'purchased': sum(1 for row in purchases if row.get('verified')),
            'failed': sum(1 for row in purchases if not row.get('verified')),
            'skipped': skipped}


def main():
    parser = argparse.ArgumentParser(description='普通黑市查询/购买（不自动刷新）')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--scan', action='store_true', help='只读加载黑市信息')
    action.add_argument('--buy-spirit', action='store_true',
                        help='自动购买范围内所有可买灵魂商品')
    action.add_argument('--buy-shop', type=int, help='手动购买指定 shopId（需要 target 范围）')
    parser.add_argument('--scope', choices=['current', 'account', 'all', 'target'],
                        default='current')
    parser.add_argument('--slot', type=int, default=None)
    parser.add_argument('--account', default=None, help='账号显示名/文件名')
    parser.add_argument('--allow-ticket', action='store_true',
                        help='允许手动购买点券商品；必须由页面确认后传入')
    parser.add_argument('--json-out', default=None)
    args = parser.parse_args()
    if args.scope == 'target' and args.buy_shop is None:
        parser.error('--scope target 只用于 --buy-shop')
    try:
        if args.scan:
            payload = scan(args.scope, args.slot, args.account)
            if args.json_out:
                Path(args.json_out).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
            return 0 if payload.get('ok') else 1
        if args.buy_spirit:
            _purchased, failed = buy_spirit(args.scope, args.slot, args.account)
            return 0 if failed == 0 else 1
        if args.buy_shop is not None:
            return buy_shop(args.account, args.slot, args.buy_shop, args.allow_ticket)
    except Exception as exc:
        log('[黑市] 执行失败：%s' % exc)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
