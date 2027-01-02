"""绝煞麒麟崖：独立共享宝箱，不混用普通精英2次的规则。
Official data defines the mode; never purchase quota, retry unknown replies,
or run zero-chest battles. Live protocol is not online-validated yet.
"""
from lanyue_reward_names import stage_name, format_items
import json
import random
import time
from pathlib import Path
from lanyue_elite_sweep_list_runner import _stock, _rewards, _consume_only_energy

MID=30810
SHARE=1400700
MAX_DAILY=6
COST=10
MODES=("card","stone","manual","sweep")
LABEL="[绝煞]"
ROUND_DELAY=1.2
SETTLE_EXTRA_DELAY=0
ROUTE="scene.copyHandler.sweep"

def _fail(flow, message):
    deny=getattr(flow,"deny",None)
    if callable(deny):deny(LABEL+message)
    raise RuntimeError(LABEL+message)

def _natural(v):return type(v) is int and v>=0

def _policy(folder=None,mid=MID):
    from version_adaptation import advanced_policy
    row=advanced_policy(mid,folder)
    return {k:row[k] for k in ("battle_power","sweep_power","sweep_star","sweep_unlock","predecessors")}


def _checked(flow,route,params, *, free=True):
    try:reply=flow.request(route,params)
    except Exception as exc:_fail(flow,"请求异常，结果不明，不重发："+type(exc).__name__)
    if not isinstance(reply,dict) or reply.get("code")!=200 or reply.get("error"):
        _fail(flow,"请求未明确成功，停止且不重发："+route)
    if free:
        rows=reply.get("consume") or []
        if not isinstance(rows,list) or any(not isinstance(r,dict) or not _natural(r.get("count",0)) or r.get("count",0)>0 for r in rows):
            _fail(flow,"出现未知或正消耗，停止且不重发")
    return reply

def _wallet(flow):
    reply=_checked(flow,"connector.roleHandler.getUserInfo",{})
    user=reply.get("user")
    if not isinstance(user,dict) or any(not _natural(user.get(k)) for k in ("ticket","yuanbao")):
        _fail(flow,"钱包字段缺失")
    return {k:user[k] for k in ("ticket","yuanbao")}

def _same_wallet(flow,wallet):
    if _wallet(flow)!=wallet:_fail(flow,"点券或元宝变化，停止且不重发")

def _record(info,mid):
    rec=(info.get("dungeon") or {}).get(str(mid)) if isinstance(info.get("dungeon"),dict) else None
    if not isinstance(rec,dict):return None
    from lanyue_wire_values import wire_id_matches
    if not wire_id_matches(rec.get("id",mid),mid) or not _natural(rec.get("passNum")):return None
    return rec

def _snapshot(flow,info,mid=MID):
    owner=info.get("uid"); rid=info.get("_id") or info.get("rid")
    if type(owner) not in (str,int) or not owner or not isinstance(rid,str) or not rid:
        _fail(flow,"存档身份缺失")
    treasures=info.get("dungeonTreasure")
    row=treasures.get(str(SHARE)) if isinstance(treasures,dict) else None
    remain=row.get("remainCnt") if isinstance(row,dict) else None
    if not _natural(remain) or remain>MAX_DAILY:
        return None
    eds=info.get("everyDaySetting")
    if not isinstance(eds,dict) or eds.get("resetTime") is None:return None
    record=_record(info,mid)
    dungeon=info.get("dungeon")
    record_invalid=not isinstance(dungeon,dict) or (str(mid) in dungeon and record is None)
    return {"owner":str(owner),"rid":rid,"remain":remain,"reset":eds["resetTime"],
            "record":record,"record_invalid":record_invalid,"power":info.get("power"),"energy":info.get("sweepEnergy"),
            "stock":_stock(flow,info)}

def _ready(info,state,policy,mode):
    if state is None:return "缺少绝煞共享宝箱或每日状态，跳过"
    rec=state["record"]
    if state.get("record_invalid"):return "绝煞通关资料格式异常，未提交挑战"
    if not rec or rec["passNum"]<1:return "绝煞尚未首通，跳过；请先在一键绝煞中核对首通记录"
    if any(not _record(info,k) or _record(info,k)["passNum"]<1 for k in policy["predecessors"]):
        return "前置主线或精英关未通关，跳过"
    if not state["remain"]:return "共享免费次数已用完"
    # Dungeon.powerMin / Sweep energy recommendations are not entry gates.
    # The server decides whether the role may enter; never block on a local
    # comparison with the configuration's recommended combat power.
    if mode=="sweep":
        unlock=_record(info,policy["sweep_unlock"])
        if not unlock or unlock["passNum"]<1 or not _natural(rec.get("star")) or rec["star"]<policy["sweep_star"]:
            return "不满足速通解锁或三星条件，跳过"
        if not _natural(state["energy"]) or state["energy"]<COST:return "速通能量不足或未知，跳过"
    return ""

def _items_from_reply(flow,reply,gains):
    for row in reply.get("give") or []:
        if not isinstance(row,dict):_fail(flow,"奖励回执格式不明")
        if row.get("type")=="item":
            pid=row.get("subType");n=row.get("count")
            if not isinstance(pid,str) or not pid.isascii() or not pid.isdigit() or not _natural(n):_fail(flow,"奖励物品无法确认")
            gains[pid]=gains.get(pid,0)+n

def _is_exp(row):return row.get("type")=="coin" and row.get("subType")=="exp"

def _battle(flow,mode,wallet,sleep,mid=MID):
    rnd=random.randint(0,9999)
    opened=_checked(flow,"scene.copyHandler.createSinglePlayerCopy",{"mid":mid,"rnd":rnd})
    sr=opened.get("rnd")
    if type(sr) is not int:_fail(flow,"缺少开局校验参数")
    xor=sr^rnd
    _same_wallet(flow,wallet)
    gains={}
    drops=opened.get("drops") or []
    if not isinstance(drops,list) or any(not isinstance(r,dict) for r in drops):_fail(flow,"场景掉落格式异常")
    if mode in ("card","stone"):
        from lanyue_elite_runner import is_stone_drop
        sleep(25)
        for ordinal,drop in enumerate(drops):
            if _is_exp(drop) or (mode=="stone" and not is_stone_drop(drop)):continue
            index=drop.get("dropIndex",ordinal)
            if not _natural(index):_fail(flow,"场景掉落索引异常")
            salt=random.randint(1,10000)
            r=_checked(flow,"scene.copyHandler.syncDropInfo",{"index":(index+salt)^xor,"key":salt^rnd})
            _items_from_reply(flow,r,gains)
    chest=_checked(flow,"scene.copyHandler.getDungeonTreasureDrop",{})
    rewards=chest.get("drop")
    if not isinstance(rewards,list) or not rewards or any(not isinstance(r,dict) for r in rewards):
        _fail(flow,"共享宝箱奖励缺失或格式异常")
    for ordinal,drop in enumerate(rewards):
        if _is_exp(drop):continue
        index=drop.get("dropIndex",ordinal)
        if not _natural(index):_fail(flow,"共享宝箱索引异常")
        r=_checked(flow,"scene.copyHandler.getDungeonTreasureReward",{"i":index})
        _items_from_reply(flow,r,gains)
    sleep((25 if mode=="manual" else 1.2) + SETTLE_EXTRA_DELAY)
    r=_checked(flow,"scene.copyHandler.finishSingleCopy",{"win":1,"rnd":xor,"star":3,"starInfo":7,
        "sceneBuffScore":0,"maxCombo":0,"killMonsterCnt":0,"useMagicWeaponCnt":0,"useBossCardCnt":0})
    _items_from_reply(flow,r,gains);_same_wallet(flow,wallet)
    if mode in ("card","stone"):
        cards=_checked(flow,"scene.copyHandler.getCard",{})
        if not isinstance(cards.get("items"),list) or len(cards["items"])!=4:_fail(flow,"四张牌面未明确返回")
        r=_checked(flow,"scene.copyHandler.turnCard",{})
        _items_from_reply(flow,r,gains)
    _same_wallet(flow,wallet)
    return gains

def run_rounds(flow,info,record_index,mid,mode,times,*,sleep=time.sleep,folder=None):
    if type(record_index) is not int or not 0<=record_index<=7 or type(mid) is not int or mode not in MODES or type(times) is not int or not 1<=times<=MAX_DAILY:
        raise ValueError("绝煞副本执行参数无效")
    if not isinstance(info,dict):raise ValueError("存档资料无效")
    try:policy=_policy(folder,mid)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(LABEL+"官方配置缺失或变化，未提交任何请求："+type(exc).__name__)
        return 0
    from teacher_trial import enter
    def refresh():
        fresh=enter(flow,record_index)
        if not isinstance(fresh,dict):_fail(flow,"无法刷新存档")
        info.clear();info.update(fresh)
        return _snapshot(flow,info,mid)
    completed=0
    state=refresh()
    reason=_ready(info,state,policy,mode)
    if reason:
        print(LABEL+reason);return 0
    baseline_wallet=_wallet(flow)
    for _ in range(times):
        reason=_ready(info,state,policy,mode)
        if reason:
            print(LABEL+reason);break
        _same_wallet(flow,baseline_wallet)
        before=state
        try:
            if mode=="sweep":
                reply=_checked(flow,ROUTE,{"mid":mid,"type":0,"passNum":before["record"]["passNum"]},free=False)
                _consume_only_energy(flow,reply)
                sleep(1.2)
                gains=None
            else:
                gains=_battle(flow,mode,baseline_wallet,sleep,mid)
            _same_wallet(flow,baseline_wallet)
            state=refresh()
            if state is None or any(state[k]!=before[k] for k in ("owner","rid","reset")):
                _fail(flow,"存档或每日重置发生变化，停止且不重发")
            if state["remain"]!=before["remain"]-1:_fail(flow,"共享宝箱次数核对不符，停止且不重发")
            if not state["record"] or state["record"]["passNum"]<before["record"]["passNum"]:
                _fail(flow,"目标通关记录异常，停止且不重发")
            if mode=="sweep":
                if state["energy"]!=before["energy"]-COST or state["record"]["passNum"]!=before["record"]["passNum"]:
                    _fail(flow,"扫荡能量或通关记录变化不符")
                gains=_rewards(flow,reply,before["stock"],state["stock"])
            else:
                if state["energy"]!=before["energy"]:_fail(flow,"非扫荡操作意外消耗能量")
                if any(state["stock"].get(k,0)<v for k,v in before["stock"].items()):
                    _fail(flow,"背包原有物品数量减少")
                if any(state["stock"].get(k,0)<before["stock"].get(k,0)+v for k,v in gains.items()):
                    _fail(flow,"奖励与实际物品入包增量不符")
            _same_wallet(flow,baseline_wallet)
        except Exception:
            if not getattr(flow,"halted",False):_fail(flow,"提交后核验中断，停止且不重发")
            raise
        completed+=1
        print(LABEL+"%s：已核对%d轮，剩余共享宝箱%d；奖励：%s"%(stage_name(mid),completed,state["remain"],format_items("item", gains) or "无"))
        sleep(ROUND_DELAY)
    return completed
