# -*- coding: utf-8 -*-
"""遗迹寻宝（Activity posName=relicTreasure，期数随配置包自动跟随）。

机制（48.30 客户端 modules/relicTreasure）：
- 全部玩法只走两条路由：beginRelicTreasure {id:节点} 扣藏宝图残页进节点，
  endRelicTreasure {win:0/1} 结算发奖并推进 relicTreasure.curId。
- 事件类型（RelicEvent.json）：普通事件(eventType 3)自动成功；答题(2)与三个
  精英节点（北斗七星/真真假假/牛金牛，eventType 1/2）客户端本地判定——协议层
  直接提交 win=1（用户确认口径：直接提交胜利即可）。若某节点服务器实际校验
  战斗记录，end 会回 error，按口径跳过该节点并留日志，绝不重试。
- 藏宝图残页 itemId 从 RelicTreasure 表 subType 读取（本期 101048055），不硬编码。
- 节点图全读 RelicTreasure.json：主路 101→112、三条支路 221→222 / 241→242 /
  271→272。挖完主路后跳挖支路（前驱已挖即视为可达）；服务器若拒绝跳挖则
  停止支路并留日志。
- 本期活动 id 绑定读 Common.json 的 relicTreasureActivityId（服务器下发口径），
  RelicTask 按它过滤，任务奖励（rewardId 10871）是残页主要来源：先领任务再挖。
"""
import json
import time

from game_config import table

ROUTE_BEGIN = 'scene.activityHandler.beginRelicTreasure'
ROUTE_END = 'scene.activityHandler.endRelicTreasure'


def _current_activity_id():
    node = table('Common').get('1') or {}
    try:
        return int(node.get('relicTreasureActivityId') or 0)
    except (TypeError, ValueError):
        return 0


def _page_item_id():
    for row in table('RelicTreasure').values():
        if isinstance(row, dict) and row.get('subType'):
            return str(row.get('subType'))
    return ''


def _nodes():
    return {str(row.get('id')): row for row in table('RelicTreasure').values()
            if isinstance(row, dict) and row.get('id')}


def _next_ids(node):
    raw = str(node.get('nextId') or '-1')
    return [part.strip() for part in raw.split(';') if part.strip().isdigit()]


def _bag_count(info, page_id):
    """存档快照里的藏宝图残页数：背包 + 仓库都算（客户端统计口径一致）。

    快照是登录时的数据，任务领奖新进的残页由 execute() 里的本地账本累加，
    不依赖任何拉取路由——背包没有"按需读取"的接口。
    """
    bag = (info or {}).get('bag')
    if not isinstance(bag, dict):
        return 0
    total = 0
    for key in ('item', 'warehouseItem'):
        rows = bag.get(key)
        if not isinstance(rows, dict):
            continue
        for row_key, item in rows.items():
            if isinstance(item, dict) and str(item.get('id', row_key)) == page_id:
                total += int(item.get('count') or 0)
    return total


def _give_pages(reply, page_id):
    """从领奖回包 give[] 里数出残页入账（type=item & subType=残页id）。"""
    total = 0
    for entry in (reply or {}).get('give') or []:
        if isinstance(entry, dict) and entry.get('type') == 'item' \
                and str(entry.get('subType')) == page_id:
            total += int(entry.get('count') or 0)
    return total


def _state(info):
    """存档快照里的 relicTreasure：{curId, progress:{节点id:{rewardCnt}}}。"""
    node = (info or {}).get('relicTreasure')
    return node if isinstance(node, dict) else {}


def _dug(progress, node_id):
    return str(node_id) in (progress or {})


def claim_tasks(flow, activity_id):
    """领取本期 RelicTask 已完成任务（label 86，id 见 RelicTask.json）。"""
    task_ids = {str(row.get('id')) for row in table('RelicTask').values()
                if isinstance(row, dict) and int(row.get('activityId') or 0) == activity_id}
    if not task_ids:
        print('[遗迹寻宝] RelicTask 表里没有本期任务配置', flush=True)
        return 0, 0
    try:
        reply = flow.request('scene.questHandler.getQuestList', {})
    except Exception as exc:
        print('[遗迹寻宝] 任务列表读取失败：%s' % exc, flush=True)
        return 0, 0
    quests = reply.get('quest') or []
    claimed = gained = 0
    for quest in quests:
        if not isinstance(quest, dict):
            continue
        qid = str(quest.get('id') or '')
        if qid not in task_ids or int(quest.get('status', 0) or 0) != 2:
            continue
        result = flow.request('scene.questHandler.commitQuest', {'qId': int(qid)})
        if isinstance(result, dict) and not result.get('error') and result.get('code') == 200:
            claimed += 1
            gained += _give_pages(result, _page_item_id())
            give = result.get('give') or result.get('drops') or []
            print('[遗迹寻宝] 任务%s奖励已领取：%s' % (qid, json.dumps(give, ensure_ascii=False)),
                  flush=True)
        else:
            reason = result.get('error') if isinstance(result, dict) else result
            print('[遗迹寻宝] 任务%s领取失败：%s' % (qid, reason), flush=True)
        time.sleep(2)
    if claimed:
        print('[遗迹寻宝] 共领取 %d 个任务奖励' % claimed, flush=True)
    else:
        print('[遗迹寻宝] 没有已完成待领取的寻宝任务', flush=True)
    return claimed, gained


def execute(flow, info):
    """主流程：领任务 → 全图挖（残页够就挖，win=1 提交）→ 点券防护。"""
    activity_id = _current_activity_id()
    if not activity_id:
        print('[遗迹寻宝] Common.json 没有本期 relicTreasureActivityId，跳过', flush=True)
        return
    page_id = _page_item_id()
    if not page_id:
        print('[遗迹寻宝] RelicTreasure 表读不到残页道具 id，跳过', flush=True)
        return
    before = (flow.request('connector.roleHandler.getUserInfo', {}).get('user') or {}).get('ticket')
    claimed, gained = claim_tasks(flow, activity_id)
    pages = _bag_count(info, page_id) + gained
    print('[遗迹寻宝] 残页账本：快照 %d + 任务新进 %d = %d'
          % (pages - gained, gained, pages), flush=True)

    nodes = _nodes()
    state = _state(info)
    progress = state.get('progress') or {}
    cur = str(state.get('curId') or '')
    if not cur or cur not in nodes:
        cur = next((nid for nid, row in sorted(nodes.items())
                    if row.get('prevId') in (0, '0') and not _dug(progress, nid)), '')
    if not cur:
        print('[遗迹寻宝] 存档里没有寻宝进度，也无法定位起点节点，跳过', flush=True)
        return
    print('[遗迹寻宝] 起点 %s，背包残页 %d' % (nodes[cur].get('name'), pages), flush=True)

    dug = spent = skipped = 0
    queue = [cur]
    seen = set()
    while queue:
        node_id = queue.pop(0)
        if node_id in seen or node_id not in nodes:
            continue
        node = nodes[node_id]
        if _dug(progress, node_id):
            seen.add(node_id)
            queue.extend(_next_ids(node))
            continue
        cost = int(node.get('count') or 0)
        if pages < cost:
            print('[遗迹寻宝] 残页不足（需 %d，剩 %d），停止在 %s'
                  % (cost, pages, node.get('name')), flush=True)
            break
        begin = flow.request(ROUTE_BEGIN, {'id': int(node_id)})
        if not isinstance(begin, dict) or begin.get('code') != 200 or begin.get('error'):
            reason = begin.get('error') if isinstance(begin, dict) else begin
            print('[遗迹寻宝] 进入 %s 失败：%s；该节点跳过'
                  % (node.get('name'), reason), flush=True)
            if '不足' in str(reason):
                # 服务器口径与本地账本不一致（本地多记），按服务器口径收尾
                print('[遗迹寻宝] 服务器判定残页不足，提前收尾', flush=True)
                break
            skipped += 1
            continue
        end = flow.request(ROUTE_END, {'win': 1})
        if not isinstance(end, dict) or end.get('code') != 200 or end.get('error'):
            reason = end.get('error') if isinstance(end, dict) else end
            # 服务器不认「直接提交胜利」时放弃该节点（战斗类节点可能要求真实战斗记录）
            print('[遗迹寻宝] %s 提交胜利被拒：%s；跳过该节点不重试'
                  % (node.get('name'), reason), flush=True)
            if '不足' in str(reason):
                break
            skipped += 1
            continue
        fresh = end.get('relicTreasure') or begin.get('relicTreasure') or {}
        give = end.get('give') or []
        pages -= cost
        spent += cost
        dug += 1
        seen.add(node_id)
        if isinstance(fresh, dict):
            progress = fresh.get('progress') or progress
            info['relicTreasure'] = fresh
            nxt = str(fresh.get('curId') or '')
            if nxt in nodes:
                cur = nxt
        print('[遗迹寻宝] %s：提交胜利，奖励 %s（残页剩 %d）'
              % (node.get('name'), json.dumps(give, ensure_ascii=False), pages), flush=True)
        queue = [cur] + [nid for nid in _next_ids(nodes[cur]) if nid not in seen] \
            + [nid for nid in _next_ids(node) if nid not in seen]
        time.sleep(2)

    print('[遗迹寻宝] 本轮结束：新挖 %d 节点（花 %d 残页），跳过 %d，剩余 %d 页'
          % (dug, spent, skipped, pages), flush=True)
    after = (flow.request('connector.roleHandler.getUserInfo', {}).get('user') or {}).get('ticket')
    if after != before:
        raise RuntimeError('[遗迹寻宝] 本活动不该花点券，但点券 %s→%s；立即停止' % (before, after))
    print('[遗迹寻宝] 点券 %s→%s（未变化）' % (before, after), flush=True)


def run(flow, info=None):
    """日常执行入口：窗口关闭时只报不请求。"""
    import activity_availability
    reason = activity_availability.disabled_reason('RUN_RELIC_TREASURE')
    if reason:
        print('[遗迹寻宝] %s；未发送请求' % reason, flush=True)
        return
    execute(flow, info or {})
