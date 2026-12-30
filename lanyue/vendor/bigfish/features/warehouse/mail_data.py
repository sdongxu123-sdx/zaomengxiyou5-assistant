# -*- coding: utf-8 -*-
"""邮箱：路由常量、邮件归一化与附件/货币名称解析。

字段语义来源是客户端 47.6 的 modules/mail 与 com/ywxgame/models/vo/MailVo.as，
服务端实现不在仓库，凡客户端未消费的下发字段一律原样保留在 raw 里。
邮件正文按纯文本处理，绝不透传 HTML。
"""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import item_labels

from runtime_paths import res_roots, table_dirs

HERE = Path(__file__).resolve().parents[2]
CONFIG_DIRS = tuple(table_dirs('feature_config')) + tuple(
    res_roots('附件', '配置表_20261012_1'))
ZONE = timezone(timedelta(hours=8))

GET_ROUTE = 'scene.mailHandler.getAllMail'
CLAIM_ROUTE = 'scene.mailHandler.getAndRemoveMail'

# coin 类 subType -> 存档 info 上的角色字段；映射关系取自客户端
# models/managers/UserModelManager.as 的 updateMoney 分支与
# modules/utils/prop/ItemType.as:228-252 的 moneyData 列表。
# 显示名不在这里手抄，统一由 _coin_label() 现读 ObjectType.describe，
# 那正是客户端 Unify.getMoneyName 用的同一张表。
COIN_FIELDS = {
    'spirit': 'spirit',
    'ticket': 'pointTicket',
    'yuanbao': 'yuanbao',
    'rechargeMoney': 'rechargeMoney',
    'rechargeMoney2': 'rechargeMoney2',
    'arenaMoney': 'arenaMoney',
    'petArenaMoney': 'petArenaMoney',
    'petBtlMoney': 'petBtlM',
    'energy': 'energy',
    'sweepEnergy': 'sweepEnergy',
    'fairyMoney': 'fairyMoney',
    'unionMoney': 'unionMoney',
    'dailyTaskMoney': 'dailyTaskMoney',
    'haloMoney': 'haloMoney',
    'baoquan': 'baoquan',
    'chapterEnergy': 'chapterEnergy',
    'holidayMoney': 'holidayMoney',
    'trialStone': 'trialStone',
    'jingshu': 'jingshu',
    'lingyu': 'lingyu',
    'gutou': 'gutou',
    'quxiefu': 'quxiefu',
    'petLeitaiPoint': 'petLeitaiPoint',
    'petJingcaiPoint': 'petJingcaiPoint',
    # 4.80 灵宠塔 PVE 结算新增，客户端落在 PlayerInfoVO.petPveEXP
    'petLockerPveEXP': 'petPveEXP',
    'achievementPoints': 'achievementPoints',
    'yuanxiaoMoney': 'yuanxiaoMoney',
    'workersMoney': 'workersMoney',
    'teacherMoney': 'teacherMoney',
    'studentMoney': 'studentMoney',
    'exp': 'exp',
    'dailyTaskExp': 'dailyTaskExp',
    'growthExp': 'growthExp',
    'duelPoint': 'duelPoint',
}
# getUserInfo 里的账号级余额，与存档内角色字段分开记录。
USER_FIELDS = {'ticket': '账号点券', 'yuanbao': '账号元宝',
               'spirit': '账号灵魂', 'rechargeMoney': '账号充值点券'}

# 与客户端 ItemType.isSeven 的入包类型保持一致（modules/utils/prop/ItemType.as:165-188）。
_BAG_TYPES = ('item', 'equipment', 'fashion', 'amulet', 'title', 'wing',
              'fairy', 'feather', 'card', 'rune', 'formationFlag', 'petElf',
              'petBtlFuLu', 'petBtlTianFu', 'weaponSpirit', 'emoji')


def _config_path(name):
    for folder in CONFIG_DIRS:
        path = Path(folder) / name
        if path.is_file():
            return path
    raise FileNotFoundError('缺少配置：%s' % name)


def _read_json(name):
    return json.loads(_config_path(name).read_text(encoding='utf-8-sig'))


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


_object_types = None


def object_types():
    """{subType: {'type','propId','describe'}}，用于把邮件附件币种翻译成名称。"""
    global _object_types
    if _object_types is None:
        try:
            rows = _read_json('ObjectType.json')
        except (OSError, ValueError):
            rows = {}
        result = {}
        for row in rows.values():
            if not isinstance(row, dict):
                continue
            sub_type = str(row.get('subType') or '').strip()
            if sub_type:
                result.setdefault(sub_type, {'type': str(row.get('type') or ''),
                                             'propId': _int(row.get('propId'), -1),
                                             'describe': str(row.get('describe') or '').strip()})
        _object_types = result
    return _object_types


def prop_name(item_id):
    """道具 id 的中文名，查不到返回空串。"""
    return item_labels.name_of(str(item_id))


# ObjectType 的 describe 就是客户端 Unify.getMoneyName 显示的币种名，钱包与附件
# 清单都用它；表里写成界面文案的那几行由 item_labels 统一修正。
def _coin_label(sub_type, fallback=''):
    """币种显示名：优先 ObjectType.describe（经 item_labels 修正），再兜底名，最后原始键。"""
    return (item_labels.resource_name(sub_type)
            or (object_types().get(sub_type) or {}).get('describe')
            or fallback or sub_type)


def _tokens(value):
    return [part.strip() for part in re.split(r'[;,]', str(value or '')) if part.strip()]


def _resolve_token(token):
    """把一个 subType 词翻译成 (名称, propId)；查不到时保留原始串并标注。"""
    ot = object_types().get(token)
    numeric = _int(token)
    if numeric is not None and numeric > 0:
        name = item_labels.name_of(str(numeric))
        return (name or '道具%s' % numeric), numeric
    if ot:
        prop_id = ot.get('propId') or -1
        describe = ot.get('describe') or token
        if prop_id and prop_id > 0:
            name = item_labels.name_of(str(prop_id)) or describe
            return name, prop_id
        return describe or token, -1
    if numeric is not None:
        return item_labels.name_of(token) or '道具%s' % numeric, numeric
    return token, -1


def parse_attachments(mail):
    """把 subType 与 count 按客户端的拆分规则配对成附件清单。"""
    sub_types = _tokens(mail.get('subType'))
    counts = _tokens(mail.get('count'))
    if not sub_types:
        return []
    items = []
    for index, token in enumerate(sub_types):
        name, prop_id = _resolve_token(token)
        count = _int(counts[index]) if index < len(counts) else None
        if count is None:
            count = _int(mail.get('count'), 1) if len(sub_types) == 1 else 1
        items.append({'token': token, 'name': name, 'propId': prop_id, 'count': count})
    return items


_TAG = re.compile(r'<[^>]*>')
_ENTITY = {'&nbsp;': ' ', '&lt;': '<', '&gt;': '>', '&quot;': '"',
           '&amp;': '&', '<br/>': '\n', '<br>': '\n', '</br>': '\n'}


def content_to_text(content):
    """邮件正文按纯文本提取，避免把服务器/玩家可控的 HTML 注入界面。"""
    text = str(content or '')
    text = re.sub(r'(?i)<br\s*/?>', '\n', text)
    text = _TAG.sub('', text)
    for entity, replacement in _ENTITY.items():
        text = text.replace(entity, '\n' if entity.startswith('<') else replacement)
    return text.strip()


def as_ms(value):
    """把服务器下发的秒/毫秒时间戳统一成毫秒；无效返回 None。"""
    stamp = _int(value)
    if stamp is None or stamp <= 0:
        return None
    return stamp * 1000 if stamp < 10 ** 11 else stamp


def _time_text(value):
    stamp = as_ms(value)
    if stamp is None:
        return None, None
    local = datetime.fromtimestamp(stamp / 1000, ZONE)
    return stamp, local.strftime('%Y-%m-%d %H:%M')


def _remain_text(expire_stamp, now_stamp):
    if expire_stamp is None:
        return '未提供'
    if now_stamp is None:
        return None
    seconds = max(0, int((expire_stamp - now_stamp) / 1000))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    if days:
        return '%d天%d小时' % (days, hours)
    minutes = rest // 60
    if hours:
        return '%d小时%d分钟' % (hours, minutes)
    if minutes:
        return '%d分钟' % minutes
    return '已过时'


def normalize_mail(mail, now_stamp=None):
    """归一化单封邮件；未知字段留在 raw 里，不猜语义。"""
    if not isinstance(mail, dict):
        return None
    expire_stamp, expire_text = _time_text(mail.get('expireTime'))
    create_stamp, create_text = _time_text(mail.get('createTime'))
    status = _int(mail.get('status'), 0)
    attachments = parse_attachments(mail)
    return {
        'id': str(mail.get('id') if mail.get('id') is not None else ''),
        'title': str(mail.get('title') or '（无标题）'),
        'sender': str(mail.get('sender') or ''),
        'status': status,
        'unread': status == 0,
        'type': str(mail.get('type') or ''),
        'hasAttach': bool(attachments),
        'attachments': attachments,
        'attachText': ' · '.join(
            '%s×%s' % (row['name'], row['count'] if row['count'] is not None else '?')
            for row in attachments),
        'content': content_to_text(mail.get('content')),
        'expireAt': expire_text,
        'expireStamp': expire_stamp,
        'remain': _remain_text(expire_stamp, now_stamp),
        'createAt': create_text,
        'raw': mail,
    }


def normalize_mails(reply, now_ms=None):
    """getAllMail 回包 -> 邮件列表。客户端按 mails 数组存在与否整体重建内存列表。

    now_ms 传存档里的 serverTime：客户端的剩余时间也是用 info.serverTime 算的
    （DateModelManager.getRemainTime），不是本机时钟。
    """
    rows = reply.get('mails') if isinstance(reply, dict) else None
    now_stamp = as_ms(now_ms)
    if now_stamp is None:
        now_stamp = int(time.time() * 1000)
    mails = [row for row in (rows or []) if isinstance(row, dict)]
    normalized = [item for item in (normalize_mail(row, now_stamp) for row in mails)
                  if item]
    normalized.sort(key=lambda item: (0 if item['unread'] else 1,
                                      -(item['expireStamp'] or 0)))
    return normalized


def summarize(mails):
    return {'total': len(mails),
            'unread': sum(1 for item in mails if item['unread']),
            'withAttach': sum(1 for item in mails if item['hasAttach'])}


def wallet(user=None, info=None):
    """汇总账号级与角色级余额，用于领取前后的增量核对。"""
    result = {}
    for key in USER_FIELDS:
        value = _int((user or {}).get(key))
        if value is not None:
            result['user.' + key] = value
    for sub_type, field in COIN_FIELDS.items():
        value = _int((info or {}).get(field))
        if value is not None:
            result['role.' + sub_type] = value
    return result


WALLET_LABELS = {}
WALLET_LABELS.update({'user.' + key: name for key, name in USER_FIELDS.items()})
WALLET_LABELS.update({'role.' + sub_type: _coin_label(sub_type)
                      for sub_type in COIN_FIELDS})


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


def describe_give(reply):
    """把领取回包的 give 数组翻译成人能读的清单。"""
    rows = reply.get('give') if isinstance(reply, dict) else None
    result = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item_type = str(row.get('type') or '')
        token = str(row.get('subType') if row.get('subType') is not None
                    else row.get('id') or '')
        count = _int(row.get('count'), 1)
        if item_type == 'coin':
            name = _coin_label(token)
            result.append({'type': item_type, 'token': token, 'name': name, 'count': count})
        elif item_type in _BAG_TYPES:
            name = item_labels.name_of(token)
            result.append({'type': item_type, 'token': token,
                           'name': name or '道具%s' % token, 'count': count})
        else:
            result.append({'type': item_type or '未知', 'token': token,
                           'name': token or '（无 subType）', 'count': count})
    return result


def describe_reply(reply):
    """回包摘要：状态码 + 是否发放附件，用于判断这次是领取还是纯删除。"""
    if not isinstance(reply, dict):
        return {'isDict': False, 'code': None, 'hasGive': False, 'error': str(reply)}
    give = reply.get('give')
    return {'isDict': True, 'code': reply.get('code'), 'error': reply.get('error'),
            'hasGive': bool(give) if isinstance(give, list) else ('give' in reply),
            'giveCount': len(give) if isinstance(give, list) else 0,
            'keys': sorted(reply.keys())}


def refresh_time():
    return datetime.now(ZONE).strftime('%Y-%m-%d %H:%M:%S')
