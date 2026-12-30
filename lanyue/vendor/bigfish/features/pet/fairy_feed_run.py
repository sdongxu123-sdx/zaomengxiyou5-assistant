# -*- coding: utf-8 -*-
"""幻兽灵魂喂养 编排层（自选幻兽 + 当日喂满）。

Web 工具箱页面靠这里的 __FEED_*__ 标记事件渲染表格：
  __FEED_STATE__   只读状态（幻兽列表 + 每只的喂满预估）
  __FEED_RESULT__  一次写操作的结果（附最新 state）
  __FEED_ERROR__   执行失败
命令行默认只打两行摘要，加 --verbose 打印完整文字表格。

默认【只读看状态】。真正喂养要显式加 --apply：
  （无参）                     只读：配额、每只幻兽单次消耗与喂满预估
  --feed --entity <entityId> --apply    给指定幻兽喂到今日上限
  --feed --name 金莲 --apply            按名字选（唯一匹配才行）
  --feed --ordinal 1 --apply            按序号选（1 起，等级降序）
  --feed ... --times N --apply          只喂 N 次，不喂满
  --feed ... --item --apply             用妖元喂养（feedId=99999，不吃每日次数）
  --feed-all --apply           一键喂养：按等级顺序把今日灵魂次数用完

日常任务的「喂养幻兽（装备位）」走 do_feed_equipped()，由 daily_auto 进程内调用。

安全约束：喂养是逐次发送的写操作（客户端也是循环发），但总次数受服务器
everyDaySetting 计数约束，回包计数一到上限立即停止，不越界、不重试被拒的那一次。

示例：
  python fairy_feed_run.py
  python fairy_feed_run.py --feed --name 金莲 --apply
  python fairy_feed_run.py --feed --entity 570714954_r0_190040001_0f --apply
  python fairy_feed_run.py --feed-all --apply
"""
import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import fairy_feed_api as api    # noqa: E402
import fairy_feed_data as ffd   # noqa: E402

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da  # noqa: E402
import events  # noqa: E402
import session  # noqa: E402


def connect():
    return session.connect({"uid": da.UID, "username": da.USERNAME,
                            "cookies": da.COOKIES})


def entry(flow):
    return session.enter(flow, da.RECORD_INDEX)


def get_status(info, cfg=None):
    cfg = cfg or ffd.FeedConfig()
    fairies = ffd.list_fairies(info)
    quota = ffd.feed_quota(info, cfg)
    spirit = info.get("spirit")
    char_level = (info.get("p1") or {}).get("level")
    plans = []
    for f in fairies:
        plans.append({"fairy": f, "plan": ffd.plan_feeds(info, f, cfg),
                      "charLevel": ffd.char_level_for(info, f.get("index"))})
    return {"recordName": info.get("name"), "spirit": spirit,
            "charLevel": char_level, "quota": quota,
            "fairies": fairies, "plans": plans,
            "itemTier": cfg.item_tier()}


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    """kind 是完整事件名（FEED_STATE/FEED_RESULT/FEED_ERROR），标记形如 __FEED_STATE__{json}。"""
    events.emit(kind, payload)


def _item_label(sub_type):
    try:
        import item_labels
        return item_labels.name_of(str(sub_type)) or ''
    except Exception:
        return ''


def state_payload(st):
    """把 get_status 的结果整理成页面表格直接可用的行。"""
    rows = []
    for row in st['plans']:
        f = row['fairy']
        p = row['plan']
        rows.append({
            'entityId': f['entityId'],
            'name': f['name'],
            'level': f['level'],
            'step': f['step'],
            'exp': f['exp'],
            'expNeed': f['expNeed'],
            'equipped': f.get('equipped'),
            'index': f.get('index'),
            'charLevel': row.get('charLevel'),
            'feeds': p['feeds'],
            'spiritCost': p['spiritCost'],
            'levelFrom': p['levelFrom'],
            'levelTo': p['levelTo'],
            'stops': p['stops'],
            'stopText': stop_text(p['stops']),
        })
    item = st.get('itemTier') or {}
    return {
        'recordName': st['recordName'],
        'spirit': st['spirit'],
        'charLevel': st['charLevel'],
        'quota': st['quota'],
        'fairies': rows,
        'itemTier': {
            'consumeSubType': item.get('consumeSubType'),
            'consumeName': _item_label(item.get('consumeSubType')),
            'consumeCount': item.get('consumeCount'),
            'fairyExpAdd': item.get('fairyExpAdd'),
            'critRate': item.get('critRate'),
        } if item else None,
    }


def print_summary(st):
    q = st['quota']
    log('存档: %s  角色等级 %s  灵魂 %s' % (
        st['recordName'], st['charLevel'], st['spirit']))
    log('今日灵魂喂养: 已用 %d / %d（剩 %d）  [%s]  可喂养幻兽 %d 只' % (
        q['used'], q['total'], q['left'],
        q.get('sourceText') or ffd.quota_source_text(q),
        sum(1 for row in st['plans'] if row['plan']['feeds'] > 0)))


def emit_state(flow, cfg):
    """重新进入存档读一次状态并推送给页面。"""
    st = get_status(entry(flow), cfg)
    payload = state_payload(st)
    payload['slot'] = da.RECORD_INDEX
    emit('FEED_STATE', payload)
    return st


def do_feed_all(flow, cfg, progress=None):
    """一键喂养：每轮重新进入存档，按等级顺序挑一只还能喂的幻兽喂到上限。

    每轮都会把该幻兽记进 tried，所以最多循环“幻兽只数”次；服务器计数到达
    今日上限即停。任何一只失败（feed_to_limit 内部已停止发送）都不会重发。
    """
    tried = []
    rounds = []
    total_feeds = 0
    total_cost = 0
    total_exp = 0
    total_crits = 0
    stop = None
    while True:
        info = entry(flow)
        quota = ffd.feed_quota(info, cfg)
        if quota['left'] <= 0:
            stop = 'daily'
            break
        fairies = ffd.list_fairies(info)
        target = None
        for fairy in fairies:
            if fairy['entityId'] in tried:
                continue
            if ffd.plan_feeds(info, fairy, cfg)['feeds'] > 0:
                target = fairy
                break
        if target is None:
            stop = 'none'
            break
        tried.append(target['entityId'])
        result = api.feed_to_limit(flow, info, target, cfg, progress=progress)
        if result['feeds'] <= 0:
            stop = result['stop'] or 'stalled'
            break
        total_feeds += result['feeds']
        total_cost += result['spiritCost']
        total_exp += result['addExp']
        total_crits += result['crits']
        rounds.append({
            'name': target['name'], 'entityId': target['entityId'],
            'feeds': result['feeds'], 'spiritCost': result['spiritCost'],
            'addExp': result['addExp'], 'crits': result['crits'],
            'levelFrom': result['levelFrom'], 'levelTo': result['levelTo'],
            'stop': result['stop'],
        })
        stop = result['stop']
        if stop == 'daily':
            break
    return {
        'feeds': total_feeds, 'spiritCost': total_cost, 'addExp': total_exp,
        'crits': total_crits, 'rounds': rounds, 'stop': stop,
    }


def feed_all_text(result):
    if not result['rounds']:
        return '没有可喂养的幻兽（%s）' % (api.STOP_TEXT.get(result['stop'],
                                                    result['stop'] or '未知'))
    parts = ['%s %d次 Lv%d→%d' % (r['name'], r['feeds'], r['levelFrom'], r['levelTo'])
             for r in result['rounds']]
    return '共喂 %d 次（%s），消耗灵魂 %s，+%s 经验，暴击 %d 次' % (
        result['feeds'], '、'.join(parts), result['spiritCost'],
        result['addExp'], result['crits'])


def _print_status(st):
    q = st["quota"]
    print("存档: %s  角色等级 %s  灵魂 %s" % (
        st["recordName"], st["charLevel"], st["spirit"]))
    print("今日灵魂喂养: 已用 %d / %d（剩 %d）  [次数按角色存档计，非按幻兽]"
          % (q["used"], q["total"], q["left"]))
    print("  配额来源: %s" % (q.get("sourceText") or ffd.quota_source_text(q)))
    print("  判断时间: %s（模拟客户端 serverTime）"
          % (ffd.format_client_time(q.get("clientTime")) or "未知"))

    print("\n=== 幻兽（喂满预估）===")
    for row in st["plans"]:
        f = row["fairy"]
        p = row["plan"]
        print("\n%s  Lv%d %s阶  exp %s/%s" % (
            f["name"], f["level"], f["step"], f["exp"], f["expNeed"]))
        print("  entityId: %s" % f["entityId"])
        print("  喂满今日次数：%d 次，消耗灵魂 %s，Lv%d -> Lv%d"
              % (p["feeds"], p["spiritCost"], p["levelFrom"], p["levelTo"]))
        if p["stops"]:
            print("  停止原因: %s" % stop_text(p["stops"]))

    item = st.get("itemTier")
    if item:
        print("\n妖元喂养（不吃每日次数）：消耗 %s×%s，+经验%s，暴击率%s"
              % (item["consumeSubType"], item["consumeCount"],
                 item["fairyExpAdd"], item["critRate"]))


def stop_text(stops):
    return "、".join(api.STOP_TEXT.get(s, s) for s in stops)


def do_feed(flow, info, entity_id=None, name=None, ordinal=None,
            times=None, use_item=False, cfg=None):
    cfg = cfg or ffd.FeedConfig()
    fairy, err = ffd.pick_fairy(info, entity_id=entity_id, name=name,
                                ordinal=ordinal)
    if fairy is None:
        return False, err, None
    if use_item:
        item = cfg.item_tier()
        if not item:
            return False, "配表缺少妖元档", None
        try:
            raw = api.feed_once(flow, fairy["entityId"], ffd.ITEM_FEED_ID,
                                ffd.role_index(info),
                                time_ms=ffd.client_now_ms(info))
        except Exception as e:
            return False, str(e), None
        return True, ("%s 妖元喂养成功：+%s经验%s"
                      % (fairy["name"], api.add_exp(raw),
                         "（暴击）" if api.is_crit(raw) else "")), raw

    if times is not None:
        times = int(times)
    max_feeds = times if times else None
    result = api.feed_to_limit(flow, info, fairy, cfg, max_feeds=max_feeds,
                               progress=lambda s: print("  " + s))
    stop = result["stop"]
    msg = ("%s：喂了 %d 次，共 +%s 经验（暴击 %d 次），消耗灵魂 %s，"
           "Lv%d -> Lv%d；停止原因：%s"
           % (fairy["name"], result["feeds"], result["addExp"],
              result["crits"], result["spiritCost"],
              result["levelFrom"], result["levelTo"],
              api.STOP_TEXT.get(stop, stop or "未知")))
    if result["feeds"] == 0 and stop == "daily":
        msg = "今日灵魂喂养次数已用完（%d/%d），未喂养" % (
            result["quota"]["used"], result["quota"]["total"])
    return result["feeds"] > 0, msg, result


def do_feed_equipped(flow, info, apply=False, cfg=None):
    """日常任务入口：只喂养装备位上的幻兽，用完今日剩余免费次数即停。

    不设次数上限，配额以服务器 everyDaySetting 计数为准；feed_to_limit 逐次发送
    且被拒绝的那一次不重发。装备位为空时不发任何请求，只回一条跳过。
    """
    cfg = cfg or ffd.FeedConfig()
    equipped = [f for f in ffd.list_fairies(info) if f.get("equipped")]
    if not equipped:
        return False, "[幻兽喂养] 装备位为空，跳过（本次不喂养）", None
    names = "、".join("%s Lv%d" % (f["name"], f["level"]) for f in equipped)
    if not apply:
        return False, ("[幻兽喂养] 预演：将喂养装备位幻兽 %s，只用今日剩余免费次数"
                       "，加 --apply 执行" % names), None
    rounds = []
    total_feeds = 0
    for fairy in equipped:
        result = api.feed_to_limit(flow, info, fairy, cfg)
        total_feeds += result["feeds"]
        rounds.append("%s Lv%d→%d：喂 %d 次，消耗灵魂 %s，+%s 经验，暴击 %d 次，停止原因：%s" % (
            fairy["name"], result["levelFrom"], result["levelTo"], result["feeds"],
            result["spiritCost"], result["addExp"], result["crits"],
            api.STOP_TEXT.get(result["stop"], result["stop"] or "未知")))
    if total_feeds == 0:
        return False, ("[幻兽喂养] 跳过（装备位 %s 今日无可喂次数）：%s"
                       % (names, "；".join(rounds))), None
    return True, "[幻兽喂养] 共 %d 次：%s" % (total_feeds, "；".join(rounds)), None


def _get_arg(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main(argv):
    apply_ = "--apply" in argv
    verbose = "--verbose" in argv
    cfg = ffd.FeedConfig()
    flow = connect()
    try:
        if "--feed-all" in argv:
            if not apply_:
                emit_state(flow, cfg)
                log('预演：一键喂养将按等级顺序把今日灵魂次数用完，加 --apply 执行')
                return 0
            log('[喂养] 一键喂养（灵魂）：按等级顺序逐只喂，服务器今日计数到顶即停；'
                '被服务器拒绝的那一次不会重发。')
            result = do_feed_all(flow, cfg, progress=lambda s: log('  ' + s))
            text = feed_all_text(result)
            log('[喂养] %s' % text)
            emit('FEED_RESULT', {
                'ok': result['feeds'] > 0, 'mode': 'all', 'text': text,
                'feeds': result['feeds'], 'spiritCost': result['spiritCost'],
                'addExp': result['addExp'], 'crits': result['crits'],
                'stop': result['stop'], 'stopText': api.STOP_TEXT.get(
                    result['stop'], result['stop'] or ''),
                'rounds': result['rounds'],
            })
            emit_state(flow, cfg)
            return 0

        if "--feed" in argv:
            entity_id = _get_arg(argv, "--entity")
            name = _get_arg(argv, "--name")
            ordinal = _get_arg(argv, "--ordinal")
            times = _get_arg(argv, "--times")
            use_item = "--item" in argv
            info = entry(flow)
            if not apply_:
                fairy, err = ffd.pick_fairy(info, entity_id=entity_id,
                                            name=name, ordinal=ordinal)
                if fairy is None:
                    log(err)
                    emit('FEED_ERROR', {'error': err})
                    return 1
                plan = ffd.plan_feeds(info, fairy, cfg)
                n = int(times) if times else plan['feeds']
                log('预演：将对 %s (Lv%d) 喂养 %s 次' % (
                    fairy['name'], fairy['level'], '妖元' if use_item else n))
                log('  今日剩余次数 %d，预计消耗灵魂 %s' % (
                    plan['quota']['left'],
                    plan['spiritCost'] if not times and not use_item else '?'))
                log('  加 --apply 才会真正执行')
                emit_state(flow, cfg)
                return 0
            ok, msg, raw = do_feed(flow, info, entity_id, name, ordinal,
                                   times, use_item, cfg)
            log('[喂养] %s' % msg)
            summary = {}
            if isinstance(raw, dict):
                if use_item:
                    summary = {'addExp': api.add_exp(raw),
                               'crit': 1 if api.is_crit(raw) else 0, 'feeds': 1}
                else:
                    summary = {key: raw.get(key) for key in
                               ('feeds', 'spiritCost', 'addExp', 'crits',
                                'levelFrom', 'levelTo', 'stop')}
            emit('FEED_RESULT', {
                'ok': bool(ok), 'mode': 'item' if use_item else 'spirit',
                'text': msg, 'entityId': entity_id or '', 'summary': summary,
            })
            emit_state(flow, cfg)
            return 0

        st = get_status(entry(flow), cfg)
        payload = state_payload(st)
        payload['slot'] = da.RECORD_INDEX
        emit('FEED_STATE', payload)
        if verbose:
            _print_status(st)
        else:
            print_summary(st)
        return 0
    except (Exception, SystemExit) as exc:
        log('[喂养] 执行失败：%s' % exc)
        emit('FEED_ERROR', {'error': str(exc)})
        return 1
    finally:
        flow.disconnect()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
