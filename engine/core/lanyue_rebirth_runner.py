"""轮回试炼：按当期官方活动窗口免费逐层挑战并领取已达标阶段奖励。"""
import time


MAX_LAYER = 13


def _fail(message):
    raise RuntimeError("[轮回试炼] " + message)


def stop_requested():
    import os
    flag=os.environ.get("LANYUE_STOP_FILE")
    return bool(flag and os.path.isfile(flag))


def run(flow, info, record_index, *, sleep=time.sleep, wait=10, mode="run_claim", max_layer=MAX_LAYER):
    if mode not in ("run_claim","run_only","claim_only") or type(max_layer) is not int or not 1<=max_layer<=13:
        raise ValueError("轮回试炼设置无效")
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("轮回试炼：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("轮回试炼：存档资料无效")
    from activity_availability import require_open
    import rebirth_trial as rt
    from teacher_trial import enter

    def request(route, params):
        reply = flow.request(route, params)
        if not isinstance(reply, dict):
            _fail("服务器未返回有效响应，停止且不重发")
        if reply.get("error") or reply.get("code", 200) != 200:
            _fail("服务器拒绝请求：%s" % (reply.get("error") or reply.get("code")))
        if reply.get("consume"):
            _fail("回包出现非预期消耗，停止且不重发")
        return reply

    def refresh():
        fresh = enter(flow, record_index)
        if not isinstance(fresh, dict):
            _fail("刷新存档失败，停止且不重发")
        info.clear()
        info.update(fresh)
        state = rt.state(info)
        if not isinstance(state, dict) or state.get("actId") is None:
            _fail("服务器未提供活动期次，无法确认挑战结果")
        return info

    try:
        require_open("RUN_REBIRTH_TRIAL")
        initial = rt.state(info)
        period = initial.get("actId")
        if period is None:
            _fail("服务器未提供活动期次，停止")
        before_wallet = rt.wallet(flow)
        current = initial if mode=="claim_only" else rt.run(flow, info, refresh, request, wait=wait, sleep=sleep, log=print, max_layer=max_layer)
        if not isinstance(current, dict) or current.get("actId") != period:
            _fail("挑战后期次变化，停止")
        fresh = refresh()
        after = rt.state(fresh)
        if after.get("actId") != period or int(after.get("cur", -1)) < int(initial.get("cur", 0)):
            _fail("挑战后进度异常，停止")
        claimed = []
        for layer in (() if mode=="run_only" else rt.REWARDS):
            if stop_requested(): break
            require_open("RUN_REBIRTH_REWARD")
            fresh = refresh()
            state = rt.state(fresh)
            rid = str(1800100 + layer)
            if state.get("actId") != period:
                _fail("领奖前活动期次变化，停止")
            if int(state.get("cur", 0)) < layer or state.get("reward", {}).get(rid) != 1:
                continue
            if stop_requested(): break
            reply = request("scene.rebirthTowerHandler.getReward", {"id": int(rid)})
            after_info = refresh()
            after_state = rt.state(after_info)
            if after_state.get("actId") != period or after_state.get("reward", {}).get(rid) == 1:
                _fail("阶段奖励标记未按预期变化，停止且不重发")
            if rt.wallet(flow) != before_wallet:
                _fail("领奖后钱包发生变化，停止")
            claimed.append(layer)
            print("[轮回试炼] 已领取第%d层阶段奖励" % layer, flush=True)
        print("[轮回试炼] 结束：当前第%d层，本次领取阶段奖励%s" % (
            int(rt.state(info).get("cur", 0)),
            "、".join(str(x) for x in claimed) if claimed else "无"), flush=True)
        return {"completed": 1, "layer": int(rt.state(info).get("cur", 0)), "claimed": claimed}
    except RuntimeError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        _fail("配置或回包格式异常：%s" % exc)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    raise SystemExit(0)
