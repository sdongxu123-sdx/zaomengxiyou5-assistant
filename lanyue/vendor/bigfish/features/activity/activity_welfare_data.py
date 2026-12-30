"""活动福利数据：从 tables/game（线上同步的完整表）读取当期商品和五日登录奖励。"""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import item_labels
from runtime_paths import table_dirs
ZONE = timezone(timedelta(hours=8))
DEFAULT_LOGIN_REWARDS = (10, 15, 15, 15, 20)
# 服务器当前返回空的 rechargeLandingReward；暂时隐藏五日登录入口，活动恢复后改为 True。
LOGIN_FEATURE_ENABLED = False
CURRENCY_NAMES = {
    'spirit': '灵魂', 'ticket': '点券', 'yuanbao': '元宝', 'baoquan': '宝券',
    'rechargeMoney': '充值积分', 'rechargeMoney2': '充值积分2',
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def config_roots():
    return [Path(base) for base in table_dirs('activity_config')]


def _candidate_dirs():
    """配置表目录按优先级排列（tables/game 线上同步 → tables/baseline 随包）。"""
    return [root for root in config_roots() if root.is_dir()]


def table_path(name):
    """按表取各自最新的一份配置。

    线上同步包有时只带部分表（Prop/GlobalBuy 仍是随包版本），
    所以按目录优先级逐表回退，不要求同一个目录四表齐全。
    """
    for directory in _candidate_dirs():
        path = directory / name
        if path.is_file():
            return path
    raise FileNotFoundError('配置表目录下找不到 %s（已查找：%s）'
                            % (name, '、'.join(str(root) for root in config_roots())))


def config_dir():
    """Activity.json 所在目录。"""
    return table_path('Activity.json').parent


def config_version():
    """展示用版本号：线上同步包版本（cg1 的日期_序号），没有同步记录时退回目录名。"""
    try:
        import config_sync
        version = str(config_sync.status().get('version') or '')
    except Exception:
        version = ''
    return version or config_dir().name


def _split(value):
    return [part.strip() for part in str(value).replace(';', ',').split(',') if part.strip()]


def _now(now=None):
    value = now or datetime.now(ZONE)
    if value.tzinfo is None:
        return value.replace(tzinfo=ZONE)
    return value.astimezone(ZONE)


def parse_time(raw):
    return datetime.strptime(str(raw), '%Y/%m/%d-%H:%M:%S').replace(tzinfo=ZONE)


def dated_state(cfg, now=None):
    if 'isOpen' in cfg:
        return '配置开放 isOpen=1' if cfg['isOpen'] == 1 else '配置隐藏 isOpen=' + str(cfg['isOpen'])
    now = _now(now)
    for field, past in (('underTime', True), ('shelfTime', False)):
        raw = cfg.get(field)
        if raw in (None, -1, '-1', ''):
            continue
        try:
            stamp = parse_time(raw)
        except (ValueError, TypeError):
            return '日期格式待核对'
        if past and stamp < now:
            return '商品日期已过'
        if not past and stamp > now:
            return '尚未到上架时间'
    return '商品日期在期内' if cfg.get('underTime') not in (None, -1, '-1', '') else '商品无独立期限'


def _props():
    return read_json(table_path('Prop.json'))


def _item_name(prop_id, props):
    return (props.get(str(prop_id)) or {}).get('name') or str(prop_id)


def _items(ids, counts, props):
    if len(ids) != len(counts):
        raise ValueError('活动奖励数量配置不完整')
    return [{'id': int(prop_id), 'name': _item_name(prop_id, props), 'count': int(count)}
            for prop_id, count in zip(ids, counts)]


def _costs(cfg, props):
    if cfg.get('freeGift'):
        return []
    keys = _split(cfg.get('consume_subType'))
    values = _split(cfg.get('consume_count'))
    if len(keys) != len(values):
        raise ValueError('商品价格配置不完整：%s' % cfg.get('id'))
    return [{'id': key,
             'name': (item_labels.resource_name(key) or CURRENCY_NAMES.get(key)
                      or _item_name(key, props)),
             'count': int(value)} for key, value in zip(keys, values)]


def requires_ticket(cfg):
    return ('ticket' in _split(cfg.get('consume_subType'))
            or cfg.get('extTicket') not in (None, '-1', -1, 0, '0'))


def weekly_products(now=None):
    """返回配置期内可执行的免费礼包和灵魂商品。"""
    now = _now(now)
    props = _props()
    activities = read_json(table_path('Activity.json'))
    rewards = read_json(table_path('Reward.json'))
    global_buy = read_json(table_path('GlobalBuy.json'))
    products = []
    for key, row in activities.items():
        if 'jieQiActivity' not in str(row.get('posName', '')):
            continue
        reward = rewards.get(str(row.get('rewardId')))
        if not reward or reward.get('type') != 'item':
            continue
        if dated_state(row, now) != '商品日期在期内':
            continue
        items = _items(_split(reward.get('subType')), _split(reward.get('count')), props)
        products.append({
            'source': 'FestivalFree', 'id': int(row.get('id') or key), 'name': row.get('name'),
            'items': items, 'costs': [], 'free': True, 'badge': '免费',
            'limit': row.get('receiveNum') if row.get('receiveNum') is not None else row.get('purchaseMaxNum'),
            'limit_double': None, 'shelf': row.get('shelfTime'), 'under': row.get('underTime'),
            'state': dated_state(row, now), 'route': 'scene.activityHandler.getResetActivityReward',
            'params': {'activeId': int(row.get('id') or key)},
        })
    for key, cfg in global_buy.items():
        if cfg.get('consume_type') != 'coin' or cfg.get('consume_subType') != 'spirit':
            continue
        if requires_ticket(cfg):
            continue
        if dated_state(cfg, now) != '商品日期在期内':
            continue
        ids = _split(cfg.get('sell_subType'))
        counts = _split(cfg.get('sell_count'))
        if len(ids) != len(counts):
            raise ValueError('商品奖励数量配置不完整：%s' % cfg.get('id'))
        products.append({
            'source': 'GlobalBuy', 'id': int(cfg.get('id') or key), 'name': cfg.get('name'),
            'items': _items(ids, counts, props), 'costs': _costs(cfg, props),
            'free': False, 'badge': '灵魂',
            'limit': cfg.get('purchaseMaxNum'), 'limit_double': cfg.get('purchaseMaxNum_double'),
            'original_price': cfg.get('originalPrice'), 'discount': cfg.get('discount'),
            'shelf': cfg.get('shelfTime'), 'under': cfg.get('underTime'),
            'state': dated_state(cfg, now), 'route': 'scene.shopHandler.buyGlobalLimitShop',
            'params': {'shopId': int(cfg.get('id') or key), 'count': 1},
        })
    return sorted(products, key=lambda row: (row['source'] != 'FestivalFree', row['id']))


def find_product(source, shop_id, now=None):
    for product in weekly_products(now):
        if product['source'] == source and product['id'] == int(shop_id):
            return product
    raise ValueError('商品不在本期活动配置中：%s / %s' % (source, shop_id))


def halloween_activity(now=None):
    """当期万圣节活动（只读）：活动 id、期限和三个兑换位的产出。

    Activity.json 每年一条 posName 含 hallowmas 的「*万圣节活动」；取日期在期内、
    id 最大的一条。childId 第 1 项是字面量 title，第 2–4 项是兑换位 shopId；
    itemId 与之对齐，第 2–4 项是兑换产出的道具 id。
    """
    now = _now(now)
    props = _props()
    activities = read_json(table_path('Activity.json'))
    rows = [row for row in activities.values()
            if 'hallowmas' in str(row.get('posName', ''))
            and dated_state(row, now) == '商品日期在期内']
    if not rows:
        return None
    row = max(rows, key=lambda item: int(item.get('id') or 0))
    shops = _split(row.get('childId'))[1:]
    items = _split(row.get('itemId'))[1:]
    rewards = [{'shop': int(shop), 'name': _item_name(item, props)}
               for shop, item in zip(shops, items)
               if shop.lstrip('-').isdigit()]
    return {'id': int(row.get('id')), 'name': row.get('name'),
            'shelf': row.get('shelfTime'), 'under': row.get('underTime'),
            'rewards': rewards}


def login_rewards():
    try:
        path = table_path('RechargeLandingRewardUser.json')
    except FileNotFoundError:
        path = None
    if path is None:
        return [{'day': day, 'count': count, 'name': '第%d天' % day}
                for day, count in enumerate(DEFAULT_LOGIN_REWARDS, 1)]
    rows = read_json(path)
    result = []
    for day in range(1, 6):
        row = rows.get(str(day)) or {}
        count = int(row.get('count', DEFAULT_LOGIN_REWARDS[day - 1]))
        result.append({'day': day, 'count': count, 'name': row.get('name') or '第%d天' % day})
    return result


def login_total():
    return sum(row['count'] for row in login_rewards())


def format_items(items):
    return ' · '.join('%s×%s' % (row['name'], row['count']) for row in items)


def format_costs(costs):
    return ' + '.join('%s×%s' % (row['name'], row['count']) for row in costs) or '免费'


if __name__ == '__main__':
    print('配置版本：' + config_version())
    for row in weekly_products():
        print('%s/%s %s | %s | %s | 限购 %s | 截止 %s' % (
            row['source'], row['id'], row['name'], format_items(row['items']),
            format_costs(row['costs']), row['limit'], row['under']))
    print('五日登录：' + '；'.join('第%d天%d' % (row['day'], row['count'])
                                for row in login_rewards()) + '；合计%d' % login_total())
