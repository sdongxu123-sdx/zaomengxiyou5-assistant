"""永久时装、八部天龙：仅签到和领取已完成奖励。"""
import json
from datetime import datetime,timezone,timedelta

def config(name):
    from runtime_paths import find_table
    with open(find_table('feature_config', name+'.json'),encoding='utf-8-sig') as stream:
        return json.load(stream)

def run(flow,info,slot,kind,only_claim_ids=None):
    from teacher_trial import enter
    label='永久时装（玉珠）' if kind=='fashion' else '八部天龙等（仙晶）'
    points=(flow.request('connector.roleHandler.getUserInfo',{}).get('user') or {}).get('ticket')
    if points is None:raise RuntimeError('无法核对点券')
    def claim(route,p):
        r=flow.request(route,p)
        if r.get('code')!=200 or r.get('error'):
            print('[%s] %s'%(label,r.get('error') or r.get('code')));return False
        if r.get('consume'):raise RuntimeError('新手活动出现非预期消耗')
        print('[%s] 领取：%s'%(label,json.dumps(r.get('give') or [],ensure_ascii=False)))
        return True
    try:
        if kind=='fashion':
            state=info.get('dailyTaskSpecial') or {}
            if not state.get('startTime'):
                print('[%s] 当前存档无活动，跳过'%label);return
            tz=timezone(timedelta(hours=8));last=int(state.get('lastSignInTime') or 0)
            if not last or datetime.fromtimestamp(last/1000,tz).date()<datetime.now(tz).date():
                claim('scene.dailyTaskHandler.dailyTaskSignIn',{})
            ids=set(config('DailyTask'))
        else:
            if not (info.get('whiteDragon') or {}).get('enable'):
                print('[%s] 当前存档未开放，跳过'%label);return
            ids=set(config('WhiteDragonTask'))
        if only_claim_ids is not None:
            ids &= {str(x) for x in only_claim_ids}
        reply=flow.request('scene.questHandler.getQuestList',{})
        if reply.get('code')!=200:raise RuntimeError('活动任务读取失败')
        count=0
        for q in reply.get('quest') or []:
            ready=int(q.get('state',q.get('status',0)) or 0)==2
            if kind=='fashion' and str(q.get('id'))=='970002' and q.get('status')==1:
                # 客户端在线任务可能仍显示status=1；服务端已存满20分钟也应尝试领取。
                stored=int((q.get('progress') or {}).get('0',0))
                target=int(config('DailyTask')['970002']['targetNum'])
                ready=ready or stored>=target
                if not ready:print('[永久时装（玉珠）] 在线任务已存进度%s/%s秒；未满足时不等待挂机'%(stored,target))
            if str(q.get('id')) in ids and ready:
                count+=bool(claim('scene.questHandler.commitQuest',{'qId':q['id']}))
        print('[%s] 领取%s个已完成任务'%(label,count))
        if kind=='fashion':
            state=enter(flow,slot).get('dailyTaskSpecial') or {}
            for key in sorted(config('DailyTaskReward'),key=int):
                if int(state.get('dailyTaskExp') or 0)>=int(key) and key not in (state.get('reward') or {}):
                    claim('scene.dailyTaskHandler.getReward',{'dailyTaskExp':int(key),'i':0})
    finally:
        fresh=enter(flow,slot);info.clear();info.update(fresh)
        end=(flow.request('connector.roleHandler.getUserInfo',{}).get('user') or {}).get('ticket')
        if end!=points:raise RuntimeError('新手活动执行后点券变化')
        print('[%s] 点券%s→%s'%(label,points,end))

def final_online_pass(flow,slot):
    """整轮任务收尾后再判一次在线任务（970002，在线20分钟）。

    开场跑到 fashion 时在线时长往往不足 20 分钟，当时只打印不等待；整轮任务
    跑完后在线时长已自然累积，收尾再判一次通常已够领取门槛。仍不够就打日志
    留给明天执行时开场领取，绝不阻塞等待挂机。
    """
    from teacher_trial import enter
    label='永久时装（玉珠）'
    target=int(config('DailyTask')['970002']['targetNum'])
    enter(flow,slot)
    reply=flow.request('scene.questHandler.getQuestList',{})
    if reply.get('code')!=200:raise RuntimeError('活动任务读取失败')
    for q in reply.get('quest') or []:
        if str(q.get('id'))!='970002':continue
        status=int(q.get('state',q.get('status',0)) or 0)
        stored=int((q.get('progress') or {}).get('0',0))
        if status==2 or (status==1 and stored>=target):
            r=flow.request('scene.questHandler.commitQuest',{'qId':q['id']})
            if r.get('code')==200 and not r.get('error'):
                print('[%s] 收尾领取在线任务（%s/%s秒）：%s'%(label,stored,target,
                      json.dumps(r.get('give') or [],ensure_ascii=False)))
            else:
                print('[%s] 收尾领取在线任务失败：%s'%(label,r.get('error') or r.get('code')))
        else:
            print('[%s] 收尾核对：在线 %s/%s 秒，还差 %s 秒；不阻塞等待，明天执行时开场领取'
                  %(label,stored,target,target-stored))
        break
