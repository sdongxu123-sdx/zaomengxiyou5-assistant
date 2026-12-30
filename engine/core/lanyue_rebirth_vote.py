"""Verified next-period preference vote; independent of battle and daily plans."""
import hashlib,json
import rebirth_trial as rt
from activity_availability import require_open

GET="scene.rebirthTowerHandler.getVoteInfo"
VOTE="scene.rebirthTowerHandler.vote"

def binding(policy):
    names=policy.get("vote_names")
    limit=policy.get("vote_max")
    floor=policy.get("vote_floor")
    if (not isinstance(names,list) or not 1<=len(names)<=30 or
            type(limit) is not int or not 1<=limit<=min(3,len(names)) or
            type(floor) is not int or floor<1):
        raise RuntimeError("当前投票配置未核实")
    candidate={"period":policy["activity_id"],"floor":floor,"max":limit,"names":list(names)}
    candidate["fingerprint"]=hashlib.sha256(json.dumps(candidate,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf8")).hexdigest()
    return candidate

def parse(reply,policy):
    rt.checked(reply)
    if reply.get('consume')!={}:rt._not_consumed(reply)
    base=binding(policy)
    raw=reply.get("vote");mark=reply.get("voteNum")
    if not isinstance(raw,dict) or type(mark) not in (int,bool) or mark<0:
        raise RuntimeError("服务器未明确返回投票状态")
    valid={str(i) for i in range(len(base["names"]))}
    if any(k not in valid or type(v) is not int or not 0<=v<=10**9 for k,v in raw.items()):
        raise RuntimeError("投票总数回包异常")
    return {**base,"status":"voted" if bool(mark) else "ready",
            "counts":[raw.get(str(i),0) for i in range(len(base["names"]))]}

def read(flow,info,policy):
    base=binding(policy)
    state=rt.state(info);rt._assert_period(state,policy)
    if state["cur"]<base["floor"]:
        return {**base,"status":"locked","counts":[]}
    try:require_open("RUN_REBIRTH_TRIAL")
    except RuntimeError:
        return {**base,"status":"closed","counts":[]}
    return parse(flow.request(GET,{}),policy)

def submit(flow,info,refresh,policy,selection,fingerprint,period,on_boundary=lambda:None,on_verify=lambda:None):
    base=binding(policy)
    if (type(period) is not int or period!=base["period"] or
            not isinstance(fingerprint,str) or fingerprint!=base["fingerprint"]):
        raise RuntimeError("活动或候选配置变化，请重新读取")
    if (not isinstance(selection,list) or not 1<=len(selection)<=base["max"]
            or any(type(i) is not int or not 0<=i<len(base["names"]) for i in selection)
            or len(set(selection))!=len(selection)):
        raise ValueError("请选择有效且不重复的妖王")
    require_open("RUN_REBIRTH_TRIAL")
    first=rt.state(info);rt._assert_period(first,policy)
    if first["cur"]<base["floor"]:
        raise RuntimeError("尚未达到投票解锁层数")
    before_wallet=rt.wallet(flow)
    before=parse(flow.request(GET,{}),policy)
    if before["status"]!="ready":
        raise RuntimeError("服务器已投票，不重复提交")
    # Fresh read verifies identity/period in the caller before any write.
    now=rt.state(refresh());rt._assert_period(now,policy)
    if now["cur"]<base["floor"] or rt.wallet(flow)!=before_wallet:
        raise RuntimeError("投票前进度或余额发生变化")
    require_open("RUN_REBIRTH_TRIAL")
    # Single explicit write, no retry. Vote list indexes are official
    # CyclicTrialVoteView's zero-based voteName choices.
    on_boundary()
    receipt=parse(flow.request(VOTE,{"voteList":list(selection)}),policy)
    on_verify()
    if receipt["status"]!="voted":
        raise RuntimeError("投票回执未确认已投票，请核对，未重发")
    after_info=refresh();rt._assert_period(rt.state(after_info),policy)
    after=parse(flow.request(GET,{}),policy)
    if after["status"]!="voted" or rt.wallet(flow)!=before_wallet:
        raise RuntimeError("投票后回读标记或钱包未确认，请核对，未重发")
    # Aggregate counts may grow concurrently, but selected votes must
    # increase by at least one and all counts must remain monotonic.
    if any(receipt["counts"][i]<before["counts"][i]+int(i in selection)
           or after["counts"][i]<receipt["counts"][i] for i in range(len(base["names"]))):
        raise RuntimeError("投票计数未确认，请核对，未重发")
    return after
