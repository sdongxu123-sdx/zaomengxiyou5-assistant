"""One selected transaction per child, with an optional in-session wash decision.

The browser never supplies an item, recipe, mail id, account or transport parameter.
The selection has to be recreated from two matching snapshots before the first write.
"""
from __future__ import annotations
import contextlib
from collections import Counter
import io
import json
import sys
import time

from lanyue_station_data import (attrs, bag, checked, KINDS, mail_list, number,
                                 read, role, stove, wallet, wash_catalog)

MARK = "__LANYUE_STATION_RESULT__"


def result(code,lines=None):
    return dict(code=code,lines=lines or [])


def unchanged(snapshot, info, user):
    return (role(info)==snapshot.identity and None not in snapshot.balances
            and snapshot.balances==[number(user.get("ticket")),number(user.get("yuanbao"))])


def received(raw):
    counts=Counter()
    if not isinstance(raw,list) or not raw:
        return None
    for obj in raw:
        if not isinstance(obj,dict):
            return None
        code=str(obj.get("subType") if obj.get("subType") is not None else obj.get("id") or "")
        count=number(obj.get("count"))
        if not code or not count:
            return None
        counts[code]+=count
    return counts


def balance(info,user,token,pid):
    if pid:
        return bag.quantity(info,"bag",pid)
    if token=="ticket":
        return number(user.get(token))
    if token=="spirit":
        return number(info.get(token))
    return number(user.get(token,info.get(token)))


def receive(flow,snapshot,target,refresh,mark):
    if int(time.time()*1000)>=target["expiry"]:
        return result("changed")
    expected=Counter()
    by_code={}
    for code,n,title,pid in target["items"]:
        expected[code]+=n
        by_code[code]=(title,pid)
    if not expected:
        return result("changed")
    mark()
    reply=flow.request("scene.mailHandler.getAndRemoveMail",{"mailId":target["mid"]})
    after=refresh()
    user=wallet(flow)
    removed=not any(str(m.get("id"))==target["mid"] for m in mail_list(flow))
    if role(after)!=snapshot.identity or not removed or received(checked(reply).get("give"))!=expected:
        return result("unknown")
    lines=[]
    for token,n in expected.items():
        title,pid=by_code[token]
        before=balance(snapshot.info,snapshot.user,token,pid)
        latest=balance(after,user,token,pid)
        if None in (before,latest) or latest-before!=n:
            return result("unknown")
        lines.append([title,"+"+str(n)])
    return result("received",lines)


def refine(flow,snapshot,target,refresh,mark):
    recipe=stove.table("Compose")[str(target["recipe"])]
    stove.validate(snapshot.info,recipe)
    mark()
    reply=flow.request("scene.itemHandler.compose",{"composeId":target["recipe"]})
    after=refresh()
    user=wallet(flow)
    checked(reply)
    if not unchanged(snapshot,after,user):
        return result("unknown")
    for mat,need,have in target["mats"]:
        if bag.quantity(after,"bag",mat)!=have-need:
            return result("unknown")
    total=bag.quantity(after,"bag",target["target"])
    if total<=target["before"]:
        return result("unknown")
    return result("refined",[["成品增加","+"+str(total-target["before"])],
                              ["背包现有",str(total)],["材料扣除","已逐项核对"]])


def exchange(flow,snapshot,target,n,refresh,mark):
    sid,tid=target["source"],target["target"]
    if not 1<=n<=target["before"] or sid==tid:
        return result("changed")
    mark()
    reply=flow.request("scene.itemHandler.propExchange",{"sId":sid,"tId":tid,"num":n})
    after=refresh()
    user=wallet(flow)
    checked(reply)
    left=bag.quantity(after,"bag",sid)
    gained=bag.quantity(after,"bag",tid)
    if (not unchanged(snapshot,after,user) or number(after.get("spirit"))!=target["spirit"]
            or left!=target["before"]-n or gained!=target["other"]+n):
        return result("unknown")
    return result("exchanged",[["原料",f"{target['before']} → {left}"],
                               ["目标",f"{target['other']} → {gained}"]])


def wash(flow,snapshot,target,refresh,mark,decide,password="",locks=None):
    import wash_api
    system,eid=target["system"],target["eid"]
    quotas,_=wash_catalog(snapshot.info)
    q=quotas[system]
    if q["freeLeft"]<=0 or q["freeUsed"]!=target["used"] or q["freeTotal"]!=target["total"]:
        return result("changed")
    mark()
    # Use the original free route with its supported locks. Never retry or buy a fallback.
    ok,_,raw=wash_api.free_wash(flow,system,eid,password,quotas,lock=locks)
    if not ok or not isinstance(raw,dict) or raw.get("code")!=200:
        return result("unknown")
    node=wash_api.new_item(raw)
    new=attrs(node)
    if not new or ("entityId" in node and str(node["entityId"])!=str(eid)):
        return result("unknown")
    old=target["old"]
    direct=system=="magic" or (system=="feather" and raw.get("needReplace") in (0,"0",False))
    if system=="feather" and not direct and raw.get("needReplace") not in (1,"1",True):
        return result("unknown")
    fields=list(dict.fromkeys([*old,*new]))
    comparison=[[k,old.get(k,"—"),new.get(k,"—")] for k in fields]
    if direct:
        take=True
    else:
        choice=decide(comparison)
        if choice not in ("keep","replace"):
            return result("unknown")
        take=choice=="replace"
        # Rune keep deliberately sends nothing, matching the original client.
        ok,_,confirmation=wash_api.confirm_wash(flow,system,eid,password,replace=take)
        if not ok or (not (system=="rune" and not take) and
                      (not isinstance(confirmation,dict) or confirmation.get("code")!=200)):
            return result("unknown")
    after=refresh()
    if not unchanged(snapshot,after,wallet(flow)):
        return result("unknown")
    quotas,lists=wash_catalog(after)
    matches=[obj for obj in lists[system] if str(obj.get("entityId"))==str(eid)]
    if (len(matches)!=1 or quotas[system]["freeUsed"]!=target["used"]+1
            or quotas[system]["freeTotal"]!=target["total"]
            or number((after.get("everyDaySetting") or {}).get(target["field"]))!=target["used"]+1):
        return result("unknown")
    final=attrs(matches[0])
    expected=new if take else old
    if not final or not all(final.get(k)==v for k,v in expected.items()):
        return result("unknown")
    lines=[[k,old.get(k,"—")+" → "+final.get(k,"—")] for k in dict.fromkeys([*old,*final])]
    lines.append(["剩余免费次数",str(quotas[system]["freeLeft"])])
    return result("direct" if direct else "replaced" if take else "kept",lines)


def execute(flow,info,job,refresh,mark,decide):
    kind=job["kind"]
    if job["confirmed"] is not True or kind not in KINDS:
        return result("changed")
    pin=job.get("secondary","") if kind=="wash_free" else ""
    snapshot=read(flow,info,job["scope"],kind,accept_secondary=True) if pin else read(flow,info,job["scope"],kind)
    target=snapshot.commands.get(job["token"])
    n=job["count"]
    if not target or type(n) is not int or not 1<=n<=target["limit"]:
        return result("changed")
    if kind=="mail_list":
        return receive(flow,snapshot,target,refresh,mark)
    if kind=="stove_recipes":
        return refine(flow,snapshot,target,refresh,mark)
    if kind=="material_exchange":
        return exchange(flow,snapshot,target,n,refresh,mark)
    if kind=="wash_free":
        locks=job.get("locks")
        allowed=target.get("lockable",[])
        if locks and (len(locks)>=len(allowed) or len(set(locks))!=len(locks) or any(k not in allowed for k in locks)):
            return result("changed")
        return wash(flow,snapshot,target,refresh,mark,decide,pin,locks)
    return result("changed")


def main():
    crossed=False
    out=sys.stdout
    def mark():
        nonlocal crossed
        if crossed or time.time()>=job["expires"] or profile()[2]!=job["scope"]:
            raise RuntimeError("stale")
        crossed=True
    def decide(comparison):
        print(MARK+json.dumps({"review":comparison}),file=out,flush=True)
        reply=json.loads(sys.stdin.readline(512))
        if profile()[2]!=job["scope"] or reply.get("action")!=job["action"]:
            raise RuntimeError("wrong session")
        return reply.get("decision")
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            from lanyue_game_status import profile
            from teacher_trial import connect,enter
            job=json.loads(sys.stdin.readline(8192))
            account,slot,scope=profile()
            if not scope or scope!=job["scope"] or job.get("confirmed") is not True or job["kind"] not in KINDS:
                return result("changed")
            flow,info=connect(account,slot)
            try:
                latest = None

                def refresh():
                    nonlocal latest
                    latest = enter(flow, slot)
                    return latest

                receipt = execute(flow,info,job,refresh,mark,decide)
                # The write has already been verified. Project the same in-session
                # readback into the next usable list. If projection fails, preserve
                # the verified receipt without guessing or retrying any write.
                if (receipt.get("code") in ("received", "refined", "exchanged", "kept", "replaced", "direct")
                        and isinstance(latest, dict) and profile()[2] == job["scope"]):
                    try:
                        view = read(flow, latest, scope, job["kind"],
                                    accept_secondary=bool(job.get("secondary"))).data
                        if len(json.dumps(view, ensure_ascii=True)) <= 2_000_000:
                            receipt["view"] = view
                    except Exception:
                        pass
                return receipt
            finally:
                flow.disconnect()
    except Exception:
        return result("unknown" if crossed else "changed")


if __name__=="__main__":
    print(MARK+json.dumps(main(),ensure_ascii=True,allow_nan=False),flush=True)
