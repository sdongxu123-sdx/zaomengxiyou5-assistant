# -*- coding: utf-8 -*-
"""背包与普通仓库：读取状态、单件存取、一键合并，以及出售背包道具。

核心路由：
- 单件转移：scene.recordHandler.bagToWarehouse / warehouseToBag，
  请求体 {"itemId": id, "count": 数量}；点击一件道具时 count 就是该道具的
  全部数量，服务器会把这一件的全部数量一次转过去，不能只转 1 个或指定数量。
- 一键合并：scene.recordHandler.syncBagAndWarehouse，请求体 {"operateType": 1|2}；
  没有 itemId，服务器一次处理背包和仓库两边都存在的相同道具。
- 出售：scene.itemHandler.sellObject，请求体 {"id": "道具id字符串",
  "count": 数量, "type": "item"}；注意键名是 id（不是 itemId），且一次只卖一种
  道具。客户端 SellItemCmd 在发送前拦掉三类情况：Prop.json 的 isSell==0、
  已提炼（extract.level/exp>0）、装备等级达到 equLevelSell；这些只是 UI 拦截，
  本脚本按同样的条件自行拦截，最终以服务器返回码为准。
  详见 docs/api-analysis/物品-背包道具出售.md。
- 单个对象（逐件，不分类）：
  羽毛分解 scene.wingHandler.discard，请求体 {"entityId": entityId}，回包用
  featherEntityId 标记对象、give[] 给羽枝；灵符出售 scene.itemHandler.sellObject，
  请求体 {"id": entityId, "count": 1, "type": "rune"}。两者都只发一次并重新进档核对。
- 按品质清理（游戏内「选择品质」弹窗，CLI 保留）：
  羽毛分解 scene.wingHandler.oneKeyDiscard（764，名字叫 Discard，实际按
  Feather.resolveNum 换成羽枝），灵符出售 scene.itemHandler.batchSellRune（467）。
  请求体都是 {"qualitys":[品质数值,...]}；品质范围取 Common.featherResolve="1;4"
  与 Common.runeSell=6，只处理未锁定对象。

单件转移、一键合并与出售都没有“分组”概念。Router.json 只保存“路由名 -> 编号”的
映射，不记录请求参数；参数由官方客户端 WarehouseModule/WarehouseProxy/SellItemCmd 补上。
若账号设置了二级密码，官方 RequestProxy 会把密码附加到请求体中，因此本脚本
也支持 --password。

安全约束：
- 每次执行最多发送一次合并/出售请求，任何失败或超时都不自动重试。
- 操作后重新进入存档一次，用服务器实际数量核对；出售还会核对到账货币。
- 出售不可逆：数量与服务器最新数量不一致、或道具标记为不可出售时直接拒发。
- 二级密码只随本次请求发送，不写入日志或报告。
"""
import argparse
import json
import time
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import events
import game_config
import item_labels
import wash_data as wd

HERE = Path(__file__).resolve().parents[2]
from runtime_paths import res_roots, table_dirs
CONFIG_FOLDERS = tuple(Path(p) for p in table_dirs('feature_config')) + tuple(
    Path(p) for p in res_roots('附件', '配置表_20261012_1'))
ROUTE_SYNC = 'scene.recordHandler.syncBagAndWarehouse'
ROUTE_ENTRY = 'connector.entryHandler.entry'
ROUTE_SELL = 'scene.itemHandler.sellObject'
ROUTE_USER = 'connector.roleHandler.getUserInfo'
# 单根羽毛分解：客户端 WingFeatherMediator 点击羽毛 -> WingProxy.featherDiscard，
# 请求体 {"entityId": entityId}，回包用 featherEntityId 标记对象、give[] 给羽枝。
ROUTE_DISCARD_FEATHER = 'scene.wingHandler.discard'
SELL_TYPE = 'item'
SELL_RUNE_TYPE = 'rune'
# 按品质批量清理：客户端同一个弹窗（SellItemMoreCmd）按 type 选路由，
# 请求体都是 {"qualitys": [品质数值, ...]}。
# 羽毛的 oneKeyDiscard 实际是分解（按 Feather.resolveNum 换成羽枝），不是丢弃。
CLEAN_KINDS = {
    'feather': {
        'route': 'scene.wingHandler.oneKeyDiscard',
        'title': '羽毛', 'verb': '分解', 'bag_key': 'feather',
        'table': 'Feather', 'range_key': 'featherResolve',
    },
    'rune': {
        'route': 'scene.itemHandler.batchSellRune',
        'title': '灵符', 'verb': '出售', 'bag_key': 'rune',
        'table': 'Rune', 'range_key': 'runeSell',
    },
}
# 与客户端 modules/utils/prop/PropColor.TYPES 一致；弹窗按这个顺序排列。
QUALITY_NAMES = ('普通', '优秀', '精良', '史诗', '传说', '神器', '上古', '圣器', '邪灵', '深渊')
# 与客户端 PropColor.COLORS 同值（modules/utils/prop/PropColor.as:26）。
QUALITY_COLORS = ('#ffffff', '#00ff00', '#1e63ff', '#bc00d2', '#f6ff00',
                  '#ea0000', '#ff7300', '#f34b7d', '#646464', '#96000c')
ROUTES = {
    'bag-to-warehouse': (1, 'bag', 'warehouse', '背包 → 仓库'),
    'warehouse-to-bag': (2, 'warehouse', 'bag', '仓库 → 背包'),
}
ITEM_ROUTES = {
    'bag-to-warehouse': ('scene.recordHandler.bagToWarehouse',
                          'bag', 'warehouse', '背包 → 仓库', 1),
    'warehouse-to-bag': ('scene.recordHandler.warehouseToBag',
                          'warehouse', 'bag', '仓库 → 背包', 2),
}
TABLES = {'bag': 'item', 'warehouse': 'warehouseItem'}
CAPACITY_FIELDS = {
    'bag': {'材料': 'itemBagMax', '消耗品': 'consumablesBagMax'},
    'warehouse': {'材料': 'itemWarehouseMax', '消耗品': 'consumablesWarehouseMax'},
}
# 客户端 give[].subType -> 角色资料字段；除 ticket 外都是同名，
# 见 4.77\models\managers\UserModelManager.as:401-489 的 updateMoney。
COIN_FIELDS = {'ticket': 'pointTicket'}
# 中文名以配置表 ObjectType 为准（energy 是时光能量、arenaMoney 是竞技币）；
# pointTicket/gold 不在 ObjectType 的 subType 里，这里补上。
CURRENCY_FIELDS = {'spirit': '灵魂', 'pointTicket': '点券', 'yuanbao': '元宝',
                   'gold': '金币', 'energy': '时光能量', 'arenaMoney': '竞技币'}
SORTS = {
    'count': lambda row: (-row['count'], -row['quality'], int(row['id']), row['name']),
    'quality': lambda row: (-row['quality'], -row['count'], int(row['id']), row['name']),
    'id': lambda row: (int(row['id']), -row['count']),
    'name': lambda row: (row['name'], -row['count']),
}

_catalog_cache = None
_common_cache = None


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    """kind 已是完整事件名（BW_STATE/BW_RESULT/BW_ERROR），标记形如 __BW_STATE__{json}。"""
    events.emit(kind, payload)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _truthy(value):
    return str(value).strip().lower() in ('1', 'true')


def _num(value):
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def _extracted(item):
    extract = item.get('extract') if isinstance(item.get('extract'), dict) else {}
    return _int(extract.get('level')) > 0 or _int(extract.get('exp')) > 0


def _locked(node):
    """lock 可能是 0/1，也可能是 "0"/"1"；只有真值才算锁定。"""
    return str(node.get('lock') or '').strip().lower() in ('1', 'true')


def _common_config():
    """读取服务端 Common 配置快照；sellDiscount 决定客户端显示的出售价。"""
    global _common_cache
    if _common_cache is None:
        data = {}
        for folder in CONFIG_FOLDERS:
            try:
                with (folder / 'Common.json').open(encoding='utf-8-sig') as stream:
                    raw = json.load(stream)
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict):
                row = raw.get('1')
                if isinstance(row, dict):
                    data = row
                    break
        _common_cache = data
    return _common_cache


def sell_discount():
    try:
        return float(_common_config().get('sellDiscount'))
    except (TypeError, ValueError):
        return None


_clean_catalogs = {}


def _clean_catalog(kind):
    """Feather / Rune 配置：品质是数值，羽毛还有 resolveNum（分解得羽枝数）。"""
    if kind not in _clean_catalogs:
        _clean_catalogs[kind] = game_config.table(CLEAN_KINDS[kind]['table'])
    return _clean_catalogs[kind]


def _quality_range(kind):
    """Common 里的 featherResolve="1;4" / runeSell=6 -> 弹窗可选的品质区间。"""
    raw = _common_config().get(CLEAN_KINDS[kind]['range_key'])
    if isinstance(raw, str) and ';' in raw:
        first, last = raw.split(';', 1)
    else:
        first, last = 0, raw
    try:
        start, end = int(str(first).strip()), int(str(last).strip())
    except (TypeError, ValueError):
        return None
    if start < 0 or end < start or end >= len(QUALITY_NAMES):
        return None
    return start, end


def quality_name(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return '未知'
    return QUALITY_NAMES[value] if 0 <= value < len(QUALITY_NAMES) else '未知'


def quality_color(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return ''
    return QUALITY_COLORS[value] if 0 <= value < len(QUALITY_COLORS) else ''


def _clean_nodes(info, kind):
    bag = info.get('bag') if isinstance(info, dict) else None
    rows = bag.get(CLEAN_KINDS[kind]['bag_key']) if isinstance(bag, dict) else None
    return rows if isinstance(rows, dict) else {}


def _clean_quality(node, catalog):
    config = catalog.get(str(node.get('id'))) if isinstance(node, dict) else None
    if not isinstance(config, dict):
        return None, {}
    try:
        return int(config.get('quality')), config
    except (TypeError, ValueError):
        return None, config


def _clean_entity(node, key):
    return str(node.get('entityId') or key)


def rune_items(info):
    """背包灵符逐件列表：每张符一个对象，带词条与战力，供不分类的明细页使用。"""
    catalog = _clean_catalog('rune')
    rows = []
    for key, node in _clean_nodes(info, 'rune').items():
        if not isinstance(node, dict):
            continue
        item_id = str(node.get('id') or key)
        config = catalog.get(item_id) if isinstance(catalog.get(item_id), dict) else {}
        quality, _ = _clean_quality(node, catalog)
        if quality is None:
            try:
                quality = int(node.get('quality'))
            except (TypeError, ValueError):
                quality = None
        part = node.get('part')
        if part is None:
            part = config.get('part')
        attrs = [row for row in wd.attr_rows(node, config)
                 if row.get('key') in wd.ATTR_LABELS]
        rows.append({
            'entityId': str(node.get('entityId') or ''),
            'id': item_id,
            'name': (node.get('name') or config.get('name')
                     or item_labels.name_of(item_id) or item_id),
            'part': part,
            'part_text': wd.rune_part_text(part),
            'quality': quality if quality is not None else -1,
            'quality_name': quality_name(quality),
            'quality_color': quality_color(quality),
            'locked': _locked(node),
            'attrs': attrs,
            'power': wd.item_power(node),
            'price': _int(config.get('price')),
        })
    rows.sort(key=lambda row: (-row['quality'], -(row['power'] or 0),
                               row['id'], row['entityId']))
    return rows


def feather_items(info):
    """背包羽毛逐件列表：每根羽毛一个对象，带词条与分解所得，供不分类的明细页使用。

    词条走 attr_rows(node, Feather 配表行)：颜色取 QualityColor、范围取配表
    "min;max"，与「羽毛洗练」页的展示同源。
    """
    catalog = _clean_catalog('feather')
    rows = []
    for key, node in _clean_nodes(info, 'feather').items():
        if not isinstance(node, dict):
            continue
        item_id = str(node.get('id') or key)
        config = catalog.get(item_id) if isinstance(catalog.get(item_id), dict) else {}
        quality, _ = _clean_quality(node, catalog)
        if quality is None:
            try:
                quality = int(node.get('quality'))
            except (TypeError, ValueError):
                quality = None
        rows.append({
            'entityId': str(node.get('entityId') or ''),
            'id': item_id,
            'name': (node.get('name') or config.get('name')
                     or item_labels.name_of(item_id) or item_id),
            'quality': quality if quality is not None else -1,
            'quality_name': quality_name(quality),
            'quality_color': quality_color(quality),
            'locked': _locked(node),
            'attrs': wd.attr_rows(node, config),
            'resolve_num': _int(config.get('resolveNum')),
        })
    rows.sort(key=lambda row: (-row['quality'], -row['resolve_num'],
                               row['id'], row['entityId']))
    return rows


def clean_state(info):
    """羽毛 / 灵符按品质分组：只统计背包里这两类，未知品质单独计数。"""
    bag = info.get('bag') if isinstance(info, dict) else {}
    result = {}
    for kind, meta in CLEAN_KINDS.items():
        span = _quality_range(kind)
        catalog = _clean_catalog(kind)
        groups = {}
        if span is not None:
            for quality in range(span[0], span[1] + 1):
                groups[quality] = {
                    'quality': quality,
                    'label': quality_name(quality),
                    'color': quality_color(quality),
                    'count': 0,
                    'eligible': 0,
                    'locked': 0,
                    'yield': 0,
                }
        unknown = 0
        total = 0
        items = {}
        for key, node in _clean_nodes(info, kind).items():
            if not isinstance(node, dict):
                continue
            total += 1
            quality, config = _clean_quality(node, catalog)
            group = groups.get(quality)
            if group is None:
                unknown += 1
                continue
            group['count'] += 1
            item_id = str(node.get('id') or key)
            entry = items.setdefault((item_id, quality), {
                'id': item_id,
                'name': item_labels.name_of(item_id) or config.get('name') or item_id,
                'quality': quality,
                'quality_name': quality_name(quality),
                'count': 0,
                'locked': 0,
            })
            entry['count'] += 1
            if _locked(node):
                group['locked'] += 1
                entry['locked'] += 1
                continue
            group['eligible'] += 1
            if kind == 'feather':
                group['yield'] += _int(config.get('resolveNum'))
        rows = list(groups.values()) if span is not None else []
        result[kind] = {
            'kind': kind,
            'title': meta['title'],
            'verb': meta['verb'],
            'route': meta['route'],
            'range': list(span) if span is not None else None,
            'groups': rows,
            'items': sorted(items.values(), key=lambda row: (-row['quality'], -row['count'], row['name'])),
            'runes': rune_items(info) if kind == 'rune' else [],
            'feathers': feather_items(info) if kind == 'feather' else [],
            'total': total,
            'eligible': sum(row['eligible'] for row in rows),
            'locked': sum(row['locked'] for row in rows),
            'unknown': unknown,
            'yield': sum(row['yield'] for row in rows),
            'capacity': _int(bag.get('%sBagMax' % meta['bag_key'])),
        }
    return result


def _prop_catalog():
    """读取 Prop.json 的 isConsume 标记；名称由 item_labels 统一提供。"""
    global _catalog_cache
    if _catalog_cache is None:
        rows = {}
        for folder in CONFIG_FOLDERS:
            path = folder / 'Prop.json'
            try:
                with path.open(encoding='utf-8-sig') as stream:
                    data = json.load(stream)
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                for item_id, row in data.items():
                    if isinstance(row, dict):
                        rows[str(item_id)] = row
        _catalog_cache = rows
    return _catalog_cache


def _entries(info, location):
    bag = info.get('bag')
    if not isinstance(bag, dict):
        return {}
    rows = bag.get(TABLES[location])
    return rows if isinstance(rows, dict) else {}


def inventory(info):
    """返回 {位置: {道具id: 总数量}}，位置仅包含背包与普通仓库。"""
    result = {'bag': {}, 'warehouse': {}}
    for location in result:
        for key, item in _entries(info, location).items():
            if not isinstance(item, dict):
                continue
            item_id = str(item.get('id', key))
            count = _int(item.get('count'))
            if count > 0:
                result[location][item_id] = result[location].get(item_id, 0) + count
    return result


def location_state(info, location, sort='count'):
    catalog = _prop_catalog()
    bag = info.get('bag') if isinstance(info.get('bag'), dict) else {}
    rows = {}
    used = {'材料': 0, '消耗品': 0}
    for key, item in _entries(info, location).items():
        if not isinstance(item, dict):
            continue
        item_id = str(item.get('id', key))
        count = _int(item.get('count'))
        if count <= 0:
            continue
        config = catalog.get(item_id) or {}
        consume = _truthy(item.get('isConsume', config.get('isConsume', 0)))
        kind = '消耗品' if consume else '材料'
        used[kind] += 1
        row = rows.setdefault(item_id, {
            'id': item_id,
            'name': item_labels.name_of(item_id) or item_id,
            'kind': kind,
            'count': 0,
            'quality': _int(config.get('quality')),
            'price': _int(config.get('price')),
            'sellable': str(config.get('isSell')) == '1',
            'locked': False,
            'extracted': False,
        })
        row['count'] += count
        # 同一道具可能占多个格子：只要有一格被锁定或已提炼就不能整批出售。
        row['locked'] = row['locked'] or bool(item.get('lock'))
        row['extracted'] = row['extracted'] or _extracted(item)
    capacity = {kind: _int(bag.get(field))
                for kind, field in CAPACITY_FIELDS[location].items()}
    keyfunc = SORTS.get(sort) or SORTS['count']
    return {
        'rows': sorted(rows.values(), key=keyfunc),
        'used': used,
        'capacity': capacity,
    }


def state(info, slot, sort='count'):
    return {
        'role': info.get('name') or '未知',
        'slot': int(slot),
        'sort': sort,
        'bag': location_state(info, 'bag', sort),
        'warehouse': location_state(info, 'warehouse', sort),
        'clean': clean_state(info),
    }


def reenter(flow, slot):
    reply = flow.request(ROUTE_ENTRY, {'index': int(slot), 'userAgent': flow.user_agent})
    if not isinstance(reply, dict) or reply.get('code', 200) != 200 or reply.get('error'):
        detail = reply.get('error') if isinstance(reply, dict) else reply
        raise RuntimeError('重新进入存档失败：%s' % (detail if detail is not None else reply))
    info = reply.get('info')
    if not isinstance(info, dict) or not info.get('uid'):
        raise RuntimeError('重新进入存档失败：缺少角色资料')
    return info


def _moved(raw):
    rows = []
    if not isinstance(raw, list):
        return rows
    for item in raw:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get('id') or '')
        count = _int(item.get('count'))
        if not item_id or count <= 0:
            continue
        rows.append({
            'id': item_id,
            'name': item_labels.name_of(item_id) or item_id,
            'count': count,
        })
    return rows


def _expected(before, moved, source, target):
    expected = {location: dict(before[location]) for location in ('bag', 'warehouse')}
    for row in moved:
        item_id = row['id']
        expected[source][item_id] = expected[source].get(item_id, 0) - row['count']
        expected[target][item_id] = expected[target].get(item_id, 0) + row['count']
    return {
        location: {item_id: count for item_id, count in counts.items() if count > 0}
        for location, counts in expected.items()
    }


def _diff(expected, actual):
    lines = []
    for location, label in (('bag', '背包'), ('warehouse', '仓库')):
        for item_id in sorted(set(expected[location]) | set(actual[location])):
            want = expected[location].get(item_id, 0)
            got = actual[location].get(item_id, 0)
            if want != got:
                name = item_labels.name_of(item_id) or item_id
                lines.append('%s %s(%s)：预期 %d，实际 %d' % (label, name, item_id, want, got))
    return lines[:20]


def _log_state(view):
    log('[背包/仓库] 角色：%s（槽位 %d）' % (view['role'], view['slot']))
    for location, label in (('bag', '背包'), ('warehouse', '普通仓库')):
        part = view[location]
        used = part['used']
        capacity = part['capacity']

        def text(kind):
            limit = capacity.get(kind) or 0
            return '%d/%d' % (used[kind], limit) if limit else str(used[kind])

        log('[背包/仓库] %s：材料 %s，消耗品 %s，共 %d 种' % (
            label, text('材料'), text('消耗品'), len(part['rows'])))
    log('[背包/仓库] 至尊仓库不在本功能范围。')


def merge(flow, info, slot, direction, password='', reload_info=None):
    operate_type, source, target, label = ROUTES[direction]
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    before = inventory(info)
    log('[背包/仓库] 合并前：背包 %d 种 / 仓库 %d 种' % (
        len(before['bag']), len(before['warehouse'])))
    params = {'operateType': operate_type}
    if password:
        params['password'] = password

    log('[背包/仓库] 发送一次合并请求：%s，operateType=%d（%s）' % (
        ROUTE_SYNC, operate_type, label))
    log('[背包/仓库] 一键合并：只处理背包和仓库两边都存在的相同道具，每件道具的全部数量都会转移；'
        '请求只发送一次，失败或超时不会自动重试。')
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(ROUTE_SYNC, params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502
    moved = _moved(reply.get('moved')) if isinstance(reply, dict) else []

    after_info = None
    after = None
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after = inventory(after_info)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    expected = None
    verified = False
    type_mismatch = False
    if after is not None and code == 200 and not server_error and not unknown:
        expected = _expected(before, moved, source, target)
        reply_type = reply.get('operateType') if isinstance(reply, dict) else None
        if reply_type is not None:
            type_mismatch = _int(reply_type) != operate_type
        verified = after == expected and not type_mismatch

    if needs_password:
        note = '服务器返回 502，表示需要二级密码；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '合并请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。'
    elif reconcile_error:
        note = '合并请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；已重新读取存档，未自动重试。' % (code, detail)
    elif type_mismatch:
        note = '服务器返回的 operateType 与请求不一致；请人工核对。'
    elif not verified:
        note = '服务器返回成功，但重新读取后的数量与按 moved 推算的结果不一致；未自动重试。'
    elif moved:
        note = '核对通过：重新进入存档后的数量变化与服务器返回的 moved 一致。'
    else:
        note = '服务器返回无相同道具（moved 为空），重新读取后数量未变化。'

    diff = _diff(expected, after) if expected is not None and after is not None else []
    after_view = state(after_info, slot) if after_info is not None else None
    result = {
        'ok': code == 200 and not server_error and not unknown,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'merge',
        'route': ROUTE_SYNC,
        'direction': direction,
        'label': label,
        'operate_type': operate_type,
        'role': info.get('name') or '未知',
        'slot': int(slot),
        'moved': moved,
        'moved_total': sum(row['count'] for row in moved),
        'source': source,
        'target': target,
        'verify_note': note,
        'diff': diff,
        'state': after_view,
    }
    if moved:
        text = '、'.join('%s×%d' % (row['name'], row['count']) for row in moved[:20])
        if len(moved) > 20:
            text += ' 等 %d 种' % len(moved)
        log('[背包/仓库] 服务器返回已合并：%s' % text)
    elif code == 200:
        log('[背包/仓库] 服务器返回：无相同道具')
    if after_view is not None:
        log('[背包/仓库] 已重新读取存档，当前：背包 %d 种 / 仓库 %d 种' % (
            len(after_view['bag']['rows']), len(after_view['warehouse']['rows'])))
    log('[背包/仓库] 核对：%s' % note)
    return result, before, after


def transfer(flow, info, slot, direction, item_id, count, password='', reload_info=None):
    """点击一件道具：把该道具的全部数量转移到另一侧，只发一次请求。"""
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    route, source, target, label, operate_type = ITEM_ROUTES[direction]
    item_id = str(item_id)
    count = _int(count)
    name = item_labels.name_of(item_id) or item_id
    role = info.get('name') or '未知'
    before = inventory(info)
    available = before[source].get(item_id, 0)
    log('[背包/仓库] 单件转移：%s(%s) ×%d（%s），来源当前共 %d。' % (
        name, item_id, count, label, available))

    def rejected(note):
        log('[背包/仓库] %s' % note)
        return {
            'ok': False, 'verified': False, 'code': None, 'error': None,
            'unknown': False, 'needs_password': False, 'mode': 'item',
            'route': route, 'direction': direction, 'label': label,
            'operate_type': operate_type, 'role': role, 'slot': int(slot),
            'moved': [], 'moved_total': 0, 'source': source, 'target': target,
            'item_id': item_id, 'item_name': name, 'count': count,
            'verify_note': note, 'diff': [], 'state': state(info, slot),
        }, before, before

    if count <= 0:
        return rejected('转移数量无效；未发送请求。')
    if available != count:
        return rejected('页面数量 %d 与服务器最新数量 %d 不一致；未发送请求，请重新读取后再操作。'
                        % (count, available))
    try:
        item_value = int(item_id)
    except ValueError:
        return rejected('道具 id 不是数字，无法发送请求。')

    params = {'itemId': item_value, 'count': count}
    if password:
        params['password'] = password

    # log('[背包/仓库] 发送一次转移请求：%s，itemId=%d，count=%d（%s）' % (
    #     route, item_value, count, label))
    log('请求只发送一次，失败或超时不会自动重试。')
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(route, params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502

    after_info = None
    after = None
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after = inventory(after_info)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    intent = [{'id': item_id, 'name': name, 'count': count}]
    expected = None
    verified = False
    if after is not None and code == 200 and not server_error and not unknown:
        expected = _expected(before, intent, source, target)
        verified = after == expected

    if needs_password:
        note = '服务器返回 502，表示需要二级密码；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '转移请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。'
    elif reconcile_error:
        note = '转移请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；已重新读取存档，未自动重试。' % (code, detail)
    elif not verified:
        note = '服务器返回成功，但重新读取后的数量变化与本次转移数量不一致；未自动重试。'
    else:
        note = '核对通过：%s 的全部 %d 个已转移（来源减少，目标增加）。' % (name, count)

    diff = _diff(expected, after) if expected is not None and after is not None else []
    moved = intent if code == 200 and not server_error and not unknown else []
    after_view = state(after_info, slot) if after_info is not None else state(info, slot)
    result = {
        'ok': code == 200 and not server_error and not unknown,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'item',
        'route': route,
        'direction': direction,
        'label': label,
        'operate_type': operate_type,
        'role': role,
        'slot': int(slot),
        'moved': moved,
        'moved_total': sum(row['count'] for row in moved),
        'source': source,
        'target': target,
        'item_id': item_id,
        'item_name': name,
        'count': count,
        'verify_note': note,
        'diff': diff,
        'state': after_view,
    }
    if moved:
        log('[背包/仓库] 服务器返回成功：%s ×%d' % (name, count))
    if after is not None:
        log('[背包/仓库] 已重新读取存档，当前：背包 %d 种 / 仓库 %d 种' % (
            len(after_view['bag']['rows']), len(after_view['warehouse']['rows'])))
    log('[背包/仓库] 核对：%s' % note)
    return result, before, after


def wallet_of(info):
    """按角色资料字段取常用货币；字段缺失时不猜测，只返回实际存在的。"""
    return {field: _int(info.get(field)) for field in CURRENCY_FIELDS
            if isinstance(info, dict) and info.get(field) is not None}


def _gains(reply, before_wallet, after_wallet):
    """解析响应体 give[] 里 type=="coin" 的收益，并与前后余额比对。

    客户端把整个响应交给 CMD_GIVE_ITEM，GiveItemCmd 只按 give[].subType 入账，
    subType 到角色字段的映射见 UserModelManager.updateMoney。
    """
    raw = reply.get('give') if isinstance(reply, dict) else None
    if not isinstance(raw, list):
        return []
    rows = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get('type') != 'coin':
            continue
        sub_type = str(entry.get('subType') or '')
        amount = _int(entry.get('count'))
        if not sub_type or amount <= 0:
            continue
        field = COIN_FIELDS.get(sub_type, sub_type)
        label = CURRENCY_FIELDS.get(field, sub_type)
        known = field in before_wallet and field in after_wallet
        delta = (after_wallet.get(field, 0) - before_wallet.get(field, 0)) if known else None
        rows.append({
            'subType': sub_type,
            'field': field,
            'name': label,
            'count': amount,
            'before': before_wallet.get(field) if known else None,
            'after': after_wallet.get(field) if known else None,
            'delta': delta,
            'matched': known and delta == amount,
            'known': known,
        })
    return rows


def _wallet_text(gains):
    """把服务器 give 里真正到账的币种写成一句话。"""
    parts = ['%s %+d' % (row['name'], row['count']) for row in gains if row['known']]
    return '、'.join(parts) if parts else '未观察到货币变化'


def sell(flow, info, slot, item_id, count, password='', reload_info=None):
    """出售背包里某种道具的指定数量；不可逆，只发一次请求并重新进入存档核对。"""
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    item_id = str(item_id)
    count = _int(count)
    name = item_labels.name_of(item_id) or item_id
    role = info.get('name') or '未知'
    before = inventory(info)
    available = before['bag'].get(item_id, 0)
    config = _prop_catalog().get(item_id) or {}
    discount = sell_discount()
    price = _int(config.get('price'))
    estimate = int(price * count * discount) if discount is not None and price else None

    def rejected(note):
        log('[背包/仓库] %s' % note)
        return {
            'ok': False, 'verified': False, 'code': None, 'error': None,
            'unknown': False, 'needs_password': False, 'mode': 'sell',
            'route': ROUTE_SELL, 'direction': 'sell', 'label': '出售',
            'operate_type': None, 'role': role, 'slot': int(slot),
            'moved': [], 'moved_total': 0, 'source': 'bag', 'target': None,
            'item_id': item_id, 'item_name': name, 'count': count,
            'quality': _int(config.get('quality')), 'price': price,
            'sellable': str(config.get('isSell')) == '1', 'estimate': estimate,
            'gains': [], 'currency_note': '', 'currency_verified': False,
            'verify_note': note, 'diff': [], 'state': state(info, slot),
        }, before, before

    log('[背包/仓库] 出售：%s(%s) ×%d，背包当前共 %d；预计单价 %d、折扣 %s，实际到账币种以服务器返回为准。' % (
        name, item_id, count, available, price,
        discount if discount is not None else '未知'))

    if count <= 0:
        return rejected('出售数量无效；未发送请求。')
    if available != count:
        return rejected('页面数量 %d 与服务器最新数量 %d 不一致；未发送请求，请重新读取后再操作。'
                        % (count, available))
    if str(config.get('isSell')) != '1':
        return rejected('配置表 Prop.json 标记该道具不可出售（isSell≠1）；未发送请求。')
    slots = [item for key, item in _entries(info, 'bag').items()
             if isinstance(item, dict) and str(item.get('id', key)) == item_id]
    if any(bool(item.get('lock')) for item in slots):
        return rejected('该道具有被锁定的格子，客户端同样禁止出售；未发送请求。')
    if any(_extracted(item) for item in slots):
        return rejected('该道具已提炼（客户端会直接拦截，提炼等级或经验大于 0）；未发送请求。')

    params = {'id': item_id, 'count': count, 'type': SELL_TYPE}
    if password:
        params['password'] = password

    before_wallet = wallet_of(info)
    log('[背包/仓库] 发送一次出售请求：%s，id="%s"，count=%d，type="%s"（出售不可逆，不会自动重试）' % (
        ROUTE_SELL, item_id, count, SELL_TYPE))
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(ROUTE_SELL, params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502

    after_info = None
    after = None
    after_wallet = {}
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after = inventory(after_info)
            after_wallet = wallet_of(after_info)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    intent = [{'id': item_id, 'name': name, 'count': count}]
    succeeded = code == 200 and not server_error and not unknown
    expected = dict(before['bag'])
    expected[item_id] = expected.get(item_id, 0) - count
    expected = {key: value for key, value in expected.items() if value > 0}
    actual_bag = after['bag'] if after is not None else None
    verified = False
    if succeeded and actual_bag is not None:
        verified = actual_bag == expected and after['warehouse'] == before['warehouse']
    gains = _gains(reply, before_wallet, after_wallet) if succeeded else []
    if gains:
        currency_verified = all(row['known'] and row['matched'] for row in gains)
        currency_note = '响应 give 已核对' if currency_verified else '响应 give 与前后余额不一致'
    else:
        currency_verified = False
        currency_note = ('响应未返回 give，只按背包数量核对'
                         if succeeded else '')

    if needs_password:
        note = '服务器返回 502，表示需要二级密码（错误或被忽略）；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '出售请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。'
    elif reconcile_error:
        note = '出售请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；已重新读取存档，未自动重试。' % (code, detail)
    elif not verified:
        note = '服务器返回成功，但重新读取后的背包数量与本次出售数量不一致；未自动重试。'
    else:
        note = '核对通过：%s 减少 %d 个，仓库未变化；%s。' % (name, count, currency_note)

    diff = _diff({'bag': expected, 'warehouse': before['warehouse']},
                 after or {'bag': {}, 'warehouse': {}}) if succeeded else []
    moved = intent if succeeded and verified else []
    after_view = state(after_info, slot) if after_info is not None else state(info, slot)
    result = {
        'ok': succeeded,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'sell',
        'route': ROUTE_SELL,
        'direction': 'sell',
        'label': '出售',
        'operate_type': None,
        'role': role,
        'slot': int(slot),
        'moved': moved,
        'moved_total': sum(row['count'] for row in moved),
        'source': 'bag',
        'target': None,
        'item_id': item_id,
        'item_name': name,
        'count': count,
        'quality': _int(config.get('quality')),
        'price': price,
        'sellable': True,
        'estimate': estimate,
        'gains': gains,
        'currency_verified': currency_verified,
        'currency_note': _wallet_text(gains) if gains else currency_note,
        'verify_note': note,
        'diff': diff,
        'state': after_view,
    }
    if moved:
        log('[背包/仓库] 出售成功：%s ×%d，货币变化：%s' % (
            name, count, result['currency_note'] or '未观察到'))
    if after is not None:
        log('[背包/仓库] 已重新读取存档，当前：背包 %d 种 / 仓库 %d 种' % (
            len(after_view['bag']['rows']), len(after_view['warehouse']['rows'])))
    log('[背包/仓库] 核对：%s' % note)
    return result, before, after


def _item_gains(reply, before_bag, after_bag):
    """解析 give[] 里 type=="item" 的道具收益，并用背包前后数量核对。"""
    raw = reply.get('give') if isinstance(reply, dict) else None
    if not isinstance(raw, list):
        return []
    rows = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get('type') != 'item':
            continue
        item_id = str(entry.get('subType') or '')
        amount = _int(entry.get('count'))
        if not item_id.isdigit() or amount <= 0:
            continue
        before = before_bag.get(item_id, 0)
        after = after_bag.get(item_id, 0)
        rows.append({
            'id': item_id,
            'name': item_labels.name_of(item_id) or item_id,
            'count': amount,
            'before': before,
            'after': after,
            'delta': after - before,
            'matched': after - before == amount,
        })
    return rows


def _removed_rows(before_nodes, after_keys, catalog):
    """按 entityId 对比前后背包，返回被服务器移除的羽毛/灵符明细。"""
    rows = []
    for key, node in before_nodes.items():
        entity_id = _clean_entity(node, key)
        if entity_id in after_keys:
            continue
        quality, _config = _clean_quality(node, catalog)
        rows.append({
            'entityId': entity_id,
            'id': str(node.get('id') or ''),
            'name': str(node.get('name') or item_labels.name_of(str(node.get('id'))) or ''),
            'quality': quality,
            'quality_name': quality_name(quality),
        })
    rows.sort(key=lambda row: (row['quality'] if row['quality'] is not None else 99,
                               row['id'], row['entityId']))
    return rows


def clean_batch(flow, info, slot, kind, qualities, expect_count=None,
                password='', reload_info=None):
    """按品质一次性分解羽毛或出售灵符；不可逆，只发一次请求并重新进入存档核对。"""
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    meta = CLEAN_KINDS[kind]
    title, verb = meta['title'], meta['verb']
    role = info.get('name') or '未知'
    catalog = _clean_catalog(kind)
    span = _quality_range(kind)
    selected = sorted(set(_int(value) for value in (qualities or [])))
    if span is None:
        allowed = []
    else:
        allowed = list(range(span[0], span[1] + 1))
    before_inventory = inventory(info)
    before_wallet = wallet_of(info)
    before_nodes = _clean_nodes(info, kind)
    expected = {}
    expect_yield = 0
    unknown_quality = 0
    for key, node in before_nodes.items():
        if not isinstance(node, dict):
            continue
        quality, config = _clean_quality(node, catalog)
        if quality is None:
            unknown_quality += 1
            continue
        if quality not in selected or _locked(node):
            continue
        entity_id = _clean_entity(node, key)
        expected[entity_id] = (node, config)
        if kind == 'feather':
            expect_yield += _int(config.get('resolveNum'))

    def rejected(note):
        log('[背包/仓库] %s' % note)
        return {
            'ok': False, 'verified': False, 'code': None, 'error': None,
            'unknown': False, 'needs_password': False, 'mode': 'clean',
            'action': kind, 'label': '%s%s' % (title, verb), 'route': meta['route'],
            'role': role, 'slot': int(slot), 'qualities': selected,
            'quality_names': [quality_name(value) for value in selected],
            'removed': [], 'moved': [], 'removed_total': 0, 'expect_count': expect_count,
            'expect_total': len(expected), 'unexpected': [], 'remaining': [],
            'item_gains': [], 'gains': [], 'currency_verified': False,
            'currency_note': '', 'reward_note': '', 'unknown_quality': unknown_quality,
            'verify_note': note, 'diff': [], 'state': state(info, slot),
        }, before_inventory, before_inventory

    if not selected:
        return rejected('没有选择品质；未发送请求。')
    if any(value not in allowed for value in selected):
        return rejected('所选品质超出客户端弹窗范围 %s；未发送请求。' % (
            '%d-%d' % (span[0], span[1]) if span else '未知'))
    label_text = '、'.join(quality_name(value) for value in selected)
    log('[背包/仓库] 按品质%s%s：%s，可执行 %d 件%s。' % (
        verb, title, label_text, len(expected),
        '，预计获得 %d 个羽枝' % expect_yield if kind == 'feather' and expect_yield else ''))
    if unknown_quality:
        log('[背包/仓库] 另有 %d 件%s在配置表中查不到品质，不参与本次操作也不会被选中。' % (
            unknown_quality, title))
    if not expected:
        return rejected('所选品质下没有未锁定的%s；未发送请求。' % title)
    if expect_count is not None and _int(expect_count) != len(expected):
        return rejected('页面显示 %d 件，服务器最新为 %d 件；未发送请求，请重新读取后再操作。' % (
            _int(expect_count), len(expected)))

    params = {'qualitys': selected}
    if password:
        params['password'] = password
    log('[背包/仓库] 发送一次%s请求：%s，qualitys=%s（%s不可逆，失败或超时不会自动重试）' % (
        meta['verb'], meta['route'], selected, meta['verb']))
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(meta['route'], params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502

    after_info = None
    after_inventory = None
    after_wallet = {}
    after_nodes = {}
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after_inventory = inventory(after_info)
            after_wallet = wallet_of(after_info)
            after_nodes = _clean_nodes(after_info, kind)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    succeeded = code == 200 and not server_error and not unknown
    removed = _removed_rows(before_nodes, set(after_nodes), catalog) if after_inventory is not None else []
    removed_ids = {row['entityId'] for row in removed}
    unexpected = sorted(removed_ids - set(expected))
    remaining = sorted(set(expected) - removed_ids)
    added = sorted({_clean_entity(node, key) for key, node in after_nodes.items()
                    if isinstance(node, dict)} - {_clean_entity(node, key)
                                                   for key, node in before_nodes.items()
                                                   if isinstance(node, dict)})
    server_ids = None
    if isinstance(reply, dict) and isinstance(reply.get('ids'), list):
        server_ids = {str(value) for value in reply.get('ids')}
    ids_match = server_ids is None or server_ids == removed_ids
    verified = bool(succeeded and after_inventory is not None and not unexpected
                    and not remaining and not added and ids_match)

    item_gains = _item_gains(reply, before_inventory['bag'],
                             after_inventory['bag']) if succeeded and after_inventory else []
    gains = _gains(reply, before_wallet, after_wallet) if succeeded else []
    if gains:
        currency_verified = all(row['known'] and row['matched'] for row in gains)
    else:
        currency_verified = False
    currency_note = _wallet_text(gains) if gains else '未观察到货币变化'
    if kind == 'feather':
        reward_note = '；'.join('%s ×%d' % (row['name'], row['count']) for row in item_gains) \
                      or '响应未返回道具收益'
        if item_gains and not all(row['matched'] for row in item_gains):
            reward_note += '（与背包前后数量不一致）'
    else:
        reward_note = currency_note

    moved_map = {}
    for row in removed:
        key = (row['id'], row['name'], row['quality'])
        moved_map[key] = moved_map.get(key, 0) + 1
    moved = [{'id': key[0], 'name': key[1], 'quality': key[2],
              'quality_name': quality_name(key[2]), 'count': count}
             for key, count in moved_map.items()]
    moved.sort(key=lambda row: (row['quality'] if row['quality'] is not None else 99,
                                row['id']))

    if needs_password:
        note = '服务器返回 502，表示需要二级密码；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '%s请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。' % meta['verb']
    elif reconcile_error:
        note = '请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；未自动重试。' % (code, detail)
    elif unexpected:
        note = '有 %d 件不在所选品质/可执行范围内的%s也被移除；请人工核对。' % (
            len(unexpected), title)
    elif remaining:
        note = '所选品质下仍有 %d 件%s未被移除（可能被锁定或服务器跳过）；请人工核对。' % (
            len(remaining), title)
    elif added:
        note = '操作后背包多出 %d 件%s，与客户端预期不符；请人工核对。' % (len(added), title)
    elif not ids_match:
        note = '服务器返回的 ids 与实际移除的实体不一致；请人工核对。'
    else:
        note = '核对通过：%s已移除 %d 件，%s。' % (title, len(removed), reward_note)

    diff = []
    after_view = state(after_info, slot) if after_info is not None else state(info, slot)
    result = {
        'ok': succeeded,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'clean',
        'action': kind,
        'label': '%s%s' % (title, verb),
        'route': meta['route'],
        'role': role,
        'slot': int(slot),
        'qualities': selected,
        'quality_names': [quality_name(value) for value in selected],
        'removed': removed,
        'moved': moved,
        'removed_total': len(removed),
        'expect_count': expect_count,
        'expect_total': len(expected),
        'expect_yield': expect_yield,
        'unexpected': unexpected,
        'remaining': remaining,
        'added': added,
        'item_gains': item_gains,
        'gains': gains,
        'currency_verified': currency_verified,
        'currency_note': currency_note,
        'reward_note': reward_note,
        'unknown_quality': unknown_quality,
        'verify_note': note,
        'diff': diff,
        'state': after_view,
    }
    if removed:
        text = '、'.join('%s %s×%d' % (row['quality_name'], row['name'], row['count'])
                         for row in moved[:20])
        if len(moved) > 20:
            text += ' 等 %d 种' % len(moved)
        log('[背包/仓库] 服务器已移除：%s' % text)
    log('[背包/仓库] 核对：%s' % note)
    return result, before_inventory, after_inventory


def sell_rune(flow, info, slot, entity_id, password='', reload_info=None):
    """出售背包里的单个灵符；不可逆，只发一次 sellObject 并重新进入存档核对。

    客户端 MagicRuneMediator 右键出售走 SellItemCmd：非 item 类型用 entityId 作为
    id，type 取道具节点的 type（灵符为 "rune"），count 由数量面板给出（单件为 1）。
    """
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    entity_id = str(entity_id or '')
    meta = CLEAN_KINDS['rune']
    catalog = _clean_catalog('rune')
    role = info.get('name') or '未知'
    before_nodes = _clean_nodes(info, 'rune')
    node = None
    for key, value in before_nodes.items():
        if isinstance(value, dict) and _clean_entity(value, key) == entity_id:
            node = value
            break
    config = {}
    item_id = ''
    name = '灵符'
    quality = None
    part_text = ''
    power = None
    locked = False
    price = 0
    if isinstance(node, dict):
        item_id = str(node.get('id') or '')
        config = catalog.get(item_id) if isinstance(catalog.get(item_id), dict) else {}
        quality, _ = _clean_quality(node, catalog)
        if quality is None:
            try:
                quality = int(node.get('quality'))
            except (TypeError, ValueError):
                quality = None
        name = (node.get('name') or config.get('name')
                or item_labels.name_of(item_id) or ('灵符 ' + entity_id))
        part_text = wd.rune_part_text(node.get('part') if node.get('part') is not None
                                      else config.get('part'))
        power = wd.item_power(node)
        locked = _locked(node)
        price = _int(config.get('price'))

    def rejected(note):
        log('[背包/仓库] %s' % note)
        return {
            'ok': False, 'verified': False, 'code': None, 'error': None,
            'unknown': False, 'needs_password': False, 'mode': 'rune-sell',
            'action': 'rune', 'label': '灵符出售', 'route': ROUTE_SELL,
            'role': role, 'slot': int(slot),
            'item_id': item_id or entity_id, 'item_name': name,
            'rune_entity_id': entity_id, 'quality': quality,
            'quality_name': quality_name(quality), 'part_text': part_text,
            'power': power, 'price': price,
            'removed': [], 'moved': [], 'moved_total': 0,
            'gains': [], 'currency_note': '', 'currency_verified': False,
            'reward_note': '', 'verify_note': note, 'diff': [],
            'state': state(info, slot),
        }

    if not entity_id or not isinstance(node, dict):
        return rejected('背包里找不到该灵符（entityId %s），可能已被出售或镶嵌；未发送请求。'
                        % (entity_id or '空'))
    if locked:
        return rejected('该灵符已锁定，客户端同样禁止出售；未发送请求。')

    params = {'id': entity_id, 'count': 1, 'type': SELL_RUNE_TYPE}
    if password:
        params['password'] = password
    before_wallet = wallet_of(info)
    log('[背包/仓库] 出售单个灵符：%s（%s，%s，战力 %s），背包当前共 %d 件。' % (
        name, entity_id, part_text or '孔位未知', power if power is not None else '未下发',
        len(before_nodes)))
    log('[背包/仓库] 发送一次出售请求：%s，id="%s"，count=1，type="%s"（出售不可逆，不会自动重试）' % (
        ROUTE_SELL, entity_id, SELL_RUNE_TYPE))
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(ROUTE_SELL, params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502

    after_info = None
    after_nodes = {}
    after_wallet = {}
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after_nodes = _clean_nodes(after_info, 'rune')
            after_wallet = wallet_of(after_info)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    before_ids = {_clean_entity(value, key) for key, value in before_nodes.items()
                  if isinstance(value, dict)}
    after_ids = {_clean_entity(value, key) for key, value in after_nodes.items()
                 if isinstance(value, dict)}
    removed_ids = before_ids - after_ids
    added_ids = after_ids - before_ids
    server_id = (str(reply.get('id')) if isinstance(reply, dict)
                 and reply.get('id') is not None else None)
    id_match = server_id is None or server_id == entity_id
    succeeded = code == 200 and not server_error and not unknown
    verified = bool(succeeded and after_info is not None
                    and removed_ids == {entity_id} and not added_ids and id_match)
    gains = _gains(reply, before_wallet, after_wallet) if succeeded else []
    if gains:
        currency_verified = all(row['known'] and row['matched'] for row in gains)
        currency_note = '响应 give 已核对' if currency_verified else '响应 give 与前后余额不一致'
    else:
        currency_verified = False
        currency_note = ('响应未返回 give，只按背包移除核对' if succeeded else '')

    if needs_password:
        note = '服务器返回 502，表示需要二级密码；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '出售请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。'
    elif reconcile_error:
        note = '出售请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；已重新读取存档，未自动重试。' % (code, detail)
    elif removed_ids != {entity_id}:
        note = ('服务器返回成功，但背包里被移除的灵符与本次目标不一致（移除 %d 件、新增 %d 件）；'
                '请人工核对。' % (len(removed_ids), len(added_ids)))
    elif added_ids:
        note = '操作后背包多出 %d 个灵符，与预期不符；请人工核对。' % len(added_ids)
    elif not id_match:
        note = '服务器返回的 id 与本次灵符 entityId 不一致；请人工核对。'
    else:
        note = '核对通过：%s 已从背包移除，%s。' % (name, currency_note)

    removed = [{'entityId': entity_id, 'id': item_id, 'name': name,
                'quality': quality, 'quality_name': quality_name(quality),
                'count': 1}] if succeeded and entity_id in removed_ids else []
    moved = removed if verified else []
    after_view = state(after_info, slot) if after_info is not None else state(info, slot)
    result = {
        'ok': succeeded,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'rune-sell',
        'action': 'rune',
        'label': '灵符出售',
        'route': ROUTE_SELL,
        'role': role,
        'slot': int(slot),
        'item_id': item_id or entity_id,
        'item_name': name,
        'rune_entity_id': entity_id,
        'quality': quality,
        'quality_name': quality_name(quality),
        'part_text': part_text,
        'power': power,
        'price': price,
        'removed': removed,
        'moved': moved,
        'moved_total': sum(row['count'] for row in moved),
        'gains': gains,
        'currency_note': currency_note,
        'currency_verified': currency_verified,
        'reward_note': currency_note if gains else '未观察到货币变化',
        'verify_note': note,
        'diff': [],
        'state': after_view,
    }
    log('[背包/仓库] 核对：%s' % note)
    return result


def discard_feather(flow, info, slot, entity_id, password='', reload_info=None):
    """分解背包里的单根羽毛；不可逆，只发一次 discard 并重新进入存档核对。

    客户端 WingFeatherMediator 点击羽毛走 WingProxy.featherDiscard：
    scene.wingHandler.discard，请求体 {"entityId": entityId}；回包用
    featherEntityId 标记对象，give[] 里是羽枝（Feather.resolveNum 决定数量）。
    """
    if reload_info is None:
        raise ValueError('必须提供存档刷新函数')
    entity_id = str(entity_id or '')
    catalog = _clean_catalog('feather')
    role = info.get('name') or '未知'
    before_nodes = _clean_nodes(info, 'feather')
    node = None
    for key, value in before_nodes.items():
        if isinstance(value, dict) and _clean_entity(value, key) == entity_id:
            node = value
            break
    config = {}
    item_id = ''
    name = '羽毛'
    quality = None
    resolve_num = 0
    locked = False
    if isinstance(node, dict):
        item_id = str(node.get('id') or '')
        config = catalog.get(item_id) if isinstance(catalog.get(item_id), dict) else {}
        quality, _ = _clean_quality(node, catalog)
        if quality is None:
            try:
                quality = int(node.get('quality'))
            except (TypeError, ValueError):
                quality = None
        name = (node.get('name') or config.get('name')
                or item_labels.name_of(item_id) or ('羽毛 ' + entity_id))
        resolve_num = _int(config.get('resolveNum'))
        locked = _locked(node)

    def rejected(note):
        log('[背包/仓库] %s' % note)
        return {
            'ok': False, 'verified': False, 'code': None, 'error': None,
            'unknown': False, 'needs_password': False, 'mode': 'feather-discard',
            'action': 'feather', 'label': '羽毛分解', 'route': ROUTE_DISCARD_FEATHER,
            'role': role, 'slot': int(slot),
            'item_id': item_id or entity_id, 'item_name': name,
            'feather_entity_id': entity_id, 'quality': quality,
            'quality_name': quality_name(quality), 'resolve_num': resolve_num,
            'removed': [], 'moved': [], 'moved_total': 0,
            'item_gains': [], 'gains': [], 'currency_verified': False,
            'currency_note': '', 'reward_note': '', 'verify_note': note,
            'diff': [], 'state': state(info, slot),
        }

    if not entity_id or not isinstance(node, dict):
        return rejected('背包里找不到该羽毛（entityId %s），可能已被分解；未发送请求。'
                        % (entity_id or '空'))
    if locked:
        return rejected('该羽毛已锁定，客户端同样禁止分解；未发送请求。')

    params = {'entityId': entity_id}
    if password:
        params['password'] = password
    before_inventory = inventory(info)
    log('[背包/仓库] 分解单根羽毛：%s（%s，%s，预计羽枝 ×%d），背包当前共 %d 根。' % (
        name, entity_id, quality_name(quality), resolve_num, len(before_nodes)))
    log('[背包/仓库] 发送一次分解请求：%s，entityId="%s"（分解不可逆，不会自动重试）' % (
        ROUTE_DISCARD_FEATHER, entity_id))
    reply = None
    unknown = False
    request_error = None
    try:
        reply = flow.request(ROUTE_DISCARD_FEATHER, params, timeout=15)
    except Exception as exc:
        unknown = True
        request_error = str(exc)
        log('[背包/仓库] 请求结果未知：%s；不重发，重新进入存档核对。' % exc)
        time.sleep(2)

    code = None
    if isinstance(reply, dict) and reply.get('code') is not None:
        code = _int(reply.get('code'))
    server_error = reply.get('error') if isinstance(reply, dict) else None
    needs_password = code == 502

    after_info = None
    after_nodes = {}
    after_inventory = None
    reconcile_error = None
    if not needs_password:
        try:
            after_info = reload_info()
            after_nodes = _clean_nodes(after_info, 'feather')
            after_inventory = inventory(after_info)
        except Exception as exc:
            reconcile_error = str(exc)
            log('[背包/仓库] 重新进入存档核对失败：%s' % exc)

    before_ids = {_clean_entity(value, key) for key, value in before_nodes.items()
                  if isinstance(value, dict)}
    after_ids = {_clean_entity(value, key) for key, value in after_nodes.items()
                 if isinstance(value, dict)}
    removed_ids = before_ids - after_ids
    added_ids = after_ids - before_ids
    server_id = (str(reply.get('featherEntityId')) if isinstance(reply, dict)
                 and reply.get('featherEntityId') is not None else None)
    id_match = server_id is None or server_id == entity_id
    succeeded = code == 200 and not server_error and not unknown
    verified = bool(succeeded and after_info is not None
                    and removed_ids == {entity_id} and not added_ids and id_match)
    item_gains = (_item_gains(reply, before_inventory['bag'], after_inventory['bag'])
                  if succeeded and after_inventory is not None else [])
    reward_note = '；'.join('%s ×%d' % (row['name'], row['count']) for row in item_gains) \
                  or '响应未返回道具收益'
    if item_gains and not all(row['matched'] for row in item_gains):
        reward_note += '（与背包前后数量不一致）'

    if needs_password:
        note = '服务器返回 502，表示需要二级密码；本次没有执行，也没有自动重试。'
    elif unknown:
        note = '分解请求超时或断线，结果未知；已重新进入存档读取一次，未自动重发。'
    elif reconcile_error:
        note = '分解请求已发出，但重新进入存档失败：%s；未自动重试，请手动刷新。' % reconcile_error
    elif code != 200 or server_error is not None:
        detail = server_error if server_error is not None else '无错误文本'
        note = '服务器返回 code=%s（%s）；已重新读取存档，未自动重试。' % (code, detail)
    elif removed_ids != {entity_id}:
        note = ('服务器返回成功，但背包里被移除的羽毛与本次目标不一致（移除 %d 根、新增 %d 根）；'
                '请人工核对。' % (len(removed_ids), len(added_ids)))
    elif added_ids:
        note = '操作后背包多出 %d 根羽毛，与预期不符；请人工核对。' % len(added_ids)
    elif not id_match:
        note = '服务器返回的 featherEntityId 与本次目标不一致；请人工核对。'
    else:
        note = '核对通过：%s 已从背包移除，%s。' % (name, reward_note)

    removed = [{'entityId': entity_id, 'id': item_id, 'name': name,
                'quality': quality, 'quality_name': quality_name(quality),
                'count': 1}] if succeeded and entity_id in removed_ids else []
    moved = removed if verified else []
    after_view = state(after_info, slot) if after_info is not None else state(info, slot)
    result = {
        'ok': succeeded,
        'verified': verified,
        'code': code,
        'error': str(server_error) if server_error is not None else request_error,
        'unknown': unknown,
        'needs_password': needs_password,
        'mode': 'feather-discard',
        'action': 'feather',
        'label': '羽毛分解',
        'route': ROUTE_DISCARD_FEATHER,
        'role': role,
        'slot': int(slot),
        'item_id': item_id or entity_id,
        'item_name': name,
        'feather_entity_id': entity_id,
        'quality': quality,
        'quality_name': quality_name(quality),
        'resolve_num': resolve_num,
        'removed': removed,
        'moved': moved,
        'moved_total': sum(row['count'] for row in moved),
        'item_gains': item_gains,
        'gains': [],
        'currency_verified': False,
        'currency_note': '',
        'reward_note': reward_note,
        'verify_note': note,
        'diff': [],
        'state': after_view,
    }
    log('[背包/仓库] 核对：%s' % note)
    return result


def _quality_list(text):
    values = []
    for part in str(text).split(','):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise argparse.ArgumentTypeError('品质数值必须是整数：' + part)
        values.append(int(part))
    if not values:
        raise argparse.ArgumentTypeError('至少要选一个品质')
    return sorted(set(values))


def _slot_arg(text):
    """槽位是界面传进来的外部输入，越界要在登录前就报清楚。"""
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError('存档槽位必须是 0-7 的整数')
    if not 0 <= value <= 7:
        raise argparse.ArgumentTypeError('存档槽位超出范围：' + str(value))
    return value


def main():
    parser = argparse.ArgumentParser(
        description='背包与普通仓库：读取、单件全部数量转移、一键合并、出售')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--query', action='store_true', help='只读取背包与仓库状态')
    group.add_argument('--merge', choices=sorted(ROUTES), help='一键合并方向')
    group.add_argument('--move-item', metavar='ITEM_ID', help='单件转移：道具 id')
    group.add_argument('--sell-item', metavar='ITEM_ID', help='出售：背包道具 id（不可逆）')
    group.add_argument('--sell-rune', metavar='ENTITY_ID',
                       help='出售：单个背包灵符的 entityId（不可逆）')
    group.add_argument('--discard-feather', metavar='ENTITY_ID',
                       help='分解：单根背包羽毛的 entityId（不可逆）')
    group.add_argument('--clean-feather', action='store_true',
                       help='按品质一键分解背包羽毛（不可逆）')
    group.add_argument('--clean-rune', action='store_true',
                       help='按品质一键出售背包未锁定灵符（不可逆）')
    parser.add_argument('--direction', choices=sorted(ITEM_ROUTES),
                        help='单件转移方向，只能与 --move-item 一起使用')
    parser.add_argument('--count', type=int,
                        help='单件转移/出售时页面显示的全部数量，用于与服务器最新数量核对')
    parser.add_argument('--qualities', type=_quality_list,
                        help='按品质清理：逗号分隔的品质数值，如 1,2,3')
    parser.add_argument('--expect-count', type=int,
                        help='按品质清理：页面显示的可执行件数，用于与服务器最新数量核对')
    parser.add_argument('--sort', choices=sorted(SORTS), default='count',
                        help='读取时的排序方式：count 数量倒序 / quality 品质倒序 / id / name')
    parser.add_argument('--slot', type=_slot_arg, metavar='0-7',
                        help='本次使用的存档槽位；不传则用账号文件里的 record_index')
    parser.add_argument('--confirm', action='store_true', help='确认发送转移/合并/出售请求')
    parser.add_argument('--password', default='', help='二级密码；只随本次请求发送')
    args = parser.parse_args()
    if args.merge and not args.confirm:
        parser.error('一键合并需要显式传入 --confirm')
    if args.move_item:
        if not args.confirm:
            parser.error('单件转移需要显式传入 --confirm')
        if not args.direction:
            parser.error('单件转移需要传入 --direction')
    elif args.direction:
        parser.error('--direction 只能与 --move-item 一起使用')
    if args.sell_item:
        if not args.confirm:
            parser.error('出售不可逆，需要显式传入 --confirm')
        if args.direction:
            parser.error('--direction 不能与 --sell-item 一起使用')
    if args.sell_rune:
        if not args.confirm:
            parser.error('出售灵符不可逆，需要显式传入 --confirm')
        if args.direction:
            parser.error('--direction 不能与 --sell-rune 一起使用')
    if args.discard_feather:
        if not args.confirm:
            parser.error('分解羽毛不可逆，需要显式传入 --confirm')
        if args.direction:
            parser.error('--direction 不能与 --discard-feather 一起使用')
    clean_kind = 'feather' if args.clean_feather else 'rune' if args.clean_rune else None
    if clean_kind:
        if not args.confirm:
            parser.error('按品质清理不可逆，需要显式传入 --confirm')
        if args.direction:
            parser.error('--direction 不能与按品质清理一起使用')
        if not args.qualities:
            parser.error('按品质清理需要传入 --qualities')
        if args.count is not None:
            parser.error('--count 不能与按品质清理一起使用，请用 --expect-count')
    else:
        if args.qualities:
            parser.error('--qualities 只能与 --clean-feather / --clean-rune 一起使用')
        if args.expect_count is not None:
            parser.error('--expect-count 只能与 --clean-feather / --clean-rune 一起使用')
    # --count 只对单件转移/出售有意义：页面显示的全部数量，用于和服务器最新数量核对。
    if (args.move_item or args.sell_item) and args.count is None:
        parser.error('单件转移/出售需要传入 --count')
    if args.count is not None and not (args.move_item or args.sell_item):
        parser.error('--count 只能与 --move-item 或 --sell-item 一起使用')
    if not args.query and not args.merge and not args.move_item and not args.sell_item \
            and not args.sell_rune and not args.discard_feather and not clean_kind:
        args.query = True

    import daily_auto as da

    # 槽位以调用方显式传入为准：账号文件里的 record_index 只是兜底，
    # 避免界面上是 A 存档、背包却读到人家里留下的 B 存档。
    slot = int(da.RECORD_INDEX if args.slot is None else args.slot)
    source = '账号文件' if args.slot is None else '界面指定'
    flow = None
    try:
        log('[背包/仓库] 登录并进入存档槽 %d（%s）…' % (slot, source))
        flow, info = da.login(slot)
        if clean_kind:
            result, *_ = clean_batch(flow, info, slot, clean_kind, args.qualities,
                                     args.expect_count, args.password,
                                     lambda: reenter(flow, slot))
            emit('BW_RESULT', result)
            return 0
        if args.sell_rune:
            result = sell_rune(flow, info, slot, args.sell_rune, args.password,
                               lambda: reenter(flow, slot))
            emit('BW_RESULT', result)
            return 0
        if args.discard_feather:
            result = discard_feather(flow, info, slot, args.discard_feather,
                                     args.password, lambda: reenter(flow, slot))
            emit('BW_RESULT', result)
            return 0
        if args.move_item or args.sell_item:
            selling = bool(args.sell_item)
            result, *_ = (
                sell(flow, info, slot, args.sell_item, args.count, args.password,
                     lambda: reenter(flow, slot)) if selling else
                transfer(flow, info, slot, args.direction, args.move_item, args.count,
                         args.password, lambda: reenter(flow, slot)))
            emit('BW_RESULT', result)
            return 0
        if args.merge:
            result, *_ = merge(flow, info, slot, args.merge, args.password,
                               lambda: reenter(flow, slot))
            emit('BW_RESULT', result)
            return 0
        view = state(info, slot, args.sort)
        _log_state(view)
        emit('BW_STATE', view)
        return 0
    except (Exception, SystemExit) as exc:
        log('[背包/仓库] 执行失败：%s' % exc)
        emit('BW_ERROR', {'error': str(exc),
                          'direction': args.direction or args.merge
                                     or ('sell' if args.sell_item else '')
                                     or ('rune' if args.sell_rune else '')
                                     or ('feather' if args.discard_feather else '')
                                     or (clean_kind or '')})
        return 1
    finally:
        if flow is not None:
            flow.disconnect()


if __name__ == '__main__':
    raise SystemExit(main())
