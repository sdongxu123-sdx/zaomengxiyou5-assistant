"""通天祝福：领取掉宝率加成＋灵魂/经验 200% 加成（BuffScene 99003201，配置时长 4320 分钟）。

路由 scene.giftHandler.getTongTianBuff（395）。请求参数全仓没有调用样本，按空参发送；
首跑开「原始回包落盘」（ZM5_RAW_LOG=1）核对回包，若服务器要求参数再按回包补。
"""
LABEL = "通天祝福"
REJECT_HINTS = ("已领取", "已领完", "已领", "重复领取", "重复", "暂未开放", "未开放")


def run(flow):
    """单请求领取；业务拒绝只记一行 WARN，返回是否领取成功。"""
    reply = flow.request("scene.giftHandler.getTongTianBuff", {})
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        reason = (reply.get("error") or reply.get("code")) \
            if isinstance(reply, dict) else reply
        text = str(reason)
        if any(hint in text for hint in REJECT_HINTS):
            print("[%s] WARN 服务器判定不可领（%s），跳过" % (LABEL, text), flush=True)
        else:
            print("[%s] WARN 领取失败：%s" % (LABEL, text), flush=True)
        return False
    print("[%s] 领取：掉宝率加成，灵魂/经验加成 200%%" % LABEL, flush=True)
    return True