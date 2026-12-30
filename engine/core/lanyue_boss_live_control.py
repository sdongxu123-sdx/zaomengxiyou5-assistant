"""One battle's local adjustment channel, without network or new routes.
Only already-confirmed values may be reduced/restored up to their initial
bound. Acknowledgements reflect worker application, not saving a preference.
"""
import json
import math
import os
import time
from pathlib import Path

FILE_ENV="LANYUE_BOSS_CONTROL_FILE"
TOKEN_ENV="LANYUE_BOSS_CONTROL_TOKEN"
FIELDS=("expected_dps","target_percent")
MINIMUM=0.000001
_sink=None

def set_sink(sink):
    global _sink
    _sink=sink

def numeric(x,upper):
    return type(x) in (int,float) and MINIMUM<=x<=upper and math.isfinite(x)

def options(dps,target):
    return {"expected_dps":dps if numeric(dps,1e15) else None,
            "target_percent":target if numeric(target,100) else None}

def clean_state(raw):
    if not isinstance(raw,dict):return None
    rev=raw.get("revision");mode=raw.get("mode");status=raw.get("status")
    if type(rev) is not int or not 0<=rev<=10**9 or mode not in ("model","expected","idle","fixed_range","unavailable") or status not in ("ready","applied","rejected","locked"):
        return None
    available=raw.get("available");current=raw.get("current")
    if not isinstance(available,dict) or not isinstance(current,dict):return None
    values=options(current.get("expected_dps"),current.get("target_percent"))
    limits={}
    for k,maximum in (("expected_dps",1e15),("target_percent",100)):
        item=available.get(k)
        if item is None:limits[k]=None;continue
        if not isinstance(item,dict) or item.get("min")!=MINIMUM or not numeric(item.get("max"),maximum) or not numeric(item.get("value"),item["max"]) or values[k]!=item["value"]:
            return None
        limits[k]={"min":MINIMUM,"max":item["max"],"value":item["value"]}
    if mode!="expected" and limits["expected_dps"] is not None:return None
    if mode=="idle" and any(limits.values()):return None
    reason=raw.get("reason")
    if reason not in ("initial","applied","invalid","idle","no_live_fields","target_closed"):return None
    return {"revision":rev,"mode":mode,"status":status,"available":limits,"current":values,"reason":reason}

class LiveControl:
    def __init__(self,dps,target,*,mode,target_enabled):
        self.path=os.environ.get(FILE_ENV)
        self.token=os.environ.get(TOKEN_ENV)
        self.enabled=bool(self.path and self.token and _sink is not None)
        self.revision=0
        self.mode=mode
        self.target_enabled=bool(target_enabled)
        self.initial=options(dps,target)
        self.values=dict(self.initial)
        self.last_poll=0.0
        self.idle=mode=="idle"
        self._announce("ready","initial" if any(self._state("ready","initial")["available"].values()) else "no_live_fields")

    def _state(self,status,reason):
        live_dps=self.values["expected_dps"] if self.mode=="expected" and not self.idle else None
        live_target=self.values["target_percent"] if self.target_enabled and not self.idle else None
        current={"expected_dps":live_dps,"target_percent":live_target}
        available={}
        for key,value in current.items():
            available[key]=None if value is None else {"min":MINIMUM,"max":self.initial[key],"value":value}
        return {"revision":self.revision,"mode":"idle" if self.idle else self.mode,
                "status":status,"reason":reason,"available":available,"current":current}

    def _announce(self,status,reason):
        if not self.enabled:return
        try:
            data=clean_state(self._state(status,reason))
            if data:_sink(data)
        except Exception:pass

    def lock_idle(self):
        if not self.idle:
            self.idle=True
            self._announce("locked","idle")

    def values_now(self,dps,target):
        return (self.values["expected_dps"] if self.values["expected_dps"] is not None else dps,
                self.values["target_percent"] if self.values["target_percent"] is not None else target)

    def update(self,dps,target):
        if not self.enabled or time.monotonic()-self.last_poll<0.2:return self.values_now(dps,target)
        self.last_poll=time.monotonic()
        try:
            p=Path(self.path)
            if p.stat().st_size>4096:return self.values_now(dps,target)
            body=json.loads(p.read_text(encoding="utf8"))
        except (OSError,ValueError,TypeError):return self.values_now(dps,target)
        if not isinstance(body,dict) or body.get("token")!=self.token:return self.values_now(dps,target)
        rev=body.get("revision")
        if type(rev) is not int or rev!=self.revision+1:return self.values_now(dps,target)
        self.revision=rev
        params=body.get("params")
        available=self._state("ready","initial")["available"]
        if (not isinstance(params,dict) or not params or not set(params)<=set(FIELDS) or
                any(available.get(key) is None or not numeric(value,available[key]["max"]) for key,value in params.items())):
            self._announce("rejected","idle" if self.idle else "invalid")
            return self.values_now(dps,target)
        self.values.update(params)
        self._announce("applied","applied")
        return self.values_now(dps,target)
