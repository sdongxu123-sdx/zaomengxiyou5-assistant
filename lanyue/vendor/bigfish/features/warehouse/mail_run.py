# -*- coding: utf-8 -*-
"""邮箱查询与领取（领取并删除）。

安全约定：
  - 一封邮件最多发送一次 getAndRemoveMail 请求，失败、超时、被拒都不自动重试。
  - 领取即删除且不可恢复，所以只处理指定 mailId，不做批量清空。
  - 领取后重新进入同一存档并复拉邮件列表，核对货币、背包数量与邮件是否消失。
  - 请求超时属于“结果未知”：只读一次邮件列表判断是否已删除，绝不补发请求。
"""
import argparse
import re
import sys
from pathlib import Path
import os
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = Path(__file__).resolve().parents[2]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import daily_auto as da                       # noqa: E402
import events                                 # noqa: E402
import mail_data as data                      # noqa: E402
import reply as replies                       # noqa: E402

SLOT_MIN, SLOT_MAX = 0, 7
MAIL_ID_RE = re.compile(r'^[0-9A-Za-z_|-]{1,40}$')


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit('MAIL_%s' % kind, payload)


def checked(reply, action):
    return replies.expect(reply, action)


def _slot(value):
    slot = int(value)
    if not SLOT_MIN <= slot <= SLOT_MAX:
        raise ValueError('存档槽位须为 0～7')
    return slot


def _role_names(info):
    """当前存档的双角色位名称；等级会因领取经验而变化，所以核对只用名字。"""
    result = []
    for key in ('p1', 'p2'):
        role = (info or {}).get(key)
        if isinstance(role, dict) and role.get('name'):
            result.append(str(role['name']))
    return result


def _role_set(info):
    return set(_role_names(info))


def _server_ms(info):
    """剩余时间按存档下发的 serverTime 算，与客户端一致（不用本机时钟）。"""
    return info.get('serverTime') if isinstance(info, dict) else None


def read_user(flow):
    reply = checked(flow.request('connector.roleHandler.getUserInfo', {}), '读取账号资料')
    user = reply.get('user') or reply
    return user if isinstance(user, dict) else {}


def read_mails(flow, server_ms=None):
    reply = checked(flow.request(data.GET_ROUTE, {}), '读取邮件列表')
    return data.normalize_mails(reply, server_ms), reply


def reenter(flow, slot, expected_names):
    """重新进入同一存档刷新资料；角色名与首次进入不一致时立即停止。"""
    reply = checked(flow.request('connector.entryHandler.entry',
                                 {'index': slot, 'userAgent': flow.user_agent}),
                    '重新进入存档槽位 %d' % slot)
    info = reply.get('info')
    if not isinstance(info, dict) or not info.get('uid'):
        raise RuntimeError('重新进入存档槽位 %d 未取到角色资料' % slot)
    entered = _role_set(info)
    if expected_names and entered and not (expected_names & entered):
        raise RuntimeError('[存档校验] 重新进入后角色变化：期望 %s，实际 %s，已停止核对'
                           % (' / '.join(sorted(expected_names)), ' / '.join(sorted(entered))))
    return info


def snapshot(flow, slot, expected_names):
    """刷新存档资料并生成余额/背包快照。"""
    fresh = reenter(flow, slot, expected_names)
    user = read_user(flow)
    return fresh, user, data.wallet(user, fresh), data.inventory(fresh)


def _account_text(account, slot):
    return '%s / 槽位 %d' % (account.get('username') or da.USERNAME or '当前账号', slot)


def build_state(info, slot, account, mails, raw, user=None):
    """把已读到的邮件列表组装成页面用的 STATE 载荷。"""
    summary = data.summarize(mails)
    return {
        'ok': True,
        'account': str((account or {}).get('username') or (user or {}).get('name') or ''),
        'uid': str((account or {}).get('uid') or (user or {}).get('uid') or ''),
        'slot': int(slot),
        'roles': _role_names(info),
        'mails': mails,
        'summary': summary,
        'wallet': data.wallet(user, info),
        'walletLabels': data.WALLET_LABELS,
        'scannedAt': data.refresh_time(),
        'raw': raw,
        'error': None,
    }


def read_state(flow, info, slot, account=None):
    """在已进档的连接上只读一次邮箱；供界面载入存档时预取，形状与 scan() 一致。"""
    mails, raw = read_mails(flow, _server_ms(info))
    return build_state(info, slot, account, mails, raw)


def scan(slot=None):
    target_slot = _slot(da.RECORD_INDEX if slot is None else slot)
    log('[邮箱] 开始读取：%s' % _account_text({}, target_slot))
    flow, info = da.login(target_slot)
    try:
        mails, raw = read_mails(flow, _server_ms(info))
        user = read_user(flow)
        payload = build_state(info, target_slot, {}, mails, raw, user)
        summary = payload['summary']
        log('[邮箱] 读取完成：%d 封，未读 %d 封，带附件 %d 封'
            % (summary['total'], summary['unread'], summary['withAttach']))
        emit('STATE', payload)
        return payload
    finally:
        flow.disconnect()


def claim(mail_id, slot=None):
    target_slot = _slot(da.RECORD_INDEX if slot is None else slot)
    mail_id = str(mail_id).strip()
    if not MAIL_ID_RE.match(mail_id):
        raise ValueError('mailId 无效：%s' % mail_id)
    log('[邮箱] 领取并删除：mailId=%s（%s）' % (mail_id, _account_text({}, target_slot)))

    flow, info = da.login(target_slot)
    try:
        mails, _raw = read_mails(flow, _server_ms(info))
        target = next((row for row in mails if row['id'] == mail_id), None)
        if target is None:
            raise RuntimeError('邮件 %s 不在当前列表中，已停止（可能已被其他存档领取）' % mail_id)
        expected = _role_set(info)
        user = read_user(flow)
        before_wallet = data.wallet(user, info)
        before_bag = data.inventory(info)
        log('[邮箱] 目标邮件：《%s》发件人=%s 附件=%s 到期=%s'
            % (target['title'], target['sender'], target['attachText'] or '无',
               target['expireAt'] or '未提供'))

        unknown = None
        try:
            reply = flow.request(data.CLAIM_ROUTE, {'mailId': mail_id})
        except Exception as exc:
            unknown = str(exc)
            reply = None
            log('[!] 领取请求异常：%s；结果未知，不重试，只读一次列表核对' % exc)

        after_info, after_user, after_wallet, after_bag = snapshot(
            flow, target_slot, expected)
        after_mails, _after_raw = read_mails(flow, _server_ms(after_info))
        removed = not any(row['id'] == mail_id for row in after_mails)

        problems = []
        give = []
        summary_text = ''
        rejected = None
        if unknown is not None:
            problems.append('请求超时/异常，服务器是否发放未知（邮件%s）'
                            % ('已消失，疑似已发放' if removed else '仍在列表中'))
        else:
            describe = data.describe_reply(reply)
            if not describe['isDict'] or describe.get('error') or (
                    describe.get('code') not in (None, 200)):
                rejected = describe.get('error') or describe
                problems.append('服务器拒绝领取：%s（未重试）' % rejected)
            else:
                give = data.describe_give(reply)
                summary_text = ' · '.join('%s×%s' % (row['name'], row['count'])
                                          for row in give)
                if target['hasAttach'] and not give:
                    problems.append('邮件标记有附件，但回包未下发 give；'
                                    '按客户端逻辑此时等同纯删除')
                if not removed:
                    problems.append('领取后邮件仍在列表中')

        wallet_delta = {key: after_wallet.get(key, 0) - before_wallet.get(key, 0)
                        for key in set(before_wallet) | set(after_wallet)
                        if after_wallet.get(key, 0) != before_wallet.get(key, 0)}
        bag_delta = {key: int(after_bag.get(key, 0) - before_bag.get(key, 0))
                     for key in set(before_bag) | set(after_bag)
                     if int(after_bag.get(key, 0) - before_bag.get(key, 0)) != 0}

        if removed:
            log('[邮箱] 邮件《%s》已从列表消失' % target['title'])
        if summary_text:
            log('[邮箱] 回包发放：%s' % summary_text)
        if wallet_delta:
            log('[邮箱] 余额变化：%s' % '；'.join(
                '%s %+d' % (data.WALLET_LABELS.get(key, key), value)
                for key, value in sorted(wallet_delta.items())))
        if bag_delta:
            log('[邮箱] 背包变化：%s' % '；'.join(
                '%s(%s) %+d' % (key, data.prop_name(key) or '未知', value)
                for key, value in sorted(bag_delta.items())))
        if problems:
            log('[!] 领取核对异常（不重试）：' + '；'.join(problems))
        else:
            log('[邮箱] 领取核对通过：邮件已删除，发放与背包/余额变化已记录')

        payload = {
            'ok': unknown is None and not problems,
            'mailId': mail_id,
            'title': target['title'],
            'sender': target['sender'],
            'attachText': target['attachText'],
            'slot': target_slot,
            'account': str(da.USERNAME or ''),
            'roles': _role_names(after_info),
            'sent': True,
            'removed': removed,
            'rejected': rejected,
            'give': give,
            'giveText': summary_text,
            'walletDelta': wallet_delta,
            'bagDelta': bag_delta,
            'walletBefore': before_wallet,
            'walletAfter': after_wallet,
            'problems': problems,
            'timeout': unknown,
            'reply': reply if isinstance(reply, dict) else {'raw': reply},
            'mails': after_mails,
            'summary': data.summarize(after_mails),
            'finishedAt': data.refresh_time(),
        }
        payload['reply'] = reply if isinstance(reply, dict) else {'raw': reply}
        emit('RESULT', payload)
        state = {'ok': True, 'account': str(da.USERNAME or ''), 'uid': str(da.UID or ''),
                 'slot': target_slot, 'mails': after_mails,
                 'summary': payload['summary'], 'wallet': after_wallet,
                 'walletLabels': data.WALLET_LABELS,
                 'roles': _role_names(after_info),
                 'scannedAt': data.refresh_time(), 'error': None}
        emit('STATE', state)
        return payload
    finally:
        flow.disconnect()


def main():
    parser = argparse.ArgumentParser(description='邮箱读取与领取（领取并删除，不重试）')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--scan', action='store_true', help='只读邮件列表')
    action.add_argument('--claim', help='领取并删除指定 mailId（单封、单请求）')
    parser.add_argument('--slot', type=int, default=None, help='存档槽位，默认取账号文件里的槽位')
    args = parser.parse_args()
    try:
        if args.scan:
            scan(args.slot)
            return 0
        payload = claim(args.claim, args.slot)
        return 0 if payload.get('ok') else 1
    except SystemExit:
        return 1
    except Exception as exc:
        log('[邮箱] 执行失败：%s' % exc)
        emit('ERROR', {'error': str(exc), 'kind': 'claim' if args.claim else 'scan'})
        return 1


if __name__ == '__main__':
    sys.exit(main())
