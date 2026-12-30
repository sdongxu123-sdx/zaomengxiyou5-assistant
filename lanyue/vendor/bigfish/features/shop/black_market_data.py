# -*- coding: utf-8 -*-
"""普通黑市：配置读取、商品归一化与服务器状态解析。

普通黑市每天 blackMarketTime（当前配置为 6 点）刷新；服务器返回
blackMarket.data = {shopId: num}，客户端仅在 num == 0 时显示购买按钮。
灵魂商品在配置里固定属于摊位 101，即界面第一格，但这里不硬编码位置，
而是按 stallNum 排序后全部扫描 consume_subType == "spirit" 的商品。
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from runtime_paths import res_roots, table_dirs

HERE = Path(__file__).resolve().parents[2]
CONFIG_DIRS = tuple(table_dirs('feature_config')) + tuple(
    res_roots('附件', '配置表_20261012_1'))
ZONE = timezone(timedelta(hours=8))

GET_ROUTE = 'scene.shopHandler.getBlackMarket'
BUY_ROUTE = 'scene.shopHandler.buyBlackMarket'
CURRENCY_NAMES = {'spirit': '灵魂', 'ticket': '点券'}
DEFAULT_STALLS = (101, 102, 103, 103, 105, 106)
DEFAULT_HOURS = (6,)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _config_path(name):
    for folder in CONFIG_DIRS:
        path = Path(folder) / name
        if path.is_file():
            return path
    raise FileNotFoundError('缺少配置：%s' % name)


def config_source():
    """本次实际读取的 BlackMarket.json 路径，便于区分打包配置与本机覆盖配置。"""
    return str(_config_path('BlackMarket.json'))


def _split(value):
    return [part.strip() for part in str(value or '').replace(';', ',').split(',')
            if part.strip()]

def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def catalog():
    """返回 {shopId(str): 归一化商品}。id 与客户端 BlackMarketVo.id 一致。"""
    rows = read_json(_config_path('BlackMarket.json'))
    result = {}
    for key, row in rows.items():
        shop_id = _int(row.get('id', key))
        if shop_id is None:
            continue
        sell_ids = _split(row.get('sell_subType'))
        sell_counts = _split(row.get('sell_count'))
        sells = []
        for index, item_id in enumerate(sell_ids):
            count = _int(sell_counts[index] if index < len(sell_counts) else 1, 1)
            sells.append({'id': _int(item_id), 'count': count})
        currencies = _split(row.get('consume_subType'))
        currency = currencies[0] if len(currencies) == 1 else 'unsupported'
        price = _int(row.get('consume_count'))
        discount = _int(row.get('discount'))
        original = _int(row.get('originalPrice'))
        result[str(shop_id)] = {
            'id': shop_id,
            'name': str(row.get('name') or ('商品' + str(shop_id))),
            'stall': _int(row.get('stallNum'), 0),
            'sells': [sell for sell in sells if sell['id'] is not None],
            'currency': currency,
            'currencyName': CURRENCY_NAMES.get(currency, '未知货币'),
            'price': price,
            'label': _int(row.get('lable'), 0),
            'weight': _int(row.get('weight'), 0),
            'discount': discount if discount not in (None, -1) else None,
            'originalPrice': original if original not in (None, -1) else None,
        }
    return result


def stall_layout():
    """从 Common.blackMarket 读取界面 6 格的摊位顺序，如 101,102,103,103,105,106。"""
    try:
        common = read_json(_config_path('Common.json'))
        row = common.get('1') if isinstance(common, dict) and '1' in common else common
        raw = (row or {}).get('blackMarket')
    except (OSError, ValueError):
        raw = None
    layout = []
    for part in str(raw or '').split(';'):
        bits = [bit.strip() for bit in part.split(',') if bit.strip()]
        if len(bits) >= 2:
            stall = _int(bits[0])
            count = _int(bits[1], 1)
            if stall is not None and count and count > 0:
                layout.extend([stall] * count)
    return layout or list(DEFAULT_STALLS)


def refresh_hours():
    try:
        common = read_json(_config_path('Common.json'))
        row = common.get('1') if isinstance(common, dict) and '1' in common else common
        raw = (row or {}).get('blackMarketTime')
    except (OSError, ValueError):
        raw = None
    hours = []
    for part in str(raw or '').split(';'):
        hour = _int(part)
        if hour is not None and 0 <= hour <= 23:
            hours.append(hour)
    return sorted(set(hours)) or list(DEFAULT_HOURS)


def next_refresh(now=None):
    value = now or datetime.now(ZONE)
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZONE)
    value = value.astimezone(ZONE)
    for hour in refresh_hours():
        target = value.replace(hour=hour, minute=0, second=0, microsecond=0)
        if target > value:
            return target
    target = value.replace(hour=refresh_hours()[0], minute=0, second=0,
                           microsecond=0) + timedelta(days=1)
    return target


def refresh_text(now=None):
    hours = '、'.join('%02d:00' % hour for hour in refresh_hours())
    return '每天 %s 刷新（当前配置）；下次刷新 %s' % (
        hours, next_refresh(now).strftime('%Y-%m-%d %H:%M'))


def item_view(shop_id, num, table=None):
    """把服务器的一条 {shopId: num} 转成页面/日志使用的结构。"""
    table = table if table is not None else catalog()
    cfg = table.get(str(shop_id))
    available = _int(num, -1) == 0
    if not cfg:
        return {
            'shopId': int(shop_id), 'name': '未知商品', 'known': False,
            'stall': None, 'position': None, 'sells': [], 'currency': 'unknown',
            'currencyName': '未知', 'price': None, 'available': available,
            'num': _int(num), 'label': 0, 'discount': None, 'originalPrice': None,
        }
    view = dict(cfg)
    view.update({
        'shopId': cfg['id'], 'known': True, 'available': available,
        'num': _int(num), 'sell': cfg['sells'][0] if cfg['sells'] else None,
    })
    return view


def parse_state(reply):
    """解析 getBlackMarket / buyBlackMarket 回包。状态缺失时抛 ValueError。"""
    if not isinstance(reply, dict):
        raise ValueError('黑市回包不是对象')
    if reply.get('code', 200) != 200 or reply.get('error'):
        raise RuntimeError('读取黑市失败：%s' % (reply.get('error') or reply.get('code')))
    market = reply.get('blackMarket')
    if isinstance(market, dict):
        data = market.get('data')
    else:
        data = market
    if data is None:
        raise ValueError('服务器回包缺少 blackMarket.data')
    rows = []
    if isinstance(data, dict):
        for key, num in data.items():
            shop_id = _int(key)
            if shop_id is not None:
                rows.append((shop_id, num))
    elif isinstance(data, list):
        for row in data:
            if isinstance(row, dict):
                shop_id = _int(row.get('id') or row.get('shopId'))
                if shop_id is not None:
                    rows.append((shop_id, row.get('num', 0)))
            else:
                shop_id = _int(row)
                if shop_id is not None:
                    rows.append((shop_id, 0))
    else:
        raise ValueError('blackMarket.data 格式未知：%s' % type(data).__name__)
    table = catalog()
    items = [item_view(shop_id, num, table) for shop_id, num in rows]
    items.sort(key=lambda row: (row.get('stall') or 9999, row.get('shopId') or 0))
    for index, item in enumerate(items):
        item['position'] = index
    return {
        'items': items,
        'raw': {str(shop_id): _int(num) for shop_id, num in rows},
        'serverTime': reply.get('serverTime'),
        'spiritItems': [item for item in items
                        if item['known'] and item['currency'] == 'spirit'],
        'ticketItems': [item for item in items
                        if item['known'] and item['currency'] == 'ticket'],
    }


def available(items):
    return [item for item in items if item.get('available')]


def item_text(item):
    if not item.get('known'):
        return '未知商品 shopId=%s' % item.get('shopId')
    if item.get('sell'):
        content = '%s×%s' % (item['name'], item['sell']['count'])
    else:
        content = item['name']
    if item.get('price') is None:
        price = '价格未知'
    else:
        price = '%s %s' % (item['currencyName'], item['price'])
    state = '可购买' if item.get('available') else '已购买/售出'
    return '%s（%s，%s）' % (content, price, state)


def wallet_from_info(info, user=None):
    """灵魂是角色字段；点券优先取角色 pointTicket，缺失时回退账号 ticket。"""
    spirit = _int((info or {}).get('spirit'))
    ticket = _int((info or {}).get('pointTicket'))
    source = 'role.pointTicket' if ticket is not None else None
    if ticket is None and user:
        ticket = _int(user.get('ticket'))
        source = 'user.ticket' if ticket is not None else None
    return {'spirit': spirit, 'ticket': ticket, 'ticketSource': source}
