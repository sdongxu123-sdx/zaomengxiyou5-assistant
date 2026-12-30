"""Parse verified local Dungeon rows for the main catalogue; no networking."""
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parent

def _json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default

def _positive_int(value):
    return type(value) is int and value>0

def _main_row(row, mid, previous):
    return (isinstance(row, dict) and type(row.get("id")) is int and row["id"]==mid
            and isinstance(row.get("name"), str) and bool(row["name"].strip())
            and row.get("sceneId")==1 and row.get("difficult")==0 and row.get("onlineCopy")==0
            and row.get("teamMinNum")==1 and row.get("teamMaxNum")==1
            and row.get("activityId")==-1 and row.get("finishBId")==0
            and row.get("replayBId")==0 and row.get("fromId")==-1
            and str(row.get("prevId"))==str(previous))

def scan(table, static_stages, static_routes):
    """Return the full validated chain, preserving approved historical boss routes.

    Never guess a branch or dangling link. Missing or anomalous config returns
    the known fallback. New ordinary rooms are only added when the table
    proves a single direct and unambiguous one-room completion route.
    """
    fallback_stages=static_stages if isinstance(static_stages,list) else []
    fallback_routes=static_routes if isinstance(static_routes,dict) else {}
    if not isinstance(table,dict):
        return fallback_stages, fallback_routes
    stages=[]; mid=1; previous=-1; visited=set()
    while mid not in visited and len(visited)<10000:
        row=table.get(str(mid))
        if not _main_row(row,mid,previous):
            return fallback_stages, fallback_routes
        visited.add(mid)
        stages.append({"mid":mid,"name":row["name"]})
        nxt=row.get("nextId")
        if type(nxt) is int and nxt in (-1,0):
            break
        # Existing first-clear validator uses immediately preceding stage.
        # A nonconsecutive chain is not compatible and stays a manual review.
        if not _positive_int(nxt) or nxt!=mid+1:
            return fallback_stages, fallback_routes
        previous,mid=mid,nxt
    else:
        return fallback_stages, fallback_routes
    if not all(isinstance(row,dict) and row.get("mid") in visited for row in fallback_stages):
        return fallback_stages, fallback_routes
    routes=dict(fallback_routes)
    for stage in stages:
        mid=stage["mid"]
        if str(mid) in routes:
            continue
        candidates=[]
        parent=table[str(mid)]
        map_name=str(parent.get("mapURL") or "")
        base=re.sub(r"_?V\d+$","",map_name)
        if not re.fullmatch(r"No_\d+-\d+",base):
            continue
        for key, row in table.items():
            if not isinstance(row,dict) or not isinstance(key,str) or not key.isascii() or not key.isdigit():
                continue
            room=int(key)
            if room in visited or type(row.get("id")) is not int or row["id"]!=room:
                continue
            # Requiring a direct single-room path and official normal-Boss
            # naming leaves multi-room/hidden or incompatible routes untouched.
            if not (row.get("finishBId")==mid and row.get("fromId")==mid
                    and row.get("replayBId")==mid and str(row.get("comefromId"))==str(mid)
                    and row.get("sceneId")==1 and row.get("difficult")==0
                    and row.get("onlineCopy")==0 and row.get("activityId")==-1
                    and row.get("teamMinNum")==1 and row.get("teamMaxNum")==1
                    and row.get("nextId") in (-1,0,parent.get("nextId"))):
                continue
            if re.sub(r"_?V\d+$","",str(row.get("mapURL") or ""))!=base+"_a":
                continue
            if not str(row.get("name") or "").upper().endswith("-BOSS"):
                continue
            candidates.append(room)
        if len(candidates)==1:
            routes[str(mid)]={"normal":candidates[0]}
    return stages,routes

def load_catalog(root=None):
    root=Path(root) if root else ROOT
    stages=_json(root/"main_custom_stages.json",[])
    routes=_json(root/"main_boss_routes.json",{})
    # Local-only latest complete snapshots; avoid static tables overriding
    # a newer validated configuration.
    try:
        from .game_version import latest_config_folder
    except ImportError:
        from game_version import latest_config_folder
    folder=latest_config_folder(root)
    if folder is None:
        return stages,routes
    return scan(_json(folder/"Dungeon.json",None),stages,routes)
