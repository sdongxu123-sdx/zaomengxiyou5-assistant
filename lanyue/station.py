"""Scoped manual game tools. The protocol never accepts game ids or arbitrary commands from the browser."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import uuid

from .engine import redact_text
from .storage import SCOPE_KEY, utc_now
from .operation_logs import station_log_label, log_operation

TOOLS = {
    "mail_list": "邮件附件",
    "wash_free": "免费洗练",
    "stove_recipes": "炼丹炉",
    "material_exchange": "材料置换",
}
RECEIPTS = {
    "received":"邮件已移除，发放清单及背包或余额增量相符。",
    "refined":"已核对成品增加、逐项材料扣除，点券与元宝未变。",
    "exchanged":"材料已等量置换，点券、元宝与灵魂未变。",
    "kept":"已核对保留原属性，免费次数减少 1 次。",
    "replaced":"已核对保存新属性，免费次数减少 1 次。",
    "direct":"服务器直接替换了属性，已核对免费次数减少 1 次。",
    "changed":"目标、余额或提交条件无法确认，未提交。请重新读取。",
    "unknown":"结果未能核实。请先到游戏内核对，工作台不会重试。",
}
ACCEPT = {"mail_list":("received",),"stove_recipes":("refined",),
          "material_exchange":("exchanged",),"wash_free":("kept","replaced","direct")}
VIEW_MARK = "__LANYUE_STATION_READ__"
RESULT_MARK = b"__LANYUE_STATION_RESULT__"
FRESH = 180
REVIEW = 120


def require(ok):
    if not ok:
        raise ValueError("unexpected tool result")


def clean(value,size=100):
    require(isinstance(value,str))
    return redact_text(re.sub(r"[\x00-\x1f\x7f]", " ",value),size)


def pairs(rows,width=2,limit=32):
    require(isinstance(rows,list) and len(rows)<=limit)
    out=[]
    for row in rows:
        require(isinstance(row,list) and len(row)==width)
        out.append([clean(v, limit) for v,limit in zip(row,[60,100,100])])
    return out


def normalize(kind,raw,make_result):
    """Rebuild a display DTO by allowlist. Private offers stay inside the Workbench."""
    require(kind in TOOLS and raw.get("kind")==kind and SCOPE_KEY.fullmatch(raw.get("scope","")))
    items,options=raw["items"],raw["options"]
    require(isinstance(items,list) and len(items)<=500 and isinstance(options,list) and len(options)<=1800)
    private=[]
    cards=[]
    used=set()
    for obj in items:
        card={k:clean(obj[k],size) for k,size in (
            ("name",60),("group",48),("sub",85),("tag",48),("blocked",150),("note",160))}
        card["lines"]=pairs(obj["lines"])
        if kind=="wash_free":
            card["lockable"]=[clean(x,80) for x in obj.get("lockable",[])]
        card["offers"]=[]
        choices=obj["offers"]
        require(isinstance(choices,list) and (not choices or not card["blocked"]))
        require(len(choices)<=(1800 if kind=="material_exchange" else 1))
        for o in choices:
            i=o["index"]
            require(type(i) is int and 0<=i<len(options))
            opt=options[i]
            key,limit=opt["token"], opt["limit"]
            require(isinstance(key,str) and re.fullmatch("[a-f0-9]{64}",key) and key not in used)
            require(type(limit) is int and 1<=limit<=(9999 if kind=="material_exchange" else 1))
            require(type(o["limit"]) is int and o["limit"]==limit)
            used.add(key)
            title=clean(o["label"],70)
            card["offers"].append(dict(index=len(private),limit=limit,label=title,detail=clean(o["detail"],100)))
            # Deliberately keep mail subjects and sender names out of the history.
            label=TOOLS[kind] if kind=="mail_list" else TOOLS[kind]+" · "+card["name"]
            if kind=="material_exchange":
                label+=" → "+title
            private.append(dict(token=key,limit=limit,label=label))
            if kind=="wash_free":
                private[-1]["lockable"]=card["lockable"]
        cards.append(card)
    require(len(private)==len(options))
    facts=[dict(label=k,value=v) for k,v in pairs(raw["facts"],limit=12)]
    rows=[dict(title=r["name"],detail=" · ".join([r["sub"],r["tag"]])) for r in cards[:50]]
    return make_result(kind, clean(raw["summary"],160), facts, rows,
                       "仅查询，不会自动提交。单次操作前会重新核对存档和目标。", bool(raw["cut"]),
                       station={"items":cards,"needs_secondary":raw.get("needs_secondary") is True},station_options=private,station_scope=raw["scope"])


def attach(bench,record,result):
    opts=result["station_options"]
    if record["id"]=="wash_free" and result["station"].get("needs_secondary"):
        from .secondary import status
        if not status(bench.storage.root,record["scope"])["enabled"]:
            opts=[]
            for item in result["station"]["items"]:
                if item["offers"]:
                    item["offers"]=[]
                    item["blocked"]="请先在「游戏与配置」启用二级密码，再刷新。"
    bench._station_options=(opts,time.monotonic()+FRESH)
    record["station"]=result["station"]
    record["station_expires"]=int((time.time()+FRESH)*1000)
    previous=next((r for r in bench.storage.snapshot().get("actions",[])
                   if r.get("action_id")==record["id"] and r.get("scope")==record["scope"]),None)
    record["previous_unknown"]=bool(previous and previous.get("status")=="unknown")


def _write(pipe,payload):
    pipe.write(json.dumps(payload,separators=(",",":"),ensure_ascii=True).encode()+b"\n")
    pipe.flush()


def _message(proc):
    # A blocked read is bounded even if a child loses its connection.
    timer=threading.Timer(55,proc.kill)
    timer.daemon=True
    timer.start()
    try:
        # A verified action may now carry the bounded refreshed list alongside
        # its short receipt; UI projection still applies the existing allowlist.
        cap=2_100_000
        data=proc.stdout.readline(cap+1)
        require(data.startswith(RESULT_MARK) and data.endswith(b"\n") and len(data)<=cap)
        result=json.loads(data[len(RESULT_MARK):])
        require(isinstance(result,dict))
        return result
    finally:
        timer.cancel()


def run_child(engine,job,review):
    path=engine.app_dir/"lanyue_station_act.py"
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("ZM5_","ACCOUNT_PASSWORD"))}
    env.update(PYTHONPATH=str(engine.deps_dir)+os.pathsep+str(engine.app_dir),
               PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
    with subprocess.Popen([engine.python_exe,"-u",str(path)],cwd=engine.app_dir,env=env,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        try:
            _write(proc.stdin,job)
            message=_message(proc)
            if "review" in message:
                require(job["kind"]=="wash_free")
                decision=review(message["review"])
                require(decision in ("replace","keep"))
                _write(proc.stdin,{"action":job["action"],"decision":decision})
                message=_message(proc)
            require(proc.wait(timeout=6)==0)
            return message
        finally:
            if proc.poll() is None:
                proc.kill()


def _finish(bench,ctx,query,job):
    kind=job["kind"]
    op=query["operation"]
    rec=ctx.record

    def review(rows):
        comparison=pairs(rows,3)
        require(bool(comparison))
        with bench._lock:
            require(bench._action_ctx is ctx and bench.accounts.active_scope()==job["scope"])
            ctx.deadline=time.monotonic()+REVIEW
            op.update(status="review",summary="已洗出新属性，请在时限内选择保留或替换。",
                      comparison=comparison,expires=int((time.time()+REVIEW)*1000))
        if not ctx.signal.wait(timeout=REVIEW):
            return None
        with bench._lock:
            if (bench._action_ctx is ctx and bench.accounts.active_scope()==job["scope"]
                    and bench.storage.current_scope()==job["scope"] and time.monotonic()<ctx.deadline):
                return ctx.decision
        return None

    fresh_view=None
    try:
        message=run_child(bench.engine,job,review)
        code=message["code"]
        require(code in ACCEPT[kind]+("unknown","changed"))
        lines=pairs(message["lines"])
        require(code!="direct" or ctx.decision is None)
        if code in ("kept","replaced"):
            require(ctx.decision=={"kept":"keep","replaced":"replace"}[code])
        if code not in ("unknown","changed"):
            require(bool(lines))
        if op.get("comparison"):
            require(code in ("unknown","kept","replaced"))
        # A malformed/missing fresh view cannot alter a valid receipt's status.
        if code in ACCEPT[kind] and isinstance(message.get("view"), dict):
            try:
                from .query_engine import ReadOnlyQueryRunner
                runner=ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
                candidate=normalize(kind,message["view"],runner._result)
                if candidate["station_scope"]==job["scope"]:
                    fresh_view=candidate
            except Exception:
                pass
    except Exception:
        code,lines="unknown",[]
    with bench._lock:
        status="failed" if code=="changed" else "unknown" if code=="unknown" else "done"
        op.clear()
        op.update(status=status,summary=RECEIPTS[code],lines=lines,label=rec["label"])
        rec.update(status=status,ended_at=utc_now(),summary=RECEIPTS[code],submitted=code!="changed",
                   rows=[dict(title=title,detail=val) for title,val in lines])
        try:
            bench.storage.save_action(rec)
            bench.storage.append_log("success" if status=="done" else "warn",
                                     station_log_label(kind)+" · "+rec["label"]+" · "+rec["summary"],ctx.token,
                                     scope=job["scope"],task_kind="other" if status=="done" else "failed")
            if status=="done":
                for label,value in lines:
                    bench.storage.append_log("success",station_log_label(kind)+" · "+rec["label"]+" · "+label+"："+value,
                                             ctx.token,scope=job["scope"],task_kind="other")
        except OSError:
            op["summary"]+=" 本机记录未能保存，请核对。"
        finally:
            if bench._action_ctx is ctx:
                bench._action_ctx=None
        if (status=="done" and fresh_view is not None
                and bench.accounts.active_scope()==job["scope"]
                and bench.storage.current_scope()==job["scope"]
                and bench._query_state is query):
            # Replace the consumed offer set, not the user's saved plan. A new
            # request id prevents stale modal submissions from targeting new rows.
            try:
                from copy import deepcopy
                updated=deepcopy(query)
                updated["last_operation"]=deepcopy(op)
                updated.pop("operation",None)
                updated.update(request_id="query-"+uuid.uuid4().hex[:12], status="done",
                               ended_at=utc_now(), summary=fresh_view["summary"],
                               facts=fresh_view["facts"], rows=fresh_view["rows"],
                               truncated=fresh_view.get("truncated",False), note=fresh_view["note"],
                               message=RECEIPTS[code]+" 已自动更新当前存档清单。")
                attach(bench,updated,fresh_view)
                bench._query_state=updated
            except Exception:
                bench._station_options=([],0)


def request(bench,body):
    from .service import ConflictError, ValidationError, _ActiveAction
    if (not bench.real_only or not isinstance(body,dict) or body.get("confirmed") is not True or
            not isinstance(body.get("scope"),str) or not SCOPE_KEY.fullmatch(body["scope"])):
        raise ValidationError("请选择当前存档中的目标并确认。")
    with bench._lock:
        query=bench._query_state or {}
        kind,scope=query.get("id"),body["scope"]
        if (kind not in TOOLS or kind!=body.get("kind") or scope!=bench.accounts.active_scope()
                or query.get("scope")!=scope or scope!=bench.storage.current_scope()
                or query.get("request_id")!=body.get("request_id") or query.get("status")!="done"
                or "station" not in query):
            raise ConflictError("存档或查询已变化，请重新读取。")
        required={"confirmed","kind","scope","request_id"}
        if "decision" in body:
            if set(body)!=required|{"action","decision"} or body["decision"] not in ("keep","replace"):
                raise ValidationError("请明确选择保留或替换。")
            ctx=bench._action_ctx
            op=query.get("operation") or {}
            if (kind!="wash_free" or op.get("status")!="review" or ctx is None
                    or ctx.token!=body["action"] or ctx.token!=op["action"]
                    or time.monotonic()>=ctx.deadline or ctx.signal.is_set()):
                raise ConflictError("本次洗练已结束或无法确认，请回游戏核对。")
            op.update(status="running",summary="正在核对洗练结果…")
            ctx.decision=body["decision"]
            ctx.signal.set()
        else:
            if kind=="wash_free" and "locks" in body:
                required.add("locks")
            if (set(body)!=required|{"index","count","ack"} or type(body["index"]) is not int
                    or type(body["count"]) is not int or type(body["ack"]) is not bool):
                raise ValidationError("操作参数无效。")
            bench._account_idle_locked("进行单次操作")
            opts,deadline=getattr(bench,"_station_options",([],0))
            if query.get("operation") or not 0<=body["index"]<len(opts) or time.monotonic()>=deadline:
                raise ConflictError("这份清单已使用或超过 3 分钟，请重新读取。")
            if query.get("previous_unknown") and not body["ack"]:
                raise ConflictError("上次操作未核实，请先在游戏中核对。")
            opt=opts[body["index"]]
            locks=body.get("locks",[])
            allowed=opt.get("lockable",[])
            if (not isinstance(locks,list) or not all(isinstance(x,str) and x in allowed for x in locks)
                    or len(set(locks))!=len(locks) or (locks and len(locks)>=len(allowed))):
                raise ValidationError("请选择目标支持的词条，至少留一个词条参与洗练。")
            count=body["count"]
            if not 1<=count<=opt["limit"]:
                raise ValidationError("数量不在本次确认范围。")
            if not bench._engine_status().get("ready"):
                raise ConflictError("账号未就绪，请先重新读取。")
            from .secondary import for_action
            pin=for_action(bench,scope) if kind=="wash_free" else ""
            token="tool-"+uuid.uuid4().hex
            label=opt["label"]+(f" ×{count}" if kind=="material_exchange" else "")
            rec=dict(id=token,action_id=kind,scope=scope,status="running",label=label,
                     started_at=utc_now(),ended_at=None,submitted=False,mode="station",
                     summary="正在核对目标…",facts=[],rows=[],note="",message="")
            # If a power outage interrupts this step, storage reopens the journal as unknown.
            bench.storage.save_action(rec)
            bench._station_options=([],0)
            query["operation"]=dict(action=token,status="running",summary=rec["summary"],label=label)
            ctx=_ActiveAction(record=rec,token=token)
            ctx.signal=threading.Event()
            ctx.decision=None
            bench._action_ctx=ctx
            bench._action_state=rec
            log_operation(bench.storage,rec,station_log_label(kind),label+" · 开始处理本次已确认操作。")
            job=dict(scope=scope,kind=kind,count=count,token=opt["token"],action=token,
                     expires=time.time()+max(0,deadline-time.monotonic()),confirmed=True)
            try:
                if locks:
                    job["locks"]=locks
                if pin:
                    job["secondary"]=pin
                ctx.thread=threading.Thread(target=_finish,args=(bench,ctx,query,job),daemon=True)
                ctx.thread.start()
            except Exception:
                bench._action_ctx=None
                rec.update(status="failed",summary="无法启动操作进程，未提交。",ended_at=utc_now())
                query["operation"].update(status="failed",summary=rec["summary"])
                bench.storage.save_action(rec)
                log_operation(bench.storage,rec,station_log_label(kind),label+" · "+rec["summary"],level="warn",task_kind="pending")
                raise ConflictError(rec["summary"]) from None
    return bench.bootstrap()
