"""轮回试炼：实际可安全执行的层数由同一官方配置快照确定。"""
import argparse,json,random,time,math
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parent
from lanyue_rebirth_policy import load_policy, public_limits
MAX_LAYER=None  # Explicit selection is required before challenge.
REWARDS=(3,6,9,11,13)  # Historical compatibility; execute via reward_layers().

def reward_layers(policy=None):
    return tuple(sorted((policy or load_policy())["rewards"]))

def required_power(layer,policy=None):
    p=policy or load_policy()
    if type(layer) is not int or layer not in p["floors"]:
        raise ValueError("轮回目标层数无效")
    return p["floors"][layer]["power"]

def combat_power(flow,info):
    index=int((info.get('rebirthTower') or {}).get('index',-1))
    if index==-1:index=0  # 客户端未选隐藏角色时默认1P。
    if index not in (0,1):raise ValueError('轮回试炼出战角色索引未知')
    q=checked(flow.request('scene.characterHandler.getPower',{}))
    value=q.get('p1' if index==0 else 'p2')
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
        raise ValueError('无法确认出战角色战力，未发起挑战')
    return {'value':value,'index':index}

def total_score(data,source='query',score_per_layer=10000):
    # entry/getReward: score为未通关层附加分；endChallenge: score已是总分。
    value=data.get("score",0)
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:
        raise ValueError("轮回分数格式异常")
    return round(value if source=="settlement" else int(data["cur"])*score_per_layer+value,6)

def checked(q):
    if not isinstance(q,dict) or q.get('code')!=200 or q.get('error'):
        raise RuntimeError(str(q.get('error') or q.get('code')) if isinstance(q,dict) else '无效回包')
    return q

def state(info):
    s=info.get('rebirthTower')
    if not isinstance(s,dict) or 'cur' not in s:raise ValueError('服务器未返回轮回试炼进度')
    cur=s["cur"];aid=s.get("actId");score=s.get("score",0);rewards=s.get("reward",{})
    if (type(cur) is not int or cur<0 or (aid is not None and (type(aid) is not int or aid<=0))
            or type(score) not in (float,int) or not math.isfinite(score) or score<0
            or not isinstance(rewards,dict)):
        raise ValueError("轮回试炼进度字段格式异常")
    return {"cur":cur,"score":score,"actId":aid,"reward":rewards}

def wallet(flow):
    u=checked(flow.request('connector.roleHandler.getUserInfo',{}))['user']
    w={k:u.get(k) for k in ('ticket','yuanbao')}
    if any(type(v) is not int or v<0 for v in w.values()):raise ValueError('无法核对点券及元宝')
    return w

def merge_state(current,reply):
    patch=reply.get('rebirthTower')
    if not isinstance(patch,dict) or 'cur' not in patch or 'score' not in patch:
        raise RuntimeError('结算缺少层数或分数，停止')
    result=state({'rebirthTower':dict(current,**patch)})
    result['score_source']='settlement'
    return result

def stop_requested():
    import os
    flag=os.environ.get("LANYUE_STOP_FILE")
    return bool(flag and os.path.isfile(flag))


def _assert_period(current,policy):
    if current.get("actId")!=policy["activity_id"] or current["cur"]>policy["official_max"]:
        raise RuntimeError("服务器活动期次或层数与官方配置不符，未发送变更")


def _not_consumed(reply):
    rows=reply.get("consume")
    if rows is not None and (not isinstance(rows,list) or any(
            not isinstance(r,dict) or type(r.get("count")) is not int or r["count"]!=0 for r in rows)):
        raise RuntimeError("回包含消耗或消耗无法确认，停止且不重发")


def run(flow,initial,refresh,request,wait=10,sleep=time.sleep,log=print,max_layer=MAX_LAYER,policy=None):
    policy=policy or load_policy()
    if type(max_layer) is not int or not 1<=max_layer<=policy["official_max"]:
        raise ValueError("目标层数不在官方配置内")
    # Saved plans may contain target 13 even if a new config imposes a lower
    # safe limit. Preserve that choice at rest, cap only this execution.
    target=min(max_layer,policy["challenge_max"])
    from activity_availability import require_open
    require_open("RUN_REBIRTH_TRIAL")
    if type(wait) is not int or not 0<=wait<=174:raise ValueError("结算等待须为0～174秒的整数")
    current=state(initial);current["score_source"]="query";_assert_period(current,policy)
    before=wallet(flow)
    if current['cur']>=target:
        log('[轮回试炼] 当前已完成第%d层，已达到本轮安全目标%d层，跳过挑战'% (current['cur'],target))
        return current
    if target<max_layer:
        log("[轮回试炼] 官方目标%d层，本期%d层起存在未核实机制，本轮最多自动挑战%d层。"
            %(max_layer,target+1,target))
    while current["cur"]<target:
        if stop_requested():return current
        require_open("RUN_REBIRTH_TRIAL")
        fresh_info=refresh();fresh=state(fresh_info)
        _assert_period(fresh,policy)
        if fresh["cur"]!=current["cur"] or wallet(flow)!=before:
            raise RuntimeError("开局前服务器层数或余额变化，未创建下一层")
        expected=fresh["cur"]+1
        actor=combat_power(flow,fresh_info);need=required_power(expected,policy)
        if actor["value"]<need:
            log("[轮回试炼] 出战%sP战力不足：当前%g，第%s层要求%g，已停在%s层，未创建下一关。"
                %(actor["index"]+1,actor["value"],expected,need,fresh["cur"]))
            return current
        expected_identity=(fresh_info.get("uid"),fresh_info.get("_id") or fresh_info.get("rid"))
        opened=checked(request("scene.rebirthTowerHandler.openChallenge",{"rnd":random.random()}))
        _not_consumed(opened)
        raw_did=opened.get("dungeonId")
        # A serialized decimal ID and the identical integer identify the same
        # official dungeon; do not coerce booleans, floats or arbitrary text.
        did=int(raw_did) if isinstance(raw_did,str) and len(raw_did)==7 and raw_did.isascii() and raw_did.isdecimal() else raw_did
        if type(did) is not int:
            raise RuntimeError("开局回包缺少有效关卡编号（字段类型：%s），未结算；请核对游戏"%type(raw_did).__name__)
        if did!=policy["floors"][expected]["mid"]:
            # The server chooses the next dungeon. A readback may establish
            # that progress changed between the preflight and opening; never
            # blindly settle the returned dungeon or issue another open.
            old_expected=expected
            reread_info=refresh();reread=state(reread_info)
            _assert_period(reread,policy)
            candidate=reread["cur"]+1
            same_identity=(expected_identity[0] is not None and (reread_info.get("uid"),reread_info.get("_id") or reread_info.get("rid"))==expected_identity)
            if (not same_identity or reread["cur"]<fresh["cur"] or candidate>target
                    or policy["floors"].get(candidate,{}).get("mid")!=did
                    or wallet(flow)!=before):
                raise RuntimeError("开局关卡不一致：原目标第%d层（%d），服务器关卡%d，回读已通第%d层；未结算、不重开"
                    %(old_expected,policy["floors"][old_expected]["mid"],did,reread["cur"]))
            actor=combat_power(flow,reread_info)
            if actor["value"]<required_power(candidate,policy):
                raise RuntimeError("开局后回读第%d层战力不足，未结算、不重开"%candidate)
            fresh=reread;expected=candidate
            log("[轮回试炼] 已回读确认本期实际下一关为第%d层（%d），不重复开局"%(expected,did))
        # The current official client defaults needReport to true when
        # absent. Never manufacture actual battle frames/cg for that path.
        # isOnline defaults to false in the client's typed Boolean; forbid
        # malformed or positive values if the server provides it.
        report=opened.get("needReport")
        online=opened.get("isOnline",False)
        if (type(report) not in (bool,int) or report!=0 or
                type(online) not in (bool,int) or online!=0):
            raise RuntimeError("本关需要录像、联机战斗或回包未明确确认；已进场未结算，请手动核对")
        if wallet(flow)!=before:
            raise RuntimeError("开局后点券或元宝变化，未结算")
        log("[轮回试炼] 第%d层等待%d秒后结算"%(expected,wait))
        sleep(wait)
        if stop_requested():
            raise RuntimeError("已停止；当前开局结果待核对，未提交结算")
        require_open("RUN_REBIRTH_TRIAL")
        result=checked(request("scene.rebirthTowerHandler.endChallenge",{"bossHp":0}))
        _not_consumed(result)
        settled=merge_state(fresh,result);_assert_period(settled,policy)
        score=total_score(settled,"settlement",policy["score"])
        if settled["cur"]!=expected or score<expected*policy["score"]:
            raise RuntimeError("结算层数或总分未按预期推进，停止不重发")
        actual=state(refresh());_assert_period(actual,policy)
        if (actual["cur"]!=expected
                or total_score(actual,"query",policy["score"])!=score
                or wallet(flow)!=before):
            raise RuntimeError("结算后层数、总分或余额回读未确认，停止不重发")
        current={**actual,"score_source":"query"}
        log("[轮回试炼] 已回读确认第%s层，结算总分%g"%(current["cur"],score))
    log("[轮回试炼] 当前第%d层，本轮安全挑战上限%d层。" %(current["cur"],target))
    return current

def main():
    from teacher_trial import connect,enter
    p=argparse.ArgumentParser();p.add_argument('--action',choices=['query','run','reward'],default='query');p.add_argument('--account');p.add_argument('--slot',type=int);p.add_argument('--act-id',type=int);p.add_argument('--wait',type=int,default=10);p.add_argument('--max-layer',type=int,default=MAX_LAYER);args=p.parse_args()
    from activity_availability import require_open
    if args.action=='run' and (type(args.max_layer) is not int or not 1<=args.max_layer<=99):p.error('请选择目标层数 --max-layer')
    if args.action!='query':require_open('RUN_REBIRTH_TRIAL' if args.action=='run' else 'RUN_REBIRTH_REWARD')
    a=json.loads((ROOT/'account.local.json').read_text(encoding='utf-8-sig'));slot=int(a['record_index']);name=str(a.get('username',''));f=None
    try:
        if args.action!='query' and (args.account!=name or args.slot!=slot):raise ValueError('账号或槽位变化，请重新查询')
        f,info=connect(a,slot);s=state(info)
        policy=None
        try:policy=load_policy()
        except (OSError,ValueError,TypeError,KeyError):
            if args.action!='query':raise
        actor=None
        if args.action in ('query','run'):
            try:actor=combat_power(f,info)
            except (ValueError,RuntimeError):
                if args.action=='run':raise
        def emit(source='query'):
            data=state(info)
            valid=policy if policy and data.get("actId")==policy["activity_id"] else None
            data.update(account=name,slot=slot,score_source=source,total_score=total_score(data,source,valid["score"] if valid else 10000),combat_power=actor)
            if valid:
                data.update(official_max=valid["official_max"],challenge_max=valid["challenge_max"],
                            vote_floor=valid["vote_floor"],reward_layers=reward_layers(valid),
                            next_power=valid["floors"].get(data["cur"]+1,{}).get("power"))
            if args.action=="query" and valid and valid.get("vote_names"):
                try:
                    from lanyue_rebirth_vote import read
                    data["rebirth_vote"]=read(f,info,valid)
                except (ValueError,RuntimeError,TypeError,KeyError,OSError):
                    # A vote read failure must never hide ordinary progress.
                    data["rebirth_vote"]={"status":"unknown"}
            print('__REBIRTH_STATE__'+json.dumps(data,ensure_ascii=False),flush=True)
        emit()
        if args.action=='query':return
        if args.act_id!=s['actId']:raise ValueError('活动期次变化，请重新查询')
        _assert_period(s,policy)
        folder=ROOT/'rebirth_trial_reports';folder.mkdir(exist_ok=True)
        for old in folder.glob('*.json'):
            d=json.loads(old.read_text(encoding='utf-8'))
            if d.get('account')==name and d.get('slot')==slot and any(x.get('phase') in ('pending','uncertain') for x in d.get('requests',[])):
                raise ValueError('存在结果未确认的请求，请先人工核查记录：'+str(old))
        report={'account':name,'slot':slot,'before':s,'requests':[]};path=folder/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
        def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        def request(route,params):
            row={'route':route,'params':params,'phase':'pending'};report['requests'].append(row);save()
            try:q=f.request(route,params)
            except Exception as e:
                row.update(phase='uncertain',error=type(e).__name__);save();raise RuntimeError('请求结果未确认，不自动重发：'+str(path)) from None
            row.update(phase='returned',reply=q);save();return checked(q)
        def refresh():return enter(f,slot)
        if args.action=='run':
            result=run(f,info,refresh,request,args.wait,log=lambda text:print(text,flush=True),max_layer=args.max_layer,policy=policy)
            info['rebirthTower']=result
            report['challenge_result']=result;report['total_score']=total_score(result,result['score_source']);save()
            emit(result['score_source'])
        else:
            before=wallet(f)
            for layer in reward_layers(policy):
                require_open('RUN_REBIRTH_REWARD')
                info=refresh();s=state(info);rid=str(1800100+layer)
                if s['actId']!=args.act_id:raise ValueError('活动期次变化，停止')
                if s['cur']<layer or s['reward'].get(rid)!=1:continue
                q=request('scene.rebirthTowerHandler.getReward',{'id':int(rid)})
                after=state(refresh())
                if after.get("actId")!=policy["activity_id"] or after["reward"].get(rid) not in (0,2):
                    raise RuntimeError("领取标志未明确变化或期次变化，停止")
                if q.get('consume') or wallet(f)!=before:raise RuntimeError('领奖出现消耗或货币变化，停止')
                print('[轮回试炼] 已领取第%s层奖励'%layer,flush=True)
        if args.action!='run':
            info=refresh();report['after']=state(info);save();emit()
        print('[轮回试炼] 记录：'+str(path),flush=True)
    finally:
        if f:f.disconnect()

if __name__=='__main__':main()
