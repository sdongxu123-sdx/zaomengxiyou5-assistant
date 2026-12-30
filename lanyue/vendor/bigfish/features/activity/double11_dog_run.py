"""双11抽神汪：只抽每日免费次数，到期领取瓜分元宝，不消耗点券/元宝。

活动行由 double11_dog_data 按 Activity.json 自动发现（编号每年都变），
抽奖期/领奖期窗口取配置日期，不在对应阶段直接拒绝执行。
"""

import argparse
import json
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import double11_dog_data as dog_data
from pypomelo.endpoints import GATE_IPS, GATE_PORT
from pypomelo.flow import GameLoginFlow
from pypomelo.login4399 import fetch_game_token
from runtime_paths import LOGS_DIR
from session import PROTO_CACHE_FILE
from teacher_trial import connect, enter, checked

R_INFO = 'scene.activityHandler.getDouble11Data'
R_DRAW = 'scene.activityHandler.double11Lottery'
R_CLAIM = 'scene.activityHandler.bisectDouble11Reward'
R_ACTIVE = 'scene.activityHandler.activeDouble11Dog'      # 激活神汪
R_DOG2CODE = 'scene.activityHandler.double11Dog2Code'     # 神汪→分享码
R_CODE2DOG = 'scene.activityHandler.double11Code2Dog'     # 分享码→神汪
REJECT_WORDS = ('次数不足', '已领取', '没有可领取', '不在活动时间', '活动已结束', '未到')
MAX_WORKERS = 8
EMIT_LOCK = threading.Lock()   # 事件行必须整行写出，避免多线程拼行
SLOT_LOCK = threading.Lock()   # 槽位记录文件多线程写回时互斥
SLOT_MAP_FILE = os.path.join(LOGS_DIR, 'newrecord_slots.json')
GIFT_LOCK = threading.Lock()   # 今日赠送记录多线程写回时互斥
GIFT_FILE = os.path.join(LOGS_DIR, 'double11_gifts.json')

# 兑换路由入参字段实测为 cdkey（用 code 会回 500「请输入兑换码」）；
# 其余候选值留作兜底，cdkey 失效时才逐个再试
_CODE_FIELDS = ('cdkey', 'cdKey', 'dogCode', 'exchangeCode',
                'redeemCode', 'codeStr', 'key', 'code')
_CODE_FIELD = None


def _every(reply):
    return (reply or {}).get('everyDaySetting') or {}


def _counts(reply):
    data = (reply or {}).get('data') or {}
    return {key: int(value) for key, value in data.items()
            if str(key).startswith('dog_') and str(value).lstrip('-').isdigit()}


def _pool_yuanbao(reply):
    value = (reply or {}).get('yuanbao')
    if value is None:
        value = ((reply or {}).get('data') or {}).get('yuanbao')
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _code_log(data):
    """codeLog 为 [[时间戳, 神汪id, "码"], ...]；服务器只留还没被兑换的码。"""
    rows = []
    log = data.get('codeLog')
    for item in log if isinstance(log, list) else []:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        code = str(item[2] or '').strip()
        if not code:
            continue
        try:
            at = int(item[0] or 0)
        except (TypeError, ValueError):
            at = 0
        try:
            dog_id = int(item[1] or 0)
        except (TypeError, ValueError):
            dog_id = 0
        rows.append({'at': at, 'dogId': dog_id, 'code': code})
    return rows


def _today_codes(codes):
    """按本机日期挑出今天生成的码，用来判断今日首次赠送是否已经领过。"""
    today = time.strftime('%Y-%m-%d')
    rows = []
    for row in codes:
        at = row.get('at') or 0
        seconds = at / 1000.0 if at > 1e11 else at
        if seconds and time.strftime('%Y-%m-%d', time.localtime(seconds)) == today:
            rows.append(row)
    return rows


def _remaining(info, cfg, reply):
    every = dict(info.get('everyDaySetting') or {})
    every.update(_every(reply))
    used = int(every.get('double11LotteryCnt') or 0)
    extra = int(every.get('addDouble11LotteryCnt') or 0)
    return max(0, cfg['dailyDrawNum'] + extra - used), used, extra


def _print_status(info, cfg, reply, remaining):
    pool = _pool_yuanbao(reply)
    counts = _counts(reply)
    owned = [dog['name'] for dog in cfg['dogs'] if counts.get('dog_%d' % dog['id'])]
    print('[抽神汪] %s（抽奖 %s → %s，领奖 %s → %s）' % (
        dog_data.activity()['phaseText'],
        info['draw']['start'], info['draw']['end'],
        info['claim']['start'], info['claim']['end']), flush=True)
    print('[抽神汪] 奖池元宝 %s，今日剩余免费抽奖 %s 次' % (pool, remaining), flush=True)
    print('[抽神汪] 已获得神汪：%s' % ('、'.join(owned) if owned else '无'), flush=True)


def _draw(flow, cfg, remaining, extra_floor=0):
    print('[抽神汪] 开始抽奖，共 %d 次（只使用免费次数）' % remaining, flush=True)
    before = {}
    drawn = 0
    for index in range(remaining):
        try:
            reply = checked(flow.request(R_DRAW, {}), '抽神汪第 %d 次' % (index + 1))
        except RuntimeError as exc:
            if any(word in str(exc) for word in REJECT_WORDS):
                print('[抽神汪] 免费次数已用完，停止抽奖', flush=True)
            else:
                print('[抽神汪] %s' % exc, flush=True)
            return drawn
        drawn += 1
        after = _counts(reply) or before
        gained = [dog['name'] for dog in cfg['dogs']
                  if after.get('dog_%d' % dog['id'], 0) > before.get('dog_%d' % dog['id'], 0)]
        print('[抽神汪] 第 %d 抽：%s' % (index + 1, '、'.join(gained) or '奖池已满，未新增'), flush=True)
        before = after
        if _every(reply):
            every = _every(reply)
            used = int(every.get('double11LotteryCnt') or 0)
            # 回包计数可能还是赠送前的快照，按当天应得的赠送次数兜底，避免少抽
            extra = max(int(every.get('addDouble11LotteryCnt') or 0), extra_floor)
            if used >= cfg['dailyDrawNum'] + extra:
                break
    return drawn


def _claim(flow):
    try:
        reply = checked(flow.request(R_CLAIM, {}), '领取双11瓜分元宝')
    except RuntimeError as exc:
        message = str(exc)
        if any(word in message for word in REJECT_WORDS):
            print('[抽神汪] %s' % message, flush=True)
            return message
        raise
    pool = _pool_yuanbao(reply)
    text = '领取成功%s' % ('，当前奖池元宝 %s' % pool if pool is not None else '')
    print('[抽神汪] ' + text, flush=True)
    return text


def _brief(reply, limit=400):
    try:
        text = json.dumps(reply, ensure_ascii=False)
    except (TypeError, ValueError):
        text = str(reply)
    return text if len(text) <= limit else text[:limit] + '…'


def _dog(cfg, dog_id):
    try:
        wanted = int(dog_id)
    except (TypeError, ValueError):
        raise ValueError('请选择要操作的神汪')
    for dog in cfg['dogs']:
        if dog['id'] == wanted:
            return dog
    raise ValueError('神汪 %s 不在活动配置里' % dog_id)


def _send(flow, route, payload, action):
    """发一条写操作请求；参数与回复都打到日志，方便核对服务端字段。"""
    print('[抽神汪] %s 参数 %s' % (action, _brief(payload, 200)), flush=True)
    reply = flow.request(route, payload)
    print('[抽神汪] %s 回复 %s' % (action, _brief(reply)), flush=True)
    if not isinstance(reply, dict):
        raise RuntimeError('%s失败：%s' % (action, reply))
    if reply.get('code') != 200 or reply.get('error'):
        raise RuntimeError('%s失败：%s' % (action, reply.get('error') or reply.get('code')))
    return reply


def _extract_code(reply):
    """分享码字段名未定死：常见字段优先，其次从 data 里取第一个非空字符串。"""
    if not isinstance(reply, dict):
        return ''
    for key in ('shareCode', 'dogCode', 'cdkey', 'cdKey', 'codeStr', 'content'):
        value = reply.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    data = reply.get('data')
    if isinstance(data, dict):
        # 分享回包把码放在 codeLog: [[时间戳, 神汪id, "码"], ...]
        log = data.get('codeLog')
        if isinstance(log, list) and log:
            last = log[-1]
            if isinstance(last, (list, tuple)) and last and isinstance(last[-1], str):
                return last[-1].strip()
        for key, value in data.items():
            if key == 'code':
                continue
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ''


def _activate(flow, cfg, dog_id):
    dog = _dog(cfg, dog_id)
    # 客户端要求先激活才允许分享，服务端未必校验，所以这里单独提供激活入口
    _send(flow, R_ACTIVE, {'dogId': dog['id'], 'id': dog['id']}, '激活 %s' % dog['name'])
    return '已激活 %s' % dog['name']


def _make_code(flow, cfg, dog_id):
    dog = _dog(cfg, dog_id)
    payload = {'dogId': dog['id'], 'id': dog['id']}
    try:
        reply = _send(flow, R_DOG2CODE, payload, '分享 %s' % dog['name'])
    except RuntimeError as exc:
        # 服务端实测会校验激活状态（回包 500「该位置未激活」），先补激活再重试一次
        if '未激活' not in str(exc):
            raise
        print('[抽神汪] 分享被拒：%s，先激活再重试' % exc, flush=True)
        _send(flow, R_ACTIVE, payload, '激活 %s' % dog['name'])
        reply = _send(flow, R_DOG2CODE, payload, '分享 %s' % dog['name'])
    code = _extract_code(reply)
    if code:
        print('[抽神汪] %s 分享码：%s' % (dog['name'], code), flush=True)
        return code, '分享码 ' + code, reply
    return '', '已请求分享 %s，但没认出分享码字段' % dog['name'], reply


def _redeem(flow, code):
    """兑换分享码：服务端字段名不叫 code（实测回 500「请输入兑换码」），
    这里按候选字段名逐个试，出现「请输入」才换下一个，试对后缓存给后续账号。"""
    global _CODE_FIELD
    code = str(code or '').strip()
    if not code:
        raise ValueError('缺少分享码')
    fields = list(_CODE_FIELDS)
    if _CODE_FIELD and _CODE_FIELD in fields:
        fields.remove(_CODE_FIELD)
        fields.insert(0, _CODE_FIELD)
    tried = []
    last = ''
    for field in fields:
        try:
            _send(flow, R_CODE2DOG, {field: code}, '兑换分享码（%s）' % field)
        except RuntimeError as exc:
            last = str(exc)
            tried.append(field)
            if '请输入' in last or '为空' in last:
                continue
            # 其它错误说明服务端读到了这个字段，只是码本身不合法，直接抛
            if field == _CODE_FIELD:
                _CODE_FIELD = None
            raise
        if field != fields[0]:
            print('[抽神汪] 兑换码字段名确认为 %s' % field, flush=True)
        _CODE_FIELD = field
        return '已兑换 %s' % code
    raise RuntimeError('%s（已试字段：%s）' % (last, '、'.join(tried)))


def _gift_map():
    try:
        with open(GIFT_FILE, encoding='utf-8') as stream:
            rows = json.load(stream)
        return rows if isinstance(rows, dict) else {}
    except (OSError, ValueError):
        return {}


def _gift_today(name):
    """本地按自然日记录：今天已经赠送过就跳过，第二天自动视为未赠。"""
    row = _gift_map().get(name) or {}
    return row.get('date') == time.strftime('%Y-%m-%d')


def _save_gift(name, dog_id, code):
    if not name:
        return
    with GIFT_LOCK:
        rows = _gift_map()
        rows[name] = {'date': time.strftime('%Y-%m-%d'), 'dogId': dog_id,
                      'code': code, 'at': int(time.time())}
        try:
            os.makedirs(os.path.dirname(GIFT_FILE), exist_ok=True)
            with open(GIFT_FILE, 'w', encoding='utf-8') as stream:
                json.dump(rows, stream, ensure_ascii=False, indent=2)
        except OSError:
            pass


def _share_once(flow, cfg, state, name):
    """每天只送一只换一次抽奖：按配置顺序找第一只能送的，成功就记下当天日期。

    未激活的神汪要先花 1 只激活、再花 1 只分享，所以至少要有 2 只。
    """
    for dog in cfg['dogs']:
        dog_id = dog['id']
        count = int(state['counts'].get(str(dog_id)) or 0)
        active = bool(state['pos'].get(str(dog_id)))
        if count < (1 if active else 2):
            continue
        try:
            code, _, reply = _make_code(flow, cfg, dog_id)
        except RuntimeError as exc:
            print('[抽神汪] [WARN] %s 赠送未成功：%s' % (dog['name'], exc), flush=True)
            continue
        _save_gift(name, dog_id, code)
        return dog, reply
    return None, None


def _post_gift_remaining(cfg, used, extra, present):
    """赠送成功当天多一次抽奖：计数里没体现（旧快照）就按规则补 1 次。"""
    return max(0, cfg['dailyDrawNum'] + max(extra, present) - used)


def _merged_counters(state, reply):
    """以本次读取为底，用赠送回包里的 everyDaySetting 覆盖当天抽奖计数。"""
    every = _every(reply)
    used = every.get('double11LotteryCnt')
    extra = every.get('addDouble11LotteryCnt')
    return (int(used) if used is not None else state['used'],
            int(extra) if extra is not None else state['extra'])


def _combo(flow, info, cfg, state, name):
    """一键：今天没赠送过就送一只换一次抽奖（未激活先激活），再把免费次数抽完。

    客户端不显示额外抽奖次数，所以用 logs 下的按日期记录判断今天是否送过；
    记录按自然日覆盖，过了零点重新送。服务端迹象（今天的码、赠送加出来的次数）
    也认作今天已送，避免换机器后重复消耗神汪。
    """
    present = int(cfg.get('dailyPresentDrawNum') or 0)
    parts = []
    gifted = _gift_today(name)
    if not gifted and present:
        if _today_codes(state['codes']) or state['extra'] >= present:
            _save_gift(name, 0, '')
            gifted = True
    reply = None
    if gifted:
        parts.append('今日已赠送过')
    elif present:
        dog, reply = _share_once(flow, cfg, state, name)
        if dog:
            parts.append('赠送 %s' % dog['name'])
        else:
            parts.append('没有可赠送的神汪')
    draws = state['remaining']
    if reply is not None:
        # 赠送回包里的 everyDaySetting 才是加过次数的；单靠同会话再读会拿到旧快照
        used, extra = _merged_counters(state, reply)
        draws = max(draws, _post_gift_remaining(cfg, used, extra, present))
    elif gifted and state['extra'] < present:
        # 本地记录说今天送过，但服务端计数没体现（已被抽掉或快照偏旧），按规则补算
        draws = max(draws, _post_gift_remaining(cfg, state['used'], state['extra'], present))
    if draws > 0:
        floor = present if (reply is not None or gifted) else 0
        drawn = _draw(flow, cfg, draws, floor)
        parts.append('抽奖 %d 次' % drawn if drawn else '免费次数已用完')
    else:
        parts.append('今日免费次数已用完')
    return '，'.join(parts)


def _slot_map():
    try:
        with open(SLOT_MAP_FILE, encoding='utf-8') as stream:
            rows = json.load(stream)
        return rows if isinstance(rows, dict) else {}
    except (OSError, ValueError):
        return {}


def _slot_for(name, account):
    """优先用新号开荒记录过的槽位，其次用账号文件里的 record_index。"""
    slot = _slot_map().get(name, account.get('record_index'))
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        slot = 0
    return max(0, min(7, slot))


def _save_slot(name, slot):
    """槽位自动纠正后写回记录，下次直接命中，不必再试错一次。"""
    if not name:
        return
    with SLOT_LOCK:
        rows = _slot_map()
        if rows.get(name) == slot:
            return
        rows[name] = slot
        try:
            os.makedirs(os.path.dirname(SLOT_MAP_FILE), exist_ok=True)
            with open(SLOT_MAP_FILE, 'w', encoding='utf-8') as stream:
                json.dump(rows, stream, ensure_ascii=False, indent=2)
        except OSError:
            pass


def _login(account):
    """只登录游戏服、不进档，用来先读存档列表。"""
    cookies = account.get('cookies') or {}
    for key in ('Pauth', 'Uauth', 'Xauth', 'USESSIONID'):
        if not cookies.get(key):
            raise ValueError('账号 Cookie 缺少 ' + key)
    token = fetch_game_token(account['uid'], account['username'], cookies)
    last = None
    for gate in GATE_IPS:
        flow = GameLoginFlow(uid=account['uid'], token=token,
                             proto_cache_path=PROTO_CACHE_FILE)
        try:
            host, port = flow.query_entry(gate, GATE_PORT)
            checked(flow.auth(host, port), '游戏服认证')
            return flow
        except Exception as exc:
            last = exc
            flow.disconnect()
    raise RuntimeError('登录游戏服失败：%s' % last)


def _records(flow):
    reply = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取存档列表')
    return (reply.get('user') or reply).get('records') or []


def _pick_slot(rows, slot):
    """指定槽位是空槽时，改用等级最高的有角色槽；返回 (槽位, 是否改过)。"""
    occupied = {}
    for row in rows:
        try:
            index = int(row.get('index'))
        except (TypeError, ValueError):
            continue
        if int(row.get('status') or 0) == 0:
            continue
        level = ((row.get('p1') or {}).get('level')) or 0
        try:
            level = int(level)
        except (TypeError, ValueError):
            level = 0
        if (row.get('p2') or {}).get('level'):
            try:
                level = max(level, int(row['p2']['level']))
            except (TypeError, ValueError):
                pass
        occupied[index] = level
    if slot in occupied:
        return slot, False
    if not occupied:
        raise RuntimeError('该账号 8 个存档槽都是空的，请先创建角色')
    return max(occupied, key=lambda index: occupied[index]), True


def _open(account, slot, name=''):
    """进档：优先复用已挂连接；槽位为空或存档不存在时，自动改选有角色的槽。"""
    try:
        flow, info = connect(account, slot)
        return flow, slot, info
    except RuntimeError as exc:
        if '存档' not in str(exc):
            raise
        print('[抽神汪] %s：槽%d 不可用（%s），改读存档列表自动选槽'
              % (name or account.get('username'), slot, exc), flush=True)
    flow = _login(account)
    try:
        chosen, changed = _pick_slot(_records(flow), slot)
        if changed:
            print('[抽神汪] %s：改用槽%d（有角色的槽里等级最高）'
                  % (name or account.get('username'), chosen), flush=True)
            _save_slot(name, chosen)
        return flow, chosen, enter(flow, chosen)
    except Exception:
        flow.disconnect()
        raise


def _dog_counts(reply):
    """dog_<id> 转成以神汪 id 为键的拥有数量，方便界面按列渲染。"""
    return {key[4:]: int(value) for key, value in _counts(reply).items()}


def _emit(payload):
    line = '__D11__' + json.dumps(payload, ensure_ascii=False) + '\n'
    with EMIT_LOCK:
        sys.stdout.write(line)
        sys.stdout.flush()


def _read(flow, info, cfg):
    reply = checked(flow.request(R_INFO, {}), '读取抽神汪数据')
    remaining, used, extra = _remaining(info, cfg, reply)
    data = reply.get('data') if isinstance(reply.get('data'), dict) else {}
    # dogPos: {狗id: 激活时间戳}，界面用它标「已激活」
    pos = data.get('dogPos') if isinstance(data.get('dogPos'), dict) else {}
    return {'counts': _dog_counts(reply), 'remaining': remaining,
            'used': used, 'extra': extra, 'pool': _pool_yuanbao(reply),
            'pos': {str(key): value for key, value in pos.items()},
            'codes': _code_log(data)}


def _account_job(account, slot, cfg, action, name='', extra=None):
    extra = extra or {}
    flow, slot, info = _open(account, slot, name)
    try:
        state = _read(flow, info, cfg)
        detail = ''
        share_code = ''
        if action == 'draw':
            if state['remaining'] > 0:
                drawn = _draw(flow, cfg, state['remaining'])
                detail = '已免费抽 %d 次' % drawn if drawn else '今日免费次数已用完'
            else:
                detail = '今日免费次数已用完'
        elif action == 'claim':
            detail = _claim(flow)
        elif action == 'activate':
            detail = _activate(flow, cfg, extra.get('dog'))
        elif action == 'code':
            share_code, detail, _ = _make_code(flow, cfg, extra.get('dog'))
        elif action == 'combo':
            detail = _combo(flow, info, cfg, state, name)
        elif action == 'redeem':
            detail = _redeem(flow, extra.get('code'))
        if action != 'stat':
            state = _read(flow, info, cfg)
        return dict(state, slot=slot, detail=detail, shareCode=share_code)
    finally:
        flow.disconnect()


def run_batch(options):
    """批量：stat 只读 / draw 抽免费次数 / claim 领元宝 / activate 激活 / code 分享
    / redeem 兑换 / combo 每天赠送一只 + 抽奖。"""
    info = dog_data.activity()
    cfg = dog_data.config()
    action = options.action
    draw_win, claim_win = info.get('draw') or {}, info.get('claim') or {}
    if action in ('draw', 'activate', 'code', 'redeem', 'combo') and info['phase'] != 'draw':
        print('[抽神汪] 当前为%s，不是抽奖期（%s → %s），已拒绝执行'
              % (info['phaseText'],
                 draw_win.get('start') or '?', draw_win.get('end') or '?'), flush=True)
        return 1
    if action == 'claim' and info['phase'] != 'claim':
        print('[抽神汪] 当前为%s，不是领元宝期（%s → %s），已拒绝执行'
              % (info['phaseText'],
                 claim_win.get('start') or '?', claim_win.get('end') or '?'), flush=True)
        return 1
    if action in ('activate', 'code') and not options.dog:
        print('[抽神汪] 请先用 --dog 指定神汪 id（1–%d）' % len(cfg['dogs']), flush=True)
        return 1
    if action == 'redeem' and not str(options.code or '').strip():
        print('[抽神汪] 请先用 --code 指定分享码', flush=True)
        return 1
    try:
        with open(options.batch_file, encoding='utf-8') as stream:
            jobs = json.load(stream)
    except (OSError, ValueError) as exc:
        print('[抽神汪] 账号清单读取失败：%s' % exc, flush=True)
        return 1
    jobs = [job for job in jobs if isinstance(job, dict) and job.get('path')]
    if not jobs:
        print('[抽神汪] 账号清单为空', flush=True)
        return 1
    workers = max(1, min(MAX_WORKERS, int(options.workers)))
    label = {'stat': '读取神汪数据', 'draw': '抽免费神汪', 'claim': '领取瓜分元宝',
             'activate': '激活神汪', 'code': '生成分享码', 'redeem': '兑换分享码',
             'combo': '每日赠送并抽奖'}[action]
    extra = {'dog': options.dog, 'code': options.code}
    print('[抽神汪] %s：%d 个账号，并发 %d' % (label, len(jobs), workers), flush=True)
    ok = 0

    def worker(job):
        nonlocal ok
        name = str(job.get('name') or os.path.basename(job['path']))
        _emit({'name': name, 'phase': 'running', 'detail': label})
        try:
            with open(job['path'], encoding='utf-8') as stream:
                account = json.load(stream)
            slot = _slot_for(name, account)
            state = _account_job(account, slot, cfg, action, name, extra)
            ok += 1
            _emit(dict(state, name=name, phase='stat' if action == 'stat' else 'ok'))
            if action == 'stat':
                print('[抽神汪] %s：槽%d 已有 %s，今日剩余 %d 次' %
                      (name, state['slot'], _owned_text(cfg, state['counts']),
                       state['remaining']), flush=True)
            else:
                print('[抽神汪] %s：槽%d %s' % (name, state['slot'], state['detail']), flush=True)
        except Exception as exc:
            print('[抽神汪] %s 失败：%s: %s' % (name, type(exc).__name__, exc), flush=True)
            print(traceback.format_exc().strip(), flush=True)
            _emit({'name': name, 'phase': 'fail',
                   'detail': '%s: %s' % (type(exc).__name__, exc)})

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(worker, jobs))
    print('[抽神汪] 完成 %d / %d' % (ok, len(jobs)), flush=True)
    return 0 if ok == len(jobs) else 1


def _owned_text(cfg, counts):
    owned = ['%s×%s' % (dog['name'], counts[str(dog['id'])])
             for dog in cfg['dogs'] if counts.get(str(dog['id']))]
    return '、'.join(owned) if owned else '无'


def main():
    parser = argparse.ArgumentParser(description='双11抽神汪：免费抽奖 / 领取瓜分元宝')
    parser.add_argument('--draw', action='store_true', help='抽完当天免费次数')
    parser.add_argument('--claim', action='store_true', help='领取瓜分元宝（需在领奖期）')
    parser.add_argument('--slot', type=int, default=None, help='存档槽位，默认读 account.local.json')
    parser.add_argument('--json', action='store_true', help='打印活动与抽奖原始数据')
    parser.add_argument('--batch-file', default=None,
                        help='批量清单 JSON：[{name, path}]，配合 --action / --workers')
    parser.add_argument('--action', choices=('stat', 'draw', 'claim', 'activate', 'code', 'redeem', 'combo'),
                        default='draw',
                        help='批量模式：stat 统计 / draw 抽免费 / claim 领元宝 / '
                             'activate 激活 / code 生成分享码 / redeem 兑换分享码 / '
                             'combo 每天赠送一只后抽奖')
    parser.add_argument('--dog', type=int, default=None, help='神汪 id（activate / code 用）')
    parser.add_argument('--code', default='', help='分享码（redeem 用）')
    parser.add_argument('--workers', type=int, default=4, help='批量并发账号数（1–8）')
    args = parser.parse_args()

    if args.batch_file:
        return run_batch(args)

    info = dog_data.activity()
    cfg = dog_data.config()
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
    if args.draw and info['phase'] != 'draw':
        print('[抽神汪] 当前为%s，抽奖期 11/2 – 11/29，已拒绝执行' % info['phaseText'], flush=True)
        return 1
    if args.claim and info['phase'] != 'claim':
        print('[抽神汪] 当前为%s，领元宝期 11/30 – 12/6，已拒绝执行' % info['phaseText'], flush=True)
        return 1

    flow = None
    try:
        from runtime_paths import config_path
        from pathlib import Path
        with Path(config_path('account.local.json')).open(encoding='utf-8') as stream:
            account = json.load(stream)
        slot = args.slot if args.slot is not None else int(account.get('record_index', 0))
        flow, info_reply = connect(account, slot)
        reply = checked(flow.request(R_INFO, {}), '读取抽神汪数据')
        remaining, _, _ = _remaining(info_reply, cfg, reply)
        _print_status(info, cfg, reply, remaining)
        if args.draw:
            if remaining <= 0:
                print('[抽神汪] 今日免费次数已用完，不自动花点券/元宝购买', flush=True)
            else:
                _draw(flow, cfg, remaining)
        if args.claim:
            _claim(flow)
    except RuntimeError as exc:
        print('[抽神汪] %s' % exc, flush=True)
        return 1
    finally:
        if flow:
            flow.disconnect()
    return 0


if __name__ == '__main__':
    sys.exit(main())
