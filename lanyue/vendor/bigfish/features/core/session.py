# -*- coding: utf-8 -*-
"""登录进游戏服的统一入口：cookie 换票 → 逐个 gate 试连 → auth → 进存档。

之前每个功能脚本各抄一份同样的 for-ip 循环，认证回包与断连处理也各写一遍；
这里收拢成一处，各脚本只保留「用哪个账号、进哪个槽位」。
"""
import json
import os
from datetime import datetime, timezone, timedelta

from pypomelo.endpoints import GATE_IPS, GATE_PORT
from pypomelo.flow import GameLoginFlow
from pypomelo.login4399 import fetch_game_token

import attach

from runtime_paths import config_path, log_path

ENTRY_ROUTE = "connector.entryHandler.entry"
ZONE = timezone(timedelta(hours=8))
# 握手时服务端会下发全量路由字典+protos; 存本地一份, 下次握手只比对版本号
PROTO_CACHE_FILE = config_path("proto_cache.json")


def connect(account, token=None, gate_ips=None, gate_port=None,
            fail_message="connect fail", proto_cache_path=PROTO_CACHE_FILE):
    """按顺序试 gate，auth 未返回 code=200 就换下一个；全失败抛 fail_message。

    account 至少要有 uid / username / cookies；已换好的 token 可传入复用，
    免得查询线程为同一个号重复请求 4399。

    工作进程里已挂住同一账号的长连接时直接复用，跳过换票与两次握手。
    """
    resident = attach.resident_flow((account or {}).get("uid"))
    if resident is not None:
        return resident
    if not token:
        token = fetch_game_token(account["uid"], account["username"], account["cookies"])
    gates = GATE_IPS if gate_ips is None else gate_ips
    port = GATE_PORT if gate_port is None else gate_port
    for ip in gates:
        flow = GameLoginFlow(uid=account["uid"], token=token,
                             proto_cache_path=proto_cache_path)
        try:
            host, entry_port = flow.query_entry(ip, port)
            auth = flow.auth(host, entry_port)
            if isinstance(auth, dict) and auth.get("code") == 200:
                return flow
            flow.disconnect()
        except Exception:
            flow.disconnect()
    raise RuntimeError(fail_message)


def summer_digest(info):
    """进档 info 里 summerLogin 的摘要：每个 activityId 的进度、高级档与截止日。"""
    summer = info.get('summerLogin') if isinstance(info, dict) else None
    if not isinstance(summer, dict) or not summer:
        return []
    out = []
    for aid in sorted(summer, key=lambda k: str(k)):
        state = summer[aid]
        if not isinstance(state, dict):
            continue
        end = str(state.get('endTime'))
        if end not in (None, '', 0, '0'):
            try:
                end = datetime.fromtimestamp(float(end) / 1000, ZONE).strftime('%Y-%m-%d')
            except (ValueError, TypeError, OSError):
                pass
        reward = state.get('totalReward')
        claimed = (sum(1 for v in reward.values() if v)
                   if isinstance(reward, dict) else 0)
        out.append({'activityId': str(aid), 'days': state.get('days'),
                    'zhizun': bool(state.get('zhizun')),
                    'endTimeText': end, 'claimedCount': claimed})
    return out


def save_entry_dump(reply, slot, uid):
    """进档回包落盘 logs/entry_dump_<uid>_<日期>_slot<N>.json，当天同槽后写覆盖。

    主界面启动时读当天这份来显示活动徽标的服务器实况；任何失败都静默返回，
    不影响进档本身。
    """
    if not isinstance(reply, dict):
        return None
    try:
        info = reply.get("info")
    except AttributeError:
        info = None
    now = datetime.now(ZONE)
    out_dir = log_path()
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        return None
    out_path = os.path.join(out_dir, "entry_dump_%s_%s_slot%d.json"
                            % (str(uid), now.strftime("%Y%m%d"), int(slot)))
    dump = {"savedAt": now.strftime("%Y-%m-%d %H:%M:%S"),
            "slot": int(slot), "uid": str(uid),
            "reply": reply,
            "summerLoginDigest": summer_digest(info) if isinstance(info, dict) else []}
    tmp = out_path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump(dump, stream, ensure_ascii=False, indent=2)
        os.replace(tmp, out_path)
        return out_path
    except (OSError, ValueError, TypeError):
        try:
            os.remove(tmp)
        except OSError:
            pass
        return None


def enter(flow, slot, raw=False, dump=True):
    """进存档；默认返回 info（读不到时退回整个回包，与旧脚本一致）。

    回包顺手落盘一份（每天每账号每槽覆盖），启动时徽标按服务器实况显示；
    常驻连接上反复进档要传 dump=False，别让一次点击重写一遍全存档。
    """
    reply = flow.request(ENTRY_ROUTE, {"index": slot, "userAgent": flow.user_agent})
    # 复用已挂连接时不重写全存档落盘，登录那一次已经写过
    if dump and not getattr(flow, "is_resident", False):
        save_entry_dump(reply, slot, getattr(flow, "uid", ""))
    return reply if raw else reply.get("info", reply)


def open_session(account, slot, token=None, gate_ips=None, gate_port=None,
                 fail_message="connect fail", raw=False):
    """连上并进存档，返回 (flow, info|回包)；进存档失败时先断开再抛。"""
    flow = connect(account, token=token, gate_ips=gate_ips, gate_port=gate_port,
                   fail_message=fail_message)
    try:
        return flow, enter(flow, slot, raw=raw)
    except Exception:
        flow.disconnect()
        raise
