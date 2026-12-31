"""Dynamic current-period free challenge and confirmed stage-reward runner."""
from lanyue_reward_names import reward_name
import time

MAX_LAYER=None

def _fail(message):
    raise RuntimeError("[轮回试炼] "+message)

def stop_requested():
    import os
    flag=os.environ.get("LANYUE_STOP_FILE")
    return bool(flag and os.path.isfile(flag))

def run(flow,info,record_index,*,sleep=time.sleep,wait=10,mode="run_claim",max_layer=MAX_LAYER):
    if mode not in ("run_claim","run_only","claim_only") or (mode!="claim_only" and (type(max_layer) is not int or not 1<=max_layer<=99)):
        raise RuntimeError("轮回试炼：请选择目标层数后再挑战")
    if type(record_index) is not int or not 0<=record_index<=7 or not isinstance(info,dict):
        raise ValueError("轮回试炼存档资料无效")
    from activity_availability import require_open, rebirth_task_window
    import rebirth_trial as rt
    from teacher_trial import enter
    from lanyue_rebirth_policy import load_policy
    from lanyue_taskbook_runner import _inventory, _has_room

    def request(route,params):
        reply=flow.request(route,params)
        if not isinstance(reply,dict) or reply.get("code")!=200 or reply.get("error"):
            _fail("服务器拒绝或未明确确认请求，停止且不重发")
        rt._not_consumed(reply)
        return reply

    def refresh():
        fresh=enter(flow,record_index)
        if not isinstance(fresh,dict) or fresh.get("uid")!=identity:
            _fail("刷新存档身份变化或回包无效，停止且不重发")
        new_role=fresh.get("_id") or fresh.get("rid")
        if role is not None and new_role!=role:
            _fail("刷新后实际存档变化，停止且不重发")
        info.clear();info.update(fresh)
        current=rt.state(info);rt._assert_period(current,policy)
        return info

    try:
        policy=load_policy();identity=info.get("uid");role=info.get("_id") or info.get("rid")
        if identity is None:
            _fail("当前存档身份缺失，未提交")
        initial=rt.state(info);rt._assert_period(initial,policy)
        window=rebirth_task_window()
        if window.get("status")!="open" or window.get("id")!=policy["activity_id"]:
            _fail("轮回试炼官方活动期次或窗口无效，未提交")
        if window.get("reward_only"):
            if mode=="run_only":
                print("[轮回试炼] 挑战期已结束，本方案只挑战，零写跳过",flush=True)
                return {"completed":0,"layer":initial["cur"],"claimed":[]}
            mode="claim_only"
            print("[轮回试炼] 挑战窗口已关闭，只在仍开放的领奖期核对阶段奖励",flush=True)
        before_wallet=rt.wallet(flow)
        if mode!="claim_only":
            require_open("RUN_REBIRTH_TRIAL")
            target=min(max_layer,policy["official_max"])
            rt.run(flow,info,refresh,request,wait=wait,sleep=sleep,log=print,max_layer=target,policy=policy)
        after=rt.state(refresh())
        if after["cur"]<initial["cur"]:
            _fail("挑战后进度回读异常，停止")
        claimed=[];eligible_seen=False
        for layer in (() if mode=="run_only" else rt.reward_layers(policy)):
            if stop_requested():break
            require_open("RUN_REBIRTH_REWARD")
            fresh=refresh();state=rt.state(fresh);reward=policy["rewards"][layer]
            rid=str(reward["id"])
            if state["cur"]<layer or state["reward"].get(rid)!=1:
                continue
            eligible_seen=True
            totals,free,runes=_inventory(fresh,flow)
            pid,qty,kind=reward["pid"],reward["count"],reward["kind"]
            if not _has_room(totals,free,{pid:kind}):
                print("[轮回试炼] 第%d层阶段奖励背包空位不足，保留不领"%layer,flush=True)
                continue
            if rt.wallet(flow)!=before_wallet:
                _fail("领奖前点券或元宝变化，未提交")
            if stop_requested():break
            reply=request("scene.rebirthTowerHandler.getReward",{"id":reward["id"]})
            after_info=refresh();after_state=rt.state(after_info)
            if after_state["cur"]<layer or after_state["reward"].get(rid) not in (0,2):
                _fail("阶段奖励标记未按预期变化，停止且不重发")
            latest,new_free,new_runes=_inventory(after_info,flow)
            expected=totals.copy();expected[pid]+=qty
            space=dict(free)
            if totals[pid]==0:space[kind]-=1
            if latest!=expected or new_free!=space or new_runes!=runes:
                _fail("阶段奖励背包增量或容量未确认，停止且不重发")
            if rt.wallet(flow)!=before_wallet:
                _fail("领奖后钱包发生变化，停止")
            claimed.append(layer)
            print("[轮回试炼] 已领取并核对第%d层阶段奖励：%s×%d"%(layer,reward_name("item",pid),qty),flush=True)
        if mode!='run_only' and not eligible_seen and not stop_requested():
            print('[轮回试炼] 当前没有可领取的阶段奖励，跳过领奖',flush=True)
        print("[轮回试炼] 结束：当前第%d层，本次领取阶段奖励%s"%(rt.state(info)["cur"],"、".join(map(str,claimed)) or "无"),flush=True)
        return {"completed":int(rt.state(info)["cur"]>initial["cur"] or bool(claimed)),"layer":rt.state(info)["cur"],"claimed":claimed}
    except RuntimeError:
        raise
    except (OSError,KeyError,TypeError,ValueError) as exc:
        _fail("配置或回包格式异常："+str(exc))
