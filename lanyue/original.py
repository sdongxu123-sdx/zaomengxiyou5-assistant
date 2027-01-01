"""Small local UI bridge. Only named toolbox functions; no command or code from the web UI."""
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

PAGES = {
    "fashion": ("玉珠商店", ("jade",)),
    "collect": ("灵宠采集", ("start","reward","cycle","renew")),
    "dispatch": ("幻兽派遣", ("send","claim","freeRefresh")),
    "caveShop": ("藏宝仙魄商店", ("scrolls",)),
    "market": ("黑市", ("single","refresh","soul","ticket","auto")),
    "bag": ("背包和仓库", ("move","sell","runes","toStore","toBag")),
    "union": ("联盟仓库", ("buy","donate","fund")),
    "crystal": ("时光之舟 · 补充能量", ("use",)),
    "boss": ("世界BOSS", ()),
    "brawl": ("灵宠乱斗商店", ("shop1","shop2","shop3","match")),
    "wish": ("许愿池", ("wish","manual","ranked","random","claim")),
    "feed": ("幻兽喂养", ("spirit","item","both")),
}
PREFIX="@@LYTOOL@@"


if __package__:
    from .operation_logs import log_operation


def dispatch(b, req):
    from .service import ConflictError, ValidationError, _ActiveAction
    from .secondary import for_action
    page,cmd,scope=req.get("page"),req.get("cmd"),req.get("scope")
    if not isinstance(page,str) or page not in PAGES:
        raise ValidationError("不支持的工具。")
    with b._lock:
        if not b.real_only or not scope or scope!=b.accounts.active_scope() or scope!=b.storage.current_scope():
            raise ConflictError("角色已切换，请重新读取。")
        current=getattr(b,"_original",None)
        same=current and current["scope"]==scope and current["page"]==page
        if cmd in ("poll","stop"):
            if not same or req.get("id")!=current["id"]:
                raise ConflictError("操作已切换，请重新读取。")
            if cmd=="stop" and current["busy"]:
                ctx=b._action_ctx
                if ctx and ctx.token==current["id"]:
                    ctx.cancel.set()
                    if getattr(ctx,"process",None) and ctx.process.poll() is None:
                        ctx.process.terminate()
            return dict(current)
        b._account_idle_locked("运行工具箱")
        if not b._engine_status().get("ready"):
            raise ConflictError("游戏环境尚未就绪，请先核对当前账号和配置。")
        if cmd not in ("read",*PAGES[page][1]):
            raise ValidationError("无效操作。")
        job=dict(page=page,cmd=cmd,scope=scope)
        if page=="boss":
            stage=(req.get("params") or {}).get("stage",0) if isinstance(req.get("params"),dict) else 0
            if type(stage) is not int or stage<0:
                raise ValidationError("请选择世界BOSS档位。")
            job["params"]={"stage":stage}
        if cmd!="read":
            if page=="brawl" and cmd=="match":
                if req.get("confirm") is not True:
                    raise ValidationError("请确认打开手动乱斗。")
                job["snapshot"]={}
            elif page=="crystal" and req.get("boat"):
                q=b._query_state or {}
                boat=q.get("boat") or {}
                if (q.get("status")!="done" or q.get("id")!="time_energy_exchange" or boat.get("stale")
                        or boat.get("snapshot")!=req["boat"] or scope!=boat.get("scope")
                        or not boat.get("crystals") or req.get("confirm") is not True):
                    raise ConflictError("请刷新时光之舟，再确认使用水晶。")
                job["snapshot"]=dict(count=boat["crystals"],energy=boat["energy"])
            elif not same or req.get("id")!=current["id"] or not current.get("ready") or req.get("confirm") is not True:
                raise ConflictError("请重新读取并确认本次操作。")
            if "snapshot" not in job and time.monotonic()>b._original_until:
                raise ConflictError("本页数据已过期，请重新读取。")
            params=req.get("params")
            if not isinstance(params,dict):
                raise ValidationError("请检查操作选项。")
            job["params"]=params
            if "snapshot" not in job:job["snapshot"]=current["data"]
            if cmd!="match" and page in ("bag","union","crystal","brawl","caveShop","fashion"):
                job["pin"]=for_action(b,scope)
            b._query_state=None
            b._station_options=([],0)
        token="original-"+uuid.uuid4().hex
        rec=dict(page=page,scope=scope,id=token,busy=True,ready=False,
                 message="正在读取角色与存档…" if cmd=="read" else "正在执行原版操作…")
        ctx=_ActiveAction(record=rec,token=token)
        b._action_ctx=ctx
        b._original=rec
        log_operation(b.storage, rec, PAGES[page][0], "开始读取当前存档。" if cmd=="read" else "开始处理本次已确认操作。")
        try:
            ctx.thread=threading.Thread(target=_work,args=(b,ctx,job),daemon=True)
            ctx.thread.start()
        except Exception:
            rec.update(busy=False,message="启动失败")
            log_operation(b.storage, rec, PAGES[page][0], "工作线程未能启动，未提交。", level="warn", task_kind="pending")
            b._action_ctx=None
            raise
        return dict(rec)


def _work(b,ctx,job):
    import tempfile
    rec=ctx.record
    proc=None
    result={}
    try:
        engine=b.engine
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(("ZM5_","ACCOUNT_"))}
        env.update(PYTHONPATH=os.pathsep.join([str(engine.app_dir),str(engine.deps_dir)]),
                   PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
        with tempfile.TemporaryDirectory(prefix="ly-tool-",dir=b.storage.root) as folder:
            proc=subprocess.Popen([engine.python_exe,"-u",str(Path(__file__).resolve())],
                env=env,cwd=folder,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,encoding="utf-8",errors="replace",
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            with b._lock:
                ctx.process=proc
                if ctx.cancel.is_set():
                    proc.terminate()
            with proc.stdin:
                proc.stdin.write(json.dumps(job,ensure_ascii=True)+"\n")
            with proc.stdout:
                for line in proc.stdout:
                    if not line.startswith(PREFIX):continue
                    msg=json.loads(line[len(PREFIX):])
                    if "progress" in msg and isinstance(msg["progress"],str):
                        with b._lock:
                            if rec["message"]!=msg["progress"]:
                                rec["message"]=msg["progress"]
                                log_operation(b.storage, rec, PAGES[rec["page"]][0], msg["progress"])
                    else:result=msg
            proc.wait()
    except Exception:
        result={}
    finally:
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait()
        with b._lock:
            if ctx.cancel.is_set():
                result={"message":"已停止。已发送的请求不能撤销，请重新读取核对。"}
            if not result:
                result={"message":"未取得完整结果，请重新读取核对，未自动重发。"}
            rec.update(**result)
            rec["busy"]=False
            b._original_until=time.monotonic()+180
            if b._action_ctx is ctx:b._action_ctx=None
            log_operation(b.storage, rec, PAGES[rec["page"]][0], rec["message"],
                          level="info" if rec["ready"] else "warn",
                          task_kind="other" if rec["ready"] else "failed")


class Notice(Exception):pass


def need(ok,msg="选项与最新存档不符，请重新读取。"):
    if not ok:raise Notice(msg)


def emit(**data):
    print(PREFIX+json.dumps(data,ensure_ascii=True,allow_nan=False),file=sys.__stdout__,flush=True)


def positive(n):
    need(type(n) is int and 1<=n<=2147483647,"请输入正整数。")
    return n


def matching(rows,source,target,kind):
    sides={source:{},target:{}}
    for row in rows:
        if row["location"] not in sides:continue
        sides[row["location"]].setdefault(str(row["id"]),[]).append(row)
    result=[]
    for key,src in sides[source].items():
        dst=sides[target].get(key,[])
        if len(src)!=1 or len(dst)!=1 or not key.isascii() or not key.isdecimal() or key.startswith("0"):continue
        a,b=src[0],dst[0]
        if a["kind"] not in ("材料","消耗品") or a["kind"]!=b["kind"] or kind not in ("全部",a["kind"]):continue
        if any(x["locked"] is not False or x.get("bound") or x.get("extracted") or type(x["count"]) is not int or not 0<x["count"]<=2147483647 for x in (a,b)):continue
        result.append([key,a["count"],b["count"]])
    return sorted(result)

def cave_goods(info):
    import pet_utilities as pet
    balance=info.get("fairyMoney")
    need(type(balance) is int and balance>=0,"仙魄余额未读取。")
    rows=[]
    for sid,cfg in pet.scrolls().items():
        weekly=pet.weekly(cfg)
        period="周" if weekly else "日"
        status=info.get("everyWeekSetting" if weekly else "everyDaySetting")
        need(isinstance(status,dict),"限购记录未读取。")
        used=pet.bought(info,sid)
        cap=positive(pet.limit(cfg))
        need(0<=used<=cap,"限购记录异常。")
        rows.append(dict(id=str(sid),name=cfg["name"],item=str(cfg["sell_subType"]),
                         units=positive(int(cfg["sell_count"])),price=positive(int(cfg["consume_count"])),
                         used=used,left=cap-used,period=period))
    return dict(balance=balance,rows=rows,facts=f"仙魄余额 {balance} · 在售 {len(rows)} 种 · 各卷轴独立限购")


def jade_goods(info):
    import daily_auto as daily
    import pet_utilities as pet
    from fashion_validity import validity
    window=validity(info)
    need(window["status"]=="open",window["reason"] or "玉珠活动暂不可用。")
    balance=info["dailyTaskSpecial"].get("dailyTaskMoney")
    history=info.get("shop")
    need(type(balance) is int and balance>=0 and isinstance(history,dict),"玉珠余额或限购记录不完整，请重新读取。")
    cfg=pet.table("Shop")
    rows=[]
    for sid,name,price,limit in daily.fashion_shop_items():
        key=str(sid)
        item=cfg.get(key,{})
        if (item.get("consume_type")!="coin" or item.get("consume_subType")!="dailyTaskMoney"
            or item.get("extTicket") not in (None,0,-1,"0","-1") or item.get("sell_type")!="item"
            or not pet._on_sale(item) or item.get("purchaseType")!="record"
            or str(item.get("consume_count"))!=str(price) or price<=0
            or item.get("purchaseMaxNum")!=limit or limit==0 or limit < -1
            or any(item.get(t)!=-1 for t in ("dayPurchaseMaxNum","weekPurchaseMaxNum"))):
            continue
        record=history.get(key,{"buyCount":0})
        used=record.get("buyCount") if isinstance(record,dict) else None
        need(type(used) is int and used>=0 and (limit==-1 or used<=limit),"玉珠限购记录异常。")
        rows.append(dict(id=key,name=name,price=price,used=used,limit=limit,left=999 if limit==-1 else limit-used,
                         units=positive(int(item["sell_count"])),item=str(positive(int(item["sell_subType"])))))
    need(rows,"暂无可核实的玉珠商品，请检查配置。")
    return dict(balance=balance,rows=rows,currency="玉珠",
                facts=f"玉珠余额 {balance} · 在售 {len(rows)} 种 · 活动至 {window['end'][:19].replace('T',' ')}")

def buy_jade(flow,info,order,pin,refresh,wallet,same):
    import daily_auto as daily
    from bag_warehouse import quantity
    # 原函数没有返回值，逐种调用并保留单次回执；不允许隐式缩量或二次提交。
    class Single:
        reply=None
        sent=False
        def request(self,route,params):
            need(not self.sent and route=="scene.shopHandler.buy" and same()
                 and params==dict(shopId=int(row["id"]),count=count,password=pin))
            self.sent=True
            self.reply=flow.request(route,params)
            return self.reply
    need(bool(pin),"请先在「游戏与配置」启用当前账号的二级密码。")
    before=wallet()
    need(all(type(before.get(k)) is int for k in ("ticket","yuanbao")),"钱包信息不完整，未购买。")
    spent=0
    for i,(row,count) in enumerate(order):
        current=jade_goods(info)
        cost=row["price"]*count
        need(same() and row in current["rows"] and current["balance"]>=cost,
             f"已核实 {i} 种，其余因状态变化停止，请刷新。")
        emit(progress=f"购买 {i+1}/{len(order)} · {row['name']} × {count}")
        single=Single()
        try:
            daily.buy_fashion_shop(single,info,{int(row["id"]):count},password=pin)
            reply=single.reply or {}
            after=refresh()
            fresh=jade_goods(after)
            target=next(r for r in fresh["rows"] if r["id"]==row["id"])
            post=wallet()
            ok=(reply.get("code")==200 and not reply.get("error")
                and current["balance"]-fresh["balance"]==cost
                and (row["limit"]==-1 or target["used"]==row["used"]+count)
                and quantity(after,"bag",row["item"])-quantity(info,"bag",row["item"])==row["units"]*count
                and all(before[k]==post.get(k) for k in ("ticket","yuanbao")))
        except Exception:
            ok=False
        if isinstance(single.reply,dict) and single.reply.get("code")==502:
            raise Notice(f"已核实 {i} 种，二级密码未通过，已停止且未重发。")
        need(ok,f"已核实 {i} 种，第 {i+1} 种结果不明，已停止且未重发，请核对。")
        emit(progress=f"已核实 {row['name']} × {row['units']*count} 到账 · 消耗 {cost} 玉珠")
        info=after
        spent+=cost
    return dict(ready=True,data=fresh,message=f"已核实 {len(order)} 种商品到账 · 消耗 {spent} 玉珠 · 已回读")

def dispatch_view(flow,info):
    import lanyue_fairy_dispatch_runner as fa
    from game_version import latest_config_folder
    policy=fa._policy_default()
    state=fa._snapshot(flow,info,policy)
    props=json.loads((latest_config_folder()/"Prop.json").read_text(encoding="utf-8-sig"))
    names={a["entityId"]:a["name"]+" · "+str(a["step"])+"阶" for a in state["entities"]}
    rows=[]
    for pos,row in state["slots"].items():
        picked=fa._choose(flow,state,policy,(pos,)) if row["state"]=="idle" else None
        ids=picked[2] if picked else row["fairy"]
        reward="、".join(str(props.get(str(pid),{}).get("name") or pid)+" × "+str(n) for pid,n in row["reward"].items())
        rows.append(dict(id=pos,name=row["name"],state=row["state"],until=row["expired"],
                         reward=reward,team=[names[i] for i in ids],task=row["id"],created=row["raw"]["createTime"],
                         teamKey=__import__("hashlib").sha256(json.dumps(ids).encode()).hexdigest()))
    return dict(rows=rows,refresh=policy["help"]["free_refresh"]-state["quota"][0],
                sends=policy["help"]["send"]-state["quota"][2]),state,policy


def dispatch_one(flow,info,slot,old,cmd,params):
    import lanyue_fairy_dispatch_runner as fa
    data,state,policy=dispatch_view(flow,info)
    need(data==old,"派遣状态或队伍已变化，请重新读取。")
    if cmd=="freeRefresh":
        need(data["refresh"]>0 and any(r["state"]=="idle" for r in data["rows"]),"没有空档或免费刷新次数不足。")
        fa._refresh_free(flow,info,slot,policy,state,time.sleep)
        msg="已免费刷新空闲档位"
    else:
        pos=params.get("pos")
        need(type(pos) is int and pos in fa.POSITIONS)
        row=state["slots"][pos]
        if cmd=="claim":
            need(row["state"]=="claimable","该档暂无到期奖励。")
            ok,_=fa._claim(flow,info,slot,policy,state,pos,time.sleep)
            need(ok,"背包空间不足，未领取。")
            msg="已领取第%d档 · %s"%(pos+1,data["rows"][pos]["reward"])
        else:
            need(cmd=="send" and row["state"]=="idle" and data["sends"]>0,"该档不可派遣或免费次数不足。")
            pick=fa._choose(flow,state,policy,(pos,))
            need(pick is not None,"没有满足条件的空闲幻兽。")
            fa._dispatch(flow,info,slot,policy,state,pos,pick[2],time.sleep)
            msg="已派遣第%d档 · %s"%(pos+1,row["name"])
    return dict(ready=True,data=dispatch_view(flow,info)[0],message=msg+" · 已核实")


def collect_state(info):
    import pet_utilities as pet
    from lanyue_pet_collect_runner import _collect_state,_is_due
    cfg=pet.table("Collect")
    try:
        state=_collect_state(None,info,{"rows":{int(k) for k in cfg}})
    except RuntimeError:
        raise Notice("采集档位或服务器时间不完整，请刷新核对。")
    raw=pet.status(info,{})
    hours=[3,6,12][:max(0,min(3,raw["collectGear"]+1))]
    animals=[dict(id=p["entityId"],name=p["name"],level=p.get("level"),busy=p["busy"])
             for p in raw["pets"] if isinstance(p["entityId"],str) and p["entityId"]]
    pets={a["id"]:a for a in animals}
    need(len(pets)==len(animals),"宠物记录重复，请刷新。")
    album=raw["photo_status"]
    materials=[dict(id=int(k),name=v["name"],kind=v.get("propTypeName",""),
                    photos=[int(n) for n in str(v.get("photoId","")).split(";") if n.isdecimal()],
                    missing=[p["name"] for p in raw["photo_by_material"].get(k,[])])
               for k,v in sorted(cfg.items(),key=lambda t:int(t[1].get("order",0)))
               if v.get("collectGear")=="3;6;12"]
    rows=[]
    for pos in range(3):
        key=str(pos)
        d=state["slots"][key] or {}
        entity=d.get("petEntityId")
        cid=d.get("collectId")
        free=not d or bool(d["reward"])
        rows.append(dict(id=pos,free=free,due=_is_due(state,key),entity=entity,material=cid,
                         name=cfg[str(cid)]["name"] if cid else "空闲",pet=pets.get(entity,{}).get("name","未在背包"),
                         gear=d.get("gear"),output=d.get("outputCount"),finish=d.get("finishTime"),
                         reward=d.get("reward"),created=d.get("createTime")))
    photos=f"{album['owned']}/{album['total']}" if album["known"] else "未读取"
    return dict(rows=rows,pets=animals,materials=materials,hours=hours,album=album["known"],photos=album["photos"],
                facts=f"空闲宠物 {sum(not a['busy'] for a in animals)} 只 · 可领取 {sum(r['due'] for r in rows)} 处 · 采集相册 {photos}")

def collect_apply(flow,info,data,cmd,params,refresh,wallet,same):
    import pet_utilities as pet
    from bag_warehouse import quantity
    need(cmd in ("start","reward","cycle","renew"))
    single_cycle=cmd=="renew"
    plans=[]
    if cmd=="cycle":
        chosen=[r for r in data["rows"] if r["due"]]
        need(chosen,"暂无到期位置。")
    else:
        pos=params.get("pos")
        need(type(pos) is int and 0<=pos<3,"请先选择位置。")
        chosen=[data["rows"][pos]]
        if single_cycle:cmd="cycle"
    for r in chosen:
        if cmd!="start":
            need(r["due"],"该位置未到期或已领。")
            plans.append(("reward",r,{}))
        if cmd!="reward":
            src=params if cmd=="start" else r
            if cmd=="start":need(r["free"],"该位置尚未空闲。")
            gear=src.get("gear")
            material=positive(src.get("material"))
            entity=src.get("entity")
            animal=next((a for a in data["pets"] if a["id"]==entity),None)
            need(animal and (not animal["busy"] or cmd=="cycle"),"未找到该宠物或宠物已占用，请核对。")
            need(type(gear) is int and 0<=gear<len(data["hours"]) and any(t["id"]==material for t in data["materials"]),
                 "时长或材料不可用。")
            plans.append(("start",r,dict(entity=entity,collect_id=material,gear=gear)))
    user=wallet()
    need(all(type(user.get(k)) is int for k in ("ticket","yuanbao")),"钱包未读取，未执行。")
    done=[]
    for action,row,args in plans:
        pos=row["id"]
        label=str(pos+1)+"号"+("领取" if action=="reward" else "派遣")
        prefix=("已核实 "+"、".join(done)+"；") if done else ""
        live=data["rows"][pos]
        need(same() and (live==row and live["due"] if action=="reward" else live["free"]),
             prefix+"存档或采集状态变化，请刷新。")
        if action=="reward":
            import lanyue_pet_collect_runner as pc
            cid=row["material"]
            cls=pc._policy_default()["rows"][cid]["item_class"]
            totals,free,_=pc.taskbook._inventory(info,flow)
            need(totals[str(cid)] or free[cls]>0,prefix+"背包空间不足，已保留未领取材料。")
        emit(progress=prefix+"正在"+label)
        try:
            report,after,post=pet.perform(flow,info,user,action,refresh,pos=pos,**args)
            fresh=collect_state(after)
            target=fresh["rows"][pos]
            ok=(report["verified"] and not report["reply"].get("consume")
                and post.get("ticket")==user["ticket"] and post.get("yuanbao")==user["yuanbao"]
                and all(a==b for a,b in zip(fresh["rows"],data["rows"]) if a["id"]!=pos))
            if action=="reward":
                pc._check_give(flow,report["reply"],cid,row["output"])
                key=row["material"]
                ok=ok and target["reward"] and all(target[k]==row[k] for k in ("entity","material","gear","output","finish","created"))
                ok=ok and target["free"] and quantity(after,"bag",key)-quantity(info,"bag",key)==row["output"]
                label+=" "+row["name"]+" × "+str(row["output"])
                photo=report.get("photos") or {}
                if photo.get("outcome")=="confirmed":
                    label+=" · 照片 "+photo["photo"]["name"]
                elif photo.get("outcome")=="needs_check":
                    label+=" · 照片待核对"
            else:
                ok=ok and not target["free"] and target["finish"]>after["serverTime"]
        except Exception:
            ok=False
        need(ok,prefix+label+"未核实，已停止且未重发，请刷新核对。")
        done.append(label)
        info,user,data=after,post,fresh
    return dict(ready=True,data=data,message="已核实 "+"、".join(done)+" · 已回读")



def shop_order(snapshot,params):
    rows={r["id"]:r for r in snapshot["rows"]}
    items=params.get("items")
    need(isinstance(items,list) and 0<len(items)<=len(rows))
    order=[]
    total=0
    for item in items:
        need(isinstance(item,dict) and isinstance(item.get("id"),str))
        row=rows.pop(item["id"],None)
        count=positive(item.get("count"))
        need(row and count<=row["left"],"限购不足或商品重复，未提交。")
        order.append((row,count))
        total+=row["price"]*count
    need(total==positive(params.get("cost")) and total<=snapshot["balance"],"余额或总价不符，未提交。")
    return order


def run(job):
    from lanyue_game_status import profile
    from teacher_trial import connect,enter,checked
    from category_spend_guard import ENV,matched
    import category_spend_guard as guard
    guard.ROOT=Path.cwd()
    account,slot,scope=profile()
    need(scope==job["scope"],"账号或存档已变化。")
    page,cmd=job["page"],job["cmd"]
    p=job.get("params",{})
    pin=job.pop("pin","")
    if cmd in ("ticket","auto"):
        budget=positive(p.get("budget"))
        need(matched("commerce",p.get("bits")),"商店授权组合应为 001。")
        os.environ[ENV]=json.dumps(dict(token=uuid.uuid4().hex,uid=str(account["uid"]),slot=slot,
            permissions={"commerce":dict(bits=p["bits"],budget=budget)}))
    flow,info=connect(account,slot)
    def refresh():return enter(flow,slot)
    def wallet():return checked(flow.request("connector.roleHandler.getUserInfo",{}),"余额")["user"]
    union_state=None
    union_cfg=None
    def union_view(d,cfg):
        rows=[dict(r,location="stock",discount=cfg[int(r["id"])]["dayBuy"]) for r in d["rows"]]
        rows.extend(dict(r,location="bag",sellCount=cfg[int(r["id"])]["sell_count"]) for r in d["bag"])
        return dict(rows=rows,used=d["buyUsed"],materialBuyMax=d["materialBuyMax"],contributionUsed=d["contributionBuyUsed"],sellUsed=d["sellUsed"],wallet={k:d[k] for k in ("stone","jade","contribution")},facts=f'魂石 {d["stone"]} · 魂玉 {d["jade"]} · 贡献 {d["contribution"]} · 今日材料购买 {d["buyUsed"]} / 贡献购买 {d["contributionBuyUsed"]} / 捐献 {d["sellUsed"]}')
    def read():
        nonlocal union_state,union_cfg
        if page=="fashion":return jade_goods(info)
        if page=="dispatch":return dispatch_view(flow,info)[0]
        if page=="collect":return collect_state(info)
        if page=="caveShop":
            return cave_goods(info)
        if page=="boss":
            import world_boss as wb
            from lanyue_boss_telemetry import finite
            from datetime import datetime,timezone
            from lanyue_game_status import boss
            stages=json.loads(Path(wb.__file__).with_name("world_boss_stages.json").read_text("utf-8-sig"))
            stats=boss(info)
            auto=wb.pick_boss(info)[0] if stats["panel"] else None
            target=p.get("stage") or auto
            choices=[dict(id=int(t["id"]),name=t["name"],power=t["highPower"]) for t in stages]
            need(not target or any(r["id"]==target for r in choices),"所选档位不在当前配置。")
            rows=[]
            rooms=[]
            if target:
                try:rooms=wb.room_list(flow,target).get("rooms") or []
                except RuntimeError:rooms=None
                for r in rooms or []:
                    if not isinstance(r,dict) or not isinstance(r.get("boss"),dict):continue
                    hp=finite(r["boss"].get("hp"));maximum=finite(r["boss"].get("hpMax"));size=finite(r.get("userCnt"),10)
                    if hp is not None and hp>0 and size is not None and int(size)==size:
                        rows.append(dict(name=str(r.get("roomId") or "—")[:48],hp=hp,hp_max=maximum if maximum is not None and maximum>=hp else None,size=int(size)))
                rows.sort(key=lambda x:(x["size"],-x["hp"]))
            return dict(rows=rows,choices=choices,auto=auto,stage=target,requested=p.get("stage",0),stats=stats,
                        failed=rooms is None,snapshot_at=datetime.now(timezone.utc).isoformat(timespec="seconds") if rooms is not None and target else None)
        if page=="brawl":
            import brawl_shop as bs
            money=bs.wallet(info)
            rows=[]
            for tab in bs.TAB_NAMES:
                for sid,name,cost,key,currency,day,week,total in bs.active_items(tab):
                    limits=(day,week,total,*bs.used_counts(info,sid))
                    left=bs.remaining(*limits)
                    rows.append(dict(id=sid,name=name,tab=tab,price=cost,currency=currency,key=key,
                        caps=[day,week,total],limit=bs.fmt_remaining(*limits),left=left))
            return dict(rows=rows,wallet=money,facts=bs._wallet_text(money,1)+" · "+bs._wallet_text(money,2))
        if page=="market":
            import black_market as m
            _,active,table,_,vips=m.config()
            suffix="_activity" if active else ""
            raw=checked(flow.request("scene.shopHandler.getBlackMarket"+suffix,{}),"黑市")["blackMarket"]["data"]
            vip=int((info.get("vip") or {}).get("level",0))
            limit=int(vips[str(vip)]["freeblackMarketNum"])
            used=int(info["everyDaySetting"].get("freeblackMarketNum"+suffix,0))
            return dict(rows=m.visible_goods(table,raw),goods=m.TICKET_GOODS,active=active,free=max(0,limit-used),
                facts=f'灵魂 {info["spirit"]} · 点券 {wallet()["ticket"]} · VIP{vip} 免费刷新剩 {max(0,limit-used)}/{limit}')
        if page=="bag":
            import bag_warehouse as bag
            st=bag.state(info,wallet())
            rows=[{k:r.get(k) for k in ("id","name","location","count","price","kind","sellable","locked","bound","extracted")} for r in st["rows"]]
            for r in st["runes"]:
                rows.append(dict(id=str(r["entityId"]),name=r.get("name") or "灵符",location="rune",
                    kind="灵符",count=1,locked=r.get("locked"),detail=str(r.get("attrs") or r.get("power") or r.get("level") or "")[:130]))
            return dict(rows=rows,facts=f'点券 {st["ticket"]} · 本周空间点已用 {st["spacePointUsed"] or 0}',capacity=st["capacity"])
        if page=="union":
            import union_warehouse as u
            try:
                union_cfg=u.catalog()
                union_state=u.warehouse_status(flow,info,union_cfg)
            except u.WarehouseError as exc:raise Notice(str(exc)) from None
            return union_view(union_state,union_cfg)
        if page=="crystal":
            import time_crystal
            v=time_crystal.read(flow,slot)
            return dict(rows=[],count=v["crystals"],energy=v["energy"],facts=f'持有水晶 {v["crystals"]} · 时光能量 {v["energy"]} · 速通能量 {v["sweepEnergy"]}')
        if page=="feed":
            import fairy_feed_run as f
            rows=[]
            for role in (0,1):
                status=f.get_status(info,role=role)
                for r in status["plans"]:
                    pet,plan=r["fairy"],r["plan"]
                    rows.append(dict(id=str(pet["entityId"]),name=pet["name"],role=role,level=pet["level"],
                        step=pet.get("step"),exp=pet.get("exp"),expNeed=pet.get("expNeed"),
                        left=(status.get("quota") or {}).get("left"),
                        feeds=plan["feeds"],cost=plan["spiritCost"],to=plan["levelTo"]))
            return dict(rows=rows,facts=f'灵魂 {info.get("spirit",0)} · 预计消耗按各只喂满计算')
        if page=="wish":
            import wish_pool_run as wp
            import bag_warehouse
            st=wp.get_status(flow,info)
            props=bag_warehouse.props()
            def prize(row):
                sid=str(row.get("subType",""))
                return str((props.get(sid) or {}).get("name") or sid)+" × "+str(row.get("count",0))
            rows=[]
            for c in st["visibleCells"]:
                node=st["poolStates"].get(c["pool"]) or {}
                rows.append(dict(id=str(c["wishId"]),pos=c["pos"],name=c["pool"],reward=prize(c["reward"]),
                    base=prize(c["base"]),costs=c["consumeCosts"],left=node.get("remaining"),joined=c["poscnt"]))
            return dict(rows=rows,period=str(st["curKey"]),claim=bool(st["canClaimPrev"]),
                facts=f'本期剩余 {st["remainingThisPeriod"]}/{st["wishMax"]} 格 · 单池上限 {st["poolMax"]} · 灵魂 {info.get("spirit",0)}')
        raise Notice("未知工具。")
    try:
        if page=="brawl" and cmd=="match":
            from types import SimpleNamespace
            from pet_brawl_control import run_window
            need(profile()[2]==scope)
            emit(progress="手动乱斗 · 请在独立窗口操作，结束后关闭窗口。")
            run_window(flow,account["uid"],SimpleNamespace(match_seconds=90,battle_seconds=600,record_index=slot))
            return dict(message="手动窗口已关闭，请刷新战绩核对。")
        emit(progress="正在核对最新存档…")
        data=read()
        if cmd=="read":
            return dict(ready=True,data=data,message="已读取最新状态")
        old=job["snapshot"]
        def selected(key="id",loc=None):
            def match(rows):
                return next((r for r in rows if str(r["id"])==str(p.get(key)) and
                    (loc is None or str(r.get("location",r.get("role")))==str(loc))),None)
            row=match(data["rows"])
            need(row and row==match(old["rows"]))
            return row
        need(profile()[2]==scope)
        n=positive(p.get("count",1))
        emit(progress="已核对当前存档，正在执行本次操作…")
        message="操作已返回"
        if page=="market":
            need(old["active"]==data["active"] and old["rows"]==data["rows"],"商品有变化，请重新读取。")
            def log(line,*args,**kwargs):
                if isinstance(line,str) and line.startswith(("[黑市日常]","[黑市点券自动]")):
                    emit(progress=line[:128])
            if cmd in ("single","refresh"):
                import black_market as m
                args=["--action","refresh"]
                if cmd=="single":
                    row=selected()
                    need(row["can_buy"] and row["price"]==p.get("price"))
                    args=["--action","buy","--shop",row["id"]]
                report=m.main(args,session=(account,slot,flow),report_dir=Path.cwd())
                need(report["verified"],"未核对购买或刷新结果，已停止。")
                message=("免费刷新已核对" if cmd=="refresh" else f'已购买 {row["name"]} × {row["count"]} · {row["price"]} 灵魂')
            elif cmd=="ticket":
                import black_market_paid as m
                row=selected()
                need(not row["bought"] and row["currency"]=="点券" and row["price"]==p.get("price"))
                result=m.run(flow,account,slot,int(row["id"]),positive(row["price"]),report_dir=Path.cwd())
                need(result["status"]=="verified","购买结果未确认，未重发。")
                message=f'已核对 {row["name"]} × {row["count"]}，花费 {row["price"]} 点券'
            else:
                if cmd=="auto":
                    import black_market_paid_auto as m
                    report=m.run(flow,account,slot,p.get("goods"),p.get("allow") is True,p.get("auto") is True,report_dir=Path.cwd(),log=log)
                else:
                    import black_market_daily as m
                    report=m.run(flow,slot,account,report_dir=Path.cwd(),log=log)
                label={"budget_limit":"预算到限","budget_or_balance_limit":"预算或余额不足","bag_full":"背包空间不足","complete":"结束"}.get(report.get("status"),"已停止")
                message=f'{label} · 购入 {len(report["purchases"])} 项 · 免费刷新 {len(report["refreshes"])} 次 · 点券消耗 {report.get("spent",0)}'
        elif page=="bag":
            import bag_warehouse as bag
            user=wallet()
            if cmd in ("toStore","toBag"):
                src,dst=("bag","warehouse") if cmd=="toStore" else ("warehouse","bag")
                kind=p.get("kind")
                need(kind in ("全部","材料","消耗品"))
                plan=matching(data["rows"],src,dst,kind)
                need(plan and plan==p.get("items")==matching(old["rows"],src,dst,kind),"同物清单已变，请刷新。")
                try:
                    exact=bag.exact_merge_plan(info,src,dst)
                except ValueError:
                    raise Notice("库存明细格式异常，请重新读取，未转移。") from None
                # Official one-key merge is all-or-nothing in scope. Do not
                # submit it when a category/locked/ambiguous item was excluded.
                if exact==plan:
                    need(profile()[2]==scope,"角色已切换，请重新读取。")
                    emit(progress=f"正在合并并核对 {len(plan)} 组同物…")
                    r,info,user=bag.merge_confirmed(flow,info,user,src,dst,plan,pin,refresh)
                    need(r["verified"],r.get("reason") or "合并未确认，请刷新核对，勿重复提交。")
                else:
                    for i,(key,count,existing) in enumerate(plan):
                        now=bag.state(info,user)["rows"]
                        need([key,count,existing] in matching(now,src,dst,kind) and profile()[2]==scope,
                             f"前 {i} 组已核对，库存或角色已变，停止。")
                        item_name=next((x.get("name") for x in now if str(x.get("id"))==str(key) and x.get("location")==src),None)
                        emit(progress=f"同物整理 {i+1}/{len(plan)} · {item_name or ('未识别物品（编号 '+str(key)+'）')} × {count}")
                        try:
                            r,info,user=bag.move(flow,info,user,src,dst,int(key),count,pin,refresh)
                        except Exception:
                            raise Notice(f"前 {i} 组已核对，第 {i+1} 组结果未确认，请刷新核对，勿重发。") from None
                        if r.get("needs_password"):raise Notice(f"前 {i} 组已核对，服务器要求二级密码，后续未执行。")
                        need(r["verified"],f"前 {i} 组已核对，第 {i+1} 组未确认，停止。请刷新核对，勿重复提交。")
                names={str(row["id"]):row["name"] for row in data["rows"] if row.get("location")==src}
                for key,count,_existing in plan:
                    emit(progress=f"已核实转移 {names.get(str(key)) or ('未识别物品（编号 '+str(key)+'）')} × {count}")
                message=f"已核对转移 {len(plan)} 组，共 {sum(x[1] for x in plan)} 件"
            elif cmd=="runes":
                ids=p.get("runes")
                need(isinstance(ids,list) and ids and len(ids)==len(set(ids)))
                targets=[]
                for eid in ids:
                    p["id"]=eid
                    row=selected(loc="rune")
                    need(not row["locked"])
                    targets.append((eid,row.get("name") or "未识别灵符"))
                for i,(eid,name) in enumerate(targets):
                    emit(progress=f"出售背包灵符 {i+1}/{len(targets)} · {name} × 1")
                    r,info,user=bag.sell_rune(flow,info,user,eid,pin,refresh)
                    need(r["verified"],f"前 {i} 件已核对，后续停止，请核对背包和二级密码。")
                    emit(progress=f"已核实出售 {name} × 1")
                message=f"已核对出售 {len(ids)} 件灵符"
            else:
                loc=p.get("source")
                need(loc in bag.TABLES)
                row=selected(loc=loc)
                need(n<=row["count"] and not row["locked"],"数量超过持有或物品已锁。")
                if cmd=="sell":
                    need(loc=="bag" and row["sellable"])
                    r,info,user=bag.sell(flow,info,user,int(row["id"]),n,pin,refresh)
                else:
                    target=p.get("target")
                    need((loc,target) in bag.ROUTES)
                    r,info,user=bag.move(flow,info,user,loc,target,int(row["id"]),n,pin,refresh)
                need(r["verified"],"未通过数量和余额核对，请检查仓库、背包及二级密码。")
                message=("出售" if cmd=="sell" else "转移")+f'已核对 · {row["name"]} × {n}'
        elif page=="brawl":
            import brawl_shop as bs
            row=selected()
            tab=row["tab"]
            cost=row["price"]*n
            key=row["key"]
            need(cmd=="shop"+str(tab) and row["price"]>0 and p.get("cost")==cost,
                 "商品或价格已变化，请刷新。")
            need(row["left"] is None or n<=row["left"],"超过当前限购数量。")
            need(data["wallet"][key]>=cost,"所需货币不足。")
            reply=bs.main(["--slot",str(slot),"--tab",str(tab),"--apply","--buy",f'{row["id"]}:{n}'],
                          session=(flow,info),password=pin,
                          expected=(row["name"],row["price"],key,row["currency"],*row["caps"]))
            if isinstance(reply,dict) and reply.get("code")==502:raise Notice("请核对游戏二级密码，未重发。")
            need(isinstance(reply,dict) and reply.get("code")==200 and not reply.get("error"),
                 "购买未确认，请在游戏内核对，未重发。")
            info=refresh()
            updated=read()
            need(data["wallet"][key]-updated["wallet"][key]==cost,"购买已返回，余额变化待核对，请勿重复购买。")
            return dict(ready=True,data=updated,message=f'已购 {row["name"]} × {n} · 消耗 {cost} {row["currency"]} · 余额已核对')
        elif page=="crystal":
            import time_crystal as tc
            need(old.get("energy")==data["energy"],"时光能量已变动，请刷新后再使用。")
            need(n<=9999 and n<=data["count"] and old["count"]==data["count"],"请核对持有量，原版单次提交支持 1 至 9999 枚。")
            ok,_,r=tc.use(flow,slot,count=n,password=pin,report_dir=Path.cwd())
            need(ok,"使用结果未确认，请核对水晶数量及二级密码。")
            message=f'已使用 {n} 枚 · 时光能量 {r["before"]["energy"]} → {r["after"]["energy"]}'
        elif page=="dispatch":
            return dispatch_one(flow,info,slot,old,cmd,p)
        elif page in ("fashion","collect"):
            need(data==old,"状态有变化，请重新读取并确认。")
            def same():return profile()[2]==scope
            if page=="fashion":
                need(cmd=="jade")
                return buy_jade(flow,info,shop_order(data,p),pin,refresh,wallet,same)
            return collect_apply(flow,info,data,cmd,p,refresh,wallet,same)
        elif page=="caveShop":
            import pet_utilities as pet
            need(cmd=="scrolls" and data==old,"余额、商品或限购有变化，请刷新后再确认。")
            order=shop_order(data,p)
            user=wallet()
            need(type(user.get("ticket")) is int and type(user.get("yuanbao")) is int,
                 "未读取到完整的钱包，请刷新核对。")
            spent=0
            for i,(row,count) in enumerate(order,1):
                current=cave_goods(info)
                need(profile()[2]==scope and current["balance"]==old["balance"]-spent and row in current["rows"],
                     f"已完成 {i-1} 种，其余因状态变化停止，请刷新。")
                emit(progress=f"购买 {i}/{len(order)} · {row['name']} × {count}")
                try:
                    report,info,user=pet.perform(flow,info,user,"buy",refresh,shop=row["id"],count=count,password=pin)
                    ok=(report.get("verified") is True and report["wallet_before"]["yuanbao"]==report["wallet_after"]["yuanbao"])
                except Exception:
                    raise Notice(f"已核实 {i-1} 种，第 {i} 种结果不明，已停止且未重发，请核对。")
                need(not report.get("needs_password"),f"已核实 {i-1} 种，二级密码未通过，已停止。")
                need(ok,f"已核实 {i-1} 种，第 {i} 种未核实，已停止且未重发，请核对。")
                emit(progress=f"已核实购买 {row['name']} × {count} · 消耗 {row['price']*count} 仙魄")
                spent+=row["price"]*count
            message=f"已核实 {len(order)} 种卷轴到账 · 消耗 {spent} 仙魄"
        elif page=="union":
            import union_warehouse as u
            row=selected(loc="bag" if cmd=="donate" else "stock")
            pay=p.get("pay","material")
            need(pay in ("contribution","material") and all(data.get(k)==old.get(k) for k in ("facts","wallet","materialBuyMax","contributionUsed","sellUsed")))
            if cmd=="fund":
                from union_warehouse_auto import run as fund
                donors=p.get("donors")
                need(isinstance(donors,list) and donors and pay=="material")
                for sid in donors:
                    p["donor"]=sid
                    selected("donor","bag")
                try:info=fund(flow,info,refresh,int(row["id"]),n,[int(x) for x in donors],pin,report_dir=Path.cwd())
                except (ValueError,u.WarehouseError) as exc:raise Notice(str(exc)) from None
            else:
                try:info,after=u.verified_transact(flow,info,refresh,cmd,int(row["id"]),n,pay,pin,config=union_cfg,before=union_state)
                except u.WarehouseError as exc:raise Notice(str(exc)) from None
                message=("捐献" if cmd=="donate" else "购买")+f'已核实 · {row["name"]} × {n}'
                return dict(ready=True,message=message+" · 已回读",data=union_view(after,union_cfg))
            message=("捐献" if cmd=="donate" else "购买")+f'已核实 · {row["name"]} × {n}'
        elif page=="wish":
            import wish_pool_run as wp
            need(data["period"]==old["period"] and data["facts"]==old["facts"])
            if cmd=="claim":
                need(data["claim"] and old["claim"])
                ok,message,reply=wp.claim_prev(flow,info)
                if ok:
                    from lanyue_reward_names import format_reward_rows
                    message += "；服务器回包奖励（到账尚未逐项核对）：" + format_reward_rows(reply.get("give") or reply.get("drops") if isinstance(reply,dict) else None)
            elif cmd in ("manual","random","ranked"):
                import wish_pool_random as pools
                import wish_pool_modes as modes
                plan=None
                if cmd=="manual":
                    cells=p.get("cells")
                    need(isinstance(cells,list) and cells and all(type(c)==dict and set(c)=={"pos","wishId","target"} and
                          type(c["target"]) is int and c["target"] in (1,10) and
                          any(str(r["pos"])==str(c["pos"]) and r["id"]==str(c["wishId"]) for r in data["rows"]) for c in cells))
                    plan=dict(key=pools.read(flow,slot)["key"],cells=cells)
                if cmd=="ranked":
                    plan=modes.ranked_plan(flow,slot,account["uid"])
                    need(plan is not None,"本期已达目标或名额已满。")
                if plan is not None:need(str(plan["key"])==data["period"])
                ok,detail,report=pools.do_wish(flow,info,slot=slot,report_dir=Path.cwd(),manual=plan,
                    label={"manual":"手动许愿","ranked":"排序许愿","random":"随机许愿"}[cmd])
                verified=[x for x in report.get("wishes",[]) if x.get("phase")=="verified"]
                names={str(row["id"]):row["name"] for row in data["rows"]}
                for entry in verified:
                    name=names.get(str(entry["wishId"])) or ("未识别许愿池（编号 "+str(entry["wishId"])+"）")
                    emit(progress=f"已核对 {name} 许愿 1 次 · 灵魂 -{entry['expected_cost']}")
                message="已确认许愿 %d 次"%len(verified)+("，灵魂不足" if report.get("phase")=="insufficient_spirit" else "")
                if not ok:
                    message+="；后续结果未确认（"+str(report.get("error_type") or "未知原因")+"），未重发。"
            else:
                row=selected()
                ok,message,reply=wp.wish_one(flow,info,int(row["id"]))
                if ok:
                    from lanyue_reward_names import format_reward_rows
                    message+="；服务器回包消耗："+format_reward_rows(reply.get("consume") if isinstance(reply,dict) else None)
            need(ok,message or "本次许愿或领取未确认，请核对上期奖励、额度和余额。")
        elif page=="feed":
            import fairy_feed_run as ff
            need(data==old)
            if cmd=="both":
                ok,message,_=ff.do_feed_both(flow,info,times=None if p.get("all") is True else n)
            else:
                row=selected(loc=p.get("role"))
                ok,message,_=ff.do_feed(flow,info,entity_id=row["id"],role=row["role"],times=None if p.get("all") is True else n,use_item=cmd=="item")
            need(ok,message or "没有确认成功的喂养结果，请核对额度、等级和持有物品。")
        try:
            info=refresh()
            return dict(ready=True,message=message+" · 已回读",data=read())
        except Exception:
            return dict(message=message+"，回读未完成，请手动刷新。")
    finally:
        try:flow.disconnect()
        except Exception:pass


if __name__=="__main__":
    import contextlib
    with open(os.devnull,"w") as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
        try:
            request=json.loads(sys.stdin.readline())
            result=run(request)
        except Notice as exc:result=dict(message=str(exc))
        except Exception as exc:
            result=dict(message="本次操作未确认完成，请核对存档、额度和余额（"+type(exc).__name__+"），未重发。")
        emit(**result)
