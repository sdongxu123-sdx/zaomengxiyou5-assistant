"""Passive public game-room telemetry. No requests or battle decisions."""
import math
import re

_sink=None

def set_sink(sink):
    global _sink
    _sink=sink

def finite(value,maximum=10**30):
    if isinstance(value,bool):return None
    if isinstance(value,str):
        if len(value)>64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",value):return None
        value=float(value)
    if type(value) not in (int,float) or not 0<=value<=maximum:return None
    if not math.isfinite(value):return None
    return value

def rank_number(value):
    n=finite(value,10**9)
    return int(n) if n is not None and n>=1 and int(n)==n else None

def public_name(value):
    if not isinstance(value,str) or not 1<=len(value)<=64 or not value.isprintable() or not value.strip():
        return None
    return value

def _identity(value):
    if type(value) is int and 0<value<10**30:return str(value)
    if isinstance(value,str) and 1<=len(value)<=30 and value.isascii() and value.isdecimal():
        return value.lstrip("0") or None
    return None

def empty():
    return {"hp":None,"hp_max":None,"self_hit":None,"rankings":None,
            "rankings_complete":None,"updated_at":None,"health_at":None,
            "rankings_at":None,"self_at":None}

def clean_patch(raw):
    """Second validation boundary: only allow displayed values, no identities."""
    if not isinstance(raw,dict):return {}
    out={}
    for field in ("hp","hp_max","self_hit"):
        if field in raw:
            n=finite(raw[field])
            if n is not None and (field!="hp_max" or n>0):out[field]=n
    if "rankings" in raw and isinstance(raw["rankings"],list) and 1<=len(raw["rankings"])<=40:
        rows=[]
        for item in raw["rankings"]:
            if not isinstance(item,dict):return out
            rank=rank_number(item.get("rank"));name=public_name(item.get("name"))
            percent=finite(item.get("percent"),100)
            group=item.get("group");own=item.get("is_self")
            if rank is None or name is None or percent is None or group not in (None,"high","low") or type(own) not in (bool,type(None)):return out
            rows.append({"rank":rank,"name":name,"percent":percent,"hit":None,
                         "group":group,"is_self":own})
        out.update(rankings=rows,rankings_complete=False)
    return out

def rank_patch(kind,raw,self_uid=None):
    """Official push structure: World high/low lists, League rank array.
    The game displays percent (already in percent units), not absolute hits.
    UID is used only for local comparison and is never emitted.
    """
    if kind=="world":
        if not isinstance(raw,dict):return {}
        groups=[]
        for key in ("high","low"):
            if key not in raw:continue
            if not isinstance(raw[key],list) or len(raw[key])>20:return {}
            groups.append((key,raw[key]))
        if not groups:return {}
    elif kind=="union":
        if not isinstance(raw,list) or len(raw)>20:return {}
        groups=[(None,raw)]
    else:return {}
    identity=_identity(self_uid);rows=[]
    for group,members in groups:
        for row in members:
            if not isinstance(row,dict):return {}
            rank=rank_number(row.get("rank") if kind=="world" else row.get("randk",row.get("rank")))
            if kind=="union" and "randk" in row and "rank" in row and rank_number(row["rank"])!=rank:return {}
            name=public_name(row.get("username"));percent=finite(row.get("percent"),100)
            if rank is None or name is None or percent is None:return {}
            uid=_identity(row.get("uid"))
            own=(uid==identity) if uid is not None and identity is not None else None
            rows.append({"rank":rank,"name":name,"percent":percent,"hit":None,"group":group,"is_self":own})
    if not rows:return {}
    rows.sort(key=lambda a:((a["group"] or ""),a["rank"]))
    return {"rankings":rows,"rankings_complete":False}

def _send(patch):
    if _sink is None:return
    try:
        clean=clean_patch(patch)
        if clean:_sink(clean)
    except Exception:
        # Observation must never influence combat, exit or settlement.
        return

def health(body):
    if isinstance(body,dict):
        raw=body.get("Boss") or body.get("boss") or body
        if isinstance(raw,dict):
            _send({field:raw[key] for field,key in (("hp","hp"),("hp_max","hpMax")) if key in raw})

def self_hit(body):
    if isinstance(body,dict) and "hit" in body:_send({"self_hit":body["hit"]})

def rankings(kind,body,uid=None):
    try:_send(rank_patch(kind,body,uid))
    except Exception:return
