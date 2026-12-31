"""Public release notices and local fallback; no game/account state."""
import json,re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
URL="https://raw.githubusercontent.com/sdongxu123-sdx/zaomengxiyou5-assistant/main/lanyue/static/release-announcements.json"
LIMIT=262144
PUBLIC_BUILD_FLOOR={"windows":11042,"android":11043}
def validate(data):
    if not isinstance(data,dict) or data.get("schema")!=1 or not isinstance(data.get("items"),list) or len(data["items"])>150: raise ValueError("invalid bulletin")
    result=[];seen=set()
    for row in data["items"]:
        if not isinstance(row,dict): raise ValueError("invalid entry")
        p,v,b,d,t,i=(row.get(k) for k in ("platform","version","build","date","title","items"))
        if p not in ("windows","android") or not isinstance(v,str) or not re.fullmatch(r"\d+\.\d+",v) or type(b)!=int or b<1 or not isinstance(d,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",d) or not isinstance(t,str) or not 1<=len(t)<=100 or not isinstance(i,list) or not 1<=len(i)<=30 or any(not isinstance(x,str) or not 1<=len(x)<=1000 for x in i): raise ValueError("invalid entry")
        if (p,b) in seen: raise ValueError("duplicate bulletin")
        seen.add((p,b));result.append(dict(platform=p,version=v,build=b,date=d,title=t,items=i))
    return result
def by_version(items):
    """One announcement per platform and public version, preserving newest metadata."""
    groups={}
    for row in sorted(items,key=lambda x:x["build"],reverse=True):
        key=(row["platform"],row["version"])
        if key not in groups:
            groups[key]={**row,"items":list(row["items"])}
        else:
            existing=groups[key]["items"]
            existing.extend(t for t in row["items"] if t not in existing and len(existing)<30)
    return groups

def read():
    local=validate(json.loads((Path(__file__).parent/"static"/"release-announcements.json").read_text(encoding="utf8")))
    local=[r for r in local if r["build"]>=PUBLIC_BUILD_FLOOR[r["platform"]]]
    records=by_version(local);source="local"
    try:
        with urlopen(Request(URL,headers={"User-Agent":"LanyueWorkbench-Bulletins/1","Accept":"application/json"}),timeout=6) as resp:
            if urlsplit(resp.geturl()).scheme!="https" or urlsplit(resp.geturl()).hostname!="raw.githubusercontent.com": raise ValueError("invalid redirect")
            body=resp.read(LIMIT+1)
            if len(body)>LIMIT: raise ValueError("bulletin too large")
        remote=by_version(r for r in validate(json.loads(body)) if r["build"]>=PUBLIC_BUILD_FLOOR[r["platform"]])
        for key,row in remote.items():
            # The curated online summary replaces stale same-version history,
            # but never discards a locally installed newer public build.
            if key not in records or row["build"]>=records[key]["build"]:
                records[key]=row
        source="online"
    except (OSError,ValueError,TypeError): pass
    return {"schema":1,"items":sorted(records.values(),key=lambda x:x["build"],reverse=True),"source":source}
