"""成长祝福（新成长登录有礼）：每日领取 2 小时经验/灵魂/掉宝率双倍。

任务 839001「在线（领取每日祝福）」属于成长挑战任务表（taskClass 83，每日重置），
和普通任务一样用 questHandler 读取与提交；奖励 12601 是 BuffScene 的三个 120 分钟加成。
"""
TASK_ID = 839001
LABEL = "成长祝福"
REJECT_HINTS = ("已领取", "已领完", "已领", "重复领取", "重复")


def _quest(quests):
    for row in quests or []:
        if not isinstance(row, dict):
            continue
        try:
            qid = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        if qid == TASK_ID:
            return row
    return None


def _status(quest):
    try:
        return int((quest or {}).get("status", (quest or {}).get("state")) or 0)
    except (TypeError, ValueError):
        return 0


def run(flow):
    """读一次任务列表，只有 status=2 才提交；返回是否领取成功。"""
    reply = flow.request("scene.questHandler.getQuestList", {})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        reason = (reply.get("error") or reply.get("code")) \
            if isinstance(reply, dict) else reply
        print("[%s] 读取任务失败：%s" % (LABEL, reason), flush=True)
        return False
    quest = _quest(reply.get("quest") or [])
    if quest is None:
        print("[%s] 任务列表没有 %d，活动可能未开放，跳过" % (LABEL, TASK_ID), flush=True)
        return False
    status = _status(quest)
    if status == 3:
        print("[%s] 今日已领取，跳过" % LABEL, flush=True)
        return False
    if status != 2:
        print("[%s] 任务未到可领取状态（status=%d），跳过" % (LABEL, status), flush=True)
        return False
    reply = flow.request("scene.questHandler.commitQuest", {"qId": TASK_ID})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        reason = (reply.get("error") or reply.get("code")) \
            if isinstance(reply, dict) else reply
        text = str(reason)
        if any(hint in text for hint in REJECT_HINTS):
            print("[%s] WARN 服务器判定今日已领（%s），跳过" % (LABEL, text), flush=True)
        else:
            print("[%s] WARN 领取失败：%s" % (LABEL, text), flush=True)
        return False
    print("[%s] 领取：经验/灵魂/掉宝率双倍 2 小时" % LABEL, flush=True)
    return True
