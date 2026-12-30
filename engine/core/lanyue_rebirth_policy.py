"""Local official-snapshot policy for Rebirth/Cyclic Trial; no game calls."""
from pathlib import Path
import json
import math
import re
try:
    from .game_version import latest_config_folder
except ImportError:
    from game_version import latest_config_folder

ROOT=Path(__file__).resolve().parent
BASE=1800100
DEFAULT_LAYER=13
# Public current-client code confirms the same battle protocol family
# through 30; this project has online-tested only through 13.
MAX_RECOGNIZED=30

def _int(value, label, lo=0):
    if type(value) is not int or value<lo:
        raise ValueError(label+" 格式无效")
    return value

def _table(folder,name):
    data=json.loads((Path(folder)/(name+".json")).read_text(encoding="utf-8-sig"))
    if not isinstance(data,dict) or not data:
        raise ValueError(name+" 配表缺失或无效")
    return data

def from_tables(activity, cyclic, dungeon, rewards, props):
    if not all(isinstance(t,dict) and t for t in (activity,cyclic,dungeon,rewards,props)):
        raise ValueError("轮回试炼官方配置缺失")
    row=cyclic.get("1")
    if not isinstance(row,dict) or row.get("id")!=1:
        raise ValueError("未找到轮回试炼配置")
    aid=_int(row.get("activityId"),"活动编号",1)
    links=[r for r in activity.values() if isinstance(r,dict) and r.get("id")==aid]
    if (len(links)!=1 or "cyclicTrial" not in str(links[0].get("posName","")).split(";")
            or not isinstance(links[0].get("name"),str)):
        raise ValueError("轮回试炼活动关联无效")
    ids=str(row.get("dungeonId","")).split(";")
    if not ids or len(ids)>99 or any(not re.fullmatch(r"[0-9]{7}",x) for x in ids):
        raise ValueError("轮回试炼关卡清单无效")
    mids=[int(x) for x in ids]
    if mids!=list(range(BASE+1,BASE+len(mids)+1)) or row.get("lastCopyId")!=mids[-1]:
        raise ValueError("轮回试炼关卡清单不连续或末关不一致")
    score=_int(row.get("score"),"每层分数",1)
    is_vote=row.get("isVoteOpen")
    if type(is_vote) is not int or is_vote not in (0,1):
        raise ValueError("轮回投票开放状态无法识别")
    vote_floor=None
    if is_vote:
        vote_floor=_int(row.get("voteFloor"),"投票层",1)
        if vote_floor>len(mids):
            raise ValueError("轮回投票层超出官方范围")
    # Official 2026-12-28_2 Tips 1187/1188 and client CyclicTrialVoteView:
    # voteFloor is eligibility for choosing next period's bosses, not a
    # current-fight branch. NewBattleHander uses one challenge route and
    # server needReport/isOnline checks at each floor. No vote is submitted.
    cap=min(len(mids),MAX_RECOGNIZED)
    # Candidate order is the actual 0-based voteList index. Require unique,
    # ordinary names and the documented limit; malformed vote config must
    # not disable unrelated free challenges.
    vote_names=[];vote_max=0
    if vote_floor:
        names=row.get("voteName");limit=row.get("voteMaxNum")
        if isinstance(names,str) and type(limit) is int:
            candidates=names.split(";")
            if (1<=len(candidates)<=30 and 1<=limit<=min(3,len(candidates))
                    and len(set(candidates))==len(candidates) and all(
                        re.fullmatch(r"[一-鿿A-Za-z0-9·（）()_-]{1,40}",n) for n in candidates)):
                vote_names=candidates;vote_max=limit
    floors={}
    for mid in mids:
        d=dungeon.get(str(mid))
        if (not isinstance(d,dict) or d.get("id")!=mid or d.get("type")!=16
                or d.get("sceneId")!=1 or d.get("onlineCopy")!=0
                or d.get("teamMinNum")!=1 or d.get("teamMaxNum")!=1
                or str(d.get("consume_type"))!="-1" or d.get("consume_count")!=-1
                or d.get("activityId")!=-1 or d.get("dailyCountMax")!=-1
                or d.get("difficult")!=3):
            raise ValueError("第%d层副本结构或免消耗条件未核实"%(mid-BASE))
        power=d.get("powerMin2")
        if type(power) not in (int,float) or not math.isfinite(power) or power<=0:
            raise ValueError("第%d层战力门槛无效"%(mid-BASE))
        # Display only the official tier suffix, never the boss name. A rotated
        # boss changes the prefix but the selected numeric floor is stable.
        name=d.get("name","")
        rank=re.search(r"([人地天]阶[壹贰叁肆伍陆柒捌玖拾]重)$",name) if isinstance(name,str) else None
        floors[mid-BASE]={"mid":mid,"power":power,"rank_name":rank.group(1) if rank else ""}
    milestones={}
    for key,r in rewards.items():
        if not isinstance(r,dict) or type(r.get("id")) is not int:
            raise ValueError("轮回阶段奖励配置无效")
        pid=r.get("subType");mid=r["id"]
        if mid not in mids or str(mid)!=str(key) or r.get("type")!="item":
            raise ValueError("轮回阶段奖励编号或类型未核实")
        prop=props.get(str(pid))
        cls=prop.get("isConsume") if isinstance(prop,dict) else None
        if (type(pid) is not int or pid<=0 or not isinstance(prop,dict)
                or prop.get("id")!=pid or prop.get("type")!="item"
                or type(cls) is not int or cls not in (0,1)):
            raise ValueError("轮回阶段奖励物品分类未核实")
        count=_int(r.get("count"),"阶段奖励数量",1)
        milestones[mid-BASE]={"id":mid,"pid":str(pid),"count":count,"kind":cls}
    return {"activity_id":aid,"official_max":len(mids),"challenge_max":cap,
            "vote_floor":vote_floor,"vote_names":vote_names,"vote_max":vote_max,"floors":floors,"rewards":milestones,"score":score}

def load_policy(folder=None):
    folder=Path(folder) if folder is not None else latest_config_folder(ROOT)
    if folder is None:
        raise ValueError("轮回试炼官方配置未同步")
    tables=[_table(folder,name) for name in
            ("Activity","CyclicTrial","Dungeon","CyclicTrialReward","Prop")]
    return from_tables(*tables)


from functools import lru_cache

@lru_cache(maxsize=8)
def _cached_limits(folder, signature):
    p=load_policy(folder)
    return {"configured":True,"activity_id":p["activity_id"],
            "official_max":p["official_max"],"challenge_max":p["challenge_max"],
            "vote_floor":p["vote_floor"],"vote_names":list(p["vote_names"]),"vote_max":p["vote_max"],"reward_layers":sorted(p["rewards"]),
            "floor_names":{str(i):v["rank_name"] for i,v in p["floors"].items() if v["rank_name"]}}

def public_limits():
    try:
        folder=latest_config_folder(ROOT)
        if folder is None:raise ValueError("missing config")
        signature=tuple((name,(folder/(name+".json")).stat().st_mtime_ns,
                         (folder/(name+".json")).stat().st_size)
                        for name in ("Activity","CyclicTrial","Dungeon","CyclicTrialReward","Prop"))
        result=_cached_limits(str(folder),signature)
        return {**result,"reward_layers":list(result["reward_layers"]),"floor_names":dict(result["floor_names"]),"vote_names":list(result["vote_names"])}
    except (OSError,ValueError,TypeError,KeyError):
        return {"configured":False,"official_max":None,"challenge_max":None,"vote_floor":None,
                "reward_layers":[],"floor_names":{},"vote_names":[],"vote_max":0}
