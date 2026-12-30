"""双11抽神汪（抽狗）活动数据：只读配置 + 阶段判断。

活动编号每年都变，不写死，按 Activity.json 自动发现最新一期：
  posName 含 double11Dog__0      -> 抽奖期活动（历年「XXXX买就送活动」）；
  posName 含 double11Dog__1      -> 瓜分元宝分享活动（与抽奖同期）；
  名称=双11奖金池元宝领取        -> 领奖期活动（抽奖结束次日开始）。
多期命中取 shelfTime 最新的一期；下期活动配置一同步就自动接管。
"""

import os
import sys
from datetime import datetime

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import activity_welfare_data as welfare

DRAW_POS = 'double11Dog__0'
CLAIM_NAME = '双11奖金池元宝领取'
ABSENT = (None, -1, '-1', '')


def _activities():
    return welfare.read_json(welfare.table_path('Activity.json'))


def _stamp(row):
    """shelfTime -> 可比较时间；解析不了按最小值处理（旧期压不过新一期）。"""
    try:
        return welfare.parse_time(row.get('shelfTime'))
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=welfare.ZONE)


def _latest(rows, pred):
    """符合条件且 shelfTime 最新的一期；没有命中返回 {}。"""
    matches = [row for row in rows.values() if isinstance(row, dict) and pred(row)]
    return max(matches, key=_stamp, default={})


def _has_pos(row, tag):
    return tag in str(row.get('posName') or '')


def _common():
    rows = welfare.read_json(welfare.table_path('Double11Common.json'))
    return rows.get('1') or {}


def config():
    """抽奖基础配置：每日次数、概率、神汪列表。"""
    common = _common()
    dogs = welfare.read_json(welfare.table_path('Double11Dog.json'))
    probabilities = [int(part) for part in welfare._split(common.get('probability'))
                     if part.lstrip('-').isdigit()]
    rows = []
    for index, (key, cfg) in enumerate(sorted(dogs.items(), key=lambda item: int(item[0]))):
        rows.append({
            'id': int(cfg.get('id') or key),
            'name': cfg.get('name') or ('神汪%s' % key),
            'subType': cfg.get('consume_subType'),
            'propId': int(cfg.get('propId') or 0),
            'poolYuanbao': int(cfg.get('pool_yuanbao') or 0),
            'probability': probabilities[index] if index < len(probabilities) else None,
        })
    return {
        'dailyDrawNum': int(common.get('dailyDrawNum') or 0),
        'dailyPresentDrawNum': int(common.get('dailyPresentDrawNum') or 0),
        'drawType': common.get('draw_type'),
        'dogs': rows,
    }


def _window(row, now):
    return {'start': row.get('shelfTime'), 'end': row.get('underTime'),
            'showEnd': row.get('showUnderTime') or row.get('underTime'),
            'state': welfare.dated_state(row, now) if row else '配置缺失'}


def _phase(draw, claim, now):
    if not draw:
        return 'missing'
    if welfare.dated_state(draw, now) == '商品日期在期内':
        return 'draw'
    if claim and welfare.dated_state(claim, now) == '商品日期在期内':
        return 'claim'
    try:
        start = welfare.parse_time(draw.get('shelfTime'))
    except (TypeError, ValueError):
        return 'unknown'
    return 'before' if now < start else 'closed'


PHASE_TEXT = {
    'before': '未开始', 'draw': '抽奖期', 'claim': '领元宝期',
    'closed': '已结束', 'missing': '配置缺失', 'unknown': '日期待核对',
}


def activity(now=None):
    """当前抽神汪阶段与神汪列表；供活动福利页展示。"""
    now = welfare._now(now)
    rows = _activities()
    draw_row = _latest(rows, lambda row: _has_pos(row, DRAW_POS))
    claim_row = _latest(rows, lambda row: str(row.get('name') or '') == CLAIM_NAME)
    cfg = config()
    phase = _phase(draw_row, claim_row, now)
    return {
        'id': draw_row.get('id'), 'claimId': claim_row.get('id'),
        'name': draw_row.get('name') or '抽神汪活动',
        'claimName': claim_row.get('name') or CLAIM_NAME,
        'phase': phase, 'phaseText': PHASE_TEXT.get(phase, phase),
        'draw': _window(draw_row, now), 'claim': _window(claim_row, now),
        'dailyDrawNum': cfg['dailyDrawNum'],
        'dailyPresentDrawNum': cfg['dailyPresentDrawNum'],
        'dogs': cfg['dogs'],
    }


if __name__ == '__main__':
    info = activity()
    print('%s：%s（抽奖 %s → %s；领奖 %s → %s）' % (
        info['name'], info['phaseText'],
        info['draw']['start'], info['draw']['end'],
        info['claim']['start'], info['claim']['end']))
    for dog in info['dogs']:
        print('  %s 概率 %s%% 奖池元宝 %s' % (dog['name'], dog['probability'], dog['poolYuanbao']))
