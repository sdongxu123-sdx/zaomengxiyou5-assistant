"""Configuration-only version adaptation. No account or network access.
Only recognised execution contracts are admitted; unknown modes remain candidates.
"""
from pathlib import Path
from functools import lru_cache
import json,re
try:
    from .game_version import latest_config_folder
except ImportError:
    from game_version import latest_config_folder

ROOT=Path(__file__).resolve().parent
TABLES=("Dungeon","DungeonHelper","DungeonGrade","DungeonTreasureShare","Sweep","ConsumeConfig")
BASE={"elite":tuple(range(30010,30801,10)),"advanced":(30810,),"haojie":(),"nightmare":tuple(range(40010,40271,10))}
LABEL={"elite":"精英","advanced":"绝煞","haojie":"浩劫","nightmare":"噩梦"}
SHARE={"advanced":1400700,"haojie":1400700,"nightmare":1400200}
DAILY={"advanced":6,"haojie":6,"nightmare":2}
ADVANCED_KINDS=("advanced","haojie")

def _ints(value):
    parts=str(value or "").split(";")
    return tuple(sorted(set(int(x) for x in parts if x.isascii() and x.isdigit() and int(x)>0)))

def _row(table,mid):
    v=table.get(str(mid))
    return v if isinstance(v,dict) and v.get("id")==mid else {}

def _free_grade(g):
    return bool(g) and str(g.get("treasurePointTicket","")).split(";")[0]=="0" and str(g.get("treasureItemNum","")).split(";")[0]=="0"

def _positive(v):return type(v) is int and v>0
def _natural(v):return type(v) is int and v>=0

def _read(folder):
    return {name:json.loads((folder/(name+".json")).read_text(encoding="utf-8-sig")) for name in TABLES}

def _classify(t,mid):
    d=_row(t["Dungeon"],mid);g=_row(t["DungeonGrade"],mid)
    if not d or not _free_grade(g) or not isinstance(d.get("name"),str) or not d["name"].strip() or len(d["name"])>40:return None
    if not(mid%10==0 and 30010<=mid<50000 and d.get("activityId")==-1 and d.get("sceneId")==1 and d.get("onlineCopy")==0 and d.get("teamMinNum")==1):return None
    diff,advanced=d.get("difficult"),d.get("advancedChallenge")
    kind= "elite" if (diff,advanced)==(1,1) else "advanced" if (diff,advanced)==(1,2) else "haojie" if (diff,advanced)==(1,3) else "nightmare" if (diff,advanced)==(2,1) else None
    if kind is None:return None
    pattern="HARD_" if kind=="nightmare" else "EASY_"
    if not str(d.get("mapURL","")).startswith(pattern):return None
    prev=_ints(d.get("prevId"))
    if not prev or any(not _row(t["Dungeon"],p) for p in prev):return None
    if mid not in BASE[kind] and not any(_row(t["Dungeon"],p).get("nextId")==mid for p in prev):return None
    if kind=="elite":
        if d.get("dailyCountMax")!=2 or d.get("treasureShareId") not in (None,-1) or g.get("treasureShareId") not in (None,-1):return None
    else:
        share=SHARE[kind]; s=_row(t["DungeonTreasureShare"],share)
        if not (d.get("dailyCountMax")==-1 and d.get("treasureShareId") in (None,share) and g.get("treasureShareId")==share and mid in _ints(s.get("shareDailyDungeonId")) and s.get("challengeNumDaily")==DAILY[kind] and s.get("challengeNumMax")==DAILY[kind] and s.get("initChallengeNum")==DAILY[kind] and s.get("openModule")=="createTeam" and s.get("consumePropId")==-1):return None
    sw=_row(t["Sweep"],mid);c=_row(t["ConsumeConfig"],7)
    # Existing early elite stages are supported even where the official sweep row is absent.
    # Newly discovered elite/advanced stages must match the established sweep contract.
    if kind!="nightmare" and (kind in ADVANCED_KINDS or mid not in BASE["elite"]):
        if not (sw.get("type")== (4 if kind in ADVANCED_KINDS else 0) and sw.get("dungeonTreasureShareId")== (SHARE["advanced"] if kind in ADVANCED_KINDS else -1) and sw.get("consumeId")==7 and sw.get("star")==3 and _positive(sw.get("openSweepDungeonId")) and _row(t["Dungeon"],sw["openSweepDungeonId"]) and _natural(sw.get("powerMin")) and c.get("consume_type")=="coin" and c.get("consume_subType")=="sweepEnergy" and str(c.get("consume_count"))=="10"):return None
    if kind in ADVANCED_KINDS:
        h=_row(t["DungeonHelper"],mid)
        # Helper may specify one representative per group. When supplied for this
        # stage, it must corroborate the existing group and single-copy entry.
        if h and not(h.get("openModule")=="createTeam" and h.get("dungeonTreasureShareId")==SHARE[kind]):return None
        if d.get("treasureShareId")!=SHARE[kind] or not _natural(d.get("powerMin")) or len(prev)<2:return None
    return {"kind":kind,"mid":mid,"name":d["name"],"predecessors":prev,
            "battle_power":d.get("powerMin"),"sweep_power":sw.get("powerMin"),
            "sweep_star":sw.get("star"),"sweep_unlock":sw.get("openSweepDungeonId")}

@lru_cache(maxsize=4)
def _scan(folder,stamp):
    t=_read(Path(folder))
    if any(not isinstance(v,dict) or not v for v in t.values()):raise ValueError("配置表不完整")
    groups={k:[] for k in BASE}
    for key in t["Dungeon"]:
        if not key.isascii() or not key.isdigit():continue
        row=_classify(t,int(key))
        if row:groups[row["kind"]].append(row)
    for rows in groups.values():rows.sort(key=lambda r:r["mid"])
    return groups

def scan(folder=None):
    """Latest verified local snapshot, cache invalidates even for same-name hotfix."""
    folder=Path(folder) if folder is not None else latest_config_folder(ROOT)
    if folder is None:raise ValueError("没有完整官方配置")
    stamp=tuple((folder/(n+".json")).stat().st_mtime_ns for n in TABLES)
    return _scan(str(folder),stamp)

def stage_ids(kind,folder=None):
    try:return tuple(r["mid"] for r in scan(folder)[kind])
    except (OSError,ValueError,TypeError,KeyError):return BASE[kind] if folder is None else ()

def advanced_policy(mid,folder=None):
    try:
        return next(r for r in scan(folder)["advanced"] if r["mid"]==mid)
    except StopIteration:raise ValueError("绝煞关卡配置未通过核验")

def report(folder=None):
    folder=Path(folder) if folder is not None else latest_config_folder(ROOT)
    if folder is None:return {"source":"","groups":[],"candidates":[],"error":"没有完整官方配置"}
    try:
        stamp=tuple(((folder/(n+".json")).stat().st_mtime_ns,(folder/(n+".json")).stat().st_size) for n in TABLES)
        return _report(str(folder),stamp)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        return {"source":folder.name,"groups":[],"candidates":[],"error":"适配配置核验失败："+type(exc).__name__}

@lru_cache(maxsize=4)
def _report(folder,stamp):
    folder=Path(folder)
    try:
        groups=scan(folder)
        current=json.loads((folder/"Dungeon.json").read_text(encoding="utf-8-sig"))
        helpers=json.loads((folder/"DungeonHelper.json").read_text(encoding="utf-8-sig"))
        versions=[]
        for p in folder.parent.glob("cg_config_out_cg1_*"):
            match=re.fullmatch(r"cg_config_out_cg1_(\d{8})_(\d+)",p.name)
            if match and p!=folder and (p/"Dungeon.json").is_file():versions.append((match[1],int(match[2]),p))
        m=re.fullmatch(r"cg_config_out_cg1_(\d{8})_(\d+)",folder.name)
        before=max((x for x in versions if m and x[:2]<(m[1],int(m[2]))),default=None)
        baseline=folder.parent/"cg_config_out_cg1_20261228_2"
        basis=baseline if folder!=baseline and (baseline/"Dungeon.json").is_file() else before[2] if before else None
        old=json.loads((basis/"Dungeon.json").read_text(encoding="utf-8-sig")) if basis else {}
        linked={r["mid"] for rows in groups.values() for r in rows}
        candidates=[]
        sig=lambda d:tuple(d.get(key) for key in ("name","difficult","advancedChallenge","treasureShareId","dailyCountMax","onlineCopy","activityId","mapURL"))
        for k,d in current.items():
            if not isinstance(d,dict) or not k.isascii() or not k.isdigit():continue
            mid=int(k)
            if mid in linked or mid<10000 or d.get("activityId")!=-1 or d.get("sceneId")!=1 or d.get("isShowList")!=1 or d.get("isShow")!=1:continue
            prior=old.get(k)
            novel=(basis and (not isinstance(prior,dict) or sig(d)!=sig(prior))) or (d.get("advancedChallenge") not in (None,0,1,2))
            if not novel:continue
            name=d.get("name")
            if not isinstance(name,str) or not name.strip():continue
            category=_row(helpers,mid).get("name")
            candidates.append({"mid":mid,"name":name[:40],"category":str(category or "")[:32],"state":"pending","difficulty":d.get("difficult"),"advanced":d.get("advancedChallenge"),"reason":"尚未匹配已核验执行规则，不加入日常"})
        candidates.sort(key=lambda x:x["mid"])
        return {"source":folder.name,"previous":before[2].name if before else "",
                "groups":[{"key":k,"label":LABEL[k],"count":len(v),"added":[{"mid":r["mid"],"name":r["name"]} for r in v if r["mid"] not in BASE[k]]} for k,v in groups.items()],
                "candidates":candidates[:100],"candidate_count":len(candidates),"error":""}
    except (OSError,ValueError,TypeError,KeyError) as exc:
        return {"source":folder.name,"groups":[],"candidates":[],"error":"适配配置核验失败："+type(exc).__name__}
