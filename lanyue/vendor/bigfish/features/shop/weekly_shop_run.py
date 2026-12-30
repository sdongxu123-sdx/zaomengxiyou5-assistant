"""每周活动商品：查询或执行一次免费领取/灵魂购买，并核对到账。"""
import argparse
import time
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

ACCOUNT_FILE = Path(config_path('account.local.json'))
ZONE = timezone(timedelta(hours=8))
SLOT_GAP_SECONDS = 10
WALLET_KEYS = ('spirit', 'ticket', 'yuanbao', 'baoquan', 'rechargeMoney', 'rechargeMoney2')
SOURCE_LABELS = {'FestivalFree': '节日免费礼包', 'GlobalBuy': '全服限量商城'}
STATE_LABELS = {
    '商品日期在期内': '在期内', '商品日期已过': '已过期',
    '尚未到上架时间': '未上架', '商品无独立期限': '不限期', '日期格式待核对': '日期待核对',
    '配置开放 isOpen=1': '活动开放',
}
WALLET_ORDER = {'spirit': 0, 'ticket': 1, 'yuanbao': 2, 'baoquan': 3,
                'rechargeMoney': 4, 'rechargeMoney2': 5}
# 服务器回复里表示"这一档已经领过/买过"的说法：按跳过处理，不当成脚本异常抛栈
REJECT_HINTS = ('已领取', '已领完', '已购买', '已购完', '已售罄', '已抢完', '已抢光',
                '次数不足', '次数已用', '达到上限', '超过上限', '重复领取', '重复购买')
# 已购次数在存档数据里的位置，顺序与客户端 ShopMallManager.getShopLimitNumById 一致：周→日→终身
BUY_SCOPES = ((('everyWeekSetting', 'shopBuyCount'), '本周已购', 'everyWeekSetting.shopBuyCount'),
              (('everyDaySetting', 'shopBuyCount'), '今日已购', 'everyDaySetting.shopBuyCount'),
              (('shop',), '本期已购', 'shop'))
# 免费礼包的领取记录：顶层 info.actReward[活动id] 为真即已领，客户端 ChuShuView.update 用它把
# 「领取」按钮置灰（ActivityManager.initData → updateActReward，EnterRecordCmd.as:124）；
# 日/周 resetActivityReward 是活动红点用的另一种口径，作为兜底。
CLAIM_SCOPES = ((('actReward',), '活动已领取', '活动无领取记录', 'actReward'),
                (('everyDaySetting', 'resetActivityReward'), '今日已领取', '今日无领取记录',
                 'everyDaySetting.resetActivityReward'),
                (('everyWeekSetting', 'resetActivityReward'), '本周已领取', '本周无领取记录',
                 'everyWeekSetting.resetActivityReward'))


def number_text(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return '{:,}'.format(value)
    if isinstance(value, float):
        if value.is_integer():
            return '{:,}'.format(int(value))
        return '{:,.2f}'.format(value).rstrip('0').rstrip('.')
    return str(value)


def state_text(state):
    if str(state).startswith('配置隐藏'):
        return '活动隐藏'
    return STATE_LABELS.get(state, state)


def state_kind(state):
    text = state_text(state)
    if text in ('在期内', '活动开放'):
        return 'ok'
    return 'dim' if text == '不限期' else 'warn'


def pretty_time(raw):
    if raw in (None, -1, '-1', ''):
        return ''
    text = str(raw)
    for fmt in ('%Y/%m/%d-%H:%M:%S', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(text, fmt).strftime('%Y-%m-%d %H:%M')
        except ValueError:
            pass
    return text


def period_text(product):
    shelf = pretty_time(product.get('shelf'))
    under = pretty_time(product.get('under'))
    if shelf and under:
        return '%s ~ %s' % (shelf, under)
    if under:
        return '截止 %s' % under
    if shelf:
        return '%s 起' % shelf
    return '未配置'


def readable_items(items):
    return ' · '.join('%s ×%s' % (row['name'], number_text(row['count'])) for row in items) or '无'


def readable_costs(costs):
    return ' + '.join('%s ×%s' % (row['name'], number_text(row['count'])) for row in costs) or '免费'


def inventory(info):
    result = {}
    for _tab, items in (info.get('bag') or {}).items():
        if not isinstance(items, dict):
            continue
        for key, item in items.items():
            if not isinstance(item, dict):
                continue
            count = item.get('count', 1)
            if not isinstance(count, (int, float)):
                continue
            prop_id = str(item.get('id', key))
            result[prop_id] = result.get(prop_id, 0) + count
    return result


def snapshot(info, user, product):
    wallet = {}
    for key in WALLET_KEYS:
        for source, values in (('role', info), ('user', user)):
            value = values.get(key)
            if isinstance(value, (int, float)):
                wallet[source + '.' + key] = value
    baoquan = info.get('baoquan')
    if isinstance(baoquan, dict) and 'cnt' in baoquan:
        wallet['role.baoquan.cnt'] = baoquan['cnt']
    stock = inventory(info)
    item_ids = [str(row['id']) for row in product['items']]
    return {
        'wallet': wallet,
        'items': {prop_id: stock.get(prop_id, 0) for prop_id in item_ids},
        'quota': quota_state(info, product),
    }


def differences(before, after, product):
    wallet = []
    for key in sorted(set(before['wallet']) | set(after['wallet'])):
        a, b = before['wallet'].get(key), after['wallet'].get(key)
        if a != b:
            delta = b - a if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
            wallet.append({'field': key, 'before': a, 'after': b, 'delta': delta})
    items = []
    for prop_id in sorted(set(before['items']) | set(after['items'])):
        a, b = before['items'].get(prop_id, 0), after['items'].get(prop_id, 0)
        if a != b:
            items.append({'id': prop_id, 'before': a, 'after': b, 'delta': b - a})
    expected = {'items': {str(row['id']): row['count'] for row in product['items']},
                'costs': {str(row['id']): row['count'] for row in product['costs']}}
    return {'wallet': wallet, 'items': items, 'expected': expected,
            'quota_before': before['quota'], 'quota_after': after['quota']}


def limit_text(value):
    if value in (None, -1, '-1', ''):
        return '未配置'
    text = str(value)
    return text + ' 次' if text.isdigit() else text


def limit_phrase(product):
    text = limit_text(product.get('limit'))
    double = product.get('limit_double')
    if double not in (None, -1, '-1', '') and str(double) != str(product.get('limit')):
        text += '（双人存档 %s）' % limit_text(double)
    return text


def count_value(row):
    """计数字段可能是数字、布尔，或 {buyCount: n}；取不到返回 None。"""
    if isinstance(row, dict):
        row = row.get('buyCount', row.get('count'))
    if isinstance(row, bool):
        return int(row)
    if isinstance(row, (int, float)):
        return int(row)
    if isinstance(row, str) and row.lstrip('-').isdigit():
        return int(row)
    return None


def purchase_limit(product, info):
    """按客户端规则取限购次数：存档有第二个角色时用双人档，否则用单人档。"""
    base = count_value(product.get('limit'))
    double = count_value(product.get('limit_double'))
    if base is not None and base <= 0:
        base = None
    # 与存档列表口径一致：p2 有名字才算真有第二个角色（空壳 p2 不算）
    second = info.get('p2')
    has_p2 = isinstance(second, dict) and bool(second.get('name'))
    if has_p2 and double:
        return double, '双人存档'
    if double and base is not None and double != base:
        return base, '单角色存档'
    return base, ''


def quota_table(info, path):
    node = info
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node if isinstance(node, dict) else None


def truthy(value):
    """客户端用 if(actReward[id]) 判已领，服务器可能下发 1 / true / 非空对象；这里同口径。"""
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip() not in ('', '0', 'false')
    if isinstance(value, (dict, list)):
        return len(value) > 0
    return bool(value)


def claim_state(info, product):
    """读免费礼包的已领标记；一张领取表都没下发时返回 None（未知，不等于还能领）。"""
    shop_id = str(product['id'])
    for path, hit_label, miss_label, name in CLAIM_SCOPES:
        table = quota_table(info, path)
        if table is None:
            continue
        claimed = truthy(table.get(shop_id))
        return claimed, hit_label if claimed else miss_label, name
    return None


def quota_state(info, product):
    """只读已获取的存档数据算出剩余次数，不额外发请求。"""
    limit, tier = purchase_limit(product, info)

    def unknown():
        # 一张计数/领取表都没下发：不能当成"还能领/还能买"
        return {'used': None, 'limit': limit, 'remaining': None, 'scope': '未下发次数字段',
                'field': '', 'tier': tier, 'kind': 'dim', 'known': False, 'usedLabel': '已购',
                'text': '未读取到次数记录（上限 %s），不代表还能领/还能买'
                        % (limit if limit is not None else '未配置')}

    if product['source'] == 'FestivalFree':
        claim = claim_state(info, product)
        if claim is not None:
            claimed, scope, field = claim
            used = (limit if limit is not None else 1) if claimed else 0
            remaining = 0 if claimed else limit
            kind = 'warn' if claimed else ('ok' if remaining else 'dim')
            text = ('已领取，剩余 0 次' if claimed
                    else '未领取，还能领 %d 次（上限 %d）' % (limit, limit)
                    if limit is not None else '未领取，配置不限次数')
            return {'used': used, 'limit': limit, 'remaining': remaining, 'scope': scope,
                    'field': field, 'tier': tier, 'kind': kind, 'known': True,
                    'claimed': claimed, 'usedLabel': '已领', 'text': text}

    shop_id = str(product['id'])
    used, scope, field, hit = 0, '无购买记录', '', False
    for path, label, name in BUY_SCOPES:
        table = quota_table(info, path)
        if table is None:
            continue
        hit, scope, field = True, label + '（存档无记录）', name
        if count_value(table.get(shop_id)) is not None:
            used, scope = count_value(table[shop_id]), label
            break
    if not hit:
        return unknown()
    remaining = max(0, limit - used) if limit is not None else None
    kind = 'dim' if limit is None else ('ok' if remaining else 'warn')
    text = ('剩余 %d 次（已购 %d / 上限 %d，%s）' % (remaining, used, limit, scope)
            if limit is not None else '配置不限次数')
    return {'used': used, 'limit': limit, 'remaining': remaining,
            'scope': scope, 'field': field, 'tier': tier, 'kind': kind, 'known': True,
            'usedLabel': '已购', 'text': text}


def quota_note(state):
    if state['tier'] == '双人存档':
        return '本存档有第二个角色，按双人存档的次数上限计算'
    if state['tier'] == '单角色存档':
        return '本存档只有一个角色，按单人存档的次数上限计算'
    return ''


def item_label(prop_id):
    text = str(prop_id)
    if text.endswith(')') and '(' in text:
        return text[text.rfind('(') + 1:-1] or text
    return text


def wallet_name(field):
    if field == 'role.baoquan.cnt':
        return '宝券'
    base = field.rsplit('.', 1)[-1]
    name = data.CURRENCY_NAMES.get(base, base)
    if field.startswith('user.') and base in ('spirit', 'ticket'):
        return '账号' + name
    return name


def wallet_brief(wallet):
    parts = []
    labels = []
    for key, label in (('role.spirit', '灵魂'), ('user.spirit', '灵魂'),
                       ('user.ticket', '点券'), ('role.ticket', '点券'),
                       ('user.yuanbao', '元宝')):
        if key in wallet and label not in labels:
            labels.append(label)
            parts.append('%s %s' % (label, wallet[key]))
    return '｜'.join(parts) or '未知'


def wallet_rows(wallet):
    """按货币顺序整理非零余额，同一显示名只保留一项。"""
    rows, seen = [], set()

    def rank(item):
        key = item[0]
        base = 'baoquan' if key == 'role.baoquan.cnt' else key.rsplit('.', 1)[-1]
        return (WALLET_ORDER.get(base, 99), 0 if key.startswith('role.') else 1)

    for key, value in sorted(wallet.items(), key=rank):
        if not isinstance(value, (int, float)) or not value:
            continue
        name = wallet_name(key)
        if name in seen:
            continue
        seen.add(name)
        rows.append({'name': name, 'value': number_text(value)})
    return rows


def change_lines(changes):
    items = []
    for row in changes['items']:
        if row.get('delta'):
            items.append('%s %+g' % (item_label(row['id']), row['delta']))
    wallets = []
    for row in changes['wallet']:
        if row.get('delta'):
            wallets.append('%s %+g' % (wallet_name(row['field']), row['delta']))
    return items, wallets


def verify_changes(changes):
    """只提示到账差异，不据此重发请求。"""
    problems = []
    actual = {row['id']: row['delta'] for row in changes['items']}
    for prop_id, expected in changes['expected']['items'].items():
        delta = actual.get(prop_id, 0)
        if delta < expected:
            problems.append('道具%s变化%s，期望+%s' % (prop_id, delta, expected))
    for key, count in changes['expected']['costs'].items():
        matched = [row for row in changes['wallet']
                   if row['field'].split('.')[-1] == key and row.get('delta') == -count]
        if not matched:
            problems.append('未核对到%s扣除%s'
                            % (data.CURRENCY_NAMES.get(key, key), count))
    return problems


def describe_lines(product):
    return [
        '[活动福利] %s（%s · 编号 %s）'
        % (product['name'], SOURCE_LABELS.get(product['source'], product['source']), product['id']),
        '  内容：' + readable_items(product['items']),
        '  价格：' + readable_costs(product['costs']),
        '  限购：' + limit_phrase(product),
        '  期限：%s（%s）' % (period_text(product), state_text(product['state'])),
    ]


def describe(product):
    for line in describe_lines(product):
        print(line, flush=True)


def query(source, shop, slot=None):
    """只读查询余额与本存档剩余次数；返回可读文本和结构化报告，不发送领取/购买请求。"""
    lines = []
    flow = None
    try:
        product = data.find_product(source, shop)
        lines = describe_lines(product)
        from teacher_trial import connect, checked
        account = data.read_json(ACCOUNT_FILE)
        slot = int(account.get('record_index', 0)) if slot is None else int(slot)
        flow, info = connect(account, slot)
        user = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取账号余额')['user']
        if user.get('ticket') is None:
            raise RuntimeError('无法确认点券余额')
        before = snapshot(info, user, product)
        wallet = wallet_rows(before['wallet'])
        quota = before['quota']
        lines.append('  存档槽：%d' % slot)
        lines.append('  余额：' + (' · '.join('%s %s' % (row['name'], row['value']) for row in wallet)
                                  or '未读取到非零余额'))
        lines.append('  次数：本存档' + quota['text'])
        note = quota_note(quota)
        if note:
            lines.append('  次数口径：' + note)
        if quota.get('field'):
            lines.append('  计数字段：' + quota['field'] + '（存档数据）')
        lines.append('  仅查询，未发送领取/购买请求')
        report = {
            'name': product['name'],
            'sourceLabel': SOURCE_LABELS.get(product['source'], product['source']),
            'id': product['id'],
            'itemsText': readable_items(product['items']),
            'costsText': readable_costs(product['costs']),
            'limitText': limit_phrase(product),
            'periodText': period_text(product),
            'stateText': state_text(product['state']),
            'stateKind': state_kind(product['state']),
            'slot': slot,
            'wallet': wallet,
            'quota': quota,
            'quotaNote': note,
            'note': '仅查询，未发送领取/购买请求',
        }
        return {'ok': True, 'text': '\n'.join(lines), 'report': report,
                'wallet': before['wallet'], 'quota': quota}
    except Exception as exc:
        lines.append('查询失败：%s；未发送领取/购买请求' % exc)
        return {'ok': False, 'text': '\n'.join(lines), 'error': str(exc)}
    finally:
        if flow is not None:
            flow.disconnect()


def quota_exhausted(quota):
    """本存档已没有可领/可买次数：免费礼包已领或剩余次数为 0。"""
    if not quota.get('known'):
        return False
    return bool(quota.get('claimed')) or quota.get('remaining') == 0


def buy_one_slot(flow, slot, product, log=None):
    """在指定存档领取/购买 1 份，并核对到账；真实异常交给调用方处理。

    log 是可选的显式日志回调；缺省保持原有 print 行为，供进程内并行任务按账号分流。
    """
    emit = log or (lambda text: print(text, flush=True))
    from teacher_trial import enter, checked
    info = enter(flow, slot)
    user = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取账号余额')['user']
    if user.get('ticket') is None:
        raise RuntimeError('无法确认点券余额')
    before = snapshot(info, user, product)
    quota = before['quota']
    emit('[活动福利] 槽位 %d 次数：%s' % (slot, quota['text']))
    if quota_exhausted(quota):
        emit('[活动福利] 槽位 %d 本存档已领/已买完，跳过（未发送请求）' % slot)
        return {'slot': slot, 'status': 'skipped', 'detail': quota['text']}
    # 每个存档只发送一次；失败、超时或核对异常都不自动重发。
    reply = flow.request(product['route'], product['params'])
    if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
        detail = (reply.get('error') or reply.get('code')) if isinstance(reply, dict) else reply
        text = str(detail)
        if any(hint in text for hint in REJECT_HINTS):
            emit('[活动福利] 槽位 %d 服务器判定本存档已完成（%s），跳过' % (slot, text))
            return {'slot': slot, 'status': 'skipped', 'detail': text}
        raise RuntimeError('槽位 %d 领取/购买失败：%s' % (slot, text))
    latest = enter(flow, slot)
    wallet = checked(flow.request('connector.roleHandler.getUserInfo', {}), '核对账号余额')['user']
    after = snapshot(latest, wallet, product)
    changes = differences(before, after, product)
    problems = verify_changes(changes)
    items, wallets = change_lines(changes)
    emit('[活动福利] 槽位 %d 结果：%s'
         % (slot, '成功' if not problems else '已发送，但核对异常'))
    if items:
        emit('[活动福利] 槽位 %d 物品：%s' % (slot, '、'.join(items)))
    if wallets:
        emit('[活动福利] 槽位 %d 货币：%s' % (slot, '、'.join(wallets)))
    if problems:
        emit('[!] 槽位 %d 核对提示：%s' % (slot, '；'.join(problems)))
    return {'slot': slot, 'status': 'ok' if not problems else 'warn',
            'problems': problems}


def buy_all_slots(product, picked=None):
    """账号级：对勾选存档各领取/购买 1 份；未勾选时处理所有有角色存档。

    单个存档失败不影响其他存档。
    """
    from black_market_run import connect_account, records_map, has_role
    account = data.read_json(ACCOUNT_FILE)
    flow = None
    counts = {'ok': 0, 'warn': 0, 'skipped': 0, 'failed': 0}
    try:
        flow, user = connect_account(account)
        records = records_map(user)
        role_slots = sorted(index for index, rec in records.items() if has_role(rec))
        if not role_slots:
            raise RuntimeError('账号没有有角色的存档槽')
        slots = role_slots
        if picked:
            missing = [index for index in picked if index not in role_slots]
            if missing:
                print('[活动福利] [!] 存档 %s 没有角色，已跳过'
                      % '、'.join(str(index) for index in missing), flush=True)
            slots = [index for index in picked if index in role_slots]
        if not slots:
            raise RuntimeError('勾选的存档槽均无角色')
        print('[活动福利] 一键存档购买：处理存档 %s'
              % '、'.join(str(index) for index in slots), flush=True)
        for index, slot in enumerate(slots):
            if index:
                print('[活动福利] 存档之间休眠 %d 秒，模拟人手切换...' % SLOT_GAP_SECONDS,
                      flush=True)
                time.sleep(SLOT_GAP_SECONDS)
            try:
                result = buy_one_slot(flow, slot, product)
                counts[result['status']] += 1
            except Exception as exc:
                counts['failed'] += 1
                print('[活动福利] 槽位 %d 失败：%s' % (slot, exc), flush=True)
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass
    print('[活动福利] 一键存档购买完成：成功 %d、核对异常 %d、跳过 %d、失败 %d'
          % (counts['ok'], counts['warn'], counts['skipped'], counts['failed']), flush=True)
    if counts['failed'] and not (counts['ok'] or counts['warn'] or counts['skipped']):
        raise RuntimeError('所有存档都没有成功领取/购买')


def parse_slots(raw):
    """界面多选存档 → 去重排序的 0~7 整数列表；空值返回 None。"""
    if not raw:
        return None
    try:
        values = sorted({int(part) for part in str(raw).split(',') if part.strip()})
    except ValueError:
        raise SystemExit('--slots 格式错误，应为 0,2,5')
    if not values or any(not 0 <= value <= 7 for value in values):
        raise SystemExit('--slots 槽位须为 0～7')
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['FestivalFree', 'GlobalBuy'], required=True)
    parser.add_argument('--shop', type=int, required=True)
    parser.add_argument('--buy', action='store_true', help='明确执行一次领取/购买；默认只查询')
    parser.add_argument('--all-slots', action='store_true',
                        help='当前账号所有有角色的存档各领取/购买 1 份（需同时 --buy）')
    parser.add_argument('--slots', help='只处理勾选的存档，如 0,2,5（需同时 --buy）')
    args = parser.parse_args()
    product = data.find_product(args.source, args.shop)
    describe(product)
    picked = parse_slots(args.slots)
    if args.all_slots or picked:
        if not args.buy:
            print('[活动福利] --all-slots/--slots 需配合 --buy；本次未发送请求', flush=True)
            return
        if product['state'] != '商品日期在期内':
            raise RuntimeError('商品不在配置期限内，未发送请求')
        buy_all_slots(product, picked)
        return
    from teacher_trial import connect, enter, checked
    account = data.read_json(ACCOUNT_FILE)
    slot = int(account.get('record_index', 0))
    flow = None
    try:
        flow, info = connect(account, slot)
        user = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取账号余额')['user']
        if user.get('ticket') is None:
            raise RuntimeError('无法确认点券余额')
        if args.source == 'GlobalBuy':
            stock_reply = flow.request(
                'scene.shopHandler.getLimitShopInfo', {'shopIds': [args.shop]})
            stock_data = (stock_reply.get('data')
                          if isinstance(stock_reply, dict) else None)
            stock = stock_data.get(str(args.shop)) if isinstance(stock_data, dict) else None
            if stock is not None:
                print('[活动福利] 全服剩余：%s' % stock, flush=True)
        before = snapshot(info, user, product)
        print('[活动福利] 当前：' + wallet_brief(before['wallet']), flush=True)
        print('[活动福利] 次数：' + before['quota']['text'], flush=True)
        if not args.buy:
            print('[活动福利] 结果：仅查询，未发送请求', flush=True)
            return
        if product['state'] != '商品日期在期内':
            raise RuntimeError('商品不在配置期限内，未发送请求')
        print('[活动福利] 请求：发送一次领取/购买请求', flush=True)
        # 只发送一次。失败、超时或核对异常都不自动重发，避免重复扣费/领取。
        reply = flow.request(product['route'], product['params'])
        if not isinstance(reply, dict) or reply.get('code') != 200 or reply.get('error'):
            detail = (reply.get('error') or reply.get('code')) if isinstance(reply, dict) else reply
            text = str(detail)
            if any(hint in text for hint in REJECT_HINTS):
                # 服务器按业务规则挡下（已经领过/买过），不是脚本故障：只给警告，不抛栈
                print('[活动福利] 警告：服务器判定本存档已完成该档位（提示：%s），跳过，未自动重发请求'
                      % text, flush=True)
                return
            raise RuntimeError('领取/购买失败：' + text)
        latest = enter(flow, slot)
        wallet = checked(flow.request('connector.roleHandler.getUserInfo', {}), '核对账号余额')['user']
        after = snapshot(latest, wallet, product)
        changes = differences(before, after, product)
        problems = verify_changes(changes)
        items, wallets = change_lines(changes)
        print('[活动福利] 结果：' + ('成功' if not problems else '已发送，但核对异常'), flush=True)
        if items:
            print('[活动福利] 物品：' + '、'.join(items), flush=True)
        if wallets:
            print('[活动福利] 货币：' + '、'.join(wallets), flush=True)
        if not items and not wallets:
            print('[活动福利] 变化：无', flush=True)
        if problems:
            print('[!] 核对提示：' + '；'.join(problems), flush=True)
        print('[活动福利] 已完成，未自动重发请求', flush=True)
    except Exception as exc:
        print('[活动福利] ' + str(exc) + '；未自动重发请求', flush=True)
        raise
    finally:
        if flow is not None:
            flow.disconnect()


if __name__ == '__main__':
    main()
